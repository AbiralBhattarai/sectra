"""Project time ↔ source time for timeline items. Mirrors
``frontend/src/studio/model/timing.ts`` (shared cases in ``frontend/src/studio/model/cases.json``).

An item's speed steps cut its source span into constant-rate pieces; preview and render
both play exactly these pieces, so a ramp looks the same in both."""

from dataclasses import dataclass

from sectra.domain.models.timeline import (
    AudioItem,
    Item,
    StickerItem,
    TextItem,
    Timeline,
    VideoItem,
)

#: Times are rounded to this many decimals where they are stored or compared.
DECIMALS = 6


@dataclass(frozen=True)
class Piece:
    """``source_start``..``source_end`` played at ``rate``, filling ``out_start``..
    ``out_end`` seconds after the item's start."""

    source_start: float
    source_end: float
    rate: float
    out_start: float
    out_end: float


def pieces(item: VideoItem) -> list[Piece]:
    result: list[Piece] = []
    out = 0.0
    span = item.source_out - item.source_in
    for index, step in enumerate(item.speed):
        if step.at >= span:
            break
        until = item.speed[index + 1].at if index + 1 < len(item.speed) else span
        until = min(until, span)
        length = (until - step.at) / step.rate
        result.append(
            Piece(
                source_start=item.source_in + step.at,
                source_end=item.source_in + until,
                rate=step.rate,
                out_start=out,
                out_end=out + length,
            )
        )
        out += length
    return result


def item_duration(item: Item) -> float:
    if isinstance(item, VideoItem):
        return round(pieces(item)[-1].out_end, DECIMALS)
    return item.duration


def item_end(item: Item) -> float:
    return round(item.start + item_duration(item), DECIMALS)


def source_at(item: VideoItem, offset: float) -> float:
    """Source time shown ``offset`` seconds after the item's start (clamped to it)."""
    parts = pieces(item)
    offset = min(max(offset, 0.0), parts[-1].out_end)
    for piece in parts:
        if offset <= piece.out_end:
            return piece.source_start + (offset - piece.out_start) * piece.rate
    return item.source_out


def offset_of(item: VideoItem, source: float) -> float:
    """Seconds after the item's start at which source time ``source`` plays (clamped)."""
    source = min(max(source, item.source_in), item.source_out)
    for piece in pieces(item):
        if source <= piece.source_end:
            return piece.out_start + (source - piece.source_start) / piece.rate
    return item_duration(item)


def duration(timeline: Timeline) -> float:
    """Length of the video: where the last picture ends (the main track, a video layer,
    a sticker or a text); audio never makes it longer. Only audio: where that ends."""
    pictures = [
        item_end(i) for track in timeline.tracks for i in track.items if track.kind != "audio"
    ]
    if pictures:
        return max(pictures)
    return max((item_end(i) for t in timeline.tracks for i in t.items), default=0.0)


def relayout(timeline: Timeline) -> Timeline:
    """Place the main track's items one after another, each ``gap`` seconds after the
    previous one (a transition overlaps instead, and needs no gap), and sort the other
    tracks by start. Returns a new timeline."""
    timeline = timeline.model_copy(deep=True)
    cursor = 0.0
    for index, item in enumerate(timeline.main.items):
        if index == 0 or item.gap > 0:
            item.transition_in = None
        overlap = item.transition_in.duration if item.transition_in else 0.0
        item.start = round(max(cursor - overlap, 0.0) + item.gap, DECIMALS)
        cursor = item_end(item)
    for track in timeline.tracks[1:]:
        track.items.sort(key=lambda i: i.start)
    return timeline


def active_video(timeline: Timeline, t: float) -> VideoItem | None:
    """The main-track item showing at project time ``t`` (the incoming one during a
    transition)."""
    showing = None
    for item in timeline.main.items:
        if item.start <= t < item_end(item):
            showing = item
    return showing


def is_visual(item: Item) -> bool:
    return isinstance(item, VideoItem | TextItem | StickerItem)


def is_audible(item: Item) -> bool:
    return isinstance(item, VideoItem | AudioItem)
