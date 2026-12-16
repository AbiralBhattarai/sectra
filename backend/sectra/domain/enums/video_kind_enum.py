from enum import StrEnum


class VideoKind(StrEnum):
    """What a video is for: clipping a long source (Clipper), a narrated story
    (Narrator), whose ``source.mp4`` is built from TTS narration, or a standalone edit
    (uploaded straight to the Editor: one project of the whole file, no clip finding)."""

    SOURCE = "source"
    STORY = "story"
    EDIT = "edit"
