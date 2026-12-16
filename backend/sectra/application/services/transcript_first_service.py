"""Transcript-first ingest of a URL: find the clips before downloading the video.

PROBE reads the video's details and the platform's captions. With captions, the
transcript is ready and ANALYZE runs next; without, INGEST_AUDIO downloads only the
audio for VAD and speech-to-text. ANALYZE then queues FETCH_SEGMENTS, which downloads
each clip's stretch of video (± ``pad`` seconds, merged where close) as segment media
assets, and hands the clips on to the automatic edit like ANALYZE does for fully
downloaded videos.

A FETCH_SEGMENTS job with ``spans`` in its payload only fetches those (the editor's or
an agent's "extend")."""

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from uuid import UUID, uuid4

from sectra.application.services.footage import segment_audio_path
from sectra.application.services.pipeline_dispatcher import ProgressCallback
from sectra.domain.enums.job_type_enum import JobType
from sectra.domain.enums.video_file_enum import VideoFile
from sectra.domain.enums.video_footage_enum import VideoFootage
from sectra.domain.enums.video_kind_enum import VideoKind
from sectra.domain.exceptions import (
    AppValidationException,
    MediaProcessingException,
    NotFoundException,
)
from sectra.domain.models.clip import Clip
from sectra.domain.models.job import Job
from sectra.domain.models.media_asset import MediaAsset, MediaKind
from sectra.domain.models.speech import TimeSpan
from sectra.domain.models.video import Video
from sectra.domain.services.captions_to_transcript import parse_captions, speech_from_transcript
from sectra.domain.services.clip_project import project_of
from sectra.domain.services.media_rules import plan_normalization
from sectra.domain.services.segment_planning import spans_to_fetch
from sectra.ports.input.clip_export_port import ClipExportPort
from sectra.ports.input.clip_tracking_port import ClipTrackingPort
from sectra.ports.output.clip_repository import ClipRepository
from sectra.ports.output.downloader_port import DownloaderPort
from sectra.ports.output.file_storage_port import FileStoragePort
from sectra.ports.output.media_asset_repository import MediaAssetRepository
from sectra.ports.output.media_port import MediaPort
from sectra.ports.output.video_repository import VideoRepository

logger = logging.getLogger(__name__)

PEAKS_PER_SECOND = 20
#: Fewer words than this and the captions are not worth trusting (e.g. only "[Music]").
_MIN_CAPTION_WORDS = 20


class TranscriptFirstService:
    def __init__(
        self,
        videos: VideoRepository,
        clips: ClipRepository,
        assets: MediaAssetRepository,
        storage: FileStoragePort,
        downloader: DownloaderPort,
        media: MediaPort,
        pad_seconds: float,
        language: str | None = None,
        tracking: ClipTrackingPort | None = None,
        exports: ClipExportPort | None = None,
    ) -> None:
        self._videos = videos
        self._clips = clips
        self._assets = assets
        self._storage = storage
        self._downloader = downloader
        self._media = media
        self._pad = pad_seconds
        self._language = language
        self._tracking = tracking
        self._exports = exports

    # --- PROBE ----------------------------------------------------------------------------

    async def probe(self, job: Job, report: ProgressCallback) -> JobType:
        video = await self._video(job)
        url = _url(video)
        # A standalone edit plays the whole video: the captions are only reused (instead of
        # transcribing), then the full download follows.
        edit = video.kind == VideoKind.EDIT
        directory = self._storage.video_dir(video.id)
        result = await self._downloader.probe(url, directory, self._language)
        if result.title:
            video.title = result.title
        video.duration = result.duration
        if not edit:
            video.footage = VideoFootage.SEGMENTS
        await self._videos.save(video)
        await report(0.5)

        if result.thumbnail is not None:
            try:
                await self._media.make_thumbnail(
                    result.thumbnail, self._storage.path(video.id, VideoFile.THUMBNAIL), 0
                )
            except MediaProcessingException as exc:
                logger.warning("Thumbnail of %s not converted: %s", video.id, exc)
            finally:
                result.thumbnail.unlink(missing_ok=True)

        captions = result.captions
        if captions is not None:
            transcript = await asyncio.to_thread(
                parse_captions, captions.text, captions.ext, captions.language
            )
            words = sum(len(s.words) for s in transcript.segments)
            if words >= _MIN_CAPTION_WORDS:
                end = transcript.segments[-1].end
                speech = speech_from_transcript(transcript, video.duration or end)
                await self._storage.write_text(
                    video.id, VideoFile.TRANSCRIPT, transcript.model_dump_json()
                )
                await self._storage.write_text(video.id, VideoFile.SPEECH, speech.model_dump_json())
                logger.info(
                    "Video %s: %s captions (%s, %d words); skipping STT",
                    video.id,
                    "automatic" if captions.automatic else "uploaded",
                    captions.language,
                    words,
                )
                return JobType.INGEST if edit else JobType.ANALYZE
        if edit:
            logger.info("Video %s: no usable captions; it will be transcribed", video.id)
            return JobType.INGEST
        logger.info("Video %s: no usable captions; downloading the audio only", video.id)
        return JobType.INGEST_AUDIO

    # --- INGEST_AUDIO ---------------------------------------------------------------------

    async def ingest_audio(self, job: Job, report: ProgressCallback) -> None:
        """Audio only → ``audio.wav`` (16 kHz mono) and ``peaks.json``; VAD is next."""
        video = await self._video(job)
        if stale := self._storage.raw_audio_path(video.id):
            stale.unlink()  # a retried download starts clean
        result = await self._downloader.download_audio(
            _url(video), self._storage.video_dir(video.id), _scaled(report, 0, 0.8)
        )
        audio = self._storage.path(video.id, VideoFile.AUDIO)
        await self._media.extract_audio(result.path, audio)
        await report(0.9)
        await self._media.compute_peaks(
            audio, self._storage.path(video.id, VideoFile.PEAKS), PEAKS_PER_SECOND
        )
        result.path.unlink(missing_ok=True)
        if video.duration is None:
            video.duration = (await self._media.probe(audio)).duration
        video.footage = VideoFootage.SEGMENTS
        await self._videos.save(video)

    # --- FETCH_SEGMENTS -------------------------------------------------------------------

    async def fetch_segments(self, job: Job, report: ProgressCallback) -> None:
        video = await self._video(job)
        extend = job.payload.get("spans")
        clips = await self._clips.list_for_video(video.id)
        if extend is not None:
            wanted = [TimeSpan(start=s, end=e) for s, e in extend]
            pad = 0.0
        else:
            wanted = [_footprint(clip, video.id) for clip in clips]
            pad = self._pad
        have = await self._assets.list_for_video(video.id, MediaKind.SEGMENT)
        spans = spans_to_fetch(wanted, pad, video.duration, have)
        total = sum(s.duration for s in spans) or 1.0
        done = 0.0
        for span in spans:
            share = span.duration / total
            asset = await self._fetch(video, span, _scaled(report, done, share))
            done += share
            if not (video.width and video.height):
                # Every segment is normalized to the same size: the video's.
                video.width, video.height = asset.width, asset.height
                await self._videos.save(video)
        await self._ensure_thumbnail(video)
        if extend is None:
            await self._hand_on(clips)

    async def _fetch(self, video: Video, span: TimeSpan, report: ProgressCallback) -> MediaAsset:
        asset_id = uuid4()
        dest = self._storage.segment_path(video.id, asset_id)
        partial = dest.with_name(f"{asset_id}.partial.mp4")
        raw = None
        try:
            raw = await self._downloader.download_section(
                _url(video),
                span.start,
                span.end,
                dest.with_name(f"{asset_id}-raw.mp4"),
                _scaled(report, 0, 0.7),
            )
            info = await self._media.probe(raw)
            if info.audio_codec is None:
                raise MediaProcessingException("The downloaded segment has no audio")
            await self._media.normalize(
                raw, partial, plan_normalization(info), info.duration, _scaled(report, 0.7, 0.25)
            )
            partial.replace(dest)
            await self._media.extract_audio(dest, segment_audio_path(dest))
            stored = await self._media.probe(dest)
        except BaseException:
            for leftover in (partial, dest, segment_audio_path(dest)):
                leftover.unlink(missing_ok=True)
            raise
        finally:
            if raw is not None:
                raw.unlink(missing_ok=True)
        asset = MediaAsset(
            id=asset_id,
            kind=MediaKind.SEGMENT,
            video_id=video.id,
            file=self._storage.relative(dest),
            source_start=span.start,
            source_end=round(span.start + stored.duration, 3),
            duration=stored.duration,
            width=stored.width,
            height=stored.height,
            has_audio=stored.audio_codec is not None,
        )
        await self._assets.add(asset)
        await report(1.0)
        return asset

    async def _ensure_thumbnail(self, video: Video) -> None:
        thumbnail = self._storage.path(video.id, VideoFile.THUMBNAIL)
        if thumbnail.exists():
            return
        segments = await self._assets.list_for_video(video.id, MediaKind.SEGMENT)
        if segments:
            first = segments[0]
            with contextlib.suppress(MediaProcessingException):
                await self._media.make_thumbnail(
                    self._storage.data_path(first.file), thumbnail, min(first.duration / 2, 5)
                )

    async def _hand_on(self, clips: list[Clip]) -> None:
        """The automatic edit, best clip first (same as after a full download)."""
        for rank, clip in enumerate(clips, start=1):
            if self._tracking is not None:
                await self._tracking.request_tracking(clip.id, auto_rank=rank)
            elif self._exports is not None:
                await self._exports.request_export(clip.id, outbox_rank=rank)

    async def _video(self, job: Job) -> Video:
        video = await self._videos.get(job.video_id) if job.video_id else None
        if video is None:
            raise NotFoundException(f"Video {job.video_id} not found")
        return video


def _url(video: Video) -> str:
    if not video.source_url:
        raise AppValidationException("Video has no source URL to download")
    return video.source_url


def _footprint(clip: Clip, video_id: UUID) -> TimeSpan:
    """All the footage of ``video_id`` the clip's project uses."""
    items = [
        i
        for track in project_of(clip).tracks
        for i in track.items
        if i.type == "video" and i.asset.video_id == video_id
    ]
    if not items:
        return TimeSpan(start=clip.start, end=clip.end)
    return TimeSpan(start=min(i.source_in for i in items), end=max(i.source_out for i in items))


def _scaled(
    report: ProgressCallback, start: float, share: float
) -> Callable[[float], Awaitable[None]]:
    async def scaled(fraction: float) -> None:
        await report(start + share * min(max(fraction, 0.0), 1.0))

    return scaled
