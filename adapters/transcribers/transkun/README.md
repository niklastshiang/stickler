# Adapter `transkun`

Transkun V2: a Transformer over a mel spectrogram that scores every note as an interval (onset, offset) with a semi-Markov CRF, then predicts velocity and refines onset and offset. Trained on MAESTRO. Stickler's piano transcriber (SPEC.md "Piano", modules `piano-measure` and `piano-adapter`).

| | |
|---|---|
| Papers | Yan, Duan: *Skipping the Frame-Level: Event-Based Piano Transcription with Neural Semi-CRFs*, NeurIPS 2021. *Scoring Intervals using Non-Hierarchical Transformer for Automatic Piano Transcription*, ISMIR 2024 (V2) |
| Code | https://github.com/Yujia-Yan/Transkun, package [`transkun==2.0.1`](https://pypi.org/project/transkun/2.0.1/) from PyPI. Last commit 2024-11-22: an exception to "actively maintained", agreed by the owner (SPEC.md "Piano", decision 3) |
| Weights | `pretrained/2.0.pt` (56 MB) and `2.0.conf`, inside the wheel; nothing else is downloaded |
| License | Code MIT. The weights state **no licence**; the owner decided on 2026-12-06 to use them as they are (SPEC.md, module `piano-adapter`, decision 2). Trained on MAESTRO (CC BY-NC-SA 4.0), as ADTOF and ByteDance are on their data (ADR 0002). Stickler never ships the weights: `stickler setup` installs the wheel from PyPI |
| Python | 3.14 (`.python-version`), as the app's other models; `audioop-lts` stands in for `audioop`, which pydub imports and Python 3.13 removed |
| Output | `piano.mid`: one Acoustic Grand Piano track on channel 1, one note per key press (pitch, onset, offset, velocity), the sustain pedal as control 64 |
| Input | The piano stem (`roformer_piano`) or a recording of a piano alone; on a band's mix it writes many notes that are not there (`piano-measure`: F1 0.37 and 0.52 on the mix) |

## Usage
```bash
uv run stickler setup --adapter transkun
```
`run.py` does what transkun's own command does (`transkun.transcribe.main`), without its `pkg_resources` lookup of the weights (setuptools 81 removed it): the model from the wheel, the audio read by transkun's `readAudio` (pydub, so ffmpeg), resampled with soxr to 44.1 kHz, the config's segments (16 s, hop 8 s), transkun's `writeMidi`. On a 20 s clip its notes are identical to the command's (2026-12-06).

transkun 2.0.1 declares packages that only its training and plots import: `ncls` (no wheel for Python 3.13+ or Windows, so it would need a C compiler), `sox`, `seaborn`, `matplotlib`, `tensorboard`, `torch-optimizer`. `[tool.uv] exclude-dependencies` leaves them out.

`mir_eval` (and SciPy, which only it needs) are left out too (2026-12-11): `transkun.Evaluation` imports `mir_eval` at its top, and the model's module star-imports that, but only the metrics for training call it. `run.py` puts a stand-in module for `mir_eval` in `sys.modules` before the model loads; it raises if anything uses it. Traced on a whole song (`sys.modules` after a run): SciPy and mir_eval were loaded only by that import, and the notes of two songs are byte-identical to the run with both installed (SHA-256 of `piano.mid`). The environment is 111 MB smaller on disk (1021 MB to 910 MB) and the download 35 MB smaller (SciPy's wheel 34.1 MB, mir_eval, decorator).

## Measurements (2026-12-05, `piano-measure`, laptop CPU, `docs/piano/measure.md`)
| Input | Note F1 (onset ±50 ms) | Time for a 4-minute song |
|---|---|---|
| Piano alone (the exact references' renderings) | 0.995 and 0.975 | – |
| RoFormer's piano stem, one window | 0.886 and 0.897 | about 1.3 min of the 10 |
| for comparison: ByteDance on RoFormer's stem | 0.771 and 0.564 | about 2 min |

No GPU variant (SPEC.md, module `piano-adapter`, assumption 5).
