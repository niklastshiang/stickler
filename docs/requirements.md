# What Stickler needs

Measured on the development laptop (AMD Ryzen AI 5 340, 12 threads, 30 GB RAM, Radeon 840M) and
on rented NVIDIA GPUs. How the commands work: [CLI guide](cli.md).

**The desktop app** (Flatpak, AppImage, `.deb` or `.rpm` on Linux, x86_64 or 64-bit ARM; the `.dmg` on a Mac
with Apple silicon and macOS 26; the installer on x64 Windows 11) needs none of the software below: it brings `uv` along, and
ffmpeg except in the `.deb` and `.rpm`, which take it, Python and GTK from the system (Ubuntu
26.04 or newer, Fedora 44 or newer); the Mac app and the Windows app bring their own Python too, and on Windows the models need
Microsoft's Visual C++ Redistributable, which the app links if it is missing; the Windows app's window needs
Microsoft's Windows App Runtime 2.7, which the installer downloads (about 125 MB, so it needs the internet) where a PC lacks it. Its first start downloads the Fast models, ADTOF and Beat This! (about 1.8 GB on
Linux); the first drum-track export adds Demucs (about 1.2 GB). The piano
asks for its own two models the first time it is wanted (about 3 GB), takes about 10 minutes
for a 4-minute song on the laptop (20 to 25 on a PC with 8 threads) and up to about 4 GB of memory. The Flatpak takes the GNOME 51
runtime from Flathub. On Linux on ARM (aarch64) the app and its five models have run only on GitHub's ARM
machines, so there is no time for a whole song yet. Installing on a Mac: [the guide](install-macos.md); on Windows: [the guide](install-windows.md).

## Software

| What | Why | Install (Fedora / Debian) |
|---|---|---|
| Linux | the platform the benchmark runs on; the core and the app's three models are tested on macOS too (Apple silicon) | – |
| [`uv`](https://docs.astral.sh/uv/) | Python environments; it fetches Python (3.14 for the drums' three models in the app and for Transkun, 3.12 for the piano's BS-RoFormer and the benchmark-only ones) and PyTorch for each model itself | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| `ffmpeg` | decoding audio; converts formats the models cannot read (M4A/AAC, WMA, …) to FLAC | `sudo dnf install ffmpeg-free` / `sudo apt install ffmpeg` |
| `git` | cloning; MDB Drums is downloaded with git | usually present |
| MuseScore 4 (optional) | PDF sheet music | `flatpak install flathub org.musescore.MuseScore` |
| Hugging Face account (for MuScriptor) | its weights are gated | accept the licence, `uvx hf auth login` |

A GPU is optional. The apps can separate the piano and the drums on an NVIDIA card (GTX 16 or RTX 20
series or newer, 3.5 GB of memory, driver 580 or newer; Linux and Windows on x86_64) or on the graphics
chip of a Mac with Apple silicon; you choose it at setup or in the menu. I have no NVIDIA card, so the
app's use of one has not been tried yet: [tell me](https://github.com/niklastshiang/stickler/issues)
how it goes on yours. NVIDIA (CUDA) sped up the
slow models 10–30× on rented cards; on the integrated Radeon 840M
(ROCm) every model was slower than on the CPU.

## By mode

Time for a 4-minute song on the laptop CPU; GPU figures in the table below.

| Mode | Models | Time | RAM | Disk (environments + weights) |
|---|---|---|---|---|
| **Fast** | ADTOF, Beat This! | ~15 s | ~1 GB | ~1.8 GB |
| **Quality** | + Demucs, MuScriptor medium | ~14 min | ~4 GB | ~5.2 GB |
| **Full benchmark** | all 7 models | several hours on the CPU (MDB: 23 songs, ~5 h) | ~4 GB | ~13 GB |
| **Piano** (`stickler piano`; the apps' second side) | BS-RoFormer (piano), Transkun V2, Beat This! | ~10 min | ~4 GB | ~3 GB, plus Beat This! |

Add a few GB for `uv`'s package cache and the result cache (`cache/`: stems and transcriptions,
about 60 MB per song for the full matrix).

## Per model

| Model | Environment (CPU) | Weights | Peak RAM (CPU) | RTF laptop CPU | RTF GPU |
|---|---|---|---|---|---|
| ADTOF | 0.9 GB | in the package | ~0.7 GB (max 1.6) | 0.03 | 0.02 |
| Beat This! | 0.8 GB | 78 MB | ~0.5 GB | ~0.03 | – |
| Demucs `htdemucs_ft` | 0.9 GB | 321 MB | ~2.7 GB (max 4.0) | 1.84 | ~0.2 |
| BS-RoFormer | 1.4 GB | 668 MB | ~2.4 GB (max 2.7) | 4.17 | 0.13 |
| MuScriptor medium | 0.9 GB | 1.2 GB | ~2.6 GB | 1.65 | 0.14 |
| ADT_STR | 1.0 GB | 277 MB | ~0.7 GB (max 3.7) | 0.59 | 0.07 |
| MuScriptor small (not in the default matrix) | 0.9 GB | 393 MB | ~1.0 GB | – | – |
| BS-RoFormer for the piano (`roformer_piano`, one window) | 1.3 GB | 668 MB (none if the drums' BS-RoFormer is set up: the same file is copied) | ~3.2 GB (max 4.1) | 2.15 | – |
| Transkun V2 (`transkun`, the piano) | 1.0 GB | 56 MB, in the package | ~1.5 GB | 0.33 | – |

RTF (real-time factor) = processing time ÷ song length: 0.5 means a 4-minute song takes 2 minutes.
GPU: RTX 4090 (5-min song) or RTX 3090 (ENST, incl. model loading). A GPU environment
(`setup --device cuda` or `rocm`) adds about 5–6 GB per model.

Peak RAM is per model; models run one after another, so the largest one counts.

The piano's figures (2026-12-05/06, `docs/piano/measure.md` and `piano-adapter`'s check): RTF on
two band songs of about 3.5 minutes, peak RAM of a whole song; the highest over the 20 acoustic
songs of `docs/piano/benchmark.md` was 4.1 GB. On GitHub's runners, a 10 s clip
took BS-RoFormer for the piano 122 s (macOS, arm64) and 82 s (Windows), Transkun 37 s and 27 s:
on a short clip most of it is loading the model and a single 13 s window.

## Datasets

| Dataset | Size on disk | How to get it |
|---|---|---|
| MDB Drums | ~0.6 GB | `stickler fetch mdb` (CC BY-NC-SA) |
| ENST-Drums (minus-one) | 9.6 GB download, ~1.9 GB kept | `stickler fetch enst` from Zenodo (CC BY-NC-ND 4.0, research only) |
| Own songs | your recordings | see the [CLI guide](cli.md#34-your-own-songs-align) |
