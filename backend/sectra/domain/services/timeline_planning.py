"""A timeline resolved for rendering: output pixels, item-local and project times.
The preview (``frontend/src/studio``) computes the same quantities from the same rules:
pieces, crop windows, tracking moves and zoom cues in item time, keyframes, captions
paged in project time."""

from dataclasses import dataclass

from sectra.domain.enums.caption_style_enum import CaptionStyle
from sectra.domain.exceptions import FootageMissingException
from sectra.domain.models.character import MouthCue
from sectra.domain.models.media_asset import MediaAsset
from sectra.domain.models.render import (
    AudioPlan,
    CaptionCue,
    CharacterPlan,
    CropBox,
    CropMove,
    LayerTransform,
    PiecePlan,
    PipBox,
    TextPlan,
    TimedText,
    TimelinePlan,
    TimePiece,
    VisualPlan,
    ZoomCue,
)
from sectra.domain.models.timeline import (
    AssetRef,
    AudioItem,
    Framing,
    StickerItem,
    TextItem,
    Timeline,
    VideoItem,
)
from sectra.domain.models.transcript import Word
from sectra.domain.services.caption_pages import hide_time, paginate
from sectra.domain.services.character_timeline import character_box
from sectra.domain.services.framing import (
    OUTPUT_SIZES,
    crop_at,
    crop_window,
    facecam_window,
    pip_box,
    tracking_on,
)
from sectra.domain.services.segment_planning import covering
from sectra.domain.services.timeline_timing import duration, item_duration, offset_of, pieces

_MIN_SECONDS = 0.05


@dataclass(frozen=True)
class MediaInfo:
    """What the planner needs to know about an asset's file."""

    width: int = 0
    height: int = 0
    has_audio: bool = True


def asset_key(ref: AssetRef) -> str:
    if ref.video_id is not None:
        return f"video:{ref.video_id}"
    if ref.asset_id is not None:
        return f"asset:{ref.asset_id}"
    return f"music:{ref.music}"


def plan_timeline(
    timeline: Timeline, media: dict[str, MediaInfo], mouth_cues: list[MouthCue] | None = None
) -> TimelinePlan:
    """``media``: every asset the timeline uses, by ``asset_key``."""
    width, height = OUTPUT_SIZES[timeline.aspect]
    total = round(duration(timeline), 3)
    main_track = timeline.main
    main = (
        []
        if main_track.hidden
        else [
            _visual(item, media[asset_key(item.asset)], timeline, width, height, main_track.muted)
            for item in main_track.items
        ]
    )
    layers: list[VisualPlan] = []
    texts: list[TextPlan] = []
    audio: list[AudioPlan] = []
    for track in timeline.tracks[1:]:
        for item in track.items:
            if item.start >= total - _MIN_SECONDS:
                continue
            if isinstance(item, VideoItem) and not track.hidden:
                layers.append(
                    _visual(
                        item, media[asset_key(item.asset)], timeline, width, height, track.muted
                    )
                )
            elif isinstance(item, StickerItem) and not track.hidden:
                layers.append(_sticker(item, media[asset_key(item.asset)], timeline, width))
            elif isinstance(item, TextItem) and not track.hidden:
                texts.append(
                    TextPlan(
                        item=item, start=item.start, end=min(item.start + item.duration, total)
                    )
                )
            elif isinstance(item, AudioItem) and not track.muted:
                audio.append(_audio(item, total))
    words = _caption_words(timeline)
    return TimelinePlan(
        width=width,
        height=height,
        fps=timeline.fps,
        duration=total,
        main=main,
        layers=layers,
        texts=texts,
        caption_style=timeline.captions.style,
        caption_y=timeline.captions.y,
        caption_x=timeline.captions.x,
        captions=_cues(words, timeline.captions.style),
        subtitles=_cues(words, CaptionStyle.CLEAN),
        audio=audio,
        character=_character(timeline, mouth_cues or [], width, height),
        character_map=_character_map(timeline),
    )


# --- visuals --------------------------------------------------------------------------


def _visual(
    item: VideoItem,
    info: MediaInfo,
    timeline: Timeline,
    out_width: int,
    out_height: int,
    muted: bool,
) -> VisualPlan:
    is_main = any(i.id == item.id for i in timeline.main.items)
    framing = item.framing if is_main else _plain(item.framing)
    pane_width, pane_height = out_width, out_height
    if not is_main:
        pane_width = _even(out_width * item.placement.scale)
        pane_height = _even(pane_width * out_height / out_width)
    split = framing.split_screen and not tracking_on(framing) and framing.facecam is None
    x, y, crop_width, crop_height = crop_window(
        info.width, info.height, timeline.aspect, crop_at(framing, item.source_in), split
    )
    crops = [CropBox(x=x, y=y, width=crop_width, height=crop_height)]
    if split:
        crops.append(crops[0].model_copy(update={"x": x + info.width // 2}))
    moves = _crop_moves(item, framing, info, timeline) if tracking_on(framing) else []
    return VisualPlan(
        item_id=item.id,
        asset=asset_key(item.asset),
        start=item.start,
        duration=item_duration(item),
        pieces=[
            PiecePlan(source_start=p.source_start, source_end=p.source_end, rate=p.rate)
            for p in pieces(item)
        ],
        has_audio=info.has_audio,
        pane_width=pane_width,
        pane_height=pane_height,
        crops=crops,
        crop_moves=moves if len(moves) > 1 else [],
        zooms=[] if split else _zooms(item, framing),
        pip=_pip(framing, info, timeline) if is_main else None,
        look=item.look,
        transform=LayerTransform(
            placement=item.placement,
            keyframes=item.keyframes,
        ),
        transition=item.transition_in.kind if item.transition_in else None,
        transition_duration=item.transition_in.duration if item.transition_in else 0,
        volume=0 if muted else item.volume,
        fade_in=item.fade_in,
        fade_out=item.fade_out,
    )


def _plain(framing: Framing) -> Framing:
    """Overlay (picture-in-picture) items: crop, zooms and tracking only."""
    return framing.model_copy(update={"split_screen": False, "facecam": None})


def _sticker(item: StickerItem, info: MediaInfo, timeline: Timeline, out_width: int) -> VisualPlan:
    pane_width = _even(out_width * item.placement.scale)
    ratio = info.height / info.width if info.width else 1.0
    return VisualPlan(
        item_id=item.id,
        asset=asset_key(item.asset),
        start=item.start,
        duration=item.duration,
        has_audio=False,
        pane_width=pane_width,
        pane_height=_even(pane_width * ratio),
        transform=LayerTransform(placement=item.placement, keyframes=item.keyframes),
    )


def _crop_moves(
    item: VideoItem, framing: Framing, info: MediaInfo, timeline: Timeline
) -> list[CropMove]:
    """Where the crop window jumps, in item time: at its start and at each shot start
    inside the item's footage."""
    moves: list[CropMove] = []
    starts = [s.start for s in framing.tracking.shots if item.source_in < s.start < item.source_out]
    for t in [item.source_in, *starts]:
        x, y, _, _ = crop_window(info.width, info.height, timeline.aspect, crop_at(framing, t))
        if not moves or (moves[-1].x, moves[-1].y) != (x, y):
            moves.append(CropMove(time=round(offset_of(item, t), 3), x=x, y=y))
    return moves


def _zooms(item: VideoItem, framing: Framing) -> list[ZoomCue]:
    """Zooms (source time) moved to item time; parts outside the footage disappear."""
    cues = []
    for zoom in framing.zooms:
        start = round(offset_of(item, zoom.start), 3)
        end = round(offset_of(item, zoom.end), 3)
        if end - start < _MIN_SECONDS:
            continue
        ramp = 0.0
        if zoom.ramp > 0:
            ramp = round(offset_of(item, zoom.start + zoom.ramp) - offset_of(item, zoom.start), 3)
            # A push whose start was trimmed away is already partly in.
            ramp = max(ramp, 0.001)
        cues.append(ZoomCue(start=start, end=end, scale=zoom.scale, ramp=ramp))
    return cues


def _pip(framing: Framing, info: MediaInfo, timeline: Timeline) -> PipBox | None:
    if framing.facecam is None:
        return None
    sx, sy, sw, sh = facecam_window(info.width, info.height, timeline.aspect, framing.facecam)
    x, y, width, height = pip_box(timeline.aspect)
    source = CropBox(x=sx, y=sy, width=sw, height=sh)
    return PipBox(source=source, x=x, y=y, width=width, height=height)


# --- audio ----------------------------------------------------------------------------


def _audio(item: AudioItem, total: float) -> AudioPlan:
    return AudioPlan(
        item_id=item.id,
        asset=asset_key(item.asset),
        start=item.start,
        duration=round(min(item.duration, total - item.start), 3),
        source_in=item.source_in,
        volume=item.volume,
        fade_in=item.fade_in,
        fade_out=item.fade_out,
        loop=item.loop,
        duck=item.duck,
    )


# --- captions, narrator ---------------------------------------------------------------


def _caption_words(timeline: Timeline) -> list[Word]:
    """Words spoken in the main track's items, moved to project time."""
    words: list[Word] = []
    for item in timeline.main.items:
        for word in item.words:
            if word.start < item.source_in or word.end > item.source_out:
                continue
            start = item.start + offset_of(item, word.start)
            end = item.start + offset_of(item, word.end)
            words.append(Word(text=word.text, start=round(start, 3), end=round(end, 3)))
    words.sort(key=lambda w: w.start)
    return words


def _cues(words: list[Word], style: CaptionStyle) -> list[CaptionCue]:
    pages = paginate(words, style)
    cues = []
    for index, page in enumerate(pages):
        timed = [TimedText(text=w.text, start=w.start, end=w.end) for w in page]
        cues.append(
            CaptionCue(words=timed, start=timed[0].start, end=round(hide_time(pages, index), 3))
        )
    return cues


def _character(
    timeline: Timeline, cues: list[MouthCue], width: int, height: int
) -> CharacterPlan | None:
    track = timeline.character
    if track is None or not track.enabled or not timeline.main.items:
        return None
    x, y, box_width, box_height = character_box(timeline.aspect, track)
    sources = [(i.source_in, i.source_out) for i in timeline.main.items]
    low, high = min(s for s, _ in sources), max(e for _, e in sources)
    return CharacterPlan(
        name=track.name,
        x=x,
        y=y,
        width=box_width,
        height=box_height,
        # Only what the video can show, so the plan stays small for long stories.
        cues=[c for c in cues if c.end > low and c.start < high],
        moods=track.moods,
    )


def _character_map(timeline: Timeline) -> list[TimePiece]:
    if timeline.character is None:
        return []
    result = []
    for item in timeline.main.items:
        for piece in pieces(item):
            result.append(
                TimePiece(
                    out_start=round(item.start + piece.out_start, 6),
                    out_end=round(item.start + piece.out_end, 6),
                    source_start=piece.source_start,
                    rate=piece.rate,
                )
            )
    return result


def assign_footage(
    plan: TimelinePlan, segments: dict[str, list[MediaAsset]]
) -> dict[str, MediaAsset]:
    """Point every speed piece of an asset kept in segments (``segments`` by asset key)
    at the segment that holds it. Returns the segments used, by their asset key.
    Raises ``FootageMissingException`` for footage no single segment covers."""
    used: dict[str, MediaAsset] = {}
    for visual in [*plan.main, *plan.layers]:
        parts = segments.get(visual.asset)
        if parts is None:
            continue
        for piece in visual.pieces:
            segment = covering(parts, piece.source_start, piece.source_end)
            if segment is None:
                raise FootageMissingException(
                    f"The video from {piece.source_start:.1f} s to {piece.source_end:.1f} s "
                    "isn't downloaded yet; fetch that stretch first"
                )
            key = asset_key(AssetRef(asset_id=segment.id))
            piece.file, piece.offset = key, segment.source_start
            used[key] = segment
    for audio in plan.audio:
        parts = segments.get(audio.asset)
        if parts is None:
            continue
        end = audio.source_in + audio.duration
        segment = covering(parts, audio.source_in, end)
        if segment is None:
            raise FootageMissingException(
                f"The sound from {audio.source_in:.1f} s to {end:.1f} s "
                "isn't downloaded yet; fetch that stretch first"
            )
        key = asset_key(AssetRef(asset_id=segment.id))
        audio.asset, audio.source_in = key, round(audio.source_in - segment.source_start, 3)
        used[key] = segment
    return used


def map_to_source(character_map: list[TimePiece], t: float) -> float:
    """Narration source time at project time ``t`` (the narrator's clock)."""
    current = character_map[0] if character_map else None
    for piece in character_map:
        if piece.out_start <= t:
            current = piece
    if current is None:
        return t
    return current.source_start + (min(t, current.out_end) - current.out_start) * current.rate


def _even(value: float) -> int:
    return max(2, int(round(value / 2)) * 2)
