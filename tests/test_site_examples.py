"""One example song per instrument on the website (SPEC.md "Website", "Change 2026-12-08"):
each begins where its instrument shows best, and the page has both alike."""

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"


def _script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


site_clip = _script("site_clip")
site_story = _script("site_story")
SONGS = {"drums": "Saline.mp3", "piano": "Reach The Top.mp3"}


def _data(instrument: str) -> dict:
    return json.loads(site_story.data_file(instrument).read_text(encoding="utf-8"))


def test_an_example_from_the_middle_of_a_song_is_cut_there_with_time_to_spare(tmp_path):
    """Sound and sheet music begin together; the bars after the clip's end help the beat."""
    command = site_clip.cut_command(tmp_path / "Song.mp3", 35.27, tmp_path / "Song.flac")
    assert command[command.index("-ss") + 1] == "35.27"
    assert float(command[command.index("-t") + 1]) >= site_clip.SECONDS * 2
    assert command.index("-ss") < command.index("-i")  # ffmpeg seeks in the song, not the cut
    assert command[-1] == str(tmp_path / "Song.flac")


def test_a_song_from_its_beginning_is_not_cut(tmp_path):
    assert site_clip.example(tmp_path / "Song.mp3", 0.0, tmp_path) == tmp_path / "Song.mp3"


def test_the_first_seconds_piano_notes_are_kept_with_their_ends_inside_the_clip():
    from stickler import piano

    notes = [piano.Note(0.5, 1.25, 60, 80), piano.Note(19.0, 23.0, 64, 80)]
    late = piano.Note(20.0, 21.0, 67, 80)
    assert site_story.first_notes([*notes, late], seconds=20) == [[0.5, 1.25, 60], [19.0, 20, 64]]


def test_each_piano_note_is_a_bar_as_long_as_the_key_is_held_and_as_high_as_its_pitch():
    data = {"seconds": 20, "loudness": [1.0], "notes": [[0.0, 10.0, 48], [10.0, 20.0, 60]]}
    wave = site_story.waveform(data)
    low, high = (
        [float(v) for v in found]
        for found in re.findall(
            r'<rect class="story-hit note" x="([\d.]+)" y="([\d.]+)" width="([\d.]+)"', wave
        )
    )
    assert low[0] == 0 and high[0] == site_story.WIDTH / 2
    assert low[2] == high[2] == site_story.WIDTH / 2
    assert high[1] < low[1]  # the higher note stands higher
    assert "style=" not in wave and 'aria-hidden="true"' in wave


def test_the_ranges_of_one_instrument_do_not_reach_the_others():
    data = {"instrument": "piano", "seconds": 20, "notes": [[10.0, 11.0, 60]], "bars": {"1": []}}
    rules = site_story.ranges(data).splitlines()
    assert [r for r in rules if "nth-of-type" in r] == [
        ".story-piano .story-hit:nth-of-type(1) { animation-range: cover 45% cover 49%; }",
        ".story-piano .story-bar:nth-of-type(1) { animation-range: cover 20% cover 100%; }",
    ]


def test_the_examples_sheet_music_reaches_the_clips_last_bar():
    boxes = {1: (0, 100, 1, 1), 2: (0, 100, 1, 1), 3: (0, 300, 1, 1), 4: (0, 500, 1, 1)}
    downbeats = [0.0, 8.0, 16.0, 24.0]
    assert site_story.systems_until(boxes, downbeats, seconds=20) == 2
    assert site_story.systems_until(boxes, [0.0, 8.0], seconds=20) == 1


@pytest.mark.parametrize("instrument", site_story.INSTRUMENTS)
def test_the_stored_data_is_the_instruments_song(instrument):
    data = _data(instrument)
    assert (data["instrument"], data["song"]) == (instrument, SONGS[instrument])
    played = data["hits"] if instrument == "drums" else data["notes"]
    assert len(played) > 50 and all(0 <= p[0] < 20 for p in played)


@pytest.mark.parametrize("folder", ["", "de/"])
def test_every_instrument_has_its_own_song_to_hear_and_read(folder):
    html = (SITE / folder / "index.html").read_text(encoding="utf-8")
    section = html[html.index('<section id="example"') :]
    section = section[: section.index("</section>")]
    pieces = re.split(r'<\w+[^>]*data-instrument="(\w+)"[^>]*>', section)[1:]
    parts = dict(zip(pieces[::2], pieces[1::2], strict=True))
    assert list(parts) == list(site_story.INSTRUMENTS)
    for instrument, part in parts.items():
        title = Path(SONGS[instrument]).stem
        clip = title.lower().replace(" ", "-")
        assert part.count("<audio controls") == 1
        assert f"media/{clip}.ogg" in part and f"media/{clip}.mp3" in part
        assert title in part and "Shane Ivers" in part and "licenses/by/4.0" in part
        svg = site_story.sheet_file(instrument).read_text(encoding="utf-8")
        width, height = re.search(r'<svg[^>]*width="(\d+)px" height="(\d+)px"', svg).groups()
        assert re.search(
            rf'story/{instrument}-example\.svg" alt="[^"]+" width="{width}" height="{height}"', part
        )


@pytest.mark.parametrize("folder", ["", "de/"])
def test_the_story_shows_every_instruments_song(folder):
    html = (SITE / folder / "index.html").read_text(encoding="utf-8")
    story = html[html.index('<ol class="story">') : html.index('<section id="example"')]
    for instrument, song in SONGS.items():
        assert f"<span>{song.lower().replace(' ', '-')}</span>" in story
        assert story.count(f"story-{instrument}") >= 2  # what it heard, and its sheet music


def test_the_cut_keeps_the_rules_that_draw_staff_lines_and_stems():
    """Verovio's lines have no colour of their own: without its rules they are not drawn."""
    svg = (
        '<svg width="900px" height="2000px" xmlns="http://www.w3.org/2000/svg">'
        "<style>path {stroke:currentColor}</style><style>@font-face { src: url(x); }</style>"
        '<g class="system"/></svg>'
    )
    cut, _bars = site_story.first_systems(svg, {1: (50, 100, 200, 40)}, systems=1)
    assert "stroke:currentColor" in cut and "@font-face" not in cut


@pytest.mark.parametrize("instrument", site_story.INSTRUMENTS)
def test_the_stored_sheet_music_has_its_lines(instrument):
    for file in (site_story.notes_file(instrument), site_story.sheet_file(instrument)):
        svg = file.read_text(encoding="utf-8")
        assert "stroke:currentColor" in svg and "@font-face" not in svg
