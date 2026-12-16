import builtins
from collections.abc import AsyncIterator
from pathlib import Path, PurePath
from uuid import UUID

from sectra.application.services.footage import FootageResolver
from sectra.application.services.job_scheduler import JobScheduler
from sectra.domain.enums.job_type_enum import JobType
from sectra.domain.enums.video_file_enum import VideoFile
from sectra.domain.enums.video_footage_enum import VideoFootage
from sectra.domain.enums.video_kind_enum import VideoKind
from sectra.domain.enums.video_status_enum import VideoStatus
from sectra.domain.exceptions import AppValidationException, NotFoundException
from sectra.domain.models.footage import Footage
from sectra.domain.models.job import Job
from sectra.domain.models.media_asset import MediaAsset
from sectra.domain.models.video import Video
from sectra.ports.output.file_storage_port import FileStoragePort
from sectra.ports.output.job_repository import JobRepository
from sectra.ports.output.video_repository import VideoRepository

UPLOAD_EXTENSIONS = {"mp4", "mov", "mkv", "webm", "m4v", "avi"}


class VideoLibraryService:
    def __init__(
        self,
        videos: VideoRepository,
        jobs: JobRepository,
        storage: FileStoragePort,
        scheduler: JobScheduler,
        transcript_first: bool = False,
        footage: FootageResolver | None = None,
    ) -> None:
        self._footage = footage
        self._transcript_first = transcript_first
        self._videos = videos
        self._jobs = jobs
        self._storage = storage
        self._scheduler = scheduler

    async def add_from_url(
        self, url: str, clip_prompt: str = "", kind: VideoKind = VideoKind.SOURCE
    ) -> Video:
        if kind == VideoKind.STORY:
            raise AppValidationException("Stories are made from text, not downloaded")
        edit = kind == VideoKind.EDIT
        video = Video(
            title=url, source_url=url, clip_prompt="" if edit else _clean(clip_prompt), kind=kind
        )
        await self._videos.add(video)
        # Transcript-first: captions (or audio) → clips → only the clips' video. A
        # standalone edit probes too, so the platform's captions replace transcription.
        first = JobType.PROBE if self._transcript_first or edit else JobType.INGEST
        await self._scheduler.submit(Job(type=first, video_id=video.id))
        return video

    async def add_upload(
        self,
        filename: str,
        chunks: AsyncIterator[bytes],
        clip_prompt: str = "",
        kind: VideoKind = VideoKind.SOURCE,
    ) -> Video:
        name = PurePath(filename)
        extension = name.suffix.lower().lstrip(".")
        if extension not in UPLOAD_EXTENSIONS:
            raise AppValidationException(
                f"Unsupported file type '.{extension}'; expected one of "
                + ", ".join(sorted(UPLOAD_EXTENSIONS))
            )
        if kind == VideoKind.STORY:
            raise AppValidationException("Stories are made from text, not uploaded")
        video = Video(
            title=name.stem or filename,
            clip_prompt="" if kind == VideoKind.EDIT else _clean(clip_prompt),
            kind=kind,
        )
        try:
            await self._storage.save_upload(video.id, extension, chunks)
        except BaseException:
            await self._storage.delete_video(video.id)
            raise
        await self._videos.add(video)
        # Already on disk, so processing starts at normalization.
        await self._scheduler.submit(Job(type=JobType.NORMALIZE, video_id=video.id))
        return video

    async def list(self) -> list[tuple[Video, Job | None]]:
        videos = await self._videos.list()
        latest = await self._jobs.latest_for_videos([v.id for v in videos])
        return [(video, latest.get(video.id)) for video in videos]

    async def get(self, video_id: UUID) -> tuple[Video, Job | None]:
        video = await self._require(video_id)
        latest = await self._jobs.latest_for_videos([video_id])
        return video, latest.get(video_id)

    async def delete(self, video_id: UUID) -> None:
        await self._require(video_id)
        await self._videos.delete(video_id)
        await self._storage.delete_video(video_id)

    async def find_clips_again(self, video_id: UUID, clip_prompt: str | None = None) -> Job:
        video = await self._require(video_id)
        if video.kind == VideoKind.EDIT:
            raise AppValidationException("A standalone edit has no clips to find")
        if video.status is VideoStatus.PROCESSING:
            raise AppValidationException("The video is still being processed")
        if not self._storage.path(video_id, VideoFile.TRANSCRIPT).is_file():
            raise AppValidationException("The video has no transcript yet")
        video.status = VideoStatus.PROCESSING
        if clip_prompt is not None:
            video.clip_prompt = _clean(clip_prompt)
        await self._videos.save(video)
        job = Job(type=JobType.ANALYZE, video_id=video_id)
        await self._scheduler.submit(job)
        return job

    async def footage(self, video_id: UUID, start: float, end: float) -> Footage:
        video = await self._require(video_id)
        if self._footage is None:
            raise AppValidationException("Footage lookup is not available")
        return await self._footage.locate(video, start, end)

    async def segments(self, video_id: UUID) -> builtins.list[MediaAsset]:
        await self._require(video_id)
        return await self._footage.segments(video_id) if self._footage else []

    async def segment_path(self, video_id: UUID, segment_id: UUID) -> Path:
        for segment in await self.segments(video_id):
            if segment.id == segment_id:
                path = self._storage.data_path(segment.file)
                if path.is_file():
                    return path
        raise NotFoundException(f"Segment {segment_id} of video {video_id} not found")

    async def fetch_footage(self, video_id: UUID, start: float, end: float) -> Job:
        video = await self._require(video_id)
        if video.footage is not VideoFootage.SEGMENTS or not video.source_url:
            raise AppValidationException("Only videos downloaded in segments fetch footage")
        limit = video.duration if video.duration is not None else float("inf")
        start, end = max(start, 0.0), min(end, limit)
        if end - start < 0.5:
            raise AppValidationException("Ask for at least half a second inside the video")
        job = Job(type=JobType.FETCH_SEGMENTS, video_id=video_id, payload={"spans": [[start, end]]})
        await self._scheduler.submit(job)
        return job

    async def media_path(self, video_id: UUID, file: VideoFile) -> Path:
        await self._require(video_id)
        path = self._storage.path(video_id, file)
        if not path.is_file():
            raise NotFoundException(f"{file.value} is not available for video {video_id}")
        return path

    async def _require(self, video_id: UUID) -> Video:
        video = await self._videos.get(video_id)
        if video is None:
            raise NotFoundException(f"Video {video_id} not found")
        return video


def _clean(prompt: str) -> str:
    """Whitespace collapsed; blank means "use the default clip finder"."""
    return " ".join(prompt.split())
