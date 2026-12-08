#!/usr/bin/env python3
"""The website's examples (SPEC.md "Website"): some seconds of a song as the app plays it with
"Both", the song a little down and a click on every hit Stickler detected (the piano: a tone on
every note), so a visitor hears what was written down.

Analyses the song with the app's Fast analysis (the checkout's models) in a private cache, renders
the clicks as the app does (`api.render_hits`, `api.render_notes`) and mixes both with the app's
default volumes. With a start, in seconds, the song is cut there first and the cut analysed.
STICKLER_RESULTS_CACHE keeps the models' results for the next run and for scripts/site_story.py.

Usage: uv run python scripts/site_clip.py <drums|piano> <song> <out dir> [<start>]
       writes <out dir>/<name>.ogg (Opus) and <name>.mp3, <name> from the song's file name.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SECONDS = 20
FADE = 1.5
CUT = 40  # seconds analysed after a start: the beat is found better with bars beyond the clip
INSTRUMENTS = ("drums", "piano")


def cut_command(song: Path, start: float, out: Path) -> list[str]:
    return (
        ["ffmpeg", "-v", "error", "-y", "-ss", f"{start:g}", "-t", str(CUT), "-i", str(song)]
        + ["-map", "0:a", "-map_metadata", "-1"]
        + [str(out)]
    )


def example(song: Path, start: float, folder: Path) -> Path:
    """The song itself, or what follows `start` as a song of its own in `folder`."""
    if not start:
        return song
    cut = folder / f"{song.stem}.flac"
    subprocess.run(cut_command(song, start, cut), check=True)
    return cut


def private_caches(folder: Path) -> None:
    """Private settings and caches, as scripts/gtk.sh demo: the user's are never touched."""
    for var in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME"):
        os.environ[var] = str(folder / var.lower())
    os.environ.setdefault("STICKLER_RESULTS_CACHE", str(folder / "results"))


def mix_command(song: Path, clicks: Path, out: Path) -> list[str]:
    from stickler_app.settings import Settings

    codec = (
        ["-c:a", "libopus", "-b:a", "64k"]
        if out.suffix == ".ogg"
        else ["-c:a", "libmp3lame", "-b:a", "96k"]
    )
    graph = (
        f"[0:a]volume={Settings.song_volume}[song];[1:a]volume={Settings.hits_volume}[hits];"
        f"[song][hits]amix=inputs=2:normalize=0,afade=t=out:st={SECONDS - FADE}:d={FADE}"
    )
    return (
        ["ffmpeg", "-v", "error", "-y", "-i", str(song), "-i", str(clicks)]
        + ["-filter_complex", graph, "-t", str(SECONDS), "-ac", "2"]
        + codec
        + [str(out)]
    )


def main(argv: list[str]) -> int:
    if len(argv) not in (3, 4) or argv[0] not in INSTRUMENTS:
        print(__doc__, file=sys.stderr)
        return 2
    instrument, song, out_dir = argv[0], Path(argv[1]).resolve(), Path(argv[2])
    start = float(argv[3]) if len(argv) == 4 else 0.0
    name = re.sub(r"[^a-z0-9]+", "-", song.stem.lower()).strip("-")
    with tempfile.TemporaryDirectory() as tmp:
        private_caches(Path(tmp))
        from stickler import api
        from stickler_app import analysis

        song = example(song, start, Path(tmp))
        clicks, score = Path(tmp) / "clicks.wav", Path(tmp) / "score.musicxml"
        analysis.analyse(
            song, score, lambda _step: None, api.CancelToken(), clicks, instrument=instrument
        )
        out_dir.mkdir(parents=True, exist_ok=True)
        for kind in ("ogg", "mp3"):
            subprocess.run(mix_command(song, clicks, out_dir / f"{name}.{kind}"), check=True)
    print(f"site-clip: {out_dir / name}.ogg and .mp3")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
