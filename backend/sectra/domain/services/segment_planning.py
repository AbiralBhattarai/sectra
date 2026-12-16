"""Which stretches of a source video to download (transcript-first ingest): each clip's
span widened by a margin for trimming, merged where they touch, minus what is already
on disk."""

from sectra.domain.models.media_asset import MediaAsset
from sectra.domain.models.speech import TimeSpan

#: Spans closer than this are fetched as one (a second request costs more than a few
#: seconds of extra video).
MERGE_GAP = 10.0


def spans_to_fetch(
    wanted: list[TimeSpan], pad: float, duration: float | None, have: list[MediaAsset]
) -> list[TimeSpan]:
    """The stretches to download so every span in ``wanted`` (each clip) lies inside
    one segment: the spans no existing segment covers, padded by ``pad`` each side,
    clamped to the video and merged where close. A render piece must come from a single
    file, so footage that is only partly on disk is fetched again whole."""
    limit = duration if duration is not None else float("inf")
    missing = [s for s in wanted if s.end > s.start and covering(have, s.start, s.end) is None]
    padded = sorted((max(s.start - pad, 0.0), min(s.end + pad, limit)) for s in missing)
    merged: list[list[float]] = []
    for start, end in padded:
        if merged and start - merged[-1][1] <= MERGE_GAP:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [TimeSpan(start=round(a, 3), end=round(b, 3)) for a, b in merged]


def covering(segments: list[MediaAsset], start: float, end: float) -> MediaAsset | None:
    """The segment that holds all of ``start..end`` (the longest if several do)."""
    found = [s for s in segments if s.covers(start, end)]
    return max(found, key=lambda s: s.duration, default=None)
