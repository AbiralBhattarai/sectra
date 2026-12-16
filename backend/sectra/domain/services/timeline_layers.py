"""Layer operations ≡ ``frontend/src/studio/model/uiOps.ts`` (moveToLayer, setTrackFlags,
extractAudio, dropMedia): moving items between layers, a layer's mute/hide switches, taking
a clip's sound onto its own layer, and placing footage at a time on a chosen layer.

Pure: each returns a new timeline (laid out again) and never changes its input."""

from sectra.domain.exceptions import AppValidationException
from sectra.domain.models.timeline import (
    TRACK_ITEMS,
    AssetRef,
    AudioItem,
    Placement,
    Timeline,
    Track,
    VideoItem,
)
from sectra.domain.models.transcript import Word
from sectra.domain.services import timeline_ops as ops
from sectra.domain.services.timeline_timing import DECIMALS, item_duration, item_end, relayout

#: Where a new layer goes: ``track_id="new"``.
NEW_LAYER = "new"
FULL_FRAME = Placement()


def move_to_layer(
    timeline: Timeline, item_id: str, target: str, start: float | None = None
) -> Timeline:
    """Move an item onto another layer of the same kind of item (``"new"``: a new layer
    on top), starting at ``start`` (default: where it is). Video clips move between the
    main track and video layers; a clip lifted off the main track keeps covering the
    whole frame. A layer left empty is removed."""
    copy = timeline.model_copy(deep=True)
    (ti, ii), item = ops.find(copy, item_id)
    source = copy.tracks[ti]
    at = round(max(item.start if start is None else start, 0.0), DECIMALS)
    if target == NEW_LAYER:
        dest = Track(kind="overlay" if source.kind == "main" else source.kind)
        copy.tracks.append(dest)
    else:
        found = next((t for t in copy.tracks if t.id == target), None)
        if found is None:
            raise AppValidationException(f"No track {target}")
        if TRACK_ITEMS[found.kind] != TRACK_ITEMS[source.kind]:
            raise AppValidationException("That layer holds a different kind of item")
        if found is source:
            return timeline
        dest = found
    length = item_duration(item)
    if not _free(dest, at, at + length, item_id):
        raise AppValidationException("That layer already has something there")
    source.items.pop(ii)
    if source.kind != "main" and not source.items:
        copy.tracks.remove(source)
    if isinstance(item, VideoItem):
        item.transition_in = None
        item.gap = 0.0
    if dest.kind == "main":
        dest.items.append(item)
        starts = {i.id: (at if i.id == item_id else i.start) for i in dest.items}
        dest.items.sort(key=lambda i: starts[i.id])
        return ops.fix_main_starts(copy, starts)
    item.start = at
    dest.items.append(item)
    return relayout(copy)


def set_layer(
    timeline: Timeline, track_id: str, *, muted: bool | None = None, hidden: bool | None = None
) -> Timeline:
    """A layer's switches: ``muted`` silences it, ``hidden`` leaves its picture out."""
    copy = timeline.model_copy(deep=True)
    track = next((t for t in copy.tracks if t.id == track_id), None)
    if track is None:
        raise AppValidationException(f"No track {track_id}")
    if muted is not None:
        track.muted = muted
    if hidden is not None:
        track.hidden = hidden
    return copy


def extract_audio(timeline: Timeline, item_id: str) -> tuple[Timeline, str]:
    """Copy a video clip's sound onto an audio layer (same footage, same times) and mute
    the clip, so the sound can be moved, trimmed or faded on its own."""
    copy = timeline.model_copy(deep=True)
    _, item = ops.find(copy, item_id)
    if not isinstance(item, VideoItem):
        raise AppValidationException("Only a video clip's sound can be taken")
    if any(s.rate != 1 for s in item.speed):
        raise AppValidationException("Set the clip back to normal speed to take its sound")
    if item.volume == 0:
        raise AppValidationException("This clip is already silent")
    length = item_duration(item)
    audio = AudioItem(
        asset=item.asset.model_copy(),
        start=item.start,
        duration=length,
        source_in=item.source_in,
        volume=item.volume,
        fade_in=item.fade_in,
        fade_out=item.fade_out,
    )
    item.volume = 0
    layer = next(
        (t for t in copy.tracks if t.kind == "audio" and _free(t, item.start, item.start + length)),
        None,
    )
    if layer is None:
        layer = Track(kind="audio")
        copy.tracks.append(layer)
    layer.items.append(audio)
    return copy, audio.id


def place_footage(
    timeline: Timeline,
    asset: AssetRef,
    source_in: float,
    source_out: float,
    at: float,
    track_id: str,
    words: list[Word] | None = None,
) -> tuple[Timeline, str]:
    """Footage at project time ``at`` on ``track_id`` (≡ dropping it in the Studio):
    the main track gets it exactly there when that space is free (else at the nearest
    cut, the clips after it moving along); a video layer gets it full frame when free
    there (else, like ``"new"``, a new layer)."""
    start = round(max(at, 0.0), DECIMALS)
    length = source_out - source_in
    if length <= 0:
        raise AppValidationException("A video item must end after it starts")
    track = next((t for t in timeline.tracks if t.id == track_id), None)
    if track_id != NEW_LAYER and track is None:
        raise AppValidationException(f"No track {track_id}")
    if track is not None and track.kind == "main":
        placed, item_id = ops.insert_video(
            timeline, asset, source_in, source_out, at=start, words=words
        )
        if not _free(track, start, start + length):
            return placed, item_id
        starts = {i.id: i.start for i in timeline.main.items} | {item_id: start}
        placed.main.items.sort(key=lambda i: starts[i.id])
        return ops.fix_main_starts(placed, starts), item_id
    if track is not None and track.kind != "overlay":
        raise AppValidationException(f"Track {track_id} is a {track.kind} track")
    layer = track.id if track is not None and _free(track, start, start + length) else None
    base = timeline
    if layer is None:
        base, layer = ops.add_track(timeline, "overlay")
    placed, item_id = ops.insert_video(
        base, asset, source_in, source_out, at=start, words=words, overlay=True, track_id=layer
    )
    return ops.update(placed, item_id, placement=FULL_FRAME.model_dump()), item_id


def _free(track: Track, start: float, end: float, except_id: str | None = None) -> bool:
    return all(
        i.id == except_id or item_end(i) <= start + 1e-6 or i.start >= end - 1e-6
        for i in track.items
    )
