from concurrent.futures import ThreadPoolExecutor

import pytest

from sectra.adapters.output.storage.local_fs_storage_adapter import LocalFsStorageAdapter
from sectra.application.services.clip_tracking_service import ClipTrackingService
from sectra.domain.enums.job_status_enum import JobStatus
from sectra.domain.enums.job_type_enum import JobType
from sectra.domain.exceptions import MediaProcessingException, NotFoundException
from sectra.domain.models.face_track import FaceTrack
from sectra.domain.models.speech import TimeSpan
from sectra.domain.models.video import Video
from tests.unit.fakes import Fakes
from tests.unit.test_highlight_analysis_service import InMemoryClipRepository
from tests.unit.test_postgres_clip_repository import make_clip


class FakeTracker:
    def __init__(self, tracks):
        self.tracks = tracks
        self.calls = []

    async def track(self, source, audio, span, source_size, on_progress):
        self.calls.append((source.name, audio.name, span, source_size))
        await on_progress(1.0)
        return self.tracks


@pytest.fixture
def storage(tmp_path):
    with ThreadPoolExecutor(2) as executor:
        yield LocalFsStorageAdapter(tmp_path, executor)


@pytest.fixture
async def setup(storage):
    fakes = Fakes()
    video = Video(title="talk", duration=200, width=1920, height=1080)
    await fakes.videos.add(video)
    clip = make_clip(video, start=50, score=90)  # ranges 50-70
    clips = InMemoryClipRepository()
    await clips.replace_for_video(video.id, [clip])

    def service(tracks=()):
        return ClipTrackingService(
            clips=clips,
            videos=fakes.videos,
            jobs=fakes.jobs,
            storage=storage,
            scheduler=fakes.scheduler,
            tracker=FakeTracker(list(tracks)),
            min_shot_seconds=1,
        )

    return fakes, clip, service


async def test_request_queues_a_padded_span_and_reuses_a_covering_job(setup):
    fakes, clip, service = setup
    job = await service().request_tracking(clip.id)

    assert job.type is JobType.TRACK and job.clip_id == clip.id
    assert TimeSpan.model_validate(job.payload["span"]) == TimeSpan(start=48, end=72)
    assert [j.id for j in fakes.queue.enqueued] == [job.id]
    # Asking again (e.g. ticking twice, or reopening the clip) reuses it.
    assert (await service().request_tracking(clip.id)).id == job.id


async def test_failed_job_is_not_reused(setup):
    fakes, clip, service = setup
    job = await service().request_tracking(clip.id)
    failed = job.model_copy(update={"status": JobStatus.FAILED})
    await fakes.jobs.save(failed)
    assert (await service().request_tracking(clip.id)).id != job.id


async def test_stage_writes_shots_that_the_result_endpoint_reads(setup):
    fakes, clip, service = setup
    job = await service().request_tracking(clip.id)
    face = FaceTrack(id=3, first_frame=0, centres=[(0.3, 0.4)] * 50, scores=[1.0] * 50)
    worker = service([face])

    async def progress(_):
        pass

    await worker(job, progress)
    await fakes.jobs.save(job.model_copy(update={"status": JobStatus.SUCCEEDED}))
    result = await service().tracking_result(job.id)

    assert result.span == TimeSpan(start=48, end=72)
    assert [(s.start, s.face, s.x, s.y) for s in result.shots] == [(48, 0, 0.3, 0.4)]
    assert worker._tracker.calls == [
        ("source.mp4", "audio.wav", TimeSpan(start=48, end=72), (1920, 1080))
    ]


async def test_no_faces_fails_the_job(setup):
    _, clip, service = setup
    job = await service().request_tracking(clip.id)

    async def progress(_):
        pass

    with pytest.raises(MediaProcessingException, match="No faces"):
        await service([])(job, progress)


async def test_unfinished_result_is_not_found(setup):
    _, clip, service = setup
    job = await service().request_tracking(clip.id)
    with pytest.raises(NotFoundException):
        await service().tracking_result(job.id)


class RecordingExports:
    def __init__(self):
        self.calls = []

    async def request_export(self, clip_id, outbox_rank=None):
        self.calls.append((clip_id, outbox_rank))


async def auto_setup(storage, tracks):
    fakes = Fakes()
    video = Video(title="talk", duration=200, width=1920, height=1080)
    await fakes.videos.add(video)
    clip = make_clip(video, start=50, score=90)
    clips = InMemoryClipRepository()
    await clips.replace_for_video(video.id, [clip])
    exports = RecordingExports()
    service = ClipTrackingService(
        clips=clips,
        videos=fakes.videos,
        jobs=fakes.jobs,
        storage=storage,
        scheduler=fakes.scheduler,
        tracker=FakeTracker(list(tracks)),
        min_shot_seconds=1,
        exports=exports,
    )
    return clips, clip, service, exports


async def no_progress(_):
    pass


async def test_auto_tracking_applies_the_shots_then_exports_at_its_rank(storage):
    face = FaceTrack(id=3, first_frame=0, centres=[(0.3, 0.4)] * 50, scores=[1.0] * 50)
    clips, clip, service, exports = await auto_setup(storage, [face])
    covering = await service.request_tracking(clip.id)

    job = await service.request_tracking(clip.id, auto_rank=7)
    assert job.id != covering.id and job.payload["auto_rank"] == 7  # never reused

    await service(job, no_progress)

    tracked = await clips.get(clip.id)
    assert tracked.edl.tracking is not None and tracked.edl.tracking.enabled
    assert tracked.edl.tracking.span == TimeSpan(start=48, end=72)
    assert exports.calls == [(clip.id, 7)]


async def test_auto_tracking_without_faces_still_exports_centre_cropped(storage):
    clips, clip, service, exports = await auto_setup(storage, [])
    job = await service.request_tracking(clip.id, auto_rank=2)

    await service(job, no_progress)  # no "No faces found" failure

    assert (await clips.get(clip.id)).edl.tracking is None
    assert exports.calls == [(clip.id, 2)]


async def test_a_segmented_video_is_tracked_from_its_segment_in_source_time(storage):
    from uuid import uuid4

    from sectra.application.services.footage import FootageResolver
    from sectra.domain.enums.video_footage_enum import VideoFootage
    from sectra.domain.models.media_asset import MediaAsset, MediaKind

    class Assets:
        def __init__(self, items):
            self.items = items

        async def list_for_video(self, video_id, kind=None):
            return self.items

    fakes = Fakes()
    video = Video(
        title="talk", duration=3600, width=1920, height=1080, footage=VideoFootage.SEGMENTS
    )
    await fakes.videos.add(video)
    clip = make_clip(video, start=1050, score=90)  # 1050-1070
    clips = InMemoryClipRepository()
    await clips.replace_for_video(video.id, [clip])
    segment_id = uuid4()
    segment = MediaAsset(
        id=segment_id,
        kind=MediaKind.SEGMENT,
        video_id=video.id,
        file=storage.relative(storage.segment_path(video.id, segment_id)),
        source_start=1030,
        source_end=1090,
        duration=60,
    )
    face = FaceTrack(id=1, first_frame=0, centres=[(0.3, 0.4)] * 50, scores=[1.0] * 50)
    tracker = FakeTracker([face])
    svc = ClipTrackingService(
        clips=clips,
        videos=fakes.videos,
        jobs=fakes.jobs,
        storage=storage,
        scheduler=fakes.scheduler,
        tracker=tracker,
        min_shot_seconds=1,
        footage=FootageResolver(Assets([segment]), storage),
    )
    job = await svc.request_tracking(clip.id)

    async def progress(_):
        pass

    tracking = await svc._track(job, progress)
    # The tracker reads the segment 18 s in; the shots come back in source time.
    assert tracker.calls == [
        (f"{segment_id}.mp4", f"{segment_id}.wav", TimeSpan(start=18, end=42), (1920, 1080))
    ]
    assert tracking.span == TimeSpan(start=1048, end=1072)
    assert tracking.shots[0].start == 1048
