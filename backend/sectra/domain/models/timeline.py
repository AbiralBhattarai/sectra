"""The project timeline: everything needed to preview or render one video. It replaces
the per-clip ``Edl``. Every clip is a project with a timeline; autopilot builds them.

Two clocks, each where it belongs:

- **Project time** (seconds from the start of the video being made) places things on the
  timeline: item starts, text, stickers, audio, keyframes, beats.
- **Source time** (seconds into an item's footage) is used for what is tied to the
  footage and must move with it: zooms, tracking shots and caption words live on the
  video item. Trimming or moving the item takes them along.

Mirrored by ``frontend/src/studio/model/types.ts``."""

from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, model_validator

from sectra.domain.enums.aspect_ratio_enum import AspectRatio
from sectra.domain.enums.caption_style_enum import CaptionStyle
from sectra.domain.enums.overlay_style_enum import OverlayStyle
from sectra.domain.models.character import CharacterTrack
from sectra.domain.models.edl import Crop, Facecam, Tracking, Zoom
from sectra.domain.models.transcript import Word

#: Slowest and fastest playback rates (ffmpeg's atempo chains cover this range).
MIN_RATE = 0.25
MAX_RATE = 4.0


def new_id() -> str:
    return uuid4().hex[:12]


class AssetRef(BaseModel):
    """Where an item's media comes from: a source video (source time = seconds into it),
    an uploaded media asset, or a track in the music library. Exactly one is set."""

    video_id: UUID | None = None
    asset_id: UUID | None = None
    music: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

    @model_validator(mode="after")
    def _one(self) -> "AssetRef":
        if sum(v is not None for v in (self.video_id, self.asset_id, self.music)) != 1:
            raise ValueError("An asset reference needs exactly one of video_id, asset_id, music")
        return self


class SpeedStep(BaseModel):
    """From ``at`` seconds into the item's source span, play at ``rate``. A ramp is a list
    of steps; preview and render play the same constant-rate pieces."""

    at: float = Field(ge=0)
    rate: float = Field(default=1.0, ge=MIN_RATE, le=MAX_RATE)


TransitionKind = Literal[
    "fade", "dissolve", "wipeleft", "wiperight", "slideup", "slidedown", "zoomin", "blur"
]


class Transition(BaseModel):
    """Blend from the previous main-track item into this one over ``duration`` seconds
    (the two overlap by that much)."""

    kind: TransitionKind = "dissolve"
    duration: float = Field(default=0.5, gt=0, le=3)


class Framing(BaseModel):
    """How the item's source picture fills its box. Times are source time."""

    crop: Crop = Field(default_factory=Crop)
    split_screen: bool = False
    tracking: Tracking | None = None
    zooms: list[Zoom] = Field(default_factory=list)
    facecam: Facecam | None = None


LookPreset = Literal[
    "none", "warm", "cool", "vivid", "mono", "fade", "noir", "teal-orange", "vintage"
]


class Look(BaseModel):
    """Colour: a preset plus adjustments, each -1..1 (0 = unchanged)."""

    preset: LookPreset = "none"
    exposure: float = Field(default=0, ge=-1, le=1)
    contrast: float = Field(default=0, ge=-1, le=1)
    saturation: float = Field(default=0, ge=-1, le=1)
    temperature: float = Field(default=0, ge=-1, le=1)

    @property
    def is_neutral(self) -> bool:
        return self.preset == "none" and not any(
            (self.exposure, self.contrast, self.saturation, self.temperature)
        )


class Placement(BaseModel):
    """Where a layer sits in the frame: its centre (fractions of the frame), its width as
    a fraction of the frame width, rotation in degrees, opacity 0..1."""

    x: float = Field(default=0.5, ge=-0.5, le=1.5)
    y: float = Field(default=0.5, ge=-0.5, le=1.5)
    scale: float = Field(default=1.0, gt=0, le=4)
    rotation: float = Field(default=0, ge=-360, le=360)
    opacity: float = Field(default=1, ge=0, le=1)


Ease = Literal["linear", "ease-in", "ease-out", "ease-in-out", "hold"]


class Keyframe(BaseModel):
    """The placement at ``at`` seconds into the item (project time, relative to the
    item's start). Between keyframes values are interpolated with the earlier one's
    ``ease``."""

    at: float = Field(ge=0)
    placement: Placement
    ease: Ease = "ease-in-out"


class VideoItem(BaseModel):
    type: Literal["video"] = "video"
    id: str = Field(default_factory=new_id)
    asset: AssetRef
    #: Project time the item starts at (derived on the main track: after the previous
    #: item plus ``gap``).
    start: float = Field(default=0, ge=0)
    #: Main track only: empty time (black, silent) before the item. 0 = right after the
    #: previous item (or at 0 for the first); a transition needs a gap of 0.
    gap: float = Field(default=0, ge=0)
    #: The stretch of the asset it plays, source time.
    source_in: float = Field(ge=0)
    source_out: float
    speed: list[SpeedStep] = Field(default_factory=lambda: [SpeedStep(at=0)])
    #: Main track only (not the first item).
    transition_in: Transition | None = None
    framing: Framing = Field(default_factory=Framing)
    look: Look = Field(default_factory=Look)
    #: Full frame on the main track; a picture-in-picture box on overlay tracks.
    placement: Placement = Field(default_factory=Placement)
    keyframes: list[Keyframe] = Field(default_factory=list)
    volume: float = Field(default=1, ge=0, le=2)
    fade_in: float = Field(default=0, ge=0)
    fade_out: float = Field(default=0, ge=0)
    #: Caption words spoken in this item, source time (kept when trimmed back in).
    words: list[Word] = Field(default_factory=list)

    @model_validator(mode="after")
    def _span(self) -> "VideoItem":
        if self.source_out <= self.source_in:
            raise ValueError("A video item must end after it starts")
        if not self.speed or self.speed[0].at != 0:
            raise ValueError("Speed steps must start at 0")
        if any(b.at <= a.at for a, b in zip(self.speed, self.speed[1:], strict=False)):
            raise ValueError("Speed steps must be in order")
        return self


TextAnimation = Literal["none", "fade", "pop", "slide-up", "typewriter"]


class TextItem(BaseModel):
    type: Literal["text"] = "text"
    id: str = Field(default_factory=new_id)
    start: float = Field(ge=0)
    duration: float = Field(gt=0)
    text: str = Field(min_length=1, max_length=200)
    style: OverlayStyle = OverlayStyle.TITLE
    placement: Placement = Field(default_factory=lambda: Placement(y=0.12))
    animation_in: TextAnimation = "none"
    animation_out: TextAnimation = "none"
    keyframes: list[Keyframe] = Field(default_factory=list)


class StickerItem(BaseModel):
    type: Literal["sticker"] = "sticker"
    id: str = Field(default_factory=new_id)
    asset: AssetRef
    start: float = Field(ge=0)
    duration: float = Field(gt=0)
    placement: Placement = Field(default_factory=lambda: Placement(scale=0.3))
    keyframes: list[Keyframe] = Field(default_factory=list)


class AudioItem(BaseModel):
    type: Literal["audio"] = "audio"
    id: str = Field(default_factory=new_id)
    asset: AssetRef
    start: float = Field(default=0, ge=0)
    #: Seconds of the timeline it covers; a shorter file loops when ``loop`` is set.
    duration: float = Field(gt=0)
    source_in: float = Field(default=0, ge=0)
    volume: float = Field(default=1, ge=0, le=2)
    fade_in: float = Field(default=0, ge=0)
    fade_out: float = Field(default=0, ge=0)
    loop: bool = False
    #: Music: turned down under speech (a sidechain compressor keyed by the voice).
    duck: bool = False


Item = Annotated[VideoItem | TextItem | StickerItem | AudioItem, Field(discriminator="type")]

TrackKind = Literal["main", "overlay", "text", "sticker", "audio"]

#: Which items each track holds.
TRACK_ITEMS: dict[TrackKind, str] = {
    "main": "video",
    "overlay": "video",
    "text": "text",
    "sticker": "sticker",
    "audio": "audio",
}


class Track(BaseModel):
    id: str = Field(default_factory=new_id)
    kind: TrackKind
    items: list[Item] = Field(default_factory=list)
    muted: bool = False
    hidden: bool = False

    @model_validator(mode="after")
    def _items_fit(self) -> "Track":
        wanted = TRACK_ITEMS[self.kind]
        if any(item.type != wanted for item in self.items):
            raise ValueError(f"A {self.kind} track holds only {wanted} items")
        return self


class CaptionSettings(BaseModel):
    style: CaptionStyle = CaptionStyle.BOLD_HIGHLIGHT
    #: Bottom edge of the caption block as a fraction of the frame height; None = the
    #: style's own position.
    y: float | None = Field(default=None, ge=0.1, le=1)
    #: Centre of the caption block as a fraction of the width (used with ``y``: a block
    #: dragged in the Studio is placed by its bottom centre).
    x: float = Field(default=0.5, ge=0, le=1)


class Timeline(BaseModel):
    aspect: AspectRatio = AspectRatio.VERTICAL
    fps: int = Field(default=30, ge=10, le=60)
    #: ``tracks[0]`` is the main video track: items back to back (transitions overlap).
    #: Later tracks draw on top of earlier ones.
    tracks: list[Track] = Field(default_factory=lambda: [Track(kind="main")])
    captions: CaptionSettings = Field(default_factory=CaptionSettings)
    #: Stories: the talking narrator. Its moods are source time of the narration.
    character: CharacterTrack | None = None
    #: Beat markers (project time) that edits snap to.
    beats: list[float] = Field(default_factory=list)

    @model_validator(mode="after")
    def _main_first(self) -> "Timeline":
        if not self.tracks or self.tracks[0].kind != "main":
            raise ValueError("The first track must be the main video track")
        if any(t.kind == "main" for t in self.tracks[1:]):
            raise ValueError("A timeline has one main track")
        return self

    @property
    def main(self) -> Track:
        return self.tracks[0]
