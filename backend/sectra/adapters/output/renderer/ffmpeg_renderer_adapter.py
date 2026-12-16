import asyncio
import functools
from collections.abc import Awaitable, Callable
from concurrent.futures import Executor
from pathlib import Path

from sectra.adapters.output.media.ffmpeg_process import run_ffmpeg
from sectra.adapters.output.renderer.ass_builder import build_ass, build_timeline_ass
from sectra.adapters.output.renderer.character_frames import write_character_video
from sectra.adapters.output.renderer.ffmpeg_command import build_command
from sectra.adapters.output.renderer.srt_builder import build_srt
from sectra.adapters.output.renderer.timeline_command import build_timeline_command
from sectra.domain.models.render import RenderPlan, TimelinePlan
from sectra.domain.services.edl_timing import output_to_source
from sectra.domain.services.timeline_planning import map_to_source
from sectra.utils.concurrency import run_blocking


class FfmpegRendererAdapter:
    """Burns captions/overlays in with libass using the same font files as the preview;
    shares the ffmpeg semaphore with the media adapter. A narrator character is drawn
    into its own transparent video first, then overlaid under the captions."""

    def __init__(
        self,
        semaphore: asyncio.Semaphore,
        executor: Executor,
        fonts_dir: Path,
        characters_dir: Path | None = None,
    ) -> None:
        self._semaphore = semaphore
        self._executor = executor
        self._fonts_dir = fonts_dir
        self._characters_dir = characters_dir or Path("../assets/characters")

    async def render(
        self,
        plan: RenderPlan,
        source: Path,
        music: Path | None,
        video_out: Path,
        subtitles_out: Path,
        on_progress: Callable[[float], Awaitable[None]],
    ) -> None:
        ass = video_out.with_suffix(".ass")
        partial = video_out.with_name(f"{video_out.stem}.partial{video_out.suffix}")
        character = video_out.with_name(f"{video_out.stem}.character.mov")
        await run_blocking(
            self._executor, functools.partial(ass.write_text, build_ass(plan), encoding="utf-8")
        )
        try:
            async with self._semaphore:
                if plan.character is not None:
                    await write_character_video(
                        plan.character,
                        plan.duration,
                        lambda t: output_to_source(t, plan.ranges),
                        self._characters_dir,
                        character,
                        self._executor,
                    )
                await run_ffmpeg(
                    build_command(
                        plan,
                        source,
                        music,
                        ass,
                        self._fonts_dir,
                        partial,
                        character if plan.character is not None else None,
                    ),
                    plan.duration,
                    on_progress,
                )
            partial.replace(video_out)
            await run_blocking(
                self._executor,
                functools.partial(subtitles_out.write_text, build_srt(plan), encoding="utf-8"),
            )
        finally:
            ass.unlink(missing_ok=True)
            character.unlink(missing_ok=True)
            partial.unlink(missing_ok=True)

    async def render_timeline(
        self,
        plan: TimelinePlan,
        paths: dict[str, Path],
        video_out: Path,
        subtitles_out: Path,
        on_progress: Callable[[float], Awaitable[None]],
    ) -> None:
        partial = video_out.with_name(f"{video_out.stem}.partial{video_out.suffix}")
        await self._timeline(plan, paths, video_out, partial, None, on_progress)
        partial.replace(video_out)
        await run_blocking(
            self._executor,
            functools.partial(subtitles_out.write_text, build_srt(plan), encoding="utf-8"),
        )

    async def render_frame(
        self, plan: TimelinePlan, paths: dict[str, Path], at: float, image_out: Path
    ) -> None:
        # Only what reaches ``at`` needs rendering (and a narrator only up to it).
        at = min(max(at, 0.0), max(plan.duration - 1 / plan.fps, 0.0))
        await self._timeline(plan, paths, image_out, image_out, at, None)

    async def _timeline(
        self,
        plan: TimelinePlan,
        paths: dict[str, Path],
        stem: Path,
        output: Path,
        frame_at: float | None,
        on_progress: Callable[[float], Awaitable[None]] | None,
    ) -> None:
        ass = stem.with_suffix(".ass")
        character = stem.with_name(f"{stem.stem}.character.mov")
        narrator = plan.character
        await run_blocking(
            self._executor,
            functools.partial(ass.write_text, build_timeline_ass(plan), encoding="utf-8"),
        )
        try:
            async with self._semaphore:
                if narrator is not None:
                    length = plan.duration if frame_at is None else frame_at + 1 / plan.fps
                    await write_character_video(
                        narrator,
                        length,
                        lambda t: map_to_source(plan.character_map, t),
                        self._characters_dir,
                        character,
                        self._executor,
                    )
                await run_ffmpeg(
                    build_timeline_command(
                        plan,
                        paths,
                        ass,
                        self._fonts_dir,
                        output,
                        character if narrator is not None else None,
                        frame_at,
                    ),
                    plan.duration if frame_at is None else None,
                    on_progress,
                )
        except BaseException:
            if frame_at is None:
                output.unlink(missing_ok=True)
            raise
        finally:
            ass.unlink(missing_ok=True)
            character.unlink(missing_ok=True)
