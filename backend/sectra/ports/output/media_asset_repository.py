"""Output port for media assets (downloaded segments, imported media)."""

from typing import Protocol
from uuid import UUID

from sectra.domain.models.media_asset import MediaAsset, MediaKind


class MediaAssetRepository(Protocol):
    async def add(self, asset: MediaAsset) -> None: ...

    async def get(self, asset_id: UUID) -> MediaAsset | None: ...

    async def list_for_video(
        self, video_id: UUID, kind: MediaKind | None = None
    ) -> list[MediaAsset]:
        """Oldest first."""
        ...

    async def list_library(self) -> list[MediaAsset]:
        """Imported media (no source video), newest first."""
        ...

    async def delete(self, asset_id: UUID) -> None: ...
