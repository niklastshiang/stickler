"""Shared settings for setup.py and run.py."""

import contextlib
import json
import os
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

MODEL = "BS-Roformer-SW.ckpt"  # 6 stems: bass, drums, guitar, other, piano, vocals (ADR 0004)
SHA256 = "24e7d35ee9c64415673d3fd33e06a67cac2c103c5df6267ba1576459c775916e"
WEIGHTS = Path(__file__).parent / "weights"
DRUMS_WEIGHTS = Path(__file__).parent.parent / "roformer" / "weights"  # the drums' RoFormer
WINDOWS = 1  # windows over each sample (the config's num_overlap is 2); piano-measure's addendum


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


def counting(
    real: Callable[..., Iterable], report: Callable[[int, int], None]
) -> Callable[..., Iterator]:
    """A stand-in for the `tqdm` that audio-separator's MDXC separator walks its chunks with:
    `report(done, total)` before the first chunk and after each one. The progress bar of `real`
    is still drawn."""

    def tqdm(iterable: Iterable, *args, **kwargs) -> Iterator:
        total = len(iterable)  # the chunks are a list
        report(0, total)
        for done, item in enumerate(real(iterable, *args, **kwargs), start=1):
            yield item
            report(done, total)

    return tqdm
