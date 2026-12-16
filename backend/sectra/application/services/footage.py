"""Where a source video's footage is on disk: ``source.mp4`` for fully downloaded
videos, or the downloaded segment that covers the stretch asked for."""

from pathlib import Path
from uuid import UUID

from sectra.domain.enums.video_file_enum import VideoFile
from sectra.domain.enums.video_footage_enum import VideoFootage
from sectra.domain.exceptions import FootageMissingException
from sectra.domain.models.footage import Footage
from sectra.domain.models.media_asset import MediaAsset, MediaKind
from sectra.domain.models.video import Video
from sectra.domain.services.segment_planning import covering
from sectra.ports.output.file_storage_port import FileStoragePort
from sectra.ports.output.media_asset_repository import MediaAssetRepository


def segment_audio_path(video_path: Path) -> Path:
    return video_path.with_suffix(".wav")


class FootageResolver:
    def __init__(self, assets: MediaAssetRepository, storage: FileStoragePort) -> None:
        self._assets = assets
        self._storage = storage

    async def segments(self, video_id: UUID) -> list[MediaAsset]:
        return await self._assets.list_for_video(video_id, MediaKind.SEGMENT)

    async def locate(self, video: Video, start: float, end: float) -> Footage:
        if video.footage is not VideoFootage.SEGMENTS:
            return Footage(
                self._storage.path(video.id, VideoFile.SOURCE),
                self._storage.path(video.id, VideoFile.AUDIO),
                0.0,
            )
        segment = covering(await self.segments(video.id), start, end)
        if segment is None:
            raise FootageMissingException(
                f"The video from {start:.1f} s to {end:.1f} s isn't downloaded yet; "
                "fetch that stretch first"
            )
        path = self._storage.data_path(segment.file)
        return Footage(path, segment_audio_path(path), segment.source_start, segment)
