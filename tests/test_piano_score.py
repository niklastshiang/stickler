"""The piano's score (SPEC.md, module `piano-benchmark`): the registers, the schemes with and
without the notes' ends, one offset for a set. Reading MIDI, note F1, a song's own offset and the
low register are tested in test_piano_measure.py, through the script they came from."""

import subprocess
import sys

import mido
import numpy as np
import pytest

from stickler import piano_score as ps


def _notes(*events: tuple[float, int]) -> ps.Notes:
    return ps.notes_from_events([(onset, onset + 0.3, pitch) for onset, pitch in events])


REFERENCE = _notes((0.0, 60), (0.5, 64), (1.0, 67), (1.5, 40), (2.0, 43))


def test_a_key_struck_again_ends_its_note_and_one_still_down_ends_with_the_file(tmp_path):
    midi = mido.MidiFile(ticks_per_beat=480)
    track = mido.MidiTrack()
    midi.tracks.append(track)
    track.append(mido.Message("note_on", note=60, velocity=80, time=0))
    track.append(mido.Message("note_on", note=60, velocity=80, time=480))  # again, at 0.5 s
    track.append(mido.Message("control_change", control=64, value=0, time=480))  # the end, 1 s
    midi.save(tmp_path / "piece.mid")
    notes = ps.read_midi(tmp_path / "piece.mid")
    np.testing.assert_allclose(notes.intervals, [[0.0, 0.5], [0.5, 1.0]])


def test_a_note_lasts_at_least_10_ms():
    np.testing.assert_allclose(ps.notes_from_events([(1.0, 1.0, 60)]).intervals, [[1.0, 1.01]])


def test_no_notes_on_one_side_score_zero():
    nothing = ps.notes_from_events([])
    assert ps.scores(REFERENCE, nothing) == {"precision": 0.0, "recall": 0.0, "f1": 0.0}
    assert ps.scores(nothing, REFERENCE) == {"precision": 0.0, "recall": 0.0, "f1": 0.0}


# ---------------------------------------------------------------- registers and schemes


@pytest.mark.parametrize(
    ("pitch", "register"),
    [
        (21, "A0-B2"),
        (47, "A0-B2"),
        (48, "C3-B3"),
        (59, "C3-B3"),
        (60, "C4-B4"),
        (71, "C4-B4"),
        (72, "C5-C8"),
        (108, "C5-C8"),
    ],
)
def test_every_key_has_its_register(pitch, register):
    assert ps.register(pitch) == register


def test_the_registers_add_up_to_the_whole():
    estimate = _notes((0.0, 60), (0.5, 76), (1.0, 67), (1.5, 40), (2.0, 55))
    result = ps.score(REFERENCE, estimate, ps.SCHEMES["onset"])
    assert list(result.per_class) == list(ps.REGISTERS)
    counts = {name: (p.tp, p.fp, p.fn) for name, p in result.per_class.items()}
    assert counts == {
        "A0-B2": (1, 0, 1),  # 40 found, 43 missed
        "C3-B3": (0, 1, 0),  # 55 is not there
        "C4-B4": (2, 0, 1),  # 64 was written an octave up
        "C5-C8": (0, 1, 0),
    }
    assert (result.micro.tp, result.micro.fp, result.micro.fn) == (3, 2, 2)
    assert result.macro_f1 is None  # a mean over registers says nothing


def test_the_schemes_differ_in_tolerance_and_in_the_notes_ends():
    reference = ps.notes_from_events([(1.0, 2.0, 60), (3.0, 4.0, 62), (5.0, 6.0, 64)])
    # ends 150 ms early (within 20 %), ends 300 ms early, starts 80 ms late
    estimate = ps.notes_from_events([(1.0, 1.85, 60), (3.0, 3.7, 62), (5.08, 6.0, 64)])
    found = {name: ps.score(reference, estimate, s).micro.tp for name, s in ps.SCHEMES.items()}
    assert found == {"onset": 2, "onset100": 3, "offset": 1, "offset_pedal": 1}


def test_a_short_note_s_end_may_be_50_ms_off():
    reference = ps.notes_from_events([(1.0, 1.1, 60)])
    near = ps.notes_from_events([(1.0, 1.145, 60)])  # 45 % of its length, but under 50 ms
    far = ps.notes_from_events([(1.0, 1.16, 60)])
    assert ps.score(reference, near, ps.SCHEMES["offset"]).micro.tp == 1
    assert ps.score(reference, far, ps.SCHEMES["offset"]).micro.tp == 0


def test_the_estimate_is_moved_before_it_is_scored():
    late = _notes((0.2, 60), (0.7, 64), (1.2, 67), (1.7, 40), (2.2, 43))
    assert ps.score(REFERENCE, late, ps.SCHEMES["onset"]).micro.tp == 0
    assert ps.score(REFERENCE, late, ps.SCHEMES["onset"], shift=-0.2).micro.tp == 5


def test_a_song_without_a_piano_counts_every_note_as_wrong():
    result = ps.score(ps.notes_from_events([]), REFERENCE, ps.SCHEMES["onset"])
    assert (result.micro.tp, result.micro.fp, result.micro.fn) == (0, 5, 0)
    assert result.micro.f1 == 0.0


def test_one_shift_for_a_whole_set_is_the_median_of_all_its_notes():
    """Two songs 20 ms late and one, with fewer notes, 60 ms late: the set moves by 20 ms, and the
    odd song is not moved to fit its own result."""
    onsets = np.arange(1.0, 11.0, 0.5)
    pairs = []
    for late, count in ((0.02, 20), (0.02, 20), (0.06, 10)):
        events = [(t, 60 + i % 12) for i, t in enumerate(onsets[:count])]
        pairs.append((_notes(*events), _notes(*[(t + late, pitch) for t, pitch in events])))
    assert ps.shared_offset(pairs) == pytest.approx(-0.02)


def test_a_set_without_a_single_match_is_not_moved():
    assert ps.shared_offset([(_notes((1.0, 60)), _notes((1.0, 61)))]) == 0.0
    assert ps.shared_offset([]) == 0.0


def test_the_module_loads_without_mir_eval():
    """The packaged app ships neither mir_eval nor scipy (SPEC.md, module `packaging`)."""
    code = (
        "import sys, stickler.piano_score; "
        "print(sorted(m for m in ('mir_eval', 'scipy') if m in sys.modules))"
    )
    loaded = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", check=True
    )
    assert loaded.stdout.strip() == "[]"


# ---------------------------------------------------------------- the pedal


def _pedalled(path, *messages):
    """A MIDI file of (second, type, value): a key down or up, or the pedal's value."""
    midi = mido.MidiFile(ticks_per_beat=500)  # at 120 bpm 1000 ticks are a second
    track, now = mido.MidiTrack(), 0.0
    for second, kind, value in messages:
        time = round((second - now) * 1000)
        now = second
        if kind == "pedal":
            track.append(mido.Message("control_change", control=64, value=value, time=time))
        else:
            track.append(mido.Message(kind, note=value, time=time))
    midi.tracks.append(track)
    midi.save(path)
    return path


def test_under_the_pedal_a_note_ends_with_it_or_when_its_key_is_struck_again(tmp_path):
    path = _pedalled(
        tmp_path / "p.mid",
        (0.0, "note_on", 60),
        (0.2, "note_on", 64),
        (0.4, "note_off", 64),  # before the pedal: ends here
        (0.5, "pedal", 127),
        (0.6, "pedal", 100),  # still down
        (1.0, "note_off", 60),
        (1.5, "note_on", 60),  # ends the first C
        (2.0, "note_off", 60),
        (2.5, "note_on", 67),
        (3.0, "pedal", 0),  # ends the second C; the G's key is down
        (4.0, "note_off", 67),
    )
    with_key = [[0.0, 1.0], [0.2, 0.4], [1.5, 2.0], [2.5, 4.0]]
    with_pedal = [[0.0, 1.5], [0.2, 0.4], [1.5, 3.0], [2.5, 4.0]]
    np.testing.assert_allclose(ps.read_midi(path).intervals, with_key)
    np.testing.assert_allclose(
        ps.notes_from_events(ps.midi_events(path, pedal=True)).intervals, with_pedal
    )


def test_a_note_still_under_the_pedal_ends_with_the_file(tmp_path):
    path = _pedalled(
        tmp_path / "p.mid",
        (0.0, "pedal", 127),
        (0.5, "note_on", 60),
        (1.0, "note_off", 60),
        (2.0, "note_on", 62),
        (3.0, "note_off", 62),
    )
    assert ps.midi_events(path, pedal=True) == [(0.5, 3.0, 60), (2.0, 3.0, 62)]
