from pydantic import BaseModel


class MediaInfo(BaseModel):
    """What ffprobe reports about a media file. ``width``/``height`` are display
    dimensions, i.e. after applying rotation metadata."""

    duration: float
    width: int
    height: int
    video_codec: str
    pixel_format: str | None
    audio_codec: str | None  # None when the file has no audio stream


class ImportedMedia(BaseModel):
    """A file converted for projects: H.264 mp4 (video), PNG (image, alpha kept) or
    AAC m4a (audio)."""

    duration: float
    width: int | None = None
    height: int | None = None
    has_audio: bool = False


class NormalizePlan(BaseModel):
    """How to turn a downloaded/uploaded file into the stored source video."""

    #: Output size when the video must be scaled down, otherwise None.
    scale_to: tuple[int, int] | None
    reencode_video: bool
    reencode_audio: bool
