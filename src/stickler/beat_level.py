"""One beat level per song (SPEC.md "One beat level per song").

Beat This! sometimes counts a part of a song at half or double tempo. Written as tracked, that
part has half or twice as many bars, and its notes half or twice their length. `one_level`
brings such parts to the level of the rest; every other beat stays where it was tracked.

Measured on the own songs (2026-12-08): 6 of 28 change, and in none do the bar lines fit the
score worse ("Bat Country" 0.59 to 0.81). The limits hardly matter: 4 or 16 beats, a window of 3 or
7, 0.2 or 0.4 and 0.1 or 0.25 octaves give about the same. Following the running tempo instead got
caught on the wrong level.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

import numpy as np

LEAST_BEATS = 8  # of the song's beats: a shorter part at another level stays
WINDOW = 5  # intervals whose median says at which level a beat is counted
SAME_LEVEL = 0.3  # octaves of tempo (a factor of 1.23) an interval may be off its level
TWO_TO_ONE = 0.15  # octaves (1.11) a whole part may be off; beyond it, the tempo changes
HALF_TEMPO, DOUBLE_TEMPO = 1, -1  # octaves from the song's interval to the part's
MOST = 0.75  # of a beat or a bar: what comes sooner after the last one lies between two


def _main_interval(intervals: np.ndarray) -> float:
    """The interval between beats at the level that covers the most time: at double tempo a part
    has twice the beats, so their number would say too much."""

    def level(interval: float) -> np.ndarray:
        return intervals[np.abs(np.log2(intervals / interval)) <= SAME_LEVEL]

    return float(np.median(level(max(np.unique(intervals), key=lambda i: level(i).sum()))))


def _parts(octaves: np.ndarray) -> list[tuple[int, int, int]]:
    """(first interval, the one after the last, level) of each part counted at one level."""
    reach = WINDOW // 2
    smooth = [np.median(octaves[max(k - reach, 0) : k + reach + 1]) for k in range(len(octaves))]
    levels = [
        next((k for k in (HALF_TEMPO, DOUBLE_TEMPO) if abs(o - k) <= SAME_LEVEL), 0) for o in smooth
    ]
    edges = [k for k in range(1, len(levels)) if levels[k] != levels[k - 1]]
    return [(a, b, levels[a]) for a, b in zip([0, *edges], [*edges, len(levels)], strict=True)]


def _miscounted(octaves: np.ndarray, start: int, end: int, level: int) -> bool:
    """Whether the part is the song's tempo counted at another level: long enough without its
    pauses, two to one as a whole, and begun at once (at the start of the song: ended), not
    reached by slowing down or speeding up."""
    if not level:
        return False
    part, edge = octaves[start:end], start or end
    beats = np.exp2(part[np.abs(part - level) <= SAME_LEVEL]).sum()
    jump = np.median(octaves[edge : edge + WINDOW]) - np.median(octaves[:edge][-WINDOW:])
    return bool(
        beats >= LEAST_BEATS - 1e-6
        and abs(np.median(part) - level) <= TWO_TO_ONE
        and abs(jump) > SAME_LEVEL
    )


def _marks(beats: np.ndarray, downbeats: Sequence[float]) -> list[int]:
    """The index of the nearest beat for every downbeat."""
    return [int(np.argmin(np.abs(beats - d))) for d in downbeats]


def _beats_per_bar(marks: list[int], miscounted: list[tuple[int, int]]) -> int:
    """The most common distance between downbeats where the beats are at the song's level."""
    gaps = Counter(
        b - a
        for a, b in zip(marks, marks[1:], strict=False)
        if b > a and not any(a < end and b > start for start, end in miscounted)
    )
    return gaps.most_common(1)[0][0] if gaps else 4


def _second_carries(marks: list[int], end: int) -> bool:
    """Whether more downbeats fall on every second beat from the second on than from the first,
    in the song's first part (up to the beat `end`)."""
    second = sum(k % 2 for k in marks if k <= end)
    return 2 * second > sum(k <= end for k in marks)


def _whole_bars(downbeats: list[float], start: float, end: float, bar: float) -> list[float]:
    """The downbeats without those from `start` to `end` that lie inside a bar, counted on from
    the last one before; without one, back from the first one after."""
    kept = [d for d in downbeats if d < start]
    inside = [d for d in downbeats if start <= d < end]
    after = [d for d in downbeats if d >= end]
    if not kept and after:
        for d in reversed(inside):
            if after[0] - d >= MOST * bar:
                after.insert(0, d)
        return after
    for d in inside:
        if not kept or d - kept[-1] >= MOST * bar:
            kept.append(d)
    return kept + after


def one_level(
    beats: Sequence[float], downbeats: Sequence[float]
) -> tuple[list[float], list[float]]:
    """Beats and downbeats with each part of at least LEAST_BEATS that is tracked at half tempo
    given the beats between, and each at double tempo without every second one: counted on from
    the beat before the part, at the start of the song by the downbeats. A beat is added before
    the song or after it where one would fall off, so no note is lost there. At double tempo the
    downbeats are half a bar apart; every second one goes, or the song's metre would halve."""
    b, ones = np.asarray(beats, dtype=float), list(downbeats)
    intervals = np.diff(b)
    if len(b) < 4 or intervals.min() <= 0:
        return list(beats), ones
    main = _main_interval(intervals)
    octaves = np.log2(intervals / main)
    parts = [(a, z, k if _miscounted(octaves, a, z, k) else 0) for a, z, k in _parts(octaves)]
    marks = _marks(b, ones)
    bar = main * _beats_per_bar(marks, [(a, z) for a, z, k in parts if k])
    out = [float(b[0])]
    for start, end, level in parts:
        if level == HALF_TEMPO:
            for k in range(start, end):
                if abs(octaves[k] - HALF_TEMPO) <= SAME_LEVEL:  # not a pause
                    out.append(float(b[k] + b[k + 1]) / 2)
                out.append(float(b[k + 1]))
        elif level == DOUBLE_TEMPO:
            if start == 0 and _second_carries(marks, end):
                out = [float(b[1] - (b[2] - b[0])), float(b[1])]
            for t in b[start + 1 : end + 1]:
                if t - out[-1] >= MOST * main:
                    out.append(float(t))
            ones = _whole_bars(ones, float(b[start]), float(b[end]), bar)
        else:
            out += [float(t) for t in b[start + 1 : end + 1]]
    if out[-1] < b[-1]:
        out.append(2 * out[-1] - out[-2])
    return out, ones
