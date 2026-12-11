"""Shared settings for setup.py and run.py: model and location of the weights."""

import contextlib
import json
import math
import os
from collections.abc import Callable
from pathlib import Path

MODEL = "htdemucs_ft"
WEIGHTS = Path(__file__).parent / "weights"
# Weights live in the adapter folder instead of the global Hugging Face cache
os.environ["HF_HUB_CACHE"] = str(WEIGHTS)


PROGRESS = "progress.json"  # what the runner reads while the adapter runs (stickler.adapters)


def report_progress(out_dir: Path, done: int, total: int) -> None:
    """Tells the runner how far the separation is: `done` of `total` steps. The file is replaced
    whole, so the runner never reads half of it. A courtesy: a failure to write it is no reason
    to stop the separation."""
    if total <= 0:
        return
    shown = {"done": min(done, total), "total": total}
    with contextlib.suppress(OSError):
        temporary = out_dir / f"{PROGRESS}.tmp"
        temporary.write_text(json.dumps(shown), encoding="utf-8")
        os.replace(temporary, out_dir / PROGRESS)


def segments_done(report: Callable[[int, int], None], *, stride: int) -> Callable[[dict], None]:
    """The callback of `demucs.api.Separator`: `report(done, total)` after each segment of each
    model of the bag. A segment is `stride` samples further on than the one before; the total
    comes from the song's length and the bag's size, as Demucs walks them. With a shift the song
    is up to half a second longer, so the last model may need one segment more than the total
    says: the count stops at the total."""
    done = 0

    def callback(info: dict) -> None:
        nonlocal done
        if info["state"] != "end":
            return
        done += 1
        total = info["models"] * math.ceil(info["audio_length"] / stride)
        report(min(done, total), total)

    return callback
