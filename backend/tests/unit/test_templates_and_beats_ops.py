from uuid import uuid4

from sectra.domain.models.timeline import AssetRef, Look, Timeline, Track, Transition, VideoItem
from sectra.domain.services import timeline_ops as ops
from sectra.domain.services.templates import apply_template, make_template
from sectra.domain.services.timeline_timing import item_end, relayout


def main(*spans, video=None):
    video = video or uuid4()
    items = [VideoItem(asset=AssetRef(video_id=video), source_in=a, source_out=b) for a, b in spans]
    return relayout(Timeline(tracks=[Track(kind="main", items=items)]))


def test_snap_cuts_shortens_clips_onto_earlier_beats():
    t = ops.set_beats(main((10, 14), (30, 33)), [1, 3.8, 5.0, 6.5])
    snapped = ops.snap_cuts_to_beats(t, tolerance=0.3)
    ends = [round(item_end(i), 3) for i in snapped.main.items]
    assert ends == [3.8, 6.5]  # 4.0 → 3.8; 6.8 → 6.5 (6.8-0.3 ≤ 6.5)
    assert snapped.main.items[0].source_out == 13.8


def test_template_keeps_the_rhythm_and_takes_the_footage():
    source = main((0, 2), (5, 6), (9, 12))
    source = ops.update(source, source.main.items[1].id, look=Look(preset="warm").model_dump())
    second = source.main.items[1].id
    source = ops.set_transition(source, second, Transition(kind="fade", duration=0.3))
    source, _ = ops.add_text(source, "HOOK", 0, 1.5)
    template = make_template(source)

    video = uuid4()
    target = main((100, 110), video=video)
    result = apply_template(template, target)
    items = result.main.items
    assert [(i.source_in, i.source_out) for i in items] == [(100, 102), (102, 103), (103, 106)]
    assert all(i.asset.video_id == video for i in items)
    assert items[1].look.preset == "warm" and items[1].transition_in.kind == "fade"
    assert any(i.type == "text" and i.text == "HOOK" for t in result.tracks for i in t.items)


def test_template_drops_slots_when_footage_runs_out():
    template = make_template(main((0, 2), (5, 7), (9, 11)))
    result = apply_template(template, main((50, 53)))
    assert [(i.source_in, i.source_out) for i in result.main.items] == [(50, 52), (52, 53)]
