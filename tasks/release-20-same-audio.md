## One timeline whatever ffmpeg is installed (module `same-audio`, release 20; proposed 2026-12-15)

> Status: **draft, not approved.** Goes into SPEC.md after the owner's answers (last section).
> Source: tasks/todo.md, "Windows and Linux write slightly different sheets from the same MP3"
> (found 2026-12-08). Marks: **measured** (run on this Linux machine, 2026-12-15), **read**
> (code or sources), **inferred**.

**Objective.** An MP3 gives the same samples, so the same sheet, whichever ffmpeg a system has.

### Background: the todo's premise was wrong

The todo says both systems "read through libsndfile" and proposes "ffmpeg's decode, as for M4A".
That is already so: since e904c8e (2026-11-15) MP3 goes through `ffmpeg -c:a flac` into
`cache/_decoded/<sha1 of the file>.flac` (`audio.py:18,31-51`, `runner.py:301`); libsndfile
reads that FLAC. The difference was between two **ffmpeg versions**, not two decoders:

- **ffmpeg 9.1's MP3 demuxer reads the Apple tag `iTunSMPB`**; 9.0.2 and 8.0.1 do not (**read**:
  `libavformat/mp3dec.c` of the official 9.1 and 9.0.2 tarballs).
- Windows shipped gyan.dev's ffmpeg **9.1** up to release 18 (**read**: `git show
  v18:scripts/win_bundle.sh`, `FFMPEG_VERSION=9.1`), and the difference was found on 2026-12-08.
  Since release 19 it ships our own 9.0.2 (d72a1bf, `pins.env`). Linux's ffmpeg was 9.0.2.
- So **Windows has most likely matched Linux since release 19**, and the problem returns on any
  system whose ffmpeg is 9.1 or later: .deb/.rpm and AppImage (system or build host:
  `nfpm.yaml:71`, `appimage.sh:97`), the Flatpak (GNOME runtime; its ffmpeg version is not known
  here), and Mac/Windows the day `pins.env` moves to 9.1.

### Proof (measured, Linux)

ffmpeg 9.1 was built from the official tarball (GPG signature of the FFmpeg release key
FCF986EA15E6E293A5644F10B4322F04D67658D8 verified; flags of `scripts/ffmpeg_flags.sh`, without
x86 assembly because nasm is missing). Frames after decoding to 44.1 kHz stereo:

| file | 8.0.1 / 9.0.2 | 9.1 |
|---|---|---|
| "Reach The Top" (iTunSMPB 528/2681, no Xing) | 8,252,928 | **8,249,719** (= 8,252,928 - 3209) |
| silent test MP3, tag, no Xing (priming 528, remainder 1000, 20 frames) | 23,040 | 21,512 |
| encoded MP3 with iTunSMPB, no Xing (start only) | 883,584 | 883,056 |
| encoded MP3 with LAME header, with or without tag | 882,000 | 882,000 |
| any MP3 without tag | same | same |

9.1's start time for "Reach The Top" is 0.011973 s = 528 samples. The todo's 18,715 and 18,707
are 100 fps frames: 8,252,928/441 and 8,249,719/441. **Beat This! on both FLAC decodes** (CPU,
own temp cache): 403 beats on 9.0.2, 405 on 9.1 (two more at 177.40 s and 177.84 s, at the end);
102 downbeats on both, each 0 to 20 ms earlier (mean 11.2 ms); one 2-beat bar on 9.0.2, none
on 9.1. The written bars were not run (needs the separation; too heavy here).

### What 9.1 does (read, n9.1 `mp3dec.c`, `demux_utils.c`)

- Keys: the ID3 comment `comment-iTunSMPB` (language missing, `xxx`/`und`, or any 3-letter one)
  or a bare `iTunSMPB` (a TXXX frame). Value: four hex numbers (16 digits at most): reserved,
  priming, remainder, samples. Rejected if a number is over 2^40, priming over 16384 or
  samples 0. If a Xing/Info/VBRI frame count is known, priming + samples + remainder must equal
  frames x samples per frame, else the tag is ignored.
- **A LAME header wins**: the tag is skipped when the header already set a start skip (measured:
  882,000 either way). A file with Xing but no LAME encoder version string and the tag: not tested.
- Effect: skip `priming` at the start (it includes the decoder delay, so 528 where LAME's means
  1105), discard after `priming + samples`, set start_time and the duration.
- **No option turns it off.** The demuxer's only option is `usetoc`. `-flags2 +skip_manual` also
  switches off LAME's skip (measured: 883,584 where 9.0.2 gives 882,000): not the old timeline.
- Measured: `-skip_initial_bytes N` (N = length of the ID3v2 tag) hides the tag from the demuxer,
  keeps LAME/Xing (it is in the first frame): identical to 9.0.2 on all five files above on
  9.0.2 and 9.1 (882,000 / 883,584 / 8,252,928). A pipe does not work (LAME file: 882,479).

### How common (measured on the owner's library, read-only)

9 of 1,281 MP3s (0.7 %) have `iTunSMPB` and no Xing/LAME frame: those are changed by 9.1;
another 2 have both (no change). Sources: Apple Music/iTunes, Logic, GarageBand exports; encoders
like LAME write a header instead. One owner's library, so a guess for others.

### Options for one timeline

1. **Always ignore the tag** (`-skip_initial_bytes` past the ID3v2 tag, in `audio.readable` and
   every other ffmpeg call that decodes a song: `audio.load`, `load_mono`, `playback.playable`).
   Version independent, 6 lines, and it is the timeline Linux, Mac, Windows >= 19 and the own
   benchmark set already have: **no cached result of theirs changes**.
2. **Always honour it ourselves** on every version: read Xing/LAME and the tag, decode untrimmed,
   cut. Gives Apple's intended samples, but needs our own header parsing (M/L), changes results of
   those files for everyone, and 9.0.2 would need the same cut. Only worth it if players need it.
3. **A fixed own ffmpeg in every package**: Mac/Windows have it; Flatpak (module), AppImage
   (bundle) are possible, .deb/.rpm are not (they take the system's). L, and still fragile to the
   next ffmpeg change elsewhere. Not needed with 1.

### What the players do (unknown, to be measured)

Not known and not checked: Media Foundation (Windows), Core Audio (Mac, probably honours Apple's
tag, **inferred** from who writes it), GStreamer (Linux; its parser reads Xing/LAME, tag unknown).
Under option 1 the clicks sit on the old timeline; a player that cuts 528 samples plays such a file
12 ms early against them (only those 0.7 %). Measure, then decide; if one differs, play the
FLAC copy (`playable`) there: 36 MB per 3-minute song, 0.7 s once.

### Cached results and stored data

- **Results** (key: SHA-1 of the original + adapter digest, `runner.py:271`): untouched under 1
  for everyone except Windows <= 18 users, whose `<sha>.flac` for tagged files was cut by 9.1.
  Those results (beats, hits, piano) are the 9.1 timeline and stay served: wrong by 12 ms,
  for about 0.7 % of songs. No `digests.yaml` pair applies (that is for edits without behaviour change).
- **`cache/_decoded`**: named by the file's hash, never replaced (`audio.py:38-40`), so those
  Windows copies stay too. Name the copies with a recipe number (`<sha>.v2.flac`) so the old are
  not used; they stay on disk unless cleaned (up to 36 MB each, only for tagged files).
- **Corrections** are per song path and content digest, not per result. `first_downbeat` counts
  on the corrected beats, so it would move only if a beat appears or goes before it; in "Reach
  The Top" the two extra beats are at the end (measured). Not a real risk: no change planned.

### Recommendation

Option 1. The cause is proven and version dependent, so the fix must be independent of the
version: tell ffmpeg to start behind the ID3 tag. It keeps every existing result valid except the
few Windows <= 18 ones, needs no benchmark (all sets are WAV/FLAC, `mdb.py:95`, `enst.py`), and
makes a later ffmpeg bump (Mac, Windows) a non-event. Players come second, after measuring.

### Success criteria

1. A test builds the silent MP3 above (no encoder needed: header `FF FB 90 00` + zeros per frame,
   an ID3v2.3 COMM or TXXX `iTunSMPB`) and asserts that the decode of `audio.readable` has all
   23,040 frames. **It fails on any ffmpeg that handles the tag** (measured: 21,512 on 9.1).
2. The same for a file with a LAME header: its decode keeps the header's cut (an encoded file gave 882,000).
3. Reach The Top's decode on 9.1 equals the 9.0.2 decode in length and offset (lag 0).
4. No digest pair needed (`stickler cache-digests` before and after, if `run.py` is untouched).

### Which CI runner catches a 9.1

Only a runner whose ffmpeg is >= 9.1. `ubuntu-26.04` apt has 8.0.1 (container measured): not.
`macos-15` does `brew install ffmpeg` (`mac.yml:51`): latest, so likely 9.1 or newer (not
checked). `windows-2025` runs our bundled 9.0.2 (`win.yml`): catches only when `pins.env` moves.
So the test is effective on the Mac runner, and on Windows and Mac at a pin bump; add the test to
the `ffmpeg-windows` job and `mac_ffmpeg_test.sh` so the bundled builds are tested, not only
the system's. The Flatpak and AppImage's ffmpeg are not tested anywhere today.

### Tasks

1. `audio.py`: a helper for the ID3v2 length and the extra input argument in the four decode calls;
   the `_decoded` name with a recipe number; comments of `audio.py:16`, `beat_this/run.py:5` (S).
2. The test of criteria 1 and 2, in pytest, and run in the two bundled-ffmpeg jobs (S).
3. Measure the three players on one click MP3 and decide on `playable` (S to M, after 1).
4. Checks: `scripts/check.sh task`, no benchmark, no mutation run.

### Out of scope

Honouring the tag (option 2), our own header parser, a new benchmark, a change of any model.

### Questions for the owner

1. **Which timeline for MP3s with `iTunSMPB` and no LAME header?** Recommend: ignore the tag
   (option 1): the timeline of almost all existing results. Honouring it gives Apple's samples
   but recomputes and needs our own parser.
2. **The few Windows <= 18 results made with 9.1's cut:** leave them (recommended, 12 ms on
   about 0.7 % of songs, until a song's results are removed), or version the cache key
   for tagged files only (every system would recompute those, for no benefit elsewhere)?
3. **If a player proves to cut the tag:** play the FLAC copy there (disk, 36 MB per song)?
   Recommend: yes, only for a player that differs by more than 5 ms, decided after the measurement.
