"""A stand-in for the two librosa functions adtof_pytorch calls, so librosa and what it brings
(llvmlite, numba, SciPy, scikit-learn: about 300 MB on disk) stay out of the environment.

adtof_pytorch/audio.py (the pinned commit) imports librosa for `librosa.load(path, sr=...,
mono=...)` and `librosa.stft(audio, n_fft=..., hop_length=..., window=..., center=True,
pad_mode='constant')`, nothing else. `install()` puts a module with those two in `sys.modules`
before adtof_pytorch is imported; the library itself is not forked.

Both do what librosa 1.0.1 does, with the same libraries where it uses them: `load` reads with
soundfile, takes the mean of the channels and resamples with soxr (HQ) to the length
`librosa.resample` gives; `stft` pads the signal with zeros by half a frame on both sides and
takes one real FFT per windowed frame. librosa's FFT is SciPy's, here it is NumPy's: both work in
single precision on float32, so the spectra agree up to rounding in the last digits.
"""

import sys
from pathlib import Path
from types import ModuleType

import numpy as np
import soundfile
import soxr

BLOCK = 4096  # frames per FFT call: bounds the memory of the windowed frames (32 MB)


def load(path: str | Path, *, sr: int, mono: bool) -> tuple[np.ndarray, int]:
    """Like `librosa.load(path, sr=sr, mono=True)`: the mean of the channels as float32,
    resampled to `sr` unless that is the file's rate."""
    if not mono:
        raise ValueError("this stand-in does mono only")
    with soundfile.SoundFile(path) as file:
        native = file.samplerate
        samples = file.read(dtype="float32", always_2d=False).T
    if not np.isfinite(samples).all():
        raise ValueError("Audio buffer is not finite everywhere")
    if samples.ndim > 1:
        samples = samples.mean(axis=0)
    if sr == native:
        return samples, sr
    size = int(np.ceil(samples.shape[-1] * float(sr) / native))
    resampled = soxr.resample(samples, in_rate=native, out_rate=sr, quality="soxr_hq")
    resampled = np.pad(resampled[:size], (0, max(0, size - len(resampled))))
    return resampled.astype(samples.dtype, copy=False), sr


def stft(
    y: np.ndarray,
    *,
    n_fft: int,
    hop_length: int,
    window: np.ndarray,
    center: bool = True,
    pad_mode: str = "constant",
) -> np.ndarray:
    """Like `librosa.stft` for one channel of float32 samples with a given window, centred and
    zero-padded: the complex matrix (1 + n_fft // 2, frames)."""
    if y.ndim != 1 or not center or pad_mode != "constant" or len(window) != n_fft:
        raise ValueError("this stand-in does one channel, centred, padded with zeros")
    padded = np.pad(y, n_fft // 2)
    frames = np.lib.stride_tricks.sliding_window_view(padded, n_fft)[::hop_length]
    spectrum = np.empty((1 + n_fft // 2, len(frames)), dtype=np.result_type(y.dtype, np.complex64))
    for start in range(0, len(frames), BLOCK):
        block = frames[start : start + BLOCK] * window
        spectrum[:, start : start + len(block)] = np.fft.rfft(block, axis=-1).T
    return spectrum


def install() -> None:
    """Registers this module's two functions as `librosa`, unless a real librosa is loaded."""
    librosa = ModuleType("librosa")
    librosa.load = load
    librosa.stft = stft
    sys.modules.setdefault("librosa", librosa)
