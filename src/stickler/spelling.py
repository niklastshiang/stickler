"""The key and the spelling of the piano's notes (SPEC.md, module `piano-notation`, assumption 5).

Ported from partitura 1.9.0 (https://github.com/CPJKU/partitura), Apache License 2.0, Copyright
2022 Maarten Grachten, Carlos Cancino-Chacón, Silvan Peter, Emmanouil Karystinaios, Francesco
Foscarin; the licence is in `licenses/partitura-APACHE-2.0.txt` beside this file. Changed from
partitura's `musicanalysis/key_identification.py` and `pitch_spelling.py`: plain lists of notes
instead of structured arrays, the key profiles built without scipy, the context windows and the
letter names' strengths counted with numpy instead of loops. The results are partitura's, note
for note (tests/test_spelling.py compares them).

- The key: Krumhansl and Schmuckler's method with the Krumhansl–Kessler profiles. Each pitch
  class weighs as long as it sounds; the key whose profile correlates best wins.
- The spelling: David Meredith's ps13 (stage 1), "The ps13 Pitch Spelling Algorithm", Journal of
  New Music Research 35(2), 2006. For each note, the notes around it (10 before, 40 after, in
  order of onset and pitch) say which tonics are likely; each tonic would give the note a letter
  name, and the letter name with the most support wins. In partitura each tonic's letter is
  counted from the first note: a chromatic or wrongly detected first note (C-sharp in C major)
  skews the whole song (F becomes E-sharp), and a far key long after it (E major after C major)
  keeps the first key's letters. `spell(..., key=...)`, our one change, counts them from the
  key's tonic instead; a song that starts on its tonic is spelled as in partitura. Measured
  2026-12-06 on the nine piano transcriptions and references at hand: both ways the same, no
  note spelled oddly (F-flat, E-sharp, double signs), no pitch class spelled two ways.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

# Krumhansl–Kessler: how well each degree of the scale fits, major and minor, from the tonic up
MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
# The key signature (fifths: sharps > 0, flats < 0) of each tonic's pitch class, as partitura
# names them (Db major, not C# major; D# minor, not Eb minor)
MAJOR_FIFTHS = (0, -5, 2, -3, 4, -1, 6, 1, -4, 3, -2, 5)
MINOR_FIFTHS = (-3, 4, -1, 6, 1, -4, 3, -2, 5, 0, -5, 2)
BEFORE, AFTER = 10, 40  # ps13's context, in notes
# the tonic's name per pitch class (0 = C), as the key signature (MAJOR_FIFTHS, MINOR_FIFTHS) has it
MAJOR_TONICS = ("C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")
MINOR_TONICS = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "Bb", "B")

STEPS = "ABCDEFG"  # ps13 counts letter names from A, chromatic pitch from A0 (MIDI 21)
STEP_CHROMA = np.array([0, 2, 3, 5, 7, 8, 10])  # each letter's pitch above A, unaltered
FIRST_LETTER = np.array([0, 1, 1, 2, 2, 3, 4, 4, 5, 5, 6, 6])  # the first note's letter
LETTER_STEPS = np.array([0, 1, 1, 2, 2, 3, 3, 4, 5, 5, 6, 6])  # letters spanned by an interval


@dataclass(frozen=True)
class Key:
    tonic: int  # pitch class, 0 = C
    mode: str  # "major" or "minor"
    fifths: int  # the key signature: sharps > 0, flats < 0


@dataclass(frozen=True)
class Spelling:
    step: str  # "C" … "B"
    alter: int  # 1 sharp, -1 flat, 0 natural (2 and -2 double)
    octave: int  # scientific: C4 is middle C


def _profiles() -> np.ndarray:
    """24 rows: the major keys on C … B, then the minor keys, each profile turned to its tonic."""
    rows = []
    for profile in (MAJOR_PROFILE, MINOR_PROFILE):
        weights = profile / profile.sum()
        rows += [np.roll(weights, tonic) for tonic in range(12)]
    return np.array(rows)


def estimate_key(notes: Sequence[tuple[float, int]]) -> Key:
    """The key of (duration, pitch) notes; the duration in any unit. No notes: C major."""
    weights = np.zeros(12)
    for duration, pitch in notes:
        weights[pitch % 12] += duration
    if not weights.any():
        return Key(0, "major", 0)
    best = int(np.argmax([np.corrcoef(weights, row)[0, 1] for row in _profiles()]))
    tonic, minor = best % 12, best >= 12
    fifths = (MINOR_FIFTHS if minor else MAJOR_FIFTHS)[tonic]
    return Key(tonic, "minor" if minor else "major", fifths)


def _context(chroma: np.ndarray) -> np.ndarray:
    """For each note, how often each chroma occurs from BEFORE notes before it to AFTER - 1
    notes after it (ps13's chroma vectors)."""
    n = len(chroma)
    counted = np.zeros((n + 1, 12), dtype=int)
    counted[1:] = np.cumsum(np.eye(12, dtype=int)[chroma], axis=0)
    index = np.arange(n)
    first = np.maximum(index - BEFORE, 0)
    last = np.minimum(index + AFTER, n)
    return counted[last] - counted[first]


def _letters(chroma: np.ndarray, context: np.ndarray, anchor: tuple[int, int]) -> np.ndarray:
    """Each note's letter (0 = A … 6 = G): the one most supported by its context's tonics. The
    tonics are named from `anchor`, a (chroma, letter) whose name is known."""
    first, letter = anchor
    tonic_letter = np.mod(letter - LETTER_STEPS[np.mod(first - np.arange(12), 12)], 7)
    letters = np.empty(len(chroma), dtype=int)
    for j, c in enumerate(chroma):
        letter_per_tonic = np.mod(LETTER_STEPS[np.mod(c - np.arange(12), 12)] + tonic_letter, 7)
        strength = np.bincount(letter_per_tonic, weights=context[j], minlength=7)
        letters[j] = int(np.argmax(strength))
    return letters


def _tonic_letter(key: Key) -> int:
    """The letter of the key's tonic (0 = A), as the key signature names it."""
    names = MINOR_TONICS if key.mode == "minor" else MAJOR_TONICS
    return STEPS.index(names[key.tonic][0])


def spell(notes: Sequence[tuple[float, int]], key: Key | None = None) -> list[Spelling]:
    """The spelling of (onset, pitch) notes, in the order given. The onset in any unit. With
    `key`, ps13 names the tonics from the key's tonic instead of from the first note (a change
    of ours: one wrong or chromatic first note no longer skews the song; a song that starts
    on its tonic is spelled as partitura spells it)."""
    if not notes:
        return []
    onsets = np.array([onset for onset, _ in notes], dtype=float)
    pitches = np.array([pitch for _, pitch in notes], dtype=int)
    by_pitch = pitches.argsort()
    order = by_pitch[np.argsort(onsets[by_pitch], kind="mergesort")]
    chromatic = pitches[order] - 21
    chroma = np.mod(chromatic, 12)
    if key is None:
        anchor = (int(chroma[0]), int(FIRST_LETTER[chroma[0]]))
    else:
        anchor = ((key.tonic + 3) % 12, _tonic_letter(key))
    letter = _letters(chroma, _context(chroma), anchor)
    octave_guess = np.floor(chromatic / 12).astype(int)
    candidates = np.column_stack((octave_guess, octave_guess + 1, octave_guess - 1))
    distance = np.abs((octave_guess + chroma / 12)[:, None] - (candidates + letter[:, None] / 7))
    morphetic = letter + 7 * candidates[np.arange(len(order)), distance.argmin(axis=1)]
    alter = chromatic - 12 * np.floor(morphetic / 7) - STEP_CHROMA[letter]
    octave = np.floor(morphetic / 7) + (letter > 1)
    result: list[Spelling | None] = [None] * len(notes)
    for k, i in enumerate(order):
        result[i] = Spelling(STEPS[letter[k]], int(alter[k]), int(octave[k]))
    return [s for s in result if s is not None]
