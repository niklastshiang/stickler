"""One beat level per song: parts tracked at half or double tempo are brought to the song's."""

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from stickler.beat_level import one_level


def song(*parts, start=0.0):
    """Beat times from (number of intervals, seconds) parts."""
    intervals = [seconds for count, seconds in parts for _ in range(count)]
    return [float(t) for t in start + np.concatenate([[0.0], np.cumsum(intervals)])]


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


LENGTHS = st.sampled_from([0.25, 0.5, 1.0, 0.75, 0.4, 3.0])
PARTS = st.lists(st.tuples(st.integers(1, 40), LENGTHS), min_size=1, max_size=6)


@given(PARTS)
def test_the_beats_still_rise_and_reach_as_far_as_before(parts):
    tracked = song(*parts)
    levelled = one_level(tracked, tracked[::4])
    assert all(a < b for a, b in zip(levelled, levelled[1:], strict=False))
    assert levelled[0] <= tracked[0] and levelled[-1] >= tracked[-1]
