import asyncio
import json
import wave
from concurrent.futures import Executor
from pathlib import Path
from typing import Any

import numpy as np

from sectra.adapters.output.media.ffmpeg_process import run_ffmpeg, run_process, stderr_tail
from sectra.domain.exceptions import MediaProcessingException
from sectra.domain.models.media import ImportedMedia, MediaInfo, NormalizePlan
from sectra.domain.services.media_rules import MAX_SOURCE_SHORT_SIDE, fit_short_side
from sectra.ports.output.media_port import OnProgress
from sectra.utils.concurrency import run_blocking


class FfmpegMediaAdapter:
    """Runs ffmpeg/ffprobe as async subprocesses. ``semaphore`` bounds how many ffmpeg
    processes run at once across all jobs; ``executor`` runs the numpy waveform pass."""

    def __init__(self, semaphore: asyncio.Semaphore, executor: Executor) -> None:
        self._semaphore = semaphore
        self._executor = executor

    async def probe(self, path: Path) -> MediaInfo:
        code, stdout, stderr = await run_process(
            "ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
            str(path),
        )  # fmt: skip
        if code != 0:
            raise MediaProcessingException(f"ffprobe failed: {stderr_tail(stderr)}")
        return _media_info(json.loads(stdout))

    async def normalize(
        self, src: Path, dst: Path, plan: NormalizePlan, duration: float, on_progress: OnProgress
    ) -> None:
        args = ["-i", str(src), "-map", "0:v:0", "-map", "0:a:0"]
        if plan.reencode_video:
            args += _H264 + ["-crf", "20"]
            if plan.scale_to:
                args += ["-vf", "scale={}:{}".format(*plan.scale_to)]
        else:
            args += ["-c:v", "copy"]
        args += ["-c:a", "aac", "-b:a", "192k"] if plan.reencode_audio else ["-c:a", "copy"]
        await self._ffmpeg(args + ["-movflags", "+faststart", str(dst)], duration, on_progress)

    async def extract_audio(self, src: Path, dst: Path) -> None:
        await self._ffmpeg(
            ["-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(dst)]
        )

    async def make_thumbnail(self, src: Path, dst: Path, at_seconds: float) -> None:
        await self._ffmpeg(
            ["-ss", f"{at_seconds:.3f}", "-i", str(src), "-frames:v", "1", "-vf", "scale=-2:360",
             "-q:v", "3", str(dst)]
        )  # fmt: skip

    async def compose_story(
        self,
        narration: Path,
        dst: Path,
        duration: float,
        background: Path | None,
        offset: float,
        on_progress: OnProgress,
    ) -> None:
        if background is None:
            # A still black frame: x264 encodes it to almost nothing.
            video = ["-f", "lavfi", "-i", f"color=c=black:s={STORY_SIZE}:r=30"]
            encode = _H264 + ["-tune", "stillimage", "-crf", "28"]
        else:
            video = ["-stream_loop", "-1", "-ss", f"{offset:.3f}", "-i", str(background)]
            encode = _H264 + ["-crf", "21"]
        args = [
            *video, "-i", str(narration),
            "-map", "0:v:0", "-map", "1:a:0", "-t", f"{duration:.3f}",
            *encode, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart", str(dst),
        ]  # fmt: skip
        await self._ffmpeg(args, duration, on_progress)

    async def make_background(
        self, src: Path, dst: Path, duration: float, on_progress: OnProgress
    ) -> None:
        info = await self.probe(src)
        scale = fit_short_side(info.width, info.height, MAX_SOURCE_SHORT_SIDE)
        args = ["-i", str(src), "-map", "0:v:0", "-an", *_H264, "-crf", "23"]
        if scale:
            args += ["-vf", "scale={}:{}".format(*scale)]
        await self._ffmpeg([*args, "-movflags", "+faststart", str(dst)], duration, on_progress)

    async def import_media(
        self, src: Path, dst: Path, kind: str, on_progress: OnProgress
    ) -> ImportedMedia:
        if kind == "audio":
            duration = await self._duration(src)
            await self._ffmpeg(
                ["-i", str(src), "-map", "0:a:0", "-vn", "-c:a", "aac", "-b:a", "192k", str(dst)],
                duration,
                on_progress,
            )
            return ImportedMedia(duration=await self._duration(dst), has_audio=True)
        if kind == "image":
            # One frame, alpha kept; huge images are brought down to 2160 px.
            await self._ffmpeg(
                ["-i", str(src), "-frames:v", "1", "-vf",
                 "scale='min(2160,iw)':-2:force_original_aspect_ratio=decrease", str(dst)]
            )  # fmt: skip
            width, height = await self._dimensions(dst)
            return ImportedMedia(duration=0, width=width, height=height)
        info = await self.probe(src)
        scale = fit_short_side(info.width, info.height, MAX_SOURCE_SHORT_SIDE)
        args = ["-i", str(src), "-map", "0:v:0", "-map", "0:a:0?", *_H264, "-crf", "20"]
        if scale:
            args += ["-vf", "scale={}:{}".format(*scale)]
        args += ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(dst)]
        await self._ffmpeg(args, info.duration, on_progress)
        out = await self.probe(dst)
        return ImportedMedia(
            duration=out.duration,
            width=out.width,
            height=out.height,
            has_audio=out.audio_codec is not None,
        )

    async def _dimensions(self, path: Path) -> tuple[int, int]:
        """Size of a still image (it has no duration, so ``probe`` refuses it)."""
        code, stdout, stderr = await run_process(
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height", "-of", "json", str(path),
        )  # fmt: skip
        try:
            if code != 0:
                raise ValueError(stderr_tail(stderr))
            stream = json.loads(stdout)["streams"][0]
            return int(stream["width"]), int(stream["height"])
        except (ValueError, KeyError, IndexError) as exc:
            raise MediaProcessingException(f"Not an image ffmpeg can read: {exc}") from exc

    async def _duration(self, path: Path) -> float:
        code, stdout, stderr = await run_process(
            "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)
        )
        try:
            if code != 0:
                raise ValueError(stderr_tail(stderr))
            return float(json.loads(stdout)["format"]["duration"])
        except (ValueError, KeyError) as exc:
            raise MediaProcessingException(f"Not a media file ffmpeg can read: {exc}") from exc

    async def compute_peaks(self, wav: Path, dst: Path, per_second: int) -> None:
        await run_blocking(self._executor, _write_peaks, wav, dst, per_second)

    async def _ffmpeg(
        self, args: list[str], duration: float | None = None, on_progress: OnProgress | None = None
    ) -> None:
        async with self._semaphore:
            await run_ffmpeg(args, duration, on_progress)


#: Stories without gameplay are a black 9:16 frame at the render size.
STORY_SIZE = "1080x1920"
_H264 = ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p"]


def _media_info(probe: dict[str, Any]) -> MediaInfo:
    streams = probe.get("streams", [])
    video = next(
        (
            s
            for s in streams
            if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    if video is None:
        raise MediaProcessingException("File has no video stream")
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)

    width, height = int(video["width"]), int(video["height"])
    if abs(_rotation(video)) % 180 == 90:
        width, height = height, width
    duration = probe.get("format", {}).get("duration") or video.get("duration")
    if duration is None:
        raise MediaProcessingException("Could not determine the video's duration")
    return MediaInfo(
        duration=float(duration),
        width=width,
        height=height,
        video_codec=video.get("codec_name", "unknown"),
        pixel_format=video.get("pix_fmt"),
        audio_codec=audio.get("codec_name") if audio else None,
    )


def _rotation(stream: dict[str, Any]) -> int:
    for side_data in stream.get("side_data_list", []):
        if "rotation" in side_data:
            return int(float(side_data["rotation"]))
    return int(stream.get("tags", {}).get("rotate", 0))


def _write_peaks(wav: Path, dst: Path, per_second: int) -> None:
    """Max absolute amplitude per 1/per_second slice, scaled to 0..1. Reads the WAV in
    blocks so a multi-hour file never sits in memory whole."""
    peaks: list[np.ndarray] = []
    with wave.open(str(wav), "rb") as reader:
        if reader.getsampwidth() != 2 or reader.getnchannels() != 1:
            raise MediaProcessingException("Expected 16-bit mono WAV for peaks")
        bucket = max(1, reader.getframerate() // per_second)
        while frames := reader.readframes(bucket * 4096):
            samples = np.abs(np.frombuffer(frames, dtype=np.int16).astype(np.int32))
            padded = np.pad(samples, (0, -len(samples) % bucket))
            peaks.append(padded.reshape(-1, bucket).max(axis=1))
    values = np.concatenate(peaks) / 32768 if peaks else np.array([])
    dst.write_text(json.dumps({"per_second": per_second, "peaks": np.round(values, 3).tolist()}))
