# The piano on whole songs

Module `piano-benchmark` (SPEC.md). Run on 7 and 8 December 2026 with `config/piano.yaml`; songs,
pipelines and the limit were fixed before the first run. Nothing was tuned on these songs.

**In short:** on 20 songs with an acoustic piano in a band, the app's pipeline reaches a note F1 of
**0.913**. The limit for the release was 0.75, so it is met. Without separating the piano first it is
0.590, and on the song's own piano, without the band, 0.977. Written on the beats of the song, as
the sheet shows it, 0.904 remain. With an electric piano the app is weaker, about 0.80, measured on
only 4 of 10 songs.

## What was measured

- **The songs:** 30 of the test split of Slakh2100-redux (CC BY 4.0), 20 with only acoustic pianos and
  10 with only electric ones: in the order of their numbers, the first with at least 200 piano
  notes. They are MIDI arrangements played by sampled instruments, so every note of the reference is
  known exactly.
- **The note F1:** a note counts as found when its pitch is right and its start lies within 50 ms.
  It is taken over all notes of all songs. Beside it stands the mean of the songs' own figures, as a few
  songs with many notes can hide a bad one.
- **The pipelines:** the app's (BS-RoFormer separates the piano, Transkun hears the notes), Transkun
  on the song's own piano track (what the transcriber can do at best), and Transkun on the whole mix
  (no separation).

## Songs with an acoustic piano

| Pipeline | Songs | Errors | Note F1 | Precision | Recall | Mean of the songs | Weakest song |
|---|---:|---:|---:|---:|---:|---:|---|
| the song's own piano + Transkun | 20 | 0 | 0.977 | 0.981 | 0.973 | 0.931 | 0.000 Track01901 |
| **BS-RoFormer + Transkun (the app)** | 20 | 0 | 0.913 | 0.915 | 0.912 | 0.859 | 0.000 Track01901 |
| the same, as written on the beats | 20 | 0 | 0.904 | 0.907 | 0.902 | 0.853 | 0.000 Track01901 |
| the whole mix + Transkun | 20 | 0 | 0.590 | 0.476 | 0.778 | 0.521 | 0.003 Track01901 |

- **The separation costs 0.064** (0.977 to 0.913), and it is worth it: without it, more than half
  of the notes written are wrong (precision 0.476).
- **The register counts.** The middle of the keyboard is found best; the lowest and the highest notes
  are missed most:

| Pipeline | below C3 | C3–B3 | C4–B4 | C5 and above |
|---|---:|---:|---:|---:|
| the song's own piano + Transkun | 0.905 | 0.988 | 0.990 | 0.894 |
| **BS-RoFormer + Transkun (the app)** | 0.799 | 0.925 | 0.943 | 0.778 |
| the same, as written on the beats | 0.794 | 0.911 | 0.937 | 0.774 |
| the whole mix + Transkun | 0.314 | 0.684 | 0.631 | 0.460 |

- **One song is not a piano part.** Track01901 has 0.000 even on its own piano track: the track holds
  224 notes, all of them MIDI note 42, which is the closed hi-hat on a drum track; probably
  it was filed under the wrong instrument. Transkun writes no note there. The song stays in, as the
  list was fixed before the run; without it the app would have 0.917 and a mean of 0.905.

## Songs with an electric piano

Reported without a limit.

| Pipeline | Songs | Errors | Note F1 | Precision | Recall | Mean of the songs | Weakest song |
|---|---:|---:|---:|---:|---:|---:|---|
| the song's own piano + Transkun | 10 | 0 | 0.902 | 0.964 | 0.847 | 0.914 | 0.850 Track01880 |
| **BS-RoFormer + Transkun (the app)** | 4 | 6 | 0.797 | 0.914 | 0.707 | 0.797 | 0.750 Track01886 |
| the same, as written on the beats | 4 | 6 | 0.783 | 0.899 | 0.694 | 0.783 | 0.748 Track01882 |
| the whole mix + Transkun | 10 | 0 | 0.339 | 0.225 | 0.682 | 0.346 | 0.174 Track01898 |

**The app's figure here is incomplete:** the run was stopped after 4 of the 10 songs (owner,
2026-12-08), as the rule rests on the acoustic ones alone. "Errors" counts the six songs not measured; one
of them, Track01907, had run into the time limit while other programs kept the computer busy.
On the 4 songs the separation costs about 0.11 (the mean of the songs: 0.911 on their own piano,
0.797 in the app), more than on the acoustic ones. The app writes few wrong notes (precision
0.914) and misses more (recall 0.707); it is weakest in the upper half of the keyboard:

| Pipeline | below C3 | C3–B3 | C4–B4 | C5 and above |
|---|---:|---:|---:|---:|
| the song's own piano + Transkun | 0.946 | 0.894 | 0.902 | 0.892 |
| **BS-RoFormer + Transkun (the app)** | 0.936 | 0.883 | 0.775 | 0.716 |
| the same, as written on the beats | 0.936 | 0.842 | 0.763 | 0.716 |
| the whole mix + Transkun | 0.182 | 0.309 | 0.393 | 0.405 |

## How loud the piano is

Two rendered pianos ("Don't Stop Me Now", "What I've Done") under rock songs that have none, the piano 5,
10.4 and 16 dB below the whole mix (`config/piano_mix.yaml`, run on 8 December 2026). At 10.4 dB
"Piano" asks for at least 0.85, fixed before the run: it is met, with **0.891**. A third song is
planned and not there yet.

| Pipeline | 5 dB | 10.4 dB | 16 dB |
|---|---:|---:|---:|
| the piano alone + Transkun | 0.986 | 0.986 | 0.986 |
| **BS-RoFormer + Transkun (the app)** | 0.958 | 0.891 | 0.732 |
| the whole mix + Transkun | 0.728 | 0.413 | 0.187 |

A quiet piano loses notes rather than gaining wrong ones: from 5 to 16 dB the app's recall falls
from 0.937 to 0.620, its precision only from 0.980 to 0.894. The lowest notes go first:

| The app at | below C3 | C3–B3 | C4–B4 | C5 and above |
|---|---:|---:|---:|---:|
| 5 dB | 0.932 | 0.956 | 0.975 | 0.944 |
| 10.4 dB | 0.653 | 0.884 | 0.956 | 0.937 |
| 16 dB | 0.322 | 0.691 | 0.844 | 0.801 |

## Where no piano plays

In "Everlong", "Highway to Hell" and "Back in Black", 12 minutes together, the app's pipeline writes one
note (`config/piano_none.yaml`). Other songs give more: "Believer" 24 notes, nearly all shorter than
0.1 s. Below 10 notes per minute the apps therefore say "No Piano Found".

## Real recordings: agreement with a transcription

Eight songs of RWC Popular with a piano played live (`config/piano_rwc.yaml`, run on 8 December 2026).
Their MIDI is itself a transcription, aligned to the recording, so these figures say **how far two
transcriptions agree, not how accurate the piano is**. The alignment's accuracy is not known, so the
start may lie within 50 or 100 ms. There are no stems, so there is no figure for the piano alone.

| Pipeline | Songs | Within 50 ms | Within 100 ms | Weakest song (50 ms) |
|---|---:|---:|---:|---|
| with drums: **the app** | 3 | 0.691 | 0.706 | 0.504 RWC_P070 |
| with drums: the whole mix + Transkun | 3 | 0.556 | 0.567 | 0.396 RWC_P070 |
| without drums: **the app** | 5 | 0.668 | 0.719 | 0.617 RWC_P075 |
| without drums: the whole mix + Transkun | 5 | 0.642 | 0.685 | 0.613 RWC_P075 |

The app's songs, within 50 ms: P051 0.655, P066 0.965, P070 0.504, P071 0.675, P072 0.671, P073 0.678,
P075 0.617, P077 0.682.

- **The separation helps on real recordings too**, most where drums play (0.556 to 0.691).
- **One song agrees almost completely** (P066, 0.965), so the app can write a real band recording well.
  In the other seven about a third of the notes or more differ. Whether the app or the reference is
  wrong there, these figures cannot tell.

## As written on the sheet

The sheet puts each note on a grid made of the song's beats, which Beat This! finds in the mix. Scored
at the times where the sheet puts them, the notes of the acoustic songs reach **0.904** instead of
0.913, so the grid costs 0.009. It costs most in Track01902 (0.847 to 0.793) and Track01887 (0.996 to
0.978).

The tables were measured before the sheet kept one beat level per song (SPEC.md, "One beat level per
song"). That rule changes the beats of 5 of the 30 songs. Two of them have notes in the app's figures and
were measured again on 2026-12-08, with and without the rule; without it they gave the figures of the
first run. Track01904 stays at 0.910, Track01917 has one wrong note more (0.991 to 0.990), which the
0.904 over all songs does not show. The note ends as written lose 24 of about 26,000 notes, so those two
figures below (0.329 and 0.307) are about 0.001 too high; most of it is Track01917 (0.864 to 0.825). Of the
other three, Track01901 has no piano notes to find, and Track01932 and Track01935 were not measured in the app.

## Where the notes end

Here a note must also end at the right time: within 50 ms or 20 % of its length. The reference is
taken twice, ending the notes when the key is let go and when the pedal is.

Acoustic:

| Pipeline | onset | onset and end (key) | onset and end (pedal) |
|---|---:|---:|---:|
| the song's own piano + Transkun | 0.977 | 0.488 | 0.436 |
| **BS-RoFormer + Transkun (the app)** | 0.913 | 0.335 | 0.325 |
| the same, as written on the beats | 0.904 | 0.329 | 0.307 |
| the whole mix + Transkun | 0.590 | 0.187 | 0.182 |

Electric:

| Pipeline | onset | onset and end (key) | onset and end (pedal) |
|---|---:|---:|---:|
| the song's own piano + Transkun | 0.902 | 0.445 | 0.562 |
| **BS-RoFormer + Transkun (the app)** | 0.797 | 0.324 | 0.405 |
| the same, as written on the beats | 0.783 | 0.302 | 0.385 |
| the whole mix + Transkun | 0.339 | 0.086 | 0.091 |

The ends are much less certain than the starts, even on the song's own piano. On the acoustic songs
Transkun's ends agree slightly better with the key, on the electric ones with the pedal. So read the
lengths of the written notes as a suggestion.

## Time and memory

On a laptop processor of 2019 (Intel Core i5-8365U, 8 threads, Linux in WSL, no graphics card),
the separation takes 5.1 times the song's length and the transcription 0.8 times: about 24 minutes for a 4-minute song (the acoustic songs). The most memory a
step took was 4.1 GB. A newer laptop is faster: there it is about 10 minutes
([requirements.md](../requirements.md)).

## What the figures do not say

- **They are no accuracy on real recordings**; for those there is only the agreement above. Slakh is synthesized and mono, and its instruments
  have a similar loudness; a real mix has a stereo image and a mixer's hand.
- What BS-RoFormer's checkpoint was trained on is unknown (ADR 0004), so it may have seen Slakh.
- The apps' sheet is simplified by default, which the figure "as written" leaves out; that costs up to
  another 0.02, measured on the references.

## Song by song

Note F1 of each song.

Acoustic:

| Song | Notes | Own piano | The app | As written | Mix |
|---|---:|---:|---:|---:|---:|
| Track01878 | 1037 | 0.934 | 0.807 | 0.800 | 0.382 |
| Track01881 | 1256 | 0.989 | 0.964 | 0.964 | 0.587 |
| Track01883 | 385 | 0.953 | 0.855 | 0.850 | 0.405 |
| Track01887 | 5900 | 0.999 | 0.996 | 0.978 | 0.812 |
| Track01888 | 1018 | 0.986 | 0.867 | 0.853 | 0.408 |
| Track01892 | 1909 | 0.969 | 0.852 | 0.853 | 0.551 |
| Track01893 | 323 | 1.000 | 0.981 | 0.978 | 0.335 |
| Track01896 | 1374 | 0.980 | 0.911 | 0.912 | 0.704 |
| Track01899 | 713 | 0.997 | 0.934 | 0.934 | 0.530 |
| Track01900 | 1125 | 0.997 | 0.891 | 0.891 | 0.468 |
| Track01901 | 224 | 0.000 | 0.000 | 0.000 | 0.003 |
| Track01902 | 1558 | 0.982 | 0.847 | 0.793 | 0.518 |
| Track01903 | 1517 | 0.962 | 0.879 | 0.876 | 0.634 |
| Track01904 | 1986 | 0.939 | 0.910 | 0.910 | 0.783 |
| Track01906 | 216 | 1.000 | 0.964 | 0.957 | 0.188 |
| Track01917 | 738 | 1.000 | 0.992 | 0.990 | 0.699 |
| Track01925 | 1899 | 1.000 | 0.988 | 0.988 | 0.833 |
| Track01937 | 1363 | 0.948 | 0.773 | 0.757 | 0.486 |
| Track01940 | 873 | 0.996 | 0.867 | 0.869 | 0.563 |
| Track01943 | 769 | 0.989 | 0.911 | 0.901 | 0.539 |

Electric:

| Song | Notes | Own piano | The app | As written | Mix |
|---|---:|---:|---:|---:|---:|
| Track01880 | 523 | 0.850 | 0.787 | 0.783 | 0.349 |
| Track01882 | 379 | 0.860 | 0.754 | 0.748 | 0.559 |
| Track01886 | 284 | 0.995 | 0.750 | 0.753 | 0.280 |
| Track01898 | 325 | 0.939 | 0.898 | 0.845 | 0.174 |
| Track01907 | 395 | 0.945 | – | – | 0.273 |
| Track01911 | 402 | 0.957 | – | – | 0.330 |
| Track01913 | 666 | 0.981 | – | – | 0.269 |
| Track01928 | 297 | 0.905 | – | – | 0.248 |
| Track01932 | 1708 | 0.857 | – | – | 0.645 |
| Track01935 | 473 | 0.857 | – | – | 0.331 |

## Run it again

```bash
uv run stickler fetch slakh_piano
uv run stickler run  --config config/piano.yaml
uv run stickler eval --config config/piano.yaml   # results/piano/metrics.csv, summary.csv
```
