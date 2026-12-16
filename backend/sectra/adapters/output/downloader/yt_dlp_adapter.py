import asyncio
import re
from collections.abc import Awaitable, Callable
from concurrent.futures import Executor
from pathlib import Path
from typing import Any

from yt_dlp import YoutubeDL
from yt_dlp.utils import YoutubeDLError, download_range_func

from sectra.domain.exceptions import DownloadException
from sectra.ports.output.downloader_port import CaptionTrack, DownloadResult, ProbeResult
from sectra.utils.concurrency import run_blocking, threadsafe_progress

#: Caption formats we can parse, best first.
_CAPTION_FORMATS = ("json3", "vtt")


class YtDlpAdapter:
    """yt-dlp is blocking, so each call runs on ``executor``; ``semaphore`` bounds how
    many run at once."""

    def __init__(
        self, semaphore: asyncio.Semaphore, executor: Executor, cookies_file: Path | None
    ) -> None:
        self._semaphore = semaphore
        self._executor = executor
        self._cookies_file = cookies_file

    # --- whole video ------------------------------------------------------------------

    async def download(
        self, url: str, dest_dir: Path, on_progress: Callable[[float], Awaitable[None]]
    ) -> DownloadResult:
        info = await self._run(url, self._video_options(dest_dir / "raw.%(ext)s"), on_progress)
        return _result(info)

    # --- transcript-first ---------------------------------------------------------------

    async def probe(self, url: str, dest_dir: Path, language: str | None) -> ProbeResult:
        async with self._semaphore:
            return await run_blocking(self._executor, self._probe, url, dest_dir, language)

    async def download_audio(
        self, url: str, dest_dir: Path, on_progress: Callable[[float], Awaitable[None]]
    ) -> DownloadResult:
        options = self._base_options(dest_dir / "raw_audio.%(ext)s")
        # Speech only: the smallest decent audio stream is plenty for Whisper.
        options |= {"format": "ba/b", "format_sort": ["abr~128", "acodec:aac"]}
        return _result(await self._run(url, options, on_progress))

    async def download_section(
        self,
        url: str,
        start: float,
        end: float,
        dest: Path,
        on_progress: Callable[[float], Awaitable[None]],
    ) -> Path:
        options = self._video_options(dest.with_suffix(".%(ext)s"))
        options |= {
            "download_ranges": download_range_func(None, [(start, end)]),
            # Exact cuts: the segment starts at ``start``, so source time maps to it by
            # a plain offset.
            "force_keyframes_at_cuts": True,
        }
        info = await self._run(url, options, on_progress)
        return Path(info["requested_downloads"][0]["filepath"])

    # --- internals ----------------------------------------------------------------------

    async def _run(
        self, url: str, options: dict[str, Any], on_progress: Callable[[float], Awaitable[None]]
    ) -> dict[str, Any]:
        report = threadsafe_progress(on_progress, asyncio.get_running_loop())
        async with self._semaphore:
            return await run_blocking(self._executor, self._download, url, options, report)

    def _base_options(self, outtmpl: Path) -> dict[str, Any]:
        options: dict[str, Any] = {
            # YouTube throttles each connection; parallel fragments cut a 27-minute
            # download of a 5.5 h video to a few minutes.
            "concurrent_fragment_downloads": 8,
            "outtmpl": str(outtmpl),
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
        }
        if self._cookies_file:
            options["cookiefile"] = str(self._cookies_file)
        return options

    def _video_options(self, outtmpl: Path) -> dict[str, Any]:
        return self._base_options(outtmpl) | {
            "format": "bv*+ba/b",
            # "res" is the shorter side, so this caps vertical videos at 1080 wide too.
            # Preferring H.264/AAC usually lets normalization stream-copy.
            "format_sort": ["res:1080", "vcodec:h264", "acodec:aac"],
            "merge_output_format": "mp4",
        }

    def _download(
        self, url: str, options: dict[str, Any], report: Callable[[float], None]
    ) -> dict[str, Any]:
        def hook(status: dict[str, Any]) -> None:
            total = status.get("total_bytes") or status.get("total_bytes_estimate")
            if status["status"] == "downloading" and total:
                # Video and audio download one after the other; the reporter only
                # passes increases, so the bar tracks the (much larger) video part.
                report(status["downloaded_bytes"] / total)

        try:
            with YoutubeDL(options | {"progress_hooks": [hook]}) as ydl:
                return ydl.sanitize_info(ydl.extract_info(url, download=True))
        except YoutubeDLError as exc:
            raise DownloadException(str(exc).removeprefix("ERROR: ")) from exc

    def _probe(self, url: str, dest_dir: Path, language: str | None) -> ProbeResult:
        options = self._video_options(dest_dir / "unused.%(ext)s")
        try:
            with YoutubeDL(options) as ydl:
                info = ydl.sanitize_info(ydl.extract_info(url, download=False))
                choice = choose_captions(
                    info.get("subtitles") or {},
                    info.get("automatic_captions") or {},
                    info.get("language"),
                    language,
                )
                captions = None
                if choice is not None:
                    lang, automatic, track = choice
                    text = ydl.urlopen(track["url"]).read().decode("utf-8", "replace")
                    captions = CaptionTrack(
                        text=text,
                        ext=track["ext"],
                        language=_language(lang),
                        automatic=automatic,
                    )
                thumbnail = None
                if info.get("thumbnail"):
                    try:
                        data = ydl.urlopen(info["thumbnail"]).read()
                        thumbnail = dest_dir / "thumbnail.src"
                        thumbnail.write_bytes(data)
                    except (YoutubeDLError, OSError):
                        thumbnail = None  # a missing thumbnail is not worth failing over
        except YoutubeDLError as exc:
            raise DownloadException(str(exc).removeprefix("ERROR: ")) from exc
        return ProbeResult(
            title=info.get("title"),
            duration=info.get("duration"),
            width=info.get("width"),
            height=info.get("height"),
            thumbnail=thumbnail,
            captions=captions,
        )


def choose_captions(
    subtitles: dict[str, list[dict]],
    automatic: dict[str, list[dict]],
    spoken: str | None,
    preferred: str | None,
) -> tuple[str, bool, dict] | None:
    """(language key, automatic?, format) of the captions to use, or None.

    Captions the uploader wrote win, but only in the spoken language (a translation
    would put the wrong words on the clips). Otherwise the platform's speech
    recognition of the original audio: YouTube marks it ``<lang>-orig``; every other
    automatic language is a machine translation of it."""
    target = (spoken or preferred or "en").lower()

    def same_language(key: str) -> bool:
        base = key.lower().removesuffix("-orig")
        return base == target or base.split("-")[0] == target.split("-")[0]

    def usable(tracks: list[dict]) -> dict | None:
        for ext in _CAPTION_FORMATS:
            for track in tracks:
                if track.get("ext") == ext and track.get("url"):
                    return track
        return None

    for key, tracks in subtitles.items():
        if key != "live_chat" and same_language(key) and (track := usable(tracks)):
            return key, False, track
    originals = [k for k in automatic if k.endswith("-orig")]
    keys = originals or ([k for k in automatic if same_language(k)] if spoken else [])
    for key in keys:
        if track := usable(automatic[key]):
            return key, True, track
    return None


def _language(key: str) -> str | None:
    """A caption track's key as a language tag: "en-orig" and YouTube's named tracks
    ("en-eEY6OEpapPo") → "en"; regional tags ("pt-BR") are kept."""
    match = re.match(r"[A-Za-z]{2,3}(?:-[A-Z]{2}\b)?", key)
    return match.group(0) if match else None


def _result(info: dict[str, Any]) -> DownloadResult:
    return DownloadResult(
        path=Path(info["requested_downloads"][0]["filepath"]),
        title=info.get("title"),
        duration=info.get("duration"),
    )
