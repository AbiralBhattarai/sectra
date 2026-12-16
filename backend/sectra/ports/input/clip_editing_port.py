"""Input port: browse and edit clips."""

from typing import Protocol
from uuid import UUID

from sectra.domain.models.clip import Clip
from sectra.domain.models.edl import Edl, Zoom
from sectra.domain.models.speech import TimeSpan


class ClipEditingPort(Protocol):
    async def list_for_video(self, video_id: UUID) -> list[Clip]:
        """Raises ``NotFoundException`` when the video doesn't exist."""
        ...

    async def get(self, clip_id: UUID) -> Clip: ...

    async def create(self, video_id: UUID, start: float, end: float, title: str = "") -> Clip:
        """A new clip of ``start..end`` of a processed source, made by hand (captioned
        from the transcript). Raises ``AppValidationException`` for a bad span."""
        ...

    async def update_details(
        self,
        clip_id: UUID,
        title: str | None = None,
        caption: str | None = None,
        post_caption: str | None = None,
    ) -> Clip:
        """Title, social caption and/or Post caption; ``None`` leaves one unchanged."""
        ...

    async def update_edl(self, clip_id: UUID, edl: Edl, caption: str | None = None) -> Clip:
        """Replace the clip's edit (and its social caption, unless None). Raises
        ``AppValidationException`` for edits that can't be rendered (empty, overlapping
        or out-of-bounds ranges or zooms)."""
        ...

    async def auto_zoom(self, clip_id: UUID, ranges: list[TimeSpan]) -> list[Zoom]:
        """Automatic zoom-ins for the clip cut to ``ranges`` (not saved)."""
        ...
