"""A clip's project (timeline): read, save with a version, server-side undo/redo, and
single rendered frames."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import FileResponse
from pydantic import BaseModel

from sectra.adapters.input.rest.dependencies import get_clip_export, get_projects
from sectra.application.dto.job import JobDTO
from sectra.domain.models.project import Project
from sectra.domain.models.timeline import Timeline
from sectra.ports.input.clip_export_port import ClipExportPort
from sectra.ports.input.project_port import ProjectPort

router = APIRouter(prefix="/api", tags=["projects"])

Projects = Annotated[ProjectPort, Depends(get_projects)]
Exports = Annotated[ClipExportPort, Depends(get_clip_export)]


class SaveProjectRequest(BaseModel):
    timeline: Timeline
    #: The version the edit was made on; 409 if the project has moved on since.
    version: int


@router.get("/clips/{clip_id}/project")
async def get_project(clip_id: UUID, projects: Projects) -> Project:
    return await projects.get(clip_id)


@router.put("/clips/{clip_id}/project")
async def save_project(clip_id: UUID, body: SaveProjectRequest, projects: Projects) -> Project:
    return await projects.save(clip_id, body.timeline, body.version)


@router.post("/clips/{clip_id}/project/undo")
async def undo(clip_id: UUID, projects: Projects) -> Project:
    return await projects.undo(clip_id)


@router.post("/clips/{clip_id}/project/redo")
async def redo(clip_id: UUID, projects: Projects) -> Project:
    return await projects.redo(clip_id)


class TemplateRequest(BaseModel):
    name: str


class SaveTemplateRequest(TemplateRequest):
    clip_id: UUID


@router.get("/templates")
async def list_templates(projects: Projects) -> list[str]:
    return await projects.list_templates()


@router.post("/templates", status_code=status.HTTP_201_CREATED)
async def save_template(body: SaveTemplateRequest, projects: Projects) -> TemplateRequest:
    return TemplateRequest(name=await projects.save_template(body.clip_id, body.name))


@router.delete("/templates/{name}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_template(name: str, projects: Projects) -> None:
    await projects.delete_template(name)


@router.post("/clips/{clip_id}/project/template")
async def apply_template(clip_id: UUID, body: TemplateRequest, projects: Projects) -> Project:
    return await projects.apply_template(clip_id, body.name)


@router.post("/clips/{clip_id}/frames", status_code=status.HTTP_202_ACCEPTED)
async def request_frame(
    clip_id: UUID, exports: Exports, at: Annotated[float, Query(ge=0)] = 0
) -> JobDTO:
    """Render one frame of the saved project at project time ``at`` (a FRAME job)."""
    return JobDTO.from_domain(await exports.request_frame(clip_id, at))


@router.get("/frames/{job_id}")
async def frame(job_id: UUID, exports: Exports) -> FileResponse:
    return FileResponse(await exports.frame_file(job_id), media_type="image/png")
