"""Output port for the media files kept per video."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, Protocol
from uuid import UUID

from sectra.domain.enums.video_file_enum import VideoFile


class FileStoragePort(Protocol):
    def video_dir(self, video_id: UUID) -> Path:
        """Directory holding the video's files, created if missing."""
        ...

    def path(self, video_id: UUID, file: VideoFile) -> Path: ...

    def segment_path(self, video_id: UUID, asset_id: UUID) -> Path:
        """Where a downloaded segment of the video is stored (folder created)."""
        ...

    def data_path(self, relative: str) -> Path:
        """A media asset's ``file`` (relative to the data directory) as a path."""
        ...

    def relative(self, path: Path) -> str:
        """``path`` (inside the data directory) as a media asset's ``file``."""
        ...

    async def read_data(self, relative: str) -> str | None:
        """Text of a file under the data directory, or None if it doesn't exist."""
        ...

    async def write_data(self, relative: str, content: str) -> None:
        """Write a text file under the data directory atomically (folders created)."""
        ...

    async def save_data_upload(self, relative: str, chunks: AsyncIterator[bytes]) -> Path:
        """Stream bytes to a file under the data directory (removed if it fails)."""
        ...

    async def delete_data(self, relative: str) -> None:
        """Remove a file under the data directory; missing is fine."""
        ...

    def list_data(self, relative_dir: str, suffix: str) -> list[str]:
        """Relative paths of the files ending in ``suffix`` in a data folder, sorted."""
        ...

    def raw_audio_path(self, video_id: UUID) -> Path | None:
        """The audio-only download (``raw_audio.<ext>``), if present."""
        ...

    def raw_path(self, video_id: UUID) -> Path | None:
        """The downloaded/uploaded file awaiting normalization, if present."""
        ...

    async def save_upload(
        self, video_id: UUID, extension: str, chunks: AsyncIterator[bytes]
    ) -> Path:
        """Stream an uploaded file to ``raw.<extension>``."""
        ...

    async def read_text(self, video_id: UUID, file: VideoFile) -> str:
        """Raises ``FileNotFoundError`` when the file does not exist."""
        ...

    async def write_text(self, video_id: UUID, file: VideoFile, content: str) -> None:
        """Write atomically, so readers never see a half-written file."""
        ...

    def export_path(self, video_id: UUID, export_id: UUID, extension: str) -> Path:
        """Where an export's file goes (inside the video's directory, so deleting the
        video deletes its exports). The directory is created if missing."""
        ...

    def tracking_path(self, video_id: UUID, job_id: UUID) -> Path:
        """Where a TRACK job's shots (JSON) go, inside the video's directory. The
        directory is created if missing."""
        ...

    async def write_outbox(
        self,
        video_id: UUID,
        video_title: str,
        rank: int,
        caption: str,
        video: Path,
        sidecar: dict[str, Any],
    ) -> Path:
        """Copy a finished clip into the outbox folder of its video as
        ``<rank> <caption>.mp4``, then write ``sidecar`` next to it as JSON with the
        same name. Both appear atomically, the JSON last, so a reader that waits for the
        JSON never sees a half-copied video. Returns the video's new path."""
        ...

    async def read_outbox_sidecar(self, video_id: UUID, export_id: UUID) -> dict[str, Any] | None:
        """The outbox sidecar written for ``export_id`` (with whatever the poster has
        recorded in it since), or None if there is none."""
        ...

    async def list_outbox(self) -> list[tuple[Path, dict[str, Any]]]:
        """Every clip in the outbox: its mp4 and its sidecar (unreadable ones skipped)."""
        ...

    async def save_music(self, name: str, chunks: AsyncIterator[bytes]) -> str:
        """Stream an uploaded track into the music library under the given file name."""
        ...

    def list_music(self) -> list[str]:
        """File names in the music library, sorted."""
        ...

    def music_path(self, name: str) -> Path:
        """Location of a track: an upload, else a built-in one (it may not exist)."""
        ...

    def background_incoming_dir(self, job_id: UUID) -> Path:
        """Scratch directory for a BACKGROUND job's download/upload, created if missing."""
        ...

    async def save_background_upload(
        self, job_id: UUID, extension: str, chunks: AsyncIterator[bytes]
    ) -> Path:
        """Stream an uploaded gameplay clip into the job's scratch directory."""
        ...

    def background_path(self, category: str, file: str) -> Path:
        """Location of a library clip (it may not exist); the category dir is created."""
        ...

    def list_backgrounds(self) -> list[tuple[str, str]]:
        """(category, file) of every finished library clip, sorted."""
        ...

    async def delete_background(self, category: str, file: str) -> None: ...

    async def remove_background_incoming(self, job_id: UUID) -> None: ...

    def character_path(self, name: str, layer: str) -> Path:
        """A narrator character's layer file, e.g. ``("guy", "mouth/A.svg")``."""
        ...

    async def delete_video(self, video_id: UUID) -> None:
        """Remove every file of the video, its outbox folder included."""
        ...
