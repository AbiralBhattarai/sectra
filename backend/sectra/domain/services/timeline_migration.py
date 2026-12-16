"""Old per-clip edits (``Edl``) as timelines: the data migration and ``for_span``."""

from uuid import UUID

from sectra.domain.models.edl import Edl
from sectra.domain.models.speech import TimeSpan
from sectra.domain.models.timeline import (
    AssetRef,
    AudioItem,
    CaptionSettings,
    Framing,
    Placement,
    TextItem,
    Timeline,
    Track,
    VideoItem,
)
from sectra.domain.models.transcript import Word
from sectra.domain.services.edl_timing import output_duration
from sectra.domain.services.timeline_timing import relayout


def timeline_for_span(video_id: UUID, span: TimeSpan, words: list[Word]) -> Timeline:
    """An untouched clip: one main-track item playing ``span`` of the source, captioned
    with the words spoken inside it."""
    item = VideoItem(
        asset=AssetRef(video_id=video_id),
        source_in=span.start,
        source_out=span.end,
        words=[w for w in words if w.start >= span.start and w.end <= span.end],
    )
    return relayout(Timeline(tracks=[Track(kind="main", items=[item])]))


def edl_to_timeline(edl: Edl, video_id: UUID) -> Timeline:
    """The same edit on a timeline: each kept range becomes a main-track item carrying
    the clip's framing and the caption words inside it; overlays (already output time)
    become text items; music becomes one looping, ducked audio item under the clip."""
    framing = Framing(
        crop=edl.crop,
        split_screen=edl.split_screen,
        tracking=edl.tracking,
        facecam=edl.facecam,
    )
    main: list[VideoItem] = []
    for span in edl.ranges:
        item_framing = framing.model_copy(deep=True)
        # Zooms are source time; each item keeps the ones that touch its footage.
        item_framing.zooms = [z for z in edl.zooms if z.end > span.start and z.start < span.end]
        main.append(
            VideoItem(
                asset=AssetRef(video_id=video_id),
                source_in=span.start,
                source_out=span.end,
                framing=item_framing,
                words=[
                    w for w in edl.captions.words if w.start >= span.start and w.end <= span.end
                ],
            )
        )
    tracks = [Track(kind="main", items=main)]
    if edl.overlays:
        tracks.append(
            Track(
                kind="text",
                items=[
                    TextItem(
                        start=o.start,
                        duration=o.end - o.start,
                        text=o.text,
                        style=o.style,
                        placement=Placement(x=o.x, y=o.y),
                    )
                    for o in edl.overlays
                    if o.end > o.start
                ],
            )
        )
    if edl.music is not None:
        tracks.append(
            Track(
                kind="audio",
                items=[
                    AudioItem(
                        asset=AssetRef(music=edl.music.file),
                        duration=output_duration(edl.ranges),
                        volume=edl.music.volume,
                        loop=True,
                        duck=edl.music.duck,
                    )
                ],
            )
        )
    return relayout(
        Timeline(
            aspect=edl.aspect,
            tracks=tracks,
            captions=CaptionSettings(style=edl.captions.style, y=edl.captions.y),
            character=edl.character,
        )
    )
