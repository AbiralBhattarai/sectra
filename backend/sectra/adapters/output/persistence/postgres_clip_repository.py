from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from sectra.adapters.output.persistence.models import ClipRow
from sectra.domain.models.clip import Clip
from sectra.domain.models.edl import Edl
from sectra.domain.models.timeline import Timeline


class PostgresClipRepository:
    def __init__(self, sessionmaker: async_sessionmaker) -> None:
        self._sessionmaker = sessionmaker

    async def replace_for_video(self, video_id: UUID, clips: list[Clip]) -> None:
        async with self._sessionmaker.begin() as session:
            await session.execute(delete(ClipRow).where(ClipRow.video_id == video_id))
            session.add_all(_to_row(clip) for clip in clips)

    async def list_for_video(self, video_id: UUID) -> list[Clip]:
        query = (
            select(ClipRow)
            .where(ClipRow.video_id == video_id)
            .order_by(ClipRow.score.desc(), ClipRow.start)
        )
        async with self._sessionmaker() as session:
            return [_to_domain(row) for row in await session.scalars(query)]

    async def get(self, clip_id: UUID) -> Clip | None:
        async with self._sessionmaker() as session:
            row = await session.get(ClipRow, clip_id)
            return _to_domain(row) if row else None

    async def add(self, clip: Clip) -> None:
        async with self._sessionmaker.begin() as session:
            session.add(_to_row(clip))

    async def save(self, clip: Clip) -> None:
        async with self._sessionmaker.begin() as session:
            await session.execute(
                update(ClipRow)
                .where(ClipRow.id == clip.id)
                .values(
                    **clip.model_dump(
                        exclude={"id", "video_id", "created_at", "edl", "timeline", "version"}
                    ),
                    edl=clip.edl.model_dump(mode="json"),
                )
            )

    async def save_timeline(
        self, clip_id: UUID, timeline: Timeline, expected_version: int
    ) -> int | None:
        async with self._sessionmaker.begin() as session:
            result = await session.execute(
                update(ClipRow)
                .where(ClipRow.id == clip_id, ClipRow.version == expected_version)
                .values(
                    timeline=timeline.model_dump(mode="json"),
                    version=ClipRow.version + 1,
                    updated_at=datetime.now(UTC),
                )
            )
            return expected_version + 1 if result.rowcount == 1 else None


def _to_row(clip: Clip) -> ClipRow:
    return ClipRow(
        **clip.model_dump(exclude={"edl", "timeline"}),
        edl=clip.edl.model_dump(mode="json"),
        timeline=clip.timeline.model_dump(mode="json") if clip.timeline else None,
    )


def _to_domain(row: ClipRow) -> Clip:
    return Clip(
        id=row.id,
        video_id=row.video_id,
        title=row.title,
        hook=row.hook,
        score=row.score,
        reason=row.reason,
        caption=row.caption,
        post_caption=row.post_caption,
        start=row.start,
        end=row.end,
        edl=Edl.model_validate(row.edl),
        timeline=Timeline.model_validate(row.timeline) if row.timeline else None,
        version=row.version,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
