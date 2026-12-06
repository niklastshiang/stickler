"""Tests for onset peak picking on frame activations (madmom's NotePeakPicking semantics)."""

import numpy as np
import pytest

from stickler import peaks


def act(n=100, **spikes):
    a = np.zeros(n, dtype=np.float32)
    for frame, value in spikes.items():
        a[int(frame.removeprefix("f"))] = value
    return a


def test_single_peak_above_threshold():
    assert peaks.pick(act(f30=0.9), 0.3, fps=100).tolist() == [0.30]


def test_peak_below_threshold_is_dropped():
    # moving average (10 frames before, 1 after) is subtracted first: 0.33 - 0.33/12 < 0.32
    assert peaks.pick(act(f30=0.33), 0.32).size == 0


def test_close_peaks_are_combined_to_the_stronger():
    a = act(f30=0.6, f32=0.9)  # 2 frames apart = within `combine` (20 ms)
    assert peaks.pick(a, 0.2).tolist() == [0.32]
    a = act(f30=0.6, f40=0.9)
    assert peaks.pick(a, 0.2).tolist() == [0.30, 0.40]


def test_plateau_without_onset_has_no_peak():
    a = np.full(100, 0.8, dtype=np.float32)
    assert peaks.pick(a, 0.2).size == 0


def test_pick_all_maps_columns_to_pitches():
    a = np.stack([act(f10=0.9), act(f50=0.9)], axis=1)
    notes = peaks.pick_all(a, [0.3, 0.3], pitches=[35, 38], fps=100)
    assert notes == [(0.10, 35), (0.50, 38)]
    with pytest.raises(ValueError, match="thresholds"):
        peaks.pick_all(a, [0.3], pitches=[35, 38])


def test_a_column_vector_is_read_as_one_activation_curve():
    column = act(f30=0.9).reshape(-1, 1)
    assert peaks.pick(column, 0.3, fps=100).tolist() == [0.30]
    assert peaks.pick(act(f30=0.9).tolist(), 0.3, fps=100).tolist() == [0.30]


def test_no_frames_give_no_peaks():
    out = peaks.pick(np.zeros(0), 0.3)
    assert out.shape == (0,)


def test_a_peak_exactly_at_the_threshold_is_kept():
    # One spike of 1.0: the moving average subtracts 1/12 of it (float32 arithmetic), so the
    # processed peak is 1 - 1/12. The threshold is that very float32 value: "reaches" keeps it.
    value = np.float32(1.0)
    at_threshold = float(value - value * np.float32(1 / 12))
    assert peaks.pick(act(f30=1.0), at_threshold).tolist() == [0.30]
    assert (
        peaks.pick(act(f30=1.0), float(np.nextafter(np.float32(at_threshold), np.float32(2)))).size
        == 0
    )


def test_activations_are_processed_in_float32_whatever_their_dtype():
    # 0.11 differs between float32 and float64; the threshold is the float32 result.
    a = np.zeros(100)  # float64
    a[30] = 0.11
    value = np.float32(0.11)
    at_threshold = float(value - value * np.float32(1 / 12))
    assert peaks.pick(a, at_threshold).tolist() == [0.30]


def test_at_a_low_frame_rate_peaks_two_frames_apart_stay_apart():
    # fps 10: combine window rounds to 0 frames but is at least 1; averaging window 1 before
    a = act(20, f3=0.8, f5=0.8)
    assert peaks.pick(a, 0.1, fps=10).tolist() == pytest.approx([0.3, 0.5])


def test_of_equal_neighbouring_peaks_the_first_is_kept():
    a = act(f30=0.8, f31=0.8, f60=0.7, f61=0.7)
    assert peaks.pick(a, 0.2).tolist() == [0.30, 0.60]


def test_pick_all_uses_the_given_frame_rate():
    a = np.stack([act(f10=0.9), act(f25=0.9)], axis=1)
    assert peaks.pick_all(a, [0.3, 0.3], pitches=[35, 38], fps=50) == [(0.2, 35), (0.5, 38)]
