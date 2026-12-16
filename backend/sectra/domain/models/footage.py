from dataclasses import dataclass
from pathlib import Path

from sectra.domain.models.media_asset import MediaAsset


@dataclass(frozen=True)
class Footage:
    """Source time t of a video is at ``t - offset`` in ``video`` and ``audio`` (a
    16 kHz mono wav)."""

    video: Path
    audio: Path
    offset: float
    #: The segment, when the video is kept in segments.
    segment: MediaAsset | None = None
