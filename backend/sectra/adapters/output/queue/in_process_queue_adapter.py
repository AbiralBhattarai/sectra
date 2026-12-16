import asyncio

from sectra.domain.models.job import Job


class InProcessBroker:
    """The headless engine's stand-in for Redis streams: one asyncio queue of job ids per
    stream, shared by the queue adapter (producer) and the consumers in the same process.

    Nothing here survives a restart; the jobs table does, and the engine re-queues every
    unfinished job when it starts (``JobRepository.list_unfinished``)."""

    def __init__(self) -> None:
        self._streams: dict[str, asyncio.Queue[str]] = {}

    def stream(self, name: str) -> asyncio.Queue[str]:
        return self._streams.setdefault(name, asyncio.Queue())


class InProcessQueueAdapter:
    def __init__(self, broker: InProcessBroker) -> None:
        self._broker = broker

    async def enqueue(self, job: Job) -> None:
        self._broker.stream(job.type.stream).put_nowait(str(job.id))
