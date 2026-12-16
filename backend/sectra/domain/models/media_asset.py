from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class MediaKind(StrEnum):
    #: A downloaded stretch of a source video (transcript-first ingest).
    SEGMENT = "segment"
    #: Imported media for projects (later: uploads, voice-overs, stickers).
    VIDEO = "video"
    IMAGE = "image"
    AUDIO = "audio"


def _now() -> datetime:
    return datetime.now(UTC)


class MediaAsset(BaseModel):
    """A media file a project can use. A segment covers ``source_start..source_end`` of
    its source video, so footage at source time t plays at ``t - source_start`` in it."""

    id: UUID = Field(default_factory=uuid4)
    kind: MediaKind
    video_id: UUID | None = None
    #: Path relative to the data directory.
    file: str
    source_start: float = 0
    source_end: float | None = None
    duration: float
    width: int | None = None
    height: int | None = None
    has_audio: bool = True
    name: str = ""
    created_at: datetime = Field(default_factory=_now)

    def covers(self, start: float, end: float, slack: float = 0.05) -> bool:
        if self.source_end is None:
            return False
        return self.source_start - slack <= start and end <= self.source_end + slack
