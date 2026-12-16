"""ffmpeg arguments rendering a ``TimelinePlan``: one filtergraph for the whole video.

Video, per main-track item: each speed piece is its own input (``-ss``/``-t`` before
``-i``, so only that stretch is decoded), retimed and joined; then framed (crop, tracking
moves and zooms as per-frame expressions, as before), colour-graded and, when keyframed,
placed on a black frame. Items join with ``concat``, or ``xfade``/``acrossfade`` where a
transition overlaps them. Overlay videos and stickers go on top in track order, then the
narrator, then libass draws text and captions (so captions never move or zoom).

Audio: the main track (per-item volume and fades), overlay videos' sound, then audio
items (music, voice-over, sound effects); ducked items pass a sidechain compressor keyed
by the voice before everything is mixed.

``frame_at`` renders one PNG at a project time instead (the MCP ``render_frame``)."""

import math
from pathlib import Path

from sectra.adapters.output.renderer.character_frames import bob_margin
from sectra.adapters.output.renderer.ffmpeg_command import _position, _zoom, filter_path
from sectra.domain.models.render import AudioPlan, LayerTransform, TimelinePlan, VisualPlan
from sectra.domain.models.timeline import Keyframe
from sectra.domain.services.keyframes import EASE_EXPRESSIONS
from sectra.domain.services.looks import look_params

SAMPLE_RATE = 48000
_AUDIO_FORMAT = f"aresample={SAMPLE_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo"
#: Our transition names → ffmpeg xfade's.
XFADE = {
    "fade": "fade",
    "dissolve": "dissolve",
    "wipeleft": "wipeleft",
    "wiperight": "wiperight",
    "slideup": "slideup",
    "slidedown": "slidedown",
    "zoomin": "zoomin",
    "blur": "hblur",
}


class _Graph:
    def __init__(self) -> None:
        self.inputs: list[str] = []
        self.filters: list[str] = []
        self._count = 0
        self._labels = 0

    def input(self, *args: str) -> int:
        self.inputs += args
        self._count += 1
        return self._count - 1

    def label(self, prefix: str) -> str:
        self._labels += 1
        return f"{prefix}{self._labels}"

    def add(self, chain: str) -> None:
        self.filters.append(chain)


def build_timeline_command(
    plan: TimelinePlan,
    paths: dict[str, Path],
    ass: Path,
    fonts_dir: Path,
    output: Path,
    character: Path | None = None,
    frame_at: float | None = None,
) -> list[str]:
    """``paths``: the file of every asset key in the plan."""
    audio = frame_at is None
    g = _Graph()
    base_v, base_a = _main_track(g, plan, paths, audio)
    layer_sounds: list[str] = []
    for layer in plan.layers:
        base_v, sound = _overlay_layer(g, plan, layer, paths, base_v, audio)
        if sound is not None:
            layer_sounds.append(sound)
    video = base_v
    if character is not None and plan.character is not None:
        box = plan.character
        index = g.input("-i", str(character))
        out = g.label("n")
        y = box.y - bob_margin(box.height)
        g.add(f"[{video}][{index}:v:0]overlay={box.x}:{y}:eof_action=pass:format=auto[{out}]")
        video = out
    g.add(
        f"[{video}]setsar=1,format=yuv420p,"
        f"subtitles=filename={filter_path(ass)}:fontsdir={filter_path(fonts_dir)}[video]"
    )
    if not audio:
        return g.inputs + [
            "-filter_complex", ";".join(g.filters),
            "-map", "[video]",
            "-ss", f"{_frame_seek(frame_at, plan.fps):.4f}", "-frames:v", "1", "-update", "1",
            str(output),
        ]  # fmt: skip
    mix = _audio_mix(g, plan, paths, base_a, layer_sounds)
    return g.inputs + [
        "-filter_complex", ";".join(g.filters),
        "-map", "[video]", "-map", f"[{mix}]",
        "-t", f"{plan.duration:.3f}",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-r", str(plan.fps),
        "-c:a", "aac", "-b:a", "192k", "-ar", str(SAMPLE_RATE), "-ac", "2",
        "-movflags", "+faststart",
        str(output),
    ]  # fmt: skip


# --- main track -----------------------------------------------------------------------


def _main_track(
    g: _Graph, plan: TimelinePlan, paths: dict[str, Path], audio: bool
) -> tuple[str, str | None]:
    if not plan.main:
        v = g.label("base")
        g.add(
            f"color=c=black:s={plan.width}x{plan.height}:r={plan.fps}:d={plan.duration:.3f},"
            f"format=yuv420p,settb=AVTB[{v}]"
        )
        a = None
        if audio:
            a = g.label("silence")
            g.add(f"anullsrc=r={SAMPLE_RATE}:cl=stereo,atrim=duration={plan.duration:.3f}[{a}]")
        return v, a
    acc_v: str | None = None
    acc_a: str | None = None
    cursor = 0.0
    half_frame = 0.5 / plan.fps

    def append(v: str, a: str | None) -> None:
        nonlocal acc_v, acc_a
        if acc_v is None:
            acc_v, acc_a = v, a
            return
        out_v = g.label("m")
        out_a = g.label("ma") if audio else None
        if audio:
            g.add(f"[{acc_v}][{acc_a}][{v}][{a}]concat=n=2:v=1:a=1[{out_v}][{out_a}]")
        else:
            g.add(f"[{acc_v}][{v}]concat=n=2:v=1:a=0[{out_v}]")
        acc_v, acc_a = out_v, out_a

    for item in plan.main:
        joined = acc_v is not None and item.transition and item.transition_duration > 0
        if not joined and item.start - cursor > half_frame:
            append(*_gap(g, plan, item.start - cursor, audio))  # empty time before it
        v, a = _item(g, plan, item, paths, audio, full_frame=True)
        if joined:
            out_v = g.label("m")
            out_a = g.label("ma") if audio else None
            d = f"{item.transition_duration:.3f}"
            g.add(
                f"[{acc_v}][{v}]xfade=transition={XFADE[item.transition]}:duration={d}:"
                f"offset={item.start:.3f}[{out_v}]"
            )
            if audio:
                g.add(f"[{acc_a}][{a}]acrossfade=d={d}[{out_a}]")
            acc_v, acc_a = out_v, out_a
        else:
            append(v, a)
        cursor = item.start + item.duration
    if plan.duration - cursor > half_frame:
        append(*_gap(g, plan, plan.duration - cursor, audio))  # video layers run on
    assert acc_v is not None
    return acc_v, acc_a


def _gap(g: _Graph, plan: TimelinePlan, seconds: float, audio: bool) -> tuple[str, str | None]:
    """Black, silent time on the main track (between clips, or after the last one while
    a video layer goes on)."""
    v = g.label("gap")
    g.add(
        f"color=c=black:s={plan.width}x{plan.height}:r={plan.fps}:d={seconds:.3f},"
        f"format=yuv420p,setsar=1,settb=AVTB[{v}]"
    )
    a = None
    if audio:
        a = g.label("gapa")
        g.add(
            f"anullsrc=r={SAMPLE_RATE}:cl=stereo,atrim=duration={seconds:.3f},{_AUDIO_FORMAT}[{a}]"
        )
    return v, a


def _item(
    g: _Graph,
    plan: TimelinePlan,
    item: VisualPlan,
    paths: dict[str, Path],
    audio: bool,
    full_frame: bool,
) -> tuple[str, str | None]:
    """A video item's picture (pane-sized, or the full frame for the main track) and
    sound, both starting at 0."""
    vs: list[str] = []
    av: list[str] = []
    for piece in item.pieces:
        length = piece.source_end - piece.source_start
        path = paths[piece.file or item.asset]
        seek = piece.source_start - piece.offset
        if path.suffix.lower() in _STILLS:
            # A still photo used as a clip: held for the piece's length.
            index = g.input(
                "-loop", "1", "-framerate", str(plan.fps), "-t", f"{length:.3f}", "-i", str(path)
            )
        else:
            index = g.input("-ss", f"{max(seek, 0):.3f}", "-t", f"{length:.3f}", "-i", str(path))
        v = g.label("pv")
        g.add(f"[{index}:v:0]setpts=(PTS-STARTPTS)/{piece.rate:g},fps={plan.fps},settb=AVTB[{v}]")
        vs.append(v)
        if audio:
            a = g.label("pa")
            out_length = length / piece.rate
            if item.has_audio:
                g.add(
                    f"[{index}:a:0]asetpts=PTS-STARTPTS,{_atempo(piece.rate)}{_AUDIO_FORMAT},"
                    f"apad,atrim=duration={out_length:.3f}[{a}]"
                )
            else:
                g.add(f"anullsrc=r={SAMPLE_RATE}:cl=stereo,atrim=duration={out_length:.3f}[{a}]")
            av.append(a)
    raw_v = g.label("iv")
    raw_a = g.label("ia") if audio else None
    if len(vs) == 1:
        g.add(f"[{vs[0]}]null[{raw_v}]")
        if audio:
            g.add(f"[{av[0]}]anull[{raw_a}]")
    elif audio:
        pairs = "".join(f"[{v}][{a}]" for v, a in zip(vs, av, strict=True))
        g.add(f"{pairs}concat=n={len(vs)}:v=1:a=1[{raw_v}][{raw_a}]")
    else:
        g.add(f"{''.join(f'[{v}]' for v in vs)}concat=n={len(vs)}:v=1:a=0[{raw_v}]")

    framed = _frame(g, item, raw_v)
    graded = _grade(g, item, framed)
    picture = graded
    if full_frame:
        if not item.transform.is_identity:
            picture = _on_black(g, plan, item, graded)
        # concat and xfade need identical formats and timebases on every item.
        normal = g.label("nv")
        # fps last would leave a 1/fps timebase, but concat outputs AVTB: an xfade after
        # a plain cut then saw two timebases and refused to configure.
        g.add(f"[{picture}]format=yuv420p,setsar=1,fps={plan.fps},settb=AVTB[{normal}]")
        picture = normal
    sound = _sound(g, item, raw_a) if audio else None
    return picture, sound


def _frame(g: _Graph, item: VisualPlan, raw: str) -> str:
    """Crop, scale to the pane and zoom: one pane, two stacked (split screen), or the
    gameplay pane with the facecam box on top (streamer mode)."""
    width, height = item.pane_width, item.pane_height
    pane_height = height // max(len(item.crops), 1)
    panes = [
        f"crop={c.width}:{c.height}:{_position(item.crop_moves, c.x, 'x')}:"
        f"{_position(item.crop_moves, c.y, 'y')},scale={width}:{pane_height}:flags=lanczos"
        f"{_zoom(item.zooms, width, pane_height)},setsar=1"
        for c in item.crops
    ]
    out = g.label("f")
    if item.pip is not None:
        pip, src = item.pip, item.pip.source
        main, cam, game, face = (g.label(p) for p in ("fm", "fc", "fg", "ff"))
        g.add(f"[{raw}]split=2[{main}][{cam}]")
        g.add(f"[{main}]{panes[0]}[{game}]")
        g.add(
            f"[{cam}]crop={src.width}:{src.height}:{src.x}:{src.y},"
            f"scale={pip.width}:{pip.height}:flags=lanczos,setsar=1[{face}]"
        )
        g.add(f"[{game}][{face}]overlay={pip.x}:{pip.y}[{out}]")
    elif len(panes) == 2:
        left, right, top, bottom = (g.label(p) for p in ("fl", "fr", "ft", "fb"))
        g.add(f"[{raw}]split=2[{left}][{right}]")
        g.add(f"[{left}]{panes[0]}[{top}]")
        g.add(f"[{right}]{panes[1]}[{bottom}]")
        g.add(f"[{top}][{bottom}]vstack=inputs=2[{out}]")
    else:
        g.add(f"[{raw}]{panes[0]}[{out}]")
    return out


def _grade(g: _Graph, item: VisualPlan, framed: str) -> str:
    params = look_params(item.look)
    if params.neutral:
        return framed
    filters = []
    if (params.brightness, params.contrast, params.saturation) != (0, 1, 1):
        filters.append(
            f"eq=brightness={params.brightness:g}:contrast={params.contrast:g}:"
            f"saturation={params.saturation:g}"
        )
    if params.kelvin != 6500:
        filters.append(f"colortemperature=temperature={params.kelvin:g}")
    out = g.label("g")
    g.add(f"[{framed}]{','.join(filters)}[{out}]")
    return out


def _on_black(g: _Graph, plan: TimelinePlan, item: VisualPlan, picture: str) -> str:
    """A main-track item with a placement/keyframes: drawn transformed over black."""
    canvas = g.label("k")
    g.add(
        f"color=c=black:s={plan.width}x{plan.height}:r={plan.fps}:d={item.duration:.3f},"
        f"settb=AVTB[{canvas}]"
    )
    layer = _transformed(g, plan, item.transform, picture, 1.0)
    out = g.label("kb")
    x, y = _placement_xy(item.transform, plan, 0.0)
    g.add(f"[{canvas}][{layer}]overlay=x='{x}':y='{y}':eof_action=pass:format=auto,"
          f"format=yuv420p[{out}]")  # fmt: skip
    return out


def _sound(g: _Graph, item: VisualPlan, raw: str) -> str:
    filters = []
    if item.volume != 1:
        filters.append(f"volume={item.volume:g}")
    if item.fade_in > 0:
        filters.append(f"afade=t=in:st=0:d={item.fade_in:.3f}")
    if item.fade_out > 0:
        start = max(item.duration - item.fade_out, 0)
        filters.append(f"afade=t=out:st={start:.3f}:d={item.fade_out:.3f}")
    if not filters:
        return raw
    out = g.label("s")
    g.add(f"[{raw}]{','.join(filters)}[{out}]")
    return out


def _atempo(rate: float) -> str:
    """atempo takes 0.5..2 per instance; chain them for slower or faster."""
    if rate == 1:
        return ""
    parts = []
    remaining = rate
    while remaining > 2:
        parts.append("atempo=2")
        remaining /= 2
    while remaining < 0.5:
        parts.append("atempo=0.5")
        remaining /= 0.5
    parts.append(f"atempo={remaining:.6g}")
    return ",".join(parts) + ","


def _frame_seek(at: float, fps: int) -> float:
    """Output seek for the frame on screen at ``at``: -ss keeps the first frame at or
    after the time, so aim a quarter frame before that frame's start (rounding ``at``
    itself could land just past the last frame)."""
    frame = math.floor(max(at, 0) * fps + 1e-6)
    return max((frame - 0.25) / fps, 0.0)


#: Image files: looped instead of seeked.
_STILLS = {".png", ".jpg", ".jpeg", ".webp"}


# --- layers (overlay videos, stickers) ------------------------------------------------


def _overlay_layer(
    g: _Graph,
    plan: TimelinePlan,
    layer: VisualPlan,
    paths: dict[str, Path],
    base: str,
    audio: bool,
) -> tuple[str, str | None]:
    """The layer drawn over ``base``; returns the new base and the layer's sound
    (delayed to where it starts), if it has any."""
    sound = None
    if layer.pieces:
        with_sound = audio and layer.has_audio and layer.volume > 0
        picture, raw_sound = _item(g, plan, layer, paths, audio=with_sound, full_frame=False)
        if raw_sound is not None:
            sound = g.label("ld")
            g.add(f"[{raw_sound}]adelay={round(layer.start * 1000)}:all=1[{sound}]")
    else:
        index = g.input(
            "-loop", "1", "-framerate", str(plan.fps), "-t", f"{layer.duration:.3f}",
            "-i", str(paths[layer.asset]),
        )  # fmt: skip
        picture = g.label("st")
        g.add(
            f"[{index}:v:0]scale={layer.pane_width}:{layer.pane_height}:flags=lanczos,"
            f"format=yuva420p,setsar=1,settb=AVTB[{picture}]"
        )
    moved = _transformed(g, plan, layer.transform, picture, layer.transform.placement.scale)
    shifted = g.label("ls")
    g.add(f"[{moved}]setpts=PTS+{layer.start:.3f}/TB[{shifted}]")
    out = g.label("lo")
    x, y = _placement_xy(layer.transform, plan, layer.start)
    end = layer.start + layer.duration
    g.add(
        f"[{base}][{shifted}]overlay=x='{x}':y='{y}':"
        f"enable='between(t,{layer.start:.3f},{end:.3f})':eof_action=pass:format=auto[{out}]"
    )
    return out, sound


def _transformed(
    g: _Graph,
    plan: TimelinePlan,
    transform: LayerTransform,
    picture: str,
    pane_scale: float,
) -> str:
    """Opacity, rotation and size over the item's own time (it starts at 0). In this
    order: geq can't follow a frame-varying scale. ``pane_scale``: the placement scale
    the picture was cut at (1 = the full frame width)."""
    frames, base = transform.keyframes, transform.placement
    filters = ["format=yuva420p"]
    opacity = _expr(frames, "opacity", base.opacity, "T")
    if opacity != "1":
        if frames and len({k.placement.opacity for k in frames}) > 1:
            filters.append(
                f"geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':a='alpha(X,Y)*({opacity})'"
            )
        else:
            filters.append(f"colorchannelmixer=aa={float(opacity):g}")
    rotation = _expr(frames, "rotation", base.rotation, "t")
    if rotation != "0":
        filters.append(
            # A transparent fill, not c=none: "none" leaves the reused frame buffer
            # unpainted, so every earlier angle smears into the corners.
            f"rotate=a='({rotation})*PI/180':ow='hypot(iw,ih)':oh=ow:c=black@0"
        )
    scale = _expr(frames, "scale", base.scale, "t")
    if scale != f"{pane_scale:g}":
        factor = f"(({scale})/{pane_scale:g})"
        filters.append(f"scale=w='2*trunc(iw*{factor}/2)':h='2*trunc(ih*{factor}/2)':eval=frame")
    out = g.label("t")
    g.add(f"[{picture}]{','.join(filters)}[{out}]")
    return out


def _placement_xy(transform: LayerTransform, plan: TimelinePlan, start: float) -> tuple[str, str]:
    """overlay's x/y: the layer's centre at the placement (``t`` is project time, so
    item-time keyframes are shifted by ``start``)."""
    frames, base = transform.keyframes, transform.placement
    time = f"(t-{start:.3f})" if start else "t"
    x = _expr(frames, "x", base.x, time)
    y = _expr(frames, "y", base.y, time)
    return f"({x})*W-w/2", f"({y})*H-h/2"


def _expr(frames: list[Keyframe], field: str, base: float, t: str) -> str:
    """A placement field as an expression of time ``t``: constant without keyframes,
    else held before the first and after the last, eased in between."""
    if not frames:
        return f"{base:g}"
    frames = sorted(frames, key=lambda k: k.at)
    values = [getattr(k.placement, field) for k in frames]
    if len(set(values)) == 1:
        return f"{values[0]:g}"
    expr = f"{values[-1]:g}"
    for a, b, va, vb in reversed(list(zip(frames, frames[1:], values, values[1:], strict=False))):
        progress = f"clip(({t}-{a.at:.3f})/{b.at - a.at:.3f},0,1)"
        eased = EASE_EXPRESSIONS[a.ease].replace("P", progress)
        expr = f"if(lt({t},{b.at:.3f}),{va:g}+({vb - va:g})*{eased},{expr})"
    return f"if(lt({t},{frames[0].at:.3f}),{values[0]:g},{expr})"


# --- audio ----------------------------------------------------------------------------


def _audio_mix(
    g: _Graph,
    plan: TimelinePlan,
    paths: dict[str, Path],
    main: str | None,
    layer_sounds: list[str],
) -> str:
    voices = [main, *layer_sounds] if main else layer_sounds
    voice = voices[0]
    if len(voices) > 1:
        voice = g.label("voice")
        g.add(
            f"{''.join(f'[{v}]' for v in voices)}amix=inputs={len(voices)}:duration=first:"
            f"normalize=0[{voice}]"
        )
    ducked = [_audio_item(g, item, paths) for item in plan.audio if item.duck]
    beds = [_audio_item(g, item, paths) for item in plan.audio if not item.duck]
    if ducked:
        speech, key, music, bed = (g.label(p) for p in ("sp", "key", "dk", "bed"))
        g.add(f"[{voice}]asplit=2[{speech}][{key}]")
        if len(ducked) > 1:
            g.add(
                f"{''.join(f'[{d}]' for d in ducked)}amix=inputs={len(ducked)}:"
                f"duration=longest:normalize=0[{music}]"
            )
        else:
            g.add(f"[{ducked[0]}]anull[{music}]")
        # The voice keys a compressor on the music: louder speech, quieter music.
        g.add(
            f"[{music}][{key}]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=400[{bed}]"
        )
        voice = speech
        beds.append(bed)
    if not beds:
        return voice
    mix = g.label("mix")
    g.add(
        f"[{voice}]{''.join(f'[{b}]' for b in beds)}amix=inputs={len(beds) + 1}:"
        f"duration=first:normalize=0[{mix}]"
    )
    return mix


def _audio_item(g: _Graph, item: AudioPlan, paths: dict[str, Path]) -> str:
    args = ["-stream_loop", "-1"] if item.loop else []
    if item.source_in > 0:
        args += ["-ss", f"{item.source_in:.3f}"]
    index = g.input(*args, "-i", str(paths[item.asset]))
    filters = [
        f"atrim=duration={item.duration:.3f}",
        "asetpts=PTS-STARTPTS",
        _AUDIO_FORMAT,
    ]
    if item.volume != 1:
        filters.append(f"volume={item.volume:g}")
    if item.fade_in > 0:
        filters.append(f"afade=t=in:st=0:d={item.fade_in:.3f}")
    if item.fade_out > 0:
        start = max(item.duration - item.fade_out, 0)
        filters.append(f"afade=t=out:st={start:.3f}:d={item.fade_out:.3f}")
    if item.start > 0:
        filters.append(f"adelay={round(item.start * 1000)}:all=1")
    out = g.label("au")
    g.add(f"[{index}:a:0]{','.join(filters)}[{out}]")
    return out
