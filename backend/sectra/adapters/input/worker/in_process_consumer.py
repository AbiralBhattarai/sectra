import asyncio
import contextlib
import logging

from sectra.adapters.output.queue.in_process_queue_adapter import InProcessBroker
from sectra.ports.input.job_consumer_port import MessageHandler

logger = logging.getLogger(__name__)


class InProcessConsumer:
    """Consumes one in-process stream, running up to ``concurrency`` handlers at once.

    Same contract as ``RedisStreamConsumer``: ``stop`` drains in-flight handlers for up to
    ``drain_timeout`` seconds, then cancels them. A cancelled or crashed job keeps its
    queued/running row, so the next start re-queues it (the engine's crash recovery)."""

    def __init__(
        self, broker: InProcessBroker, concurrency: int, drain_timeout: float = 30.0
    ) -> None:
        self._broker = broker
        self._slots = asyncio.Semaphore(concurrency)
        self._drain_timeout = drain_timeout
        self._tasks: set[asyncio.Task] = set()
        self._stopping = asyncio.Event()

    async def consume(self, stream: str, handler: MessageHandler) -> None:
        queue = self._broker.stream(stream)
        stopping = asyncio.create_task(self._stopping.wait())
        try:
            while not self._stopping.is_set():
                await self._slots.acquire()
                getter = asyncio.create_task(queue.get())
                await asyncio.wait({getter, stopping}, return_when=asyncio.FIRST_COMPLETED)
                if not getter.done():
                    getter.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await getter
                    self._slots.release()
                    break
                self._spawn(getter.result(), handler)
        finally:
            stopping.cancel()

    async def stop(self) -> None:
        self._stopping.set()
        if not self._tasks:
            return
        _, pending = await asyncio.wait(self._tasks, timeout=self._drain_timeout)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)

    def _spawn(self, job_id: str, handler: MessageHandler) -> None:
        task = asyncio.create_task(self._handle(job_id, handler))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _handle(self, job_id: str, handler: MessageHandler) -> None:
        try:
            await handler({"job_id": job_id})
        except Exception:
            logger.exception("Handler failed for job %s; it is retried on the next start", job_id)
        finally:
            self._slots.release()
