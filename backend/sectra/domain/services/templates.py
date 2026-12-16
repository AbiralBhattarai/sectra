"""Templates: a project's structure without its footage, refilled with other footage.

A template keeps the main track's rhythm (each clip's length, speed, transition, look,
framing style, keyframes) and every other track as is (text, stickers, imported media,
music). Applying it cuts the target's footage, in order, into the template's slots."""

from sectra.domain.exceptions import AppValidationException
from sectra.domain.models.timeline import Timeline, Track, VideoItem
from sectra.domain.models.transcript import Word
from sectra.domain.services.timeline_timing import DECIMALS, relayout


def make_template(timeline: Timeline) -> Timeline:
    """The timeline with source footage taken out of every main-track clip (kept as
    slots: their spans tell how much footage each takes) and from overlay tracks."""
    template = timeline.model_copy(deep=True)
    for item in template.main.items:
        item.words = []
        item.framing.tracking = None
        item.framing.zooms = []
    for track in template.tracks[1:]:
        if track.kind == "overlay":
            track.items = [i for i in track.items if i.asset.asset_id is not None]
    template.character = None
    return template


def apply_template(template: Timeline, target: Timeline) -> Timeline:
    """``target``'s main-track footage, cut in order into ``template``'s slots. Slots
    left when the footage runs out are dropped."""
    footage = [
        (item.asset, item.source_in, item.source_out, item.words, item.framing.crop)
        for item in target.main.items
    ]
    if not footage:
        raise AppValidationException("The project has no footage to fill the template with")
    result = template.model_copy(deep=True)
    slots: list[VideoItem] = []
    k, position = 0, footage[0][1]
    for slot in template.main.items:
        need = slot.source_out - slot.source_in
        while k < len(footage) and footage[k][2] - position < min(need, 0.5):
            k += 1
            position = footage[k][1] if k < len(footage) else 0
        if k >= len(footage):
            break
        asset, _, end, words, crop = footage[k]
        take = min(need, end - position)
        filled = slot.model_copy(deep=True)
        filled.asset = asset
        filled.source_in = round(position, DECIMALS)
        filled.source_out = round(position + take, DECIMALS)
        filled.words = _inside(words, position, position + take)
        filled.framing.crop = crop
        filled.speed = [s for s in filled.speed if s.at < take] or filled.speed[:1]
        slots.append(filled)
        position += take
    if slots:
        slots[0].transition_in = None
    result.tracks[0] = Track(id=template.main.id, kind="main", items=slots)
    result.aspect = target.aspect
    result.character = target.character
    return relayout(result)


def _inside(words: list[Word], start: float, end: float) -> list[Word]:
    return [w for w in words if w.start >= start and w.end <= end]
