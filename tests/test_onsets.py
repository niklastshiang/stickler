"""Tests for onset detection per frequency band (synthetic signals)."""

import numpy as np
import pytest

from stickler import onsets

SR = 22050


def kick(t):
    env = np.exp(-t * 30)
    return 0.8 * env * np.sin(2 * np.pi * (50 + 60 * env) * t)


def hat(t, rng):
    """High-pass noise: difference of consecutive samples."""
    noise = rng.standard_normal(len(t) + 1)
    return 0.3 * np.exp(-t * 80) * np.diff(noise)


def render(events, seconds=4.0):
    rng = np.random.default_rng(0)
    out = np.zeros(int(seconds * SR), dtype=np.float32)
    t = np.arange(int(0.2 * SR)) / SR
    for time, kind in events:
        start = int(time * SR)
        sound = kick(t) if kind == "kick" else hat(t, rng)
        out[start : start + len(sound)] += sound[: len(out) - start]
    return out


def onset_times(signal, sr):
    """The detector as the alignment runs it: bands, combined, peaks."""
    times, flux = onsets.band_flux(signal, sr)
    return times[onsets.pick_peaks(onsets.combined(flux), 1.0 / onsets.HOP)]


def test_onset_times_found():
    times = [0.5, 1.0, 1.25, 2.0, 3.1]
    sig = render([(t, "kick" if i % 2 else "hat") for i, t in enumerate(times)])
    found = onset_times(sig, SR)
    assert len(found) == len(times)
    assert np.allclose(found, times, atol=0.02)


def test_bands_separate_kick_and_hat():
    sig = render([(0.5, "kick"), (1.5, "hat")])
    times, flux = onsets.band_flux(sig, SR)
    at_kick, at_hat = np.argmin(abs(times - 0.5)), np.argmin(abs(times - 1.5))
    kick_frames, hat_frames = flux[at_kick - 2 : at_kick + 3], flux[at_hat - 2 : at_hat + 3]
    assert kick_frames[:, 0].max() > kick_frames[:, 2].max()
    assert hat_frames[:, 2].max() > hat_frames[:, 0].max()
    assert flux.shape == (len(times), len(onsets.BANDS))


def test_silence_has_no_onsets():
    assert len(onset_times(np.zeros(SR * 2, dtype=np.float32), SR)) == 0


@pytest.mark.parametrize("gap", [0.03, 0.06])
def test_close_onsets(gap):
    sig = render([(1.0, "hat"), (1.0 + gap, "hat")])
    assert len(onset_times(sig, SR)) == (1 if gap < onsets.MIN_GAP else 2)


# --- the steps of the detector on small inputs ---------------------------------------------------


def test_a_signal_shorter_than_two_hops_has_no_frames():
    mag, hop = onsets._stft_mag(np.zeros(100), SR)
    assert hop == 220 and mag.shape == (0, onsets.N_FFT // 2 + 1) and mag.dtype == np.float32


def test_the_frames_are_centred_one_per_hop_and_two_frames_are_enough():
    mag, _ = onsets._stft_mag(np.zeros(300), SR)
    assert mag.shape == (2, onsets.N_FFT // 2 + 1)
    # centred frames: one frame per hop, the first centred on sample 0
    assert onsets._stft_mag(np.zeros(10 * 220), SR)[0].shape[0] == 11


def test_the_magnitudes_are_float32_even_for_a_float64_signal():
    mag, _ = onsets._stft_mag(np.random.default_rng(1).standard_normal(2000), SR)
    assert mag.dtype == np.float32


def _reference_flux(signal, sr):
    """The definition, spelled out: Hann-windowed centred frames, log-compressed magnitude, the
    positive rise from frame to frame (the first frame rises from itself), mean per band."""
    hop = int(round(sr * onsets.HOP))
    n_fft = onsets.N_FFT
    padded = np.pad(signal.astype(np.float64), n_fft // 2)
    n = 1 + (len(padded) - n_fft) // hop
    window = np.hanning(n_fft)
    log = np.stack(
        [
            np.log1p(100.0 * np.abs(np.fft.rfft(padded[i * hop : i * hop + n_fft] * window)))
            for i in range(n)
        ]
    )
    rise = np.zeros_like(log)
    rise[1:] = np.maximum(0.0, log[1:] - log[:-1])
    freqs = np.fft.rfftfreq(n_fft, 1.0 / sr)
    return np.stack(
        [
            rise[:, [k for k, f in enumerate(freqs) if lo <= f < hi]].mean(axis=1)
            for lo, hi in onsets.BANDS
        ],
        axis=1,
    )


def test_band_flux_is_the_rise_of_the_log_spectrum_averaged_over_each_band():
    # At 25.6 kHz the bins fall on 25 Hz steps, so 150, 2500 and 5000 Hz are bin centres:
    # a band includes its lower edge and excludes its upper one.
    sr = 25600
    rng = np.random.default_rng(7)
    signal = (rng.standard_normal(sr) * np.exp(-np.arange(sr) / 3000.0)).astype(np.float32)
    times, flux = onsets.band_flux(signal, sr)
    expected = _reference_flux(signal, sr)
    assert flux.shape == expected.shape == (len(times), len(onsets.BANDS))
    np.testing.assert_allclose(flux, expected, rtol=2e-3, atol=1e-4)
    assert times[0] == pytest.approx(onsets.DETECTOR_LEAD)
    assert times[1] - times[0] == pytest.approx(onsets.HOP)


@pytest.mark.parametrize("seconds", [0.0, 0.3])
def test_flux_of_a_very_short_signal_has_one_column_per_band(seconds):
    times, flux = onsets.band_flux(np.zeros(int(seconds * SR)), SR)
    assert len(times) == len(flux)
    assert flux.shape[1:] == (len(onsets.BANDS),)
