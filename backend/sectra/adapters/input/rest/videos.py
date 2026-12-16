from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import FileResponse

from sectra.adapters.input.rest.dependencies import get_video_library
from sectra.application.dto.job import JobDTO
from sectra.application.dto.video import (
    CLIP_PROMPT_MAX,
    AddVideoRequest,
    FetchFootageRequest,
    FindClipsRequest,
    FootageDTO,
    SegmentDTO,
    VideoDTO,
)
from sectra.domain.enums.video_file_enum import VideoFile
from sectra.domain.enums.video_kind_enum import VideoKind
from sectra.ports.input.video_library_port import VideoLibraryPort

router = APIRouter(prefix="/api/videos", tags=["videos"])

Library = Annotated[VideoLibraryPort, Depends(get_video_library)]


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def add_from_url(body: AddVideoRequest, library: Library) -> VideoDTO:
    return VideoDTO.from_domain(
        await library.add_from_url(body.url, body.clip_prompt, body.kind), None
    )


@router.post("/upload", status_code=status.HTTP_202_ACCEPTED)
async def upload(
    request: Request,
    library: Library,
    filename: Annotated[str, Query(min_length=1)],
    clip_prompt: Annotated[str, Query(max_length=CLIP_PROMPT_MAX)] = "",
    kind: Annotated[VideoKind, Query()] = VideoKind.SOURCE,
) -> VideoDTO:
    """The request body is the raw file, streamed straight to disk (no multipart).
    ``kind=edit``: a standalone Editor project (no clip finding)."""
    video = await library.add_upload(filename, request.stream(), clip_prompt, kind)
    return VideoDTO.from_domain(video, None)


@router.get("")
async def list_videos(library: Library) -> list[VideoDTO]:
    return [VideoDTO.from_domain(video, job) for video, job in await library.list()]


@router.get("/{video_id}")
async def get_video(video_id: UUID, library: Library) -> VideoDTO:
    return VideoDTO.from_domain(*await library.get(video_id))


@router.delete("/{video_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_video(video_id: UUID, library: Library) -> None:
    await library.delete(video_id)


@router.post("/{video_id}/analyze", status_code=status.HTTP_202_ACCEPTED)
async def find_clips_again(
    video_id: UUID, library: Library, body: FindClipsRequest | None = None
) -> JobDTO:
    """Re-run clip finding; replaces the video's clips. ``clip_prompt`` (optional)
    replaces the stored one; empty means the default clip finder."""
    prompt = body.clip_prompt if body else None
    return JobDTO.from_domain(await library.find_clips_again(video_id, prompt))


@router.get("/{video_id}/footage")
async def footage(
    video_id: UUID,
    library: Library,
    start: Annotated[float, Query(ge=0)],
    end: Annotated[float, Query(gt=0)],
) -> FootageDTO:
    """Which file to play for source time ``start..end`` (422 if not downloaded)."""
    found = await library.footage(video_id, start, end)
    segment = found.segment
    return FootageDTO(
        segment=segment.id if segment else None,
        offset=found.offset,
        start=segment.source_start if segment else 0,
        end=segment.source_end if segment else None,
    )


@router.get("/{video_id}/segments")
async def segments(video_id: UUID, library: Library) -> list[SegmentDTO]:
    return [
        SegmentDTO(id=s.id, start=s.source_start, end=s.source_end, duration=s.duration)
        for s in await library.segments(video_id)
    ]


@router.post("/{video_id}/segments", status_code=status.HTTP_202_ACCEPTED)
async def fetch_footage(video_id: UUID, body: FetchFootageRequest, library: Library) -> JobDTO:
    """Download another stretch of a transcript-first video."""
    return JobDTO.from_domain(await library.fetch_footage(video_id, body.start, body.end))


@router.get("/{video_id}/segments/{segment_id}")
async def segment_file(video_id: UUID, segment_id: UUID, library: Library) -> FileResponse:
    return FileResponse(await library.segment_path(video_id, segment_id), media_type="video/mp4")


@router.get("/{video_id}/media/{file}")
async def media(video_id: UUID, file: VideoFile, library: Library) -> FileResponse:
    """Serves Range requests, so the browser can seek in videos."""
    return FileResponse(await library.media_path(video_id, file))
