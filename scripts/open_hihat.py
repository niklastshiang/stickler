"""Can the sheet mark open hi-hats? (tasks/todo.md, "Finer classes for notation".)

ADTOF finds the hits on the mix, as in both modes, but does not tell open from closed. Here
DrumSep takes the hi-hat out of the cached drum stem, and two rules read it:

1. A hi-hat hit is open if it still rings: its level up to 150 ms after the hit (or just before
   the next hit) is at most `RING` dB below its peak, and the peak is no mere bleed (`BLEED`).
2. A cymbal hit is an open hi-hat if its sound sits in the hi-hat stem (`SHARE`).

The limits were chosen on MDB Drums (2026-12-29); the own songs are the test. Prints JSON: per
song and in total, how many open hi-hats of the reference get an "o" and how many "o" are right,
for the rules and for MuScriptor medium, which names open hi-hats itself.

DrumSep's stems are kept in the cache folder, so an interrupted run goes on where it stopped.
The drum stem and ADTOF's hits must be cached (`stickler run --config config/own.yaml`).

    uv run python scripts/open_hihat.py [--dataset own] [--separator demucs] [--only SONG ...]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from stickler import adapters, api, audio, runner
from stickler.evaluate import WINDOW
from stickler.events import match_events
from stickler.midi import read_drum_notes

SR = 44100
STEP = 0.005  # s per frame of the level curve
CUT = 6000.0  # Hz: below it other drums bleed into the hi-hat
RING, BLEED, SHARE = -9.0, -12.0, -1.5  # dB
SWEEP = (-6.0, -9.0, -12.0, -15.0)
OPEN, HIHAT, CYMBAL = {46}, {42, 44, 46}, {49, 51, 52, 53, 55, 57, 59}
FLOOR = 1e-12

# Runs in the drumsep_onset adapter's environment: stem in, hi-hat stem out.
SEPARATE = """
import shutil, sys, tempfile
from pathlib import Path
from audio_separator.separator import Separator
model, weights, source, dest = sys.argv[1:]
with tempfile.TemporaryDirectory() as tmp:
    separator = Separator(model_file_dir=weights, output_dir=tmp, output_format="FLAC")
    separator.load_model(model_filename=model)
    [name] = [f for f in separator.separate(source) if "(hh)" in Path(f).name.lower()]
    shutil.copy(Path(tmp) / Path(name).name, dest)
"""
MODEL = "MDX23C-DrumSep-aufr33-jarredou.ckpt"


def hihat_stem(stem: Path, key: str, spec: adapters.AdapterSpec) -> Path:
    """The hi-hat of the drum stem, from the cache folder or separated now."""
    dest = api.CACHE_DIR / "open_hihat" / f"{key}.flac"
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_suffix(".part")
        weights = str(spec.path / "weights")
        cmd = [*adapters.cpu_python(spec), "-c", SEPARATE, MODEL, weights, str(stem), str(part)]
        subprocess.run(cmd, check=True, env=adapters.adapter_env(), stdout=subprocess.DEVNULL)
        os.replace(part, dest)
    return dest


def level(path: Path) -> np.ndarray:
    """Level in dB above CUT, one value per STEP."""
    signal = audio.load_mono(path, SR)
    spectrum = np.fft.rfft(signal)
    spectrum[np.fft.rfftfreq(len(signal), 1 / SR) < CUT] = 0
    energy = np.concatenate([[0.0], np.cumsum(np.fft.irfft(spectrum, len(signal)) ** 2)])
    edges = np.round(np.arange(int(len(signal) / SR / STEP) + 1) * SR * STEP).astype(int)
    edges = np.minimum(edges, len(signal))
    return 10 * np.log10(np.maximum(np.diff(energy[edges]), 0) / (SR * STEP) + FLOOR)


def _peak(curve: np.ndarray, t: float) -> float:
    i = int(t / STEP)
    window = curve[max(0, i - 4) : i + 8]
    return float(window.max()) if window.size else -120.0


def ring(curve: np.ndarray, times: np.ndarray, others: np.ndarray) -> np.ndarray:
    """dB by which each hit has faded up to 150 ms later, or just before the next hit."""
    out = []
    for t in times:
        later = others[others > t + 0.04]
        end = min(t + 0.15, (later[0] if later.size else t + 1) - 0.02)
        first = int(max(t + 0.05, end - 0.04) / STEP)
        window = curve[first : max(first + 2, int(end / STEP))]
        out.append(float(np.median(window)) - _peak(curve, t) if window.size else -60.0)
    return np.array(out)


def share(hihat: np.ndarray, drums: np.ndarray, times: np.ndarray) -> np.ndarray:
    """dB of the hi-hat stem against the whole drum stem after each hit (0: all hi-hat)."""
    out = []
    n = min(len(hihat), len(drums))
    for t in times:
        i = int(t / STEP)
        window = (hihat[:n] - drums[:n])[i + 4 : i + 30]
        out.append(float(np.median(window)) if window.size else -60.0)
    return np.array(out)


def counts(reference: np.ndarray, marked: np.ndarray) -> dict:
    right = len(match_events(reference, marked, WINDOW)) if reference.size and marked.size else 0
    return {"reference": len(reference), "marked": len(marked), "right": right}


def times_of(notes: list[tuple[float, int]], pitches: set[int], excluded) -> np.ndarray:
    kept = [t for t, p in notes if p in pitches and not any(a <= t < b for a, b in excluded)]
    return np.array(sorted(kept))


def measure(track: runner.Track, stem: Path, registry: dict) -> dict:
    cache = api.CACHE_DIR
    midi = runner.cache_dir_for(cache, registry["adtof"], track.mix) / "drums.mid"
    if not midi.exists():
        raise FileNotFoundError("ADTOF on the mix is not cached")
    reference = track.reference_notes()
    estimate = read_drum_notes(midi)
    ref_open = times_of(reference, OPEN, track.excluded)
    ref_closed = times_of(reference, HIHAT - OPEN, track.excluded)
    ref_cymbal = times_of(reference, CYMBAL, track.excluded)
    hats = times_of(estimate, HIHAT, track.excluded)
    cymbals = times_of(estimate, CYMBAL, track.excluded)
    everything = times_of(estimate, HIHAT | CYMBAL, ())

    key = runner.cache_key(registry["drumsep_onset"], runner._sha1_file(stem))
    hihat = level(hihat_stem(stem, key, registry["drumsep_onset"]))
    fade = ring(hihat, hats, everything)
    peaks = np.array([_peak(hihat, t) for t in hats])
    loud = peaks - np.median(peaks) > BLEED if peaks.size else np.zeros(0, dtype=bool)
    moved = cymbals[share(hihat, level(stem), cymbals) > SHARE] if cymbals.size else cymbals

    def with_moved(hits: np.ndarray) -> np.ndarray:
        extra = [t for t in moved if not hits.size or np.abs(hits - t).min() > WINDOW]
        return np.sort(np.concatenate([hits, extra]))

    def marked(limit: float) -> np.ndarray:
        return hats[(fade > limit) & loud] if hats.size else hats

    row = {
        "open_by_adtof_as_hihat": counts(ref_open, hats)["right"],
        "open_by_adtof_as_cymbal": counts(ref_open, cymbals)["right"],
        "rule1": counts(ref_open, marked(RING)),
        "both": counts(ref_open, with_moved(marked(RING))),
        "closed_marked_open": counts(ref_closed, marked(RING)),
        "cymbals_moved": {
            "all": len(moved),
            "open": counts(ref_open, moved)["right"],
            "closed": counts(ref_closed, moved)["right"],
            "real_cymbals": counts(ref_cymbal, moved)["right"],
        },
        "sweep": {str(x): counts(ref_open, with_moved(marked(x))) for x in SWEEP},
    }
    other = runner.cache_dir_for(cache, registry["muscriptor_m"], stem) / "drums.mid"
    if other.exists():
        row["muscriptor_m"] = counts(
            ref_open, times_of(read_drum_notes(other), OPEN, track.excluded)
        )
    return row


def total(rows: list[dict], name: str) -> dict:
    parts = [r[name] for r in rows if name in r]
    out = {k: sum(p[k] for p in parts) for k in ("reference", "marked", "right")}
    out["precision"] = round(out["right"] / max(out["marked"], 1), 3)
    out["recall"] = round(out["right"] / max(out["reference"], 1), 3)
    return {"songs": len(parts), **out}


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--dataset", default="own", choices=("own", "mdb", "enst"))
    parser.add_argument("--separator", default="demucs", help="demucs, roformer or oracle")
    parser.add_argument("--only", nargs="*", help="song ids")
    args = parser.parse_args()
    registry = adapters.discover(api.ADAPTERS_ROOT)
    songs: dict[str, dict] = {}
    skipped: dict[str, str] = {}
    tracks = [
        t for t in api.load_tracks(args.dataset, api.DATA_DIR) if not args.only or t.id in args.only
    ]
    for number, track in enumerate(tracks, 1):
        start = time.monotonic()
        try:
            if args.separator == "oracle":
                stem = track.drums
            else:
                spec = registry[args.separator]
                stem = runner.cache_dir_for(api.CACHE_DIR, spec, track.mix) / spec.expected_output
            if stem is None or not stem.exists():
                raise FileNotFoundError(f"no {args.separator} stem in the cache")
            songs[track.id] = measure(track, stem, registry)
        except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
            skipped[track.id] = str(exc)[-300:]
        seconds = time.monotonic() - start
        state = "skipped" if track.id in skipped else "done"
        print(f"[{number}/{len(tracks)}] {track.id}: {state}, {seconds:.0f} s", file=sys.stderr)
    rows = list(songs.values())
    totals = {name: total(rows, name) for name in ("rule1", "both", "muscriptor_m")}
    json.dump({"total": totals, "songs": songs, "skipped": skipped}, sys.stdout, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
