"""timeline_layers ≡ uiOps.ts (layers.test.ts, placement.test.ts, drop.test.ts)."""

from uuid import uuid4

import pytest

from sectra.domain.exceptions import AppValidationException
from sectra.domain.models.timeline import AssetRef, Timeline
from sectra.domain.services import timeline_layers as layers
from sectra.domain.services import timeline_ops as ops

SOURCE = AssetRef(video_id=uuid4())


def film() -> Timeline:
    t, _ = ops.insert_video(Timeline(), SOURCE, 0, 4)  # main 0-4
    return t


def kinds(t: Timeline, kind: str) -> list[list[str]]:
    return [[i.id for i in track.items] for track in t.tracks if track.kind == kind]


def test_moves_between_layers_refuses_a_busy_spot_and_drops_an_emptied_layer():
    t = film()
    t, a = ops.insert_video(t, SOURCE, 0, 4, overlay=True, at=0)
    t, b = ops.insert_video(t, SOURCE, 0, 4, overlay=True, at=1)
    first = next(x for x in t.tracks if x.kind == "overlay")
    with pytest.raises(AppValidationException, match="already has something"):
        layers.move_to_layer(t, b, first.id)
    lifted = layers.move_to_layer(t, a, "new")
    assert kinds(lifted, "overlay") == [[b], [a]]
    t, _ = ops.add_text(t, "hi", 0, 1)
    text_track = next(x for x in t.tracks if x.kind == "text")
    with pytest.raises(AppValidationException, match="different kind"):
        layers.move_to_layer(t, a, text_track.id)


def test_video_clips_move_between_the_main_track_and_layers():
    t = film()
    t, b = ops.insert_video(t, SOURCE, 10, 12)  # main 4-6
    t = layers.move_to_layer(t, b, "new", 1)
    assert kinds(t, "overlay") == [[b]] and t.tracks[-1].items[0].start == 1
    t = layers.move_to_layer(t, b, t.main.id, 5)
    assert [(i.id == b, i.start) for i in t.main.items] == [(False, 0), (True, 5)]
    assert kinds(t, "overlay") == []


def test_place_footage_like_a_drop():
    t = film()
    placed, a = layers.place_footage(t, SOURCE, 10, 12, 6, t.main.id)
    assert [(i.id == a, i.start) for i in placed.main.items] == [(False, 0), (True, 6)]
    busy, b = layers.place_footage(t, SOURCE, 10, 12, 3, t.main.id)
    assert busy.main.items[1].id == b and busy.main.items[1].start == 4
    t, c = layers.place_footage(t, SOURCE, 0, 2, 1, "new")
    layer = next(x for x in t.tracks if x.kind == "overlay")
    assert layer.items[0].placement.scale == 1
    t, d = layers.place_footage(t, SOURCE, 0, 2, 1.5, layer.id)  # busy: a new layer
    assert kinds(t, "overlay") == [[c], [d]]


def test_extract_audio_and_layer_switches():
    t = film()
    clip = t.main.items[0].id
    t, sound = layers.extract_audio(t, clip)
    assert t.main.items[0].volume == 0
    audio = next(x for x in t.tracks if x.kind == "audio")
    assert audio.items[0].id == sound and audio.items[0].duration == 4
    with pytest.raises(AppValidationException, match="already silent"):
        layers.extract_audio(t, clip)
    t = layers.set_layer(t, audio.id, muted=True, hidden=False)
    assert next(x for x in t.tracks if x.id == audio.id).muted
