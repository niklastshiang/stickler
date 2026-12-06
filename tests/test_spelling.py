"""Key and spelling (SPEC.md, module `piano-notation`, assumption 5): the port of partitura's
Krumhansl–Kessler key and ps13 spelling gives partitura's results and spells as a reader would."""

import numpy as np
import partitura.musicanalysis as partitura
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from stickler import spelling
from stickler.spelling import Key, Spelling

MAJOR = (0, 2, 4, 5, 7, 9, 11)
HARMONIC_MINOR = (0, 2, 3, 5, 7, 8, 11)


def _scale(tonic: int, steps=MAJOR, octaves: int = 2) -> list[int]:
    return [tonic + 12 * o + s for o in range(octaves) for s in steps] + [tonic + 12 * octaves]


def _cadence(tonic: int, minor: bool = False) -> list[int]:
    third = 3 if minor else 4
    chords = [(0, third, 7), (5, 9 if not minor else 8, 12), (7, 11, 14), (0, third, 7)]
    return [tonic + p for chord in chords for p in chord]


def _named(spelled: list[Spelling]) -> list[str]:
    signs = {0: "", 1: "#", -1: "b", 2: "##", -2: "bb"}
    return [f"{s.step}{signs[s.alter]}{s.octave}" for s in spelled]


def _theirs(onsets, pitches, durations=None):
    array = np.array(
        [
            (o, d, p, f"n{i}")
            for i, (o, p, d) in enumerate(
                zip(onsets, pitches, durations or [1] * len(pitches), strict=True)
            )
        ],
        dtype=[("onset_beat", "f4"), ("duration_beat", "f4"), ("pitch", "i4"), ("id", "U12")],
    )
    return array


@pytest.mark.parametrize(
    ("pitches", "key"),
    [
        (_scale(60) + _cadence(60), Key(0, "major", 0)),
        (_scale(57, HARMONIC_MINOR) + _cadence(57, minor=True), Key(9, "minor", 0)),
        (_scale(65) + _cadence(65), Key(5, "major", -1)),
        (_scale(63) + _cadence(63), Key(3, "major", -3)),
        (_scale(62, HARMONIC_MINOR) + _cadence(62, minor=True), Key(2, "minor", -1)),
    ],
)
def test_the_key_of_a_scale_and_its_cadence(pitches, key):
    assert spelling.estimate_key([(1.0, p) for p in pitches]) == key


def test_the_key_weighs_each_note_by_its_duration():
    # G major's notes, but C held long: C major's tonic outweighs F#
    notes = [(0.25, p) for p in _scale(55)] + [(8.0, 60), (8.0, 64)]
    assert spelling.estimate_key(notes).tonic == 0


def test_no_notes_are_in_c_major():
    assert spelling.estimate_key([]) == Key(0, "major", 0)
    assert spelling.spell([]) == []


def test_a_flat_key_is_spelled_with_flats():
    pitches = _scale(63, octaves=1)  # E-flat major
    assert _named(spelling.spell(list(enumerate(pitches)))) == [
        "Eb4",
        "F4",
        "G4",
        "Ab4",
        "Bb4",
        "C5",
        "D5",
        "Eb5",
    ]


def test_a_sharp_key_is_spelled_with_sharps():
    pitches = _scale(57, octaves=1)  # A major
    assert _named(spelling.spell(list(enumerate(pitches)))) == [
        "A3",
        "B3",
        "C#4",
        "D4",
        "E4",
        "F#4",
        "G#4",
        "A4",
    ]


def test_middle_c_and_the_piano_s_ends_get_their_octaves():
    assert _named(spelling.spell([(0, 60), (1, 21), (2, 108)])) == ["C4", "A0", "C8"]


def test_the_spelling_keeps_the_order_given():
    forward = spelling.spell([(0, 60), (1, 64), (2, 67)])
    backward = spelling.spell([(2, 67), (1, 64), (0, 60)])
    assert backward == forward[::-1]


def test_a_sharp_key_after_a_bar_in_c_keeps_its_sharps():
    # D major after one bar of C major (a modulation up a step, common in songs)
    c_major = list(enumerate(_scale(60, octaves=1)))
    d_major = [(len(c_major) + i, p) for i, p in enumerate(_scale(62) * 4)]
    names = _named(spelling.spell(c_major + d_major))
    assert "F#4" in names[-20:] and "C#5" in names[-20:]
    assert not any("b" in n for n in names)


def test_the_first_note_names_the_tonics_as_partitura_does():
    # ps13's known limit (spelling.py): a far key after a long stretch from the first note is
    # spelled with the first key's letters; E major after C major gets flats
    c_major = list(enumerate(_scale(60) * 4))
    e_major = [(len(c_major) + i, p) for i, p in enumerate(_scale(64) * 4)]
    assert "Ab4" in _named(spelling.spell(c_major + e_major))[-20:]


@pytest.mark.parametrize(
    "pitches",
    [
        _scale(60, octaves=3),
        list(range(48, 85)),  # chromatic up
        list(range(84, 47, -1)),  # chromatic down
        _scale(66) + _cadence(66),  # F-sharp major
        _scale(61, HARMONIC_MINOR) + _cadence(61, minor=True),
        _scale(60) * 3 + _scale(64) * 3 + _scale(68) * 3,  # two modulations
    ],
)
def test_the_spelling_is_partituras_on_scales_and_runs(pitches):
    onsets = list(range(len(pitches)))
    ours = spelling.spell(list(zip(onsets, pitches, strict=True)))
    theirs = partitura.estimate_spelling(_theirs(onsets, pitches))
    assert [(s.step, s.alter, s.octave) for s in ours] == [
        (str(t["step"]), int(t["alter"]), int(t["octave"])) for t in theirs
    ]


notes = st.lists(
    st.tuples(st.integers(0, 400), st.integers(21, 108), st.integers(1, 16)),
    min_size=1,
    max_size=160,
)


@settings(max_examples=150, deadline=None)
@given(notes)
def test_the_spelling_is_partituras_on_any_notes(drawn):
    onsets = [o / 4 for o, _, _ in drawn]
    pitches = [p for _, p, _ in drawn]
    ours = spelling.spell(list(zip(onsets, pitches, strict=True)))
    theirs = partitura.estimate_spelling(_theirs(onsets, pitches))
    assert [(s.step, s.alter, s.octave) for s in ours] == [
        (str(t["step"]), int(t["alter"]), int(t["octave"])) for t in theirs
    ]


@settings(max_examples=150, deadline=None)
@given(notes)
def test_the_key_is_partituras_on_any_notes(drawn):
    onsets = [o / 4 for o, _, _ in drawn]
    pitches = [p for _, p, _ in drawn]
    durations = [d / 4 for _, _, d in drawn]
    ours = spelling.estimate_key(list(zip(durations, pitches, strict=True)))
    theirs = partitura.estimate_key(_theirs(onsets, pitches, durations))
    names = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
    minor_names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "Bb", "B"]
    name = (minor_names if ours.mode == "minor" else names)[ours.tonic]
    assert theirs == name + ("m" if ours.mode == "minor" else "")


def test_a_chromatic_first_note_does_not_skew_the_song_when_the_key_anchors_it():
    notes = [(0, 61), (1, 60)] + [(2 + k, p) for k, p in enumerate(_scale(60) * 2)]
    plain = _named(spelling.spell(notes))
    assert "E#4" in plain  # ps13 counts from the first note, the C-sharp
    anchored = _named(spelling.spell(notes, key=Key(0, "major", 0)))
    assert "E#4" not in anchored and "F4" in anchored


@pytest.mark.parametrize(
    ("tonic", "mode", "fifths", "steps"),
    [(0, "major", 0, MAJOR), (3, "major", -3, MAJOR), (9, "minor", 0, HARMONIC_MINOR)],
)
def test_anchored_on_the_key_it_is_partituras_when_the_song_starts_on_its_tonic(
    tonic, mode, fifths, steps
):
    pitches = _scale(60 + tonic % 12 - (12 if tonic > 6 else 0), steps) * 3 + list(range(55, 80))
    onsets = list(range(len(pitches)))
    ours = spelling.spell(list(zip(onsets, pitches, strict=True)), key=Key(tonic, mode, fifths))
    theirs = partitura.estimate_spelling(_theirs(onsets, pitches))
    assert [(s.step, s.alter, s.octave) for s in ours] == [
        (str(t["step"]), int(t["alter"]), int(t["octave"])) for t in theirs
    ]
