"""The MCP server on the headless engine (SQLite + in-process queue), driven by an
in-process MCP client."""

import json
import os

import pytest
from mcp import Client

from sectra.adapters.input.mcp.server import build_mcp_server
from sectra.config.engine_container import build_engine, engine_settings, running


@pytest.fixture
async def engine(tmp_path, monkeypatch):
    monkeypatch.setenv("SECTRA_HOME", str(tmp_path / "home"))
    for key in ("DATABASE_URL", "QUEUE_BACKEND", "DATA_DIR"):
        monkeypatch.delenv(key, raising=False)
    engine = build_engine(engine_settings())
    async with running(engine, fetch_models=False):
        yield engine
    await engine.core.aclose()


def _data(result):
    assert not result.is_error, result.content
    if result.structured_content is not None:
        content = result.structured_content
        return content.get("result", content)
    return json.loads(result.content[0].text)


async def test_engine_uses_sqlite_and_memory_queue(engine, tmp_path):
    assert engine.settings.database_url.startswith("sqlite+aiosqlite:///")
    assert engine.settings.queue_backend == "memory"
    assert (tmp_path / "home" / "sectra.db").exists()


async def test_lists_the_tools(engine):
    async with Client(build_mcp_server(engine.ports)) as client:
        names = {t.name for t in (await client.list_tools()).tools}
    assert {
        "add_source",
        "list_sources",
        "wait_for_job",
        "list_clips",
        "export_clip",
        "create_story",
        "post_clip",
    } <= names


async def test_a_job_runs_in_process_and_wait_for_job_follows_it(engine):
    job = await engine.core.job_service.submit_ping(2)
    async with Client(build_mcp_server(engine.ports)) as client:
        result = _data(await client.call_tool("wait_for_job", {"job_id": str(job.id)}))
    assert result["job"]["status"] == "succeeded"


async def test_add_source_from_a_local_file_is_listed(engine, tmp_path):
    clip = tmp_path / "talk.mp4"
    clip.write_bytes(b"not really a video")
    async with Client(build_mcp_server(engine.ports)) as client:
        added = _data(await client.call_tool("add_source", {"path": str(clip)}))
        listed = _data(await client.call_tool("list_sources", {}))
    assert added["title"] == "talk"
    assert [s["id"] for s in listed] == [added["id"]]


async def test_bad_arguments_are_tool_errors(engine):
    async with Client(build_mcp_server(engine.ports)) as client:
        both = await client.call_tool("add_source", {"url": "https://a.b/c", "path": "/x"})
        missing = await client.call_tool("get_source", {"video_id": str(os.urandom(16).hex())})
    assert both.is_error
    assert missing.is_error


async def test_unfinished_jobs_from_a_previous_run_are_requeued(tmp_path, monkeypatch):
    from sectra.domain.enums.job_type_enum import JobType
    from sectra.domain.models.job import Job

    monkeypatch.setenv("SECTRA_HOME", str(tmp_path / "home"))
    first = build_engine(engine_settings())
    async with running(first, fetch_models=False):
        # Persisted but never consumed: the process died with it in its memory queue.
        job = Job(type=JobType.PING, payload={"steps": 1})
        await first.core.jobs.add(job)
    await first.core.aclose()

    second = build_engine(engine_settings())
    async with (
        running(second, fetch_models=False),
        Client(build_mcp_server(second.ports)) as client,
    ):
        result = _data(
            await client.call_tool("wait_for_job", {"job_id": str(job.id), "timeout": 30})
        )
    await second.core.aclose()
    assert result["job"]["status"] == "succeeded"


async def test_segmented_sources_list_their_footage_and_fetch_more(engine):
    from sectra.domain.enums.video_footage_enum import VideoFootage
    from sectra.domain.enums.video_status_enum import VideoStatus
    from sectra.domain.models.video import Video

    video = Video(
        title="talk",
        # Nothing listens here: the queued download fails at once, offline.
        source_url="http://127.0.0.1:9/v",
        status=VideoStatus.READY,
        duration=600,
        footage=VideoFootage.SEGMENTS,
    )
    await engine.core.videos.add(video)
    async with Client(build_mcp_server(engine.ports)) as client:
        info = _data(await client.call_tool("get_source", {"video_id": str(video.id)}))
        job = _data(
            await client.call_tool(
                "fetch_footage", {"video_id": str(video.id), "start": 10, "end": 40}
            )
        )
    assert (info["footage"], info["segments"]) == ("segments", [])
    assert job["type"] == "fetch_segments"
