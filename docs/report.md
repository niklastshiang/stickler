# Stickler benchmark report

Which open-source models turn a song into the most accurate drum notes? This report collects
every result and every decision of the Stickler benchmark in one place, readable without the
code. Raw numbers are in `results/` after `stickler eval`, the decisions in detail in
[`docs/adr/`](adr/).

> **Status: release 7 (2026-11-17).** Complete: 25 own songs, MDB Drums (23 tracks), ENST-Drums
> (64 tracks); errors of the own songs' references estimated by ear (section 5.5); three newer
> candidates measured, none replaces a mode (section 5.6).

---

## 1. In short

| Mode | Pipeline | Own songs | Own songs, corrected² | MDB | ENST¹ | Laptop time, 4-min song |
|---|---|---|---|---|---|---|
| **Fast** (default) | ADTOF on the original mix | 0.770 | **0.867** (0.84–0.90) | 0.718 | **0.810** | ~15 s |
| **Quality** | MuScriptor medium on the Demucs stem for kick, snare and toms, ADTOF on the mix for hi-hat and cymbals | **0.776** | 0.842 (0.82–0.87) | **0.785** | 0.783 | ~14 min |

*Macro-F1 over 5 classes. Own songs: 25. ¹ Drummer 3, the part of ENST no model was trained on
(section 5.3). ² With the errors of the references taken out, estimated from 100 error spots
judged blind by ear, 95 % interval in brackets (section 5.5). Laptop: AMD Ryzen AI 5 340, CPU
only.*

- **ADTOF is the strongest single transcriber**, and on real recordings it works best on the
  original mix. Separating the drums first helps on MDB but not on the owner's rock and metal
  recordings.
- **The references are the weak spot.** About half of the disagreements judged by ear were errors
  of the musescore.com transcriptions, not of the models. Taken out, Fast gets about 87 % of the
  hits right on the owner's music instead of 77 %.
- **Against the references, Quality is slightly better** (+0.006, better on 16 and worse on 2 of
  25 songs); **after correcting them, Fast is ahead** (0.867 vs 0.842), above all at the toms.
  The intervals overlap, so the order is likely but not certain. Quality costs about 56 times the
  computing time; it stays as a mode for now (owner, 2026-11-14).
- **Small samples mislead.** On the first 10 songs Quality led by +0.027 and MuScriptor looked
  much better at toms; with 25 songs both effects shrank to almost nothing.
- **Snapping the notes to the beat grid**, as the sheet music needs, costs almost nothing.
- **Three newer models did not beat the modes** on the owner's music (release 7, section 5.6):
  MuScriptor large is better than medium on MDB and ENST but not on the own songs; DrumSep with
  onset detection and Separate-and-Detect stay far behind.
- Several ways to squeeze out more (fusing inputs, voting between models, tuning thresholds,
  consensus across repeated bars) **did not help on the target music** (section 6). ADTOF's own
  settings are already close to optimal there.

---

## 2. What is measured

**The task.** A song goes in, drum notes come out: for every hit, its time and which drum it is.

**The score.** Each estimated hit is matched to at most one reference hit of the same class
within **±50 ms**, the standard tolerance in the drum transcription literature
([`mir_eval`](https://github.com/mir-evaluation/mir_eval)). From the matches:

- **Precision**: share of the estimated hits that are real.
- **Recall**: share of the real hits that were found.
- **F1**: the harmonic mean of both; 1.0 is perfect.

**Instrument classes.** GM drum notes are grouped into classes:

| Scheme | Classes |
|---|---|
| **5 classes** (main scheme) | Kick (KD), Snare incl. side stick (SD), Toms (TT), Hi-hat open/closed/pedal (HH), Cymbals incl. ride (CY) |
| 3 classes (for comparison with the literature) | Kick, Snare, Hi-hat |

**Micro vs. macro.** *Micro-F1* counts all hits together, so frequent instruments (hi-hat, kick)
dominate. *Macro-F1* averages the F1 of the classes, so toms and cymbals count as much as the
kick. Rankings use **macro-F1 over 5 classes**, because readable sheet music needs every drum.

Counts are summed over all tracks of a dataset before F1 is computed.

---

## 3. Datasets

| Dataset | Tracks | What it is | Licence |
|---|---|---|---|
| **MDB Drums** (Southall et al., ISMIR 2017) | 23 | Multitrack productions from MedleyDB, many genres incl. a lot of jazz, with an isolated drum stem | CC BY-NC-SA 4.0 |
| **Own songs** | 25 | Commercial rock, metal and pop recordings from the owner's collection, references from musescore.com transcriptions | not published |
| **ENST-Drums** (Gillet & Richard, ISMIR 2006) | 64 | Three drummers, "minus-one" pieces in many styles, mixed 2/3 drums + 1/3 accompaniment | CC BY-NC-ND 4.0, research only (Zenodo) |

**Caution with MDB:** some models may have seen MDB during training or evaluation, so MDB numbers
can be optimistic. The own songs are the honest test, because they are the music Stickler is
meant for.

### How the own songs become references

Sheet music and a recording never line up by themselves: intros differ, tempos drift,
transcriptions leave passages out or add repeats. `stickler align` lays the notes onto the
recording:

1. **Beats.** Beat This! finds the beats of the recording; they are matched to the quarter notes
   of the score.
2. **Rhythm patterns.** For every beat, the rhythm of the notes is compared with the attacks in
   the Demucs drum stem; dynamic time warping (DTW) finds the best path through both.
3. **Exclusion.** Passages without a counterpart are excluded from scoring.

**Only good references are used** (owner's rule: "if the quality is not at least good, don't use
it"). The checks use no transcription model, so the candidates are not their own examiners; the
thresholds are calibrated on MDB, whose references are known to be correct:

| Check | Threshold |
|---|---|
| Paired score beats that sit on a recording beat (±70 ms) | ≥ 95 % |
| Score hits with an audible attack in the drum stem (±50 ms) | ≥ 85 % |
| Clear attacks in the stem that appear in the notes | ≥ 90 % |
| Evaluated music after exclusions | ≥ 2 min |

Passages that exist only in the sheet music are dropped from the reference but are no reason to
reject a song. If the automatic checks are fooled (for example by bass bleeding into the drum
stem), the owner can approve a song after listening to its `click.wav` (the recording on one
channel, clicks on the reference hits on the other).

Of the 28 songs with a reference file, 25 passed (one of them approved by ear). Not used: a score that covers only
98 s of a song; a 12/8 song whose score and recording could not be matched; one song narrowly
below the third threshold (to be checked by ear).

---

## 4. Candidates

Only open-source projects that are actively maintained; each adapter's README names its source and
version.

| Stage | Adapter | Project | Licence |
|---|---|---|---|
| Separation | `demucs` | Demucs v4 `htdemucs_ft`, maintained fork adefossez/demucs | MIT |
| Separation | `roformer` | BS-RoFormer "SW" (6 stems) via python-audio-separator | MIT / weights unclear (CC BY-NC-SA named by one source) |
| Separation | `none`, `oracle` | the original mix; the dataset's isolated drum stem (upper bound, MDB/ENST only) | – |
| Transcription | `adtof` | ADTOF Frame_RNN (Zehren et al. 2023), PyTorch port | CC BY-NC-SA |
| Transcription | `adt_str` | ADT_STR (2026), stems only | CC BY-SA |
| Transcription | `muscriptor_m` (`_s`) | MuScriptor medium (small) (Kyutai/IRCAM, 2026) | code MIT, weights CC BY-NC |
| Transcription | `muscriptor_l` | MuScriptor large (~1.4 B parameters; release 7) | code MIT, weights CC BY-NC (gated) |
| Transcription | `drumsep_onset` | MDX23C DrumSep (aufr33/jarredou) via python-audio-separator, onsets per drum stem (release 7) | MIT / weights unclear |
| Transcription | `sad` | Separate-and-Detect (Hsu et al., 2026): diffusion-generated drum stems, onsets per stem (release 7) | MIT |
| Transcription | `yourmt3` | YourMT3+ YPTF.MoE+Multi (PS); **removed on 2026-11-13** (last on the own songs, its pinned transformers version has known vulnerabilities), results kept here | Apache-2.0 / GPL-3.0 |
| Beats | `beat_this` | Beat This! (CPJKU, ISMIR 2024) | MIT |

---

## 5. Results

### 5.1 Own songs (25 songs, 5 classes)

| Pipeline | Macro-F1 | Kick | Snare | Toms | Hi-hat | Cymbals |
|---|---|---|---|---|---|---|
| **Quality** (combination) | **0.776** | 0.89 | 0.90 | 0.65 | 0.76 | 0.68 |
| **Fast**: ADTOF, mix | 0.770 | 0.89 | 0.88 | 0.65 | 0.76 | 0.68 |
| ADTOF, Demucs | 0.759 | 0.90 | 0.87 | 0.63 | 0.74 | 0.65 |
| ADTOF, RoFormer | 0.751 | 0.89 | 0.86 | 0.64 | 0.74 | 0.63 |
| MuScriptor medium, Demucs | 0.714 | 0.89 | 0.90 | 0.65 | 0.70 | 0.43 |
| MuScriptor medium, RoFormer | 0.712 | 0.89 | 0.88 | 0.62 | 0.70 | 0.46 |
| ADT_STR, RoFormer | 0.617 | 0.85 | 0.78 | 0.48 | 0.58 | 0.40 |
| ADT_STR, Demucs | 0.616 | 0.85 | 0.77 | 0.47 | 0.58 | 0.41 |
| YourMT3+, RoFormer² | 0.604 | 0.84 | 0.72 | 0.58 | 0.53 | 0.35 |
| YourMT3+, Demucs² | 0.597 | 0.84 | 0.69 | 0.57 | 0.51 | 0.36 |
| YourMT3+, mix² | 0.542 | 0.79 | 0.73 | 0.32 | 0.47 | 0.40 |

² Measured on the first 10 songs before YourMT3+ was removed (section 7).

Quality against Fast song by song: better on 16, worse on 2, the same on 7 of 25 songs; mean
+0.015 per song (95 % interval −0.001 to +0.030). The combination was chosen on the first 10
songs, where it led by +0.028 per song; on the 15 songs added later only by +0.007.

### 5.2 MDB Drums (23 tracks, 5 classes)

| Pipeline | Macro-F1 | Kick | Snare | Toms | Hi-hat | Cymbals |
|---|---|---|---|---|---|---|
| **Quality** (combination) | **0.785** | 0.92 | 0.76 | 0.56 | 0.85 | 0.83 |
| ADTOF, RoFormer | 0.778 | 0.95 | 0.80 | 0.43 | 0.86 | 0.85 |
| MuScriptor medium, RoFormer | 0.773 | 0.95 | 0.79 | 0.59 | 0.76 | 0.78 |
| MuScriptor medium, oracle stem | 0.766 | 0.91 | 0.81 | 0.60 | 0.75 | 0.75 |
| ADTOF, oracle stem | 0.764 | 0.96 | 0.81 | 0.32 | 0.86 | 0.87 |
| ADTOF, Demucs | 0.762 | 0.93 | 0.78 | 0.39 | 0.85 | 0.86 |
| MuScriptor medium, Demucs | 0.747 | 0.92 | 0.76 | 0.56 | 0.75 | 0.75 |
| ADT_STR, oracle stem | 0.742 | 0.93 | 0.84 | 0.63 | 0.73 | 0.57 |
| ADTOF, mix | 0.718 | 0.85 | 0.71 | 0.35 | 0.85 | 0.83 |
| ADT_STR, RoFormer | 0.679 | 0.94 | 0.78 | 0.56 | 0.68 | 0.45 |
| ADT_STR, Demucs | 0.638 | 0.91 | 0.75 | 0.50 | 0.68 | 0.34 |

With 3 classes (kick, snare, hi-hat), ADTOF leads: 0.869 on the RoFormer stem, 0.876 on the
oracle stem.

### 5.3 ENST-Drums (64 tracks)

Three drummers play minus-one pieces in many styles (salsa, rock, metal, funk, bossa, big band,
…), drummers 1 and 2 often with brushes or rods.

| Pipeline | All 64 | Drummer 3 (21) | Kick | Snare | Toms | Hi-hat | Cymbals |
|---|---|---|---|---|---|---|---|
| ADTOF, oracle stem | 0.759 | 0.880 | 0.88 | 0.81 | 0.40 | 0.86 | 0.84 |
| **Quality** (combination) | 0.725 | 0.783 | 0.73 | 0.72 | 0.54 | 0.84 | 0.80 |
| ADTOF, RoFormer | 0.722 | 0.823 | 0.85 | 0.74 | 0.36 | 0.85 | 0.81 |
| **Fast**: ADTOF, mix | 0.713 | **0.810** | 0.84 | 0.70 | 0.39 | 0.84 | 0.80 |
| ADTOF, Demucs | 0.710 | 0.826 | 0.81 | 0.73 | 0.37 | 0.84 | 0.80 |
| MuScriptor medium, RoFormer | 0.706 | 0.760 | 0.77 | 0.76 | 0.59 | 0.75 | 0.65 |
| MuScriptor medium, Demucs | 0.668 | 0.718 | 0.73 | 0.72 | 0.54 | 0.74 | 0.62 |
| ADT_STR, RoFormer | 0.624 | 0.681 | 0.87 | 0.76 | 0.40 | 0.71 | 0.38 |
| ADT_STR, Demucs | 0.621 | 0.688 | 0.80 | 0.74 | 0.52 | 0.70 | 0.34 |

*Class columns: all 64 tracks.*

- **YourMT3+ is not a fair candidate here:** its paper lists ENST-Drums among its training data
  (Table 1; its test set is 21 files of drummer 3). It scored 0.83–0.91 on all 64 tracks but only
  0.79–0.80 on drummer 3, and 0.54–0.60 on the own songs.
- **Drummers 1 and 2 are harder for every model** (brushes, rods, light styles); ADTOF, trained on
  rock and pop charts from rhythm games, hardly knows these sounds.
- On drummer 3, Fast beats Quality (0.810 vs 0.783): MuScriptor is weaker on these studio
  recordings than on the own songs.

### 5.4 Runtime and memory

Real-time factor (RTF) = processing time ÷ song length; 0.5 means a 4-minute song takes 2 minutes.

| Adapter | Laptop CPU¹ RTF | Peak RAM (CPU) | GPU RTF² |
|---|---|---|---|
| ADTOF | 0.03 | ~0.7 GB | 0.02 |
| Beat This! | ~0.03 | ~0.5 GB | – |
| ADT_STR | 0.59 | ~0.7–3.7 GB | 0.07 |
| MuScriptor medium | 1.65 | ~2.6 GB | 0.14 |
| YourMT3+ (removed) | 1.76 | ~2.6 GB | ~0.2 |
| Demucs | 1.84 | ~2.7–4.0 GB | ~0.2 |
| BS-RoFormer | 4.17 | ~2.4–2.7 GB | 0.13 |
| MuScriptor large³ | 2.85 | ~10.7 GB | 0.17 |
| DrumSep with onsets³ | 2.86 | ~1.9 GB | 0.08 |
| Separate-and-Detect³ | ~550 | ~10.2 GB | 2.4 |

¹ AMD Ryzen AI 5 340 (12 threads), median over the songs. ² RTX 4090 on a 5-min song, RTX 3090 on
ENST (incl. model loading). On the laptop's Radeon 840M (ROCm), every model was slower than
on the CPU, so Stickler computes on the CPU there ([ADR 0003](adr/0003-rocm-kanal.md)).
³ Release 7, on the Demucs stem (Demucs not included). Laptop: one 4-minute own song (MuScriptor
large and DrumSep) or the first 10 s of an MDB track (Separate-and-Detect, 92 minutes); GPU: RTX
4090 on MDB.

### 5.5 What the errors are, and how many are the reference's

The scores above count every disagreement with the reference as a model error. But the own
songs' references are third-party transcriptions from musescore.com, aligned automatically.
Release 3 looked at the errors of Fast and Quality on the 25 own songs (`stickler errors`,
`stickler listen`).

**Kinds of error.** Every unmatched hit gets one kind: *confused* (another drum within 50 ms),
*off time* (the same drum 50–100 ms away), *missed* or *invented*.

| | Errors (missed + invented hits) | Invented | Confused | Missed | Off time |
|---|---|---|---|---|---|
| Fast | 13 710 | 37 % | 36 % | 22 % | 4 % |
| Quality | 12 968 | 34 % | 38 % | 26 % | 3 % |

- The most frequent confusion is **hi-hat written as cymbal** (1014 times in both modes, which
  share ADTOF for hi-hat and cymbals). Open hi-hats are hit hardest: 19 % of them become cymbals,
  7 % of the closed ones.
- **Toms written as hi-hat** (359 / 370) is partly coincidence: in fills the model misses a tom
  and adds a hi-hat that the transcription leaves out.
- **Timing is rarely the problem** (3–4 %): the automatic alignment of the references works.
- Quality invents far fewer toms than Fast (124 vs 553) but misses more (591 vs 312).

**Judged by ear.** A fixed sample of 100 error spots (10 per drum where the reference claims a
hit the model did not find, 10 where the model claims one the reference does not have; drawn
once before listening, never redrawn) was judged by the owner, blind: each spot looped at half
speed with a click at the moment in question, and the only question was "is there a <drum> hit
at the click?", never who claims it. Badges kept the owner going; they depended only on *that*
spots were judged, never on the answers.

- Where only the reference has a hit, it was **not there in 48 %** (19 of 40 clear answers).
- Where only the model has a hit, it **was there in 44 %** (18 of 41).
- 19 of 100 answers were *unclear*; the owner found many spots very hard to judge.

**Corrected scores.** Per drum, these shares take reference errors out of the counts:
fn' = fn · (1 − r_ref), tp' = tp + fp · r_est, fp' = fp · (1 − r_est), each mode from the spots
in its own error set (Fast 90, Quality 72). The scoring itself is unchanged.

| | Kick | Snare | Toms | Hi-hat | Cymbals | Macro-F1 (95 % interval) |
|---|---|---|---|---|---|---|
| Fast, measured | 0.887 | 0.878 | 0.647 | 0.758 | 0.680 | 0.770 |
| **Fast, corrected** | 0.915 | **0.957** | **0.798** | 0.872 | 0.795 | **0.867** (0.841–0.896) |
| Quality, measured | 0.895 | 0.896 | 0.650 | 0.758 | 0.680 | 0.776 |
| **Quality, corrected** | **0.949** | 0.921 | 0.675 | 0.872 | 0.795 | 0.842 (0.818–0.868) |

Counting every *unclear* as a model error or as a reference error moves the corrected macro-F1
between 0.851 and 0.895 (Fast) and 0.833 and 0.866 (Quality).

**How far this carries.**
- With 8–10 spots per drum and side, the per-drum values are rough; for some groups there were
  fewer (Quality's own snare hits: 1 spot; its own invented toms: none, so they are not corrected;
  if they were as often real as Fast's, Quality's toms would reach about 0.70).
- The interval covers the luck of the sample, not mistakes of the listener, and the owner found
  many spots very hard.
- Hits where the reference and the model are wrong in the same way cannot be found this way.
- The two modes' intervals overlap: Fast ahead is likely, not certain.

### 5.6 Release 7: newer candidates

Three models published or found since the benchmark, measured like every pipeline (SPEC.md
"Release 7"). A candidate replaces a mode only if it beats it on the own songs; one that comes
within 0.01 of a mode would first get a listening round like section 5.5. None came close, so
none was needed ([ADR 0008](adr/0008-modi.md)).

| Pipeline | Own songs | Kick | Snare | Toms | Hi-hat | Cymbals | MDB | ENST, drummer 3 |
|---|---|---|---|---|---|---|---|---|
| **Quality** (combination) | **0.776** | 0.895 | 0.896 | **0.650** | **0.758** | **0.680** | **0.785** | 0.783 |
| **Fast**: ADTOF, mix | 0.770 | 0.887 | 0.878 | 0.647 | **0.758** | **0.680** | 0.718 | **0.810** |
| MuScriptor medium, Demucs | 0.714 | 0.89 | 0.90 | 0.65 | 0.70 | 0.43 | 0.747 | 0.718 |
| MuScriptor large, Demucs | 0.704 | **0.898** | **0.899** | 0.619 | 0.715 | 0.386 | 0.781 | 0.795 |
| DrumSep with onsets, Demucs | 0.589 | 0.887 | 0.788 | 0.430 | 0.626 | 0.215 | 0.541 | 0.691 |
| DrumSep with onsets, tuned¹ | 0.568 | 0.881 | 0.769 | 0.378 | 0.575 | 0.238 | 0.607 | 0.716 |
| Separate-and-Detect, Demucs² | – | | | | | | 0.497 | – |

*Macro-F1 over 5 classes; class columns: own songs. ¹ Thresholds per class tuned on MDB and ENST
(Demucs stem), never on the own songs. ² Not run on ENST and the own songs, see below.*

On the isolated drum stems (oracle), MuScriptor large reaches 0.811 on MDB and 0.851 on ENST
drummer 3 (medium: 0.766 and 0.791), DrumSep 0.587 and 0.764, Separate-and-Detect 0.517 on MDB.

- **MuScriptor large is the strongest single model on MDB** (0.781 on the Demucs stem, ADTOF
  0.762) and second to ADTOF on ENST drummer 3, clearly better than medium on both, but on the
  own songs it is not: slightly better at kick and snare (+0.003 each),
  worse at toms (−0.031), and like medium far behind ADTOF at hi-hat and cymbals. In place of
  medium inside Quality it would give 0.771 instead of 0.776; large for kick and snare with
  medium for toms 0.777, a tie that needs both models. Demucs plus MuScriptor large takes about
  19 minutes for a 4-minute song on the laptop, just inside the 20-minute budget for Quality.
- With 3 classes (kick, snare, hi-hat) MuScriptor large comes close: 0.837 against Fast 0.841 and
  Quality 0.849. The decision uses 5 classes, as the modes were chosen on (owner, 2026-11-17).
- **DrumSep with onset detection** finds kicks and snares well, but its toms
  and cymbals are weak everywhere (toms 0.05 on MDB). Tuning its thresholds on MDB and ENST
  helped there (MDB +0.07, ENST drummer 3 +0.03) and made the own songs worse (−0.02), as in section 6.
- **Separate-and-Detect** generates drum stems with a diffusion model, about 2.4 times real time
  on an RTX 4090 and far too slow for a laptop CPU. With thresholds tuned on MDB's isolated stems
  its mean F1 stayed about 0.60, against 0.73 for DrumSep and 0.81 for MuScriptor large, so it was
  closed there by a rule set before the run (SPEC.md "Release 7", method 3).

---

## 6. What was tried and did not help

The tuning rule: **choose settings on some data, check them on other data.** Choices made on
MDB were checked on the own songs; choices made on the own songs were cross-validated (tuned on
20 songs, tested on the other 5, five times). The first three rows were measured when 10 own
songs were ready (ADTOF on the mix: 0.788 there).

| Idea | On the tuning data | On unseen own songs | Why |
|---|---|---|---|
| Fuse ADTOF's frame probabilities of mix and stem, tune thresholds per class (chosen on MDB) | big gains (toms 0.35 → 0.54) | **0.788 → 0.729** | MDB's jazz ghost notes call for a very low snare threshold that adds false snares in rock and metal |
| Same, but only the fusion weights | gains | 0.788 → 0.771 | separated stems help ADTOF on MDB, not on the own recordings |
| Vote: a hit counts if 2 of 3 (or 3 of 5) pipelines detect it (chosen on MDB) | big gains | 0.788 → 0.773 | toms and hi-hat better, kick, snare and cymbals worse |
| Consensus across repeated bars: fill in hits that most similar bars have | +0.002 | ±0.000 | only 31 % of the added hits were right: what one bar lacks is usually a real variation (hi-hat left out before a fill), while model errors repeat in every bar |
| Tune ADTOF's thresholds on the own songs (cross-validated) | – | 0.770 → 0.774 | ADTOF's defaults are already close to optimal; the only stable change is the cymbal threshold (0.30 → 0.44, chosen in all five folds, cymbals 0.680 → 0.710) |
| Higher cymbal threshold for ADTOF (0.44 instead of 0.30, from the cross-validation) | – | 25 songs: cymbals +0.03 over all hits, per song ±0; ENST −0.005, MDB −0.004 | too uncertain to change the default |
| Snap notes to the beat grid like the sheet music | – | Quality 0.776 → 0.771, Fast 0.770 → 0.768 | not an optimisation but a check: the notes on paper are as good as the detection |
| Simplify nearly equal bars to their common pattern, for repeat signs in the sheet music | – | similarity 0.6: −0.012 (ENST −0.022); 0.8: ±0.000 (ENST −0.003) | used at 0.8 for readability: the 25 own songs need 2594 instead of 3354 bars (repeat signs alone: 3042), because model errors make most bars differ slightly |

**Lessons:** what is optimal on MDB favours separated stems and jazz subtleties and does not
transfer to rock and metal. And 10 songs were too few: effects seen on them (Quality's lead,
MuScriptor's toms) shrank with 25. Next steps are an error analysis (which classes get confused,
missed or invented, and where the reference itself is wrong) and new candidate models; the
owner decided against fine-tuning.

---

## 7. Decisions

| Decision | Why | Record |
|---|---|---|
| Only open-source models from maintained projects; non-commercial weights allowed | free models, reproducible; NC weights are downloaded by each user, never shipped | [ADR 0002](adr/0002-nc-lizenzen.md) |
| Demucs from the maintained fork | the original repository is archived | [ADR 0001](adr/0001-demucs-fork.md) |
| GPU optional per adapter; CPU by default on the laptop | on the Radeon 840M every model was slower on the GPU | [ADR 0003](adr/0003-rocm-kanal.md) |
| BS-RoFormer "SW" checkpoint | delivers a separate drum stem; origin and licence partly unclear, documented | [ADR 0004](adr/0004-roformer-checkpoint.md) |
| YourMT3+ "PS" variant, later removed | as in the official demo; removed because it came last on the own songs and pins a transformers version with known vulnerabilities | [ADR 0005](adr/0005-yourmt3-variante.md) |
| Release numbers 1, 2, 3 … instead of SemVer | a tool, not a library; owner's preference | [ADR 0006](adr/0006-versionierung.md) |
| Each model in its own environment, called as a subprocess | the models' dependencies conflict; a new candidate is one folder | SPEC.md |
| Cache keyed by input content and adapter code, not by device | results from a rented GPU count on the laptop; comments and translations do not invalidate results | tasks/todo.md (Task 20) |
| Dropped MuScriptor small and MuScriptor medium on the mix | last in every measurement; most expensive job and below ADTOF | config files |
| ADT_STR only on separated stems | trained on isolated drums; hallucinates on the mix | adapter README |
| Rented GPU (RunPod, EU) for development runs, data wiped afterwards | sustained 95 °C on the laptop; licensed data must not stay on third-party machines | tasks/todo.md (Phase 5b) |
| Own songs: quality thresholds, ≥ 2 min, missing passages no reason to reject, approval by ear | references must be good, but real transcriptions are never perfect | section 3 |
| ENST: minus-one tracks, 2/3 drums + 1/3 accompaniment | the common evaluation set with accompaniment | `stickler.datasets.enst` |
| Tune on the target music, with cross-validation | MDB choices did not transfer | section 6 |
| Modes: Fast = ADTOF on the mix with its default thresholds; Quality = the combination | best and robust on all three datasets; Quality slightly better on the target music and kept because it can be clearly better for a particular song; after correcting for reference errors Fast is ahead, Quality stays for now (owner, 2026-11-14) | [ADR 0008](adr/0008-modi.md), sections 1, 5, 5.5 |
| Release 7: Fast and Quality unchanged; MuScriptor large, DrumSep with onsets and Separate-and-Detect stay in the benchmark only | none beats a mode on the own songs (5 classes), none came within 0.01, so no listening round (owner, 2026-11-17) | [ADR 0008](adr/0008-modi.md), section 5.6 |
| Estimate reference errors by ear: 100 error spots, drawn once, judged blind; scoring unchanged | the references are third-party transcriptions; honest numbers without changing the benchmark | section 5.5, SPEC.md "Release 3" |
| torch 2.15 in every model, after Dependabot alerts | known vulnerabilities in older versions; outputs checked before/after (identical, or within the model's own run-to-run variation) | tasks/todo.md |

---

## 8. Limits

- **Small target set.** 25 own songs are enough for cross-validated tuning of a few parameters,
  not for training.
- **References are transcriptions by third parties**, aligned automatically; errors in them count
  against every model alike. About half of the disagreements judged by ear were the reference's
  (section 5.5); the corrected values rest on 100 spots and the owner's ears.
- **Training overlap:** YourMT3+ was trained on ENST; MDB may overlap with the training data of
  some models; RoFormer's training data is unknown.
- **Compound meters** (6/8, 12/8) are not handled by the alignment yet.
- **Licences.** Both modes use weights with a non-commercial licence (ADTOF, MuScriptor). The
  best pipeline without them, Demucs with ADT_STR, scores 0.616 on the own songs instead of 0.770
  and takes about 10 minutes for a 4-minute song instead of 15 seconds (sections 5.1 and 5.4).
- **Five classes only.** Open vs. closed hi-hat and ride vs. crash matter on paper; ADTOF does not
  distinguish them (planned).

---

## 9. Reproduce

See the [CLI guide](cli.md) and the [requirements](requirements.md). The numbers here were measured
with every model on Python 3.12. Since 2026-11-15 `stickler setup` builds ADTOF, Beat This! and
Demucs on 3.14 (for the app); their results on Eye of the Tiger were identical, and Demucs differs
from run to run anyway (its random shift). In short:

```console
uv sync
uv run stickler fetch mdb
uv run stickler fetch enst
uv run stickler setup
uv run stickler run --config config/enst.yaml   # and config/benchmark.yaml, config/own.yaml
uv run stickler eval --config config/enst.yaml
uv run stickler report
```

Own songs need your own recordings and transcriptions (section 3); they are never part of the
repository.
