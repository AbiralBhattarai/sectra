"""projects: clip timeline + version, video footage, media assets

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-15

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("clips", sa.Column("timeline", postgresql.JSONB(), nullable=True))
    op.add_column("clips", sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column(
        "videos", sa.Column("footage", sa.String(16), nullable=False, server_default="full")
    )
    op.create_table(
        "media_assets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column(
            "video_id", sa.Uuid(), sa.ForeignKey("videos.id", ondelete="CASCADE"), nullable=True
        ),
        sa.Column("file", sa.Text(), nullable=False),
        sa.Column("source_start", sa.Float(), nullable=False),
        sa.Column("source_end", sa.Float(), nullable=True),
        sa.Column("duration", sa.Float(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("has_audio", sa.Boolean(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_media_assets_video_id", "media_assets", ["video_id"])


def downgrade() -> None:
    op.drop_index("ix_media_assets_video_id", "media_assets")
    op.drop_table("media_assets")
    op.drop_column("videos", "footage")
    op.drop_column("clips", "version")
    op.drop_column("clips", "timeline")
