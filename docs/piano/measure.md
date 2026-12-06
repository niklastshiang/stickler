# piano-measure: the piano's separator and transcriber

Module `piano-measure` (SPEC.md, "Piano"). Written by `scripts/piano_measure.py report`
from `data/piano-measure/results.json`; the times are this laptop's CPU (AMD Ryzen AI 5 340 w/ Radeon 840M).

## Note F1 on the exact mixes

Pitch and onset within 50 ms (`mir_eval`, no offsets); precision / recall / F1; "below C3" is the share of the reference's notes under C3 that are found.

| Mix | Pipeline | Notes | Precision | Recall | F1 | Below C3 |
|---|---|---:|---:|---:|---:|---:|
| Don't Stop Me Now over Everlong (1827 notes) | the clean rendering, Transkun V2 | | 0.993 | 0.997 | 0.995 | |
|  | the clean rendering, ByteDance | | 0.961 | 0.996 | 0.978 | |
| | Demucs htdemucs_6s + Transkun V2 | 1259 | 0.654 | 0.450 | **0.533** | 0.18 |
| | Demucs htdemucs_6s + ByteDance | 2500 | 0.376 | 0.515 | **0.434** | 0.22 |
| | RoFormer + Transkun V2 | 1636 | 0.939 | 0.841 | **0.888** | 0.47 |
| | RoFormer + ByteDance | 2013 | 0.735 | 0.810 | **0.771** | 0.37 |
| What I've Done (live) over Highway to Hell (1333 notes) | the clean rendering, Transkun V2 | | 0.990 | 0.960 | 0.975 | |
|  | the clean rendering, ByteDance | | 0.884 | 0.959 | 0.920 | |
| | Demucs htdemucs_6s + Transkun V2 | 151 | 0.795 | 0.090 | **0.162** | 0.14 |
| | Demucs htdemucs_6s + ByteDance | 442 | 0.292 | 0.097 | **0.145** | 0.31 |
| | RoFormer + Transkun V2 | 1122 | 0.989 | 0.833 | **0.904** | 0.71 |
| | RoFormer + ByteDance | 2468 | 0.434 | 0.804 | **0.564** | 0.57 |

## Time on the laptop

Each stage alone, in seconds; the last rows scale the whole analysis (separation and transcription) to a song of 4 minutes, as the mean over the five songs.

| Song | Length | Demucs htdemucs_6s | RoFormer | Transkun V2 on Demucs htdemucs_6s | ByteDance on Demucs htdemucs_6s | Transkun V2 on RoFormer | ByteDance on RoFormer |
|---|---:|---:|---:|---:|---:|---:|---:|
| Don't Stop Me Now over Everlong | 219 s | 63 | 957 | 70 | 108 | 71 | 110 |
| What I've Done (live) over Highway to Hell | 209 s | 59 | 844 | 70 | 104 | 70 | 102 |
| Don't Stop Me Now (Queen) | 209 s | 59 | 848 | 69 | 104 | 69 | 103 |
| Unfaithful (Rihanna) | 225 s | 64 | 918 | 74 | 114 | 75 | 115 |
| My Immortal (Evanescence) | 263 s | 72 | 1085 | 83 | 135 | 85 | 136 |

| Pipeline | Minutes for a 4-minute song |
|---|---:|
| Demucs htdemucs_6s + Transkun V2 | 2.4 |
| Demucs htdemucs_6s + ByteDance | 3.1 |
| RoFormer + Transkun V2 | 17.9 |
| RoFormer + ByteDance | 18.6 |

## Agreement on the own songs

Note F1 of each pipeline against RoFormer + Transkun V2 (the spike's best; no exact reference exists for these songs), and the number of notes.

| Song | Demucs htdemucs_6s + Transkun V2 | Demucs htdemucs_6s + ByteDance | RoFormer + Transkun V2 | RoFormer + ByteDance |
|---|---:|---:|---:|---:|
| Don't Stop Me Now (Queen) | 0.82 (1841) | 0.45 (1558) | 1.00 (2042) | 0.90 (2125) |
| Unfaithful (Rihanna) | 0.88 (971) | 0.45 (2062) | 1.00 (871) | 0.96 (917) |
| My Immortal (Evanescence) | 0.76 (1214) | 0.48 (2234) | 1.00 (1409) | 0.79 (1883) |

## Decision

The rule, fixed before the figures (SPEC.md): at most 5 minutes for a 4-minute song; htdemucs_6s if its F1 is at least 0.85 on both mixes and at most 0.03 below RoFormer's, else RoFormer; Transkun V2, unless it alone takes the analysis past 5 minutes while ByteDance stays within them at an F1 at most 0.02 lower (then the owner decides).

- **Separator:** RoFormer
- **Transcriber:** Transkun V2
- **The piano analysis of a 4-minute song:** about 17.9 minutes
- separator roformer: htdemucs_6s F1 0.533, 0.162 against RoFormer 0.888, 0.904 (needs ≥ 0.85 and at most 0.03 below)
- the analysis takes 17.9 min, longer than a few; no other pipeline is both faster and as good

## Addenda: faster separators

Measured after the figures above, as the owner allows a longer analysis only when there is no alternative, on the exact mixes with Transkun V2 and the same laptop. **RoFormer, one window:** BS-Roformer-SW covers each sample with two windows (its config's `num_overlap: 2`); with 1 the separation does half the work. **Piano-only small model:** [tjpurdy/Piano-Separation-Model-small](https://huggingface.co/tjpurdy/Piano-Separation-Model-small) at revision `d9b10d7`, a BS-RoFormer of 17 MB trained on the piano alone (CC BY-NC 4.0), through its own `inference.py` (overlap 0.25).

| Mix | Separator | Notes | Precision | Recall | F1 | Below C3 | Separation | Minutes for 4 minutes |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Don't Stop Me Now over Everlong | RoFormer, two windows | 1636 | 0.939 | 0.841 | **0.888** | 0.47 | 957 s | 18.8 |
|  | RoFormer, one window | 1640 | 0.937 | 0.841 | **0.886** | 0.46 | 471 s | 9.9 |
|  | Piano-only small model | 1799 | 0.836 | 0.823 | **0.830** | 0.47 | 134 s | 3.9 |
| What I've Done (live) over Highway to Hell | RoFormer, two windows | 1122 | 0.989 | 0.833 | **0.904** | 0.71 | 844 s | 17.5 |
|  | RoFormer, one window | 1117 | 0.984 | 0.824 | **0.897** | 0.70 | 462 s | 10.2 |
|  | Piano-only small model | 1139 | 0.807 | 0.689 | **0.744** | 0.39 | 113 s | 3.5 |
