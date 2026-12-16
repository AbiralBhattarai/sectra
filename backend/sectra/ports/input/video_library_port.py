"""Input port: add, list and remove source videos."""

import builtins
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Protocol
from uuid import UUID

from sectra.domain.enums.video_file_enum import VideoFile
from sectra.domain.enums.video_kind_enum import VideoKind
from sectra.domain.models.footage import Footage
from sectra.domain.models.job import Job
from sectra.domain.models.media_asset import MediaAsset
from sectra.domain.models.video import Video


class VideoLibraryPort(Protocol):
    async def add_from_url(
        self, url: str, clip_prompt: str = "", kind: VideoKind = VideoKind.SOURCE
    ) -> Video:
        """Register the video and queue its download. ``kind=edit``: a standalone Editor
        project of the whole video, captioned from the platform's captions when it has
        them (else transcribed)."""
        ...

    async def add_upload(
        self,
        filename: str,
        chunks: AsyncIterator[bytes],
        clip_prompt: str = "",
        kind: VideoKind = VideoKind.SOURCE,
    ) -> Video:
        """Store the uploaded file and queue its processing. ``kind=edit`` makes a
        standalone Editor project of the whole file instead of finding clips. Raises
        ``AppValidationException`` for unsupported file types."""
        ...

    async def list(self) -> list[tuple[Video, Job | None]]:
        """Videos newest first, each with its most recent job."""
        ...

    async def get(self, video_id: UUID) -> tuple[Video, Job | None]: ...

    async def delete(self, video_id: UUID) -> None: ...

    async def find_clips_again(self, video_id: UUID, clip_prompt: str | None = None) -> Job:
        """Re-run clip analysis on a processed video, replacing its clips (and their
        edits). A ``clip_prompt`` replaces the stored one (None keeps it). Raises ``AppValidationException`` if it hasn't been transcribed."""
        ...

    async def footage(self, video_id: UUID, start: float, end: float) -> Footage:
        """The file that holds ``start..end`` of the video. Raises
        ``FootageMissingException`` when that stretch isn't downloaded."""
        ...

    async def segments(self, video_id: UUID) -> builtins.list[MediaAsset]:
        """The downloaded stretches of a transcript-first video (empty otherwise)."""
        ...

    async def segment_path(self, video_id: UUID, segment_id: UUID) -> Path: ...

    async def fetch_footage(self, video_id: UUID, start: float, end: float) -> Job:
        """Queue a download of ``start..end`` of a transcript-first video, e.g. to trim
        a clip wider than its downloaded stretch."""
        ...

    async def media_path(self, video_id: UUID, file: VideoFile) -> Path:
        """Location of one of the video's files; raises ``NotFoundException`` if absent."""
        ...
