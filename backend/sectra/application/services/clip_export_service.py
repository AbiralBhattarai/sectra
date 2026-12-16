import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from sectra.application.services.footage import FootageResolver
from sectra.application.services.job_scheduler import JobScheduler
from sectra.application.services.pipeline_dispatcher import ProgressCallback
from sectra.domain.enums.job_status_enum import JobStatus
from sectra.domain.enums.job_type_enum import JobType
from sectra.domain.enums.video_file_enum import VideoFile
from sectra.domain.enums.video_footage_enum import VideoFootage
from sectra.domain.exceptions import (
    AppValidationException,
    MediaProcessingException,
    NotFoundException,
)
from sectra.domain.models.character import LipSync, MouthCue
from sectra.domain.models.edl import Edl
from sectra.domain.models.job import Job
from sectra.domain.models.media_asset import MediaAsset
from sectra.domain.models.render import TimelinePlan
from sectra.domain.models.timeline import AssetRef, Timeline
from sectra.domain.services.clip_project import (
    imported_assets,
    music_files,
    narration_video,
    project_of,
    source_videos,
)
from sectra.domain.services.edl_rules import validate_edl
from sectra.domain.services.outbox_naming import post_description
from sectra.domain.services.render_planning import plan_render
from sectra.domain.services.timeline_planning import (
    MediaInfo,
    asset_key,
    assign_footage,
    plan_timeline,
)
from sectra.domain.services.timeline_rules import validate_timeline
from sectra.ports.input.clip_export_port import ExportFile
from sectra.ports.output.clip_repository import ClipRepository
from sectra.ports.output.file_storage_port import FileStoragePort
from sectra.ports.output.job_repository import JobRepository
from sectra.ports.output.media_asset_repository import MediaAssetRepository
from sectra.ports.output.renderer_port import RendererPort
from sectra.ports.output.video_repository import VideoRepository

_EXTENSIONS: dict[ExportFile, str] = {"video": "mp4", "subtitles": "srt"}


class ClipExportService:
    """Requests exports (API side) and runs the EXPORT stage (worker side). An export
    is a job: its payload snapshots the EDL, so later edits don't change a render in
    flight, and it is tied to the clip — not the video, so a failed render never marks
    the video failed."""

    def __init__(
        self,
        clips: ClipRepository,
        videos: VideoRepository,
        jobs: JobRepository,
        storage: FileStoragePort,
        scheduler: JobScheduler,
        renderer: RendererPort | None = None,
        post_platforms: tuple[str, ...] = ("youtube", "tiktok", "instagram", "x"),
        footage: FootageResolver | None = None,
        assets: MediaAssetRepository | None = None,
    ) -> None:
        self._footage = footage
        self._assets = assets
        self._post_platforms = post_platforms
        self._clips = clips
        self._videos = videos
        self._jobs = jobs
        self._storage = storage
        self._scheduler = scheduler
        self._renderer = renderer

    async def request_export(self, clip_id: UUID, outbox_rank: int | None = None) -> Job:
        return await self._export(clip_id, outbox_rank, post=False)

    async def request_post(self, clip_id: UUID, post_caption: str | None = None) -> Job:
        if post_caption is not None:
            clip = await self._clips.get(clip_id)
            if clip is None:
                raise NotFoundException(f"Clip {clip_id} not found")
            clip.post_caption = post_caption.strip()
            clip.updated_at = datetime.now(UTC)
            await self._clips.save(clip)
        # Rank 0 sorts Post-button clips ahead of the automatic ones in the folder.
        return await self._export(clip_id, 0, post=True)

    async def post_status(self, clip_id: UUID) -> tuple[Job, dict[str, Any] | None] | None:
        posts = [j for j in await self.list_exports(clip_id) if j.payload.get("post_now")]
        if not posts:
            return None
        job = posts[0]
        sidecar = None
        if job.status is JobStatus.SUCCEEDED:
            sidecar = await self._storage.read_outbox_sidecar(UUID(job.payload["video_id"]), job.id)
        return job, sidecar

    async def _export(self, clip_id: UUID, outbox_rank: int | None, post: bool) -> Job:
        clip = await self._clips.get(clip_id)
        if clip is None:
            raise NotFoundException(f"Clip {clip_id} not found")
        video = await self._videos.get(clip.video_id)
        if video is None or video.duration is None:
            raise NotFoundException(f"Video {clip.video_id} not found")
        payload = {"video_id": str(video.id), "title": clip.title}
        if clip.timeline is not None or video.footage is VideoFootage.SEGMENTS:
            # Videos kept in segments render through the timeline path, which knows
            # which file holds each stretch.
            timeline = project_of(clip)
            await self._check_timeline(timeline)
            payload["timeline"] = timeline.model_dump(mode="json")
        else:
            validate_edl(clip.edl, video.duration)
            payload["edl"] = clip.edl.model_dump(mode="json")
        if outbox_rank is not None:
            payload |= {
                "outbox_rank": outbox_rank,
                "caption": clip.caption,
                "score": clip.score,
                "video_title": video.title,
            }
        if post:
            payload |= {
                "post_now": True,
                "description": post_description(clip.title, clip.post_caption),
                "platforms": list(self._post_platforms),
            }
        job = Job(type=JobType.EXPORT, clip_id=clip.id, payload=payload)
        await self._scheduler.submit(job)
        return job

    async def _check_timeline(self, timeline: Timeline) -> None:
        durations = {}
        for video_id in source_videos(timeline):
            source = await self._videos.get(video_id)
            if source is None or source.duration is None:
                raise NotFoundException(f"Video {video_id} not found")
            durations[video_id] = source.duration
        validate_timeline(timeline, durations)
        if self._footage is not None:
            # Footage of segmented videos must be on disk before the render is queued.
            for track in timeline.tracks:
                for item in track.items:
                    if item.type == "video" and item.asset.video_id is not None:
                        source = await self._videos.get(item.asset.video_id)
                        if source is not None:
                            await self._footage.locate(source, item.source_in, item.source_out)
        for asset_id in imported_assets(timeline):
            if self._assets is None or await self._assets.get(asset_id) is None:
                raise AppValidationException(f"Media {asset_id} not found")
        if not timeline.main.items:
            raise AppValidationException("Add a clip to the main track first")

    async def request_frame(self, clip_id: UUID, at: float) -> Job:
        """Queue a one-frame render of the clip's project at project time ``at``: the
        exact picture the export will have there."""
        clip = await self._clips.get(clip_id)
        if clip is None:
            raise NotFoundException(f"Clip {clip_id} not found")
        timeline = project_of(clip)
        await self._check_timeline(timeline)
        job = Job(
            type=JobType.FRAME,
            clip_id=clip.id,
            payload={"timeline": timeline.model_dump(mode="json"), "at": max(at, 0.0)},
        )
        await self._scheduler.submit(job)
        return job

    async def frame_file(self, job_id: UUID) -> Path:
        job = await self._jobs.get(job_id)
        if job is None or job.type is not JobType.FRAME or job.status is not JobStatus.SUCCEEDED:
            raise NotFoundException(f"Finished frame {job_id} not found")
        path = self._storage.data_path(_frame_file(job_id))
        if not path.is_file():
            raise NotFoundException(f"Frame {job_id} is gone")
        return path

    async def frame(self, job: Job, report: ProgressCallback) -> None:
        """FRAME stage: one PNG at ``previews/<job_id>.png``."""
        if self._renderer is None:
            raise RuntimeError("ClipExportService was built without a renderer")
        plan, paths = await self._timeline_plan(Timeline.model_validate(job.payload["timeline"]))
        at = min(float(job.payload["at"]), max(plan.duration - 1 / plan.fps, 0.0))
        out = self._storage.data_path(_frame_file(job.id))
        out.parent.mkdir(parents=True, exist_ok=True)
        await self._renderer.render_frame(plan, paths, at, out)
        await report(1.0)
        # Keep the folder small: previews are looked at once.
        for old in self._storage.list_data(_PREVIEWS, ".png")[:-_KEEP_PREVIEWS]:
            await self._storage.delete_data(old)

    async def outbox(self) -> list[dict[str, Any]]:
        entries = []
        for video, sidecar in await self._storage.list_outbox():
            platforms = sidecar.get("platforms") or sorted(
                set(sidecar.get("posted", {}))
                | set(sidecar.get("failures", {}))
                | set(sidecar.get("blocked", {}))
            )
            entries.append(
                {
                    "file": str(video),
                    "clip_id": sidecar.get("clip_id"),
                    "title": sidecar.get("title", ""),
                    "caption": sidecar.get("caption", ""),
                    "rank": sidecar.get("rank"),
                    "post_now": bool(sidecar.get("post_now")),
                    "platforms": {p: _platform_state(sidecar, p) for p in platforms},
                }
            )
        return entries

    async def list_exports(self, clip_id: UUID) -> list[Job]:
        return await self._jobs.list_for_clip(clip_id, JobType.EXPORT)

    async def export_file(self, export_id: UUID, file: ExportFile) -> tuple[Path, str]:
        job = await self._jobs.get(export_id)
        if job is None or job.type is not JobType.EXPORT or job.status is not JobStatus.SUCCEEDED:
            raise NotFoundException(f"Finished export {export_id} not found")
        extension = _EXTENSIONS[file]
        path = self._storage.export_path(UUID(job.payload["video_id"]), job.id, extension)
        if not path.is_file():
            raise NotFoundException(f"The {file} of export {export_id} is gone")
        return path, f"{_slug(job.payload.get('title', 'clip'))}.{extension}"

    async def __call__(self, job: Job, report: ProgressCallback) -> None:
        """EXPORT stage."""
        if self._renderer is None:
            raise RuntimeError("ClipExportService was built without a renderer")
        video_id = UUID(job.payload["video_id"])
        if "timeline" in job.payload:
            output = self._storage.export_path(video_id, job.id, "mp4")
            plan, paths = await self._timeline_plan(
                Timeline.model_validate(job.payload["timeline"])
            )
            await self._renderer.render_timeline(
                plan, paths, output, self._storage.export_path(video_id, job.id, "srt"), report
            )
            if (rank := job.payload.get("outbox_rank")) is not None:
                video = await self._videos.get(video_id)
                await self._to_outbox(job, rank, video.title if video else "", output)
            return
        video = await self._videos.get(video_id)
        if video is None or not (video.width and video.height):
            raise NotFoundException(f"Video {video_id} not found")
        edl = Edl.model_validate(job.payload["edl"])
        music = self._storage.music_path(edl.music.file) if edl.music else None
        if music is not None and not music.is_file():
            raise MediaProcessingException(f"Music track {edl.music.file} is missing")

        cues = await self._mouth_cues(video_id) if edl.character else []
        output = self._storage.export_path(video_id, job.id, "mp4")
        await self._renderer.render(
            plan_render(edl, video.width, video.height, cues),
            self._storage.path(video_id, VideoFile.SOURCE),
            music,
            output,
            self._storage.export_path(video_id, job.id, "srt"),
            report,
        )
        if (rank := job.payload.get("outbox_rank")) is not None:
            await self._to_outbox(job, rank, video.title, output)

    async def timeline_plan(self, timeline: Timeline) -> tuple[TimelinePlan, dict[str, Path]]:
        """The render plan of ``timeline`` and the file of every asset it uses."""
        return await self._timeline_plan(timeline)

    async def _timeline_plan(self, timeline: Timeline) -> tuple[TimelinePlan, dict[str, Path]]:
        media: dict[str, MediaInfo] = {}
        paths: dict[str, Path] = {}
        segments: dict[str, list[MediaAsset]] = {}
        for video_id in source_videos(timeline):
            video = await self._videos.get(video_id)
            if video is None or not (video.width and video.height):
                raise NotFoundException(f"Video {video_id} not found")
            key = asset_key(AssetRef(video_id=video_id))
            media[key] = MediaInfo(video.width, video.height)
            if video.footage is VideoFootage.SEGMENTS and self._footage is not None:
                segments[key] = await self._footage.segments(video_id)
            else:
                paths[key] = self._storage.path(video_id, VideoFile.SOURCE)
        for name in music_files(timeline):
            path = self._storage.music_path(name)
            if not path.is_file():
                raise MediaProcessingException(f"Music track {name} is missing")
            key = asset_key(AssetRef(music=name))
            media[key], paths[key] = MediaInfo(), path
        for asset_id in imported_assets(timeline):
            asset = await self._assets.get(asset_id) if self._assets else None
            if asset is None:
                raise MediaProcessingException(f"Media {asset_id} is missing")
            key = asset_key(AssetRef(asset_id=asset_id))
            media[key] = MediaInfo(asset.width or 0, asset.height or 0, asset.has_audio)
            paths[key] = self._storage.data_path(asset.file)
        narrator = narration_video(timeline)
        cues = await self._mouth_cues(narrator) if narrator else []
        plan = plan_timeline(timeline, media, cues)
        for key, segment in assign_footage(plan, segments).items():
            paths[key] = self._storage.data_path(segment.file)
        return plan, paths

    async def _mouth_cues(self, video_id: UUID) -> list[MouthCue]:
        """The narrator's lip sync; a story narrated without it keeps the mouth at rest."""
        try:
            text = await self._storage.read_text(video_id, VideoFile.LIPSYNC)
        except FileNotFoundError:
            return []
        return LipSync.model_validate_json(text).cues

    async def _to_outbox(self, job: Job, rank: int, video_title: str, output: Path) -> None:
        payload = job.payload
        caption = payload.get("caption") or payload.get("title", "")
        await self._storage.write_outbox(
            UUID(payload["video_id"]),
            payload.get("video_title") or video_title,
            rank,
            caption,
            output,
            {
                "caption": caption,
                "title": payload.get("title", ""),
                "score": payload.get("score"),
                "rank": rank,
                # The poster posts non-vertical videos to YouTube as normal videos.
                "aspect": _aspect_of(payload),
                "video_id": payload["video_id"],
                "video_title": payload.get("video_title") or video_title,
                "clip_id": str(job.clip_id) if job.clip_id else None,
                "export_id": str(job.id),
                "created_at": datetime.now(UTC).isoformat(),
                "posted": {},
                "failures": {},
            }
            | _post_fields(payload),
        )


def _aspect_of(payload: dict) -> str:
    """The frame shape the export was rendered at."""
    for key in ("timeline", "edl"):
        if isinstance(payload.get(key), dict) and payload[key].get("aspect"):
            return str(payload[key]["aspect"])
    return "9:16"


_PREVIEWS = "previews"
#: Frame previews kept on disk (oldest are removed).
_KEEP_PREVIEWS = 200


def _platform_state(sidecar: dict[str, Any], platform: str) -> dict[str, Any]:
    """What the poster recorded for one platform in a sidecar."""
    posted = (sidecar.get("posted") or {}).get(platform)
    if posted:
        return {"state": "posted", **posted}
    if (sidecar.get("deleted") or {}).get(platform):
        return {"state": "deleted"}
    failures = (sidecar.get("failures") or {}).get(platform) or {}
    if failures.get("gave_up"):
        return {"state": "gave up", "error": failures.get("error")}
    blocked = (sidecar.get("blocked") or {}).get(platform)
    if blocked:
        return {"state": "needs login", "reason": (blocked or {}).get("reason")}
    return {"state": "waiting", **({"failures": failures["count"]} if failures else {})}


def _frame_file(job_id: UUID) -> str:
    return f"{_PREVIEWS}/{job_id}.png"


def _slug(title: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-")[:80] or "clip"


def _post_fields(payload: dict[str, Any]) -> dict[str, Any]:
    """Sidecar fields that tell `poster serve` to post this clip now, and where."""
    if not payload.get("post_now"):
        return {}
    return {
        "post_now": True,
        "description": payload.get("description", ""),
        "platforms": payload.get("platforms", []),
    }
