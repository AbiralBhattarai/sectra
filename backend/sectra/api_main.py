import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from mcp.server.transport_security import TransportSecuritySettings

from sectra.adapters.input.mcp.ports import SectraPorts
from sectra.adapters.input.mcp.server import build_mcp_server
from sectra.adapters.input.rest.router import build_router
from sectra.config.container import build_container, mcp_ports
from sectra.config.logging_config import configure_logging
from sectra.config.settings import Settings, get_settings
from sectra.domain.exceptions import AppValidationException, ConflictException, NotFoundException


class _LatePorts:
    def __init__(self, live: dict[str, SectraPorts]) -> None:
        self._live = live

    def __getattr__(self, name: str) -> object:
        return getattr(self._live["ports"], name)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    # The MCP server is built before the container exists: its tools look the ports up
    # on every call, so they reach the container the lifespan creates.
    live: dict[str, SectraPorts] = {}
    mcp = build_mcp_server(_LatePorts(live))
    mcp_app = mcp.streamable_http_app(
        streamable_http_path="/",
        # The API is published on localhost only (compose); allow its host names.
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=["localhost:*", "127.0.0.1:*", "api:*", "host.docker.internal:*"],
            allowed_origins=["http://localhost:*", "http://127.0.0.1:*"],
        ),
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        container = build_container(settings)
        app.state.container = container
        live["ports"] = mcp_ports(container)
        # The MCP session manager's task group lives in a task of its own: entering it
        # here and leaving it from whatever task ends the lifespan (tests, some servers)
        # broke anyio's "exit the cancel scope in the task that entered it" rule.
        started, stop = asyncio.Event(), asyncio.Event()

        async def serve_mcp() -> None:
            async with mcp.session_manager.run():
                started.set()
                await stop.wait()

        mcp_task = asyncio.create_task(serve_mcp())
        await asyncio.wait(
            {mcp_task, asyncio.ensure_future(started.wait())}, return_when=asyncio.FIRST_COMPLETED
        )
        try:
            yield
        finally:
            stop.set()
            await mcp_task
            await container.aclose()

    app = FastAPI(title="Sectra", lifespan=lifespan)
    app.include_router(build_router())
    # Agents drive the running app at /mcp/ while the UI watches (same services).
    app.mount("/mcp", mcp_app)

    @app.exception_handler(NotFoundException)
    async def not_found(_: Request, exc: NotFoundException) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(ConflictException)
    async def conflict(_: Request, exc: ConflictException) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(AppValidationException)
    async def invalid(_: Request, exc: AppValidationException) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    return app
