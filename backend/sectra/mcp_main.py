"""``sectra-mcp``: Sectra as a headless MCP server (no UI, no Docker).

sectra-mcp                 stdio server (what Claude Code / Desktop launch)
sectra-mcp --http          streamable HTTP on 127.0.0.1:8765/mcp
sectra-mcp models          download every model now
sectra-mcp doctor          check ffmpeg, Deno, models and the LLM settings
"""

import argparse
import asyncio
import contextlib
import shutil
import subprocess
import sys
from collections.abc import AsyncIterator

from mcp.server.mcpserver import MCPServer

from sectra.adapters.input.mcp.server import build_mcp_server
from sectra.adapters.output.models.model_store import MODELS
from sectra.config.engine_container import build_engine, engine_settings, running, sectra_home
from sectra.config.logging_config import configure_logging


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="sectra-mcp", description=__doc__.split("\n")[0])
    parser.add_argument(
        "command", nargs="?", choices=["serve", "models", "doctor"], default="serve"
    )
    parser.add_argument("--http", action="store_true", help="streamable HTTP instead of stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)

    settings = engine_settings()
    # Logs go to stderr: stdout is the stdio transport.
    configure_logging(settings.log_level)
    if args.command == "models":
        asyncio.run(_download_models())
        return
    if args.command == "doctor":
        sys.exit(_doctor())

    engine = build_engine(settings)

    @contextlib.asynccontextmanager
    async def lifespan(_: MCPServer) -> AsyncIterator[None]:
        async with running(engine):
            yield

    server = build_mcp_server(engine.ports, lifespan=lifespan)
    if args.http:
        server.run("streamable-http", host=args.host, port=args.port)
    else:
        server.run("stdio")


async def _download_models() -> None:
    from sectra.adapters.output.models.model_store import ModelStore

    store = ModelStore(sectra_home() / "models")

    def progress(name: str, fraction: float) -> None:
        print(f"\r{name}: {fraction:6.1%}", end="", file=sys.stderr)

    await store.ensure_all(progress)
    print(file=sys.stderr)
    for name in store.missing():
        print(f"{name}: not installed. {MODELS[name].hint}", file=sys.stderr)


def _doctor() -> int:
    from sectra.adapters.output.models.model_store import ModelStore

    settings = engine_settings()
    problems = 0

    def report(ok: bool, what: str, detail: str = "") -> None:
        nonlocal problems
        problems += not ok
        print(f"{'ok ' if ok else 'BAD'} {what}{': ' + detail if detail else ''}")

    ffmpeg = shutil.which("ffmpeg")
    report(ffmpeg is not None, "ffmpeg on PATH", ffmpeg or "install ffmpeg ≥ 5 with libass")
    if ffmpeg:
        filters = subprocess.run(
            [ffmpeg, "-hide_banner", "-filters"], capture_output=True, text=True, check=False
        ).stdout
        report(" subtitles " in filters, "ffmpeg has libass (captions)")
    deno = shutil.which("deno")
    report(deno is not None, "deno on PATH (YouTube downloads)", deno or "install Deno")
    store = ModelStore(sectra_home() / "models")
    missing = store.missing()
    report(not missing, "models", "all installed" if not missing else f"missing {missing}")
    report(True, "data", str(settings.data_dir))
    report(True, "LLM", f"{settings.llm_provider} {settings.llm_model} @ {settings.llm_base_url}")
    return 1 if problems else 0


if __name__ == "__main__":
    main()
