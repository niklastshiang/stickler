"""Bar lines of an own song: the score's against the sheet's (SPEC.md "Bars follow the
downbeats").

The score's time signatures give its bar lines (align.read_score); the alignment of the notes to
the recording carries them into audio time. A sheet's bar line counts as found within TOL of
one of them, inside the aligned parts of the song only.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import numpy as np

from stickler import align, notation
from stickler.events import match_events

TOL = 0.07  # s, as for beats (align.BEAT_TOL)
SAME_LEVEL = (0.75, 1.34)  # tracker beat over score beat: outside, another beat level
MIN_BARS = 4


@dataclass(frozen=True)
class Fit:
    precision: float
    recall: float

    @property
    def f1(self) -> float:
        total = self.precision + self.recall
        return 2 * self.precision * self.recall / total if total else 0.0


def usual_meter(score: align.Score) -> tuple[int, int]:
    return Counter(score.meters).most_common(1)[0][0] if score.meters else (4, 4)


def beat_quarters(score: align.Score) -> float:
    """The beat of the score's usual metre in quarter notes: 1.5 in compound time (6/8, 9/8,
    12/8), else 1."""
    num, den = usual_meter(score)
    return 1.5 if den == 8 and num % 3 == 0 else 1.0


def reference(score: align.Score, alignment: align.Alignment) -> np.ndarray:
    """The score's bar lines in audio time, without those the alignment cannot place or
    excludes."""
    mapped = np.array([alignment.audio_time(t) for t in score.bars])
    mapped = mapped[~np.isnan(mapped)]
    return mapped[~align._inside(mapped, alignment.excluded)]


def fit(ref: np.ndarray, lines, excluded: list[tuple[float, float]]) -> Fit:
    """How well `lines` (audio seconds) meet the reference bar lines; lines before the first or
    after the last reference bar line, and in excluded parts, do not count."""
    est = np.asarray(lines, dtype=float)
    if len(ref):
        est = est[(est >= ref[0] - TOL) & (est <= ref[-1] + TOL)]
    est = est[~align._inside(est, excluded)]
    hits = len(match_events(ref, est, TOL))
    return Fit(hits / len(est) if len(est) else 0.0, hits / len(ref) if len(ref) else 0.0)


def sheet_lines(beats: list[float], downbeats: list[float]) -> tuple[list[float], int]:
    """The times of the bar lines a sheet gets (notation.bar_layout), and how many of its bars
    have another length than the usual one (the pickup and the last bar aside)."""
    layout = notation.bar_layout(beats, downbeats)
    b = np.asarray(beats, dtype=float)
    lines = [notation._beat_time(b, bar[0]) for bar in layout.bars]
    inner = layout.bars[1 if layout.pickup else 0 : -1]
    return lines, sum(1 for bar in inner if len(bar) != layout.num)


def same_beat_level(score: align.Score, beats: list[float]) -> bool:
    """Whether the tracker's beat is the score's (not its half or double, as in a song the
    tracker counts in eighths)."""
    if len(beats) < 2 or len(score.beats) < 2:
        return False
    ratio = float(np.median(np.diff(beats))) / float(np.median(np.diff(score.beats)))
    return SAME_LEVEL[0] <= ratio <= SAME_LEVEL[1]
