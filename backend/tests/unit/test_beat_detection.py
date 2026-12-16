import math
import random

from sectra.domain.services.beat_detection import detect_beats, tempo


def clicks(bpm: float, seconds: float, per_second: int = 100, first: float = 0.25) -> list[float]:
    """An envelope with a sharp hit every beat over a little noise."""
    rng = random.Random(1)
    env = [0.1 + rng.random() * 0.02 for _ in range(int(seconds * per_second))]
    t = first
    while t < seconds:
        i = int(round(t * per_second))
        for k in range(6):
            if i + k < len(env):
                env[i + k] = max(env[i + k], 0.9 * math.exp(-k / 2))
        t += 60 / bpm
    return env


def test_finds_the_tempo_and_the_grid():
    beats = detect_beats(clicks(120, 20), 100)
    assert abs(tempo(beats) - 120) < 1
    assert abs(beats[0] - 0.25) <= 0.02
    assert all(abs((b - 0.25) / 0.5 - round((b - 0.25) / 0.5)) < 0.05 for b in beats)


def test_other_tempos():
    for bpm in (90, 128, 150):
        assert abs(tempo(detect_beats(clicks(bpm, 30), 100)) - bpm) < 2.5, bpm


def test_silence_and_short_input_have_no_beats():
    assert detect_beats([0.0] * 2000, 100) == []
    assert detect_beats([0.5] * 100, 100) == []
