import pytest

from sectra.application.services.ping_service import PingService
from sectra.application.services.pipeline_dispatcher import PipelineDispatcher
from sectra.domain.enums.job_status_enum import JobStatus
from sectra.domain.enums.job_type_enum import JobType
from sectra.domain.enums.video_status_enum import VideoStatus
from sectra.domain.models.job import Job
from sectra.domain.models.video import Video
from tests.unit.fakes import Fakes


@pytest.fixture
def fakes():
    return Fakes()


def dispatcher(fakes, handlers, max_attempts=3):
    return PipelineDispatcher(
        jobs=fakes.jobs,
        videos=fakes.videos,
        scheduler=fakes.scheduler,
        progress=fakes.progress,
        handlers=handlers,
        max_attempts=max_attempts,
    )


async def noop(job, report):
    pass


async def test_successful_job_reports_progress_and_succeeds(fakes):
    job = Job(type=JobType.PING, payload={"steps": 4})
    await fakes.jobs.add(job)

    await dispatcher(fakes, {JobType.PING: PingService(step_delay=0)}).run_job(job.id)

    stored = fakes.jobs.jobs[job.id]
    assert stored.status is JobStatus.SUCCEEDED
    assert stored.progress == 1.0
    assert stored.attempts == 1
    events = fakes.progress.events
    assert [e.status for e in events] == [JobStatus.RUNNING] * 5 + [JobStatus.SUCCEEDED]
    assert [e.progress for e in events[1:5]] == [0.25, 0.5, 0.75, 1.0]


async def test_success_queues_the_next_stage_for_the_video(fakes):
    video = Video(title="talk")
    await fakes.videos.add(video)
    job = Job(type=JobType.INGEST, video_id=video.id)
    await fakes.jobs.add(job)

    await dispatcher(fakes, {JobType.INGEST: noop}).run_job(job.id)

    [queued] = fakes.queue.enqueued
    assert (queued.type, queued.video_id) == (JobType.NORMALIZE, video.id)
    assert fakes.videos.videos[video.id].status is VideoStatus.PROCESSING


async def test_last_stage_marks_video_ready(fakes):
    video = Video(title="talk")
    await fakes.videos.add(video)
    job = Job(type=JobType.ANALYZE, video_id=video.id)
    await fakes.jobs.add(job)

    await dispatcher(fakes, {JobType.ANALYZE: noop}).run_job(job.id)

    assert fakes.queue.enqueued == []
    assert fakes.videos.videos[video.id].status is VideoStatus.READY


async def test_handler_exception_fails_job_and_video_without_raising(fakes):
    async def boom(job, report):
        raise RuntimeError("ffmpeg exploded")

    video = Video(title="talk")
    await fakes.videos.add(video)
    job = Job(type=JobType.NORMALIZE, video_id=video.id)
    await fakes.jobs.add(job)

    await dispatcher(fakes, {JobType.NORMALIZE: boom}).run_job(job.id)

    stored = fakes.jobs.jobs[job.id]
    assert stored.status is JobStatus.FAILED
    assert stored.error == "ffmpeg exploded"
    assert fakes.videos.videos[video.id].status is VideoStatus.FAILED
    assert fakes.queue.enqueued == []


async def test_redelivered_finished_job_is_not_rerun(fakes):
    calls = []

    async def handler(job, report):
        calls.append(job.id)

    job = Job(type=JobType.PING, status=JobStatus.SUCCEEDED)
    await fakes.jobs.add(job)

    await dispatcher(fakes, {JobType.PING: handler}).run_job(job.id)

    assert calls == []
    assert fakes.progress.events == []


async def test_job_that_keeps_crashing_the_worker_gives_up(fakes):
    calls = []

    async def handler(job, report):
        calls.append(job.id)

    # Two earlier deliveries never finished (worker died while RUNNING).
    job = Job(type=JobType.PING, status=JobStatus.RUNNING, attempts=2)
    await fakes.jobs.add(job)

    await dispatcher(fakes, {JobType.PING: handler}, max_attempts=2).run_job(job.id)

    stored = fakes.jobs.jobs[job.id]
    assert calls == []
    assert stored.status is JobStatus.FAILED
    assert stored.error == "Gave up after 2 attempts"


async def test_unknown_job_is_ignored(fakes):
    job = Job(type=JobType.PING)
    await dispatcher(fakes, {JobType.PING: PingService(step_delay=0)}).run_job(job.id)
    assert fakes.progress.events == []


def chaining(fakes, handlers):
    return PipelineDispatcher(
        jobs=fakes.jobs,
        videos=fakes.videos,
        scheduler=fakes.scheduler,
        progress=fakes.progress,
        handlers=handlers,
        max_attempts=3,
        inline_streams=frozenset({JobType.ANALYZE.stream}),
    )


async def test_inline_stream_runs_every_stage_of_the_video_in_one_call(fakes):
    ran = []

    async def record(job, report):
        ran.append(job.type)

    stages = [JobType.NORMALIZE, JobType.PREPARE, JobType.VAD, JobType.TRANSCRIBE, JobType.ANALYZE]
    video = Video(title="talk")
    await fakes.videos.add(video)
    job = Job(type=JobType.NORMALIZE, video_id=video.id)
    await fakes.jobs.add(job)

    await chaining(fakes, dict.fromkeys(stages, record)).run_job(job.id)

    assert ran == stages
    assert fakes.videos.videos[video.id].status is VideoStatus.READY
    # Each next stage was still queued (crash recovery); its late message is a no-op.
    assert [q.type for q in fakes.queue.enqueued] == stages[1:]
    for queued in fakes.queue.enqueued:
        assert fakes.jobs.jobs[queued.id].status is JobStatus.SUCCEEDED
        await chaining(fakes, dict.fromkeys(stages, record)).run_job(queued.id)
    assert ran == stages


async def test_inline_chain_stops_at_a_failed_stage(fakes):
    async def boom(job, report):
        raise RuntimeError("no speech")

    video = Video(title="talk")
    await fakes.videos.add(video)
    job = Job(type=JobType.PREPARE, video_id=video.id)
    await fakes.jobs.add(job)

    await chaining(fakes, {JobType.PREPARE: noop, JobType.VAD: boom}).run_job(job.id)

    [vad] = fakes.queue.enqueued
    assert fakes.jobs.jobs[vad.id].status is JobStatus.FAILED
    assert fakes.videos.videos[video.id].status is VideoStatus.FAILED


async def test_download_hands_the_video_to_the_analysis_queue_without_running_it(fakes):
    video = Video(title="talk")
    await fakes.videos.add(video)
    job = Job(type=JobType.INGEST, video_id=video.id)
    await fakes.jobs.add(job)

    async def unexpected(job, report):
        raise AssertionError("ran inline")

    await chaining(fakes, {JobType.INGEST: noop, JobType.NORMALIZE: unexpected}).run_job(job.id)

    [queued] = fakes.queue.enqueued
    assert fakes.jobs.jobs[queued.id].status is JobStatus.QUEUED


def test_downloads_have_their_own_stream():
    assert JobType.INGEST.stream != JobType.NORMALIZE.stream
    assert {JobType[s].stream for s in ("NORMALIZE", "PREPARE", "VAD", "TRANSCRIBE")} == {
        JobType.ANALYZE.stream
    }


class _Storage:
    def __init__(self):
        self.deleted = []

    async def delete_video(self, video_id):
        self.deleted.append(video_id)


async def test_deleting_the_video_stops_its_running_job_and_removes_its_files(fakes):
    import asyncio

    video = Video(title="story", source_url=None)
    await fakes.videos.add(video)
    job = Job(type=JobType.NARRATE, video_id=video.id)
    await fakes.jobs.add(job)
    started, cancelled = asyncio.Event(), asyncio.Event()

    async def slow(job, report):
        started.set()
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    storage = _Storage()
    runner = PipelineDispatcher(
        jobs=fakes.jobs,
        videos=fakes.videos,
        scheduler=fakes.scheduler,
        progress=fakes.progress,
        handlers={JobType.NARRATE: slow},
        max_attempts=3,
        storage=storage,
        cancel_poll_seconds=0.01,
    )
    run = asyncio.create_task(runner.run_job(job.id))
    await asyncio.wait_for(started.wait(), timeout=2)
    # What the API's delete does: the video row goes, and its jobs with it (cascade).
    await fakes.videos.delete(video.id)
    del fakes.jobs.jobs[job.id]

    await asyncio.wait_for(run, timeout=2)

    assert cancelled.is_set()
    assert storage.deleted == [video.id]
    assert fakes.queue.enqueued == []


async def test_a_failing_handler_still_fails_with_the_cancel_watch(fakes):
    job = Job(type=JobType.PING)
    await fakes.jobs.add(job)

    async def boom(job, report):
        raise RuntimeError("bad")

    await dispatcher(fakes, {JobType.PING: boom}).run_job(job.id)

    assert fakes.jobs.jobs[job.id].status is JobStatus.FAILED
    assert fakes.jobs.jobs[job.id].error == "bad"


async def test_an_export_of_a_deleted_video_is_stopped_and_closed(fakes):
    import asyncio

    video = Video(title="v", source_url=None)
    await fakes.videos.add(video)
    job = Job(type=JobType.EXPORT, payload={"video_id": str(video.id)})
    await fakes.jobs.add(job)
    started = asyncio.Event()

    async def render(job, report):
        started.set()
        await asyncio.sleep(60)

    storage = _Storage()
    runner = PipelineDispatcher(
        jobs=fakes.jobs,
        videos=fakes.videos,
        scheduler=fakes.scheduler,
        progress=fakes.progress,
        handlers={JobType.EXPORT: render},
        max_attempts=3,
        storage=storage,
        cancel_poll_seconds=0.01,
    )
    run = asyncio.create_task(runner.run_job(job.id))
    await asyncio.wait_for(started.wait(), timeout=2)
    await fakes.videos.delete(video.id)  # clip jobs are not cascaded

    await asyncio.wait_for(run, timeout=2)

    stored = fakes.jobs.jobs[job.id]
    assert stored.status is JobStatus.FAILED
    assert stored.error == "The video was deleted"
    assert storage.deleted == [video.id]


async def test_a_queued_job_of_a_deleted_video_never_starts(fakes):
    import uuid

    ran = []

    async def handler(job, report):
        ran.append(job.id)

    job = Job(type=JobType.TRACK, payload={"video_id": str(uuid.uuid4())})
    await fakes.jobs.add(job)

    await dispatcher(fakes, {JobType.TRACK: handler}).run_job(job.id)

    assert ran == []
    assert fakes.jobs.jobs[job.id].status is JobStatus.FAILED


async def test_a_handler_can_choose_the_next_stage_or_stop(fakes):
    from sectra.application.services.pipeline_dispatcher import STOP

    video = Video(title="talk")
    await fakes.videos.add(video)
    probe = Job(type=JobType.PROBE, video_id=video.id)
    await fakes.jobs.add(probe)

    async def to_analyze(job, report):
        return JobType.ANALYZE

    await dispatcher(fakes, {JobType.PROBE: to_analyze}).run_job(probe.id)
    [queued] = fakes.queue.enqueued
    assert queued.type is JobType.ANALYZE

    async def stop(job, report):
        return STOP

    vad = Job(type=JobType.VAD, video_id=video.id)
    await fakes.jobs.add(vad)
    await dispatcher(fakes, {JobType.VAD: stop}).run_job(vad.id)
    assert len(fakes.queue.enqueued) == 1  # nothing new: TRANSCRIBE was skipped
    assert fakes.videos.videos[video.id].status is VideoStatus.READY
