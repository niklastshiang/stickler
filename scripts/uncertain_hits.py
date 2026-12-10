"""Is a drum hit with a low activation wrong more often? (SPEC.md "Play without your instrument,
and uncertain notes", assumption 3.)

Reads the benchmark's cache only, no model runs: for every track of MDB Drums, ENST-Drums and the
own songs, ADTOF's hits on the mix (Fast) with the frame activation at each hit's peak, and
whether the hit has a reference onset of its class within ±50 ms. Prints JSON: per dataset and
class, the hits in activation bands with the share that is right.

    uv run python scripts/uncertain_hits.py > results/uncertain_hits.json
"""

from __future__ import annotations

import json
import sys

import numpy as np

from stickler import adapters, api, runner
from stickler.classes import load_schemes
from stickler.evaluate import WINDOW
from stickler.events import match_events
from stickler.midi import read_drum_notes

BANDS = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0001)
LABEL_PITCH = (35, 38, 47, 42, 49)  # ADTOF's LABELS_5 order: kick, snare, toms, hi-hat, cymbals


Hit = tuple[str, float, bool]  # class, activation at the peak, right?


def hits_of(track: runner.Track, spec: adapters.AdapterSpec, scheme) -> list[Hit]:
    """(class, activation at the peak, right?) for every ADTOF hit of the track outside its
    excluded passages; empty when the track is not in the cache."""
    folder = runner.cache_dir_for(api.CACHE_DIR, spec, track.mix)
    midi, saved = folder / "drums.mid", folder / "activations.npz"
    if not midi.exists() or not saved.exists():
        return []
    with np.load(saved) as data:
        activations, fps = data["activations"], float(data["fps"])
    column = {scheme.class_of(pitch): k for k, pitch in enumerate(LABEL_PITCH)}

    def outside(notes):
        return [n for n in notes if not any(a <= n[0] < b for a, b in track.excluded)]

    found: list[Hit] = []
    reference, estimate = outside(track.reference_notes()), outside(read_drum_notes(midi))
    for cls in scheme.classes:
        ref = np.array(sorted(t for t, p in reference if scheme.class_of(p) == cls))
        est = np.array(sorted(t for t, p in estimate if scheme.class_of(p) == cls))
        right = {e for _, e in match_events(ref, est, WINDOW)} if ref.size and est.size else set()
        for k, t in enumerate(est):
            frame = round(t * fps)
            window = activations[max(frame - 2, 0) : frame + 3, column[cls]]
            found.append((cls, float(window.max()) if window.size else 0.0, k in right))
    return found


def main() -> int:
    spec = adapters.discover(api.ADAPTERS_ROOT)["adtof"]
    scheme = load_schemes(api.CLASSES)["5"]
    out: dict = {"window_s": WINDOW, "bands": list(BANDS), "datasets": {}}
    for name in ("mdb", "enst", "own"):
        tracks = api.load_tracks(name, api.DATA_DIR)
        per_track = [hits_of(t, spec, scheme) for t in tracks]
        hits = [h for found in per_track for h in found]
        cached = sum(1 for f in per_track if f)
        table: dict = {"tracks": len(tracks), "cached": cached, "classes": {}}
        for cls in [*scheme.classes, "all"]:
            mine = [(a, ok) for c, a, ok in hits if cls in (c, "all")]
            rows = []
            for low, high in zip(BANDS, BANDS[1:], strict=False):
                band = [ok for a, ok in mine if low <= a < high]
                rows.append({"from": low, "hits": len(band), "right": sum(band)})
            right = sum(ok for _, ok in mine)
            table["classes"][cls] = {"hits": len(mine), "right": right, "bands": rows}
        out["datasets"][name] = table
    json.dump(out, sys.stdout, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
