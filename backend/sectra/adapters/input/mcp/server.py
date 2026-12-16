"""Sectra's MCP server: every capability as a tool, for Claude or any coding agent.

A driving adapter like the REST routers: tools call input ports only, so the headless
engine (``sectra-mcp``) and the Docker app (mounted on the API) share the same handlers.
Long work returns a job id; ``wait_for_job`` follows it with progress notifications.
Results are compact dicts; anything large (transcripts) is paged."""

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

import anyio
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError

from sectra.adapters.input.mcp.editing import editing_tools
from sectra.adapters.input.mcp.ports import SectraPorts
from sectra.domain.enums.video_file_enum import VideoFile
from sectra.domain.enums.video_kind_enum import VideoKind
from sectra.domain.exceptions import AppException
from sectra.domain.models.clip import Clip
from sectra.domain.models.job import Job
from sectra.domain.models.story import CHARACTERS, VOICES, StorySpec
from sectra.domain.models.video import Video

INSTRUCTIONS = """\
Sectra is a local AI video studio. It turns long videos (URLs or local files) into short
captioned clips, and written stories into narrated videos with a talking stick figure.

Typical flow: add_source → wait_for_job (follows the pipeline until clips exist) →
list_clips → export_clip → wait_for_job → the mp4 path.

Editing: every clip is a project (a timeline). get_project shows its tracks and item
ids; edit with add_footage, trim_item, split_item, set_speed, set_transition, add_text,
add_sticker, add_audio, set_look, set_crop, set_zooms, set_keyframe, set_captions, …;
check with render_frame (one real rendered frame), then export_clip. undo steps back.
Pass ``version`` from the last result to avoid clobbering edits made in the Studio. Stories: create_story →
wait_for_job → list_clips on the story (its parts). Long operations return a job id;
call wait_for_job with it. Times are in seconds. Paths are absolute local paths.
"""

#: Pipeline jobs end when the video is ready or failed, not when one stage succeeds.
_TERMINAL_VIDEO = {"ready", "failed"}


class _SectraServer(MCPServer):
    """Expected failures (bad input, a refused edit, a job that failed) reach the agent
    with their message; the SDK would otherwise hide it as an unexpected crash."""

    async def call_tool(self, name: str, arguments: dict[str, Any], context: Any = None) -> Any:
        try:
            return await super().call_tool(name, arguments, context)
        except UnexpectedToolError as exc:
            cause = exc.__cause__
            if isinstance(cause, AppException | ValueError | TimeoutError | FileNotFoundError):
                raise ToolError(f"{name}: {cause}") from cause
            raise


def build_mcp_server(
    ports: SectraPorts,
    lifespan: Callable[[MCPServer], AbstractAsyncContextManager[Any]] | None = None,
) -> MCPServer:
    mcp = _SectraServer(
        name="sectra",
        title="Sectra",
        instructions=INSTRUCTIONS,
        lifespan=lifespan,
    )
    _library_tools(mcp, ports)
    _job_tools(mcp, ports)
    _clip_tools(mcp, ports)
    _narrator_tools(mcp, ports)
    editing_tools(mcp, ports)
    return mcp


# --- library + pipeline -------------------------------------------------------------


def _library_tools(mcp: MCPServer, ports: SectraPorts) -> None:
    @mcp.tool()
    async def add_source(
        url: str | None = None, path: str | None = None, clip_prompt: str = ""
    ) -> dict:
        """Add a long video to clip, from a URL (YouTube or anything yt-dlp supports) or
        an absolute local file path. ``clip_prompt`` says what kind of clips to look for
        (e.g. "funny moments", "the advice about money"). Returns the source and the
        job to follow with wait_for_job.

        URLs are transcript-first: the platform's captions (or just the audio) are used
        to find clips, then only the clips' stretches of video are downloaded."""
        if (url is None) == (path is None):
            raise ValueError("Give exactly one of url or path")
        if url is not None:
            video = await ports.videos.add_from_url(url, clip_prompt)
        else:
            file = _existing_file(path)
            video = await ports.videos.add_upload(file.name, _read_chunks(file), clip_prompt)
        video, job = await ports.videos.get(video.id)
        return _video(video, job)

    @mcp.tool()
    async def new_edit(url: str | None = None, path: str | None = None) -> dict:
        """Start a normal edit of one video, from a URL or an absolute local file path: no
        clip finding, the project plays the whole video in the frame closest to its shape.
        A URL's own captions are reused when it has them; otherwise the video is
        transcribed. Follow the job with wait_for_job; the project (list_clips on the
        returned id) exists once the video is prepared, and its caption words arrive
        after that (captions start switched off: set_captions to show them)."""
        if (url is None) == (path is None):
            raise ValueError("Give exactly one of url or path")
        if url is not None:
            video = await ports.videos.add_from_url(url, "", VideoKind.EDIT)
        else:
            file = _existing_file(path)
            video = await ports.videos.add_upload(file.name, _read_chunks(file), "", VideoKind.EDIT)
        video, job = await ports.videos.get(video.id)
        return _video(video, job)

    @mcp.tool()
    async def list_sources(kind: Literal["source", "story", "edit", "all"] = "all") -> list[dict]:
        """Sources (long videos), stories and standalone edits, newest first, each with
        its pipeline stage."""
        listed = await ports.videos.list()
        return [_video(v, j) for v, j in listed if kind == "all" or v.kind == kind]

    @mcp.tool()
    async def get_source(video_id: str) -> dict:
        """One source or story with its current pipeline stage and file paths."""
        video, job = await ports.videos.get(UUID(video_id))
        info = _video(video, job)
        info["files"] = {}
        for file in (VideoFile.SOURCE, VideoFile.THUMBNAIL, VideoFile.TRANSCRIPT):
            with contextlib.suppress(Exception):
                info["files"][file.name.lower()] = str(
                    await ports.videos.media_path(video.id, file)
                )
        info["footage"] = video.footage.value
        if video.footage.value == "segments":
            # Transcript-first: only these stretches of the video are on disk.
            info["segments"] = [
                {"start": s.source_start, "end": s.source_end, "id": str(s.id)}
                for s in await ports.videos.segments(video.id)
            ]
        return info

    @mcp.tool()
    async def fetch_footage(video_id: str, start: float, end: float) -> dict:
        """Download ``start..end`` seconds of a transcript-first source (one kept only
        in segments around its clips), e.g. before editing a clip wider than what
        get_source lists under ``segments``. Returns the job to wait_for_job on."""
        return _job(await ports.videos.fetch_footage(UUID(video_id), start, end))

    @mcp.tool()
    async def delete_source(video_id: str) -> str:
        """Delete a source or story with its clips, exports and files. Running jobs stop."""
        await ports.videos.delete(UUID(video_id))
        return "deleted"

    @mcp.tool()
    async def find_clips(video_id: str, clip_prompt: str | None = None) -> dict:
        """Run clip finding again on a transcribed source. Replaces its clips, including
        any edits. ``clip_prompt`` replaces the stored guidance (omit to keep it)."""
        job = await ports.videos.find_clips_again(UUID(video_id), clip_prompt)
        return _job(job)

    @mcp.tool()
    async def get_transcript(
        video_id: str, start: float = 0, end: float | None = None, max_chars: int = 20_000
    ) -> dict:
        """The source's transcript as timestamped lines ("[12.3] text"), between ``start``
        and ``end`` seconds. Long transcripts are cut at ``max_chars``; ``next_start``
        says where to continue."""
        path = await ports.videos.media_path(UUID(video_id), VideoFile.TRANSCRIPT)
        data = json.loads(await anyio.Path(path).read_text(encoding="utf-8"))
        lines: list[str] = []
        size = 0
        next_start = None
        for segment in data.get("segments", []):
            if segment["end"] <= start or (end is not None and segment["start"] >= end):
                continue
            line = f"[{segment['start']:.1f}] {segment['text'].strip()}"
            if size + len(line) > max_chars:
                next_start = segment["start"]
                break
            lines.append(line)
            size += len(line) + 1
        return {"text": "\n".join(lines), "next_start": next_start}


# --- jobs ---------------------------------------------------------------------------


def _job_tools(mcp: MCPServer, ports: SectraPorts) -> None:
    @mcp.tool()
    async def get_job(job_id: str) -> dict:
        """A job's type, status, progress and error."""
        return _job(await ports.jobs.get(UUID(job_id)))

    @mcp.tool()
    async def retry_job(job_id: str) -> dict:
        """Queue a failed job again."""
        return _job(await ports.jobs.retry(UUID(job_id)))

    @mcp.tool()
    async def wait_for_job(job_id: str, ctx: Context, timeout: float = 900) -> dict:
        """Wait until a job finishes (or ``timeout`` seconds pass), reporting progress.
        For a pipeline stage of a source or story, waits for the whole pipeline: until
        the video is ready (clips found) or failed. Call again after a timeout."""
        job = await ports.jobs.get(UUID(job_id))
        video_id = job.video_id
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        # A task drains the event stream into a queue, so timing out a wait never
        # cancels the subscription itself.
        events: asyncio.Queue = asyncio.Queue()

        async def pump() -> None:
            async for event in ports.jobs.events():
                events.put_nowait(event)

        pump_task = asyncio.create_task(pump())
        try:
            while True:
                done, result = await _finished(ports, job_id, video_id)
                if done:
                    return result
                remaining = deadline - loop.time()
                if remaining <= 0:
                    return {"finished": False, **result}
                # Wake on any event (or every 5 s, in case one was missed).
                with contextlib.suppress(TimeoutError):
                    event = await asyncio.wait_for(events.get(), min(remaining, 5))
                    if str(event.job_id) == job_id or (
                        video_id is not None and event.video_id == video_id
                    ):
                        await ctx.report_progress(
                            event.progress, 1.0, f"{event.type}: {event.status}"
                        )
        finally:
            pump_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await pump_task


async def _finished(ports: SectraPorts, job_id: str, video_id: UUID | None) -> tuple[bool, dict]:
    job = await ports.jobs.get(UUID(job_id))
    if video_id is None:
        return job.status.is_terminal, {"job": _job(job)}
    video, current = await ports.videos.get(video_id)
    info = {"job": _job(job), "source": _video(video, current)}
    if job.status.value == "failed":
        return True, info
    return video.status.value in _TERMINAL_VIDEO, info


# --- clips, exports, posting --------------------------------------------------------


def _clip_tools(mcp: MCPServer, ports: SectraPorts) -> None:
    @mcp.tool()
    async def list_clips(video_id: str) -> list[dict]:
        """The clips found in a source (or a story's parts), best first: title, score,
        where they come from, why they were picked and the social caption."""
        return [_clip(c) for c in await ports.clips.list_for_video(UUID(video_id))]

    @mcp.tool()
    async def get_clip(clip_id: str) -> dict:
        """One clip with its full edit (the edit decision list)."""
        clip = await ports.clips.get(UUID(clip_id))
        return {**_clip(clip), "edl": clip.edl.model_dump(mode="json")}

    @mcp.tool()
    async def export_clip(clip_id: str) -> dict:
        """Render the clip's current edit to an MP4 (+ .srt). Follow the returned job
        with wait_for_job, then get_export for the file paths."""
        return _job(await ports.exports.request_export(UUID(clip_id)))

    @mcp.tool()
    async def get_export(export_id: str) -> dict:
        """File paths of a finished export (the job id export_clip returned)."""
        video, _ = await ports.exports.export_file(UUID(export_id), "video")
        subtitles, _ = await ports.exports.export_file(UUID(export_id), "subtitles")
        return {"video": str(video), "subtitles": str(subtitles)}

    @mcp.tool()
    async def track_faces(clip_id: str) -> dict:
        """Find who is speaking in the clip and frame them (active-speaker shots). Returns
        the tracking job; when it succeeds the shots are applied the next time the clip
        is opened in the editor."""
        return _job(await ports.tracking.request_tracking(UUID(clip_id)))

    @mcp.tool()
    async def post_clip(clip_id: str, post_caption: str | None = None) -> dict:
        """Render the clip into the outbox marked to post now, to every configured
        platform. The poster (``sectra poster serve``, logged-in browser profiles)
        uploads it. ``post_caption`` is added after the title (e.g. "#podcast")."""
        return _job(await ports.exports.request_post(UUID(clip_id), post_caption))

    @mcp.tool()
    async def outbox_list() -> list[dict]:
        """Clips in the outbox (rendered for posting) with each platform's state:
        posted (with link), waiting, gave up, or needs login. The host poster
        (`sectra-poster serve` / `make poster`) does the posting; a "needs login" means
        running `sectra-poster login <platform>` once by hand."""
        return await ports.exports.outbox()

    @mcp.tool()
    async def post_status(clip_id: str) -> dict:
        """Where the clip's latest Post stands on each platform (posted with a link,
        waiting, blocked on a login, gave up)."""
        status = await ports.exports.post_status(UUID(clip_id))
        if status is None:
            return {"posted": False}
        job, sidecar = status
        return {"render": _job(job), "platforms": sidecar or {}}


# --- narrator + libraries -----------------------------------------------------------


def _narrator_tools(mcp: MCPServer, ports: SectraPorts) -> None:
    @mcp.tool()
    async def story_options() -> dict:
        """Voices and narrator characters for create_story, and the background library."""
        backgrounds, _ = await ports.backgrounds.list()
        return {
            "voices": VOICES,
            "characters": {name: label for name, (label, _) in CHARACTERS.items()},
            "backgrounds": [{"ref": b.ref, "name": b.name} for b in backgrounds],
        }

    @mcp.tool()
    async def create_story(
        text: str,
        title: str = "",
        voice: str = "af_heart",
        speed: float = 1.0,
        character: str | None = "guy",
        background_mode: Literal["black", "gameplay"] = "black",
        background: str | None = None,
        category: str | None = None,
        polish: bool = False,
    ) -> dict:
        """Narrate a written story: voice-over, a lip-synced stick narrator (or none),
        over black or gameplay, cut into parts that fit Shorts/Reels/X. Follow the job
        with wait_for_job; list_clips on the story then gives its parts."""
        spec = StorySpec(
            text=text,
            title=title,
            voice=voice,
            speed=speed,
            character=character,
            background_mode=background_mode,
            background=background,
            category=category,
            polish=polish,
        )
        video = await ports.stories.create(spec)
        video, job = await ports.videos.get(video.id)
        return _video(video, job)

    @mcp.tool()
    async def add_background(
        category: str, url: str | None = None, path: str | None = None
    ) -> dict:
        """Add a gameplay clip to the background library (for stories), from a URL or an
        absolute local file path."""
        if (url is None) == (path is None):
            raise ValueError("Give exactly one of url or path")
        if url is not None:
            job = await ports.backgrounds.add_from_url(url, category)
        else:
            file = _existing_file(path)
            job = await ports.backgrounds.add_upload(file.name, category, _read_chunks(file))
        return _job(job)

    @mcp.tool()
    async def list_backgrounds() -> dict:
        """Gameplay clips in the background library, and ones still being added."""
        ready, pending = await ports.backgrounds.list()
        return {
            "ready": [{"ref": b.ref, "name": b.name, "category": b.category} for b in ready],
            "pending": [p.model_dump(mode="json") for p in pending],
        }

    @mcp.tool()
    async def list_music() -> list[dict]:
        """Music tracks (built-in CC0 library and uploads) for clips."""
        return [t.model_dump(mode="json") for t in await ports.music.list()]

    @mcp.tool()
    async def add_music(path: str) -> dict:
        """Add a music file (absolute local path) to the music library."""
        file = _existing_file(path)
        track = await ports.music.upload(file.name, _read_chunks(file))
        return track.model_dump(mode="json")


# --- helpers ------------------------------------------------------------------------


def _existing_file(path: str | None) -> Path:
    file = Path(path or "").expanduser()
    if not file.is_absolute() or not file.is_file():
        raise ValueError(f"Not an existing absolute file path: {path}")
    return file


async def _read_chunks(file: Path, size: int = 1 << 20) -> AsyncIterator[bytes]:
    async with await anyio.open_file(file, "rb") as handle:
        while chunk := await handle.read(size):
            yield chunk


def _video(video: Video, job: Job | None) -> dict:
    return {
        "id": str(video.id),
        "kind": video.kind.value,
        "title": video.title,
        "status": video.status.value,
        "duration": video.duration,
        "source_url": video.source_url,
        "clip_prompt": video.clip_prompt,
        "current_job": _job(job) if job else None,
    }


def _job(job: Job) -> dict:
    return {
        "id": str(job.id),
        "type": job.type.value,
        "status": job.status.value,
        "progress": round(job.progress, 3),
        "error": job.error,
    }


def _clip(clip: Clip) -> dict:
    return {
        "id": str(clip.id),
        "video_id": str(clip.video_id),
        "title": clip.title,
        "score": clip.score,
        "start": clip.start,
        "end": clip.end,
        "duration": round(sum(r.duration for r in clip.edl.ranges), 3),
        "aspect": clip.edl.aspect.value,
        "hook": clip.hook,
        "reason": clip.reason,
        "caption": clip.caption,
    }
