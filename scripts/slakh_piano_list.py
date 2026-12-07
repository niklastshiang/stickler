"""Writes src/stickler/datasets/slakh_piano.yaml: the songs `slakh_piano.choose` picks from Slakh's
test split, with the SHA-256 of each file as it was first downloaded (SPEC.md, module
`piano-benchmark`, assumption 8). Run once, on 2026-12-07; a second run gives the same file.

    uv run python scripts/slakh_piano_list.py <folder for metadata, MIDI and audio>
"""

from __future__ import annotations

import hashlib
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import yaml

from stickler import piano_score
from stickler.datasets import slakh_piano as slakh
from stickler.datasets.download import retrieve

API = f"https://huggingface.co/api/datasets/{slakh.REPOSITORY}/tree/{slakh.REVISION}/{slakh.SPLIT}"
HEADER = """\
# The songs of `slakh_piano` and the SHA-256 of their files, written by scripts/slakh_piano_list.py.
# Chosen by slakh_piano.choose before any model ran; do not edit by hand.
"""


def get(folder: Path, name: str) -> Path:
    """The file `<song>/<path>` in `folder`, downloaded once."""
    path = folder / name
    if not path.is_file():
        part = path.with_name(path.name + ".part")
        retrieve(f"{slakh.BASE}/{name}", part)
        part.replace(path)
    return path


def main(folder: Path) -> None:
    with urllib.request.urlopen(f"{API}?limit=500", timeout=60) as response:
        names = [entry["path"].rsplit("/", 1)[-1] for entry in json.load(response)]
    metadata = {
        name: yaml.safe_load(get(folder, f"{name}/metadata.yaml").read_text(encoding="utf-8"))
        for name in names
    }

    def notes(song: str, stems: list[str]) -> int:
        try:
            files = [get(folder, f"{song}/MIDI/{stem}.mid") for stem in stems]
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise
            print(f"{song}: left out, the copy has no MIDI of its piano")
            return 0
        events = [event for path in files for event in piano_score.midi_events(path)]
        return len(piano_score.notes_from_events(events))

    listed = {}
    for song, group in slakh.choose(metadata.items(), notes).items():
        stems = slakh.piano_stems(metadata[song])
        files = [slakh.MIX, *(f"stems/{s}.flac" for s in stems), *(f"MIDI/{s}.mid" for s in stems)]
        digests = {
            name: hashlib.sha256(get(folder, f"{song}/{name}").read_bytes()).hexdigest()
            for name in files
        }
        listed[song] = {"group": group, "files": digests}
        print(f"{song}: {group}, {len(stems)} piano stem(s)")
    text = HEADER + yaml.safe_dump(listed, sort_keys=False, width=200)
    slakh.SONGS.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
