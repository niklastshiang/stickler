"""piano-notation's figures on the exact mixes (SPEC.md, module `piano-notation`, assumption 2):
how many of the correctly detected notes the hands put on the right staff, how many of the
transcribed notes find a place on the beat grid, and the note F1 of the notes as written (moved
onto the grid) against the F1 of the notes as heard.

The written notes are placed on the reference's own beats, not on Beat This!'s: an exact mix is
a rendered piano over another song (Don't Stop Me Now over Everlong), whose band Beat This!
follows at the band's tempo, 4 to 5 % off the piano's. On a real song piano and band share one
tempo; here Beat This!'s beats would measure the wrong band, not the notation.

The references (`data/piano-measure/input/<song>.ref.mid`) keep the hands apart: the first track
is the upper staff, the second the lower. The transcription and the beats come from
`api.transcribe_piano` (cached); the scoring and the offset from `stickler.piano_score`.

    uv run python scripts/piano_notation_check.py
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import mido
import numpy as np

from stickler import piano_score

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


def reference_beats(path: Path, shift: float, end: float) -> list[float]:
    """The reference's quarters in the mix's time (a reference time is the mix's + `shift`),
    from 0 to `end` seconds."""
    midi = mido.MidiFile(path)
    changes = [(0, 500000)]
    now = 0
    for message in mido.merge_tracks(midi.tracks):
        now += message.time
        if message.type == "set_tempo":
            changes = [c for c in changes if c[0] < now] + [(now, message.tempo)]
    beats, tick, seconds, k = [], 0, 0.0, 0
    while seconds - shift <= end + 1e-9:
        if seconds - shift >= -1e-9:
            beats.append(seconds - shift)
        tempo = max(c for c in changes if c[0] <= tick)[1]
        tick, seconds, k = tick + midi.ticks_per_beat, seconds + tempo / 1e6, k + 1
    return beats


def _seconds(beats: list[float], position: int, divisions: int) -> float:
    """A grid position (in `divisions` per beat) in seconds, linear within its beat; past the
    last beat at the last beat's length."""
    beat, rest = divmod(position, divisions)
    if beat + 1 < len(beats):
        return beats[beat] + (beats[beat + 1] - beats[beat]) * rest / divisions
    last = beats[-1] - beats[-2]
    return beats[-1] + last * (beat - len(beats) + 1 + rest / divisions)


def written_f1(reference, notes: list, beats: list[float], shift: float) -> dict:
    """The note F1 of the notes as heard and as written: placed on `beats` by
    piano_notation.place, then back in seconds."""
    from stickler import piano_notation

    placed = piano_notation.place(notes, beats)
    divisions = piano_notation.DIVISIONS

    def scored(pairs: list[tuple[float, float, int]]) -> float:
        estimate = piano_score.Notes(
            np.array([[a, max(b, a + 0.01)] for a, b, _ in pairs]).reshape(-1, 2),
            np.array([p for _, _, p in pairs], dtype=int),
        )
        return piano_score.scores(reference, estimate, shift)["f1"]

    return {
        "heard": scored([(n.onset, n.offset, n.pitch) for n in notes]),
        "written": scored(
            [
                (_seconds(beats, p.start, divisions), _seconds(beats, p.end, divisions), p.pitch)
                for p in placed
            ]
        ),
    }


def figures(reference, hands_of_reference: dict, notes: list, hands, shift: float) -> dict:
    """The figures for one song. `notes`: the transcription (piano.Note); `hands`: what
    piano_notation.split_hands made of it (indices into `notes`)."""
    estimate = piano_score.Notes(
        np.array([[n.onset, max(n.offset, n.onset + 0.01)] for n in notes]),
        np.array([n.pitch for n in notes], dtype=int),
    )
    pairs = piano_score.matches(reference, estimate, shift)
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
        reference = piano_score.read_midi(pm.INPUT / f"{name}.ref.mid")
        clean = piano_score.read_midi(pm.DATA / name / "clean.transkun.mid")
        shift = piano_score.offset(reference, clean)
        beats = piano_notation.fill_gaps(song.beats)
        hands = piano_notation.split_hands(piano_notation.place(song.notes, beats))
        labels = reference_hands(pm.INPUT / f"{name}.ref.mid")
        results[name] = figures(reference, labels, song.notes, hands, shift)
        end = max(n.offset for n in song.notes) + 2.0
        true = reference_beats(pm.INPUT / f"{name}.ref.mid", shift, end)
        f1 = written_f1(reference, song.notes, true, shift)
        results[name] |= {"f1_heard": f1["heard"], "f1_written": f1["written"]}
        print(name, json.dumps(results[name]), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
