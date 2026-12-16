"""Edits to a timeline as pure functions: each takes a timeline and returns a new one
(the input is never changed), with the main track laid out again. The MCP tools, the
server-side undo log and the editor's ``edit()`` all go through these. Mirrors
``frontend/src/studio/model/ops.ts``.

Raises ``AppValidationException`` for an unknown item or track, or an edit that makes no
sense (splitting outside an item); ``timeline_rules`` checks the result as a whole."""

from collections.abc import Callable
from typing import Any

from sectra.domain.enums.aspect_ratio_enum import AspectRatio
from sectra.domain.exceptions import AppValidationException
from sectra.domain.models.timeline import (
    TRACK_ITEMS,
    AssetRef,
    AudioItem,
    Item,
    Keyframe,
    Placement,
    SpeedStep,
    StickerItem,
    TextItem,
    Timeline,
    Track,
    TrackKind,
    Transition,
    VideoItem,
    new_id,
)
from sectra.domain.models.transcript import Word
from sectra.domain.services.timeline_timing import (
    DECIMALS,
    item_duration,
    item_end,
    pieces,
    relayout,
    source_at,
)

Locate = tuple[int, int]
"""(track index, item index)."""


def find(timeline: Timeline, item_id: str) -> tuple[Locate, Item]:
    for t, track in enumerate(timeline.tracks):
        for i, item in enumerate(track.items):
            if item.id == item_id:
                return (t, i), item
    raise AppValidationException(f"No item {item_id}")


def _edit(timeline: Timeline, change: Callable[[Timeline], None]) -> Timeline:
    copy = timeline.model_copy(deep=True)
    change(copy)
    return relayout(copy)


def _track(
    timeline: Timeline,
    track_id: str | None,
    kind: TrackKind,
    span: tuple[float, float] | None = None,
) -> Track:
    """The track ``track_id``; else the first track of ``kind`` that is free over ``span``
    (a layer), created on top if there is none."""
    if track_id is not None:
        for track in timeline.tracks:
            if track.id == track_id:
                if TRACK_ITEMS[track.kind] != TRACK_ITEMS[kind]:
                    raise AppValidationException(f"Track {track_id} is a {track.kind} track")
                return track
        raise AppValidationException(f"No track {track_id}")
    for track in timeline.tracks:
        if track.kind == kind and (span is None or _free(track, span)):
            return track
    track = Track(kind=kind)
    timeline.tracks.append(track)
    return track


def _free(track: Track, span: tuple[float, float]) -> bool:
    start, end = span
    return all(item_end(i) <= start + 1e-6 or i.start >= end - 1e-6 for i in track.items)


def add_track(timeline: Timeline, kind: TrackKind) -> tuple[Timeline, str]:
    if kind == "main":
        raise AppValidationException("A timeline has one main track")
    track = Track(kind=kind)
    return _edit(timeline, lambda t: t.tracks.append(track)), track.id


# --- video ---------------------------------------------------------------------------


def insert_video(
    timeline: Timeline,
    asset: AssetRef,
    source_in: float,
    source_out: float,
    *,
    track_id: str | None = None,
    at: float | None = None,
    words: list[Word] | None = None,
    overlay: bool = False,
) -> tuple[Timeline, str]:
    """Add footage. On the main track it goes in at the clip boundary nearest ``at``
    (the end when None); on an overlay track (``overlay`` or an overlay ``track_id``) it
    starts at ``at`` as a picture-in-picture box."""
    item = VideoItem(
        asset=asset,
        source_in=source_in,
        source_out=source_out,
        words=[w for w in (words or []) if source_in <= w.start and w.end <= source_out],
    )

    def change(t: Timeline) -> None:
        if not overlay:
            track = _track(t, track_id, "main")
            track.items.insert(_boundary(track, at), item)
            return
        item.start = max(at or 0.0, 0.0)
        item.placement = Placement(x=0.75, y=0.3, scale=0.4)
        span = (item.start, item.start + source_out - source_in)
        _track(t, track_id, "overlay", span).items.append(item)

    return _edit(timeline, change), item.id


def _boundary(main: Track, at: float | None) -> int:
    """Index of the gap between main-track items closest to project time ``at``."""
    if at is None:
        return len(main.items)
    edges = [0.0] + [item_end(i) for i in main.items]
    return min(range(len(edges)), key=lambda k: abs(edges[k] - at))


def trim(
    timeline: Timeline,
    item_id: str,
    source_in: float | None = None,
    source_out: float | None = None,
) -> Timeline:
    """Change the footage a video item plays (source time)."""

    def change(t: Timeline) -> None:
        (ti, ii), item = find(t, item_id)
        if not isinstance(item, VideoItem):
            raise AppValidationException("Only video items are trimmed; retime the others")
        data = item.model_dump()
        old_in = item.source_in
        if source_in is not None:
            data["source_in"] = source_in
        if source_out is not None:
            data["source_out"] = source_out
        # Speed steps are relative to source_in: keep them on the same footage.
        shift = data["source_in"] - old_in
        span = data["source_out"] - data["source_in"]
        steps = [
            {"at": max(s["at"] - shift, 0.0), "rate": s["rate"]}
            for s in data["speed"]
            if s["at"] - shift < span
        ]
        data["speed"] = _dedupe_steps(steps)
        t.tracks[ti].items[ii] = _validated(VideoItem, data)

    return _edit(timeline, change)


def _dedupe_steps(steps: list[dict]) -> list[dict]:
    """Steps pushed before 0 collapse onto 0; the last of them wins."""
    result: list[dict] = []
    for step in steps:
        if result and step["at"] <= result[-1]["at"]:
            result[-1] = step
        else:
            result.append(step)
    if not result or result[0]["at"] != 0:
        result.insert(0, {"at": 0.0, "rate": result[0]["rate"] if result else 1.0})
    return result


def split(timeline: Timeline, item_id: str, at: float) -> tuple[Timeline, str]:
    """Cut an item in two at project time ``at``; returns the new right-hand item's id."""
    right_id = new_id()

    def change(t: Timeline) -> None:
        (ti, ii), item = find(t, item_id)
        offset = at - item.start
        if not 0 < offset < item_duration(item):
            raise AppValidationException("Split inside the item")
        track = t.tracks[ti]
        if isinstance(item, VideoItem):
            cut = round(source_at(item, offset), DECIMALS)
            left, right = item.model_copy(deep=True), item.model_copy(deep=True)
            left.source_out = cut
            right.source_in = cut
            left.speed, right.speed = _split_steps(item, cut)
            left.words = [w for w in item.words if w.end <= cut]
            right.words = [w for w in item.words if w.start >= cut]
            right.transition_in = None
            left.keyframes = [k for k in item.keyframes if k.at <= offset]
            right.keyframes = [
                k.model_copy(update={"at": k.at - offset}) for k in item.keyframes if k.at >= offset
            ]
            if track.kind != "main":
                right.start = round(at, DECIMALS)
        else:
            left = item.model_copy(update={"duration": round(offset, DECIMALS)}, deep=True)
            right = item.model_copy(
                update={"start": round(at, DECIMALS), "duration": item.duration - offset},
                deep=True,
            )
        right.id = right_id
        track.items[ii : ii + 1] = [left, right]

    return _edit(timeline, change), right_id


def _split_steps(item: VideoItem, cut: float) -> tuple[list[SpeedStep], list[SpeedStep]]:
    left: list[SpeedStep] = []
    right: list[SpeedStep] = []
    for piece in pieces(item):
        if piece.source_start < cut:
            left.append(SpeedStep(at=piece.source_start - item.source_in, rate=piece.rate))
        if piece.source_end > cut:
            right.append(SpeedStep(at=max(piece.source_start - cut, 0.0), rate=piece.rate))
    return left, right


def set_speed(timeline: Timeline, item_id: str, steps: list[SpeedStep]) -> Timeline:
    """Constant speed: one step at 0. A ramp: several steps (source seconds into the item)."""
    return update(timeline, item_id, speed=[s.model_dump() for s in steps])


def set_transition(timeline: Timeline, item_id: str, transition: Transition | None) -> Timeline:
    (ti, ii), _ = find(timeline, item_id)
    if ti != 0 or ii == 0:
        raise AppValidationException("Transitions go between clips on the main track")
    if transition is None:
        return update(timeline, item_id, transition_in=None)
    # A transition joins the clip to the one before it: no gap between them.
    return update(timeline, item_id, transition_in=transition.model_dump(), gap=0.0)


# --- other items -----------------------------------------------------------------------


def add_text(
    timeline: Timeline,
    text: str,
    start: float,
    duration: float,
    *,
    track_id: str | None = None,
    **fields: Any,
) -> tuple[Timeline, str]:
    item = _validated(TextItem, {"text": text, "start": start, "duration": duration, **fields})
    return _add(timeline, item, track_id, "text"), item.id


def add_sticker(
    timeline: Timeline,
    asset: AssetRef,
    start: float,
    duration: float,
    *,
    track_id: str | None = None,
    **fields: Any,
) -> tuple[Timeline, str]:
    item = _validated(
        StickerItem, {"asset": asset.model_dump(), "start": start, "duration": duration, **fields}
    )
    return _add(timeline, item, track_id, "sticker"), item.id


def add_audio(
    timeline: Timeline,
    asset: AssetRef,
    start: float,
    duration: float,
    *,
    track_id: str | None = None,
    **fields: Any,
) -> tuple[Timeline, str]:
    item = _validated(
        AudioItem, {"asset": asset.model_dump(), "start": start, "duration": duration, **fields}
    )
    return _add(timeline, item, track_id, "audio"), item.id


def _add(timeline: Timeline, item: Item, track_id: str | None, kind: TrackKind) -> Timeline:
    span = (item.start, item_end(item))
    return _edit(timeline, lambda t: _track(t, track_id, kind, span).items.append(item))


def delete(timeline: Timeline, item_id: str) -> Timeline:
    def change(t: Timeline) -> None:
        (ti, ii), _ = find(t, item_id)
        del t.tracks[ti].items[ii]
        if ti == 0 and ii == 0 and t.main.items:
            t.main.items[0].transition_in = None

    return _edit(timeline, change)


def move(
    timeline: Timeline,
    item_id: str,
    *,
    start: float | None = None,
    index: int | None = None,
    track_id: str | None = None,
) -> Timeline:
    """Main track: place at ``start`` (the others stay; the space must be empty) or
    reorder to ``index`` (back to back from there). Other tracks: move to ``start``
    (project time) and/or onto another track of the same kind of item."""
    (ti0, _), _item = find(timeline, item_id)
    if ti0 == 0 and start is not None and index is None:
        return place_main(timeline, item_id, start)

    def change(t: Timeline) -> None:
        (ti, ii), item = find(t, item_id)
        if ti == 0:
            if index is None:
                raise AppValidationException("Main-track clips move by index or start")
            items = t.main.items
            items.insert(min(max(index, 0), len(items) - 1), items.pop(ii))
            if items:
                items[0].transition_in = None
            return
        target = t.tracks[ti]
        if track_id is not None and track_id != target.id:
            target = _track(t, track_id, t.tracks[ti].kind)
            t.tracks[ti].items.pop(ii)
            target.items.append(item)
        if start is not None:
            item.start = round(max(start, 0.0), DECIMALS)

    return _edit(timeline, change)


def retime(
    timeline: Timeline, item_id: str, *, start: float | None = None, duration: float | None = None
) -> Timeline:
    """Start/length of a text, sticker or audio item (video items are trimmed)."""
    fields: dict[str, Any] = {}
    if start is not None:
        fields["start"] = round(max(start, 0.0), DECIMALS)
    if duration is not None:
        fields["duration"] = round(duration, DECIMALS)
    (_, _), item = find(timeline, item_id)
    if isinstance(item, VideoItem) and "duration" in fields:
        raise AppValidationException("Trim a video item to change its length")
    return update(timeline, item_id, **fields)


def update(timeline: Timeline, item_id: str, **fields: Any) -> Timeline:
    """Set fields of one item (validated as the item's model). Nested models replace
    the whole value: pass e.g. ``look={...}`` complete."""

    def change(t: Timeline) -> None:
        (ti, ii), item = find(t, item_id)
        forbidden = {"id", "type"} & fields.keys()
        if forbidden:
            raise AppValidationException(f"Can't change {', '.join(sorted(forbidden))}")
        data = {**item.model_dump(), **fields}
        t.tracks[ti].items[ii] = _validated(type(item), data)

    return _edit(timeline, change)


def set_keyframe(timeline: Timeline, item_id: str, keyframe: Keyframe) -> Timeline:
    """Add a keyframe, replacing one at the same time."""
    _, item = find(timeline, item_id)
    if isinstance(item, AudioItem):
        raise AppValidationException("Audio has no placement to keyframe")
    frames = [k for k in item.keyframes if abs(k.at - keyframe.at) > 1e-6] + [keyframe]
    frames.sort(key=lambda k: k.at)
    return update(timeline, item_id, keyframes=[k.model_dump() for k in frames])


def remove_keyframe(timeline: Timeline, item_id: str, at: float) -> Timeline:
    _, item = find(timeline, item_id)
    frames = [k.model_dump() for k in getattr(item, "keyframes", []) if abs(k.at - at) > 1e-6]
    return update(timeline, item_id, keyframes=frames)


def set_aspect(timeline: Timeline, aspect: AspectRatio | str) -> Timeline:
    try:
        value = AspectRatio(aspect)
    except ValueError:
        options = ", ".join(a.value for a in AspectRatio)
        raise AppValidationException(f"Unknown frame {aspect!r}; use one of {options}") from None
    return _edit(timeline, lambda t: setattr(t, "aspect", value))


def set_beats(timeline: Timeline, beats: list[float]) -> Timeline:
    """Beat markers (project time) that edits snap to."""
    marks = sorted({round(b, 3) for b in beats if b >= 0})
    return _edit(timeline, lambda t: setattr(t, "beats", marks))


def snap_cuts_to_beats(timeline: Timeline, tolerance: float = 0.3) -> Timeline:
    """Shorten main-track clips so each cut lands on the latest beat at most
    ``tolerance`` seconds before it (cuts with no beat that close stay)."""
    current = timeline
    for index in range(len(timeline.main.items)):
        item = current.main.items[index]
        end = item_end(item)
        earlier = [b for b in current.beats if end - tolerance <= b < end - 1e-3]
        if not earlier:
            continue
        cut = max(earlier)
        offset = cut - item.start
        if offset < 0.5:
            continue
        current = trim(current, item.id, source_out=round(source_at(item, offset), DECIMALS))
    return current


def snap(t: float, beats: list[float], tolerance: float = 0.15) -> float:
    """``t`` moved onto the nearest beat within ``tolerance`` seconds."""
    nearest = min(beats, key=lambda b: abs(b - t), default=None)
    return nearest if nearest is not None and abs(nearest - t) <= tolerance else t


def _validated(model: type, data: dict) -> Any:
    try:
        return model.model_validate(data)
    except ValueError as exc:
        raise AppValidationException(_first_error(exc)) from exc


def _first_error(exc: ValueError) -> str:
    errors = getattr(exc, "errors", None)
    if callable(errors):
        first = errors()[0]
        where = ".".join(str(p) for p in first.get("loc", ()))
        return f"{where}: {first.get('msg')}" if where else str(first.get("msg"))
    return str(exc)


# --- free placement on the main track (≡ ops.ts placeMain / closeGaps) ------------------


def place_main(timeline: Timeline, item_id: str, start: float) -> Timeline:
    """Move a main-track clip to start at ``start``; every other clip keeps its place.
    The space must be empty (stack the clip on a video layer instead)."""
    (ti, _), item = find(timeline, item_id)
    if ti != 0:
        raise AppValidationException("Only main-track clips are placed this way")
    at = round(max(start, 0.0), DECIMALS)
    end = at + item_duration(item)
    others = [i for i in timeline.main.items if i.id != item_id]
    if any(o.start < end - 1e-3 and item_end(o) > at + 1e-3 for o in others):
        raise AppValidationException(
            "Another clip is there: put this one on a video layer to stack it"
        )
    starts = {o.id: o.start for o in others} | {item_id: at}
    copy = timeline.model_copy(deep=True)
    copy.main.items.sort(key=lambda i: starts[i.id])
    return fix_main_starts(copy, starts)


def fix_main_starts(timeline: Timeline, starts: dict[str, float]) -> Timeline:
    """Set each main-track gap so the clips in ``starts`` begin there (as far as the clips
    before them allow); the rest keep their gap. A clip still joined to the one before by
    a transition stays joined."""
    cursor = 0.0
    for index, item in enumerate(timeline.main.items):
        length = item_duration(item)
        target = starts.get(item.id)
        transition = item.transition_in if index > 0 else None
        if target is None or (
            transition and not item.gap and abs(target - (cursor - transition.duration)) < 0.01
        ):
            overlap = transition.duration if transition and not item.gap else 0.0
            cursor = max(cursor - overlap, 0.0) + item.gap + length
            continue
        item.gap = round(max(target - cursor, 0.0), DECIMALS)
        item.transition_in = None
        cursor += item.gap + length
    return relayout(timeline)


def close_gaps(timeline: Timeline) -> Timeline:
    """Pack the main track back to back again."""

    def change(t: Timeline) -> None:
        for item in t.main.items:
            item.gap = 0.0

    return _edit(timeline, change)
