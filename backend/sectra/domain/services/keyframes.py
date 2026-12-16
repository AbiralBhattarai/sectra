"""Keyframed placement. Mirrors ``frontend/src/studio/model/keyframes.ts``; the
renderer writes the same curves as ffmpeg expressions (``EASE_EXPRESSIONS``)."""

from sectra.domain.models.timeline import Ease, Keyframe, Placement

FIELDS = ("x", "y", "scale", "rotation", "opacity")


def ease(kind: Ease, p: float) -> float:
    """Progress 0..1 through a keyframe gap, eased."""
    p = min(max(p, 0.0), 1.0)
    if kind == "linear":
        return p
    if kind == "ease-in":
        return p * p
    if kind == "ease-out":
        return 1 - (1 - p) * (1 - p)
    if kind == "ease-in-out":
        return p * p * (3 - 2 * p)
    return 0.0  # hold


#: The same curves over a progress expression ``P`` (already clipped to 0..1).
EASE_EXPRESSIONS: dict[str, str] = {
    "linear": "(P)",
    "ease-in": "(P)*(P)",
    "ease-out": "(1-(1-(P))*(1-(P)))",
    "ease-in-out": "(P)*(P)*(3-2*(P))",
    "hold": "0",
}


def placement_at(base: Placement, keyframes: list[Keyframe], offset: float) -> Placement:
    """The placement ``offset`` seconds into an item: ``base`` without keyframes, the
    first keyframe's before it, the last one's after it, interpolated between."""
    if not keyframes:
        return base
    frames = sorted(keyframes, key=lambda k: k.at)
    if offset <= frames[0].at:
        return frames[0].placement
    if offset >= frames[-1].at:
        return frames[-1].placement
    for a, b in zip(frames, frames[1:], strict=False):
        if a.at <= offset < b.at:
            p = ease(a.ease, (offset - a.at) / (b.at - a.at))
            values = {
                f: getattr(a.placement, f) + (getattr(b.placement, f) - getattr(a.placement, f)) * p
                for f in FIELDS
            }
            return Placement(**values)
    return frames[-1].placement
