from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from sectra.adapters.input.rest.dependencies import get_clip_editing
from sectra.application.dto.clip import (
    AutoZoomRequest,
    ClipDetailDTO,
    ClipDetailsRequest,
    ClipDTO,
    UpdateClipRequest,
)
from sectra.domain.models.edl import Zoom
from sectra.ports.input.clip_editing_port import ClipEditingPort

router = APIRouter(prefix="/api", tags=["clips"])

Clips = Annotated[ClipEditingPort, Depends(get_clip_editing)]


@router.get("/videos/{video_id}/clips")
async def list_clips(video_id: UUID, clips: Clips) -> list[ClipDTO]:
    return [ClipDTO.from_domain(clip) for clip in await clips.list_for_video(video_id)]


class CreateClipRequest(BaseModel):
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    title: str = Field(default="", max_length=200)


@router.post("/videos/{video_id}/clips", status_code=status.HTTP_201_CREATED)
async def create_clip(video_id: UUID, body: CreateClipRequest, clips: Clips) -> ClipDetailDTO:
    """A new clip of a stretch of the source, made by hand."""
    return ClipDetailDTO.from_domain(await clips.create(video_id, body.start, body.end, body.title))


@router.get("/clips/{clip_id}")
async def get_clip(clip_id: UUID, clips: Clips) -> ClipDetailDTO:
    return ClipDetailDTO.from_domain(await clips.get(clip_id))


@router.put("/clips/{clip_id}")
async def update_clip(clip_id: UUID, body: UpdateClipRequest, clips: Clips) -> ClipDetailDTO:
    return ClipDetailDTO.from_domain(await clips.update_edl(clip_id, body.edl, body.caption))


@router.patch("/clips/{clip_id}")
async def update_clip_details(clip_id: UUID, body: ClipDetailsRequest, clips: Clips) -> ClipDTO:
    clip = await clips.update_details(clip_id, body.title, body.caption, body.post_caption)
    return ClipDTO.from_domain(clip)


@router.post("/clips/{clip_id}/auto-zoom")
async def auto_zoom(clip_id: UUID, body: AutoZoomRequest, clips: Clips) -> list[Zoom]:
    """Generated zoom-ins for the given cut; the editor applies them (not saved here)."""
    return await clips.auto_zoom(clip_id, body.ranges)
