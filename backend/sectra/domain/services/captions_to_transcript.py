"""A platform's captions as a ``Transcript``, so clip finding can start without
downloading the video or running speech-to-text. Captions are used as they are.

- **json3** (YouTube): automatic captions carry a time per word (``tOffsetMs``);
  uploaded ones carry one string per cue.
- **WebVTT** (most other sites; YouTube's auto ``vtt`` too): cues, possibly with
  ``<00:00:01.234>`` word timestamps.

Words without their own time are spread over their cue by character count. Segments are
built by joining cues into sentences (ending in . ! ? or after a pause; past
``SOFT_SEGMENT_SECONDS`` any short pause), at most ``MAX_SEGMENT_SECONDS`` long, like an
STT engine's."""

import html
import json
import re

from sectra.domain.models.speech import SpeechMap, TimeSpan
from sectra.domain.models.transcript import Segment, Transcript, Word

MAX_SEGMENT_SECONDS = 12.0
#: A silence this long ends a segment even without punctuation.
PAUSE_SECONDS = 1.0
#: Automatic captions have no punctuation: past this length, a short pause ends the
#: segment too, so segments stay sentence-sized (clips start and end on them).
SOFT_SEGMENT_SECONDS = 6.0
SOFT_PAUSE_SECONDS = 0.2
_SENTENCE_END = re.compile(r"[.!?…][\"')\]]*$")
#: Sound tags like [Music] or (applause) are not speech.
_SOUND_TAG = re.compile(r"^[\[(♪].*[\])♪]$")


def parse_captions(text: str, ext: str, language: str | None = None) -> Transcript:
    words = _json3_words(text) if ext == "json3" else _vtt_words(text)
    return Transcript(language=language, segments=_segments(words))


def speech_from_transcript(transcript: Transcript, duration: float) -> SpeechMap:
    """Where people speak, from the transcript: stands in for VAD output when the
    audio was never downloaded."""
    spans: list[TimeSpan] = []
    for segment in transcript.segments:
        if spans and segment.start - spans[-1].end <= 0.3:
            spans[-1] = TimeSpan(start=spans[-1].start, end=max(spans[-1].end, segment.end))
        else:
            spans.append(TimeSpan(start=segment.start, end=segment.end))
    return SpeechMap(duration=duration, segments=spans)


# --- json3 ----------------------------------------------------------------------------


def _json3_words(text: str) -> list[Word]:
    events = [e for e in json.loads(text).get("events", []) if e.get("segs")]
    words: list[Word] = []
    for index, event in enumerate(events):
        start = event.get("tStartMs", 0) / 1000
        length = event.get("dDurationMs")
        # Rolling auto captions overlap: an event ends where the next one starts.
        next_start = (
            events[index + 1].get("tStartMs", 0) / 1000 if index + 1 < len(events) else None
        )
        end = start + length / 1000 if length else (next_start or start + 2)
        if next_start is not None and next_start > start:
            end = min(end, next_start)
        segs = event["segs"]
        if len(segs) > 1 or "tOffsetMs" in segs[0]:
            # Word-timed: each seg starts at its offset and runs until the next one.
            timed = [(start + s.get("tOffsetMs", 0) / 1000, s.get("utf8", "")) for s in segs]
            for k, (at, piece) in enumerate(timed):
                until = timed[k + 1][0] if k + 1 < len(timed) else end
                words += _spread(piece, at, _word_end(piece, at, until))
        else:
            words += _spread(segs[0].get("utf8", ""), start, end)
    return _dedupe(words)


# --- WebVTT ---------------------------------------------------------------------------

_CUE_TIME = re.compile(
    r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})\s*-->\s*(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})"
)
_INLINE_TIME = re.compile(r"<(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})>")
_TAG = re.compile(r"</?[^>]+>")


def _seconds(h: str | None, m: str, s: str, ms: str) -> float:
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def _vtt_words(text: str) -> list[Word]:
    words: list[Word] = []
    previous: set[str] = set()
    for block in re.split(r"\r?\n\r?\n", text.replace("\ufeff", "")):
        lines = block.strip().splitlines()
        timing = next((i for i, line in enumerate(lines) if _CUE_TIME.search(line)), None)
        if timing is None:
            continue
        g = _CUE_TIME.search(lines[timing]).groups()  # type: ignore[union-attr]
        start, end = _seconds(*g[:4]), _seconds(*g[4:])
        body = [line for line in lines[timing + 1 :] if line.strip()]
        plain = [_TAG.sub("", _INLINE_TIME.sub("", line)).strip() for line in body]
        # Rolling captions (YouTube) repeat the lines already shown; only new ones count.
        new = [(line, p) for line, p in zip(body, plain, strict=True) if p not in previous]
        previous = set(plain)
        for line, p in new:
            if not _INLINE_TIME.search(line):
                words += _spread(p, start, end)
                continue
            parts = _INLINE_TIME.split(line)
            # [text, h, m, s, ms, text, h, m, s, ms, text, ...]
            pieces = [(start, parts[0])]
            for k in range(1, len(parts), 5):
                pieces.append((_seconds(*parts[k : k + 4]), parts[k + 4]))
            for k, (at, piece) in enumerate(pieces):
                until = pieces[k + 1][0] if k + 1 < len(pieces) else end
                words += _spread(_TAG.sub("", piece), at, _word_end(piece, at, until))
    return _dedupe(words)


# --- shared ---------------------------------------------------------------------------


def _word_end(text: str, start: float, next_start: float) -> float:
    """Word-timed captions only give starts; a word runs until the next one unless that
    is longer than it could take to say, so pauses show up as gaps."""
    spoken = 0.15 + 0.07 * len(text.strip())
    return max(min(next_start, start + spoken), start + 0.05)


def _spread(text: str, start: float, end: float) -> list[Word]:
    """Words of ``text`` over ``start..end``, each as long as its share of letters."""
    tokens = [t for t in html.unescape(text).replace("\n", " ").split() if not _SOUND_TAG.match(t)]
    if not tokens or end <= start:
        return []
    total = sum(len(t) for t in tokens)
    words, at = [], start
    for token in tokens:
        length = (end - start) * len(token) / total
        words.append(Word(text=token, start=round(at, 3), end=round(at + length, 3)))
        at += length
    return words


def _dedupe(words: list[Word]) -> list[Word]:
    """Sorted, without the repeats rolling captions produce (same text, overlapping)."""
    result: list[Word] = []
    for word in sorted(words, key=lambda w: w.start):
        if result and word.text == result[-1].text and word.start < result[-1].end:
            continue
        if result and word.start < result[-1].end:
            result[-1] = result[-1].model_copy(update={"end": word.start})
        result.append(word)
    return [w for w in result if w.end > w.start]


def _segments(words: list[Word]) -> list[Segment]:
    segments: list[Segment] = []
    current: list[Word] = []

    def close() -> None:
        if current:
            segments.append(
                Segment(
                    id=len(segments),
                    start=current[0].start,
                    end=current[-1].end,
                    text=" ".join(w.text for w in current),
                    words=list(current),
                )
            )
            current.clear()

    for word in words:
        gap = word.start - current[-1].end if current else 0.0
        length = current[-1].end - current[0].start if current else 0.0
        if current and (
            gap >= PAUSE_SECONDS
            or word.end - current[0].start > MAX_SEGMENT_SECONDS
            or (length >= SOFT_SEGMENT_SECONDS and gap >= SOFT_PAUSE_SECONDS)
        ):
            close()
        current.append(word)
        if _SENTENCE_END.search(word.text):
            close()
    close()
    return segments
