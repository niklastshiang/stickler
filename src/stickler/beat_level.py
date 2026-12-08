"""One beat level per song (SPEC.md "One beat level per song").

Beat This! sometimes counts a part of a song at half or double tempo. Written as tracked, that
part has half or twice as many bars, and its notes half or twice their length. `one_level`
brings such parts to the level of the rest; every other beat stays where it was tracked.

Measured on the own songs (2026-12-08): 7 of 28 change, and in none do the bar lines fit the
score worse ("Bat Country" 0.59 to 0.83). The limits hardly matter: 4 or 16 beats, a window of 3 or
7, 0.2 or 0.4 and 0.1 or 0.25 octaves give about the same. Following the running tempo instead got
caught on the wrong level.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

LEAST_BEATS = 8  # of the song's beats: a shorter part at another level stays
WINDOW = 5  # intervals whose median says at which level a beat is counted
SAME_LEVEL = 0.3  # octaves of tempo (a factor of 1.23) an interval may be off its level
TWO_TO_ONE = 0.15  # octaves (1.11) a whole part may be off; beyond it, the tempo changes
HALF_TEMPO, DOUBLE_TEMPO = 1, -1  # octaves from the song's interval to the part's


def _octaves(intervals: np.ndarray, unit: float) -> np.ndarray:
    return np.log2(np.maximum(intervals, 1e-3) / unit)


def _main_interval(intervals: np.ndarray) -> float:
    """The interval between beats at the level that covers the most time: at double tempo a part
    has twice the beats, so their number would say too much."""
    middle = float(np.median(intervals))
    octaves = _octaves(intervals, middle)
    levels = [intervals[np.abs(octaves - k) <= SAME_LEVEL] for k in (-1, 0, 1)]
    longest = max(levels, key=lambda level: float(level.sum()))
    return float(np.median(longest)) if len(longest) else middle


def _parts(octaves: np.ndarray) -> list[tuple[int, int, int]]:
    """(first interval, the one after the last, level) of each part counted at one level."""
    reach = WINDOW // 2
    smooth = [np.median(octaves[max(k - reach, 0) : k + reach + 1]) for k in range(len(octaves))]
    levels = [
        next((k for k in (HALF_TEMPO, DOUBLE_TEMPO) if abs(o - k) <= SAME_LEVEL), 0) for o in smooth
    ]
    edges = [k for k in range(1, len(levels)) if levels[k] != levels[k - 1]]
    return [(a, b, levels[a]) for a, b in zip([0, *edges], [*edges, len(levels)], strict=True)]


def _second_carries(beats: np.ndarray, downbeats: Sequence[float], end: int) -> bool:
    """Whether more downbeats fall on every second beat from the second on than from the first,
    in the song's first part (up to the beat `end`)."""
    marks = {int(np.argmin(np.abs(beats - d))) for d in downbeats}
    return len(marks & set(range(1, end + 1, 2))) > len(marks & set(range(0, end + 1, 2)))


def one_level(beats: Sequence[float], downbeats: Sequence[float]) -> list[float]:
    """The beats with each part of at least LEAST_BEATS that is tracked at half tempo given the
    beats between, and each at double tempo without every second one: counted on from the beat
    before the part, at the start of the song by the downbeats. A beat is added before the song
    or after it where one would fall off, so no note is lost."""
    if len(beats) < 4:
        return list(beats)
    b = np.asarray(beats, dtype=float)
    intervals = np.diff(b)
    main = _main_interval(intervals)
    octaves = _octaves(intervals, main)
    out = [float(b[0])]
    for start, end, level in _parts(octaves):
        long_enough = b[end] - b[start] >= (LEAST_BEATS - 1e-6) * main
        fits = abs(float(np.median(octaves[start:end])) - level) <= TWO_TO_ONE
        if not (level and long_enough and fits):
            out += [float(t) for t in b[start + 1 : end + 1]]
        elif level == HALF_TEMPO:
            for k in range(start, end):
                if abs(octaves[k] - HALF_TEMPO) <= SAME_LEVEL:  # not a pause
                    out.append(float(b[k] + b[k + 1]) / 2)
                out.append(float(b[k + 1]))
        else:
            if start == 0 and _second_carries(b, downbeats, end):
                out = [float(b[1] - (b[2] - b[0])), float(b[1])]
            for t in b[start + 1 : end + 1]:
                if t - out[-1] >= 0.75 * main:
                    out.append(float(t))
    if out[-1] < b[-1]:
        out.append(2 * out[-1] - out[-2])
    return out
