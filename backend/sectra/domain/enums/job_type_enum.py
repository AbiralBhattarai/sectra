from enum import StrEnum


class JobType(StrEnum):
    PING = "ping"
    INGEST = "ingest"
    NORMALIZE = "normalize"
    PREPARE = "prepare"
    VAD = "vad"
    TRANSCRIBE = "transcribe"
    ANALYZE = "analyze"
    EXPORT = "export"
    TRACK = "track"
    #: Stories: text → narration.wav (+ lipsync.json), then narration → source.mp4.
    NARRATE = "narrate"
    COMPOSE = "compose"
    #: Transcript-first ingest of a URL: details + captions (no download); audio only
    #: when there are no captions; after ANALYZE, only the clips' stretches of video.
    PROBE = "probe"
    INGEST_AUDIO = "ingest_audio"
    FETCH_SEGMENTS = "fetch_segments"
    #: Quick work for the editor and agents (``jobs:preview``): one rendered frame of a
    #: project; the beat grid of a music track; converting an imported media file.
    FRAME = "frame"
    BEATS = "beats"
    IMPORT_MEDIA = "import_media"
    #: Speech → words of an imported video or audio file (captions in the Studio); on
    #: ``jobs:analysis`` with the other transcription.
    TRANSCRIBE_MEDIA = "transcribe_media"
    #: Adds a gameplay clip to the background library (download or upload, then re-encode).
    BACKGROUND = "background"

    @property
    def stream(self) -> str:
        """Redis stream the job is queued on. Downloads, rendering and face tracking get
        their own streams so none is stuck behind a long transcription, or behind each
        other; ``jobs:analysis`` holds every stage from NORMALIZE to ANALYZE."""
        return _STREAMS.get(self, "jobs:analysis")

    @property
    def next_stage(self) -> "JobType | None":
        """Stage queued automatically after this one succeeds."""
        return _NEXT_STAGE.get(self)


_STREAMS = {
    JobType.INGEST: "jobs:ingest",
    JobType.EXPORT: "jobs:render",
    JobType.TRACK: "jobs:tracking",
    JobType.BACKGROUND: "jobs:ingest",
    JobType.PROBE: "jobs:ingest",
    JobType.INGEST_AUDIO: "jobs:ingest",
    JobType.FETCH_SEGMENTS: "jobs:ingest",
    JobType.FRAME: "jobs:preview",
    JobType.BEATS: "jobs:preview",
    JobType.IMPORT_MEDIA: "jobs:ingest",
}

_NEXT_STAGE = {
    JobType.INGEST: JobType.NORMALIZE,
    JobType.NORMALIZE: JobType.PREPARE,
    JobType.PREPARE: JobType.VAD,
    JobType.VAD: JobType.TRANSCRIBE,
    JobType.TRANSCRIBE: JobType.ANALYZE,
    # PROBE picks ANALYZE (captions) or INGEST_AUDIO itself; ANALYZE picks
    # FETCH_SEGMENTS for transcript-first videos.
    JobType.INGEST_AUDIO: JobType.VAD,
    # Stories build source.mp4 themselves, then join the clipping pipeline at PREPARE.
    JobType.NARRATE: JobType.COMPOSE,
    JobType.COMPOSE: JobType.PREPARE,
}
