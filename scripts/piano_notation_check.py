"""piano-notation's figures on the exact mixes (SPEC.md, module `piano-notation`, assumption 2):
how many of the correctly detected notes the hands put on the right staff, and how many of the
transcribed notes find a place on the beat grid.

The references (`data/piano-measure/input/<song>.ref.mid`) keep the hands apart: the first track
is the upper staff, the second the lower. The transcription and the beats come from
`api.transcribe_piano` (cached); the scoring and the offset from `scripts/piano_measure.py`.

    uv run python scripts/piano_notation_check.py
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import mido
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("pm", ROOT / "scripts" / "piano_measure.py")
assert _spec and _spec.loader
pm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pm)

HANDS = ("right", "left")  # the references' first and second track


def reference_hands(path: Path) -> dict[tuple[float, int], str]:
    """(onset rounded to 10 ms, pitch) → the hand, from a reference with one track per staff."""
    midi = mido.MidiFile(path)
    tempo = mido.MidiTrack()
    now = last = 0
    for message in midi.tracks[0]:
        now += message.time
        if message.type == "set_tempo":
            tempo.append(message.copy(time=now - last))
            last = now
    hands: dict[tuple[float, int], str] = {}
    for hand, track in zip(HANDS, midi.tracks, strict=False):
        one = mido.MidiFile(type=1, ticks_per_beat=midi.ticks_per_beat)
        one.tracks.append(mido.merge_tracks([tempo, track]))
        seconds = 0.0
        for message in one:
            seconds += message.time
            if message.type == "note_on" and message.velocity > 0:
                hands.setdefault((round(seconds, 2), message.note), hand)
    return hands


def figures(reference, hands_of_reference: dict, notes: list, hands, shift: float) -> dict:
    """The figures for one song. `notes`: the transcription (piano.Note); `hands`: what
    piano_notation.split_hands made of it (indices into `notes`)."""
    estimate = pm.Notes(
        np.array([[n.onset, max(n.offset, n.onset + 0.01)] for n in notes]),
        np.array([n.pitch for n in notes], dtype=int),
    )
    pairs = pm.matches(reference, estimate, shift)
    staff = {p.index: "right" for p in hands.right} | {p.index: "left" for p in hands.left}
    judged = right = 0
    for r, e in pairs:
        key = (round(float(reference.intervals[r][0]), 2), int(reference.pitches[r]))
        if key in hands_of_reference and e in staff:
            judged += 1
            right += staff[e] == hands_of_reference[key]
    return {
        "hands": right / judged if judged else 0.0,
        "judged": judged,
        "placed": len(staff) / len(notes) if notes else 0.0,
    }


def main() -> int:
    sys.path.insert(0, str(ROOT / "src"))
    from stickler import api, piano_notation

    results = {}
    for name in pm.EXACT:
        mix = pm.INPUT / f"{name}.mix.wav"
        song = api.transcribe_piano(mix, device="cpu")
        reference = pm.read_midi(pm.INPUT / f"{name}.ref.mid")
        shift = pm.offset(reference, pm.read_midi(pm.DATA / name / "clean.transkun.mid"))
        beats = piano_notation.fill_gaps(song.beats)
        hands = piano_notation.split_hands(piano_notation.place(song.notes, beats))
        labels = reference_hands(pm.INPUT / f"{name}.ref.mid")
        results[name] = figures(reference, labels, song.notes, hands, shift)
        print(name, json.dumps(results[name]), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
