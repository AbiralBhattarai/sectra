"""Projects: every clip's timeline, saved with compare-and-set versions, plus a
server-side undo history (in memory, per clip) for agents editing over MCP."""

import json
import re
from collections import deque
from pathlib import PurePosixPath
from typing import Any
from uuid import UUID

from sectra.domain.exceptions import (
    AppValidationException,
    ConflictException,
    NotFoundException,
)
from sectra.domain.models.clip import Clip
from sectra.domain.models.media_asset import MediaAsset, MediaKind
from sectra.domain.models.project import Project
from sectra.domain.models.timeline import Timeline, VideoItem
from sectra.domain.services.clip_project import (
    imported_assets,
    music_files,
    project_of,
    source_videos,
)
from sectra.domain.services.templates import apply_template, make_template
from sectra.domain.services.timeline_rules import validate_timeline
from sectra.ports.input.project_port import Change
from sectra.ports.output.clip_repository import ClipRepository
from sectra.ports.output.file_storage_port import FileStoragePort
from sectra.ports.output.media_asset_repository import MediaAssetRepository
from sectra.ports.output.video_repository import VideoRepository

#: Undo steps kept per clip.
HISTORY = 100


class ProjectService:
    def __init__(
        self,
        clips: ClipRepository,
        videos: VideoRepository,
        storage: FileStoragePort,
        assets: MediaAssetRepository | None = None,
    ) -> None:
        self._clips = clips
        self._videos = videos
        self._storage = storage
        self._assets = assets
        self._undo: dict[UUID, deque[Timeline]] = {}
        self._redo: dict[UUID, list[Timeline]] = {}

    async def get(self, clip_id: UUID) -> Project:
        return self._project(await self._clip(clip_id))

    async def save(self, clip_id: UUID, timeline: Timeline, version: int) -> Project:
        clip = await self._clip(clip_id)
        if clip.version != version:
            raise ConflictException(_moved_on(clip.version))
        return await self._store(clip, timeline)

    async def edit(
        self, clip_id: UUID, change: Change, version: int | None = None
    ) -> tuple[Project, Any]:
        clip = await self._clip(clip_id)
        if version is not None and clip.version != version:
            raise ConflictException(_moved_on(clip.version))
        result = change(project_of(clip))
        timeline, extra = result if isinstance(result, tuple) else (result, None)
        return await self._store(clip, timeline), extra

    async def undo(self, clip_id: UUID) -> Project:
        clip = await self._clip(clip_id)
        history = self._undo.get(clip_id)
        if not history:
            raise AppValidationException("Nothing to undo")
        previous = history.pop()
        project = await self._write(clip, previous)
        self._redo.setdefault(clip_id, []).append(project_of(clip))
        return self._project(project)

    async def redo(self, clip_id: UUID) -> Project:
        clip = await self._clip(clip_id)
        stack = self._redo.get(clip_id)
        if not stack:
            raise AppValidationException("Nothing to redo")
        following = stack.pop()
        project = await self._write(clip, following)
        self._undo.setdefault(clip_id, deque(maxlen=HISTORY)).append(project_of(clip))
        return self._project(project)

    async def list_templates(self) -> list[str]:
        return [PurePosixPath(f).stem for f in self._storage.list_data(_TEMPLATES, ".json")]

    async def save_template(self, clip_id: UUID, name: str) -> str:
        clean = _template_name(name)
        template = make_template(project_of(await self._clip(clip_id)))
        payload = {"name": clean, "timeline": template.model_dump(mode="json")}
        await self._storage.write_data(_template_file(clean), json.dumps(payload))
        return clean

    async def apply_template(self, clip_id: UUID, name: str) -> Project:
        text = await self._storage.read_data(_template_file(_template_name(name)))
        if text is None:
            raise NotFoundException(f"Template {name!r} not found")
        template = Timeline.model_validate(json.loads(text)["timeline"])
        project, _ = await self.edit(clip_id, lambda t: apply_template(template, t))
        return project

    async def delete_template(self, name: str) -> None:
        await self._storage.delete_data(_template_file(_template_name(name)))

    async def validate(self, timeline: Timeline) -> None:
        """Everything a save checks: renderable, and every referenced file exists."""
        durations = {}
        for video_id in source_videos(timeline):
            video = await self._videos.get(video_id)
            if video is None or video.duration is None:
                raise AppValidationException(f"Video {video_id} isn't available")
            durations[video_id] = video.duration
        validate_timeline(timeline, durations)
        for name in music_files(timeline):
            if not self._storage.music_path(name).is_file():
                raise AppValidationException(f"Music track {name} not found")
        for asset_id in imported_assets(timeline):
            asset = await self._assets.get(asset_id) if self._assets else None
            if asset is None:
                raise AppValidationException(f"Media {asset_id} not found")
        _check_imported_spans(timeline, {a.id: a for a in await self._imported(timeline)})

    # --- internals -----------------------------------------------------------------

    async def _imported(self, timeline: Timeline) -> list[MediaAsset]:
        found = []
        for asset_id in imported_assets(timeline):
            asset = await self._assets.get(asset_id) if self._assets else None
            if asset is not None:
                found.append(asset)
        return found

    async def _store(self, clip: Clip, timeline: Timeline) -> Project:
        previous = project_of(clip)
        project = await self._write(clip, timeline)
        self._undo.setdefault(clip.id, deque(maxlen=HISTORY)).append(previous)
        self._redo.pop(clip.id, None)
        return self._project(project)

    async def _write(self, clip: Clip, timeline: Timeline) -> Clip:
        await self.validate(timeline)
        version = await self._clips.save_timeline(clip.id, timeline, clip.version)
        if version is None:
            current = await self._clip(clip.id)
            raise ConflictException(_moved_on(current.version))
        return clip.model_copy(update={"timeline": timeline, "version": version})

    async def _clip(self, clip_id: UUID) -> Clip:
        clip = await self._clips.get(clip_id)
        if clip is None:
            raise NotFoundException(f"Clip {clip_id} not found")
        return clip

    def _project(self, clip: Clip) -> Project:
        return Project(
            clip_id=clip.id,
            video_id=clip.video_id,
            title=clip.title,
            timeline=project_of(clip),
            version=clip.version,
            can_undo=bool(self._undo.get(clip.id)),
            can_redo=bool(self._redo.get(clip.id)),
        )


_TEMPLATES = "templates"


def _template_name(name: str) -> str:
    """Templates are files: letters, digits, spaces, - and _ only."""
    clean = " ".join(re.sub(r"[^\w -]", "", name).split())[:60]
    if not clean:
        raise AppValidationException("Give the template a name (letters and digits)")
    return clean


def _template_file(name: str) -> str:
    return f"{_TEMPLATES}/{name}.json"


def _moved_on(version: int) -> str:
    return f"The project was changed elsewhere (now version {version}); reload it"


def _check_imported_spans(timeline: Timeline, assets: dict[UUID, MediaAsset]) -> None:
    """Imported videos can't play past their end (photos have no end)."""
    for track in timeline.tracks:
        for item in track.items:
            if not isinstance(item, VideoItem) or item.asset.asset_id is None:
                continue
            asset = assets[item.asset.asset_id]
            if asset.kind is MediaKind.AUDIO:
                raise AppValidationException("Audio goes on an audio track, not a video one")
            if asset.kind is MediaKind.VIDEO and item.source_out > asset.duration + 1e-3:
                raise AppValidationException(f"Video item {item.id} ends after its media does")
