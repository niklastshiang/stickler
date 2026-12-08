"""One beat level per song: parts tracked at half or double tempo are brought to the song's."""

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from stickler import beat_level, notation


def song(*parts, start=0.0):
    """Beat times from (number of intervals, seconds) parts."""
    intervals = [seconds for count, seconds in parts for _ in range(count)]
    return [float(t) for t in start + np.concatenate([[0.0], np.cumsum(intervals)])]


def one_level(beats, downbeats):
    return beat_level.one_level(beats, downbeats)[0]


def same(beats, expected):
    assert beats == pytest.approx(expected, abs=1e-9)


STEADY = song((64, 0.5))


def test_steady_beats_come_back_as_they_are():
    assert one_level(STEADY, STEADY[::4]) == STEADY


@pytest.mark.parametrize("before, after", [(0, 48), (24, 24), (48, 0)])
def test_a_part_at_half_tempo_gets_the_beats_between(before, after):
    tracked = song((before, 0.5), (8, 1.0), (after, 0.5))
    same(one_level(tracked, tracked[::4]), song((before + 16 + after, 0.5)))


@pytest.mark.parametrize("before, after", [(0, 48), (24, 24), (48, 0)])
def test_a_part_at_double_tempo_loses_every_second_beat(before, after):
    tracked = song((before, 0.5), (32, 0.25), (after, 0.5))
    same(one_level(tracked, tracked[::4]), song((before + 16 + after, 0.5)))


def test_the_level_is_the_one_that_covers_the_most_time_not_the_most_beats():
    tracked = song((40, 0.25), (30, 0.5))  # 10 s at 240, 15 s at 120
    same(one_level(tracked, tracked[::4]), song((50, 0.5)))
    tracked = song((80, 0.25), (30, 0.5))  # 20 s at 240, 15 s at 120
    same(one_level(tracked, tracked[::4]), song((140, 0.25)))


def test_seven_beats_at_another_level_are_too_few_and_eight_are_enough():
    short = song((24, 0.5), (14, 0.25), (24, 0.5))
    assert one_level(short, short[::4]) == short
    enough = song((24, 0.5), (16, 0.25), (24, 0.5))
    same(one_level(enough, enough[::4]), song((56, 0.5)))


@pytest.mark.parametrize("ratio", [1.5, 1.75, 2.3, 1 / 1.5, 1 / 1.75, 1 / 2.3])
def test_a_change_of_tempo_that_is_not_two_to_one_stays(ratio):
    tracked = song((60, 0.5), (20, 0.5 * ratio))
    assert one_level(tracked, tracked[::4]) == tracked


@pytest.mark.parametrize("seconds", [0.95, 1.05])
def test_a_part_at_half_tempo_may_be_a_little_faster_or_slower(seconds):
    tracked = song((60, 0.5), (10, seconds))
    same(one_level(tracked, tracked[::4]), song((60, 0.5), (20, seconds / 2)))


@pytest.mark.parametrize("odd", [(1, 1.0), (2, 0.25), (1, 6.0)], ids=["lost", "stray", "pause"])
def test_a_lost_beat_a_stray_one_and_a_pause_stay(odd):
    tracked = song((30, 0.5), odd, (30, 0.5))
    assert one_level(tracked, tracked[::4]) == tracked


def test_a_drifting_tempo_stays():
    tracked = [float(t) for t in np.cumsum(np.linspace(0.45, 0.6, 200))]
    assert one_level(tracked, tracked[::4]) == tracked


def test_a_pause_inside_a_part_is_not_divided():
    tracked = song((40, 0.5), (10, 1.0), (1, 5.0), (10, 1.0), (40, 0.5))
    expected = song((40, 0.5), (20, 0.5), (1, 5.0), (20, 0.5), (40, 0.5))
    same(one_level(tracked, tracked[::4]), expected)


def test_at_the_start_the_beats_with_the_downbeats_stay():
    tracked = song((33, 0.25), (48, 0.5))  # one fast beat before the first "one"
    kept = one_level(tracked, tracked[1:34:4] + tracked[37::4])
    same(kept, song((65, 0.5), start=-0.25))  # a beat before it, so no note is lost


def test_no_note_is_lost_at_the_end_of_the_song():
    tracked = song((48, 0.5), (33, 0.25))  # the last beat is one between two
    kept = one_level(tracked, tracked[::4])
    same(kept, song((65, 0.5)))
    assert kept[-1] >= tracked[-1]


def test_an_odd_part_goes_on_with_the_beats_after_it():
    tracked = song((24, 0.5), (33, 0.25), (24, 0.5))
    same(one_level(tracked, tracked[::4]), song((40, 0.5), (1, 0.75), (23, 0.5)))


def test_without_downbeats_the_first_beat_counts():
    tracked = song((32, 0.25), (48, 0.5))
    same(one_level(tracked, []), song((64, 0.5)))


@pytest.mark.parametrize("beats", [[], [1.0], [1.0, 1.5], [1.0, 1.5, 2.5]])
def test_a_few_beats_have_no_level(beats):
    assert one_level(beats, beats[:1]) == beats


def test_beats_at_the_same_moment_change_nothing():
    tracked = [*STEADY[:10], STEADY[9], *STEADY[10:]]
    assert one_level(tracked, STEADY[::4]) == tracked


# --- what the review of 2026-12-08 found ------------------------------------------------------


@pytest.mark.parametrize("parts", [[(60, 0.5), (60, 0.25)], [(60, 0.25), (60, 0.5)]])
def test_as_many_beats_at_both_levels_are_still_two_levels(parts):
    tracked = song(*parts)
    same(one_level(tracked, tracked[::4]), song((90, 0.5)))


def test_a_tempo_between_the_levels_does_not_hide_them():
    tracked = song((60, 0.5), (10, 0.36), (60, 0.25))
    same(one_level(tracked, tracked[::4]), song((60, 0.5), (10, 0.36), (30, 0.5)))


@pytest.mark.parametrize("before", [24, 25])
def test_a_part_in_the_middle_goes_on_from_the_beat_before_it(before):
    tracked = song((before, 0.5), (32, 0.25), (24, 0.5))
    for first in range(4):
        same(one_level(tracked, tracked[first::4]), song((before + 16 + 24, 0.5)))


def test_one_stray_downbeat_at_the_start_does_not_choose_the_beats():
    tracked = song((32, 0.25), (48, 0.5))
    same(one_level(tracked, [tracked[1], *tracked[4:33:4], *tracked[36::4]]), song((64, 0.5)))


@pytest.mark.parametrize("seconds", [0.235, 0.265])
def test_a_part_at_double_tempo_may_be_a_little_faster_or_slower(seconds):
    tracked = song((60, 0.5), (32, seconds))
    same(one_level(tracked, tracked[::4]), song((60, 0.5), (16, 2 * seconds)))


def test_a_lost_and_a_stray_beat_do_not_end_a_part():
    tracked = song((60, 0.5), (3, 1.0), (1, 2.0), (2, 0.5), (3, 1.0), (60, 0.5))
    expected = song((60, 0.5), (6, 0.5), (1, 2.0), (2, 0.5), (6, 0.5), (60, 0.5))
    same(one_level(tracked, tracked[::4]), expected)


def test_a_pause_does_not_make_a_part_long_enough():
    tracked = song((40, 0.5), (4, 0.25), (1, 4.0), (4, 0.25), (40, 0.5))
    assert one_level(tracked, tracked[::4]) == tracked


@pytest.mark.parametrize("last", [1.0, 0.25], ids=["slower", "faster"])
def test_a_song_that_slows_down_or_speeds_up_to_the_other_level_stays(last):
    tracked = [0.0, *(float(t) for t in np.cumsum([0.5] * 150 + list(np.linspace(0.5, last, 40))))]
    assert one_level(tracked, tracked[::4]) == tracked


def test_the_bars_keep_their_length_where_every_second_beat_goes():
    """At double tempo the tracker's downbeats are half a bar apart: with more of them than of the
    song's, the whole song became 2/4."""
    tracked = song((60, 0.5), (160, 0.25), (60, 0.5))
    beats, downbeats = beat_level.one_level(tracked, tracked[::4])
    same(downbeats, [2.0 * k for k in range(51)])
    assert notation.time_signature(beats, downbeats) == (4, 4)


def test_at_the_start_the_bars_are_counted_back_from_the_first_one_after_the_part():
    tracked = song((36, 0.25), (80, 0.5))  # 4.5 bars at double tempo, then bars from 9 s on
    _, downbeats = beat_level.one_level(tracked, tracked[::4])
    same(downbeats, [1.0 + 2.0 * k for k in range(25)])


def test_downbeats_a_whole_bar_apart_stay_where_every_second_beat_goes():
    tracked = song((60, 0.5), (64, 0.25), (60, 0.5))
    ones = [2.0 * k for k in range(39)]
    assert beat_level.one_level(tracked, ones)[1] == ones


def test_the_bar_is_the_one_of_the_parts_at_the_song_s_level():
    """A salsa counted in two at 120 and in four at 240: the bars are equally long already."""
    tracked = song((60, 0.5), (116, 0.25))
    ones = [*tracked[:40:2], *tracked[60::4]]  # of all gaps, most are of four
    beats, downbeats = beat_level.one_level(tracked, ones)
    assert downbeats == ones
    assert notation.time_signature(tracked, ones) == (4, 4)
    assert notation.time_signature(beats, downbeats) == (2, 4)


def test_other_parts_keep_their_downbeats():
    tracked = song((60, 0.5), (16, 1.0), (60, 0.5))
    ones = [*tracked[::4], 11.0]
    assert beat_level.one_level(tracked, sorted(ones))[1] == sorted(ones)


LENGTHS = st.sampled_from([0.25, 0.5, 1.0, 0.75, 0.4, 3.0])
PARTS = st.lists(st.tuples(st.integers(1, 40), LENGTHS), min_size=1, max_size=6)


@given(PARTS)
def test_the_beats_still_rise_and_reach_as_far_as_before(parts):
    tracked = song(*parts)
    levelled, downbeats = beat_level.one_level(tracked, tracked[::4])
    assert set(downbeats) <= set(tracked[::4])
    assert all(a < b for a, b in zip(levelled, levelled[1:], strict=False))
    assert levelled[0] <= tracked[0] and levelled[-1] >= tracked[-1]
