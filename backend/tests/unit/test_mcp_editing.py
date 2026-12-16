"""An agent edits a clip over MCP, end to end on the headless engine: ops, versions,
undo, imported media, templates, beats and a real rendered frame."""

import base64
import json
import shutil
import subprocess
import wave

import pytest
from mcp import Client

from sectra.adapters.input.mcp.server import build_mcp_server
from tests.unit.test_mcp_server import _data
from tests.unit.test_timeline_export import _clip, engine  # noqa: F401 - fixture

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


async def call(client, tool, **args):
    return _data(await client.call_tool(tool, args))


async def test_an_agent_edits_checks_and_undoes(engine):  # noqa: F811
    video, clip = await _clip(engine)
    cid = str(clip.id)
    async with Client(build_mcp_server(engine.ports)) as client:
        project = await call(client, "get_project", clip_id=cid)
        first = project["tracks"][0]["items"][0]["id"]
        assert project["version"] == 1 and project["duration"] == 3

        p = await call(
            client, "add_footage", clip_id=cid, video_id=str(video.id),
            source_in=6, source_out=9, version=1,
        )  # fmt: skip
        second = p["created"]
        assert p["version"] == 2 and p["duration"] == 6

        stale = await client.call_tool(
            "set_frame", {"clip_id": cid, "aspect": "16:9", "version": 1}
        )
        assert stale.is_error and "changed elsewhere" in stale.content[0].text

        await call(client, "set_speed", clip_id=cid, item_id=second, rate=2)
        await call(client, "set_transition", clip_id=cid, item_id=second, kind="fade", duration=0.3)
        await call(client, "set_look", clip_id=cid, item_id=first, preset="warm", contrast=0.2)
        p = await call(client, "add_text", clip_id=cid, text="WATCH THIS", start=0, duration=2)
        text_id = p["created"]
        await call(client, "set_keyframe", clip_id=cid, item_id=text_id, at=1, y=0.3, scale=1.2)
        p = await call(client, "split_item", clip_id=cid, item_id=first, at=1.5)
        assert len(p["tracks"][0]["items"]) == 3
        p = await call(client, "undo", clip_id=cid)
        assert len(p["tracks"][0]["items"]) == 2
        p = await call(client, "redo", clip_id=cid)
        assert len(p["tracks"][0]["items"]) == 3

        frame = await client.call_tool("render_frame", {"clip_id": cid, "at": 0.5})
        assert not frame.is_error, frame.content
        image = frame.content[0]
        assert image.type == "image" and image.mime_type == "image/png"
        assert base64.b64decode(image.data)[:8] == b"\x89PNG\r\n\x1a\n"

        saved = await call(client, "save_template", clip_id=cid, name="Fast cut!")
        assert saved == {"name": "Fast cut"}
        assert await call(client, "list_templates") == ["Fast cut"]


async def test_imported_media_beats_and_a_sticker_render(engine, tmp_path):  # noqa: F811
    video, clip = await _clip(engine)
    cid = str(clip.id)
    png = tmp_path / "logo.png"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red@0.5:s=64x64,format=rgba",
         "-frames:v", "1", str(png)],
        check=True,
    )  # fmt: skip
    beat = tmp_path / "beat.wav"
    _clicks(beat, bpm=120, seconds=8)
    async with Client(build_mcp_server(engine.ports)) as client:
        ids = {}
        for path in (png, beat):
            job = await call(client, "import_media", path=str(path))
            done = await call(client, "wait_for_job", job_id=job["job_id"], timeout=60)
            assert done["job"]["status"] == "succeeded", done
        media = await call(client, "list_media")
        ids = {m["kind"]: m["id"] for m in media["items"]}
        assert set(ids) == {"image", "audio"}

        beats = await call(client, "detect_beats", source=ids["audio"])
        gaps = [b - a for a, b in zip(beats["beats"], beats["beats"][1:], strict=False)]
        assert beats["count"] >= 10 and all(abs(g - 0.5) < 0.03 for g in gaps)

        await call(client, "add_sticker", clip_id=cid, media_id=ids["image"], start=0, duration=3)
        p = await call(client, "add_audio", clip_id=cid, media_id=ids["audio"], duck=False)
        assert any(t["kind"] == "audio" for t in p["tracks"])
        p = await call(client, "snap_to_beats", clip_id=cid)
        assert p["beats"] >= 5

        job = await call(client, "export_clip", clip_id=cid)
        done = await call(client, "wait_for_job", job_id=job["id"], timeout=120)
        assert done["job"]["status"] == "succeeded", done


def _clicks(path, bpm, seconds, rate=16000):
    import math

    frames = bytearray()
    period = 60 / bpm
    for i in range(int(seconds * rate)):
        t = i / rate
        phase = t % period
        v = math.exp(-phase * 60) * math.sin(2 * math.pi * 880 * t) if phase < 0.08 else 0.0
        frames += int(v * 20000).to_bytes(2, "little", signed=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    assert json  # keep import


async def test_the_outbox_lists_what_the_poster_recorded(engine):  # noqa: F811
    folder = engine.core.settings.data_dir / "outbox" / "talk [12345678]"
    folder.mkdir(parents=True)
    (folder / "01 hook.mp4").write_bytes(b"mp4")
    (folder / "01 hook.json").write_text(
        json.dumps(
            {
                "title": "Hook",
                "caption": "#a",
                "rank": 1,
                "platforms": ["youtube", "tiktok", "x"],
                "posted": {"youtube": {"at": "2026-12-15T10:00:00", "url": "https://y/1"}},
                "failures": {"x": {"count": 3, "gave_up": True, "error": "boom"}},
                "blocked": {"tiktok": {"reason": "login page"}},
            }
        ),
        encoding="utf-8",
    )
    async with Client(build_mcp_server(engine.ports)) as client:
        (entry,) = await call(client, "outbox_list")
    assert entry["platforms"]["youtube"] == {
        "state": "posted", "at": "2026-12-15T10:00:00", "url": "https://y/1"
    }  # fmt: skip
    assert entry["platforms"]["tiktok"]["state"] == "needs login"
    assert entry["platforms"]["x"]["state"] == "gave up"


async def test_an_agent_places_clips_on_layers_with_gaps(engine):  # noqa: F811
    video, clip = await _clip(engine)
    cid, vid = str(clip.id), str(video.id)
    async with Client(build_mcp_server(engine.ports)) as client:
        p = await call(client, "get_project", clip_id=cid)
        main_id = p["tracks"][0]["id"]
        first = p["tracks"][0]["items"][0]["id"]
        assert p["tracks"][0]["layer"] == "Video 1"

        # Exactly at 5 s on the main track: a 2 s gap plays black before it.
        p = await call(
            client, "add_footage", clip_id=cid, video_id=vid, source_in=6, source_out=8,
            at=5, track_id=main_id,
        )  # fmt: skip
        second = p["created"]
        placed = p["tracks"][0]["items"][1]
        assert (placed["start"], placed["gap"]) == (5, 2) and p["duration"] == 7

        # Full frame on a new video layer, then down onto the main track's gap.
        p = await call(
            client, "add_footage", clip_id=cid, video_id=vid, source_in=0, source_out=1,
            at=3, track_id="new",
        )  # fmt: skip
        third = p["created"]
        assert [t["layer"] for t in p["tracks"]] == ["Video 1", "Video 2"]
        busy = await client.call_tool(
            "move_item", {"clip_id": cid, "item_id": third, "track_id": main_id, "start": 2}
        )
        assert busy.is_error and "already has something" in busy.content[0].text
        p = await call(client, "move_item", clip_id=cid, item_id=third, track_id=main_id, start=3.5)
        assert [i["id"] for i in p["tracks"][0]["items"]] == [first, third, second]
        assert [t["layer"] for t in p["tracks"]] == ["Video 1"]  # the emptied layer went
        p = await call(client, "move_item", clip_id=cid, item_id=second, start=9)
        assert p["tracks"][0]["items"][2]["start"] == 9
        p = await call(client, "close_gaps", clip_id=cid)
        assert [i["start"] for i in p["tracks"][0]["items"]] == [0, 3, 4]

        # Sound: taken off a clip onto its own layer, plus a source video's sound.
        p = await call(client, "extract_audio", clip_id=cid, item_id=first)
        audio = next(t for t in p["tracks"] if t["kind"] == "audio")
        assert audio["layer"] == "Audio 1" and audio["items"][0]["start"] == 0
        p = await call(
            client, "add_audio", clip_id=cid, video_id=vid, source_in=2, start=4, duration=1,
            track_id=audio["id"], duck=False, loop=False,
        )  # fmt: skip
        assert len(next(t for t in p["tracks"] if t["id"] == audio["id"])["items"]) == 2
        p = await call(client, "set_layer", clip_id=cid, track_id=audio["id"], muted=True)
        assert next(t for t in p["tracks"] if t["id"] == audio["id"])["muted"] is True
        await call(client, "set_captions", clip_id=cid, style="clean", x=0.3, y=0.7)
        timeline = (await call(client, "get_timeline", clip_id=cid))["timeline"]
        assert (timeline["captions"]["x"], timeline["captions"]["y"]) == (0.3, 0.7)

        frame = await client.call_tool("render_frame", {"clip_id": cid, "at": 3.5})
        assert not frame.is_error, frame.content
