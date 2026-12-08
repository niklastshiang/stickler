"""The tempo mark (SPEC.md "The tempo mark"): the tempo a song is mostly counted at, where the
beat tracker changes its counting level or loses beats."""

import re

import numpy as np
import pytest

from stickler import notation
from stickler import piano_notation as pn
from stickler.piano import Note

KICK = 36


def grid(*parts: tuple[int, float], start: float = 0.0) -> list[float]:
    """Beats from (number of intervals, their length in seconds), one part after the other."""
    lengths = [length for count, length in parts for _ in range(count)]
    return [start, *(start + np.cumsum(lengths)).tolist()]


def tracked(beats: list[float]) -> list[float]:
    """The beats as Beat This! gives them, in steps of 20 ms."""
    return (np.round(np.array(beats) / 0.02) * 0.02).tolist()


def average(beats: list[float]) -> float:
    return 60 * (len(beats) - 1) / (beats[-1] - beats[0])


def tempo(beats: list[float]) -> float:
    return notation._tempo(np.array(beats))


def marks(musicxml: str) -> tuple[int, int]:
    """The written tempo and the playback tempo."""
    written = re.findall(r"<per-minute>(\d+)</per-minute>", musicxml)
    played = re.findall(r'<sound tempo="(\d+)"/>', musicxml)
    assert len(written) == len(played) == 1
    return int(written[0]), int(played[0])


def drums(beats: list[float], per_bar: int = 4, **options) -> notation.Engraving:
    return notation.engrave([(beats[0], KICK, 100)], beats, beats[:-1:per_bar], **options)


def piano(beats: list[float], per_bar: int = 4, **options) -> notation.Engraving:
    notes = [Note(beats[0], beats[1], 60, 80)]
    return pn.engrave_piano(notes, [], beats, beats[:-1:per_bar], **options)


BEAT = 60 / 140
HALF_IN_THE_MIDDLE = tracked(grid((120, BEAT), (40, 2 * BEAT), (120, BEAT)))
GAPS = tracked(grid((60, BEAT), (1, 7 * BEAT), (60, BEAT), (1, 2 * BEAT), (60, BEAT)))


@pytest.mark.parametrize("bpm", [52, 97, 109, 120, 140, 143, 188, 210])
def test_steady_beats_keep_their_average(bpm):
    beats = tracked(grid((300, 60 / bpm), start=0.34))
    assert tempo(beats) == average(beats)
    assert round(tempo(beats)) == bpm


def test_a_band_that_drifts_keeps_its_average():
    lengths = np.linspace(60 / 110, 60 / 130, 200)
    beats = tracked([0.0, *np.cumsum(lengths).tolist()])
    assert tempo(beats) == average(beats)


def test_a_part_counted_at_half_tempo_does_not_slow_the_mark():
    assert round(average(HALF_IN_THE_MIDDLE)) == 123  # what was written
    assert round(tempo(HALF_IN_THE_MIDDLE)) == 140


def test_a_part_counted_at_double_tempo_does_not_speed_the_mark_up():
    beats = tracked(grid((80, 0.6), (60, 0.3), (80, 0.6)))
    assert round(tempo(beats)) == 100


def test_lost_beats_do_not_slow_the_mark():
    assert round(average(GAPS)) < 140
    assert round(tempo(GAPS)) == 140


@pytest.mark.parametrize(("after", "expected"), [(0.2, 120), (0.1, 122)])
def test_stray_beats_hardly_speed_the_mark_up(after, expected):
    """A stray beat splits an interval. Close to a beat, the longer piece (here 0.4 of 0.5 s) is
    still within a quarter of the median and counts."""
    beats = grid((200, 0.5))
    beats = sorted([*beats, *(t + after for t in beats[10:-1:10])])
    assert round(average(beats)) == 131
    assert round(tempo(beats)) == expected


def test_times_in_steps_of_20_ms_do_not_decide_the_mark():
    """The median interval would say 143 or 136."""
    median = float(np.median(np.diff(HALF_IN_THE_MIDDLE)))
    assert round(60 / median) != 140
    assert tempo(HALF_IN_THE_MIDDLE) == pytest.approx(140, abs=0.3)


def test_as_many_beats_at_half_tempo_as_at_full_give_the_faster_one():
    """The mean of the two middle intervals, 0.75 s, is near neither."""
    assert tempo(grid((10, 0.5), (10, 1.0))) == pytest.approx(120)
    assert tempo(grid((10, 1.0), (10, 0.5))) == pytest.approx(120)


def test_a_song_mostly_counted_at_half_tempo_shows_that():
    assert tempo(grid((10, 0.5), (11, 1.0))) == pytest.approx(60)


@pytest.mark.parametrize("beats", [HALF_IN_THE_MIDDLE, GAPS], ids=["half tempo", "gaps"])
def test_the_drums_and_the_piano_show_one_number(beats):
    for engraving in (drums(beats), piano(beats)):
        assert engraving.tempo == 140
        assert marks(engraving.musicxml) == (140, 140)


def test_the_piano_counts_the_tracked_beats_not_those_it_fills_in():
    """More intervals at half tempo than at full only until the piano's grid fills the gaps."""
    with_gaps = [(3, 0.5), (1, 1.0)] * 12
    beats = grid(*with_gaps, (40, 1.0))
    assert round(tempo(pn.fill_gaps(beats))) == 120
    assert piano(beats).tempo == drums(beats).tempo == 60


@pytest.mark.parametrize("engrave", [drums, piano])
@pytest.mark.parametrize(
    ("correction", "expected"), [("half", 70), ("normal", 140), ("double", 280)]
)
def test_half_and_double_halve_and_double_the_mark(engrave, correction, expected):
    beats, _ = notation.corrected_grid(
        HALF_IN_THE_MIDDLE, HALF_IN_THE_MIDDLE[:-1:4], tempo=correction
    )
    assert engrave(beats).tempo == expected


@pytest.mark.parametrize("engrave", [drums, piano])
def test_compound_time_plays_one_and_a_half_times_the_mark(engrave):
    engraving = engrave(tracked(grid((60, 0.6), (20, 1.2), (60, 0.6))), 2, divided_in=3)
    assert engraving.dotted
    assert marks(engraving.musicxml) == (100, 150)


@pytest.mark.parametrize("engrave", [drums, piano])
def test_a_song_counted_in_eighths_shows_its_dotted_quarters(engrave):
    engraving = engrave(tracked(grid((120, 1 / 3), (30, 2 / 3), (120, 1 / 3))), 6)
    assert engraving.dotted and engraving.meter == (6, 8)
    assert marks(engraving.musicxml) == (60, 90)
