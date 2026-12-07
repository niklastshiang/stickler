"""A song of a piano dataset (SPEC.md, module `piano-benchmark`)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from stickler.piano_score import Notes, midi_events, notes_from_events

# How the reference's times become the audio's:
AS_IS = "as is"  # the dataset says they fit
PER_SONG = "per song"  # from the transcription of the song's own clean piano
PER_SET = "per set"  # one value for the whole dataset, from all its clean pianos
ALIGNMENTS = (AS_IS, PER_SONG, PER_SET)


@dataclass(frozen=True)
class PianoTrack:
    id: str
    mix: Path
    piano: Path | None  # the piano alone, for `oracle`; None if the dataset has none
    references: tuple[Path, ...]  # MIDI files whose notes together are the piano's; () = no piano
    group: str = ""  # reported apart from the dataset's other groups
    alignment: str = AS_IS

    def reference(self) -> Notes:
        return notes_from_events(e for path in self.references for e in midi_events(path))


def grouped(name: str, tracks: list[PianoTrack]) -> dict[str, list[PianoTrack]]:
    """`<dataset>/<group>` → its tracks, in the tracks' order; no figure mixes groups."""
    groups: dict[str, list[PianoTrack]] = {}
    for track in tracks:
        groups.setdefault(f"{name}/{track.group}" if track.group else name, []).append(track)
    return groups
