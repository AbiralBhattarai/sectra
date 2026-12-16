from enum import StrEnum


class VideoFootage(StrEnum):
    """How much of a source video is on disk."""

    #: All of it, as ``source.mp4`` (uploads, stories, or ``TRANSCRIPT_FIRST=false``).
    FULL = "full"
    #: Only the stretches around its clips, as segment media assets (transcript-first).
    SEGMENTS = "segments"
