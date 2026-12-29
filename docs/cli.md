# Stickler command line guide

`stickler` turns songs into sheet music for the drums or the piano and benchmarks the models
behind it. This guide
covers every command; what you need on your machine is listed in the
[requirements](requirements.md), the results in the [report](report.md). For the desktop app
(no terminal needed), see the README's [install section](../README.md#-install-the-app).

Inside the project folder, commands run as `uv run stickler …`. To use `stickler` from any folder,
install it once as a tool (`--editable`: later changes to the code apply right away):

```console
uv tool install --editable ~/path/to/stickler
stickler notate ~/Downloads/song.flac
```

`stickler --help` and `stickler <command> --help` show the options; `-v` before the command
prints debug output. The examples below use `uv run stickler`; with the tool installed, plain
`stickler` does the same.

---

## 1. Install

```console
git clone https://github.com/niklastshiang/stickler.git
cd stickler/
uv sync                                  # the harness environment (Python 3.12)
uv run stickler setup                    # every model's environment and weights (CPU)
uv run stickler doctor                   # what is still missing?
```

`setup` builds one environment per model under `adapters/<stage>/<model>/` (Python 3.14 for
ADTOF, Beat This! and Demucs, which the app uses; 3.12 for the others) and downloads its weights; this takes a while and several GB (see [requirements](requirements.md)). Options:

| Option | Meaning |
|---|---|
| `--adapter adtof` | set up one model only (e.g. just what *Fast* needs: `adtof`, `beat_this`) |
| `--device cuda` | additional environment with PyTorch for NVIDIA GPUs |
| `--device rocm` | additional environment for AMD GPUs (only models that declare ROCm support) |

**MuScriptor's weights are gated:** accept the licence on its Hugging Face page, then log in once
with `uvx hf auth login` before running `setup`.

`stickler doctor` checks the GPU, each model's environments and weights, the Hugging Face login,
MuseScore and the datasets, and says how to fix what is missing.

---

## 2. Sheet music from a song: `notate`

```console
uv run stickler notate "Foo Fighters - Everlong.flac"                  # Fast: seconds
uv run stickler notate "Foo Fighters - Everlong.flac" --mode quality   # Quality: minutes
```

Separates the drums (depending on the pipeline), transcribes them, finds the beats, quantises
the hits to the beat grid and writes **MusicXML** next to the song (`<song>.musicxml`). If
MuseScore 4 is installed (e.g. `flatpak install flathub org.musescore.MuseScore`), it also writes
a **PDF** next to it.

| Option | Meaning |
|---|---|
| `--mode fast` | ADTOF on the original mix: ~15 s for a 4-minute song on a laptop CPU (default) |
| `--mode quality` | Demucs separates the drums, MuScriptor medium transcribes kick, snare and toms, ADTOF hi-hat and cymbals from the mix: ~14 min on a laptop CPU; slightly more accurate on average, sometimes clearly better for a particular song |
| `--pipeline demucs+adtof` | any `separator+transcriber` instead of a mode (for experiments, see the [report](report.md)) |
| `--out notes.musicxml` | where to write the MusicXML |
| `--title`, `--artist` | override what is read from the file's tags |
| `--drums drums.flac` | also save the separated drum track (in Fast mode, Demucs runs for it) |
| `--no-pdf` | MusicXML only |
| `--no-simplify` | write every hit as detected; by default, nearly equal bars (a missed hi-hat, a stray ghost note) get the pattern most of them share, while fills stay as they are |
| `--style gould` | write the drums as Elaine Gould's *Behind Bars* has them where Stickler's own way differs: cymbals on stems up and every drum down, a repeated bar as bar-repeat signs, open ties on ringing cymbals (default: `compact`, Stickler's own way) |
| `--no-repeats` | write every bar out; by default, runs of equal bars or phrases are written once between repeat signs |
| `--device auto\|cpu\|gpu` | where to compute (without it, a Mac separates on its graphics chip) |

Every step is cached in `cache/`; running `notate` again on the same song is instant. Each step
is printed as it runs, e.g. `[2/4] beats (beat_this) … cached`.

**Audio formats** (tested with every model on 2026-11-13):

| Format | How it is handled |
|---|---|
| WAV, FLAC, Ogg Vorbis, Opus, AIFF | read directly by every model |
| MP3, M4A/AAC, WMA and anything else `ffmpeg` decodes | converted to FLAC once (`cache/_decoded/`), then read by every model; MP3 since libsndfile gave up on some files (a Lyrics3 tag, a damaged frame) that `ffmpeg` reads |

Cache entries belong to the original file's content, so the conversion never changes results.

### The piano: `piano`

```bash
uv run stickler setup --adapter roformer_piano   # once (sizes: docs/requirements.md)
uv run stickler setup --adapter transkun
uv run stickler piano "Rihanna - Unfaithful.mp3" --out unfaithful/
```

Separates the song's piano with BS-RoFormer (`roformer_piano`) and transcribes it with Transkun
V2 (`transkun`): `piano.wav` is the piano alone, `piano.mid` its notes (pitch, onset, offset,
velocity) and the sustain pedal. It takes about 10 minutes for a 4-minute song on a laptop's
CPU, almost all of it the separation; like `notate`, every step is cached.

The piano as sheet music, on two staves (SPEC.md, module `piano-notation`):

```bash
uv run stickler notate "Rihanna - Unfaithful.mp3" --instrument piano   # → …Unfaithful.piano.musicxml (+ PDF)
```

The hands on their staves, a second voice where a note is held under moving ones, the key and
its spelling from the notes, "con Ped." where the pedal is down for most of the song.
`--simplify`, `--repeats`, `--title`, `--artist`, `--out` and `--pdf` work as for the drums;
`--mode`, `--pipeline`, `--drums` and `--style` are the drums' own.

---

## 3. Benchmark

### 3.1 Datasets: `fetch`

```console
uv run stickler fetch mdb                # MDB Drums from GitHub (CC BY-NC-SA)
uv run stickler fetch enst               # ENST-Drums: builds the evaluation mixes
uv run stickler fetch slakh_piano        # for the piano: 30 songs of Slakh2100 (CC BY 4.0)
uv run stickler fetch rwc_piano          # for the piano: 8 songs of RWC Popular (CC BY-NC 4.0)
```

**ENST-Drums** comes from Zenodo (record 21506051, CC BY-NC-ND 4.0: research only, cite Gillet &
Richard, ISMIR 2006). `fetch enst` downloads the 9.6 GB archive, checks it, keeps only the
annotations and the minus-one audio (~1.9 GB in `data/enst/`, gitignored) and builds the
evaluation mixes. On a rented GPU, `remote` lets the machine download it itself.

**Slakh2100** (Manilow et al., WASPAA 2019) is for the piano (3.3): 20 songs with acoustic and 10
with electric pianos, 0.5 GB from a copy on Hugging Face, each file checked against the list in
`src/stickler/datasets/slakh_piano.yaml`. A broken download goes on where it stopped when you
call `fetch` again.

**RWC Popular** (Goto et al., ISMIR 2002) has real recordings with a live piano. `fetch rwc_piano`
downloads the 4.1 GB archive from Zenodo, checks it, keeps eight songs and deletes the archive.
Their MIDI is a transcription aligned to the audio, so `config/piano_rwc.yaml` says how far two
transcriptions agree, not how accurate the piano is.

### 3.2 Compute, score, report

```console
uv run stickler run                      # compute everything config/benchmark.yaml asks for
uv run stickler eval                     # → results/metrics.csv, results/summary.csv
uv run stickler report                   # → results/report.html
```

`run` is resumable: every result is cached by input content and model code, an interrupted run
continues where it stopped, a failing model does not stop the others. `eval` computes nothing;
it scores what is in the cache and prints the ranking.

`--config config/own.yaml` selects another configuration (results then go to
`results/own/`); `run --device gpu` overrides the configured device.

### 3.3 Configuration files

A benchmark configuration (`config/*.yaml`) lists what to compute and how to score it:

```yaml
datasets: [mdb]                          # mdb, enst, own
separators: [none, oracle, demucs, roformer]
transcribers: [adt_str, adtof, muscriptor_m]
skip: ["none+muscriptor_m"]              # pairs not computed
device: auto                             # auto | cpu | gpu
schemes: ["5", "3"]                      # class schemes from src/stickler/classes.yaml
timeout:
  separators: 1800                       # seconds per call
  transcribers: {factor: 10, min: 120}   # 10 × song length, at least 120 s
```

Optional entries build further pipelines from cached results, without computing anything new:

| Entry | What it scores | Name in the results |
|---|---|---|
| `combos` | each class from another pipeline, e.g. `{quality: {demucs+muscriptor_m: [KD, SD, TT], none+adtof: [HH, CY]}}` | `combo + quality` |
| `fusions` | a transcriber's frame activations (ADTOF by default, `transcriber: drumsep_onset` possible) of several inputs averaged, thresholds per class (see `tune`) | `fusion + <name>` |
| `votes` | a hit counts if `min_agree` of the listed pipelines detect it | `vote + <name>` |
| `grid` | listed pipelines also after snapping to the beat grid, as the sheet music shows them | `<transcriber>@grid` |
| `consensus` | with `grid`: fill in hits that most similar bars have | `<transcriber>@rep` |

Combos may use fusions and votes as parts (`fusion+<name>`, `vote+<name>`).

**The piano** has configurations of its own, with `instrument: piano`. They score notes (pitch and
onset) instead of drum classes, per register of the keyboard, and take the schemes `onset`,
`onset100` (100 ms instead of 50), `offset` (the note's end counts too) and `offset_pedal` (a
reference note ends with the pedal, not with the key). `grid` works as for the drums:

```console
uv run stickler run --config config/piano.yaml    # Slakh2100; about 6.5 hours on a laptop
uv run stickler eval --config config/piano.yaml   # → results/piano/
```

`oracle` is the song's own piano there. It also gives the time offset between MIDI and audio, so
a configuration with Slakh needs it. A figure with errors leaves the failed songs out; `eval` and
the report then call it incomplete. `config/piano_none.yaml` counts the notes written in three of
the owner's songs that have no piano. Combined pipelines, `tune`, `errors` and `remote` are for the
drums only.

### 3.4 Your own songs: `align`

The honest test is music you care about. For each song you need a recording and a drum
transcription as MIDI (for example one you made in MuseScore, or one you are allowed to
download).

1. Put the score under `data/own/<song>/score.mid` (and the PDF as `score.pdf` if you like).
2. Describe the song in `references/own/<song>.yaml`:

   ```yaml
   title: "Foo Fighters – Everlong"
   audio: "Foo Fighters - Everlong.flac"
   exclude: []                  # optional: [[start, end], …] in audio seconds to ignore
   ```

   `audio` is just the file name. Stickler looks for it in `data/own/<song>/` first, then
   anywhere below your music folder (`STICKLER_MUSIC_DIR`, otherwise your desktop's music
   folder, otherwise `~/Music`), so the file reveals nothing about how your collection is
   organised. A full path also works.
3. Align and check:

   ```console
   uv run stickler align                # all songs, or: uv run stickler align everlong
   ```

`align` lays the notes onto the recording and prints the quality checks (see the
[report](report.md#how-the-own-songs-become-references)). Only songs that pass take part in
`--config config/own.yaml`. Listen to `data/own/<song>/click.wav` (recording left, clicks on the
reference hits right) to judge a borderline song yourself; to accept it anyway, add
`approved_by_ear: "<why>"` to its YAML file.

`uv run stickler bar-lines` (or `bar-lines everlong`) compares the bar lines of the sheet with
those of each song's score: the score's time signatures give its bar lines, the alignment lays
them onto the recording, and a bar line of the sheet counts as found within 70 ms. It reads the
Demucs stem and the beats from the cache and starts no model. Songs whose notes could not be
laid onto the recording, or whose beat the tracker counts at half or double the score's, are
listed and not counted in the sum.

Recordings, scores and alignments stay on your machine (`data/` is gitignored).

### 3.5 Tuning: `tune`

```console
uv run stickler tune --config config/benchmark.yaml --inputs none,demucs --name fused
```

Searches, per class, the fusion weights of ADTOF's probabilities on the given inputs and the
peak-picking threshold that maximise F1 on the cached runs of the given configurations, and
prints a `fusions` entry to paste into a configuration. `--transcriber drumsep_onset` tunes
DrumSep's onset envelopes instead (one input, e.g. `--inputs oracle` on MDB), compared against
its default threshold; its picking is the same, so the tuned threshold reproduces the adapter. Tune on one dataset and check the result
on another; settings tuned on MDB did not transfer to rock and metal recordings (report,
section 6).

### 3.6 Error analysis: `errors`

```console
uv run stickler errors --config config/own.yaml                        # Fast and Quality
uv run stickler errors --config config/own.yaml --pipeline demucs+adtof
```

Splits every error of a pipeline (5 classes, ±50 ms, the same matching as `eval`) into one
kind, in this order: **confused** (another drum within 50 ms, e.g. a crash written for a
hi-hat), **off time** (the same drum 50–100 ms away), **missed** and **invented**. Prints the
counts per pipeline and class with the drum each class is most often written as, and writes
them per song to `results/<config>/errors.csv` (`ref_as_<drum>`: reference hits of the row's
class written as that drum). Computes nothing; run `stickler run` first.

### 3.7 Judging error spots by ear: `listen`

```console
uv run stickler listen
```

Estimates how many errors on the own songs are really errors of the reference (SPEC.md,
"Release 3"). On the first start it draws a fixed sample of 100 error spots of Fast and Quality
(`data/own/_listening/sample.csv`, never redrawn), then plays them one by one: just the
spot (1.25 s), as a loop at half speed with a click on the right channel at the moment in
question (headphones help); the loop runs until you answer. It asks only which drum to listen
for, never whether the reference or a model claims the hit. Answer with a letter and Enter:
`y` yes, `n` no, `u` unclear; `r` plays the whole passage once (plain, then with the click),
`l` loops at normal speed, `s` at half speed again, `q` stops.
Answers go to `verdicts.csv`; the next start continues at the first unjudged spot.

Badges in drummer humour keep you going (11 to collect, shown on `q` and at the end). They
come only from *that* you judge, when, and how often you listen again, never from *what* you answer or
how fast: `events.csv` records no answers, so the game cannot bias the verdicts.

---

## 4. Development helpers

### 4.1 Rented GPU: `remote`

```console
uv run stickler remote root@203.0.113.7 --port 22077 --config config/enst.yaml \
    --pod-id abc123 --wipe
```

Runs a configuration on a machine reachable over SSH (e.g. a RunPod pod): installs the tools,
uploads the code, the data and audio the configuration needs and the cache, builds CUDA
environments, runs with `--device gpu`, downloads the new cache entries and the scores.

| Option | Meaning |
|---|---|
| `--pod-id` | stop this RunPod pod afterwards (also on failure); needs the API key in `RUNPOD_API_KEY` or `~/.config/stickler/runpod.env` |
| `--wipe` | delete everything uploaded from the machine before stopping it (licensed data, your music) |

The Hugging Face token goes over the SSH connection's input, never onto a command line or disk.

### 4.2 Cache maintenance

| Command | Use |
|---|---|
| `stickler cache-migrate [--dry-run]` | move entries from older cache keys to the current ones; nothing is deleted (duplicates go to `cache/_superseded/`, unknown entries to `cache/_orphaned/`) |
| `stickler cache-digests <file>` | snapshot every model's code digest before and after an edit that does not change behaviour (e.g. a translated message); add the pair `{from, to}` to `src/stickler/digests.yaml`, and results are renamed to the new key on first use |
| `stickler cache-migrate --rekey-from <file>` | the same at once for a whole cache, from a snapshot of the current digest definition; never after a real code change |

### 4.3 Tests and checks

```console
scripts/check.sh fast                    # lint, format, floor guard (after every change)
scripts/check.sh task                    # plus the tests with coverage ≥ 85 % (before each commit)
uv run pytest -m adapters                # smoke tests with the real models (slow)
git config core.hooksPath .githooks      # run `check.sh task` before every commit
```

---

## 5. Where things are

| Path | Content | In git |
|---|---|---|
| `config/` | benchmark configurations | yes |
| `adapters/<stage>/<model>/` | one folder per model: `run.py`, `setup.py`, `pyproject.toml`, README | yes (environments and weights not) |
| `references/own/` | descriptions of your own songs | yes |
| `data/` | datasets, your recordings and scores, alignments | no |
| `cache/` | every computed stem, transcription and beat track | no |
| `results/` | scores (`metrics.csv`, `summary.csv`) and `report.html` | no |
