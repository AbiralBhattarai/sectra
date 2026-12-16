"""Output port for persisting clips."""

from typing import Protocol
from uuid import UUID

from sectra.domain.models.clip import Clip
from sectra.domain.models.timeline import Timeline


class ClipRepository(Protocol):
    async def replace_for_video(self, video_id: UUID, clips: list[Clip]) -> None:
        """Atomically swap the video's clips for ``clips`` (re-analysis starts over)."""
        ...

    async def list_for_video(self, video_id: UUID) -> list[Clip]:
        """The video's clips, best score first."""
        ...

    async def get(self, clip_id: UUID) -> Clip | None: ...

    async def add(self, clip: Clip) -> None:
        """Store one more clip of a video (made by hand)."""
        ...

    async def save(self, clip: Clip) -> None:
        """Persist every mutable field of an existing clip except its timeline and
        version (``save_timeline`` owns those)."""
        ...

    async def save_timeline(
        self, clip_id: UUID, timeline: Timeline, expected_version: int
    ) -> int | None:
        """Store the clip's timeline if its version is still ``expected_version``;
        returns the new version, or None when someone saved first (or no such clip)."""
        ...
