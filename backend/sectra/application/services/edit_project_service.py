"""Standalone edits: a video uploaded straight to the Editor becomes one project that
plays the whole file, with no clip finding.

The project exists as soon as PREPARE has made the waveform and thumbnail, so it can be
edited while the video is still being transcribed; ANALYZE then only fills in the
caption words (captions stay off until the user turns them on)."""

import logging
import math
from collections.abc import Awaitable, Callable

from sectra.application.services.pipeline_dispatcher import ProgressCallback
from sectra.domain.enums.aspect_ratio_enum import AspectRatio
from sectra.domain.enums.caption_style_enum import CaptionStyle
from sectra.domain.enums.job_type_enum import JobType
from sectra.domain.enums.video_file_enum import VideoFile
from sectra.domain.enums.video_kind_enum import VideoKind
from sectra.domain.exceptions import NotFoundException
from sectra.domain.models.clip import Clip
from sectra.domain.models.edl import Edl
from sectra.domain.models.job import Job
from sectra.domain.models.speech import TimeSpan
from sectra.domain.models.timeline import VideoItem
from sectra.domain.models.transcript import Transcript, Word
from sectra.domain.models.video import Video
from sectra.ports.output.clip_repository import ClipRepository
from sectra.ports.output.file_storage_port import FileStoragePort
from sectra.ports.output.video_repository import VideoRepository

logger = logging.getLogger(__name__)

Handler = Callable[[Job, ProgressCallback], Awaitable[object]]

#: Width / height of each project frame.
_RATIOS = {
    AspectRatio.VERTICAL: 9 / 16,
    AspectRatio.SQUARE: 1.0,
    AspectRatio.STANDARD: 4 / 3,
    AspectRatio.LANDSCAPE: 16 / 9,
}
#: Saves lost to a concurrent edit before giving up on adding the words.
_SAVE_ATTEMPTS = 5


def frame_for(width: int | None, height: int | None) -> AspectRatio:
    """The project frame closest to the video's own shape (so nothing is cropped away
    when the shapes match)."""
    if not width or not height:
        return AspectRatio.VERTICAL
    ratio = width / height
    return min(_RATIOS, key=lambda aspect: abs(math.log(_RATIOS[aspect] / ratio)))


def words_in(words: list[Word], start: float, end: float) -> list[Word]:
    return [w for w in words if w.start >= start and w.end <= end]


class EditProjectService:
    def __init__(
        self, videos: VideoRepository, clips: ClipRepository, storage: FileStoragePort
    ) -> None:
        self._videos = videos
        self._clips = clips
        self._storage = storage

    def after_prepare(self, prepare: Handler) -> Handler:
        """PREPARE, then create the project of a standalone edit."""

        async def handler(job: Job, report: ProgressCallback) -> object:
            result = await prepare(job, report)
            video = await self._videos.get(job.video_id) if job.video_id else None
            if video is not None and video.kind == VideoKind.EDIT:
                await self.create_project(video)
                if self._storage.path(video.id, VideoFile.TRANSCRIPT).is_file():
                    # Downloaded with the platform's captions: nothing to transcribe.
                    return JobType.ANALYZE
            return result

        return handler

    async def create_project(self, video: Video) -> Clip:
        """The one project of ``video`` (made once; a replayed PREPARE keeps it)."""
        existing = await self._clips.list_for_video(video.id)
        if existing:
            return existing[0]
        if not video.duration:
            raise NotFoundException(f"Video {video.id} has no duration yet")
        span = TimeSpan(start=0.0, end=video.duration)
        edl = Edl.for_span(span, [])
        edl.aspect = frame_for(video.width, video.height)
        edl.captions.style = CaptionStyle.NONE
        clip = Clip(
            video_id=video.id,
            title=video.title,
            hook="",
            score=0,
            reason="Uploaded to the Editor",
            start=span.start,
            end=span.end,
            edl=edl,
        )
        await self._clips.add(clip)
        return clip

    async def add_words(self, job: Job, report: ProgressCallback) -> None:
        """ANALYZE for a standalone edit: put the transcript's words on the project.
        Items that already carry words (the user's or an agent's) are left alone."""
        video = await self._videos.get(job.video_id) if job.video_id else None
        if video is None:
            raise NotFoundException(f"Video {job.video_id} not found")
        transcript = Transcript.model_validate_json(
            await self._storage.read_text(video.id, VideoFile.TRANSCRIPT)
        )
        words = [w for s in transcript.segments for w in s.words]
        clips = await self._clips.list_for_video(video.id) or [await self.create_project(video)]
        for clip in clips:
            await self._words_on(clip, video, words)
        await report(1.0)

    async def _words_on(self, clip: Clip, video: Video, words: list[Word]) -> None:
        for _ in range(_SAVE_ATTEMPTS):
            if clip.timeline is None:
                clip.edl.captions.words = words_in(words, clip.start, clip.end)
                await self._clips.save(clip)
                return
            timeline = clip.timeline.model_copy(deep=True)
            changed = False
            for track in timeline.tracks:
                for item in track.items:
                    if (
                        isinstance(item, VideoItem)
                        and item.asset.video_id == video.id
                        and not item.words
                    ):
                        item.words = words_in(words, item.source_in, item.source_out)
                        changed = changed or bool(item.words)
            if not changed:
                return
            if await self._clips.save_timeline(clip.id, timeline, clip.version) is not None:
                return
            fresh = await self._clips.get(clip.id)  # edited meanwhile: try on the new one
            if fresh is None:
                return
            clip = fresh
        logger.warning("Could not add caption words to %s: it kept changing", clip.id)
