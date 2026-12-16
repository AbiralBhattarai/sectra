import json
from datetime import UTC, datetime
from uuid import UUID

from sectra.domain.enums.video_file_enum import VideoFile
from sectra.domain.exceptions import AppValidationException, NotFoundException
from sectra.domain.models.clip import Clip
from sectra.domain.models.edl import Edl, Zoom
from sectra.domain.models.speech import TimeSpan
from sectra.domain.models.transcript import Transcript
from sectra.domain.services.auto_zoom import auto_zooms
from sectra.domain.services.edl_rules import edl_bounds, validate_edl
from sectra.domain.services.timeline_migration import timeline_for_span
from sectra.ports.output.clip_repository import ClipRepository
from sectra.ports.output.file_storage_port import FileStoragePort
from sectra.ports.output.video_repository import VideoRepository


class ClipEditingService:
    def __init__(
        self, clips: ClipRepository, videos: VideoRepository, storage: FileStoragePort
    ) -> None:
        self._clips = clips
        self._videos = videos
        self._storage = storage

    async def list_for_video(self, video_id: UUID) -> list[Clip]:
        if await self._videos.get(video_id) is None:
            raise NotFoundException(f"Video {video_id} not found")
        return await self._clips.list_for_video(video_id)

    async def get(self, clip_id: UUID) -> Clip:
        clip = await self._clips.get(clip_id)
        if clip is None:
            raise NotFoundException(f"Clip {clip_id} not found")
        return clip

    async def create(self, video_id: UUID, start: float, end: float, title: str = "") -> Clip:
        video = await self._videos.get(video_id)
        if video is None or video.duration is None:
            raise NotFoundException(f"Video {video_id} not found")
        start, end = max(start, 0.0), min(end, video.duration)
        if end - start < 1:
            raise AppValidationException("A clip must be at least 1 second long")
        try:
            transcript = Transcript.model_validate_json(
                await self._storage.read_text(video_id, VideoFile.TRANSCRIPT)
            )
            words = [w for s in transcript.segments for w in s.words]
        except FileNotFoundError:
            words = []
        span = TimeSpan(start=start, end=end)
        clip = Clip(
            video_id=video_id,
            title=title.strip()[:200] or f"Clip at {int(start // 60)}:{int(start % 60):02d}",
            hook="",
            score=0,
            reason="Made by hand",
            start=start,
            end=end,
            edl=Edl.for_span(span, words),
            timeline=timeline_for_span(video_id, span, words),
        )
        await self._clips.add(clip)
        return clip

    async def update_edl(self, clip_id: UUID, edl: Edl, caption: str | None = None) -> Clip:
        clip = await self.get(clip_id)
        video = await self._videos.get(clip.video_id)
        if video is None or video.duration is None:
            raise NotFoundException(f"Video {clip.video_id} not found")
        validate_edl(edl, video.duration)
        if edl.music and not self._storage.music_path(edl.music.file).is_file():
            raise AppValidationException(f"Music track {edl.music.file} not found")
        bounds = edl_bounds(edl)
        clip.edl, clip.start, clip.end = edl, bounds.start, bounds.end
        if caption is not None:
            clip.caption = caption.strip()
        clip.updated_at = datetime.now(UTC)
        await self._clips.save(clip)
        return clip

    async def update_details(
        self,
        clip_id: UUID,
        title: str | None = None,
        caption: str | None = None,
        post_caption: str | None = None,
    ) -> Clip:
        clip = await self.get(clip_id)
        if title is not None:
            if not title.strip():
                raise AppValidationException("A clip needs a title")
            clip.title = title.strip()
        if caption is not None:
            clip.caption = caption.strip()
        if post_caption is not None:
            clip.post_caption = post_caption.strip()
        clip.updated_at = datetime.now(UTC)
        await self._clips.save(clip)
        return clip

    async def auto_zoom(self, clip_id: UUID, ranges: list[TimeSpan]) -> list[Zoom]:
        clip = await self.get(clip_id)
        try:
            transcript = Transcript.model_validate_json(
                await self._storage.read_text(clip.video_id, VideoFile.TRANSCRIPT)
            )
        except FileNotFoundError as e:
            raise NotFoundException(f"The transcript of video {clip.video_id} is gone") from e
        try:
            peaks = json.loads(await self._storage.read_text(clip.video_id, VideoFile.PEAKS))
        except FileNotFoundError:
            peaks = None
        ordered = sorted(ranges, key=lambda r: r.start)
        return auto_zooms(
            TimeSpan(start=ordered[0].start, end=ordered[-1].end),
            transcript.segments,
            peaks["peaks"] if peaks else None,
            peaks["per_second"] if peaks else 20,
        )
