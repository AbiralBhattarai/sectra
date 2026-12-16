"""Transcript-first ingest: PROBE → (captions) ANALYZE / (none) INGEST_AUDIO, then
FETCH_SEGMENTS, with real SQLite repositories and ffmpeg, and a downloader that serves a
local file as "the platform"."""

import asyncio
import json
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from sectra.adapters.output.media.ffmpeg_media_adapter import FfmpegMediaAdapter
from sectra.adapters.output.persistence.postgres_clip_repository import PostgresClipRepository
from sectra.adapters.output.persistence.postgres_video_repository import PostgresVideoRepository
from sectra.adapters.output.persistence.sql_media_asset_repository import SqlMediaAssetRepository
from sectra.adapters.output.storage.local_fs_storage_adapter import LocalFsStorageAdapter
from sectra.application.services.footage import FootageResolver
from sectra.application.services.transcript_first_service import TranscriptFirstService
from sectra.domain.enums.job_type_enum import JobType
from sectra.domain.enums.video_file_enum import VideoFile
from sectra.domain.enums.video_footage_enum import VideoFootage
from sectra.domain.enums.video_kind_enum import VideoKind
from sectra.domain.exceptions import FootageMissingException
from sectra.domain.models.job import Job
from sectra.domain.models.media_asset import MediaKind
from sectra.domain.models.video import Video
from sectra.ports.output.downloader_port import CaptionTrack, DownloadResult, ProbeResult
from tests.unit.media_samples import make_video
from tests.unit.test_postgres_clip_repository import make_clip

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")

CAPTIONS = json.dumps(
    {
        "events": [
            {"tStartMs": i * 1000, "dDurationMs": 900, "segs": [{"utf8": f"word{i} again."}]}
            for i in range(40)
        ]
    }
)


class LocalPlatform:
    """A downloader whose "remote" video is a local file."""

    def __init__(self, remote: Path, captions: str | None) -> None:
        self.remote = remote
        self.captions = captions
        self.sections: list[tuple[float, float]] = []
        self.audio_downloads = 0

    async def probe(self, url, dest_dir, language):
        thumb = dest_dir / "thumbnail.src"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=red:s=64x36",
             "-frames:v", "1", "-f", "image2", "-c:v", "png", str(thumb)],
            check=True,
        )  # fmt: skip
        captions = (
            CaptionTrack(text=self.captions, ext="json3", language="en", automatic=False)
            if self.captions
            else None
        )
        return ProbeResult(
            title="Remote talk", duration=60, width=None, height=None, thumbnail=thumb,
            captions=captions,
        )  # fmt: skip

    async def download_audio(self, url, dest_dir, on_progress):
        self.audio_downloads += 1
        dst = dest_dir / "raw_audio.m4a"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(self.remote), "-vn", "-c:a", "aac",
             str(dst)],
            check=True,
        )  # fmt: skip
        await on_progress(1.0)
        return DownloadResult(path=dst, title=None, duration=60)

    async def download_section(self, url, start, end, dest, on_progress):
        self.sections.append((start, end))
        dst = dest.with_suffix(".mkv")  # the format's own extension, like yt-dlp
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-ss", str(start), "-t", str(end - start),
             "-i", str(self.remote), "-c:v", "libx264", "-c:a", "aac", str(dst)],
            check=True,
        )  # fmt: skip
        return dst

    async def download(self, *args):
        raise AssertionError("transcript-first never downloads the whole video")


async def noop(_):
    pass


@pytest.fixture
async def world(sqlite_sessionmaker, tmp_path):
    executor = ThreadPoolExecutor(4)
    storage = LocalFsStorageAdapter(tmp_path / "data", executor)
    remote = make_video(tmp_path / "remote.mp4", 640, 360, seconds=60)
    repos = {
        "videos": PostgresVideoRepository(sqlite_sessionmaker),
        "clips": PostgresClipRepository(sqlite_sessionmaker),
        "assets": SqlMediaAssetRepository(sqlite_sessionmaker),
    }
    media = FfmpegMediaAdapter(asyncio.Semaphore(2), executor)

    def service(captions: str | None) -> tuple[TranscriptFirstService, LocalPlatform]:
        platform = LocalPlatform(remote, captions)
        return (
            TranscriptFirstService(
                **repos, storage=storage, downloader=platform, media=media, pad_seconds=5
            ),
            platform,
        )

    yield repos, storage, service
    executor.shutdown()


async def _video(repos) -> Video:
    video = Video(title="https://example.com/v", source_url="https://example.com/v")
    await repos["videos"].add(video)
    return video


async def test_captions_mean_no_download_before_the_clips_are_known(world):
    repos, storage, service = world
    svc, platform = service(CAPTIONS)
    video = await _video(repos)

    route = await svc.probe(Job(type=JobType.PROBE, video_id=video.id), noop)

    assert route is JobType.ANALYZE
    stored = await repos["videos"].get(video.id)
    assert (stored.title, stored.duration, stored.footage) == (
        "Remote talk",
        60,
        VideoFootage.SEGMENTS,
    )
    assert stored.width is None  # nothing downloaded yet
    transcript = json.loads(await storage.read_text(video.id, VideoFile.TRANSCRIPT))
    assert transcript["segments"][0]["text"] == "word0 again."
    assert json.loads(await storage.read_text(video.id, VideoFile.SPEECH))["duration"] == 60
    assert storage.path(video.id, VideoFile.THUMBNAIL).is_file()
    assert not list(storage.video_dir(video.id).glob("thumbnail.src"))
    assert platform.sections == [] and platform.audio_downloads == 0


async def test_no_captions_means_audio_only(world):
    repos, storage, service = world
    svc, platform = service(None)
    video = await _video(repos)

    assert await svc.probe(Job(type=JobType.PROBE, video_id=video.id), noop) is JobType.INGEST_AUDIO
    await svc.ingest_audio(Job(type=JobType.INGEST_AUDIO, video_id=video.id), noop)

    assert platform.audio_downloads == 1
    assert storage.path(video.id, VideoFile.AUDIO).stat().st_size > 1_000_000  # 60 s, 16 kHz
    assert json.loads(await storage.read_text(video.id, VideoFile.PEAKS))["per_second"] == 20
    assert storage.raw_audio_path(video.id) is None
    assert JobType.INGEST_AUDIO.next_stage is JobType.VAD


@pytest.mark.parametrize("captions", [CAPTIONS, None])
async def test_an_edit_from_a_link_downloads_the_whole_video(world, captions):
    """A standalone edit reuses the platform's captions when there are any (no STT), and
    always downloads the whole video, never segments or audio only."""
    repos, storage, service = world
    svc, platform = service(captions)
    video = Video(title="u", source_url="https://example.com/v", kind=VideoKind.EDIT)
    await repos["videos"].add(video)

    route = await svc.probe(Job(type=JobType.PROBE, video_id=video.id), noop)

    assert route is JobType.INGEST
    stored = await repos["videos"].get(video.id)
    assert stored.footage is VideoFootage.FULL
    assert storage.path(video.id, VideoFile.TRANSCRIPT).is_file() == (captions is not None)
    assert platform.audio_downloads == 0 and platform.sections == []


async def test_fetch_downloads_only_around_the_clips_then_extends(world):
    repos, storage, service = world
    svc, platform = service(CAPTIONS)
    video = await _video(repos)
    video.footage, video.duration = VideoFootage.SEGMENTS, 60
    await repos["videos"].save(video)
    clips = [make_clip(video, 10, 90), make_clip(video, 14, 50)]  # 10..30 and 14..34
    await repos["clips"].replace_for_video(video.id, clips)

    await svc.fetch_segments(Job(type=JobType.FETCH_SEGMENTS, video_id=video.id), noop)

    # Padded by 5 s and merged into one stretch; never the whole minute.
    assert platform.sections == [(5, 39)]
    (segment,) = await repos["assets"].list_for_video(video.id, MediaKind.SEGMENT)
    assert segment.source_start == 5
    assert segment.source_end == pytest.approx(39, abs=0.1)
    path = storage.data_path(segment.file)
    assert path.is_file() and path.with_suffix(".wav").is_file()
    assert not list(path.parent.glob("*-raw*")) and not list(path.parent.glob("*.partial*"))
    stored = await repos["videos"].get(video.id)
    assert (stored.width, stored.height) == (640, 360)
    assert storage.path(video.id, VideoFile.THUMBNAIL).is_file()

    footage = FootageResolver(repos["assets"], storage)
    found = await footage.locate(stored, 12, 20)
    assert (found.video, found.offset) == (path, 5)
    with pytest.raises(FootageMissingException):
        await footage.locate(stored, 45, 50)

    # Running again fetches nothing; an extend fetches just what was asked.
    await svc.fetch_segments(Job(type=JobType.FETCH_SEGMENTS, video_id=video.id), noop)
    job = Job(type=JobType.FETCH_SEGMENTS, video_id=video.id, payload={"spans": [[44, 52]]})
    await svc.fetch_segments(job, noop)
    assert platform.sections == [(5, 39), (44, 52)]


async def test_fetch_hands_clips_on_best_first(world):
    repos, storage, service = world
    svc, platform = service(CAPTIONS)
    exported = []

    class Exports:
        async def request_export(self, clip_id, outbox_rank=None):
            exported.append((clip_id, outbox_rank))

    svc._exports = Exports()
    video = await _video(repos)
    video.footage, video.duration = VideoFootage.SEGMENTS, 60
    await repos["videos"].save(video)
    worse, better = make_clip(video, 10, 40), make_clip(video, 30, 80)
    await repos["clips"].replace_for_video(video.id, [worse, better])

    await svc.fetch_segments(Job(type=JobType.FETCH_SEGMENTS, video_id=video.id), noop)
    assert exported == [(better.id, 1), (worse.id, 2)]

    exported.clear()  # an extend never re-exports
    job = Job(type=JobType.FETCH_SEGMENTS, video_id=video.id, payload={"spans": [[0, 3]]})
    await svc.fetch_segments(job, noop)
    assert exported == []
