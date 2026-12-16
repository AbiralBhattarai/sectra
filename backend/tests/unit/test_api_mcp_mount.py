"""The Docker app's API serves the MCP tools at /mcp/ next to the REST routes."""

import asyncio
import socket

import uvicorn
from mcp import Client

from sectra.adapters.output.persistence.db import create_engine, ensure_schema
from sectra.api_main import create_app
from sectra.config.settings import Settings


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def test_mcp_is_mounted_on_the_api(tmp_path):
    url = f"sqlite+aiosqlite:///{(tmp_path / 'db.sqlite').as_posix()}"
    engine = create_engine(url)
    await ensure_schema(engine)
    await engine.dispose()
    settings = Settings(database_url=url, queue_backend="memory", data_dir=tmp_path / "data")
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(create_app(settings), host="127.0.0.1", port=port, log_level="warning")
    )
    task = asyncio.create_task(server.serve())
    try:
        while not server.started:
            await asyncio.sleep(0.05)
        async with Client(f"http://127.0.0.1:{port}/mcp/") as client:
            tools = {t.name for t in (await client.list_tools()).tools}
            result = await client.call_tool("list_sources", {})
        assert {"add_source", "get_project", "add_text", "render_frame"} <= tools
        assert not result.is_error
    finally:
        server.should_exit = True
        await task
