"""Output port for persisting jobs."""

from typing import Protocol
from uuid import UUID

from sectra.domain.enums.job_type_enum import JobType
from sectra.domain.models.job import Job


class JobRepository(Protocol):
    async def add(self, job: Job) -> None:
        """Insert a new job."""
        ...

    async def get(self, job_id: UUID) -> Job | None:
        """Return the job, or ``None`` when it does not exist."""
        ...

    async def save(self, job: Job) -> None:
        """Persist every mutable field of an existing job (status, progress, error, attempts)."""
        ...

    async def latest_for_videos(self, video_ids: list[UUID]) -> dict[UUID, Job]:
        """Most recently created job per video, for the videos that have one."""
        ...

    async def list_by_type(self, job_type: JobType, limit: int = 100) -> list[Job]:
        """The newest jobs of ``job_type``, newest first."""
        ...

    async def list_for_clip(self, clip_id: UUID, job_type: JobType) -> list[Job]:
        """The clip's jobs of ``job_type``, newest first."""
        ...

    async def list_unfinished(self) -> list[Job]:
        """Queued and running jobs, oldest first (re-queued when an in-process engine
        restarts: they were lost with its memory queue)."""
        ...
