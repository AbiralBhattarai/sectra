import json
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest

from sectra.adapters.output.renderer.ass_builder import build_timeline_ass
from sectra.adapters.output.renderer.timeline_command import (
    _atempo,
    _expr,
    build_timeline_command,
)
from sectra.domain.enums.aspect_ratio_enum import AspectRatio
from sectra.domain.models.edl import Zoom
from sectra.domain.models.timeline import (
    AssetRef,
    Keyframe,
    Look,
    Placement,
    SpeedStep,
    Timeline,
    Transition,
)
from sectra.domain.models.transcript import Word
from sectra.domain.services import timeline_ops as ops
from sectra.domain.services.looks import look_params
from sectra.domain.services.timeline_planning import (
    MediaInfo,
    asset_key,
    map_to_source,
    plan_timeline,
)
from tests.unit.media_samples import make_video

VIDEO = uuid4()
SOURCE = AssetRef(video_id=VIDEO)
STICKER = AssetRef(asset_id=uuid4())
MUSIC = AssetRef(music="beat.mp3")
WORDS = [Word(text=f"w{i}", start=i, end=i + 0.5) for i in range(30)]
MEDIA = {
    asset_key(SOURCE): MediaInfo(1920, 1080),
    asset_key(STICKER): MediaInfo(200, 100, has_audio=False),
    asset_key(MUSIC): MediaInfo(),
}


def edit() -> tuple[Timeline, list[str]]:
    """Two clips (the second sped up halfway through and dissolving in), a PiP of the
    same footage, a keyframed sticker, a title and ducked music."""
    t, a = ops.insert_video(Timeline(), SOURCE, 0, 2, words=WORDS)
    t, b = ops.insert_video(t, SOURCE, 4, 7, words=WORDS)
    t = ops.set_speed(t, b, [SpeedStep(at=0, rate=1), SpeedStep(at=1, rate=2)])
    t = ops.set_transition(t, b, Transition(kind="dissolve", duration=0.5))
    t = ops.update(t, a, look=Look(preset="warm").model_dump())
    t, pip = ops.insert_video(t, SOURCE, 10, 11, overlay=True, at=0.5)
    t, star = ops.add_sticker(t, STICKER, 1, 1.5)
    t = ops.set_keyframe(t, star, Keyframe(at=0, placement=Placement(x=0.2, y=0.2, scale=0.2)))
    t = ops.set_keyframe(
        t, star, Keyframe(at=1, placement=Placement(x=0.8, y=0.3, scale=0.3, rotation=45))
    )
    t, title = ops.add_text(t, "Hello {world}", 0, 2, animation_in="pop", animation_out="fade")
    t, music = ops.add_audio(t, MUSIC, 0, 10, loop=True, duck=True, fade_out=0.5)
    return t, [a, b, pip, star, title, music]


def test_plan_puts_items_in_project_time_and_speeds_in_pieces():
    t, (a, b, pip, star, title, music) = edit()
    plan = plan_timeline(t, MEDIA)
    # 2 s + (1 s + 2 s at ×2) - 0.5 s dissolve
    assert plan.duration == 3.5
    first, second = plan.main
    assert (first.start, second.start) == (0, 1.5)
    assert [(p.source_start, p.source_end, p.rate) for p in second.pieces] == [
        (4, 5, 1),
        (5, 7, 2),
    ]
    assert second.transition == "dissolve"
    assert first.look.preset == "warm"
    assert [layer.item_id for layer in plan.layers] == [pip, star]
    assert plan.layers[0].pane_width == 432  # 40% of 1080, even
    assert [x.item.id for x in plan.texts] == [title]
    assert plan.audio[0].duration == 3.5  # cut to the video
    # Words of the sped-up clip move to project time: w5 (source 5..5.5) is at
    # 1.5 + 1 + 0/2 = 2.5 and lasts 0.25 s.
    words = {w.text: (w.start, w.end) for c in plan.subtitles for w in c.words}
    assert words["w5"] == (2.5, 2.75)
    assert "w3" not in words  # cut away


def test_zooms_and_tracking_move_to_item_time():
    t, a = ops.insert_video(Timeline(), SOURCE, 10, 14)
    t = ops.set_speed(t, a, [SpeedStep(at=0, rate=2)])
    framing = t.main.items[0].framing.model_copy(
        update={"zooms": [Zoom(start=8, end=12, scale=1.5, ramp=2)]}
    )
    t = ops.update(t, a, framing=framing.model_dump())
    (visual,) = plan_timeline(t, MEDIA).main
    (cue,) = visual.zooms
    # Source 10..12 at ×2 → item 0..1; the push started 2 s before the footage.
    assert (cue.start, cue.end) == (0, 1)
    assert cue.ramp == pytest.approx(0.001)


def test_aspect_changes_the_output_size():
    t, _ = edit()
    t = ops.set_aspect(t, AspectRatio.STANDARD)
    plan = plan_timeline(t, MEDIA)
    assert (plan.width, plan.height) == (1440, 1080)


def test_character_clock_follows_speed():
    t, a = ops.insert_video(Timeline(), SOURCE, 0, 4)
    t = ops.set_speed(t, a, [SpeedStep(at=0, rate=1), SpeedStep(at=2, rate=2)])
    t = Timeline.model_validate({**t.model_dump(), "character": {"name": "guy"}})
    plan = plan_timeline(t, MEDIA)
    assert map_to_source(plan.character_map, 1) == 1
    assert map_to_source(plan.character_map, 2.5) == 3


def test_keyframe_expressions_hold_and_ease():
    frames = [
        Keyframe(at=1, placement=Placement(x=0.2), ease="linear"),
        Keyframe(at=3, placement=Placement(x=0.6)),
    ]
    expr = _expr(frames, "x", 0.5, "t")
    assert _expr([], "x", 0.5, "t") == "0.5"
    assert _expr(frames, "y", 0.5, "t") == "0.5"  # all keyframes agree
    assert expr.startswith("if(lt(t,1.000),0.2,")
    assert "0.2+(0.4)*(clip((t-1.000)/2.000,0,1))" in expr


def test_atempo_chains_past_its_range():
    assert _atempo(1) == ""
    assert _atempo(1.5) == "atempo=1.5,"
    assert _atempo(4) == "atempo=2,atempo=2,"
    assert _atempo(0.25) == "atempo=0.5,atempo=0.5,"


def test_looks_combine_preset_and_sliders():
    assert look_params(Look()).neutral
    warm = look_params(Look(preset="warm", saturation=0.1))
    assert warm.kelvin < 6500 and warm.saturation == pytest.approx(1.2)
    assert look_params(Look(preset="mono", saturation=0.5)).saturation == 0


def test_graph_wires_every_track():
    t, _ = edit()
    plan = plan_timeline(t, MEDIA)
    paths = {k: Path(f"{k.split(':')[0]}.mp4") for k in MEDIA}
    args = build_timeline_command(plan, paths, Path("t.ass"), Path("fonts"), Path("o.mp4"))
    graph = args[args.index("-filter_complex") + 1]
    assert "xfade=transition=dissolve:duration=0.500:offset=1.500" in graph
    assert "acrossfade=d=0.500" in graph
    assert "colortemperature" in graph
    assert "sidechaincompress" in graph
    assert "rotate=" in graph and "eval=frame" in graph
    assert "c=black@0" in graph and "c=none" not in graph  # no smeared frames
    assert "atempo=2" in graph
    assert graph.index("xfade") < graph.index("subtitles=")
    # One input per speed piece: 1 + 2 main, 1 PiP, the sticker and the music.
    assert args.count("-i") == 6
    assert args[args.index("-t", args.index("[video]")) + 1] == "3.500"


def test_text_items_animate_in_ass():
    t, _ = edit()
    ass = build_timeline_ass(plan_timeline(t, MEDIA))
    events = [line for line in ass.splitlines() if line.startswith("Dialogue: 1,")]
    assert events[0].count("\\fscx0\\fscy0") == 1  # pops in
    assert "\\fad(0,300)" in events[-1]  # fades out
    assert "Hello (world)" in events[0]  # braces can't start override blocks


needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


def _probe(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration",
         "-of", "json", str(path)],
        capture_output=True, check=True, text=True,
    ).stdout  # fmt: skip
    return json.loads(out)


def _media(tmp_path: Path) -> dict[str, Path]:
    source = make_video(tmp_path / "source.mp4", 640, 360, seconds=12)
    star = tmp_path / "star.png"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=yellow:s=200x100",
         "-frames:v", "1", str(star)],
        check=True,
    )  # fmt: skip
    music = tmp_path / "beat.mp3"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=220:d=1",
         str(music)],
        check=True,
    )  # fmt: skip
    return {asset_key(SOURCE): source, asset_key(STICKER): star, asset_key(MUSIC): music}


@needs_ffmpeg
def test_a_full_timeline_renders(tmp_path):
    t, _ = edit()
    media = {**MEDIA, asset_key(SOURCE): MediaInfo(640, 360)}
    plan = plan_timeline(t, media)
    ass = tmp_path / "t.ass"
    ass.write_text(build_timeline_ass(plan), encoding="utf-8")
    fonts = Path(__file__).parents[3] / "assets" / "fonts"
    out = tmp_path / "out.mp4"
    args = build_timeline_command(plan, _media(tmp_path), ass, fonts, out)
    result = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", *args], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr[-2000:]
    info = _probe(out)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (video["width"], video["height"]) == (1080, 1920)
    assert {s["codec_type"] for s in info["streams"]} == {"video", "audio"}
    assert float(info["format"]["duration"]) == pytest.approx(3.5, abs=0.1)


@needs_ffmpeg
def test_a_single_frame_renders(tmp_path):
    t, _ = edit()
    t = ops.set_aspect(t, AspectRatio.LANDSCAPE)
    media = {**MEDIA, asset_key(SOURCE): MediaInfo(640, 360)}
    plan = plan_timeline(t, media)
    ass = tmp_path / "t.ass"
    ass.write_text(build_timeline_ass(plan), encoding="utf-8")
    fonts = Path(__file__).parents[3] / "assets" / "fonts"
    out = tmp_path / "frame.png"
    args = build_timeline_command(plan, _media(tmp_path), ass, fonts, out, frame_at=1.6)
    result = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", *args], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr[-2000:]
    video = _probe(out)["streams"][0]
    assert (video["width"], video["height"]) == (1920, 1080)


@needs_ffmpeg
async def test_the_adapter_renders_a_timeline_and_a_frame(tmp_path):
    import asyncio
    from concurrent.futures import ThreadPoolExecutor

    from sectra.adapters.output.renderer.ffmpeg_renderer_adapter import FfmpegRendererAdapter

    t, _ = edit()
    plan = plan_timeline(t, {**MEDIA, asset_key(SOURCE): MediaInfo(640, 360)})
    fonts = Path(__file__).parents[3] / "assets" / "fonts"
    progress: list[float] = []

    async def on_progress(value: float) -> None:
        progress.append(value)

    with ThreadPoolExecutor(2) as executor:
        renderer = FfmpegRendererAdapter(asyncio.Semaphore(1), executor, fonts)
        media = _media(tmp_path)
        video, srt = tmp_path / "out.mp4", tmp_path / "out.srt"
        await renderer.render_timeline(plan, media, video, srt, on_progress)
        frame = tmp_path / "frame.png"
        await renderer.render_frame(plan, media, 99, frame)  # past the end: last frame
    assert video.stat().st_size > 10_000
    assert "w5" in srt.read_text(encoding="utf-8")
    assert frame.stat().st_size > 1000
    assert not list(tmp_path.glob("*.partial*")) and not list(tmp_path.glob("*.ass"))


CHARACTERS = Path(__file__).parents[3] / "assets" / "characters"


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not (CHARACTERS / "guy").is_dir(), reason="needs ffmpeg"
)
async def test_a_narrated_timeline_renders(tmp_path):
    import asyncio
    from concurrent.futures import ThreadPoolExecutor

    from sectra.adapters.output.renderer.ffmpeg_renderer_adapter import FfmpegRendererAdapter
    from sectra.domain.models.character import MouthCue

    t, a = ops.insert_video(Timeline(), SOURCE, 0, 2)
    t = ops.set_speed(t, a, [SpeedStep(at=0, rate=2)])
    t = Timeline.model_validate({**t.model_dump(), "character": {"name": "guy", "scale": 0.3}})
    cues = [MouthCue(start=0, end=1, shape="D"), MouthCue(start=1, end=2, shape="X")]
    plan = plan_timeline(t, {**MEDIA, asset_key(SOURCE): MediaInfo(640, 360)}, cues)
    assert plan.character is not None and plan.duration == 1
    fonts = Path(__file__).parents[3] / "assets" / "fonts"
    with ThreadPoolExecutor(2) as executor:
        renderer = FfmpegRendererAdapter(asyncio.Semaphore(1), executor, fonts, CHARACTERS)
        frame = tmp_path / "frame.png"
        await renderer.render_frame(plan, _media(tmp_path), 0.5, frame)
    assert frame.stat().st_size > 1000
    assert not list(tmp_path.glob("*.character.mov"))


def test_pieces_of_a_segmented_video_seek_inside_their_segment():
    from sectra.domain.exceptions import FootageMissingException
    from sectra.domain.models.media_asset import MediaAsset, MediaKind
    from sectra.domain.services.timeline_planning import assign_footage

    t, b = ops.insert_video(Timeline(), SOURCE, 104, 108)
    t = ops.set_speed(t, b, [SpeedStep(at=0, rate=1), SpeedStep(at=2, rate=2)])
    plan = plan_timeline(t, MEDIA)
    seg = MediaAsset(
        kind=MediaKind.SEGMENT, file="s.mp4", source_start=100, source_end=130, duration=30
    )
    used = assign_footage(plan, {asset_key(SOURCE): [seg]})
    key = asset_key(AssetRef(asset_id=seg.id))
    assert used == {key: seg}
    args = build_timeline_command(
        plan, {key: Path("seg.mp4")}, Path("a.ass"), Path("f"), Path("o.mp4")
    )
    seeks = [args[i + 1] for i, a in enumerate(args) if a == "-ss"]
    assert seeks == ["4.000", "6.000"]  # source 104 and 106, 100 s into the segment

    far, _ = ops.insert_video(Timeline(), SOURCE, 200, 210)
    with pytest.raises(FootageMissingException):
        assign_footage(plan_timeline(far, MEDIA), {asset_key(SOURCE): [seg]})


def test_sound_of_a_segmented_video_plays_from_its_segment():
    from sectra.domain.models.media_asset import MediaAsset, MediaKind
    from sectra.domain.services.timeline_planning import assign_footage

    t, _ = ops.insert_video(Timeline(), SOURCE, 104, 108)
    t, _ = ops.add_audio(t, SOURCE, 0, 3, source_in=105)
    plan = plan_timeline(t, MEDIA)
    seg = MediaAsset(
        kind=MediaKind.SEGMENT, file="s.mp4", source_start=100, source_end=130, duration=30
    )
    assign_footage(plan, {asset_key(SOURCE): [seg]})
    [audio] = plan.audio
    assert (audio.asset, audio.source_in) == (asset_key(AssetRef(asset_id=seg.id)), 5)


def test_dragged_captions_sit_by_their_bottom_centre():
    t, _ = ops.insert_video(Timeline(), SOURCE, 0, 3, words=WORDS)
    t = t.model_copy(update={"captions": t.captions.model_copy(update={"y": 0.5, "x": 0.25})})
    ass = build_timeline_ass(plan_timeline(t, MEDIA))
    # 1080x1920: x 0.25 → 270, y 0.5 → 960
    assert "\\an2\\pos(270,960)" in ass


@needs_ffmpeg
def test_gaps_on_the_main_track_play_black_and_silent(tmp_path):
    t, a = ops.insert_video(Timeline(), SOURCE, 0, 1)
    t, b = ops.insert_video(t, SOURCE, 2, 3)
    t = ops.move(t, b, start=2.5)
    t = ops.move(t, a, start=0.5)
    plan = plan_timeline(t, {asset_key(SOURCE): MediaInfo(640, 360)})
    assert plan.duration == 3.5
    fonts = Path(__file__).parents[3] / "assets" / "fonts"
    ass = tmp_path / "t.ass"
    ass.write_text(build_timeline_ass(plan), encoding="utf-8")
    out = tmp_path / "gap.mp4"
    source = make_video(tmp_path / "source.mp4", 640, 360, seconds=5)
    args = build_timeline_command(plan, {asset_key(SOURCE): source}, ass, fonts, out)
    graph = args[args.index("-filter_complex") + 1]
    assert graph.count("color=c=black") == 2  # before the first clip and between them
    result = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", *args], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert float(_probe(out)["format"]["duration"]) == pytest.approx(3.5, abs=0.1)
