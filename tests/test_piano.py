"""Reading piano.mid (SPEC.md, module `piano-adapter`): a note per key press with its onset,
offset, pitch and velocity, and the sustain pedal's down and up."""

import mido
import pytest

from stickler import piano


def _midi(tmp_path, *messages: mido.Message, ticks_per_beat: int = 480) -> object:
    """A one-track file at 120 bpm (a beat is 0.5 s); `time` of each message in ticks."""
    midi = mido.MidiFile(ticks_per_beat=ticks_per_beat)
    track = mido.MidiTrack([mido.MetaMessage("set_tempo", tempo=500000, time=0), *messages])
    midi.tracks.append(track)
    path = tmp_path / "piano.mid"
    midi.save(path)
    return path


def test_a_key_press_becomes_a_note_with_its_onset_offset_and_velocity(tmp_path):
    path = _midi(
        tmp_path,
        mido.Message("note_on", note=60, velocity=70, time=480),
        mido.Message("note_off", note=60, velocity=0, time=240),
    )
    assert piano.read_piano(path).notes == [piano.Note(0.5, 0.75, 60, 70)]


def test_velocity_zero_lets_go_as_a_note_off_does(tmp_path):
    path = _midi(
        tmp_path,
        mido.Message("note_on", note=64, velocity=50, time=0),
        mido.Message("note_on", note=64, velocity=0, time=960),
    )
    assert piano.read_piano(path).notes == [piano.Note(0.0, 1.0, 64, 50)]


def test_the_same_key_struck_again_while_it_sounds_ends_in_the_order_it_began(tmp_path):
    path = _midi(
        tmp_path,
        mido.Message("note_on", note=60, velocity=80, time=0),
        mido.Message("note_on", note=60, velocity=40, time=240),
        mido.Message("note_off", note=60, time=240),
        mido.Message("note_off", note=60, time=240),
    )
    assert piano.read_piano(path).notes == [
        piano.Note(0.0, 0.5, 60, 80),
        piano.Note(0.25, 0.75, 60, 40),
    ]


def test_notes_come_sorted_by_onset_then_pitch(tmp_path):
    path = _midi(
        tmp_path,
        mido.Message("note_on", note=67, velocity=60, time=0),
        mido.Message("note_on", note=48, velocity=60, time=0),
        mido.Message("note_off", note=67, time=480),
        mido.Message("note_off", note=48, time=0),
        mido.Message("note_on", note=50, velocity=60, time=0),
        mido.Message("note_off", note=50, time=480),
    )
    assert [(n.onset, n.pitch) for n in piano.read_piano(path).notes] == [
        (0.0, 48),
        (0.0, 67),
        (0.5, 50),
    ]


def test_the_sustain_pedal_is_down_from_64(tmp_path):
    path = _midi(
        tmp_path,
        mido.Message("control_change", control=64, value=100, time=480),
        mido.Message("control_change", control=64, value=90, time=240),  # still down
        mido.Message("control_change", control=64, value=0, time=240),
        mido.Message("control_change", control=7, value=100, time=0),  # volume: not the pedal
        mido.Message("control_change", control=64, value=127, time=480),
    )
    # a pedal still down at the end is let go there
    assert piano.read_piano(path).pedal == [(0.5, 1.0), (1.5, 1.5)]


def test_a_note_never_let_go_ends_at_the_files_end(tmp_path):
    path = _midi(
        tmp_path,
        mido.Message("note_on", note=72, velocity=60, time=0),
        mido.Message("note_on", note=74, velocity=60, time=480),
        mido.Message("note_off", note=74, time=480),
    )
    assert piano.read_piano(path).notes == [
        piano.Note(0.0, 1.0, 72, 60),
        piano.Note(0.5, 1.0, 74, 60),
    ]


def test_times_follow_tempo_changes(tmp_path):
    path = _midi(
        tmp_path,
        mido.Message("note_on", note=60, velocity=60, time=480),  # 0.5 s at 120 bpm
        mido.MetaMessage("set_tempo", tempo=1000000, time=0),  # 60 bpm from here
        mido.Message("note_off", note=60, time=480),  # one beat: 1 s
    )
    (note,) = piano.read_piano(path).notes
    assert (note.onset, note.offset) == pytest.approx((0.5, 1.5))
