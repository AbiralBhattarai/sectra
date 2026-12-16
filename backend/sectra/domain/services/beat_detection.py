"""Beats of a music track from its loudness envelope (pure Python, no numpy).

Onset strength = the rise of the envelope; the tempo is the lag (60-180 BPM, leaning to
~120) where the onsets correlate best with themselves; the grid's phase is the offset
whose beats land on the most onset strength. Music for short videos keeps a steady
tempo, so a grid is what editors snap to."""

import math

MIN_BPM = 60.0
MAX_BPM = 180.0
#: Prior centre and width (octaves) of the tempo preference.
PREFERRED_BPM = 120.0
PRIOR_OCTAVES = 1.0


def detect_beats(envelope: list[float], per_second: int) -> list[float]:
    """Beat times (seconds) for a track whose loudness is sampled ``per_second`` times a
    second. Silent or too-short input gives no beats."""
    if per_second <= 0 or len(envelope) < per_second * 4:
        return []
    onset = [max(b - a, 0.0) for a, b in zip(envelope, envelope[1:], strict=False)]
    mean = sum(onset) / len(onset)
    if mean <= 1e-9:
        return []
    centred = [o - mean for o in onset]
    lag = _best_lag(centred, per_second)
    if lag is None:
        return []
    phase = max(range(lag), key=lambda p: sum(onset[p::lag]))
    duration = len(envelope) / per_second
    beats = []
    k = 0
    while (t := (phase + k * lag + 1) / per_second) < duration:
        beats.append(round(t, 3))
        k += 1
    return beats


def tempo(beats: list[float]) -> float | None:
    """Beats per minute of a beat grid."""
    if len(beats) < 2:
        return None
    return round(60 * (len(beats) - 1) / (beats[-1] - beats[0]), 1)


def _best_lag(centred: list[float], per_second: int) -> int | None:
    shortest = max(int(per_second * 60 / MAX_BPM), 1)
    longest = int(per_second * 60 / MIN_BPM)
    best, best_score = None, -math.inf
    n = len(centred)
    for lag in range(shortest, min(longest, n // 2) + 1):
        score = sum(centred[i] * centred[i + lag] for i in range(n - lag)) / (n - lag)
        bpm = 60 * per_second / lag
        score *= math.exp(-0.5 * (math.log2(bpm / PREFERRED_BPM) / PRIOR_OCTAVES) ** 2)
        if score > best_score:
            best, best_score = lag, score
    return best if best_score > 0 else None
