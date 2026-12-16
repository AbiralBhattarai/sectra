"""Edits the renderer can't honour are rejected before they are saved (replaces
``edl_rules``)."""

from uuid import UUID

from sectra.domain.exceptions import AppValidationException
from sectra.domain.models.timeline import Keyframe, Timeline, VideoItem
from sectra.domain.services.edl_rules import MAX_ZOOMS, MIN_RANGE_SECONDS
from sectra.domain.services.timeline_timing import item_duration

#: More items make the ffmpeg graph unwieldy.
MAX_ITEMS = 400


def validate_timeline(timeline: Timeline, source_durations: dict[UUID, float]) -> None:
    """``source_durations``: length of every source video the timeline uses."""
    count = sum(len(t.items) for t in timeline.tracks)
    if count > MAX_ITEMS:
        raise AppValidationException(f"A project can have at most {MAX_ITEMS} items")
    main = timeline.main.items
    for index, item in enumerate(main):
        if item.transition_in is not None:
            if index == 0:
                raise AppValidationException("The first clip can't have a transition in")
            shortest = min(item_duration(main[index - 1]), item_duration(item))
            if item.transition_in.duration >= shortest:
                raise AppValidationException(
                    f"Clip {index + 1}'s transition is longer than a clip it joins"
                )
    for track in timeline.tracks:
        for item in track.items:
            label = f"{track.kind} item {item.id}"
            if item_duration(item) < MIN_RANGE_SECONDS:
                raise AppValidationException(f"{label} is shorter than {MIN_RANGE_SECONDS}s")
            _check_keyframes(label, item.keyframes if hasattr(item, "keyframes") else [])
            if isinstance(item, VideoItem):
                _check_video(label, item, source_durations)
    if timeline.character is not None:
        moods = timeline.character.moods
        for index, mood in enumerate(moods):
            if mood.end - mood.start < MIN_RANGE_SECONDS:
                raise AppValidationException(f"Mood {index + 1} ends before it starts")
        if any(b.start < a.end - 1e-6 for a, b in zip(moods, moods[1:], strict=False)):
            raise AppValidationException("Character moods must be in order and not overlap")


def _check_video(label: str, item: VideoItem, durations: dict[UUID, float]) -> None:
    video_id = item.asset.video_id
    if video_id is not None:
        if video_id not in durations:
            raise AppValidationException(f"{label} uses an unknown video")
        if item.source_out > durations[video_id] + 1e-3:
            raise AppValidationException(f"{label} ends after its video does")
    framing = item.framing
    if len(framing.zooms) > MAX_ZOOMS:
        raise AppValidationException(f"{label} has more than {MAX_ZOOMS} zooms")
    previous_end = 0.0
    for zoom in framing.zooms:
        if zoom.end - zoom.start < MIN_RANGE_SECONDS:
            raise AppValidationException(f"{label}: a zoom ends before it starts")
        if zoom.start < previous_end - 1e-6:
            raise AppValidationException(f"{label}: zooms overlap or are out of order")
        previous_end = zoom.end
    if framing.tracking is not None:
        shots = framing.tracking.shots
        if not shots:
            raise AppValidationException(f"{label}: face tracking has no shots")
        # Millisecond tolerance: times are rounded to 3 decimals in places.
        if abs(shots[0].start - framing.tracking.span.start) > 1e-3:
            raise AppValidationException(f"{label}: the first shot must start where tracking does")
        if any(b.start <= a.start for a, b in zip(shots, shots[1:], strict=False)):
            raise AppValidationException(f"{label}: shots must be in order")


def _check_keyframes(label: str, keyframes: list[Keyframe]) -> None:
    if any(b.at <= a.at for a, b in zip(keyframes, keyframes[1:], strict=False)):
        raise AppValidationException(f"{label}: keyframes must be in order, one per time")
