"""Slakh2100-redux (Manilow et al., WASPAA 2019): 30 songs of the test split with a piano.

Songs rendered from MIDI with sampled instruments, CC BY 4.0 (https://zenodo.org/records/4599666).
Each stem comes with the MIDI that rendered it, so the reference is exact. Zenodo has one archive
of 104 GB; `fetch` takes the chosen songs' files from a copy on Hugging Face at a pinned revision
and checks each against the SHA-256 in `slakh_piano.yaml` (SPEC.md, module `piano-benchmark`).

Slakh's class "Piano" holds harpsichords and clavinets too, and the MIDI program does not say
what sounds; the stem's `plugin_name` does. `choose` made the list before any model ran
(`scripts/slakh_piano_list.py`).

Cite when publishing figures: E. Manilow, G. Wichern, P. Seetharaman, J. Le Roux, "Cutting Music
Source Separation Some Slakh", Proc. WASPAA 2019.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import cache
from pathlib import Path, PurePosixPath

import yaml

from stickler import audio
from stickler.datasets.download import download
from stickler.datasets.piano import PER_SET, PianoTrack

SONGS = Path(__file__).with_name("slakh_piano.yaml")
REPOSITORY = "J1mmymm/MIMuT_Data_v2"
REVISION = "3a62b3a1c8bb263a6a6ac37559070339ddb81080"
SPLIT = "data/Slakh2100_redux/test"
BASE = f"https://huggingface.co/datasets/{REPOSITORY}/resolve/{REVISION}/{SPLIT}"

ACOUSTIC, ELECTRIC = "acoustic", "electric"
WANTED = {ACOUSTIC: 20, ELECTRIC: 10}
MIN_NOTES = 200
MIX = "mix.flac"
PIANO = "piano.flac"  # the sum of a song's piano stems, if it has several

# What sounds, by the stem's plugin. Not in the list: scarbee_clavinet_full and harpsichord
PLUGINS = {
    "alicias_keys": ACOUSTIC,
    "august_foerster_grand": ACOUSTIC,
    "concert_grand": ACOUSTIC,
    "grand_piano": ACOUSTIC,
    "ragtime_piano": ACOUSTIC,
    "the_gentleman": ACOUSTIC,
    "the_giant_hard_and_tough": ACOUSTIC,
    "the_giant_modern_studio": ACOUSTIC,
    "the_giant_vibrant": ACOUSTIC,
    "the_grandeur": ACOUSTIC,
    "upright_piano": ACOUSTIC,
    "scarbee_a_200": ELECTRIC,
    "scarbee_mark_I": ELECTRIC,
    "scarbee_pianet": ELECTRIC,
    "wurly_ep": ELECTRIC,
}


@dataclass(frozen=True)
class Song:
    id: str
    group: str
    files: dict[str, str]  # path in the song's folder → SHA-256

    def stems(self) -> list[str]:
        """The piano stems' names (`S03`)."""
        return [p.stem for p in map(PurePosixPath, self.files) if p.parent.name == "stems"]


def piano_stems(metadata: dict) -> list[str]:
    """The stems of the class "Piano" that sound in the mix, by a song's `metadata.yaml`."""
    return [
        name
        for name, stem in metadata["stems"].items()
        if stem["inst_class"] == "Piano" and stem["audio_rendered"]
    ]


def group(metadata: dict) -> str | None:
    """`acoustic` or `electric` if every piano stem is one; None for both, for a clavinet or
    harpsichord among them, and without a piano."""
    plugins = {
        metadata["stems"][name]["plugin_name"].removesuffix(".nkm")
        for name in piano_stems(metadata)
    }
    kinds = {PLUGINS.get(plugin) for plugin in plugins}
    return kinds.pop() if len(kinds) == 1 else None


def choose(
    songs: Iterable[tuple[str, dict]], notes: Callable[[str, list[str]], int]
) -> dict[str, str]:
    """Song → group: in the order of their numbers the first 20 with only acoustic and the first
    10 with only electric pianos that have at least 200 piano notes. `songs`: (id, metadata);
    `notes`: the number of notes in a song's stems (0 if their MIDI is missing)."""
    chosen: dict[str, str] = {}
    count: Counter[str] = Counter()
    for song, metadata in sorted(songs, key=lambda s: s[0]):
        kind = group(metadata)
        if kind is None or count[kind] == WANTED[kind]:
            continue
        if notes(song, piano_stems(metadata)) >= MIN_NOTES:
            chosen[song] = kind
            count[kind] += 1
    return chosen


@cache
def songs(path: Path = SONGS) -> tuple[Song, ...]:
    """The chosen songs with their files' checksums."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return tuple(Song(name, s["group"], s["files"]) for name, s in raw.items())


def _piano(folder: Path, song: Song) -> Path:
    stems = song.stems()
    return folder / PIANO if len(stems) > 1 else folder / "stems" / f"{stems[0]}.flac"


def tracks(target: Path, chosen: Iterable[Song] | None = None) -> list[PianoTrack]:
    """All chosen songs; empty unless every one is complete, as a figure over some of them would
    look like the set's."""
    result = []
    for song in songs() if chosen is None else chosen:
        folder = target / song.id
        piano = _piano(folder, song)
        if not all(path.is_file() for path in (*(folder / f for f in song.files), piano)):
            return []
        references = tuple(folder / "MIDI" / f"{stem}.mid" for stem in song.stems())
        result.append(PianoTrack(song.id, folder / MIX, piano, references, song.group, PER_SET))
    return result


def _add_up(stems: list[Path], out: Path) -> None:
    """The stems' plain sum, as they sound together in the mix."""
    tmp = out.with_suffix(".part.flac")
    inputs = [arg for stem in stems for arg in ("-i", str(stem))]
    mix = f"amix=inputs={len(stems)}:normalize=0:duration=longest"
    proc = audio.media_tool(
        ["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", mix, "-c:a", "flac", str(tmp)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg cannot add {out.parent.name}'s stems: {proc.stderr.strip()}")
    tmp.replace(out)


def fetch(target: Path, base: str = BASE, chosen: Iterable[Song] | None = None) -> int:
    """Downloads what is missing of the chosen songs (about 0.5 GB); returns their number."""
    chosen = songs() if chosen is None else tuple(chosen)
    for song in chosen:
        folder = target / song.id
        for name, sha256 in song.files.items():
            download(f"{base}/{song.id}/{name}", folder / name, sha256)
        piano = _piano(folder, song)
        if not piano.is_file():
            _add_up([folder / "stems" / f"{stem}.flac" for stem in song.stems()], piano)
    return len(tracks(target, chosen))
