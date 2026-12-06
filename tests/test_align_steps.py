"""Tests for the single steps of the time alignment (stickler.align), each on its own.

tests/test_align.py checks the whole alignment on synthetic songs; here each step gets inputs
small enough to know the exact answer, and properties (hypothesis) where a step has one.
"""

import itertools

import mido
import numpy as np
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st
from hypothesis.extra.numpy import arrays

from stickler import align

KICK, SNARE, HAT = 36, 38, 42
HOP = 0.01


# --- small helpers -----------------------------------------------------------------------------


def test_intervals_that_touch_are_merged_and_others_are_not():
    assert align._merge([(1.0, 2.0), (0.0, 1.0)]) == [(0.0, 2.0)]
    assert align._merge([(0.0, 1.0), (1.5, 2.0)]) == [(0.0, 1.0), (1.5, 2.0)]


@given(
    st.lists(
        st.tuples(st.floats(0, 100), st.floats(0, 10)).map(lambda p: (p[0], p[0] + p[1])),
        max_size=12,
    )
)
def test_merged_intervals_are_sorted_apart_and_cover_the_same(intervals):
    out = align._merge(intervals)
    assert all(b0 + 1e-6 < a1 for (_, b0), (a1, _) in itertools.pairwise(out))
    for a, b in intervals:
        assert any(lo <= a and b <= hi for lo, hi in out)
    for lo, hi in out:
        assert any(lo == a for a, _ in intervals) and any(hi == b for _, b in intervals)


def test_an_interval_holds_its_start_but_not_its_end():
    mask = align._inside(np.array([0.5, 1.0, 1.5, 2.0, 3.5]), [(1.0, 2.0), (3.0, 4.0)])
    assert mask.tolist() == [False, True, True, False, True]


def test_a_fraction_of_nothing_is_zero():
    assert align._fraction(1, 4) == 0.25
    assert align._fraction(0, 0) == 0.0
    assert align._fraction(3, 0) == 0.0


def test_evaluated_seconds_run_from_the_first_to_the_last_note_without_the_excluded():
    assert align._evaluated_seconds(np.array([4.0]), []) == 0.0
    assert align._evaluated_seconds(np.array([1.0, 3.0]), []) == 2.0
    ref = np.array([1.0, 2.0, 9.0, 11.0])
    # excluded parts count only where they overlap the span from 1 to 11
    assert align._evaluated_seconds(ref, [(0.0, 2.0), (5.0, 6.0), (10.0, 20.0)]) == 7.0


# --- reading the score -------------------------------------------------------------------------


def _save(tmp_path, *tracks, ticks=480):
    mid = mido.MidiFile(ticks_per_beat=ticks)
    for messages in tracks:
        track = mido.MidiTrack()
        track.extend(messages)
        mid.tracks.append(track)
    path = tmp_path / "s.mid"
    mid.save(path)
    return path


def test_a_score_without_a_tempo_runs_at_120_bpm(tmp_path):
    path = _save(
        tmp_path,
        [
            mido.Message("note_on", channel=9, note=KICK, velocity=100, time=480),
            mido.Message("note_off", channel=9, note=KICK, velocity=0, time=960),
        ],
    )
    score = align.read_score(path)
    assert score.notes == [(0.5, KICK)]
    # one beat beyond the last tick (1440 ticks = 3 quarters)
    assert np.allclose(score.beats, [0.0, 0.5, 1.0, 1.5, 2.0])


def test_only_sounding_drum_notes_count(tmp_path):
    path = _save(
        tmp_path,
        [
            mido.Message("note_on", channel=9, note=KICK, velocity=1, time=0),
            mido.Message("note_on", channel=9, note=KICK, velocity=0, time=240),  # a note-off
            mido.Message("note_on", channel=0, note=60, velocity=90, time=0),  # not a drum
            mido.Message("note_on", channel=9, note=SNARE, velocity=90, time=240),
        ],
    )
    assert align.read_score(path).notes == [(0.0, KICK), (0.5, SNARE)]


def test_the_same_time_signature_in_every_track_makes_one_bar_line(tmp_path):
    def track():
        return [mido.MetaMessage("time_signature", numerator=3, denominator=4, time=0)]

    notes = [
        mido.Message("note_on", channel=9, note=KICK, velocity=100, time=0),
        mido.Message("note_off", channel=9, note=KICK, velocity=0, time=6 * 480),
    ]
    score = align.read_score(_save(tmp_path, track(), track() + notes))
    assert np.allclose(score.bars, [0.0, 1.5])
    assert score.meters == ((3, 4), (3, 4))


def test_bars_before_the_first_time_signature_are_in_four_four(tmp_path):
    path = _save(
        tmp_path,
        [
            mido.MetaMessage("time_signature", numerator=3, denominator=4, time=8 * 480),
            mido.Message("note_on", channel=9, note=KICK, velocity=100, time=0),
            mido.Message("note_off", channel=9, note=KICK, velocity=0, time=6 * 480),
        ],
    )
    score = align.read_score(path)
    assert np.allclose(score.bars, [0.0, 2.0, 4.0, 5.5])
    assert score.meters == ((4, 4), (4, 4), (3, 4), (3, 4))


def test_a_time_signature_on_the_last_tick_still_opens_a_bar(tmp_path):
    path = _save(
        tmp_path,
        [
            mido.Message("note_on", channel=9, note=KICK, velocity=100, time=0),
            mido.Message("note_off", channel=9, note=KICK, velocity=0, time=8 * 480),
            mido.MetaMessage("time_signature", numerator=3, denominator=4, time=0),
        ],
    )
    score = align.read_score(path)
    assert np.allclose(score.bars, [0.0, 2.0, 4.0])
    assert score.meters[-1] == (3, 4)


# --- beat level of the audio beats -------------------------------------------------------------


def _flux_with(times_by_band, duration):
    """Band flux (kick, snare, cymbals) with an impulse at each given time."""
    t = np.arange(0, duration, HOP)
    flux = np.zeros((len(t), 3))
    for band, times in times_by_band.items():
        for time in times:
            flux[int(round(time / HOP)), band] = 1.0
    return t, flux


def test_too_few_beats_are_left_as_they_are():
    beats = np.array([0.0, 0.3])
    assert align._normalize_beats(beats, 0.5, np.arange(100) * HOP, np.zeros((100, 3))) is beats


def test_three_eighths_are_brought_to_quarters():
    out = align._normalize_beats(
        np.array([0.0, 0.25, 0.5]), 0.5, np.arange(100) * HOP, np.zeros((100, 3))
    )
    assert np.allclose(out, [0.0, 0.5])


def test_eighths_at_the_start_keep_the_ones_where_kick_and_snare_play():
    """Beat This! starts on eighths; the quarters are the beats with kick and snare, here the
    second, fourth … eighth. The hi-hat plays on the others and does not decide."""
    eighths = 3.0 + np.arange(24) * 0.25
    times, flux = _flux_with(
        {0: eighths[1::4], 1: eighths[3::4], 2: np.repeat(eighths[0::2], 1)}, 10.0
    )
    flux[:, 2] *= 3.0
    out = align._normalize_beats(eighths, 0.5, times, flux)
    assert np.allclose(out, eighths[1::2])


def test_eighths_at_the_start_on_the_quarter_are_kept_from_the_first():
    eighths = 3.0 + np.arange(24) * 0.25
    times, flux = _flux_with({0: eighths[0::4], 1: eighths[2::4]}, 10.0)
    out = align._normalize_beats(eighths, 0.5, times, flux)
    assert np.allclose(out, eighths[0::2])


def test_quarters_are_kept_from_the_first_even_with_the_kick_on_the_second():
    quarters = 3.0 + np.arange(16) * 0.5
    times, flux = _flux_with({0: quarters[1::2]}, 12.0)
    out = align._normalize_beats(quarters, 0.5, times, flux)
    assert np.allclose(out, quarters)


def test_a_dropout_of_three_quarters_is_filled_evenly():
    beats = np.array([0.0, 0.5, 1.0, 1.5, 3.0, 3.5])
    out = align._normalize_beats(beats, 0.5, np.arange(400) * HOP, np.zeros((400, 3)))
    assert np.allclose(out, [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5])


def test_a_ritardando_is_followed_without_inserted_beats():
    """The tempo slows from 0.5 to 0.9 s per beat: the running tempo follows it, so no beat is
    taken for a dropout although the last ones are 1.8 score quarters apart."""
    gaps = np.linspace(0.5, 0.9, 30)
    beats = np.concatenate([[0.0], np.cumsum(gaps)])
    out = align._normalize_beats(beats, 0.5, np.arange(2500) * HOP, np.zeros((2500, 3)))
    assert np.allclose(out, beats)


@settings(max_examples=60)
@given(
    gaps=st.lists(st.floats(0.05, 2.0), min_size=2, max_size=40),
    quarter=st.floats(0.25, 1.0),
)
def test_normalized_beats_rise_and_stay_within_the_audio_beats(gaps, quarter):
    beats = np.concatenate([[1.0], 1.0 + np.cumsum(gaps)])
    out = align._normalize_beats(beats, quarter, np.arange(10) * 10.0, np.zeros((10, 3)))
    assert np.all(np.diff(out) > 0)
    assert beats[0] <= out[0] and out[-1] <= beats[-1]


@given(gap=st.floats(0.75, 1.35), n=st.integers(3, 30))
def test_beats_on_quarter_level_stay_as_they_are(gap, n):
    beats = 2.0 + np.arange(n) * gap * 0.5
    out = align._normalize_beats(beats, 0.5, np.arange(10) * 10.0, np.zeros((10, 3)))
    assert np.allclose(out, beats)


# --- rhythm patterns ---------------------------------------------------------------------------


def test_note_pattern_has_a_row_per_beat_and_a_slot_per_sixteenth():
    beats = np.array([0.0, 1.0, 2.0, 3.0])
    notes = [(0.0, KICK), (0.25, KICK), (1.5, SNARE), (1.5, SNARE), (2.75, HAT)]
    feats = align._score_features(notes, beats)
    expected = np.zeros((3, 12))
    expected[0, [0, 1]] = 1.0
    expected[1, 4 + 2] = 1.0
    expected[2, 8 + 3] = 1.0
    assert np.array_equal(feats, expected)


def test_a_note_just_before_a_beat_counts_for_that_beat():
    beats = np.array([0.0, 1.0, 2.0, 3.0])
    feats = align._score_features([(0.95, KICK), (2.95, SNARE)], beats)
    expected = np.zeros((3, 12))
    expected[1, 0] = 1.0  # the snare just before the last beat belongs to no row
    assert np.array_equal(feats, expected)


def test_notes_beyond_the_last_beat_are_left_out():
    beats = np.array([0.0, 1.0, 2.0, 3.0])
    assert not align._score_features([(3.2, KICK), (7.0, SNARE)], beats).any()


def test_audio_pattern_normalises_each_band_on_its_own():
    """Six loud kicks would set a common scale of 10; each band has its own instead. The 99.5th
    percentile of 300 frames lies within the loudest two hits of a band."""
    kicks = [0.0, 0.25, 1.0, 1.25, 2.0, 2.25]
    times, flux = _flux_with({0: kicks, 1: [0.5, 1.5], 2: [2.5, 2.75]}, 3.0)
    flux[:, 0] *= 10.0
    flux[:, 1] *= 0.5  # a band that never reaches 1 is still brought to 1
    feats = align._audio_features(np.array([0.0, 1.0, 2.0, 3.0]), times, flux)
    expected = np.zeros((3, 12))
    expected[:, [0, 1]] = 1.0
    expected[[0, 1], 4 + 2] = 1.0
    expected[2, [8 + 2, 8 + 3]] = 1.0
    assert np.array_equal(feats, expected)


def test_a_silent_band_gives_zeros_and_no_error():
    times, flux = _flux_with({0: [0.0]}, 2.0)
    feats = align._audio_features(np.array([0.0, 1.0, 2.0]), times, flux)
    assert np.isfinite(feats).all() and not feats[:, 4:].any()


def test_a_slot_narrower_than_a_frame_reads_the_frame_it_starts_in():
    """Beats 20 ms apart: a sixteenth is 5 ms, half a flux frame."""
    times, flux = _flux_with({0: [0.01]}, 0.1)
    feats = align._audio_features(np.array([0.0, 0.02]), times, flux)
    assert feats[0, :4].tolist() == [0.0, 1.0, 1.0, 0.0]


def test_beats_past_the_end_of_the_flux_have_no_pattern():
    times, flux = _flux_with({0: [0.0, 0.5]}, 1.0)
    feats = align._audio_features(np.array([0.0, 1.0, 2.0, 3.0]), times, flux)
    assert feats[0].any() and not feats[1:].any()


@given(
    arrays(np.float64, st.tuples(st.integers(1, 60), st.just(3)), elements=st.floats(-5, 50)),
    st.lists(st.floats(0.01, 0.2), min_size=1, max_size=6),
)
def test_audio_pattern_lies_between_zero_and_one(flux, gaps):
    beats = np.concatenate([[0.0], np.cumsum(gaps)])
    feats = align._audio_features(beats, np.arange(len(flux)) * HOP, flux)
    assert feats.shape == (len(beats) - 1, 12)
    assert ((feats >= 0.0) & (feats <= 1.0)).all()


# --- cost and path -----------------------------------------------------------------------------


def _unit(k, scale=1.0):
    v = np.zeros(12)
    v[k] = scale
    return v


def test_cost_compares_patterns_by_their_direction():
    fs = np.array([_unit(0, 0.5), _unit(0, 2.0)])
    fa = np.array([_unit(0, 0.5), _unit(1, 0.5), _unit(0, 0.5) + _unit(1, 0.5)])
    cost = align._cost(fs, fa)
    assert cost == pytest.approx(np.array([[0.0, 1.0, 1 - 2**-0.5]] * 2))


def test_an_empty_note_beat_costs_little_against_playing_and_nothing_against_silence():
    fs = np.array([np.zeros(12), _unit(0)])
    fa = np.array([_unit(0, 1.0), _unit(0, align.ACTIVE), _unit(0, 0.2), np.zeros(12)])
    cost = align._cost(fs, fa)
    assert cost[0].tolist() == [align.EMPTY_SCORE_COST, align.EMPTY_SCORE_COST, 0.0, 0.0]
    assert cost[1, :3] == pytest.approx([0.0, 0.0, 0.0])


def _path_cost(cost, pairs):
    """The cost the DTW gives a set of pairs: what it pays before, between and after them."""
    n, m = cost.shape
    opened, extend, edge = align.GAP_OPEN, align.GAP_EXTEND, align.EDGE_SKIP

    def gap(k):
        return opened + k * extend if k else 0.0

    if not pairs:
        return min((n + m) * edge, n * edge + gap(m), m * edge + gap(n))
    (i0, j0), (i1, j1) = pairs[0], pairs[-1]
    lead = (
        i0 * edge + j0 * edge if not (i0 and j0) else min(i0 * edge + gap(j0), j0 * edge + gap(i0))
    )
    a, b = n - 1 - i1, m - 1 - j1
    trail = min(gap(a) + b * edge, gap(b) + a * edge, gap(a) + gap(b))
    inner = sum(gap(i - pi - 1) + gap(j - pj - 1) for (pi, pj), (i, j) in itertools.pairwise(pairs))
    return lead + inner + trail + sum(cost[i, j] for i, j in pairs)


def _cheapest(cost):
    n, m = cost.shape
    best = _path_cost(cost, [])
    for k in range(1, min(n, m) + 1):
        for rows in itertools.combinations(range(n), k):
            for cols in itertools.combinations(range(m), k):
                best = min(best, _path_cost(cost, list(zip(rows, cols, strict=True))))
    return best


def _costs(n, m, cheap):
    cost = np.full((n, m), 4.0)
    for i, j in cheap:
        cost[i, j] = 0.0
    return cost


# Costs from a few levels, high ones included, so that gaps on either side (and both) are
# sometimes cheaper than the diagonal.
@settings(max_examples=300)
@given(
    arrays(
        np.float64,
        st.tuples(st.integers(1, 5), st.integers(1, 5)),
        elements=st.sampled_from([0.0, 0.3, 1.0, 2.0, 4.0]),
    )
)
# Paths through both gap states, which random costs reach seldom: one note beat and two audio
# beats before the first pair, a gap on both sides between pairs, and after the last one.
@example(_costs(3, 4, [(1, 2), (2, 3)]))
@example(_costs(3, 3, [(0, 0), (2, 2)]))
@example(_costs(4, 4, [(0, 0), (1, 1)]))
def test_dtw_finds_the_cheapest_pairing(cost):
    pairs = align._dtw(cost)
    assert all(i < i2 and j < j2 for (i, j), (i2, j2) in itertools.pairwise(pairs))
    assert _path_cost(cost, pairs) == pytest.approx(_cheapest(cost))


def test_dtw_pairs_the_diagonal_of_a_perfect_match():
    cost = 1.0 - np.eye(6)
    assert align._dtw(cost) == [(k, k) for k in range(6)]


def test_dtw_skips_audio_beats_the_notes_do_not_have():
    cost = np.ones((6, 8))
    for i in range(6):
        cost[i, i if i < 3 else i + 2] = 0.0
    assert align._dtw(cost) == [(0, 0), (1, 1), (2, 2), (3, 5), (4, 6), (5, 7)]


def test_dtw_skips_note_beats_the_audio_does_not_have():
    cost = np.ones((8, 6))
    for j in range(6):
        cost[j if j < 3 else j + 2, j] = 0.0
    assert align._dtw(cost) == [(0, 0), (1, 1), (2, 2), (5, 3), (6, 4), (7, 5)]


# --- smoothing and lookup ----------------------------------------------------------------------


def test_beats_quantised_by_the_tracker_are_smoothed_onto_a_line():
    sb = np.arange(17) * 0.5
    true = 3.0 + 1.1 * sb
    ab = true + np.where(np.arange(17) % 2, 0.01, -0.01)
    mapping = align._smoothed_runs([(k, k) for k in range(16)], sb, ab)
    assert sorted(mapping) == list(range(17))
    assert all(section == 0 for _, section in mapping.values())
    assert max(abs(mapping[k][0] - true[k]) for k in range(17)) < 0.005


def test_a_pause_splits_the_smoothing_so_both_sides_stay_straight():
    sb = np.arange(17) * 0.5
    ab = 3.0 + sb + np.where(np.arange(17) >= 9, 0.3, 0.0)  # 0.3 s pause before beat 9
    mapping = align._smoothed_runs([(k, k) for k in range(16)], sb, ab)
    assert max(abs(mapping[k][0] - ab[k]) for k in range(17)) < 1e-9


def test_a_pause_before_the_last_beat_leaves_it_on_its_own():
    sb = np.arange(9) * 0.5
    ab = 3.0 + sb + np.where(np.arange(9) == 8, 0.3, 0.0)
    mapping = align._smoothed_runs([(k, k) for k in range(8)], sb, ab)
    assert mapping[8] == (ab[8], 0)


def test_paired_beats_with_a_gap_make_two_sections():
    sb = np.arange(10) * 0.5
    ab = 3.0 + np.arange(12) * 0.5
    mapping = align._smoothed_runs([(0, 0), (1, 1), (2, 2), (5, 7), (6, 8)], sb, ab)
    assert {k: s for k, (_, s) in mapping.items()} == {0: 0, 1: 0, 2: 0, 3: 0, 5: 1, 6: 1, 7: 1}


def _alignment(beat_times, shift=0.0):
    quality = align.Quality(1.0, 1.0, 1.0, 200.0, 0.0)
    return align.Alignment(
        mapped_times=np.zeros(0),
        excluded=[],
        quality=quality,
        shift=shift,
        score_beats=np.array([0.0, 2.0, 4.0, 6.0]),
        beat_times=beat_times,
    )


def test_a_score_time_is_laid_between_its_paired_beats_with_the_shift():
    result = _alignment({0: (10.0, 0), 1: (12.0, 0), 2: (15.0, 0)}, shift=0.5)
    assert result.audio_time(1.0) == pytest.approx(11.5)
    assert result.audio_time(3.0) == pytest.approx(14.0)
    assert result.audio_time(2.0) == pytest.approx(12.5)
    assert result.audio_time(4.0) == pytest.approx(15.5)  # the last paired beat
    assert np.isnan(result.audio_time(5.0))


def test_a_score_time_between_two_sections_has_no_audio_time():
    result = _alignment({0: (10.0, 0), 1: (12.0, 0), 2: (20.0, 1), 3: (22.0, 1)})
    assert np.isnan(result.audio_time(3.0))
    assert result.audio_time(4.0) == pytest.approx(20.0)
    assert result.audio_time(5.0) == pytest.approx(21.0)
