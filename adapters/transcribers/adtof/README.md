# Adapter `adtof`

ADTOF Frame_RNN: CNN + bidirectional GRUs on a spectrogram, trained on the ADTOF dataset (crowdsourced annotations of real songs from rhythm games).

| | |
|---|---|
| Papers | Zehren, Alunno, Bientinesi: *ADTOF: A large dataset of non-synthetic music for ADT*, ISMIR 2021. *High-Quality and Reproducible ADT from Crowdsourced Data*, Signals 4 (2023) |
| Original | https://github.com/MZehren/ADTOF (TensorFlow/Keras + madmom) |
| Port | https://github.com/xavriley/ADTOF-pytorch, commit `85c192e` (2025-11-11), installed from its GitHub archive (no git needed, so it builds in the Flatpak sandbox). Weights converted from the original; according to the port, −0.2% F-measure on MDBDrums++ |
| License | Original: CC BY-NC-SA 4.0. The port has **no LICENSE file of its own**, so the original's license applies (ADR 0002) |
| Python | 3.14 since 2026-11-15 (`.python-version`): the app uses this model, and the Flatpak runs it on the GNOME runtime's Python; results identical to 3.12 |
| Classes | 5: Kick 35, Snare 38, Toms 47, Hi-Hat 42, Cymbals/Ride 49 |
| Input | Mix or drum stem. Trained on real songs, therefore no `input = "stem"` |

## Usage
```bash
uv run stickler setup --adapter adtof
```
Inference uses `adtof_pytorch.transcribe_to_midi(...)` with the default thresholds `[0.22, 0.24, 0.32, 0.22, 0.30]` and 100 fps.

**Without librosa (2026-12-11, Task 333).** adtof-pytorch declares `librosa` but imports it in `adtof_pytorch/audio.py` for two calls only, `librosa.load(path, sr=..., mono=...)` and `librosa.stft(...)`; librosa brings llvmlite, numba, SciPy and scikit-learn. `librosa_stand_in.py` provides those two calls (soundfile reads, the mean of the channels, soxr resamples as librosa does it, one NumPy real FFT per windowed frame) and `run.py` registers it in `sys.modules` before it imports `adtof_pytorch`; the library is used as pinned, not forked. `[tool.uv] exclude-dependencies = ["librosa"]` leaves librosa and what only it needed out of the environment; soundfile and soxr are declared directly. Size: the environment is 324 MB smaller on disk (1213 MB to 889 MB) and the download about 110 MB smaller (llvmlite 60 MB, SciPy 35 MB, scikit-learn 9 MB, numba 4 MB, the rest small).

The result is not byte-identical, so ADTOF's cached results are made again (no `digests.yaml` pair): the activations differ by at most 2.8e-5 (float32 FFT rounding, one frame in a million at that size). Measured with `stickler run` and `stickler eval` on the 112 songs of MDB, ENST and the own songs, mix without separation, CPU, before and after: every one of the 1,344 per-song, per-class counts (tp, fp, fn) and F-measures is the same, and in the 102 songs whose files could be matched by their SHA-1 the 50,454 detected hits are the same, none moved or missing.

| Scheme 5 (micro / macro F-measure) | MDB (23) | ENST (64) | own (25) |
|---|---|---|---|
| before and after | 0.794 / 0.718 | 0.786 / 0.713 | 0.804 / 0.770 |

Per class (KD, SD, TT, HH, CY), before and after alike: MDB 0.847, 0.710, 0.348, 0.850, 0.834; ENST 0.837, 0.701, 0.387, 0.836, 0.804; own 0.887, 0.878, 0.647, 0.758, 0.680. With 3 classes: micro 0.799, 0.798, 0.836 and macro 0.802, 0.792, 0.841 on MDB, ENST and the own songs.

## Measurements (2026-11-12, MDB `MusicDelta_Punk`, 29 s, CPU)
| Input | Runtime | Macro-F1 (5 classes) | for comparison `adt_str` |
|---|---|---|---|
| Mix (`none`) | 3.6 s | 0.803 | – (stems only) |
| `demucs` | 1.3 s | 0.854 | 0.790 |
| `oracle` | 1.1 s | 0.871 | 0.811 |

No GPU variant: the CPU needs about 1 s per song.
