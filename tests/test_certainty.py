"""Tests for the uncertain hits (SPEC.md "Play without your instrument, and uncertain notes")."""

import numpy as np

from stickler import certainty

KICK, SNARE, TOM, HAT, CYMBAL = 35, 38, 47, 42, 49
LABELS = [KICK, SNARE, TOM, HAT, CYMBAL]


def activations(peaks, frames=300):
    """[frames, 5] with the given (seconds, pitch, value) peaks, at 100 frames per second."""
    a = np.zeros((frames, 5), dtype=np.float32)
    for seconds, pitch, value in peaks:
        a[round(seconds * 100), LABELS.index(pitch)] = value
    return a


def test_a_hit_below_its_classs_limit_is_uncertain():
    peaks = [(0.5, KICK, 0.59), (1.0, KICK, 0.6), (1.5, SNARE, 0.3), (2.0, HAT, 0.9)]
    hits = [(t, p, 100) for t, p, _ in peaks]
    found = certainty.uncertain(hits, activations(peaks), 100, LABELS)
    assert found == {(0.5, KICK), (1.5, SNARE)}


def test_the_limits_are_the_owners_per_class():
    assert certainty.LIMITS == {KICK: 0.6, SNARE: 0.6, HAT: 0.6, TOM: 0.7, CYMBAL: 0.8}
    peaks = [(0.5, TOM, 0.65), (1.0, CYMBAL, 0.75), (1.5, HAT, 0.65), (2.0, CYMBAL, 0.8)]
    hits = [(t, p, 100) for t, p, _ in peaks]
    found = certainty.uncertain(hits, activations(peaks), 100, LABELS)
    assert found == {(0.5, TOM), (1.0, CYMBAL)}


def test_the_peak_may_lie_two_frames_from_the_hits_time():
    a = activations([(0.52, SNARE, 0.9), (1.03, SNARE, 0.9), (1.48, SNARE, 0.9)])
    hits = [(0.5, SNARE, 100), (1.0, SNARE, 100), (1.5, SNARE, 100)]
    assert certainty.uncertain(hits, a, 100, LABELS) == {(1.0, SNARE)}


def test_another_classs_activation_does_not_count():
    a = activations([(0.5, KICK, 0.9)])
    assert certainty.uncertain([(0.5, SNARE, 100)], a, 100, LABELS) == {(0.5, SNARE)}


def test_a_pitch_without_a_column_and_a_hit_past_the_end_are_not_judged():
    a = activations([(0.5, KICK, 0.9)])
    hits = [(0.5, 51, 100), (9.0, KICK, 100), (0.0, KICK, 100)]
    assert certainty.uncertain(hits, a, 100, LABELS) == {(0.0, KICK)}


def save(folder, a, fps=100, labels=LABELS):
    np.savez_compressed(
        folder / "activations.npz", activations=a, fps=fps, labels=np.asarray(labels)
    )
    return folder / "drums.mid"


def test_the_activations_saved_beside_the_midi_are_read(tmp_path):
    midi = save(tmp_path, activations([(0.5, KICK, 0.4), (1.0, KICK, 0.9)]))
    hits = [(0.5, KICK, 100), (1.0, KICK, 100)]
    assert certainty.of_result(midi, hits) == {(0.5, KICK)}


def test_without_activations_no_hit_is_uncertain(tmp_path):
    hits = [(0.5, KICK, 100)]
    assert certainty.of_result(tmp_path / "drums.mid", hits) == frozenset()
    (tmp_path / "activations.npz").write_bytes(b"not a zip")
    assert certainty.of_result(tmp_path / "drums.mid", hits) == frozenset()


def test_activations_of_another_shape_are_not_used(tmp_path):
    hits = [(0.5, KICK, 100)]
    midi = save(tmp_path, np.zeros((300, 3), dtype=np.float32))
    assert certainty.of_result(midi, hits) == frozenset()
    np.savez_compressed(tmp_path / "activations.npz", other=np.zeros(3))
    assert certainty.of_result(midi, hits) == frozenset()
    save(tmp_path, np.zeros((300, 5), dtype=np.float32), fps=0)
    assert certainty.of_result(midi, hits) == frozenset()


def test_an_activations_file_with_a_fps_that_is_no_positive_number_is_not_used(tmp_path):
    hits = [(0.5, KICK, 100)]
    midi = save(tmp_path, np.zeros((300, 5), dtype=np.float32), fps=float("nan"))
    assert certainty.of_result(midi, hits) == frozenset()
    save(tmp_path, np.zeros((300, 5), dtype=np.float32), fps=float("inf"))
    assert certainty.of_result(midi, hits) == frozenset()
    save(tmp_path, np.zeros((300, 5), dtype=np.float32), fps=[100.0, 100.0])
    assert certainty.of_result(midi, hits) == frozenset()


def test_a_truncated_activations_file_is_not_used(tmp_path):
    hits = [(0.5, KICK, 100)]
    midi = save(tmp_path, activations([(0.5, KICK, 0.4)]))
    saved = tmp_path / "activations.npz"
    saved.write_bytes(saved.read_bytes()[:40])
    assert certainty.of_result(midi, hits) == frozenset()
    saved.write_bytes(b"")
    assert certainty.of_result(midi, hits) == frozenset()


def test_a_hit_before_the_first_frame_is_not_judged():
    a = np.zeros((300, 5), dtype=np.float32)
    a[-3:, LABELS.index(KICK)] = 0.1  # low at the end of the array, where a negative slice lands
    assert certainty.uncertain([(-0.05, KICK, 100)], a, 100, LABELS) == frozenset()
