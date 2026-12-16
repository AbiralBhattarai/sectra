"""Media imported for projects, and beat grids of music."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel

from sectra.adapters.input.rest.dependencies import get_media_library
from sectra.application.dto.job import JobDTO
from sectra.domain.exceptions import NotFoundException
from sectra.domain.models.media_asset import MediaAsset
from sectra.domain.models.transcript import Transcript
from sectra.ports.input.media_library_port import MediaLibraryPort

router = APIRouter(prefix="/api", tags=["media"])

Library = Annotated[MediaLibraryPort, Depends(get_media_library)]


class MediaList(BaseModel):
    items: list[MediaAsset]
    #: Imports still converting (or failed).
    pending: list[JobDTO]


class Beats(BaseModel):
    source: str
    #: None until detected (POST /api/beats).
    beats: list[float] | None


class BeatsRequest(BaseModel):
    #: "music:<file>" or an imported media id.
    source: str


@router.post("/media/upload", status_code=status.HTTP_202_ACCEPTED)
async def upload(
    request: Request, library: Library, filename: Annotated[str, Query(min_length=1)]
) -> JobDTO:
    """The request body is the raw file (video, image or audio)."""
    return JobDTO.from_domain(await library.add_upload(filename, request.stream()))


@router.get("/media")
async def list_media(library: Library) -> MediaList:
    items, pending = await library.list()
    return MediaList(items=items, pending=[JobDTO.from_domain(j) for j in pending])


@router.get("/media/{asset_id}/file")
async def media_file(asset_id: UUID, library: Library) -> FileResponse:
    return FileResponse(await library.file(asset_id))


@router.get("/media/{asset_id}/thumbnail")
async def thumbnail(asset_id: UUID, library: Library) -> FileResponse:
    return FileResponse(await library.thumbnail(asset_id), media_type="image/jpeg")


@router.delete("/media/{asset_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_media(asset_id: UUID, library: Library) -> None:
    await library.delete(asset_id)


@router.post("/media/{asset_id}/transcribe", status_code=status.HTTP_202_ACCEPTED)
async def transcribe(asset_id: UUID, library: Library) -> JobDTO:
    """Captions for an imported video or audio file (TRANSCRIBE_MEDIA)."""
    return JobDTO.from_domain(await library.request_transcript(asset_id))


@router.get("/media/{asset_id}/transcript")
async def transcript(asset_id: UUID, library: Library) -> Transcript:
    """404 until the file was transcribed."""
    found = await library.transcript(asset_id)
    if found is None:
        raise NotFoundException("Not transcribed yet")
    return found


@router.get("/beats")
async def beats(library: Library, source: Annotated[str, Query(min_length=1)]) -> Beats:
    return Beats(source=source, beats=await library.beats(source))


@router.post("/beats", status_code=status.HTTP_202_ACCEPTED)
async def detect_beats(body: BeatsRequest, library: Library) -> JobDTO:
    return JobDTO.from_domain(await library.request_beats(body.source))
