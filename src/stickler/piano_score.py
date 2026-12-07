"""The piano's score: which notes of a reference a transcription found (SPEC.md, modules
`piano-measure` and `piano-benchmark`).

A note is found if its pitch is right and its onset lies within the scheme's tolerance (50 ms in
the literature), each estimate matching at most one reference note (mir_eval). The counts are
kept per register; a match needs the same pitch, so the registers add up to the whole. mir_eval
is loaded on the first match: the packaged apps, which never score, ship without it.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import mido
import numpy as np

from stickler.evaluate import PRF, Scores
from stickler.piano import SUSTAIN

ONSET_TOLERANCE = 0.05  # seconds
OFFSET_RATIO = 0.2  # a note's end may be off by this share of its length, at least 50 ms
OFFSET_MINIMUM = 0.05  # seconds
SET_TOLERANCE = 0.1  # seconds: how far a whole set's audio may be off its MIDI
LOW = 48  # C3: below it the separation loses the most notes

# The first pitch of each register, from the keyboard's lowest key up
REGISTERS = {"A0-B2": 0, "C3-B3": LOW, "C4-B4": 60, "C5-C8": 72}


@dataclass(frozen=True)
class NoteScheme:
    """What counts as found: the onset's tolerance, whether the note's end counts too, and if so
    whether the reference's notes end with the key or with the pedal that holds them."""

    onset: float = ONSET_TOLERANCE
    ends: bool = False
    pedal: bool = False


SCHEMES = {
    "onset": NoteScheme(),
    "onset100": NoteScheme(onset=0.1),  # for references whose alignment is not exact
    "offset": NoteScheme(ends=True),
    "offset_pedal": NoteScheme(ends=True, pedal=True),
}


@dataclass(frozen=True)
class Notes:
    """Notes as mir_eval takes them: onsets and offsets in seconds, MIDI pitches."""

    intervals: np.ndarray  # (n, 2)
    pitches: np.ndarray  # (n,)

    def __len__(self) -> int:
        return len(self.pitches)


def notes_from_events(events: Iterable[tuple[float, float, int]]) -> Notes:
    """Notes from (onset, offset, pitch), sorted; the same key struck twice at one moment
    (a reference written on two staves) is kept once, and every note lasts at least 10 ms."""
    seen: set[tuple[float, int]] = set()
    kept = []
    for onset, offset, pitch in sorted(events):
        key = (round(onset, 2), pitch)
        if key not in seen:
            seen.add(key)
            kept.append((onset, max(offset, onset + 0.01), pitch))
    if not kept:
        return Notes(np.zeros((0, 2)), np.zeros(0, dtype=int))
    array = np.array(kept)
    return Notes(array[:, :2], array[:, 2].astype(int))


def midi_events(path: Path, pedal: bool = False) -> list[tuple[float, float, int]]:
    """(onset, offset, pitch) of every pitched note of a MIDI file (channel 10, the drums, left
    out), in seconds. A key struck again ends its note; one still down ends with the file. A
    note ends when its key is let go; with `pedal`, when the sustain pedal is, if that is later."""
    events, sounding = [], {}
    down: set[int] = set()  # the channels whose pedal is down
    held: set[tuple[int, int]] = set()  # let go, but sounding on under the pedal
    now = 0.0
    for message in mido.MidiFile(path):
        now += message.time
        if message.is_meta or getattr(message, "channel", 9) == 9:
            continue
        if pedal and message.type == "control_change" and message.control == SUSTAIN:
            if message.value >= 64:
                down.add(message.channel)
                continue
            down.discard(message.channel)
            for key in [k for k in held if k[0] == message.channel]:
                held.remove(key)
                events.append((sounding.pop(key), now, key[1]))
        if message.type not in ("note_on", "note_off"):
            continue
        key = (message.channel, message.note)
        if message.type == "note_on" and message.velocity > 0:
            if key in sounding:  # struck again before it was let go, or under the pedal
                held.discard(key)
                events.append((sounding.pop(key), now, message.note))
            sounding[key] = now
        elif key in sounding and message.channel in down:
            held.add(key)
        elif key in sounding:
            events.append((sounding.pop(key), now, message.note))
    return events + [(onset, now, note) for (_channel, note), onset in sounding.items()]


def read_midi(path: Path) -> Notes:
    """Every pitched note of a MIDI file, in seconds."""
    return notes_from_events(midi_events(path))


def _hz(pitches: np.ndarray) -> np.ndarray:
    return 440.0 * 2.0 ** ((pitches - 69) / 12)


def _shifted(notes: Notes, shift: float) -> np.ndarray:
    intervals = np.maximum(notes.intervals + shift, 0.0)
    intervals[:, 1] = np.maximum(intervals[:, 1], intervals[:, 0] + 0.01)
    return intervals


def matches(
    reference: Notes, estimate: Notes, shift: float = 0.0, scheme: NoteScheme = SCHEMES["onset"]
) -> list[tuple[int, int]]:
    """Pairs (reference index, estimate index) of notes with the same pitch that the scheme
    takes as found, the estimate moved by `shift` seconds (mir_eval's matching)."""
    import mir_eval

    if not len(reference) or not len(estimate):
        return []
    return mir_eval.transcription.match_notes(
        reference.intervals,
        _hz(reference.pitches),
        _shifted(estimate, shift),
        _hz(estimate.pitches),
        onset_tolerance=scheme.onset,
        offset_ratio=OFFSET_RATIO if scheme.ends else None,
        offset_min_tolerance=OFFSET_MINIMUM,
    )


def scores(reference: Notes, estimate: Notes, shift: float = 0.0) -> dict[str, float]:
    """Precision, recall and F1 of the estimate against the reference."""
    found = len(matches(reference, estimate, shift))
    precision = found / len(estimate) if len(estimate) else 0.0
    recall = found / len(reference) if len(reference) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": precision, "recall": recall, "f1": f1}


def register(pitch: int) -> str:
    """The register a key belongs to."""
    return [name for name, first in REGISTERS.items() if pitch >= first][-1]


def score(reference: Notes, estimate: Notes, scheme: NoteScheme, shift: float = 0.0) -> Scores:
    """The counts per register and over all notes, in the form of the drums' scores. There is no
    macro F1: a mean over registers of very different size says nothing about the sheet."""
    counts = {name: [0, 0, 0] for name in REGISTERS}  # found, written, in the reference
    for index, _ in matches(reference, estimate, shift, scheme):
        counts[register(reference.pitches[index])][0] += 1
    for position, notes in ((1, estimate), (2, reference)):
        for pitch in notes.pitches:
            counts[register(pitch)][position] += 1
    per_register = {
        name: PRF(tp=found, fp=written - found, fn=there - found)
        for name, (found, written, there) in counts.items()
    }
    micro = PRF(
        tp=sum(p.tp for p in per_register.values()),
        fp=sum(p.fp for p in per_register.values()),
        fn=sum(p.fn for p in per_register.values()),
    )
    return Scores(per_class=per_register, micro=micro, macro_f1=None)


def offset(reference: Notes, clean: Notes) -> float:
    """The time offset between the reference MIDI and its audio, from the transcription of the
    clean rendering: the shift with the best F1 (in 5 ms steps within ±0.5 s), then moved by
    the median deviation of the matched notes, so it sits in the middle of the plateau of
    equally good shifts and not at its edge (the spike's correction of 2026-12-03)."""
    candidates = np.arange(-0.5, 0.5, 0.005)
    best = max(candidates, key=lambda shift: scores(reference, clean, float(shift))["f1"])
    pairs = matches(reference, clean, float(best))
    if not pairs:
        return float(best)
    moved = _shifted(clean, float(best))
    deviation = np.median([moved[j, 0] - reference.intervals[i, 0] for i, j in pairs])
    return float(best - deviation)


def shared_offset(pairs: Iterable[tuple[Notes, Notes]]) -> float:
    """One time offset for a whole set of (reference, clean transcription): minus the median
    deviation of all its notes matched within 100 ms, so that no song is moved to fit its own
    result; 0 without a match."""
    deviations = [
        clean.intervals[j, 0] - reference.intervals[i, 0]
        for reference, clean in pairs
        for i, j in matches(reference, clean, scheme=NoteScheme(onset=SET_TOLERANCE))
    ]
    return -float(np.median(deviations)) if deviations else 0.0


def low_share(reference: Notes, estimate: Notes, shift: float = 0.0, below: int = LOW) -> float:
    """The share of the reference's notes below `below` (MIDI pitch) that the estimate finds."""
    low = {i for i, pitch in enumerate(reference.pitches) if pitch < below}
    if not low:
        return float("nan")
    found = {i for i, _ in matches(reference, estimate, shift)}
    return len(low & found) / len(low)
