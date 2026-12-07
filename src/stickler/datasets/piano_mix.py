"""The songs the piano mixes are built on (SPEC.md, module `piano-benchmark`).

`no_piano`: three own songs without a piano, as they are. Every note written there is a wrong one;
the figure is for `piano-app`'s page "No Piano Found". The mixes themselves (`piano_mix`, a
rendered piano under these songs at three levels) are not built yet: the level's definition is in
the spike's `mix.py` (tasks/todo.md, task 294).
"""

from __future__ import annotations

import logging
from pathlib import Path

from stickler.datasets import own
from stickler.datasets.piano import AS_IS, PianoTrack

log = logging.getLogger(__name__)

BANDS = ("everlong", "highway_to_hell", "back_in_black")  # in references/own


def without_piano(references_dir: Path, data_dir: Path) -> list[PianoTrack]:
    """The three songs alone; empty, with the missing ones named in the log, unless every
    recording is there."""
    songs = {song.id: song for song in own.songs(references_dir, data_dir)}
    if missing := [name for name in BANDS if not songs[name].audio.is_file()]:
        log.warning("recordings missing: %s", ", ".join(songs[name].audio.name for name in missing))
        return []
    return [PianoTrack(name, songs[name].audio, None, (), alignment=AS_IS) for name in BANDS]
