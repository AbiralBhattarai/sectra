"""Draws Sectra's narrator characters as layered SVGs (stdlib only).

    python scripts/make_characters.py            # writes assets/characters/<name>/

Every layer shares one 1000x1500 canvas, so they stack in place:
  base/<expression>.svg  the whole figure with eyes, brows and nose, no mouth
  mouth/<A-H,X>.svg      Rhubarb Lip Sync mouth shapes (lips, teeth; Sam's moustache)
  blink.svg              closed eyelids, painted in the same skin as the face
  preview.svg            neutral face with the resting mouth, for the UI

The bodies are stick figures (white, outlined in near-black, so they read on a black
screen and on bright gameplay alike). The heads are drawn semi-realistically: shaded
skin, irises and lids, a nose, lips, hair with highlights. Every gradient uses
user-space coordinates, so a layer drawn over the face (the blink) lands on exactly the
colour underneath. Tweak the looks below and re-run (`make characters`).
"""

import json
from dataclasses import dataclass
from pathlib import Path

W, H = 1000, 1500
CX = 500
EYES = ((418, 422), (582, 422))
MOUTH = (500, 556)
SKIN = "#ffffff"  # the stick body's colour (per character, see BODY_SKINS)
INK = "#151515"
LASH = "#1d120f"
#: Narrows every head layer (face, hair, mouths, blink) about the centre line.
HEAD_TRANSFORM = f"translate({CX} 0) scale(0.92 1) translate({-CX} 0)"
BODY_OUTLINE = 36
BODY_LINE = 22

EXPRESSIONS = ("neutral", "happy", "sad", "angry", "shocked", "smug")
MOUTHS = ("A", "B", "C", "D", "E", "F", "G", "H", "X")


@dataclass(frozen=True)
class Look:
    skin: tuple[str, str, str]  # highlight, mid, shadow
    line: str  # outlines and creases on the skin
    lips: tuple[str, str, str]  # upper lip, lower lip, the line between them
    iris: tuple[str, str]  # inner, outer
    brow: str
    hair: tuple[str, str, str]  # highlight, mid, shadow
    jaw: str  # "male" | "square" | "female"
    lashes: bool


LOOKS = {
    "guy": Look(
        skin=("#f0c7a4", "#d8a07a", "#a8704f"),
        line="#5c3423",
        lips=("#a8645a", "#bd7a6d", "#5a2a24"),
        iris=("#9a6a3c", "#3f2412"),
        brow="#1f1814",
        hair=("#4a3d34", "#221b17", "#110d0b"),
        jaw="male",
        lashes=False,
    ),
    "girl": Look(
        skin=("#fde2cf", "#f0c4a8", "#cf977a"),
        line="#7a4632",
        lips=("#b85f66", "#cf7a7f", "#6a2a30"),
        iris=("#8fa257", "#3d4d1f"),
        brow="#4b2a17",
        hair=("#b07a4e", "#7a4a2b", "#43240f"),
        jaw="female",
        lashes=True,
    ),
    "gent": Look(
        skin=("#fde6d6", "#f1cbb3", "#cf9c82"),
        line="#7d4a36",
        lips=("#b06a66", "#c48079", "#5e2c28"),
        iris=("#7fb0dc", "#2b5585"),
        brow="#9a7426",
        hair=("#f7dc93", "#dcb457", "#9c7426"),
        jaw="square",
        lashes=False,
    ),
    "lady": Look(
        skin=("#fff0e8", "#f6d7c8", "#d9a796"),
        line="#86503f",
        lips=("#a83f52", "#c25366", "#5c1a28"),
        iris=("#a7774a", "#4e2f17"),
        brow="#43230f",
        hair=("#9b6440", "#6b3e22", "#3b1e0b"),
        jaw="female",
        lashes=True,
    ),
}

#: The stick body's colour per character (default white).
BODY_SKINS = {"lady": "#fbeee6"}


# ---------------------------------------------------------------- helpers


def svg(*parts: str, defs: str = "") -> str:
    body_ = "\n  ".join(p for p in parts if p)
    defs_block = f"<defs>{defs}</defs>\n  " if defs else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
        f'width="{W}" height="{H}">\n  {defs_block}{body_}\n</svg>\n'
    )


def line(points: list[tuple[float, float]], colour: str, width: float) -> str:
    d = "M " + " L ".join(f"{x} {y}" for x, y in points)
    return (
        f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="{width}" '
        'stroke-linecap="round" stroke-linejoin="round"/>'
    )


def stroke(d: str, width: float = 12, colour: str = INK, opacity: float = 1, extra: str = "") -> str:
    alpha = f' opacity="{opacity}"' if opacity < 1 else ""
    return (
        f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="{width}" '
        f'stroke-linecap="round" stroke-linejoin="round"{alpha}{extra}/>'
    )


def fill(d: str, colour: str, extra: str = "") -> str:
    return f'<path d="{d}" fill="{colour}"{extra}/>'


def soft(d: str, colour: str, opacity: float, blur: str = "b6", width: float = 0) -> str:
    """A blurred shape (or a blurred stroke, with `width`), for shading."""
    if width:
        return stroke(d, width, colour, opacity, f' filter="url(#{blur})"')
    return fill(d, colour, f' opacity="{opacity}" filter="url(#{blur})"')


def ellipse(cx: float, cy: float, rx: float, ry: float) -> str:
    """An ellipse as path data, so it goes through `fill`/`soft` and into clip paths."""
    return f"M {f(cx - rx)} {f(cy)} A {f(rx)} {f(ry)} 0 1 0 {f(cx + rx)} {f(cy)} A {f(rx)} {f(ry)} 0 1 0 {f(cx - rx)} {f(cy)} Z"


def cubic(p0, p1, p2, p3, t: float) -> tuple[float, float]:
    u = 1 - t
    return (
        u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
        u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1],
    )


def rand(seed: int):
    """Park–Miller, so hair and beard texture come out the same on every run."""
    state = seed

    def next_value() -> float:
        nonlocal state
        state = state * 16807 % 2147483647
        return state / 2147483647

    return next_value


def f(n: float) -> str:
    return f"{n:.1f}".removesuffix(".0")


# ---------------------------------------------------------------- shared defs


def blur_defs() -> str:
    return "".join(
        f'<filter id="{name}" x="-1" y="-1" width="3" height="3">'
        f'<feGaussianBlur stdDeviation="{dev}"/></filter>'
        for name, dev in (("b2", 1.5), ("b3", 3), ("b6", 6), ("b14", 14))
    )


def skin_defs(look: Look) -> str:
    light, mid, dark = look.skin
    return (
        '<radialGradient id="skin" gradientUnits="userSpaceOnUse" cx="476" cy="380" r="330" '
        'fx="450" fy="330">'
        f'<stop offset="0" stop-color="{light}"/><stop offset="0.58" stop-color="{mid}"/>'
        f'<stop offset="1" stop-color="{dark}"/></radialGradient>'
        f'<clipPath id="face"><path d="{face_path(look.jaw)}"/></clipPath>'
    )


def eye_defs(look: Look) -> str:
    inner, outer = look.iris
    parts = []
    for i, (x, y) in enumerate(EYES):
        parts.append(
            f'<radialGradient id="iris{i}" gradientUnits="userSpaceOnUse" cx="{x}" cy="{y + 2}" r="19">'
            f'<stop offset="0.3" stop-color="{inner}"/><stop offset="1" stop-color="{outer}"/>'
            "</radialGradient>"
            f'<radialGradient id="white{i}" gradientUnits="userSpaceOnUse" cx="{x}" cy="{y + 4}" r="40">'
            '<stop offset="0.45" stop-color="#f7f2ed"/><stop offset="1" stop-color="#cdbfb6"/>'
            "</radialGradient>"
        )
    return "".join(parts)


def hair_defs(look: Look) -> str:
    light, mid, dark = look.hair
    return (
        '<linearGradient id="hair" gradientUnits="userSpaceOnUse" x1="420" y1="120" x2="600" y2="520">'
        f'<stop offset="0" stop-color="{light}"/><stop offset="0.45" stop-color="{mid}"/>'
        f'<stop offset="1" stop-color="{dark}"/></linearGradient>'
        '<linearGradient id="hairback" gradientUnits="userSpaceOnUse" x1="0" y1="200" x2="0" y2="800">'
        f'<stop offset="0" stop-color="{mid}"/><stop offset="1" stop-color="{dark}"/></linearGradient>'
    )


# ---------------------------------------------------------------- head


def face_path(jaw: str) -> str:
    """The face's outline: skull, temples, cheeks, jaw and chin (around y 660)."""
    if jaw == "square":
        return (
            "M 500 158 C 606 158 682 236 686 360 "
            "C 690 440 684 520 668 566 C 652 606 618 636 572 652 "
            "Q 500 668 428 652 C 382 636 348 606 332 566 C 316 520 310 440 314 360 "
            "C 318 236 394 158 500 158 Z"
        )
    if jaw == "female":
        return (
            "M 500 160 C 604 160 678 236 684 360 "
            "C 686 450 670 530 640 582 C 610 628 556 660 500 662 "
            "C 444 660 390 628 360 582 C 330 530 314 450 316 360 "
            "C 322 236 396 160 500 160 Z"
        )
    return (
        "M 500 158 C 606 158 682 236 686 360 "
        "C 688 450 678 520 656 570 C 630 620 584 652 528 658 "
        "Q 500 662 472 658 C 416 652 370 620 344 570 C 322 520 312 450 314 360 "
        "C 318 236 394 158 500 158 Z"
    )


def lower_jaw(jaw: str) -> str:
    if jaw == "square":
        return "M 332 566 C 348 606 382 636 428 652 Q 500 668 572 652 C 618 636 652 606 668 566"
    if jaw == "female":
        return "M 360 582 C 390 628 444 660 500 662 C 556 660 610 628 640 582"
    return "M 344 570 C 370 620 416 652 472 658 Q 500 662 528 658 C 584 652 630 620 656 570"


def ears(look: Look) -> str:
    parts = []
    for side in (-1, 1):
        x = CX + side * 182
        d = (
            f"M {x - side * 6} 404 C {x + side * 26} 384 {x + side * 44} 420 {x + side * 38} 462 "
            f"C {x + side * 34} 498 {x + side * 18} 520 {x - side * 6} 516 Z"
        )
        inner = (
            f"M {x + side * 4} 420 C {x + side * 26} 414 {x + side * 30} 444 {x + side * 22} 470 "
            f"C {x + side * 16} 488 {x + side * 6} 490 {x + side * 6} 476"
        )
        parts.append(
            fill(d, "url(#skin)")
            + stroke(d, 4, look.line)
            + stroke(inner, 3.5, look.line, 0.55)
        )
    return "".join(parts)


def head(look: Look) -> str:
    """Ears, the face and its modelling (the shading is clipped to the face)."""
    dark = look.skin[2]
    shading = (
        soft(ellipse(330, 380, 34, 110), dark, 0.45, "b14")  # temples
        + soft(ellipse(670, 380, 34, 110), dark, 0.45, "b14")
        + soft(ellipse(360, 540, 30, 70), dark, 0.3, "b14")  # under the cheekbones
        + soft(ellipse(640, 540, 30, 70), dark, 0.3, "b14")
        + soft(ellipse(470, 290, 80, 46), "#ffffff", 0.2, "b14")  # forehead
        + soft(ellipse(380, 470, 40, 26), "#ffffff", 0.14, "b14")  # cheekbones
        + soft(ellipse(620, 470, 40, 26), "#ffffff", 0.14, "b14")
        + soft(ellipse(500, 632, 34, 14), "#ffffff", 0.18)  # chin
        + soft(lower_jaw(look.jaw), dark, 0.55, "b6", width=22)
    )
    if look.jaw == "female":
        shading += soft(ellipse(388, 516, 34, 18), "#ff8f8f", 0.16, "b14")
        shading += soft(ellipse(612, 516, 34, 18), "#ff8f8f", 0.16, "b14")
    if look.jaw == "square":  # a few years older: soft folds beside the mouth
        shading += stroke("M 448 520 C 432 548 432 578 444 600", 3, look.line, 0.22)
        shading += stroke("M 552 520 C 568 548 568 578 556 600", 3, look.line, 0.22)
    d = face_path(look.jaw)
    return (
        ears(look)
        + fill(d, "url(#skin)")
        + f'<g clip-path="url(#face)">{shading}</g>'
        + stroke(d, 5, look.line)
    )


def nose(look: Look) -> str:
    dark, ink = look.skin[2], look.line
    return (
        soft("M 482 404 C 480 440 472 470 466 494", dark, 0.55, "b6", width=12)
        + soft("M 520 408 C 522 442 528 470 532 490", dark, 0.22, "b6", width=7)
        + soft(ellipse(503, 486, 11, 11), "#ffffff", 0.35, "b3")
        + soft("M 490 430 L 494 470", "#ffffff", 0.18, "b3", width=6)
        + stroke("M 478 484 C 460 488 458 508 474 514", 3.5, ink, 0.6)
        + stroke("M 522 484 C 540 488 542 508 526 514", 3.5, ink, 0.6)
        + f'<ellipse cx="486" cy="511" rx="8" ry="4" transform="rotate(14 486 511)" fill="{ink}" opacity="0.6"/>'
        + f'<ellipse cx="514" cy="511" rx="8" ry="4" transform="rotate(-14 514 511)" fill="{ink}" opacity="0.6"/>'
        + stroke("M 494 512 Q 500 517 506 512", 2.5, ink, 0.4)
        + soft(ellipse(500, 523, 26, 6), dark, 0.4, "b3")
        + stroke("M 492 526 L 494 540 M 508 526 L 506 540", 3, dark, 0.35)
    )


# ---------------------------------------------------------------- eyes & brows

#: Per expression: upper-lid heights (inner, outer), lower-lid depths (inner, outer;
#: negative = pushed up by the cheeks), iris radius, iris drop, and the brow's heights
#: above the eye (inner end, arch, outer end).
EYE_SHAPES = {
    "neutral": ((26, 27), (17, 16), 17, 1, (56, 72, 62)),
    "happy": ((25, 26), (-4, -9), 16, 0, (62, 80, 68)),
    "sad": ((32, 12), (16, 18), 17, 5, (82, 74, 54)),
    "angry": ((6, 24), (12, 12), 17, 3, (44, 64, 74)),
    "shocked": ((42, 42), (28, 28), 14, 0, (86, 102, 88)),
    "smug": ((12, 12), (15, 15), 17, 5, (54, 62, 58)),
}


def eye_curves(x: float, y: float, side: int, expression: str):
    """The upper and lower lid curves of one eye (cubic control points). `side` is -1
    for the eye on the left of the picture, +1 for the right one (pointing outwards)."""
    (top_in, top_out), (bot_in, bot_out), *_ = EYE_SHAPES[expression]
    inner = (x - side * 36, y + 4)
    outer = (x + side * 36, y - 1)
    top = (inner, (inner[0] + side * 20, y - top_in * 1.33), (outer[0] - side * 20, y - top_out * 1.33), outer)
    bottom = (outer, (outer[0] - side * 22, y + bot_out * 1.33), (inner[0] + side * 22, y + bot_in * 1.33), inner)
    return top, bottom


def curve_d(c, move: bool = True) -> str:
    p0, p1, p2, p3 = c
    start = f"M {f(p0[0])} {f(p0[1])} " if move else ""
    return start + f"C {f(p1[0])} {f(p1[1])} {f(p2[0])} {f(p2[1])} {f(p3[0])} {f(p3[1])}"


def eye(index: int, look: Look, expression: str) -> str:
    x, y = EYES[index]
    side = -1 if x < CX else 1
    top, bottom = eye_curves(x, y, side, expression)
    opening = curve_d(top) + " " + curve_d(bottom, move=False) + " Z"
    (top_in, top_out), _, iris_r, iris_dy, _ = EYE_SHAPES[expression]
    ix, iy = x - side, y + iris_dy  # a touch towards the nose
    pupil = 5.5 if expression == "shocked" else 7.5
    clip = f"eye{index}"
    ball = (
        f'<clipPath id="{clip}"><path d="{opening}"/></clipPath>'
        + fill(opening, f"url(#white{index})")
        + f'<g clip-path="url(#{clip})">'
        f'<circle cx="{ix}" cy="{iy}" r="{iris_r}" fill="url(#iris{index})" '
        f'stroke="{look.iris[1]}" stroke-width="2.5"/>'
        f'<circle cx="{ix}" cy="{iy}" r="{pupil}" fill="#0b0807"/>'
        f'<circle cx="{ix + 6}" cy="{iy - 6}" r="4.2" fill="#ffffff" opacity="0.95"/>'
        f'<circle cx="{ix - 5}" cy="{iy + 6}" r="1.8" fill="#ffffff" opacity="0.7"/>'
        + soft(curve_d(top), "#2a120c", 0.35, "b3", width=12)  # the lid's shadow on the eye
        + "</g>"
    )
    crease = (
        f"M {f(top[0][0] + side * 4)} {f(top[0][1] - 9)} "
        f"C {f(top[1][0])} {f(y - top_in * 1.33 - 16)} {f(top[2][0])} {f(y - top_out * 1.33 - 16)} "
        f"{f(top[3][0] + side * 4)} {f(top[3][1] - 10)}"
    )
    parts = [
        soft(ellipse(x, y - 8, 54, 36), look.skin[2], 0.4, "b14"),  # socket
        ball,
        stroke(crease, 3, look.line, 0.45),
        stroke(curve_d(bottom), 2.5, look.line, 0.5),
        stroke(curve_d(top), 6.5 if look.lashes else 5, LASH),
    ]
    if expression == "happy":  # the cheeks push the lower lid up
        parts.append(stroke(f"M {x - side * 30} {y + 14} Q {x} {y + 4} {x + side * 32} {y + 8}", 2.5, look.line, 0.35))
    if look.lashes:
        parts.append(lashes(top, side))
    return "".join(parts)


def lashes(top, side: int) -> str:
    """Lashes along the outer half of an upper lid, and a small liner wing."""
    marks = []
    for k in range(5):
        px, py = cubic(*top, 0.5 + k * 0.12)
        length = 6 + k * 2
        marks.append(f"M {f(px)} {f(py)} q {f(side * length * 0.4)} {f(-length * 0.7)} {f(side * length)} {f(-length * 0.8)}")
    ox, oy = top[3]
    marks.append(f"M {f(ox)} {f(oy)} l {side * 12} -6")
    return stroke(" ".join(marks), 2.2, LASH)


def brow(index: int, look: Look, expression: str) -> str:
    """A tapered brow: thick at the inner end, thinning to a point, with hair strokes."""
    x, y = EYES[index]
    side = -1 if x < CX else 1
    heights = EYE_SHAPES[expression][4]
    if expression == "smug" and index == 1:
        heights = (72, 96, 80)  # the raised one
    inner = (x - side * 34, y - heights[0])
    arch = (x + side * 8, y - heights[1])
    outer = (x + side * 48, y - heights[2])
    thick = {"female": 14, "square": 19}.get(look.jaw, 18)

    def through(p0, mid, p2):  # the quadratic control point that makes the curve pass `mid`
        return (2 * mid[0] - (p0[0] + p2[0]) / 2, 2 * mid[1] - (p0[1] + p2[1]) / 2)

    inner_top = (inner[0], inner[1] - thick / 2)
    inner_bot = (inner[0], inner[1] + thick / 2)
    c1 = through(inner_top, (arch[0], arch[1] - thick * 0.45), outer)
    c2 = through(outer, (arch[0], arch[1] + thick * 0.35), inner_bot)
    d = (
        f"M {f(inner_top[0])} {f(inner_top[1])} Q {f(c1[0])} {f(c1[1])} {f(outer[0])} {f(outer[1])} "
        f"Q {f(c2[0])} {f(c2[1])} {f(inner_bot[0])} {f(inner_bot[1])} "
        f"Q {f(inner[0] - side * 7)} {f(inner[1])} {f(inner_top[0])} {f(inner_top[1])} Z"
    )
    hairs = []
    for k in range(7):
        t = 0.08 + k * 0.13
        hx = inner[0] + (outer[0] - inner[0]) * t
        hy = inner[1] + (outer[1] - inner[1]) * t + (arch[1] - (inner[1] + outer[1]) / 2) * 4 * t * (1 - t)
        hairs.append(f"M {f(hx)} {f(hy + thick * 0.3)} l {f(side * 10)} {f(-thick * 0.55)}")
    return (
        soft(d, look.brow, 0.45, "b2")
        + fill(d, look.brow, ' opacity="0.92"')
        + stroke(" ".join(hairs), 2, look.hair[0], 0.35)
    )


def expression_marks(look: Look, expression: str) -> str:
    if expression == "angry":  # a frown between the brows
        return stroke("M 488 372 L 492 396 M 512 372 L 508 396", 3, look.line, 0.35)
    if expression == "sad":
        return stroke("M 470 330 Q 500 322 530 330", 2.5, look.line, 0.25)
    if expression == "happy":  # flushed, lifted cheeks
        return soft(ellipse(384, 506, 36, 18), "#ff7f7f", 0.22, "b14") + soft(
            ellipse(616, 506, 36, 18), "#ff7f7f", 0.22, "b14"
        )
    return ""


def face(look: Look, expression: str) -> str:
    return (
        nose(look)
        + eye(0, look, expression)
        + eye(1, look, expression)
        + brow(0, look, expression)
        + brow(1, look, expression)
        + expression_marks(look, expression)
    )


def blink(look: Look) -> str:
    """Closed lids over either eye: a patch of the face's own skin gradient, a little
    socket shading, then the lash line (and lashes) curving down."""
    parts = []
    for x, y in EYES:
        side = -1 if x < CX else 1
        inner = (x - side * 36, y + 4)
        outer = (x + side * 36, y)
        c1, c2 = (inner[0] + side * 20, y + 14), (outer[0] - side * 20, y + 14)
        closed = f"M {inner[0]} {inner[1]} C {c1[0]} {c1[1]} {c2[0]} {c2[1]} {outer[0]} {outer[1]}"
        parts.append(
            fill(ellipse(x, y - 2, 46, 34), "url(#skin)", ' filter="url(#b2)"')
            + soft(ellipse(x, y - 8, 54, 36), look.skin[2], 0.25, "b14")
            + soft(closed, look.skin[2], 0.5, "b3", width=10)
            + stroke(
                f"M {inner[0] + side * 4} {y - 6} C {x - side * 10} {y - 14} {x + side * 14} {y - 14} "
                f"{outer[0] + side * 2} {y - 4}",
                3,
                look.line,
                0.4,
            )
            + stroke(closed, 5.5, LASH)
        )
        if look.lashes:
            marks = []
            for k in range(5):
                px, py = cubic(inner, c1, c2, outer, 0.5 + k * 0.12)
                marks.append(f"M {f(px)} {f(py)} q {f(side * 4)} 6 {f(side * (8 + k))} 9")
            parts.append(stroke(" ".join(marks), 3, LASH))
    return "".join(parts)


# ---------------------------------------------------------------- mouths (Rhubarb shapes)


@dataclass(frozen=True)
class Lips:
    width: float  # half width, centre to corner
    gap_top: float  # how far the opening rises above the mouth line
    gap_bottom: float  # ... and drops below it
    upper: float = 13  # lip thickness at the centre
    lower: float = 17
    smile: float = 0  # corners raised
    round: float = 0.55  # 0.55 = almond-shaped opening, ~1 = round
    top_teeth: float = 0  # visible height
    bottom_teeth: float = 0
    tongue: float = 0  # 0 = none; otherwise how far up the opening it reaches


SHAPES = {
    "X": Lips(56, 0, 0, smile=3),  # rest
    "A": Lips(54, 0, 0, upper=8, lower=11),  # M, B, P: pressed together
    "B": Lips(56, 7, 7, top_teeth=7, bottom_teeth=7, smile=2),  # most consonants
    "C": Lips(54, 12, 22, top_teeth=10, smile=2),  # EH, AE
    "D": Lips(58, 18, 42, upper=12, lower=15, top_teeth=12, tongue=0.35),  # AA
    "E": Lips(38, 16, 30, upper=14, lower=16, round=0.95, tongue=0.3),  # AO, ER
    "F": Lips(25, 9, 13, upper=15, lower=17, round=1.0),  # UW, OW, W
    "G": Lips(54, 8, 1, top_teeth=10, smile=1),  # F, V: teeth on the lower lip
    "H": Lips(50, 14, 30, top_teeth=10, tongue=0.85),  # L
}


def mouth(look: Look, shape: str) -> str:
    s = SHAPES[shape]
    x, y = MOUTH
    line_c = look.lips[2]
    left, right = (x - s.width, y - s.smile), (x + s.width, y - s.smile)
    k = s.round
    up_c = f"{f(x - s.width * k)} {f(y - s.gap_top * 1.33)} {f(x + s.width * k)} {f(y - s.gap_top * 1.33)}"
    up_back = f"{f(x + s.width * k)} {f(y - s.gap_top * 1.33)} {f(x - s.width * k)} {f(y - s.gap_top * 1.33)}"
    low_c = f"{f(x - s.width * k)} {f(y + s.gap_bottom * 1.33)} {f(x + s.width * k)} {f(y + s.gap_bottom * 1.33)}"
    low_back = f"{f(x + s.width * k)} {f(y + s.gap_bottom * 1.33)} {f(x - s.width * k)} {f(y + s.gap_bottom * 1.33)}"
    open_top = f"M {f(left[0])} {f(left[1])} C {up_c} {f(right[0])} {f(right[1])}"
    opening = f"{open_top} C {low_back} {f(left[0])} {f(left[1])} Z"

    top_y = y - s.gap_top - s.upper
    bow = min(13, s.width * 0.24)  # half the width of the cupid's bow
    upper_lip = (
        f"M {f(left[0])} {f(left[1])} "
        f"C {f(x - s.width * 0.72)} {f(left[1] - (left[1] - top_y) * 0.85)} {f(x - bow * 2)} {f(top_y - 1)} "
        f"{f(x - bow)} {f(top_y - 2)} Q {x} {f(top_y + 5)} {f(x + bow)} {f(top_y - 2)} "
        f"C {f(x + bow * 2)} {f(top_y - 1)} {f(x + s.width * 0.72)} {f(right[1] - (right[1] - top_y) * 0.85)} "
        f"{f(right[0])} {f(right[1])} C {up_back} {f(left[0])} {f(left[1])} Z"
    )
    bottom_y = y + s.gap_bottom + s.lower
    lower_lip = (
        f"M {f(left[0])} {f(left[1])} C {low_c} {f(right[0])} {f(right[1])} "
        f"C {f(x + s.width * 0.78)} {f(right[1] + (bottom_y - right[1]) * 0.9)} "
        f"{f(x + s.width * 0.38)} {f(bottom_y)} {x} {f(bottom_y)} "
        f"C {f(x - s.width * 0.38)} {f(bottom_y)} {f(x - s.width * 0.78)} "
        f"{f(left[1] + (bottom_y - left[1]) * 0.9)} {f(left[0])} {f(left[1])} Z"
    )

    parts = [soft(ellipse(x, bottom_y + 9, s.width * 0.55, 7), look.skin[2], 0.55)]  # under the lip
    span = s.gap_top + s.gap_bottom
    if span > 0:
        inside = [fill(opening, "url(#mouthin)")]
        if s.tongue:
            ty = y + s.gap_bottom - span * s.tongue
            inside.append(
                f'<ellipse cx="{x}" cy="{f(ty + span * 0.55)}" rx="{f(s.width * 0.62)}" '
                f'ry="{f(span * 0.55)}" fill="url(#tongue)"/>'
            )
        if s.top_teeth:
            inside.append(teeth(x, y - s.gap_top * 1.05 - 6, s.width, s.top_teeth + 6, upper=True))
        if s.bottom_teeth:
            inside.append(teeth(x, y + s.gap_bottom * 1.05 - s.bottom_teeth, s.width, s.bottom_teeth + 6, upper=False))
        parts.append(
            f'<clipPath id="open"><path d="{opening}"/></clipPath>'
            f'<g clip-path="url(#open)">{"".join(inside)}</g>'
        )
    parts += [
        fill(lower_lip, "url(#lowerlip)"),
        soft(ellipse(x + 4, y + s.gap_bottom + s.lower * 0.45, s.width * 0.35, s.lower * 0.22), "#ffffff", 0.2, "b3"),
        fill(upper_lip, "url(#upperlip)"),
        soft(ellipse(x - 2, top_y + s.upper * 0.35, s.width * 0.18, 3), "#ffffff", 0.22, "b2"),
        stroke(lower_lip, 2.5, line_c, 0.35),
        stroke(upper_lip, 2.5, line_c, 0.35),
    ]
    if span == 0:
        parts.append(stroke(open_top, 4.5 if shape == "X" else 5.5, line_c))
    else:
        parts.append(stroke(opening, 2.5, line_c, 0.7))
    if shape == "G":  # the upper teeth resting on the lower lip
        parts.append(teeth(x, y - 4, s.width * 0.8, 10, upper=True, edged=True))
    for cx_, cy_ in (left, right):  # the corners
        out = -1 if cx_ < x else 1
        parts.append(stroke(f"M {f(cx_ - out * 2)} {f(cy_)} q {out * 6} -1 {out * 8} -6", 3, line_c, 0.45))
    return "".join(parts)


def teeth(x: float, top: float, half: float, height: float, upper: bool, edged: bool = False) -> str:
    d = f"M {f(x - half)} {f(top)} H {f(x + half)} V {f(top + height)} H {f(x - half)} Z"
    root = top + (2 if upper else height - 2)
    gaps = " ".join(f"M {f(x + dx)} {f(root)} v {f(height * 0.55 * (1 if upper else -1))}" for dx in (-30, -15, 0, 15, 30))
    edge_y = top + height if upper else top
    return (
        fill(d, "url(#teeth)")
        + stroke(gaps, 1.5, "#b7a99c", 0.7)
        + stroke(f"M {f(x - half)} {f(edge_y)} H {f(x + half)}", 2, "#a8998c", 0.6)
        + (stroke(d, 2, "#8c7b70", 0.5) if edged else "")
    )


def mouth_defs(look: Look) -> str:
    upper, lower, line_c = look.lips
    x, y = MOUTH
    return (
        f'<linearGradient id="upperlip" gradientUnits="userSpaceOnUse" x1="0" y1="{y - 40}" x2="0" y2="{y}">'
        f'<stop offset="0" stop-color="{upper}"/><stop offset="1" stop-color="{line_c}"/></linearGradient>'
        f'<linearGradient id="lowerlip" gradientUnits="userSpaceOnUse" x1="0" y1="{y}" x2="0" y2="{y + 70}">'
        f'<stop offset="0" stop-color="{line_c}"/><stop offset="0.25" stop-color="{lower}"/>'
        f'<stop offset="1" stop-color="{upper}"/></linearGradient>'
        f'<radialGradient id="mouthin" gradientUnits="userSpaceOnUse" cx="{x}" cy="{y + 10}" r="60">'
        '<stop offset="0" stop-color="#5a1a1f"/><stop offset="1" stop-color="#1e0709"/></radialGradient>'
        f'<linearGradient id="tongue" gradientUnits="userSpaceOnUse" x1="0" y1="{y - 10}" x2="0" y2="{y + 60}">'
        '<stop offset="0" stop-color="#d77a7f"/><stop offset="1" stop-color="#9c4048"/></linearGradient>'
        f'<linearGradient id="teeth" gradientUnits="userSpaceOnUse" x1="0" y1="{y - 30}" x2="0" y2="{y + 40}">'
        '<stop offset="0" stop-color="#fbf7f1"/><stop offset="1" stop-color="#d9cfc4"/></linearGradient>'
    )


# ---------------------------------------------------------------- hair


def strands(paths: list[str], colour: str, width: float, opacity: float) -> str:
    return stroke(" ".join(paths), width, colour, opacity)


#: A cool rim of light along dark hair, so it reads on a black screen.
RIM = "#8a8077"


def guy_hair(look: Look) -> str:
    """A short textured crop with a skin fade over the ears and a crisp line-up."""
    light, _, dark = look.hair
    cap = (
        "M 304 352 C 294 236 380 142 500 140 C 622 142 706 236 696 352 "
        "C 680 312 654 286 626 268 C 600 250 562 240 532 242 Q 500 234 468 242 "
        "C 438 240 400 250 374 268 C 346 286 320 312 304 352 Z"
    )
    # The faded sides: short dark hair over the temples, blurred out towards the ears.
    sides = soft(
        "M 306 300 C 330 290 352 280 376 268 C 362 320 352 380 348 440 C 330 430 316 420 306 410 Z "
        "M 694 300 C 670 290 648 280 624 268 C 638 320 648 380 652 440 C 670 430 684 420 694 410 Z",
        dark,
        0.75,
        "b14",
    )
    r = rand(7)
    tufts = []
    for _ in range(46):
        tx = 340 + r() * 320
        ty = 168 + r() * 90 + abs(tx - 500) * 0.18
        tufts.append(f"M {f(tx)} {f(ty)} q {f(8 + r() * 6)} {f(-6 - r() * 6)} {f(16 + r() * 8)} {f(-2 - r() * 4)}")
    return (
        f'<g clip-path="url(#face)">{sides}</g>'
        + fill(cap, "url(#hair)")
        + soft(cap, dark, 0.5)
        + strands(tufts, light, 3, 0.55)
        + stroke("M 318 290 C 336 200 410 142 500 140 C 590 142 664 200 682 290", 5, RIM, 0.8)
        + stroke(
            "M 374 268 C 400 250 438 240 468 242 Q 500 234 532 242 C 562 240 600 250 626 268",
            2.5,
            "#000000",
            0.6,
        )
        + soft(ellipse(470, 196, 70, 26), light, 0.35, "b14")
    )


def guy_beard(look: Look) -> str:
    """A short boxed beard along the jaw and chin, around the mouth: the mouth layers
    draw the lips (and the moustache) over it."""
    light, _, dark = look.hair
    outline = (
        "M 296 392 L 336 392 C 336 480 362 526 408 546 C 428 526 466 516 500 518 "
        "C 534 516 572 526 592 546 C 638 526 664 480 664 392 L 704 392 L 704 700 L 296 700 Z "
        + ellipse(500, 558, 50, 20)
    )
    r = rand(11)
    hairs = []
    for _ in range(170):
        hx = 330 + r() * 340
        hy = 460 + r() * 200
        lean = (hx - 500) / 170
        hairs.append(f"M {f(hx)} {f(hy)} l {f(lean * 5 + (r() - 0.5) * 4)} {f(7 + r() * 5)}")
    return (
        f'<clipPath id="beard"><path clip-rule="evenodd" d="{outline}"/></clipPath>'
        '<g clip-path="url(#face)"><g clip-path="url(#beard)">'
        + fill(outline, "url(#hairback)", ' fill-rule="evenodd" opacity="0.96"')
        + strands(hairs, light, 2.2, 0.5)
        + soft(ellipse(500, 640, 90, 24), "#000000", 0.25, "b14")
        + "</g></g>"
        + stroke(lower_jaw(look.jaw), 4, RIM, 0.7)
    )


def moustache(look: Look, lip_top: float) -> str:
    """Sits on the upper lip, so it moves with it."""
    light, mid, dark = look.hair
    x = MOUTH[0]
    b = lip_top + 4
    d = (
        f"M {x - 62} {f(b + 6)} C {x - 50} {f(b - 18)} {x - 20} {f(b - 26)} {x} {f(b - 18)} "
        f"C {x + 20} {f(b - 26)} {x + 50} {f(b - 18)} {x + 62} {f(b + 6)} "
        f"C {x + 40} {f(b - 2)} {x + 18} {f(b - 2)} {x} {f(b + 2)} "
        f"C {x - 18} {f(b - 2)} {x - 40} {f(b - 2)} {x - 62} {f(b + 6)} Z"
    )
    hairs = [f"M {x + dx} {f(b - 18 + abs(dx) * 0.05)} l {f(dx * 0.08)} {f(16 - abs(dx) * 0.12)}" for dx in range(-52, 56, 8)]
    return fill(d, dark) + strands(hairs, light, 2, 0.45) + soft(d, mid, 0.3, "b2")


def girl_hair(look: Look) -> tuple[str, str]:
    """(behind, in front): brown, shoulder length, a side part and swept bangs."""
    light, _, dark = look.hair
    behind = (
        "M 296 380 C 284 210 380 118 500 116 C 636 118 722 210 706 380 "
        "C 712 520 728 680 762 792 C 716 818 662 816 620 792 C 640 700 640 640 628 600 "
        "L 372 600 C 360 640 360 700 380 792 C 338 816 284 818 238 792 C 272 680 288 520 296 380 Z"
    )
    behind_svg = fill(behind, "url(#hairback)") + strands(
        [
            "M 300 460 C 292 580 284 680 256 780",
            "M 700 460 C 708 580 716 680 744 780",
            "M 640 600 C 650 680 648 740 640 790",
            "M 360 600 C 350 680 352 740 360 790",
        ],
        light,
        4,
        0.35,
    )
    left = (
        "M 432 164 C 360 172 306 236 300 340 C 298 400 304 460 318 520 "
        "C 330 440 348 360 384 300 C 400 260 414 214 432 164 Z"
    )
    bangs = (
        "M 432 164 C 540 160 660 196 700 300 C 712 336 712 380 702 420 "
        "C 680 354 632 312 572 304 C 520 300 470 318 404 336 "
        "C 396 300 404 220 432 164 Z"
    )
    locks = (
        "M 316 400 C 296 500 300 590 336 664 C 346 600 350 520 344 440 Z "
        "M 690 400 C 710 500 706 590 670 664 C 660 600 656 520 662 440 Z"
    )
    front = (
        soft(bangs, "#000000", 0.35)
        + fill(left, "url(#hair)")
        + fill(bangs, "url(#hair)")
        + fill(locks, "url(#hair)")
        + strands(
            [
                "M 440 176 C 520 180 620 214 670 300",
                "M 450 196 C 530 206 610 240 650 310",
                "M 470 232 C 530 236 600 262 640 316",
                "M 430 176 C 380 200 336 260 320 360",
                "M 420 206 C 380 240 350 300 336 400",
                "M 690 430 C 700 520 694 590 676 640",
            ],
            light,
            4,
            0.55,
        )
        + strands(["M 404 336 C 470 318 520 300 572 304", "M 432 164 C 420 200 404 240 396 286"], dark, 3, 0.6)
    )
    return behind_svg, front


def gent_hair(look: Look) -> str:
    """Blonde, short at the sides, side-parted and swept over into a soft quiff."""
    light, _, dark = look.hair
    mass = (
        "M 308 392 C 294 290 318 206 384 164 C 440 128 548 118 616 140 "
        "C 690 166 716 244 704 334 C 702 360 698 378 694 392 "
        "C 686 340 664 306 630 290 Q 540 266 448 276 C 398 282 350 304 330 346 "
        "C 320 362 312 378 308 392 Z"
    )
    return (
        soft(mass, "#000000", 0.3)
        + fill(mass, "url(#hair)")
        + stroke(mass, 4, dark, 0.7)
        + strands(
            [
                "M 424 166 C 500 136 600 140 668 196",
                "M 432 196 C 512 170 610 178 684 244",
                "M 440 230 C 520 210 610 220 692 296",
                "M 452 262 C 530 248 600 258 660 296",
                "M 336 332 C 340 270 366 214 400 184",
            ],
            light,
            4,
            0.7,
        )
        + strands(["M 404 168 C 412 210 414 246 420 280"], dark, 4, 0.7)  # the parting
        + soft(ellipse(540, 180, 80, 24), "#ffffff", 0.3, "b14")
    )


def lady_hair(look: Look) -> tuple[str, str]:
    """(behind, in front): a brown updo with a bun, middle part swept back, a curl in
    front of each ear, and pearl earrings."""
    light, mid, dark = look.hair
    bun = (
        '<circle cx="500" cy="150" r="80" fill="url(#hair)"/>'
        + strands(
            [
                "M 440 160 C 450 100 540 94 560 150 C 566 190 520 214 486 196 C 466 184 470 150 500 148",
                "M 432 130 C 470 92 540 90 572 130",
            ],
            light,
            5,
            0.55,
        )
        + stroke("M 420 150 A 80 80 0 0 1 580 150", 5, dark, 0.5)
    )
    top = (
        "M 310 412 C 296 256 388 172 500 168 C 612 172 704 256 690 412 "
        "C 680 352 656 312 620 290 C 580 270 532 268 500 284 "
        "C 468 268 420 270 380 290 C 344 312 320 352 310 412 Z"
    )
    swept = [
        "M 500 284 C 460 236 400 220 340 262",
        "M 500 284 C 540 236 600 220 660 262",
        "M 500 282 C 476 222 432 196 380 200",
        "M 500 282 C 524 222 568 196 620 200",
        "M 500 280 C 494 230 486 200 470 178",
        "M 500 280 C 506 230 514 200 530 178",
    ]
    curls = (
        "M 312 410 C 290 452 324 478 302 520 C 290 544 306 564 324 556 "
        "M 688 410 C 710 452 676 478 698 520 C 710 544 694 564 676 556"
    )
    pearls = "".join(
        f'<circle cx="{x}" cy="522" r="9" fill="#fbf8f2" stroke="#b9b2a8" stroke-width="2"/>'
        f'<circle cx="{x - 3}" cy="519" r="3" fill="#ffffff"/>'
        for x in (318, 682)
    )
    front = (
        soft(top, "#000000", 0.3)
        + fill(top, "url(#hair)")
        + strands(swept, light, 4, 0.55)
        + stroke("M 500 168 L 500 284", 3, dark, 0.6)
        + stroke(curls, 9, mid)
        + stroke(curls, 3, light, 0.5)
        + pearls
    )
    return bun, front


# ---------------------------------------------------------------- bodies


LIMBS = [
    [(500, 650), (500, 1060)],  # neck + torso
    [(500, 760), (405, 880), (360, 1010)],  # left arm
    [(500, 760), (600, 875), (655, 990)],  # right arm, a little open (talking pose)
    [(500, 1060), (425, 1250), (395, 1420)],  # left leg
    [(500, 1060), (575, 1250), (605, 1420)],  # right leg
    [(395, 1420), (345, 1428)],  # feet
    [(605, 1420), (655, 1428)],
]


def body() -> str:
    outline = "".join(line(limb, INK, BODY_OUTLINE) for limb in LIMBS)
    white = "".join(line(limb, SKIN, BODY_LINE) for limb in LIMBS)
    return outline + white + hands((360, 1010), (655, 990))


NAVY, NAVY_DARK, NAVY_RIM = "#26324f", "#18203a", "#9aa7c7"


def thick(points: list[tuple[float, float]], colour: str, width: float, rim: str) -> str:
    """A limb drawn as cloth: a rim colour, then the cloth on top, so it shows on black."""
    return line(points, rim, width + 10) + line(points, colour, width)


def hands(*points: tuple[float, float]) -> str:
    return "".join(
        f'<circle cx="{x}" cy="{y}" r="22" fill="{SKIN}" stroke="{INK}" stroke-width="7"/>'
        for x, y in points
    )


def neck() -> str:
    return line([(500, 640), (500, 724)], INK, 54) + line([(500, 640), (500, 724)], SKIN, 40)


def suit() -> str:
    """Navy suit: jacket with lapels, white shirt, burgundy tie, pocket square."""
    legs = ([(500, 1060), (425, 1250), (397, 1404)], [(500, 1060), (575, 1250), (603, 1404)])
    trousers = "".join(thick(leg, NAVY, 46, NAVY_RIM) for leg in legs)
    shoes = "".join(
        f'<ellipse cx="{x}" cy="1424" rx="46" ry="19" fill="#0d0d0d" stroke="#8a8a8a" '
        'stroke-width="6"/>'
        for x in (372, 628)
    )
    jacket = (
        "M 404 712 L 596 712 C 616 800 604 950 618 1092 L 520 1104 L 500 1080 "
        "L 480 1104 L 382 1092 C 396 950 384 800 404 712 Z"
    )
    sleeves = thick([(414, 730), (382, 878), (362, 984)], NAVY, 46, NAVY_RIM) + thick(
        [(586, 730), (614, 872), (650, 966)], NAVY, 46, NAVY_RIM
    )
    cuffs = line([(350, 986), (376, 996)], "#ffffff", 12) + line(
        [(638, 970), (664, 958)], "#ffffff", 12
    )
    shirt = fill("M 450 712 L 550 712 L 500 862 Z", "#ffffff")
    collar = stroke("M 450 712 L 476 744 L 500 722 L 524 744 L 550 712", 6)
    tie = fill("M 487 726 L 513 726 L 508 752 L 492 752 Z", "#7a1f2b") + fill(
        "M 492 752 L 508 752 L 517 832 L 500 856 L 483 832 Z", "#8e2433"
    )
    lapels = fill("M 450 712 L 428 770 L 452 778 L 500 866 Z", NAVY_DARK) + fill(
        "M 550 712 L 572 770 L 548 778 L 500 866 Z", NAVY_DARK
    )
    lapel_lines = stroke(
        "M 450 712 L 428 770 L 452 778 L 500 866 L 548 778 L 572 770 L 550 712", 5, NAVY_RIM
    )
    buttons = "".join(
        f'<circle cx="500" cy="{y}" r="9" fill="#0f1426" stroke="{NAVY_RIM}" stroke-width="4"/>'
        for y in (912, 972)
    )
    pocket = stroke("M 536 812 L 584 812", 6, NAVY_RIM) + fill(
        "M 546 812 L 552 790 L 562 800 L 570 786 L 578 812 Z", "#ffffff"
    )
    return (
        trousers + shoes + neck() + fill(jacket, NAVY) + stroke(jacket, 7, NAVY_RIM) + sleeves
        + cuffs + shirt + lapels + lapel_lines + collar + tie + buttons + pocket
        + hands((362, 1006), (656, 988))
    )  # fmt: skip


ROSE, ROSE_DARK, ROSE_RIM, CREAM = "#a8325a", "#7d2342", "#f2b6c9", "#f6e6c8"


def gown() -> str:
    """A rose gown: fitted bodice with a scoop neck, puffed sleeves, ribbon sash, full
    skirt with folds and a cream hem, and a pearl necklace."""
    arms = [[(432, 744), (396, 880), (360, 1010)], [(568, 744), (604, 875), (655, 990)]]
    limbs = "".join(line(a, INK, BODY_OUTLINE) for a in arms) + "".join(
        line(a, SKIN, BODY_LINE) for a in arms
    )
    shoes = "".join(
        f'<ellipse cx="{x}" cy="1412" rx="30" ry="14" fill="#3a1420" stroke="{ROSE_RIM}" '
        'stroke-width="5"/>'
        for x in (452, 548)
    )
    skirt = (
        "M 438 892 L 562 892 C 610 1050 690 1250 722 1390 Q 500 1420 278 1390 "
        "C 310 1250 390 1050 438 892 Z"
    )
    folds = stroke(
        "M 470 916 C 450 1080 420 1250 398 1396 M 500 916 L 500 1404 "
        "M 530 916 C 550 1080 580 1250 602 1396 M 452 930 C 400 1100 350 1260 330 1392 "
        "M 548 930 C 600 1100 650 1260 670 1392",
        6,
        ROSE_DARK,
    )
    hem = stroke("M 282 1388 Q 500 1418 718 1388", 14, CREAM)
    bodice = "M 424 718 L 452 712 Q 500 784 548 712 L 576 718 L 562 892 L 438 892 Z"
    sleeves = "".join(
        f'<ellipse cx="{x}" cy="742" rx="44" ry="34" fill="{ROSE}" stroke="{ROSE_RIM}" '
        'stroke-width="6"/>'
        for x in (430, 570)
    )
    sash = fill("M 436 874 L 564 874 L 563 900 L 437 900 Z", CREAM) + fill(
        "M 548 886 L 586 868 L 584 906 Z M 548 886 L 572 930 L 556 934 Z", CREAM
    )
    pearls = "".join(
        f'<circle cx="{(1 - t) ** 2 * 458 + 2 * (1 - t) * t * 500 + t**2 * 542:.1f}" '
        f'cy="{(1 - t) ** 2 * 724 + 2 * (1 - t) * t * 772 + t**2 * 724:.1f}" r="6" '
        'fill="#ffffff" stroke="#b9b9b9" stroke-width="2"/>'
        for t in (i / 10 for i in range(11))
    )
    return (
        limbs + hands((360, 1010), (655, 990)) + shoes + fill(skirt, ROSE)
        + stroke(skirt, 7, ROSE_RIM) + folds + hem + neck() + fill(bodice, ROSE)
        + stroke(bodice, 7, ROSE_RIM) + sleeves + sash + pearls
    )  # fmt: skip


# ---------------------------------------------------------------- characters


def squeezed(*parts: str) -> str:
    return f'<g transform="{HEAD_TRANSFORM}">{"".join(parts)}</g>'


def mouth_layer(name: str, look: Look, shape: str) -> str:
    drawn = mouth(look, shape)
    if name == "guy":
        s = SHAPES[shape]
        drawn += moustache(look, MOUTH[1] - s.gap_top - s.upper)
    return squeezed(drawn)


def build(name: str) -> dict[str, str]:
    global SKIN  # the body helpers read it; set once per character
    SKIN = BODY_SKINS.get(name, "#ffffff")
    look = LOOKS[name]
    under, over = "", ""
    figure = body()
    if name == "guy":
        over = guy_beard(look) + guy_hair(look)
    elif name == "girl":
        under, over = girl_hair(look)
    elif name == "gent":
        figure = suit()
        over = gent_hair(look)
    elif name == "lady":
        under, over = lady_hair(look)
        figure = gown()
    else:
        raise ValueError(name)
    figure += squeezed(head(look))
    under, over = squeezed(under) if under else "", squeezed(over)

    base_defs = blur_defs() + skin_defs(look) + eye_defs(look) + hair_defs(look)
    files: dict[str, str] = {}
    for expression in EXPRESSIONS:
        files[f"base/{expression}.svg"] = svg(under, figure, squeezed(face(look, expression)), over, defs=base_defs)
    for shape in MOUTHS:
        files[f"mouth/{shape}.svg"] = svg(mouth_layer(name, look, shape), defs=blur_defs() + mouth_defs(look))
    files["blink.svg"] = svg(squeezed(blink(look)), defs=blur_defs() + skin_defs(look))
    files["preview.svg"] = svg(
        under, figure, squeezed(face(look, "neutral")), over, mouth_layer(name, look, "X"),
        defs=base_defs + mouth_defs(look),
    )  # fmt: skip
    return files


CHARACTERS = {
    "guy": {"label": "Sam Stick", "voice": "am_michael"},
    "girl": {"label": "Jane Stick", "voice": "af_heart"},
    "gent": {"label": "George Stick", "voice": "bm_george"},
    "lady": {"label": "Anna Stick", "voice": "bf_emma"},
}


def main() -> None:
    root = Path(__file__).resolve().parent.parent / "assets" / "characters"
    for name, meta in CHARACTERS.items():
        for relative, content in build(name).items():
            path = root / name / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        manifest = {"name": meta["label"], "size": [W, H], "voice": meta["voice"]}
        (root / name / "character.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
        print(f"wrote {root / name}")


if __name__ == "__main__":
    main()
