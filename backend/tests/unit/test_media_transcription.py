from concurrent.futures import ThreadPoolExecutor

import pytest

from sectra.adapters.output.storage.local_fs_storage_adapter import LocalFsStorageAdapter
from sectra.application.services.media_transcription_service import (
    MediaTranscriptionService,
    transcript_file,
)
from sectra.domain.enums.job_type_enum import JobType
from sectra.domain.exceptions import AppValidationException
from sectra.domain.models.job import Job
from sectra.domain.models.media_asset import MediaAsset, MediaKind
from sectra.domain.models.transcript import Segment, Transcript, Word
from sectra.ports.output.vad_port import FrameProbabilities


class Assets:
    def __init__(self, *assets: MediaAsset) -> None:
        self.by_id = {a.id: a for a in assets}

    async def get(self, asset_id):
        return self.by_id.get(asset_id if not isinstance(asset_id, str) else _uuid(asset_id))


def _uuid(text):
    from uuid import UUID

    return UUID(text)


class Media:
    async def extract_audio(self, src, dst):
        dst.write_bytes(b"RIFF")


class Vad:
    async def frame_probabilities(self, wav, on_progress):
        await on_progress(1.0)
        # 0.032 s frames: speech from 1 s to 3 s of a 5 s file.
        frames = [1.0 if 1 <= i * 0.032 < 3 else 0.0 for i in range(157)]
        return FrameProbabilities(frame_seconds=0.032, probabilities=frames)


class Stt:
    def __init__(self) -> None:
        self.spans = []

    async def transcribe(self, wav, span, language):
        self.spans.append(span)
        word = Word(text="hello", start=0.0, end=0.5)
        return Transcript(
            language="en", segments=[Segment(id=0, start=0, end=0.5, text="hello", words=[word])]
        )


@pytest.fixture
def storage(tmp_path):
    executor = ThreadPoolExecutor(2)
    yield LocalFsStorageAdapter(tmp_path / "data", executor)
    executor.shutdown()


async def noop(_):
    pass


async def test_an_imported_clip_is_transcribed_into_its_own_transcript(storage):
    asset = MediaAsset(kind=MediaKind.VIDEO, file="media/a.mp4", duration=5.0, name="talk")
    stt = Stt()
    service = MediaTranscriptionService(Assets(asset), storage, Media(), Vad(), stt, "en")
    job = Job(type=JobType.TRANSCRIBE_MEDIA, payload={"asset_id": str(asset.id)})

    await service(job, noop)

    transcript = Transcript.model_validate_json(await storage.read_data(transcript_file(asset.id)))
    [word] = [w for s in transcript.segments for w in s.words]
    assert word.text == "hello"
    assert 0.5 <= word.start < 1.5  # moved onto the speech, in the file's own time
    assert len(stt.spans) == 1
    assert not list(storage.data_path("media/.transcribe").glob("*.wav"))  # scratch removed


async def test_silent_media_is_refused(storage):
    asset = MediaAsset(kind=MediaKind.VIDEO, file="media/b.mp4", duration=5, has_audio=False)
    service = MediaTranscriptionService(Assets(asset), storage, Media(), Vad(), Stt(), None)
    with pytest.raises(AppValidationException, match="no sound"):
        await service(Job(type=JobType.TRANSCRIBE_MEDIA, payload={"asset_id": str(asset.id)}), noop)
