"""Output port for fetching a video, or parts of it, from a URL."""

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel

OnProgress = Callable[[float], Awaitable[None]]


class DownloadResult(BaseModel):
    path: Path
    title: str | None
    duration: float | None


class CaptionTrack(BaseModel):
    """A platform's captions for the spoken language, as published."""

    text: str
    #: "json3" or "vtt".
    ext: str
    language: str | None
    #: The platform's speech recognition rather than captions the uploader wrote.
    automatic: bool


class ProbeResult(BaseModel):
    title: str | None
    duration: float | None
    #: Of the format a download would pick (short side ≤ 1080).
    width: int | None
    height: int | None
    #: The platform's thumbnail as downloaded (any image format), if there is one.
    thumbnail: Path | None
    captions: CaptionTrack | None


class DownloaderPort(Protocol):
    async def download(self, url: str, dest_dir: Path, on_progress: OnProgress) -> DownloadResult:
        """Download ``url`` into ``dest_dir`` as ``raw.<ext>``, preferring formats whose
        short side is ≤ 1080. Raises ``DownloadException`` on failure."""
        ...

    async def probe(self, url: str, dest_dir: Path, language: str | None) -> ProbeResult:
        """Read the video's details and captions without downloading it; the thumbnail
        goes to ``dest_dir``. ``language`` is the preferred caption language when the
        platform doesn't say which language is spoken."""
        ...

    async def download_audio(
        self, url: str, dest_dir: Path, on_progress: OnProgress
    ) -> DownloadResult:
        """Only the audio, into ``dest_dir`` as ``raw_audio.<ext>``."""
        ...

    async def download_section(
        self, url: str, start: float, end: float, dest: Path, on_progress: OnProgress
    ) -> Path:
        """``start..end`` seconds of the video (same format choice as ``download``),
        cut on keyframes forced at those times, written next to ``dest`` (the
        extension is the format's). Returns the file."""
        ...
