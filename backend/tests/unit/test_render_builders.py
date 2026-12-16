from pathlib import Path, PureWindowsPath

from sectra.adapters.output.renderer.ass_builder import ASS_SIZE_PER_EM, build_ass
from sectra.adapters.output.renderer.ffmpeg_command import build_command, filter_path
from sectra.adapters.output.renderer.srt_builder import build_srt
from sectra.domain.enums.caption_style_enum import CaptionStyle
from sectra.domain.enums.overlay_style_enum import OverlayStyle
from sectra.domain.models.edl import Captions, Edl, Music, Overlay
from sectra.domain.models.render import CropMove, ZoomCue
from sectra.domain.models.speech import TimeSpan
from sectra.domain.models.transcript import Word
from sectra.domain.services.render_planning import plan_render


def plan(style=CaptionStyle.BOLD_HIGHLIGHT, music=None, overlays=(), split_screen=False):
    edl = Edl(
        ranges=[TimeSpan(start=10, end=12), TimeSpan(start=20, end=23)],
        captions=Captions(
            words=[
                Word(text="hello", start=10.2, end=10.6),
                Word(text="{world}", start=10.7, end=11.0),
            ],
            style=style,
        ),
        overlays=list(overlays),
        music=music,
        split_screen=split_screen,
    )
    return plan_render(edl, 1920, 1080)


def dialogues(ass: str) -> list[str]:
    return [line for line in ass.splitlines() if line.startswith("Dialogue:")]


def test_bold_highlight_emits_one_event_per_word_with_it_highlighted():
    ass = build_ass(plan())
    events = dialogues(ass)
    assert len(events) == 2
    assert events[0].startswith("Dialogue: 0,0:00:00.20,0:00:00.70,bold,")
    assert events[0].endswith("{\\c&H4DE1FF&}HELLO{\\c&HFFFFFF&} (WORLD)")
    # Braces in the text are escaped; the second word is the highlighted one.
    assert events[1].endswith("HELLO {\\c&H4DE1FF&}(WORLD){\\c&HFFFFFF&}")
    assert "PlayResX: 1080\nPlayResY: 1920" in ass


def test_caption_size_follows_cqmin_and_libass_metrics():
    ass = build_ass(plan())
    bold = next(line for line in ass.splitlines() if line.startswith("Style: bold,"))
    size = float(bold.split(",")[2])
    assert size == round(7 * 1080 / 100 * ASS_SIZE_PER_EM, 1)


def test_clean_captions_are_one_event_per_page_and_overlays_are_positioned():
    overlays = [Overlay(text="Hook", start=0, end=2, x=0.25, y=0.1, style=OverlayStyle.LABEL)]
    events = dialogues(build_ass(plan(CaptionStyle.CLEAN, overlays=overlays)))
    assert events[0].endswith("{\\an2\\pos(540,1747)}hello (world)")
    assert events[1] == "Dialogue: 1,0:00:00.00,0:00:02.00,label,,0,0,0,,{\\an5\\pos(270,192)}Hook"


def test_no_captions_style_renders_only_overlays():
    assert dialogues(build_ass(plan(CaptionStyle.NONE))) == []


def test_srt_uses_output_time():
    assert build_srt(plan()) == "1\n00:00:00,200 --> 00:00:01,300\nhello {world}\n"


def test_command_seeks_each_range_and_ducks_music():
    music = Music(file="abc-beat.mp3", volume=0.2, duck=True)
    args = build_command(
        plan(music=music),
        Path("/v/source.mp4"),
        Path("/m/beat.mp3"),
        Path("/v/x.ass"),
        Path("/fonts"),
        Path("/v/out.mp4"),
    )
    joined = " ".join(args)
    source, beat = Path("/v/source.mp4"), Path("/m/beat.mp3")
    assert f"-ss 10.000 -t 2.000 -i {source} -ss 20.000 -t 3.000 -i {source}" in joined
    assert f"-stream_loop -1 -i {beat}" in joined
    graph = args[args.index("-filter_complex") + 1]
    assert "[0:v:0][0:a:0][1:v:0][1:a:0]concat=n=2:v=1:a=1[cut][voice]" in graph
    assert "crop=608:1080:656:0,scale=1080:1920" in graph
    assert "subtitles=filename='/v/x.ass':fontsdir='/fonts'" in graph
    assert "[2:a:0]atrim=duration=5.000,volume=0.200[music]" in graph
    assert "sidechaincompress" in graph
    assert args[args.index("-map") + 3] == "[mix]"


def test_command_without_music_maps_the_voice():
    args = build_command(plan(), Path("s"), None, Path("a"), Path("f"), Path("o"))
    assert "-stream_loop" not in args
    assert args[args.index("-map") + 3] == "[voice]"


def test_split_screen_crops_both_halves_and_stacks_them():
    args = build_command(plan(split_screen=True), Path("s"), None, Path("a"), Path("f"), Path("o"))
    graph = args[args.index("-filter_complex") + 1]
    assert (
        "[cut]split=2[left][right];"
        "[left]crop=960:854:0:113,scale=1080:960:flags=lanczos[top];"
        "[right]crop=960:854:960:113,scale=1080:960:flags=lanczos[bottom];"
        "[top][bottom]vstack=inputs=2,setsar=1,subtitles=filename='a':fontsdir='f'[video]"
    ) in graph


def test_tracked_crop_is_a_step_function_of_output_time():
    tracked = plan().model_copy(
        update={
            "crop_moves": [
                CropMove(time=0, x=80, y=0),
                CropMove(time=2.5, x=1232, y=0),
                CropMove(time=4, x=80, y=0),
            ]
        }
    )
    args = build_command(tracked, Path("s"), None, Path("a"), Path("f"), Path("o"))
    graph = args[args.index("-filter_complex") + 1]
    assert "crop=608:1080:'80+1152*gte(t,2.500)-1152*gte(t,4.000)':'0'," in graph
    assert graph.count("-i") == 0 and args.count("-i") == 2  # still one input per range


def test_zooms_scale_the_framed_picture_per_frame_and_crop_it_back():
    zoomed = plan().model_copy(
        update={
            "zooms": [
                ZoomCue(start=0, end=1.5, scale=1.12, ramp=1),
                ZoomCue(start=2, end=3, scale=1.3, ramp=0),
            ]
        }
    )
    args = build_command(zoomed, Path("s"), None, Path("a"), Path("f"), Path("o"))
    graph = args[args.index("-filter_complex") + 1]
    factor = (
        "(1+0.1200*gte(t,0.000)*lt(t,1.500)*clip((t-0.000)/1.000,0,1)"
        "+0.3000*gte(t,2.000)*lt(t,3.000))"
    )
    assert (
        f"scale=1080:1920:flags=lanczos,scale=w='2*trunc(1080*{factor}/2)'"
        f":h='2*trunc(1920*{factor}/2)':eval=frame:flags=bicubic"
        f",crop=1080:1920:x='(2*trunc(1080*{factor}/2)-1080)/2'"
        f":y='(2*trunc(1920*{factor}/2)-1920)/2',"
        "setsar=1,subtitles="
    ) in graph  # centred on the frame; captions come after the zoom, so they stay put


def test_no_zooms_no_extra_filters():
    args = build_command(plan(), Path("s"), None, Path("a"), Path("f"), Path("o"))
    assert "eval=frame" not in args[args.index("-filter_complex") + 1]


def test_streamer_mode_overlays_the_facecam_under_the_captions():
    from sectra.domain.models.edl import Facecam

    edl = Edl(
        ranges=[TimeSpan(start=10, end=12)],
        captions=Captions(words=[]),
        facecam=Facecam(x=0.9, y=0.9, scale=4),
    )
    args = build_command(
        plan_render(edl, 1920, 1080), Path("s"), None, Path("a"), Path("f"), Path("o")
    )
    graph = args[args.index("-filter_complex") + 1]
    assert "[cut]split=2[main][cam]" in graph
    assert "[cam]crop=360:270:1548:810,scale=432:324:flags=lanczos,setsar=1[face]" in graph
    assert "[game][face]overlay=605:1553,setsar=1,subtitles=" in graph


def test_filter_paths_survive_windows_drives_and_quotes():
    assert filter_path(PureWindowsPath(r"C:\data\out.ass")) == r"'C\:/data/out.ass'"
    assert filter_path(Path("/it's/a,b.ass")) == r"'/it\'\''s/a,b.ass'"
