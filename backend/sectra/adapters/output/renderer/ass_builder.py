"""Captions and overlays as an ASS script for libass. Sizes and positions mirror the
browser preview (frontend/src/styles.css), where text is sized in cqmin: 1/100 of the
frame's shorter side."""

from sectra.domain.enums.caption_style_enum import CaptionStyle
from sectra.domain.enums.overlay_style_enum import OverlayStyle
from sectra.domain.models.render import CaptionCue, RenderPlan, TextPlan, TimelinePlan
from sectra.domain.models.timeline import Placement
from sectra.domain.services.keyframes import placement_at
from sectra.domain.services.text_animation import (
    ENTER_SECONDS,
    EXIT_SECONDS,
    POP_SECONDS,
    SLIDE_DISTANCE,
    STEP_SECONDS,
    typewriter_seconds,
)

#: libass sizes text by the font's Windows ascent + descent, not its em square; for
#: Montserrat that is (1109 + 453) / 1000 em. Measured: a 400-size "H" renders 179 px
#: tall with a 0.7 em cap height.
ASS_SIZE_PER_EM = 1.562
EXTRA_BOLD = "Montserrat ExtraBold"
SEMI_BOLD = "Montserrat SemiBold"
WHITE = "&H00FFFFFF"  # style colours are &HAABBGGRR
#: Inline colour overrides are written \c&HBBGGRR&.
HIGHLIGHT_OVERRIDE = "&H4DE1FF&"  # #ffe14d
WHITE_OVERRIDE = "&HFFFFFF&"

_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, \
Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, \
Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{styles}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def build_ass(plan: RenderPlan) -> str:
    lines = _script(plan.width, plan.height, plan.caption_style, plan.caption_y, plan.captions)
    width, height = plan.width, plan.height
    for overlay in plan.overlays:
        name = "title" if overlay.style is OverlayStyle.TITLE else "label"
        position = f"{{\\an5\\pos({round(overlay.x * width)},{round(overlay.y * height)})}}"
        lines.append(
            _dialogue(1, overlay.start, overlay.end, name, position + _escape(overlay.text))
        )
    return "\n".join(lines) + "\n"


def build_timeline_ass(plan: TimelinePlan) -> str:
    """Captions plus the timeline's text items, with their animations and keyframes."""
    lines = _script(
        plan.width,
        plan.height,
        plan.caption_style,
        plan.caption_y,
        plan.captions,
        plan.caption_x,
    )
    for layer, text in enumerate(plan.texts, start=1):
        lines += _text_events(text, plan.width, plan.height, layer)
    return "\n".join(lines) + "\n"


def _script(
    width: int,
    height: int,
    caption_style: CaptionStyle,
    caption_y: float | None,
    captions: list[CaptionCue],
    caption_x: float = 0.5,
) -> list[str]:
    """Header, styles and the caption events."""
    cqmin = min(width, height) / 100
    margin = round(width * 0.07)  # captions wrap at 86% of the width, like the preview

    def style(
        name,
        font,
        em_cqmin,
        border_style,
        outline,
        shadow,
        back,
        outline_colour="&H00000000",
        alignment=5,
    ):
        size = round(em_cqmin * cqmin * ASS_SIZE_PER_EM, 1)
        return (
            f"Style: {name},{font},{size},{WHITE},{WHITE},{outline_colour},{back},0,0,0,0,"
            f"100,100,0,0,{border_style},{round(outline, 1)},{round(shadow, 1)},{alignment},"
            f"{margin},{margin},0,1"
        )

    styles = [
        # 0.9cqmin stroke painted under the fill shows 0.45cqmin of outline.
        style("bold", EXTRA_BOLD, 7, 1, 0.45 * cqmin, 0, "&H00000000", alignment=8),
        style("clean", SEMI_BOLD, 4.6, 1, 0, 0.3 * cqmin, "&H26000000", alignment=2),
        style("boxed", SEMI_BOLD, 4.6, 3, 1.0 * cqmin, 0, "&H59000000", "&H59000000", alignment=2),
        style("title", EXTRA_BOLD, 5.5, 3, 1.2 * cqmin, 0, "&H4D000000", "&H4D000000"),
        style("label", SEMI_BOLD, 4, 1, 0, 0.3 * cqmin, "&H26000000"),
    ]
    lines = [_HEADER.format(width=width, height=height, styles="\n".join(styles))]

    centre = width // 2
    # A set caption_y anchors the block's bottom edge there (e.g. above a narrator).
    anchored = (
        f"{{\\an2\\pos({round(width * caption_x)},{round(height * caption_y)})}}"
        if caption_y is not None
        else None
    )
    if caption_style is CaptionStyle.BOLD_HIGHLIGHT:
        position = anchored or f"{{\\an8\\pos({centre},{round(height * 0.62)})}}"
        for cue in captions:
            words = [_escape(w.text).upper() for w in cue.words]
            # One event per spoken word, with that word highlighted.
            for i, word in enumerate(cue.words):
                start = cue.start if i == 0 else word.start
                end = cue.words[i + 1].start if i + 1 < len(cue.words) else cue.end
                if end <= start:
                    continue
                text = " ".join(
                    f"{{\\c{HIGHLIGHT_OVERRIDE}}}{w}{{\\c{WHITE_OVERRIDE}}}" if j == i else w
                    for j, w in enumerate(words)
                )
                lines.append(_dialogue(0, start, end, "bold", position + text))
    elif caption_style is not CaptionStyle.NONE:
        position = anchored or f"{{\\an2\\pos({centre},{round(height * 0.91)})}}"
        for cue in captions:
            text = " ".join(_escape(w.text) for w in cue.words)
            lines.append(_dialogue(0, cue.start, cue.end, caption_style.value, position + text))

    return lines


def _text_events(text: TextPlan, width: int, height: int, layer: int) -> list[str]:
    """One text item: straight steps between keyframes (or one event when it stands
    still), with its in/out animation on the first/last steps."""
    item = text.item
    style = "title" if item.style is OverlayStyle.TITLE else "label"
    length = text.end - text.start
    if length <= 0:
        return []
    cuts = {0.0, length}
    frames = sorted(k.at for k in item.keyframes)
    if len(frames) > 1:
        for a, b in zip(frames, frames[1:], strict=False):
            steps = max(1, round((b - a) / STEP_SECONDS))
            cuts.update(a + (b - a) * i / steps for i in range(steps + 1))
    if item.animation_in in ("pop", "slide-up", "typewriter"):
        cuts.add(min(_enter(item.animation_in, length), length))
    if item.animation_out in ("pop", "slide-up"):
        cuts.add(max(length - EXIT_SECONDS, 0.0))
    times = sorted(t for t in cuts if 0 <= t <= length)
    body = _escape(item.text)
    events = []
    for index, (a, b) in enumerate(zip(times, times[1:], strict=False)):
        if b - a < 0.005:
            continue
        p0 = placement_at(item.placement, item.keyframes, a)
        p1 = placement_at(item.placement, item.keyframes, b)
        tags = _move(p0, p1, a, b, width, height, item, length)
        tags += _transform(p0, p1, b - a)
        if index == 0 and item.animation_in == "fade":
            tags += f"\\fad({round(ENTER_SECONDS * 1000)},0)"
        if b >= length - 1e-6 and item.animation_out == "fade":
            tags += f"\\fad(0,{round(EXIT_SECONDS * 1000)})"
        if index == 0 and item.animation_in == "fade" and b >= length - 1e-6:
            tags = tags.replace(
                f"\\fad({round(ENTER_SECONDS * 1000)},0)\\fad(0,{round(EXIT_SECONDS * 1000)})",
                f"\\fad({round(ENTER_SECONDS * 1000)},{round(EXIT_SECONDS * 1000)})",
            )
        tags += _pop(item, a, b, length, p0)
        content = body
        if item.animation_in == "typewriter" and a < typewriter_seconds(length):
            content = _typewriter(body, typewriter_seconds(length), a, b)
        events.append(
            _dialogue(layer, text.start + a, text.start + b, style, f"{{{tags}}}{content}")
        )
    return events


def _enter(animation: str, length: float) -> float:
    if animation == "pop":
        return POP_SECONDS
    if animation == "typewriter":
        return typewriter_seconds(length)
    return ENTER_SECONDS


def _move(
    p0: Placement, p1: Placement, a: float, b: float, width: int, height: int, item, length: float
) -> str:
    """Position over the step, plus the slide-up travel inside its window."""

    def slide(t: float) -> float:
        offset = 0.0
        if item.animation_in == "slide-up" and t < ENTER_SECONDS:
            offset += SLIDE_DISTANCE * (1 - t / ENTER_SECONDS)
        if item.animation_out == "slide-up" and t > length - EXIT_SECONDS:
            offset -= SLIDE_DISTANCE * (t - (length - EXIT_SECONDS)) / EXIT_SECONDS
        return offset

    x0, y0 = round(p0.x * width), round((p0.y + slide(a)) * height)
    x1, y1 = round(p1.x * width), round((p1.y + slide(b - 1e-9)) * height)
    if (x0, y0) == (x1, y1):
        return f"\\an5\\pos({x0},{y0})"
    return f"\\an5\\move({x0},{y0},{x1},{y1})"


def _transform(p0: Placement, p1: Placement, span: float) -> str:
    """Scale, rotation (ASS turns counter-clockwise) and opacity at the step's start,
    tweened to its end."""
    start = _visual_tags(p0)
    end = _visual_tags(p1)
    if start == end:
        return start
    return start + f"\\t(0,{round(span * 1000)},{end})"


def _visual_tags(p: Placement) -> str:
    scale = round(p.scale * 100, 1)
    alpha = round((1 - p.opacity) * 255)
    return f"\\fscx{scale:g}\\fscy{scale:g}\\frz{-p.rotation:g}\\alpha&H{alpha:02X}&"


def _pop(item, a: float, b: float, length: float, p: Placement) -> str:
    full = round(p.scale * 100, 1)
    if item.animation_in == "pop" and a < POP_SECONDS:
        return f"\\fscx0\\fscy0\\t(0,{round((b - a) * 1000)},\\fscx{full:g}\\fscy{full:g})"
    if item.animation_out == "pop" and b > length - EXIT_SECONDS + 1e-6:
        return f"\\t(0,{round((b - a) * 1000)},\\fscx0\\fscy0)"
    return ""


def _typewriter(body: str, reveal: float, a: float, b: float) -> str:
    """Letters appear one by one over ``reveal`` seconds: karaoke timing with an
    invisible "unsung" colour. ``a``..``b`` is this step of the event."""
    letters = list(body)
    if not letters:
        return body
    per = reveal / len(letters)
    shown = [ch for i, ch in enumerate(letters) if (i + 1) * per <= a + 1e-9]
    rest = letters[len(shown) :]
    parts = ["".join(shown)]
    for ch in rest:
        parts.append(f"{{\\k{max(1, round(per * 100))}}}{ch}")
    return "{\\2a&HFF&}" + "".join(parts)


def _dialogue(layer: int, start: float, end: float, style: str, text: str) -> str:
    return f"Dialogue: {layer},{_ass_time(start)},{_ass_time(end)},{style},,0,0,0,,{text}"


def _ass_time(seconds: float) -> str:
    centis = round(max(0.0, seconds) * 100)
    hours, rest = divmod(centis, 360_000)
    minutes, rest = divmod(rest, 6_000)
    secs, centis = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def _escape(text: str) -> str:
    """Braces start override blocks and backslashes start escapes in ASS."""
    return text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", "\\N").strip()
