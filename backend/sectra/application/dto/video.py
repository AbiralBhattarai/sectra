from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from sectra.application.dto.job import JobDTO
from sectra.domain.enums.video_footage_enum import VideoFootage
from sectra.domain.enums.video_kind_enum import VideoKind
from sectra.domain.enums.video_status_enum import VideoStatus
from sectra.domain.models.job import Job
from sectra.domain.models.story import StorySpec
from sectra.domain.models.video import Video

#: Longest "what kind of clips" prompt accepted.
CLIP_PROMPT_MAX = 1000


class AddVideoRequest(BaseModel):
    url: str = Field(min_length=1, pattern=r"^https?://")
    clip_prompt: str = Field(default="", max_length=CLIP_PROMPT_MAX)
    #: "edit": a standalone Editor project instead of a source to clip.
    kind: VideoKind = VideoKind.SOURCE


class FindClipsRequest(BaseModel):
    #: Replaces the video's stored prompt; omitted = keep it.
    clip_prompt: str | None = Field(default=None, max_length=CLIP_PROMPT_MAX)


class VideoDTO(BaseModel):
    id: UUID
    title: str
    source_url: str | None
    status: VideoStatus
    duration: float | None
    width: int | None
    height: int | None
    clip_prompt: str
    kind: VideoKind
    #: "segments": only the stretches around clips are downloaded (see /footage).
    footage: VideoFootage
    story: StorySpec | None
    created_at: datetime
    #: Most recent pipeline job, i.e. the stage the video is in (or last finished).
    current_job: JobDTO | None

    @classmethod
    def from_domain(cls, video: Video, job: Job | None) -> "VideoDTO":
        return cls(
            **video.model_dump(exclude={"updated_at"}),
            current_job=JobDTO.from_domain(job) if job else None,
        )


class FootageDTO(BaseModel):
    """Where to play source time ``start`` onwards: ``segment`` (served at
    ``/api/videos/{id}/segments/{segment}``) or, when None, the full ``source.mp4``.
    Source time t is at ``t - offset`` in that file, which covers ``start..end``."""

    segment: UUID | None
    offset: float
    start: float
    end: float | None


class SegmentDTO(BaseModel):
    id: UUID
    start: float
    end: float | None
    duration: float


class FetchFootageRequest(BaseModel):
    start: float = Field(ge=0)
    end: float = Field(gt=0)
