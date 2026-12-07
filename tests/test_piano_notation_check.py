"""piano-notation's figures (scripts/piano_notation_check.py): the hands read from a reference
with one track per staff, and the share of correctly detected notes on the right staff."""

import importlib.util
from pathlib import Path

import mido
import pytest

from stickler import piano_notation as pn
from stickler import piano_score
from stickler.piano import Note

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "check", ROOT / "scripts" / "piano_notation_check.py"
)
assert _spec and _spec.loader
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)


def _reference(path: Path) -> Path:
    """Two tracks at 120 BPM: the right hand C5 on beat 1, the left hand C3 on beat 2."""
    midi = mido.MidiFile(type=1, ticks_per_beat=480)
    right = mido.MidiTrack([mido.MetaMessage("set_tempo", tempo=500000, time=0)])
    right += [mido.Message("note_on", note=72, velocity=80, time=0)]
    right += [mido.Message("note_off", note=72, velocity=0, time=480)]
    left = mido.MidiTrack([mido.Message("note_on", note=48, velocity=80, time=480)])
    left += [mido.Message("note_off", note=48, velocity=0, time=480)]
    midi.tracks += [right, left]
    midi.save(path)
    return path


def test_the_reference_s_tracks_are_the_hands(tmp_path):
    hands = check.reference_hands(_reference(tmp_path / "ref.mid"))
    assert hands == {(0.0, 72): "right", (0.5, 48): "left"}


def test_the_figures_count_the_hands_of_the_detected_notes(tmp_path):
    path = _reference(tmp_path / "ref.mid")
    reference = piano_score.read_midi(path)
    notes = [Note(0.0, 0.5, 72, 80), Note(0.5, 1.0, 48, 80), Note(1.0, 1.5, 90, 80)]
    hands = pn.Hands(right=[pn.Placed(0, 12, 72, 80, 0)], left=[pn.Placed(12, 24, 48, 80, 2)])
    figures = check.figures(reference, check.reference_hands(path), notes, hands, 0.0)
    assert figures == {"hands": 1.0, "judged": 1, "placed": 2 / 3}


def test_the_reference_s_beats_are_its_quarters_in_the_mix_s_time(tmp_path):
    path = _reference(tmp_path / "ref.mid")
    # the mix lags the reference by 0.1 s: a reference time is the mix's time + shift
    assert check.reference_beats(path, -0.1, end=1.7) == pytest.approx([0.1, 0.6, 1.1, 1.6])


def test_a_tempo_change_moves_the_reference_s_beats(tmp_path):
    midi = mido.MidiFile(type=1, ticks_per_beat=480)
    midi.tracks.append(
        mido.MidiTrack(
            [
                mido.MetaMessage("set_tempo", tempo=500000, time=0),
                mido.MetaMessage("set_tempo", tempo=1000000, time=960),
            ]
        )
    )
    midi.save(tmp_path / "ref.mid")
    beats = check.reference_beats(tmp_path / "ref.mid", 0.0, end=3.0)
    assert beats == pytest.approx([0.0, 0.5, 1.0, 2.0, 3.0])


def test_notes_written_on_the_true_beats_score_as_they_were_heard(tmp_path):
    path = _reference(tmp_path / "ref.mid")
    reference = piano_score.read_midi(path)
    notes = [Note(0.01, 0.5, 72, 80), Note(0.52, 1.0, 48, 80)]
    beats = [0.0, 0.5, 1.0, 1.5]
    assert check.written_f1(reference, notes, beats, 0.0) == {"heard": 1.0, "written": 1.0}


def test_beats_far_off_the_music_cost_the_written_notes(tmp_path):
    path = _reference(tmp_path / "ref.mid")
    reference = piano_score.read_midi(path)
    notes = [Note(0.0, 0.5, 72, 80), Note(0.5, 1.0, 48, 80)]
    beats = [0.2, 0.7, 1.2]  # a beat between the notes: the grid moves them by about 0.2 s
    figures = check.written_f1(reference, notes, beats, 0.0)
    assert figures["heard"] == 1.0 and figures["written"] < 1.0
