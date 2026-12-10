"""Which detected drum hits the model was not sure of (SPEC.md "Play without your instrument,
and uncertain notes"): the frame activation at a hit's peak, against a limit per class.

Measured on 2026-12-10 (docs/uncertain-notes.md) for ADTOF on the original mix: the lower the
activation at a hit, the more often the hit is wrong. The limits are the owner's choice from
that measurement; they hold for that model on the mix and for nothing else."""

from __future__ import annotations

import math
import zipfile
import zlib
from pathlib import Path

import numpy as np

# By ADTOF's pitch: kick, snare, hi-hat 0.6; toms 0.7; cymbals 0.8 (SPEC.md, decision 5)
LIMITS = {35: 0.6, 38: 0.6, 42: 0.6, 47: 0.7, 49: 0.8}
REACH = 2  # frames either side of a hit's time in which its peak lies (20 ms at 100 fps)
SAVED = "activations.npz"  # beside the adapter's drums.mid


def uncertain(
    hits: list[tuple[float, int, int]],
    activations: np.ndarray,
    fps: float,
    labels: list[int],
    limits: dict[int, float] = LIMITS,
) -> frozenset[tuple[float, int]]:
    """(time, pitch) of the hits whose activation stays below their class's limit.
    `activations`: [frames, classes], one column per pitch of `labels`. A hit of a pitch
    without a column or a limit is not judged."""
    column = {pitch: k for k, pitch in enumerate(labels)}
    found = set()
    for time, pitch, _ in hits:
        if pitch not in column or pitch not in limits:
            continue
        frame = round(time * fps)
        if frame + REACH < 0:  # the whole window lies before the first frame
            continue
        near = activations[max(frame - REACH, 0) : frame + REACH + 1, column[pitch]]
        if near.size and float(near.max()) < limits[pitch]:
            found.add((time, pitch))
    return frozenset(found)


def of_result(midi: Path, hits: list[tuple[float, int, int]]) -> frozenset[tuple[float, int]]:
    """The uncertain hits of an adapter's result, from the activations saved beside its MIDI
    file; none when there are no activations (a song analysed before they were saved) or they
    cannot be read."""
    saved = midi.with_name(SAVED)
    try:
        with np.load(saved) as data:
            activations, rate = data["activations"], data["fps"]
            labels = [int(p) for p in data["labels"]]
    except (OSError, EOFError, KeyError, ValueError, zipfile.BadZipFile, zlib.error):
        return frozenset()
    if rate.ndim != 0 or activations.ndim != 2 or activations.shape[1] != len(labels):
        return frozenset()
    fps = float(rate)
    if not math.isfinite(fps) or fps <= 0:
        return frozenset()
    return uncertain(hits, activations, fps, labels)
