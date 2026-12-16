from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from sectra.adapters.output.persistence.models import MediaAssetRow
from sectra.domain.models.media_asset import MediaAsset, MediaKind


class SqlMediaAssetRepository:
    def __init__(self, sessionmaker: async_sessionmaker) -> None:
        self._sessionmaker = sessionmaker

    async def add(self, asset: MediaAsset) -> None:
        async with self._sessionmaker.begin() as session:
            session.add(MediaAssetRow(**asset.model_dump()))

    async def get(self, asset_id: UUID) -> MediaAsset | None:
        async with self._sessionmaker() as session:
            row = await session.get(MediaAssetRow, asset_id)
            return _to_domain(row) if row else None

    async def list_for_video(
        self, video_id: UUID, kind: MediaKind | None = None
    ) -> list[MediaAsset]:
        query = select(MediaAssetRow).where(MediaAssetRow.video_id == video_id)
        if kind is not None:
            query = query.where(MediaAssetRow.kind == kind.value)
        query = query.order_by(MediaAssetRow.created_at, MediaAssetRow.source_start)
        async with self._sessionmaker() as session:
            return [_to_domain(row) for row in await session.scalars(query)]

    async def list_library(self) -> list[MediaAsset]:
        query = (
            select(MediaAssetRow)
            .where(MediaAssetRow.video_id.is_(None))
            .order_by(MediaAssetRow.created_at.desc())
        )
        async with self._sessionmaker() as session:
            return [_to_domain(row) for row in await session.scalars(query)]

    async def delete(self, asset_id: UUID) -> None:
        async with self._sessionmaker.begin() as session:
            await session.execute(delete(MediaAssetRow).where(MediaAssetRow.id == asset_id))


def _to_domain(row: MediaAssetRow) -> MediaAsset:
    return MediaAsset(
        id=row.id,
        kind=MediaKind(row.kind),
        video_id=row.video_id,
        file=row.file,
        source_start=row.source_start,
        source_end=row.source_end,
        duration=row.duration,
        width=row.width,
        height=row.height,
        has_audio=row.has_audio,
        name=row.name,
        created_at=row.created_at,
    )
