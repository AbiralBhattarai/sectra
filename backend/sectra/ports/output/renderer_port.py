"""Output port for rendering a clip to a video file."""

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Protocol

from sectra.domain.models.render import RenderPlan, TimelinePlan


class RendererPort(Protocol):
    async def render(
        self,
        plan: RenderPlan,
        source: Path,
        music: Path | None,
        video_out: Path,
        subtitles_out: Path,
        on_progress: Callable[[float], Awaitable[None]],
    ) -> None:
        """Write the MP4 (captions and overlays burned in, music mixed) and an .srt.
        Raises ``MediaProcessingException`` on failure."""
        ...

    async def render_timeline(
        self,
        plan: TimelinePlan,
        paths: dict[str, Path],
        video_out: Path,
        subtitles_out: Path,
        on_progress: Callable[[float], Awaitable[None]],
    ) -> None:
        """Render a timeline; ``paths`` maps each asset key in the plan to its file."""
        ...

    async def render_frame(
        self, plan: TimelinePlan, paths: dict[str, Path], at: float, image_out: Path
    ) -> None:
        """One PNG of the timeline at project time ``at``: the same graph as the render,
        so what an agent sees is what it will export."""
        ...
