from concurrent.futures import ThreadPoolExecutor

import pytest

from sectra.adapters.output.storage.local_fs_storage_adapter import LocalFsStorageAdapter
from sectra.application.services.edit_project_service import EditProjectService, frame_for
from sectra.domain.enums.aspect_ratio_enum import AspectRatio
from sectra.domain.enums.caption_style_enum import CaptionStyle
from sectra.domain.enums.job_type_enum import JobType
from sectra.domain.enums.video_file_enum import VideoFile
from sectra.domain.enums.video_kind_enum import VideoKind
from sectra.domain.models.job import Job
from sectra.domain.models.video import Video
from sectra.domain.services.clip_project import project_of
from tests.unit.fakes import Fakes
from tests.unit.test_highlight_analysis_service import InMemoryClipRepository
from tests.unit.transcript_builders import seg, transcript


@pytest.fixture
def storage(tmp_path):
    executor = ThreadPoolExecutor(2)
    yield LocalFsStorageAdapter(tmp_path / "data", executor, characters_dir=tmp_path / "chars")
    executor.shutdown()


async def noop(fraction):
    pass


async def setup(storage, kind=VideoKind.EDIT, width=1920, height=1080):
    fakes, clips = Fakes(), InMemoryClipRepository()
    video = Video(title="holiday", kind=kind, duration=30.0, width=width, height=height)
    await fakes.videos.add(video)
    prepared = []

    async def prepare(job, report):
        prepared.append(job.id)

    service = EditProjectService(fakes.videos, clips, storage)
    handler = service.after_prepare(prepare)
    return video, clips, service, handler, prepared


@pytest.mark.parametrize(
    ("width", "height", "aspect"),
    [
        (1920, 1080, AspectRatio.LANDSCAPE),
        (1080, 1920, AspectRatio.VERTICAL),
        (1440, 1080, AspectRatio.STANDARD),
        (1000, 1000, AspectRatio.SQUARE),
        (2560, 1080, AspectRatio.LANDSCAPE),
        (None, None, AspectRatio.VERTICAL),
    ],
)
def test_frame_follows_the_videos_shape(width, height, aspect):
    assert frame_for(width, height) is aspect


async def test_prepare_makes_one_whole_video_project_for_an_edit(storage):
    video, clips, _, handler, prepared = await setup(storage)
    job = Job(type=JobType.PREPARE, video_id=video.id)
    await handler(job, noop)
    await handler(job, noop)  # replayed: still one project

    assert prepared == [job.id, job.id]
    [clip] = clips.by_video[video.id]
    assert (clip.start, clip.end) == (0.0, 30.0)
    assert clip.edl.aspect is AspectRatio.LANDSCAPE
    assert clip.edl.captions.style is CaptionStyle.NONE
    timeline = project_of(clip)
    assert timeline.aspect is AspectRatio.LANDSCAPE
    [item] = timeline.main.items
    assert (item.source_in, item.source_out) == (0.0, 30.0)


async def test_prepare_leaves_clipper_sources_alone(storage):
    video, clips, _, handler, _ = await setup(storage, kind=VideoKind.SOURCE)
    await handler(Job(type=JobType.PREPARE, video_id=video.id), noop)
    assert clips.by_video == {}


async def test_transcript_words_fill_an_untouched_project(storage):
    video, clips, service, handler, _ = await setup(storage)
    await handler(Job(type=JobType.PREPARE, video_id=video.id), noop)
    words = transcript([seg(0, 1, 2, "hello"), seg(1, 3, 4, "there")])
    storage.video_dir(video.id)
    await storage.write_text(video.id, VideoFile.TRANSCRIPT, words.model_dump_json())

    await service.add_words(Job(type=JobType.ANALYZE, video_id=video.id), noop)

    [clip] = clips.by_video[video.id]
    assert [w.text for w in clip.edl.captions.words] == ["hello", "there"]
    assert clip.edl.captions.style is CaptionStyle.NONE  # still off until turned on


async def test_transcript_words_reach_an_edited_project_without_losing_the_edit(storage):
    video, clips, service, handler, _ = await setup(storage)
    await handler(Job(type=JobType.PREPARE, video_id=video.id), noop)
    [clip] = clips.by_video[video.id]
    edited = project_of(clip)
    edited.main.items[0].source_out = 3.5  # trimmed in the Studio meanwhile
    assert await clips.save_timeline(clip.id, edited, clip.version) == 2
    words = transcript([seg(0, 1, 2, "hello"), seg(1, 3, 4, "cut"), seg(2, 9, 10, "x")])
    storage.video_dir(video.id)
    await storage.write_text(video.id, VideoFile.TRANSCRIPT, words.model_dump_json())

    await service.add_words(Job(type=JobType.ANALYZE, video_id=video.id), noop)

    [clip] = clips.by_video[video.id]
    assert clip.version == 3
    [item] = clip.timeline.main.items
    assert item.source_out == 3.5
    assert [w.text for w in item.words] == ["hello"]


async def test_prepare_skips_transcription_when_the_link_had_captions(storage):
    video, clips, _, handler, _ = await setup(storage)
    storage.video_dir(video.id)
    await storage.write_text(video.id, VideoFile.TRANSCRIPT, transcript([]).model_dump_json())

    route = await handler(Job(type=JobType.PREPARE, video_id=video.id), noop)

    assert route is JobType.ANALYZE
    assert len(clips.by_video[video.id]) == 1


async def test_prepare_goes_on_to_transcription_without_captions(storage):
    video, _, _, handler, _ = await setup(storage)
    assert await handler(Job(type=JobType.PREPARE, video_id=video.id), noop) is None
