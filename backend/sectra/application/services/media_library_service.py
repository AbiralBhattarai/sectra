"""Imported media for projects and beat detection for music.

Files live under the data directory: ``media/<asset id>.{mp4,png,m4a}`` (+ ``.jpg``
still for videos and photos); uploads wait in ``media/.incoming/<job id>/`` until the
IMPORT_MEDIA job has converted them; beat grids are cached as ``beats/<key>.json``."""

import builtins
import json
import re
from collections.abc import AsyncIterator
from pathlib import Path, PurePath
from uuid import UUID

from sectra.application.services.job_scheduler import JobScheduler
from sectra.application.services.media_transcription_service import transcript_file
from sectra.application.services.pipeline_dispatcher import ProgressCallback
from sectra.domain.enums.job_status_enum import JobStatus
from sectra.domain.enums.job_type_enum import JobType
from sectra.domain.exceptions import AppValidationException, NotFoundException
from sectra.domain.models.job import Job
from sectra.domain.models.media_asset import MediaAsset, MediaKind
from sectra.domain.models.transcript import Transcript
from sectra.domain.services.beat_detection import detect_beats, tempo
from sectra.ports.output.file_storage_port import FileStoragePort
from sectra.ports.output.job_repository import JobRepository
from sectra.ports.output.media_asset_repository import MediaAssetRepository
from sectra.ports.output.media_port import MediaPort

KINDS: dict[str, MediaKind] = {
    **dict.fromkeys(("mp4", "mov", "m4v", "mkv", "webm", "avi"), MediaKind.VIDEO),
    **dict.fromkeys(("png", "jpg", "jpeg", "webp", "gif", "bmp"), MediaKind.IMAGE),
    **dict.fromkeys(("mp3", "wav", "m4a", "aac", "ogg", "oga", "flac", "opus"), MediaKind.AUDIO),
}
_OUT = {MediaKind.VIDEO: "mp4", MediaKind.IMAGE: "png", MediaKind.AUDIO: "m4a"}
#: Loudness samples per second for beat detection (10 ms).
BEAT_RESOLUTION = 100
_PENDING_LIMIT = 50


class MediaLibraryService:
    def __init__(
        self,
        assets: MediaAssetRepository,
        jobs: JobRepository,
        storage: FileStoragePort,
        scheduler: JobScheduler,
        media: MediaPort | None = None,
    ) -> None:
        self._assets = assets
        self._jobs = jobs
        self._storage = storage
        self._scheduler = scheduler
        self._media = media

    async def add_upload(self, filename: str, chunks: AsyncIterator[bytes]) -> Job:
        name = PurePath(filename).name
        extension = PurePath(name).suffix.lower().lstrip(".")
        kind = KINDS.get(extension)
        if kind is None:
            raise AppValidationException(
                f"Unsupported file type .{extension or '?'}; use a video, image or audio file"
            )
        job = Job(type=JobType.IMPORT_MEDIA, payload={"name": PurePath(name).stem[:120]})
        incoming = f"media/.incoming/{job.id}/upload.{extension}"
        await self._storage.save_data_upload(incoming, chunks)
        job.payload |= {"kind": kind.value, "file": incoming}
        await self._scheduler.submit(job)
        return job

    async def list(self) -> tuple[builtins.list[MediaAsset], builtins.list[Job]]:
        pending = [
            job
            for job in await self._jobs.list_by_type(JobType.IMPORT_MEDIA, _PENDING_LIMIT)
            if job.status is not JobStatus.SUCCEEDED
        ]
        return await self._assets.list_library(), pending

    async def get(self, asset_id: UUID) -> MediaAsset:
        asset = await self._assets.get(asset_id)
        if asset is None or asset.video_id is not None:
            raise NotFoundException(f"Media {asset_id} not found")
        return asset

    async def file(self, asset_id: UUID) -> Path:
        path = self._storage.data_path((await self.get(asset_id)).file)
        if not path.is_file():
            raise NotFoundException(f"The file of media {asset_id} is gone")
        return path

    async def thumbnail(self, asset_id: UUID) -> Path:
        asset = await self.get(asset_id)
        path = self._storage.data_path(_still(asset.id))
        if asset.kind is MediaKind.AUDIO or not path.is_file():
            raise NotFoundException(f"Media {asset_id} has no picture")
        return path

    async def delete(self, asset_id: UUID) -> None:
        asset = await self.get(asset_id)
        await self._assets.delete(asset.id)
        for file in (
            asset.file,
            _still(asset.id),
            _beats_file(str(asset.id)),
            transcript_file(asset.id),
        ):
            await self._storage.delete_data(file)

    async def request_transcript(self, asset_id: UUID) -> Job:
        asset = await self.get(asset_id)
        if asset.kind is MediaKind.IMAGE or not asset.has_audio:
            raise AppValidationException(f"{asset.name} has no sound to transcribe")
        for job in await self._jobs.list_by_type(JobType.TRANSCRIBE_MEDIA, _PENDING_LIMIT):
            if job.payload.get("asset_id") == str(asset.id) and not job.status.is_terminal:
                return job  # already on its way
        job = Job(type=JobType.TRANSCRIBE_MEDIA, payload={"asset_id": str(asset.id)})
        await self._scheduler.submit(job)
        return job

    async def transcript(self, asset_id: UUID) -> Transcript | None:
        """The words spoken in an imported file (asset time), None until transcribed."""
        asset = await self.get(asset_id)
        text = await self._storage.read_data(transcript_file(asset.id))
        return Transcript.model_validate_json(text) if text else None

    async def beats(self, source: str) -> builtins.list[float] | None:
        key = await self._source_key(source)
        text = await self._storage.read_data(_beats_file(key))
        return json.loads(text)["beats"] if text else None

    async def request_beats(self, source: str) -> Job:
        await self._source_path(source)  # fail now, not in the worker
        job = Job(type=JobType.BEATS, payload={"source": source})
        await self._scheduler.submit(job)
        return job

    # --- stages --------------------------------------------------------------------

    async def import_media(self, job: Job, report: ProgressCallback) -> None:
        """IMPORT_MEDIA stage: convert the upload and add it to the library."""
        media = self._require_media()
        kind = MediaKind(job.payload["kind"])
        incoming = self._storage.data_path(job.payload["file"])
        if not incoming.is_file():
            raise NotFoundException("The uploaded file is gone; upload it again")
        asset = MediaAsset(kind=kind, file="", duration=0, name=job.payload.get("name", ""))
        relative = f"media/{asset.id}.{_OUT[kind]}"
        out = self._storage.data_path(relative)
        partial = out.with_name(f"{asset.id}.partial.{_OUT[kind]}")
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            info = await media.import_media(incoming, partial, kind.value, report)
            partial.replace(out)
            if kind is not MediaKind.AUDIO:
                await media.make_thumbnail(
                    out, self._storage.data_path(_still(asset.id)), min(info.duration / 2, 1.0)
                )
        except BaseException:
            partial.unlink(missing_ok=True)
            out.unlink(missing_ok=True)
            raise
        asset = asset.model_copy(
            update={
                "file": relative,
                "duration": info.duration,
                "width": info.width,
                "height": info.height,
                "has_audio": info.has_audio,
            }
        )
        await self._assets.add(asset)
        job.payload["asset_id"] = str(asset.id)
        await self._storage.delete_data(job.payload["file"])
        if kind is MediaKind.AUDIO:
            await self._detect(str(asset.id), out, report)

    async def detect_beats(self, job: Job, report: ProgressCallback) -> None:
        """BEATS stage."""
        source = job.payload["source"]
        await self._detect(await self._source_key(source), await self._source_path(source), report)

    async def _detect(self, key: str, src: Path, report: ProgressCallback) -> None:
        media = self._require_media()
        work = self._storage.data_path(f"beats/.work/{re.sub(r'[^A-Za-z0-9._-]', '_', key)}")
        work.mkdir(parents=True, exist_ok=True)
        wav, peaks = work / "audio.wav", work / "peaks.json"
        try:
            await media.extract_audio(src, wav)
            await report(0.5)
            await media.compute_peaks(wav, peaks, BEAT_RESOLUTION)
            envelope = json.loads(peaks.read_text(encoding="utf-8"))["peaks"]
        finally:
            wav.unlink(missing_ok=True)
            peaks.unlink(missing_ok=True)
            work.rmdir()
        beats = detect_beats(envelope, BEAT_RESOLUTION)
        await self._storage.write_data(
            _beats_file(key), json.dumps({"beats": beats, "bpm": tempo(beats)})
        )
        await report(1.0)

    # --- internals -----------------------------------------------------------------

    async def _source_key(self, source: str) -> str:
        if source.startswith("music:"):
            return "music-" + source.removeprefix("music:")
        return str((await self.get(_uuid(source))).id)

    async def _source_path(self, source: str) -> Path:
        if source.startswith("music:"):
            path = self._storage.music_path(source.removeprefix("music:"))
            if not path.is_file():
                raise NotFoundException(f"Music track {source[6:]} not found")
            return path
        asset = await self.get(_uuid(source))
        if asset.kind is MediaKind.IMAGE:
            raise AppValidationException("A photo has no beats")
        return await self.file(asset.id)

    def _require_media(self) -> MediaPort:
        if self._media is None:
            raise RuntimeError("MediaLibraryService was built without a media port")
        return self._media


def _still(asset_id: UUID) -> str:
    return f"media/{asset_id}.jpg"


def _beats_file(key: str) -> str:
    return f"beats/{key}.json"


def _uuid(value: str) -> UUID:
    try:
        return UUID(value)
    except ValueError:
        raise AppValidationException(f"{value!r} is neither a media id nor music:<file>") from None
