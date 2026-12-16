"""Input port: media imported for projects (videos, photos/stickers, audio) and the
beat grids of music."""

import builtins
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Protocol
from uuid import UUID

from sectra.domain.models.job import Job
from sectra.domain.models.media_asset import MediaAsset
from sectra.domain.models.transcript import Transcript


class MediaLibraryPort(Protocol):
    async def add_upload(self, filename: str, chunks: AsyncIterator[bytes]) -> Job:
        """Store the file and queue its conversion (IMPORT_MEDIA). Raises
        ``AppValidationException`` for file types that aren't video, image or audio."""
        ...

    async def list(self) -> tuple[builtins.list[MediaAsset], builtins.list[Job]]:
        """Imported media newest first, and imports not finished yet."""
        ...

    async def get(self, asset_id: UUID) -> MediaAsset: ...

    async def file(self, asset_id: UUID) -> Path: ...

    async def thumbnail(self, asset_id: UUID) -> Path:
        """A JPEG still of a video or photo; ``NotFoundException`` for audio."""
        ...

    async def delete(self, asset_id: UUID) -> None: ...

    async def request_transcript(self, asset_id: UUID) -> Job:
        """Queue TRANSCRIBE_MEDIA for an imported video or audio file (reuses one that
        is still queued or running)."""
        ...

    async def transcript(self, asset_id: UUID) -> Transcript | None:
        """Words spoken in the file (asset time); None until it was transcribed."""
        ...

    async def beats(self, source: str) -> builtins.list[float] | None:
        """The beat grid of ``source`` ("music:<file>" or an asset id) if it was
        detected already, else None (``request_beats`` detects it)."""
        ...

    async def request_beats(self, source: str) -> Job: ...
