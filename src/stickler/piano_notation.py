"""Piano notation (SPEC.md, module `piano-notation`): the piano's notes as a grand staff, after
docs/notation/piano-rules.md.

- The grid is the drums' (notation.py): per beat sixteenths, or eighth triplets where they fit
  clearly better; in compound time three or six to the dotted quarter. A note's onset and its end
  are placed on it, in divisions (DIVISIONS to the quarter).
- The hands: each moment's notes are split so that both hands stay near where they have been
  playing and within a hand's reach (the piano spike's rule). A hand's place is the median of its
  last 12 notes, so one stray note does not move it. Measured on the exact mixes (2026-12-06,
  `scripts/piano_notation_check.py`): 98.3 % and 99.0 % of the correctly detected notes on the
  right staff; the spike's running mean gave 97.1 % and 99.5 %. No note is dropped: a rule that
  dropped a short lone note far outside the hands took only correct notes there.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from statistics import median

import numpy as np

from stickler import notation
from stickler.piano import Note

DIVISIONS = notation.DIVISIONS  # per quarter note
REACH = 14  # semitones one hand plays at once (a ninth)
LEFT_START, RIGHT_START = 48, 72  # where the hands are before the first note (C3, C5)
RECENT = 12  # a hand's place: the median of its last RECENT notes
# the spike's costs: a hand stretched beyond its reach, a note on the other hand's side of the
# keyboard (the left hand from E4 up, the right below G3)
OVER_REACH, WRONG_SIDE = 40, 6
LEFT_TOP, RIGHT_BOTTOM = 64, 55


# Gaps in the beats: Beat This! sometimes misses beats where the band is quiet and the piano
# plays on (What I've Done, 179.6 s: five beats in one). An interval this close to a whole
# multiple of the beats around it is divided into that many beats; a slower stretch (a rubato
# intro, 1.6 beats) is no gap.
AROUND = 8  # intervals on each side that say how long a beat is there
GAP_TOLERANCE = 0.25  # how far from a whole multiple an interval may be


@dataclass(frozen=True)
class Placed:
    start: int  # divisions from the first beat
    end: int
    pitch: int
    velocity: int
    index: int  # the note's index in the transcription


@dataclass(frozen=True)
class Hands:
    right: list[Placed] = field(default_factory=list)
    left: list[Placed] = field(default_factory=list)


def fill_gaps(beats: Sequence[float]) -> list[float]:
    """The beats with evenly spaced ones put into each gap (see AROUND)."""
    intervals = np.diff(np.asarray(beats, dtype=float))
    filled = list(beats[:1])
    for i, length in enumerate(intervals):
        around = np.concatenate(
            (intervals[max(i - AROUND, 0) : i], intervals[i + 1 : i + 1 + AROUND])
        )
        count = 1
        if len(around) >= 3:
            ratio = length / float(np.median(around))
            if round(ratio) >= 2 and abs(ratio - round(ratio)) <= GAP_TOLERANCE:
                count = round(ratio)
        filled += [beats[i] + length * k / count for k in range(1, count)]
        filled.append(beats[i + 1])
    return filled


def _positions(beats: Sequence[float], grids: tuple[int, int]):
    """A time → its fractional beat index on the grid (None outside it), and the beat count."""
    b = np.asarray(beats, dtype=float)
    n_beats = len(b) - 1

    def position(t: float) -> float | None:
        i = int(np.searchsorted(b, t, side="right")) - 1
        if i == -1 and n_beats > 0 and b[0] - t <= (b[1] - b[0]) / (2 * grids[0]):
            return 0.0  # a hair before the first beat
        if not 0 <= i < n_beats:
            return None
        return i + (t - b[i]) / (b[i + 1] - b[i])

    return position, n_beats


def place(
    notes: Sequence[Note],
    beats: Sequence[float],
    *,
    beat: int = DIVISIONS,
    grids: tuple[int, int] = notation.GRIDS,
) -> list[Placed]:
    """The notes on the beat grid, by start and pitch. `beat`: a beat's length in divisions
    (DIVISIONS, or notation.COMPOUND_BEAT with notation.COMPOUND_GRIDS). A note that starts
    outside the grid is left out; one that rings past the last beat ends there; one key struck
    twice on one slot is one note, as long and as loud as the longer and the louder."""
    position, n_beats = _positions(beats, grids)
    if n_beats < 1:
        return []
    onsets = [(i, position(n.onset)) for i, n in enumerate(notes)]
    fractions: dict[int, list[float]] = {}
    for _, p in onsets:
        if p is not None:
            fractions.setdefault(int(p), []).append(p - int(p))
    grid = {i: notation._grid(fs, grids) for i, fs in fractions.items()}
    best: dict[tuple[int, int], Placed] = {}
    for index, p in onsets:
        if p is None:
            continue
        i, g = int(p), grid[int(p)]
        slot = round((p - i) * g)
        if slot == g:  # just before the next beat
            i, slot = i + 1, 0
            if i >= n_beats:
                continue
        start = i * beat + slot * beat // g
        end = _end(position(notes[index].offset), n_beats, beat, grid, grids[0])
        n = notes[index]
        placed = Placed(start, max(end, start + beat // g), n.pitch, n.velocity, index)
        old = best.get((start, n.pitch))
        if old is not None:
            louder = old if old.velocity >= placed.velocity else placed
            placed = Placed(start, max(old.end, placed.end), n.pitch, louder.velocity, louder.index)
        best[(start, n.pitch)] = placed
    return sorted(best.values(), key=lambda p: (p.start, p.pitch))


def _end(e: float | None, n_beats: int, beat: int, grid: dict[int, int], usual: int) -> int:
    if e is None or e >= n_beats:
        return n_beats * beat
    i = int(e)
    g = grid.get(i, usual)
    return i * beat + round((e - i) * g) * beat // g


def _cost(low: list[int], high: list[int], left: float, right: float) -> float:
    cost = sum(abs(p - left) for p in low) + sum(abs(p - right) for p in high)
    cost += OVER_REACH * sum(bool(h) and h[-1] - h[0] > REACH for h in (low, high))
    return cost + WRONG_SIDE * (
        sum(p >= LEFT_TOP for p in low) + sum(p < RIGHT_BOTTOM for p in high)
    )


def place_of(played: list[int], before: int) -> float:
    """Where a hand is: the median of its last RECENT notes, `before` the first one."""
    return median(played[-RECENT:]) if played else before


def split_hands(placed: Sequence[Placed]) -> Hands:
    """Each moment's notes go to the left and the right hand (see the module's docstring)."""
    hands = Hands()
    played: dict[str, list[int]] = {"left": [], "right": []}
    groups: dict[int, list[Placed]] = {}
    for p in placed:
        groups.setdefault(p.start, []).append(p)
    for start in sorted(groups):
        group = sorted(groups[start], key=lambda p: p.pitch)
        left = place_of(played["left"], LEFT_START)
        right = place_of(played["right"], RIGHT_START)
        pitches = [p.pitch for p in group]
        split = min(
            range(len(group) + 1),
            key=lambda k: _cost(pitches[:k], pitches[k:], left, right),
        )
        hands.left.extend(group[:split])
        hands.right.extend(group[split:])
        played["left"] += pitches[:split]
        played["right"] += pitches[split:]
    return hands
