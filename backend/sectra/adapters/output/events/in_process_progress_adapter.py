import asyncio
from collections.abc import AsyncIterator

from sectra.domain.models.job import JobEvent

#: Events a slow subscriber may fall behind by before the oldest are dropped.
_BACKLOG = 1000


class InProcessProgressAdapter:
    """Job events fanned out to subscribers in the same process (the headless engine's
    stand-in for Redis pub/sub)."""

    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[JobEvent]] = set()

    async def publish(self, event: JobEvent) -> None:
        for queue in self._subscribers:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(event)

    async def subscribe(self) -> AsyncIterator[JobEvent]:
        queue: asyncio.Queue[JobEvent] = asyncio.Queue(_BACKLOG)
        self._subscribers.add(queue)
        try:
            while True:
                yield await queue.get()
        finally:
            self._subscribers.discard(queue)
