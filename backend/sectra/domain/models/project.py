from uuid import UUID

from pydantic import BaseModel

from sectra.domain.models.timeline import Timeline


class Project(BaseModel):
    """A clip seen as what the editor works on: its timeline and the version the next
    save must name (optimistic concurrency between the Studio and MCP agents)."""

    clip_id: UUID
    video_id: UUID
    title: str
    timeline: Timeline
    version: int
    #: Server-side history (MCP undo/redo): how many steps each way are available.
    can_undo: bool = False
    can_redo: bool = False
