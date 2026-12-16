"""Composition root of the headless engine (``sectra-mcp``): the API-side services and
the worker in one process, on SQLite and in-process queues, with model files fetched
into ``SECTRA_HOME`` on first run. The Docker app keeps using ``container.py`` +
``worker_container.py`` with Postgres and Redis."""

import asyncio
import contextlib
import logging
import os
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

import platformdirs
from dotenv import dotenv_values

from sectra.adapters.input.mcp.ports import SectraPorts
from sectra.adapters.output.models.model_store import ModelStore
from sectra.adapters.output.persistence.db import create_engine, ensure_schema
from sectra.config.container import Container, build_container, mcp_ports
from sectra.config.paths import assets_dir
from sectra.config.settings import Settings
from sectra.config.worker_container import WorkerContainer, build_worker_container

logger = logging.getLogger(__name__)


def sectra_home() -> Path:
    return Path(os.environ.get("SECTRA_HOME") or platformdirs.user_data_dir("sectra", False))


def engine_settings() -> Settings:
    """Settings with the engine's defaults; environment variables and ``.env`` still win."""
    home = sectra_home()
    store = ModelStore(home / "models")
    assets = assets_dir()
    defaults = {
        "DATABASE_URL": f"sqlite+aiosqlite:///{(home / 'sectra.db').as_posix()}",
        "QUEUE_BACKEND": "memory",
        "DATA_DIR": str(home / "data"),
        "VAD_MODEL_PATH": str(store.path("silero_vad")),
        "FACE_MODEL_PATH": str(store.path("yunet")),
        "ASD_MODEL_PATH": str(store.path("light_asd")),
        "TTS_MODEL_PATH": str(store.path("kokoro")),
        "TTS_VOICES_PATH": str(store.path("kokoro_voices")),
        "RHUBARB_PATH": str(store.path("rhubarb")),
        "FONTS_DIR": str(assets / "fonts"),
        "CHARACTERS_DIR": str(assets / "characters"),
        "DEFAULT_MUSIC_DIR": str(assets / "music"),
        # Ollama on this machine, not Docker's host alias.
        "LLM_BASE_URL": "http://localhost:11434/v1",
    }
    configured = {k.upper() for k in dotenv_values(".env")}
    for key, value in defaults.items():
        if key not in configured:
            os.environ.setdefault(key, value)
    return Settings()


@dataclass(frozen=True)
class Engine:
    settings: Settings
    core: Container
    worker: WorkerContainer
    models: ModelStore

    @property
    def ports(self) -> SectraPorts:
        return mcp_ports(self.core)


def build_engine(settings: Settings | None = None) -> Engine:
    settings = settings or engine_settings()
    core = build_container(settings)
    worker = build_worker_container(settings, core)
    return Engine(
        settings=settings, core=core, worker=worker, models=ModelStore(sectra_home() / "models")
    )


@contextlib.asynccontextmanager
async def running(engine: Engine, fetch_models: bool = True) -> AsyncIterator[Engine]:
    """Start the engine's job consumers (after the schema exists and the models are in
    place) and stop them on exit. Unfinished jobs from a previous run are queued again."""
    settings = engine.settings
    Path(settings.data_dir).mkdir(parents=True, exist_ok=True)
    db = create_engine(settings.database_url)
    try:
        await ensure_schema(db)
    finally:
        await db.dispose()

    worker = engine.worker

    async def handle(fields: dict[str, str]) -> None:
        await worker.dispatcher.run_job(UUID(fields["job_id"]))

    consumers: list[asyncio.Task] = []

    async def start() -> None:
        # Tools answer at once; jobs wait for the models they need.
        if fetch_models:
            await engine.models.ensure_all()
        for job in await engine.core.jobs.list_unfinished():
            await engine.core.scheduler.requeue(job)
        for stream, consumer in worker.consumers.items():
            consumers.append(
                asyncio.create_task(consumer.consume(stream, handle), name=f"consume:{stream}")
            )
        logger.info("Sectra engine running; data in %s", settings.data_dir)

    starter = asyncio.create_task(start())
    try:
        yield engine
    finally:
        starter.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await starter
        await asyncio.gather(*(c.stop() for c in worker.consumers.values()))
        for task in consumers:
            task.cancel()
        await asyncio.gather(*consumers, return_exceptions=True)
        await worker.aclose()
