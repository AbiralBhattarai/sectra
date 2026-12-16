"""Captions for imported media: TRANSCRIBE_MEDIA runs the same VAD → chunked STT as a
source video's TRANSCRIBE, on an imported video or audio file, and stores
``media/<asset id>.transcript.json`` (asset time). The Studio copies its words onto the
items that play the asset."""

import asyncio

from sectra.application.services.pipeline_dispatcher import ProgressCallback
from sectra.domain.exceptions import AppValidationException, NotFoundException
from sectra.domain.models.job import Job
from sectra.domain.models.media_asset import MediaKind
from sectra.domain.models.speech import TimeSpan
from sectra.domain.models.transcript import Transcript
from sectra.domain.services.speech_detection import speech_segments
from sectra.domain.services.transcript_merging import merge_chunk_transcripts
from sectra.domain.services.vad_chunking import build_chunks
from sectra.ports.output.file_storage_port import FileStoragePort
from sectra.ports.output.media_asset_repository import MediaAssetRepository
from sectra.ports.output.media_port import MediaPort
from sectra.ports.output.stt_port import STTPort
from sectra.ports.output.vad_port import VADPort


def transcript_file(asset_id) -> str:
    return f"media/{asset_id}.transcript.json"


class MediaTranscriptionService:
    def __init__(
        self,
        assets: MediaAssetRepository,
        storage: FileStoragePort,
        media: MediaPort,
        vad: VADPort,
        stt: STTPort,
        language: str | None,
    ) -> None:
        self._assets = assets
        self._storage = storage
        self._media = media
        self._vad = vad
        self._stt = stt
        self._language = language

    async def __call__(self, job: Job, report: ProgressCallback) -> None:
        asset = await self._assets.get(job.payload["asset_id"]) if job.payload else None
        if asset is None:
            raise NotFoundException("The imported media is gone")
        if asset.kind is MediaKind.IMAGE or not asset.has_audio:
            raise AppValidationException(f"{asset.name} has no sound to transcribe")

        wav = self._storage.data_path(f"media/.transcribe/{job.id}.wav")
        wav.parent.mkdir(parents=True, exist_ok=True)
        try:
            await self._media.extract_audio(self._storage.data_path(asset.file), wav)
            await report(0.05)

            async def vad_progress(fraction: float) -> None:
                await report(0.05 + 0.25 * fraction)

            frames = await self._vad.frame_probabilities(wav, vad_progress)
            speech = speech_segments(frames.probabilities, frames.frame_seconds)
            chunks = build_chunks(speech, asset.duration)
            parts: list[tuple[TimeSpan, Transcript]] = []

            async def transcribe(chunk: TimeSpan) -> None:
                parts.append((chunk, await self._stt.transcribe(wav, chunk, self._language)))
                await report(0.3 + 0.7 * len(parts) / len(chunks))

            try:
                async with asyncio.TaskGroup() as group:
                    for chunk in chunks:
                        group.create_task(transcribe(chunk))
            except ExceptionGroup as errors:
                raise errors.exceptions[0] from errors
            transcript = (
                merge_chunk_transcripts(parts, speech)
                if parts
                else Transcript(language=self._language, segments=[])
            )
        finally:
            wav.unlink(missing_ok=True)
        await self._storage.write_data(transcript_file(asset.id), transcript.model_dump_json())
