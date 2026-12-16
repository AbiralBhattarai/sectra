from sectra.adapters.output.downloader.yt_dlp_adapter import choose_captions


def tracks(*exts):
    return [{"ext": e, "url": f"https://x/{e}"} for e in exts]


def test_uploaded_captions_in_the_spoken_language_win():
    got = choose_captions(
        {"en-US": tracks("srv3", "vtt", "json3"), "de": tracks("json3")},
        {"en-orig": tracks("json3")},
        "en",
        None,
    )
    assert got == ("en-US", False, {"ext": "json3", "url": "https://x/json3"})


def test_a_translation_is_never_used():
    # Uploaded German only, spoken English: fall back to the English speech recognition.
    got = choose_captions(
        {"de": tracks("json3")}, {"en-orig": tracks("vtt"), "de": tracks("json3")}, "en", None
    )
    assert got == ("en-orig", True, {"ext": "vtt", "url": "https://x/vtt"})


def test_original_speech_recognition_beats_translated_auto_captions():
    auto = {"fr": tracks("json3"), "es-orig": tracks("json3"), "en": tracks("json3")}
    assert choose_captions({}, auto, None, "en")[0] == "es-orig"


def test_unknown_language_without_an_original_track_means_no_captions():
    assert choose_captions({}, {"en": tracks("json3"), "fr": tracks("json3")}, None, "en") is None
    assert choose_captions({"en": tracks("srv1")}, {}, "en", None) is None  # unparsable
    assert choose_captions({"live_chat": tracks("json3")}, {}, "en", None) is None


def test_track_keys_become_language_tags():
    from sectra.adapters.output.downloader.yt_dlp_adapter import _language

    assert [_language(k) for k in ("en-orig", "en-eEY6OEpapPo", "pt-BR", "de")] == [
        "en",
        "en",
        "pt-BR",
        "de",
    ]
