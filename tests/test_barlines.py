"""Tests for the comparison of a sheet's bar lines with a score's."""

import numpy as np

from stickler import align, barlines


def _score(meters, beats=None):
    return align.Score(
        beats=np.arange(9) * 0.5 if beats is None else beats,
        notes=[],
        bars=np.arange(len(meters)) * 2.0,
        meters=tuple(meters),
    )


def test_fit_counts_lines_within_the_tolerance_once():
    ref = np.array([10.0, 12.0, 14.0, 16.0])
    found = barlines.fit(ref, [10.03, 12.2, 14.0, 14.02, 16.0], [])
    assert (found.precision, found.recall) == (3 / 5, 3 / 4)
    assert abs(found.f1 - 2 * 0.6 * 0.75 / 1.35) < 1e-9


def test_fit_ignores_lines_outside_the_reference_and_in_excluded_parts():
    ref = np.array([10.0, 12.0, 16.0])
    found = barlines.fit(ref, [2.0, 6.0, 10.0, 12.0, 14.0, 16.0, 18.0], [(13.0, 15.0)])
    assert (found.precision, found.recall) == (1.0, 1.0)


def test_fit_without_lines_or_reference_is_zero():
    assert barlines.fit(np.array([1.0]), [], []).f1 == 0.0
    assert barlines.fit(np.array([]), [1.0], []).f1 == 0.0


def test_the_beat_of_compound_time_is_the_dotted_quarter():
    assert barlines.beat_quarters(_score([(12, 8)] * 3 + [(4, 4)])) == 1.5
    assert barlines.beat_quarters(_score([(4, 4), (7, 8), (4, 4)])) == 1.0
    assert barlines.beat_quarters(_score([])) == 1.0


def test_reference_drops_bar_lines_the_alignment_cannot_place_or_excludes():
    score = _score([(4, 4)] * 4)  # bar lines at 0, 2, 4, 6 s; beats every 0.5 s up to 4 s
    alignment = align.Alignment(
        mapped_times=np.zeros(0),
        excluded=[(11.5, 12.5)],
        quality=None,
        shift=0.0,
        score_beats=score.beats,
        beat_times={i: (10.0 + 0.5 * i, 0) for i in range(9)},
    )
    assert np.allclose(barlines.reference(score, alignment), [10.0, 14.0])


def test_sheet_lines_are_the_layouts_bars_and_count_other_lengths():
    beats = [k * 0.5 for k in range(74)]
    ones = [*range(0, 36, 4), *range(37, 73, 4)]
    lines, other = barlines.sheet_lines(beats, [beats[i] for i in ones])
    assert lines[7:11] == [14.0, 16.0, 18.5, 20.5] and other == 1
    regular, none = barlines.sheet_lines(beats[:17], beats[1:17:4])
    assert regular[:3] == [0.0, 0.5, 2.5] and none == 0  # the pickup is not another length


def test_a_tracker_on_half_or_double_the_beat_is_another_level():
    score = _score([(4, 4)])
    assert barlines.same_beat_level(score, [k * 0.52 for k in range(8)])
    assert not barlines.same_beat_level(score, [k * 0.25 for k in range(8)])
    assert not barlines.same_beat_level(score, [k * 1.0 for k in range(8)])
    assert not barlines.same_beat_level(score, [1.0])
