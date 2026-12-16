"""Timings of text animations, shared by the preview (``studio/model/text.ts``) and the
ASS renderer."""

#: Fade / slide in and out.
ENTER_SECONDS = 0.3
EXIT_SECONDS = 0.3
#: "pop": scale from 0 to full.
POP_SECONDS = 0.2
#: "slide-up": travels this fraction of the frame height.
SLIDE_DISTANCE = 0.05
#: Keyframed motion is drawn as straight steps of at most this long.
STEP_SECONDS = 0.1


def typewriter_seconds(duration: float) -> float:
    """How long "typewriter" takes to reveal the whole text."""
    return min(1.0, duration * 0.4)
