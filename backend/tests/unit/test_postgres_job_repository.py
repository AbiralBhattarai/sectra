from uuid import uuid4

from sectra.adapters.output.persistence.postgres_job_repository import PostgresJobRepository
from sectra.adapters.output.persistence.postgres_video_repository import PostgresVideoRepository
from sectra.domain.enums.job_status_enum import JobStatus
from sectra.domain.enums.job_type_enum import JobType
from sectra.domain.models.job import Job
from sectra.domain.models.video import Video


async def test_add_get_save_round_trip(db_sessionmaker):
    repo = PostgresJobRepository(db_sessionmaker)
    video = Video(title="talk")
    await PostgresVideoRepository(db_sessionmaker).add(video)
    job = Job(type=JobType.INGEST, video_id=video.id, payload={"steps": 2})

    await repo.add(job)
    loaded = await repo.get(job.id)
    assert loaded == job

    job.status, job.progress, job.error, job.attempts = JobStatus.FAILED, 0.5, "boom", 2
    await repo.save(job)
    assert await repo.get(job.id) == job


async def test_get_missing_returns_none(db_sessionmaker):
    assert await PostgresJobRepository(db_sessionmaker).get(uuid4()) is None
