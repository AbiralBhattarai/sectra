from pydantic import BaseModel

from sectra.domain.enums.caption_style_enum import CaptionStyle
from sectra.domain.models.character import Mood, MouthCue
from sectra.domain.models.edl import Overlay
from sectra.domain.models.speech import TimeSpan


class TimedText(BaseModel):
    text: str
    start: float
    end: float


class CaptionCue(BaseModel):
    """One page of captions on the output timeline; ``end`` includes the hold."""

    words: list[TimedText]
    start: float
    end: float


class CropBox(BaseModel):
    x: int
    y: int
    width: int
    height: int


class CropMove(BaseModel):
    """From output time ``time`` on, the crop window's top-left is at (x, y)."""

    time: float
    x: int
    y: int


class ZoomCue(BaseModel):
    """A zoom on the output timeline (see ``Edl.zooms``)."""

    start: float
    end: float
    scale: float
    ramp: float


class PipBox(BaseModel):
    """Streamer mode: ``source`` (a source window) drawn at ``x, y`` (output pixels)
    scaled to ``width x height``, over the main picture and under the captions."""

    source: CropBox
    x: int
    y: int
    width: int
    height: int


class CharacterPlan(BaseModel):
    """The narrator to draw: ``name``'s layers in a ``width x height`` box whose top-left
    is ``x, y`` (output pixels). Its state at each output frame comes from
    ``character_timeline.character_state`` over the source-time cues and moods."""

    name: str
    x: int
    y: int
    width: int
    height: int
    cues: list[MouthCue]
    moods: list[Mood]


class RenderPlan(BaseModel):
    """Everything the renderer needs, already resolved to output time and pixels."""

    ranges: list[TimeSpan]  # source time, played back to back
    #: Source windows stacked top to bottom: one, or two for a split screen.
    crops: list[CropBox]
    #: Face tracking: where the (single) crop jumps; empty when it never moves.
    crop_moves: list[CropMove] = []
    #: Zoom-ins over the framed picture, output time; empty for a split screen.
    zooms: list[ZoomCue] = []
    #: Streamer mode's facecam box (then ``crops`` holds just the gameplay window).
    pip: PipBox | None = None
    width: int
    height: int
    duration: float
    caption_style: CaptionStyle
    #: Bottom of the caption block as a fraction of the height; None = the style's spot.
    caption_y: float | None = None
    captions: list[CaptionCue]
    #: Always grouped like the "clean" style, for the downloadable .srt.
    subtitles: list[CaptionCue]
    overlays: list[Overlay]  # output time, clipped to the clip
    music_volume: float | None
    character: CharacterPlan | None = None
    duck_music: bool


# --- timeline render plans ------------------------------------------------------------
# Imported late: timeline imports edl, which this module already depends on.
from sectra.domain.models.timeline import (  # noqa: E402
    Keyframe,
    Look,
    Placement,
    TextItem,
    TransitionKind,
)


class PiecePlan(BaseModel):
    """``source_start``..``source_end`` of the asset, played at ``rate``."""

    source_start: float
    source_end: float
    rate: float
    #: The file holding this stretch when it isn't the asset's own (a downloaded
    #: segment): its key, and the source time at which that file starts.
    file: str | None = None
    offset: float = 0


class LayerTransform(BaseModel):
    """A picture's placement in the frame (fractions), keyframed in item time (seconds
    after the item starts)."""

    placement: Placement
    keyframes: list[Keyframe] = []

    @property
    def is_identity(self) -> bool:
        return not self.keyframes and self.placement == Placement()


class VisualPlan(BaseModel):
    """One video item (or sticker) resolved for rendering. Crop/zoom/move times are
    seconds into the item's own output (its first frame is 0)."""

    item_id: str
    asset: str
    #: Project time the item starts and how long it lasts on the timeline.
    start: float
    duration: float
    #: Video items only; a sticker (still image) has none.
    pieces: list[PiecePlan] = []
    has_audio: bool = True
    #: Size of the pane the framed picture fills (before the transform).
    pane_width: int
    pane_height: int
    #: Source windows stacked top to bottom: one, or two for a split screen.
    crops: list[CropBox] = []
    crop_moves: list[CropMove] = []
    zooms: list[ZoomCue] = []
    pip: PipBox | None = None
    look: Look = Look()
    transform: LayerTransform
    transition: TransitionKind | None = None
    transition_duration: float = 0
    volume: float = 1
    fade_in: float = 0
    fade_out: float = 0


class TextPlan(BaseModel):
    item: TextItem
    #: Absolute project times, clipped to the video.
    start: float
    end: float


class AudioPlan(BaseModel):
    item_id: str
    asset: str
    start: float
    duration: float
    source_in: float
    volume: float
    fade_in: float
    fade_out: float
    loop: bool
    duck: bool


class TimePiece(BaseModel):
    """Project ``out_start``..``out_end`` shows source ``source_start`` onwards at
    ``rate``: maps project time to the narration's source time for the narrator."""

    out_start: float
    out_end: float
    source_start: float
    rate: float


class TimelinePlan(BaseModel):
    """Everything the renderer needs, resolved to project time and output pixels.
    Assets are keys (``video:<id>``, ``asset:<id>``, ``music:<file>``) the renderer
    resolves to files."""

    width: int
    height: int
    fps: int
    duration: float
    #: Main track in order; transitions overlap neighbours.
    main: list[VisualPlan]
    #: Overlay videos and stickers, bottom to top.
    layers: list[VisualPlan] = []
    texts: list[TextPlan] = []
    caption_style: CaptionStyle
    caption_y: float | None = None
    caption_x: float = 0.5
    captions: list[CaptionCue] = []
    subtitles: list[CaptionCue] = []
    audio: list[AudioPlan] = []
    character: CharacterPlan | None = None
    character_map: list[TimePiece] = []
