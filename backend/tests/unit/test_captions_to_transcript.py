import json
from uuid import uuid4

from sectra.domain.models.media_asset import MediaAsset, MediaKind
from sectra.domain.models.speech import TimeSpan
from sectra.domain.services.captions_to_transcript import parse_captions, speech_from_transcript
from sectra.domain.services.segment_planning import covering, spans_to_fetch

# YouTube automatic captions: rolling events, word offsets, "\n" append events.
AUTO_JSON3 = json.dumps(
    {
        "events": [
            {"tStartMs": 0, "dDurationMs": 5000, "id": 1, "wpWinPosId": 1},
            {
                "tStartMs": 400,
                "dDurationMs": 4000,
                "wWinId": 1,
                "segs": [
                    {"utf8": "so", "acAsrConf": 0},
                    {"utf8": " today", "tOffsetMs": 300},
                    {"utf8": " we", "tOffsetMs": 700},
                    {"utf8": " talk", "tOffsetMs": 900},
                ],
            },
            {
                "tStartMs": 2000,
                "dDurationMs": 2400,
                "wWinId": 1,
                "aAppend": 1,
                "segs": [{"utf8": "\n"}],
            },
            {
                "tStartMs": 2000,
                "dDurationMs": 3000,
                "wWinId": 1,
                "segs": [{"utf8": "[Music]"}],
            },
            {
                "tStartMs": 6000,
                "dDurationMs": 2000,
                "wWinId": 1,
                "segs": [{"utf8": "about"}, {"utf8": " money", "tOffsetMs": 500}],
            },
        ]
    }
)

# Uploaded captions: one string per cue.
MANUAL_JSON3 = json.dumps(
    {
        "events": [
            {"tStartMs": 1000, "dDurationMs": 2000, "segs": [{"utf8": "Hello there."}]},
            {"tStartMs": 3000, "dDurationMs": 1000, "segs": [{"utf8": "How&#39;s it going?"}]},
        ]
    }
)

VTT = """WEBVTT
Kind: captions
Language: en

00:00:01.000 --> 00:00:03.000 align:start position:0%
first<00:00:01.500><c> words</c><00:00:02.000><c> here</c>

00:00:03.000 --> 00:00:03.010
first words here

00:00:03.010 --> 00:00:05.000
first words here
and<00:00:03.500><c> more.</c>

1:00:00.000 --> 1:00:02.000
<i>Late</i> line
"""


def texts(transcript):
    return [w.text for s in transcript.segments for w in s.words]


def test_auto_json3_keeps_word_times_and_drops_sound_tags():
    t = parse_captions(AUTO_JSON3, "json3", "en")
    assert texts(t) == ["so", "today", "we", "talk", "about", "money"]
    words = [w for s in t.segments for w in s.words]
    assert (words[1].start, words[1].end) == (0.7, 1.1)
    assert words[3].end <= 2.0  # cut where the next event starts
    # The 4 s pause splits the segments.
    assert [s.text for s in t.segments] == ["so today we talk", "about money"]
    assert t.language == "en"


def test_manual_json3_spreads_words_and_splits_sentences():
    t = parse_captions(MANUAL_JSON3, "json3")
    assert [s.text for s in t.segments] == ["Hello there.", "How's it going?"]
    hello, there = t.segments[0].words
    assert hello.start == 1 and there.end == 3
    assert hello.end - hello.start < there.end - there.start  # 5 vs 6 letters


def test_vtt_with_word_timestamps_and_rolling_repeats():
    t = parse_captions(VTT, "vtt")
    assert texts(t) == ["first", "words", "here", "and", "more.", "Late", "line"]
    words = [w for s in t.segments for w in s.words]
    assert (words[1].start, words[2].start) == (1.5, 2.0)
    assert words[5].start == 3600


def test_speech_map_joins_close_segments():
    t = parse_captions(AUTO_JSON3, "json3")
    speech = speech_from_transcript(t, 10)
    assert speech.duration == 10
    # Words end once they could have been said, not when the next caption line starts.
    assert [(s.start, s.end) for s in speech.segments] == [(0.4, 1.73), (6.0, 7.0)]


def segment(start, end):
    return MediaAsset(
        kind=MediaKind.SEGMENT,
        video_id=uuid4(),
        file="x.mp4",
        source_start=start,
        source_end=end,
        duration=end - start,
    )


def test_spans_are_padded_merged_and_clamped():
    wanted = [TimeSpan(start=30, end=60), TimeSpan(start=90, end=100), TimeSpan(start=500, end=520)]
    got = spans_to_fetch(wanted, pad=20, duration=530, have=[])
    assert [(s.start, s.end) for s in got] == [(10, 120), (480, 530)]


def test_footage_already_on_disk_is_not_fetched_again():
    have = [segment(10, 120)]
    wanted = [TimeSpan(start=30, end=60), TimeSpan(start=110, end=130)]
    # 30..60 is covered; 110..130 is only half on disk, so it is fetched whole.
    got = spans_to_fetch(wanted, pad=20, duration=None, have=have)
    assert [(s.start, s.end) for s in got] == [(90, 150)]
    assert covering(have + [segment(90, 150)], 112, 128).source_start == 90
    assert covering(have, 100, 130) is None
