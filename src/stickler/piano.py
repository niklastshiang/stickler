"""Read a piano transcription (piano.mid, SPEC.md module `piano-adapter`): a note per key press
and the sustain pedal, in seconds."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path

import mido

SUSTAIN = 64  # the sustain pedal's control; down from value 64, as General MIDI has it


@dataclass(frozen=True)
class Note:
    onset: float  # seconds
    offset: float  # seconds, when the key is let go (not when the pedal ends the sound)
    pitch: int  # MIDI, 21 (A0) to 108 (C8) on a piano
    velocity: int


@dataclass(frozen=True)
class PianoPart:
    notes: list[Note] = field(default_factory=list)  # by onset, then pitch
    pedal: list[tuple[float, float]] = field(default_factory=list)  # (down, up) in seconds


def sounding(
    notes: list[Note], pedal: list[tuple[float, float]]
) -> list[tuple[float, float, int, int]]:
    """(start, end, pitch, velocity) of each note as it is heard: until the key is let go or,
    with the pedal down then, until the pedal comes up, but never past the key's next stroke."""
    heard = []
    following: dict[int, float] = {}  # pitch → the onset of its next note
    for note in sorted(notes, key=lambda n: n.onset, reverse=True):
        end = next((up for down, up in pedal if down <= note.offset < up), note.offset)
        end = min(end, following.get(note.pitch, end))
        following[note.pitch] = note.onset
        heard.append((note.onset, max(end, note.onset), note.pitch, note.velocity))
    return sorted(heard)


def read_piano(path: Path) -> PianoPart:
    """The notes and the pedal of every channel. A key struck again while it sounds lets go in
    the order it was struck; a key or a pedal still down at the end is let go there."""
    now = 0.0
    sounding: dict[int, deque[tuple[float, int]]] = defaultdict(deque)
    notes: list[Note] = []
    pedal: list[tuple[float, float]] = []
    down: float | None = None
    for msg in mido.MidiFile(path):
        now += msg.time
        if msg.type == "note_on" and msg.velocity > 0:
            sounding[msg.note].append((now, msg.velocity))
        elif msg.type in ("note_on", "note_off") and sounding[msg.note]:
            onset, velocity = sounding[msg.note].popleft()
            notes.append(Note(onset, now, msg.note, velocity))
        elif msg.type == "control_change" and msg.control == SUSTAIN:
            if msg.value >= 64 and down is None:
                down = now
            elif msg.value < 64 and down is not None:
                pedal.append((down, now))
                down = None
    for pitch, held in sounding.items():
        notes += [Note(onset, now, pitch, velocity) for onset, velocity in held]
    if down is not None:
        pedal.append((down, now))
    return PianoPart(sorted(notes, key=lambda n: (n.onset, n.pitch, n.offset)), pedal)
