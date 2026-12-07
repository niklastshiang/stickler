"""RWC Popular (Goto et al., ISMIR 2002): its eight songs that name a piano played live.

Produced recordings, CC BY-NC 4.0 (https://zenodo.org/records/18656623). Their MIDI was
transcribed after the recording and aligned by dynamic time warping, checked by ear (Balke et al.,
TISMIR 2026; https://github.com/rwc-music/rwc-annotations). So it is no exact reference: a figure
on these songs is agreement with a transcription, not accuracy (SPEC.md, module
`piano-benchmark`, decision 2).

`fetch` downloads the archive of all 100 songs (4.1 GB), checks its MD5, keeps the eight and
deletes the archive. Every one of them has the piano in a track of its own (checked 2026-12-07),
which is written to a MIDI file beside the song's.

Cite when publishing figures: M. Goto, H. Hashiguchi, T. Nishimura, R. Oka, "RWC Music Database:
Popular, Classical, and Jazz Music Databases", Proc. ISMIR 2002.
"""

from __future__ import annotations

import logging
import shutil
import zipfile
from pathlib import Path

import mido

from stickler.datasets.download import download
from stickler.datasets.piano import AS_IS, PianoTrack

log = logging.getLogger(__name__)

ARCHIVE_URL = "https://zenodo.org/api/records/18656623/files/RWC-P.zip/content"
ARCHIVE_MD5 = "960a11a2d7fb603ad0dae8428f53d4f0"  # as published on Zenodo
COMMIT = "0a1a6c31dbe73a7f5d44f7caef8cd0999402a4c2"  # of rwc-annotations, 2026-06-26
MIDI_URL = (
    f"https://raw.githubusercontent.com/rwc-music/rwc-annotations/{COMMIT}"
    "/01_annotations_preprocessed/MIDI_aligned/RWC-P"
)
WITH_DRUMS, WITHOUT_DRUMS = "with_drums", "without_drums"
PIANOS = range(4)  # General MIDI's acoustic pianos, counted from 0

# Song → its group and its MIDI's SHA-256. RWC_P075 has 19 drum notes in 194 seconds.
SONGS = {
    "RWC_P051": (
        WITH_DRUMS,
        "cb2fe8edab297bce8bc69abb87228d63b607802ee1342e4f83c7d0337ff62791",
    ),
    "RWC_P066": (
        WITH_DRUMS,
        "c128a2ec6e2d96344dba70c44223fedfccdffe61c52f464137155f2421e604fb",
    ),
    "RWC_P070": (
        WITH_DRUMS,
        "f9b6924e1d07425ca1c85e105cef9e52a358195c1ac21364ad7a36560e1d5383",
    ),
    "RWC_P071": (
        WITHOUT_DRUMS,
        "94a780684434539d91b0544649e362c6da2c622ae30f3abfefe1163ca8b9097d",
    ),
    "RWC_P072": (
        WITHOUT_DRUMS,
        "184a2e7c90dbe0fe604528822e96152868ebe5117439e60f2e6a361b9ed425e4",
    ),
    "RWC_P073": (
        WITHOUT_DRUMS,
        "d797cf8aa2e74d08e78e47179792472ad1c307cacb45320f3fbed86dab968b63",
    ),
    "RWC_P075": (
        WITHOUT_DRUMS,
        "5153172ab0c0d066fb3e65cbb0751c73c07a169c9bf33f340960a65bd877f9ac",
    ),
    "RWC_P077": (
        WITHOUT_DRUMS,
        "57b4be0cad198c3061b540a573fc75711aa9f67a4c815709dda09a4bf338b933",
    ),
}


def piano_only(midi: Path, out: Path) -> bool:
    """Writes the piano's track of `midi`, with the tempo track, to `out`; False without one."""
    song = mido.MidiFile(midi)
    tempo, *parts = song.tracks
    pianos = [
        track
        for track in parts
        if any(m.type == "program_change" and m.program in PIANOS and m.channel != 9 for m in track)
    ]
    if not pianos:
        return False
    out.parent.mkdir(parents=True, exist_ok=True)
    piano = mido.MidiFile(type=1, ticks_per_beat=song.ticks_per_beat)
    piano.tracks.extend([tempo, *pianos])
    piano.save(out)
    return True


def _paths(target: Path, song: str) -> tuple[Path, Path, Path]:
    """The song's recording, its MIDI and the piano's."""
    return (
        target / "audio" / f"{song}.wav",
        target / "midi" / f"{song}.mid",
        target / "piano" / f"{song}.mid",
    )


def tracks(target: Path) -> list[PianoTrack]:
    """The songs with a piano track; empty unless all recordings and MIDI files are there."""
    result = []
    for song, (group, _) in SONGS.items():
        audio, midi, piano = _paths(target, song)
        if not audio.is_file() or not midi.is_file():
            return []
        if piano.is_file():
            result.append(PianoTrack(song, audio, None, (piano,), group, AS_IS))
    return result


def _unpack(archive: Path, target: Path) -> None:
    with zipfile.ZipFile(archive) as songs:
        for song in SONGS:
            audio = _paths(target, song)[0]
            audio.parent.mkdir(parents=True, exist_ok=True)
            part = audio.with_suffix(".part")
            with songs.open(f"RWC-P/{song}.wav") as source, part.open("wb") as f:
                shutil.copyfileobj(source, f)
            part.replace(audio)


def fetch(target: Path, archive_url: str = ARCHIVE_URL, midi_url: str = MIDI_URL) -> int:
    """Downloads what is missing; returns the number of songs with a piano track. A song without
    one is left out and named in the log."""
    for song, (_, sha256) in SONGS.items():
        _, midi, piano = _paths(target, song)
        download(f"{midi_url}/{song}.mid", midi, sha256)
        if not piano.is_file() and not piano_only(midi, piano):
            log.warning("%s left out: its MIDI has no track of a piano", song)
    if not all(_paths(target, song)[0].is_file() for song in SONGS):
        archive = target / "RWC-P.zip"
        download(archive_url, archive, ARCHIVE_MD5, "md5")
        _unpack(archive, target)
        archive.unlink()
    return len(tracks(target))
