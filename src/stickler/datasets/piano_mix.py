"""A rendered piano under songs without one, and those songs alone (SPEC.md, module
`piano-benchmark`).

`piano_mix`: how much does the piano's level count? MuseScore's rendering of a MIDI file, so the
reference is exact, under an own song without a piano, at three levels. The level is the spike's:
the piano's RMS below that of the whole mix, over the rendering's length. The two mixes that
`piano-measure` had at 10.4 dB are used as they are, so their cached results and figures hold;
the others are built by `fetch` from `data/piano-measure/input/` and the own recordings.

`no_piano`: the three own songs as they are. Every note written there is a wrong one; the figure
is for `piano-app`'s page "No Piano Found".
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from stickler import audio
from stickler.datasets import own
from stickler.datasets.piano import AS_IS, PER_SONG, PianoTrack

log = logging.getLogger(__name__)

BANDS = ("everlong", "highway_to_hell", "back_in_black")  # in references/own
RATE = 44100
PEAK = 0.98  # a louder mix is turned down to it
MEASURED = "10.4dB"  # the level of piano-measure's mixes
# dB below the whole mix; 10.44 is RoFormer's piano in the real "Don't Stop Me Now"
LEVELS = {"5dB": 5.0, MEASURED: 10.44, "16dB": 16.0}


@dataclass(frozen=True)
class Rendering:
    """<id>.clean.mp3 and <id>.ref.mid in the input folder, and the song it is laid under."""

    id: str
    band: str
    measured: bool  # piano-measure mixed it: <id>.mix.wav


RENDERINGS = (
    Rendering("dsmn", "everlong", measured=True),  # Don't Stop Me Now
    Rendering("wid", "highway_to_hell", measured=True),  # What I've Done (live)
    Rendering("unfaithful", "back_in_black", measured=False),  # left out until it is rendered
)


def _recordings(references_dir: Path, data_dir: Path) -> dict[str, Path]:
    songs = {song.id: song for song in own.songs(references_dir, data_dir)}
    return {name: songs[name].audio for name in BANDS}


def without_piano(references_dir: Path, data_dir: Path) -> list[PianoTrack]:
    """The three songs alone; empty, with the missing ones named in the log, unless every
    recording is there."""
    recordings = _recordings(references_dir, data_dir)
    if missing := [path.name for path in recordings.values() if not path.is_file()]:
        log.warning("recordings missing: %s", ", ".join(missing))
        return []
    return [PianoTrack(name, path, None, (), alignment=AS_IS) for name, path in recordings.items()]


# --- the mixes -----------------------------------------------------------------------------


def _rms(signal: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(signal))))


def mix(piano: np.ndarray, band: np.ndarray, below: float) -> np.ndarray:
    """The band (samples, channels) with the piano `below` dB under the whole mix, as long as the
    piano. Taken over from the spike's mix.py: the two are unrelated, so their powers add up."""
    band = band[: len(piano)]
    band = np.concatenate([band, np.zeros((len(piano) - len(band), band.shape[1]))])
    share = 10 ** (-below / 20)
    gain = share * _rms(band) / _rms(piano) / np.sqrt(1 - share**2)
    mixed = band + gain * piano
    return mixed / max(1.0, float(np.abs(mixed).max()) / PEAK)


def _decode(path: Path) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", "-ac", "2", "-ar", str(RATE)]
    proc = audio.media_tool([*cmd, "-f", "f32le", "-"], capture_output=True)
    if proc.returncode != 0 or not proc.stdout:
        detail = proc.stderr.decode(errors="replace").strip() or "no audio"
        raise RuntimeError(f"ffmpeg cannot decode {path.name}: {detail}")
    return np.frombuffer(proc.stdout, dtype="<f4").reshape(-1, 2).astype(np.float64)


def _input(data_dir: Path) -> Path:
    return data_dir / "piano-measure" / "input"


def _sources(data_dir: Path, r: Rendering) -> list[Path]:
    """The files a rendering is made of."""
    names = [f"{r.id}.clean.mp3", f"{r.id}.ref.mid", *([f"{r.id}.mix.wav"] if r.measured else [])]
    return [_input(data_dir) / name for name in names]


def _missing(data_dir: Path, r: Rendering) -> list[str]:
    return [path.name for path in _sources(data_dir, r) if not path.is_file()]


def _present(data_dir: Path) -> list[Rendering]:
    """piano-measure's two renderings, and the third once it is there."""
    return [r for r in RENDERINGS if r.measured or not _missing(data_dir, r)]


def _mixed(data_dir: Path, r: Rendering, level: str) -> Path:
    if r.measured and level == MEASURED:
        return _input(data_dir) / f"{r.id}.mix.wav"
    return data_dir / "piano_mix" / f"{r.id}_{level}.wav"


def tracks(data_dir: Path) -> list[PianoTrack]:
    """Every rendering at every level, a level's songs together; empty unless all are built."""
    result = []
    for level in LEVELS:
        for r in _present(data_dir):
            clean, reference, *_ = _sources(data_dir, r)
            mixed = _mixed(data_dir, r, level)
            if not all(path.is_file() for path in (clean, reference, mixed)):
                return []
            result.append(PianoTrack(r.id, mixed, clean, (reference,), level, PER_SONG))
    return result


def fetch(references_dir: Path, data_dir: Path) -> int:
    """Builds the mixes that are missing; returns the number of tracks. ValueError if a file of
    piano-measure or a recording is missing; the third rendering is left out without its files."""
    recordings = _recordings(references_dir, data_dir)
    for r in RENDERINGS:
        missing = _missing(data_dir, r)
        if missing and r.measured:
            raise ValueError(f"missing in {_input(data_dir).as_posix()}: {', '.join(missing)}")
        if missing:
            log.warning("%s left out: %s missing", r.id, ", ".join(missing))
            continue
        levels = {level: _mixed(data_dir, r, level) for level in LEVELS}
        todo = {level: path for level, path in levels.items() if not path.is_file()}
        if not todo:
            continue
        if not recordings[r.band].is_file():
            raise ValueError(f"recording missing: {recordings[r.band].name}")
        piano, band = _decode(_sources(data_dir, r)[0]), _decode(recordings[r.band])
        for level, path in todo.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_suffix(".part")
            audio.write_wav(part, mix(piano, band, LEVELS[level]), RATE).replace(path)
    return len(tracks(data_dir))
