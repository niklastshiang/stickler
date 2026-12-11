# Adapter `roformer_piano`

Band-Split RoFormer, checkpoint **BS-Roformer-SW** (6 stems), via [python-audio-separator](https://github.com/nomadkaraoke/python-audio-separator): the piano's stem, for `transkun` (SPEC.md "Piano", modules `piano-measure` and `piano-adapter`). The drums' `roformer` adapter with another stem and fewer windows; the drums' adapter stays as it is, so its cached results keep their keys.

| | |
|---|---|
| Architecture | Lu et al.: *Music Source Separation with Band-Split RoPE Transformer*, ICASSP 2024. Implementation after [lucidrains/BS-RoFormer](https://github.com/lucidrains/BS-RoFormer) (MIT) |
| Library | `audio-separator[cpu]==0.48.0` (MIT, 2026-10-29), without `diffq` (only its Demucs models import it; it has no wheel and would need a C compiler), and, since 2026-12-11, without `onnx-weekly`, `onnx2torch-py313` and `torchvision` (the MDX models), `julius` (the Demucs models), `scikit-learn`, `samplerate` and `resampy` (`[tool.uv] exclude-dependencies`; no import on RoFormer's path reaches them: traced with `sys.modules` over a separation, then the stems of two 45 s clips were byte-identical, SHA-256, with and without them). The environment is 98 MB smaller on disk (1393 MB to 1295 MB) and the download 36 MB smaller |
| Weights | `BS-Roformer-SW.ckpt` from jarredou, SHA-256 `24e7d35ee9c6…775916e`, the drums' RoFormer's file. Origin and license only partially clarified, see **ADR 0004** |
| Setup | `setup.py` takes the checkpoint from `../roformer/weights/` when it is there with this SHA-256, else audio-separator downloads it; the SHA-256 is checked either way (`weights.py`, tested in `tests/test_roformer_piano_weights.py`). The download trusts the system's certificates beside certifi's, for a company's proxy (`certificates.py`) |
| Stem | `piano`, one window over each sample (`mdxc_params` overlap 1; the checkpoint's config says 2) |
| Python | 3.12: audio-separator 0.48.0 pins `beartype<0.19`, which fails on 3.14 ("stft_window_fn … currently unsupported by @beartype", 2026-12-06) |
| Instrument | `piano` (`[tool.stickler] instrument`): writes `piano.wav`, goes with piano transcribers only |

## Usage
```bash
uv run stickler setup --adapter roformer_piano
```

## Measurements (2026-12-05/06, `piano-measure`, laptop CPU, `docs/piano/measure.md`)
| Windows | Note F1 with Transkun V2 (the two exact mixes) | Separation of a ~3.5-minute song |
|---|---|---|
| 2 (the checkpoint's) | 0.888 and 0.904 | 844–957 s |
| **1 (this adapter)** | **0.886 and 0.897** | **462–471 s** |

No GPU variant: on the laptop the drums' RoFormer was slower on the Radeon 840M than on the CPU (ADR 0003).
