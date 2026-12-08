"""scripts/demo.py's options: the README's GIF as before, and for the website the dark style,
the video and the stills (SPEC.md "Website", task 119)."""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("demo", ROOT / "scripts" / "demo.py")
assert _spec and _spec.loader
demo = importlib.util.module_from_spec(_spec)
sys.modules["demo"] = demo
_spec.loader.exec_module(demo)


def test_the_old_call_still_records_the_readme_gif():
    options = demo.parse(["song.mp3"])
    assert options.song == Path("song.mp3").resolve()
    assert options.gif == (ROOT / "docs" / "screenshots" / "overview.gif")
    assert not options.dark and options.video is None and options.stills is None
    assert demo.parse(["song.mp3", "out.gif"]).gif == Path("out.gif").resolve()


def test_the_website_takes_the_dark_style_a_video_and_stills_without_a_gif(tmp_path):
    options = demo.parse(
        ["song.mp3", "--dark", "--no-gif", "--video", str(tmp_path), "--stills", str(tmp_path)]
    )
    assert options.dark and options.gif is None
    assert options.video == options.stills == tmp_path


def test_each_scheme_has_its_own_file_names(tmp_path):
    light = ("overview", "sheet", "corrections", "empty", "analysing", "narrow", "piano")
    assert demo.names(dark=False) == demo.Names(*light)
    assert demo.names(dark=True) == demo.Names(*(name + "-dark" for name in light))


def test_the_video_is_h264_without_sound_and_starts_at_once(tmp_path):
    command = demo.video_command(tmp_path, tmp_path / "overview.mp4")
    assert demo.video_command(tmp_path, tmp_path / "overview.webm") != command
    assert command[0] == "ffmpeg"
    joined = " ".join(command)
    for part in ("-c:v libx264", "-pix_fmt yuv420p", "-an", "-movflags +faststart"):
        assert part in joined
    assert command[-1] == str(tmp_path / "overview.mp4")


def test_a_picture_becomes_webp(tmp_path):
    command = demo.webp_command(tmp_path / "sheet.png")
    assert "-c:v" in command and "libwebp" in command
    assert command[-1] == str(tmp_path / "sheet.webp")


def test_the_video_is_also_av1_for_browsers_without_h264(tmp_path):
    joined = " ".join(demo.video_command(tmp_path, tmp_path / "overview.webm"))
    for part in ("-c:v libsvtav1", "-pix_fmt yuv420p", "-an"):
        assert part in joined
    assert joined.endswith("overview.webm")


def test_the_piano_follows_when_its_results_are_given(tmp_path):
    assert demo.parse(["song.mp3"]).piano is None  # its separation alone takes ten minutes
    assert demo.parse(["song.mp3"]).start == 0.0
    options = demo.parse(["song.mp3", "--piano", str(tmp_path), "--start", "35.3"])
    assert options.piano == tmp_path and options.start == 35.3


def test_only_the_pianos_results_are_taken_along(tmp_path):
    """The drums and the beat are analysed in the recording, so theirs stay behind."""
    cache, private = tmp_path / "cache", tmp_path / "private"
    files = [cache / "roformer_piano" / "a1" / "piano.wav", cache / "transkun" / "b2" / "notes.mid"]
    for file in [*files, cache / "adtof" / "c3" / "hits.mid"]:
        file.parent.mkdir(parents=True)
        file.write_text(file.name)
        (file.parent / "meta.json").write_text("{}")
    demo.take_along(files, cache, private)
    assert sorted(p.name for p in private.iterdir()) == ["roformer_piano", "transkun"]
    assert (private / "transkun" / "b2" / "notes.mid").read_text() == "notes.mid"
    assert (private / "roformer_piano" / "a1" / "meta.json").exists()
