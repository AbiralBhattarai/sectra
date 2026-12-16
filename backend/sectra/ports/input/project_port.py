"""Input port: a clip's project (timeline) — read, save, edit with ops, undo/redo."""

from collections.abc import Callable
from typing import Any, Protocol
from uuid import UUID

from sectra.domain.models.project import Project
from sectra.domain.models.timeline import Timeline

#: An edit: the timeline in, the new timeline out (optionally with a result, e.g. the
#: id of an item it created). The ops in ``domain/services/timeline_ops.py`` fit.
Change = Callable[[Timeline], "Timeline | tuple[Timeline, Any]"]


class ProjectPort(Protocol):
    async def get(self, clip_id: UUID) -> Project:
        """Raises ``NotFoundException`` for an unknown clip."""
        ...

    async def save(self, clip_id: UUID, timeline: Timeline, version: int) -> Project:
        """Replace the timeline. ``version`` must be the current one, otherwise
        ``ConflictException`` (someone else saved since it was read). Raises
        ``AppValidationException`` for a timeline that can't be rendered."""
        ...

    async def edit(
        self, clip_id: UUID, change: Change, version: int | None = None
    ) -> tuple[Project, Any]:
        """Apply one change to the current timeline and save it as one undo step.
        ``version`` (optional) guards against editing something that has moved on."""
        ...

    async def undo(self, clip_id: UUID) -> Project:
        """Back one saved change (``AppValidationException`` when there is none)."""
        ...

    async def redo(self, clip_id: UUID) -> Project: ...

    async def list_templates(self) -> list[str]:
        """Names of the saved templates."""
        ...

    async def save_template(self, clip_id: UUID, name: str) -> str:
        """Save the project's structure (rhythm, looks, text, music) as a template;
        returns its name. The same name replaces it."""
        ...

    async def apply_template(self, clip_id: UUID, name: str) -> Project:
        """Recut the project's footage into the template (one undo step)."""
        ...

    async def delete_template(self, name: str) -> None: ...
