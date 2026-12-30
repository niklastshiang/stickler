# Spec: Stickler

> Benchmark for automatic drum transcription (audio → sheet music) using open-source models only.
> As of: 2026-11-11 · Status: **approved** (with additions: GPU + later GTK interface)

## Assumptions
1. The only user is the project owner; use is private. Weights under NC license (ADTOF, MuScriptor) are allowed.
2. Everything runs locally: Ryzen AI 5 340, 30 GB RAM, iGPU Radeon 840M (**gfx1152**, RDNA 3.5, shares system memory). **The GPU is used wherever possible** (PyTorch ROCm wheels from AMD). Every adapter must also run on the CPU as a fallback.
3. Runtime is secondary; accuracy matters. A complete benchmark run may take overnight, because results are cached.
4. In v1, operation is via the command line. The report is a local HTML file. **A GTK interface comes later** (GTK 4 + libadwaita via PyGObject, fitting GNOME/Bluefin). That is why the logic lives in a library API, and the CLI is only a thin layer on top of it.
5. Drums only at first. Other instruments will be added later as new adapters, without restructuring the core.

## Objective
**End goal:** a finished desktop application (GTK 4 + libadwaita, distributed as Flatpak and AppImage) that generates drum sheet music from a song. The benchmark is the first step toward it; it determines the pipeline in the application's core.

Find out **which combination of drum-stem separation and transcription model produces the best drum sheet music**, on public test data and on your own songs (metal/electro, e.g. Electric Callboy). The best pipeline ultimately produces MusicXML or PDF sheet music.

User stories:
- As a drummer, I want to feed in a song and get sheet music that I only need to correct in MuseScore.
- As a developer, I want to add a new model to the comparison with an adapter folder and a config entry.
- As a developer, I want to see in a table which pipeline performs best per instrument class (kick, snare, toms, hi-hat, cymbals).

### Candidates
| Stage | ID | Project | License |
|---|---|---|---|
| Separation | `none` | Original mix | – |
| Separation | `demucs` | adefossez/demucs (maintained fork), `htdemucs_ft` | MIT |
| Separation | `roformer` | nomadkaraoke/python-audio-separator + BS-/Mel-RoFormer checkpoint with drum stem | MIT, checkpoint to be verified |
| Transcription | `adtof` | ADTOF-pytorch (Zehren), 5 classes | CC BY-NC-SA |
| Transcription | `adt_str` | pier-maker92/ADT_STR (2026), `setting-tau-0.8`, 26 classes | CC BY-SA |
| Transcription | `muscriptor_s`, `muscriptor_m` | muscriptor/muscriptor (2026), small/medium | MIT / weights CC BY-NC |
| ~~Transcription~~ | ~~`yourmt3`~~ | YourMT3+, removed 2026-11-13 (last on the own songs; transformers with known vulnerabilities could not be updated) | – |
| Transcription | `drumsep_onset` | DrumSep MDX23C 6-stem (via python-audio-separator 0.48.0) + onsets per stem (release 7) | Code MIT, weights without a formal licence (community model) |
| Transcription | `muscriptor_l` | muscriptor/muscriptor large (release 7) | MIT / weights CC BY-NC |
| Transcription | `sad` | Separate-and-Detect (ddman1101, 2026), 5 drum stems by latent diffusion + onsets per stem (release 7; owner's exception: research code) | MIT |
| Beats | `beat_this` | CPJKU/beat_this | MIT |

## Tech Stack
- Python **3.12** and `uv` ≥ 0.13 (Homebrew). Every environment is managed with `uv`. The harness also runs on 3.13 and 3.14 (since 2026-11-14, for the GTK app, whose bindings use the system's or the GNOME runtime's Python); `.python-version` keeps 3.12 the default for development. The app's models (ADTOF, Beat This!, Demucs) run on 3.14 since 2026-11-15 (`packaging`); the benchmark-only models stay on 3.12.
- Harness: `mir_eval`, `pretty_midi`, `music21`, `librosa`, `pandas`, `pyyaml`, `jinja2`, `typer`.
- Dev: `pytest`, `ruff`.
- Every adapter has its **own** `pyproject.toml` with its own environment (Torch CPU wheels). The harness never imports model code; it calls adapters as subprocesses.
- Optional: MuseScore 4 (Flatpak) for PDF export.

### GPU (AMD ROCm)
- PyTorch wheels from AMD for `gfx1152` with a bundled ROCm runtime; no system ROCm needed. Index `https://repo.amd.com/rocm/whl-multi-arch/` (ROCm 7.14.x) or `https://stable.repo.amd.com/rocm/whl-next/` (ROCm 10.x), package `torch[device-gfx1152]`. Which channel runs stably is decided via ADR.
- `/dev/kfd` and `/dev/dri/renderD128` are present and accessible to the user; the kernel is 7.2 (amdgpu).
- Every adapter environment exists in two variants: `cpu` (standard Torch CPU wheels) and `rocm`. The variant is selected via `stickler setup --device rocm`.
- Adapters accept `--device auto|cpu|gpu`. `auto` uses the GPU if `torch.cuda.is_available()`, otherwise the CPU. The device actually used is recorded in `meta.json`.
- Non-Torch models (e.g. ONNX) run on the CPU as long as there is no working ROCm/MIGraphX provider.

### Rented GPU for the development phase (NVIDIA CUDA, RunPod)
Only to speed up benchmark runs during development; the app itself runs locally. Decided with the owner on 2026-11-12: RunPod, RTX 4090 (24 GB), Community Cloud for public data (MDB), Secure Cloud in the EU for the owner's songs. Laptop runtimes stay the reference for the app's "Fast"/"Quality" modes.
- **CUDA environment:** `stickler setup --device cuda` builds `.venv-cuda` per adapter like the ROCm variant, but generically in the harness: direct dependencies, with `torch`/`torchaudio` replaced by the version pinned in the adapter's `uv.lock` from the PyTorch CUDA index. Adapter files stay untouched.
- **Device-independent cache:** results computed on a GPU count as cache hits on the laptop. Since 2026-11-16 (owner, Task 87) the code digest covers `run.py`, `setup.py`, the adapter's modules they import, `pyproject.toml`, `uv.lock`, `.python-version` and `adapters/_common`; pairs of equivalent digests in `src/stickler/digests.yaml` let an entry under an earlier digest be renamed on first use, but only along a chain that ends at the current digest, so edits that do not change behaviour never cost a recomputation and a real change never inherits old results. The device is recorded in `meta.json` instead of the cache key. Together with comment-insensitive adapter digests this is one cache migration after the running MDB benchmark has finished; existing entries are moved to their new keys, nothing is recomputed.
- **`stickler remote`:** copies code, the needed audio and the cache to the pod via rsync over SSH, sets up the CUDA environments, runs a config, copies new cache entries back and, if a `RUNPOD_API_KEY` is set, stops the pod. Secrets (Hugging Face token, API key) are passed as environment variables only and never written to disk or the repo. No new harness dependencies (rsync, ssh, urllib).

### Later: GTK interface (not part of v1)
> Now specified module by module under [GTK application](#gtk-application); the notes below are the original wishes.

- GTK 4 + libadwaita via PyGObject, separate package `stickler-gtk` that only uses `stickler.api`.
- For this to work, v1 needs: a public API in `stickler/api.py` (`run_benchmark`, `evaluate`, `transcribe_song`, `notate`) with progress callbacks and cancellation support, no `print`s in the logic (logging instead), and results as data objects, not only as files.
- **Design together first:** before any GTK code, the owner and Claude design the interface together, following current design principles, above all the GNOME Human Interface Guidelines (libadwaita patterns, adaptive layout, accessibility). Mockups first, then implementation.
- Features requested by the owner:
  - **Two modes instead of a model choice:** "Fast" and "Quality" (pipelines decided after the benchmark).
  - **Readable sheet music:** fold repeated bars and passages into repeat signs (done in the command line tool for release 2: `notate` simplifies nearly equal bars and writes repeat signs; `--no-simplify`, `--no-repeats`).
  - **Beams in the MusicXML (owner, 2026-11-14):** `notate` writes beams itself, one group per beat and voice, for every reader of the file. Verovio, the candidate for showing the sheet inside the app (`docs/ideas/gtk-music-stand.md`), does not beam on its own; MuseScore follows the written beams.
  - **Export drum track:** a button that saves the separated drum stem (the pipeline produces it anyway) as WAV or FLAC, next to the sheet music export. The API returns the stem path as part of the result, e.g. `transcribe_song(...).stem`.

## Commands
```bash
uv sync                                         # harness environment
uv run pytest -q                                # tests
uv run ruff check --fix . && uv run ruff format .   # lint/format
uv run stickler setup --adapter adt_str --device rocm   # build adapter env (cpu|rocm) + load weights; without --adapter: all
uv run stickler doctor                          # checks GPU, envs, weights, HF login, MuseScore
uv run stickler fetch mdb                       # fetch MDB Drums into data/mdb/
uv run stickler run   --config config/benchmark.yaml --device auto   # compute matrix (cached)
uv run stickler eval  --config config/benchmark.yaml        # metrics → results/metrics.csv
uv run stickler report                                       # → results/report.html
uv run stickler align [song]                                 # check own references, verify + click.wav
uv run stickler bar-lines [song]                             # the sheet's bar lines against the own songs' scores
uv run stickler notate song.mp3 --pipeline demucs+adtof --drums drums.flac   # → MusicXML (+ PDF via MuseScore), drum track
uv run stickler piano song.mp3 --out out/                    # → out/piano.mid, out/piano.wav (module `piano-adapter`)
```

## Project Structure
```
SPEC.md, CONSTRAINTS.md, README.md
pyproject.toml                 # harness package "stickler"
src/stickler/
  api.py                       # public API (for CLI and later GTK app)
  cli.py                       # thin typer CLI on top of api.py
  adapters.py                  # subprocess call + adapter contract
  classes.py                   # GM pitch → class mapping (5/3 classes)
  datasets/mdb.py, own.py      # loaders → unified reference (onsets per class)
  align.py                     # score beats → audio beats
  barlines.py                  # the score's bar lines against the sheet's
  evaluate.py                  # mir_eval metrics
  report.py                    # CSV + HTML
  notation.py                  # quantization + MusicXML
config/benchmark.yaml          # active separators/transcribers/datasets
src/stickler/classes.yaml      # mapping table (in the package, so the installed app has it)
adapters/separators/<id>/      # pyproject.toml + run.py + README.md (source, license, version)
adapters/transcribers/<id>/
adapters/beats/beat_this/
adapters/_common/             # shared helpers: device selection, meta.json, timing
references/own/<song>.yaml                 # title, path to recording, manual exclusions
data/own/<song>/score.mid, aligned.json, click.wav   # score (musescore.com) and alignment, not in the repo
tests/                         # pytest, mirrors src/stickler/
docs/adr/                      # Architecture Decision Records
data/ cache/ results/          # gitignored
```

**Adapter contract** (binding):
```bash
uv run --project adapters/<stage>/<id> python adapters/<stage>/<id>/run.py --in <audio> --out <dir>
```
- Separator → `<dir>/drums.wav`
- Transcriber → `<dir>/drums.mid` (GM drum pitches, channel 10)
- Beats → `<dir>/beats.json` (`{"beats": [...], "downbeats": [...]}`)
- All → `<dir>/meta.json` (`{"adapter", "version", "device", "seconds", "peak_rss_mb"}`)
- Options: `--device auto|cpu|gpu`
- Exit code ≠ 0 means error. The harness logs it and keeps going.
- Optional in the adapter `pyproject.toml`:
  - `[tool.stickler] input = "stem"`: The transcriber only accepts separated drum stems and is not combined with `none` (e.g. ADT_STR).
  - `[tool.stickler] instrument = "piano"` (default `"drums"`, since 2026-12-06, module `piano-adapter`): a piano separator writes `<dir>/piano.wav`, a piano transcriber `<dir>/piano.mid`. A separator and a transcriber of different instruments are refused before anything runs, in a pipeline and in the benchmark's matrix.
  - `[tool.stickler.rocm]`: GPU variant (ADR 0003).
- `config/benchmark.yaml` → `timeout`: time limit per adapter call. Exceeding it counts as a "time limit" error.
  Per stage, either fixed seconds (`separators: 1800`) or relative to the audio duration
  (`transcribers: {factor: 10, min: 120}` = 10 × song length, at least 120 s; duration via `ffprobe`).

**Own songs (reference and quality criteria):**
- Score as MIDI from musescore.com (repeats written out); `stickler align` lays it onto the recording via Beat This! and the rhythm patterns of the Demucs stem, using DTW (`src/stickler/align.py`).
- Not scored: audio with no counterpart in the notes, gaps in the score where the audio contains playing (≥ 1 bar), manual exclusions from the YAML. Notes in these areas count neither for the reference nor for the models.
- A song only enters the benchmark if it meets all criteria (user requirement: only at least good references). Checked without a transcription model, using onsets from the spectral flux of the Demucs stem (detector lead of 11 ms, measured on MDB and corrected):

| Criterion | Threshold | Calibration on MDB (correct references, Demucs stem) |
|---|---|---|
| Paired note beats that sit within ±70 ms of a Beat This! beat | ≥ 95% | – |
| Note hits with an onset in the stem (±50 ms) | ≥ 85% | median 98%, worst 88.5% |
| Clear onsets (strongest 20%) with a note hit (±50 ms) | ≥ 90% | median 100%, worst 92% |
| Evaluated music: first to last reference note, minus excluded regions | ≥ 120 s | – |

Score passages without a counterpart in the recording (e.g. repeats the transcriber added) are dropped from the reference and reported for information only. They are no reason to fail (owner's rule, 2026-11-12). The share of clear onsets in excluded regions is also info only. If the automatic checks are fooled (e.g. bass bleeding into the Demucs stem of a ballad), the owner may approve a song after listening to its `click.wav`: `approved_by_ear: "<reason>"` in the song's YAML. Failed checks stay visible in `aligned.json`.

## Code Style
ruff with default rules and line length 100. Type hints throughout, `dataclass`es instead of dicts for domain objects, no global state. Code, comments, docstrings, user-facing messages and documentation in English (since 2026-11-12); the project owner is addressed in German.
```python
@dataclass(frozen=True)
class Onsets:
    """Onset times in seconds per instrument class."""

    by_class: dict[str, np.ndarray]


def score(ref: Onsets, est: Onsets, window: float = 0.05) -> dict[str, PRF]:
    """Precision/recall/F1 per class according to mir_eval.onset (default: ±50 ms)."""
    return {
        cls: PRF(
            *mir_eval.onset.f_measure(ref.by_class[cls], est.by_class.get(cls, EMPTY), window)
        )[::-1]
        for cls in ref.by_class
    }
```

## Testing Strategy
- **pytest**, tests under `tests/`, test first (red → green → refactor).
- Unit tests without models or network: `classes`, `evaluate`, `align`, `notation`, dataset loaders (with mini fixtures in `tests/fixtures/`).
- Adapter smoke tests (`pytest -m adapters`, not in the default run): 10 s test audio; checks for valid MIDI and `meta.json`.
- Coverage ≥ 85% for `src/stickler/` except `cli.py` (95% until 2026-12-05; lowered by the owner, CONSTRAINTS.md).
- Mutation testing (mutmut) of the core's new code only when the owner asks for it, not before a release (owner, 2026-12-08: "Keine Mutationtest vor Releases"; ADR 0009). A run then aims for ≥ 85 % of the mutants of the functions changed since the newest release tag. Hypothesis properties where the code has a real invariant.

## Boundaries
- **Always:** number releases sequentially (1, 2, 3 …, tag `vN`, ADR 0006); tests before every commit; one commit per task; the source (official README/paper, version/commit hash) in the adapter README; document the license of every model.
- **Ask first:** new harness dependencies; adding or removing a model candidate; changing scoring parameters (tolerance window, class mapping); larger downloads (> 2 GB).
- **Never:** commit audio, datasets or model weights; use proprietary or closed-source services; weaken or skip tests to make them pass; use the archived facebookresearch/demucs.

## Success Criteria
1. `evaluate`: a reference compared against itself yields F1 = 1.0. An onset shifted by 60 ms counts as an error; one shifted by 40 ms counts as a hit.
2. For all 23 MDB Drums tracks, every active separator × transcriber combination yields a MIDI file or a logged error with its cause.
3. `results/metrics.csv` and `results/report.html` contain, per combination and dataset: P/R/F1 per class (5- and 3-class), micro and macro F1, runtime, RTF and peak RAM, plus a ranking.
4. At least one own song passes the quality criteria (click-check WAV present, checked by ear by the user) and is included in the report.
5. `stickler notate` produces MusicXML for an own song that opens in MuseScore 4 without errors and contains the time signature and drum notation.
6. A dummy adapter can be integrated with a new folder and a config entry without changes to `src/` (verified by a test).
7. A second `run` without changes recomputes nothing (cache hits).
8. `stickler doctor` detects the Radeon 840M. At least the Torch adapters (Demucs, RoFormer, ADT_STR, MuScriptor) run with `--device gpu`. Results deviate from CPU runs by at most 0.01 F1. CPU vs. GPU runtimes are shown in the report.
9. The CLI contains no logic beyond argument parsing and output. Everything runs through `stickler.api` (verified by a test), so the GTK interface can build on it later.

## Release 3: Error analysis (honest numbers)

> Status: **done**, released as release 3 on 2026-11-14 (approved by the owner on 2026-11-14,
> blind judgement included).

### Objective
**Honest numbers for Fast and Quality.** The F1 values on the own songs count every
disagreement with the reference as a model error, but the references are third-party
transcriptions, aligned automatically. Release 3 estimates how much of the measured error is
really the reference's, and reports Fast and Quality with that taken into account.

User stories:
- As the owner, I want to know how good Fast and Quality really are on my music, not only how
  well they agree with musescore.com transcriptions.
- As the owner, I want to see what kind of errors the models make per drum (missed, invented,
  confused with another drum, slightly off time), so the numbers can be read correctly.
- As the owner, I want to judge a sample of error spots by ear in about an hour, without
  knowing whether the reference or the model claims the hit.

Scope: the 25 own songs, Fast (`none+adtof`) and Quality (`combo+quality`). Not in scope:
changing references or the scoring (±50 ms, 5 classes), new models, MDB/ENST (they have
studio-exact references).

### Method
1. **Error breakdown per song, pipeline and class.** Every false negative (reference hit
   without a match) and false positive (estimated hit without a match) from `evaluate.score`
   gets exactly one category, in this order:
   - *confused*: a false negative of class A and a false positive of class B ≠ A within ±50 ms
     (one-to-one, like mir_eval's matching); counted as a pair A → B;
   - *off time*: a false negative and a false positive of the same class 50–100 ms apart;
   - *missed* (remaining false negatives) and *invented* (remaining false positives).
   The categories add up exactly to fn and fp of `evaluate.score`.
2. **Sample of spots, drawn once before listening.** A spot is (song, time, class, side):
   side `ref` = the reference claims a hit the pipeline did not find, `est` = the pipeline
   claims a hit the reference does not have. Spots come from the union of the Fast and
   Quality errors (they share hi-hat and cymbals). 100 spots: per class 10 `ref` and
   10 `est`, uniform at random, fixed seed, random order. The sample is never redrawn after
   listening.
3. **Blind judgement.** For each spot the owner hears a ~4 s snippet (drum stem and mix around
   the spot, once plain and once with a click at the moment in question) and, as often as
   needed, a 1.25 s loop of just the spot, also at half speed. The music is on the left
   channel, the click alone on the right, as in `align`'s click.wav (trial on 2026-11-14: a soft
   marker mixed into the music was inaudible; the loop at half speed made the spot judgeable).
   Owner's wish after the trial: every spot starts right away as the half-speed loop and runs
   until the answer; the passage (r) and normal speed (l) stay available.
   The owner answers one question: "Is there a <class> hit at the marker?" — *yes*, *no* or
   *unclear*. The owner is not told whether reference or model claims it.
4. **Correction.** A `ref` spot judged *no* and an `est` spot judged *yes* are reference
   errors. Per class, the shares of reference errors among `ref` and `est` spots
   (r_ref, r_est) correct the counts of each pipeline: fn' = fn · (1 − r_ref),
   tp' = tp + fp · r_est, fp' = fp · (1 − r_est). Reported: measured F1, corrected F1 with a
   95 % bootstrap interval over the verdicts, and the share of *unclear* (not counted; bounds
   with *unclear* counted either way). Shares come only from the spots in a pipeline's own
   error set.
5. **Known limit, stated in the report:** hits where reference and model are wrong in the same
   way (both claim a hit that is not there) are invisible to this method; with ~10 spots per
   class and side, per-class intervals are wide (about ±30 points), the pooled estimate is
   about ±10 points.

### Commands
```bash
uv run stickler errors --config config/own.yaml   # breakdown → results/own/errors.csv + table
uv run stickler listen                            # draw the sample once, then judge spot by spot
                                                  # (each spot loops at half speed until the
                                                  #  answer y / n / u; r = whole passage,
                                                  #  l = normal speed, s = half speed again,
                                                  #  q = quit; resumes where it stopped)
uv run stickler eval --config config/own.yaml     # also writes the corrected scores once
                                                  # verdicts exist → results/own/corrected.csv
uv run stickler report                            # report.html shows breakdown and corrected F1
```
Snippets are played with `ffplay` (part of ffmpeg, already required); no new dependencies.

### Project structure (additions)
```
src/stickler/errors.py         # categorise errors, draw the sample, correct the counts
src/stickler/listen.py         # snippets (drum stem + mix + marker) and the judging loop state
src/stickler/api.py            # error_breakdown(), draw_sample(), record_verdict(), corrected_scores()
src/stickler/cli.py            # `errors`, `listen` (thin, as always)
tests/test_errors.py, tests/test_listen.py
data/own/_listening/sample.csv    # the drawn spots (gitignored, never redrawn)
data/own/_listening/verdicts.csv  # the owner's answers (gitignored)
data/own/_listening/*.wav         # snippets of commercial recordings (gitignored, never published)
docs/report.md                    # new section "Errors and reference quality"
```

### Code style
As in the rest of the harness, e.g.:
```python
@dataclass(frozen=True)
class Spot:
    """One error spot to judge by ear: does `cls` have a hit at `time` in `song`?"""

    song: str
    time: float
    cls: str
    side: Literal["ref", "est"]  # who claims the hit: the reference or a pipeline
    pipelines: frozenset[str]  # pipelines whose error set contains this spot
```

### Testing strategy
- Unit tests with synthetic onsets: every category, the one-to-one pairing of confusions, the
  categories summing to fn/fp of `evaluate.score`, the seeded sample (same seed → same spots,
  10/10 per class and side, union of pipelines), the correction formula on hand-computed
  counts, resuming a half-judged sample.
- `listen`: snippet cutting and marker placement tested on a generated WAV; the playback
  command is injected, so tests never play sound.
- Coverage stays ≥ 95 % (CONSTRAINTS.md).

### Boundaries
- **Always:** draw the sample before listening and keep it; judge blind; report measured and
  corrected F1 side by side, never the corrected value alone; state the limits.
- **Ask first:** changing the sample size or the categories after listening has started; using
  verdicts for anything beyond the estimate (e.g. as exclusions, which would change the
  scoring).
- **Never:** commit snippets, verdicts or reference data; change references or metrics.csv
  because of verdicts.

### Success criteria
1. `stickler errors` writes `results/own/errors.csv` for Fast and Quality; per song and class,
   confused + off time + missed = fn and confused + off time + invented = fp (test and a check
   over all 25 songs).
2. `stickler listen` draws 100 spots (10 `ref` + 10 `est` per class), reproducibly, and resumes
   after quitting; the owner has judged all of them.
3. `results/own/corrected.csv` and the report show, for Fast and Quality: measured and corrected
   macro-F1 and per-class F1 with 95 % intervals, and the share of *unclear*.
4. `docs/report.md` has a section with the breakdown (largest error sources, top confusions)
   and the corrected numbers; section 1 ("In short") quotes measured and corrected values.
5. Existing results are unchanged: `results/own/summary.csv` is identical before and after.

### Gamification of `stickler listen` (owner's wish, 2026-11-14)

> Status: **approved** by the owner on 2026-11-14; part of release 3. The owner starts listening only once the badges are in (Task 29).

**Objective.** Judging 100 spots takes about an hour; badges and a finale make it fun to keep
going. Owner's choice: badges and a big finale, in drummer humour like the README's nonsense
badges (no ranks, sets or streaks).

**Rule above all: the game must not bias the verdicts.**
- Rewards depend only on *that* spots were judged, on time of day, sessions and replays chosen
  on purpose (r, l, s), never on *what* was answered (yes, no, unclear), never on speed.
- Built so by construction: the reward code reads an events log that records "spot n judged",
  "spot replayed on purpose", "session started" with a timestamp, but no answer.
- No feedback per spot (nobody knows the truth, and it would reveal who claims the hit) and no
  interim results; numbers only in the finale, after spot 100.

**Badges** (English, like all messages; shown as a small ASCII banner when earned; `q` and the
end list the collection, e.g. "7 of 11 badges"):

| Badge | Earned when |
|---|---|
| `first hit` | the first spot is judged |
| `warmed up` | 10 spots |
| `quarter note` | 25 spots |
| `neighbours: annoyed` | 50 spots |
| `three-quarter time` | 75 spots |
| `encore` | all 100 spots |
| `night shift` | a spot judged between 0:00 and 5:00 |
| `early bird` | a spot judged between 5:00 and 7:00 |
| `second opinion` | the first spot replayed on purpose (r, l or s) |
| `loop pedal` | 10 replays on purpose in total |
| `comeback tour` | a session on a later day than the previous one |

**Big finale** (after spot 100, and on every later `stickler listen`): a "showdown" of Fast
against Quality with measured and corrected macro-F1 and the per-class winners (needs Task 27),
followed by the full badge collection. After the finale the README's nonsense row gets the badge
`ears: certified` (scripts/badges.py).

**Files.** `src/stickler/rewards.py` (pure: events → earned badges, banner texts),
`data/own/_listening/events.csv` (gitignored), `api.py` (record events, earned badges, finale
data), `cli.py` (banners and finale output only), `tests/test_rewards.py`.

**Testing.** Unit tests for every badge rule with synthetic events (times, days, counts); a test
that `rewards` cannot see verdict values (it only receives events, and events have no answer
field); CliRunner tests for a banner and the finale with a fake API.

**Boundaries.**
- Always: the rule above; badges are earned once and never lost.
- Ask first: any reward that depends on answers, speed or results.
- Never: interim results or per-spot feedback; publishing events or verdicts.

**Success criteria.**
1. Each of the 11 badges is earned exactly at its trigger (tests) and shown once.
2. Nothing in `rewards.py` or `events.csv` can depend on a verdict (test and code review).
3. After spot 100, `stickler listen` shows the showdown with measured and corrected values and
   the collection; the README carries `ears: certified`.

### Resolved questions
1. **Blind judgement** (step 3) instead of hearing reference and model clicks side by side:
   approved by the owner on 2026-11-14. It keeps the owner from favouring either side and lets
   one verdict serve both pipelines.

## GTK application

> Status: capability map **approved** by the owner on 2026-11-14. Module specs are written and
> approved one at a time, in build order. Idea and Verovio test:
> [docs/ideas/gtk-music-stand.md](docs/ideas/gtk-music-stand.md).

A single-window GTK 4 + libadwaita app for drummers who are not technical: drop a song, read the
sheet music in the app, hear the detected hits over the song, correct lightly, export. Fast mode
only in its first version.

### Capability map

| Module id | Responsibility | Depends on | Spec |
|---|---|---|---|
| `engine-api` | Additions to `stickler.api`, no GTK: progress and cancellation for `transcribe_song`, `notate` and `setup_adapters`; song bar → written bar map; correction parameters; audio of the detected hits | – | approved, below |
| `design` | Mockups of every screen, made with the owner, following the GNOME HIG; no code | – | approved, below |
| `app-shell` | Window, open or drop a song, analysis with a step display, export (MusicXML, drum track; PDF with `sheet-view`), recent songs | `engine-api`, `design` | done, below |
| `sheet-view` | Sheet music in the app (Verovio → SVG → librsvg), bar marker, tempo and artist in the window; PDF export through Verovio | `app-shell` | done, below |
| `playback` | Play the song: original / detected / both; the position drives the marker | `sheet-view`, `engine-api` | done, below |
| `corrections` | Side panel with the light corrections; re-engraves | `sheet-view`, `engine-api` | done, below |
| `setup-assistant` | Consent, download of the Fast models with progress, resumable | `app-shell`, `engine-api` | done, below |
| `packaging` | Flatpak and AppImage with every release | all | done, below |

Build order: `engine-api`, `design` (in parallel) → `app-shell` → `sheet-view` → `playback`,
`corrections` → `setup-assistant` → `packaging`.

Out of order on purpose: the Flatpak sandbox trial (can `uv` build a model environment inside
the sandbox?) belongs to `packaging` but runs early, because a failure changes `setup-assistant`.
**Done 2026-11-15, passed** (details in `setup-assistant`, assumption 1): in `org.gnome.Platform//51`
with only the network and one folder, a static `uv` 0.13.8 fetched Python 3.12 itself and built
ADTOF's and Beat This!'s environments; both ran on a clip. ADTOF needs its git dependency as a
GitHub archive, because the runtime has no git.

### Decisions for all modules (owner, 2026-11-14)

- **No GTK code before `design` is approved.** `engine-api` is library work and may run in
  parallel.
- **Languages:** English and German in the first version; strings are translatable from the
  start. How translations are contributed and kept up to date later needs its own answer (no
  outside pull requests today); it is specified in `app-shell`.
  **Spanish is the third language** (owner, 2026-11-15, for the owner's drum teacher from Peru):
  neutral Latin American Spanish, informal "tú" as German "du", drum words as used there
  (bombo, redoblante, platillos). `po/LINGUAS` lists the languages; the tests check every one
  for completeness, kept placeholders and the 360 px width.
  **French is the fourth language** (owner, 2026-11-28; SPEC.md "French"): standard French,
  formal "vous", the apps only (not the website).
- **Coverage:** the app's logic is kept apart from its widgets and falls under the 95% rule;
  pure widget code is excluded like `cli.py`. CONSTRAINTS.md is extended accordingly when
  `app-shell` fixes the paths.
- **Scope:** everything under "Not Doing" in the idea one-pager stays out (Quality mode, editing
  single hits, practice tools, a song library, doubtful-bar marks, developer commands, macOS,
  Flathub).

### Module `engine-api`

> Status: **done**, released as release 4 on 2026-11-14 (approved by the owner on
> 2026-11-14). Plan: `tasks/plan.md` ("GTK application:
> `engine-api`"), tasks 31–40 in `tasks/todo.md`.

#### Assumptions

1. The app calls `stickler.api` in a worker thread of its own process. Callbacks are called on
   that thread; handing them to the GTK main loop is the app's job.
2. The harness can run on the Python the GTK bindings use. Today it is pinned to 3.12, while
   PyGObject on the development machine exists for the system Python 3.14 only, and the GNOME
   Flatpak runtime brings its own Python. The harness pin is widened to 3.12–3.14: a trial
   run of the test suite on 3.14 passed (2026-11-14; 461 of 462, the one failure came from the
   trial not installing the package). The adapters run in their own environments as
   subprocesses, so the app's Python does not matter to them. (Update 2026-11-15, `packaging`:
   the app's three models moved to 3.14 with identical results, their cache rekeyed.)
3. Nothing in `adapters/*/run.py`, `setup.py` or `pyproject.toml` changes, so no cache key
   changes and no rekeying is needed.
4. Corrections are parameters of notation only. They never rerun a model: the transcription is
   cached, so every correction costs well under a second.
5. The detected hits are heard as clicks (three pitches: kick, snare/toms, cymbals, as in
   `align`'s click track). Drum samples are a later decision.
6. Where an installed app keeps environments, weights and cache (today: inside the checkout) is
   not part of this module; it is specified in `setup-assistant` and `packaging`.

#### Objective

Give the app everything it needs from the library, so that no GTK module has to reach around
`stickler.api`. Each addition is usable and testable from Python without a display.

1. **Progress.** `transcribe_song`, `notate` and `setup_adapters` accept a `progress` callback.
   The steps of a call are announced up front, then each step reports `started` and `done`
   (with `cached` when nothing had to be computed). Step ids are stable and not translated:
   `separate`, `transcribe`, `beats`, `engrave`, `pdf`; for setup `environment:<adapter>` and
   `weights:<adapter>`.
2. **Cancellation.** The same three functions accept a `cancel` token. Setting it ends the
   running adapter or setup process with its whole process group and raises `Cancelled`. A
   cancelled step leaves no cache entry behind that a later run would take for a result.
3. **Readiness.** `mode_ready("fast")` returns the adapters of a mode that are not set up yet
   (empty: ready), so the app knows when to show the setup assistant. A model missing at
   analysis time raises `SetupMissing` naming those adapters, instead of a failed subprocess.
4. **Bar map.** `notate` also returns, for every bar of the song in played order, its start and
   end in seconds and the number of the written bar it is engraved as (several song bars share
   one written bar inside repeat signs; a multi-bar rest maps to its first written bar).
5. **Corrections.** `notate` accepts `Corrections`: `tempo` (`half`, `normal`, `double`),
   `beats_per_bar` (override of the detected meter), `first_downbeat` (which beat is "one",
   which also sets the pickup), next to today's `simplify` and `repeats`.
6. **Detected hits as audio.** `render_hits(transcription, dest)` writes a mono WAV as long as
   the song with one click per detected hit. The app mixes it with the song.

Not part of this module: byte-exact download progress, any change to models or pipelines,
persistence of a song's corrections, Verovio, audio playback.

#### Commands

```bash
uv run pytest -q tests/test_api.py tests/test_notation.py tests/test_adapters.py   # this module's tests
uv run --python 3.14 pytest -q          # the harness on the GTK bindings' Python
scripts/check.sh fast                   # after changes
scripts/check.sh task                   # before every commit
uv run stickler notate song.flac        # unchanged for the user; prints the steps as they run
```

#### Project structure (additions)

```
src/stickler/api.py        # Step, Progress, CancelToken, Cancelled, SetupMissing, Corrections,
                           # BarTime; mode_ready, render_hits; new parameters on the three functions
src/stickler/notation.py   # bar map next to the MusicXML; tempo, meter and downbeat corrections
src/stickler/adapters.py   # process groups end on cancel (today: on timeout only)
src/stickler/cli.py        # notate and setup print the steps (still no logic)
tests/test_api.py, test_notation.py, test_adapters.py
```

#### Code style

As the rest of the harness: frozen dataclasses for results, keyword-only options, no `print` in
the library. The shape the app will use:

```python
cancel = api.CancelToken()


def on_step(step: api.Step) -> None:  # called on the worker thread
    log.info("%s %d/%d %s", step.id, step.index, step.total, step.state)


result = api.notate(
    song,
    pdf=False,
    corrections=api.Corrections(tempo="half", first_downbeat=2),
    progress=on_step,
    cancel=cancel,
)
bar = next(b for b in result.bars if b.start <= position < b.end)
marker.show(bar.written)
```

#### Testing strategy

- Test first, without models or network, with the dummy adapters the existing tests use.
- Progress: the announced steps equal the reported ones, in order, for Fast, for a pipeline with
  a separator and for a fully cached song.
- Cancellation: a dummy adapter that sleeps is cancelled; the call raises `Cancelled` within a
  second, no process of its group survives, and a second run computes the step again.
- Bar map: built for the songs the notation tests already use (with and without repeats, with a
  pickup, with a multi-bar rest); expanding the written bars along the map gives back every
  song bar.
- Corrections: `half` then `double` returns the original grid; an overridden meter and downbeat
  produce the expected bars; the hits themselves never change.
- `render_hits`: length equals the song's, energy sits at the hit times.
- Coverage stays ≥ 95% for `src/stickler` (CONSTRAINTS.md unchanged by this module).

#### Boundaries

- **Always:** keep `stickler.api` the only entry point; keep every existing call working without
  the new parameters; SPEC before code; one commit per task.
- **Ask first:** widening the Python pin if anything but the version line has to change; new
  harness dependencies; any edit to an adapter's `run.py`, `setup.py` or `pyproject.toml`.
- **Never:** import GTK, Verovio or an audio player in `src/stickler`; change what a model
  computes or how results are cached; weaken a test or CONSTRAINTS.md.

#### Success criteria

1. `notate` on a cached own song with a `progress` callback reports the announced steps in
   order, each `started` then `done`, all marked `cached`; the CLI prints them.
2. Cancelling a running dummy adapter raises `Cancelled` within 1 s, leaves no process behind
   and no cache entry; the next run succeeds.
3. `mode_ready("fast")` lists `adtof` and `beat_this` in a checkout without environments and
   is empty after `stickler setup --adapter adtof` and `--adapter beat_this`.
4. For Eye of the Tiger the bar map has one entry per song bar (110), its times rise without
   gaps, and its written bars are exactly the bars the score shows: the MusicXML has 46
   `<measure>` elements, of which the first four are one multi-measure rest, so 43 bars
   (Verovio's MEI has the same 43; checked 2026-11-14, Task 37). Collapsing the rest's four
   entries into one gives Verovio's expanded timemap in the same order (107 entries).
   Changed 2026-11-19 (owner): a song's first bar is never part of a multi-measure rest. The
   tempo mark stands over bar 1 and the rest's count over its middle, and Verovio drew them
   into each other ("= 9722" for 22 empty bars at ♩ = 97). An empty bar 1 is a whole-bar rest
   of its own and the multi-measure rest starts at bar 2 (two empty bars at the start are two
   whole-bar rests). Eye of the Tiger then has 44 written bars: bar 1, a three-bar rest at
   bar 2, and the 42 after it.
5. Each correction changes the notation of a cached song in under 1 s on the development
   laptop, without starting an adapter (verified by a test that fails if one is started).
6. `render_hits` for a cached own song yields a WAV whose clicks, played with the song, sit on
   the drums (checked by ear by the owner on one song).
7. The harness test suite passes on Python 3.12 and 3.14, and the pin in `pyproject.toml` says
   so.
8. Every existing test passes unchanged; `scripts/check.sh task` is green.

#### Resolved questions (owner, 2026-11-14)

1. **Setup progress in bytes:** this module reports steps only. `setup-assistant` later shows
   bytes on disk against the sizes in `docs/requirements.md`.
2. **Resuming an interrupted setup:** measured on 2026-11-14 (Task 32) on a copy of
   `beat_this` with its own empty uv cache, killed with SIGKILL (the worst case: power cut, or
   cancelling as Task 34 will):
   - **`uv sync`** (fresh: 13 s here, 0.86 GB, of which the PyTorch CPU wheel is 0.75 GB).
     Killed after 3 s and after 7 s, a second `setup` succeeds (7–8 s) and leaves a working
     environment and a clean uv cache. Packages finished before the kill are reused; a package
     being downloaded starts over, so on a slow line an interruption can cost the whole
     PyTorch download again. Acceptable; no fix needed.
   - **Weights via `torch.hub`** (`beat_this`; ADTOF's weights ship in its package). The JKU
     server was down during the test (HTTP 500 on every file, share page up), so the download
     was rerun against a throttled local server with the same `torch.hub` call: a kill leaves
     `<file>.<id>.partial` behind, which is never removed, and a second run downloads the whole
     file again. Acceptable for 80 MB; the stray file is cleaned up by `setup`.
   - **Readiness is misjudged** after an interruption. `doctor` calls an adapter ready when
     `.venv` exists and `weights/` is not empty. A killed `uv sync` leaves a `.venv` without
     packages, and a failed or killed download leaves `weights/hub/checkpoints/` with no
     checkpoint or only a `.partial`, both of which pass. `uv sync --check --offline` tells a
     broken environment from a complete one (exit 1 / 0, 16 ms). Weights count only when
     `setup.py` has finished: the harness writes a marker after it succeeds. Both go into
     Task 35, and `doctor` uses the same check.
   - **The weights' host can be down.** First-run setup depends on third-party servers
     (`cloud.cp.jku.at` for Beat This!, Hugging Face for others). `setup-assistant` must say
     which server failed and offer to retry; whether to mirror the Beat This! checkpoint
     depends on its licence (not checked). (Update 2026-11-15: MIT; the mirror release
     `beat-this-final0` exists, see `setup-assistant`.)
3. **Python:** the harness is widened to 3.12–3.14 now. Raising the adapters is planned for the
   future (`tasks/todo.md`, "Later"), together with a benchmark rerun, because it changes every
   cache key. (Update 2026-11-15: the app's three models moved to 3.14 in `packaging` without a
   rerun, their results identical and the cache rekeyed; the other four stay on 3.12.)

#### Open questions

- Which Python the GNOME runtime ships at the time of `packaging` is not checked yet; the
  3.12–3.14 range covers the development machine and is widened again if needed. (Answered
  2026-11-15: GNOME 51 ships Python 3.14.)

### Module `design`

> Status: **approved** by the owner on 2026-11-14. Mockups: [docs/design/](docs/design/README.md)
> (sources of the design canvas; the owner's canvas is the live copy).

Mockups of every screen, made with the owner in two rounds. No code. The GTK modules build what
is drawn here; a change of a screen is agreed on the canvas first and copied to `docs/design/`.

#### Screens

| # | Screen | Module |
|---|---|---|
| 1 | First start: consent (what is downloaded, sizes, ADTOF's non-commercial licence) | `setup-assistant` |
| 2 | First start: download with the setup steps | `setup-assistant` |
| 3 | First start: a server is not answering (names the server, keeps what is done, retry) | `setup-assistant` |
| 4 | Empty window: drop area, "Open a Song…", recent songs | `app-shell` |
| 5 | Analysis: the steps of Fast, cancel | `app-shell` |
| 6 | Sheet music with the bar marker; playback bar with position, bar number, Song / Hits / Both, volume | `sheet-view`, `playback` |
| 7 | Corrections in a sidebar | `corrections` |
| 8 | Export menu and the "saved" toast | `app-shell` |
| 9 | Main menu with the appearance switch | `app-shell` |
| 10, 11 | Narrow window (400 px): sheet music; corrections as a bottom sheet | all of the above |

#### Decisions (owner, 2026-11-14)

- **Look:** GNOME HIG with libadwaita widgets and colours (accent blue, boxed lists, pill
  buttons, toggle groups); no colours or styles of our own.
- **Appearance:** follows the system by default; the main menu has the three-way switch
  (follow system, light, dark), as GNOME's own apps do. No preferences window for it.
- **App icon (owner, 2026-12-05; before: draft B of 2026-11-15, a page of drum notation with two
  drumsticks):** design W2b, a sound wave that fans out into a staff on a sheet, with two beamed
  eighths on it ("More than one instrument", point 3), drawn to the GNOME HIG (128 px, a darker
  bottom profile, palette colours, a symbolic variant of filled outlines): `packaging/icons/`.
  Its parts are separate layers (paper, wave, notes), so the macOS icon (square layers on a
  background, masked to a rounded rectangle by the system) reuses them.
- **Note size (owner, 2026-11-15):** a "−  100 %  +" row under the appearance switch in the
  main menu, as in GNOME Text Editor; the percentage resets to the window's width. The size
  holds for every song and is remembered. Still no preferences window.
- **Sheet music in dark mode is inverted** (light notes on a dark page, the bar marker stays
  blue), as music readers such as forScore do it; in light mode the page is white.
- **Tempo and time signature stand in the window title**, not on the page (librsvg cannot draw
  Verovio's tempo glyph, see the idea one-pager).
- **Corrections are a sidebar** next to the sheet (a bottom sheet in a narrow window), grouped
  "Beat" (tempo half / as detected / double, beats per bar, first "one") and "Easier to Read"
  (simplify, repeat signs), with "Back to Detected".
- **Playback:** what to hear is Song / Hits / Both; a volume button opens one slider for the song
  and one for the detected hits.
- **Export menu (owner, 2026-11-15):** MusicXML keeps a line on what it is for; the drum track's
  line names only the format ("As FLAC or WAV"), its name says the rest.
- **Export of the drum track announces its cost** before it starts: Fast does not separate the
  drums, so the export runs Demucs (CPU: about 1.84× the song's length) and downloads it once
  (about 1.2 GB).
- **Narrow windows** are part of v1: the header keeps icon buttons only, the playback bar takes
  two rows, the corrections become a bottom sheet.
- **One step list** for setup and analysis: done, running, waiting, each with a short line of
  what it does; model names appear only in setup.
- **Copy:** English source strings, written for drummers, not for developers; German comes
  through translation (`app-shell`).

#### Open questions

- Keyboard shortcuts (play/pause, next/previous bar, open, export) are listed in the main menu
  but not designed; `app-shell` defines them.
- The app icon (GNOME style, `tasks/todo.md`) is not part of these screens.

### Module `app-shell`

> Status: **done** (Checkpoint I). Approved by the owner on 2026-11-14. Plan: `tasks/plan.md`
> ("GTK application: `app-shell`"), tasks 41–48 in `tasks/todo.md`.

#### Assumptions

1. **App ID `ng.tshia.Stickler`** (the owner's domain `tshia.ng`, owner's choice 2026-11-14). It
   names the desktop file, the settings and later the Flatpak. Flathub would ask to verify the
   domain (a token under `https://tshia.ng/.well-known/`); our own Flatpak does not.
2. **Same repository, own package:** `src/stickler_gtk/` next to `src/stickler/`, started with
   `stickler-gtk`. It calls only `stickler.api`; `src/stickler` stays free of GTK.
3. **GTK comes from the system, not from PyPI.** PyGObject, GTK 4 and libadwaita need the
   system libraries and typelibs. In development the app runs on the system Python 3.14
   (GTK 4.22, libadwaita 1.9, GStreamer 1.28, librsvg, pycairo, checked 2026-11-14) in its own
   environment `.venv-gtk`, made with `--system-site-packages`; in the Flatpak the GNOME
   runtime provides them (runtime 51: Python 3.14.9, libadwaita 1.10). Minimum libadwaita: 1.8
   (the shortcuts dialog, which replaces the deprecated `Gtk.ShortcutsWindow`; toggle groups
   are 1.7, the bottom sheet 1.6).
4. **Logic apart from widgets:** `stickler_gtk/logic/` imports no GTK (window states, steps →
   labels, recent songs, export names and costs, settings) and falls under the 95% coverage
   rule; `stickler_gtk/ui/` holds the widgets and is excluded like `cli.py`. Widgets are built
   in Python (no Blueprint or `.ui` files, so no build step and one string extractor).
5. **Analyses run in a worker thread**; `progress` callbacks reach the window through
   `GLib.idle_add`. The main loop never waits for a model.
6. **The sheet music is not part of this module.** After an analysis the window shows the
   result page with title, artist, tempo and meter in the header and the export menu; the page
   body is a placeholder until `sheet-view`. The PDF export comes with `sheet-view`, made with
   Verovio (owner's decision 2026-11-14), so it needs no MuseScore.
7. **Where models and the cache live** is not decided here: `app-shell` reads both from one
   function (today: the checkout's folders), which `setup-assistant` and `packaging` change.
8. **Before `setup-assistant` exists**, a missing model (`api.SetupMissing`) shows a page that
   names the models and the `stickler setup` command.

#### Objective

The window around everything else: open or drop a song, watch the analysis, export the
results, come back to recent songs. For drummers who are not technical, in English and German,
in light and dark, wide and narrow (screens 4, 5, 8 and 9 of `design`).

1. **Open a song** by dropping it on the window or with "Open a Song…" (file chooser filtered
   to audio). Anything else dropped gives a toast ("Not an audio file").
2. **Analysis** in Fast mode with the step list (done, running, waiting) and "Cancel"; cancel
   returns to where the user came from. A cached song skips straight to the result.
3. **Errors** as pages, in the user's words: a model not set up, an analysis that failed
   (with "Try Again" and the technical message folded away), a file that cannot be read.
4. **Export** from the header's menu: MusicXML, and the drum track. The drum track names its
   cost first (about 1.84× the song's length on the CPU and a one-time download of about
   1.2 GB, as long as Demucs is not set up) and then runs as a step list with "Cancel". A toast
   says where the file went and offers "Open".
5. **Recent songs:** the last ten, newest first, on the empty window. A song whose file is gone
   is shown as missing and can be removed.
6. **Appearance:** follow the system, light or dark, chosen in the main menu and remembered.
7. **Languages:** every string goes through gettext; German is complete in the first version.
   The app follows the system's language, as GNOME apps do; there is no switch inside the app
   (owner, 2026-11-15). Starting it with `LANGUAGE=en` (or `flatpak run --env=LANGUAGE=en …`)
   overrides it.
   Translations come in through Weblate later (owner's decision 2026-11-14): Weblate commits
   `po/*.po` to the repository, so outside pull requests stay off.
8. **Keyboard:** every action is reachable by keyboard, and the shortcuts window lists them.
   GNOME HIG standard shortcuts (checked 2026-11-14): Ctrl+O open, Ctrl+W close the window
   (since 2026-11-18, owner: first the song, back to the empty window, as "Close Song" in the
   main menu; then the window),
   Ctrl+Q quit, Ctrl+? shortcuts, F10 main menu. Not in the HIG but common: Escape cancels an
   analysis or export, Ctrl+E opens the export menu (as in GIMP). Later modules use F9 for the
   corrections sidebar (HIG "side pane") and Space for play/pause.
9. **As few sandbox permissions as possible** (owner, 2026-11-14), so the code never needs more
   than the Flatpak grants:

   | Permission | Why | Module |
   |---|---|---|
   | `--socket=wayland`, `--socket=fallback-x11`, `--share=ipc` | Show a window (X11 only where there is no Wayland) | `app-shell` |
   | `--device=dri` | Drawing on the GPU; without it GTK draws on the CPU, slower | `app-shell` |
   | `--share=network` | Downloading the models on first start and Demucs for the drum track; the analysis itself runs offline | `setup-assistant` |
   | `--socket=pulseaudio` | Playback (PipeWire through its PulseAudio interface) | `playback` |

   No file system access: songs come in through the file chooser and drag and drop, which
   go through the document portal; exports go out through the save dialog; "Open" in a toast
   and opening a file in another app use the OpenURI portal. Models, environments and the
   cache stay in the app's own folder (`~/.var/app/ng.tshia.Stickler/`). No GPU compute
   (ROCm/CUDA would need `--device=all`): Fast takes about 15 s on the CPU. No access to other
   programs (no `flatpak-spawn --host`).

Not part of this module: the sheet music and the bar marker (`sheet-view`), playback and volume
(`playback`), the corrections sidebar (`corrections`), the setup assistant (`setup-assistant`),
the PDF export (with `sheet-view`), the app icon, Flatpak and AppImage (`packaging`).

#### Commands

```bash
scripts/gtk.sh                          # build .venv-gtk on the system Python if needed, start the app
LANGUAGE=de scripts/gtk.sh              # the app in German
scripts/gtk.sh test                     # widget smoke tests (pytest -m gtk) on the system Python
uv run pytest -q tests/gtk              # logic tests, no GTK needed (part of check.sh)
scripts/i18n.sh                         # strings → po/stickler.pot, merged into po/de.po
scripts/check.sh task                   # before every commit
```

#### Project structure (additions)

```
src/stickler_gtk/__init__.py
src/stickler_gtk/main.py           # Adw.Application ng.tshia.Stickler; entry point stickler-gtk
src/stickler_gtk/logic/            # no GTK: session.py (states), steps.py (labels), recent.py,
                                   # exports.py (names, costs), settings.py, paths.py
src/stickler_gtk/ui/               # window.py, pages (empty, analysing, result, error),
                                   # export_menu.py, shortcuts.py
po/stickler.pot, po/de.po            # scripts/i18n.sh finds the sources itself (git ls-files)
packaging/ng.tshia.Stickler.desktop   # later also metainfo, icon, Flatpak manifest
scripts/gtk.sh, scripts/i18n.sh
tests/gtk/                         # logic tests; test_widgets.py marked `gtk`
```

Recent songs and settings are JSON files under the XDG folders (`GLib.get_user_data_dir()` and
`get_user_config_dir()`, `stickler/`), which the Flatpak maps into its sandbox by itself.

#### Code style

As the harness: frozen dataclasses for state, no `print`, English identifiers and comments,
user-facing strings only through `_()`. The logic decides, the widgets show:

```python
# logic/session.py: no GTK import
@dataclass(frozen=True)
class Analysing:
    song: Path
    steps: tuple[StepRow, ...]  # label, detail, state: "done" | "running" | "waiting"


def on_step(state: Analysing, step: api.Step) -> Analysing:
    """The next state after a progress report; pure, tested without GTK."""


# ui/window.py
def _on_progress(self, step: api.Step) -> None:  # called on the worker thread
    GLib.idle_add(self._show, session.on_step(self._state, step))
```

#### Testing strategy

- Logic first and without GTK: state changes from `api.Step`, cancel and errors; labels for
  every step id; recent songs (order, limit, missing files, a damaged JSON file); export names
  and the drum track's cost from the song's length; settings. These run on Python 3.12 and 3.14
  in `check.sh` and count for coverage.
- Widgets: a few smoke tests marked `gtk` on the system Python (the window opens, each page
  shows, a fake `stickler.api` drives an analysis to the result); not part of the default run,
  like the `adapters` tests, because CI has no display.
- Translations: a test fails if a `.py` file under `stickler_gtk` has a string literal shown to
  the user without `_()`, or if `po/de.po` misses a string from `po/stickler.pot`.
- By hand on the development laptop: drop a cached and an uncached own song, cancel, export,
  German, dark, a 400 px window.

#### Boundaries

- **Always:** only `stickler.api` from the app; models only in the worker thread; every user
  string through `_()`; screens as in `design`, or agree the change on the canvas first.
- **Ask first:** any sandbox permission beyond the table in Objective 9; a new dependency
  (Blueprint, a GTK test library); changing the mockups; the
  CONSTRAINTS.md lines for `stickler_gtk` (proposed: logic in the 95% rule, `ui/` excluded).
- **Never:** import GTK in `src/stickler` or in `stickler_gtk/logic`; block the main loop;
  logic in widget code; strings shown to the user without translation; read or write a file
  outside the app's folder except through a portal (file chooser, drag and drop, save dialog).

#### Success criteria

1. `scripts/gtk.sh` opens the empty window (screen 4) on the development laptop; dropping or
   opening an uncached own song shows the analysis (screen 5) and ends on the result page; a
   cached song reaches it in under 1 s.
2. "Cancel" during an analysis returns to the previous page within 1 s, and no model process
   is left (as `engine-api` criterion 2).
3. Export of MusicXML and of the drum track writes the files; the drum track names its cost
   before it starts and can be cancelled.
4. Recent songs survive a restart, keep the newest ten, and a missing file can be removed.
5. The appearance switch works and is remembered; dark mode follows the system by default.
6. With `LANGUAGE=de` every visible string is German; the translation test passes.
7. At 400 px width every page of this module is usable without horizontal scrolling.
8. Every action works by keyboard; the shortcuts window lists them.
9. `scripts/check.sh task` is green, with `stickler_gtk/logic` at ≥ 95% coverage; no GTK
   import in `src/stickler` or `stickler_gtk/logic` (a test checks it).

#### Open questions

- The Weblate project is set up by the owner (account, access to the repository) when the
  first outside language is wanted; until then only German, translated in the repository.
- Whether recent songs can be reopened after a restart inside the Flatpak depends on the
  document portal keeping the access granted through the file chooser or drag and drop; to be
  checked in the early Flatpak sandbox trial (`packaging`). If it does not, a recent song
  whose result is cached still opens (the cache is the app's own), and only a new analysis
  asks for the file again.

#### Resolved questions (owner, 2026-11-14)

- "Open in MuseScore" (screen 8) moves to `sheet-view`, next to the PDF. It becomes "Open
  With…", the system's own app chooser (OpenURI portal) on the MusicXML file, which needs no
  permission; starting MuseScore directly from the sandbox would need access to the host.

### Module `sheet-view`

> Status: **done** (Checkpoint J). Approved by the owner on 2026-11-15 (Verovio as a new
> dependency of the app included). Plan: `tasks/plan.md` ("GTK application: `sheet-view`"), tasks 49–54 in
> `tasks/todo.md`.

#### Assumptions

1. **Verovio 6.4.1** (PyPI, 2026-11-03; LGPL-3.0; actively maintained, last push 2026-11-12;
   `cp310-abi3` wheels, so one wheel serves Python 3.12 to 3.14) engraves the app's MusicXML
   into SVG pages. It is a dependency of the app only: a uv dependency group `app`, synced by
   default (so the logic tests run in CI) and by `scripts/gtk.sh`; `src/stickler` never imports
   it. Used unmodified through its Python module, as the LGPL allows; the About dialog names it.
2. **Drawing:** librsvg renders each SVG page into a widget; the bar marker is drawn on top with
   cairo. Bar rectangles come from the staff lines in Verovio's SVG, not from librsvg, whose
   rectangles are wrong for bars with dotted notes (Verovio test, idea one-pager).
3. **The marker follows song time:** a position in seconds → the song bar (`Notation.bars`) →
   its written bar number → that bar's measure in Verovio's output (a multi-measure rest is one
   measure, as the bar map already says). `playback` will drive it; in this module a click on a
   bar marks it, and the window exposes the position call for `playback` and the tests.
4. **The Leipzig font ships with the app** (owner, 2026-11-15), so librsvg draws Verovio's
   tempo mark: `Leipzig.ttf` from Verovio's tag `version-6.4.1` (SIL Open Font License) in
   `packaging/fonts/` with its licence. librsvg finds fonts through fontconfig only (checked
   2026-11-15: loading it into Pango's font map did not reach librsvg, nor did the WOFF2 inside
   Verovio's `Leipzig.css`; a font folder in fontconfig did). Development: `scripts/gtk.sh`
   copies it into `.venv-gtk/share/fonts` and points `FONTCONFIG_FILE` at a config that adds
   that folder; the Flatpak installs it to `/app/share/fonts`.
5. **Layout** (owner, 2026-11-15): pages one under the other, the page as wide as the window;
   Ctrl+plus, Ctrl+minus, Ctrl+scroll zoom, Ctrl+0 back to the window's width. Verovio lays the
   bars out anew for the width (a short pause after resizing, not on every pixel).
6. **Dark style:** the page is inverted (light notes on a dark page); the marker stays blue.
7. **PDF export** comes here (owner, 2026-11-14): Verovio's pages at A4, drawn with librsvg into
   a cairo PDF; no MuseScore. "Open With…" offers the system's app chooser for the MusicXML
   (OpenURI portal, no permission).

#### Objective

The result page shows the sheet music (design screen 6, without the playback bar, which is
`playback`): readable at any window width, in light and dark, with the bar marker, and exports
it as PDF.

1. After an analysis (or a correction, later) the page shows the engraved song; title, artist,
   tempo and meter stay in the header.
2. Width and zoom as in assumption 5; scrolling is vertical only.
3. A click on a bar marks it; the position call marks the bar sounding at a time and scrolls it
   into view when it is off screen.
4. The export menu gains "Sheet Music (PDF)…" and "Open With…" (design screen 8).

Not part of this module: playback and the volume (`playback`), the corrections (`corrections`),
printing directly (the PDF covers it).

#### Commands

```bash
scripts/gtk.sh                          # the app; now also installs the Leipzig font for it
uv run pytest -q tests/gtk              # logic tests, Verovio included, no GTK
scripts/gtk.sh test                     # widget tests (pytest -m gtk)
scripts/check.sh task                   # before every commit
```

#### Project structure (additions)

```
src/stickler_gtk/logic/engraving.py   # Verovio: MusicXML → SVG pages at a width and zoom;
                                      # the measure of each written bar; its rectangle from
                                      # the staff lines
src/stickler_gtk/logic/marker.py      # song time → song bar → written bar → measure
src/stickler_gtk/ui/sheet.py          # the pages (librsvg) and the marker (cairo)
src/stickler_gtk/ui/pdf.py            # Verovio's A4 pages → PDF with librsvg and cairo
packaging/fonts/Leipzig.ttf, packaging/fonts/OFL.txt
tests/gtk/test_engraving.py, test_marker.py
```

#### Testing strategy

- Logic first, with Verovio and without GTK, on MusicXML that `notation.engrave` writes for
  the notation tests' songs (with repeats, a pickup, a multi-measure rest): every written bar has
  one rectangle inside its page; the rectangles of a system follow left to right; every song
  time inside the song maps to a bar, and the marked measure is the bar map's written bar.
- Eye of the Tiger once by hand and in a slow test: 43 measures, each with a rectangle; the 8
  bars with dotted notes get rectangles as tall as their staff (where librsvg failed).
- Widgets: the page appears after a fake analysis; zoom changes the layout; a click marks a bar.
- PDF: a test renders a short song to PDF and finds one PDF page per Verovio page; by hand the
  tempo mark shows as "♩ = 109", not a box.

#### Boundaries

- **Always:** Verovio only in `stickler_gtk`; layout and bar rectangles in `logic/`; the font
  only through fontconfig.
- **Ask first:** another Verovio version or another music font; changing Verovio's engraving
  options beyond page size, scale and breaks.
- **Never:** Verovio in `src/stickler`; MuseScore for the app's PDF; a sideways scroll bar.

#### Success criteria

1. Eye of the Tiger appears on the result page within 1 s of the result (Verovio and librsvg
   together), as wide as the window, at 360 px and at 1000 px.
2. Zoom works with the keyboard and Ctrl+scroll; Ctrl+0 returns to the window's width.
3. Every one of the 43 written bars of Eye of the Tiger can be marked by a click; marking song
   bar 3 (inside the first multi-measure rest) marks written bar 1 (bar 2 since 2026-11-19,
   when bar 1 left the rest: module `engine-api`, success criterion 4).
4. The position call marks the right bar for every song bar of Eye of the Tiger (110, checked
   against the bar map) and scrolls it into view.
5. In dark style the page is inverted and the marker blue.
6. The PDF export writes A4 pages with the tempo mark drawn correctly; "Open With…" opens the
   system's app chooser for the MusicXML.
7. `scripts/check.sh task` is green, `stickler_gtk/logic` stays at ≥ 95% coverage, and no
   Verovio import exists in `src/stickler`.

#### Open questions

- Whether Verovio's default engraving options read well for drums at small widths (system
  breaks, spacing) is only seen on screen; the owner looks at it in this module's checkpoint.

### Module `playback`

> Status: **done** (Checkpoint K, 2026-11-15). Approved by the owner on 2026-11-15. Plan:
> `tasks/plan.md` ("GTK application: `playback`"), tasks 55–59 in `tasks/todo.md`.

#### Assumptions

1. **GStreamer through PyGObject** (1.28 on the development machine and in the GNOME runtime 51;
   every element and decoder needed checked 2026-11-15: `uridecodebin`, `audioconvert`,
   `audioresample`, `volume`, `audiomixer`, `autoaudiosink`, decoders for FLAC, MP3, Ogg Vorbis,
   Opus, WAV and AAC). One pipeline mixes two sources: the song and the detected hits as clicks.
   Because it is one pipeline, play, pause and seek always move both together.
2. **The clicks** are `api.render_hits` (engine-api): a mono WAV as long as the song, written
   into the app's cache when a result appears (0.18 s for Eye of the Tiger). Drum samples instead
   of clicks stay a later decision.
3. **Song / Hits / Both** mute one source or none; the volume button holds one slider per source
   (design screen 6). The song starts at 70 %, the clicks at 100 %, and the clicks are fuller
   than the CLI's listening clicks: the first ones sat about 3 dB under the song and were too
   quiet (owner, 2026-11-15). The two volumes are remembered for every song (owner, 2026-11-15), like
   the note size; what to hear starts at "Both".
4. **The position drives the marker:** while playing, the window asks the pipeline for its
   position about 20 times a second and calls `show_position` (sheet-view), which marks the
   bar and scrolls it into view.
5. **A click on a bar jumps there** (owner, 2026-11-15): to the start of that written bar's next
   occurrence after the current position; after its last occurrence, back to its first. When
   stopped, the click jumps the same way and does not start playing.
6. **The logic is apart from GStreamer:** `logic/playback.py` holds what to hear and how loud,
   which song bar a jump goes to, and the texts of the bar ("0:06", "Bar 2 of 110"); the
   GStreamer pipeline is a thin wrapper in `ui/player.py`.
7. **Sound in the Flatpak** needs `--socket=pulseaudio` (PipeWire through its PulseAudio
   interface), already listed in `app-shell`'s permission table for this module.

#### Objective

Hear whether the notes are right (design screen 6, narrow screen 10): the song, the detected
hits as clicks, or both, while the marker follows bar by bar.

1. The playback bar under the sheet: play/pause, the time, a position slider to seek, the
   song's length, "Bar n of N", the volume button, and Song / Hits / Both. In a narrow window it
   takes two rows.
2. Song / Hits / Both and the volumes change what is heard at once, without restarting.
3. The marker follows the bar that sounds; a click on a bar jumps there (assumption 5).
4. Keyboard: Space plays and pauses, Left and Right go one bar back or on, Home goes to the start.
5. At the end of the song playback stops; Space plays it from the start again. Opening another
   song, closing the window or quitting stops the pipeline.

Not part of this module: loops, slower playback, muting single drums (practice tools, "Not
Doing"), drum samples.

#### Commands

```bash
scripts/gtk.sh                          # the app with playback
uv run pytest -q tests/gtk              # logic tests, no GStreamer needed
scripts/gtk.sh test                     # widget tests and one real pipeline (fake sink)
scripts/check.sh task                   # before every commit
```

#### Project structure (additions)

```
src/stickler_gtk/logic/playback.py    # hear mode and volumes, bar jumps, bar and time texts
src/stickler_gtk/logic/paths.py       # + where the clicks WAV of a song goes
src/stickler_gtk/logic/settings.py    # + the two volumes
src/stickler_gtk/ui/player.py         # the GStreamer pipeline: two sources, a mixer, a sink
src/stickler_gtk/ui/playbar.py        # the playback bar and the volume popover
tests/gtk/test_playback.py
```

#### Testing strategy

- Logic without GStreamer: the volumes of each source for Song / Hits / Both; the jump target
  for a written bar from any position, across repeats and after the last occurrence; the bar
  and time texts; remembered volumes (missing or bad values fall back).
- A real pipeline in a widget test, with a fake audio sink and a generated song: it plays, its
  position advances, a seek lands within 50 ms, and setting it to NULL leaves nothing running.
- Widgets: the bar's controls drive a fake player; a click on a bar seeks to the expected time.
- By hand: Eye of the Tiger with clicks, by ear; Space, arrows, Home; the narrow window.

#### Boundaries

- **Always:** one pipeline for both sources; GStreamer only in `ui/player.py`; the pipeline set to
  NULL on stop, close and quit.
- **Ask first:** drum samples instead of clicks; any practice feature (loop, speed); another
  audio library.
- **Never:** decode or mix audio in the main loop by hand; leave a pipeline playing after the
  window closed.

#### Success criteria

1. Eye of the Tiger plays with its clicks in time with the drums (owner, by ear); pause, resume
   and seeking with the slider work.
2. Song / Hits / Both and both volume sliders change what is heard without a gap or restart.
3. The marker follows the sounding bar within 0.1 s and keeps it in view.
4. A click on a bar inside repeat signs jumps to its next pass; after the last pass to the first.
5. The volumes are the same after a restart.
6. Space, Left, Right and Home work; the narrow window shows the bar in two rows.
7. Closing the window or quitting during playback stops the sound at once; nothing keeps running.
8. `scripts/check.sh task` is green, `stickler_gtk/logic` at ≥ 95% coverage.

#### Open questions

- None.

### Module `corrections`

> Status: **done** (Checkpoint L, 2026-11-15). Approved by the owner on 2026-11-15. Plan:
> `tasks/plan.md` ("GTK application: `corrections`"), tasks 60–64 in `tasks/todo.md`.

#### Assumptions

1. **Corrections are parameters of `notate`** (`api.Corrections`, engine-api): tempo half / as
   detected / double, beats per bar, the first "one", simplify, repeat signs. The transcription
   is cached, so no model runs: measured on Eye of the Tiger 2026-11-15, `notate` takes
   0.17–0.2 s with any correction; Verovio's engraving follows.
2. **Every change applies at once**, without an "Apply" button: the window notates anew in the
   worker thread after a short pause (250 ms, so a few quick clicks on a stepper make one run),
   then engraves. The sheet stays shown meanwhile; a newer change makes an older run's result
   stale (job numbers, as in `app-shell`). A failed run keeps the last sheet and shows a toast.
3. **What follows a correction:** the window title (tempo and meter), the bar map, so the marker
   and the bar clicks of `playback` fit the new bars, and every export (they use the current
   notation). Playback keeps running at the same time; the clicks do not change, because the
   hits do not.
4. **Remembered per song** (owner, 2026-11-15): `$XDG_DATA_HOME/stickler/corrections.json`, next
   to the recent songs, keyed by the song's path. Opening a song notates it with its stored
   corrections; "Back to Detected" removes them. Values that are no longer valid are dropped
   one by one, as in the settings.
5. **The controls** (design screens 7 and 11):
   - Tempo: Half / As Detected / Double (`Adw.ToggleGroup`).
   - Beats per bar: a stepper from 1 to 12, showing the detected number until it is changed.
   - The first "one": a stepper over the beats of the first bar ("Beat 1" … "Beat n", n the
     beats per bar), with the line "Beats before it are a pickup".
   - Simplify ("Nearly equal bars get one pattern") and Repeat signs ("Equal bars are written
     once") as switches.
   - "Back to Detected", insensitive while nothing is corrected.
6. **Where it sits:** a sidebar at the end of the window (`Adw.OverlaySplitView`), opened and
   closed with a header button and F9 (HIG "side pane"), closed at first; below the narrow
   breakpoint a bottom sheet (`Adw.BottomSheet`) instead (design screen 11).
7. **The logic is apart from GTK:** `logic/corrections.py` holds the corrections of a song, the
   changes the controls make (ranges, the first "one" kept within the bar), whether anything is
   corrected, and the store.

#### Objective

Fix what the analysis got wrong about the beat, and make the sheet easier to read, in a second,
without running anything again (design screens 7 and 11).

1. The sidebar (or bottom sheet) shows the controls of assumption 5 with the current values.
2. A change shows the corrected sheet within about a second; title, marker, bar clicks and the
   exports follow it.
3. A song opened again shows its corrections; "Back to Detected" restores the detected sheet.

Not part of this module: a tempo other than half or double, undo beyond "Back to Detected",
changes to the models. Correcting single notes or hits is not part of the app at all (owner,
2026-11-15).

#### Commands

```bash
scripts/gtk.sh                          # the app with the corrections
uv run pytest -q tests/gtk              # logic tests
scripts/gtk.sh test                     # widget tests
scripts/check.sh task                   # before every commit
```

#### Project structure (additions)

```
src/stickler_gtk/logic/corrections.py   # a song's corrections, the controls' changes, the store
src/stickler_gtk/logic/analysis.py      # + notate with corrections; a re-notate job
src/stickler_gtk/logic/session.py       # + a correction in flight on a Result
src/stickler_gtk/ui/corrections.py      # the sidebar's controls
src/stickler_gtk/ui/window.py           # split view, bottom sheet, F9, applying a change
tests/gtk/test_corrections.py
```

#### Testing strategy

- Logic: each control's change and its range; the first "one" kept within the bar when the
  beats per bar shrink; "corrected or not"; the store (round trip, per song, bad values dropped,
  a missing file).
- The job: `analyse` passes the stored corrections to `notate`; a re-notate passes the new ones.
- Session: a change's result is shown; an older change finishing late is ignored.
- Widgets with the fake analysis: a change re-engraves and updates the title; "Back to Detected"
  is insensitive until something changes; F9 opens the sidebar; a narrow window shows the
  bottom sheet; the corrections are back after reopening the song.
- By hand: Eye of the Tiger at half tempo and with the first "one" moved, by eye and by ear.

#### Boundaries

- **Always:** corrections only through `api.Corrections`; the transcription never rerun; the
  notation in the worker thread.
- **Ask first:** more correction kinds (single notes, other tempo factors); storing corrections
  next to the song file instead of in the app's data.
- **Never:** block the main loop on `notate` or Verovio longer than one engraving; lose a
  stored correction because another song's entry is broken.

#### Success criteria

1. Each control changes the sheet within about a second on Eye of the Tiger (owner).
2. Half and Double change tempo and bars as expected; the title shows the new tempo and meter.
3. Beats per bar and the first "one" give the expected meter and pickup.
4. Simplify and Repeat signs switch on and off as on the CLI (`stickler notate`).
5. The marker, bar clicks and exports use the corrected bars.
6. Corrections come back after closing and reopening the song; "Back to Detected" clears them.
7. F9 and the header button open and close the sidebar; the narrow window shows a bottom sheet.
8. German complete; `scripts/check.sh task` green, `stickler_gtk/logic` at ≥ 95% coverage.

#### Open questions

- None.

### Module `setup-assistant`

> Status: **done** (Checkpoint M, 2026-11-15). Approved by the owner on 2026-11-15. Plan:
> `tasks/plan.md` ("GTK application: `setup-assistant`"), tasks 65–69 in `tasks/todo.md`.

#### Assumptions

1. **The sandbox trial passed** (2026-11-15, `org.gnome.Platform//51`, only `--share=network`
   and the trial folder, the static `uv` 0.13.8 from the uv release, checksum checked):
   - `uv` downloads Python 3.12 itself (113 MB); neither the runtime's Python 3.14 nor a
     compiler is needed (the runtime has neither git nor gcc).
   - ADTOF fetches `adtof-pytorch` with git, which the runtime lacks. The same commit as a
     GitHub archive (`.../archive/<commit>.tar.gz`) installs without git or a compiler, with the
     same 42 package versions as today's lock; `uv sync` 18 s, 30 s of music in 3 s.
   - Beat This! runs (4 s on the clip). Its checkpoint server answered HTTP 500 from the
     sandbox and from the host alike: down again, not the sandbox.
2. **ADTOF's git source becomes the archive URL** of the same commit. Results cannot change, so
   its cached results are rekeyed (`stickler cache-digests` before, `cache-migrate
   --rekey-from` after, CLAUDE.md).
3. **A mirror for Beat This!'s checkpoint** (owner, 2026-11-15): its code and weights are MIT
   ([CPJKU/beat_this](https://github.com/CPJKU/beat_this) README, checked 2026-11-15), and its
   only host, `cloud.cp.jku.at`, was down on 2026-11-14 and 2026-11-15. A copy of `final0.ckpt`
   with the MIT licence goes into a GitHub release of Stickler; Beat This!'s `setup.py` tries
   JKU first and the copy only when JKU fails, and checks the file's SHA-256 either way. Its
   cached results are rekeyed as in assumption 2. Publishing the release is the owner's step
   (or mine with the owner's go at that moment).
   **Windows (2026-12-23):** in a freshly installed Windows 11 VM with release 18, both servers
   were reachable and both downloads failed with `CERTIFICATE_VERIFY_FAILED` ("unable to get
   local issuer certificate"): Python trusts only the root certificates already in Windows'
   store, and Windows fetches many of them only when its own check first needs one. After
   another program had connected to both hosts, "Try Again" worked. So on Windows, and only
   there, Windows checks the download's certificates (the package
   [truststore](https://github.com/sethmlarson/truststore), MIT), which fetches a missing root
   and also knows a company proxy's root in Windows' store; certificate and host name checks
   stay on. Not yet tried on a fresh Windows without the roots.
4. **When the assistant shows** (owner, 2026-11-15): at start, if Fast is not set up
   (`api.mode_ready`, checked in the worker), the window opens on the consent page (design
   screen 1). "Not Now" shows the empty window; opening a song then asks again instead of
   analysing. Once agreed, the consent is remembered (settings), so an interrupted download goes
   on by itself at the next start, as screen 2 promises.
5. **The download** (design screen 2) runs `api.setup_adapters` for each missing Fast adapter
   in the worker, with the step list of `app-shell` (programs and model per adapter: done,
   running, waiting). A running step also shows its bytes: what has grown on disk (the adapter's
   folder and uv's cache) against the sizes in `docs/requirements.md`, never past 99 % before
   the step ends. Cancel stops it at once (`CancelToken`); what is done stays.
6. **A failed step** (design screen 3) names its server: the Python package servers (pypi.org,
   download.pytorch.org, github.com) for the programs, JKU Linz and Stickler's copy for Beat
   This!'s model; it keeps what is done, shows the technical details (the error's last lines),
   and offers "Try Again" and "Later" (the empty window).
7. **Where the models live** does not change here: the app uses `api.ADAPTERS_ROOT` as today.
   `packaging` moves it into the app's data folder and ships `uv`; the trial shows both work.
8. **The page for missing models** of `app-shell` (the `stickler setup` commands) goes: a
   missing model now leads to the consent page.
9. **The drum track's Demucs** stays with the export (its cost dialog and steps, `app-shell`).

#### Objective

A drummer who never used a terminal starts Stickler, agrees once, waits a few minutes, and can
analyse songs (design screens 1–3).

1. First start: the consent page names both models, what each does, its size and licence
   (ADTOF's model non-commercial only), the total on disk, and "Not Now" / "Download 1.8 GB".
2. The download shows each step and its progress; it can be cancelled and resumes later.
3. A server that does not answer is named; "Try Again" goes on from where it failed.
4. Afterwards the empty window appears and a song can be opened.

Not part of this module: Quality mode's models (the app runs Fast), GPU environments,
moving the models' folder and shipping `uv` (`packaging`).

#### Commands

```bash
scripts/gtk.sh                          # the app; STICKLER_ADAPTERS=<copy> for a fresh setup
uv run pytest -q tests/gtk              # logic tests
scripts/gtk.sh test                     # widget tests (headless)
scripts/check.sh task                   # before every commit
```

#### Project structure (additions)

```
src/stickler_gtk/logic/setup.py         # when to ask, the steps, bytes against sizes, servers
src/stickler_gtk/logic/settings.py      # + the consent
src/stickler_gtk/ui/setup.py            # consent, download and error pages
adapters/transcribers/adtof/            # git source → archive URL (same commit), lock
adapters/beats/beat_this/setup.py       # JKU first, then Stickler's copy, SHA-256 checked
tests/gtk/test_setup.py
```

#### Testing strategy

- Logic: when to show consent, download or the empty window (ready, not agreed, agreed but
  unfinished); the steps for what is missing; bytes against sizes (capped); which server a
  failed step names.
- Beat This!'s download: JKU answering, JKU failing with the copy answering, a wrong checksum
  (rejected), both failing (the error names both).
- Widgets with a fake `setup_adapters`: consent → download → empty window; "Not Now" and the
  question coming back with a song; cancel; a failure, then "Try Again".
- By hand: a fresh setup into a copy of the adapters on the development machine, timed, and
  interrupted once.

#### Boundaries

- **Always:** the consent before any download; ADTOF's licence named before agreeing; the
  checksum of the mirrored checkpoint checked; what is done kept on failure or cancel.
- **Ask first:** publishing the mirror release; any other mirrored file; changing a model or its
  version.
- **Never:** download anything before consent; ship ADTOF's weights; hide which server failed.

#### Success criteria

1. A fresh setup of Fast from the app works on the development machine (owner) and takes a
   few minutes on a home connection.
2. Interrupted (cancel, or the app killed), the next start goes on and finishes.
3. With JKU down, Beat This!'s model comes from the copy; with both down, screen 3 names them.
4. "Not Now" opens the empty window; opening a song asks again.
5. ADTOF from the archive gives the same results as before (cached results rekeyed, the
   benchmark's own songs unchanged).
6. German complete; every page fits 360 px; `scripts/check.sh task` green, `stickler_gtk/logic`
   at ≥ 95% coverage.

#### Open questions

- None.

### Module `packaging`

> Status: **done** (Checkpoint N, release 5, 2026-11-15). Approved by the owner on 2026-11-15. Plan: `tasks/plan.md` ("GTK application:
> `packaging`"), tasks 71–77 in `tasks/todo.md`.

#### Assumptions

1. **Where it goes** (owner, 2026-11-15): every release gets a `.flatpak` file and an AppImage
   attached, both built by GitHub Actions. No store, after a search on 2026-11-15:
   - Flathub's "Generative AI policy" requires the manifest to be free of AI-generated or
     AI-assisted content and forbids AI tools from opening or writing the submission PR; other
     AI-generated code must be disclosed and may be rejected; machine-generated translations
     are not allowed ([requirements](https://docs.flathub.org/docs/for-app-authors/requirements)).
     Flathub stays a later idea that needs the owner's hand-written manifest and submission.
     **Change 2026-12-09:** FlatPark comes before Flathub (module `flatpark`, ADR 0010).
     German is checked by the owner (a native speaker); Spanish is not checked yet.
   - elementary AppCenter allows no AI-generated content at all; Fedora Flatpaks carry
     Fedora-built packages only. A signed repository of our own on GitHub Pages stays possible
     later (a GPG key in GitHub's secrets).
2. **The Flatpak** (`packaging/flatpak/ng.tshia.Stickler.yml`):
   - Runtime `org.gnome.Platform//51` (current, released 2026-09-16; 49–51 not end of life).
     It brings Python 3.14, PyGObject, GTK, libadwaita, GStreamer with its decoders, and
     `ffmpeg`/`ffprobe` 8.1 with MP3, AAC, FLAC, Opus and Vorbis (checked 2026-11-15): no
     ffmpeg module is needed.
   - The app's Python packages (numpy, pyyaml, mido, typer, verovio) are vendored with
     `flatpak-pip-generator` (flatpak-builder-tools, maintained) as wheels; the build has no
     network.
   - `uv` is the static release binary (version and SHA-256 pinned), as the sandbox trial used.
   - The Leipzig font, icons, desktop file, MetaInfo and the `.mo` files go into `/app`.
   - Permissions exactly as the table in `app-shell` (network, PulseAudio, Wayland/X11, IPC,
     DRI); no file system access.
3. **The AppImage** is built with `quick-sharun` (pkgforge-dev Anylinux-AppImages, MIT, active:
   last commit 2026-11-15), pinned to a commit, inside an Arch Linux container: it bundles
   Python, GTK 4, libadwaita, GStreamer, `ffmpeg`/`ffprobe`, `uv` and glibc, so it runs on any
   x86_64 distribution and needs no FUSE. Gradia (Python, GTK 4, libadwaita) is built this way.
   Estimated 70–90 MB. It carries update information (zsync) for AppImage update tools.
4. **Where the models live** in a packaged app: `$XDG_DATA_HOME/stickler/adapters` (in the
   Flatpak `~/.var/app/ng.tshia.Stickler/data/...`). The adapters' sources ship read-only with
   the app and are copied there; a new app version refreshes the copy, keeping environments and
   weights, and `uv sync` updates what changed. The result cache goes to
   `$XDG_CACHE_HOME/stickler`. Running from the checkout (`scripts/gtk.sh`) keeps today's folders;
   `STICKLER_ADAPTERS` still overrides.
5. **Python 3.14 for the models the app uses** (owner, 2026-11-15: ADTOF, Beat This!, Demucs;
   the four benchmark-only models stay on 3.12, the benchmark was run already). ADTOF and Beat This! were checked:
   every package has a 3.14 wheel, no version changes, and Eye of the Tiger gives identical
   results (1375 hits, byte-identical MIDI; 441 beats). Demucs is checked the same way (it needs
   numpy 2, which has 3.14 wheels; the old lock had kept numpy 1.26 without one);
   identical results are rekeyed (CLAUDE.md), different ones recomputed when next needed (they
   matter only to the benchmark, owner). In the Flatpak, `uv` uses the runtime's Python 3.14 (no
   download). A runtime with another Python would leave `uv` without a matching interpreter, so
   the release workflow checks that the runtime's Python equals the models' `.python-version`;
   moving to such a runtime means moving the models to its Python first (code review, 2026-11-15).
   Since `piano-app` (2026-12-07) `uv` may download a Python in the Flatpak for a model the
   runtime's cannot run: BS-RoFormer for the piano needs 3.12. The drums' models stay on the
   runtime's.
   In the AppImage, `uv` downloads its own Python 3.14
   (its bundled Python moves with every mount); its downloads and that Python stay in Stickler's
   folders (`~/.cache/stickler/uv`, `~/.local/share/stickler/python`), so deleting Stickler's
   three folders removes everything (owner, 2026-11-15; README `> INSTALL THE APP`).
6. **The app stops importing the benchmark's code** (`mir_eval`, and with it scipy), so neither
   package has to ship.
7. **AppStream MetaInfo** (`packaging/ng.tshia.Stickler.metainfo.xml`): name, summary,
   description, screenshots, releases, OARS, licence (GPL-3.0-or-later; the metadata CC0-1.0), developer
   `ng.tshia`; validated with `appstreamcli` in CI, so GNOME Software shows the bundle properly.
8. **Releases:** pushing a release tag builds both files and attaches them; a manual run builds
   them without a release, for testing. Release notes say how to install each.
9. **x86_64 only** (since module `linux-arm` also aarch64). M4A/AAC songs are not promised: Beat This! reads audio with soundfile (MP3,
   FLAC, WAV, OGG), as the empty window already says.

#### Objective

A drummer downloads one file from a release, opens it, and Stickler runs: the Flatpak through
GNOME Software (or `flatpak install`), the AppImage by making it executable and starting it.

#### Commands

```bash
flatpak-builder --user --install --force-clean build packaging/flatpak/ng.tshia.Stickler.yml
flatpak build-bundle ~/.local/share/flatpak/repo Stickler.flatpak ng.tshia.Stickler
scripts/appimage.sh                     # in the Arch container, as CI runs it
appstreamcli validate packaging/ng.tshia.Stickler.metainfo.xml
scripts/check.sh task
```

#### Project structure (additions)

```
packaging/flatpak/ng.tshia.Stickler.yml    # the manifest
packaging/flatpak/python-deps.json         # generated by flatpak-pip-generator
packaging/ng.tshia.Stickler.metainfo.xml
scripts/appimage.sh                        # quick-sharun build
.github/workflows/release.yml              # both files for a release tag or by hand
src/stickler_gtk/logic/paths.py            # + packaged: models and cache in XDG folders
adapters/{transcribers/adtof,beats/beat_this,separators/demucs}/  # Python 3.14
```

#### Testing strategy

- Logic: where models and cache go (checkout, Flatpak, AppImage, `STICKLER_ADAPTERS`); the
  refreshed copy keeps environments and weights; the app imports no benchmark module.
- Each model on 3.14: lock, wheels, one song compared with 3.12.
- CI: `appstreamcli validate`, the manifest builds, the AppImage builds and starts
  (`quick-sharun --test`).
- By hand (owner): install the `.flatpak`, set up the models, analyse, play and export a song;
  start the AppImage on the same machine.

#### Boundaries

- **Always:** pinned versions and checksums for everything downloaded at build time; the
  `app-shell` permissions and no more; both files from CI, not from a developer's machine.
- **Ask first:** a store or an own repository; more permissions; another architecture;
  dropping a model.
- **Never:** ship ADTOF's weights; add file system permissions; let an AI tool submit to Flathub.

#### Success criteria

1. A manual CI run produces `Stickler-<version>.flatpak` and `Stickler-<version>-x86_64.AppImage`; a release tag
   attaches both to its release.
2. The Flatpak installs on the owner's machine, the setup assistant sets up the models inside
   the sandbox, and a song can be opened, analysed, played and exported (owner).
3. The AppImage does the same on the owner's machine (owner).
4. ADTOF, Beat This! and Demucs run on Python 3.14; each was compared with its 3.12 result.
5. The app no longer imports scipy or mir_eval.
6. The MetaInfo validates; `scripts/check.sh task` is green.

#### Open questions

- None.

### Module `polish`

> Status: **done** (Checkpoint O, 2026-11-15). Approved by the owner on 2026-11-15. Three wishes of the owner after release 5.
> Plan: `tasks/plan.md` ("`polish`"), tasks 78–81 in `tasks/todo.md`.

#### Assumptions

1. **Click volume follows the song, one level per song** (owner, 2026-11-15). The clicks suit
   Eye of the Tiger but are too loud on Amaranthe's "Fearless". `render_hits` measures the song
   where its hits are (the loudness of 50 ms windows at the hits, the measure used on
   2026-11-15) and scales the clicks so that they stand out by as much as they do on Eye of the
   Tiger today (about 4 dB over the song). One gain for the whole song: steady, no pumping. The
   soft limit stays, so the clicks never clip; a silent song or one without hits keeps today's
   level. Reading the song takes about a second in the worker that writes the clicks; the
   volume sliders stay on top of it.
2. **The artist in the PDF** (owner, 2026-11-15). Stickler's MusicXML names the artist as the
   composer, which Verovio keeps in its metadata but does not engrave (checked 2026-11-15). The
   MusicXML gets `<credit>` elements for the title (centred) and the artist (right), as
   notation programs write them: the PDF's first page shows both (checked with Verovio), and
   MuseScore shows them too. The app's sheet keeps no header (the window title shows both).
3. **"Remove Downloaded Models…" in the main menu, only in the installed app** (owner,
   2026-11-15): in the Flatpak and the AppImage the models lie in Stickler's own folders; from
   the checkout the entry would delete the benchmark's models, so it is not shown there.
   - It asks first (an alert) and says how much it frees.
   - By default it removes the models with their programs and downloads (uv's cache and, in
     the AppImage, its Python) and the saved analyses; settings, recent songs and corrections
     stay. A check box "Also remove settings, recent songs and corrections" removes everything,
     as a new install would have it (owner, 2026-11-15).
   - It is not offered while an analysis, an export or a download runs. Afterwards the window
     is empty, and the setup assistant asks again before the next analysis.
4. **The logic is apart from GTK:** which folders a removal touches (never anything outside the
   app's own folders, nothing in the checkout), and the click gain.

#### Objective

The clicks are as easy to hear on a loud song as on a quiet one; the printed sheet names the
band; an AppImage user can free the space the models take without knowing where they lie.

#### Commands

```bash
uv run pytest -q                       # library and logic tests
scripts/gtk.sh test                    # widget tests (headless)
scripts/check.sh task                  # before every commit
```

#### Project structure (additions)

```
src/stickler/audio.py, api.py          # the click gain from the song's loudness
src/stickler/notation.py               # credits for title and artist
src/stickler_gtk/logic/removal.py      # what a removal deletes, in the app's folders only
src/stickler_gtk/ui/menu.py, window.py # the menu entry and its alert
```

#### Testing strategy

- Clicks: a quiet and a loud version of the same song get clicks at the same level relative to
  the song; a silent song keeps today's level; the clicks never clip.
- Artist: the MusicXML holds both credits; the first A4 page's SVG contains the artist; no
  artist, no credit.
- Removal: the folders for Flatpak, AppImage, with and without the check box; nothing outside
  the app's folders, nothing in the checkout; the size it frees. Widgets: the entry shows only
  when packaged, is disabled while a job runs, and leads to the consent page afterwards.

#### Boundaries

- **Always:** a removal asks first and touches only the app's own folders.
- **Ask first:** deleting anything the user did not choose; another click level.
- **Never:** remove models from the checkout's `adapters/`; let clicks clip.

#### Success criteria

1. On Fearless and Eye of the Tiger the clicks sound about equally prominent (owner, by ear).
2. The PDF's first page shows title and artist (owner).
3. In the Flatpak or AppImage, the menu entry frees the models' space after asking; with the
   check box nothing of Stickler is left; afterwards the assistant asks again (owner).
4. German and Spanish complete; `scripts/check.sh task` green.

#### Open questions

- None.

### Module `legend`

> Status: **deferred by the owner on 2026-11-17** ("maybe later, not needed now"): the code, names and tests stay, but the PDF export does not draw the legend (`ui/window.py`); switching it back on is one line. Task 91's owner check and Checkpoint Q wait with it.
> Before: **approved** by the owner on 2026-11-17, after a fresh-context review against the code
> (Verovio experiments on 2026-11-17; their findings are in the assumptions). The owner's wish
> after release 6: "a legend, so that untrained readers can check in the exported sheet what it
> means". Plan: `tasks/plan.md` ("`legend`"), tasks 88–91 in `tasks/todo.md`.

#### Assumptions

1. **Finer classes wait for a better model** (owner, 2026-11-15, after a measurement on the
   cached results). ADTOF, the app's model, writes every hi-hat as closed and every cymbal as
   crash (0 of 2172 open hi-hats and 0 of 845 ride hits in the own songs), and Quality takes
   hi-hat and cymbals from ADTOF too (`api.MODES`). MuScriptor M names them, but on the own
   songs only half of its open hi-hats are right and it finds 10 % of the rides; taking
   ADTOF's timing with MuScriptor's kind is no better there than always writing "closed" (82 %
   either way). The finer classes go with the item "new candidate models": in only when a model
   is measurably better on the own songs. This module adds no model.
2. **The legend is in the PDF the app exports, at the top of page 1,** under the title and the
   band: one short staff with one entry per position the sheet uses, its notehead in its place
   on the staff and its name below, sorted from top to bottom. An entry is a distinct `Staff`
   value of `notation.STAFF` (step, octave, notehead), so the legend can never disagree with
   the music; that includes side stick, the three tom heights and other percussion (`OTHER`),
   which Quality can write. Ties at one height (snare and side stick on C5) follow STAFF's
   order. No stems. The positions come from the engraved MusicXML's instruments (what remains
   after quantizing and simplifying), not from the raw hits.
3. **Names** (owner, 2026-11-17): the cymbal position (A5, where ADTOF writes every cymbal) is
   named "Cymbal" ("Becken"), not "Crash"; a ride (F5) is named "Ride"; the toms "High Tom",
   "Mid Tom", "Floor Tom"; side stick "Side Stick"; `OTHER` "Other Percussion". No line about
   what the model does not tell apart (owner, 2026-11-17: not needed).
4. **Room on page 1** (owner, 2026-11-17: bars may move): blank header lines after the band,
   right-aligned at the bottom of the header (Verovio stacks top-aligned lines between title
   and band), push page 1's music down by about 18 px each; page 1 then holds fewer systems, so
   bars move to later pages and the page count may grow by one. Pages 2 and later start at the
   same top margin. The lines are added in memory when the PDF's pages are engraved, never to
   the stored or exported MusicXML (module `polish`: plain title and artist credits). Where the
   legend goes is read from page 1's SVG (the first system's top), not assumed, with and
   without a band name; a sheet without any position gets no legend and no room.
5. **Where it is drawn:** the legend is a small score of its own, engraved by Verovio like the
   sheet (the same font and noteheads, names as lyrics, one stemless measure, hidden time
   signature), and nested into page 1's SVG in `logic/engraving.py`. `ui/pdf.py` stays as it
   is, so everything but the final PDF is tested without a display. It is engraved at its
   natural width; wider than the page (all 15 positions in German, more than about 12 entries)
   it is drawn smaller as a whole, since Verovio would otherwise squeeze the names into each
   other (2026-11-17).
6. **The names are in the app's language** (English, German, Spanish; the Spanish ones for the
   teacher's review with the rest). The strings are `N_()` constants in the GTK-free
   `stickler_gtk/logic/legend.py`, where `scripts/i18n.sh` finds them; `notation` takes the
   labels as a parameter and holds no strings.
7. **Not in this module:**
   - The MusicXML export: notation programs show their own drum key.
   - The command line's PDF: MuseScore engraves that one.
   - The app's sheet view: the window is for playing along. If the owner wants the legend there
     too, it is a small follow-up, since the legend's SVG already exists then.

#### Objective

Someone who has never read drum notation can open the exported PDF and see on the first page
which line and which notehead is which drum.

#### Commands

```bash
uv run pytest -q                       # library and logic tests
scripts/gtk.sh test                    # widget tests (headless)
scripts/check.sh task                  # before every commit
```

#### Project structure (additions)

```
src/stickler/notation.py               # the positions a sheet uses; the legend's MusicXML (labels given)
src/stickler_gtk/logic/legend.py       # the names (N_), the entries for a sheet in the app's language
src/stickler_gtk/logic/engraving.py    # room on page 1, the legend engraved and nested into page 1's SVG
po/*.po                                # the names
```

#### Testing strategy

- Positions: a sheet with kick, snare and hi-hat gives those three from top to bottom; side
  stick, three toms and `OTHER` each get an entry; ties follow STAFF; an empty sheet has none.
- The legend's MusicXML uses STAFF's step, octave and notehead for each entry, stemless, with
  the given labels as lyrics.
- Page 1 with the legend: the music starts lower, with and without a band; the legend sits
  under the band and above the first system without overlap; page 2 starts at the same top
  margin; the exported MusicXML has no blank credits.
- Width: every STAFF entry with the longest language's names stays one line.
- The written PDF has the legend on page 1 only (widget test, Poppler).

#### Boundaries

- **Always:** the legend follows `notation.STAFF`; it names only the positions the sheet uses.
- **Ask first:** a legend on every page; the legend in the app's sheet view.
- **Never:** change how the music itself is engraved; put the legend's room into the exported
  MusicXML.

#### Success criteria

1. The exported PDF of a song shows the legend on page 1, under title and band, with the right
   names for the sheet's positions (owner, with two songs, one in Fast and one in Quality).
2. Pages 2 and later start at the same top margin; bars may move to later pages, and the page
   count may grow by one (owner, 2026-11-17).
3. German and Spanish complete; `scripts/check.sh task` and the widget tests green.

#### Open questions

- None (the cymbal's name and the hint line were decided on 2026-11-17).

## Release 7: New candidates

> Status: **done** (Checkpoint P, release 7, 2026-11-17). Approved by the owner on 2026-11-16. Candidates chosen by the owner on 2026-11-16
> after a web check of each (facts and sources below). Plan: `tasks/plan.md` ("Release 7"),
> tasks 12 and 82–86 in `tasks/todo.md`. **Result (2026-11-17):** measured on all three datasets;
> no candidate beats or comes within 0.01 of a mode on the own songs, so Fast and Quality stay
> unchanged (owner; ADR 0008, `docs/report.md` section 5.6).

### Objective
**Find out whether a newer model makes Fast or Quality better on the owner's music.** A
candidate replaces a pipeline in the app only if it beats it on the 25 own songs, corrected for
reference errors (owner, 2026-11-16); otherwise its results go into the report and the app stays
as it is.

User stories:
- As the owner, I want to know whether the models published since the benchmark beat Fast and
  Quality on my rock and metal songs.
- As the owner, I want the app to change only for a measured improvement, never for a promise.

Scope: three candidates, measured like every pipeline so far (25 own songs, MDB Drums, ENST
drummer 3; ±50 ms; 5 and 3 classes). Not in scope: fine-tuning (owner, 2026-11-13), new scoring,
finer classes in the sheet music (a later module; DrumSep's ride/crash split is only recorded).

### Candidates (owner, 2026-11-16; facts checked on the web 2026-11-16)
| ID | What | Source and licence | Notes |
|---|---|---|---|
| `drumsep_onset` (Task 12) | MDX23C DrumSep by aufr33/jarredou splits a drum stem into kick, snare, toms, hi-hat, ride, crash; librosa onset detection per stem → GM MIDI | In python-audio-separator 0.48.0 (`models.json`: `MDX23C-DrumSep-aufr33-jarredou.ckpt`), the version the `roformer` adapter pins; code MIT, weights without a formal licence (community model) | Needs a drum stem: runs as `demucs+drumsep_onset`. The original weight host is gone; the download is checked first. Ride and crash are merged into cymbals for scoring |
| `muscriptor_l` | MuScriptor large (~1.4 B parameters), like `muscriptor_s/_m` | HF `MuScriptor/muscriptor-large`, `model.safetensors` 5.47 GB, CC BY-NC 4.0, gated (accept the terms, `hf auth login`); muscriptor 0.4.0 (pinned) loads it | Download > 2 GB approved by the owner (2026-11-16). Measured on RunPod; a Quality candidate only (never Fast) |
| `sad` | Separate-and-Detect (Hsu et al., arXiv 2608.01093, Aug 2026): a latent-diffusion model generates five drum stems, a fixed onset detector turns them into hits | github.com/ddman1101/Separate-and-detect (MIT, last push 2026-08-13), weights HF `ddman1101/Separate-and-Detect` `msgld_obtb.ckpt` (MIT) | **Exception (owner, 2026-11-16):** tested although the project is research code without visible maintenance (CLAUDE.md asks for actively maintained projects): Python 3.9/3.10, conda, madmom, CUDA scripts. Trained on drum-only multitracks, so it runs on a Demucs stem; diffusion is slow, so measured on RunPod |

Looked at and left out (2026-11-16): Noise-to-Notes (Sony, 2025/26; no code or weights
published), LarsNet (5-stem U-Nets, 2023; the baseline Separate-and-Detect beats), MVSEP's
RoFormer DrumSep variants (no downloadable weights).

### Method
1. **Each candidate as an adapter**, like the others (own `pyproject.toml`, own environment,
   README with source, version/commit and licence). The harness is unchanged.
2. **Settings are chosen before the own songs are seen**: onset parameters (DrumSep) and any
   threshold on MDB and ENST, as in Phase 5c; the own songs are the final check only.
3. **Measured on all three datasets**; laptop runtimes (RTF, peak RAM) for every candidate that
   can run there, RunPod for the rest (the laptop stays the reference for the app's modes).
   **Exception for `sad`: tuned on MDB first, closed there** (owner, 2026-11-17; the rule of
   commit 9d5ff60, stricter than the stages written the same afternoon): if `sad` with tuned
   thresholds stays more than 0.03 macro-F1 behind tuned `drumsep_onset` and `muscriptor_l` on
   MDB's oracle stems, it is closed as tested and inferior and its ENST and own-song runs are
   skipped. **Result (2026-11-17): closed.** Tuned on MDB oracle (`stickler tune`, 23 tracks),
   mean F1 over 5 classes `sad` ≈ 0.60 (KD 0.937, SD 0.700, TT 0.318, HH 0.668, CY 0.361) against
   `drumsep_onset` ≈ 0.73 and `muscriptor_l` 0.81 (untuned); the report and ADR 0008 say so. Known
   risk, accepted: MDB choices transferred badly to the owner's rock/metal songs before.
4. **Measured first, listened to only where it can matter** (owner, 2026-11-16): all candidates
   are compared on measured scores. A candidate whose measured macro-F1 on the own songs (5-class
   scheme, as the modes were chosen and corrected; owner, 2026-11-17) comes within 0.01 of a
   mode's, or beats it, gets a listening round of about 40 new spots drawn from
   its own errors with release 3's procedure (blind, fixed seed, drawn once); its corrected score
   comes from those verdicts. The others go into the report with measured scores only.
5. **Time budget** (owner, 2026-11-16): Fast stays the fast mode that runs on any laptop
   (~15 s for a 4-minute song). A Quality candidate may take at most **20 minutes** (15 minutes
   plus a buffer) for a 4-minute song: on the laptop CPU, or, if it is too slow there, on a
   strong GPU (measured on RunPod's RTX 4090 as the reference). In the second case Quality
   requires a strong GPU (a strong integrated or dedicated card, or a rented one such as
   RunPod); how the app says so is decided with the mode (Task 86). Slower candidates are
   reported, never put into the app.
6. **Decision rule**: a candidate (alone or in a combination like today's Quality) replaces Fast
   or Quality only if its corrected macro-F1 on the own songs is higher and it stays within the
   mode's time budget. Per song better/worse counts and the 95 % interval are reported as for
   Quality vs Fast.

### Commands
```bash
uv run stickler setup --adapter drumsep_onset   # likewise muscriptor_l, sad
uv run stickler run --config config/benchmark.yaml
uv run stickler run --config config/own.yaml
uv run stickler remote …                        # RunPod for muscriptor_l and sad
uv run stickler eval --config config/own.yaml && uv run stickler report
```

### Project structure (additions)
```
adapters/transcribers/drumsep_onset/   # audio-separator DrumSep + librosa onsets
adapters/transcribers/muscriptor_l/    # copy of muscriptor_m with SIZE = "large"
adapters/transcribers/sad/             # Separate-and-Detect, pinned commit
config/benchmark.yaml, config/own.yaml # the new pipelines
docs/report.md, README.md              # results, candidates table
```

### Testing strategy
- Adapter smoke tests (`pytest -m adapters -k <id>`): 10 s of a real mix through the pipeline
  gives valid GM MIDI and `meta.json`; GM mapping of each candidate's classes as unit tests.
- DrumSep: the per-stem onset step is a pure function with unit tests on generated clicks.
- Results checked against the cache rules: existing entries untouched (new adapters, new keys).

### Boundaries
- **Always:** source, commit and licence in each adapter's README; weights downloaded by
  `setup`, never committed or shipped.
- **Ask first:** changing a mode of the app; adding a fourth candidate; a RunPod run longer than
  planned.
- **Never:** tune on the own songs; change the scoring to favour a candidate.

### Success criteria
1. Each of the three candidates produces MIDI or a logged error on all MDB, ENST and own songs
   (`sad` on MDB only: closed there by method 3's rule; owner, 2026-11-17).
2. `metrics.csv`, `report.html` and `docs/report.md` contain them next to Fast and Quality.
3. A decision per mode, recorded as an ADR: unchanged, or replaced (owner).
4. README candidates and results tables updated; `scripts/check.sh task` green.

### Resolved questions (owner, 2026-11-16)
1. Corrected scores need listening, because a new pipeline makes other errors than Fast and
   Quality: measured scores first, a listening round of about 40 spots only for a candidate
   that comes close (method, point 4).
2. Time budget for Quality: at most 20 minutes (15 plus a buffer; owner first said 30, then 20)
   for a 4-minute song, on the laptop or, if too slow there, on a strong GPU, which Quality then
   requires (method, point 5).

## Release 8: macOS app

> Status: **done** (release 8, 2026-11-20: every module's checkpoint met). Approved by the owner on 2026-11-17 (capability map with `mac-design`, minimum
> scope, open questions 1 and 2 decided). Module specs are written and approved one at a time, in
> build order, as for the GTK application. Starts from the macOS research in `tasks/todo.md`
> (2026-11-16).

A native macOS app (SwiftUI) for the same drummers as the GTK app: open or drop a song, wait for
the analysis, read the sheet music, export it. Apple Silicon only. The Python core (models,
`stickler.api`, Verovio) is the same on both systems; each app is a thin interface over it.

### Objective
- **User:** a drummer with a Mac (Apple Silicon, macOS 26 or newer) who is not technical.
- **First version (minimum, owner 2026-11-17):** open or drop a song, set up the models with
  consent, analyse it with progress and cancel, read the sheet music, export MusicXML, PDF and the
  drum track, recent songs, English, German and Spanish. Fast mode only (owner, 2026-11-18):
  Quality needs MuScriptor, whose weights are gated on Hugging Face (an account, the licence
  accepted, a token), too much for a drummer who is not technical; the GTK app has no Quality
  either. Quality comes later for both apps, in a module of its own.
- **Later releases:** playback (`mac-playback`), corrections (`mac-corrections`), the GPU through
  Metal (`mac-gpu`, measured against the CPU first).
- **Success:** a drummer installs the `.dmg` from a GitHub release on a Mac they own and gets
  sheet music for a song without a terminal.

### Decisions for all modules (owner, 2026-11-17)
- **macOS only** in this release; Windows gets its own spec ("Release 11 (proposed): Windows app",
  approved 2026-11-24 and 2026-11-25).
- **Native interface (SwiftUI)**, not GTK: this replaces the decision of 2026-11-16 ("GTK on
  Windows and macOS to start with") for macOS. The GTK app stays the Linux app.
- **One shared core, two thin interfaces.** Everything that is not a widget lives in Python and is
  used by both apps: the app logic of `stickler_gtk/logic` moves to a neutral package
  `stickler_app` (GTK imports it in process; the Mac app reaches it through `stickler-bridge`).
  New features are built once, in Python, and tested once; Swift only draws and forwards.
- **One source for translations:** `po/*.po` stays the only place to translate. A script turns it
  into the Mac app's String Catalog (`.xcstrings`) at build time, mapping placeholders (`{name}`
  ↔ positional `%@`) and plural forms. Text the core produces (step names, errors, setup texts)
  arrives already translated from Python.
- **Distribution without paying:** an ad-hoc signed `.dmg`, built on GitHub's free macOS arm64
  runners and attached to every release like the Flatpak and the AppImage. macOS 15 and later
  block its first start; the install guide shows "System Settings → Privacy & Security → Open
  Anyway" with pictures. The Apple Developer Program (99 USD a year) is reconsidered if the Mac
  app finds users.
- **CPU only** in this release. Metal (MPS) is `mac-gpu`, a later module: Demucs and MuScriptor
  measured on a Mac against the CPU (identical notes) before it is used.
- **Testing on a Mac:** no Mac is available to Claude. Swift code is built, linted and tested on
  GitHub's macOS runners (screenshots of the windows as artifacts); the owner checks the app on
  their own Mac (Apple Silicon, macOS 26) at every checkpoint. Modules are cut small for that.
- **Quality bar:** CONSTRAINTS.md is extended to Swift with the same rules: no suppressions
  (`swiftlint:disable`, `// swiftlint:` comments), no stubs (`fatalError("TODO")`,
  `preconditionFailure` as a placeholder), no skipped tests (`XCTSkip` without a reason in the
  commit), SwiftLint clean, XCTest coverage ≥ 95 % outside pure views (pure SwiftUI views are
  excluded as `ui/` is in GTK). The extension is written when `mac-shell` fixes the paths.
- **Out of this release:** everything under "Not Doing" for the GTK app's first version, plus
  playback, corrections, the GPU, the Mac App Store, Intel Macs (Demucs holds them at torch < 2.3),
  Homebrew (a tap stays an idea for technical users).

### Capability map

| Module id | Responsibility | Depends on | Spec |
|---|---|---|---|
| `shared-core` | `stickler_gtk/logic` and `i18n` move to `stickler_app` (no visible change on Linux, the existing tests guard it); `scripts/xcstrings.py` writes the String Catalog from `po/` | – | done, below |
| `mac-design` | Mockups of every screen of the minimum, following Apple's Human Interface Guidelines, made with the owner on the design canvas; no code | – | done, below |
| `mac-core` | The Python core and the app's models on macOS arm64: Demucs' and MuScriptor's `environments` widened (a `digests.yaml` pair for Linux, behaviour unchanged there), the POSIX spots checked, the test suite on a macOS runner | – | approved, below |
| `core-bridge` | `stickler-bridge`: the core as a subprocess speaking JSON lines (analyse with progress and cancel, pages as SVG with bar positions, export, setup, settings, recent songs); the contract lives here, tested in Python | `shared-core`, `mac-core` | approved, below |
| `mac-shell` | SwiftUI app: window, menu bar, open or drop a song, analysis steps with cancel, errors, recent songs, export, the core started and stopped; the setup assistant (consent, model download with progress, resumable, "Remove Downloaded Models…"), moved here from `mac-setup` (owner, 2026-11-18) | `core-bridge`, `mac-design` | approved, below |
| `mac-sheet` | Sheet music in a `WKWebView` from the core's SVG pages, zoom, title, artist and tempo in the window | `mac-shell` | approved, below |
| `mac-package` | `.app` with `uv` and the core's sources, a Python fetched by `uv` at setup (as in the AppImage), ad-hoc signed `.dmg`, release workflow, install guide with pictures | all | approved, below |

Build order: `shared-core`, `mac-design`, `mac-core` (in parallel) → `core-bridge` →
`mac-shell` (with the setup, owner 2026-11-18) → `mac-sheet` → `mac-package`.

Out of order on purpose, like the Flatpak sandbox trial before: a **packaging spike** early in
`mac-package` (an ad-hoc signed `.app` from a macOS runner that runs `uv`, builds ADTOF's
environment and analyses a clip on the owner's Mac after "Open Anyway"), because a failure
changes `mac-shell`'s setup and `core-bridge`.

### Tech stack
- Swift 6 and SwiftUI with the Observation framework, deployment target macOS 26 (owner, 2026-11-17), `WKWebView` for the
  sheet music, Swift Package Manager; Xcode as installed on GitHub's `macos-26` arm64 runner
  (Xcode 26.x default, checked on 2026-11-17; the exact version is pinned in the workflow when
  `mac-shell` starts, newest stable at that time).
- SwiftLint, newest release at that time (0.65.x on 2026-11-17), as a pinned binary in CI.
- The Python core unchanged: `uv`, Python 3.12–3.14, the adapters' own environments.
- No new Python dependencies for the bridge (JSON lines over stdin/stdout, standard library).

### Commands (planned)
```
uv run stickler-bridge                     # the core for the Mac app (JSON lines)
uv run python scripts/xcstrings.py         # po/*.po → mac/Stickler/Localizable.xcstrings
xcodebuild -scheme Stickler -destination 'platform=macOS' test   # on a macOS runner
swiftlint --strict mac/
scripts/check.sh task                      # unchanged; also checks the String Catalog is current
```

### Project structure (additions)
```
src/stickler_app/         # the shared app logic (was src/stickler_gtk/logic) and i18n
src/stickler_gtk/         # GTK widgets only, importing stickler_app
mac/                      # the Swift package / Xcode project of the Mac app
mac/Stickler/             # SwiftUI views and the bridge client
mac/SticklerTests/        # XCTest
scripts/xcstrings.py      # String Catalog from po/
.github/workflows/mac.yml # build, lint, test, screenshots
.github/workflows/release.yml # the .dmg on release (job `mac`, module `mac-package`)
docs/install-macos.md     # install guide with the "Open Anyway" pictures
```

### Testing strategy
- The bridge's contract is tested in Python (pytest, the 95 % rule): every message, errors,
  cancellation, a fake analysis as in the GTK widget tests.
- Swift: XCTest for the bridge client and the view models against a recorded or fake core;
  pure views are checked by screenshots on the runner and by the owner.
- `mac-core`: the existing test suite on a macOS arm64 runner, plus the adapters' smoke tests
  for ADTOF and Beat This! on the runner's CPU.
- The String Catalog: a test that every `msgid` is in it, placeholders and plurals kept, for
  every language in `po/LINGUAS`.

### Boundaries
- **Always:** keep the Linux app and the benchmark unchanged in behaviour; run `scripts/check.sh
  task` before every commit; every Swift change goes through the macOS workflow before it counts.
- **Ask first:** paying for anything (Apple Developer Program, runners beyond the free tier);
  changing a model's environment beyond widening its platforms; a new Python dependency; moving a
  feature from Python into Swift.
- **Never:** ship model weights; ship a feature in Swift that the core could do; weaken
  CONSTRAINTS.md for Swift; claim a Mac check that the owner has not done.

### Success criteria
1. On the owner's Mac (macOS 26), the `.dmg` from a GitHub release installs after "Open Anyway", the setup
   assistant downloads the Fast models, and a song becomes sheet music; export of MusicXML, PDF
   and the drum track works.
2. The app is in English, German and Spanish from the same `po/` files as the GTK app.
3. The Linux app, the command line and the benchmark behave as before (all tests green, cache
   keys unchanged except the documented `digests.yaml` pair).
4. The macOS workflow builds, lints and tests on every push; the release attaches the `.dmg`.
5. CONSTRAINTS.md covers Swift; coverage ≥ 95 % outside pure views.

### Open questions
Decided (owner, 2026-11-17): the oldest macOS is 26 (the owner tests on it; the torch wheels
need 14, so 26 is the app's own floor). Decided (owner, 2026-11-18): Fast only in the first Mac
version (see Objective); the bridge is one long-running process per app start that holds the
app's state in Python and sends all of it on every change (module `core-bridge`).

1. Does `uv` run the models from inside an ad-hoc signed `.app` after "Open Anyway" (quarantine
   of the downloaded `uv`, Python and wheels)? Answered by the packaging spike.

### Module `shared-core`

> Status: **done** 2026-11-17 (tasks 92–95, Checkpoint R; the owner checked the app). Approved
> by the owner on 2026-11-17 (the Mac app shares the app ID `ng.tshia.Stickler`). Plan: `tasks/plan.md` ("`shared-core`"), tasks 92–95.

**Objective.** The app's logic and its translations no longer belong to the GTK app but to a
neutral package that both apps use: GTK in process as today, the Mac app later through
`core-bridge`. The Mac app's String Catalog is generated from `po/`. Nothing changes that a
Linux user could see.

**Assumptions** (from the code on 2026-11-17):
1. `src/stickler_gtk/logic/` (15 modules, about 1,500 lines) imports no GTK; it depends only on
   `stickler`, Verovio, `stickler_gtk.i18n` and `stickler_gtk.prefix` (`paths.py`).
2. `po/stickler.pot` has 156 texts, 2 with plural forms, no `msgctxt`, no `%` formats; the
   placeholders are named (`{reason}`, `{name}`, …), one with a format spec (`{size:n}`). German
   and Spanish use `nplurals=2; plural=(n != 1)`.
3. The Mac app's bundle identifier is the same app ID, `ng.tshia.Stickler`.

**Scope.**
1. **Package `src/stickler_app/`:** the 15 modules of `stickler_gtk/logic/` with their names
   unchanged (`stickler_app.session`, `stickler_app.engraving`, …), `i18n.py`, and in
   `__init__.py` what both apps share: `APP_ID`, `APP_NAME`, `prefix()`. `stickler_gtk/logic/`
   and `stickler_gtk/i18n.py` are removed, without re-export shims; `stickler_gtk` imports from
   `stickler_app`. Only moves and import changes: no behaviour, text or signature changes.
2. **Everything that names the old paths:** `pyproject.toml` (packages, coverage source and
   omit), `scripts/i18n.sh` (both packages scanned), the Flatpak manifest and
   `scripts/appimage.sh` (copy `src/stickler_app` too), `scripts/demo.py`, CONSTRAINTS.md (the
   boundary and coverage rows name `stickler_app`).
3. **Boundaries, tested in `tests/gtk/test_boundaries.py`:** `stickler_app` imports no `gi` and
   no `stickler_gtk`; `stickler` imports neither `stickler_app` nor Verovio; `stickler_app` may
   import Verovio (LGPL, the app's alone, as before).
4. **Tests:** the tests of the moved logic move to `tests/app/` (they need no GTK); the widget
   tests (`test_widgets.py`, `test_player.py`) and the boundary test stay in `tests/gtk/`.
5. **`scripts/xcstrings.py`:** writes `mac/Stickler/Localizable.xcstrings` (String Catalog, JSON,
   `"version": "1.0"`, `"sourceLanguage": "en"`) from `po/stickler.pot` and every language in
   `po/LINGUAS`:
   - **Key and placeholders:** the key is the English text with each named placeholder replaced
     by a positional one in order of first appearance: `{reason}` → `%1$@`, a number such as the
     `n` of a plural → `%1$lld`, `{size:n}` → `%1$@` (the core formats sizes). A translation
     uses the same numbers by name, so a reordered sentence stays right.
   - **Plurals:** a `msgid_plural` entry becomes `variations.plural` with `one` (msgstr[0]) and
     `other` (msgstr[1]); a language whose `Plural-Forms` differs from `(n != 1)` makes the
     script stop with an error instead of guessing.
   - **Comments:** `Translators:` comments become the entry's `comment`.
   - **Missing or fuzzy translations** are left out (the app shows English), as gettext does.
   - **Deterministic:** sorted keys, fixed indentation; `--check` exits non-zero when the file in
     the repository differs from what it would write, and `scripts/check.sh` runs it.
   - Swift's own texts (menus, buttons) come into `po/` through extraction from Swift sources,
     which `mac-shell` specifies; this script turns whatever is in `po/` into the catalog.

**Success criteria.**
1. All tests green, coverage ≥ 95 % with `stickler_app` counted; `scripts/gtk.sh test` green.
2. `scripts/gtk.sh` starts the app and an analysis, export and playback work as before (owner's
   quick check on the laptop).
3. Flatpak and AppImage build from the branch and start (as for `packaging`).
4. `po/stickler.pot` is unchanged after `scripts/i18n.sh` (same texts, only source references
   change).
5. `scripts/xcstrings.py --check` passes in `scripts/check.sh`; its tests cover placeholder
   mapping incl. reordering, plurals, comments, left-out entries, determinism and the error for
   an unknown plural rule.
6. Adapter cache keys unchanged (no adapter file touched).

**Out of scope.** `stickler serve` (`core-bridge`); extracting Swift texts (`mac-shell`); any
change of behaviour or text; the Xcode project (only the catalog's path under `mac/` is fixed
here).

### Module `mac-core`

> Status: **done** (Checkpoint S, 2026-11-18). Approved by the owner on 2026-11-17 (the peak RAM fix counts as behaviour-neutral on
> Linux, with `digests.yaml` pairs; no Hugging Face token in CI). Plan: `tasks/plan.md`
> ("`mac-core`"), tasks 96–99.

**Objective.** The Python core and the app's models run on macOS arm64 (CPU), checked on every
push by a macOS runner, before any Swift exists. Linux behaves exactly as before.

**Assumptions** (from the code and the research of 2026-11-16, checked 2026-11-17):
1. The app's models are those of its modes: ADTOF and Beat This! (Fast), Demucs and MuScriptor
   medium (Quality). Release 7 replaced none of them (ADR 0008, 2026-11-17).
2. ADTOF's and Beat This!'s locks already hold torch 2.15 wheels for `macosx_14_0_arm64`;
   Demucs', MuScriptor medium's and MuScriptor large's `pyproject.toml` restrict
   `environments` to `sys_platform == 'linux'` (a leftover from an old torch on Intel Macs).
3. The process handling (`os.killpg`, `start_new_session`, `SIGKILL`) and `resource` are POSIX
   and exist on macOS; `torch.cuda` is false there, so `choose_device("auto")` gives the CPU.
4. **Found while writing this spec:** `stickler_adapter._peak_rss_mb` divides `ru_maxrss` by
   1024 because Linux reports KiB; macOS reports bytes, so every Mac `meta.json` would show a
   peak RAM 1024 times too high.
5. ffmpeg and ffprobe come from the `PATH` (Homebrew on the runner); how the packaged app
   finds them is `mac-package`'s question. Until then the app puts Homebrew's prefixes in the
   core's `PATH` (module `mac-shell`, "Where the core is").

**Scope.**
1. **Wider platforms:** Demucs and MuScriptor medium get `environments = ["sys_platform ==
   'linux'", "sys_platform == 'darwin' and platform_machine == 'arm64'"]` and a new lock.
   MuScriptor large likewise (a release 7 candidate; cheap to keep in step). **The Linux
   resolution must stay identical:** a script compares every package, version and wheel hash
   that applies to Linux before and after; only then is the change behaviour-neutral on Linux,
   and the old → new digests go into `src/stickler/digests.yaml` (CLAUDE.md). If anything for
   Linux moves, the change is a real one: stop and ask the owner (results would be recomputed).
2. **Peak RAM on macOS:** `_peak_rss_mb` reads bytes on `darwin`, KiB elsewhere. This edits
   `adapters/_common`, so every adapter's digest changes; on Linux the result is the same
   number, so each adapter gets a `digests.yaml` pair (taken with `stickler cache-digests`
   before and after, in the same commit). A test fixes both units.
3. **macOS in CI:** a job on GitHub's `macos-26` arm64 runner (free for a public repository)
   with Python 3.14 and Homebrew's ffmpeg runs `scripts/check.sh task` (no GTK there; the GTK
   tests stay Linux-only as today). A test that cannot hold on macOS is marked
   `skipif(sys.platform == "darwin", reason=...)` with the reason, never skipped silently, and
   named in the commit message (CONSTRAINTS.md).
4. **The models on the runner's CPU:** the smoke tests of ADTOF, Beat This! and Demucs
   (`pytest -m adapters`, their synthetic clips) after `stickler setup` for those three, in the
   same job or a second one that runs on pushes touching `adapters/` or `src/stickler/`, and
   weekly. MuScriptor is gated (Hugging Face login): on the runner only its lock is checked
   (`uv sync --locked`); it runs on the owner's Mac at the checkpoint if Quality goes into the
   first Mac version.
5. **Times on the runner:** the smoke tests' `meta.json` seconds and peak RAM are printed into
   the job summary, a first look at the CPU cost on Apple Silicon (the owner's Mac gives the
   real numbers later).

**Success criteria.**
1. The macOS job is green on every push: lint, floor guard, all tests with ≥ 95 % coverage.
2. ADTOF, Beat This! and Demucs pass their smoke tests on the runner's CPU, with a plausible
   peak RAM (MB, not GB × 1024).
3. On Linux: every adapter's Linux packages identical before and after (the comparison
   script's output in the commit), all cache entries found under the new digests (nothing
   recomputed: `stickler eval` for the three configs still reads every result), CI green on
   3.12 and 3.14.
4. No test skipped without a stated reason.

**Out of scope.** Metal/MPS (`mac-gpu`); `stickler serve` (`core-bridge`); how the `.app`
ships Python, ffmpeg and `uv` (`mac-package`); Intel Macs; the release 7 candidates other than
keeping MuScriptor large's platforms in step.

**Decided (owner, 2026-11-17):** no Hugging Face token in CI; MuScriptor is only resolved on the
runner and runs on the owner's Mac at the checkpoint (if Quality is in the first Mac version).

### Module `mac-design`

> Status: **done** 2026-11-17: every screen approved by the owner on the private design canvas
> "Stickler Mac screens" (a canvas of its own); sources in [docs/design/mac/](docs/design/mac/README.md).
> The playback screens (M10, for `mac-playback` in a later release) approved on 2026-11-24.
> The corrections screens (M11, for `mac-corrections`) approved on 2026-11-25.

**Objective.** Mockups of every screen of the Mac app's first version, made with the owner on
the design canvas, following Apple's Human Interface Guidelines for macOS 26. No code. The Mac
modules build what is drawn here, as the GTK modules built the `design` screens.

**Screens** (the minimum of release 8, M10 for the playback of a later release, M11 for the
corrections):

| # | Screen | Module |
|---|---|---|
| M1 | First start: consent (what is downloaded, sizes, ADTOF's non-commercial licence) | `mac-shell` (was `mac-setup`, owner 2026-11-18) |
| M2 | First start: download with the setup steps | `mac-shell` (was `mac-setup`, owner 2026-11-18) |
| M3 | First start: a server is not answering (names it, keeps what is done, retry) | `mac-shell` (was `mac-setup`, owner 2026-11-18) |
| M4 | Empty window: drop area, "Open a Song…", recent songs | `mac-shell` |
| M5 | Analysis: the steps, cancel | `mac-shell` |
| M6 | Sheet music: title, artist, tempo and time signature in the window; zoom | `mac-sheet` |
| M7 | Export: menu or toolbar button, the save panel's start, the "saved" note | `mac-shell` |
| M8 | The menu bar: Stickler, File (Open, Open Recent, Export), View (zoom, appearance follows the system), Window, Help | `mac-shell` |
| M9 | Light and dark: M4 and M6 in both | all |
| M10 | Playback (a later release): the controls, the volume popover, the Controls menu; light and dark | `mac-playback` |
| M11 | Corrections: the inspector, light; dark while playing and while a correction is written; View › Show Corrections | `mac-corrections` |

**Carried over from the GTK `design` (same app, same words):** one step list for setup and
analysis (done, running, waiting, a short line each; model names only in setup); English copy
written for drummers, German and Spanish through `po/`; the sheet music inverted in dark mode,
the bar marker blue; tempo and time signature in the window, not on the page; the cost of the
drum track export announced before it starts.

**Different on the Mac (proposed, to settle on the canvas):**
- **Native controls:** SwiftUI's toolbar, buttons, progress and sheets in the system's look and
  accent colour; no libadwaita look.
- **The menu bar carries the commands** (macOS apps put open, export, zoom and appearance there);
  the toolbar keeps open and export only. No hamburger menu.
- **Appearance follows the system**; no three-way switch in the app (macOS apps rarely have one).
- **Note size** as View → Zoom In / Zoom Out / Actual Size (⌘+, ⌘−, ⌘0) instead of the GTK
  menu's "− 100 % +" row.
- **Recent songs** also in File → Open Recent (the system's list), besides the empty window.
- **Errors** as alerts or inline text as the HIG says; the GTK app's toasts become a short note
  in the window.
- **App icon:** the macOS shape (a rounded square the system masks) built from the GTK icon's
  layers (paper, staff, notes, sticks), drawn on the canvas with the screens.

**Success criteria.**
1. Every screen M1–M9 is on the canvas, in light and dark where M9 says so, and approved by the
   owner.
2. The canvas sources are copied to `docs/design/mac/` (the live canvas stays private, as for
   the GTK mockups), and the decisions are written here.
3. Every text on the screens exists in `po/` or is listed for `mac-shell` to add.

**Out of scope.** Narrow windows
(macOS windows have a minimum size; decided in `mac-shell`); the install guide's "Open Anyway" pictures (`mac-package`).

**Decided (owner, 2026-11-17):** a design canvas of its own for the Mac screens (the GTK canvas
stays as it is); the macOS app icon is part of this module.

**Decisions from the mockups (owner, 2026-11-17):**
- **Window:** a unified toolbar (title, and under it artist, tempo and time signature once a
  song is open); on the right a capsule with Open and Export (Export is a menu, disabled without
  a song). Built first as two toolbar items, which macOS 26 draws as two round
  glasses (a menu button gets glass of its own); kept so on 2026-11-19, merged into one capsule
  on 2026-11-25 (owner, with M11's toolbar): Open and the Export menu as one view in one
  toolbar item (a `ControlGroup` is split into items again), the Corrections button alone
  after a fixed space. The sheet music sits on a grey desk, the page as in the GTK app.
- **First start** comes as sheets over the empty window (consent, download, a server not
  answering), with the GTK app's texts and step list; buttons right-aligned, the default one blue.
- **Export menu** items carry a second line (macOS 14 and later): PDF, MusicXML, Drum Track,
  then Open With…; after saving, a short bar at the bottom of the window with "Show in Finder"
  instead of a toast.
- **Menu bar:** Stickler (About, Remove Downloaded Models…, Hide, Quit; **no Settings window**:
  appearance follows the system and zoom is in View), File (Open… ⌘O, Open Recent, Export, Close
  Window), Edit (the system's), View (Zoom In ⌘+, Zoom Out ⌘−, Actual Size ⌘0, Full Screen),
  Window, Help.
- **App icon:** the GTK icon's layers on the macOS shape, background night blue `#183a63`
  (owner, 2026-12-05, "Change 2026-12-05: night blue"; `#e8894a` from 2026-11-20, `#2f5d8c`
  before); on the tile the wave starts white and fades into its blue; a dark variant with a dark
  sheet and white notes.
- **New texts for `po/`** (added by `mac-shell`): "Show in Finder", "Takes about 15 seconds",
  "Open Recent", "Clear Menu" (the last two may come from the system).

**Playback screens M10 (owner, 2026-11-24).** The GTK app's behaviour (module `playback`), drawn
the macOS 26 way, for `mac-playback`:
- **Controls:** a glass capsule floating over the desk at the window's bottom, the sheet
  scrolling under it: Previous Bar, Play/Pause, Next Bar (plain glyphs, as in Apple's Music; the
  step buttons at the owner's wish, the GTK app has only the keys), the time, a position slider,
  the length, "Bar 2 of 110", Volume, and Song · Hits · Both as the native segmented picker.
- **Volume:** a popover above the button with two sliders, Song and Detected hits (70 % and
  100 % at first, remembered per song, as in the GTK app).
- **A Controls menu** between View and Window, named as in Apple's Music: Play or Pause (Space;
  the entry says what Space does now), Previous Bar (←), Next Bar (→), Go to the Start (⌥←, as
  in QuickTime Player; Stickler also takes Home, as on Linux), then Song, Hits and Both with a
  checkmark.
- **The bar marker** in the accent colour; a click on a bar jumps there. The "saved" note (M7)
  moves up above the capsule while a song is open.
- **Checked against Apple's support guides (2026-11-24):** Music names the menu ("Choose
  Controls > Shuffle") and uses Space and the arrows for play and the previous or next song;
  QuickTime Player goes to the beginning of a movie with Option-Left Arrow and does not name
  Home. Not checked: the TV app.
- **New text for `po/`** (added by `mac-playback`): "Controls". Previous Bar, Next Bar, Go to
  the Start, Song, Hits, Both, Volume and Detected hits exist.

**Corrections screens M11 (owner, 2026-11-25).** The GTK app's corrections (module
`corrections`), drawn the macOS 26 way, for `mac-corrections`:
- **An inspector** at the window's trailing edge (SwiftUI's `inspector`), 300 points wide; the
  desk and the sheet narrow beside it, the playback capsule stays over the desk. It exists only
  with a result. Open or closed is remembered across launches, as in Xcode and Pages (the GTK
  app starts closed).
- **Opened and closed** by a toolbar button at the far right (the trailing-sidebar glyph, help
  "Corrections") and by View › Show Corrections / Hide Corrections, ⌃⌘I. ⌃⌘I is the key of
  Apple's `InspectorCommands` (its documentation, checked 2026-11-25); the item has its own
  words so it says what opens (owner), not the system's "Inspector".
- **Beat** (a grouped form section): Tempo as a segmented control, Half · As Detected · Double;
  Beats per bar and First “one” as steppers with their value beside them (1–12; "Beat 1" …
  "Beat n", with the line "Beats before it are a pickup").
- **Easier to Read:** Simplify ("Nearly equal bars get one pattern") and Repeat signs ("Equal
  bars are written once") as switches.
- **Back to Detected** under the sections, disabled while nothing is corrected.
- **Every change applies at once.** While the core writes the corrected notes, a small spinner
  turns and the old sheet stays (owner: shown, although it is mostly under a second; the GTK
  app shows nothing). Drawn after the subtitle; built left of Open and Export (owner,
  2026-11-25, while building: macOS puts an app's toolbar items only before the title, per
  Apple's `ToolbarItemPlacement.navigation`, so "after the subtitle" would need a title drawn
  by the app).
- **New texts for `po/`** (added by `mac-corrections`): "Show Corrections", "Hide Corrections".
  Every other text exists from the GTK app.

### Module `core-bridge`

> Status: **done** (Checkpoint T, 2026-11-19). Approved by the owner on 2026-11-18 (GTK moves onto the controller in this
> module). Decided before the draft (owner, 2026-11-18): Fast only; one long-running process per
> app start; the state lives in Python and is sent whole on every change. Plan:
> `tasks/plan.md` ("`core-bridge`"), tasks 100–106.

**Objective.** The Mac app reaches the shared core through one subprocess that speaks JSON
lines over stdin and stdout. Python keeps everything that is not drawing: what the window
shows (`stickler_app.session`), the analysis, the setup, exports, recent songs, settings and
every text the user reads, already translated. Swift sends commands and draws the state it is
sent; it never rebuilds a flow. The contract is written and tested here, before any Swift
exists.

**Assumptions** (from the code on 2026-11-18):
1. The states and their changes are in `stickler_app.session` (8 states, pure functions), but
   the flows that drive them live in the GTK window (`stickler_gtk/ui/window.py`, 918 lines):
   the analysis thread and its cancel token, the setup with its download meter sampled twice a
   second, the model check at start (`setup.sync_adapters`, `api.mode_ready`, the stored
   consent), recent songs, "Remove Downloaded Models…" and the drum track export with its cost.
   A bridge that only exposed `session` would leave these to Swift.
2. `stickler` may import nothing but itself (boundary test; the CLI imports only
   `stickler.api`), so the bridge cannot be `stickler serve` as planned: it is an entry point
   of `stickler_app`.
3. The PDF is written by the GTK interface (`ui/pdf.py`: cairo and librsvg from `gi`); the core
   only engraves the A4 pages as SVG (`engraving.a4_pages`).
4. `stickler_app.paths` knows "flatpak" and "appimage" and the XDG folders; a Mac app has
   neither and keeps its files under `~/Library`.
5. Every text the window shows is built in Python with gettext (`steps`, `session.failed`,
   `exports.drum_track_cost`, `recent.rows`, `setup`); the language comes from `LANGUAGE`.

**Scope.**
1. **A GUI-neutral controller, `stickler_app.controller`:** the flows of assumption 1, moved
   out of the GTK window's logic into one class that owns the current `session.State`, runs
   long work in a thread (one job at a time; a new analysis cancels the running one, as now),
   samples the setup meter, and hands every new state to a callback. The host decides on which
   thread the callback runs (GTK: the main loop; the bridge: its writer). Behaviour is the GTK
   window's today, nothing new; the tests drive it with the fake adapters of the widget tests.
2. **The bridge, `stickler_app.bridge`** (entry point `stickler-bridge`, also `python -m
   stickler_app.bridge`): one process per app start, standard library only.
   - **Lines:** one JSON object per line, UTF-8, on stdout; logs and tracebacks on stderr only.
     The bridge's first line is `{"event": "hello", "protocol": 1, "version": "<release>",
     "language": "<code>"}`.
   - **One contract, no fallbacks (task 332, B2, 2026-12-16).** The core and the apps ship in one
     package, so an app never meets an older core: every field `docs/bridge.md` names is always
     sent, with `null` only where it says so. An app reads a line as it is documented and does
     not guess a value for a field that is missing: such a line is a defect of the build, not an
     older core. It ends where any unreadable line ends: the app logs it and goes on (a state,
     an event or a reply it cannot read changes nothing). Only the protocol's version in
     `hello` is checked. Unknown events, states and `kind`s of a newer core are still skipped.
   - **Commands** from Swift: `{"id": <int>, "cmd": "<name>", ...arguments}`. Every command gets
     exactly one reply, `{"id": <int>, "ok": true, ...}` or `{"id": <int>, "ok": false,
     "error": {"code": "<stable id>", "message": "<translated>"}}`. A reply comes at once; long
     work is reported through state events, not through the reply.
   - **Events:** `{"event": "state", "seq": <int>, "state": {...}}` after every change, the
     whole state each time (a few kB; the SVG pages are not part of it), and `{"event":
     "recent", "rows": [...]}` when the recent songs change, and `{"event": "notice", "text":
     "<translated>", "opens": <path or null>}` for a short message the GTK window shows as a
     toast (a correction or the recent songs not saved, a file saved: `opens` names it, so the
     app can offer to open it; the state stays). `seq` grows by one per event, so Swift can drop
     a late one.
   - **The state** as JSON: `kind` (`empty`, `consent`, `setting_up`, `setup_failed`,
     `analysing`, `result`, `exporting`, `failed`) and the fields Swift draws, already
     translated: step rows (`id`, `label`, `detail`, `state`), the consent's models with their
     texts, sizes and licence (from `setup.model_text`, `setup.total_size`), the result's
     `title`, `subtitle`, `tempo`, `meter`, the failure's `title`, `description`, `details`,
     `can_retry`; and which commands are possible now (`can_export`, `can_cancel`, …), so Swift
     enables menu items from the state alone.
   - **Commands** (the minimum of release 8): `start` (the model check; leads to `empty`,
     `consent` or `setting_up`), `agree`, `not_now`, `retry_setup`, `open {path}`, `cancel`,
     `retry`, `close` (back to `empty`), `pages {width, zoom}` (reply: the pages of the current
     result as SVG with width, height and the written bars' rectangles, from
     `engraving.engrave`), `a4_pages` (the A4 pages for the PDF), `export_musicxml {dest}`,
     `drum_track_cost` (reply: minutes, text, whether Demucs is downloaded first),
     `export_drum_track {dest}` (both replaced in release 20 by `track_cost` and `export_track`, module `bridge-texts`), `forget_recent {path}`, `settings` and `set_zoom {zoom}`,
     `zoom_in`, `zoom_out`, `actual_size` (reply: the new zoom), `removal_sizes` and
     `remove_models {everything}`, `quit`.
   - **Errors:** a line that is not JSON, an unknown command or a wrong argument gets an error
     reply (`bad_request`, `unknown_command`, `bad_argument`) and the bridge keeps running; a
     command that does not fit the state (`export_musicxml` without a result) gets `not_now`.
     A failure inside a flow becomes a `failed` or `setup_failed` state, as in GTK. A command
     that fails for an unforeseen reason (a bug) gets `internal`, its traceback goes to stderr,
     and the bridge keeps running (owner, 2026-11-18).
   - **Ending:** `quit`, or stdin closing (the app quit or crashed), cancels the running job,
     waits for its clean-up (at most 2 s, as the GTK window does) and exits 0. The models run
     in their own process groups and are killed by the cancel, so nothing outlives the app.
3. **The PDF stays drawing:** the bridge gives the A4 pages as SVG; writing them into a PDF is
   the interface's job, as `ui/pdf.py` is GTK's (`mac-shell` draws them with WebKit or Core
   Graphics). This needs no new Python dependency (cairo without `gi` would be one: ask first).
4. **A Mac kind in `paths`:** `packaged()` also returns `"macos"` when the app's launcher sets
   `STICKLER_PACKAGED=macos`; then models, results and settings go under `~/Library/Application
   Support/Stickler` and the scores and clicks under `~/Library/Caches/Stickler` (Apple's
   folders), unless XDG variables are set. Linux paths do not change (their tests stay as
   they are).
5. **Translations:** the bridge loads the catalogue of `LANGUAGE`, which Swift sets from the
   user's preferred languages when it starts the process; `hello` names the language found.
   `LANGUAGE` is written as gettext reads it (owner, 2026-11-19, found at the check on the
   Mac: `de-DE` was not read as German): `de_DE` for the Mac's `de-DE`, and the list ends
   with `en` at the first English entry, because English is the source's language and has no
   catalogue, so gettext would go on to a later language.
   How the `.mo` files reach the `.app` is `mac-package`'s; until then `scripts/mo.sh` builds
   them into the checkout's environment (`docs/mac-development.md`).
6. **The contract on paper:** `docs/bridge.md` lists every command, reply, event and state
   field with an example line. A test checks that the commands in it and in the code are the
   same set, and that every state kind is documented.
7. **GTK onto the controller** (owner, 2026-11-18): the GTK window uses
   `stickler_app.controller` too, so each flow exists once. The widget tests stay as they are and must pass
   unchanged; the owner checks the app on the laptop as at Checkpoint R.

**Testing.**
- The controller: pytest with the fake adapters (an analysis, a cancel in every state, a failed
  setup and Try Again, the consent, the drum track with and without the download, the removal),
  the 95 % rule.
- The bridge in process (its loop reading and writing in-memory streams): every command, every
  error reply, `seq` order, a cancelled analysis, stdin closing during a job.
- The bridge as a real subprocess once: `hello`, `open` on a short fixture song with fake
  adapters until `result`, `pages`, `quit`; and that closing stdin ends it and its model
  process within 3 s.
- On the macOS runner the same tests run (the `macos` job), with `STICKLER_PACKAGED=macos` for
  the paths.

**Success criteria.**
1. `stickler-bridge` passes every test above on Linux and on the macOS runner; coverage stays
   ≥ 95 %.
2. A song becomes a `result` and its pages through the bridge alone, driven by a small script
   (`scripts/bridge_demo.py`) on the laptop with the real Fast models: the same MusicXML as the
   GTK app's for that song.
3. Closing the bridge's stdin in the middle of an analysis leaves no process behind and no
   half-written cache entry.
4. The GTK app behaves as before (widget tests unchanged and green; the owner's quick check),
   and the adapter cache keys are unchanged (no adapter file touched).
5. `docs/bridge.md` matches the code (its test).

**Out of scope.** Swift (`mac-shell`); Quality, playback and corrections (their commands come
with `mac-playback` and `mac-corrections`, the state already carries what they will need); how
the `.app` finds `uv`, Python and ffmpeg (`mac-package`); a socket or several clients; more
than one window.

**Decided (owner, 2026-11-18):** GTK moves onto the controller in this module, as its last
task (scope 7), so no flow exists twice even for a while.
**Decided (owner, 2026-11-18, after Task 100):** the controller reports what the window showed
as a toast as a `Notice`, and the bridge sends it as a `notice` event.

### Module `mac-shell`

> Status: **done** (Checkpoint U, 2026-11-19). Approved by the owner on 2026-11-18. Plan: `tasks/plan.md` ("`mac-shell`"),
> tasks 107–116. Decided before the draft (owner,
> 2026-11-18): the owner tries each stage as an app built by CI that starts the core from a
> checkout on the Mac; the Swift code that talks to the core is a package of its own that also
> builds and tests on Linux; when the core stops, the window says so and offers to start it
> again; until `mac-sheet`, a result shows a placeholder and every export works; the setup
> assistant (screens M1–M3) is part of this module, not of a later `mac-setup`.

**Objective.** The first Stickler that runs on a Mac: the SwiftUI window of `mac-design` (M1–M5,
M7, M8 and M9 for M4) over the core that `core-bridge` made. A drummer opens or drops a song,
agrees to the download on the first start, watches the steps, cancels, sees errors, and saves
MusicXML, PDF and the drum track. The sheet music itself comes with `mac-sheet`; the `.dmg`
with `mac-package`.

**Assumptions** (from the code and the web on 2026-11-18):
1. The bridge (`docs/bridge.md`) carries every state, command and text this module needs,
   translated; the app enables buttons and menu items from the state's `can_*` fields alone.
2. A packaged Mac app runs the core with `STICKLER_PACKAGED=macos` and
   `STICKLER_ADAPTER_SOURCES` (the adapters' sources it ships): models, results and settings go
   to `~/Library/Application Support/Stickler`, scores to `~/Library/Caches/Stickler`, and
   "Remove Downloaded Models…" is allowed (`stickler_app.paths`).
3. GitHub's `macos-26` arm64 runner has Xcode 26.6 as its default (26.0.1–26.6 installed,
   runner-images README of 2026-11-02); the `ubuntu-26.04` runner has Swift 6.4.2; SwiftLint
   0.65.1 (2026-08-21) has macOS and Linux binaries; XcodeGen 2.47.0 (2026-11-17) generates
   Xcode 26 projects.
4. On Linux, Foundation has `Process`, pipes and `JSONDecoder`, but not `FileHandle.bytes`
   (swift-corelibs-foundation, main, 2026-11-18): the client reads lines itself.
5. `actions/upload-artifact` drops file permissions in its zip; a `.app` keeps its executable
   bit and signature only as a `ditto` zip or a tar uploaded with `archive: false`.
6. An ad-hoc signed app downloaded in a browser is blocked on its first start; macOS 15 and
   later open it only through System Settings › Privacy & Security › Open Anyway (Apple, support
   article 102445, 2026-05-27).

**Scope.**
1. **`SticklerCore`, a Swift package with Foundation only** (`mac/SticklerCore/`): starts the
   core as a subprocess (`uv run stickler-bridge` in the checkout, with the environment of
   assumption 2), writes commands as JSON lines and reads its lines on a thread of its own (no
   `FileHandle.bytes`), decodes `hello`, `state`, `recent`, `notice` and replies into Swift types
   that mirror `docs/bridge.md`, matches each reply to its command by `id`, and notices when the
   process ends (its exit status and stderr's last 40 lines kept for the error page). An
   `@Observable` model for the window holds the latest state, the recent songs and the notices;
   it never decides a flow, it only forwards commands (SPEC "Release 8", one shared core).
   Builds and tests on Linux (Swift 6.4) and macOS.
2. **The app, `mac/Stickler/`** (SwiftUI, Swift 6, Observation, deployment target macOS 26):
   - **Window** (M4, M5, M9): the unified toolbar with title and, once a song is open, the
     subtitle line; the capsule with Open and Export; the empty window with the drop area,
     "Open a Song…" and the recent songs (a missing file dimmed with a remove button, as in
     GTK); the step list with Cancel for analysis and drum track; the error page with
     "Technical Details", "Open Another Song…" and "Try Again" when `can_retry`.
   - **Result placeholder** (until `mac-sheet`): the grey desk with one centred line, "Sheet
     music ready. Export it as PDF to read it." Never in a release: `mac-package` requires
     `mac-sheet`.
   - **Setup** (M1–M3) as sheets over the empty window: consent with the models, their
     licences and sizes, "Download" and "Not Now"; the download's step list with Cancel and the
     amount downloaded; a failed download naming the server, "Technical Details", "Try Again"
     and "Later". "Remove Downloaded Models…" in the Stickler menu: sizes from
     `removal_sizes`, the checkbox for settings, recent songs and corrections, a destructive
     button.
   - **Exports** (M7): the Export menu with second lines (PDF, MusicXML, Drum Track; Open With…
     opens the MusicXML with the system's chooser); `NSSavePanel` with the core's file name;
     the drum track's cost in an alert first (`drum_track_cost`); the PDF drawn in Swift from
     `a4_pages` (each page's SVG rendered by WebKit, `createPDF`, the pages joined with PDFKit),
     as `ui/pdf.py` does with cairo for GTK. After saving, the bar at the bottom with "Show in
     Finder" (M7); other notices in the same bar.
   - **Menu bar** (M8): Stickler (About, Remove Downloaded Models…, Hide, Quit), File (Open…
     ⌘O, Open Recent with the core's recent songs and Clear Menu, Export, Close Song ⌘W),
     Edit, View (Full Screen only until `mac-sheet` brings zoom), Window, Help (opens the
     README on GitHub). **Close Song** (owner, 2026-11-18, for the Mac and the GTK app): while
     a song is in the window (`can_close`: analysing, result, exporting, failed), ⌘W sends
     `close` and the empty window comes back; otherwise the item reads "Close Window" and ⌘W
     closes the window. The canvas's "Close Window" item is replaced; no back button (a Mac
     app closes a document instead).
   - **The core stopped:** when the bridge exits or does not start (no `uv`, a wrong folder, a
     crash), the window shows "Stickler Stopped Unexpectedly", the technical details (exit
     status, stderr's last lines) and "Start Again", which starts a new core and sends `start`.
     A running analysis is lost; finished results stay in the cache.
   - **Where the core is** (until `mac-package`): on the first start the app asks for the
     Stickler folder (an open panel, the checkout), remembers it, and checks it holds
     `pyproject.toml` and `adapters/`; File › "Choose Stickler Folder…" changes it. `uv` is
     looked for in `~/.local/bin`, `/opt/homebrew/bin` and `PATH`. The core gets the folder of
     the `uv` that was found and Homebrew's two prefixes (`/opt/homebrew/bin`,
     `/usr/local/bin`) in front of its own `PATH` (owner, 2026-11-19, found at the check on the
     Mac: an app started from the Finder has only the system's folders, so the core found
     neither `uv` for the models nor ffmpeg and ffprobe). Gone in `mac-package`, whose `.app`
     brings the core along.
   - **Quitting** sends `quit` and waits at most 3 s for the core to exit, then ends it.
   - **Texts:** every text comes from `po/` through the String Catalog (`scripts/xcstrings.py`);
     the new ones of `mac-design` ("Show in Finder", "Takes about 15 seconds") and of this module
     are added to `po/` with German and Spanish. Window size: at least 640 × 480 points; the
     page beside an inspector at least as wide as the playback controls at their narrowest
     (`mac-playback`, scope 4). While the inspector is open the window is at least as wide as
     that page and the inspector together (2026-12-03: at 640 points the page and the
     inspector overflowed the window, and both were cut off at their edges).
3. **The Xcode project** is generated from `mac/project.yml` by XcodeGen (pinned, in CI), not
   committed: a hand-edited `.xcodeproj` cannot be written or reviewed without Xcode, and no one
   here has one. The generated project is a CI artifact for the owner.
4. **CI, `.github/workflows/mac.yml`:** on `macos-26` with Xcode 26.6 pinned: generate, build,
   `swiftlint --strict`, `xcodebuild test` with coverage; screenshots of every screen in light
   and dark (rendered by the tests from fixed states, saved as artifacts); the ad-hoc signed
   `Stickler.app` as a `ditto` zip artifact. On `ubuntu-26.04`: `swift test` for `SticklerCore`
   against the real bridge with stand-in models (as `tests/app/test_bridge_process.py`).
5. **CONSTRAINTS.md for Swift** (SPEC "Release 8", quality bar): no `swiftlint:disable` or `//
   swiftlint:` comments, no `fatalError("TODO")` or placeholder `preconditionFailure`, no
   `XCTSkip`/disabled tests without a reason in the commit, SwiftLint clean, coverage ≥ 95 % for
   `SticklerCore` and the app's models (pure SwiftUI views excluded, as `ui/` in GTK). The
   app's models include the app target's files that are not views (`Exports`, `Removal`,
   `SheetPDF`, `Panels`; owner, 2026-11-18): measured with `xccov` in CI, gated at 95 %; what
   only AppKit can answer (save and open panels, Open With) sits behind a small protocol with a
   fake in the tests;
   `scripts/floor_guard.py` learns the Swift patterns.
6. **`docs/mac-development.md`:** the owner's Mac set up once (Homebrew, `uv`, `ffmpeg`, `git
   clone`), downloading the CI artifact, "Open Anyway", choosing the folder; what to check at the
   checkpoint.
7. **Open With in the Finder** (owner, 2026-12-16; the declaration changed 2026-12-28). The
   Finder lists Stickler under "Open With" for the songs it reads
   (`stickler_app.paths.AUDIO_SUFFIXES`: MP3, WAV, AIFF, M4A, FLAC, Ogg, Opus, AAC), and Stickler
   **never becomes the default program**; a double click keeps opening what the reader has
   chosen. Its Info.plist declares one document type, `public.audio`, as a viewer
   (`CFBundleTypeRole` Viewer) of rank Alternate (`LSHandlerRank`), in `mac/project.yml`
   (`info`), so the CI build and the release build carry it. Only the general type: the first
   version named each format, and macOS prefers an exact claim to a general one whatever its
   rank, so Stickler became the default for FLAC, which QuickTime Player claims only as
   `public.audio` (measured with seven declarations on macOS 26.7 and 15.8, 2026-12-28; the
   extension alone does the same). The price: Stickler is also listed for audio it does not read
   (CAF, MIDI), and a file of that kind handed over is ignored. `scripts/mac_open_with.swift` asks
   macOS on GitHub's runner, for every format, whether the built app is offered and not the
   default; `tests/test_mac_open_with.py` keeps the declaration and the formats asked about.
   A song handed over this way takes the same path as one
   dropped on the window (`application(_:open:)`, held until the core runs).

**Testing.**
- `SticklerCore` on Linux and macOS: decoding of every example line in `docs/bridge.md` (the
  same lines the Python doc test checks), replies matched to commands, lines split across
  reads, a core that exits (status and stderr kept), and the real bridge as a subprocess with
  stand-in models: `hello`, `open` until `result`, `cancel`, `quit`.
- The app's models with a fake core (XCTest): each state to what the window offers, the setup
  sheets, the export flows up to the save panel's answer, the core stopped and started again.
- Screenshots: each screen of M1–M5, M7 and the stopped core, light and dark, from fixed states;
  the owner compares them with the canvas.
- The PDF: a test writes it from a fixed `a4_pages` reply and checks the page count, A4 size and
  that the tempo mark's text is drawn (Verovio sets it in the Leipzig font; WebKit must have it).

**Success criteria.**
1. On the owner's Mac (macOS 26), the CI's `Stickler.app` opens after "Open Anyway", finds the
   checkout, asks for consent, downloads the Fast models into `~/Library/Application
   Support/Stickler`, and turns a dropped song into a result; Cancel works during the analysis
   and the download.
2. MusicXML, PDF and the drum track are saved; the PDF has the same pages as the GTK app's for
   that song; "Show in Finder" shows the file.
3. Killing the core (`kill` on its process) shows the stopped page; "Start Again" works.
4. Every screen matches the canvas in light and dark (screenshots, the owner's check); English,
   German and Spanish follow the system's language.
5. `mac.yml` is green on every push: build, SwiftLint strict, tests, coverage ≥ 95 % outside
   pure views; `SticklerCore`'s tests green on Linux too. The Linux app and the core unchanged
   (`scripts/check.sh task` green, no adapter file touched).

**Out of scope.** The sheet music, zoom and the bar marker (`mac-sheet`); the `.dmg`, the
bundled core and Python, the install guide (`mac-package`); playback, corrections, Quality, the
GPU; Intel Macs; the Mac App Store.

**Risks.**
- WebKit draws the page's text without the Leipzig font: the PDF test catches it; Verovio can
  embed the font in the SVG, or the app registers `packaging/fonts/Leipzig.ttf`.
- "Open Anyway" missing on the owner's Mac (reported on macOS 15.1): `xattr -dr
  com.apple.quarantine Stickler.app` in `docs/mac-development.md`.
- Line reading on Linux differs from macOS (old `readabilityHandler` end-of-file reports): the
  client reads with `read(upToCount:)` on its own thread, tested on both.

### Module `mac-sheet`

> Status: **done** (Checkpoint X, 2026-11-19). Approved by the owner on 2026-11-18. The sheet's model (scope 1) starts at once
> (owner, 2026-11-18: it is tested on Linux and touches no view); the rest starts when
> `mac-shell`'s checkpoint U is met (the owner's check on the Mac, task 116; met on 2026-11-19).
> Design: screen M6 of `mac-design`
> (`docs/design/mac/Sheet.dc.html`, `Sheet-Dark.dc.html`).

**Objective.** The Mac app shows the sheet music instead of `mac-shell`'s placeholder: the
result's pages, as wide as the window, light and dark, with the note size of the View menu. A
drummer opens a song and reads its drums in the window, as in the GTK app; nothing about the
sheet is decided in Swift (SPEC "Release 8": one shared core, two thin interfaces).

**Assumptions** (from the code on 2026-11-18):
1. The core engraves already (`core-bridge`): `pages` returns the result's pages as SVG at a
   width and note size, with every written bar's rectangle; `settings`, `set_zoom`, `zoom_in`,
   `zoom_out` and `actual_size` keep the note size for every song (0.5 to 3, ×1.25 a step).
   `SticklerCore` decodes `Pages`, `Zoom` and `Settings` already; `AppModel` does not ask for
   them yet.
2. Verovio embeds a subset of the Leipzig font in each SVG (seen in `mac-shell`'s PDF, task
   115), so WebKit draws the tempo mark without the app's font; the app's `Leipzig.ttf` stays as
   the PDF's safeguard.
3. One `WKWebView` holds all pages, one under the other, and scrolls them itself: WebKit draws
   the SVG sharp at every scale, and long songs are one document instead of many views. It runs
   no script of the core's: the SVG is placed in a fixed local page, JavaScript stays off.
4. A width in the core is in CSS pixels, which are points on the Mac; the web view's width in
   points is the width to ask for (Retina is WebKit's business).

**Scope.**
1. **`SticklerCore`, the sheet's model** (tested on Linux and macOS, as `AppModel`):
   - the note size and its percent from `settings` at start, and from each zoom reply;
   - `pages` for the shown result at the sheet's width: asked again when a result arrives
     (a new song or a correction), when the width changes (once it has settled for 0.3 s, as
     the GTK app waits after resizing), and after every zoom change;
   - a reply that a newer request has overtaken is dropped (the newest width and size win);
   - while pages are on their way the old ones stay (no flash of an empty page); a failed
     `pages` reply leaves them and shows the core's message as a notice.
2. **The sheet in the window** (replaces `ResultPlaceholder`): the pages on the grey desk of
   M6, each page white with the canvas's soft shadow (`0 1px 3px`, as Preview and Pages show a
   page; owner, 2026-11-18), one under the other, scrolling vertically only; in
   dark mode the page is inverted (light notes on a dark page), as in the GTK app. The window's
   title and subtitle (artist · tempo · meter) stay as `mac-shell` made them.
3. **Note size:** View › Zoom In ⌘+, Zoom Out ⌘−, Actual Size ⌘0 (`mac-design` M8), enabled
   with a result; a trackpad pinch changes it too: while the fingers move, the shown pages
   grow and shrink with them as a picture, around the pointer; once the fingers lift, the core
   engraves at that size and the pages laid out anew take the picture's place (owner,
   2026-11-19, at the check of task 129: a pinch that shows nothing until the fingers lift does
   not read as a zoom on a Mac; the GTK app applies it once the fingers rest). New pages replace
   the old ones in the loaded page, which is not loaded again for them. The size is the core's
   setting, so it holds for every song and the GTK app's value is not mixed up with the Mac's
   (each app has its own settings folder).
4. **Accessibility:** the web view reads as one image to VoiceOver, labelled with the song's
   title and the page count ("Sheet music of Eye of the Tiger, 3 pages"); the menu items carry
   their shortcuts; nothing in the sheet takes the keyboard focus from the window's controls.
5. **Texts:** "Zoom In", "Zoom Out", "Actual Size" and the VoiceOver label through `po/` with
   German and Spanish (`scripts/xcstrings.py`); the view menu's other items are the system's.

**Not in this module:** the bar marker and a click on a bar (they belong to playback,
`mac-playback`, a later release), corrections (`mac-corrections`), printing (the PDF covers it),
a page view of A4 sheets in the window.

**Testing.**
- `SticklerCore` (Linux and macOS): the sheet model with a scripted core: the first pages at
  the width and stored size; a new result and a correction ask again; a quick series of widths
  makes one request after the pause; zoom in, out and actual size send their commands and ask
  for pages at the new size; a late reply is dropped; a refused `pages` keeps the old pages and
  tells the notice. Coverage ≥ 95 % as before.
- The app (macOS runner): the sheet's HTML for a page (no script, the inversion only in dark
  mode, the pages in order) as plain functions, gated by `scripts/xccov_gate.py` like `Exports`;
  the View menu's items follow the result; screenshots of M6 in light and dark from a fixed
  `pages` reply (the groove of `tests/app/fakes.py`), for the owner to compare with the canvas.
- By hand on the owner's Mac: Eye of the Tiger reads right at 800 and 1600 points, pinch and
  ⌘+/⌘−/⌘0, dark mode, VoiceOver's label.

**Success criteria.**
1. On the owner's Mac, an analysed song shows its sheet music in the window; it fills the
   window's width after a resize and scrolls vertically; the tempo mark is drawn, not a box.
2. ⌘+, ⌘−, ⌘0 and a pinch change the note size; it is kept for the next song and the next start.
3. In dark mode the page is inverted; screenshots of M6 in both appearances match the canvas.
4. `SticklerCore` and the app's logic stay at ≥ 95 % coverage; the `mac` workflow is green.

**Decided (owner, 2026-11-18):** the pinch comes in this module, as the GTK app has it from
`sheet-view`; the page has the canvas's soft shadow, as macOS shows document pages.

**Changed (owner, 2026-11-19, at the check on the Mac):** the pinch's picture follows the
fingers (scope 3); before, the note size changed once, when the fingers lifted.

### Module `mac-package`

> Status: **done** (Checkpoint Z, 2026-11-20). Approved by the owner on 2026-11-19 (the five questions decided, at the end;
> then the build started with `/build auto`, and the spike before `mac-sheet`'s checkpoint X:
> "Spike: your recommendation"). Plan: `tasks/plan.md`, tasks 131–137. The spike (scope 1)
> comes first, as "Release 8" asks; what follows it waits for checkpoint Y. The website's page `install-mac.html` (task 130) takes its pictures from
> this module.

**Objective.** A drummer downloads `Stickler-8.dmg` from the release, drags Stickler to
Applications, allows it once in System Settings, and gets sheet music for a song: no Terminal,
no Homebrew, no checkout. The app brings the core along; `mac-shell`'s folder question is gone.

**Assumptions** (from the code and the web on 2026-11-19; sources with the date read):
1. The core already knows the packaged Mac (`paths.packaged() == "macos"` through
   `STICKLER_PACKAGED=macos`): models, settings and recent songs in `~/Library/Application
   Support/Stickler`, scores in `~/Library/Caches/Stickler`; the shipped adapters are copied
   from `STICKLER_ADAPTER_SOURCES` and refreshed by a new version, as in the AppImage.
2. `uv` 0.13.9 (2026-11-17) is the newest release; its `uv-aarch64-apple-darwin.tar.gz` has a
   published SHA-256 (`5aeca67f…382ca`, fetched and compared 2026-11-19) and is signed by Astral
   since 0.12.12 (astral-sh/uv issue 14870). Signing the app again replaces that signature with
   the app's ad-hoc one. The AppImage pins 0.13.8; both packages move to one version together.
3. Files `uv` downloads later (Python, wheels) are not quarantined: only browsers and the like
   set `com.apple.quarantine` (Apple DTS, developer forums thread 706442; uv issue 16003).
   **Known risk:** on some Macs a Python installed by `uv` is killed at start (uv issue 16726,
   open; reported on macOS 15.6 and 26.6, the maintainers suspect company security software);
   `codesign --force -s -` on it helps. The spike shows whether the owner's Mac is affected
   (it is not: the Python `uv` fetched there ran, 2026-11-19).
4. A quarantined app started from Downloads or from the mounted image may run from a random
   read-only path (app translocation, forums thread 724969). So the app finds everything it
   ships through `Bundle.main` and writes nothing into itself.
5. ffmpeg and ffprobe: no maintained source ships a small static arm64 build under a licence
   that fits. Martin Riedl's builds (9.0.2, GPLv3, SHA-256 per file, versioned URLs; checked
   2026-11-19) are complete video builds, 28 MB zipped each. evermeet.cx has no arm64, BtbN no
   macOS, Homebrew's bottle is bound to `/opt/homebrew`. So they are built here (decision 2).
6. The image needs no Finder: `hdiutil create -srcfolder` on a folder with `Stickler.app` and a
   link to `/Applications` (the runner has no display session for Finder's layout scripts).
   Checked on the runner in the spike, including that helper programs keep their executable
   bit.
7. Opening an app that is not notarised, on macOS 15 and 26 (Apple, Mac User Guide "Open a Mac
   app from an unknown developer", read 2026-11-19): try to open it, then System Settings ›
   Privacy & Security › Security › **Open Anyway** (shown for about an hour), the login
   password, then **Open**. The guide and the website show exactly these steps.

**Scope.**
1. **The spike, before anything else** (a throwaway branch of the workflow, nothing merged
   from it but its findings): an ad-hoc signed `.app` from the runner that holds `uv`, the
   core and the adapters' sources as planned below, in a `.dmg`; on the owner's Mac after
   Open Anyway it sets up ADTOF and Beat This! and analyses a song. It answers: does the core
   start from inside the bundle (also translocated, straight from Downloads); do `uv`'s Python
   and the wheels' compiled parts run (assumption 3); does the executable bit survive the
   image. A failure changes this spec before any task is planned.
   **Answered on the owner's Mac (2026-11-19, macOS 27.0.1, the image of run 44507367954),
   yes to all three, so nothing here changes:** the app copied to Applications and the one
   started straight from the mounted image both start their core, without asking for a
   folder; the core runs with the bundle's Python and a `PATH` of the bundle's `bin` and the
   system's folders only, fetched a Python 3.14.10 through the bundled `uv`, made the
   environments of ADTOF and Beat This! and turned a song into its sheet music; `uv`, ffmpeg
   and ffprobe kept their executable bits and the copied app passes `codesign --verify
   --strict`. Not tried: macOS 26, the deployment target (the owner's Mac runs 27).
2. **What the app holds** (`Stickler.app/Contents/Resources/core/`):
   - `bin/uv`, `bin/ffmpeg`, `bin/ffprobe`, each pinned by version and SHA-256 at build time
     and signed ad-hoc one by one before the app is (Apple DTS: inside out, no `--deep`);
   - `python/`, a relocatable Python with the core's packages (decision 1), and the core's
     own sources (`stickler`, `stickler_app`);
   - `python/share/stickler/adapters` (sources only, never environments or weights), the `.mo` files
     built from `po/` at build time, the Leipzig font as today;
   - the licences of what is shipped (uv, ffmpeg, Python, the libraries linked into it, the
     wheels) in one folder, linked from Help (Help › "Licences" opens the folder; greyed out in
     a build without its core).
     **The linked libraries' texts were missing up to release 15** (found 2026-12-07 beside the
     review of `win-package`). python-build-standalone's `PYTHON.json` for this build and the
     program itself name nine linked in: bzip2, expat, libffi, liblzma, libuuid, mpdecimal,
     OpenSSL, SQLite and zstd; zlib, libedit and ncurses are macOS' own here, and Tcl/Tk is
     pruned. A new Python release means reading that file again. Without the folder
     `licenses/python-libraries` the build stops.
3. **Starting the core:** `CoreClient` starts the bundled core with `STICKLER_PACKAGED=macos`,
   `STICKLER_ADAPTER_SOURCES`, `uv`'s folders inside Stickler's own (`UV_CACHE_DIR`,
   `UV_PYTHON_INSTALL_DIR`, managed Pythons only, as `paths.py` does for the AppImage) and a
   `PATH` that starts with the bundle's `bin`. "Where Is Stickler?", "Choose Stickler
   Folder…" and the search for `uv` and Homebrew leave the app and its texts leave `po/`; a
   debug build keeps the folder through an environment variable for development
   (`docs/mac-development.md` is rewritten for it).
   **Built (task 134):** `CoreClient` itself sets `STICKLER_PACKAGED`, `LANGUAGE` and the
   `PATH`; the adapters' sources and `uv`'s folders the core works out from where it lies
   (`paths.packaged_env`, since the spike). The variable is `STICKLER_CHECKOUT`. Only a build for debugging
   reads it and then runs `uv run stickler-bridge` in that checkout, with the `PATH` it was
   started with (the app looks for no `uv`); a released build ignores it. Before each start
   the client looks for the bundle's Python, `uv`, ffmpeg, ffprobe and the adapters' folder:
   with one of them missing or not executable the core is not started, and "Stickler Stopped
   Unexpectedly" names it, the technical details unfolded. The folder an earlier build
   remembered is removed from the app's defaults at launch.
4. **The app icon** of `mac-design` goes into the app (the consent sheet shows it), with the
   version from `pyproject.toml` in About (a test keeps `project.yml` and `pyproject.toml`
   equal).
5. **Removing:** "Remove Downloaded Models…" with "everything" already empties Stickler's
   folders; the guide says that dragging the app to the Trash afterwards removes the rest.
6. **The release:** `release.yml` gets a `mac` job on `macos-26`: build, sign, image, a start
   test (the app's bundled core answers `hello` and engraves the test groove, without models),
   then `Stickler-<version>.dmg` attached to the release next to the Flatpak and the AppImage
   (`gh release upload`); a manual run gives the image as an artifact. `mac.yml` keeps testing
   every push and stops uploading the bare `.app`.
   **Built (task 136):** the job builds ffmpeg and ffprobe anew from the pinned source rather
   than taking `mac.yml`'s cached build, so nothing a release ships comes from a cache
   (zizmor's `cache-poisoning`; about three minutes more). It signs every Mach-O file of the
   core on its own (`uv`, ffmpeg, ffprobe, Python and the wheels' compiled parts; `uv`'s own
   signature by Astral is replaced), then the app. The start test runs the core twice: straight
   from the read-only mounted image, as a translocated app runs, and from the app copied out
   of it. The spike's workflow is gone; the image to check a build comes from a manual run of
   `release.yml` (its artifact `mac`).
7. **The guide** `docs/install-macos.md` and the README's install section: download, drag,
   Open Anyway step by step, the first start, removing. It has no pictures of its own: for
   the windows macOS shows it points to Apple's guide ("Open a Mac app from an unknown
   developer", Mac User Guide), as the website's page does (owner, 2026-11-19; before, four
   pictures taken on the owner's Mac in light and dark).

**Not in this module:** notarisation and a Developer ID (reconsidered if the Mac app finds
users), updates from inside the app (a new release is a new download), Intel Macs, Homebrew,
the Mac App Store, Quality, the GPU.

**Testing.**
- Python: where a packaged Mac keeps things and which environment `uv` gets (extends
  `tests/app/test_paths.py`); the version check.
- Swift: the bundled core's command line and environment from a bundle folder (on Linux, with
  a made-up bundle); the folder question's removal leaves no state behind for readers who
  used a development build.
- CI: the start test of the built image (mounted, the app copied out, the core asked for
  `hello` and one page); `codesign --verify --strict` on the app and each helper.
- By hand (owner): the success criteria on the owner's Mac, and once on a second Mac or a
  fresh user account if one is at hand (no Homebrew, no checkout).

**Success criteria.**
1. On the owner's Mac, `Stickler-8.dmg` from a draft release installs by dragging, opens
   after Open Anyway, sets up the models after the consent, and turns a song into sheet
   music; PDF, MusicXML and the drum track are saved. No Terminal, no Homebrew's ffmpeg or
   `uv` on the `PATH` (checked with both moved away or on a fresh account).
2. The app is in German and Spanish as the system is set, the core's texts too.
3. Removing everything and trashing the app leaves nothing of Stickler behind (checked with
   `find ~/Library -iname '*stickler*'`). That includes what macOS keeps for the app by its
   identifier (preferences, caches, saved windows): "Remove Downloaded Models…" with
   everything removes them, and once more when the app quits (owner, 2026-11-19).
4. The release workflow attaches the image; `mac.yml` and `check.yml` stay green; the Linux
   packages are unchanged but for `uv`'s version.
5. The website's Mac card has the image's size, and `install-mac.html` leads to Apple's guide
   for the windows macOS shows (owner, 2026-11-19: instead of pictures of our own).

**Decided (owner, 2026-11-19).**
1. **The core's Python is inside the app:** a relocatable Python (python-build-standalone, the
   one `uv` installs, pinned by version and SHA-256) and the core's wheels from `uv.lock` with
   their hashes. The app starts offline and the consent comes before any download. The
   image's size is measured in the spike (estimated 60–80 MB more).
2. **ffmpeg and ffprobe are built on the runner** from ffmpeg's own source (pinned tarball
   and checksum), audio only: the decoders and demuxers for what `paths.AUDIO_SUFFIXES`
   accepts, FLAC and WAV out. The build time and the two programs' size are measured in the
   spike; the licence follows the configuration and is shipped with the others.
3. **M4A/AAC work and are named** (owner, 2026-11-19, after the check below; before it:
   "not promised"): the empty window of both apps and the website's first step say "MP3, M4A,
   FLAC, WAV or OGG". Checked 2026-11-19: the question's premise was out of date. Since 2026-11-13 (331c9c4) every
   format the models cannot read is converted to FLAC by ffmpeg first, so an `.m4a` already
   works (`stickler notate` on an AAC clip of Eye of the Tiger: 59 hits, a MusicXML), as the
   README and `docs/cli.md` say; module `packaging`'s assumption 9 was written before that
   was noticed. The Mac's own ffmpeg has the AAC decoder and read the spike's `.m4a` clip.
   Not checked: playing an `.m4a` in the GTK app (GStreamer's decoder in each package).
4. **No second Mac and no spare account:** success criterion 1 is checked on the owner's Mac,
   with Homebrew's folders and `~/.local/bin` kept out of the app's reach (the app's own
   `PATH` for the core holds the bundle's `bin` and the system's folders only; a test fixes
   that, and the check looks at the core's `PATH` in the technical details). Claude's reading
   of the owner's "no"; to be corrected if a fresh account was meant.
5. **A plain image:** the app and the link to Applications, no background picture.

## Website

> Status: **done**, online with release 8 on 2026-11-20 (Checkpoint W). Approved by the owner on
> 2026-11-18, after the interview (`docs/intent/website.md`)
> and the mockup (private canvas "Stickler website"). Plan: `tasks/plan.md` ("Website"). Replaces
> the older "GitHub Pages site" idea (a generator-built site from `docs/`), which is dropped.

### Objective
- **User:** a musician who is not technical and has never seen GitHub (a drummer until the piano
  came, see "Change 2026-12-08" below).
- **What:** one static page that shows what Stickler does and gets it installed: English at
  `/`, German at `/de/`, plus an about page, a privacy page and a legal notice (imprint) in
  both languages. The order
  follows tuxtalk.app (read 2026-11-18): hero, how it works, the examples, the models and the
  computer it needs, a look around, privacy, the downloads, uninstalling, the footer.
- **Success:** someone who is not technical lands on the page and has Stickler installed and
  running without help: on Linux through the Flatpak or the AppImage, on a Mac through the
  `.dmg` including "Open Anyway", step by step, with a link to Apple's own guide.
- **When (owner, 2026-11-18):** built now; online with release 8, when the Mac `.dmg` exists.
  Until then it is built and checked in the repository but not deployed.

### Content (in this order)
1. **Navigation:** the app icon and name, anchors to the sections, "Deutsch"/"English", a
   Download button.
2. **Hero:** one line ("Drop a song, get the drum sheet music." — final wording with the owner),
   a subline, the animated overview (`docs/screenshots/overview.gif`, later a Mac recording
   next to it), Download and "See it work" buttons, four short facts (runs on your computer,
   free and open source, about 15 s per song on a laptop, English/German/Spanish app).
3. **How it works:** a story that follows the scroll (owner, 2026-11-22; before: four numbered
   cards): the four steps scroll by next to a picture that changes with the step in view; see
   "Change 2026-11-22: How it works as a story" below.
4. **An example:** a few seconds of a song (CC BY 4.0, "Eyesplit", as the screenshots)
   next to its sheet music; plain `<audio controls>` (no script), the song with a click on
   every detected hit as the app's "Both" plays it (owner, 2026-11-18), so a visitor hears what
   was written down (`scripts/site_clip.py`).
5. **How good it is:** the honest numbers in plain words, from the report (macro-F1 of Fast on
   the own songs), what it gets wrong (fills, ghost notes) and that corrections exist.
   It links to a page of its own, `accuracy.html` in both languages (owner, 2026-11-18): how
   Stickler works, drawn as an inline SVG that follows light and dark and is translated (the
   apps' path: song → ADTOF and Beat This! → notes → PDF and MusicXML, Demucs for the drum
   track), how it was measured (test sets, ±50 ms, macro-F1, reference errors judged by ear),
   all the numbers of the report's summary in plain words, and a link to the full report.
6. **The models and your computer:** each model with what it does, its download size and its
   licence (from the setup assistant's texts); the time per song on a laptop CPU (the apps run
   Fast on the CPU; no GPU figure, as the Mac app has none); disk space.
7. **A look around:** the screenshots (sheet, corrections, dark, the Mac app: a switch per
   system, see "Change 2026-11-25"), each enlarging
   on click with `<a href>` to the image or `<dialog>` without script.
8. **Privacy:** everything runs on the computer; the only network use is the model download.
9. **Download Stickler** ("Stickler herunterladen"; owner, 2026-11-22, with a joke under it): one list, one row per download (owner, 2026-11-22, after TuxTalk's page;
   before: one card per computer): the Mac's `.dmg`, Ubuntu's `.deb`, Fedora's `.rpm`, the
   Flatpak and the AppImage, each row with the system it is for, its terminal line to copy (the
   Mac's row: the link to `install-mac.html` instead) and its download with the size; below it
   what holds for all (open it with the Software app or run the line in the download folder,
   one way only, the first start's model download). Stacked on a phone. Before that (owner,
   2026-11-20, with release 9; before: one card per package): one card per computer: the Mac card with the `.dmg`, and one Linux card that leads by system (Ubuntu
   26.04+ the `.deb`, Fedora 44+ the `.rpm`, any other Linux the Flatpak or the AppImage), each
   download with its size, and the terminal lines folded away under "In a terminal"; the Mac card shows "Open Anyway" in three pictures
   (from `mac-package`'s install guide); the Flatpak card a copyable command.
   Changed (owner, 2026-11-19): the pictures get a page of their own, `install-mac.html` in
   both languages, linked from the Mac card: a short guide in steps, each with its picture
   (open the `.dmg` and drag the app, the first start's warning, System Settings › Privacy &
   Security › Open Anyway, confirm), and the Terminal line for a Mac without that button.
   The card itself keeps one sentence and the link. The pictures are taken on the owner's
   Mac with the `.dmg` of `mac-package`, in light and dark like every screenshot.
   Changed again (owner, 2026-11-19): the page keeps its steps in words and has no pictures;
   at "Open Anyway" it links Apple's own guide, the German page its German edition
   (`https://support.apple.com/guide/mac-help/mh40616/mac`, `…/de-de/guide/…`, both answered
   on 2026-11-19). Apple shows its own windows there and keeps them current; pictures of
   ours would show one macOS version in one language.
10. **Uninstalling:** per package, including "Remove Downloaded Models…".
11. **About the author** (owner, 2026-11-18, instead of "How it's made"): a photo, the
    owner's name and a few lines of their own on who they are and why Stickler exists; that it
    is built with Claude writing the code and the owner deciding; a link to the repository.
    The words and the photo come from the owner.
12. **Footer:** GitHub, the release notes, privacy, about the author, licence (GPL-3.0-or-later).


### Change 2026-11-22: How it works as a story

> Status: **approved** by the owner on 2026-11-22 (the plan in chat: replace the four cards, no
> hint at any operating system, CSS only). Plan: `tasks/plan.md` ("Website: How it works as a
> story"), tasks 145–149. Seen at tuxtalk.app, whose story switches its picture by script.

**Objective.** A visitor scrolls through four steps and sees each one happen: a song goes in,
Stickler hears the hits, the sheet music follows the song, the files come out. The pictures look
like Stickler's work, not like any desktop: no screenshots, so no title bar, window buttons or
widgets of GNOME or macOS.

**Scope.**
1. **The steps** (English; German alongside, same meaning):
   1. *Open a song*: "Drop an MP3, M4A, FLAC or WAV on Stickler, or choose one." Picture: a file
      card `eyesplit.mp3` over a dashed drop area; it slides in and settles.
   2. *Stickler listens*: "It finds every hit, then the beat and the bars. About 15 seconds."
      Picture: the song's first 20 seconds as a waveform with the detected hits as dots in the
      three groups the clicks have (kick, snare and toms, cymbals), the three stages (hits, beat
      and bars, notes) below; the dots appear from left to right, the stages tick off one after
      the other.
   3. *Read and play along*: "The sheet music follows the song, bar by bar." Picture: the first
      two systems of Stickler's sheet music of the clip and a plain bar with play and time; the
      current bar's mark moves from bar to bar.
   4. *Keep it*: "PDF to print, MusicXML for MuseScore, the drum track to practise with."
      Picture: three file cards, PDF, MusicXML and FLAC; they fan out.
2. **The pictures are made of HTML, CSS and inline SVG** in the site's own look (its colours,
   cards and type, light and dark), from real data: the waveform from the song's first 20
   seconds, the hits from Stickler's Fast analysis of the song (the ones `scripts/site_clip.py`
   clicks), the notes from Stickler's engraving of it (the first two systems, without the tempo
   mark and the music font Verovio embeds for its note, 58 kB that nothing else uses; an `<img>`
   of `site/story/notes.svg`, turned light in dark mode). The site's Content-Security-Policy
   allows no style attributes, so each hit's and bar's part of the scroll is a rule in
   `site/story/story.css`, written with the pictures.
   `scripts/site_story.py` analyses once and keeps the data it needs in the repository
   (`site/story/*.json`), then writes the SVGs from that data; a test fails when the stored SVGs
   differ from what the script makes of the stored data.
3. **Layout:** on a wide screen the text on one side and the picture on the other, the picture
   staying in view (`position: sticky`) while its step's text passes; on a phone the picture
   above its text. Each step carries its own picture, so no picture depends on another step's
   timeline.
4. **Motion in CSS only** (SPEC "Website": JavaScript only where HTML and CSS cannot):
   scroll-driven animations, each picture on its own step's `view()` timeline (Baseline since
   October 2026 per web.dev: Chrome and Edge 115, Safari 26, Firefox 159). No `timeline-scope`
   (its support was not confirmed on 2026-11-22).
5. **Without support or with `prefers-reduced-motion`:** no motion; every picture shows its end
   state (the file in place, all dots and ticks, bar 1 marked, the cards fanned) and the steps
   stand one under the other, complete.
6. **Accessibility:** the pictures are decoration (`aria-hidden="true"`), the text says
   everything; a numbered list (`<ol>`) of the four steps; contrast and focus as every page.
7. **The section's place, anchor and heading stay** (`#how`, "How it works", "So funktioniert’s"),
   so links and the navigation keep working; the four cards and their icons go.

**Boundaries.**
- Always: both languages with the same structure (`tests/test_site.py`), light and dark, no
  horizontal scroll from 320 px up.
- Ask first: sound on the stage, a second song, any JavaScript for it.
- Never: screenshots of an operating system's window in the story; a library for the motion.

**Success criteria.**
1. The four steps with their pictures in English and German, in the order above.
2. In a browser with scroll-driven animations each picture moves with its step's scroll; with
   reduced motion and in a browser without them every end state shows and nothing is cut off.
3. The SVGs come from the stored data by `scripts/site_story.py`, checked by a test.
4. axe 0 violations in light and dark; no overflow at 320, 390, 900 and 1280 px in both
   languages; the owner has seen a scroll recording and the live page.
5. `scripts/check.sh task` green; the site's workflow green.

**Open questions.** None (the owner, 2026-11-22: it replaces the cards; no sound on the stage, as "Hear it, read it" follows right after it, proposed and agreed).

### Change 2026-12-03: tshia.ng's look

> Status: **approved** by the owner on 2026-12-03 (in chat, on a before-and-after prototype of
> the start page and the text pages, light and dark). It replaces the decision "Look of its
> own, matching the app" of 2026-11-18 below.

**Objective.** Someone who comes from tshia.ng to `stickler.tshia.ng` sees that both are by the
same person, and Stickler's page keeps what is its own.

**Taken from tshia.ng** (its theme säksiboii 2.0.0, `assets/css/`, read 2026-12-03):
1. **Unbounded** (weights 500 and 800) for headings, the name in the header, the navigation,
   buttons, the step numbers and big numbers, and the system switch. Running text stays
   Figtree. Unbounded runs wide, so the heading sizes are smaller than before, and a long
   German word may break at a hyphen below 40rem only.
2. **The base tones:** light `#f6f1eb` page, `#ece4da` cards and tinted bands, `#e3d8cb`
   raised, `#d6cabc` lines, `#1c1613` text, `#5c5047` muted; dark `#141110`, `#211c19`,
   `#2a2420`, `#3a302a`, `#f3ede6`, `#bdb2a6`. In a tinted band the cards take the page's
   colour.
3. **Round, filled surfaces** instead of thin frames: cards 32 px, rows 24 px, pictures 26 px;
   the second button is an outline. The app's screenshots keep their line, they are white on
   a light page.
4. **Links** in the text's colour with a 2 px Apricot line under them.
5. **The first download row** is filled with Apricot and has a dark button, as tshia.ng's
   highlighted card.
6. **The footer** of every page links to `https://tshia.ng/`, and so does the last sentence
   of "About the author" on the start page ("More about me: tshia.ng"; owner, 2026-12-04).

**Kept:** Apricot as the accent (buttons `#f4a26b` with `#2b160a`; numbers and hovered links
`#9e4710` on light, tshia.ng's own tone for text on light, and `#f6b083` on dark), the order
of the page, the tinted bands, the story of "How it works", the sticky header, every text and
picture. No new script, no request to another server.

**Not taken (owner, 2026-12-03):** Space Mono for small things (the badge, the facts, hints):
tried in the prototype, "does not fit here"; they stay in Figtree, the terminal lines in the
system's monospace.

### Change 2026-12-05: night blue

> Status: **built**, released with release 15 (2026-12-05).

With the new icon W2b on a night blue macOS tile, the owner chose night blue as Stickler's
colour everywhere ("alles in nachtblau", 2026-12-05, from the drafts on the design canvas,
`docs/design/mockups/Brand-*.dc.html`; variant A). Only colour values change; tshia.ng's warm
base tones, the typefaces and the layout stay.

- **Website:** buttons, the first download row, the badge and the chosen system are night blue
  `#183a63` with white text (11.5:1), in light and dark; the first row's button is white with
  night blue text. Links and numbers (`--ink`) `#1a5fb4` on light (5.6:1), `#99c1f1` on dark
  (10.1:1); soft fills `#dce6f2` / `#1c2836`. Thin lines and dots that must stand out from
  the page (`--accent-line`: link underlines, the marked bar, the diagram's frame) are night
  blue on light and `#62a0ea` on dark, where night blue would vanish; the kick's dots in
  "How it works" are `#62a0ea` in both, so they differ from the cymbals' dark dots.
- **MetaInfo branding:** light `#183a63`, dark `#0f2744`. Flathub asks for two different
  colours, the dark one a darker, more muted take on the light one (docs.flathub.org, "Quality
  guidelines", read 2026-12-05).
- **macOS tile:** `#183a63` (`scripts/mac_icon.py`), already for today's icon; W2b follows
  with the icon's files.
- **Unchanged:** the apps' controls and the playback marker keep the system's accent colour.

**What the owner accepts:** the page is louder than the app. The apps look native on each
system (libadwaita, macOS, Windows) and have no look of their own beyond the icon, whose warm
tones the page still matches.

**Checks:** `tests/test_site.py` (the page weight counts all three font files), axe-core on
every page in light and dark, the computed contrasts in `site/style.css`, and a look in
Chromium and Firefox at phone and laptop width. Safari is the owner's to look at.

### Decisions (owner, 2026-11-18)
- **Plain HTML and CSS, no generator.** Two languages are two hand-kept files per page; a test
  keeps them in step (same sections and anchors, same images).
- **Host:** GitHub Pages from this repository through an Actions workflow, custom domain
  `stickler.tshia.ng`: a DNS CNAME record `stickler` → `niklastshiang.github.io`, the domain
  verified in the GitHub account first (TXT record, against takeover), "Enforce HTTPS" once the
  certificate is there. With a workflow, GitHub needs no `CNAME` file (GitHub Docs, "Managing a
  custom domain", read 2026-11-18).
- **Look of its own, matching the app** (replaced on 2026-12-03 by "Change 2026-12-03:
  tshia.ng's look" above; Apricot stays, and Figtree for running text): calm like libadwaita,
  on a warm light grey; not
  TuxTalk's look, not GymMane's. Chosen on the mockup (owner, 2026-11-18): **Figtree** as the
  typeface and **Apricot** as the accent (buttons `#f4a26b` with dark text `#2b160a`; links
  and numbers `#a14a16` on light, `#f6b083` on dark; soft fills `#fde4d2` / `#3d2a1f`).
- **Light and dark follow the browser** (owner, 2026-11-18), with no switch and no script:
  the colours through `prefers-color-scheme`, every screenshot through `<picture>` with a
  dark `<source media="(prefers-color-scheme: dark)">`, the overview video through `<video>`
  with a `<source media>` per scheme. So each screenshot and the overview exist twice, light
  and dark, made from the app in its light and dark style.
- **No tracking, no cookies, no third-party requests:** fonts, images and videos served from
  the site. JavaScript only where HTML and CSS cannot do it: `site.js` copies the Flatpak
  command and holds the overview video still under `prefers-reduced-motion` (task 120);
  without it the command is still selectable and the video keeps its pause button.
- **No Spanish, no documentation pages** (the report and the CLI guide stay on GitHub, linked;
  the accuracy page carries only the report's summary).

### Accessibility and good practice (owner, 2026-11-18: as accessible as the layout allows, and the usual best practices)
Target: **WCAG 2.2, level AA**, for both languages and both colour schemes.
- **Structure:** landmarks (`header`, `nav`, `main`, `footer`), one `h1` per page, headings
  without skipped levels, lists as lists, a "Skip to content" link first; `lang` on every page
  and on words in the other language ("Deutsch").
- **Keyboard:** everything reachable and usable with the keyboard in reading order; a visible
  focus ring (`:focus-visible`, 3:1 against its background); no keyboard traps; anchors move
  the focus to their section.
- **Contrast** (measured 2026-11-18): body text ≥ 6.2:1, links and numbers ≥ 4.9:1 (`#a14a16`
  on the light fills), ≥ 7.3:1 on dark; button text 8.4:1. Colour never carries meaning alone.
- **Text and reflow:** sizes in `rem`, readable at 200 % zoom and at 320 px width without
  sideways scrolling; line length ≤ about 75 characters; no text in images.
- **Targets:** buttons and links in menus at least 44 × 44 px.
- **Motion:** the overview video has visible pause/play controls; with
  `prefers-reduced-motion: reduce` it does not play by itself (a still frame shows); no other
  animation.
- **A look around** is a carousel without script (owner, 2026-11-18): CSS scroll snapping, the region focusable for the arrow keys, the next picture peeking in, dots through `::scroll-marker` where the browser has it.
- **Media:** every image has `alt` text in the page's language (empty for decoration); the
  audio clip has a visible caption with title, artist and licence; the video has no sound, so
  it needs no captions, and a sentence beside it says what it shows.
- **Speed:** HTML+CSS+fonts < 300 KB; images with `width`/`height` (no layout shift),
  `loading="lazy"` below the first view, WebP; the typeface preloaded, `font-display: swap`;
  the first view under 2 MB.
- **Findable and shareable:** `<title>` and `<meta name="description">` per page, `canonical`,
  `hreflang` between the languages, Open Graph title, description and image, favicon and
  `apple-touch-icon` from the app icon, `robots.txt`, `sitemap.xml`, a 404 page in both
  languages.
- **Safe:** HTTPS enforced; a Content Security Policy as `<meta http-equiv>` (GitHub Pages sets
  no headers) allowing only the site itself; `referrer` policy `strict-origin-when-cross-origin`;
  outside links to GitHub only.
- **Privacy page:** what the app does (nothing leaves the computer) and what the site does: no
  cookies, no tracking, but GitHub Pages, the host, keeps visitors' IP addresses in its logs
  (GitHub's privacy statement, linked).

### Tech stack
- HTML5, CSS (custom properties, `prefers-color-scheme`, `clamp()` for type), the typeface as
  WOFF2 subsets (Latin incl. German), served from the site with its licence.
- Images: the screenshots in light and dark as WebP with a PNG fallback through `<picture>`;
  the overview as a muted looping `<video>` in light and dark, each as AV1 WebM (open-source
  Chromium and some Linux Firefox builds have no H.264) and H.264 MP4 (Safari), with a link
  as fallback; about 80–100 KB each.
  `scripts/demo.py` learns to record in the dark style and to write the screenshots, so both
  sets come from the same run of the app ("Eyesplit", Fast).
- Typeface: Figtree (SIL Open Font License 1.1), weights 400, 500 and 700 as WOFF2 subsets
  (Latin with German), served from `site/fonts/` with its licence; source and version checked
  on the web when it is added.
- From 2026-12-03 also Unbounded v12 (SIL Open Font License 1.1, github.com/googlefonts/unbounded),
  weights 500 and 800: the Latin subsets of `@fontsource/unbounded` 5.3.0 (npm, read
  2026-12-03), about 21 KB each, with the licence as `site/fonts/OFL-Unbounded.txt`.

### Commands (planned)
```
python3 -m http.server -d site 8000        # look at it locally
uv run pytest -q tests/test_site.py        # the site's checks (part of scripts/check.sh task)
```
Deploy: `.github/workflows/site.yml` on a published release (and by hand): copies `site/`,
fills in the release's file names (`Stickler-<n>.flatpak`, …) and sizes from the release,
uploads with `actions/upload-pages-artifact`, deploys with `actions/deploy-pages`.

### Project structure (additions)
```
site/index.html, site/about.html, site/privacy.html     # English
site/de/index.html, site/de/about.html, site/de/privacy.html
site/style.css
site/fonts/                 # the typeface (WOFF2) and its licence
site/images/                # screenshots, the overview video, Open Anyway pictures, the icon
tests/test_site.py
.github/workflows/site.yml
```

### Testing strategy
`tests/test_site.py` (pytest, standard library `html.parser`, runs in `scripts/check.sh task`):
- every local link and image exists; every anchor points to an `id`;
- English and German pages have the same anchors, the same images and the same downloads, and
  link to each other (`hreflang`, `lang` set);
- no request leaves the site (no `http(s)://` in `src`, `@import` or `url()`), no cookies, no
  `<script>` except the allowed one;
- every image has `alt` text (German on the German pages), `width` and `height`; headings do
  not skip levels; one `h1`; the skip link comes first; each page has title, description,
  canonical, `hreflang` and Open Graph tags; the CSP meta is there;
- the page weight stays under a budget (HTML+CSS+fonts < 300 KB; all of the first view < 2 MB).
- **axe-core** (pinned, through Playwright in a CI job of `site.yml`) finds no WCAG 2.2 A/AA
  violation on every page, light and dark (a new CI dependency: asked with this spec).
The owner checks both languages on a phone and a laptop, light and dark, with the keyboard
only and with the screen reader (Orca or VoiceOver) once, before release 8.

### Boundaries
- **Always:** both languages changed together; texts plain and short, for someone who is not
  technical; facts on the page (sizes, times, numbers) from the repository, not from memory.
- **Ask first:** any script beyond the copy button; any third-party service (analytics, fonts,
  comments, a CDN); deploying before release 8; changing the DNS (the owner does it).
- **Never:** tracking or cookies; a claim the report does not back; model weights on the site.

### Success criteria
1. `stickler.tshia.ng` serves the English page over HTTPS, `/de/` the German one; both pass
   `tests/test_site.py`.
2. On a phone and a laptop, light and dark, every section reads well (owner).
3. Someone who is not technical installs Stickler from the page alone on a Mac and on Linux
   (owner, with one person who has not used it).
4. The page makes no request to another server (checked in the browser's network panel).
5. A release updates the download cards without editing the HTML.
6. axe-core reports no WCAG 2.2 A/AA violation; the owner's keyboard and screen-reader pass
   finds nothing that blocks reading or downloading.

### Out of scope (deferred)
- Spanish (the app has it; the site may follow if people ask).
- A documentation site; the report as a web page.
- A language switch by the browser's language (needs script or a server).
- Windows (no Windows version yet; the Windows app is planned in "Release 11 (proposed): Windows
  app", and its card comes with `win-package`).

### Open questions
1. **The typeface** (decided, owner 2026-11-18): Figtree, chosen on the mockup from twelve
   open-licence sans faces (Zed Sans, IBM Plex Sans, Inter, Geist, Manrope, Figtree, Plus
   Jakarta Sans, DM Sans, Instrument Sans, Outfit, Bricolage Grotesque, Atkinson Hyperlegible
   Next); the accent Apricot instead of the icon's brown.
2. **The hero's line** and the four facts, in English and German: shown in the mockup (owner).
3. **The example song** (decided, owner 2026-11-24; before: "Fluffing a Duck" by Kevin MacLeod,
   2026-11-18): "Eyesplit" by Shane Ivers (silvermansound.com), CC BY 4.0, a metal song in the
   owner's genres, as the screenshots. Credit as the site asks: "Music: Eyesplit by Shane Ivers -
   https://www.silvermansound.com"; licence checked on the track's page 2026-11-24.
4. **An imprint (Impressum)** (decided, owner 2026-11-18): yes, `imprint.html` in both
   languages ("Legal notice" / "Impressum", under § 18 Abs. 1 MStV: the site is free and has no
   ads, so § 5 DDG likely does not apply, but it is not purely personal; checked on the web
   2026-11-18, no legal advice), linked from every page's footer. For now with name and email
   only, no postal address (owner, 2026-11-18), although § 18 Abs. 1 MStV asks for one; it and the privacy page follow the owner's own texts for tshia.ng, adapted
   to GitHub Pages as the host (no own server logs) and mailbox.org for mail.

### Change 2026-11-25: the Mac app in "A look around"

> Status: **approved** by the owner on 2026-11-25 (the Mac app's pictures belong in the
> carousel, the Windows app's later; a switch per system; the pictures from the `mac` workflow
> with real sheet music, not taken by hand). Plan: `tasks/plan.md` ("Website: the Mac app in A
> look around"), tasks 195–199. Replaces the todo "Mac screenshots in the website's 'A look around'".

**Objective.** A visitor on a Mac sees the app they would install, not only the GTK one, and the
Windows app joins the same way with release 11.

**Scope.**
1. **A switch above the carousel:** "Linux | Mac" ("Linux | Mac" in German too), Linux chosen
   first; release 11 adds "Windows". CSS only, as the carousel: a radio group (`<fieldset>` with
   a hidden-to-the-eye `<legend>` "System", native radios styled as a segmented control, so the
   arrow keys and screen readers work without script), and `:has(:checked)` shows the chosen
   system's slides. A browser without `:has()` shows both rows one after the other. The choice is
   not remembered (no script, no storage).
2. **The Mac row**, in the order of the Linux one and with the same captions where the screen is
   the same: the empty window with recent songs, the analysis steps, the sheet with the playing
   bar marked and the playback bar, and the corrections once `mac-corrections` is in `main`
   (release 11). No narrow window (a Mac window is not phone-sized). Light and dark, PNG and
   WebP, 1000 × 700 like the GTK stills, the same `alt` texts adapted.
3. **The pictures** come from a new test in the `mac` workflow (`WebsiteScreenshotTests`, kept in
   the workflow's `screenshots` artifact as `site-*-light.png`/`-dark.png`): the real window
   drawn from scripted core lines, with "Eyesplit" by Shane Ivers and Stickler's real
   transcription of it. The sheet comes from a fixture `mac/SticklerTests/Fixtures/eyesplit_pages.json`,
   the core's `pages` reply for the window's width, recorded on Linux from the Fast analysis by a
   script (`scripts/site_mac.py fixture`). The recent songs name only openly licensed songs
   (Eyesplit and the two other candidates of 2026-11-24). The toolbar must come out as on screen
   (today its buttons are blank shapes off screen in dark): the test captures the window as the
   window server draws it; if the runner cannot, the test fails rather than ship a wrong picture.
4. **Into the site:** `scripts/site_mac.py fetch <run>` downloads the artifact with `gh`, crops
   and converts the `site-*` pictures to `site/images/mac-*.png` and `.webp`; the commit names the
   run. `docs/website.md` gets the steps.
5. **Tests:** `tests/test_site.py` checks that both languages have the same systems and slides,
   that every picture has its dark pair, its size in `width`/`height` and an `alt` text, and that
   the page stays within the speed budget (the Mac row is `loading="lazy"`).

**Success criteria.**
1. On the English and the German page, "Mac" shows the Mac row and "Linux" the GTK row, by
   mouse, keyboard and screen reader, without script; light and dark follow the browser.
2. The Mac pictures show Eyesplit with its real sheet music and a toolbar as on a Mac.
3. `scripts/check.sh task` passes; axe-core finds no new violation.
4. The owner compares the pictures with the app on their Mac and approves them.

**Out of scope.** Windows (added with `win-package`, release 11); pictures taken by hand;
remembering the chosen system; choosing it by the visitor's system (needs script).

### Change 2026-11-27: the Windows app in A look around; two sections at the end

> Status: **asked for** by the owner on 2026-11-27, after release 11 ("einen Reiter machen für
> die Screenshots von Windows. Und in der Reihenfolge: Mac/Linux/Windows bei den Buttons";
> "mach aus dem Uninstalling und about the Author bitte jeweils eigene Abschnitte").

1. **The switch** reads "Mac | Linux | Windows", and the rows follow in that order. Linux stays
   chosen first (Claude's reading: the owner named the order only). The CSS hides every row but
   the chosen one; a browser without `:has()` shows the three rows one after the other.
2. **The Windows row:** the empty window with recent songs, the analysis steps, the sheet with
   the playing bar marked and the playback bar, the corrections pane; the captions of the
   Linux row, light and dark, PNG and WebP, 1000 × 700, `loading="lazy"`.
3. **The pictures** are taken in the Windows 11 test VM (`docs/win-development.md`, "Testing in
   a Windows VM") from the installed release, in English, with "Eyesplit" by Shane Ivers and
   its real analysis: the visible window at 1000 × 700, by a script, not by hand. The `win`
   workflow's own pictures do not serve: its runner has stand-in models (one bar of sheet
   music) and no sound device (a notice in the picture). `docs/website.md` has the steps.
4. **"Uninstalling" and "About the author"** are a section each (they were two columns of
   one), each with its own band and its text at a readable width.
5. **Tests:** `tests/test_site.py` checks the three systems and their order in both languages,
   every picture's files and size, the CSS for each system, and the two sections.

Not in this change: the corrections in the Mac row (scope 2 of the change of 2026-11-25 names
them; the `mac` workflow has no such picture yet).

### Change 2026-12-08: every instrument alike

> Released with release 16 (2026-12-09).
>
> Status: **built**, online with release 16. Asked for by the owner
> on 2026-12-08: the drums should no longer stand in front; the site is for both instruments,
> "oder zukünftig für mehrere". The owner approved the texts and the pictures of Linux and the Mac (2026-12-08).

**Objective.** A pianist feels as much at home on the page as a drummer, and a third instrument
later needs no new layout.

1. **The first view** names no instrument before the others: title, badge, lead, facts and the video's
   caption speak of sheet music and "your instrument", or name all of them.
2. **"Your instrument"** (`#instruments`), new, right below the first view: one card per instrument, all
   alike (icon, name, what is written, the time, what there is to practise with).
3. **How it works** speaks of "your instrument". Its pictures show one song per instrument: what was
   heard (the drums' hits, the piano's notes) and the first systems of each sheet.
4. **How accurate is it?** has one card per instrument with its own number, what it is good at and
   what it misses, and says that the numbers cannot be compared. Each links to its part of
   `accuracy.html`, which explains the common way first and then each instrument alike.
5. **The models** are grouped: for every instrument, then per instrument.
6. **Another instrument** is one more element with `data-instrument` in `#instruments`, `#good` and
   `#needs` and one more section on `accuracy.html`; `tests/test_site_instruments.py` names the
   instruments and fails when one of them is missing somewhere or built differently.
7. **One song per instrument** (owner, 2026-12-08), both by Shane Ivers, CC BY 4.0: "Saline" from its
   beginning for the drums, "Reach The Top" from 0:35, where the whole band plays, for the piano.
   `#example` has one part per instrument: 20 seconds to hear, with a click on every hit or a tone on
   every note, beside the engraved sheet music of those seconds (an SVG, not a screenshot).
   `scripts/site_clip.py` and `scripts/site_story.py` take the instrument, the song and the start; a song
   with a start is cut there and the cut analysed, so sound and sheet music begin together. This
   replaces "Eyesplit" in content 4 and in the story of 2026-11-22. `tests/test_site_examples.py`.
8. **Plain words** (owner, 2026-12-08): the texts must not sound like an AI's. No slogans, no lists of three
   for their sound, no "X, not Y"; the owner's own texts stay as they are.

9. **The video and the Linux app's pictures** show "Reach The Top", first its drums, then its piano
   (owner, 2026-12-08: "passt"), with a picture of the piano's sheet. `scripts/demo.py` takes the piano's
   results from the cache, so its 10 minutes are not seen; the caption says that the waits are shortened.

10. **The Mac app's pictures** show the same song and the same moment (0:43) as the Linux app's, the drums'
    sheet and, as a fourth picture, the piano's (owner, 2026-12-08: "Bilder passen"). The `mac` workflow draws them as before ("Change
    2026-11-25", point 3) from one pair of fixtures per side, `site_<side>_pages.json` and
    `site_<side>_result.json`; the recent songs are the website's.

11. **The Windows app's pictures** show the same song and moment, with a picture of the piano's sheet:
    ten instead of eight, taken in the Windows test VM on 2026-12-08 (`docs/website.md`). The owner has
    not seen them yet.

## Release 9: `.deb` and `.rpm`

> Status: **done** (Checkpoint AA, release 9, 2026-11-22). Approved by the owner on 2026-11-20. Plan: `tasks/plan.md` ("Release 9"), tasks 138–144. Decided by the owner on
> 2026-11-20: Ubuntu 26.04 LTS and newer, Fedora 44 and newer; the files on the release page,
> no own repositories (those are a todo for later). Facts checked on the web 2026-11-20.

### Module `linux-packages`

#### Objective

A drummer on Ubuntu or Fedora downloads one file from a release, opens it with the system's
software centre (or `sudo apt install ./…` / `sudo dnf install ./…`), and Stickler is in the
app menu, using the system's GTK, libadwaita and GStreamer like any other GNOME app. Flatpak and
AppImage stay for every other distribution.

#### Assumptions

1. **Systems** (owner, 2026-11-20): Ubuntu 26.04 LTS and newer (`.deb`), Fedora 44 and newer
   (`.rpm`), x86_64. The app needs libadwaita ≥ 1.8 (`Adw.ShortcutsDialog`; `WrapBox` and
   `ToggleGroup` are 1.7): Ubuntu 26.04 has 1.8/1.9, Fedora 44 has 1.9 and Fedora 45 GNOME 51.
   Not supported: Debian 13 (libadwaita 1.7.6) and Ubuntu 24.04 (1.5); the package's dependency
   `libadwaita ≥ 1.8` stops the install there with the package manager's message.
2. **One `.deb` and one `.rpm`**, not one per distribution version, built with nFPM (goreleaser,
   MIT, v2.49.0 of 2026-11-12, active) from one file `packaging/nfpm.yaml`; the nFPM binary is
   pinned by version and SHA-256, as `uv` is.
3. **From the system** (package dependencies): Python 3, PyGObject, GTK 4, libadwaita ≥ 1.8,
   librsvg, GStreamer with the good plugins and libav, ffmpeg, PyYAML. The exact package names
   per family are written in the task and checked by installing into clean containers.
4. **Python 3.14 and 3.15:** Ubuntu 26.04 and Fedora 44 have 3.14, Fedora 45 has 3.15 (its
   default since 2026-11-03). The app's own packages that the systems do not have (numpy,
   mido, packaging, verovio) ship in `/usr/lib/stickler/` as wheels: numpy unpacked per Python minor
   version (numpy 2.5.4 has cp315 wheels), without its tests, stubs and f2py; verovio (abi3),
   mido and packaging (pure Python) once in `shared/`, decided by the wheel's tags. The
   launcher puts `shared/` and the folder of the running Python on the path. PyYAML has no cp315 wheel yet
   (6.0.3), so it comes from the system (`python3-yaml` / `python3-pyyaml`). The app's
   `requires-python` becomes `>=3.12,<3.16` and CI tests 3.15 too.
5. **The models** stay on Python 3.14 as in the AppImage: the bundled `uv` downloads its own
   3.14 into Stickler's folders (`~/.local/share/stickler/python`), so the system's Python
   version never touches the models.
6. **Where things go:** the code under Python's site path is avoided (no clash with the system's
   packages): `/usr/lib/stickler/` holds the three packages, the wheels' folders and `uv`
   (pinned, not on `PATH`, so a system `uv` is untouched); `/usr/share/stickler/adapters` the
   adapters' sources (as in the AppImage); `/usr/bin/stickler-gtk` the launcher; icons, desktop
   file, MetaInfo, `.mo` files and the Leipzig font in the usual `/usr/share` folders.
   `paths.packaged()` learns `"system"` (set by the launcher), with the AppImage's folders.
7. **Names:** the package is `stickler`, version `9`; the release files are
   `Stickler-9_amd64.deb` and `Stickler-9.x86_64.rpm`. Unsigned (GPG signing comes with own
   repositories); a local file installs without a key on both systems (to be checked).
8. **Built and tested in CI** with every release tag, like the other packages: install into
   clean `ubuntu:26.04`, `fedora:44` and `fedora:45` containers, start the app on an invisible
   screen (the window opens, no exception), remove it again (no files left under `/usr`).
9. **Uninstall:** `apt remove` / `dnf remove` removes the program; models and settings stay in
   the home folder until "Remove Downloaded Models…" or by hand, as with the AppImage (README).
10. **Flatpak next to it:** both use the app ID `ng.tshia.Stickler`, so with both installed the
   menu shows two "Stickler" entries; the install texts say to use one.

#### Commands

```bash
uv run python scripts/linux_packages.py build  # builds dist/Stickler-<v>_amd64.deb and .x86_64.rpm
uv run python scripts/linux_packages.py test   # installs, starts and removes them in the three containers
scripts/check.sh task
```

#### Project structure (additions)

```
packaging/nfpm.yaml                  # both packages
packaging/linux/stickler-gtk         # the launcher (Python path per minor version)
scripts/linux_packages.py            # wheels, staging, nFPM, container tests (Python: tested)
.github/workflows/release.yml        # + the .deb and .rpm
src/stickler_app/paths.py            # + packaged() == "system"
```

#### Testing strategy

- Unit: `packaged()` and the folders for `"system"`; the launcher picks the right wheel folder.
- Package contents: every file in place, no adapter environment or weight, no `__pycache__`.
- CI: install, start and remove in the three containers.
- By hand (owner): install the `.deb` on Ubuntu 26.04 and the `.rpm` on Fedora (the owner's
  computer), through the software centre; set up the models, analyse, play and export a song.

#### Boundaries

- **Always:** pinned versions and checksums; the packages built in CI; dependencies from the
  distributions, not copies of system libraries.
- **Ask first:** another distribution or version; own repositories or signing; arm64.
- **Never:** ship model weights; touch files outside the package's own paths; run scripts
  that change the system beyond what the package manager does.

#### Success criteria

1. A release tag attaches `Stickler-<v>_amd64.deb` and `Stickler-<v>.x86_64.rpm`; a manual run
   builds them without a release.
2. Both install, start and uninstall cleanly in clean Ubuntu 26.04, Fedora 44 and Fedora 45
   containers (CI).
3. On Ubuntu 26.04 and on the owner's Fedora, a song can be set up, analysed, played and
   exported (owner).
4. README, website and release notes name both files with their systems.
5. `scripts/check.sh task` is green; the app's tests also pass on Python 3.15.

#### Open questions

- Answered 2026-11-20 (task 141): Fedora's `ffmpeg-free` (8.1 on 44, 9.0 on 45) and its
  GStreamer libav plugin decode MP3 and AAC; the dependencies stay as they are.
- Answered 2026-11-22 (task 144): both Software apps open the files and install them through
  the backend the container test now uses for every release. Ubuntu 26.04's App Center (stable
  channel) claims `.deb` files and installs them through PackageKit: an unsigned file is refused
  while only trusted packages are allowed (`need-untrusted`), then installed. GNOME Software 51
  on Fedora 44 and 45 claims `.rpm` files and installs through dnf5daemon, which takes the
  unsigned file. Not checked: the clicks in either window and how the warning about an unsigned
  package looks (that would need a desktop VM; the owner, 2026-11-22: fine without).

## Release 10 (proposed): keep and remove

> Status: **done** (release 10, 2026-11-24; Checkpoint AB with the owner). Approved by the owner on 2026-11-22 (open questions 1–3 answered; on the owner's
> Bluefin, `appstream:ng.tshia.Stickler` opens Bazaar on Stickler's page with its uninstall
> button). Written at the owner's request from two ideas, "Back up settings and analysed
> songs" and "Uninstall Stickler…", both seen at TuxTalk. Facts on uninstalling checked on the
> web on 2026-11-22. Plan: `tasks/plan.md` ("Release 10: keep and remove"), tasks 150–160.

### Objective
- **User:** a drummer who changes computers, reinstalls the system, or wants Stickler gone,
  and does not know where an app keeps its files.
- **What:** two entries in the apps' menus. **Back Up… / Restore Backup…** keeps what a user
  would miss in one file and brings it back on another computer. **Uninstall Stickler…**
  removes the app and everything it downloaded, the same question on every system, with the
  user's settings kept unless they say otherwise.
- **Success:** after a restore on a new computer, a song analysed before opens with its sheet
  music and its corrections without a new analysis; after an uninstall nothing of Stickler is
  left except what the user chose to keep, without a terminal (one exception, the Flatpak, see
  scope B3).

### Scope A: backup
1. **The menu:** "Back Up…" and "Restore Backup…" in the GTK app's main menu and in the Mac
   app's Stickler menu, next to "Remove Downloaded Models…"; only in an installed app (from the
   checkout the files are the benchmark's, as for the removal).
2. **One file:** `Stickler Backup 2026-11-22.zip`, saved where the user chooses (the file
   chooser; in the Flatpak through its portal, as the exports). A zip, so a user can look
   inside. It holds:
   - `backup.json`: the format's version, the app's version, the date, the system;
   - the settings, the recent songs and the corrections (`settings.json`, `recent.json`,
     `corrections.json`);
   - the models' results for the analysed songs (`results/`, keyed by the song's content and
     the model's code, so they are found again wherever the song now lies), without Demucs's
     separated drum tracks (tens of MB per song; the next drum-track export makes them again)
     and the analysis's own copies of mp3 and m4a songs (`_decoded`, the songs themselves).
     The apps analyse in Fast; a song analysed in Quality (the command line's mode, on
     Demucs's track) needs its analysis again after a restore.
   - Not in it: the models, uv and its Python (downloaded again by the setup assistant), the
     engraved scores and clicks (made again from the results in seconds), the songs themselves
     and the user's exports (they are the user's own files).
3. **Songs found again by content:** today recent songs and corrections are remembered by the
   song's path, which differs on a new computer. Each entry also gets the song's SHA-1 (the
   digest the results cache already uses); when a song is opened whose path is unknown but
   whose content is known, its corrections apply and its recent entry moves to the new path.
   Older entries without a digest get one the next time their song is opened.
4. **Restore:** the app shows what the file holds (date, songs, size) and asks; it then adds
   the results, adds the recent songs and corrections the computer does not have yet (an
   entry already here stays), and takes the backup's settings, except the consent to download
   the models, which stays this computer's (a new computer asks again). A file of a newer format
   version, or not a Stickler backup, is refused with a reason; nothing is changed then.
5. **Across systems:** a backup made by any of the packages or the Mac app restores in any of
   them (only relative paths inside the file; each app puts the parts into its own folders).
6. **Not included:** an automatic history of earlier settings (TuxTalk keeps its last ten):
   Stickler's settings are a few volumes and sizes, nothing an update could break (open
   question 2).

### Scope B: uninstall
1. **The menu:** "Uninstall Stickler…" below "Remove Downloaded Models…", in both apps, only
   in an installed app. The dialog says what goes and how much space that frees: the program,
   the models with their programs and downloads, the saved analyses; one box, off by default,
   "Also remove my settings, recent songs and corrections" (as TuxTalk: a reinstall then picks
   up where the user left off). The user's songs and exports are never touched.
2. **Behind the same dialog, per package** (facts of 2026-11-22):

   | Package | What the app does |
   |---|---|
   | AppImage | Removes its data, the menu entries and icons that an integration tool made for this file (Gear Lever, AppImageLauncher, appimaged: found by `Exec`/`TryExec` pointing at `$APPIMAGE` or by `X-AppImage-Identifier`), moves the AppImage file to the Bin, quits. The running file stays mounted until the app exits (follows from unlink(2); to be checked by a test). |
   | `.deb` / `.rpm` | Asks PackageKit over D-Bus to remove the package (`RemovePackages`; the system asks for the password, polkit `package-remove` is `auth_admin_keep`). The same call on Ubuntu 26.04 and Fedora 44/45, where PackageKit is installed by default; not dnf5daemon, which removes without a password for an administrator. Only after the removal succeeded the app deletes its data, with code it loaded before (the package's files are gone by then), and quits. A cancelled password prompt changes nothing. |
   | Mac | Deletes its folders under `~/Library` (Application Support, Caches, its preferences through `UserDefaults`, saved state, WebKit data), moves its own `.app` to the Bin with `FileManager.trashItem` (a running app may: task 150; no helper needed) and quits. An app running from a translocated path (started from the download without moving it) cannot move itself: it says so and shows the steps. |
   | Flatpak | Removes nothing itself and asks without the box (owner, 2026-11-22: the Software app asks whether the data goes when it uninstalls): it opens the Software app on Stickler's page (`appstream:ng.tshia.Stickler` through the open-URI portal; GNOME Software, KDE Discover and Bazaar claim it) and quits; the user presses Uninstall there and chooses whether the data goes. Where no app claims the link (Ubuntu's App Center does not), the dialog shows `flatpak uninstall --user --delete-data ng.tshia.Stickler` to copy, and that without `--delete-data` the models, settings and recent songs stay. A Flatpak cannot remove itself without the permission to run commands outside its sandbox (`org.freedesktop.Flatpak`), which turns the sandbox off: Stickler does not ask for it. |
3. **The owner's condition** (2026-11-20: "only if it makes sense on every system, otherwise not
   at all"): on three packages the app removes itself; on the Flatpak it removes everything it
   can and hands the last step to the Software app; the owner finds that enough (2026-11-22).
4. **Texts** in English, German and Spanish, in both apps; the website's and the README's
   uninstall texts name the menu entry first and keep the terminal lines.

### Boundaries
- **Always:** ask before anything is deleted; delete nothing when a step before failed or was
  cancelled; only Stickler's own folders and files.
- **Ask first:** a new permission for any package; a backup format others could edit.
- **Never:** the Flatpak's permission to run commands on the host; dnf5daemon for the removal;
  touching the user's songs or exports; deleting anything from the checkout.

### Success criteria
1. A backup made in one package restores in another and on the Mac: the songs open with their
   corrections and need no new analysis (tested with a song moved to another folder).
2. A broken, foreign or newer backup file is refused and changes nothing.
3. In clean containers, the `.deb` and the `.rpm` remove themselves through PackageKit and
   leave nothing in the user's folders (ticked) or only the settings (not ticked); the
   AppImage removes its data, its integration's entries and itself.
4. On the owner's computers: the Mac app goes to the Bin and its folders are gone; the Flatpak
   removes its data and opens the Software app on its page (or shows the command).
5. `scripts/check.sh task` and the `mac` workflow green; coverage as CONSTRAINTS.md.

### Open questions
1. Answered (owner, 2026-11-22): the Flatpak's hand-off to the Software app is enough for the
   condition; the uninstall comes on every package.
2. Answered (owner, 2026-11-22): no automatic history of earlier settings, not now.
3. Answered (owner, 2026-11-22): the box "Also remove my settings…" is off by default.
4. **Checked 2026-11-22:** the owner's Bluefin opens `appstream:` with Bazaar, which shows
   Stickler's page with an uninstall button for the Flatpak installed from a file. Task 150
   (2026-11-22): a running AppImage moved to the Bin keeps running (its file stays open in the
   Bin until it exits; tried with `Stickler-9-x86_64.AppImage` in a folder of the home; in
   `/tmp`, another file system, the Bin refuses, so the app deletes the file there after the
   user agreed); a running Mac app moves its own bundle to the Bin (`FileManager.trashItem`,
   a probe in the `mac` workflow on macOS 26, run 45035344176; no helper needed). **Left for
   the owner's check (task 160):** whether GNOME Software on Fedora Workstation shows an
   Uninstall button for a Flatpak installed from a file (`appstream:<id>`).

## Mac playback (module `mac-playback`)

> Status: **done** (Checkpoint AC, 2026-11-25: the owner's check on the Mac); released with the
> Windows app as release 11 (owner, 2026-11-25; "Release 11 (proposed): Windows app"). Approved by the
> owner on 2026-11-25 (the plan in chat; both open questions answered, below). The screens
> (M10) were approved on 2026-11-24 (SPEC "Module `mac-design`", "Playback screens M10"); this
> section adds what the
> screens leave open: where each decision lives, how the Mac plays two sources in time, what
> the bridge gains. Facts checked on 2026-11-25 on the owner's Mac (macOS 27.2, Command Line
> Tools SDK 26.5) unless named otherwise. Plan: `tasks/plan.md` ("Mac playback"), tasks 161–167.

**Objective.** The Mac app plays what the GTK app plays (module `playback`): the song, the
detected hits as clicks, or both, while the bar marker follows; drawn as M10 draws it. A
drummer hears on their Mac whether the notes are right, as on Linux.

**Assumptions.**
1. The core makes the clicks already: the controller writes `paths.hits_path(song)` after
   every analysis, for both apps (`controller._start`). The bridge's `result` state does not
   name it yet, nor the song's bars in played order (`notation.bars`: start, end, written bar).
2. The GTK app's rules are in `stickler_app.playback` (volumes per Song/Hits/Both, a bar
   click's target, the arrow keys' step, the "Bar 2 of 110" text) and `stickler_app.marker`
   (the bar sounding at a time, its rectangle, the bar under a click), tested there.
3. **AVAudioEngine** plays both sources: two `AVAudioPlayerNode`s into the engine's mixer,
   started together at one host time, so they share one clock as GStreamer's one pipeline
   does; each node's `volume` changes what is heard at once; a seek schedules both from the
   same frame. Its offline manual rendering mode runs it without a sound device, so the CI
   tests the real engine. GStreamer's counterpart is `ui/player.py`.
4. Core Audio (`AVAudioFile`) reads MP3, M4A, FLAC, WAV, AIFF, Opus and Ogg Vorbis on macOS
   27 (tried on the owner's Mac). Not checked on macOS 26, the app's oldest: a song it cannot
   read is played from a FLAC copy the core decodes with its ffmpeg (as
   `stickler.audio.readable` does for the models), once, into the cache.
5. Content JavaScript stays off in the sheet's web view (`mac-sheet`); the app's own scripts
   (`callAsyncJavaScript`) run, as the pinch's picture does. The marker and a click's page
   point are such scripts.
6. The bridge handles one command at a time; `pages` takes a moment while it engraves. A
   command sent then waits for it (`docs/bridge.md`).

**Where each decision lives** (SPEC "Release 8": one shared core; moving work into Swift is
asked first, so it is listed here for the owner):
- **Python (the core, tested once):** the bars in played order with their "Bar n of N" text,
  sent in the `result` state; the clicks file; a bar click's target (`jump`) and the arrow
  keys' step (`step`); the gains for Song/Hits/Both and the remembered volumes (`volumes`); the
  playable copy of a song (`playable`).
- **Swift, lookups at 20 frames a second** (a round trip per frame would wait behind `pages`):
  which of the core's bars sounds at the player's position, the rectangle that marks it (the
  core's page rectangles; a bar inside a multi-measure rest is shown by the engraved bar
  before it, as `marker.locate`), the bar under a click (`marker.bar_at_point`) and the time
  as "0:06" (`playback.clock`, no translation). Each mirrors its Python function and is tested
  with the same cases as the Python tests.
- **Swift, the player:** the engine itself, as `ui/player.py` is GTK's.

**Scope.**
1. **The bridge** (`stickler_app.bridge`, `docs/bridge.md`, protocol stays 1: fields and
   commands are only added):
   - `result` gains `clicks` (the clicks file, `null` when it is not there) and `bars`: in
     played order, each `{"start", "end", "bar", "label"}` (seconds, the written bar,
     "Bar 3 of 110"). A correction sends new bars with its new state.
   - `jump {bar, at}`: the time a click on written bar `bar` goes to from position `at`
     (`playback.jump_target`; `null` when the song never plays it). `step {at, by}`: the
     start of the bar `by` bars away (`playback.step`). Only on a result; `not_now` otherwise.
   - `volumes {hear, song?, hits?}`: remembers the given volumes (0 to 1) in the settings and
     replies with the gains to play, `{"song", "hits"}` (`playback.volumes`, with the stored
     volumes for the ones left out). `settings` already sends `song_volume` and `hits_volume`.
   - `playable`: the result's song as a file the Mac plays, a FLAC copy decoded once into
     the app's cache (`playable/`, beside the clicks in `hits/`; caches are never part of a
     backup). Asked with `as_is` for every song as soon as it is shown (module `same-audio`,
     decision 5: the core answers an MP3's copy, any other format's own file), and without
     `as_is` when Core Audio cannot read the file it got.
2. **`SticklerCore`** (Linux and macOS): the new fields and commands; `PlaybackModel`
   (`@Observable`, owned by `AppModel` as `playback`): the player behind a protocol
   (`Playing`: load, play, pause, seek, position, gains, stop; a fake in the tests), playing
   or paused, the position and length, the sounding bar's index and label, the marked bar,
   Song/Hits/Both, the two volumes from `settings`; a tick every 50 ms only while playing;
   play, pause, seek, previous and next bar (`step`), go to the start, a bar click (`jump`;
   when stopped it moves the position without playing); at the song's end it stops, and play
   starts from the beginning; a new song, Close Song, a new core or the stopped core stop the
   player at once. A player that fails shows its error as the window's notice.
3. **The player** (app target, `Player.swift`): AVAudioEngine as in assumption 3; the song
   from the file `playable` with `as_is` named (an MP3's decoded copy, never the MP3; any other
   format's own file) or, when `AVAudioFile` refuses that, from the plain `playable`; the clicks only when the
   file is there; the engine's configuration change (headphones unplugged, another output)
   pauses playback instead of losing it; nothing holds the sound device once stopped.
4. **The controls** (M10): the glass capsule floating over the desk at the window's bottom
   (`glassEffect`), the sheet scrolling under it: Previous Bar, Play/Pause, Next Bar, the
   time, the position slider, the length, "Bar 2 of 110", Volume (a popover with the Song and
   Detected hits sliders) and Song · Hits · Both as the segmented picker. VoiceOver names
   every control ("Position" with the time and bar as its value). The "saved" note sits above
   the capsule while a song is open. Shown with a result only (not during an export's steps).
   Each part is as wide as its words in the reader's language (a fixed width let the German
   Song · Schläge · Beides spill over the Volume button, owner, 2026-11-25). In a narrower
   page (an inspector beside the sheet) the capsule keeps one row and gives way as macOS's
   own controls do, not in two rows as the GTK app (owner, 2026-11-25: "what Apple does"):
   it leaves out, in turn, "Bar n of N" (the marker shows the bar; VoiceOver hears it with
   the position), then the time and the length, and then draws Song · Hits · Both as a
   pop-up menu. The page beside an inspector is at least as wide as that last capsule with
   its margins.
5. **The marker and bar clicks:** the sounding bar's rectangle drawn over the page in the
   system's accent colour, also on the inverted dark page (drawn outside the inverted
   paper), and scrolled into view when it leaves it; a click on a bar jumps there. Both by the
   app's own scripts in the loaded page (assumption 5); the page's own scripts stay off.
6. **The Controls menu** between View and Window: Play or Pause (Space; the item reads "Play"
   or "Pause", what Space does now), Previous Bar (←), Next Bar (→), Go to the Start (⌥←;
   Home does the same), then Song, Hits and Both with a checkmark. Enabled with a shown result.
7. **Texts:** "Controls" new in `po/` with German ("Steuerung", as in Apple's Music) and
   Spanish ("Controles"); the others exist.

**Not in this module:** loops, slower playback, muting single drums (GTK's "Not Doing" too),
drum samples, the Now Playing widget and media keys, remembering the position per song.

**Testing.**
- Python: the new state fields (bars and labels, clicks or `null`, a correction's new bars),
  `jump`, `step`, `volumes` (gains per mode, remembered, bad values `bad_argument`), `playable`
  (a copy once, `not_now` without a result), the doc test for the new lines; 95 %.
- `SticklerCore` with a scripted core and a fake player: every control, the tick only while
  playing, the end, stopping on a new song, close, a new core and a stopped core, a refused
  command as a notice; the lookups with the Python tests' cases; 95 %.
- The player on the macOS runner in offline rendering: both sources start together, a seek
  lands on its frame, the gains mute one source (measured in the rendered samples), the end is
  reported once, stop leaves the engine stopped; the fallback to `playable` when a file cannot
  be read. Counted by `scripts/xccov_gate.py` (`Player`, and the marker's and click's script
  builders), 95 %.
- Screenshots of M10 in light and dark, with the volume popover, from fixed states.
- By hand on the owner's Mac: Eye of the Tiger with clicks by ear, Song/Hits/Both and the
  volumes without a gap, the marker in dark mode, a click inside repeats, Space, ←, →, ⌥←,
  Home, the menu's checkmarks, headphones unplugged, quitting while playing.

**Success criteria.**
1. On the owner's Mac a song plays with its clicks in time with the drums (by ear); pause,
   resume, the slider, Previous and Next Bar work.
2. Song/Hits/Both and both volume sliders change what is heard without a gap; the volumes are
   the same after a restart.
3. The marker follows the sounding bar within 0.1 s in the accent colour, light and dark, and
   keeps it in view; a click on a bar inside repeat signs jumps to its next pass.
4. The Controls menu and its keys work as in scope 6; the item says what Space does.
5. Opening another song, Close Song and quitting stop the sound at once.
6. The screens match M10 in light and dark (screenshots, the owner's check).
7. `scripts/check.sh task` green; `SticklerCore` and the app's logic ≥ 95 %; the `mac` workflow
   green; the GTK app and the benchmark unchanged.

**Decided (owner, 2026-11-25):**
1. "Remembered per song" (M10) means what the GTK app does: one pair of volumes kept for
   every song, like the note size.
2. Playback comes in a release together with other work, not in a release of its own.

## Mac corrections (module `mac-corrections`)

> Status: **done** (Checkpoint AG, 2026-11-25: the owner's check on the Mac); released with
> release 11. Approved by the owner on 2026-11-25 (the plan in chat; open question 1 decided:
> release 11). The screens (M11) were approved on
> 2026-11-25 (SPEC "Module `mac-design`", "Corrections screens M11"); this section adds what
> the screens leave open: where each decision lives, what the bridge gains, what Swift draws.
> Plan: `tasks/plan.md` ("Mac corrections"), tasks 190–194 (168–189 went to the Windows
> modules meanwhile).

**Objective.** The Mac app corrects what the GTK app corrects (module `corrections`): tempo
half or double, beats per bar, the first "one", Simplify and Repeat signs, each applied at once
without running a model again, remembered per song, with "Back to Detected"; drawn as M11 draws
it. A drummer on a Mac fixes a wrong beat in a second, as on Linux.

**Assumptions.**
1. The core does it already for both apps: `Controller.correct(fix)` shows the new values at
   once (`Result.wanted`), notates 250 ms after the changes pause, lets the newest win, stores
   the corrections per song (`corrections.json`, found again by the song's digest) and sends
   "The correction did not work: …" as a notice when a run fails, keeping the last sheet.
   Opening a song uses its stored corrections. No model runs: 0.17–0.2 s per `notate`
   (measured 2026-11-15), then the engraving.
2. The bridge's `result` sends `corrections` (the wanted values, `null` where detected) and
   `correcting` (a run is pending), and playback's `bars` follow a correction already
   (`mac-playback`, scope 1; the player keeps playing through it).
3. The rules of the controls are in `stickler_app.corrections` (`with_tempo`, `with_beats`,
   `with_first_one`, …: ranges, the first "one" kept within a shorter bar, a new tempo resets
   the first "one"; `corrected`; `beat_label`). One rule is still in the GTK view: the values
   shown for what is not corrected (the engraved beats per bar and first "one",
   `CorrectionsPanel.show_values`).
4. **Found while reading:** `SheetModel` asks for new pages when the result's `corrections`
   change. Those are the *wanted* values, which change the moment a correction starts, while
   the notation is still the old one; when the new notation arrives they stay the same, and
   the song's `musicxml` path stays the same too (it is per song). So today a correction would
   engrave the old notes and never fetch the new ones. The sheet needs a sign that the
   notation changed.

**Where each decision lives** (SPEC "Release 8": one shared core; nothing moves into Swift):
- **Python:** the values the inspector shows (`corrections.controls`, moved out of the GTK
  view and used by the GTK panel too), each change and its range (`correct`, wrapping the
  `with_*` functions and `Controller.correct`), "Beat 2" as text, what is stored.
- **Swift:** draws the inspector from the state's `controls`, sends one change per control
  action, opens and closes the inspector and remembers that, shows the spinner while
  `correcting`.

**Scope.**
1. **The core** (`stickler_app`; protocol stays 1: fields and commands are only added):
   - `corrections.controls(fix, beats_per_bar, first_one) -> Controls`: what the controls
     show, as `show_values` decides it today (the corrected value, else the engraved one; the
     first "one" never beyond the bar), with the first "one"'s label, whether it can move
     earlier or later, and `corrected` ("Back to Detected" enabled). The GTK panel calls it;
     its behaviour is unchanged.
   - `result` gains `controls`: `{"tempo", "beats_per_bar", "fewer", "more", "first_one",
     "first_one_label", "earlier", "later", "simplify", "repeats", "corrected"}` for the
     wanted values (`fewer`/`more` added with the review of task 194: a stepper at 1 or 12
     is off, and a step past an end makes no correction), and
     `sheet`: a number that changes with every new notation shown (the job that wrote it), so
     the app knows when to fetch pages again.
   - `correct` with exactly one change: `tempo` ("half", "normal", "double"),
     `beats_per_bar` (an integer, kept within 1–12), `first_one` (an integer, kept within the
     shown bar), `beats_per_bar_by` or `first_one_by` (a stepper's click, counted by the core
     from its newest values, added in task 190 so quick clicks are never lost), `simplify` or
     `repeats` (booleans), or `detected: true` ("Back to Detected").
     The new values come as a `state` event before the reply; a change that changes nothing is
     answered `ok` with no event. While a correction is being written the exports
     (`export_musicxml`, `export_drum_track`, `a4_pages`) answer `not_now` (review of task
     194: a drum track export cancelled the correction's run and left it pending for ever,
     and the PDF and MusicXML had the notes from before it); the Mac app's Export is off
     meanwhile. `not_now` without a result (also while the drum track is
     exported); `bad_argument` for no change, two changes, an unknown tempo or a wrong type.
   - `docs/bridge.md` documents `correct`, `controls` and `sheet`; the doc test checks them.
2. **`SticklerCore`** (Linux and macOS):
   - `SongResult` decodes `controls` (null for a sheet without notes: no inspector content) and
     `sheet`; `Command.correct(Correction)` with `Correction` one of `.tempo`, `.beatsPerBar`,
     `.firstOne`, `.simplify`, `.repeats`, `.detected`.
   - `AppModel.correct(_:)` sends it, in the reader's order; the steppers send `_by` steps
     (`.beatsPerBarBy(1)`), which the core counts from its newest values, so two quick clicks
     make two steps. A refusal becomes the window's notice.
   - `SheetModel` asks for pages when `song` or `sheet` changes, no longer on `corrections`;
     a correction keeps the old pages until the new ones come, as a resize does.
3. **The inspector** (app target, `CorrectionsInspector.swift`): SwiftUI's `inspector` at the
   trailing edge, 300 points, a grouped `Form` with the sections Beat and Easier to Read and
   "Back to Detected" under them, as M11: Tempo as a segmented `Picker`; Beats per bar and
   First “one” as `Stepper`s with the value beside them (VoiceOver: the label and "4" or
   "Beat 2"); Simplify and Repeat signs as switches with their second line. Only with a
   result (not during an export's steps: the controls would be refused). Open or closed is
   kept in `@AppStorage` across launches.
4. **Opening it:** a toolbar button at the far right (`sidebar.trailing`, help "Corrections",
   shown as pressed while open) and View › Show Corrections / Hide Corrections (⌃⌘I) between
   the zoom items and Enter Full Screen, enabled with a result. The item's title and state
   are a logic type (`CorrectionsMenu`), tested and gated like `ControlsMenu`. The button
   stands alone after a fixed space; Open and Export before it become one capsule, as M4
   draws them (owner, 2026-11-25; "Decisions from the mockups").
5. **While a correction is written:** a small spinner left of Open and Export while
   `correcting` (owner, 2026-11-25; M11 draws it after the subtitle, see "Corrections screens
   M11"); the old sheet, title and marker stay until the new state comes; playback goes
   on (`mac-playback`).
6. **Texts:** "Show Corrections" and "Hide Corrections" new in `po/` through `mac_texts.py`,
   German "Korrekturen einblenden" / "Korrekturen ausblenden" (as macOS words "Seitenleiste
   einblenden"), Spanish "Mostrar correcciones" / "Ocultar correcciones". The others exist
   from the GTK app (Corrections, Beat, Tempo, Half, As Detected, Double, Beats per bar,
   First “one”, Beats before it are a pickup, Beat {number}, Easier to Read, Simplify, Nearly
   equal bars get one pattern, Repeat signs, Equal bars are written once, Back to Detected).

**Not in this module:** a tempo other than half or double, undo beyond "Back to Detected",
correcting single notes or hits (not part of the app at all, owner 2026-11-15), a narrow window's
bottom sheet (macOS windows keep a minimum size).

**Testing.**
- Python: `corrections.controls` (the engraved values for what is not corrected, the first
  "one" within a shorter bar, earlier and later at the ends, corrected or not); the GTK panel
  shows the same values as before (its widget test); `correct` for every kind of change, its
  ranges, `detected`, a change that changes nothing, `not_now`, each `bad_argument`; `sheet`
  changes with a correction's new notation and not with its start; the doc test; 95 %.
- `SticklerCore` with a scripted core: each control's command, two quick stepper clicks make
  two steps, a refusal as the notice, pages fetched once per new `sheet` and not at a
  correction's start, a result whose `controls` is null; 95 %.
- App target: `CorrectionsMenu` (title, enabled, the key) under `scripts/xccov_gate.py`;
  screenshots of M11 from fixed states: light with Simplify off, dark while playing and
  correcting.
- By hand on the owner's Mac: Eye of the Tiger at half tempo and with the first "one" moved,
  by eye and by ear while playing; Simplify off and on; Back to Detected; the corrections back
  after reopening the song; ⌃⌘I and the button; the inspector still open after a restart.

**Success criteria.**
1. Each control changes the sheet within about a second on Eye of the Tiger (owner, on the
   Mac); title, subtitle, marker, bar clicks and the exports follow the corrected bars.
2. Half and Double change tempo and bars; beats per bar and the first "one" give the expected
   meter and pickup; Simplify and Repeat signs switch as on the CLI and in the GTK app.
3. A song opened again shows its corrections (also those made in the GTK app, from a backup);
   "Back to Detected" clears them and is disabled while nothing is corrected.
4. The button and View › Show Corrections (⌃⌘I) open and close the inspector; it is open
   again after a restart when it was left open.
5. The screens match M11 in light and dark (screenshots, the owner's check).
6. `scripts/check.sh task` green; `SticklerCore` and the app's logic ≥ 95 %; the `mac` workflow
   green; the GTK app's corrections and the benchmark unchanged.

**Decided (owner, 2026-11-25):**
1. Corrections come in release 11, with the Windows app and the Mac playback. As every
   feature ships in all three apps from release 11 on, the Windows app gets them too
   (`win-corrections` in "Release 11", on the same `correct`); release 12 had been proposed.

## Release 11 (proposed): Windows app

> Status: **capability map approved** by the owner on 2026-11-24 (open questions 2–4 decided as
> proposed; Windows 11 only, the owner's PC runs it). **Changed by the owner on 2026-11-25**
> (open questions 5–7): the first version has what the Mac app has, playback, backup and
> uninstall included; release 11 is the Windows app and the Mac playback together; Claude may
> build and test on the owner's PC itself. A second draft written that day on a stale checkout
> was replaced by this section when the branches were merged. Module specs follow in build order. Written from the owner's interview of 2026-11-24
> ([docs/intent/windows-app.md](docs/intent/windows-app.md)) and the Windows research in
> `tasks/todo.md` (2026-11-16); facts checked on the web on 2026-11-24 (sources below). Module
> specs are written and approved one at a time, in build order, as for the Mac app.

A native Windows app (WinUI 3, C#) for the same drummers as the other two apps, built the way
the Mac app is: a thin interface over the shared Python core, reached through
`stickler-bridge`. Windows is the gap the website still shows next to Linux and the Mac.

### Objective
- **User:** a drummer with a Windows PC (x64, Windows 11) who finds Stickler through the
  website and is not technical.
- **First version (owner, 2026-11-25: the same state as the Mac app; replaces "so wie
  Release 8 beim Mac" of 2026-11-24):** what the Mac app has when release 11 is cut. On
  2026-11-25 that is: the setup assistant (consent, model download with progress, resumable,
  "Remove Downloaded Models…"), open or drop a song, the Fast analysis on the CPU with progress
  and cancel, the sheet music with zoom, export of MusicXML, PDF and the drum track, recent
  songs, every language in `po/LINGUAS`; release 10's "Back Up… / Restore Backup…" and
  "Uninstall Stickler…"; and playback as `mac-playback` built it (song, clicks or both, the
  bar marker; screens W10). Corrections joined it on 2026-11-25 (owner: `mac-corrections` and
  `win-corrections` in release 11; before, "the Mac app has none yet"). Whatever else reaches
  the Mac app before release 11 joins this list.
- **The same everywhere, from release 11 on (owner, 2026-11-24 and 2026-11-25):** release 11
  is the Windows app and the Mac playback together, released when both apps are at the same
  state; the Mac playback, done on `main`, waits for it. From then on every new feature ships
  in all three apps in the same release.
- **Success:** a drummer downloads `Stickler-11-setup.exe` from a GitHub release, installs it
  without administrator rights, gets past SmartScreen with the website's guide, and gets sheet
  music for a song without a terminal.

### Decisions for all modules (owner, 2026-11-24)
- **Native interface, the Mac pattern:** WinUI 3 (Windows App SDK) and C#. Not Qt, GTK or
  Electron. The Python core, the bridge's contract and `po/` are shared; C# only draws and
  forwards, as Swift does. Anything the core could do is not built in C#.
- **A C# `SticklerCore`:** the bridge client and the view models, as a plain `net10.0` class
  library without Windows APIs, so it builds and is tested on Linux too (as `mac/SticklerCore`
  is with `swift test`). The WinUI app references it.
- **Distribution without paying:** a per-user installer made with Inno Setup (no administrator
  rights, `PrivilegesRequired=lowest`), x64, built on GitHub's free Windows runners and attached
  to every release next to the `.dmg`, the Flatpak, the AppImage, the `.deb` and the `.rpm`.
  Unsigned at first; the install guide shows SmartScreen's "More info → Run anyway" with
  pictures. In parallel, an application to the SignPath Foundation (free for OSI-licensed open
  source; needs a code signing policy page on the website and builds on GitHub-hosted runners);
  once approved, every release is signed. No paid certificate.
- **CPU only**, as the Mac app at release 8. CUDA on Windows is a later module.
- **Testing on Windows (changed by the owner on 2026-11-25):** Claude's sessions also run
  natively on the owner's PC, the company laptop (Windows 11 23H2; .NET SDK, `uv` and the
  WebView2 runtime present, checked 2026-11-25), and Claude may build, test and start the app
  there and run the models on its CPU. Its network inspects TLS: `uv` downloads only with
  `UV_SYSTEM_CERTS=1`. GitHub's Windows runners stay the check every C# change goes through;
  `SticklerCore` is tested on Linux too. The owner checks the app on the same PC at every
  checkpoint. Modules are cut small for that.
- **Quality bar:** CONSTRAINTS.md is extended to C# with the same rules as for Swift: no
  suppressions (`#pragma warning disable`, `[SuppressMessage]`, `.editorconfig` severities
  lowered to `none`; a grep in the check, since no analyzer forbids them), no placeholder
  `throw new NotImplementedException()`, no `[Ignore]` without a reason in the commit, the
  build with `TreatWarningsAsErrors`, `AnalysisLevel=latest-recommended` and
  `EnforceCodeStyleInBuild`, `dotnet format --verify-no-changes` clean, coverage ≥ 95 % in
  `SticklerCore` and the app's logic types (pure XAML views excluded, as SwiftUI views are).
  The extension is written when `win-shell` fixes the paths.
- **Out of this release:** CUDA (later, owner
  2026-11-25), ARM64, `.msi`/WiX, winget, Scoop, the Microsoft Store, a paid certificate,
  features only Windows has.

### Capability map

| Module id | Responsibility | Depends on |
|---|---|---|
| `win-design` | Mockups of every screen of the minimum following Microsoft's Windows 11 design guidance (Fluent, Mica, the title bar, light and dark), made with the owner on the design canvas; no code | – |
| `win-core` | The Python core and the Fast models plus Demucs on Windows x64: the POSIX spots made portable (cancel without `os.killpg`, peak RAM without `resource`; `digests.yaml` pairs, Linux unchanged), Demucs' and MuScriptor medium/large's `environments` widened to `win32` (Linux resolution identical), `paths` knows `STICKLER_PACKAGED=windows` (`%LOCALAPPDATA%\Stickler`), the test suite and the smoke tests on a Windows runner | – |
| `win-spike` | Before any interface: a throwaway Inno Setup installer from the runner holding `uv`, the core and the adapters' sources; on the owner's PC it installs per user past SmartScreen, sets up ADTOF and Beat This! and analyses a song (answers open questions 3 and 4) | `win-core` |
| `win-shell` | WinUI 3 app and the C# `SticklerCore`: window, menus, open or drop a song, analysis steps with cancel, errors, recent songs, export, the setup assistant, "Back Up… / Restore Backup…" (release 10, through the bridge), the core started and stopped; the app's own texts from `po/` (`scripts/winstrings.py`); CONSTRAINTS.md for C#; `.github/workflows/win.yml` | `core-bridge` (done), `win-design`, `win-spike` |
| `win-sheet` | Sheet music in WebView2 from the core's SVG pages (a virtual host mapped to the score folder), zoom, title, artist and tempo; the PDF from the A4 pages through WebView2's print to PDF | `win-shell` |
| `win-playback` | Added 2026-11-25: what `mac-playback` does, drawn as W10: the song, the clicks or both in time, volumes, the bar marker, a click on a bar, the keys; the rules stay in `stickler_app.playback` and `marker`, the bridge's playback commands are reused; the Windows audio library (two sources from one clock, as `AVAudioEngine` on the Mac) chosen in its spec, maintenance and licence checked on the web | `win-sheet` |
| `win-corrections` | Added 2026-11-25 (owner): what `mac-corrections` does, drawn on the Windows canvas first (W11, with the owner): tempo half or double, beats per bar, the first "one", Simplify, Repeat signs, Back to Detected, applied at once; the bridge's `correct`, `controls` and `sheet` (`mac-corrections` task 190) reused, nothing new in Python | `win-sheet`, `mac-corrections` (190) |
| `win-package` | The installer (Inno Setup, per user, Start menu entry, an uninstall entry in Settings › Apps), "Uninstall Stickler…" as release 10 asks of every system; the uninstall from Settings › Apps asks the same (owner, 2026-11-26: the spike's uninstaller left 2.35 GB under `%LOCALAPPDATA%\Stickler` without asking): the program, the models with their programs and downloads and the saved analyses go, one box "Also remove my settings, recent songs and corrections", off by default, in the user's language; a silent uninstall (`/SILENT`, `/VERYSILENT`, as the app's own "Uninstall Stickler…" starts it after removing the data itself) asks nothing and removes only the program, `uv`, ffmpeg and ffprobe pinned by SHA-256, refusing Windows 10 with a clear message, the release job, `docs/install-windows.md` and the website's download card and guide in English and German; the SignPath application | all |

Build order: `win-design`, `win-core` (in parallel) → `win-spike` → `win-shell` → `win-sheet` →
`win-playback` → `win-corrections` → `win-package`. The spike comes earlier than the Mac's did, because the risks are in the
packaging (long paths, SmartScreen, `uv` under `%LOCALAPPDATA%`) and a failure there changes
`win-shell`'s setup and the core's folders.

### Tech stack (checked 2026-11-24)
- C# on **.NET 10** (LTS until 2028-11), **Windows App SDK 2.7** (2026-11-17; the 2.0 line is
  serviced until 2027-04-29), **unpackaged and self-contained** (`WindowsAppSDKSelfContained`,
  .NET self-contained): the runtime lies next to the `.exe` in the install folder, no MSIX, no
  bootstrapper. No Native AOT and no trimming (reflection-based bindings warn there).
- **WebView2** through the Windows App SDK's control. Windows 11 includes its runtime, so the
  installer brings no bootstrapper.
- **Inno Setup** (7.1.1, 2026-10-28; the runners have 6.7.1, the version is pinned when
  `win-package` starts).
- **ffmpeg and ffprobe:** the Mac app's audio-only build, cross-compiled for x86_64 Windows
  from ffmpeg's own pinned source (`scripts/win_ffmpeg.sh`, mingw-w64 on an Ubuntu runner,
  linked statically so no MinGW DLL ships; the pin is `scripts/pins.env`'s, the configure flags
  `scripts/ffmpeg_flags.sh`'s, both shared with the Mac build). No `--enable-gpl`: LGPL 2.1 or
  later, so no GPLv3 build of someone else's is bundled any more (Task 333, owner 2026-12-11:
  gyan.dev's essentials build was 110 MB each for ffmpeg.exe and ffprobe.exe, about 58 MB of the
  installer; dropping ffprobe alone would have saved only half and needed core changes). The
  build is tried on a Windows runner with a clip of every format the app names
  (`scripts/mac_ffmpeg_test.sh`). The prerelease `deps-ffmpeg-9.1` holding gyan.dev's archive
  was deleted with its tag on 2026-12-15 (owner), so the tag `v18` can no longer be rebuilt
  where gyan.dev refuses the runner.
- Tests: MSTest with Microsoft.Testing.Platform and its code coverage (Cobertura).
- The runners: `windows-2025` (Visual Studio 2022 17.14 with the Windows App SDK C# workload,
  Windows SDK 26100), free for a public repository.
- The Python core unchanged otherwise: `uv`, Python 3.12–3.14, the adapters' own environments.

### Commands (planned)
```
uv run stickler-bridge                         # the core for the app (unchanged)
uv run python scripts/winstrings.py            # po/*.po → win/Stickler/Strings/*.json
dotnet test win/SticklerCore.Tests             # also on Linux
dotnet build win/Stickler.sln -c Release       # on a Windows runner
dotnet format win/Stickler.sln --verify-no-changes
iscc win/installer/Stickler.iss                # on a Windows runner (win-package)
scripts/check.sh task                          # unchanged; also checks the strings are current
```

### Project structure (additions)
```
win/                          # the Windows app
win/Stickler/                 # WinUI 3 app (XAML views, the window, WebView2 page)
win/SticklerCore/             # net10.0 class library: bridge client, view models (no Windows APIs)
win/SticklerCore.Tests/       # MSTest, runs on Linux and Windows
win/Stickler.Tests/           # MSTest for the app's logic types (Windows runner)
win/installer/Stickler.iss    # Inno Setup script (win-package)
src/stickler_app/win_texts.py # texts only the Windows app shows, collected into po/ (as mac_texts.py)
scripts/winstrings.py         # the app's string tables from po/
.github/workflows/win.yml     # build, analyse, test, screenshots if the runner allows them
docs/install-windows.md       # install guide with the SmartScreen pictures
```

### Testing strategy
- The bridge's contract stays tested in Python; the Windows app adds nothing to it unless a
  module spec says so (the Mac-only texts' model: Windows-only texts in `win_texts.py`).
- C#: MSTest for `SticklerCore` against a fake core (as `mac/SticklerCore`'s tests), on Linux in
  `scripts/check.sh` when the .NET SDK is present and on the Windows runner always; the app's
  logic types tested on the runner; pure XAML views checked by the owner and, if the runner has
  a desktop session, by screenshots (unconfirmed; the spike tries it).
- `win-core`: the existing test suite on a `windows-2025` runner, plus the smoke tests of ADTOF,
  Beat This! and Demucs on its CPU.
- The string tables: a test that every `msgid` is in them, placeholders and plurals kept, for
  every language in `po/LINGUAS`.

### Boundaries
- **Always:** keep the Linux and Mac apps and the benchmark unchanged in behaviour; run
  `scripts/check.sh task` before every commit; every C# change goes through the Windows
  workflow before it counts.
- **Ask first:** paying for anything (a certificate, runners beyond the free tier); changing a
  model's environment beyond widening its platforms; a new Python dependency; a NuGet package
  beyond the Windows App SDK, MSTest and its coverage; moving a feature from Python into C#.
- **Never:** ship model weights; ship a feature in C# that the core could do; weaken
  CONSTRAINTS.md for C#; claim a Windows check that the owner has not done.

### Success criteria
1. On the owner's Windows PC, the installer from a GitHub release installs without
   administrator rights after "Run anyway", the setup assistant downloads the Fast models, and
   a song becomes sheet music; export of MusicXML, PDF and the drum track works; the app is
   listed under Settings › Apps and its uninstall removes the program, the models and the
   analyses, with the box ticked the settings, recent songs and corrections too; the song, the clicks
   and both play with the bar marker following; "Uninstall Stickler…" leaves nothing behind
   but what the user chose to keep.
2. The app is in every language of `po/LINGUAS`, from the same `po/` files as the other apps.
3. The Linux and Mac apps, the command line and the benchmark behave as before (all tests
   green, cache keys unchanged except the documented `digests.yaml` pairs).
4. The Windows workflow builds, analyses and tests on every push; the release attaches the
   installer; the website offers it, with the install guide, in English and German.
5. CONSTRAINTS.md covers C#; coverage ≥ 95 % outside pure views.
6. A backup made on the Mac or on Linux restores on Windows and the other way round: a song
   analysed before opens with its sheet music without a new analysis.

### Out of scope (deferred)
- CUDA: measured against the CPU first, as `mac-gpu` (owner, 2026-11-25: later).
- Windows 10: out of Microsoft's support since 2025-10-14 (owner, 2026-11-24: Windows 11
  only).
- ARM64 Windows: torch's and the models' wheels for `win_arm64` not checked.
- `.msi`/WiX, winget, Scoop, the Microsoft Store: an installer people download is enough.
- Native AOT: not needed for an app that starts a Python core.

### Open questions
1. **Decided (owner, 2026-11-24): Windows 11 only.** Microsoft ended Windows 10's support on
   2025-10-14 (consumer ESU until 2027-10-12); about a quarter of desktop Windows was still 10
   in October 2026 (StatCounter). The installer refuses Windows 10 with a message that names
   Windows 11; the website says "Windows 11". The owner's PC runs Windows 11.
2. **Decided (owner, 2026-11-24): the app's language.** the Mac app follows the system. Windows' own resource system
   (`.resw`, MRT Core) needs MakePri for an unpackaged app, follows only the display language
   and has no plurals. `scripts/winstrings.py` writes one JSON table per language
   from `po/` (the same placeholder and plural rules as `scripts/xcstrings.py`), and a small
   C# lookup picks the user's first preferred UI language that `po/` has, else English. No
   NuGet package.
3. **Decided (owner, 2026-11-24): long paths.** Windows limits paths to 260 characters unless `LongPathsEnabled` is set
   (administrator rights); `uv` handles long paths only with it, and deep PyTorch paths have
   failed elsewhere (WinError 206). The core's folders stay short
   (`%LOCALAPPDATA%\Stickler\` with `uv`'s Python and cache under it); the spike installs the
   models under a long user name to see whether that is enough. **Answered by `win-spike`
   (2026-11-24 and 2026-11-25):** short folders are enough. On the runner, setup and analysis
   worked with `LongPathsEnabled=0` and a 50-character profile name (paths up to 270
   characters, which uv writes itself); the owner's PC has `LongPathsEnabled=1`, so it could
   not test this.
4. **Decided (owner, 2026-11-24): SmartScreen and Smart App Control.** an unsigned installer shows "Windows protected your
   PC" for every new version (reputation is per file hash); Smart App Control, when on, blocks
   unsigned programs outright, and the bundled `uv.exe`, `python.exe` and ffmpeg too
   (unconfirmed which). The spike checks it on the owner's PC; with Smart App Control on, the
   guide can only say to wait for the signed release. **Answered by `win-spike` for the owner's
   PC (2026-11-25):** it has Panda Adaptive Defense 360 instead of Defender, and Smart App
   Control is off. Panda held back each new unsigned program the first time it started: the
   installer's helper, the environment's launcher and the uninstaller. It released them
   after a while; for the launcher that was about half an hour. A PC with Defender,
   SmartScreen and Smart App Control is still untested (no such PC).
5. **Decided (owner, 2026-11-25): the first version's scope** is the Mac app's state, CUDA
   later (see Objective). This replaces "so wie Release 8 beim Mac" and the catching up after
   it: playback, backup and uninstall come in release 11.
6. **Decided (owner, 2026-11-25): release 11** is the Windows app and the Mac playback
   together, once both apps are at the same state. A fix that has to go out earlier would
   take the number 11 by ADR 0006; that is asked of the owner then, not decided here.
7. **Decided (owner, 2026-11-25): Claude on the owner's PC.** Claude may build, test and start
   the app and run the models on the company laptop itself, and it stays the checkpoint PC
   (see "Testing on Windows"). Signing stays as decided on 2026-11-24 (owner, 2026-11-25:
   "erstmal unsigniert").

Sources (read 2026-11-24): Microsoft Learn, Windows App SDK release channels and
self-contained deployment; Windows 10 extended security updates; .NET release support;
WebView2 distribution and local content; Windows app testing; MRT Core string localization;
SmartScreen reputation and Smart App Control; GitHub `actions/runner-images` (Windows 2025,
image 20261116); jrsoftware.org (Inno Setup 7.1.1); signpath.org and its terms; uv storage
docs and PRs 16894 and 17241; gyan.dev and BtbN/FFmpeg-Builds; StatCounter (October 2026).

### Module `win-design`

> Status: **done** 2026-11-24: every screen approved by the owner on the private design canvas
> "Stickler Windows screens" (a canvas of its own, as for the Mac), as draft 2; sources in
> [docs/design/win/](docs/design/win/README.md). Draft 1 was checked against Windows' standards
> at the owner's request; the check changed four points (below). The playback screens (W10, for a
> later release) approved on 2026-11-24.

**Objective.** Mockups of every screen of the Windows app's first version, made with the owner
on the design canvas, following Microsoft's design guidance for Windows 11 (WinUI 3). No code.
`win-shell` and `win-sheet` build what is drawn here, as the Mac modules built the `mac-design`
screens.

**Screens** (the minimum of release 11, and W10 for the playback of a later release; corrections
come later. Since 2026-11-25 both are in release 11: W10 for `win-playback`, the corrections
drawn as W11 with `win-corrections`):

| # | Screen | Module |
|---|---|---|
| W1 | First start: consent (what is downloaded, sizes, ADTOF's non-commercial licence) | `win-shell` |
| W2 | First start: download with the setup steps | `win-shell` |
| W3 | First start: a server is not answering (names it, keeps what is done, retry) | `win-shell` |
| W4 | Empty window: drop area, "Open a Song…", recent songs | `win-shell` |
| W5 | Analysis: the steps, cancel | `win-shell` |
| W6 | Sheet music: title, artist, tempo and time signature in the window; zoom | `win-sheet` |
| W7 | Export: the button's menu, the "saved" note | `win-shell` |
| W8 | The menu bar: File, View, Help; "About Stickler" | `win-shell` |
| W9 | Light and dark: W4 and W6 in both | all |
| W10 | Playback (a later release): the playback bar, the volume flyout, the Playback menu; light and dark | the Windows playback module |
| W11 | Corrections: the pane beside the sheet, its button and the ring; light and dark | `win-corrections` |

**Carried over from `design` and `mac-design` (same app, same words):** one step list for setup
and analysis (done, running, waiting, a short line each; model names only in setup); the copy
written for drummers, every language through `po/`; the sheet music inverted in dark mode; tempo
and time signature in the window, not on the page; the cost of the drum track export announced
before it starts; no Settings window (appearance follows the system, zoom is in View).

**Decisions from the mockups (owner, 2026-11-24):**
- **Window:** the standard 32 px title bar (the app's icon at 16 px, "Stickler", the system's
  caption buttons) on Mica; under it a menu bar with File, View and Help, also on Mica. The
  content lies on a layer above. Window, dialog and flyout corners 8 px, controls 4 px, the type
  ramp's Caption, Body and Subtitle; the accent colour and light or dark come from the system
  (the mockups show the default blue; the app uses the theme's brushes, no fixed colours).
- **Open and Export beside the song's title:** once a song is open, a header shows its title,
  and under it artist, tempo and time signature; at its right "Open" and "Export" (a button
  with a menu). The empty window has no header: "Open a Song…" in the drop area and File › Open…
  are enough, and there is nothing to export. The sheet music sits on a grey desk, the page as
  in the other apps.
- **First start as dialogs** (ContentDialog) in the middle of the window over the dimmed empty
  window, with the other apps' texts and step list. Windows' order of buttons: the main one on
  the left in the accent colour, the one that closes on the right, each as wide as the other
  ("Download 1.8 GB" · "Not Now"; "Try Again" · "Later"); a single button ("Cancel") on the
  right. The download shows a determinate progress bar, a running step a progress ring.
- **Export menu** with one line per entry: Sheet Music (PDF)…, MusicXML…, Drum Track…, then Open
  With…. Windows' menu entries have a text, an icon and a key, no second line; the Mac's
  second lines ("To print or to read on a tablet" and the others) are the entries' tooltips
  (owner, 2026-11-24; not drawn on the canvas).
- **After saving:** a flyout under the Export button, "Saved “<file>”" with "Show in Folder"
  (owner, 2026-11-24: this wording, not Explorer's "Open file location");
  it closes on the next click. Not an InfoBar: Microsoft's guidance keeps that for lasting,
  app-wide status, not for confirming what the user just did, and it may not float over the
  content (draft 1 had one at the window's bottom).
- **Menu bar:** File (Open… Ctrl+O, Open Recent, Export, Remove Downloaded Models…, Exit), View
  (Zoom In Ctrl+Plus, Zoom Out Ctrl+Minus, Actual Size Ctrl+0), Help (Stickler Help, Licences,
  About Stickler). No Full Screen (draft 1 had it with F11; the window can be maximised, and the
  Mac's entry is the system's). "Exit" has no key shown (Alt+F4 is the system's).
- **About Stickler** as a dialog: icon, name, release, the GTK app's sentence ("Writes the drums
  of a song as sheet music, so you can play along."), the licence and the website, "Close".
  Microsoft recommends an About section on a Settings page; Stickler has no Settings page, and
  Microsoft's own menu bar example has Help › About.
- **App icon:** the free-standing GNOME icon (`packaging/icons/ng.tshia.Stickler.svg`), not the
  Mac's night blue square: Windows icons have no fixed shape and look best on a transparent
  background. The `.ico` holds 16, 24, 32, 48 and 256 px (`win-package` builds it). The mockups
  show a simplified stand-in.

**Checked against Microsoft's guidance (2026-11-24, a research sub-agent, its findings read):**
confirmed: Mica as the base layer with the title bar on it; the 32 px title bar with a 16 px
icon and Caption text; 8 px and 4 px corners; the type ramp's sizes; a menu bar at the window's
top; ContentDialog's smoke layer, its buttons' order and equal widths, the default button in the
accent colour and a footer of its own; one-line menu entries; Ctrl+Plus, Ctrl+Minus and Ctrl+0
for zoom; a determinate ProgressBar for a download; following the system's theme and accent.
Changed after the check: the "saved" note (InfoBar → flyout), Full Screen and the Alt+F4 label
removed, the Help menu and the About text taken from the Mac and GTK apps. Not in Microsoft's
pages, so Stickler's own choice: the wording "Show in Folder" (Explorer says "Open file
location", browsers "Show in folder"), the name "Exit" (Microsoft's writing guide avoids the
word, its menu bar example and Notepad use it), Ctrl+O, and the caption buttons' and buttons'
exact sizes (the system's and the controls' own; the mockups' 46 px and 32 px are drawn by eye).

**Success criteria.**
1. Every screen W1–W9 is on the canvas, in light and dark where W9 says so, and approved by the
   owner.
2. The canvas sources are copied to `docs/design/win/` with a README (the live canvas stays
   private, as for the other mockups), and the decisions are written here.
3. Every text on the screens exists in `po/` or is listed here for `win-shell` to add.

**New texts for `po/`** (added by `win-shell` in `win_texts.py`): "Show in Folder", "Exit".
Already there and reused: "Open Recent", "Clear Menu", "Stickler Help", "Licences", "Takes about
15 seconds", "Running", "Actual Size", "About Stickler", "Close", the About sentence.

**Out of scope.** Corrections screens (playback: W10, added on 2026-11-24, below); the question before "Remove Downloaded
Models…" and the drum track's cost (the other apps' texts in a ContentDialog, `win-shell`, as
the Mac mockups left them to `mac-shell`); the page when the core has stopped ("Stickler
Stopped Unexpectedly", `win-shell`, as on the Mac); narrow windows (a minimum size, decided in
`win-shell`); dark variants of the dialogs and menus (the controls' own); the install guide's
SmartScreen pictures (`win-package`); high contrast (the controls follow it; checked by the
owner in `win-shell`).

**Playback screens W10 (owner, 2026-11-24).** The GTK app's behaviour (module `playback`), drawn
the Windows way, for the Windows playback module of a later release:
- **The playback bar** at the window's bottom, on the same layer as the song's header, in one
  row as in the GTK app: Previous Bar, Play/Pause, Next Bar (the step buttons at the owner's
  wish, as in Windows' Media Player; the GTK app has only the keys), the time, a position slider,
  the length, "Bar 2 of 110", Volume, Song · Hits · Both.
- **Play/Pause** is a round button in the accent colour, as in Media Player; the sliders are
  WinUI's (accent track, a thumb with an accent dot).
- **Song · Hits · Both** as three joined toggle buttons, the chosen one in the accent colour.
  WinUI has no segmented control of its own; the Community Toolkit's `Segmented` is a NuGet
  package, to be asked for before it is used.
- **Volume:** a flyout above the button with two sliders, Song and Detected hits (70 % and
  100 % at first, remembered per song, as in the GTK app).
- **A Playback menu** between View and Help: Play or Pause (Space; the entry says what Space
  does now), Previous Bar (Left), Next Bar (Right), Go to the Start (Home), then Song, Hits and
  Both as radio items. Windows shows keys in menus, and the app has no Keyboard Shortcuts window.
- **The bar marker** in the accent colour; a click on a bar jumps there.
- **New text for `po/`:** "Playback". Previous Bar, Next Bar, Go to the Start, Song, Hits, Both,
  Volume and Detected hits exist.

**Corrections screens W11 (owner, 2026-11-26).** The Mac's corrections (M11) and the GTK app's
behaviour, drawn the Windows way, for `win-corrections`:
- **A pane** at the window's right edge, 320 effective pixels, on the header's layer, between
  the header and the playback bar; the desk and the sheet narrow beside it. Only with a result;
  open or closed is remembered (the core's setting `corrections_shown`; before 2026-12-11 a `window.json` beside the core's settings, which the app wrote itself).
- **Opened and closed** by a toggle button right of Export (pressed while open, tooltip
  "Corrections") and by View › Corrections, one entry with a check mark, as Windows shows panes
  (the Mac's entry changes its words instead); Ctrl+Shift+C.
- **Beat**, as a card: Tempo as three joined toggle buttons (Half · As Detected · Double), like
  Song · Hits · Both; Beats per bar and First “one” with their value and two step buttons
  (WinUI's `NumberBox` cannot show "Beat 2").
- **Easier to Read**, as a card: Simplify and Repeat signs as toggle switches with Windows' own
  On and Off, their second line under the name.
- **Back to Detected** as a standard button under the cards, off while nothing is corrected.
- **Every change applies at once;** while the notes are written a small progress ring turns
  after the subtitle and the old sheet stays.
- **New texts for `po/`:** the step buttons' names for Narrator and their tooltips ("One beat
  more", "One beat fewer", "One beat later", "One beat earlier").

Sources (read 2026-11-24): Microsoft Learn, Windows apps: title bar design and customization,
Mica, geometry, typography, menus and menu flyouts, command bar, dialogs, buttons, InfoBar,
progress controls, keyboard accelerators, theming and colour, app icon construction, guidelines
for app settings; Microsoft Writing Style Guide ("exit"); `microsoft-ui-xaml` on GitHub
(ContentDialog, Button, MenuFlyout and common theme resources).

### Module `win-core`

> Status: **built** (2026-11-24, tasks 168–175 done; Checkpoint AD is the owner's). Approved by
> the owner on 2026-11-24 (three folders, `taskkill` first, the branch `claude/win-core`
> pushed). Plan: `tasks/plan.md` ("`win-core`"), tasks 168–175.

**Objective.** The Python core and the first version's models (ADTOF, Beat This!, Demucs) run on
Windows 11 x64 (CPU), checked on every push by a Windows runner, before any C# exists. Linux
and macOS behave exactly as before.

**Assumptions** (from the code, read 2026-11-24; the Windows behaviour itself is only seen on
the runner):
1. The first version's models are ADTOF and Beat This! (Fast, what the setup assistant
   downloads) and Demucs (the drum track's export). MuScriptor medium (Quality) is not in the
   first version; its platforms are kept in step, as MuScriptor large's were for the Mac.
2. ADTOF's and Beat This!'s locks already hold `win_amd64` wheels (torch 2.15.0+cpu,
   torchaudio 2.11.1+cpu); Demucs', MuScriptor medium's and large's `environments` name Linux
   and macOS arm64 only, and their locks hold no Windows wheel.
3. `adapters/_common` imports `resource` at the top, which Windows does not have: today no
   adapter starts there. Peak RAM is a benchmark number only; no app reads it.
4. Cancel and the time limit kill the adapter's process group with `os.killpg` and `SIGKILL`
   after `start_new_session=True`; Windows has neither, and `uv run` starts the model as a
   grandchild there too.
5. `stickler_app.paths` knows `STICKLER_PACKAGED` as `macos` and `system`; on Windows every
   folder would fall to the Linux defaults under the user's profile.
6. Output of other programs is decoded with the system's encoding in about 19 places
   (`text=True` without `encoding`), which is UTF-8 on Linux and macOS and the ANSI code page
   (cp1252) on Windows; ffprobe's tags (artist, title) are UTF-8. The bridge's protocol stream
   is opened without `newline`, so Windows would write `\r\n`.
7. The test suite has no platform skips today. It assumes POSIX in the tests' process helper
   (`/proc`, `ps`), one fake `uv` written as a shell script, seven tests around process groups
   and signals, and 158 file reads and writes without `encoding`.
8. No Windows computer is available to Claude (the owner's PC refuses to start the
   `python.exe` of an environment uv made, found 2026-11-24; `tasks/todo.md`, task 174):
   everything Windows-specific is seen only in the workflow's runs. What can be tested on Linux with a stand-in (as `_peak_rss_mb(platform)`
   is) is tested there first.

**Scope.**
1. **Encodings spelled out:** every reading of another program's output and every text file
   in `src/` names UTF-8 (output of other programs with `errors="replace"`, so a stray byte in
   a model's log cannot crash the harness); the tests' file reads and writes name it too.
   Found on Linux with Python's own `EncodingWarning` (`PYTHONWARNDEFAULTENCODING=1`). On
   Windows the adapters' processes get `PYTHONUTF8=1`, so their tracebacks arrive as UTF-8;
   their environment on Linux and macOS is unchanged. No adapter file is edited for this.
2. **Peak RAM without `resource`:** on Windows `_peak_rss_mb` reads the process's
   `PeakWorkingSetSize` (`GetProcessMemoryInfo` through `ctypes`; the package stays free of
   dependencies); `resource` is imported only where it exists. Linux and macOS give the same
   number as before, so each of the ten adapters gets a `digests.yaml` pair.
3. **Wider platforms:** Demucs, MuScriptor medium and large add `sys_platform == 'win32' and
   platform_machine == 'AMD64'` to `environments` and are relocked.
   `scripts/lock_platforms.py` must show the Linux packages, versions and hashes identical
   before and after (and the macOS ones: the script is widened to compare them too, or the
   check is done by hand and written into the commit); only then a `digests.yaml` pair each.
   If anything for Linux or macOS moves: stop and ask the owner.
4. **Cancel and the time limit on Windows:** the adapter's whole process tree ends within a
   second, as on Linux. Proposed: `taskkill /T /F /PID` on the `uv` process (it stays the
   model's parent on Windows); a Job Object through `ctypes` only if the runner shows
   processes left over. POSIX code path unchanged.
5. **Folders:** `paths.packaged` knows `STICKLER_PACKAGED=windows`. Then data, cache and
   settings are `%LOCALAPPDATA%\Stickler\data`, `\cache` and `\config` (three folders next to
   each other, so "Remove Downloaded Models…" and a later uninstall remove one without the
   others), and `packaged_env` gives uv its cache and Python there, as for the Mac app.
   Without the variable (a checkout on Windows, the runner's tests) nothing changes.
6. **The bridge's lines:** the protocol stream writes `\n` on every system.
7. **Windows in CI:** a job on `windows-2025` with Python 3.14 and ffmpeg runs
   `scripts/check.sh task` (in the runner's bash), on pushes to `main`, pull requests and
   `claude/win-*` branches. The tests' process helper learns Windows. A test that cannot hold
   on Windows is fixed, or marked `skipif(sys.platform == "win32", reason=...)` with its
   reason and named in the commit message (CONSTRAINTS.md); tests of Linux' and the Mac's
   packaging that only read files stay on.
8. **The models on the runner's CPU:** `models-windows.yml`, as `models-macos.yml`: `stickler
   setup` for ADTOF, Beat This! and Demucs, their smoke tests, MuScriptor medium's and large's
   locks checked with `uv sync --locked`, seconds and peak RAM in the job summary; on pushes to
   `main` touching `adapters/` or `src/stickler/`, on `claude/win-*`, weekly and by hand.

**Success criteria.**
1. The Windows job is green: lint, floor guard, all tests with ≥ 95 % coverage.
2. ADTOF, Beat This! and Demucs pass their smoke tests on the runner's CPU with a plausible
   peak RAM; the cancel and time-limit tests pass there with real processes.
3. On Linux and macOS: every adapter's packages identical before and after (the comparison's
   output in the commit), every cached result found under the new digests (`stickler eval` for
   `config/benchmark.yaml` and `config/own.yaml` reads every result, nothing recomputed), CI
   green on 3.12, 3.15 and the macOS job.
4. No test skipped without a stated reason; the skips on Windows are listed at the checkpoint.

**Out of scope.** CUDA and ROCm on Windows (the GPU environments' `bin/python` stays);
MuseScore's place on Windows (the app's PDF comes from WebView2, `win-sheet`); the app's
language from Windows' settings (`win-shell` hands it to the core, as the Mac app does); how
the installer ships `uv`, Python and ffmpeg, long paths and SmartScreen (`win-spike`,
`win-package`); `stickler fetch`, `remote` and the GTK app on Windows (a test of theirs that
cannot hold there is skipped with that reason); ARM64.

**Decided (owner, 2026-11-24), as proposed:**
1. The three folders under `%LOCALAPPDATA%\Stickler` (scope 5), instead of one folder holding
   everything.
2. `taskkill` first, a Job Object only if needed (scope 4).
3. The work happens on a branch `claude/win-core`, pushed to GitHub so the Windows runner sees
   it (the only Windows there is); `main` gets it at the checkpoint.

### Module `win-spike`

> Status: **answered** 2026-11-25 (runner 2026-11-24, the owner's PC 2026-11-25; below), the
> branch `claude/win-spike` kept as `win-package`'s reference for its installer script, launcher
> and measuring workflow, deleted once that module is written (owner, 2026-11-25: "delete it
> when we no longer need it"). Approved by the owner on 2026-11-24 (the company laptop is the only Windows PC
> and counts: "wenn er hier läuft, passt das so"; decisions 2 and 3 as proposed). Plan:
> `tasks/plan.md` ("`win-spike`"), tasks 176–180. Nothing of the spike's code is merged: its workflow, installer script and launcher live on a throwaway branch
> (`claude/win-spike`); what stays are its findings, written into this spec and `tasks/todo.md`.

**Objective.** Before any C#: find out whether the way the Windows app is meant to bring its
core along works on a real Windows 11 PC. An installer built on the runner puts `uv`, a Python
with the core, ffmpeg and the adapters' sources on the owner's PC without administrator rights;
from there the Fast models are set up and a song becomes MusicXML, driven through
`stickler-bridge` exactly as the app will drive it. A failure changes `win-shell`'s setup and
`win-package` before either is planned.

**Assumptions** (from `win-core`, the code and the owner's PC, read 2026-11-24):
1. The core runs on Windows x64 (module `win-core`, built): the suite and the three models'
   smoke tests are green on `windows-2025`, from a checkout. Not yet seen: the core started
   from an installed folder, with `STICKLER_PACKAGED=windows` and its folders under
   `%LOCALAPPDATA%\Stickler`.
2. **The owner's PC is a company laptop** (Windows 11 23H2, build 22631, in a domain) with
   Panda Adaptive Defense 360 as its antivirus; Windows Defender is not running and Smart App
   Control is off there. On 2026-11-24 it refused to start the `python.exe` of an environment
   `uv` had just made ("Zugriff verweigert", in `%TEMP%` and under `Documents`), while the
   Python `uv` itself had downloaded started. The owner: the antivirus blocked it, and it may
   let the file run after some time. So on this PC the question is not SmartScreen alone but
   which of Stickler's programs the antivirus holds back, and for how long. A drummer's own PC
   more likely has Windows Defender with SmartScreen; that case is not covered by this PC.
3. The programs in play, none of which Stickler can sign yet: the installer itself, `uv.exe`,
   the shipped `python.exe`, ffmpeg and ffprobe, the Python `uv` downloads for the models
   (3.14 for ADTOF, Beat This! and Demucs), and each environment's `Scripts\python.exe`,
   which is a small launcher. Unconfirmed: which of them carry a signature of their makers,
   and whether an environment's launcher is the same file for every user (the same hash, so
   its reputation could grow) or differs per environment. The spike prints both on the runner.
4. `stickler_app.prefix()` knows only `<prefix>/lib/pythonX.Y/site-packages`; on Windows it
   falls back to `sys.prefix`. The shipped Python's own folder is `sys.prefix` there, so
   `share\stickler\adapters` below it is found, or the launcher sets
   `STICKLER_ADAPTER_SOURCES` (the spike shows which is needed).
5. The longest path below the models' folders is 180 characters (measured on the runner,
   MuScriptor; the Fast models' and Demucs' own longest paths are not yet measured). With
   `C:\Users\<name>\AppData\Local\Stickler\data\adapters\` in front that is close to Windows'
   260. GitHub's runners may have long paths switched on (unconfirmed; the spike reads
   `LongPathsEnabled` and switches it off for its run, which a runner's administrator may).
6. The runner has Inno Setup 6.7.1 (`iscc`); a per-user installer needs
   `PrivilegesRequired=lowest` and installs under `%LOCALAPPDATA%\Programs\Stickler`.

**Scope.**
1. **The installed layout,** built by a throwaway workflow on `windows-2025`:
   `bin\uv.exe`, `bin\ffmpeg.exe`, `bin\ffprobe.exe` (pinned by version and SHA-256; for the
   spike gyan.dev's essentials build, the final choice stays `win-package`'s),
   `python\` (a relocatable Python 3.14 with the core and its locked dependencies installed
   into it, no environment and no launcher of its own), `python\share\stickler\adapters\`
   (the sources of ADTOF, Beat This!, Demucs and `_common`, with their locks), and a
   launcher script. The licences of what is shipped go along, as in the Mac app.
2. **The launcher without an interface:** `Stickler-Spike.cmd` (a Start menu entry, and a
   song can be dropped on it). It sets `STICKLER_PACKAGED=windows` and a `PATH` of the
   installed `bin`, and runs a small driver of the spike's own with the shipped Python on the
   song (made from `scripts/bridge_demo.py`: it first agrees to the download and sets the Fast
   models up through the bridge's own commands, as the app's setup assistant will, then opens
   the song and saves its MusicXML), and writes everything to
   `%LOCALAPPDATA%\Stickler\spike-log.txt`: each step, each program started with its exit
   code, the seconds, and at the end "MusicXML written" or the first error in words. The owner
   sends that file back; nothing is uploaded by the script.
3. **On the runner, before the owner sees anything:** the installer is built, installed
   silently for the runner's user, the launcher run on a synthetic clip, the program removed
   through its uninstaller. Twice: once as it is, once with `LongPathsEnabled=0` and
   `LOCALAPPDATA` pointed at a folder whose path is as long as a long user name's (a profile
   name of 20 characters). The job summary lists: the installer's size; for every `.exe`
   shipped or created (the environments' launchers included) its SHA-256, its signer or
   "not signed", and whether two environments' launchers are the same file; the longest path
   per model; the seconds of setup and analysis; whether the uninstaller left Stickler's data
   folders alone; whether a screenshot of the runner's desktop can be taken (for `win-shell`'s
   tests).
4. **On the owner's PC** (the installer downloaded with a browser from the run's artifacts,
   so that it carries the mark of a download): what the browser, SmartScreen and the antivirus
   say at the download and at the start; install without administrator rights; the launcher
   with a song of the owner's. If a program is held back: which one (the log names the last
   step), what the antivirus's own message or log says, and the same try again after an hour
   and the next day (the owner's observation that it may be let through later). Then
   uninstall through Settings › Apps and look at what is left.
5. **The findings written down:** this section gets an "Answered" paragraph per question
   below; open questions 3 and 4 of "Release 11" are closed or restated with what was seen;
   `win-shell`'s and `win-package`'s specs start from them. The branch is deleted afterwards.

**Questions the spike answers.**
1. Does the core start from the installed folder and find its adapters' sources
   (assumption 4), and do setup and analysis of the Fast models work there, offline after the
   setup?
2. Which programs does the owner's PC hold back, at which step, and does that pass with time
   (assumption 2)? Does the installer itself run there, and what does the browser show?
3. Are the programs signed by their makers, and is an environment's launcher one file for
   everybody (assumption 3)? If the launcher is what gets held back: does starting the models
   with the downloaded Python directly (no environment's launcher) avoid it? Tried on the
   runner first; a change to how adapters are started is its own decision afterwards, not
   part of the spike.
4. Do the models install and run under a long user name without `LongPathsEnabled`
   (assumption 5)? If not: how short must Stickler's folder be.
5. Does the uninstaller remove the program and leave the data, and is there an entry in
   Settings › Apps?

**Success criteria.**
1. The runner's job is green in both runs (plain, and long path without `LongPathsEnabled`),
   or the failing step is understood and written down with what it means for the app.
2. On the owner's PC the outcome is known for each program of assumption 3: runs, held back
   and released after a known time, or held back for good. "Held back for good" is a valid
   result of the spike, not a failure of it.
3. Each of the five questions has its "Answered" paragraph with the evidence (the run's
   number, the log's lines, the date).
4. `main` and `claude/win-core` hold no file of the spike; Linux, macOS and Windows CI stay
   green.

**Boundaries.**
- **Always:** only this PC's own messages and logs are read; nothing in its security software
  is switched off, excluded or worked around (found 2026-11-24 and left alone). If the
  antivirus blocks, the spike reports it and waits.
- **Ask first:** asking the company's IT to allow Stickler's programs; installing anything
  on the PC besides the spike's installer; publishing the installer anywhere but as a
  workflow artifact.
- **Never:** a release, a tag or a download link on the website from the spike; model weights
  or a song of the owner's in the artifact or the repository.

**Out of scope.** Any interface (`win-shell`); the final installer, its texts, icons and the
release job (`win-package`); SignPath (applied for in `win-package`; the spike shows how much
depends on it); Demucs and the drum track's export on the owner's PC (its setup is measured
on the runner only; it is the largest download of the three); CUDA; a Windows PC with Defender and SmartScreen
(the owner has none, decision 1).

**Decided (owner, 2026-11-24):**
1. **Which PC counts:** the company laptop. The owner has no private Windows PC; if Stickler
   runs on this one, that is enough ("wenn er hier läuft, passt das so"). Its result is
   written down as that of a managed company PC with Panda Adaptive Defense 360. How Windows
   Defender and SmartScreen treat the installer on a PC without such software stays
   unconfirmed until someone has one (noted for `win-package` and the website's guide).
2. **If the antivirus holds the programs back for good** (as proposed): the Windows app is
   still built and checked on the runner; the owner's checks on the laptop wait for the signed
   release or for the company's IT, who are asked only after the spike shows what is blocked.
3. **Demucs on the owner's PC** is left out of the spike (as proposed); its setup is measured
   on the runner.

**Findings on the runner** (2026-11-24, `windows-2025`, workflow `win-spike` on the branch
`claude/win-spike`, run 45389618481, read from its log by the main session; the owner's PC,
question 2, is still open, task 179). The runner has no SmartScreen prompt, no Smart App
Control and no third-party antivirus, so nothing below says what a user's PC does.

1. **Question 1, answered for the runner: yes.** Installed under
   `%LOCALAPPDATA%\Programs\Stickler`, the shipped Python reports `packaged = 'windows'`,
   `prefix()` equal to `sys.prefix` (`...\Programs\Stickler\python`) and its folders under
   `%LOCALAPPDATA%\Stickler\{data,cache,config}`. `STICKLER_ADAPTER_SOURCES` is **not**
   needed: the launcher leaves it unset and `packaged_env()` finds
   `python\share\stickler\adapters`. The folder also works after being moved to a path with
   spaces. Through the bridge: Fast setup 62.5 s, analysis of a ten-second clip 11.1 s,
   MusicXML written. A second song with the network refused (`UV_OFFLINE=1`,
   `HF_HUB_OFFLINE=1`, the proxies at `127.0.0.1:9`) is analysed in 5.0 s. Demucs' setup
   took 32.4 s, 158.4 s and 27.1 s in the job's three installs (it is mostly a download). The data after all three models: 4.2 GB, of which `data\adapters` 3.2 GB,
   `cache\uv` 0.9 GB and `data\python` 0.13 GB. The installer is 98 MB.
2. **Question 3, the signatures: only `uv.exe` is signed** (valid, signer "OpenAI OpCo, LLC",
   uv 0.13.9). Not signed: `ffmpeg.exe` and `ffprobe.exe` (gyan.dev essentials 9.1),
   `python.exe` and `pythonw.exe` (python-build-standalone 3.14.10, the shipped one and the
   one `uv` downloads are the same file), every environment's `Scripts\python.exe`, the
   other `.exe` files inside the environments (setuptools, pip, torch's `protoc.exe`), the
   installer and its uninstaller. **The environments' launchers are one file:** the three
   `Scripts\python.exe` are byte-identical (46,592 bytes, SHA-256 `f50e21b4…415b9`), and
   differ from the base `python.exe` (`df5ddcdd…d6a6`). The entry-point `.exe` files in
   `Scripts` differ per environment (they hold paths); the models do not start through them.
   **Without the launcher:** the downloaded base `python.exe` ran ADTOF's `run.py` with
   `PYTHONPATH` set to the environment's `site-packages` and `_common\src`, exit code 0,
   `drums.mid` and `meta.json` written. `_common\src` had to be named by hand, because a
   `.pth` file is not read from `PYTHONPATH`. So that way of starting a model exists if the
   owner's PC holds back the launcher only; whether it does is task 179's.
3. **Question 4, answered for the runner: yes, it works without `LongPathsEnabled`.** The
   runner has `LongPathsEnabled=1` as found; the job set it to 0. With a profile name of 20
   characters (the longest full path 240) and of 50 characters (the longest 270, so beyond
   260) setup, analysis and Demucs' setup all worked. A control in the same job shows the
   setting took effect: `cmd.exe` and both Pythons failed to make a 326-character folder
   (`WinError 206`). What this does and does not show: the longest paths in every environment
   are licence files inside torch's `dist-info` (173 characters below `adapters\`), which
   `uv` writes and no model opens; `uv` evidently writes beyond 260 on its own. The longest
   path a model **opens** at run time was not measured, and neither was a profile name longer
   than 50. Inno's `{localappdata}` does not follow the `LOCALAPPDATA` variable, so the
   installer got `/DIR=` in these runs; only the data folder was moved.
4. **Question 5, answered for the runner: yes.** After the silent uninstall the program
   folder is gone with nothing left, `%LOCALAPPDATA%\Stickler` is untouched, and the key
   `HKCU\...\Uninstall\{...}_is1` (what Settings › Apps lists) existed after the install and
   is gone afterwards. The script has `[UninstallDelete]` for the program folder, because
   Python writes `__pycache__` there; without it was not tried. Settings › Apps itself is
   looked at on the owner's PC.
5. **A screenshot of the runner's desktop can be taken** (1024 × 768, `CopyFromScreen`).

**Answered on the owner's PC** (2026-11-25, task 179: Windows 11 23H2 in a domain, Panda
Adaptive Defense 360, Smart App Control off, `LongPathsEnabled=1`, a company network that
inspects TLS; the run's log `%LOCALAPPDATA%\Stickler\spike-log.txt`, the installer from run
45389618481):

1. **Question 1: yes, once two network settings were in place.**
   - The installed folder: the core started from it and found the adapters' sources itself;
     the folders were as on the runner.
   - Run 1: setup stopped at uv's download of Python ("invalid peer certificate:
     UnknownIssuer"): uv trusts only its own certificates.
   - With `UV_SYSTEM_CERTS=1`: both environments were set up in two minutes. Then Beat
     This!'s own download failed: Python 3.13 and later check certificates in strict mode,
     and the proxy's certificate lacks the "Authority Key Identifier" that mode asks for.
   - Both now in the code: `packaged_env` sets `UV_SYSTEM_CERTS` (task 181), and
     `allow_proxy_certificates` drops only strict mode for the download (task 189).
   - Run 4: setup 29 s, then "Eye of the Tiger" analysed in 156 s on
     the laptop's CPU (ADTOF 98 s, Beat This! 51 s). The MusicXML was written (♩ = 109, 4/4).
   - Offline after the setup was not repeated here; the runner showed it.
2. **Question 2: Panda, not SmartScreen. It holds back each new program for a while.**
   - The installer's first start ended with Inno Setup's "Unable to execute file in the
     temporary directory". Panda blocked its helper; a start "a little later" (owner) went
     through, without administrator rights.
   - The environment's `Scripts\python.exe` was refused ("Zugriff verweigert") at 10:13. At
     10:44 Panda reported it available and it started.
   - The uninstaller `unins000.exe` was refused at its first start (12:35).
   - Programs Panda had already seen ran at once: uv, the shipped Python, Python as uv
     downloaded it. So did the models.
   - The same held for the work in the repository: uv's `stickler.exe` and
     `stickler-bridge.exe` were refused at their first start. The app therefore starts the
     core as `python -m stickler_app.bridge` (`win-shell`).
   - The browser's message at the download was not noted.
3. **Question 3: as on the runner, only uv is signed. The launcher's hash differs here.**
   - The environments' `Scripts\python.exe` here hashes `5BAFA2BD…`; the runner's was
     `f50e21b4…`.
   - It is not one file for every PC, so it gains no reputation across users. On one PC it
     is one file for all environments, and Panda released it once for all of them.
   - Starting models without the launcher was not needed here.
4. **Question 4: not testable here.** `LongPathsEnabled` is on; the runner's answer stands.
5. **Question 5: yes, as on the runner, once Panda let the uninstaller run.** The uninstall
   entry is in Settings › Apps ("Stickler (spike)", version 9, 381 MB). Panda refused the
   uninstaller `unins000.exe` at 12:35, 13:12, 14:15 and 14:44 (two hours ten minutes) and
   nothing was removed. The next morning (2026-11-26, 08:45, about 20 hours after the first
   try) the same `unins000.exe` started (silently, `/VERYSILENT /SUPPRESSMSGBOXES`, the
   program Settings › Apps starts) and Inno's log says "Uninstallation process succeeded",
   "Removed all? Yes", no restart. Afterwards the program folder, the Apps entry and the
   Start-menu entry are gone, and `%LOCALAPPDATA%\Stickler` is untouched (`cache` 0.85 GB,
   `data` 1.5 GB, `config`, `spike-out`, `spike-log.txt`). Here Panda held the uninstaller back
   far longer than the installer's helper and the environment's launcher (about half an hour
   each); between 2 h 10 min and 20 h, not narrowed down.

**Notes for `win-shell` and `win-package`** (from the spike, not decided):
- The bridge has no event for "the models are set up, nothing to ask": the driver waits 20 s
  for a `consent` and takes silence as ready. `win-shell`'s setup assistant should not need
  such a wait; if it does, that is a change to the bridge with its own task.
- `stickler.doctor` calls `Path.home()` at import, so the core needs `USERPROFILE` or `HOME`.
  Every Windows session has one; a service or a stripped environment would not.
- The spike ships the whole Python (headers, test modules, pip, entry-point `.exe` files that
  hold the build's paths). `win-package` prunes it as `scripts/mac_bundle_tools.py prune`
  does for the Mac, adds the translations, and pins Python by SHA-256 (the spike lets `uv`
  download 3.14 and check it itself).
- `cache\uv` holds 0.9 GB of wheels next to 3.2 GB of environments after setup. Whether it
  can go after setup without a second download later: untried.
- ffmpeg's SHA-256 in the spike is the digest GitHub shows for the release asset of
  `GyanD/codexffmpeg` 9.1, not a checksum published by gyan.dev. The final source of ffmpeg
  is `win-package`'s decision.

### Module `win-shell`

> Status: **being built** from 2026-11-25 on the owner's word "Bitte mach so weit du kommst,
> den Spike-Lauf verschieben wir lieber darauf, bis du fertig bist": Claude's proposals for
> open questions 2–4 are taken (Claude's reading; to be confirmed at the checkpoint), open
> question 1 waits for the spike's retry, which comes after this module. Plan:
> `tasks/plan.md` ("`win-shell`"), tasks 181–188, on the branch `claude/win-shell`. Modelled
> on `mac-shell`, with the Windows screens of `win-design`.

**Objective.** The first Stickler that runs as a Windows app: the WinUI 3 window of
`win-design` (W1–W5, W7, W8, light and dark) over the core that `core-bridge` made and
`win-core` made portable. A drummer opens or drops a song, agrees to the download on the first
start, watches the steps, cancels, sees errors, saves MusicXML and the drum track, and backs up
or restores Stickler's data (release 10). The sheet music and the PDF come with `win-sheet`,
playback with `win-playback`, the installer and "Uninstall Stickler…" with `win-package`.

**Assumptions** (from the code, this PC and the web on 2026-11-25):
1. The bridge (`docs/bridge.md`) carries every state, command and text this module needs,
   translated, including release 10's `back_up`, `backup_summary` and `restore`; the app
   enables buttons and menu items from the state's `can_*` fields alone, as the Mac app does.
2. The core runs on Windows x64 from a checkout (`win-core`: the suite on `windows-2025` and,
   since 2026-11-25, natively on the owner's PC) and from an installed folder with
   `STICKLER_PACKAGED=windows` (`win-spike`, 2026-11-25: the bridge answers, the folders are
   under `%LOCALAPPDATA%\Stickler`, the adapters' sources are found).
3. **The owner's PC** (task 179, 2026-11-25): the company network inspects TLS, so `uv`
   downloads only with the system's certificates (`UV_SYSTEM_CERTS=1`); Panda Adaptive
   Defense 360 refused uv 0.13.9's environment launcher (`.venv\Scripts\python.exe`) while
   uv's downloaded Python and an older launcher start; the retry after an hour is pending.
   Python's own downloads (Beat This!'s weights through `urllib`) were assumed to pass with
   Windows' certificate store. **Wrong on a fresh Windows (seen 2026-12-23):** Python reads
   only the roots already there and never makes Windows fetch a missing one; see
   `setup-assistant`, assumption 3.
4. **This PC has no .NET SDK and no Visual Studio**, only the .NET 10.0.15 runtimes (checked
   2026-11-25). GitHub's `windows-2025` image has Visual Studio 2026 with the .NET 10 SDK
   since the June 2026 migration (the release's tech stack still names 2022 17.14; read
   from the runner's log in the first task).
5. The Windows App SDK's own pickers (`Microsoft.Windows.Storage.Pickers`, from 1.8) take the
   window's `AppWindow.Id`; Microsoft's pages do not say whether they work in an unpackaged
   app (read 2026-11-25). The older `Windows.Storage.Pickers` work there with
   `InitializeWithWindow`. The first task tries the new ones and falls back.
6. Whether `dotnet build` alone compiles a WinUI 3 app's XAML without Visual Studio is
   unconfirmed here; on the runner Visual Studio is there. The first task finds out on this PC
   (open question 2).

**Scope.**
1. **`SticklerCore`, a `net10.0` class library without Windows APIs** (`win/SticklerCore/`),
   the counterpart of `mac/SticklerCore`:
   - starts the core as a subprocess (from a checkout `uv run python -m
     stickler_app.bridge`: not the `stickler-bridge.exe` uv writes for the entry point, which
     has a hash of its own that Panda held back on 2026-11-25, while the environment's
     `python.exe` is one file for every environment of a uv release; from an installed app
     `win-package`'s command), writes commands as UTF-8 JSON lines ending in `\n`, reads its
     lines on a task of its own, decodes `hello`, `state`, `recent`, `notice` and replies
     into C# records that mirror `docs/bridge.md` (read with `JsonDocument` field by field, no
     reflection), matches each reply to its command by `id`, and notices
     when the process ends (exit code and stderr's last 40 lines kept for the error page);
   - **always passes `UV_SYSTEM_CERTS=1`** to the core (assumption 3; harmless where no proxy
     inspects TLS, since uv then reads the same roots from Windows' store) unless open
     question 3 moves it into the core;
   - an `AppModel` (plain `INotifyPropertyChanged`, no MVVM package) with the latest state,
     the recent songs and the notices; it never decides a flow, it only forwards commands;
   - the string lookup over `scripts/winstrings.py`'s JSON tables: the user's first
     preferred UI language that `po/` has, else English; named placeholders and the plural
     rule `n != 1`, as `scripts/xcstrings.py` maps them;
   - builds and tests on Linux (WSL here, `ubuntu` in CI) and on Windows.
2. **The app, `win/Stickler/`** (WinUI 3, C#, unpackaged and self-contained as the release
   decided, `WindowsPackageType=None`):
   - **Window** (W4, W5, W8): Mica, the standard title bar with the 16 px icon and
     "Stickler"; the menu bar File, View, Help; once a song is open, the header with its
     title, artist, tempo and time signature, and "Open" and "Export" at its right. The empty
     window: the drop area (files dropped from Explorer), "Open a Song…", the recent songs (a
     missing file dimmed with a remove button, as in GTK). The step list with Cancel for
     analysis and drum track (a progress ring for the running step). The error page with
     "Technical Details" (an expander), "Open Another Song…" and "Try Again" when
     `can_retry`. Minimum window size 640 × 480 effective pixels.
   - **Result placeholder** (until `win-sheet`): the grey desk with one centred line, as on
     the Mac. Never in a release: `win-package` requires `win-sheet`.
   - **Setup** (W1–W3) as ContentDialogs over the dimmed empty window: consent with the
     models, their licences and sizes, "Download 1.8 GB" · "Not Now"; the download's step list
     with a determinate progress bar and "Cancel"; a failed download naming the server,
     "Technical Details", "Try Again" · "Later". **How the models are started is open
     question 1** (the spike's outcome).
   - **File menu** (W8): Open… (Ctrl+O), Open Recent (the core's recent songs, Clear Menu),
     Export, Close Song (Ctrl+W, `close`, while `can_close`; open question 4), Back Up…,
     Restore Backup…, Remove Downloaded Models…, Exit. "Remove Downloaded
     Models…": a ContentDialog with the sizes from `removal_sizes`, the checkbox for settings,
     recent songs and corrections, a destructive button. Back Up and Restore: the GTK app's
     and the Mac app's flow and texts (`backup_summary` before restoring), with the save and
     open pickers.
   - **Exports** (W7): Export's menu with MusicXML…, Drum Track…, Open With… (one line each,
     the other apps' second lines as tooltips); the save picker with the core's file name;
     the drum track's cost in a ContentDialog first (`drum_track_cost`). Open With… opens the
     MusicXML with Windows' "Open with" chooser (`Launcher` with the application picker shown).
     "Sheet Music (PDF)…" comes with `win-sheet`. After saving: the flyout under Export,
     "Saved “<file>”" with "Show in Folder" (Explorer with the file selected); other notices
     in a flyout of the same kind. The flyout has a close button and no light dismiss, so a
     click beside it reaches what it was meant for, e.g. "Piano" after "The piano part is
     ready" (owner, 2026-12-09; until release 15 that click only closed the flyout).
   - **View and Help:** View's zoom entries come with `win-sheet` (until then View holds
     nothing and is hidden); Help: Stickler Help (the README on GitHub), Licences (the folder
     of shipped licences, from `win-package`; until then the repository's licence page),
     About Stickler (W8's dialog).
   - **The core stopped:** "Stickler Stopped Unexpectedly", the technical details (exit code,
     stderr's last lines) and "Start Again", as on the Mac.
   - **Where the core is** (until `win-package`): a development build takes the checkout from
     `STICKLER_CHECKOUT` or asks once with a folder picker, remembers it, and checks it holds
     `pyproject.toml` and `adapters/`. `uv` is looked for on `PATH` and in winget's and uv's
     own folders. Gone in `win-package`, whose installer brings the core along.
   - **Quitting** sends `quit` and waits at most 3 s, then ends the core's process tree
     (`taskkill /T`, as `win-core` ends a model).
   - **Texts:** every text from `po/` through `scripts/winstrings.py`; the new ones ("Show in
     Folder", "Exit", "Back Up…" where the Windows wording differs) go into
     `src/stickler_app/win_texts.py` with German and Spanish, as `mac_texts.py`.
3. **The solution** `win/Stickler.sln` with SDK-style projects, the Windows App SDK pinned
   (the newest 2.x when this module starts; 2.7 on 2026-11-17), MSTest with
   Microsoft.Testing.Platform and its coverage; `Directory.Build.props` with
   `TreatWarningsAsErrors`, `AnalysisLevel=latest-recommended`, `EnforceCodeStyleInBuild`,
   `Nullable=enable`.
4. **CI, `.github/workflows/win.yml`** on `windows-2025`: build, `dotnet format
   --verify-no-changes`, tests with coverage gated at 95 % for `SticklerCore` and the app's
   logic types (a script over the Cobertura file, as `scripts/xccov_gate.py`), screenshots of
   every screen in light and dark from fixed states (the app started with a recorded core,
   the window captured; the spike showed the runner's desktop can be captured), and the built
   app folder as a zip artifact for the owner. `SticklerCore`'s tests also on `ubuntu` in the
   same workflow, against the real bridge with stand-in models.
5. **CONSTRAINTS.md for C#** (the release's quality bar): no `#pragma warning disable`,
   `[SuppressMessage]`, `<NoWarn>` or `.editorconfig` severities lowered to `none`; no
   placeholder `throw new NotImplementedException()`; no `[Ignore]` without a reason in the
   commit; the build's analyzers and `dotnet format` clean; coverage as in scope 4.
   `scripts/floor_guard.py` learns the C# patterns.
6. **`docs/win-development.md`:** the owner's PC set up once (what open question 2 decides,
   `uv`, ffmpeg, the checkout), starting a development build or the CI's zip, what to check at
   the checkpoint, and what Panda may hold back.

**Testing.**
- `SticklerCore` on Linux and Windows: decoding of every example line in `docs/bridge.md`
  (the same lines the Python doc test checks), replies matched to commands, lines split
  across reads, `\r\n` never written, a core that exits (code and stderr kept), the string
  tables' lookup and plurals, and the real bridge as a subprocess with stand-in models:
  `hello`, `open` until `result`, `cancel`, `quit`.
- The app's logic types with a fake core (MSTest): each state to what the window offers, the
  setup dialogs, the export, backup and restore flows up to the picker's answer (pickers and
  the launcher behind a small interface with a fake), the core stopped and started again.
- Screenshots: W1–W5, W7, W8, the stopped core and the error page, light and dark; the owner
  compares them with the canvas.
- By hand on the owner's PC: a song from the drop to the saved MusicXML through a
  development build, keyboard only once (Tab order, Alt for the menu bar), high contrast once.

**Success criteria.**
1. On the owner's PC, a development build (built here or the CI's zip) finds the checkout,
   asks for consent, downloads the Fast models into `%LOCALAPPDATA%\Stickler`, and turns a
   dropped song into a result; Cancel works during the analysis and the download.
2. MusicXML and the drum track are saved; "Show in Folder" shows the file; a backup made here
   restores in the GTK app and the other way round.
3. Ending the core (Task Manager) shows the stopped page; "Start Again" works.
4. Every screen matches the canvas in light and dark (screenshots, the owner's check); English,
   German and Spanish follow Windows' display language.
5. `win.yml` is green on every push: build with warnings as errors, format, tests, coverage
   ≥ 95 % outside pure views; `SticklerCore`'s tests green on Linux too. The Linux and Mac
   apps and the core unchanged (`scripts/check.sh task` green, no adapter file touched).

**Out of scope.** The sheet music, zoom and the PDF (`win-sheet`); playback (`win-playback`);
the installer, the bundled core, "Uninstall Stickler…", the app icon's `.ico` and the install
guide (`win-package`); corrections, Quality, CUDA; ARM64.

**Risks.**
- Panda holds back the development build's own `Stickler.exe` (unsigned, a new hash on every
  build): the CI's zip and builds here are tried at the first checkpoint; if it is held back
  for good, the owner's checks wait for the signed release or the company's IT (as
  `win-spike` decided), and the runner's screenshots carry the module.
- The unpackaged app's pickers fail (assumption 5): the older pickers with
  `InitializeWithWindow`.
- Screenshots on the runner are blank or partial (no GPU, Mica falls back to a plain colour):
  accepted for the comparison; the owner's look on the PC counts.
- WinUI's drag and drop gives no file for a song dragged from a browser's download bar: only
  files from Explorer are promised.

**Open questions** (the owner's):
1. **How the setup starts the models**, after the spike's retry: if Panda releases uv
   0.13.9's launcher after a while, nothing changes; if it holds it back for good, either the
   core starts each model with uv's downloaded Python directly (no environment launcher; a
   change to `stickler.adapters` with its own task and `digests.yaml` pairs if
   behaviour-neutral), or the owner's checks wait for signing or IT. Claude's proposal: decide
   after the retry and the next day's, not now.
2. **The .NET 10 SDK on this PC:** install it for the user (Microsoft's `dotnet-install.ps1`,
   no administrator rights, under `%LOCALAPPDATA%\Microsoft\dotnet`), so Claude builds and
   tests here and not only on the runner? Visual Studio is not needed if `dotnet build`
   compiles the XAML (assumption 6). Claude's proposal: yes.
3. **System certificates for every packaged app:** `UV_SYSTEM_CERTS=1` set by
   `stickler_app.paths.packaged_env` for all three apps (a company network on Linux or a Mac
   has the same problem), instead of in the Windows app alone. Claude's proposal: in the core,
   as a task of this module.
4. **"Close Song" (Ctrl+W) on Windows:** the Mac and GTK apps have it (owner, 2026-11-18);
   `win-design`'s File menu does not. With "the same features everywhere", Claude's proposal:
   add it to File, between Export and Back Up….

Sources (read 2026-11-25): Microsoft Learn, "Save a file with Windows App SDK pickers" and
"Using file and folder pickers"; GitHub's changelog on the `windows-2025` image's move to
Visual Studio 2026 (2026-05-14).

### Module `win-sheet`

> Status: **approved** by the owner on 2026-11-26 ("Ja, so": `win-sheet` next, while
> `win-package` is built in a session of its own; the three open questions answered with
> Claude's proposals, at the end). Plan: `tasks/plan.md` ("`win-sheet`"), tasks 200–205, on
> the branch `claude/win-shell`, checked with `win-shell` at checkpoint AF.
> Modelled on `mac-sheet`, with the Windows screens W6 and W9 of `win-design`
> (`docs/design/win/Sheet.dc.html`, `Sheet-Dark.dc.html`, `Menu-View.dc.html`).

**Objective.** The Windows app shows the sheet music instead of `win-shell`'s grey desk: the
result's pages, as wide as the window, light and dark, with the note size of the View menu,
and saves the PDF. A drummer opens a song and reads its drums in the window, as in the GTK and
Mac apps; nothing about the sheet is decided in C# that the core already decides.

**Assumptions** (from the code and the web on 2026-11-26):
1. The core engraves already: `pages` returns the result's pages as SVG at a width and note
   size, with every written bar's rectangle; `settings`, `set_zoom`, `zoom_in`, `zoom_out` and
   `actual_size` keep the note size for every song (0.5 to 3, ×1.25 a step); `a4_pages` gives
   the A4 pages and the PDF's title (`docs/bridge.md`). `SticklerCore` sends these commands
   already (`Command`), but does not decode `pages`, `a4_pages`, `zoom` or `settings` replies
   yet, and `AppModel` does not ask for them.
2. The Mac's sheet model (`mac/SticklerCore`, `SheetModel`: the newest width and size win, a
   late reply is dropped, the old pages stay while new ones come, a refused `pages` keeps them)
   and its page HTML (`mac/Stickler/SheetHTML.swift`: the pages one under the other, the
   inversion in dark mode, no script of the core's) are the pattern; their tests give the
   cases.
3. **WebView2** (the Windows App SDK's control, Edge's engine; part of Windows 11) draws the
   SVG sharp at every scale. Its `NavigateToString` takes at most 2 MB, measured as UTF-16
   bytes (Microsoft Learn, "WebView2.NavigateToString"), and a whole song's SVG can be larger;
   so the page is served from memory under a fixed host (`https://sheet.stickler.invalid/`,
   `AddWebResourceRequestedFilter` and `WebResourceRequested`), without files on disk.
   `SetVirtualHostNameToFolderMapping` (the release's first idea) would need the SVG written
   to a folder first; not needed.
4. A width in the core is in CSS pixels, which are WinUI's effective pixels; WebView2 applies
   the display's scale itself.
5. `CoreWebView2.PrintToPdfAsync(path, settings)` writes a PDF of the loaded page; page size
   and margins are in inches (A4 is 8.27 × 11.69), the header and footer are off by default;
   one PDF at a time (Microsoft Learn, "CoreWebView2PrintSettings", "Printing from WebView2
   apps"). A hidden WebView2 with the A4 pages, one per printed page (`break-after: page`),
   makes the PDF, as the Mac draws its pages with WebKit. Whether the PDF's title comes from
   the page's `<title>`: unconfirmed, tried in the first task.
6. WebView2's own zoom (Ctrl+Plus/Minus, Ctrl+wheel: `IsZoomControlEnabled`) and its pinch on
   touch screens (`IsPinchZoomEnabled`) would scale the pages as a picture, not engrave them;
   both are turned off, and the app handles the keys and the wheel itself (question 1).
   Whether `IsPinchZoomEnabled` also covers a precision touchpad's pinch: unconfirmed.
7. WebView2 keeps a user data folder; next to an unpackaged app's `.exe` it would land in the
   program folder, so it is set to `%LOCALAPPDATA%\Stickler\WebView2` (development builds: the
   same). It is the browser's cache, not the reader's data, and it is locked while the app
   runs, so the core's removal (`removal.targets`: `cache`, `data`, `config`) leaves it;
   `win-package`'s uninstaller removes it after the app has quit, also when silent (checked
   2026-11-26 in `removal.py`; the first draft said the core removed it).

**Scope.**
1. **`SticklerCore`, the sheet's model** (tested on Linux and Windows, as `AppModel`):
   - decodes `pages` and `a4_pages` (pages with their SVG, size and bars, the title), `zoom`
     and `settings` replies into records, as `docs/bridge.md` shows them (the document test
     reads its example lines);
   - the note size and its percent from `settings` at start and from each zoom reply;
   - `pages` for the shown result at the sheet's width: asked again when a result arrives (a
     new song or a correction's new `sheet`), when the width changes (once it has settled for
     0.3 s), and after every zoom change; a reply a newer request has overtaken is dropped;
     the old pages stay while new ones come; a refused `pages` keeps them and shows the
     core's message as a notice;
   - the page HTML as a plain function (`SheetHtml`): the pages one under the other on the
     desk, each white with the canvas's shadow (`0 1px 3px`, the page shared with the GTK
     and Mac mockups), inverted in dark mode, no script of the core's (the
     SVG placed as markup, the core's text escaped where it is text), and the A4 document
     for the PDF with the Leipzig font as a data URL (Verovio embeds a subset; the whole font
     keeps the tempo mark right if that changes, as on the Mac).
2. **The sheet in the window** (replaces `ResultPage`'s grey desk): one WebView2 with the
   pages, scrolling vertically only; the header (title, artist · tempo · meter) as
   `win-shell` made it. Script in the page is off except the app's own (`ExecuteScriptAsync`
   for the scroll position kept across new pages); navigation away from the page is refused;
   the context menu, the developer tools, the status bar and WebView2's accelerator keys
   (except copy) are off.
3. **Note size:** View › Zoom In (Ctrl+Plus), Zoom Out (Ctrl+Minus), Actual Size (Ctrl+0)
   (W8), enabled with a result; Ctrl+mouse wheel steps the size too (question 1). The size is
   the core's setting, kept for every song and the next start.
4. **Sheet Music (PDF)…** in Export's menu (W7), first entry: the save picker with
   "<song>.pdf", then `a4_pages`, the hidden WebView2 and `PrintToPdfAsync` with A4, no
   margins, no header and footer; the "Saved" flyout with "Show in Folder" as for MusicXML.
   A failure shows the notice flyout with the reason; nothing half written stays.
5. **Accessibility:** the WebView2 reads to Narrator as one image named with the song's title
   and the page count ("Sheet music of Eye of the Tiger, 3 pages", the Mac's text), not as a
   document to browse; the zoom entries carry their keys; Tab passes the sheet by.
6. **Texts:** "Zoom In", "Zoom Out", "Actual Size", "Sheet Music (PDF)…" and the label are in
   `po/` already (the label in `mac_texts.py`, whose translator comments then name Narrator
   too); new ones, if any, go into `win_texts.py` with German and Spanish.
7. **CI and screenshots:** W6 in light and dark from the stand-in models'
   (`scripts/bridge_stand_ins.py`) result, opened as a recent song; the PDF saved through
   Export on the runner and checked (page count, A4 size, title). Windows' save dialog cannot
   be driven by a script (UI Automation left it open, keys were refused): the app's save
   dialog answers from `STICKLER_SAVE_AS` when it is set, for the screenshots only; the dialog
   itself is the MusicXML's and is checked by hand (owner, 2026-11-26).

**Not in this module:** the bar marker and a click on a bar (`win-playback`), corrections
(`win-corrections`), printing on paper (the PDF covers it), a page view of A4 sheets in the
window.

**Testing.**
- `SticklerCore` (Linux and Windows): the sheet model with a scripted core, with the Mac's
  cases: the first pages at the width and stored size; a new result and a new `sheet` ask
  again; a quick series of widths makes one request after the pause; zoom in, out and actual
  size send their commands and ask for pages at the new size; a late reply is dropped; a
  refused `pages` keeps the old pages and tells the notice. `SheetHtml`: no script, the
  inversion only in dark mode, the pages in order, the core's text escaped. Coverage ≥ 95 %.
- The app (windows runner): the PDF from a fixed reply; screenshots of W6 light and dark and
  of the View menu, for the owner to compare with the canvas.
- By hand on the owner's PC: Eye of the Tiger reads right at a narrow and a maximised window,
  Ctrl+Plus/Minus/0 and Ctrl+wheel, dark mode, the PDF opened in the browser and printed,
  Narrator's label.

**Success criteria.**
1. On the owner's PC an analysed song shows its sheet music in the window; it fills the
   window's width after a resize and scrolls vertically; the tempo mark is drawn, not a box.
2. Ctrl+Plus, Ctrl+Minus, Ctrl+0 (and Ctrl+wheel) change the note size; it is kept for the
   next song and the next start.
3. "Sheet Music (PDF)…" saves an A4 PDF with every page and the song's title; "Show in Folder"
   shows it.
4. In dark mode the page is inverted; W6's screenshots in both themes match the canvas.
5. `win.yml` green; `SticklerCore` and the app's logic types ≥ 95 %; `scripts/check.sh task`
   green; the Linux and Mac apps unchanged.

**Risks.**
- WebView2's first start takes a moment (its own processes): the desk stays grey until the
  page is there, no spinner of its own.
- Panda holds back WebView2's processes: unlikely (they are Microsoft's, signed), seen at the
  first start on the owner's PC.
- The runner draws WebView2 blank in screenshots (no GPU): the owner's look counts, as for
  Mica.

**Open questions** (all answered by the owner on 2026-11-26 with Claude's proposal: "In Stufen",
"Jetzt bauen", "WebView2").
1. **Pinch and Ctrl+wheel: in steps.** The GTK app changes the note size once the fingers rest, the Mac
   app's picture follows the fingers and the core engraves when they lift. Claude's proposal
   for Windows: Ctrl+wheel steps the size like Ctrl+Plus/Minus (Windows' usual way, Edge and
   Word do it); a touchpad's pinch arrives as Ctrl+wheel in WebView2 and does the same, in
   steps, with no picture following the fingers. A following picture as on the Mac would come
   later if the steps feel wrong.
2. **Before or after checkpoint AF: before.** Claude's proposal: build `win-sheet` now on
   `claude/win-shell` and check both together at AF, so the owner's PC sees a song as sheet
   music at the first check.
3. **The PDF's way: WebView2.** WebView2's print to PDF (assumption 5), as the release planned, or the
   core writing the PDF itself (cairo or Verovio's own PDF, then the same file on every
   system). Claude's proposal: WebView2, as planned; the core's way is a change for all apps.

**Found in a VM on 2026-11-26 and 2026-11-27 (`win-package`, after its tasks):**
- **Microsoft's Visual C++ Redistributable.** PyTorch's wheels need `msvcp140.dll` in
  System32 and do not bring it (its `torch/__init__.py` preloads it; the wheel's `torch\lib`
  has none; uv's Python brings only `vcruntime140*.dll`). On a PC without it the first setup
  failed with "server not reached". Decided (owner, 2026-11-27: "Prüfen und hinweisen"): the
  core checks before the download (`setup.prerequisite`), the consent says what is missing
  with Microsoft's link (`needs` in the `consent` state, `can_agree` false); Stickler neither
  ships nor fetches the runtime (its installer needs administrator rights; shipping the DLLs
  is for licensed Visual Studio users, unclear for a hosted runner). Whether a clean Windows 11
  has the runtime could not be confirmed from Microsoft's pages.
- **Setup's redirection guard off** (`RedirectionGuard=no`): started from Setup's last page,
  the app inherited it (Inno Setup 7.1.1's notes name the case of a Setup without
  administrator rights), and uv could not make its Python's link folder (error 448).
- **"Uninstall Stickler…"** drew the closed window once more and ended with an error; the
  uninstaller then left the program's files. The app now ends for certain.
- **The player's files before a removal.** After a song was played, "Uninstall Stickler…"
  removed the data and stopped: the player held the clicks' file in the cache open, and
  Windows does not delete an open file. The player now closes its files before "Uninstall
  Stickler…" and "Remove Downloaded Models…" ask the core (`PlaybackModel.LetGo`); the song
  stays shown and the next Play loads it again.

### Module `win-playback`

> Status: **built**, released with release 11 (2026-11-27); operated and measured in a Windows 11 VM
> (2026-11-26 and 2026-11-27), Checkpoint AK is the owner's and optional (owner, 2026-11-26:
> "Abnahme am Firmen PC muss nicht sein, das ist optional"). Built from 2026-11-26, at the owner's request to build the missing Windows
> modules from the Linux computer; the three open questions at the end answered by the owner
> with Claude's proposals (2026-11-26: "Geht klar"). The screens (W10) were approved on 2026-11-24 ("Module `win-design`", "Playback
> screens W10"), the audio library on 2026-11-26 (owner: "Ja, so"; `tasks/todo.md`, "Windows
> playback library"). Modelled on "Mac playback"; this section adds what Windows changes.
> Plan: `tasks/plan.md` ("`win-playback`"), tasks 220–227, on the branch `claude/win-playback`
> (from `claude/win-shell` with `win-sheet`), checked at checkpoint AK.

**Objective.** The Windows app plays what the GTK and Mac apps play: the song, the detected
hits as clicks, or both, while the bar marker follows; drawn as W10 draws it. A drummer hears
on their PC whether the notes are right. Nothing is decided in C# that the core decides for the
Mac app already.

**Assumptions** (from the code and the web on 2026-11-26):
1. The core's side is done by `mac-playback`: `result` sends `clicks` and `bars`; `jump`,
   `step`, `volumes`, `playable` and `settings`' `song_volume`/`hits_volume` are in
   `docs/bridge.md`. Nothing in Python changes except one new text.
2. `SticklerCore` (C#) writes these commands already (`Command.Jump`, `StepBy`, `Volumes`,
   `Playable`) and decodes `clicks`, `bars` and `sheet` (`ResultScreen`), but reads none of
   the replies, and has no playback model, no lookups and no marker.
3. **NAudio 3.3.0** (MIT; nuget.org, the repository at tag `v3.3.0`, read 2026-11-26):
   `NAudio.Core` targets `net9.0` without Windows APIs (mixing, volume, the WAV and AIFF
   readers; depends on `System.Numerics.Tensors`) and so runs in tests on Linux;
   `NAudio.Wasapi` (the output `WasapiPlayer`, `MediaFoundationReader`) is Windows only.
   `ISampleProvider.Read` takes a `Span<float>`. `WasapiPlayer` is made by
   `WasapiPlayerBuilder`; `WithDefaultDeviceStreamRouting()` (Windows follows the default
   output device) needs `BuildAsync()` and shared mode. The player calls the source's `Read`
   on its own thread; `Pause()` stops the reading. `GetPosition()` counts what the device
   rendered, not the source's position. `MediaFoundationReader`'s seek decodes forward to the
   exact frame (3.3.0's release notes: "frame-aligned seeking").
   Measured in a VM on 2026-11-27 with an MP3: 3 of 14 jumps landed the song one granule
   (12 ms) late against the clicks, until the next jump. Since then the app decodes a song
   Media Foundation reads once, from start to end, into a temporary file of float samples
   (`DecodedSamples`, deleted when the song is released) and a seek is a file position; WAV
   and AIFF are read in place as before.
4. Media Foundation on Windows 11 reads MP3, AAC/M4A, WAV, FLAC and ALAC; Ogg Vorbis only
   with the Store's extension, Opus unconfirmed, AIFF not: those play from the core's
   `playable` FLAC copy, as on the Mac (and every MP3, whose copy `playable` with `as_is` names,
   module `same-audio`, decision 5). Whether the `windows-2025` runner has Media
   Foundation: unconfirmed (its image's feature list does not name it), so no test depends
   on it.
5. The sheet's WebView2 runs the app's own scripts (`ExecuteScriptAsync`) while the page's
   are off, and the page can post a message to the app (`win-sheet` does both for
   Ctrl+wheel). `SheetHtml`'s pages are `position: relative` with the paper inside, so a
   marker placed on a page is not inverted with it in dark mode.

**Where each decision lives** (as "Mac playback"):
- **Python:** unchanged: the bars and their texts, the clicks, `jump`, `step`, `volumes`,
  `playable`.
- **`SticklerCore` (C#), lookups at 20 frames a second:** the bar sounding at the position,
  its rectangle on the pages, the bar under a click, the time as "0:06": the Mac's
  `Timeline` and `Marker`, with the Python tests' cases.
- **`SticklerAudio` (C#, new, question 1):** one mixer that reads the song and the clicks in
  one pull, so both stay on the same sample; no Windows API, tested on Linux.
- **The app:** the device (`WasapiPlayer`), Media Foundation for the song's file, the
  playback bar, the menu, the marker's and the click's scripts handed to WebView2.

**Scope.**
1. **`SticklerCore`** (Linux and Windows):
   - the replies `Seconds` (`jump`, `step`), `Gains` (`volumes`), `Playable`, and
     `song_volume`/`hits_volume` from `settings`; `Hear` (song, hits, both);
   - `Timeline` (`Index`, `Written`, `Label`, `Clock`) and `Marker` (`Locate`, `BarAt`);
   - `IPlaying` (load, play, pause, seek, position, gains, stop, and "paused by itself":
     ended or interrupted) and `PlaybackModel` (owned by `AppModel` as `Playback`): what the
     Mac's does, case by case: playing or paused, position and length, the label, the marked
     bar, Song/Hits/Both, the two volumes from `settings`; a tick every 50 ms only while
     playing; play, pause, seek, previous and next bar, go to the start, a bar click (stopped:
     it moves without playing); the end stops and play starts over; another song, Close Song,
     an export's steps, a new core or a stopped core stop the player; a correction of the
     same song keeps playing with the new bars; questions to the core go one after the other
     so quick presses add up; an overtaken `volumes` reply is dropped; a song the player
     cannot read is asked for as the plain `playable`, and every song's file as `playable` with
     `as_is` when it is shown (an MP3's copy, never the MP3); a failure is the window's notice;
   - the marker's and the click's scripts as plain functions in `SheetHtml` (`MarkScript`,
     `HitScript`, the marker's CSS), the Mac's logic: the marker on its page in the accent
     colour (alpha 0.2 light, 0.32 dark), scrolled into view above the playback bar when it
     leaves it; a click posts page and point, `Marker.BarAt` names the bar;
   - `PlaybackMenu`: the entries' titles ("Play" or "Pause"), keys and enabled state, as the
     Mac's `ControlsMenu`.
2. **`SticklerAudio`** (new project `win/SticklerAudio`, `net10.0`, `NAudio.Core` only;
   tested on Linux and Windows): `Mix`, an `ISampleProvider` over the song's and the clicks'
   sample providers (resampled to the song's rate and channels where they differ): one lock
   around read, seek and gains; a seek sets both sources to the same frame; gains apply from
   the next buffer; the clicks may be missing or shorter than the song; the end is reported
   once; the position is the frames read since the last seek plus its target.
3. **The player** (app, `Player.cs`, implements `IPlaying`): the song through
   `MediaFoundationReader` (WAV and AIFF through the managed readers), a refusal reported as
   unreadable (then the plain `playable`; the path loaded first is the one `playable` with `as_is` named); the clicks through `WaveFileReader`; `WasapiPlayer` in
   shared mode with default device routing, built once per song and disposed on stop, so
   nothing holds the device afterwards; the position is the mixer's minus the device's
   latency; a device that stops by itself pauses playback instead of losing it.
4. **The playback bar** (W10): a row under the sheet on the header's layer, shown with a
   result only: Previous Bar, Play/Pause (round, accent), Next Bar, the time, the position
   slider, the length, "Bar 2 of 110", Volume (a flyout with the Song and Detected hits
   sliders), Song · Hits · Both as three joined toggle buttons (no Community Toolkit, question
   2). In a narrow window it leaves out, in turn, "Bar n of N", then the time and the length
   (the Mac's rule). Narrator names every control ("Position" with the time and the bar as
   its value).
5. **The marker and bar clicks** in `SheetView`: the model's marked bar drawn through
   `MarkScript` when it or the pages change; a click in the page posts its point, the app
   asks `jump`. The page's own scripts stay off.
6. **The Playback menu** between View and Help (W10): Play or Pause (Space), Previous Bar
   (Left), Next Bar (Right), Go to the Start (Home), then Song, Hits and Both as radio items.
   The keys work while the sheet has the focus and never while a text field or a slider has
   it; enabled with a shown result.
7. **Texts:** "Playback" new in `win_texts.py` with German "Wiedergabe" and Spanish
   "Reproducción" (question 3); the others exist in `po/`.
8. **CI and screenshots:** `win.yml` builds and tests `SticklerAudio` on Linux and Windows
   under the coverage gate; W10 in light and dark and with the volume flyout from the
   stand-in song (`scripts/win_screens.ps1`), stopped at a fixed position. A test on the
   Windows runner plays the stand-in WAV through the real player if a sound device is there,
   and says so in the log when none is (no silent pass: the step prints which it was).

**Not in this module:** loops, slower playback, muting single drums, drum samples, Windows'
media keys and the System Media Transport Controls, remembering the position per song,
exclusive mode.

**Testing.**
- `SticklerCore` with the fake core and a fake player: the Mac's `PlaybackTests`,
  `PlaybackEdgeTests` and `TimelineTests` case by case, the marker's script and CSS as
  `MarkerTests`, the menu's titles and states; the document test reads the replies'
  examples. Coverage ≥ 95 %.
- `SticklerAudio` with generated WAV files, pulled without a device: both sources start on
  the same sample; a seek lands both on its frame; a gain of 0 leaves only the other source
  (measured in the samples); clicks shorter than the song or missing; another sample rate;
  the end once. Coverage ≥ 95 %.
- The app on the Windows runner: build, format, the screenshots, the player test of scope 8.
- By hand on the owner's PC: Eye of the Tiger with clicks by ear; Song/Hits/Both and the
  volumes without a gap; the marker in dark mode; a click inside repeats; Space, Left, Right,
  Home; the menu's radio items; an MP3, an M4A and an Ogg file; headphones unplugged;
  quitting while playing.

**Success criteria.**
1. On the owner's PC a song plays with its clicks in time with the drums (by ear); pause,
   resume, the slider, Previous and Next Bar work.
2. Song/Hits/Both and both volume sliders change what is heard without a gap; the volumes are
   the same after a restart.
3. The marker follows the sounding bar within 0.1 s in the accent colour, light and dark, and
   keeps it in view; a click on a bar inside repeat signs jumps to its next pass.
4. The Playback menu and its keys work as in scope 6; the entry says what Space does.
5. Opening another song, Close Song and quitting stop the sound at once; no sound device is
   held while nothing plays.
6. The screens match W10 in light and dark (screenshots, the owner's check).
7. `win.yml` and `scripts/check.sh task` green; `SticklerCore`, `SticklerAudio` and the app's
   logic types ≥ 95 %; the Linux and Mac apps unchanged.

**Risks.**
- The clicks drift against the song when Media Foundation's seek lands off the frame (MP3,
  AAC): it happened (2026-11-27, note 3); the song is decoded once and no seek goes through
  Media Foundation any more.
- `WasapiPlayer`'s reported latency is wrong on some device, so the marker runs early or
  late: heard and seen at the owner's check; a fixed offset would then be asked for.
- The runner has no sound device or no Media Foundation: the mixer's tests need neither.
- NAudio 3 is a new major version (3.1.0 in September 2026): pinned to 3.3.0; the fallback is
  miniaudio through an own binding, as the library note says.

**Open questions** (all answered by the owner on 2026-11-26 with Claude's proposal: "Geht klar"):
1. **Where NAudio lives: a library of its own.** `SticklerCore` has no NuGet package (decision of `win-shell`).
   Proposal: keep that, and put the mixer into a second library, `SticklerAudio`, with
   `NAudio.Core` as its only package; the app adds `NAudio.Wasapi`. The other way is to let
   `SticklerCore` take `NAudio.Core`.
2. **Song · Hits · Both without the Community Toolkit: yes.** three joined toggle buttons of
   WinUI's own, as W10 draws them. Proposal: yes, no further package.
3. **The menu's name in German and Spanish: as proposed.** "Wiedergabe" and "Reproducción" (Windows' Media
   Player says so). Proposal: these.

### Module `win-corrections`

> Status: **built**, released with release 11 (2026-11-27); operated in a Windows 11 VM, Checkpoint AL
> is the owner's and optional. Built from 2026-11-26. The screens (W11) were drawn on the Windows canvas
> and approved by the owner on 2026-11-26 with the three questions at the end answered as
> proposed ("Deine Vorschläge passen, bau die Oberfläche"); copies in `docs/design/win/`
> (`Corrections.dc.html`, `Corrections-Dark.dc.html`). Modelled on
> "Mac corrections"; this section adds what Windows changes. Plan: `tasks/plan.md`
> ("`win-corrections`"), tasks 228–232, on the branch `claude/win-playback`, checked at
> checkpoint AL.

**Objective.** The Windows app corrects what the GTK and Mac apps correct: tempo half or
double, beats per bar, the first "one", Simplify and Repeat signs, each applied at once
without running a model again, remembered per song, with "Back to Detected". A drummer on a PC
fixes a wrong beat in a second.

**Assumptions.**
1. The core's side is done by `mac-corrections` (task 190): `result` sends `controls`,
   `correcting` and `sheet`; `correct` takes one change; the exports answer `not_now` while a
   correction is written (`docs/bridge.md`). Nothing in Python changes.
2. `SticklerCore` (C#) writes `correct` already (`Command.Correct`, `Correction`), and its
   `SheetModel` asks for pages on a new `sheet`, not when a correction starts (tested).
3. Every text but four exists in `po/` and the Windows string tables (new, for Narrator and
   the tooltips of the step buttons: "One beat more", "One beat fewer", "One beat later",
   "One beat earlier", with German and Spanish in `win_texts.py`'s way) ("Corrections", "Beat", "Tempo",
   "Half", "As Detected", "Double", "Beats per bar", "First “one”", "Beats before it are a
   pickup", "Easier to Read", "Simplify", "Nearly equal bars get one pattern", "Repeat signs",
   "Equal bars are written once", "Back to Detected", "Show Corrections", "Hide Corrections";
   checked 2026-11-26).
4. WinUI's `NumberBox` shows a number only, not "Beat 2": the two steppers are a text and two
   buttons, sending the core's `_by` steps as the Mac's do.

**Where each decision lives:** Python decides everything shown and every range (as for the
Mac); C# draws the pane from `controls`, sends one change per control action, remembers whether
the pane is open, shows the ring while `correcting`.

**Scope.**
1. **`SticklerCore`** (done, task 228): `Tempo`, `CorrectionControls`; `ResultScreen.Controls`
   (none for a sheet without notes) and `.Correcting`; `AppModel.Correct`; `CorrectionsPane`
   (the controls to show, enabled, presented, the entry's words, correcting);
   `WindowView.CanExport` and `Flows.Result`: no export while a correction is written.
2. **The pane** (W11): at the window's right edge between the header and the playback bar,
   320 effective pixels, on the header's layer; the sheet narrows beside it. Its title
   "Corrections"; "Beat" as a card with Tempo (three joined toggle buttons, as Song · Hits ·
   Both), Beats per bar and First “one” (value and two step buttons, off at their ends as
   `controls` says); "Easier to Read" as a card with Simplify and Repeat signs (toggle switches
   with their second line); "Back to Detected" under them, off while nothing is corrected.
   Only with a result (not during an export's steps). Narrator names every control.
3. **Opening it:** a toggle button right of Export (tooltip "Corrections", pressed while open)
   and an entry in View (questions 1 and 2); open or closed is kept across starts in the
   app's own settings file under `%LOCALAPPDATA%\Stickler` (question 3).
4. **While a correction is written:** a small progress ring after the subtitle; the old
   sheet, title and marker stay; playback goes on; Export is off.
5. **CI and screenshots:** W11 in light and dark from the stand-in song.

**Not in this module:** as "Mac corrections" (no other tempo, no undo beyond "Back to
Detected", no single notes).

**Testing.**
- `SticklerCore` (done): the Mac's cases: decoding with and without `controls`, each kind of
  change and its line, two quick steps as two commands in order, a refusal as the notice,
  pages once per new `sheet`, the pane's logic in German too, the export rule. ≥ 95 %.
- The app: `win.yml`'s build, format and screenshots.
- By hand on the owner's PC: Eye of the Tiger at half tempo and with the first "one" moved,
  by eye and by ear while playing; Simplify off and on; Back to Detected; the corrections
  back after reopening the song; the pane still open after a restart.

**Success criteria.** As "Mac corrections" 1–4 on the owner's PC with the Windows controls;
5. the screens match W11 in light and dark; 6. `win.yml` and `scripts/check.sh task` green,
`SticklerCore` and the app's logic types ≥ 95 %, the other apps unchanged.

**Open questions** (all answered by the owner on 2026-11-26 with Claude's proposal):
1. **The View entry: the check mark.** one entry "Corrections" with a check mark while the pane is open, as
   Windows shows panes (File Explorer's View › Details pane), or the Mac's two wordings "Show
   Corrections" / "Hide Corrections". Proposal: the check mark.
2. **The key: Ctrl+Shift+C.** Windows has no usual key for such a pane. Proposal: Ctrl+Shift+C.
3. **Where "open or closed" is kept: `window.json`.** The core's settings have no such field (the Mac keeps
   it in macOS's own preferences). Proposal: a small `window.json` beside the core's data,
   written by the app; the other way is a new field in the core's settings, for every app.
   **Changed 2026-12-11 (task 332, B3, owner-approved survey):** the second way. `settings.json` has
   `corrections_shown`, the bridge sets it with `set_corrections_shown`, and `window.json` and its
   `WindowSettings` class are gone.
### Module `win-package`

> Status: **built**, released with release 11 (2026-11-27: the installer from the release job installed,
> used and uninstalled in a Windows 11 VM; Checkpoint AJ is the owner's and optional). Approved by the owner on 2026-11-26 ("Ja, alle so": the six proposals at the end
> taken, question 5 changed: the desktop icon comes along). Written in a session of its own
> while `win-sheet` is built on `claude/win-shell` (owner, 2026-11-26: "Ja, so"); built on the
> branch `claude/win-package` (CI runs on `claude/win-*`), merged with the other Windows modules at the end of
> release 11. Plan: `tasks/plan.md` ("`win-package`"), tasks 210–219 (195–209 are taken by
> `mac-site` and `win-sheet`). Modelled on `mac-package`, from `win-spike`'s
> installer, launcher and findings (branch `claude/win-spike`, kept as the reference until this
> module is done). Facts checked on the web on 2026-11-26 (sources at the end).

**Objective.** A drummer downloads `Stickler-11-setup.exe` from the release, installs it
without administrator rights (past SmartScreen with the guide), finds Stickler in the Start
menu, agrees to the models' download and gets sheet music for a song: no terminal, no `uv` of
their own, no checkout. Stickler leaves the same way it does on the other systems: "Uninstall
Stickler…" in the app and the uninstall from Settings › Apps both ask release 10's question, and
nothing stays but what the user chose to keep. `win-shell`'s search for a checkout and `uv` is
then a development build's only.

**Assumptions** (from the code, the spike and the web on 2026-11-26):
1. The core knows the installed Windows app (`STICKLER_PACKAGED=windows`, module `win-core`):
   its folders under `%LOCALAPPDATA%\Stickler\{data,cache,config}`, the adapters' sources
   found below the shipped Python (`python\share\stickler\adapters`, no
   `STICKLER_ADAPTER_SOURCES` needed: `win-spike`, question 1), uv's Python and cache in
   Stickler's folders and `UV_SYSTEM_CERTS=1` from `paths.packaged_env` (task 181). The saved
   analyses are in `cache\results`; recent songs and corrections in `data`, the settings in
   `config`.
2. **The spike's installer worked** on the runner and on the owner's PC (98 MB, the whole
   Python unpruned, no app): per user under `%LOCALAPPDATA%\Programs\Stickler`, an entry in
   Settings › Apps and the Start menu, the uninstaller removed the program and left the data.
   Its Python was fetched by `uv` at build time and not pinned by SHA-256 there.
3. **One version of `uv` and Python in every package:** the AppImage and the Mac app pin uv
   0.13.9 and python-build-standalone 20261110 (CPython 3.14.10); `tests/test_mac_bundle.py`
   keeps uv's version equal. The Windows assets of the same releases are
   `uv-x86_64-pc-windows-msvc.zip` (its `.sha256` published next to it; the spike's digest
   `edd61f7f…1beb`) and `cpython-3.14.10+20261110-x86_64-pc-windows-msvc-install_only_stripped.tar.gz`
   (python-build-standalone publishes a `SHA256SUMS` file with every release; its lines match
   GitHub's asset digests, checked on the 20261124 release). Newer ones exist (uv 0.13.10 of
   2026-11-24, python-build-standalone 20261124 with 3.14.10 too); they are moved to in all
   packages at once, not here.
4. **Inno Setup 7.1.1** (2026-10-28) is the recommended version (jrsoftware.org; 7.2.0 is a
   preview, 6.7.4 still offered). The runner has 6.7.1 from Chocolatey, which has no 7.x;
   winget's `JRSoftware.InnoSetup.7` points to the GitHub release `is-7_1_1`,
   `innosetup-7.1.1-x64.exe`, SHA-256 `8a5a6711…b3f0` (GitHub's digest the same). From the
   documentation and the source (`issrc`, read 2026-11-26):
   - `PrivilegesRequired=lowest` always installs per user; `{autopf}` is then
     `%LOCALAPPDATA%\Programs`. `SetupArchitecture=x64` (new in 7) builds a 64-bit Setup.
   - `MinVersion=10.0.22000` refuses every Windows 10 (all below build 22000; Windows 11 is
     10.0 with build 22000 and up, 25H2 is 26200). The check runs before any script; its
     message `WindowsVersionNotSupported` ("This program does not support the version of
     Windows your computer is running.") can be replaced per language in `[Messages]`. A failed
     `ArchitecturesAllowed` shows the same message, so one text can name both.
   - The uninstaller runs `[Code]`: `InitializeUninstall` (False aborts with nothing
     removed), `CurUninstallStepChanged` with `usUninstall` (before the files go) and
     `usPostUninstall`, and `UninstallSilent()`. `TaskDialogMsgBox` has no checkbox; a question
     with a box needs `CreateCustomForm` with a `TNewCheckBox`, which the documentation does
     not forbid in the uninstaller but no example shows (tried in the first task).
   - The uninstaller speaks the language chosen at the install; the language follows
     Windows' display language (`LanguageDetectionMethod=uilanguage`, the default). German and
     Spanish are official translations.
   - Signing: `SignTool` signs Setup and the uninstaller during the compile; a Setup signed
     only afterwards leaves its uninstaller unsigned (7.1.1's notes).
5. **ffmpeg and ffprobe: built from source, as the Mac app's** (Task 333, 2026-12-11; the spike
   used gyan.dev's essentials build 9.1, static, GPLv3, 110 MB for each program). The Mac's
   source pin (ffmpeg 9.0.2, SHA-256 in `scripts/pins.env`) and configure flags
   (`scripts/ffmpeg_flags.sh`: audio only, `--disable-autodetect`, no `--enable-gpl`, so LGPL
   2.1 or later) are shared; `scripts/win_ffmpeg.sh` cross-compiles them with mingw-w64 on
   Ubuntu (`--target-os=mingw32`, `-static`), checks that the programs import only Windows' own
   DLLs, and `scripts/win_bundle.sh` takes the folder. The licence text and the configure line
   with the source's address go into `core\licenses\ffmpeg`. MSYS2 on the Windows runner would
   have been the fallback; cross-compiling worked.
6. **Panda Adaptive Defense on the owner's PC** holds back each new unsigned program on its
   first start: the installer's helper and the environment's launcher for about half an hour,
   the uninstaller `unins000.exe` between 2 h 10 min and 20 h (`win-spike`, question 5). Every
   release brings a new `Stickler.exe` and a new uninstaller (new hashes), so each release
   meets that wait again on such a PC until it is signed. What a PC with Defender, SmartScreen
   and Smart App Control does is still unseen (no such PC; `win-spike`, decision 1).
7. **The app's folder:** `win-shell` builds an unpackaged, self-contained WinUI 3 app (the .NET
   runtime and the Windows App SDK next to `Stickler.exe`). Published on this PC
   (2026-11-26, `dotnet publish -c Release`): 233 MB in 434 files, 94 MB zipped; 41 MB of it
   are `onnxruntime.dll` and `DirectML.dll` (the Windows App SDK's machine learning, unused by
   Stickler) and 88 folders of the SDK's own translations. With the spike's core (98 MB as an
   installer) the setup would be about 170 MB before trimming. WebView2's user data goes to `%LOCALAPPDATA%\Stickler\WebView2`
   (`win-sheet`, assumption 7), which `removal.targets` does not name (scope 6).
8. The texts the uninstall asks with are in `po/` already, in English, German and Spanish
   (`po/LINGUAS`): "Uninstall Stickler?", "Also remove my settings, recent songs and
   corrections", "Uninstall", the size text of `uninstall_sizes`.

**Scope.**
1. **The installed folder** (`%LOCALAPPDATA%\Programs\Stickler\`, as the spike):
   - `Stickler.exe` with the app's self-contained runtime (`dotnet build` of `win-shell`'s
     project, Release, x64: `dotnet publish` leaves out the unpackaged app's `.pri` and compiled XAML, found 2026-11-26), `Stickler.ico`;
   - `core\bin\uv.exe`, `core\bin\ffmpeg.exe`, `core\bin\ffprobe.exe`, each pinned by version
     and SHA-256 at build time;
   - `core\python\`: python-build-standalone's CPython (assumption 3, pinned by SHA-256) with
     the core's wheels from `uv.lock` (`--require-hashes --only-binary :all:`) and the core
     itself installed, not editable; pruned as `scripts/mac_bundle_tools.py prune` prunes the
     Mac's (tests, `idlelib`, `tkinter`, `ensurepip`, headers, pip, the entry-point `.exe`
     files that hold the build's paths); the `.mo` files built from `po/` and the Leipzig
     font as on the Mac;
   - `core\python\share\stickler\adapters\`: the adapters' sources with their locks (every
     tracked file of `adapters/`, as in the other packages; the app uses ADTOF, Beat This! and
     Demucs), never environments or weights;
   - `core\licenses\`: Stickler's, uv's, ffmpeg's, the music font's, Python's and the wheels'
     licences, those of the libraries linked into Python (OpenSSL, libffi, SQLite, …), and those
     of the app's runtimes (.NET, the Windows App SDK and what it pulls in, the Windows SDK's
     projection, WebView2's loader: each NuGet package `Stickler.deps.json` names, a link where
     the package has only a link); Help › Licences opens the folder (until now the
     repository's licence page).
2. **The installed core** (`win/SticklerCore/CoreLaunch.cs`, "where the core is"): the app
   starts `core\python\python.exe -m stickler_app.bridge` from its own folder, with
   `STICKLER_PACKAGED=windows`, `LANGUAGE`, `PYTHONUTF8=1` and a `PATH` that starts with
   `core\bin`, without `PYTHONPATH` and `PYTHONHOME`; isolated (`-I -X utf8`, since 2026-12-07),
   so packages the user installed for themself never come before Stickler's. Before each start it looks for the
   Python, `uv`, ffmpeg, ffprobe and the adapters' folder; with one missing the core is not
   started and "Stickler Stopped Unexpectedly" names it (as the Mac app). Without a `core`
   folder next to it, a development build reads `STICKLER_CHECKOUT` and searches for a
   checkout and `uv` as before; the build the installer ships (`-p:SticklerInstalled=true`)
   never does and says that it is incomplete and asks for a reinstall. (Changed while
   building, 2026-11-26: the proposal was "only a Debug build", but `win.yml`'s screenshots,
   its app zip and the builds on the owner's PC are Release builds over the checkout.)
3. **The installer**, `win/installer/Stickler.iss` (Inno Setup 7.1.1, installed on the runner
   from its GitHub release and checked against its SHA-256; a 64-bit Setup):
   - per user only (`PrivilegesRequired=lowest`, no switch to all users), into
     `{autopf}\Stickler` = `%LOCALAPPDATA%\Programs\Stickler`, without asking for a folder;
   - a new `AppId` (not the spike's), `AppName=Stickler`, the release's number as its version
     (from `pyproject.toml`), publisher and links (question 1), the icon for the setup, the
     Start menu entry and Settings › Apps (`UninstallDisplayIcon`);
   - x64 Windows 11 only (`MinVersion=10.0.22000`, `ArchitecturesAllowed=x64os`): on
     Windows 10 and on ARM64 (question 4) it stops before anything is written, with Inno's
     `WindowsVersionNotSupported` replaced in each language by "Stickler needs Windows 11 on a
     PC with an Intel or AMD processor (x64)." (from `po/`, `win_texts.py`);
   - English, German or Spanish after Windows' display language, without a language question;
     the uninstaller keeps the language of the install;
   - pages: none but "Ready to install", the progress and "Finished" with "Start Stickler"
     ticked; no licence page (GPL asks for no acceptance);
   - one Start menu entry "Stickler" and a desktop icon, both made without asking (owner,
     question 5) and removed by the uninstaller; the entry in Settings › Apps with name,
     publisher, version and icon;
   - a running Stickler is closed first (Inno's `AppMutex`, a named mutex the app holds; Inno
     asks the user to close it); an update installs over the old version and removes the old
     `core\` first, so no file of an older release stays;
   - the uninstaller removes the whole program folder (`[UninstallDelete]`: Python writes
     `__pycache__` there, as in the spike).
4. **The uninstall from Settings › Apps asks release 10's question** (owner, 2026-11-26), in
   the language of the install, before anything is removed, as **two plain questions**
   (changed while building, 2026-11-26: Inno's uninstaller always asks its own Yes/No question
   after `InitializeUninstall` unless it runs silently, `Setup.Uninstall.pas` of 7.1.1, so a
   form of our own would have been a second dialog before it). Inno's question gets Stickler's
   text ("Uninstall Stickler?" and what goes; No cancels and removes nothing); then "Also remove
   your settings, recent songs and corrections?", **No** by default. The texts come from `po/`
   through `scripts/winstrings.py` into `win/installer/Messages.iss` (Inno's
   `ConfirmUninstall` and Stickler's custom messages). What the first question names:
   "Uninstall Stickler?", what goes (the program, the models with their programs and
   downloads, the saved analyses; "Your songs and exports stay."), the box "Also remove my
   settings, recent songs and corrections" off, "Uninstall" and "Cancel". Cancel removes
   nothing. On "Uninstall" the uninstaller first runs the installed core's own removal
   (`python -m stickler_app.uninstall`, a small entry point over `uninstall.plan` and
   `uninstall.remove`, with `--everything` when the box is ticked: the same folders as the
   app's, kept settings forget the consent to download), then removes the program. A file in use
   keeps nothing else from going; what is left is then named by its folders, with "No" never the
   one that also holds the settings and corrections (2026-12-07). A silent
   uninstall (`/SILENT`, `/VERYSILENT`) asks nothing and removes only the program, as the app's
   own "Uninstall Stickler…" starts it after removing the data itself; it first waits up to
   20 s for the app to end (the app's mutex), since Inno would otherwise stop at once while the
   app still runs.
5. **"Uninstall Stickler…" in the app** (File menu, below "Remove Downloaded Models…", only in
   an installed build; release 10, scope B1): the sizes from `uninstall_sizes`, the same
   ContentDialog as "Remove Downloaded Models…" with the box off, then `uninstall` (the core
   removes Stickler's folders and replies once they are gone; until then a dialog says
   "Removing Stickler's data…", and neither it nor the window can be closed), the core stopped, the
   uninstaller started silently (`unins000.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART`,
   which waits for the app to end), and the app ends. If Windows refuses to start the
   uninstaller (Panda, assumption 6), the app says that Stickler's data is removed and that the
   program can be removed later under Settings › Apps, then ends (the Mac's text for a
   translocated app, worded for Windows, in `win_texts.py`).
6. **WebView2's folder and the empty `%LOCALAPPDATA%\Stickler`** (changed while building,
   2026-11-26): the running app holds `WebView2` open (WebView2 locks its files), so the
   core's lists, which "Remove Downloaded Models…" also uses while the app runs, do not name
   it; `removal.targets` stays as it is on every system. The uninstaller removes
   `%LOCALAPPDATA%\Stickler\WebView2` after the program, when the app has ended (it is the
   program's browser cache, so a silent uninstall removes it too), and then
   `%LOCALAPPDATA%\Stickler` itself if it is empty. Files no Stickler wrote stay (the spike's
   `spike-log.txt` and `spike-out` on the owner's PC: removed by hand).
7. **The `.ico`:** `scripts/win_icon.py` makes `win/Stickler/Stickler.ico` (16, 20, 24, 32,
   40, 48, 64 and 256 pixels, PNG inside) from the GTK icon's SVG with `rsvg-convert`; the
   file is committed, as the Mac's icon is. The app's `.exe`, its window, the installer, the
   Start menu and Settings › Apps show it.
8. **The build and the release:** `scripts/win_bundle.sh` assembles the folder (each download
   checked against its SHA-256 before use) and runs `ISCC`. `release.yml` gets a `windows` job
   on `windows-2025`: build, bundle, installer, then a start test (scope "Testing"), and
   `Stickler-<version>-setup.exe` goes to the release with the other packages; a manual run
   gives it as an artifact to try (as the Mac's image). `win.yml` stays the check of every
   push and keeps its app zip for development.
9. **The guide** `docs/install-windows.md` and the README's install section: download, the
   browser's and SmartScreen's warnings ("More info" → "Run anyway"), a company PC whose
   antivirus holds a new program back for a while, the first start, updating, removing
   (question 3 for pictures).
10. **The website:** a Windows card in "Download Stickler" ("Windows 11 · x64", the setup's
    size filled in by `scripts/site_release.py` as the others), `install-windows.html` in
    English and German, the uninstall line in "Remove Stickler", "Windows" where the page
    today says only Linux and the Mac.
11. **SignPath:** the application text for the owner (`docs/signpath-application.md`) and the
    code signing policy page the foundation asks for (question 6). Signing itself starts once
    the foundation approves; it is not part of this module.

**Not in this module:** signing (SignPath's approval first), winget, Scoop, the Microsoft
Store, `.msi`, an installer for all users, updates from inside the app (a new release is a new
download, as on the Mac), ARM64, CUDA.

**Testing.**
- Python: `uninstall.plan` for Windows (kept settings without consent); `python -m stickler_app.uninstall` with and
  without `--everything`, outside an installed app a refusal that removes nothing.
- C# (`SticklerCore`, Linux and Windows): the installed core's command line and environment
  from a made-up install folder; each missing part named; a Release build never reads
  `STICKLER_CHECKOUT`; the uninstall flow with a fake core and a fake launcher (sizes →
  question → `uninstall` → uninstaller started → end; Cancel sends nothing; a refused start
  tells the text).
- The installer's texts: a test that the uninstaller's and the Windows 10 message's texts are
  in `po/` in every language and match the script's generated messages.
- CI (`release.yml`, the `windows` job): every download checked against its SHA-256; the
  installer installs silently for the runner's user; files, Start menu entry and the
  Settings › Apps key (name, version, publisher, icon) are there; the installed core answers
  `hello` and engraves the test groove with the network refused (no models); the installed
  `Stickler.exe` starts and shows its window (a screenshot); a silent uninstall removes the
  program and the key and leaves `%LOCALAPPDATA%\Stickler`; the core's removal as the
  uninstaller runs it empties the folders. The Windows 10 refusal on a runner below build
  22000 (`windows-2022`, Windows Server 2022, build 20348) if GitHub still offers that image.
- By hand on the owner's PC: the success criteria below, the uninstaller's question in German.

**Success criteria.**
1. On the owner's PC the installer from a manual `release.yml` run (downloaded with the
   browser) installs without administrator rights, Stickler starts from the Start menu, sets
   up the models after the consent and turns a song into sheet music, with no checkout and no
   `uv` of the user's in use.
2. Settings › Apps lists "Stickler" with its icon, version 11 and publisher; its uninstall asks
   the question in German, removes the program, the models and the analyses, with the box
   ticked the settings, recent songs and corrections too, and with Cancel nothing.
3. "Uninstall Stickler…" in the app does the same and leaves nothing but what the user chose
   to keep (checked with `dir %LOCALAPPDATA%\Stickler` and Settings › Apps).
4. On Windows 10 the installer refuses with its message and writes nothing (runner or by
   reading the script, if no image below build 22000 is offered).
5. `release.yml` attaches `Stickler-11-setup.exe`; the website offers it with the guide in
   English and German; `docs/install-windows.md` is written.
6. `win.yml`, `check.yml` and `mac.yml` green; coverage as CONSTRAINTS.md; the Linux and Mac
   packages unchanged but for the removal's list on Windows.

**Risks.**
- Panda holds back `Stickler.exe` and the uninstaller of every new release (assumption 6):
  the owner's checks wait for its release, as in the spike; signing is what spares it.
- A PC with Defender and SmartScreen is not tried: the guide's SmartScreen steps follow
  Microsoft's documentation, not our own check.
- The installer's size, about 170 MB untrimmed (assumption 7): the first task tries to leave
  out the SDK's machine-learning DLLs and its translations other than English, German and
  Spanish by a supported setting (`SatelliteResourceLanguages` and the SDK's own switches);
  if there is none, they stay rather than being deleted by hand after the build.
- **Found while building (2026-11-26): the Windows App SDK's runtime is not open source.** The
  self-contained app carries Microsoft's Windows App SDK and the Windows ML runtime it pulls in
  under the "Microsoft Software License Terms" (redistributable, not OSI), and the Windows
  SDK's projection under the Windows SDK's licence. SignPath's terms ask for no proprietary
  components; whether a platform runtime counts is not stated (question 6,
  `docs/signpath-application.md`). The release's decision for WinUI 3 (2026-11-24) stands; the
  ways out are the owner's: ask SignPath first, ship the app framework-dependent (Microsoft's
  own runtime installer then brings the SDK), or drop the ML runtime by the SDK's component
  packages.
  **Decided (owner, 2026-12-11): framework-dependent, then apply.** SignPath offers no channel
  for questions before an application ("we generally don't discuss policy"), so the case is made
  clean first: from release 19 the app uses the Windows App SDK framework-dependent, the
  installer ships no Microsoft runtime (the Windows ML runtime goes with it), and the Windows
  App Runtime comes from Microsoft at install time. .NET stays self-contained (MIT). The
  application to SignPath follows with release 19 (Task 336, then Task 337); if SignPath
  refuses, a Certum open-source certificate (49 EUR, cloud) is the fallback. Azure Artifact
  Signing is not open to individuals outside the US and Canada (read 2026-12-11). Signing does
  not lift SmartScreen's warning at once: reputation builds over downloads, also with EV
  (Microsoft Learn, "SmartScreen reputation", read 2026-12-11).

  **How (Task 336, owner's yes 2026-12-11 after the trade-offs below; Microsoft Learn's
  Windows App SDK deployment pages read 2026-12-11):**
  1. `win/Stickler/Stickler.csproj`: `WindowsAppSDKSelfContained` false, `SelfContained` and
     `WindowsPackageType=None` stay; the Bootstrapper's auto-initializer (on by default for an
     unpackaged app) with `WindowsAppSDKBootstrapAutoInitializeOptions_OnNoMatch_ShowUI`, so an
     app started without the runtime says so instead of failing silently. `Microsoft.WindowsAppSDK`
     2.7.0 to 2.7.2, the newest stable (2026-12-08).
  2. The installer brings the runtime, it does not ship it (Microsoft's installer inside ours
     would again put proprietary code into the signed package): a `[Code]` step finds whether
     the Windows App Runtime 2.7 (x64) is registered for the user; if not, it downloads
     `https://aka.ms/windowsappsdk/2.7/2.7.2/windowsappruntimeinstall-x64.exe` with Inno's
     download page, checks it against the pinned SHA-256
     `868f590fb7c3d714f00de4131b2c2b7108147fe3f52e4c6cb00a343918305f4f` (125,485,368 bytes;
     Microsoft publishes none, ours computed twice on 2026-12-11) and its Authenticode signature
     (valid, signer Microsoft Corporation), and runs it with `--quiet` as the user. Without
     admin rights it installs for that user only. A failure stops the installation with the
     reason and Microsoft's download page; silent installs take the same step.
  3. The uninstaller leaves the runtime: other apps share it (Microsoft's guidance).
  4. `scripts/win_bundle.sh`: the Windows App SDK's and the Windows ML runtime's files and
     licences leave the folder; its required-file check and the licence collection follow; the
     sizes are printed as before.
  5. The release job's test installs on the runner as it is, so the installer's runtime step
     runs there when the runner lacks the runtime (recorded either way), then starts the app
     and removes it. `win.yml` gets the runtime where its tests start the app.
  6. `docs/install-windows.md`, the website's Windows guide (English, German) and the
     requirements name the runtime step (Microsoft's 125 MB download, internet needed);
     `docs/signpath-application.md` loses the runtime rows and the open question.
  **The trade-offs, accepted:** a PC without the runtime downloads Microsoft's 125 MB installer
  during setup, so the whole download grows rather than shrinks; setup needs internet, as
  the models do anyway. **Open until checked on real Windows:** what the runtime installer
  does for a standard user without admin rights (the docs are indirect), and whether the
  unused Windows ML runtime leaves the folder.
- **No supported switch trims the app** (assumption 7, tried 2026-11-26):
  `SatelliteResourceLanguages` leaves the SDK's 88 translation folders, and the ML runtime has
  no opt-out but the component packages; both stay. The core's Python is pruned (128 to 87 MB);
  ffmpeg's and ffprobe's static builds are 106 MB each before compression.
- Paths below `%LOCALAPPDATA%\Programs\Stickler\core\python\Lib\site-packages` are longer
  than in the spike (`core\` and `Programs\Stickler` in front); measured on the runner with
  `LongPathsEnabled=0` and a 50-character profile name, as the spike did.

**Found by the fresh-context review of 2026-12-07 (task 219), fixed for the next release:**
- **No Stickler up to release 15 held the mutex** the installer and the uninstaller look for: it was
  a static member nothing read, and .NET makes such a one only when it is read. An uninstall beside
  a running Stickler did not ask to close it, and the silent one did not wait for the app to end.
  The app now makes it when it starts; the release job checks it and an uninstall beside the
  running app.
- The installed core took a user's own Python packages before its own (scope 2); one file in use
  stopped the removal of all the rest, and the uninstaller then named the folder with the kept
  settings as the one to delete (scope 4); the window could be used while the data was removed, so
  a command could write the settings again (scope 5).
- The licences of the music font and of the libraries in Python were not shipped, and a missing
  licence of the app's runtimes would not have stopped the build (scope 1).
- The guides and the website said that a signature "is applied for" (it is not), that nothing else
  is needed (Microsoft's Visual C++ Redistributable may be) and that Stickler goes online once (it
  also looks for updates).
- **Left as it is:** `XDG_*` variables set on Windows move the core's folders, but not where the
  installer looks for the settings: rare, and nothing is lost. The uninstaller's two questions run
  in no workflow (a silent run asks nothing); they are checked by hand.

**Decided (owner, 2026-11-26: "Ja, alle so"; question 5 changed afterwards: "Doch, Icon direkt
mitnehmen")**, the questions as they were asked, with Claude's proposals:
1. **Publisher in Settings › Apps and in the installer.** The spike showed "Stickler".
   Proposal: "Stickler" again, with the website as its link; no person's name. (Once signed
   through SignPath, Windows' own prompts show the certificate's publisher, "SignPath
   Foundation"; Settings › Apps keeps the installer's name.)
2. **One `uv` and Python for all packages:** the Windows installer pins the same uv 0.13.9 and
   python-build-standalone 20261110 as the AppImage and the Mac app (both ran on the owner's PC
   in the spike). Proposal: so; moving all packages to uv 0.13.10 and 20261124 is a task of its
   own after release 11, not mixed into this module.
3. **SmartScreen pictures in the guide.** No PC here shows SmartScreen (Panda instead).
   Proposal: as for the Mac, the steps in words and a link to Microsoft's own page about the
   warning; pictures later, if someone with a Defender PC sends them.
4. **ARM64 Windows 11:** Windows 11 on ARM runs x64 programs emulated, but torch's and the
   models' wheels are untested there. Proposal: refuse ARM64 with a message, as Windows 10.
5. **Desktop icon:** proposed none, the Start menu entry only. **Changed by the owner:** the
   desktop icon is made too, without a question in the installer (Claude's reading of "direkt
   mitnehmen"); "Start Stickler" stays ticked on the last page.
6. **SignPath** (signpath.org/terms, read 2026-11-26): every shipped component under an
   OSI licence without proprietary parts (unsigned upstream programs such as ffmpeg may be
   bundled); the project already released in the form to be signed; an uninstall provided; a
   "Code signing policy" on the home and download pages with the line "Free code signing
   provided by SignPath.io, certificate by SignPath Foundation", the team's roles (authors,
   reviewers, approvers: today the owner alone) and the privacy statement (the site's privacy
   page says Stickler sends nothing); MFA on GitHub and SignPath; each release approved by hand;
   builds only on GitHub's own runners (`signpath/github-action-submit-signing-request`). The
   form is at signpath.org/apply; how long approval takes is not published. The model weights
   (non-commercial) are not shipped, so they do not count. Proposal: Claude writes the
   application text (`docs/signpath-application.md`) and the policy section now; the section
   goes online with release 11, and the owner submits the form after release 11 is out (it
   must be released first). How Inno's uninstaller is signed through SignPath (no official
   guide; other projects call SignPath from `SignTool` during the compile) is worked out once
   approved.

Sources (read 2026-11-26): jrsoftware.org (download page, "What's new" for 7.x, the help
topics `PrivilegesRequired`, `MinVersion`, `ArchitecturesAllowed`, `SignTool`,
`SignedUninstaller`, `[Messages]`, Pascal scripting event functions, `UninstallSilent`), the
`issrc` source (`Setup.MainFunc.pas`, `Default.isl`, `Files/Languages`); winget's manifest
`JRSoftware.InnoSetup.7`; GitHub `actions/runner-images` (Windows 2025, image 20261116.335.1);
GitHub releases of `astral-sh/uv` (0.13.9, 0.13.10) and `astral-sh/python-build-standalone`
(20261110, 20261124, `SHA256SUMS`); gyan.dev's builds page and `.sha256`, `GyanD/codexffmpeg`,
`BtbN/FFmpeg-Builds` (README on retention); ffmpeg.org's download page; signpath.org (terms,
apply) and docs.signpath.io (trusted build systems, GitHub); Microsoft Learn (operating system
version, Windows 11 release information, KNOWNFOLDERID). Measured here: the app's published
folder (2026-11-26).

## French (module `french`, release 12)

> Status: **built**, released with release 12 (2026-12-01; tasks 233–237 done, the owner's check
> on 2026-11-28; criterion 4 is checked on the release job's packages). Approved by the owner on
> 2026-11-28 ("Danach kümmere dich bitte um französisch";
> the three decisions below chosen by the owner the same day). Plan: `tasks/plan.md` ("French"),
> tasks 233–237. Replaces the todo "French as a fourth language".

**Objective.** A drummer whose computer is set to French gets Stickler in French on Linux, the
Mac and Windows, as German and Spanish speakers do.

**Decisions (owner, 2026-11-28).**
1. **The apps only**: the GTK app, the Mac app, the Windows app with its installer, and the
   core's texts they show. The website stays in English and German (as for Spanish: "the site
   may follow if people ask"); only its sentence that lists the app's languages changes.
2. **Standard French** (`fr`, words as in France), understood in Belgium, Switzerland, Canada
   and Africa, as Apple's and Microsoft's French is. No `fr_CA`.
3. **"vous"**, as macOS, Windows and GNOME address the user in French; German and Spanish keep
   "du" and "tú".

**Scope.**
1. **`po/fr.po`** with every text of `po/stickler.pot` translated, `fr` added to `po/LINGUAS`.
   Plural rule `nplurals=2; plural=(n > 1);` (French treats 0 as singular: "0 page").
   Typography: a no-break space (U+00A0) before ":", a narrow no-break space (U+202F) before
   ";", "!" and "?" and inside « », the typographic apostrophe ’; quoted names in « » where
   English has “ ”; "…" stays. Drum words as French drummers use them: batterie, grosse caisse,
   caisse claire, charleston, tom (basse, alto, aigu), cymbale crash, cymbale ride; partition
   (sheet music), mesure (bar), temps (beat), clic (click track). The sheet's "Drumset" stays
   English, as in every language. Menus and buttons use the words the system uses in French
   (Fichier, Affichage, Aide, Quitter, Annuler, Enregistrer, as Windows says them).
2. **The plural rule in every app.** `scripts/xcstrings.py` and `scripts/winstrings.py` accept
   `n > 1` besides `n != 1` (both have two forms, `one`/`other`; the String Catalog applies
   French's CLDR rule itself). The Windows app's `Strings.Plural` picks `one` for 0 and 1 in
   French, for 1 elsewhere. Any other rule still stops the scripts.
3. **The packages carry the French catalogue**: the `.deb` and `.rpm` (`packaging/nfpm.yaml`
   lists each `.mo`), the Flatpak, the AppImage, the Mac bundle and the Windows layout (these
   four take every `po/*.po` already). The installer gets Inno Setup's own `French.isl` and the
   French lines of `win/installer/Messages.iss`, in "vous".
4. **Texts that name the languages**: the website's "In three languages" becomes four (English
   and German page), the README's feature list and project tree, the MetaInfo's next release
   notes; `docs/mac-development.md` where it lists the languages to try.
5. **Tests**: every place that lists the languages takes `fr` (the catalogue complete, its
   placeholders kept, the GTK window's pages within 360 px in French, the Mac's and Windows'
   string tables, the Mac bundle's `.mo` files); a test that the French plural picks the
   singular for 0 and 1 in the Windows tables.

**Checks.** A fresh-context review of `po/fr.po` (a subagent that sees the catalogue, the
glossary above and the English texts' comments, not this conversation's translation) for
wrong meaning, register ("vous" throughout), typography and consistent drum words; its findings
checked before any is applied. The GTK app looked at in French at 360 px and at full size
(`STICKLER_DEMO_LANGUAGE=fr scripts/gtk.sh demo <song> --stills <dir> --no-gif`). The Mac and
Windows workflows take their screenshots in English only; there French is checked by the
tests (the Mac's playback bar measured in French, every table complete), and the windows are
seen in French by the owner at the check. A check by a French speaker
is welcome but not required for the release (Spanish was released unchecked too); it is noted
in the release notes' wording as for Spanish.

**Boundaries.**
- **Always:** `po/` stays the one place to translate; `scripts/i18n.sh` regenerates the Mac's and
  Windows' tables; every French text in "vous".
- **Ask first:** French on the website; another French variant; changing an English text to make
  the French one fit.
- **Never:** machine translation services (the texts do not leave this computer); a French text
  the tests have not seen in every app.

**Success criteria.**
1. With the system's language set to French, the GTK app, the Mac app and the Windows app show
   every one of their texts in French, the core's messages included; with any other language
   they are unchanged.
2. `po/fr.po` is complete, without fuzzy entries, its placeholders kept, plural forms right for
   0, 1 and 2.
3. No page of the GTK window is wider than 360 px in French; the Mac's playback bar fits in
   French; the owner sees no cut-off French text on the Mac and Windows.
4. Every package of release 12 carries the French catalogue; the installer speaks French on a
   French Windows.
5. `scripts/check.sh task` green; the `mac` and `win` workflows green.

## Check for updates (module `updates`, release 12)

> Status: **built**, released with release 12 (tasks 242–249 done, the owner's check passed on
> Linux on 2026-11-28 and on the Mac and Windows on 2026-12-02). Approved by the owner on
> 2026-11-28 ("Nach Updates suchen kommt jetzt"; a menu
> entry plus an option to check at start, off by default; a hint per package, the app downloads
> nothing itself). Plan: `tasks/plan.md` ("Check for updates"), tasks 242–248. Replaces the todo
> "Look for a new release, on request only".

**Objective.** Someone who installed Stickler learns that a newer release exists and how to get
it for the way they installed it, without Stickler ever going online unasked.

**Decisions (owner, 2026-11-28).**
1. **A menu entry "Check for Updates…"** in every app; one request when it is clicked.
2. **An option "Check at every start"**, off by default. It sits as a switch in the dialog the
   menu entry opens (the place where its meaning is plain), and is stored with the settings.
   Off, Stickler makes no request but the one the click asks for.
3. **A hint per package**, no download or install by the app: the release page opens in the
   browser, and the dialog names the file to take and what to do with it.

**Scope.**
1. **The check, in the core** (`stickler_app/updates.py`, no GTK): one `GET
   https://api.github.com/repos/niklastshiang/stickler/releases/latest` with `User-Agent:
   Stickler/<version>` (no other header, no token, nothing about the user), 10 s timeout, through
   Python's `urllib` with the system's certificates (on Windows, checked by Windows itself
   through truststore since 2026-12-23: a fresh Windows lacks roots that Python alone never
   fetches, see `setup-assistant`, assumption 3). GitHub's answer gives `tag_name` (`v12`) and
   `html_url`; draft and pre-releases are not "latest". The result: the current and the newest
   version (release numbers compared as integers, ADR 0006), whether the newest is newer, the
   page's URL, and the hint for this install. Errors (offline, timeout, HTTP 403/429 for
   GitHub's limit of 60 requests an hour, a reply without a valid tag) become one plain reason,
   never a crash.
2. **The hint per install** (`paths.packaged()`): Flatpak "Download Stickler-12.flatpak and open
   it; your Software app installs it over this one." `.deb`/`.rpm` "Download Stickler-12_amd64.deb
   (…x86_64.rpm) and open it; your Software app updates Stickler." AppImage "Download
   Stickler-12-x86_64.AppImage and replace this file with it." Mac "Download Stickler-12.dmg and
   drag Stickler into Applications, replacing this one." Windows "Download Stickler-12-setup.exe
   and run it; it installs over this one." From the checkout: "Run `git pull`." The file names
   are those of the release job; a test keeps them in step with it.
3. **The dialog** in each app: checking (a spinner, Cancel); then "Stickler 12 Is Available"
   with "You have Stickler 11." and the hint, buttons "Open Download Page" and "Close"; or
   "Stickler Is Up to Date" ("Stickler 11 is the newest release."); or "Could Not Check for
   Updates" with the reason and "Try Again". Every variant has the switch "Check at every start".
4. **At start**, with the option on: the same request once the window is shown, in the
   background. Nothing is shown when Stickler is current or the check fails. A newer release is
   shown once per release, not at every start, as a quiet notice (GTK: a toast, Mac and Windows:
   their notice bar) "Stickler 12 is available" with "Details", which opens the dialog. The
   release last shown is stored (`update_shown`).
5. **Where the entry sits:** GTK: the main menu, after "About Stickler". Mac: the Stickler menu,
   after "About Stickler" (as macOS apps put it). Windows: the Help menu, before "About
   Stickler".
6. **Settings and bridge:** `settings.json` gets `check_updates` (false) and `update_shown`
   (0, the release last shown). The bridge gets `check_update` (replying at once; the result as
   in scope 1 and 2 follows as an `update` event, so the bridge stays free) and `set_check_updates`;
   `settings` replies with both fields. `docs/bridge.md` documents them.
7. **Texts** in English, German, Spanish and French through `po/`; the privacy page (English and
   German) says the app asks GitHub for the newest release when you click "Check for Updates…"
   or turn on the check at start, and that GitHub sees the IP address, as for the downloads.

**Boundaries.**
- **Always:** no request without the click or the option; the request carries nothing but the
  app's version in the User-Agent; a failed check never blocks the app or shows anything at
  start.
- **Ask first:** downloading or installing the new release in the app; a server other than
  GitHub; checking more often than once per start.
- **Never:** a token, an ID or any count of users; a check while the option is off.

**Change 2026-11-28 (owner): offered at the first start, ticked.** The welcome page (design
screen 1) of every app has the box "Check for updates at every start", ticked, above "Not Now"
and "Download"; either button remembers it (`check_updates`) and that it was offered
(`updates_asked`). The Windows installer offers the same box as a task, ticked, on a fresh
install only (no `settings.json` yet), and writes the choice into the settings, so the welcome
page starts with it. Who set Stickler up before never sees the welcome page again and keeps the
check off. Decision 2 above ("off by default") holds for them; for new installs the default is
on, visible and one click away on the first screen. The bridge's `consent` state carries the
box's starting value (`check_updates`), `agree` and `not_now` take it back. The privacy page and
the README say: on unless unticked on the welcome page or in the Windows installer.

**Success criteria.**
1. "Check for Updates…" in the GTK, Mac and Windows apps shows "up to date", "Stickler N is
   available" with the right hint, or a reason, against a scripted reply in the tests and
   against GitHub in the packaged apps.
2. The welcome page of every app and the Windows installer offer the box, ticked; the choice is
   remembered with either answer. With the option off, no app makes any request to GitHub at start (a test with an opener that
   fails if called); on, one request per start, and the notice once per release.
3. The hint names the right file for each of the seven packages and the checkout.
4. The check works in every package (the Flatpak, the AppImage, the `.deb` in the Ubuntu
   Distrobox, the `.rpm` in the Fedora Distrobox, the Mac and Windows apps): HTTPS verified with
   the system's certificates.
5. Texts complete in all four languages; the privacy page updated in both; `scripts/check.sh
   task`, the `mac` and `win` workflows green.

## Say why a sheet is empty (module `empty-sheet`, release 13)

> Status: **built**, released with release 13 (2026-12-03; tasks 250–254 done, the GTK, Mac and
> Windows tests and screenshots in CI, the owner's check on Windows). Approved by the owner on
> 2026-12-03 ("Alle 4 ja": the four proposals of the open
> questions, below as decisions), asked for the same day ("Dein Vorschlag ist gut, bitte Specs
> dafür anlegen") after Claude's test of Stickler 12 on the Mac. Plan: `tasks/plan.md` ("Say
> why a sheet is empty"), tasks 250–255. Replaces the todo "Proposal: say why a sheet is
> empty".

**Objective.** A song that gives no notes says why, instead of showing an empty staff without a
word. Seen in Stickler 12: a second of silence and a 30 s sine tone each ended in an empty
sheet with a tempo of 120 and nothing else; the reader cannot tell a fault from a song without
drums.

**When a sheet counts as empty.** The core decides, from what it already has after Fast:
1. **No drums:** the transcription holds no hit (`SongTranscription.hits` is empty): a silent
   or very quiet song, one without drums, or a test tone.
2. **No beat:** there are hits, but no note is written, because the beat tracker found too few
   beats to lay a grid (`quantize` drops every hit, as for the sine tone, which gave Beat This!
   no beat and ADTOF one hit).
A sheet with at least one note is not empty, however few it has.

**Scope.**
1. **The core** (`stickler/api.py`, `stickler/notation.py`): `notate` counts the notes it
   writes; `api.Notation` gets `empty: str | None`, `"no_drums"`, `"no_beat"` or none. The
   MusicXML is still written (the score is valid, as today), so nothing else changes on disk or
   in the cache.
2. **The bridge** (`stickler_app.bridge`, `docs/bridge.md`): the `result` state gets
   `empty`: null, or the `reason` (`"no_drums"`, `"no_beat"`) with the page's `title` and
   `description` translated, as a `failed` state sends its texts (the texts live once, in
   `stickler_app/emptysheet.py`; the native apps need no new ones). The core sends the field in
   every `result` (null for a sheet with notes), as it sends every field this document names.
3. **The page, in each app:** in place of the empty sheet, the platform's empty-state view
   (GTK `Adw.StatusPage`, Mac `ContentUnavailableView`, Windows the pattern of W4), centred,
   with the song's title in the header as for any result; the header's second line names the
   artist only, no tempo or time signature (Stickler 12 showed "♩ = 120 · 4/4" over a second of
   silence, the engraver's defaults):
   - no drums: **"No Drums Found"** — "Stickler heard no drums in this song. A song without
     drums, a very quiet one or a test tone gives no notes."
   - no beat: **"No Beat Found"** — "Stickler heard drums, but no steady beat to write them
     on, as in a test tone or a song without a pulse."
   - one button, **"Open Another Song…"**, the same action as on the empty window.
   New design screens: GTK 12, Mac M12, Windows W12, each in light and dark.
4. **What else the result offers:**
   the song plays as any result does; the bar marker, the bar text and Previous/Next Bar are
   off (there are no bars); the corrections inspector and sidebar show nothing (no correction
   adds beats or hits); Export offers neither the PDF nor the MusicXML, nor Open With (an empty page
   helps no one); the drum track stays (for "no beat" it holds the drums that were heard).
5. **Texts** in English, German, Spanish and French through `po/` and the generated Mac and
   Windows tables.

**Testing.**
- Python: `notate` with a scripted transcription: no hits gives `"no_drums"`; hits and no
  beats gives `"no_beat"`; hits on a beat grid gives none; the bridge's `result` carries the
  field; the controller offers no sheet export for an empty result.
- GTK widget test of screen 12; the Mac's `SticklerCore` decodes `empty` (and its absence) and
  a screenshot test draws M12; the Windows app's tests the same for W12.
- The owner's check, in every app: a one-second silence and a 30 s sine tone (as in Claude's
  Mac test) show their page; a song with drums shows its sheet as before. (2026-12-05: a sine
  tone made with ffmpeg gives no hit at all and so "No Drums Found"; three single noise bursts
  in 15 s of silence give hits without a beat, "No Beat Found".)

**Boundaries.**
- **Always:** the core decides; the apps only draw what the state says. A song with notes is
  never shown as empty.
- **Ask first:** a guess at the cause beyond the two cases (the wrong mode, a too-quiet
  recording measured in dB), or a hint to try the Quality mode.
- **Never:** an error dialog for an empty sheet: nothing failed.

**Success criteria.**
1. The two test files give "No Drums Found" and "No Beat Found" in the GTK, Mac and Windows
   apps, in all four languages; a song with drums is unchanged.
2. `scripts/check.sh task`, the `mac` and `win` workflows green.

**Decisions (owner, 2026-12-03: "Alle 4 ja").**
1. **The PDF and MusicXML of an empty result** are left out of Export; the drum track stays.
2. **The page:** the empty-state view in place of the sheet, not the empty sheet with a note.
3. **The texts** as in scope 3.
4. **Release:** with the next release, 13.

## Bars follow the downbeats (module `bar-anchor`, approved 2026-12-04)

> Status: **built**, released with release 14 (2026-12-05; tasks 256–259, the owner's check
> on 2026-12-04). Asked for by the owner on 2026-12-04 ("ja", to specifying
> it) after the measurement of the bar lines of the own songs (todo "Drum notation held against
> Gould's 'Behind Bars'"); approved the same day ("Die Regel ist gut. Sichtbar": the two
> decisions at the end). Plan: `tasks/plan.md` ("Bars follow the downbeats"), tasks 256–259.
> Built on 2026-12-04 (tasks 256–258; `stickler bar-lines` on the own songs: 22 of 28 counted,
> mean F1 0.92, median 0.99, none below 0.5, 13 at 0.95 or more); the owner's check (259) is
> open.

**Objective.** The bar lines of a sheet stand where the song's bars are. Today the bars are
counted from the first downbeat Beat This! reports, with one length for the whole song
(`notation.bar_layout`); one short or long bar near the start leaves every later bar line on
the wrong beat. "What I've Done": the first two downbeats are 3 beats apart, the next 98 are 4
apart, and 99 of 101 downbeats sit one beat beside the sheet's bar lines.

**Measured (2026-12-04, `data/spike-drums-gould/scripts/bars.py`, outside the repository).**
Each own song's score gives its bar lines; `stickler.align` lays them onto the recording; a
bar line counts as found within 70 ms, in the aligned parts only. 22 of the 28 songs are
usable (the alignment failed for three; in three the tracker's beat level is not the score's).

| Bar lines from | median F1 | mean F1 | songs below 0.5 | songs at 0.95 or more |
|---|---|---|---|---|
| Beat This!'s downbeats as they are | 0.95 | 0.91 | 0 | 12 |
| today: counted from the first downbeat | 0.72 | 0.62 | 7 | 8 |
| one bar length, counted from the beat most downbeats agree on | 0.82 | 0.80 | 1 | 9 |
| the rule below | 0.99 | 0.92 | 0 | 13 |

The rule below is in no usable song worse than today. In the 16 usable songs whose score has
one metre it writes 10 bars of another length (none in 7 songs, one in 8, two in 1).

**The rule.** The bars keep the song's usual length (`time_signature`, as today) and are laid
so that as many detected downbeats as possible start a bar:
1. A downbeat that disagrees with its neighbours changes nothing: the bar line stays on the
   grid of the bars around it.
2. Where the downbeats move to another beat and stay there, one bar of another length is
   written at that place, and the bars after it follow the new downbeats. Such a bar must pay
   for itself: it is written only when about seven or more bars on each side of it agree
   with their downbeats; a few bars before or after a move count as stray. (A bar of another
   length costs 5, a detected downbeat inside a bar 0.5, a bar line without a detected
   downbeat 0.25; the cheapest layout of the whole song wins.)
3. A bar of another length carries its own time signature (5/4, 3/4 …), and the usual one
   returns after it. This is not the detection of metre changes (Gould's point 2 in
   `docs/notation/drum-check.md`): the measurement shows that the downbeats do not carry that
   (64 false changes in the 16 songs with one metre when every agreeing pair of downbeats may
   change the bar).
4. The first downbeats may be stray too: the first "one" is where the cheapest layout
   starts. Before it the bars are counted back from it, and the beats left at the start of
   the song form the pickup. (Until release 13 the short bar stood right before the first
   downbeat, after full bars, without a time signature.)

**Scope.**
1. **The core** (`stickler/notation.py`): `bar_layout` lays the bars by the rule; `engrave`
   writes a time signature where a bar's length differs from the one before; `simplify`
   already groups bars by length; repeat signs never enclose a time signature change; a
   multi-measure rest ends where the bar length changes; the bar map (`BarTime`) follows the
   new bars. `Notation.first_downbeat` is the first bar line of the layout.
2. **Corrections** (`corrected_grid`, the inspector in every app): unchanged in their meaning.
   With "beats per bar" or "first one" set, the bars are regular from that beat, as today, and
   no bar of another length is written: the reader's word overrides the rule. "Half" keeps the
   beats on the layout's first bar line.
3. **The apps and the exports** draw what the core writes; no new text. The header's time
   signature stays the usual one.
4. **Not in scope:** compound time (Gould's point 1), the setting for Gould's points 3 to 7,
   metre changes by section, a correction "from this bar on".

**Testing.**
- `bar_layout` with scripted downbeats: regular ones give today's bars; a first gap of 3
  followed by gaps of 4 gives a pickup of 3 and regular bars; one stray downbeat changes
  nothing; a lasting move gives exactly one bar of another length at its place; a move that
  only two bars follow gives none.
- `engrave`: the time signature before and after a bar of another length; no repeat across
  it; the bar map's times.
- The measurement becomes a command of the benchmark (`stickler bar-lines`, `api.bar_lines`,
  `stickler/barlines.py`) over the own songs, so the table above can be made again.

**Boundaries.**
- **Always:** the reader's corrections win over the rule. A song whose downbeats are regular
  gets the sheet it gets today.
- **Ask first:** other costs than the spike's; writing metre changes by section.
- **Never:** a second beat tracker or a model's confidence in this module (they belong to a
  later one, if at all).

**Success criteria.**
1. On the own songs the bar lines' mean F1 is at least 0.90 (today 0.62) and no usable song is
   worse than today.
2. The sheets of songs with regular downbeats (e.g. Everlong, Eye of the Tiger) are unchanged
   byte for byte.
3. `scripts/check.sh task`, the `mac` and `win` workflows green.

**Decisions (owner, 2026-12-04: "Die Regel ist gut. Sichtbar").**
1. **The rule** as above (0.92, at the price of a bar of another length in about every second
   song), not only "one bar length, counted from the beat most downbeats agree on" (0.80,
   never a bar of another length).
2. **A bar of another length is visible:** it carries its time signature; it is what is
   played against the beat grid.

## Compound time (module `compound-time`, approved 2026-12-04)

> Status: **built**, released with release 14 (2026-12-05; tasks 260–265, the owner's check
> on 2026-12-05). Approved by the owner on 2026-12-04 ("gebe ich frei"), with the rule for case B
> proposed at the end. Asked for the same day ("1 lohnt sich": point 1 of
> `docs/notation/drum-check.md`). Plan: `tasks/plan.md` ("Compound time"), tasks 260–265.
> Built on 2026-12-04: the core, the correction, the bridge and the GTK app (tasks 260–262);
> the Mac and Windows apps' row and the owner's check are open (263–265).

**Objective.** A song whose beats divide in three is written in compound time (6/8, 12/8) with
a dotted quarter as the beat and plain eighths and sixteenths, as Gould has it (*Behind Bars*,
154), not in quarters with a triplet bracket on almost every beat. "Everybody Wants to Rule the
World" is written in 2/4 today, with triplet brackets in 124 of 182 bars.

**Measured (2026-12-04, the Fast analysis of the 28 own songs from the cache).** Four of the
scores are in compound time. They reach the sheet in two different ways:

| Song | Score | Tracker's beat | Beats divided in three | Sheet today |
|---|---|---|---|---|
| Everybody Wants to Rule the World | 12/8 | the dotted quarter (111 bpm) | 73 % | 2/4 with triplets |
| Nothing Else Matters | 6/8, 3/8 | the eighth (143 bpm) | 0 % | 3/4 |
| The Kill | 6/8 | the eighth (188 bpm) | 0 % | 6/4 |
| Happier Than Ever | 12/8 | the eighth (158 bpm) | 3 % | 6/4 |

"Divided in three": of the beats that hold a hit off the beat, the share `notation.quantize`
puts on the triplet grid. The 24 other songs are at 0–2 %, except the shuffles Believer (35 %),
No One Knows (36 %) and Seven Nation Army (27 %), whose scores are in 4/4.

**The rule.**
1. **Case A, the beat is the dotted quarter.** When more than half of the subdivided beats
   are divided in three, and at least eight of them (one triplet fill in a song of quarters
   is no metre), the song is in compound time: a beat is a dotted quarter, the time
   signature is three times the beats per bar over 8 (2 beats: 6/8, 4 beats: 12/8, 3 beats:
   9/8), and a beat is quantized to three eighths or, where that fits clearly better (the
   advantage the triplet grid needs today), six sixteenths. No triplet bracket is written. A
   bar of another length (module `bar-anchor`) shows its time signature the same way (one beat
   more in 6/8: 9/8).
2. **Case B, the beat is the eighth.** A song with six beats per bar at 140 beats per minute
   or more (by the median beat: the average says too little where the tracker lost the beat
   for a while) is counted in eighths: every third beat, counted from the first "one", becomes
   a dotted-quarter beat and the bar lines stay where they are, so a bar of six eighths is a
   6/8 bar written as in case A. A beat is added before the song or after it where a beat
   would fall off, so no hit is lost. Three beats per bar stay 3/4 whatever the tempo.
3. **Written by the book:** beams join one dotted-quarter beat (153–154); a rest never covers
   more than one beat except a whole empty half of a 12/8 bar and a whole empty bar (161);
   the tempo mark gives the dotted quarter per minute.
4. **Simplifying and repeats** work on the compound grid as they do on the simple one: the
   common pattern of similar bars, repeat barlines and "N×" only around equal music.
5. **Corrections.** They count the tracked beats, as before ("beats per bar" 6 for a song
   counted in eighths, 2 for a 6/8 by the dotted quarter), so the sheet's time signature is
   no longer what the controls start from (`Notation.beats_per_bar`). A new correction "Beat
   divided in" (as detected, two, three; `Corrections.divided_in`) overrules the detection of
   both cases: "two" is simple time, "three" takes the tracked beat as a dotted quarter. The
   header shows "♩. = 62" where the tempo counts dotted quarters (`Notation.dotted`).
6. The marker that follows playback, the hits that are played and the count-in need no change:
   they read beats and bars, not note values. The Mac and Windows apps draw what the core
   writes.

**Scope.** `stickler/notation.py` (quantize, the beat's writing, time signature, tempo mark,
simplify's grid), `stickler/api.py` (the correction), `stickler_app/corrections.py` and the
three apps' corrections view (one more row), translations. Not in scope: the stems, bar-repeat
signs and the other points of the drum check (the later setting "render after Gould"); metre
changes by section.

**Testing.** Unit tests for the detection (a song in three, a shuffle at 36 %, a straight
song), the writing of a 6/8 and a 12/8 bar (values, beams, rests, no bracket), a bar of
another length, the correction in both directions; the sheets of the 24 simple own songs
byte for byte as before.

**Boundaries.**
- **Always:** a song in simple time gets the sheet it gets today, byte for byte.
- **Ask first:** another threshold than "more than half"; swing written as plain eighths with
  a swing mark (the shuffles stay in triplets here).
- **Never:** a change of metre inside a song by this module.

**Success criteria.**
1. "Everybody Wants to Rule the World" is written in 6/8 without a triplet bracket; its bar
   lines (`stickler bar-lines`) are not worse than today. The Kill and Happier Than Ever are
   written in 6/8. (Met on 2026-12-04: the three sheets change, the other 25 are unchanged
   byte for byte; the layout of the bars is not touched by case A.)
2. Believer, No One Knows and Seven Nation Army stay in 4/4 with triplets; the other simple
   songs' sheets are unchanged byte for byte.
3. `scripts/check.sh task`, the `mac` and `win` workflows green.

**Decided (owner, 2026-12-04).** "Everybody Wants to Rule the World" becomes 6/8 where the
score has 12/8 (two beats per bar by the tracker's downbeats); the existing correction "beats
per bar" (4) gives 12/8 ("belassen").

**Case B (owner, 2026-12-04: "gebe ich frei").** The owner wanted it as automatic as possible,
and by hand only if that does not work. Measured the same day
(`data/spike-meter/scripts/meter.py`, outside the repository) on the twelve recordings of the
Groove MIDI Dataset (Google, CC BY 4.0) that are not in 4/4, with the app's beat tracker:

| Recording | Tracked | Sheet's beats per bar |
|---|---|---|
| 3/4 jazz, 200 bpm | 200 bpm | 3 |
| 3/4 chacarera, 157 bpm | 158 bpm | 3 |
| 3/4 (three more), 102–125 bpm | 103–125 bpm | 3 |
| 6/8 rock (five), dotted quarter at 60–80 | the dotted quarter or slower | 2 (one: 4) |
| Own songs in 6/8 and 12/8 by the eighth | 143, 158, 188 bpm | 3, 6, 6 |

The tempo alone does not tell them apart: two of five recordings in 3/4 are as fast as the own
songs in 6/8, and "three or six beats at 140 or more" would write them over 8. The length of
the bar does better: every 3/4 recording has three beats per bar, and no own song in simple
time has six. Decided: **a song with six beats per bar at 140 beats per minute or more is
written in 6/8** (two dotted quarters), automatically; three beats per bar stay 3/4. That
catches The Kill and Happier Than Ever; Nothing Else Matters (three beats per bar) stays 3/4
until the reader sets "beats per bar" to 6. What it gets wrong: a real 6/4 that fast, and a
fast waltz whose downbeats are found only every second bar (then 6/8 instead of 3/4, with the
same bar lines). Not measured on waltzes with a band: the Ballroom dataset's server did not
answer on 2026-12-04. The correction "Beat divided in" overrules it either way.

## Notation after Gould (module `gould-style`, approved 2026-12-04)

> Status: **built**, released with release 14 (2026-12-05; tasks 266–274, the owner's check
> on 2026-12-05). Approved by the owner on 2026-12-04 ("1-5 wie du empfohlen").
> Asked for by the owner on 2026-12-04
> ("Für 3-7 führen wir eine neue Einstellung ein, dass die Noten nach Gould gerendert werden":
> points 3 to 7 of `docs/notation/drum-check.md`). The five decisions at the end are the
> owner's. Points 1 (module `compound-time`) and 2 (metre changes; a bar of another length is
> written since `bar-anchor`) are not part of the setting: they hold for every sheet.

**Objective.** One setting makes every sheet follow Elaine Gould's *Behind Bars* where
Stickler's own way differs from it and both are in use. Off, the sheet is what it is today,
byte for byte. The owner saw both for two songs on 2026-12-04
(`data/spike-drums-gould/sheets/*.now.pdf`, `*.gould.pdf`, outside the repository).

**What the setting changes.**

| | Today | With the setting | Book |
|---|---|---|---|
| 3. Stems | hands up (snare and toms with the cymbals), feet down | cymbals up, every drum down (snare and toms with the bass drum); the pedal hi-hat stays down | 281 |
| 4. A bar repeated | once between repeat barlines, "4×" above | written once, then a bar-repeat sign in each following bar, the bars numbered above (2, 3, 4), the first statement counting as 1 | 232, 282 |
| 5. Open hi-hat | a circled cross | a cross with "o" above | 281 |
| 6. A ringing cymbal | as short as any hit | a crash, china or splash that is followed by a rest in its voice gets an open tie (l.v.) | 289–290 |
| 7. Six quarters in a bar | half rests on beats 1–2, 3–4, 5–6 | the bar rests in two halves of three (a dotted half rest) | 161 |

**Rules in detail.**
1. **Stems (3).** The voices are "cymbals" (stems up) and "drums" (stems down) instead of
   "hands" and "feet". A bar in which only drums play is written as one part, without a
   rest for the cymbals above it. Every rule that works per voice keeps working on the new voices: rests,
   beams, a bar without the second voice has only one. The legend's notes have no stems, so
   the voices do not change it.
2. **Bar-repeat signs (4)** replace repeat barlines only for a phrase of one bar. A phrase of
   two to eight bars keeps repeat barlines and "N×": the book's two-bar sign is rare in
   published drum parts, and a sign for longer phrases does not exist. A run is cut into
   systems by the engraver; the count goes on across them. The numbers are the engraver's
   (Verovio writes them itself; the spike's own labels doubled them).
   Verovio (6.4.1) gives a bar that holds only the sign no width, so a run was drawn on top
   of itself (on the spike's sheets too); the app adds an invisible space to each such bar
   before it draws the pages (`engraving.widen_bar_repeats`). The saved MusicXML is not
   touched by that. A sheet with many repeated bars gets longer than with "N×": Smells Like
   Teen Spirit has 135 written bars instead of 41.
3. **The bar map.** With bar-repeat signs every song bar is a written bar of its own, so the
   marker moves through the signs during playback instead of staying on the first bar, and a
   click on a sign jumps to that bar. "Bar n of N" is unchanged.
4. **Open hi-hat (5).** No model of the app tells open from closed today, so nothing changes
   on a sheet until one does; the rule is written so that it then holds. The "+" on the next
   closed hit is left out: with a cross on every hi-hat hit, a hit without "o" is closed.
5. **l.v. (6)** only before a rest that is written; a cymbal followed by another note of its
   voice has none.
6. **Rests in six quarters (7)** also for a single bar of six quarters in a song of four
   (module `bar-anchor`).
7. **Everything else is the same in both styles:** positions on the staff, noteheads, ghost
   notes in brackets, simplifying, multi-measure rests, compound time, the bars, the tempo
   mark, playback, the hits that are played, the corrections.

**Where the setting lives.** One setting of the app, for every song (as the note size), not
a correction of one song: it is a taste of the reader, not a property of the song. Stored in
`settings.json` (`notation_style`: `"compact"` or `"gould"`), default `"compact"`. A change
re-engraves the open song without running a model and applies to every later one; the saved
sheet and the PDF follow what is shown. In the CLI: `stickler notate --style gould`. In the
core: `notation.engrave(..., style=)`, `api.notate(..., style=)`; the bridge's `settings`
and a command `set_notation_style` for the Mac and Windows apps.

**In the apps.** A choice of two with the names of decision 1, as a row "Notation" in the
corrections panel, beside "Repeat signs" (decision 6): the GTK app's panel, the Mac app's
inspector, the Windows app's pane. The row applies to every song, unlike the panel's other
rows; "Back to Detected" leaves it as it is. No app has a settings window, and this setting is
no reason for one. The design canvases have the row as screens 13 (GTK), M13 (Mac) and W13
(Windows), approved by the owner on 2026-12-05 (draft 2, "Freigegeben, bitte bauen"); the
copies are in `docs/design/`.

**Scope.** `stickler/notation.py` (voices by style, bar-repeat signs and the bar map, the
open tie, the "o", the rests of a bar of six), `stickler/api.py`, `stickler/cli.py`,
`stickler_app/settings.py`, `stickler_app/legend.py`, the bridge, the three apps' settings,
translations, `docs/notation/drum-check.md` (what is now answered by the setting). Not in
scope: a new model for open hi-hats; other books' conventions; a per-point choice.

**Testing.** For each point a test of the MusicXML with the setting on and one that the
setting off leaves today's output; the bar map with bar-repeat signs (written numbers, the
marker's bar, a click); the 28 own songs' sheets byte for byte as before with the setting
off; with it on, each sheet is engraved by Verovio without a warning and has the same number
of notes. MuseScore opens the exported MusicXML with the signs (checked by hand once).

**Boundaries.**
- **Always:** the default stays today's sheet; the hits and their times are the same in both
  styles.
- **Ask first:** making the setting the default; splitting it into single switches; another
  book's rule.
- **Never:** text or figures copied from the book (the rules are given in our own words with
  the pages, as in the drum check).

**Success criteria.**
1. With the setting off, the sheets of the 28 own songs are unchanged byte for byte.
2. With it on, Down with the Sickness and Everybody Wants to Rule the World show the five
   differences where they occur, as on the spike's sheets the owner saw.
3. During playback the marker moves through bar-repeat signs bar by bar.
4. `scripts/check.sh task`, the `mac` and `win` workflows green; the owner's check in the app.

**Decisions (owner, 2026-12-04: "1-5 wie du empfohlen"; 1 and 6 on 2026-12-05).**
1. **The names in the app:** the entry "Notation" with the choices "Compact" and "Behind Bars
   (Gould)" (owner, 2026-12-05; first "Stickler"). "Compact" says what the reader gets: a
   repeated bar or phrase once with "N×", fewer pages. "MuseScore" was weighed and left: only
   the stems (hands up, feet down) are MuseScore's drum set; the other four points are
   Stickler's own. The book's title names a source; it claims no endorsement.
2. **Two-bar phrases** keep repeat barlines; only a single repeated bar gets the sign.
3. **The marker** moves through the bar-repeat signs bar by bar.
4. **Open hi-hat** is specified now and visible once a model tells open from closed, without
   a "+".
5. **The legend** follows the style: an open hi-hat is shown as the sheet writes it (a cross
   with "o" after Gould). Its notes are stemless noteheads, so there are no stems to follow.
   The bar-repeat sign and the l.v. tie get no word: they would need legend entries of a new
   kind (a sign is a bar, an open tie hangs on a note), and the owner left them out
   (2026-12-05: "Weglassen").
6. **Where (owner, 2026-12-05):** in the corrections panel beside "Repeat signs", not in the
   menus beside the note size (draft 1 on the canvases), and for every song, not per song.

## The tempo mark (fixed 2026-12-08)

> Status: **built**, released with release 16 (2026-12-09).

The number above bar 1 (also in the apps' header, and the playback tempo in the MusicXML) is the
tempo the song is mostly counted at, not the number of beats divided by the song's length. Beat
This! sometimes counts a part at half tempo, loses beats or reports stray ones; the plain
average, written until release 15, is then a tempo nobody plays. "Saline" (Shane Ivers) is
played at 140: 453 of its 545 intervals are 0.40 to 0.46 s long, most others twice that, and the
sheets said 119 (drums) and 122 (piano).

1. **The rule** (`notation._tempo`): the average of the intervals between beats that are within a
   quarter of the median interval. Half and double tempo, a lost beat and a longer gap are
   outside it; the 20 ms steps of Beat This!'s times and a band that drifts are inside, so a
   song with steady beats keeps the plain average. A stray beat splits an interval in two; close
   to a real beat the longer piece still counts, so many of them make the mark a little fast
   (one in ten beats: 122 instead of 120, with the plain average 131). Not the median itself: at
   140 it can only be 0.42 or 0.44 s, 143 or 136. With as many intervals at one level as at
   another, the faster one counts.
2. **Drums and piano** count the tracked beats, before the piano's grid fills its gaps, so both
   sheets of a song show one number. Only in a song counted in eighths (6/8, "Compound time",
   case B) does the piano count its own dotted quarters, which can differ where beats are lost.
3. **Corrections and compound time** as before: "Half" and "Double" halve and double the mark;
   in compound time it counts dotted quarters, and the playback tempo is one and a half times
   that.
4. **Not changed:** the beats and bars; parts tracked at half or double tempo have a rule of their
   own ("One beat level per song"), which runs before the mark is counted. If most of a song's time
   is at the wrong level, so is the mark; "Half" or "Double" corrects it.

## One beat level per song (module `one-beat-level`, approved 2026-12-08)

> Released with release 16 (2026-12-09).
>
> Status: **built** (2026-12-08, `stickler/beat_level.py`), for the piano's release (owner: "soll
> noch rein"). Proposed by Claude and approved by the owner the same day, for the drums and the piano
> ("ja, freigegeben, bau es für beide"). "Saline" on the Windows PC is still to be looked at.
>
> **Changed after a review the same day** (a fresh subagent; the rule's idea is the approved one): the
> downbeats are thinned with the beats, as a long part at double tempo turned a whole song into
> 2/4; the level is found also where both have as many beats; a pause does not count towards the 8
> beats; slowing down to half the tempo stays. "Duality" therefore keeps its beats. The table has the
> figures of the built rule.
>
> **Result.** `stickler bar-lines` now counts "Bat Country" too, as its sheet has the score's beat: 23
> of 28 songs, mean F1 0.92, median 0.99, none below 0.5. On music the rule was not made on, it
> changes 4 of ENST's 64 tracks and 1 of MDB's 23. Where the drums' notes lie in time hardly moves
> (macro F1 of `@grid`, 5 classes: own and MDB ±0.000, ENST −0.002 at most): the rule changes how a
> part is written, not when its notes are.

**Objective.** A song's bars have one length in time from start to end, unless the music changes.
Beat This! sometimes counts a part of a song at half or double tempo. That part then has half or
twice as many bars, with every note written at half or twice its length, and the reader cannot
correct it, as "Half" and "Double" act on the whole song.

**Measured (2026-12-08, the 28 own songs from the cache, a script outside the repository).** In 7
songs the tracker changes its level for 8 beats or more. In the six of them whose notes could be
laid onto the recording (the seventh is "Happier Than Ever"), the score never does: "Bat Country" is
written at 125 throughout, the tracker jumps between 125 and 250. Bar lines against the scores, as
in "Bars follow the downbeats":

| Song | Parts changed | F1 today | F1 with the rule |
|---|---:|---:|---:|
| Bat Country | 6 | 0.59 | 0.81 |
| Down with the Sickness | 3 | 0.81 | 0.90 |
| Scream Aim Fire | 3 | 0.82 | 0.90 |
| Chop Suey | 1 | 0.89 | 0.92 |
| Duality | 0 | 0.72 | 0.72 |
| No One Knows | 1 | 0.99 | 0.99 |
| Nothing Else Matters (counted in eighths, not comparable) | 2 | 0.01 | 0.01 |

The other songs keep every beat. None gets worse. The mean over the 25 songs whose alignment
passed rises from 0.858 to 0.875. The rule was found on these songs, so they are no independent
test; but the limits hardly matter (parts of at least 4, 8 or 16 beats, a tolerance from 7 to 19 %,
a window of 3, 5 or 7: mean 0.874 to 0.876, no song worse). A first version that followed the
running tempo was dropped: it got caught on the wrong level ("Zombie" 0.87 to 0.75).

**The rule** (on the tracked beats, before the reader's corrections).
1. **The song's level** is the interval between beats that covers the most time, not the most
   beats: in "Bat Country" most beats are at 250, most of the time at 125, as in the score.
2. **A part at another level** lasts at least 8 of the song's beats, its pauses aside, its intervals
   are half or twice the song's (the median within about 11 %; single beats are smoothed over 5
   intervals), and it begins at once, not by slowing down or speeding up.
3. **At half tempo** each interval gets a beat in its middle. **At double tempo** every second beat
   goes, counted on from the beat before the part; at the start of the song, the beats that more
   downbeats fall on stay. Its downbeats are then half a bar apart, so those inside a bar go too; a
   bar is as long as in the parts at the song's level.
4. **Everything else stays:** a lost or a stray beat, a pause, and a real change of tempo that is not
   2 to 1 ("Happier Than Ever" gets about 1.5 to 1.8 times faster).

**What it changes besides the bars.**
- The tempo mark follows the new beats: "Bat Country" shows about 125 instead of about 250.
- Drums and piano get the same beats; the piano fills its gaps afterwards, as today.
- "Half" and "Double" still act on the whole song, after the rule. A stored "first one" can point to
  another beat if the song's first part changes; the reader then sets it again.
- The figures "as written" (`@grid`, drums and piano) follow the sheet and are computed again from
  the cache. No model runs again and no cache key changes.

**What it cannot do.** Where every second beat goes, the grid is half as fine: sixteenths of the fast
count are thirty-seconds of the song and fall together ("Bat Country" 2657 notes instead of 2694, the
other songs none). A beat lost inside such a part moves the ones after it by half a beat until the
part ends. A real change to exactly half or double the tempo would be written at one
level, with longer or shorter notes; none of the scores has one. If the tracker is wrong for most of
a song's time, the whole sheet is at that level, and "Half" or "Double" corrects it, as today.

**Testing.** Scripted beats: a half-tempo and a double-tempo part at the start, in the middle and at
the end; a part that is too short; a change by 1.5; a lost beat, a stray one and a pause; a drifting
tempo; steady beats come back unchanged. Then `stickler bar-lines`: no song worse than today. The
drums' snapshots stay as they are. "Saline", where it was found (90 of 545 intervals at half
tempo), is looked at on the Windows PC, where its results are.

**Not in scope:** a correction by the reader for one part of a song; metre changes.

## More than one instrument: name, subtitle and icon (decided 2026-12-03; the icon in release 15, the subtitle with the piano)

> Status: **built**, released with release 16 (2026-12-09).

The owner wants Stickler to write more than one instrument in time (piano first, see
`tasks/todo.md`). What that means for the name and the look, decided before any second
instrument exists:

1. **The name stays "Stickler"** (owner, 2026-12-03). Someone who is a stickler takes it
   exactly; only the pun on drumsticks belongs to the drums.
2. **The subtitle becomes "Sheet music from your songs"** (owner, 2026-12-03) in place of
   "Write the drums of a song as sheet music": the MetaInfo summary, the desktop file's comment,
   the `.deb`/`.rpm` summary, the About texts of the three apps, the website's title, the
   README's header and `CITATION.cff`, in all four languages.
3. **The icon changes** from the page of drum notation with two drumsticks to a page of ordinary
   notes with something that belongs to no instrument. The owner likes two directions, a pencil
   and a sound wave that becomes notes, and decides after seeing drafts of both: three of each
   (P1–P3, W1–W3) are on the design canvas and in `docs/design/mockups/Icon2-*.dc.html`. The
   owner then asked for a wholly different idea as well: X1 (a record sliding out of a sleeve of
   sheet music), X2 (headphones around the page) and X3 (glasses made of two beamed notes).
   **The owner chose X1's style** (2026-12-03: "x1 gefällt mir am besten als Style"); three
   variants of it (X1a two systems, X1b large notes, X1c tilted sleeve), each with the macOS
   shape and a symbolic icon, are on the canvas. On 2026-12-05 the owner asked for W2 (the wave
   becomes notes) with a transition between the wave and the notes, in three variants: W2a (the
   wave's bars narrow into stems and grow heads), W2b (the wave fans out into the five staff
   lines), W2c (the wave's crests become noteheads), each with the macOS shape and a symbolic
   icon, on the canvas and in `docs/design/mockups/Icon2-W2{a,b,c}.dc.html`. Asked the same day
   for three more of W2a and W2b: W2a1 (six small steps), W2a2 (the last bars become beamed
   eighths), W2a3 (wholly on the page); W2b1 (two swings), W2b2 (wholly on the page), W2b3 (one
   thick cord that splits into the lines, and a rising phrase). **The owner chose W2b**
   (2026-12-05: "Wir nehmen w2b", with the notes set correctly): one wave fans out into the
   five staff lines, two beamed eighths on the 4th and 3rd line, stems flush with the heads'
   right edge, 3 spaces long (the owner found 3.5 "eine Spur zu lang"), the beam half a space
   thick and rising half a space; a squarer sheet, 88 by 88 instead of 80 by 100 (owner)
   (`docs/design/mockups/Icon2-W2b-chosen.dc.html`). The macOS tile is night blue `#183a63`
   (owner, 2026-12-05, chosen from six blues); on it the wave runs from white through blue to the
   staff's grey without a hard edge. Its colours are GNOME's: the wave
   `#3584e4` turning to the staff's grey, the notes `#241f31`. Built the same day: the GTK icon
   and the symbolic one (`packaging/icons/`), the Mac's tile (`scripts/mac_icon.py`), the
   Windows `.ico` (`scripts/win_icon.py`) and the website's icons.
4. **When:** the icon comes with release 15 (owner, 2026-12-05: "genau so", to the proposal to
   ship it with the night blue rather than wait); it promises no instrument. The subtitle comes
   with the release that brings the second instrument, not before: until then the app writes
   drums only, and the package descriptions must not promise more.

The website, the MetaInfo's branding and the macOS tile are night blue since 2026-12-05
("Website", "Change 2026-12-05: night blue"). The subtitle and everything that
describes the released app (README, website, package texts, the empty window and About) are
written on the branch `claude/piano-release` (2026-12-08), merged with the release. Its wording,
for the owner to confirm: "Noten aus deinen Songs", "Partituras de tus canciones", "Vos morceaux
en partitions"; the desktop file and the MetaInfo are in English only, as before. The Mac's About
window has no such text. Open: new pictures and the video with the switch "Drums | Piano" for the
website and the README (`docs/website.md`; they need the Linux laptop and the Windows VM).

## Piano (module `piano`, approved 2026-12-05)

> Released with release 16 (2026-12-09).
>
> Status: **approved** by the owner on 2026-12-05 (the six answers under "Decisions" at the end);
> nothing built. Proposed by Claude the same day, after the owner asked for it ("Ja, schreib die
> Klavier-Spec"). Built on the piano entries in `tasks/todo.md` ("Sheet music for piano or
> (electric) guitar", "Piano notation spike"), `docs/notation/piano-rules.md` and the section
> above. Once approved, this section becomes a plan and tasks, as for every module.

**Objective.** Stickler writes the piano of a band song as sheet music on two staves, as it
writes the drums: from the recording, on the same beats and bars, in the command line and in the
three apps. The reader is someone who wants to play the piano part of a pop or rock song, not a
classical score's reader. A song's piano is its own analysis beside its drums; the drums stay
exactly as they are.

**What the spikes showed (2026-12-01 to 2026-12-03, outside the repository).**
1. **Separation is needed.** With a reference that fits the audio exactly (a rendered piano laid
   under a song without piano, 10.4 dB below the mix), Transkun V2's note F1 (pitch, onset
   within 50 ms): piano alone 0.995 and 0.975; on RoFormer's piano stem 0.888 and 0.904; on the
   whole mix 0.366 and 0.523. On the stem, what is written is right (precision 0.94–0.99), and
   what is lost is mostly the left hand's bass (below C3, 0.47 found in "Don't Stop Me Now":
   RoFormer gives a third of the low piano to the guitar and bass stems) and quiet notes.
2. **Time on the laptop's CPU:** RoFormer 14–27 min per song (all six stems in one pass),
   Transkun 2.5 min, ByteDance 4.5 min. Demucs `htdemucs_6s` was not measured; its own README
   calls its piano source weak ("a lot of bleeding and artifacts", read 2026-12-05). (Measured since
   in `piano-measure`: it is; see its result.)
3. **The sheet** (Transkun's notes on Beat This!'s grid, hands split by reach, one voice per
   hand, spelling and key by partitura, engraved by Verovio): key, spelling and bars are right;
   "Unfaithful" reads as the figure one knows. "Don't Stop Me Now" is dense: single octave errors
   throw the left hand far down, short rests fill the bass staff, chord sizes jump, and one
   voice per hand ties every note held under moving ones. Chord symbols from the stem were too
   many and partly wrong. The four PDFs are in `data/spike-piano/sheets/`.
4. **Models** (checked 2026-12-01): Transkun V2 (code MIT, weights' licence not stated, last
   commit 2024-11-22: an exception to "actively maintained", agreed for the spike); ByteDance
   (`piano_transcription_inference`, MIT, maintained, weights CC BY 4.0); Basic Pitch (Apache-2.0,
   weaker, no velocity). All are trained on MAESTRO (CC BY-NC-SA), the same question as ADTOF
   for a paid store version. Stickler never ships weights.

**Capability map.** Six modules, each specified in detail and approved before it is built, in
this order:
1. **`piano-measure`** (S): the separator for the app, measured before anything is built.
   `htdemucs_6s` against RoFormer on the two exact-reference mixes and three own songs: note F1,
   the low register, time on the laptop. Decides question 2.
2. **`piano-adapter`** (M): the transcriber as an adapter like the drum models (own environment,
   cache, `stickler remote`); its output a `piano.mid` with pitch, onset, offset and velocity.
   The adapter contract learns an instrument; the drum adapters are unchanged.
3. **`piano-notation`** (L): `stickler/piano_notation.py` after `docs/notation/piano-rules.md`:
   the hands, two voices per hand where a note is held under moving ones, note values and ties
   on the beat grid, rests, spelling and key, octave errors dropped, bars simplified and
   repeated as for the drums. MusicXML for a grand staff, engraved by Verovio. Shares the beat
   grid, the bars (`bar-anchor`) and compound time with the drums.
4. **`piano-benchmark`** (M): `stickler notate --instrument piano` and a benchmark with exact
   references: rendered piano parts laid under band songs (as in the spike, with more songs and
   levels) and the piano stems of Slakh2100 (CC BY 4.0, synthesized band mixes with aligned
   MIDI). Note F1 with and without offsets (`mir_eval`). (No release stops here: decision 6.)
5. **`piano-app`** (L): the core, the bridge and the GTK, Mac and Windows apps (below), design
   canvases first.
6. **`multi-instrument-look`** (S): the subtitle (the section above), in the same release as the
   piano in the apps; the icon came with release 15.

**In the apps (proposal, details in `piano-app`).**
- **Choosing the instrument:** a switch "Drums | Piano" in the window's header. A song opens with
  the drums as today; the first switch to the piano starts its analysis, which is then cached as
  the drums' is. The progress says how long it takes, as it does for the first download. The
  piano's models are downloaded only then, never by the setup (decision 4).
- **No piano:** a song whose piano stem holds almost nothing (Supernova's band version gave 11
  notes) gets a page "No Piano Found", like "No Drums Found".
- **Playback:** the song plays and the marker follows the bars, as for the drums. The detected
  notes can be heard from the first version: the core renders them into a WAV, and the switch
  reads "Song · Notes · Both" for the piano (decision 5).
- **Corrections:** tempo, beats per bar, the first "one" and "Beat divided in" act on the beat
  grid and hold for both instruments of a song. Simplify and repeat signs once `piano-notation`
  has them. No key correction at first.
- **Export:** PDF and MusicXML of the shown instrument; the piano stem as FLAC or WAV in place of
  the drum track.

**Testing.** Unit tests of `piano-notation` per rule of `docs/notation/piano-rules.md` (hands,
voices, values, rests, spelling); the benchmark's figures in the report; widget, Mac and Windows
tests and screenshots for every new screen; the owner's check on the own songs with a real
piano (Don't Stop Me Now, Unfaithful, My Immortal, Bring Me To Life, Supernova piano version).

**Boundaries.**
- **Always:** the drums' sheet, figures and cache stay as they are; the piano's figures come from
  references that fit the audio exactly, not from fan MIDIs.
- **Ask first:** a model beyond those named here; an instrument beyond the piano; a SoundFont or
  another synthesizer than the core's plain tone; chord symbols.
- **Never:** weights shipped with Stickler; a figure from a fan MIDI reported as accuracy.

**Success criteria.**
1. On the exact-reference mixes, the app's pipeline reaches note F1 of at least 0.85 (the spike:
   0.888 and 0.904).
2. "Unfaithful" and "Don't Stop Me Now" read without octave jumps in the left hand and without
   rests between every bass note; the owner judges the PDFs.
3. A song without piano says so; a song's drums are byte for byte as before.
4. `scripts/check.sh task`, the `mac` and `win` workflows green; the owner's check in the apps.

**Decisions (owner, 2026-12-05).** The six questions as the proposal asked them, answered:
1. **Which sheet:** both staves, the grand staff ("beide").
2. **How long may the piano take:** a few minutes at best; longer only where no other model
   does the job ("Optimal wäre nur ein paar Minuten. Wenn es länger geht und wir keine
   Alternative als Model haben, eben auch länger"). `piano-measure` therefore prefers
   `htdemucs_6s` and takes RoFormer only if `htdemucs_6s` loses notes the sheet needs; it
   measures the transcriber's time too, so the whole piano analysis is judged, not the
   separator alone.
3. **Which transcriber:** Transkun V2, under question 2: if it alone takes the analysis well past
   a few minutes on a laptop and ByteDance reaches about the same note F1 faster, `piano-measure`
   reports it and the owner decides again. Transkun's weights state no licence; the owner decided
   on 2026-12-06 to use them as they are, without asking the author (`piano-adapter`).
4. **Where the choice lives:** the switch "Drums | Piano" in the header, as recommended, and
   **the setup downloads only what the drums need** (owner: no models downloaded for nothing).
   The piano's separator and transcriber are fetched the first time a song is switched to the
   piano, with the setup's consent (what is downloaded, how large, from where) and its progress;
   a reader who never opens the piano never downloads them. Removing the models removes them too.
5. **Hearing the detected notes:** yes, from the first version (owner, asked twice: "Ja, hörbar ab
   Version 1"). As the drums' hits are (`api.render_hits`, a WAV the apps play beside the song),
   the core renders the detected notes into a WAV (`api.render_notes`), and "Song · Hits · Both"
   plays it; for the piano the middle choice reads "Notes". The apps need no synthesizer of their
   own. The sound: a plain synthesized piano-like tone in the core (decaying harmonics, no new
   dependency, no licence question), as the drums have clicks rather than samples; a SoundFont
   would be a later decision ("Ask first"), after a licence and maintenance check on the web.
6. **Releases:** ~~two, as recommended: first the command line (`piano-measure` to
   `piano-benchmark`), then the apps with the new subtitle.~~ Changed 2026-12-06: **one release,
   when the piano is finished** ("Für den Klavier-Release will ich, dass wir das mit dem Klavier
   komplett abschließen"): all six modules, the apps and the subtitle included. If a release is
   needed before (a fix), the owner decides whether the unfinished `stickler piano` goes along.
   (The icon came earlier, with release 15.)

### Module `piano-measure` (approved 2026-12-05)

> Released with release 16 (2026-12-09).
>
> Status: **built and measured** (2026-12-05); the result and the owner's answers below. Approved
> when the owner asked for this spec and for building it without a further stop ("Ja, schreib die
> piano-measure Spec und danach build auto", 2026-12-05).

**Result (2026-12-05, `docs/piano/measure.md`).** The laptop's CPU (AMD Ryzen AI 5 340), nothing
else running.
- **Separator: RoFormer.** `htdemucs_6s`'s piano stem loses most notes: note F1 with Transkun V2
  0.533 and 0.162 (RoFormer 0.888 and 0.904); on the live mix it gives Transkun 151 of 1333
  notes. Its own README's warning holds. It would have taken 2.4 minutes.
- **Transcriber: Transkun V2.** It is the faster one (70–85 s per song against ByteDance's
  100–135 s) and the better one (0.888 and 0.904 against 0.771 and 0.564 on RoFormer's stem:
  ByteDance writes many notes that are not there). The question of decision 3 does not arise.
- **Time:** RoFormer + Transkun V2 take about **18 minutes** for a 4-minute song, RoFormer
  16 of them. By the rule the piano takes longer, and the app says so.
- **Question to the owner (the rule does not give it):** BS-Roformer-SW covers each sample with
  two windows (its config's `num_overlap: 2`). With one window, measured after the rule's figures
  on the exact mixes, the analysis takes about **10 minutes** at a note F1 of 0.886 and 0.897
  (two windows: 0.888 and 0.904), the low register the same (0.46 and 0.70).
- **Owner (2026-12-06):** one window for the app ("ja"), and look for a faster piano separator
  beyond the four measured ("ja"). The search follows the rules for models (open source,
  actively maintained, checked on the web); a candidate is measured as these were, on the same
  mixes and laptop, before it replaces RoFormer.
- **The search (2026-12-06):** audio-separator's list (0.48.0) has no piano model beyond the two
  measured; ZFTurbo's Music-Source-Separation-Training lists none of its own; the models above
  BS-Roformer-SW on MVSEP's piano leaderboard have no open weights. The one open piano-only model
  found, `tjpurdy/Piano-Separation-Model-small` (a BS-RoFormer of 17 MB, CC BY-NC 4.0, updated
  2026-04), takes the analysis to about **3.7 minutes**, but loses notes: F1 0.830 and 0.744
  (RoFormer with one window 0.886 and 0.897), the low register 0.47 and 0.39, under success
  criterion 1's 0.85 on both mixes. **RoFormer with one window stays**, about 10 minutes for a
  4-minute song; the app says the piano takes longer. A faster separator is looked for again
  when a new open piano model appears.

**Objective.** Decide the piano's separator and transcriber with figures, as decisions 2 and 3
ask: the whole piano analysis should take a few minutes on a laptop, longer only where no other
model does the job. Nothing in the app changes; the drums, their adapters and their cache stay
as they are.

**What is compared.** Two separators times two transcribers, four pipelines:
- Separators: Demucs `htdemucs_6s` (the six-stem model of the maintained fork, its piano
  source; `demucs==4.1.0` as in the drum adapter) and RoFormer `BS-Roformer-SW` (the drum
  adapter's own six-stem weights, its piano stem).
- Transcribers: Transkun V2 and ByteDance (`piano_transcription_inference`).

**Material.**
- **Exact references** (the spike's, 2026-12-03): MuseScore's rendering of a reference MIDI laid
  under a song without piano, 10.4 dB below the mix: "Don't Stop Me Now" over "Everlong" (1827
  notes) and "What I've Done" (live) over "Highway to Hell" (1333 notes). The MIDI fits the audio
  exactly, so these give note F1.
- **Own songs with a real piano**, no exact reference: "Don't Stop Me Now" (Queen),
  "Unfaithful" (Rihanna), "My Immortal" (Evanescence). They give the time on a real song and how
  far the pipelines agree.

**Figures.**
1. **Note F1** on the exact mixes: pitch and onset within 50 ms (`mir_eval`, no offsets), with
   precision and recall. The time offset between MIDI and audio is taken per transcriber from
   its transcription of the clean rendering (the median deviation of the matched notes, as
   corrected in the spike).
2. **The low register:** the share of the reference's notes below C3 that are found.
3. **Time** on the laptop's CPU, each stage alone (separation, transcription), one run after
   another, nothing else running; given per song and scaled to a 4-minute song.
4. **Agreement** on the own songs: each pipeline's note F1 against RoFormer + Transkun V2 (the
   spike's best), and the number of notes.

**Decision rule** (fixed before the figures):
- "A few minutes" is at most **5 minutes** for the whole piano analysis of a 4-minute song.
- **Separator:** `htdemucs_6s` if, with the chosen transcriber, its note F1 on both exact mixes is
  at least 0.85 (success criterion 1) and at most 0.03 below RoFormer's; else RoFormer, and the
  app says the piano takes longer.
- **Transcriber:** Transkun V2. If Transkun is what takes the analysis past 5 minutes while
  ByteDance stays within them at a note F1 at most 0.02 lower, the figures go to the owner, who
  decides again (decision 3).

**Where it lives.** `scripts/piano_measure.py` runs the pipelines and writes the figures; the
separators run in the drum adapters' environments (`htdemucs_6s`'s weights in a cache folder of
their own, not the adapter's); the transcribers in two locked environments of their own under
`scripts/piano_measure/` (they become adapters in `piano-adapter`). Stems, MIDIs and raw
figures go to `data/piano-measure/` (not in the repository); the report to
`docs/piano/measure.md`, with the decision, and the decision into this section.

**Testing.** Unit tests of the measuring (`tests/test_piano_measure.py`): the offset from a
clean transcription, note F1 against hand-made notes, the low register's share, the scaling of
times; `scripts/check.sh task` green.

**Boundaries.**
- **Always:** the laptop's CPU for the times; the exact references for F1; RoFormer's stems may be
  taken from the spike only for F1 and agreement, its time is measured anew on the two mixes.
- **Ask first:** a model beyond these four; a decision the rule does not give.
- **Never:** weights in the repository; a change to the drum adapters or their cache keys.

**Success criteria.**
1. The four pipelines' figures for both exact mixes and the three own songs are in
   `docs/piano/measure.md`.
2. The rule gives a separator and a transcriber, or the figures are put to the owner.
3. `scripts/check.sh task` green.

### Module `piano-adapter` (approved 2026-12-06)

> Released with release 16 (2026-12-09).
>
> Status: **approved** by the owner on 2026-12-06 (the three answers at the end); nothing built.
> Proposed by Claude after the owner's "okay, mach die Specs" the same day. Built on
> `piano-measure`'s result: RoFormer (BS-Roformer-SW, one window) for the piano stem, Transkun V2
> for the notes.

**Objective.** The piano's two models become adapters like the drums' (own locked environment,
`setup`, cache, `stickler remote`, the Mac's and Windows' model checks), and the core gets one
call that turns a song into its piano notes: the stem, `piano.mid` and the song's beats. Nothing
is written as sheet music yet (`piano-notation`), and the apps do not change (`piano-app`). The
drums, their adapters, their cache keys and their sheet stay byte for byte as they are.

**Assumptions.**
1. **Two new adapters, the drum adapters untouched:** `adapters/separators/roformer_piano/` and
   `adapters/transcribers/transkun/`. Teaching the drums' `roformer` a `--stem piano` would
   change its `run.py` and so every cached drum result's key; a real behaviour change may not be
   paired away in `digests.yaml` (CLAUDE.md). The two RoFormer adapters share the checkpoint's
   SHA-256 (ADR 0004): `roformer_piano`'s `setup.py` takes the file from `roformer/weights/` when
   it is there and checks, and downloads it otherwise.
2. **The contract learns an instrument.** In an adapter's `pyproject.toml`,
   `[tool.stickler] instrument = "piano"` (default `"drums"`). A piano separator writes
   `<dir>/piano.wav`; a piano transcriber writes `<dir>/piano.mid`: one track, channel 1, one note
   per key press with pitch, onset, offset and velocity, and the sustain pedal as control 64 as
   Transkun gives it. `meta.json` as for every adapter. `adapters.discover` reads the instrument;
   a pipeline that mixes instruments (`roformer_piano+adtof`, `demucs+transkun`) is refused
   with its reason before anything runs. The benchmark's configs list their adapters by name, so
   the drum benchmark never meets a piano adapter.
3. **`roformer_piano`:** `audio-separator[cpu]==0.48.0`, `BS-Roformer-SW.ckpt`, the piano stem,
   one window per sample (`mdxc_params` overlap 1, `piano-measure`'s addendum), Python 3.14 if
   audio-separator runs on it, else 3.12 as the drums' RoFormer (built: 3.12, as audio-separator
   pins a `beartype` that fails on 3.14). Its timeout is relative to the song (`{factor: 10, min:
   600}`), as RoFormer takes about twice the song's length on the laptop; timeouts are set per
   stage in a benchmark config, so it comes with `piano-benchmark`'s config (the app sets none).
4. **`transkun`:** `transkun==2.0.1` with `setuptools<81` and torch and torchaudio from the CPU
   index (all three found in `piano-measure`), its weights from the wheel (`pretrained/2.0.pt`,
   56 MB), Python 3.14 if it runs, else 3.12. Its source and the open points stay in its README:
   code MIT, the weights' licence not stated, the last commit 2024-11-22 (an exception to
   "actively maintained", decision 3).
5. **GPU:** none at first (since release 22 the reader's choice, module `graphics-card`). On the laptop RoFormer's GPU run was slower (ADR 0003); the CUDA
   environment of `stickler remote` works for both adapters as for every adapter, for the
   benchmark only.
6. **The core:** `api.transcribe_piano(audio_path, *, device, cache_dir, adapters_root,
   progress, cancel) -> PianoTranscription` (the stem's path, `piano.mid`'s path, the notes as
   data, the beats and downbeats from Beat This! as the drums have them), cached like
   `transcribe_song`, with the same steps, progress and cancellation. `api.mode_ready("piano")`
   lists what is missing of `roformer_piano`, `transkun` and `beat_this`, so `piano-app` can ask
   for the download on the first switch; `api.setup_adapters` sets them up like the drums'. The
   setup's default and the apps' first start keep fetching only the drums' models (decision 4).
7. **The command line:** `stickler piano <song> --out <folder>` writes `piano.mid` and
   `piano.wav` (the same call as the API, for checking by hand and for the benchmark later);
   `stickler setup --adapter roformer_piano` and `--adapter transkun` as for every adapter.
8. **Sizes and times** go into `docs/requirements.md` from a fresh setup on the laptop: both
   environments, the checkpoint (668 MB, none if the drums' RoFormer is set up), Transkun's
   wheel; RAM and time on a 4-minute song. uv links packages from its cache, so the two torch
   copies share disk where the versions agree.

**Commands.**
```bash
uv run stickler setup --adapter roformer_piano          # environment and checkpoint
uv run stickler setup --adapter transkun                # environment (weights in the wheel)
uv run stickler piano song.mp3 --out out/               # → out/piano.mid, out/piano.wav
uv run pytest -q -m adapters -k "roformer_piano or transkun"   # smoke tests, 10 s of audio
```

**Project structure (additions).**
```
adapters/separators/roformer_piano/   # pyproject.toml, uv.lock, run.py, setup.py, README.md
adapters/transcribers/transkun/       # pyproject.toml, uv.lock, run.py, README.md
src/stickler/adapters.py              # the instrument; outputs per instrument; mixed pipelines refused
src/stickler/api.py                   # transcribe_piano, PianoTranscription, mode_ready("piano")
src/stickler/piano.py                 # piano.mid → notes (pitch, onset, offset, velocity, pedal)
src/stickler/cli.py                   # `piano`
.github/workflows/models-macos.yml, models-windows.yml   # + both adapters' setup and smoke test
tests/test_adapters.py, tests/test_piano.py, tests/test_api.py
```

**Testing.**
- Unit tests without models: the instrument read from `pyproject.toml` (default drums); the
  output names per instrument; a mixed pipeline refused with its reason; `piano.mid` read into
  notes (hand-made MIDI: overlapping presses of one key, the pedal, velocity 0 as release);
  `mode_ready("piano")` in a checkout without environments; `transcribe_piano` with fake
  adapters (steps, cache hit on the second call, cancellation).
- `roformer_piano`'s `setup.py`: the drums' checkpoint taken when its SHA-256 matches, a wrong
  file refused, the download when there is none.
- Smoke tests (`-m adapters`) on 10 s of audio: a `piano.wav` and a valid `piano.mid` with
  `meta.json`.
- **The figures hold:** `stickler piano` on `piano-measure`'s two exact mixes gives note F1
  within 0.005 of the measured 0.886 and 0.897 (`scripts/piano_measure.py`'s scoring), and the
  time on the laptop within 15 % of the addendum's.
- **The drums unchanged:** `stickler cache-digests` before and after shows the same digest for
  every drum adapter; the full test suite and the drums' smoke tests green.
- The Mac and Windows model workflows set both adapters up and run their smoke tests on the
  runners' CPUs, with seconds and peak RAM in the summary.

**Boundaries.**
- **Always:** the source, version and licence in each adapter's README (CLAUDE.md); weights only
  in the cache or the adapter's ignored folder; the drums' cache keys unchanged.
- **Ask first:** another model; a GPU environment for the piano; a change to a drum adapter.
- **Never:** the piano's models downloaded by the setup's default or the apps' first start;
  weights in the repository or in a package.

**Success criteria.**
1. `stickler setup --adapter roformer_piano` and `--adapter transkun` set both up on a fresh
   checkout; `stickler piano` writes `piano.mid` and `piano.wav` for an own song.
2. The figures on the exact mixes as in `piano-measure` (F1 within 0.005, time within 15 %).
3. Every drum adapter's digest unchanged; `scripts/check.sh task` green; the `mac` and `win`
   workflows and both model workflows green.
4. `docs/requirements.md` gives the piano's download, disk, RAM and time.

**Decisions (owner, 2026-12-06).**
1. **Two new adapters** (`roformer_piano`, `transkun`), the drums' RoFormer untouched ("ja").
2. **Transkun's weights are used as they are** ("nein, wir verwenden es so"): the author is not
   asked about the licence, and no release waits for it. The README names the open point; Stickler
   never ships the weights (they come with the `transkun` wheel at setup, from PyPI).
3. **`stickler piano <song> --out <folder>`** as its own command ("ja").

**Result (2026-12-06, tasks 278–282).** `api.transcribe_piano` from an empty cache on the two exact
mixes: note F1 0.886 (dsmn) and 0.897 (wid), as `piano-measure` measured. Time on the quiet laptop
(dsmn): separation 506 s and transcription 86 s, together 592 s against the addendum's 542 s
(+9 %). A first run beside other work (load about 9) took 27 % and 33 % longer. Peak RAM 3.2 GB
(the separation; 3.4 GB on a 4.5-minute song), Transkun 1.5 GB. `stickler piano` on an own
song (My Immortal, 4:28, on a busy laptop): 1171 notes, `piano.mid` and `piano.wav`, 14.5 min.
Both model workflows set up and run the two adapters on macOS
and Windows; the drum adapters' digests are unchanged.

### Module `piano-notation` (approved 2026-12-06)

> Released with release 16 (2026-12-09).
>
> Status: **approved** by the owner on 2026-12-06 (the three answers at the end); nothing built.
> Proposed by Claude the same day, after the owner's "Können wir auch so weitermachen? Mit was
> anderem?" and the decision to release the piano only when it is finished ("Piano", decision 6). Built on `piano-adapter`:
> `api.transcribe_piano` gives the notes, the pedal and the song's beats.

**Objective.** The piano's notes become sheet music for two staves (the grand staff, decision 1)
after `docs/notation/piano-rules.md`: the hands, up to two voices per hand, note values and ties
that leave the beats visible, rests, the key and the spelling, bars simplified and repeated as
for the drums. MusicXML engraved by Verovio in the apps and by MuseScore for the command line's
PDF, with the same bar map the drums' sheet has (`Engraving.bars`), so `piano-app` can follow the
playback. The drums' sheet stays byte for byte as it is.

**What the spike and today's measurement say** (2026-12-03 and 2026-12-06, the exact mixes,
Transkun on RoFormer's stem, the references' two tracks as the hands):
- **The hands:** the spike's split (each moment's notes go to the hands so that both stay near
  where they were and within a hand's reach) puts 97.7 % (dsmn) and 99.6 % (wid) of the correctly
  detected notes on the right staff; a fixed split at middle C only 79.1 % and 98.3 %.
- **Wrong notes:** Transkun's false notes are few on the exact mixes (104 and 18) and mostly an
  octave off (57 and 15). They do not sound beside their true note at once and more quietly: a rule
  of that kind dropped as many true notes as false ones. What spoiled the spike's "Don't Stop Me
  Now" were single low notes far below the left hand, which pulled the hand down with them.
- **What did not read:** one voice per hand (195 tied chords in "Unfaithful", as a held note
  cannot sit under moving ones), short rests between the bass notes, chords that change size from
  beat to beat.

**Assumptions.**
1. **The grid is the drums':** the beats and downbeats from Beat This!, `bar_layout` (bars from
   the downbeats, a pickup bar), `corrected_grid` and the reader's tempo corrections, compound
   time, and per beat sixteenths or eighth triplets where they fit clearly better (`quantize`'s
   rule; a chord's notes share their beat's grid). One time signature per song, as for the drums.
   Built (task 285): Beat This! misses beats where the band is quiet and the piano plays on
   (What I've Done: five beats in one at 179.6 s, 26 in the song), and the piano's notes there
   shared too few slots (4.5 % of the song's notes lost); the piano's grid fills such gaps with
   even beats where an interval is a whole multiple of the beats around it (a rubato intro, 1.6
   beats, is kept). Every note of both exact mixes then finds its place. The drums' grid is not
   changed.
2. **The hands** are split as in the spike, with two changes: the hand's place follows the median
   of its last notes instead of a running mean, so one stray note does not move it; and a note
   more than an octave outside both hands' recent range, alone at its moment and short (under a
   beat), is dropped as a detection error. The figure: on the exact mixes at least 97 % of the
   correctly detected notes on the right staff, and the dropped notes mostly false ones (more
   than half of them), the note F1 of what is written not lower by more than 0.005.
   Built (task 285, `scripts/piano_notation_check.py`): the median of the last 12 notes, 98.3 %
   (dsmn) and 99.0 % (wid); the spike's running mean 97.1 % and 99.5 %, means and medians of 4 to
   16 notes between 95.1 % and 98.3 %. **No note is dropped:** the rule for stray notes caught no
   false note on the exact mixes, only correct ones (3 to 6), so it failed its own figure and was
   left out. Whether stray low notes remain on the own songs, the owner's PDFs show.
3. **Two voices per hand at most.** A note held for at least a beat while the same hand strikes
   at least two other notes goes into the hand's second voice (upper staff: voice 1 stems up,
   voice 2 stems down; the same on the lower staff); otherwise the hand has one voice and its
   notes of one moment are one chord. Notes of one chord share one written value: the value most
   of them sound (Gould 47, 52). The second voice fills its bar with rests only where it sounds in
   that bar (311–313).
4. **Written lengths:** a chord lasts to the next onset of its voice if it sounds for at least
   half of that time (a convenient length, as the pedal holds it, Gould 337), otherwise as long
   as it sounds, rounded to the grid and at least to the end of its beat's division. Values are
   divided and tied so the beats stay visible, with the exceptions that are one value
   (eighth–quarter–eighth, quarter–half–quarter in 4/4, sixteenth–eighth–sixteenth; 166–171).
   Rests as notes of the same value would be, none across the middle of a 4/4 bar, a whole-bar
   rest for an empty bar (159–162).
5. **Key and spelling, as partitura does them, without partitura in the apps** (decision 1): the
   key signature from the notes' durations per pitch class against the 24 Krumhansl–Kessler
   profiles (the highest correlation; partitura's `estimate_key`); each note's spelling by
   Meredith's ps13 (2006) as partitura 1.9.0 implements it (`ps13s1`: per note, the tonics its
   10 notes before and 40 after support decide its letter name), ported to
   `stickler/spelling.py` with its source and licence (Apache 2.0) named. Its limit, found while
   porting: each tonic's letter is counted from the song's first note, so a far key long after it
   (E major after C major) keeps the first key's letters (A-flat for G-sharp); a step up (C to D)
   is spelled right. Worse, a chromatic or wrongly detected first note skews the whole song (C-sharp
   first in C major: F becomes E-sharp). So the sheet's spelling counts the tonics' letters from
   the estimated key's tonic instead (task 287); a song that starts on its tonic is spelled as
   partitura spells it. On the nine piano transcriptions and references at hand both give the same
   names, none odd, no pitch class spelled two ways (2026-12-06). partitura is a development dependency only: a test compares the
   port note for note with partitura. In the apps it would bring scipy, lxml, xmlschema and
   lark-parser into all seven packages for about 150 lines of numpy. Accidentals written
   explicitly per bar, staff and octave, a tie carrying one over the bar line for the tied note
   only (Gould 78–81).
6. **Clefs and octaves:** treble for the right hand, bass for the left, no change of clef and no
   octave sign in this module; ledger lines as far as the notes go (Gould 32–33: single notes and
   chords on ledger lines show the leap). Measured on the five own songs (task 285): one note of
   about 5,000 needs more than four ledger lines (Don't Stop Me Now, the left hand); no octave
   sign is needed.
7. **Beams and tuplets** as `piano-rules.md` says (one beat per beam where in doubt, the inner
   beam of sixteenths broken at the eighth, a triplet with its own beam), written explicitly
   because Verovio does not beam by itself.
8. **The pedal** (decision 2): a general "Ped." below the first bar where the pedal is down in
   most of the song, no detailed marks (Gould 332–336 prefers the general instruction). The
   pedal's length goes into the written lengths through assumption 4.
9. **Simplify and repeat signs** as for the drums (`simplify`, `_repeat_blocks`), on the bar's
   written notes of both staves together (pitch, slot and value); the same similarity as the
   drums' (0.8) at first, its effect on the five songs reported. Built (task 288): bars are
   compared by where their notes start and which keys, not by how long they are held (a
   pianist lets go of the same figure a little differently each time: with the length, no bar of
   Unfaithful was like another at 0.8; without it, 72 of 102 had a partner); a shared note takes
   the length and loudness it has in most of the group's bars. Effect: 37 of 102 bars (Unfaithful)
   and 44 of 122 (Don't Stop Me Now) take their group's pattern. Repeat signs are rare: equal bars
   seldom follow each other, as the chords change from bar to bar (Don't Stop Me Now 122 → 116
   written bars, Unfaithful none).
10. **The core's interface:** `stickler/piano_notation.py` with
    `engrave_piano(notes, pedal, beats, downbeats, *, title, artist, simplify_bars, repeats,
    divided_in) -> Engraving` (the drums' dataclass: MusicXML, bar map, tempo, metre, notes), and
    `api.notate(audio, instrument="piano", ...)` with `stickler notate --instrument piano`, which
    writes `<song>.piano.musicxml` and its PDF (decision 3; the capability map had the command in
    `piano-benchmark`, which now adds only the figures). `notate`'s default stays the drums, unchanged.

**Commands.**
```bash
uv run stickler notate song.mp3 --instrument piano            # → song.piano.musicxml (+ PDF via MuseScore)
uv run stickler notate song.mp3 --instrument piano --simplify --repeats
uv run python scripts/piano_notation_check.py                 # the figures of assumption 2 on the exact mixes
```

**Project structure (additions).**
```
src/stickler/piano_notation.py     # hands, voices, values, rests, MusicXML
src/stickler/spelling.py           # key (Krumhansl–Kessler) and spelling (ps13, ported from partitura)
src/stickler/notation.py           # shared parts moved out where the piano needs them, unchanged in output
src/stickler/api.py, cli.py        # notate(instrument="piano"), --instrument
scripts/piano_notation_check.py    # hands, dropped notes and kept notes on the exact mixes
tests/test_piano_notation.py       # a test per rule of piano-rules.md
```

**Testing.**
- **Per rule** (hand-made notes on a hand-made grid): the hands (reach, a stray note, crossing
  hands), the voices (a held note under moving ones, chords of one value), values and ties (the
  middle of a 4/4 bar, the three one-value figures, compound time), rests (a whole-bar rest, no
  rest across beats 2 and 3), the key (C major, A minor, F major, E♭ major from scales and
  cadences), spelling (chromatic steps up and down, accidentals per bar, staff and octave, a tie
  over the bar line), beams and triplets. The port of ps13 and the key against partitura (a
  development dependency): the same names note for note on generated note lists (scales,
  chromatic runs, a modulation) and, outside the test suite, on the exact references and the
  five own songs.
- **The MusicXML** is read by Verovio (the app's engraving) and by MuseScore in CI without an
  error; every bar of both staves adds up to its time signature in every voice.
- **The figures** of assumption 2 on the exact mixes, and the notes kept: at least 97 % of the
  transcribed notes are written (the dropped ones counted apart).
- **The drums unchanged:** before the first change to `notation.py`, a snapshot test of the
  drums' MusicXML (hand-made hits: 4/4 with a pickup, 6/8, triplets, simplified with repeat
  signs, both styles); it stays green without a change to its snapshots.
- **The owner's eyes** ("Piano", success criterion 2): the PDFs of the five own songs ("Unfaithful",
  "Don't Stop Me Now", "My Immortal", "Bring Me To Life", the piano version of "Supernova", whose
  song file you would add; the spike kept only its stem), beside the published sheets in `data/`: no octave jumps in the left hand, no rests between every
  bass note.

**Boundaries.**
- **Always:** each rule tested on its own; the drums' sheet, figures and cache unchanged.
- **Ask first:** a new dependency of the core or the apps (partitura stays a development one); chord symbols; octave signs or clef changes;
  fingering, dynamics or articulation.
- **Never:** a figure from a fan MIDI reported as accuracy; notes added that the transcription
  does not have.

**Success criteria.**
1. `stickler notate --instrument piano` writes MusicXML and a PDF for each of the five own songs,
   read without error by Verovio and MuseScore.
2. On the exact mixes: hands ≥ 97 %, notes written ≥ 97 % of the transcribed (no note is dropped
   since task 285, so the F1 of what is written is the transcription's).
3. The owner judges the five PDFs readable (no octave jumps in the left hand, no rests between
   every bass note, a held note under moving ones in its own voice).
4. `scripts/check.sh task` green, the drums' MusicXML unchanged, the `mac` and `win` workflows
   green.

**Result (task 290, 2026-12-06).** On the exact mixes (`scripts/piano_notation_check.py`): hands
98.3 % and 99.0 %, every transcribed note written, note F1 as written 0.8866 and 0.8971 against
0.8861 and 0.8971 as heard. The written notes are placed on the reference's beats: an exact mix
is a rendered piano over another song, and Beat This! follows that song's band, 5 % faster
(Everlong under Don't Stop Me Now) or 4 % slower (Highway to Hell under What I've Done) than
the piano; on its beats the written F1 fell to 0.869 and 0.714, measuring the band, not the
notation. On a real song piano and band share one tempo. `stickler notate --instrument piano`
wrote four of the five own songs (Supernova's song file is missing), Verovio reads all four;
MuseScore is not installed on the machine that wrote them, so criterion 1's MuseScore half and
the owner's judgement (criterion 3) are open. Writing those PDFs outside `scripts/gtk.sh` showed
a black bar down every page: without the Leipzig font, Pango draws the tempo mark's note as a
stand-in box, which cairo embeds as a Type 3 font whose glyph reaches past its bounding box.
The app's PDF now leaves the note out when Leipzig is missing (`stickler_gtk.ui.pdf`); the app
itself always has Leipzig (scripts/gtk.sh, every package).

**Decisions (owner, 2026-12-06).**
1. **Key and spelling built by us** ("Falls es keine Vorteile gibt, selbst bauen"), after asking
   what partitura does and whether it is better: its key is the same Krumhansl–Kessler
   correlation; its spelling (ps13) is better than one key per song with rules, so ps13 is ported
   (assumption 5), with the same quality and without partitura's dependencies in the apps.
2. **The pedal:** a general "Ped." only, no detailed marks ("ja").
3. **`stickler notate --instrument piano` in this module** ("ja").

### Module `piano-benchmark` (approved 2026-12-07)

> Released with release 16 (2026-12-09).
>
> Status: **approved** by the owner on 2026-12-07 ("Ja, alles freigeben", the four answers at the
> end); built (tasks 291–297). Proposed by Claude the same day. Built on `piano-adapter`
> (`roformer_piano+transkun`) and `piano-notation` (the notes on the beat grid).
>
> **Result (2026-12-08, `docs/piano/benchmark.md`): the rule is met.** On `slakh_piano`'s 20 acoustic
> songs, without errors, the app's pipeline reaches a note F1 of **0.913** (limit 0.75); the
> song's own piano 0.977, the whole mix 0.590, the notes as written 0.904. The electric songs are
> incomplete: 0.797 on 4 of 10, as the owner stopped the run there ("Reicht die Messung nicht
> mittlerweile?"). On `piano_mix` (two songs, the same day, on the Bluefin laptop) the app's
> pipeline reaches 0.958, **0.891** and 0.732 at 5, 10.4 and 16 dB: "Piano", success criterion 1
> (0.85 at 10.4 dB) holds. On `no_piano` it writes one note in 12 minutes. On `rwc_piano` it
> agrees with the transcriptions at 0.691 (three songs with drums) and 0.668 (five without) within
> 50 ms, 0.706 and 0.719 within 100 ms; one song at 0.965, the others at 0.50 to 0.68.

**Objective.** Know how good the piano is before the apps show it. Today's figures rest on two
mixes, one level and a piano that belongs to another song than the band around it. This module
puts the piano into the benchmark the drums have (`stickler run`, `eval`, `report`), on songs
where piano and band play the same music, at several levels, and on songs without a piano. It
changes no model and tunes nothing; the drums' benchmark, figures and cache stay as they are.

**What was found** (2026-12-07, read from the projects' pages, APIs and metadata; no audio
or MIDI downloaded).
- **Slakh2100-redux** (Zenodo 4599666, CC BY 4.0): songs rendered from MIDI with sampled
  instruments, 44.1 kHz, mono, with each stem and the MIDI that rendered it, so the reference is
  exact. Every one of the test split's 151 songs has a stem of the class "Piano" and drums. Zenodo
  has one archive of 104 GB. BabySlakh (883 MB) is 16 kHz and so no test for the separator. A
  copy on Hugging Face (`J1mmymm/MIMuT_Data_v2`, revision `3a62b3a`) holds the same layout file by
  file, about 17 MB for a song's mix and piano stem. (Found while building: it has no MIDI for
  Track01889, an electric piano, which is therefore left out. All 110 files taken agree with the
  checksums Hugging Face gives, and in all 30 songs the stem's onsets lie within 10 ms of the MIDI's.)
- **The class "Piano" is not always a piano.** It holds the MIDI programs 0–7, harpsichord and
  clavinet included, and the program does not say what sounds: a "harpsichord" part is played by a
  grand piano, an "electric piano" by a clavinet. The stem's `plugin_name` does. By it, 50 of the
  151 songs have only acoustic pianos, 38 only electric ones, 35 both, 28 a clavinet or harpsichord.
- **RWC Popular** (Zenodo 18656623, CC BY-NC 4.0, open since February 2026): 100 produced pop songs,
  one archive of 4.1 GB. Eight of them name a piano played live, three with a band or drums
  (P051, P066, P070), five without drums. Their MIDI was transcribed after the recording and
  aligned by dynamic time warping, checked by ear (Balke et al., TISMIR 2026); the paper names missing
  and wrong notes and no accuracy in milliseconds. So it is **no exact reference** (decision 2).
  (Checked while building: all eight have the piano in a track of its own, so none is left out;
  P075, counted as without drums, has 19 drum notes.)
- **MulTTiPop** (arXiv 2607.08756, CC BY 4.0): Lakh MIDI warped onto the beats of YouTube audio, which
  it does not ship. Not used: no audio, no stated accuracy within a beat.

**Assumptions.**
1. **Four sets, each for one question:**
   - **`slakh_piano`: how good on whole songs?** 30 songs of the test split: 20 with only acoustic
     pianos, 10 with only electric ones, by `plugin_name`. In the order of their numbers, the first
     that have at least 200 piano notes; chosen before any model runs. The reference is all of a
     song's piano stems together, as the separator gives one piano stem; a key that two of them
     strike within 50 ms is one note, to the later end (added while building, before any run on
     such a song: otherwise Track01904 could reach 0.974 at most).
   - **`piano_mix`: how does the level count?** Rendered pianos under songs without one, as in the
     spike: "Don't Stop Me Now" over "Everlong", "What I've Done" over "Highway to Hell", and
     "Unfaithful" over "Back in Black", each with the piano 5, 10.4 and 16 dB down (the spike's
     definition of the level, taken over from its `mix.py`: the piano's RMS below that of the whole
     mix, over the rendering's length; 10.4 is 10.44, RoFormer's piano in the real "Don't Stop Me
     Now"). Each level is reported apart. The two mixes at 10.4 dB stay byte for byte, so their
     cached results and figures (0.886, 0.897) hold. "Unfaithful" needs a rendering from MuseScore
     like the other two; without it the set has two songs at three levels.
   - **`no_piano`: what is written where there is none?** The three songs under the mixes, alone.
     `piano-app` needs the figure for its page "No Piano Found".
   - **`rwc_piano`: does it hold on real recordings?** RWC Popular's eight songs with a live piano
     (P051, P066, P070, P071, P072, P073, P075, P077), against the piano track of their aligned MIDI.
     Reported under its own heading as **agreement with a transcription**, not as accuracy, the
     three songs with drums apart from the five without. First to check: whether the MIDI keeps the
     piano in a track of its own; a song where it does not is left out and named.
2. **Three pipelines:** `oracle+transkun` (the song's own piano stem: the transcriber alone),
   `roformer_piano+transkun` (the app), `none+transkun` (no separation). The difference between the
   first two is what the separation costs. `no_piano` runs the app's pipeline only; `rwc_piano` has no
   stems and so no `oracle`.
3. **The score is a note's, not a drum class's.** Two schemes, both from `mir_eval`: `onset` (pitch,
   onset within 50 ms) and `offset` (also the end, within 50 ms or 20 % of the note's length). Their
   "classes" are four registers: below C3, C3–B3, C4–B4, C5 and above. A match needs the same pitch,
   so the registers add up to the whole, and `metrics.csv` and `summary.csv` keep their form. The
   piano's main figure is the **note F1** over all notes (the drums' micro-F1); the mean of the
   registers is not reported. `rwc_piano` gets `onset` at 50 and at 100 ms, as its alignment's
   accuracy is not known. Beside the note F1: the mean over the songs and the weakest song, as a
   few long songs can hide a bad one.
4. **`onset` decides, `offset` is only reported.** A pianist's pedal holds notes beyond the key, and
   references differ in whether a note ends with the key or the pedal. The oracle shows which one
   Transkun follows; the report names it. For that, a third scheme (`offset_pedal`, added while
   building) ends the reference's notes with the pedal; 11 of the 30 songs use it.
5. **The time offset** between MIDI and audio is measured, not assumed: for `piano_mix` per
   rendering, as `piano-measure` does; for `slakh_piano` one value for the whole set (the median
   deviation of the oracle's matched notes), so no song is moved to fit its own result, also not
   when `eval --only` scores it alone. `rwc_piano`
   is taken as it was aligned.
6. **The notes as written** (`roformer_piano+transkun@grid`): placed on Beat This!'s beats by
   `piano_notation.fill_gaps` and `place`, then scored in seconds. `piano-notation` could only use
   the reference's own beats, because its mixes have a band at another tempo. In Slakh piano and band
   share one, so this is the first figure for the sheet on the beats a reader gets. For
   `slakh_piano` only. (Built as `piano_notation.as_written`, which takes the sheet's own grid, so
   a song in compound time is placed on it as the sheet does. It is the sheet without "simplify",
   which the apps have on: that costs up to another 0.02 in F1, measured on the references.)
7. **What the figures do not say**, named in the report: Slakh is synthesized and mono, and gives its
   stems a similar loudness, where a real mix has a stereo image and a mixer's hand; its songs are
   MIDI arrangements, not recordings. What BS-Roformer-SW was trained on is unknown (ADR 0004), so it
   may have seen Slakh.
8. **Where the data comes from:** `stickler fetch slakh_piano` takes only the chosen songs' files
   from the Hugging Face copy at the pinned revision (about 0.5 GB) and checks each against a
   SHA-256 list in the repository, written at the first download (decision 1). `stickler fetch
   piano_mix` builds the mixes from the files in `data/piano-measure/input/` and the own songs.
   `stickler fetch rwc_piano` downloads `RWC-P.zip` from Zenodo (4.1 GB), checks its MD5, keeps the
   eight songs and deletes the archive, as ENST's fetch does; the MIDI comes from
   `rwc-music/rwc-annotations` at a pinned commit. Audio and MIDI stay in `data/`, never in the
   repository.
9. **The runs** take about ten hours on the laptop, one night: 6.5 for `slakh_piano`, 1.5 for
   `piano_mix`, half an hour for `no_piano`, 1.5 for `rwc_piano` (from the measured 2.15 and 0.33
   times the song's length). No rented GPU; `stickler remote` refuses a piano config and says so.

**How it fits the code.**
- A config names its instrument (`instrument: piano`, default `drums`); it picks the scoring and the
  report's words. A config that mixes instruments is refused, as a pipeline is.
- The runner's `oracle` takes the track's stem of that instrument.
- The scoring moves from `scripts/piano_measure.py` into the core (`stickler/piano_score.py`); both
  piano scripts import it from there, and their figures do not change. It loads `mir_eval` only when
  it scores, as the packaged apps ship without it (`packaging`; a test guards it).
- Four configs, as the sets need different pipelines: `config/piano.yaml` (`slakh_piano`, with
  `grid`), `config/piano_mix.yaml`, `config/piano_none.yaml`, `config/piano_rwc.yaml`. The
  separator's time limit is `{factor: 10, min: 600}` (`piano-adapter`, assumption 3).

**Commands.**
```bash
uv run stickler fetch slakh_piano                     # 30 songs, about 0.5 GB
uv run stickler fetch piano_mix                       # builds the mixes from data/
uv run stickler fetch rwc_piano                       # 8 songs out of a 4.1 GB archive
uv run stickler run  --config config/piano.yaml       # about 6.5 h on the laptop, cached
uv run stickler eval --config config/piano.yaml       # → results/piano/metrics.csv, summary.csv
uv run stickler report                                # the piano's sections beside the drums'
```

**Project structure (additions).**
```
src/stickler/piano_score.py            # notes, matching, registers, offset (from piano_measure.py)
src/stickler/datasets/slakh_piano.py   # fetch, tracks, reference; its list of songs with SHA-256
src/stickler/datasets/piano_mix.py     # the mixes at three levels; the songs without a piano
src/stickler/datasets/rwc_piano.py     # fetch, tracks, the piano's track of the aligned MIDI
src/stickler/runner.py, api.py         # the config's instrument, the oracle's stem, the scoring
src/stickler/report.py                 # note F1, registers, mean and weakest song
config/piano.yaml, piano_mix.yaml, piano_none.yaml, piano_rwc.yaml
docs/piano/benchmark.md                # the figures and how to read them
tests/test_piano_score.py, test_slakh_piano.py, test_piano_mix.py, test_rwc_piano.py
```

**Testing.**
- **The score**, on hand-made notes: a hit, a wrong octave, a note 60 ms late, a right onset with a
  wrong end; the registers add up to the whole; a song without reference notes; the shift for the
  whole set.
- **The choice of songs**, on hand-made `metadata.yaml`: acoustic, electric, both, a clavinet behind
  an electric piano's program, too few notes; the same list on every run.
- **The fetches** against a local folder: a wrong SHA-256 or MD5 refused, a second call downloads
  nothing; RWC's piano track found by its program, a song without one left out and named.
- **The mixes:** the piano's level is the one asked for, nothing clips.
- **Nothing else moves:** the drums' `metrics.csv` and `summary.csv` from the cache are byte for byte
  as before; `piano_measure.py` gives the figures in `docs/piano/measure.md`; every adapter's digest
  is unchanged.

**Decision rule** (fixed before the figures).
- "Piano", success criterion 1 holds if the app's pipeline reaches a note F1 of at least 0.85 on the
  mixes at 10.4 dB. It does today on two; the third is new.
- On `slakh_piano`'s acoustic songs the app's pipeline should reach at least **0.75** (decision 3).
  If it does, `piano-app` is specified next. If not, the figures go to the owner before any app is
  touched: what is lost, by register and level, and whether the separation or the transcriber
  loses it.
- The electric songs, the other levels, `no_piano` and `rwc_piano` are reported without a limit.
- A failed song drops out of a figure, which can raise it. So the rule is applied only to a figure
  without errors; the report calls any other one incomplete.

**Boundaries.**
- **Always:** songs, pipelines and limits fixed before the first run; synthesized, rendered and real
  recordings reported apart, never as one mean.
- **Ask first:** another dataset or model; a rented GPU; more songs than these.
- **Never:** a threshold or a rule of the notation tuned on these songs (they would stop being a
  test); audio, MIDI or stems in the repository; a figure from a reference that does not fit the audio
  exactly reported as accuracy.

**Success criteria.**
1. `stickler run`, `eval` and `report` give the four sets' figures from a fresh `data/` folder (the
   mixes from the owner's files).
2. `docs/piano/benchmark.md` says how good the piano is, what the separation costs, how the level and
   the register count, what the sheet loses on Beat This!'s beats, how many notes are written where
   no piano plays, and how far the real recordings agree with their transcriptions.
3. The decision rule gives an answer, or the figures are put to the owner.
4. The drums' figures unchanged; `scripts/check.sh task` green.

**Decisions (owner, 2026-12-07).** The four questions as the proposal asked them, answered together
("Ja, alles freigeben"):
1. **Slakh from the Hugging Face copy:** yes, 0.5 GB instead of 104 GB. The copy is not the authors'
   own; its files cannot be checked one by one against Zenodo, which gives only the whole archive's
   checksum. The SHA-256 list keeps them from changing later, and a stem that did not fit its MIDI
   would show in the oracle's figure.
2. **RWC's eight songs with a live piano:** yes, as a fourth set (`rwc_piano`), apart from the others,
   without a limit and not as accuracy. Without it, no figure would come from a real recording.
3. **The limit for going on to the apps:** a note F1 of 0.75 on `slakh_piano`'s acoustic songs. It is a
   judgement, not a measured value: lower than the mixes' 0.85, because a song's bass, guitar and
   organ play in the piano's harmony there and are harder to tell apart from it.
4. **The apps may fetch BS-Roformer-SW** for the piano, although its weights' licence is unclear:
   "Eine unbekannte Lizenz ist kein Ausschlussgrund", a rule for every model (ADR 0002). ADR 0004 had
   called the checkpoint unsuitable for a published app; it is changed. As for every model: the app
   downloads it with the user's consent, Stickler never ships it.

### Module `piano-app` (approved 2026-12-07)

> Released with release 16 (2026-12-09).
>
> Status: **approved** by the owner on 2026-12-07 (the five answers at the end); being built (tasks 298
> to 312).
> The screens were approved the same day ("Ja, passt so"; GTK 14 to 19, Mac M14 to M18, Windows W14
> to W18 in `docs/design/`).
> **Built before the benchmark's figures** (owner, 2026-12-07: "Und bau mit der App jetzt, so weit
> du kommst"): the rule below no longer holds back the building. It still holds back the release:
> below 0.75 the figures go to the owner before the piano ships. **Met on 2026-12-08 with 0.913.**
> Proposed by Claude the same day, after the owner's "Kannst du schon piano-app anfangen?", before
> `piano-benchmark`'s figures: the design canvases come first, and no app is touched until its
> decision rule has given its answer (a note F1 of at least 0.75 on `slakh_piano`'s acoustic
> songs). Built on "Piano" ("In the apps" and decisions 4 to 6), `piano-adapter` and
> `piano-notation`.

**Objective.** The reader of a song's drum sheet switches to "Piano" and gets the piano of the same
song on two staves: to read, play along with, correct, print and export, in the GTK, Mac and
Windows apps. Who never switches notices nothing: no download, no waiting, the same sheet.

**What the code says today (read 2026-12-07).** What works as it is, and what would go wrong:
1. `api.notate(instrument="piano")` gives the same `Notation` as the drums (bars, tempo, metre,
   corrections, `empty` with `"no_piano"`), and `api.mode_ready("piano")` names the missing models.
   `engraving.py` draws a bar's rectangle around all its staves, so the marker and a click on a bar
   need no change.
2. **One job at a time.** A drum analysis takes a minute or two and fills the window. The piano takes
   about 10 minutes for a 4-minute song on the development laptop and several times that on a slower
   computer.
3. **"Not Now", "Cancel" and a finished download lead to the empty window**, right at the first
   start. At the piano's download they would throw the open song away.
4. **The files in the app's cache are named by song** (`score_path`, `hits_path`): the piano would
   overwrite the drums'. The save dialogs would propose the same names for both, too.
5. **The drums' notation style** goes into every `notate` call of the app; the piano refuses "Behind
   Bars (Gould)" with an error, so a reader with that setting would get no piano at all.
6. **Compound time is detected per instrument**, from the drums' hits and from the piano's notes: one
   song could be in 4/4 for the drums and in 12/8 for the piano.
7. **A backup keeps no separated stems** (63 MB for a 4-minute song), and Transkun's result is filed
   under the stem's content. After a restore the piano would have to be separated again.
8. **`roformer_piano`'s download fails behind a company's TLS proxy** (found on the owner's Windows PC,
   2026-12-07: audio-separator trusts only certifi's certificates). Beat This! has a way around it
   since task 189, this adapter does not.

**Scope.**
1. **The switch "Drums | Piano"** in the header, as decided ("Piano", decision 4), with the menu items
   and Ctrl+1 and Ctrl+2 (⌘1, ⌘2). It shows whenever a song's result is open, also on "No Drums
   Found", which also has a button "Write the Piano" (decision 2). A song always opens with its drums. Each side keeps
   its sheet, so switching back and forth is immediate; the song goes on playing at its place. In a
   narrow GTK window, where the header has no room, it gets a bar of its own under the header; at a
   middle width (up to 760) "Open" and "Export" become icons first, as the German labels beside the
   switch need 720.
2. **The first switch asks before it downloads.** With models missing, the consent page names
   BS-RoFormer (1.3 GB and 0.7 GB, 2 GB together) and Transkun (1 GB), what each does and "Licence unknown" (owner,
   2026-12-08, trying the app: shorter than "The licence of its trained model is not stated."), 3 GB
   together. Its heading is not "Welcome to Stickler", and it
   has no box for updates. "Not Now" and "Cancel" lead back to the drums' sheet; after the download the
   piano's analysis starts by itself. The consent of the first start does not count for it, and an
   interrupted piano download does not go on at the next start but at the next switch.
3. **The analysis** shows the step list: "Separate the piano", "Detect the notes", "Find the beat and
   the bars" (from the cache), "Write the notes". The first step says how long it takes. The estimate
   comes from this computer's own earlier piano analyses (`meta.json` has the seconds); without one,
   from the laptop's figures, with the words that a slower computer takes longer. The song can be
   played meanwhile, as on an empty sheet: "Notes" and "Both" and the bars are off until there are
   notes.
4. **The reader can go on with the drums meanwhile** (decision 1): switching back shows the drums'
   sheet with playback and corrections, the switch marks the piano as being written, and a notice says
   when it is ready, or, with a sheet without notes, what its page says ("No Piano Found"; since
   2026-12-08). The controller gets a second place for this one job. The drum track's export
   waits until it is done (two models at once need too much memory). Another song, "Close Song" and
   quitting cancel it, as they cancel every job.
5. **Corrections.** Tempo, beats per bar, the first "one", "Beat divided in", "Simplify" and "Repeat
   signs" are one set per song for both instruments (decision 3), stored as today. A change made on
   one sheet is on the other when it is shown. The row "Notation" (Compact, Gould) is the drums' and
   hidden for the piano, and the piano's analysis is never given the style. **Compound time:** one
   answer per song, the drums' where there is a drum sheet, else the piano's. First the own songs are
   counted where the two differ; if none does, the rule still stands, with a test. Counted 2026-12-08
   (before the rule on the beat level): none of the 28 differs.
6. **Hearing the notes:** `api.render_notes` writes the piano's notes as a WAV as long as the song: a
   plain tone of decaying harmonics, louder for a higher velocity, held as long as the key or the
   pedal, set above the song as the clicks are. The playback bar reads "Song · Notes · Both" and
   "Detected notes"; the volume is the one the hits have.
7. **No piano:** "No Piano Found" when no note was heard, or so few that they are bleed from other
   instruments (the band version of "Supernova" gave 11). The limit, in notes per minute, is set from
   `no_piano`'s figures, which were planned for it (decision 4). "No Beat Found" gets a piano wording.
   **The limit (2026-12-08): 10 notes per minute.** `no_piano` gives 0.2 ("Everlong", one note), 0 and
   0. Of six more own songs "Everybody Wants to Rule the World", "No One Knows" and "Seven Nation
   Army" give 0, "Believer" 7.2, "Something" 45 and "In the End" 56. The 24 notes of "Believer" are
   bleed (all but one shorter than 0.1 s, the stem 33 dB below the song), so the provisional 5 was
   too low. What the limit cannot see: many short notes. Of the 132 in "Something" only 10 are longer
   than 0.1 s; it gets a sheet.
8. **Export:** PDF and MusicXML of the shown sheet, the piano's named "Song (piano)"; "Piano Track…" in
   place of "Drum Track…", without a wait, because the stem is already there (if it is not, after a
   restore, the cost is said first, as for the drums).
9. **Backup:** the core notes which stem a song's separation gave (its SHA-1, a small file beside it).
   The backup takes that file, not the stem, and `transcribe_piano` finds Transkun's result through it.
   A restored piano sheet is there at once.
10. **The proxy:** `roformer_piano`'s setup trusts the system's certificates too, as Beat This!'s does;
    checking stays on. Its digest pair goes into `digests.yaml`, as no result changes.
11. **The bridge:** `analysing`, `result`, `consent`, `setting_up`, `setup_failed`, `exporting` and
    `failed` name their `instrument`; `result` has what the switch shows (which side, which one is being
    written); new commands `show_instrument`, `piano_track_cost` and `export_piano_track`.
    `docs/bridge.md` first, as always. Fields are only added, so the protocol stays 1.
12. **Texts** in English, German, Spanish and French: the pages' headings per instrument ("Writing the
    Piano Part"), everything above. The empty window's and the About text's words belong to
    `multi-instrument-look`, which comes with the same release.
13. **The packages** already ship every adapter's sources; the bundle checks name the piano's two as
    needed. `docs/requirements.md`, the guides and the website's figures on download, memory (3.4 GB)
    and time follow; what describes the released app (README, guides, website) is changed with the
    release.
    **The Flatpak's Python** (found 2026-12-07 while building): its settings allowed `uv` the
    runtime's Python 3.14 alone, and `roformer_piano` needs 3.12, so the piano could never have
    been set up there. The manifest now says `UV_PYTHON_PREFERENCE=system` and
    `UV_PYTHON_DOWNLOADS=automatic`: the runtime's Python where it fits, a Python 3.12 of about
    100 MB for the piano, downloaded after the piano's consent into Stickler's data folder
    (`UV_PYTHON_INSTALL_DIR`), where "Remove Downloaded Models…" removes it. The sandbox's
    permissions stay as they are. The other packages let `uv` bring its Pythons already.

**Order of work.** The design canvases (the piano's sheet with the switch, its consent, its analysis,
the drums while the piano is written, "No Piano Found", each for GTK, Mac and Windows, light and dark,
and the narrow GTK window); the core and the bridge; then GTK, Windows and Mac, each with its own
check.

**Testing.**
- Core and controller, with fake adapters: the first switch asks; "Not Now", "Cancel", a failed and a
  finished download end where scope 2 says; the drums' corrections run while the piano is written;
  another song cancels both; the Gould setting does not reach the piano; the files of the two
  instruments never share a name; one answer on compound time.
- `render_notes`: as long as the song, a tone at each note's pitch and time, nothing clips.
- A backup restored into empty folders gives the piano's sheet without a model running.
- The bridge's document test; SticklerCore on the Mac and Windows decode the new fields and their
  absence; widget tests and screenshots of every new screen in all three apps.
- **The drums unchanged:** MusicXML, clicks, cache keys and exports of the test songs byte for byte.
- The owner's check in each app with a song with a piano, one without, and one without drums.

**Boundaries.**
- **Always:** the core decides, the apps draw; no download without the consent for exactly these
  models; checking certificates stays on.
- **Ask first:** a faster or second piano model; a progress bar inside the separation; a key
  correction; a SoundFont; both instruments on one page.
- **Never:** the piano's models at the first start; the drums' sheet slower or different because of
  the piano; weights in a package.

**Success criteria.**
1. In each app, from a fresh install: open a song, switch to the piano, agree, and get its sheet;
   switch back and forth without waiting; play, correct, print and export both.
2. A song without a piano says so; a song without drums gives its piano.
3. Who never switches downloads nothing more than with release 15.
4. `scripts/check.sh task`, the `mac` and `win` workflows green; the owner's check in all three apps.

**Decisions (owner, 2026-12-07: "Ja, alle fünf so").** The five questions as the proposal asked them,
each answered as recommended:
1. **The drums can be used while the piano is written** (scope 4). It is more work in the core than a
   window that waits, but the wait is 10 minutes and more.
2. **"No Drums Found" gets a second button, "Write the Piano"**, beside the switch, which is easily
   missed there.
3. **One set of corrections for both instruments**, "Simplify" and "Repeat signs" included: simpler to
   understand, and the stored files stay as they are. The price: who wants the piano with every
   detail gets the drums so, too.
4. **Few notes count as "No Piano Found"**, with a limit from `no_piano`'s figures. They need the three
   songs without a piano ("Everlong", "Highway to Hell", "Back in Black"; task 297).
5. **The separated piano stays on the disk** (about 63 MB for a 4-minute song), so that "Piano Track…"
   is immediate; "Remove Downloaded Models…" removes the stems with the other results.

## FlatPark (module `flatpark`, decided 2026-12-09)

> Status: **approved** by the owner on 2026-12-09 ("Dann nehmen wir das so auf und implementieren
> Flatpark vor Flathub"), after the evaluation in `tasks/todo.md`. ADR 0010. Tasks 313–318.
> Scope 1 to 3 are built and in release 17 (2026-12-10). Scope 4: the pull request
> (flatpark/flatpark#1984) was merged by FlatPark's core maintainer on 2026-12-11 and Stickler is
> listed (`flatpark ng.tshia.Stickler//stable`, release 17). Scope 5 and 6 go into release 18
> (owner, 2026-12-11: "die Vorschläge direkt für den kommenden Release angehen").
> Changes module `packaging`, assumption 1: Flathub is no longer the next store.
>
> **Change 2026-12-11 (scope 6):** with the merge, FlatPark's maintainer suggested a download of
> our own for the package instead of the `.deb` (one archive per Python, PyYAML inside, the
> Python tag in its name, the wheels' `.dist-info` and uv's licences kept, an aarch64 archive
> some day, one download size in the MetaInfo and the PR). Assumption 2 now describes that
> archive; the `.deb` stays as it is for Ubuntu and Fedora. aarch64 is not part of it (decision 1
> below).

**Objective.** Someone on Linux installs Stickler from a Flatpak remote and gets every release
through `flatpak update` or their Software app, without downloading a file from GitHub.

**Assumptions.**
1. **FlatPark** (flatpark.org, github.com/flatpark/flatpark, MIT, checked 2026-12-09) is a
   community remote that never builds from source: a package wraps the developer's official
   Linux download as `extra-data`, pinned by SHA-256 and size, fetched from GitHub at install
   time and unpacked by the package's `apply_extra`. AI-written apps and agent-written packages
   are allowed there; Flathub's rule against them (module `packaging`) does not apply.
2. **The download is our Linux archive for one Python** (from release 18; scope 6), on
   `org.gnome.Platform//51`, the runtime of our own Flatpak: the runtime brings Python 3.14,
   PyGObject, GTK, libadwaita, librsvg, GStreamer and ffmpeg. The archive
   `Stickler-<n>-x86_64-cp314.tar.gz`, a release asset built by `scripts/linux_packages.py` in
   the same job as the `.deb`, brings everything else, under one top folder
   `Stickler-<n>-x86_64-cp314/`:
   - `lib/stickler/`: the app's packages and every wheel it needs for that Python, PyYAML
     included, unpacked side by side with their `.dist-info` folders (one folder on `sys.path`;
     `prefix()` finds `<prefix>/lib/stickler/stickler_app` as in the `.deb`);
   - `lib/stickler/bin/uv`;
   - `share/`: the adapters' sources, Leipzig, icons, translations, the MetaInfo and desktop
     file, and the licences (ours and uv's MIT and Apache-2.0).

   The Python tag is in the name. When GNOME's runtime moves to a new Python, the release
   publishes an archive for each of the two Pythons for a release or two, so FlatPark can switch
   the runtime and the asset in one PR (`TARBALL_PYTHONS` in `scripts/linux_packages.py`). Up to
   release 17 the package unpacked the `.deb`, which carries two Pythons' wheels (3.14 and 3.15,
   about 86 MB each) and takes PyYAML from the system, so its cp314 wheel from PyPI was a second
   `extra-data` and the resolver read `uv.lock`; installed it took about 216 MB, the archive
   about 130 MB. Not the AppImage: it brings a second GTK and Python and would not follow the
   runtime's updates.
3. **The package is ours**, kept in `packaging/flatpark/ng.tshia.Stickler/` as it goes to
   FlatPark's `registry/`: the manifest, `apply_extra`, the launcher, `flatpark.yml`, the
   `resolve-update.sh` that finds the newest archive. Its permissions are exactly our Flatpak's
   (a test compares them), and so are uv's settings. App id `ng.tshia.Stickler`, branch
   `stable`.
4. **Two changes in the app:**
   - `stickler_app.prefix()` knows the `.deb`'s layout (`<prefix>/lib/stickler/stickler_app`),
     so translations and icons are found under the unpacked tree (`/app/extra/...`) as under
     `/usr`. For the `.deb` itself nothing changes (the result is `/usr`, as `sys.prefix`).
   - **Check for updates** tells a Flatpak installed from a remote (its branch is not our
     bundle's `master`, read from `/.flatpak-info`) to update through the Software app or
     `flatpak update`, instead of downloading `Stickler-N.flatpak`. Its dialog has "Close" only,
     no "Open Download Page" (owner, 2026-12-09, found in the trial: the button opened GitHub's
     release page, where there is nothing to take for it).
5. **Leipzig** reaches fontconfig through the package's own `fonts.conf` (`FONTCONFIG_FILE`):
   the runtime's configuration plus the unpacked font folder. Not a link under
   `/app/share/fonts`: a user of our own Flatpak has a fontconfig cache of that folder in
   `~/.var/app/ng.tshia.Stickler`, and it hid the link in the trial (2026-12-09).
6. **Updates:** FlatPark checks our releases twice a day. Its `publish-action`
   (flatpark/publish-action, pinned by commit) makes it minutes: a workflow of its own,
   `.github/workflows/flatpark.yml`, on `release: published`, with `continue-on-error`, so a
   FlatPark hiccup never fails a release. Not a job in `release.yml`: that runs on the tag and
   leaves a draft, and FlatPark takes only a published release; we publish it by hand with the
   notes (ADR 0006), which starts the workflow, as the event does not come from the workflow's
   own token.
7. **The submission** is a pull request to flatpark/flatpark from the owner's account, opened
   only on the owner's OK; the owner's own PR is the public "yes" that gives the
   "developer-approved" shield.

**Scope.**
1. The two app changes, with tests and the new text in German, Spanish and French.
2. The package in `packaging/flatpark/`, with a test that its permissions and uv settings equal
   `packaging/flatpak/ng.tshia.Stickler.yml`'s.
3. A local build from a `.deb` built from this commit, installed from a local repository:
   setup assistant, a song analysed, played and exported, translations, icons, Leipzig in the
   PDF.
4. After the next release (which carries the app changes): the PR to FlatPark with the
   release's `.deb`.
5. Once listed: `publish-action` (assumption 6); the README, the website and the release
   notes name FlatPark beside the `.flatpak` file. Since 2026-12-15 (owner) the button of the
   website's Flatpak row leads to FlatPark; the file is a link beside its command.
6. **The archive** (assumption 2), in release 18: built and checked in the `linux-packages` job
   (every wheel's files and `.dist-info` and uv's licences in it, the app imports from it with
   the runner's Python 3.14 alone), attached to the release; the package switched to it (one
   `extra-data`, an `apply_extra` that unpacks one tar, a launcher that puts one folder on
   `sys.path`, a resolver that looks up one asset), tried locally as in scope 3, and pinned to
   release 18's archive once it is published. The PR that brings it to FlatPark is the owner's
   to open (boundaries). Its description names the same first download as the MetaInfo, about
   1.8 GB for the drums (the PR #1984's "about 4 GB" was wrong), and about 3 GB more for the
   piano.
7. **The package is tested before the release is a draft** (Task 335, release 19; extended
   2026-12-15): the `flatpark-package` job of `release.yml` builds, installs and starts the
   package with the run's own archive (`scripts/flatpark_check.py`: `prepare`, `launcher`
   without a display, `bridge` to A4 pages). It is a matrix of two entries, `ours`
   (`packaging/flatpark/`, FlatPark's check script at a pinned commit) and `flatpark`
   (FlatPark's own copy and check script, fetched by `flatpark_check.py fetch` at the head of
   their default branch, resolved to one commit that is logged), neither stopping the other; a
   failure of either stops the draft. The app's sandbox in these checks has no display socket.
   Since FlatPark's 8fd6d8c (2026-12-24) their script downloads from no local address: for that
   step the manifest names the archive as `file://`, which their `FLATPARK_ALLOW_FILE_PINS=1`
   allows (2026-12-28).
8. **The release notes reach FlatPark** (owner, 2026-12-29: "Bei Flatpark bräuchten wir für die
   nächste Version noch die Release notes. Bitte auch zukünftig beachten"). FlatPark's update
   writes the `<release>` entry itself, from what `resolve-update.sh` prints; ours printed no
   `releaseNotes`, so release 20 stood there with an empty `<description>` (17 to 19 had been
   written by hand). The resolver now reads the release's `<description>` from our MetaInfo at
   the tag, the same words as What's New, and prints its body. Without notes the update still goes
   out. It works from the first release published after FlatPark has taken over the new resolver.

**Decisions.**
1. **No aarch64 archive in release 18** (my proposal, 2026-12-11; the owner may overrule it):
   Stickler has never run on ARM Linux. The app's wheels exist for it, but each model's
   environment (`uv.lock` per adapter, PyTorch's indexes, the ADTOF and Transkun builds) would
   have to be checked on ARM, and we have no ARM machine but CI's. A task of its own once the
   owner wants it; then the resolver gets a second architecture. Done after release 21 (module
   `linux-arm`): one archive per architecture, under one filename.

**Boundaries.**
- **Always:** the package grants what our Flatpak grants, no more; pinned checksums.
- **Ask first:** opening the pull request, any post on FlatPark; more permissions.
- **Never:** a package that rebuilds Stickler; a second app id.

**Success criteria.**
1. `flatpak install flatpark ng.tshia.Stickler` gives a Stickler that sets up its models,
   analyses, plays and exports a song, in German where the system is German.
2. A new release reaches it through `flatpak update` without anyone touching the package.
3. Its "Check for Updates…" names `flatpak update`, not a file, and offers no download page.

## Play without your instrument, and uncertain notes (release 18; approved 2026-12-10)

> Status: **approved** by the owner on 2026-12-10. He chose both for the next release ("soll
> beides ins nächste Release"), after a look at Hannes Software's Backbeat Forge and Keys Forge
> (hannes-software.com: a mixer without the own instrument, and hits shown with their
> confidence), and answered the four questions below the same day. The trial and the measurement
> of the scope's first step still decide whether each part is built as written.
> Built and in release 18 (2026-12-11), "Your band, minus you"; the owner's hand checks passed
> the same day (GTK driven by Claude on the Bluefin laptop, the Mac switch on a real Mac by the
> owner, playback heard by the owner).

**Objective.** Someone who practises hears the song without the instrument they play, and sees
which notes of the sheet Stickler is less sure of.

**What the code says today (read 2026-12-10).**
1. Playback mixes two sources, the song and the hits as clicks; `playback.HEAR` is
   `song | hits | both`, in the GTK app, on the Mac and on Windows (module `playback`, "Mac
   playback", `win-playback`). "Loops, slower playback, muting single drums" are "Not Doing"
   there; this module mutes the whole instrument, not single drums, and leaves the other two out.
2. Fast does not separate the drums. The drum-track export separates them on demand with Demucs
   (`controller.export_drum_track`): about 1.2 GB once, then about 1.84 s per second of song
   on the development laptop, said before it starts (`exports.drum_track_cost`). The Demucs
   adapter writes the drum stem only (`drums.wav`).
3. The piano's analysis leaves its separated piano in the cache (`api.piano_stem`); after a
   restored backup it is gone and is separated again on demand.
4. ADTOF writes every hit at velocity 100, so a hit carries no measure of certainty. But the
   adapter already saves the frame activations (`activations.npz`, 100 frames per second, five
   classes), in the benchmark's cache and in the app's: the value at a hit's peak is there for
   every analysed song, without running the model again and without a change to the adapter
   (its cache key stays).
5. Transkun gives a velocity per note, which is how hard the key was pressed, not how sure the
   model is.
6. `notation.to_musicxml(..., ghost_velocity=...)` can parenthesize quiet hits, but the apps
   pass no threshold ("Ghost notes from the onset level" in `tasks/todo.md`: a level per hit is
   the open point there too).

**Assumptions.**
1. **The song without the instrument is the song minus the separated stem**, computed in the
   core from the song and the stem that is in the cache; no adapter changes, so no cache key
   moves. The trial of 2026-12-10 (three own songs without their drums, two mixed songs
   without their piano, from the benchmark's cache): the owner listened and said "hört sich gut
   an", so it is built this way. Song and stem line up to the sample; the difference went over
   full scale in two of the three drum songs (peak 1.30 and 1.26), so the level is lowered
   where it would, never clipped.
2. **Drums:** the first time for a song it costs what the drum-track export costs, with the same
   question before it starts; after that the stem is in the cache and it is at once. **Piano:**
   at once after the analysis.
3. **Uncertain is measured, not guessed:** the limit comes from the benchmark's cache (MDB,
   ENST-Drums, the own songs): how often a hit is right, by the activation at its peak and by
   class. Measured on 2026-12-10 (`docs/uncertain-notes.md`): it separates them, in every
   class and on all three sets, so this part is built. The limits are decision 5.
4. **Drums only for the uncertain notes** in this release (item 5 above); the piano's sheet
   stays as it is.
5. **In every app**, as every feature since release 11.

**Decisions (owner, 2026-12-10).**
1. *How to choose it:* a switch of its own beside "Song · Hits · Both" ("Without Drums" /
   "Without Piano"), because the song without the drums and the clicks are wanted together as
   often as apart; not a fourth choice in the row ("ja, wie du gesagt hast").
2. *Exporting it:* yes, "Song without Drums" (and "without Piano") beside the instrument's track
   in Export, as FLAC or WAV; it is the same file ("ja").
3. *How an uncertain note looks:* paler on the screen ("blass ist prima"), with a switch
   "Uncertain Notes" in the corrections, off in the PDF and never in the MusicXML (it has no
   place for it).
4. *Drums only, and no ghost notes with it* ("sehe ich auch so"): the piano's sheet shows no
   uncertain notes (assumption 4), and ghost notes stay out of this release; they need a level
   per hit from the audio, not the model's certainty. The measurement of assumption 3 shows
   whether the activation helps there too.

5. *One limit per class* (owner, 2026-12-10: "Macht nicht eine Grenze pro Instrument mehr
   Sinn?", then "ja" to the figures): a note is uncertain when the activation at its peak is
   below 0.6 for kick, snare and hi-hat, below 0.7 for the toms and below 0.8 for the cymbals.
   The rule behind it: pale as long as fewer than 70 % of the own songs' hits in that band of
   activation are right. On the own songs that marks 25.4 % of the notes, 49 % of them right
   against 88 % of the rest (one limit of 0.6 for all: 19.5 %, 46 %, 86 %). The classes are
   ADTOF's five; single toms, or crash against ride, have no limit of their own. With 0.8, 57 %
   of the cymbals' notes are pale; the owner looks at a real sheet once it is built and may
   take 0.7 there.

6. *A written note that stands for several hits* (repeats, simplified bars; owner, 2026-12-10:
   "Wie du empfohlen hast"): it is uncertain when more than half of its hits are. One weak pass
   does not turn a note pale that was clear in the others.
7. *Songs analysed before the activations were saved* have none in their cache entry and show
   no uncertain notes until they are analysed again (told to the owner on 2026-12-10, no
   objection).

**The screens (owner, 2026-12-10: "Die Entwürfe sehen gut aus").** Drafted on the three
canvases and copied to `docs/design/`: GTK 20–23, Mac M19–M22, Windows W19–W22.
8. *The toggle* "Without Drums" / "Without Piano" sits right of "Song · Hits · Both" and is
   filled with the accent when on; its label follows the sheet shown. On the Mac it is also a
   checkable item in the Controls menu, on Windows in the Playback menu, below the three
   choices.
9. *It is off again* when another song is opened or the other instrument is shown (owner,
   2026-12-10, as recommended): no song starts with a separation and its cost question.
10. *With "Hits"* no song is heard, so the toggle is greyed out there and keeps its state for
    "Song" and "Both" (owner, 2026-12-10, as recommended).
11. *The question before the first separation* of the drums is "Play Without the Drums?" with
    the drum-track export's cost text and "Afterwards the song plays without its drums at once.";
    buttons Cancel and "Separate the Drums". The toggle turns on when the separation starts.
    The piano asks only when its separated piano is gone (after a restored backup), with the
    piano track's cost text.
12. *The export entry* "Song without Drums…" ("Song without Piano…") sits right under the
    instrument's track, as FLAC or WAV, with the same cost question as the track.
13. *"Uncertain Notes"* is a switch in the corrections, under "Easier to Read" (GTK, Windows;
    on the Mac a card "On the Screen" of its own), "Paler on the screen, not in the PDF". It is
    one setting for every song, like "Notation", on at first; "Back to Detected" leaves it
    (owner, 2026-12-10, as recommended). The piano's corrections do not show it. It is greyed
   out on a song with no certainties (analysed before release 18, item 7), as the Mac and
   Windows apps were built; GTK follows (aligned 2026-12-10, the owner: "Fehler beheben"). The
   caption is the same in the three apps.

**Scope.**
1. The trial of assumption 1 and the measurement of assumption 3, each with its result in
   `docs/`, before anything is built.
2. Core: the song without a stem as a file in the app's cache; a certainty per drum hit from the
   saved activations.
3. The three apps: the switch in playback, the cost question for the drums, the export; the
   uncertain notes' look and switch.
4. Design screens for the three apps before the code (canvas, then `docs/design/`).

**Boundaries.**
- **Always:** the cost is said before a separation starts; the drums' sheet, clicks, cache keys
  and exports stay byte for byte what release 17 writes when neither feature is used.
- **Ask first:** a change to an adapter; a new model; a limit set by ear instead of measured.
- **Never:** loops, slower playback or muting single drums in this module; a certainty shown for
  the piano that is its velocity.

**Success criteria.**
1. With "Without Drums" a song plays without its drums in every app, the first time after the
   said wait, later at once; with the piano's sheet, without its piano.
2. Of the notes drawn as uncertain a clearly larger share is wrong than of the others, on songs
   the limit was not set on; the figures are in `docs/`.
3. With both off, the app shows and writes what release 17 does.

## Progress of a separation (after release 18; proposed 2026-12-10)

> Status: **approved for release 19** (owner, 2026-12-11: "3. ja", the change to the Demucs and
> RoFormer adapters included; Task 327). The owner asked while the song without the drums was
> being made (2026-12-10: "Kann man bei den langen Sachen eigentlich irgendwie einen Balken
> machen, damit man weiß, wie der Stand ist?") and said "ja" to noting it with the
> recommendation below, after release 18.

> Built in Task 327 (2026-12-11), in release 19; see "What was built" below.

**Objective.** A separation that takes minutes shows how far it is, as the download does, instead
of "about 8 minutes" and a spinning ring.

**What the code says today (read 2026-12-10).** The steps page has a real bar only for downloads
(bytes are known). Demucs runs with `progress=False` (`adapters/separators/demucs/run.py`);
`demucs.api.Separator` splits the song into segments and can report each one through a callback,
so the share done is known inside the adapter. The piano's BS-RoFormer (`roformer_piano`, checked
2026-12-10 in audio-separator 0.48.0): `MDXCSeparator.demix` walks the chunks in
`for start_idx in tqdm(chunk_starts)` and offers no callback; the adapter can count them by
replacing the module's `tqdm` (`audio_separator.separator.architectures.mdxc_separator.tqdm`)
with a counting one before it separates. That rests on a name inside the library: the pinned
version keeps it, and a test on the adapter catches a change on an update. No channel exists yet
from an adapter's process to the runner for a step's share (`api.Step` has only started and
done); the download's bar comes from the setup, not from a running adapter.

**Recommendation.** The real share from the model: the adapter reports the segments done, the
runner passes it on as a step's progress, and the three apps draw the bar they already have for
downloads. Not a bar estimated from the time: it rests on the development laptop's pace
(1.84 s per second of song) and would stand at 95 % on a slower computer or jump on a faster one.

**What was built (Task 327).**
- **Channel.** A separator writes `progress.json` (`{"done": n, "total": m}`, replaced whole) into
  its output folder; `adapters.run_adapter` takes an `on_progress` callback and looks at the file
  while it waits for the process (the loop that already looks at the cancel token), passes each
  new share (0 to 1) on and removes the file when the run ends. No change to `adapters/_common`,
  whose digest is part of every adapter's cache key: the writer is in each separator's own
  `common.py` (`demucs`, `roformer_piano`).
- **Steps.** `api.Step.share`: a running separation is reported again as `started`, each time
  with its share (a consumer that only knows `started` and `done` is unaffected; the CLI prints a
  step's line once). Cached results report nothing.
- **Apps.** `steps.StepRow.progress` and the bridge's `progress` in every step row
  (docs/bridge.md); GTK, Mac and Windows draw a linear bar under the running row that has one.
  The steps page had no bar for a download before (only the line "650 MB of 1.3 GB"): the
  download's rows now carry its share of the size in the same field, so one bar serves both.
- **Demucs.** The Separator's callback, one report per segment of each of the bag's four models;
  the total is `models * ceil(length / stride)`. With its random shift the song is up to half a
  second longer, so a model may need one segment more than that: the count stops at the total.
- **BS-RoFormer (piano).** `mdxc_separator.tqdm` replaced by `counting(...)` around the real
  one, restored afterwards; `tests/test_adapter_smoke.py` (`-m adapters`) fails if the name or
  the loop `for start_idx in tqdm(chunk_starts)` goes on an update.
- **Drums' `roformer` adapter.** The apps never run it (the drum track is Demucs, the piano's
  stem `roformer_piano`); it is only a benchmark separator and stays as it is.

**Boundaries.**
- **Always:** the stems stay byte for byte; the cache keys move only through a `{from, to}` pair
  in `src/stickler/digests.yaml` (CLAUDE.md), so no separation is lost.
- **Ask first:** the change to each adapter (this module asks it once, for Demucs and RoFormer;
  asked and granted 2026-12-11).
- **Never:** a bar that only guesses.

## What's New after an update (module `whats-new`, approved 2026-12-15; release 20)

> Status: **approved** by the owner on 2026-12-15 ("perfekt und ja", after the draft, the
> mockups in `docs/design/whats-new.html` and his answers to the seven questions; all were the
> recommended ones). Asked for by him the same day (Task 342). Built in release 20 (Task 342, parts a to g in
> `tasks/todo.md`). Separate from "Check for updates" (module `updates`), which says that a newer
> release exists; this says what is new in the release that is running.

**Objective.** The first start after an update shows, once, a small window with what is new in
this release, in the user's language, with no network call. A box in it, ticked, keeps these
windows coming; unticked, they stop. The same window is in the menu for anyone who wants it again.

**What exists today (read 2026-12-15).**
- One core for the three apps (`src/stickler_app`); the Mac and Windows apps reach it through
  `stickler-bridge` (`docs/bridge.md`) and only draw what it says, as for `emptysheet.py`: texts
  live once in the core and arrive translated.
- One JSON settings file (`settings.py`); a missing key falls back to its default. No last-seen
  version is stored. The running release is `stickler.__version__`, not package metadata (the
  `.deb` lacks it).
- The Windows installer writes `settings.json` on a fresh install with `updates_asked: true`, so
  "a settings file exists" does not mean "used before".
- A quiet notice (GTK toast, Mac and Windows notice bar) and a dialog style per app already exist
  for the update check. Texts go through gettext and `po/` (de, es, fr); `tests/app/test_translations.py`
  fails on a missing, untranslated or fuzzy text.

**Decisions (owner, 2026-12-15).**

1. **Texts: one file in the core, `src/stickler_app/news.py`,** for the *running* release only:
   `RELEASE` (an int), `HEADLINE` (the release's catcher, one sentence; CLAUDE.md settles it with
   the owner before each release) and `ITEMS`, **at most three** short lines, each through `N_()`.
   Each item says something the headline does not already say. They are translated through `po/`
   like every other text, so the existing tests, `i18n.sh` and the Mac and Windows tables cover
   them; the bridge sends them translated. Older releases' news stay in git and the release notes.
   **Only the running release's news** (also after skipped releases, 18 to 20): no stack.
2. **The MetaInfo comes from the same words.** The `<release>` entry's `<p>` is the headline and its
   first `<li>`s are the items, in order; further `<li>`s (platform, packaging) may follow.
   `scripts/whatsnew.py` prints the English block from `news.py` to paste in; a test fails when the
   entry for `RELEASE` does not start with them (after XML parsing, curly and straight
   apostrophes alike). The MetaInfo stays a file; the GitHub notes stay hand-written and longer.
3. **One list for every app, nothing platform-only.** An item must hold on Linux, Mac and Windows.
   Platform news (the installer, a Mac fix, a package) stays in the notes and in the MetaInfo's
   lines after the items. Cost: a one-app feature gets no window that release.
4. **When it is due** (`news.due(store)`, at every start). `current = int(__version__)`, `seen =
   settings.news_seen` (new, default 0, never lowered):
   - `seen >= current`: nothing (same release, or a downgrade).
   - `seen == 0`: a first install shows nothing and records `current`; an update from a release
     that stored nothing (19 and older) shows the window. Told apart by `setup_agreed` or
     `piano_agreed`: someone who agreed to the download has used Stickler. (Not `updates_asked` or
     the file: the Windows installer writes both.) Accepted: someone who only ever pressed "Not
     Now" misses the first window; so does one who removed the models on 19 or older, then updated.
   - `0 < seen < current`: due.
   - Due but `whats_new` is off, or `ITEMS` is empty: nothing, and `news_seen = current`, so turning
     the box on later shows nothing old.
   - Due and wanted: held back until the app is quiet, sent once, and `news_seen = current` is
     written *when it is sent* (a crash does not bring it back every start; a failed write shows it
     again next start). An app that quits before drawing it loses that window: accepted, no
     confirmation command.
5. **Not in the way.** Never over the consent page, the models' setup or its failure, or an
   analysis. After `start()` (and any setup after an update) the state is either the empty page,
   then the **window** opens over it; or a song is already open or analysing (double click, "Open
   With"), then **no window**: a **notice** ("What's New in Stickler 20", button "Show") appears once
   the song's result is on screen, in the toast or notice bar the updates use, and "Show" opens
   the window. A user who never leaves the consent page sees the news at a later start. The window
   holds no work and makes no online call.
6. **The box and the menu.** Box "Show what's new after an update" (German "Neuigkeiten nach einem
   Update zeigen"), ticked; setting `whats_new: bool = True`, changed at once by `set_whats_new`.
   Unticked: no window and no notice at any later update. Menu entry **"What's New…"** after
   "Check for Updates…" (GTK main menu, Mac Stickler menu, Windows Help menu); it always opens the
   running release's window, box or no box. **A release with only fixes** has `ITEMS = ()`: no
   window, no notice, the entry greyed (not hidden), `news_seen` still advances.
7. **Backup, removal, uninstall.** `news_seen` belongs to this computer, `whats_new` to the person.
   *Restore* (`backup.py`) keeps this computer's `news_seen` and takes the backup's `whats_new`, so
   an old backup does not bring a window back and a newer one does not hide the next. *Remove
   Downloaded Models* and *Uninstall, keeping settings* leave both alone; an uninstall of everything
   removes the settings, so the next install is a first install.
8. **Bridge** (`docs/bridge.md`). `settings` replies also carry `whats_new` and `news_seen`; `hello`
   gets `"has_news": true`, which enables the menu entry. One event and two commands:
   ```json
   {"event": "news", "seq": 14, "form": "window", "news": {"release": 20, "title": "What’s New in Stickler 20", "headline": "Stickler went on a diet.", "items": ["The models are about 180 MB smaller to download.", "A bar shows how far the drums or the piano are taken out of a song."], "checkbox": "Show what’s new after an update", "on": true, "button": "Continue", "notice": "What’s New in Stickler 20", "notice_button": "Show"}}
   {"id": 40, "cmd": "whats_new"}
   {"id": 40, "ok": true, "news": {"release": 20, "...": "as above"}}
   {"id": 41, "cmd": "set_whats_new", "on": false}
   {"id": 41, "ok": true, "whats_new": false}
   ```
   `form` is `window` or `notice`; the app keeps the payload so "Show" needs no second request. The
   event is sent at most once per start and only when due. `news` is null when there is nothing to
   show. The core sends `has_news` in every `hello`; an app that gets no `news` event shows none. GTK calls `news.py`
   and the controller's hook directly. The bridge test document (`ProtocolDocumentTests` in Swift
   and C#) gets the new lines.
9. **Look** (mockups: `docs/design/whats-new.html`; the texts in them are stand-ins). The dialog
   family of "Check for Updates…" in each app: GTK `Adw.AlertDialog` (heading, body = headline, the
   items with "•" and the `Gtk.CheckButton`, one response "Continue" as default and close); Mac a
   SwiftUI `.sheet` with a `Toggle`, "Continue" on Return and Escape, items in one accessibility
   container; Windows a `ContentDialog` with a `CheckBox`, "Continue" as primary button. About 380 px
   wide, no icon, image or animation, keyboard only is enough (Tab, Space, Return, Escape).
10. **A release must not forget the text.** A test asserts `news.RELEASE == int(stickler.__version__)`:
    bumping the version without touching `news.py` fails `scripts/check.sh task`, the hook and CI in
    the release commit; the author writes the items or raises `RELEASE` with an empty `ITEMS`. A test
    also fails when `ITEMS` has **more than three** entries. A second test compares the MetaInfo
    (decision 2) when `ITEMS` is not empty.

**Example, release 20's window (stand-in texts of release 19's features).** Title "What’s New in
Stickler 20"; headline "Stickler went on a diet."; items "The models are about 180 MB smaller to
download." and "A bar shows how far the drums or the piano are taken out of a song."; box and button
as above. German: "Neu in Stickler 20", "Stickler hat abgespeckt.", "Neuigkeiten nach einem Update
zeigen", "Weiter" (unreviewed). Release 20 writes its own.

**Boundaries.**
- **Always:** one list for every app; at most three items, each adding to the headline; no
  network call.
- **Ask first:** a per-platform item list (an optional `only` field); more than three items.
- **Never:** news fetched online, telemetry of who saw the window, a stack of old releases, images
  or links in the window.

**Success criteria.**
1. An update from a release with `news_seen` below the running one, box on, shows the window once
   on the empty page in each app; the second start shows nothing (tests on `news.due` and the
   bridge's event, scripted settings).
2. Fresh settings: nothing shown, `news_seen` equals the release after the first start; `setup_agreed`
   without `news_seen` (an upgrade from 19): shown; 18 to 20: release 20's news only; 20 to 19:
   nothing, `news_seen` stays 20; the Windows installer's settings (`updates_asked` only): first install.
3. Box off: no event at any later update, `news_seen` still advances; the menu entry opens the
   window with the box unticked. Restore with `news_seen` 18 or 21 in the backup leaves this
   computer's value and takes the backup's `whats_new`; Remove Models and Uninstall keeping
   settings change neither.
4. Consent, setup, setup failed, analysing: no window; a song handed over at launch gives the
   notice with its result, "Show" opens the window; no network call (an opener that fails if
   called, as for the update check).
5. `ITEMS = ()`: no event, entry disabled. `RELEASE != __version__`, more than three items, or a
   MetaInfo entry that does not start with the headline and items fails the check; extra lines
   after them do not. An app that quits before drawing the event does not get it again.
6. Texts complete in four languages (the translation tests); each app's window checked by
   keyboard only and with Orca, VoiceOver and Narrator on the owner's machines; `scripts/check.sh
   task` and the `mac` and `win` workflows green.

**Out of scope.** News before the update or fetched online; a history or stack of releases;
screenshots, images, videos, a link to the release page; tours or highlighted menu entries;
translating the MetaInfo or the GitHub notes.

## One timeline whatever ffmpeg is installed (module `same-audio`, approved 2026-12-15; release 20)

> Status: **approved** by the owner on 2026-12-15 ("perfekt und ja", answers to the three
> questions below, all the recommended ones). Task 346, from the todo entry "Windows and Linux write
> slightly different sheets from the same MP3" (found 2026-12-08). Marks: **measured** (run on the
> Linux laptop, 2026-12-15), **read** (code or sources).

**Objective.** An MP3 gives the same samples, so the same sheet, whichever ffmpeg a system has.

**Cause (the todo's premise was wrong).** Not two decoders: MP3 already goes through
`ffmpeg -c:a flac` into `cache/_decoded/<sha1 of the file>.flac` on every system (`audio.py`; since
e904c8e), and libsndfile reads that FLAC. The difference is between two **ffmpeg versions**:
- **ffmpeg 9.1's MP3 demuxer reads Apple's tag `iTunSMPB`** (ID3 comment or TXXX); 9.0.2 and 8.0.1
  do not (**read**, `mp3dec.c` of the official tarballs). It skips `priming` samples at the start
  (528, where LAME's own header means 1105), cuts the end and moves the start time. **A LAME header
  wins** over the tag (measured: 882,000 either way). **No option turns it off**; `-flags2
  +skip_manual` also drops LAME's skip (not the old timeline).
- Windows shipped gyan.dev's 9.1 up to release 18 and our own 9.0.2 since release 19 (`pins.env`);
  Linux's was 9.0.2. So Windows most likely matches Linux since 19, and the difference returns on
  any system whose ffmpeg is 9.1 or later: .deb/.rpm and AppImage (system ffmpeg), the Flatpak
  (GNOME runtime), and Mac and Windows the day `pins.env` moves to 9.1.
- **Measured** (9.1 built from the signed official tarball; frames at 44.1 kHz stereo): "Reach The
  Top" (iTunSMPB 528/2681, no Xing) 8,252,928 on 8.0.1 and 9.0.2, **8,249,719** on 9.1 (start
  0.011973 s = 528 samples); a silent test MP3 with the tag 23,040 and 21,512; an encoded MP3 with a
  LAME header 882,000 on both; any MP3 without the tag identical. Beat This! on both decodes:
  403 and 405 beats, the 102 downbeats each 0 to 20 ms earlier on 9.1.
- Of the owner's 1,281 MP3s, 9 (0.7 %) have the tag and no Xing/LAME frame; a guess for others.
- **Measured fix:** `-skip_initial_bytes N` with N the length of the ID3v2 tag hides the tag from the
  demuxer, keeps LAME/Xing (they are in the first frame), and gives the 9.0.2 result on all five
  test files on both versions. A pipe does not work.

**Decisions (owner, 2026-12-15).**
1. **Always ignore `iTunSMPB`; ffmpeg starts behind the ID3v2 tag.** An ID3v2 length helper and the
   extra input argument in every ffmpeg call that decodes a song (`audio.readable`, `audio.load`,
   `audio.load_mono`, `playback.playable`). Independent of the version, and it is the timeline Linux,
   Mac, Windows from release 19 and the own benchmark sets already have, so **no cached result of
   theirs changes** and no benchmark is run (its sets are WAV/FLAC). Honouring the tag ourselves
   (our own Xing/LAME parser, an untrimmed decode and a cut) and a fixed own ffmpeg in every package
   are not done.
2. **The few results Windows made up to release 18 stay** (cut by 9.1, 12 ms off on about 0.7 % of
   songs, until a song's results are removed). No `digests.yaml` pair applies and the cache key
   does not change. The `_decoded` copy gets a recipe number in its name (`<sha>.v2.flac`), so the
   old copies made by 9.1 are not used; they are deleted when a new copy is made in the same
   folder. The copies for playback (`playable`) follow the same rule.
3. **Players** (superseded by decision 5, which came from the measurement below). After the fix
   the clicks sit on the old timeline; a player that cuts samples of its own plays such a file
   early or late against them. The measurement was made on one click MP3 per player, with a limit
   of **5 ms**.
4. **Corrections** are per song path and content digest and do not move: in "Reach The Top" the two
   extra beats of 9.1 are at the end.

5. **Every app plays an MP3 from the decoded copy (owner, 2026-12-16, after the measurement
   below).** The notes are laid on the timeline of our own ffmpeg decode, so a player that starts
   the MP3 elsewhere is heard early or late against the sheet. Measured on GitHub's runners on
   2026-12-15 and 2026-12-16 (run 49653090084; synthetic click MP3s; the player's start against
   our decode; positive: heard later), the limit being 5 ms:

   | Player | LAME header | ffmpeg's own header ("Lavc") | no header |
   |---|---|---|---|
   | Windows, Media Foundation | +39.2 ms | +39.2 ms | -12.0 ms |
   | Mac, `AVAudioFile` and the engine | 0 | 0 | -12.0 ms |
   | Linux, GStreamer 1.28.2 | 0 | +25.1 ms | 0 |

   An `iTunSMPB` tag changes nothing in any of them. Every system is off for at least one kind of
   file, so there is **one rule for all, no case per system or header: every app always plays an
   MP3 from Stickler's decoded FLAC copy, never from the MP3 itself** (36 MB per 3-minute song,
   about 0.7 s once). Other formats keep their behaviour: their own file, and the copy only for a
   player that cannot read them.
   - **What is an MP3:** the core decides (`audio.is_mp3`), by the file's content (an MPEG layer
     III frame behind the ID3v2 tag(s)), or its suffix `.mp3` when the content cannot be told;
     the apps only play the path the core gives them (`playback.sound_file`; the bridge's
     `playable` with `as_is`, docs/bridge.md).
   - **The copy** is the `playable` FLAC copy (same recipe as the `_decoded` one, `COPY_SUFFIX`),
     named by the song's content in the app's cache, made once and reused. It is written in FLAC
     blocks of 4096 samples: left alone, ffmpeg 9 takes blocks of 47 from an MP3 with a LAME or
     Lavc header, and Windows then needs about 25 s to start a 3-minute song. A song analysed by an
     older release needs no new analysis: its copy is made when it is first played. Analysis
     results and cache keys do not change. A copy made before the recipe is deleted when a new
     one is made; Remove and Uninstall remove the cache folder with it.
   - **Never in the way of the window:** the GTK app prepares the copy in a thread when a result
     is shown, so it is usually there at the first Play; a Play pressed before it waits and
     starts when it is made, and each further press while it waits says the other wish (off, on, off …: the last one counts, in all three apps; a start called off stays off when the copy comes, and the next Play starts at once). The Mac and Windows apps do the same through the bridge: when a song
     is shown they ask `playable` with `as_is` (quietly; a refusal is told at the first Play,
     which asks again) and load the path in the reply, the song's own path for any other format;
     the plain `playable` stays the fallback for a format the player refuses. The bridge makes
     the copy in a thread of its own and answers other commands meanwhile (a test holds the copy
     back and still gets `volumes` answered). A correction of the same song asks nothing again.
   - **When the copy cannot be written** (a full disk) or decoded: the song is not played from the
     MP3, as that would be off against the sheet without a word, and the window says
     why ("The song cannot be played: …", the GTK toast; the `not_playable` notice "“<name>”
     cannot be played." in the Mac and Windows apps). Nothing is left behind; the next Play tries again. Everything else (sheet, exports)
     works as before.
   - **A song without its instrument and the clicks** are WAV files Stickler made, and are played
     as before. When the song without its instrument cannot be read and the song plays "as it was",
     that is the copy too.

**Boundaries.**
- **Always:** `audio.py`'s decode is the same on every ffmpeg from 8.0 on; cache keys and results
  of the other systems stay byte for byte.
- **Ask first:** honouring the tag; a change to an adapter; a new ffmpeg pin.
- **Never:** a new benchmark or a change of a model for this.

**Success criteria.**
1. A pytest builds the silent MP3 (no encoder: header `FF FB 90 00` + zeros per frame, 20 frames, an
   ID3v2.3 COMM or TXXX `iTunSMPB` of priming 528 and remainder 1000) and asserts that
   `audio.readable`'s decode has all 23,040 frames. **It fails on any ffmpeg that handles the
   tag** (measured: 21,512 on 9.1).
2. The same for a file with a LAME header: the decode keeps the header's cut (882,000 for the
   encoded file).
3. "Reach The Top" on 9.1 equals the 9.0.2 decode in length and offset (lag 0).
4. `stickler cache-digests` before and after: `run.py` is untouched, so no pair.
5. The test also runs in the two jobs with a bundled ffmpeg (`ffmpeg-windows`, `mac_ffmpeg_test.sh`).
   Only a runner with ffmpeg 9.1 or later catches the change (`ubuntu-26.04` apt has 8.0.1;
   `macos-15` takes Homebrew's latest; `windows-2025` runs our 9.0.2 until the pin moves); the
   Flatpak's and the AppImage's ffmpeg are not tested anywhere.
6. An MP3 is played from its decoded copy (pytest on `audio.is_mp3`, `playback.sound_file`, the
   bridge's `playable` with `as_is`, which does not block other commands, and the GTK play bar;
   `PlaybackSoundTests` of `SticklerCore` in Swift and C#, and both ProtocolDocumentTests: the copy
   once, no MP3 file given to a player, a failure is the notice and the next Play asks again, other
   formats unchanged, waiting presses, a new song, a closed song and a stopped core while it waits).

**Parts (Task 346).** (a) `audio.py` helper, the argument in the four calls, the recipe number, the
comments of `audio.py` and `beat_this/run.py` (S); (b) the test of criteria 1 and 2, in pytest and
in the two bundled-ffmpeg jobs (S); (c) measure the three players (done 2026-12-15 and 2026-12-16, decision 5) and make
every app play an MP3 from the decoded copy (S to M, after a): the core and the GTK app first;
the Mac and Windows apps ask `playable` with `as_is` when a song is shown and load the path they get. Checks: `scripts/check.sh task`; no benchmark, no mutation run.

**Out of scope.** Honouring the tag, our own header parser, a new benchmark, a change of any model.

## Texts and file names through the bridge (module `bridge-texts`, Task 332 B1; owner 2026-12-15; release 20)

> The Mac and Windows apps kept their own copies of texts and file names that the core has: the
> consent's words, the headings over the steps, the questions before a separation, the names
> the save dialogs propose. Each copy had to follow the core by hand, and the apps had begun to
> differ ("Save the Song Without the Drums?" on the Mac, "Save the Song without Drums?" on
> Windows; "Takes about 15 seconds" on the Mac only). They now come from the core.

**Decided (owner, 2026-12-15, "ja, alles wie vorgeschlagen"):** the bridge sends the Mac's
wording for every app, for example "Save the Song Without the Drums?" and "Takes about 15
seconds". The GTK app calls the same core functions, so a text lives once. What a user sees
changes only in wording on Windows and Linux. The apps and the core ship together, so the old
commands are removed, not kept (the protocol stays 1).

1. **The states carry their words.** `consent` has `heading`, `intro` and `note` (the piano's
   time, or on the drums' consent with ADTOF the licence sentence; `null` otherwise);
   `setting_up` and `analysing` have `heading` and `text`, `exporting` its `heading`. Python builds
   them in `setup.consent_words`, `steps.analysing_words`,
   `steps.setting_up_words` and `without.steps_title`; the apps draw them as they are.
2. **One track for the shown side.** `track_cost {purpose}` and `export_track {dest, purpose}`
   replace `drum_track_cost`, `piano_track_cost`, `song_without_cost`, `export_drum_track`,
   `export_piano_track` and `export_song_without`. `purpose` is `track` (the instrument's
   track), `without` (the song without it, saved) or, for `track_cost` only, `play` (the same,
   made for playback; `play_without` starts it). The reply of `track_cost` says, beside
   `minutes`, `text` and `download`, the `question` (the alert's heading) and the `action`
   (the button that goes on): "Save the Drum Track?" and "Choose Where to Save…", "Save the Song
   Without the Piano?", "Play Without the Drums?" and "Separate the Drums". The app asks only
   when `minutes` is more than 0.
3. **The names.** `file_names` replies with `musicxml`, `pdf`, `track` and `without`, the names
   the save dialogs propose for the shown side's song; `backup_name` with the backup's. They stay
   exactly as before (`Eye of the Tiger (drums).flac`, `… (piano).musicxml`, `… (without
   drums).flac`, `Stickler Backup 2026-12-16.zip`), pinned by tests in the core.
4. **Texts the apps keep:** menu titles, labels and tooltips that name a control (the switch
   "Without Drums", the export entries), system dialogs, and the words that mark a step's state.
   They come from `po/` through `mac_texts.py` and `win_texts.py` as before; the texts of this
   module are removed from those two files and extracted from the core's code instead.
5. **GTK** asks the same functions: one flow for the track, the song without the instrument and
   the question before it.
6. **What Windows and Linux users see anew** (the Mac showed it already; owner 2026-12-15, "alles
   wie vorgeschlagen"): the steps page of the drums' analysis has the heading "Writing the Drum
   Part" and the sentence "Takes about 15 seconds" under it (before, only the piano's page had a
   heading and a sentence, W16); every export's steps page has a heading ("Saving the Drum
   Track", "Saving the Song without Piano" and so on); the question before the song without an
   instrument is saved reads "Save the Song Without the Drums?" (before: "…without Drums?"); on
   Linux the without-export's question was the track's and is now its own. A state whose `text`
   is empty (every export) shows no sentence and leaves no gap under the heading. No older text
   of this specification says that the drums' steps stand alone; this one is the rule.
7. **One rule for the names.** The core builds every name, for every app: the song's name is its
   file name without the suffix, trimmed of blanks around it ("/m/ two words .mp3" gives "two
   words"), and "Stickler" when nothing is left. The Windows app did not trim or fall back
   before; it now does, as the Mac and Linux apps always did.
8. **The shown song or side can change between the steps of an export.** `track_cost`,
   `file_names`, `a4_pages` and `export_track` each answer for the song and side the core shows
   when they arrive, and the old apps asked once. An app therefore notes the song and the side
   it asked about and stops, sending and writing nothing, when either has changed. The protocol
   has no field for it. Where the check stands differs by app:
   - **Mac:** the alerts and panels are modal and answer at once, and the model takes the core's
     events in on the main actor, so nothing changes while one is up; a change arrives at an
     `await`. The track, the song without it and the MusicXML check after the last await before
     anything is shown or sent (after `file_names`); the PDF also after `a4_pages`, the pages
     being the other side's otherwise; playing without checks after `track_cost`.
   - **Windows and Linux:** their dialogs are asynchronous and the window stays usable under
     them, so the song or the side can change while a question or a file chooser is open. The
     check stands after the dialogs, where the file is chosen (Windows: the track, the song
     without it, the MusicXML, the PDF and playing without; Linux: the track, the song without
     it, the MusicXML and the PDF).

## The whole way through the app, and fewer Macs (module `journey`, approved 2026-12-28)

Owner, 2026-12-28: "ja, alles", to Claude's proposal to take over what fits from Tiggidy Taggidy's
CI and tests. The details below are Claude's choice.

**The journey.** One test per app does what a user does, from the first press to the second start:
open a song, see its sheet, set the tempo to "Half", save the PDF, end the app, start it again, open
the song from the recent ones: the correction is still there, and "As Detected" takes it back. The
app is the real one, in a process of its own, so that ending and starting are real; its models are
the stand-ins of `scripts/bridge_stand_ins.py`, run as processes through the real chain.

| | Where | How it is driven |
|---|---|---|
| Linux | `tests/gtk/test_journey.py`, in `scripts/gtk.sh test` (`check.yml`, job `gtk`) | `tests/gtk/journey.py` presses the window's own widgets from the app's main loop |
| Windows | `Test-Journey` in `scripts/win_screens.ps1` (`win.yml`, job `app-windows`) | UI Automation, from outside; the song comes from the recent ones both times |

- The system's file dialogs are answered for the app (Linux: a stand-in for `Gtk.FileDialog`;
  Windows: `STICKLER_SAVE_AS`), as no script can press them.
- Every wait looks for what it waits for and ends after 60 s (Linux) or 90 s and more (Windows). The limits only end a
  hang; they do not measure speed.
- Not on the Mac: GitHub is short of Macs, see below. Not covered either: the real models, sound,
  how it looks.

**Fewer Mac jobs.** Of the last 60 runs each of `check` and `mac` before 2026-12-23, 44 were not
green, 29 of them only because GitHub had no Mac for a job within 15 minutes. So:

- `mac.yml` starts only for the files its jobs read; a test compares the filter with the scripts and
  documents that the jobs and the Swift tests name.
- The checks of `check.yml` on a Mac are a workflow of their own, `check-macos.yml`, which does not
  start for documents alone. Linux and Windows still test every push.
- A newer push ends the older run of `mac`, `check-macos` and `models-macos`, on `main` too: a state
  in between may stay without a Mac test, the newest never does. `release.yml` is never ended.

This lowers how many Macs are asked for; it does not end GitHub's shortage.

**A tag is checked before its draft:** ADR 0006, update 2026-12-28.

## Linux on ARM (module `linux-arm`, release 21)

> Status: asked for by the owner on 2026-12-28 ("Machen wir lieber mal noch die ARM Version").
> The details below are Claude's choice. Changes module
> `packaging`, assumption 9 (x86_64 only), and module `flatpark`, decision 1.

**Objective.** Someone with a 64-bit ARM computer (aarch64) running Linux installs Stickler as on
an x86_64 PC and gets the same app with the same models.

**Assumptions.**
1. **The models run from their locks,** with no compiler on the user's computer. The locks of
   ADTOF, Beat This!, BS-RoFormer (piano), Transkun and MuScriptor held aarch64 wheels for every
   compiled package already. Demucs lacked one: `sphn`, with which it reads the song. `sphn` 0.2.2
   (2026-12-25) is the first release with an aarch64 wheel, so Demucs' lock moves from 0.2.1 to it,
   on every system. The samples both versions read are byte-identical (`digests.yaml`), so no
   cached result changes; an installed Demucs fetches one package of about 18 MB anew.
2. **CPU only.** The ROCm variants exist for x86_64 only; the app uses the CPU anyway.
3. **GitHub's `ubuntu-26.04-arm` runners** (free for a public repository) build and test. We have
   no ARM computer: how the app feels, sounds and how long a whole song takes on one is not known
   until somebody tries it, and no text promises a time.

**Scope.**
1. **Files,** each built on the ARM runner by the job that builds its x86_64 sibling:

   | Form | x86_64 (names unchanged) | aarch64 |
   |---|---|---|
   | Flatpak | `Stickler-<n>.flatpak` | `Stickler-<n>-aarch64.flatpak` |
   | AppImage | `Stickler-<n>-x86_64.AppImage` | `Stickler-<n>-aarch64.AppImage` |
   | Ubuntu 26.04 or newer | `Stickler-<n>_amd64.deb` | `Stickler-<n>_arm64.deb` |
   | Fedora 44 or newer | `Stickler-<n>.x86_64.rpm` | `Stickler-<n>.aarch64.rpm` |
   | FlatPark's archive | `Stickler-<n>-x86_64-cp314.tar.gz` | `Stickler-<n>-aarch64-cp314.tar.gz` |

   The x86_64 names stay, because apps already installed name them in "Check for Updates…".
2. **Check for updates** names the file for the computer's architecture (`platform.machine()`).
3. **Checks on ARM:** `check.yml` runs the tests on Python 3.14 and the GTK widget tests;
   `models-linux-arm.yml` sets up the app's five models and runs them on their smoke clips, also
   on a pull request that touches an adapter; `release.yml` installs, starts and removes the
   `.deb` and `.rpm` in clean ARM containers, engraves a page in the installed Flatpak, starts the
   AppImage and runs our FlatPark package with the ARM archive. The Flatpak and AppImage checks
   are new for x86_64, too. A failure on either architecture stops the draft.
4. **With release 21, not before:** README, `docs/requirements.md` and the website name ARM (the
   files are only there then; `scripts/site_release.py` already knows them as `flatpak-arm`,
   `appimage-arm`, `deb-arm` and `rpm-arm`).
5. **After release 21:** FlatPark's package gets the ARM archive as a second `extra-data`, pinned
   to the published file, and the resolver its second asset (owner's OK 2026-12-29). `release.yml`
   tests FlatPark's own copy on ARM, too. README and website say so once FlatPark has merged it.

**Not in it:** 32-bit ARM, Windows on ARM, a GPU on ARM (nor in module `graphics-card`).

**Success criteria.**
1. The five models of the app set up and pass their smoke tests on the ARM runner.
2. Every Linux file exists for both architectures and passes its check on its own.
3. Results stored on x86_64 before stay valid (no model runs again after the update).

## Links in the About window (module `about-links`, release 21)

Owner, 2026-12-29: the About window links to his website, his Telegram and the
like; "passt" to the selection website, Telegram, GitHub, bug reports and thanks to the models;
no donations.

- Every app's About window links to stickler.tshia.ng, tshia.ng, the Telegram channel
  (t.me/tshia_ng), the source on GitHub and the bug reports, and names the five models
  (ADTOF, Beat This!, Demucs, BS-RoFormer, Transkun), each with its project's page.
- Linux: "Details" and "Acknowledgements" of `Adw.AboutDialog`; its "Website" is now stickler.tshia.ng, GitHub
  has a row of its own. Mac: the system's About panel, the links in its credits text. Windows: the
  existing dialog.
- The addresses stand in `src/stickler_app/about.py`, `About.swift` and `About.cs`;
  `tests/app/test_about.py` keeps the three equal. Names and addresses are not translated.
- Nothing is loaded from the network: a link opens the browser.

## The graphics card (module `graphics-card`, release 22)

> Status: asked for by the owner on 2026-12-29: the setup finds a graphics card and lets the user
> have it used; nothing needs to be measured first (so `mac-gpu` and CUDA on Windows, "measured
> against the CPU first", are replaced by this module). The details below are Claude's choice.

**Objective.** Whoever has a suitable graphics card can have the two slow steps, separating the
piano (about 9 minutes for a 4-minute song on the laptop's CPU) and the drums, computed on it.
Without such a card nothing changes and nothing is offered.

**Which cards.**

| Card | Condition | Programs |
|---|---|---|
| NVIDIA on Linux and Windows, x86_64 | driver for CUDA 13 (580 or newer), Turing or newer (compute capability 7.5), 3.5 GB of memory | a second environment, `.venv-cuda`, about 4.7 GB more per separator on Linux, 2.6 GB on Windows (measured in CI) |
| Mac with Apple silicon | none | the usual ones, Metal is in them |

Not AMD (slower than the CPU in ADR 0003), Intel, or ARM Linux. The conditions are today's
PyTorch's (2.15, `cu132`). `src/stickler/gpu.py` asks the driver's own library, so no PyTorch is
needed to look, and it works in the Flatpak, too.

**Scope.**
1. **Only the separators** (Demucs and the piano's BS-RoFormer) run on the card. ADTOF, Beat This!
   and Transkun stay on the CPU: they take seconds to a minute and each would cost the download.
2. **The choice:** a box on the consent pages, before the download, and an entry in the main menu
   (Mac: app menu; Windows: File), both only with a card. It is remembered at once and holds from
   the next separation on (`settings.graphics`). Until the reader chooses, a Mac uses its chip,
   since it costs nothing; an NVIDIA card is not used, since it costs the download.
3. **The download is said:** the box names the additional size, the question before a separation
   counts it, and the bar of the setup step knows it. The total on the consent page is the CPU's.
   Turned on after a separator was set up, the card's programs are downloaded with the next
   separation, after its question.
4. **When the card fails** (too little memory, a driver), the step runs again on the CPU by itself.
5. **An install is complete or not there:** `.venv-cuda/.stickler-lock` is written last and holds the
   lock's digest. A cancelled install and one from an older lock are set up again.
6. **Cached results stay valid:** the device is not in the key (as before for the benchmark).
7. **Command line:** without `--device`, a Mac's separators use the chip; an NVIDIA card is used
   after `stickler setup --device cuda`, as before.
8. **Checks:** `models-graphics.yml` installs PyTorch for CUDA on Linux and Windows and runs both
   separators in it on the CPU, and runs both on a Mac's chip, with PyTorch 2.16 instead of the
   locks' 2.15, which does not take the virtual chip of GitHub's Macs (pytorch/pytorch#202529).

**Not known.** No run on a real NVIDIA card through the app, and none through the app on a
real Mac: the texts say "faster" without a number. On GitHub's virtual Mac (macos-15, 2026-12-30,
run 52697221507, PyTorch 2.16, a 10 s clip) Demucs took 23.5 s on the chip and BS-RoFormer
38.3 s; on such a Mac's CPU, in another run, 56 s and 101 s. With `stickler remote` rented NVIDIA cards were 10 to 30
times as fast as the laptop's CPU (docs/requirements.md).

**Success criteria.**
1. With a suitable card the box and the menu entry are there; without one neither.
2. Chosen, a separation's `meta.json` says `gpu`; turned off, `cpu`.
3. A separation that fails on the card still gives a result.

## Decisions (ADRs)
- [0001 Demucs via the fork adefossez/demucs](docs/adr/0001-demucs-fork.md)
- [0002 NC licenses allowed](docs/adr/0002-nc-lizenzen.md)
- [0003 GPU via AMD ROCm wheels](docs/adr/0003-rocm-kanal.md)
- [0004 RoFormer checkpoint BS-Roformer-SW](docs/adr/0004-roformer-checkpoint.md)
- [0005 YourMT3+ variant PS](docs/adr/0005-yourmt3-variante.md)
- [0006 Sequential version numbers](docs/adr/0006-versionierung.md)
- [0007 GPL-3.0-or-later instead of MIT](docs/adr/0007-gpl.md)
- [0008 Two modes, Fast and Quality](docs/adr/0008-modi.md)
- [0009 Mutation testing of the core's new code](docs/adr/0009-mutation.md)
- [0010 FlatPark before Flathub](docs/adr/0010-flatpark.md)

## Resolved Questions
1. MuScriptor: the user accepts the license on Hugging Face and logs in with `uvx hf auth login`.
2. ENST Drums: I draft the application, the user submits it. Until the data is available, MDB and the own songs are used.
3. RoFormer checkpoint: chosen while building the adapter, recorded as an ADR.
4. Report: local HTML file.

## Open Questions
- none
