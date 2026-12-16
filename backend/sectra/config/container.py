from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sectra.adapters.output.persistence.db import create_engine, create_sessionmaker
from sectra.adapters.output.persistence.postgres_clip_repository import PostgresClipRepository
from sectra.adapters.output.persistence.postgres_job_repository import PostgresJobRepository
from sectra.adapters.output.persistence.postgres_video_repository import PostgresVideoRepository
from sectra.adapters.output.persistence.sql_media_asset_repository import SqlMediaAssetRepository
from sectra.adapters.output.storage.local_fs_storage_adapter import LocalFsStorageAdapter
from sectra.adapters.output.storage.music_manifest import load_default_tracks
from sectra.application.services.background_library_service import BackgroundLibraryService
from sectra.application.services.clip_editing_service import ClipEditingService
from sectra.application.services.clip_export_service import ClipExportService
from sectra.application.services.clip_tracking_service import ClipTrackingService
from sectra.application.services.footage import FootageResolver
from sectra.application.services.job_scheduler import JobScheduler
from sectra.application.services.job_service import JobService
from sectra.application.services.media_library_service import MediaLibraryService
from sectra.application.services.music_library_service import MusicLibraryService
from sectra.application.services.project_service import ProjectService
from sectra.application.services.story_service import StoryService
from sectra.application.services.video_library_service import VideoLibraryService
from sectra.config.settings import Settings
from sectra.ports.input.job_consumer_port import JobConsumerPort
from sectra.ports.output.job_queue_port import JobQueuePort
from sectra.ports.output.progress_port import ProgressPort

if TYPE_CHECKING:
    from sectra.adapters.input.mcp.ports import SectraPorts


@dataclass(frozen=True)
class Infrastructure:
    """Where jobs travel: Redis streams + pub/sub (the Docker app, API and worker in
    separate processes) or in-process queues (the headless engine, one process)."""

    queue: JobQueuePort
    progress: ProgressPort
    #: A consumer for one stream, running up to ``concurrency`` jobs at once.
    new_consumer: Callable[[int], JobConsumerPort]
    aclose: Callable[[], Awaitable[None]]


def _redis_infrastructure(settings: Settings) -> Infrastructure:
    # Imported here: the headless engine is installed without redis.
    from redis.asyncio import Redis

    from sectra.adapters.input.worker.redis_stream_consumer import RedisStreamConsumer
    from sectra.adapters.output.events.redis_pubsub_progress_adapter import (
        RedisPubSubProgressAdapter,
    )
    from sectra.adapters.output.queue.redis_stream_queue_adapter import RedisStreamQueueAdapter

    # No client-side read timeout: stream consumers block on XREADGROUP, and the library
    # default (5 s) killed the worker whenever the loop was briefly busy.
    redis = Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_timeout=None,
        socket_connect_timeout=10,
        health_check_interval=30,
    )
    return Infrastructure(
        queue=RedisStreamQueueAdapter(redis),
        progress=RedisPubSubProgressAdapter(redis),
        new_consumer=lambda concurrency: RedisStreamConsumer(
            redis, consumer_name=settings.worker_name, concurrency=concurrency
        ),
        aclose=redis.aclose,
    )


def _in_process_infrastructure() -> Infrastructure:
    from sectra.adapters.input.worker.in_process_consumer import InProcessConsumer
    from sectra.adapters.output.events.in_process_progress_adapter import (
        InProcessProgressAdapter,
    )
    from sectra.adapters.output.queue.in_process_queue_adapter import (
        InProcessBroker,
        InProcessQueueAdapter,
    )

    broker = InProcessBroker()

    async def aclose() -> None:
        return None

    return Infrastructure(
        queue=InProcessQueueAdapter(broker),
        progress=InProcessProgressAdapter(),
        new_consumer=lambda concurrency: InProcessConsumer(broker, concurrency),
        aclose=aclose,
    )


@dataclass(frozen=True)
class Container:
    """Object graph shared by the API and the worker."""

    settings: Settings
    infra: Infrastructure
    executor: ThreadPoolExecutor
    jobs: PostgresJobRepository
    videos: PostgresVideoRepository
    clips: PostgresClipRepository
    assets: SqlMediaAssetRepository
    footage: FootageResolver
    storage: LocalFsStorageAdapter
    progress: ProgressPort
    scheduler: JobScheduler
    job_service: JobService
    video_library: VideoLibraryService
    clip_editing: ClipEditingService
    music_library: MusicLibraryService
    clip_export: ClipExportService
    clip_tracking: ClipTrackingService
    stories: StoryService
    backgrounds: BackgroundLibraryService
    projects: ProjectService
    media_library: MediaLibraryService
    #: Drains driven adapters on shutdown — closes Redis, the database pool and the threads.
    aclose: Callable[[], Awaitable[None]]


def build_container(settings: Settings) -> Container:
    engine = create_engine(settings.database_url)
    sessionmaker = create_sessionmaker(engine)
    infra = (
        _in_process_infrastructure()
        if settings.queue_backend == "memory"
        else _redis_infrastructure(settings)
    )
    executor = ThreadPoolExecutor(settings.blocking_threads, thread_name_prefix="blocking")

    jobs = PostgresJobRepository(sessionmaker)
    videos = PostgresVideoRepository(sessionmaker)
    clips = PostgresClipRepository(sessionmaker)
    assets = SqlMediaAssetRepository(sessionmaker)
    storage = LocalFsStorageAdapter(
        settings.data_dir,
        executor,
        settings.default_music_dir,
        settings.outbox_dir,
        settings.characters_dir,
    )
    footage = FootageResolver(assets, storage)
    progress = infra.progress
    scheduler = JobScheduler(jobs=jobs, queue=infra.queue, progress=progress)

    async def aclose() -> None:
        await infra.aclose()
        await engine.dispose()
        executor.shutdown(wait=False, cancel_futures=True)

    return Container(
        settings=settings,
        infra=infra,
        executor=executor,
        jobs=jobs,
        videos=videos,
        clips=clips,
        assets=assets,
        footage=footage,
        storage=storage,
        progress=progress,
        scheduler=scheduler,
        job_service=JobService(jobs=jobs, videos=videos, scheduler=scheduler, progress=progress),
        video_library=VideoLibraryService(
            videos=videos,
            jobs=jobs,
            storage=storage,
            scheduler=scheduler,
            transcript_first=settings.transcript_first,
            footage=footage,
        ),
        clip_editing=ClipEditingService(clips=clips, videos=videos, storage=storage),
        music_library=MusicLibraryService(
            storage=storage, defaults=load_default_tracks(settings.default_music_dir)
        ),
        clip_export=ClipExportService(
            clips=clips,
            videos=videos,
            jobs=jobs,
            storage=storage,
            scheduler=scheduler,
            post_platforms=settings.post_platform_list,
            footage=footage,
            assets=assets,
        ),
        projects=ProjectService(clips=clips, videos=videos, storage=storage, assets=assets),
        media_library=MediaLibraryService(
            assets=assets, jobs=jobs, storage=storage, scheduler=scheduler
        ),
        clip_tracking=ClipTrackingService(
            clips=clips,
            videos=videos,
            jobs=jobs,
            storage=storage,
            scheduler=scheduler,
            footage=footage,
        ),
        stories=StoryService(videos=videos, storage=storage, scheduler=scheduler),
        backgrounds=BackgroundLibraryService(storage=storage, jobs=jobs, scheduler=scheduler),
        aclose=aclose,
    )


def mcp_ports(core: Container) -> "SectraPorts":
    """The input ports the MCP tools drive (the same services the REST routers use)."""
    from sectra.adapters.input.mcp.ports import SectraPorts

    return SectraPorts(
        videos=core.video_library,
        jobs=core.job_service,
        clips=core.clip_editing,
        exports=core.clip_export,
        tracking=core.clip_tracking,
        stories=core.stories,
        backgrounds=core.backgrounds,
        music=core.music_library,
        projects=core.projects,
        media=core.media_library,
    )
