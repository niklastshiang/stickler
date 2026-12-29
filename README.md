<p align="center">
  <img src="docs/screenshots/overview.gif" width="800" alt="Animation: Stickler opens a song, works through detecting the hits, finding the beat and writing the notes, then shows the drum sheet music with the sounding bar marked in blue as the song plays, switches to the piano and follows its sheet too" />
</p>

<p align="center">
  <img src="packaging/icons/ng.tshia.Stickler.svg" width="96" alt="Stickler's icon: a sound wave that fans out into a staff on a sheet, with two beamed eighth notes" />
</p>

<h1 align="center">
  <code>STICKLER://SHEETMUSIC</code>
</h1>

<p align="center">
  <strong>Sheet music from your songs. Local, with open-source models.</strong><br/>
  <em>Stickler: a pedant. And someone who holds the sticks.</em>
</p>

<p align="center">
  Latest: <a href="https://github.com/niklastshiang/stickler/releases/tag/v21"><strong>Release 21: Stickler flexes its ARM</strong></a>
</p>

<p align="center">
  <a href="https://flatpark.org/apps/ng.tshia.Stickler/"><img src="https://flatpark.org/badges/get-it-on-flatpark.svg" height="56" alt="Get it on FlatPark" /></a>
</p>

<p align="center">
  <a href="LICENSE"><img src="docs/badges/facts-license.svg" alt="license: GPL-3.0-or-later" /></a>
  <img src="docs/badges/facts-python.svg" alt="python 3.12 · 3.15" />
  <img src="docs/badges/facts-coverage.svg" alt="coverage" />
  <a href="https://github.com/niklastshiang/stickler/releases/latest"><img src="docs/badges/facts-version.svg" alt="version" /></a>
  <img src="docs/badges/facts-local.svg" alt="runs 100% local" />
</p>

<p align="center">
  <img src="docs/badges/fun-burgers.svg" alt="burgers" />
</p>

<p align="center"><sub>Badges: <a href="scripts/badges.py">scripts/badges.py</a>, rendered with <a href="https://shieldcn.dev">shieldcn</a>.</sub></p>

<p align="center">
  <a href="#-install-the-app"><strong>Install</strong></a> ·
  <a href="#-the-app">The app</a> ·
  <a href="#-results">Results</a> ·
  <a href="docs/cli.md">CLI guide</a> ·
  <a href="docs/report.md">Benchmark report</a> ·
  <a href="https://github.com/niklastshiang/stickler/releases">Releases</a>
</p>

---

## `> WHAT IS THIS`

**Stickler** turns a song into sheet music: its drums, and its piano on two staves. Give it an
MP3, FLAC, Opus, M4A or any other audio file and you get the notes as MusicXML or PDF. Everything
runs locally, with open-source models from actively maintained projects.

Take the notes as a first draft to finish in MuseScore. On real rock, metal and pop recordings
about three in four hits match third-party transcriptions, and judged by ear about 87 % are right
(see [`> RESULTS`](#-results)). The piano gets about nine in ten notes right on synthesized band
songs with an acoustic piano; real recordings are harder.

The desktop app is for musicians who never open a terminal: drop a song in, play along with the
detected notes, export a PDF. It comes for Linux as a Flatpak (from FlatPark or as a file), an
AppImage, a `.deb` for Ubuntu and an `.rpm` for Fedora, and as a native app for the Mac and for
Windows 11, see
[`> INSTALL THE APP`](#-install-the-app).

I started Stickler as a test bench for a question that reading papers did not settle: which
combination of drum separation and transcription model produces the best notes? Every model
lives in its own adapter with its own Python environment and is scored against the same
references (kick, snare, toms, hi-hat and cymbals, every hit accurate to ±50 ms), on benchmark
data and on real music, which counts more. The results are in [`> RESULTS`](#-results).

---

## `> THE APP`

<p align="center">
  <img src="docs/screenshots/sheet.png" width="400" alt="The drum sheet music, the sounding bar marked during playback" />
  <img src="docs/screenshots/piano.png" width="400" alt="The piano part of the same song on two staves" />
  <img src="docs/screenshots/corrections.png" width="400" alt="The corrections sidebar: tempo half or double, beats per bar, the first beat, simplify, repeat signs" />
  <img src="docs/screenshots/dark.png" width="400" alt="The sheet music in the dark style" />
</p>

<p align="center"><sub><b>Play along</b>: the bar that sounds is marked &nbsp;·&nbsp; <b>Switch</b>: the piano of the same song &nbsp;·&nbsp; <b>Correct</b>: tempo, meter and the first beat, without analysing again &nbsp;·&nbsp; <b>Dark</b>: follows the system</sub></p>

<p align="center"><sub>The song is "Reach The Top" by Shane Ivers (<a href="https://www.silvermansound.com">silvermansound.com</a>), <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>; the notes are Stickler's transcription of its drums and its piano. The animation leaves out the piano's wait, about 10 minutes.</sub></p>

**How it goes**

1. Open a song, or drop it onto the window. The first time, Stickler asks to download its models.
2. Wait about 15 seconds while it detects the hits, finds the beat and writes the notes.
3. Play along: the bar that sounds is marked. Wrong tempo, meter or first beat, or a song in
   6/8? Fix it in the corrections sidebar, without analysing again. There, too: "Compact"
   notation or Elaine Gould's *Behind Bars*, and "Uncertain Notes": drum notes Stickler is
   unsure about are paler on the screen, so you know where to listen twice.
4. Switch to **Piano** in the header for the piano part. The first time, Stickler asks to
   download two more models; then the piano takes about 10 minutes, more on a slower computer.
   You can go on with the drums meanwhile.
5. Play your part yourself: **Without Drums** or **Without Piano** plays the song without the
   instrument shown. The first time for a song, Stickler separates it (several minutes).
6. Export the sheet music as PDF or MusicXML, the separated drum or piano track, or the song
   without it, as FLAC or WAV.

---

## `> INSTALL THE APP`

Every [release](https://github.com/niklastshiang/stickler/releases) has the app for Linux on
x86_64 and on 64-bit ARM (aarch64), in four forms each, for a Mac with Apple silicon, and for
Windows 11. On first start it asks to
download its two models once; after that it runs offline. Stickler ships no model itself, and each comes with its own licence, which the app names
before the download; some are for non-commercial use only (see [`> LICENSE`](#-license)).

| What | How much |
|---|---|
| System | Linux on x86_64 or 64-bit ARM (the `.deb`: Ubuntu 26.04 or newer; the `.rpm`: Fedora 44 or newer), a Mac with Apple silicon and macOS 26, or Windows 11 on x64 |
| Download on first start | about 1.8 GB on Linux (ADTOF and Beat This!); the app names the size before it downloads |
| First drum-track export | about 1.2 GB more (Demucs) |
| The piano, when you first switch to it | about 3 GB more (BS-RoFormer and Transkun) |
| Memory | about 1 GB while the drums are analysed, up to about 4 GB for the piano |
| Also needed | no Python, `uv` or ffmpeg to install; on Windows Microsoft's Visual C++ Redistributable, if the PC lacks it (the app says so and links it); the Flatpak takes the GNOME 51 runtime from Flathub, the `.deb` and `.rpm` take Python, GTK and ffmpeg from the system |

More on disk, memory and time: [requirements](docs/requirements.md).

**Ubuntu** (26.04 or newer) and **Fedora** (44 or newer): download `Stickler-<version>_amd64.deb`
or `Stickler-<version>.x86_64.rpm` and open it with the Software app, or install it in a
terminal; the package manager brings what Stickler needs from the system. Use one way to install
Stickler, not the Flatpak as well: both would show up in the app menu.

```bash
sudo apt install ./Stickler-21_amd64.deb      # Ubuntu
sudo dnf install ./Stickler-21.x86_64.rpm     # Fedora
```

**Linux on ARM** (aarch64, 64-bit): the same app and models, from files of their own:
`Stickler-<version>_arm64.deb`, `Stickler-<version>.aarch64.rpm`,
`Stickler-<version>-aarch64.flatpak` and `Stickler-<version>-aarch64.AppImage`. They install like
their siblings on this page, with the ARM file's name in the command; FlatPark has Stickler for
x86_64 only so far. I have tried them only on GitHub's ARM machines, not on a desk with
speakers: if you run Stickler on ARM, [tell me how it goes](https://github.com/niklastshiang/stickler/issues).

**Flatpak** (recommended on GNOME): from [FlatPark](https://flatpark.org/apps/ng.tshia.Stickler/), a
Flatpak remote, which brings updates through the Software app or `flatpak update`:

[![Get it on FlatPark](https://flatpark.org/badges/get-it-on-flatpark.svg)](https://flatpark.org/apps/ng.tshia.Stickler/)

```bash
flatpak remote-add --if-not-exists --user flatpark https://dl.flatpark.org/flatpark.flatpakrepo
flatpak install --user flatpark ng.tshia.Stickler
```

Or download `Stickler-<version>.flatpak` and open it with GNOME Software, or install it in a
terminal; the GNOME runtime comes from Flathub:

```bash
flatpak install --user Stickler-21.flatpak
```

Both are the same app (same id). If you installed the `.flatpak` file, remove it first with
`flatpak uninstall --user ng.tshia.Stickler` (without `--delete-data`, so the downloaded models and
results stay).

**AppImage** (any distribution): download `Stickler-<version>-x86_64.AppImage`, make it executable
and start it.

```bash
chmod +x Stickler-21-x86_64.AppImage && ./Stickler-21-x86_64.AppImage
```

**Mac**: download `Stickler-<version>.dmg`, open it and drag Stickler to
Applications. macOS blocks the first start of an app that is not from the App Store: allow it
once under **System Settings › Privacy & Security › Open Anyway**. The steps one by one, and
what to do when that button is missing: [Installing Stickler on a Mac](docs/install-macos.md).

**Windows 11**: download `Stickler-<version>-setup.exe` and open it. Windows warns before the
first start of a program it does not know yet: choose **More info**, then **Run anyway**. The
installer needs no administrator rights and puts Stickler in the Start menu and on the desktop.
The steps one by one, and what to do on a company PC: [Installing Stickler on Windows](docs/install-windows.md).

### Updating

**Check for Updates…** in the app's main menu (the Stickler menu on a Mac, Help on Windows)
asks GitHub for the newest release and says which file to download for the way you installed
Stickler; it downloads nothing itself. With **Check for updates at every start** it does the
same at every start and shows a new release once. That box is ticked on the welcome page at the
first start (and in the Windows installer); untick it there, or later in the dialog, and
Stickler goes online for this only when you ask.

### Moving to another computer

**Back Up…** in the app's main menu (the Stickler menu on a Mac) saves your settings, recent
songs, corrections and analyses in one file; **Restore Backup…** on the new computer brings
them back, on Linux, a Mac or Windows. Songs open with their corrections without a new analysis, even
from another folder. The models are downloaded again.

### Removing it

Choose **Uninstall Stickler…** in the app's main menu (the Stickler menu on a Mac, File on
Windows). It removes the app with its models and analyses; a box removes your settings, recent
songs and corrections too. The AppImage and the Mac app move themselves to the Bin, the `.deb`
and the `.rpm` ask for your password, Windows' own uninstaller removes the program; the Flatpak (from FlatPark too) opens the Software app on Stickler's page, where you
press Uninstall and choose whether its data goes too. To free the models' space but keep the app, choose
**Remove Downloaded Models…** instead.

Without the app:

**Windows:** **Settings › Apps › Installed apps**, then **Uninstall** next to Stickler: it asks
the same question.

**Mac:** choose **Remove Downloaded Models…** in the Stickler menu with its box ticked, then
drag Stickler from Applications to the Bin.

<details>
<summary><b>Flatpak</b>: one command removes the app with its models, results and settings</summary>

```bash
flatpak uninstall --delete-data ng.tshia.Stickler
```

</details>

<details>
<summary><b>Ubuntu, Fedora</b>: remove the package and Stickler's folders</summary>

Remove it with the Software app or in a terminal, then Stickler's three folders as for the
AppImage below:

```bash
sudo apt remove stickler     # Ubuntu
sudo dnf remove stickler     # Fedora
```

</details>

<details>
<summary><b>AppImage</b>: delete the file and Stickler's folders</summary>

Delete the file, then Stickler's three folders (the models, with the Python and
downloads they were set up with, are in the first two):

```bash
rm -r ~/.local/share/stickler ~/.cache/stickler ~/.config/stickler
```

</details>

---

## `> WHY`

I'm a beginner on the drums. Do you know how hard it is to find sheet music for even slightly
niche music?
I do, because I looked.

Then I found a few services that can transcribe songs into sheet music. But I'm not crazy
enough to spend €20 when I already have an active AI subscription.

And just like that, the thought was born: rebuilding this can't be rocket science. Even
better: locally, so it runs on my own PC.

A dream come true.

---

## `> RESULTS`

Macro-F1 over 5 classes (kick, snare, toms, hi-hat, cymbals). Time: a 4-minute song on a laptop
CPU (AMD Ryzen AI 5 340).

| Mode | Pipeline | Own songs¹ | MDB Drums | ENST-Drums² | Time |
|---|---|---|---|---|---|
| **Fast** (default) | ADTOF on the original mix | 0.770 | 0.718 | **0.810** | ~15 s |
| **Quality** | MuScriptor medium on the Demucs stem for kick, snare and toms, ADTOF on the mix for hi-hat and cymbals | **0.776** | **0.785** | 0.783 | ~14 min |

¹ 25 commercial rock, metal and pop recordings of mine, references from musescore.com
transcriptions. Corrected for errors in these references (release 3: I judged 100 spots blind by
ear): Fast 0.867,
Quality 0.842.
² Drummer 3, the part no model was trained on. Some models may have seen MDB Drums or the other
ENST-Drums parts during training, so my own songs are the fairest test.

- **ADTOF is the strongest single model**, and on real recordings it works best on the original
  mix. **Quality** is only slightly better against the references (better on 16, worse on 2 of
  25 songs, mostly the snare), at about 56 times the computing time; corrected for reference
  errors, Fast is ahead. Try Quality when Fast misses things in a particular song.
- **The piano** (BS-RoFormer separates it, Transkun hears the notes) reaches a note F1 of 0.91 on
  20 synthesized band songs with an acoustic piano (Slakh2100, pitch right and start within
  50 ms); without the separation it is 0.59. The lowest and the highest notes are missed most.
  More: [the piano's benchmark](docs/piano/benchmark.md).
- **About half of the disagreements I judged by ear were errors of the reference transcriptions**,
  so Fast gets about 87 % of the hits right on real music, not 77 %.
<details>
<summary><b>More findings</b>: newer models, snapping, fusion, GPUs</summary>

- **Newer models did not beat the modes** (release 7): MuScriptor large 0.704, DrumSep with onset
  detection 0.589 on my own songs; Separate-and-Detect stayed far behind on MDB. MuScriptor
  large is the strongest single model on MDB but weaker than ADTOF at hi-hat and cymbals on real
  songs.
- **Snapping to the beat grid** for the sheet music costs almost nothing.
- **Fusion, voting, threshold tuning and bar filling did not help on real music:** they all
  looked good on MDB and did not transfer to rock and metal. Details, per-instrument tables and every decision: [**benchmark report**](docs/report.md).

On the laptop's Radeon 840M every model was slower on the GPU than on the CPU
([ADR 0003](docs/adr/0003-rocm-kanal.md)); NVIDIA GPUs speed up the slow models 10–30×.

</details>

---

## `> HOW IT WORKS`

<p align="center">
  <img src="docs/images/how-it-works.svg" alt="stickler notate: song → Fast (ADTOF on the mix) or Quality (Demucs, MuScriptor for kick, snare and toms, ADTOF for hi-hat and cymbals) plus Beat This! → notation → MusicXML, PDF and optionally the drum track" width="100%" />
</p>

**Behind it, the benchmark** that picked these models:

```
  Song ──┬──► Separation ─────► Drum stem ───► Transcription ────► drums.mid
         │    none · demucs     (or mix)       adtof · adt_str              │
         │    roformer · oracle                muscriptor                   │
         │                                                                  ▼
         └──► Beat tracking ──► beats.json ──────────────────────► Scoring against
              beat_this                                            the reference
                                                                   ±50 ms · 5/3 classes
```

- **One adapter per model.** Each model gets a folder with its own `pyproject.toml` and its own
  `uv` environment. The harness calls it as a subprocess and never imports model code. A new
  candidate only needs a folder and a config entry.
- **Results are cached** under a key made from the input's content and the adapter's code, so a
  result is reused on any device and an interrupted run resumes where it stopped.
- **An adapter that crashes or hits its time limit** is logged, and the others keep computing.

---

## `> CANDIDATES`

| Stage | Adapter | Project | License |
|---|---|---|---|
| Separation | `demucs` | [adefossez/demucs](https://github.com/adefossez/demucs) 4.1, `htdemucs_ft` (maintained fork) | MIT |
| Separation | `roformer` | [python-audio-separator](https://github.com/nomadkaraoke/python-audio-separator), BS-Roformer-SW | MIT / weights unclear |
| Transcription | `adtof` | [ADTOF-pytorch](https://github.com/xavriley/ADTOF-pytorch) (Zehren et al.) | CC BY-NC-SA |
| Transcription | `adt_str` | [ADT_STR](https://huggingface.co/Pierfrancesco/adt-str) (2026), τ = 0.8 | CC BY-SA |
| Transcription | `muscriptor_s`, `muscriptor_m`, `muscriptor_l` | [MuScriptor](https://github.com/muscriptor/muscriptor) (Kyutai/IRCAM, 2026); large since release 7 | MIT / weights CC BY-NC |
| Transcription | `drumsep_onset` | [MDX23C DrumSep](https://github.com/nomadkaraoke/python-audio-separator) (aufr33/jarredou) with onsets per drum stem (release 7) | MIT / weights unclear |
| Transcription | `sad` | [Separate-and-Detect](https://github.com/ddman1101/Separate-and-detect) (Hsu et al., 2026; release 7) | MIT |
| ~~Transcription~~ | ~~`yourmt3`~~ | YourMT3+, removed 2026-11-13: last on the own songs, outdated dependencies with known vulnerabilities; results stay in the [report](docs/report.md) | – |
| Separation (piano) | `roformer_piano` | [python-audio-separator](https://github.com/nomadkaraoke/python-audio-separator), BS-Roformer-SW, its piano stem | MIT / weights unclear |
| Transcription (piano) | `transkun` | [Transkun V2](https://github.com/Yujia-Yan/Transkun) (Yan and Duan, 2024) | MIT / weights not stated |
| Beats | `beat_this` | [Beat This!](https://github.com/CPJKU/beat_this) (CPJKU, 2024) | MIT |

I record every model decision that was not obvious as an ADR in [`docs/adr/`](docs/adr/).
Source, version and my own measurements are in each adapter's README.

---

## `> ROADMAP`

**Next**

- [ ] Quality mode in the app (today it runs Fast)
- [ ] Finer classes for the sheet music (open/closed hi-hat, ride/crash)

<details>
<summary><b>Done</b>: releases 1–21</summary>

**Done**

- [x] Scoring by class, cache, time limits, error log, HTML report
- [x] Separators Demucs and BS-RoFormer; transcribers ADTOF, ADT_STR, MuScriptor (YourMT3+ measured, then removed)
- [x] Beat tracking with Beat This!, alignment and quality criteria for own songs
- [x] Full runs over MDB Drums and the own songs; GPU runs on rented hardware
- [x] Combinations, fusion, voting, tuning and bar consensus measured (section 6 of the report)
- [x] Sheet music: quantization, MusicXML, PDF via MuseScore, drum track export (`stickler notate`)
- [x] Everything in English; report, CLI guide and requirements in [`docs/`](docs/)

**Release 1**

- [x] ENST-Drums as a third dataset, 25 own songs
- [x] `stickler notate --mode fast|quality`
- [x] **Release 1:** the command line tool

**Release 2**

- [x] Readable sheet music: similar bars simplified, repeat signs (about a quarter fewer bars)
- [x] **Release 2:** readable sheet music

**Release 3**

- [x] Error analysis on real songs: confused, missed and invented hits, reference errors judged blind by ear (`stickler errors`, `stickler listen`, with badges)
- [x] **Release 3:** honest numbers

**Release 4**

- [x] Groundwork for the app: progress, cancelling and setup for every long step

**Release 5: the application**

- [x] Design the interface together, following the GNOME Human Interface Guidelines
- [x] Application with a GTK 4 and libadwaita interface: sheet music, playback with the detected hits, corrections, export of PDF, MusicXML and the separated drum track, app icon in GNOME style
- [x] English, German and Spanish
- [x] A first-run assistant that downloads the models
- [x] Release pipeline: Flatpak and AppImage with every release
- [x] **Release 5:** the desktop app

**Release 6**

- [x] Click volume that follows the song's loudness; the band's name in the PDF; removing the models from the app
- [x] **Release 6:** polish for the app

**Release 7**

- [x] New candidate models: DrumSep with onset detection, MuScriptor large, Separate-and-Detect (none beats Fast or Quality on real songs)
- [x] The app starts the models without a network connection
- [x] **Release 7:** new candidates

**Release 8**

- [x] A native macOS app (SwiftUI) over the same core: sheet music with zoom and pinch, exports, the setup assistant, English, German and Spanish
- [x] A `.dmg` for Apple silicon that brings its own Python, `uv` and ffmpeg
- [x] **Release 8:** the Mac app

**Release 9**

- [x] A `.deb` for Ubuntu and an `.rpm` for Fedora, tested in clean systems before every release
- [x] **Release 9:** Linux packages

**Release 10**

- [x] Back Up… and Restore Backup…: settings, songs, corrections and analyses in one file, from Linux to the Mac and back
- [x] Uninstall Stickler… in every package; a dark Mac icon
- [x] **Release 10:** keep and remove

**Release 11**

- [x] A native Windows 11 app (WinUI 3) over the same core: sheet music, playback, corrections, exports, backup and uninstall, in one installer without administrator rights
- [x] Playback and corrections in the Mac app
- [x] The website shows the Mac app in "A look around"
- [x] **Release 11:** Windows

**Release 12**

- [x] The apps and the Windows installer in French
- [x] Check for Updates… in every app, and the check at every start offered on the welcome page
- [x] Windows: uninstalling removes every folder again, and corrections show in about a second
- [x] **Release 12:** French and Check for Updates…

**Release 13**

- [x] A sheet without notes says why ("No Drums Found", "No Beat Found") in every app
- [x] Fixes from a full test of the Mac app: a test tone no longer fails, sizes with the language's decimal mark, the recent songs scroll and are buttons
- [x] The GTK app's widget tests run in CI
- [x] **Release 13:** Say why a sheet is empty

**Release 14**

- [x] The bars follow the downbeats: one odd bar near the start no longer shifts the rest
- [x] Compound time: 6/8 and 12/8, with the correction "Beat divided in" in every app
- [x] Notation "Compact" or "Behind Bars (Gould)", for every song, in every app
- [x] **Release 14:** Bars, compound time and notation after Gould

**Release 15**

- [x] A new icon: a sound wave that fans out into a staff, with two beamed eighths
- [x] Night blue as Stickler's colour: the Mac icon's tile, the website, the app stores' banner
- [x] filelock 4.3.3 in the models' environments (Dependabot)
- [x] **Release 15:** New icon, night blue

**Release 16**

- [x] The piano: BS-RoFormer separates it, Transkun hears the notes (`stickler piano`)
- [x] The piano's notation on two staves: hands, voices, key and spelling, pedal (`stickler notate --instrument piano`)
- [x] The piano's benchmark: Slakh2100, the mixes at three levels, RWC's live piano
- [x] "Drums | Piano" in every app: the piano's models on the first switch, the drums meanwhile, its notes audible, its exports
- [x] One beat level per song, and the tempo mark at the song's main counting level
- [x] Mutation and property testing of the core (ADR 0009)
- [x] **Release 16:** The piano

**Release 17**

- [x] A package for [FlatPark](https://flatpark.org), a Flatpak remote, that unpacks the release's `.deb` (`packaging/flatpark/`, ADR 0010)
- [x] "Check for Updates…" in a Flatpak from a remote points to `flatpak update`
- [x] **Release 17:** Ready for FlatPark

**Release 18**

- [x] Without Drums / Without Piano: the song plays without the instrument shown, and is saved without it as FLAC or WAV
- [x] Uncertain notes: drum hits with a low certainty are paler on the screen, never in the PDF or MusicXML
- [x] FlatPark installs Stickler from a Linux archive of its own (`Stickler-<n>-x86_64-cp314.tar.gz`), and hears of each release through its publish action
- [x] Smaller `.deb` and `.rpm`, simpler code, and a test run of 40 seconds instead of 7 minutes
- [x] **Release 18:** Your band, minus you

**Release 19**

- [x] A bar shows how far the separation of the drums or the piano is
- [x] Windows: an installer less than half the size, with an audio-only ffmpeg of its own and Microsoft's Windows App Runtime fetched when a PC lacks it
- [x] Smaller models: their environments leave out what no model uses, about 180 MB less to download
- [x] Before a release, FlatPark's own copy of the package is built and started with the new archive
- [x] **Release 19:** Stickler went on a diet

**Release 20**

- [x] Every MP3 plays in step with its sheet on Linux, Mac and Windows, and gives the same sheet on each
- [x] What's New: a small window after an update says what the release brings
- [x] Mac: Stickler is offered under "Open With" in the Finder, without becoming the default
- [x] Windows: the models download on a freshly installed system, and the uninstaller leaves nothing behind
- [x] A release tag becomes a draft only when its checks are green and its notes are written
- [x] **Release 20:** Stickler found the beat

**Release 21**

- [x] Linux on ARM (aarch64): `.deb`, `.rpm`, Flatpak and AppImage, with all five models of the app, tested on GitHub's ARM machines
- [x] The About window links to the website, Telegram, the source and the bug reports, and thanks the open models
- [x] **Release 21:** Stickler flexes its ARM

</details>

---

## `> BUILD IT YOURSELF`

> **Documentation:** [CLI guide](docs/cli.md) · [Requirements](docs/requirements.md) ·
> [Benchmark report](docs/report.md) ·
> [Contributing](CONTRIBUTING.md) (issues welcome, no pull requests)

### Prerequisites

Stickler needs **`uv`** for the Python environments and **`ffmpeg`** to decode audio. Everything
else, including Python (3.14 for ADTOF, Beat This!, Demucs and Transkun; 3.12 for the piano's
separator and the benchmark-only models) and PyTorch, `uv` fetches for each adapter itself.

**Fedora, Bluefin and related**

```console
brew install uv          # or: curl -LsSf https://astral.sh/uv/install.sh | sh
sudo dnf install ffmpeg-free
```

**Debian, Ubuntu and related**

```console
curl -LsSf https://astral.sh/uv/install.sh | sh
sudo apt install ffmpeg
```

### Setup

```console
git clone https://github.com/niklastshiang/stickler.git
cd stickler/
uv sync
git config core.hooksPath .githooks    # checks before every commit
uv run stickler fetch mdb              # download MDB Drums (CC BY-NC-SA)
uv run stickler setup                  # all adapter environments and weights
uv run stickler doctor                 # what's still missing?
uv tool install --editable .           # optional: `stickler` in every folder
```

> MuScriptor weights are gated: accept the license on Hugging Face, then run `uvx hf auth login`.
> The GPU setup is optional: `stickler setup --device cuda` (NVIDIA) or `--device rocm` (AMD).
> Disk, memory and time per mode: [requirements](docs/requirements.md).

<details>
<summary><b>Benchmark</b>: run the models, score them, write the report</summary>

```console
uv run stickler run      # computes the matrix from config/benchmark.yaml (overnight)
uv run stickler eval     # results/metrics.csv and results/summary.csv
uv run stickler align    # align own songs, check them and write click.wav
uv run stickler bar-lines   # the sheet's bar lines against the own songs' scores
uv run stickler notate song.mp3                  # sheet music (MusicXML, PDF), Fast mode
uv run stickler notate song.mp3 --mode quality --drums drums.flac   # more accurate, plus drum track
uv run stickler report   # results/report.html
```

</details>

---

## `> ORIGIN`

<p align="center">
  <img src="docs/badges/origin-built-with.svg" alt="built with Claude Code" />
  <img src="docs/badges/origin-code.svg" alt="code: 100% AI" />
  <img src="docs/badges/origin-decisions.svg" alt="decisions: 100% human" />
  <img src="docs/badges/origin-tokens.svg" alt="tokens used" />
</p>

Claude (Anthropic) wrote, tested and documented all of the code, in Claude Code.

I set the goals, choose the candidates and the songs, make the decisions and check the results
by ear.

<details>
<summary><b>The rules for the code</b>: four, and the repository enforces them</summary>

To keep the code from quietly getting worse, the repository enforces four rules:

- **Specification first, then code.** What gets built is set out in [`SPEC.md`](SPEC.md), the plan
  in [`tasks/`](tasks/). My decisions are recorded in [`docs/adr/`](docs/adr/).
- **Tests first** and a minimum coverage of 85%.
- **A floor guard checks every diff.** It triggers when checks are silenced, tests are skipped or
  limits are lowered. Such a commit is blocked, see [`CONSTRAINTS.md`](CONSTRAINTS.md).
- **Model choices follow the measurements**, also when the result is inconvenient: after the
  correction for reference errors Fast beat Quality, and tuning that helped on MDB was dropped
  because it hurt real music.

</details>

<details>
<summary><b>What the AI used</b>: 4,749 M tokens for release 21</summary>

Claude Code logs the tokens of every response; [`scripts/ai_usage.py`](scripts/ai_usage.py) sums
them. Every computer that works on Stickler records its days in [`docs/usage/`](docs/usage/), and
the table adds them up. The logs reach back to 13 November 2026; the first two days of the
project (the command line tool's start) are missing. Most tokens are cache reads: the
conversation so far, read again with every response.

| Period | Model | Responses | Output tokens | Cache read | Tokens |
|---|---|---:|---:|---:|---:|
| 13 Nov–12 Dec 2026 | Claude Opus 5.5 (the work, reviews, French, the update check, the notation row, the icon and the night blue, the piano, FlatPark, releases 18 and 19; Linux) | 7,304 | 5.7 M | 2,109 M | 2,131 M |
| 19 Nov–23 Dec 2026 | Claude Fable 5.2 (the Windows playback and corrections, the bars, compound time, notation after Gould, research, releases 17, 19 and 20; Linux) | 1,600 | 1.6 M | 346 M | 355 M |
| 24 Nov–16 Dec 2026 | Claude Sonnet 5.5 (subagents; Linux) | 4,598 | 3.7 M | 619 M | 641 M |
| 23 Dec 2026 | Claude Opus 5.6 and Sonnet 5.6 (release 20; Linux) | 128 | 0.11 M | 17 M | 17 M |
| 19 Nov 2026 | Claude Fable 5.2 (on the Mac) | 610 | 0.63 M | 153 M | 155 M |
| 19 Nov–3 Dec 2026 | Claude Opus 5.5 (on the Mac; the app test and the empty sheet) | 2,020 | 1.1 M | 492 M | 499 M |
| 23 Dec 2026 | Claude Opus 5.6 (on the Mac; release 20's check) | 69 | 0.07 M | 15 M | 16 M |
| 18 Nov–9 Dec 2026 | Claude Opus 5.5 (on the Windows PC; the Windows app, the piano's benchmark) | 3,236 | 3.1 M | 918 M | 932 M |
| | **Total, release 21** (about 145 hours active; 69 short Claude Haiku 5.5 responses included; the work of 28 and 29 December, ARM among it, ran in Claude's cloud, which keeps no logs, and is missing) | | | | **4,749 M** |

</details>

---

## `> MORE DETAILS`

<details>
<summary><b>Own songs</b>: why real recordings count, and how they are aligned and checked</summary>

Real music is messier than benchmark data, so Stickler also scores the models on my own songs:
sheet music as MIDI from musescore.com and a recording from my own collection.

Such notes and the recording don't line up: intros are missing, tempos drift, and transcribers
leave passages out. So `stickler align` lays the notes onto the recording, hit by hit, using the
beats from Beat This! and the rhythm patterns in the Demucs stem, linked via DTW. Passages
without a counterpart are excluded.

A song enters the scoring only if its reference passes four checks. They use no transcription
model, so no model grades itself, and their thresholds are calibrated on MDB, whose references
are demonstrably correct:

| Criterion | Threshold |
|---|---|
| Paired note beats that sit cleanly on the recording (±70 ms) | ≥ 95% |
| Note hits with an audible attack in the drum stem (±50 ms) | ≥ 85% |
| Clear attacks in the stem that appear in the notes | ≥ 90% |
| Evaluated music (excluded passages do not count) | ≥ 2 min |

Passages that only exist in the sheet music, such as extra repeats, are dropped from the
reference. They are reported, but they are no reason to reject a song.
If the automatic checks are fooled, for example by a bass bleeding into the drum stem, I can
approve a song by ear after listening to its `click.wav`.

To check by ear, `stickler align` writes a `click.wav` per song: the recording on the left, clicks
on the note hits on the right.

</details>

<details>
<summary><b>Key figures</b>: tests, datasets and coverage of the last release, for developers</summary>

```console
scripts/check.sh task
```

```json
{
  "adapter": { "separation": 3, "transcription": 8, "beats": 1 },
  "datasets": { "mdb_drums": 23, "enst_drums": 64, "own_songs": 25, "slakh_piano": 30, "rwc_piano": 8 },
  "tests": 3138,
  "app_widget_tests": 130,
  "smoke_tests_with_models": 17,
  "mac_tests": 354,
  "win_tests": 384,
  "coverage_percent": 99,
  "coverage_minimum": 85,
  "adrs": 10,
  "version": 21,
  "status": "release 21: Stickler flexes its ARM"
}
```

| Key | Meaning |
|---|---|
| `app_widget_tests` | The GTK app's windows, on an invisible screen: `scripts/gtk.sh test`, also in the workflow `check` |
| `smoke_tests_with_models` | Runs real models, therefore not part of the default run: `uv run pytest -m adapters` |
| `mac_tests` | The Mac app's: `SticklerCore` (214, `swift test`, on Linux and macOS) and the app with its screenshots (140), run by the workflow `mac` |
| `win_tests` | The Windows app's: `SticklerCore` (324) and `SticklerAudio` (60), on Linux and Windows; the app itself is built and photographed by the workflow `win` |
| `coverage_minimum` | Below this, the pre-commit hook blocks. Limit and rules in [`CONSTRAINTS.md`](CONSTRAINTS.md) |
| `own_songs` | Described in `references/own/`. Only songs that pass the quality criteria enter the scoring |

</details>

<details>
<summary><b>Repository layout</b>: where what is</summary>

```
stickler/
├── src/stickler/        # Harness: api, cli, runner, align, onsets, evaluate, datasets/
├── src/stickler_app/    # the app logic shared by the three apps (no GTK, tested)
├── src/stickler_gtk/    # the GTK app: ui/ (widgets)
├── adapters/            # one folder per model, each with its own uv environment
│   ├── _common/         # shared helpers: device selection, meta.json, drum MIDI
│   ├── separators/      # demucs, roformer, roformer_piano
│   ├── transcribers/    # adtof, adt_str, muscriptor_s/_m/_l, drumsep_onset, sad, transkun
│   └── beats/           # beat_this
├── config/              # benchmark, own, enst and piano configs
├── mac/                 # the macOS app (release 8): SticklerCore, the SwiftUI app
├── win/                 # the Windows app (release 11): SticklerCore, SticklerAudio, the WinUI app, the installer
├── po/                  # translations (German, Spanish, French), po/LINGUAS lists them
├── packaging/           # Flatpak manifest, FlatPark package, .deb and .rpm (nfpm), MetaInfo, desktop file, icons, font
├── references/own/      # own songs: title, recording, manual exclusions
├── tests/               # pytest; smoke tests with real models under -m adapters
├── scripts/             # check.sh, floor_guard.py, gtk.sh (run the app), appimage.sh, i18n.sh, …
├── docs/                # report, CLI guide, requirements; adr/: decision records
├── tasks/               # plan and task list
└── data/ cache/ results/   # datasets, intermediate results, evaluation (not in the repo)
```

</details>

---

## `> LICENSE`

**The code of Stickler** is under the [**GNU General Public License, version 3 or later**](LICENSE)
(GPL-3.0-or-later), from release 5 on; releases 1–4 were published under MIT and stay so. This
covers the harness, adapters, scripts, tests, the app and the documentation. You may use, study,
change and share it, also commercially; whoever passes on a changed version must pass it on under
the same licence, with its source code. Copyright © 2026 Niklas Tshiang Tshiananga.

**The models** are not affected by this. Stickler only downloads them when you agree on the
app's first start or run `stickler setup`; they
are not in the repository and come with their own licenses, see
[`> CANDIDATES`](#-candidates). Some weights are non-commercial
([ADR 0002](docs/adr/0002-nc-lizenzen.md)): whoever downloads them is bound by those terms, and a
package that bundles them must respect them too.

**Data:** MDB Drums is under CC BY-NC-SA 4.0, ENST-Drums under CC BY-NC-ND 4.0 (research only),
Slakh2100 under CC BY 4.0, RWC Popular under CC BY-NC 4.0 (`stickler fetch` downloads them). Sheet music and recordings of my own songs belong to their authors and are
therefore not in the repository.

---

## `> SUPPORT MY WORK`

Nobody reads this anyway. But if you ever run into me in real life, feel free to buy me a
burger. 🍔

---

<p align="center">
  <a href="https://github.com/niklastshiang/stickler/releases">Releases</a> ·
  <a href="https://github.com/niklastshiang/stickler/issues">Report a bug</a> ·
  <a href="docs/cli.md">CLI guide</a> ·
  <a href="docs/report.md">Benchmark report</a> ·
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

<p align="center">
  <strong><code>> ONE, TWO, THREE, FOUR. THE STICKLER IS COUNTING._</code></strong>
</p>
