"""Tests for the listening snippets that the owner judges by ear."""

import numpy as np
import pytest

from stickler import listen

SR = 1000  # low rate keeps the arrays small; the marker tone stays below Nyquist


def test_snippet_plays_the_passage_plain_then_with_the_marker_in_the_other_ear():
    mix = np.zeros(10 * SR)
    stem = np.zeros(10 * SR)
    stem[5 * SR] = 0.5  # the drum hit at the spot
    s = listen.render(mix, stem, time=5.0, sr=SR, marker_freq=200.0)
    passage = int((listen.BEFORE + listen.AFTER) * SR)
    gap = int(listen.GAP * SR)
    music, marker = s.signal[:, 0], s.signal[:, 1]
    assert s.signal.shape == (2 * passage + gap, 2)
    assert np.array_equal(music[:passage], music[passage + gap :])  # same music twice
    assert not marker[: passage + gap].any()  # no marker in the first pass
    assert s.marker == pytest.approx((passage + gap) / SR + listen.BEFORE)
    assert np.flatnonzero(marker)[0] / SR == pytest.approx(s.marker)
    assert np.abs(marker).max() >= listen.PEAK  # as loud as the music, but in its own ear


def test_drums_are_normalised_and_the_stem_is_louder_than_the_mix():
    mix = np.zeros(10 * SR)
    stem = np.zeros(10 * SR)
    mix[4 * SR] = 0.01  # a quiet mix sample and a quiet drum hit
    stem[5 * SR] = 0.02
    s = listen.render(mix, stem, time=5.0, sr=SR, marker_freq=200.0)
    first = s.signal[: int((listen.BEFORE + listen.AFTER) * SR), 0]
    assert np.abs(first).max() == pytest.approx(listen.PEAK)
    hit, other = first[int(listen.BEFORE * SR)], first[int((listen.BEFORE - 1.0) * SR)]
    assert hit > 2 * other


def test_a_spot_near_the_start_gets_a_shorter_passage():
    s = listen.render(np.zeros(10 * SR), np.zeros(10 * SR), time=1.0, sr=SR, marker_freq=200.0)
    passage = int((1.0 + listen.AFTER) * SR)
    assert len(s.signal) == 2 * passage + int(listen.GAP * SR)  # frames
    assert s.marker == pytest.approx((passage + int(listen.GAP * SR)) / SR + 1.0)


def test_snippet_is_written_as_wav(tmp_path):
    from stickler import audio

    s = listen.render(np.zeros(10 * SR), np.zeros(10 * SR), time=5.0, sr=SR, marker_freq=200.0)
    path = listen.write(tmp_path / "spot.wav", s)
    assert audio.duration(path) == pytest.approx(len(s.signal) / SR, abs=0.01)


def test_loop_is_a_short_window_around_the_spot_with_the_click():
    mix = np.zeros(10 * SR)
    stem = np.full(10 * SR, 0.3)  # constant music, to see the fades at the edges
    s = listen.render_loop(mix, stem, time=5.0, sr=SR, marker_freq=200.0)
    music, marker = s.signal[:, 0], s.signal[:, 1]
    assert len(music) == int((listen.LOOP_BEFORE + listen.LOOP_AFTER) * SR)
    assert s.marker == pytest.approx(listen.LOOP_BEFORE)
    assert np.flatnonzero(marker)[0] / SR == pytest.approx(listen.LOOP_BEFORE)
    assert abs(music[0]) < 0.01 and abs(music[-1]) < 0.01  # faded: no click at the seam
    assert music[len(music) // 2] == pytest.approx(listen.PEAK)


def test_the_marker_is_a_decaying_cosine_at_the_given_frequency():
    s = listen.render_loop(np.zeros(10 * SR), np.zeros(10 * SR), time=5.0, sr=SR, marker_freq=200.0)
    marker = s.signal[:, 1]
    start = int(round(s.marker * SR))
    n = int(listen.MARKER_SECONDS * SR)
    t = np.arange(n) / SR
    expected = listen.MARKER_LEVEL * np.exp(-120 * t) * np.cos(2 * np.pi * 200.0 * t)
    np.testing.assert_allclose(marker[start : start + n], expected, atol=1e-12)
    assert not marker[:start].any() and not marker[start + n :].any()


def test_the_marker_is_cut_off_at_the_end_of_the_music():
    # the spot is 10 ms before the end of the audio: only 10 of the 40 marker samples fit
    mix = np.zeros(10 * SR)
    s = listen.render_loop(mix, mix, time=9.99, sr=SR, marker_freq=200.0)
    marker = s.signal[:, 1]
    assert len(marker) == len(mix) - int(round((9.99 - listen.LOOP_BEFORE) * SR))
    assert np.count_nonzero(marker) == 10
    assert marker[-10] == pytest.approx(listen.MARKER_LEVEL)


def test_a_spot_after_the_end_of_the_audio_gives_a_silent_snippet_not_an_error():
    mix = np.zeros(10 * SR)
    s = listen.render(mix, mix, time=50.0, sr=SR, marker_freq=200.0)
    assert not s.signal.any()
    assert len(s.signal) == int(listen.GAP * SR)  # no music, just the pause
    s = listen.render(mix, mix, time=12.0, sr=SR, marker_freq=200.0)  # music, marker beyond it
    assert not s.signal[:, 1].any()


def test_the_passage_ends_where_the_shorter_of_mix_and_stem_ends():
    long, short = np.full(10 * SR, 0.1), np.full(6 * SR, 0.1)
    expected = 6 * SR - int(round((5.0 - listen.BEFORE) * SR))
    for mix, stem in [(long, short), (short, long)]:
        s = listen.render(mix, stem, time=5.0, sr=SR, marker_freq=200.0)
        assert len(s.signal) == 2 * expected + int(listen.GAP * SR)


def test_the_mix_is_added_to_the_stem_not_subtracted():
    mix = np.zeros(10 * SR)
    mix[5 * SR] = 0.5
    s = listen.render(mix, np.zeros(10 * SR), time=5.0, sr=SR, marker_freq=200.0)
    music = s.signal[:, 0]
    assert music.max() == pytest.approx(listen.PEAK) and music.min() >= 0.0


def test_a_short_loop_fades_over_its_whole_length_in_two_halves():
    # 8 samples of constant music: the fade is half the passage, 4 samples, each way
    stem = np.full(8, 0.3)
    s = listen.render_loop(np.zeros(8), stem, time=0.004, sr=SR, marker_freq=200.0)
    ramp = np.linspace(0.0, 1.0, 4)
    np.testing.assert_allclose(
        s.signal[:, 0], listen.PEAK * np.concatenate([ramp, ramp[::-1]]), atol=1e-12
    )


def test_a_loop_is_faded_by_the_fade_time_at_both_ends():
    stem = np.full(10 * SR, 0.3)
    s = listen.render_loop(np.zeros(10 * SR), stem, time=5.0, sr=SR, marker_freq=200.0)
    music = s.signal[:, 0]
    n = int(listen.FADE * SR)
    ramp = np.linspace(0.0, 1.0, n)
    np.testing.assert_allclose(music[:n], listen.PEAK * ramp, atol=1e-12)
    np.testing.assert_allclose(music[-n:], listen.PEAK * ramp[::-1], atol=1e-12)
    assert music[n] == pytest.approx(listen.PEAK)


def test_a_snippet_is_written_into_folders_that_do_not_exist_yet(tmp_path):
    s = listen.render(np.zeros(3 * SR), np.zeros(3 * SR), time=1.0, sr=SR, marker_freq=200.0)
    path = listen.write(tmp_path / "a" / "b" / "spot.wav", s)
    assert path.is_file()
