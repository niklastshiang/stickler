# Tasks 330 and 331: unneeded dependencies and simpler code (survey, 2026-12-11)

Five read-only surveys by fresh-context subagents (dependencies; the core; the shared app logic
and GTK; the Mac and Windows apps; scripts, workflows, packaging and tests). Their dead-code
claims were checked with grep before they went here (e.g. `notation.nearest_beat`,
`onsets.onset_times`, `peaks.pick_all`, `grid.snap`, `setup.fraction`, `setup.uv_cache` have no
caller outside tests; Windows' `BaseName` lacks the Mac's "Stickler" fallback for a blank name).
**The owner's choice (2026-12-11):** "A und B wie du gesagt hast. C1 und C2 behalten": A in release 18, B in release 19, the legend (C1) and the mutation gate (C2) stay. C3 to C5 are open (C3 after a dry run on the owner's caches).

## A. Low risk, no bridge change, verifiable here (proposed for release 18)

| # | What | Where | Gain |
|---|---|---|---|
| A1 | Run the tests in parallel (`pytest-xdist`, `-n auto`) | `pyproject.toml` | the suite ~8 min serial here; `check.sh task` promises < 90 s |
| A2 | Engrave the long test song once per module; fewer bars where pages do not matter | `tests/app/test_engraving.py:171`, `tests/test_api*.py` | ~40–60 s per run |
| A3 | Delete code only tests call, with its tests | `notation.nearest_beat`, `onsets.onset_times`, `peaks.pick_all`, `grid.snap`, `datasets.piano.ALIGNMENTS`, `setup.fraction`/`MOST`, `setup.uv_cache`, GTK `Player.duration`, `Window._icons` | ~70 src + ~80 test lines |
| A4 | One helper for the two near-identical engrave closures and PDF tails | `api.notate` / `api._notate_piano` (api.py:1659–1795) | ~40 lines |
| A5 | `_align_song` parses the score twice; shared stem-and-beats preamble | api.py:994–1110 | ~15 lines |
| A6 | Temp files of the ROCm/CUDA setup never removed; duplicated `uv pip install` lines | adapters.py:344–440 | leak fixed, ~25 lines |
| A7 | Rules GTK holds twice that the shared logic has: setup rows, the remove/uninstall questions, the update failure `Check`, the corrections panel's own `change` | window.py:1049, 836, 932; ui/updates.py:72; ui/corrections.py:214–236 | ~45 lines, one rule per place |
| A8 | Small helpers for repeated GTK code: one `_ask` for eight alert dialogs, `_showing` as a context manager, one `_children`, one export flow for drums/piano/without | window.py, playbar.py, corrections.py, switch.py | ~90 lines |
| A9 | One atomic JSON writer; `settings.try_update` for 12 `try/except OSError` sites | settings.py, recent.py, corrections.py, controller.py, bridge.py … | ~25 lines |
| A10 | `Window.show` (complexity 36) split per state | window.py:1092–1243 | clarity |
| A11 | Linux packages: the version-independent wheels (Verovio abi3, Mido, packaging) once for both Pythons; NumPy's tests, stubs and f2py pruned as on the Mac and Windows | `scripts/linux_packages.py` | `.deb`/`.rpm` ~9 MB smaller, ~40 MB less on disk |

## B. Larger: bridge changes, CI-only checks or adapter locks (proposed for release 19)

| # | What | Gain | Why later |
|---|---|---|---|
| B1 | Texts and file names the Mac and Windows apps hard-code again (consent, steps, "without" texts, export and backup names) sent by the bridge; one `track_cost`/`export_track` for the shown side | ~270 lines Mac+Win, no more drift | bridge change, Mac and Windows CI |
| B2 | Mac: decode-only types (the encoders exist for a doc round-trip test); dead decoded fields in both apps; fallbacks for an older core | ~200 lines | Mac CI; the doc test rewritten |
| B3 | Windows: ~~`System.Text.Json` source generation instead of hand-written JSON reading~~ (left out, owner 2026-12-16); `WindowSettings.cs` (one bool) into the bridge's settings (done 2026-12-11) | ~300 lines + 187 test lines | Windows CI |
| B4 | `notation.engrave` (complexity 82) and `engrave_piano` split into stages | clarity | byte-identical XML required |
| B5 | Pins (uv, python-build-standalone, licences) and fetch logic shared by the bundle scripts; one `pins.env` instead of five copies and three sync tests | ~80 lines, one edit per bump | release pipeline, CI-only |
| B6 | Windows: ffprobe dropped or an audio-only ffmpeg built as on the Mac (106 MB each now) | up to ~200 MB on disk | a Windows build recipe to research |
| B7 | Adapter environments: Transkun without SciPy and mir_eval (~35 MB download, ~100 MB disk); the piano's BS-RoFormer without onnx2torch/torchvision, samplerate, resampy (~20–30 MB); ADTOF without librosa's tree (llvmlite, numba, SciPy, scikit-learn; ~110 MB download) | 3–20 % per environment | every user downloads the environment again; ADTOF needs a numeric equivalence check (its STFT); cache keys (`digests.yaml` only if byte-identical) |

## C. The owner's decisions

| # | What | Size | Note |
|---|---|---|---|
| C1 | The deferred legend (`legend.py`, the legend in `engraving.a4_pages`, their tests) | ~170 src + ~150 test lines | SPEC.md says "deferred; the code, names and tests stay; switching it back on is one line" |
| C2 | The mutation gate (`scripts/mutation_gate.py`, its tests, `tests/test_notation_mutants.py`) | ~2,000 lines | no release step since 2026-12-08; the mutants tests test live notation behaviour, so only what `test_notation.py` covers too could go |
| C3 | `stickler cache-migrate` and `cachemigration.py` (v1 cache keys, ended 2026-11-12) | ~230 lines | first `cache-migrate --dry-run` on the owner's caches: nothing left to move |
| C4 | Old `summary.csv` columns read with defaults | ~5 lines | only if old results folders are no longer read |
| C5 | A `window` block in each state (page, dialog, side, header, playbar …) instead of each app working it out | ~150 lines | a SPEC decision first |

Kept on purpose (checked): NumPy, PyYAML, Mido (+ packaging, which Mido needs), torch per adapter
(CPU only already), the dev group, the Timeline/Marker mirrors in the native apps.
