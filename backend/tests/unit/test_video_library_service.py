from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from sectra.adapters.output.storage.local_fs_storage_adapter import LocalFsStorageAdapter
from sectra.application.services.video_library_service import VideoLibraryService
from sectra.domain.enums.job_type_enum import JobType
from sectra.domain.enums.video_file_enum import VideoFile
from sectra.domain.enums.video_kind_enum import VideoKind
from sectra.domain.enums.video_status_enum import VideoStatus
from sectra.domain.exceptions import AppValidationException, NotFoundException
from sectra.domain.models.video import Video
from tests.unit.fakes import Fakes


@pytest.fixture
def fakes():
    return Fakes()


@pytest.fixture
def storage(tmp_path):
    with ThreadPoolExecutor(2) as executor:
        yield LocalFsStorageAdapter(tmp_path, executor)


@pytest.fixture
def library(fakes, storage):
    return VideoLibraryService(
        videos=fakes.videos, jobs=fakes.jobs, storage=storage, scheduler=fakes.scheduler
    )


async def chunks(*parts: bytes):
    for part in parts:
        yield part


async def test_add_from_url_queues_ingest(fakes, library):
    video = await library.add_from_url("https://youtu.be/abc")

    assert fakes.videos.videos[video.id].source_url == "https://youtu.be/abc"
    [job] = fakes.queue.enqueued
    assert (job.type, job.video_id) == (JobType.INGEST, video.id)


async def test_upload_is_stored_and_skips_to_normalize(fakes, library, storage):
    video = await library.add_upload("My Talk.MOV", chunks(b"abc", b"def"))

    assert video.title == "My Talk"
    raw = storage.raw_path(video.id)
    assert raw.name == "raw.mov"
    assert raw.read_bytes() == b"abcdef"
    [job] = fakes.queue.enqueued
    assert (job.type, job.video_id) == (JobType.NORMALIZE, video.id)


async def test_upload_rejects_unknown_extension(fakes, library):
    with pytest.raises(AppValidationException):
        await library.add_upload("notes.txt", chunks(b"x"))
    assert fakes.videos.videos == {}


async def test_failed_upload_leaves_nothing_behind(fakes, library, tmp_path):
    async def broken():
        yield b"abc"
        raise ConnectionError("client went away")

    with pytest.raises(ConnectionError):
        await library.add_upload("talk.mp4", broken())
    assert fakes.videos.videos == {}
    assert list((tmp_path / "videos").iterdir()) == []


async def test_list_pairs_videos_with_their_latest_job(library):
    first = await library.add_from_url("https://a.example/1")
    second = await library.add_upload("b.mp4", chunks(b"x"))

    listed = await library.list()

    # Pairs only: both videos can share a created_at on a coarse (Windows) clock, so
    # their newest-first order is a tie here.
    assert {v.id: j.type for v, j in listed} == {
        second.id: JobType.NORMALIZE,
        first.id: JobType.INGEST,
    }


async def test_delete_removes_video_and_files(fakes, library, storage):
    video = await library.add_upload("talk.mp4", chunks(b"x"))

    await library.delete(video.id)

    assert video.id not in fakes.videos.videos
    assert not (storage.path(video.id, VideoFile.SOURCE)).parent.exists()


async def test_media_path_requires_existing_file(library):
    video = await library.add_from_url("https://a.example/1")
    with pytest.raises(NotFoundException):
        await library.media_path(video.id, VideoFile.THUMBNAIL)
    with pytest.raises(NotFoundException):
        await library.media_path(uuid4(), VideoFile.THUMBNAIL)


async def test_find_clips_again_queues_analysis_for_a_transcribed_video(fakes, library, storage):
    video = Video(title="talk", status=VideoStatus.READY, duration=60)
    await fakes.videos.add(video)
    with pytest.raises(AppValidationException, match="no transcript"):
        await library.find_clips_again(video.id)

    storage.video_dir(video.id)
    storage.path(video.id, VideoFile.TRANSCRIPT).write_text("{}")
    job = await library.find_clips_again(video.id)

    assert (job.type, job.video_id) == (JobType.ANALYZE, video.id)
    assert fakes.videos.videos[video.id].status is VideoStatus.PROCESSING
    with pytest.raises(AppValidationException, match="still being processed"):
        await library.find_clips_again(video.id)


async def test_transcript_first_urls_start_with_a_probe(fakes, storage):
    library = VideoLibraryService(
        videos=fakes.videos,
        jobs=fakes.jobs,
        storage=storage,
        scheduler=fakes.scheduler,
        transcript_first=True,
    )
    video = await library.add_from_url("https://youtu.be/abc")
    [job] = fakes.queue.enqueued
    assert (job.type, job.video_id) == (JobType.PROBE, video.id)


async def test_segmented_videos_report_their_footage_and_fetch_more(fakes, storage):
    from uuid import uuid4

    from sectra.application.services.footage import FootageResolver
    from sectra.domain.enums.video_footage_enum import VideoFootage
    from sectra.domain.exceptions import AppValidationException, FootageMissingException
    from sectra.domain.models.media_asset import MediaAsset, MediaKind
    from sectra.domain.models.video import Video

    class Assets:
        def __init__(self):
            self.items = []

        async def list_for_video(self, video_id, kind=None):
            return [a for a in self.items if a.video_id == video_id]

    assets = Assets()
    library = VideoLibraryService(
        videos=fakes.videos,
        jobs=fakes.jobs,
        storage=storage,
        scheduler=fakes.scheduler,
        footage=FootageResolver(assets, storage),
    )
    video = Video(title="t", source_url="https://x", duration=600, footage=VideoFootage.SEGMENTS)
    await fakes.videos.add(video)
    seg_id = uuid4()
    path = storage.segment_path(video.id, seg_id)
    path.write_bytes(b"mp4")
    assets.items.append(
        MediaAsset(
            id=seg_id,
            kind=MediaKind.SEGMENT,
            video_id=video.id,
            file=storage.relative(path),
            source_start=100,
            source_end=160,
            duration=60,
        )
    )

    found = await library.footage(video.id, 110, 150)
    assert (found.segment.id, found.offset) == (seg_id, 100)
    assert await library.segment_path(video.id, seg_id) == path
    with pytest.raises(FootageMissingException):
        await library.footage(video.id, 150, 200)

    job = await library.fetch_footage(video.id, 590, 700)  # clamped to the video
    assert job.type is JobType.FETCH_SEGMENTS and job.payload == {"spans": [[590, 600]]}
    full = Video(title="u")
    await fakes.videos.add(full)
    with pytest.raises(AppValidationException):
        await library.fetch_footage(full.id, 0, 10)


async def test_upload_for_the_editor_is_a_standalone_edit(library):
    video = await library.add_upload("Trip.mp4", chunks(b"x"), "ignored", VideoKind.EDIT)
    assert video.kind is VideoKind.EDIT
    assert video.clip_prompt == ""
    with pytest.raises(AppValidationException, match="no clips to find"):
        await library.find_clips_again(video.id)
