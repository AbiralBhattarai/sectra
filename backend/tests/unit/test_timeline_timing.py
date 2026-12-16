"""Cases shared with frontend/src/studio/model/timing.test.ts (cases.json)."""

import json
from pathlib import Path
from uuid import uuid4

import pytest

from sectra.domain.models.timeline import (
    AssetRef,
    Keyframe,
    Placement,
    Timeline,
    Track,
    VideoItem,
)
from sectra.domain.services.keyframes import ease, placement_at
from sectra.domain.services.timeline_timing import (
    duration,
    item_duration,
    offset_of,
    relayout,
    source_at,
)

CASES = json.loads(
    (Path(__file__).parents[3] / "frontend" / "src" / "studio" / "model" / "cases.json").read_text(
        encoding="utf-8"
    )
)
ASSET = AssetRef(video_id=uuid4())


def video(**fields) -> VideoItem:
    return VideoItem(asset=ASSET, **fields)


@pytest.mark.parametrize("case", CASES["pieces"], ids=lambda c: c["name"])
def test_pieces(case):
    item = video(**case["item"])
    assert item_duration(item) == pytest.approx(case["duration"])
    for offset, expected in case["source_at"]:
        assert source_at(item, offset) == pytest.approx(expected)
    for source, expected in case["offset_of"]:
        assert offset_of(item, source) == pytest.approx(expected)


@pytest.mark.parametrize("case", CASES["relayout"], ids=lambda c: c["name"])
def test_relayout(case):
    timeline = relayout(
        Timeline(tracks=[Track(kind="main", items=[video(**i) for i in case["items"]])])
    )
    assert [i.start for i in timeline.main.items] == pytest.approx(case["starts"])
    assert duration(timeline) == pytest.approx(case["duration"])


@pytest.mark.parametrize("kind,p,expected", CASES["ease"])
def test_ease(kind, p, expected):
    assert ease(kind, p) == pytest.approx(expected)


@pytest.mark.parametrize("case", CASES["keyframes"], ids=lambda c: c["name"])
def test_keyframes(case):
    frames = [Keyframe.model_validate(k) for k in case["keyframes"]]
    base = Placement.model_validate(case["base"])
    for at, expected in case["at"]:
        placed = placement_at(base, frames, at)
        for field, value in expected.items():
            assert getattr(placed, field) == pytest.approx(value), (at, field)


@pytest.mark.parametrize("case", CASES["looks"], ids=lambda c: c["look"]["preset"])
def test_looks(case):
    from sectra.domain.models.timeline import Look
    from sectra.domain.services.looks import look_params

    params = look_params(Look(**case["look"]))
    expected = case["params"]
    assert params.brightness == pytest.approx(expected["brightness"])
    assert params.contrast == pytest.approx(expected["contrast"])
    assert params.saturation == pytest.approx(expected["saturation"])
    assert params.kelvin == expected["kelvin"]


def _apply(timeline, op, ids):
    from sectra.domain.models.timeline import Transition
    from sectra.domain.services import timeline_ops as ops

    name, *args = op
    if name == "split":
        timeline, _ = ops.split(timeline, ids[args[0]], args[1])
    elif name == "trim":
        timeline = ops.trim(timeline, ids[args[0]], args[1], args[2])
    elif name == "transition":
        timeline = ops.set_transition(
            timeline, ids[args[0]], Transition(kind=args[1], duration=args[2])
        )
    elif name == "delete":
        timeline = ops.delete(timeline, ids[args[0]])
    elif name == "move":
        timeline = ops.move(timeline, ids[args[0]], index=args[1])
    elif name == "insert":
        timeline, _ = ops.insert_video(timeline, ASSET, args[0], args[1], at=args[2])
    return timeline


@pytest.mark.parametrize("case", CASES["ops"], ids=lambda c: c["name"])
def test_ops(case):
    items = [video(**item) for item in case["items"]]
    timeline = relayout(Timeline(tracks=[Track(kind="main", items=items)]))
    ids = {item["id"]: item["id"] for item in case["items"]}
    for op in case["ops"]:
        timeline = _apply(timeline, op, ids)
    got = [
        [i.source_in, i.source_out, i.start, [[s.at, s.rate] for s in i.speed]]
        for i in timeline.main.items
    ]
    assert got == case["main"]


@pytest.mark.parametrize("case", CASES["snap"])
def test_snap(case):
    from sectra.domain.services.timeline_ops import snap

    t, beats, expected = case
    assert snap(t, beats) == expected
