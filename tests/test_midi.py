"""Tests for reading drum MIDI files."""

import mido

from stickler import midi


def test_read_drum_hits_keeps_velocity(tmp_path):
    mid = mido.MidiFile(ticks_per_beat=480)
    track = mido.MidiTrack()
    mid.tracks.append(track)
    track.append(mido.Message("note_on", channel=9, note=36, velocity=100, time=0))
    track.append(mido.Message("note_on", channel=9, note=38, velocity=35, time=480))
    track.append(mido.Message("note_on", channel=0, note=60, velocity=90, time=0))  # not drums
    track.append(mido.Message("note_on", channel=9, note=38, velocity=0, time=10))  # note off
    path = tmp_path / "d.mid"
    mid.save(path)
    assert midi.read_drum_hits(path) == [(0.0, 36, 100), (0.5, 38, 35)]
    assert midi.read_drum_notes(path) == [(0.0, 36), (0.5, 38)]


def _save(tmp_path, notes, ticks_per_beat=480):
    mid = mido.MidiFile(ticks_per_beat=ticks_per_beat)
    track = mido.MidiTrack()
    mid.tracks.append(track)
    for ticks, note, velocity in notes:
        track.append(mido.Message("note_on", channel=9, note=note, velocity=velocity, time=ticks))
    path = tmp_path / "d.mid"
    mid.save(path)
    return path


def test_the_softest_audible_note_is_a_hit(tmp_path):
    path = _save(tmp_path, [(0, 36, 1), (480, 38, 0)])
    assert midi.read_drum_hits(path) == [(0.0, 36, 1)]
    assert midi.read_drum_notes(path) == [(0.0, 36)]


def test_times_are_rounded_to_microseconds(tmp_path):
    # one tick is 1/960 s = 0.0010416666... s at the default tempo and 480 ticks per beat
    path = _save(tmp_path, [(1, 36, 100)])
    assert midi.read_drum_hits(path) == [(0.001042, 36, 100)]
    assert midi.read_drum_notes(path) == [(0.001042, 36)]
