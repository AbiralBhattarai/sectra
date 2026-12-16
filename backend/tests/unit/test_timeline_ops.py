from uuid import uuid4

import pytest

from sectra.domain.enums.aspect_ratio_enum import AspectRatio
from sectra.domain.exceptions import AppValidationException
from sectra.domain.models.edl import Captions, Crop, Edl, Music, Overlay, Zoom
from sectra.domain.models.speech import TimeSpan
from sectra.domain.models.timeline import (
    AssetRef,
    Keyframe,
    Placement,
    SpeedStep,
    TextItem,
    Timeline,
    Transition,
    VideoItem,
)
from sectra.domain.models.transcript import Word
from sectra.domain.services import timeline_ops as ops
from sectra.domain.services.timeline_migration import edl_to_timeline, timeline_for_span
from sectra.domain.services.timeline_rules import validate_timeline
from sectra.domain.services.timeline_timing import duration, item_duration

VIDEO = uuid4()
SOURCE = AssetRef(video_id=VIDEO)
WORDS = [Word(text=f"w{i}", start=i, end=i + 0.5) for i in range(30)]


def two_clips() -> tuple[Timeline, str, str]:
    t, a = ops.insert_video(Timeline(), SOURCE, 0, 4, words=WORDS)
    t, b = ops.insert_video(t, SOURCE, 10, 13, words=WORDS)
    return t, a, b


def test_insert_keeps_only_the_words_inside_and_lays_out_back_to_back():
    t, a, b = two_clips()
    first, second = t.main.items
    assert [w.text for w in first.words] == ["w0", "w1", "w2", "w3"]
    assert (first.start, second.start) == (0, 4)
    assert duration(t) == 7


def test_insert_at_a_time_goes_to_the_nearest_boundary():
    t, a, b = two_clips()
    t, c = ops.insert_video(t, SOURCE, 20, 21, at=0.4)
    assert [i.id for i in t.main.items] == [c, a, b]


def test_ops_never_change_their_input():
    t, a, _ = two_clips()
    before = t.model_dump()
    ops.trim(t, a, source_out=2)
    ops.delete(t, a)
    assert t.model_dump() == before


def test_split_video_keeps_footage_words_and_speed_on_each_side():
    t, a, _ = two_clips()
    t = ops.set_speed(t, a, [SpeedStep(at=0, rate=1), SpeedStep(at=2, rate=2)])
    t, right = ops.split(t, a, 1.5)
    left_item, right_item = t.main.items[0], t.main.items[1]
    assert (left_item.source_in, left_item.source_out) == (0, 1.5)
    assert (right_item.source_in, right_item.source_out) == (1.5, 4)
    assert [s.model_dump() for s in right_item.speed] == [
        {"at": 0, "rate": 1},
        {"at": 0.5, "rate": 2},
    ]
    assert [w.text for w in left_item.words] == ["w0", "w1"]
    assert [w.text for w in right_item.words] == ["w2", "w3"]
    assert right_item.id == right
    # Split doesn't change the length: 1.5 + (0.5 + 2/2)
    assert duration(t) == pytest.approx(1.5 + 1.5 + 3)


def test_split_outside_the_item_is_rejected():
    t, a, _ = two_clips()
    with pytest.raises(AppValidationException):
        ops.split(t, a, 5)


def test_trim_moves_speed_steps_with_the_footage():
    t, a, _ = two_clips()
    t = ops.set_speed(t, a, [SpeedStep(at=0, rate=1), SpeedStep(at=2, rate=0.5)])
    t = ops.trim(t, a, source_in=1)
    assert [s.model_dump() for s in t.main.items[0].speed] == [
        {"at": 0, "rate": 1},
        {"at": 1, "rate": 0.5},
    ]
    t = ops.trim(t, a, source_in=3)
    assert [s.model_dump() for s in t.main.items[0].speed] == [{"at": 0, "rate": 0.5}]


def test_transition_overlaps_and_first_clip_cannot_have_one():
    t, a, b = two_clips()
    t = ops.set_transition(t, b, Transition(kind="fade", duration=1))
    assert t.main.items[1].start == 3
    assert duration(t) == 6
    with pytest.raises(AppValidationException):
        ops.set_transition(t, a, Transition())
    # Reordering drops a transition that would land on the first clip.
    t = ops.move(t, b, index=0)
    assert t.main.items[0].transition_in is None


def test_text_sticker_audio_go_on_their_own_tracks():
    t, _, _ = two_clips()
    t, text = ops.add_text(t, "Wait for it", 1, 2, animation_in="pop")
    t, music = ops.add_audio(t, AssetRef(music="abc-beat.mp3"), 0, 7, loop=True, duck=True)
    kinds = [track.kind for track in t.tracks]
    assert kinds == ["main", "text", "audio"]
    t = ops.retime(t, text, start=3)
    _, item = ops.find(t, text)
    assert isinstance(item, TextItem) and item.start == 3
    with pytest.raises(AppValidationException):
        ops.add_text(t, "", 0, 1)


def test_update_validates_and_refuses_identity_fields():
    t, a, _ = two_clips()
    t = ops.update(t, a, look={"preset": "warm", "contrast": 0.2})
    assert t.main.items[0].look.preset == "warm"
    with pytest.raises(AppValidationException):
        ops.update(t, a, volume=9)
    with pytest.raises(AppValidationException):
        ops.update(t, a, id="x")


def test_keyframes_replace_same_time_and_stay_sorted():
    t, a, _ = two_clips()
    t = ops.set_keyframe(t, a, Keyframe(at=2, placement=Placement(scale=1.2)))
    t = ops.set_keyframe(t, a, Keyframe(at=0, placement=Placement()))
    t = ops.set_keyframe(t, a, Keyframe(at=2, placement=Placement(scale=1.5)))
    assert [(k.at, k.placement.scale) for k in t.main.items[0].keyframes] == [(0, 1), (2, 1.5)]
    t = ops.remove_keyframe(t, a, 0)
    assert len(t.main.items[0].keyframes) == 1


def test_overlay_video_is_a_pip_at_a_time():
    t, _, _ = two_clips()
    t, pip = ops.insert_video(t, SOURCE, 30, 32, overlay=True, at=1)
    assert t.tracks[1].kind == "overlay"
    _, item = ops.find(t, pip)
    assert isinstance(item, VideoItem) and item.start == 1 and item.placement.scale == 0.4


def test_rules():
    t, a, b = two_clips()
    validate_timeline(t, {VIDEO: 60})
    with pytest.raises(AppValidationException, match="ends after"):
        validate_timeline(t, {VIDEO: 12})
    with pytest.raises(AppValidationException, match="unknown video"):
        validate_timeline(t, {})
    long_fade = ops.set_transition(t, b, Transition(duration=3))
    with pytest.raises(AppValidationException, match="transition"):
        validate_timeline(long_fade, {VIDEO: 60})


def test_snap_to_beats():
    assert ops.snap(1.1, [0.5, 1.0, 1.5]) == 1.0
    assert ops.snap(1.3, [0.5, 1.0, 1.6]) == 1.3


def test_set_aspect():
    t, _, _ = two_clips()
    assert ops.set_aspect(t, AspectRatio.STANDARD).aspect == AspectRatio.STANDARD


def test_timeline_for_span():
    t = timeline_for_span(VIDEO, TimeSpan(start=2, end=5), WORDS)
    item = t.main.items[0]
    assert (item.source_in, item.source_out) == (2, 5)
    assert [w.text for w in item.words] == ["w2", "w3", "w4"]


def test_edl_to_timeline_keeps_the_whole_edit():
    edl = Edl(
        aspect=AspectRatio.LANDSCAPE,
        crop=Crop(x=0.3, scale=1.2),
        ranges=[TimeSpan(start=0, end=4), TimeSpan(start=10, end=13)],
        captions=Captions(words=WORDS[:14], y=0.6),
        overlays=[Overlay(text="Hook", start=0.5, end=2)],
        music=Music(file="abc-beat.mp3", volume=0.2),
        zooms=[Zoom(start=1, end=2, scale=1.3), Zoom(start=11, end=12, scale=1.2)],
    )
    t = edl_to_timeline(edl, VIDEO)
    first, second = t.main.items
    assert t.aspect == AspectRatio.LANDSCAPE
    assert (first.source_in, second.source_in, second.start) == (0, 10, 4)
    assert first.framing.crop.x == 0.3
    assert [z.start for z in first.framing.zooms] == [1]
    assert [z.start for z in second.framing.zooms] == [11]
    assert [w.text for w in second.words] == ["w10", "w11", "w12"]
    text = t.tracks[1].items[0]
    assert (text.start, item_duration(text), text.text) == (0.5, 1.5, "Hook")
    music = t.tracks[2].items[0]
    assert (music.duration, music.loop, music.duck, music.volume) == (7, True, True, 0.2)
    assert t.captions.y == 0.6


def test_overlapping_overlays_and_sounds_go_on_new_layers():
    t, _ = ops.insert_video(Timeline(), SOURCE, 0, 10)
    t, first = ops.insert_video(t, SOURCE, 20, 24, overlay=True, at=1)
    t, second = ops.insert_video(t, SOURCE, 30, 33, overlay=True, at=2)  # overlaps the first
    t, later = ops.insert_video(t, SOURCE, 40, 41, overlay=True, at=6)  # fits after it
    overlays = [tr for tr in t.tracks if tr.kind == "overlay"]
    assert [[i.id for i in tr.items] for tr in overlays] == [[first, later], [second]]

    t, a = ops.add_audio(t, SOURCE, 0, 5)
    t, b = ops.add_audio(t, SOURCE, 2, 5)
    audio = [tr for tr in t.tracks if tr.kind == "audio"]
    assert [[i.id for i in tr.items] for tr in audio] == [[a], [b]]


def test_main_clips_go_anywhere_and_leave_gaps():
    t, a, b = two_clips()  # a: 0-4, b: 4-7
    t = ops.move(t, b, start=6)
    assert [i.start for i in t.main.items] == [0, 6]
    assert t.main.items[1].gap == 2
    assert duration(t) == 9
    t = ops.move(t, a, start=10)  # past b: the order follows time
    assert [i.id for i in t.main.items] == [b, a]
    assert [i.start for i in t.main.items] == [6, 10]
    with pytest.raises(AppValidationException, match="Another clip is there"):
        ops.move(t, a, start=7)
    packed = ops.close_gaps(t)
    assert [i.start for i in packed.main.items] == [0, 3]


def test_a_transition_joins_a_clip_across_its_gap():
    t, _, b = two_clips()
    t = ops.move(t, b, start=6)
    t = ops.set_transition(t, b, Transition(kind="fade", duration=0.5))
    assert t.main.items[1].gap == 0
    assert t.main.items[1].start == 3.5
    validate_timeline(t, {VIDEO: 60})


def test_video_layers_outlast_the_main_track():
    t, _, _ = two_clips()
    t, _ = ops.insert_video(t, SOURCE, 0, 5, overlay=True, at=5)
    assert duration(t) == 10
    t, _ = ops.add_audio(t, SOURCE, 0, 20)
    assert duration(t) == 10  # sound never makes the video longer
