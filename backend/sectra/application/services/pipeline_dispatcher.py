import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime
from uuid import UUID

from sectra.application.services.job_scheduler import JobScheduler
from sectra.domain.enums.job_status_enum import JobStatus
from sectra.domain.enums.job_type_enum import JobType
from sectra.domain.enums.video_status_enum import VideoStatus
from sectra.domain.models.job import Job, JobEvent
from sectra.ports.output.file_storage_port import FileStoragePort
from sectra.ports.output.job_repository import JobRepository
from sectra.ports.output.progress_port import ProgressPort
from sectra.ports.output.video_repository import VideoRepository

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[float], Awaitable[None]]
"""Reports a job's progress as a fraction in [0, 1]."""

StageHandler = Callable[[Job, ProgressCallback], Awaitable["JobType | Stop | None"]]


class Stop:
    """Returned by a stage handler to end the video's pipeline here (it becomes ready)."""


#: A handler returns a ``JobType`` to choose the next stage, ``STOP`` to end the
#: pipeline, or None for the type's usual ``next_stage``.
STOP = Stop()

#: How often a running job checks that its row still exists (deleting a video
#: cascades to its jobs, and that is how the worker learns to stop).
CANCEL_POLL_SECONDS = 3.0


class PipelineDispatcher:
    """Runs one job: picks the handler for its type, records the outcome, and on
    success queues the video's next stage.

    On a stream in ``inline_streams`` (consumed one job at a time) the next stage also
    runs right away in the same call, so a video goes through all of that stream's
    stages before the stream's next message is read. The next stage is still queued
    first, so a crash mid-chain resumes from it; when its message arrives after the
    inline run, the job is already terminal and is skipped.

    A job whose row disappears while it runs (its video was deleted) is cancelled, and
    whatever it wrote for the deleted video is removed."""

    def __init__(
        self,
        jobs: JobRepository,
        videos: VideoRepository,
        scheduler: JobScheduler,
        progress: ProgressPort,
        handlers: Mapping[JobType, StageHandler],
        max_attempts: int,
        inline_streams: frozenset[str] = frozenset(),
        storage: FileStoragePort | None = None,
        cancel_poll_seconds: float = CANCEL_POLL_SECONDS,
    ) -> None:
        self._jobs = jobs
        self._videos = videos
        self._scheduler = scheduler
        self._progress = progress
        self._handlers = handlers
        self._max_attempts = max_attempts
        self._inline_streams = inline_streams
        self._storage = storage
        self._cancel_poll = cancel_poll_seconds

    async def run_job(self, job_id: UUID) -> None:
        next_id: UUID | None = job_id
        while next_id is not None:
            next_id = await self._run_one(next_id)

    async def _run_one(self, job_id: UUID) -> UUID | None:
        """Runs the job; returns the next stage's job id when it should run inline."""
        job = await self._jobs.get(job_id)
        if job is None:
            logger.warning("Skipping unknown job %s", job_id)
            return None
        if job.status.is_terminal:
            # Redelivery of a job that already finished (crash between save and ack, or
            # the message of a stage that already ran inline).
            return None

        if not await self._owner_exists(job):
            await self._abandon(job)
            return None

        job.attempts += 1
        if job.attempts > self._max_attempts:
            await self._fail(job, f"Gave up after {self._max_attempts} attempts")
            return None

        job.status = JobStatus.RUNNING
        job.error = None
        await self._update(job)

        async def report(fraction: float) -> None:
            job.progress = min(max(fraction, 0.0), 1.0)
            await self._update(job)

        route: JobType | Stop | None = None
        try:
            finished, route = await self._run_unless_deleted(job, report)
            if not finished:
                logger.info("Job %s (%s): its video was deleted; stopped it", job.id, job.type)
                await self._abandon(job)
                return None
        except Exception as exc:
            logger.exception("Job %s (%s) failed", job.id, job.type)
            await self._fail(job, str(exc) or type(exc).__name__)
            return None

        # Advance the video before announcing success, so a UI refetch on the
        # event already sees the new state.
        inline: UUID | None = None
        if job.video_id:
            next_stage = job.type.next_stage if route is None else route
            if isinstance(next_stage, JobType):
                next_job = Job(type=next_stage, video_id=job.video_id)
                await self._scheduler.submit(next_job)
                if next_stage.stream == job.type.stream and job.type.stream in self._inline_streams:
                    inline = next_job.id
            else:
                await self._set_video_status(job.video_id, VideoStatus.READY)
        job.status = JobStatus.SUCCEEDED
        job.progress = 1.0
        await self._update(job)
        return inline

    async def _run_unless_deleted(
        self, job: Job, report: ProgressCallback
    ) -> tuple[bool, "JobType | Stop | None"]:
        """Runs the handler: (False, None) if the job's row vanished and it was stopped,
        else (True, the handler's choice of next stage)."""
        work = asyncio.create_task(self._handlers[job.type](job, report))
        try:
            while True:
                done, _ = await asyncio.wait({work}, timeout=self._cancel_poll)
                if done:
                    return True, work.result()  # re-raises the handler's exception
                if not await self._owner_exists(job):
                    work.cancel()
                    with contextlib.suppress(asyncio.CancelledError, Exception):
                        await work
                    return False, None
        except asyncio.CancelledError:
            # Shutdown: stop the handler too, and stay cancelled (the job is replayed).
            work.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await work
            raise

    async def _owner_exists(self, job: Job) -> bool:
        """False once the job's video is deleted. Stage jobs go with the video (cascade);
        clip jobs (export, tracking) only name it in their payload, so their row stays."""
        if await self._jobs.get(job.id) is None:
            return False
        video_id = _owner(job)
        return video_id is None or await self._videos.get(video_id) is not None

    async def _abandon(self, job: Job) -> None:
        """Clean up after a job whose video is gone: drop what it re-created on disk and
        close the job if its row survived."""
        video_id = _owner(job)
        if (
            self._storage is not None
            and video_id is not None
            and await self._videos.get(video_id) is None
        ):
            await self._storage.delete_video(video_id)
        if await self._jobs.get(job.id) is not None:
            job.status = JobStatus.FAILED
            job.error = "The video was deleted"
            await self._update(job)

    async def _fail(self, job: Job, error: str) -> None:
        if job.video_id:
            await self._set_video_status(job.video_id, VideoStatus.FAILED)
        job.status = JobStatus.FAILED
        job.error = error
        await self._update(job)

    async def _set_video_status(self, video_id: UUID, status: VideoStatus) -> None:
        video = await self._videos.get(video_id)
        if video is not None:  # deleted while the job ran
            video.status = status
            await self._videos.save(video)

    async def _update(self, job: Job) -> None:
        job.updated_at = datetime.now(UTC)
        await self._jobs.save(job)
        await self._progress.publish(JobEvent.from_job(job))


def _owner(job: Job) -> UUID | None:
    if job.video_id is not None:
        return job.video_id
    raw = job.payload.get("video_id")
    try:
        return UUID(str(raw)) if raw else None
    except ValueError:
        return None
