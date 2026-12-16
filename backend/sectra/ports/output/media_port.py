"""Output port for probing and transcoding media."""

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Protocol

from sectra.domain.models.media import ImportedMedia, MediaInfo, NormalizePlan

OnProgress = Callable[[float], Awaitable[None]]


class MediaPort(Protocol):
    """All methods raise ``MediaProcessingException`` on failure."""

    async def probe(self, path: Path) -> MediaInfo: ...

    async def normalize(
        self, src: Path, dst: Path, plan: NormalizePlan, duration: float, on_progress: OnProgress
    ) -> None:
        """Write ``src`` to ``dst`` as an MP4 following ``plan`` (stream copy where allowed)."""
        ...

    async def extract_audio(self, src: Path, dst: Path) -> None:
        """16 kHz mono 16-bit PCM WAV."""
        ...

    async def make_thumbnail(self, src: Path, dst: Path, at_seconds: float) -> None: ...

    async def compose_story(
        self,
        narration: Path,
        dst: Path,
        duration: float,
        background: Path | None,
        offset: float,
        on_progress: OnProgress,
    ) -> None:
        """A story's ``source.mp4``: ``background`` (looped if shorter, from ``offset``)
        or, when None, a black 1080x1920 frame, with ``narration`` as the audio, cut to
        ``duration`` seconds."""
        ...

    async def make_background(
        self, src: Path, dst: Path, duration: float, on_progress: OnProgress
    ) -> None:
        """A library clip from a download/upload: video only, short side ≤ 1080, H.264."""
        ...

    async def import_media(
        self, src: Path, dst: Path, kind: str, on_progress: OnProgress
    ) -> ImportedMedia:
        """Convert an uploaded file for projects. ``kind`` is "video" (``dst`` .mp4, short
        side ≤ 1080), "image" (.png) or "audio" (.m4a). Images last 0 s."""
        ...

    async def compute_peaks(self, wav: Path, dst: Path, per_second: int) -> None:
        """Write the waveform as JSON ``{"per_second": n, "peaks": [0..1, ...]}``."""
        ...
