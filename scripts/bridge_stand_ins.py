#!/usr/bin/env python3
"""Stand-in models for the bridge's process tests (Python: tests/app/test_bridge_process.py;
Swift: SticklerCore's client tests). They are called `adtof`, `beat_this`, `roformer_piano` and
`transkun` and run through the real chain (their own uv environment and process group, the
results cache), in a second each.

Usage: uv run python scripts/bridge_stand_ins.py <folder>
Writes <folder>/models (set up with uv, offline) and <folder>/Groove.wav (eight quiet seconds)
and prints {"models": ..., "song": ...} as one JSON line."""

from __future__ import annotations

import json
import sys
import wave
from pathlib import Path

from stickler import adapters

COMMON = Path(__file__).resolve().parents[1] / "adapters" / "_common"

PYPROJECT = """[project]
name = "stand-in-{name}"
version = "0"
requires-python = ">=3.12,<3.13"
dependencies = ["stickler-adapter"]

[tool.uv.sources]
stickler-adapter = {{ path = "{common}", editable = true }}
"""
PIANO_ONLY = '\n[tool.stickler]\ninstrument = "piano"\n'

TRANSCRIBER = '''"""Stand-in for ADTOF: a groove; with STICKLER_TEST_HOLD it writes its pid
there and waits like a long model; with STICKLER_TEST_NO_HITS it hears no drums (a sheet
without notes, SPEC.md "Say why a sheet is empty")."""

import os
import time
from pathlib import Path

from stickler_adapter import run, write_drum_midi


def transcribe(audio: Path, out_dir: Path, device: str) -> None:
    hold = os.environ.get("STICKLER_TEST_HOLD")
    if hold:
        Path(hold).write_text(str(os.getpid()), encoding="utf-8")
        time.sleep(60)
    notes = [(k * 0.5, 36 if k % 2 == 0 else 38, 100) for k in range(16)]
    if os.environ.get("STICKLER_TEST_NO_HITS"):
        notes = []
    write_drum_midi(out_dir / "drums.mid", notes)


if __name__ == "__main__":
    run(transcribe, stage="transcribers", adapter="adtof", version="stand-in")
'''

BEATS = '''"""Stand-in for Beat This!: a beat every half second, a bar every two seconds."""

import json
from pathlib import Path

from stickler_adapter import run


def track_beats(audio: Path, out_dir: Path, device: str) -> None:
    beats = [k * 0.5 for k in range(17)]
    data = {"beats": beats, "downbeats": beats[::4]}
    (out_dir / "beats.json").write_text(json.dumps(data), encoding="utf-8")


if __name__ == "__main__":
    run(track_beats, stage="beats", adapter="beat_this", version="stand-in")
'''

SEPARATOR = '''"""Stand-in for BS-RoFormer: the piano of a quiet song is as quiet; with
STICKLER_TEST_HOLD_PIANO it takes that many seconds, so the piano's steps can be seen."""

import os
import shutil
import time
from pathlib import Path

from stickler_adapter import run


def separate(audio: Path, out_dir: Path, device: str) -> None:
    time.sleep(float(os.environ.get("STICKLER_TEST_HOLD_PIANO") or 0))
    shutil.copyfile(audio, out_dir / "piano.wav")


if __name__ == "__main__":
    run(separate, stage="separators", adapter="roformer_piano", version="stand-in")
'''

PIANIST = '''"""Stand-in for Transkun: a C major scale in the right hand over a fifth in the left;
with STICKLER_TEST_NO_PIANO it hears no note."""

import os
from pathlib import Path

from stickler_adapter import run

TICKS = 480  # a beat of half a second at MIDI's own tempo


def number(value: int) -> bytes:
    """MIDI's variable-length number."""
    out = [value & 0x7F]
    while value := value >> 7:
        out.append(value & 0x7F | 0x80)
    return bytes(reversed(out))


def transcribe(audio: Path, out_dir: Path, device: str) -> None:
    events = []  # (tick, on, pitch)
    scale = [60, 62, 64, 65, 67, 69, 71, 72]
    notes = [(k, 1, pitch) for k, pitch in enumerate(scale + scale[::-1])]
    notes += [(bar * 4, 4, pitch) for bar in range(4) for pitch in (48, 55)]
    if os.environ.get("STICKLER_TEST_NO_PIANO"):
        notes = []
    for beat, beats, pitch in notes:
        events += [(beat * TICKS, 1, pitch), ((beat + beats) * TICKS - 20, 0, pitch)]
    track, at = b"", 0
    for tick, on, pitch in sorted(events):
        track += number(tick - at) + bytes([0x90 if on else 0x80, pitch, 80 if on else 0])
        at = tick
    track += bytes([0, 0xFF, 0x2F, 0])
    head = b"MThd" + (6).to_bytes(4) + (0).to_bytes(2) + (1).to_bytes(2) + TICKS.to_bytes(2)
    (out_dir / "piano.mid").write_bytes(head + b"MTrk" + len(track).to_bytes(4) + track)


if __name__ == "__main__":
    run(transcribe, stage="transcribers", adapter="transkun", version="stand-in")
'''


def set_up(root: Path) -> Path:
    """The stand-ins under `root`, set up (uv sync; their only dependency is local)."""
    for stage, name, code in (
        ("transcribers", "adtof", TRANSCRIBER),
        ("beats", "beat_this", BEATS),
        ("separators", "roformer_piano", SEPARATOR),
        ("transcribers", "transkun", PIANIST),
    ):
        folder = root / stage / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "run.py").write_text(code, encoding="utf-8")
        piano_only = PIANO_ONLY if name in ("roformer_piano", "transkun") else ""
        (folder / "pyproject.toml").write_text(
            PYPROJECT.format(name=name.replace("_", "-"), common=COMMON.as_posix()) + piano_only,
            encoding="utf-8",
        )
    for spec in adapters.discover(root).values():
        adapters.setup_adapter(spec)
    return root


def quiet_song(path: Path) -> Path:
    """Eight seconds of quiet: enough for ffprobe and the stand-ins."""
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(8000)
        out.writeframes(b"\0\0" * 8000 * 8)
    return path


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    folder = Path(argv[0]).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    models = set_up(folder / "models")
    song = quiet_song(folder / "Groove.wav")
    print(json.dumps({"models": str(models), "song": str(song)}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
