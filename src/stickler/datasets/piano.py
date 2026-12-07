"""A song of a piano dataset (SPEC.md, module `piano-benchmark`)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from stickler.piano_score import Notes, midi_events, notes_from_events

# How the reference's times become the audio's:
AS_IS = "as is"  # the dataset says they fit
PER_SONG = "per song"  # from the transcription of the song's own clean piano
PER_SET = "per set"  # one value for the whole dataset, from all its clean pianos
ALIGNMENTS = (AS_IS, PER_SONG, PER_SET)

TOGETHER = 0.05  # seconds: a key that two pianos strike this close is one note on the sheet


def one_piano(parts: Iterable[Iterable[tuple[float, float, int]]]) -> Notes:
    """The notes of several pianos as one plays them: a key that several strike within 50 ms, the
    score's own tolerance, is one note from the first onset to the last end. Within one part
    nothing is merged."""
    struck = sorted(
        (pitch, onset, end, i) for i, part in enumerate(parts) for onset, end, pitch in part
    )
    notes: list[tuple[float, float, int]] = []
    pianos: set[int] = set()  # those already in the last note
    for pitch, onset, end, i in struck:
        if notes and notes[-1][2] == pitch and i not in pianos:
            first, last, _ = notes[-1]
            if onset - first <= TOGETHER:
                notes[-1] = (first, max(last, end), pitch)
                pianos.add(i)
                continue
        notes.append((onset, end, pitch))
        pianos = {i}
    return notes_from_events(notes)


@dataclass(frozen=True)
class PianoTrack:
    id: str
    mix: Path
    piano: Path | None  # the piano alone, for `oracle`; None if the dataset has none
    references: tuple[Path, ...]  # MIDI files whose notes together are the piano's; () = no piano
    group: str = ""  # reported apart from the dataset's other groups
    alignment: str = AS_IS

    def reference(self, pedal: bool = False) -> Notes:
        """The piano's notes; with `pedal`, each as long as the pedal holds it."""
        return one_piano(midi_events(path, pedal) for path in self.references)


def grouped(name: str, tracks: list[PianoTrack]) -> dict[str, list[PianoTrack]]:
    """`<dataset>/<group>` → its tracks, in the tracks' order; no figure mixes groups."""
    groups: dict[str, list[PianoTrack]] = {}
    for track in tracks:
        groups.setdefault(f"{name}/{track.group}" if track.group else name, []).append(track)
    return groups
