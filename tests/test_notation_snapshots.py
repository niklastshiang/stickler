"""The drums' MusicXML, byte for byte (SPEC.md, module `piano-notation`: the drums' sheet stays as
it is while the piano's notation shares its parts). A snapshot changes only with a decision about
the drums' sheet; rewrite them then with STICKLER_UPDATE_SNAPSHOTS=1."""

import os
from pathlib import Path

import pytest

from stickler import notation

SNAPSHOTS = Path(__file__).parent / "fixtures" / "notation"
KICK, SNARE, HAT, OPEN_HAT, CRASH, TOM = 36, 38, 42, 46, 49, 48


def _groove(bars: int, start: float = 0.0, fill_last: bool = False) -> list[tuple[float, int, int]]:
    notes = []
    for bar in range(bars):
        t0 = start + bar * 2.0
        notes += [(t0 + k * 0.25, HAT, 90) for k in range(8)]
        notes += [(t0, KICK, 100), (t0 + 1.0, KICK, 100), (t0 + 0.5, SNARE, 100)]
        notes += [(t0 + 1.5, SNARE, 100), (t0 + 0.75, SNARE, 30)]  # a ghost note
    if fill_last:  # an eighth-triplet fill on the last two beats
        t0 = start + (bars - 1) * 2.0 + 1.0
        notes = [n for n in notes if n[0] < t0] + [(t0 + k / 6, TOM, 100) for k in range(6)]
        notes.append((start + bars * 2.0, CRASH, 110))
    return notes


def _pickup() -> dict:
    beats = [k * 0.5 for k in range(19)]  # two beats before the first downbeat
    notes = [(0.0, SNARE, 100), (0.5, SNARE, 100), *_groove(4, start=1.0)]
    notes.append((1.25, OPEN_HAT, 90))
    return {"notes": notes, "beats": beats, "downbeats": beats[2:-1:4]}


def _compound() -> dict:
    beats = [k * 0.6 for k in range(17)]  # dotted quarters, two to a 6/8 bar
    notes = []
    for i in range(16):
        notes += [(beats[i] + k * 0.2, HAT, 90) for k in range(3)]
        notes.append((beats[i], KICK if i % 2 == 0 else SNARE, 100))
    return {"notes": notes, "beats": beats, "downbeats": beats[:-1:2]}


def _repeated() -> dict:
    beats = [k * 0.5 for k in range(33)]
    notes = _groove(8, fill_last=True)
    notes = [n for n in notes if not (n[0] == 5.25 and n[1] == HAT)]  # one bar differs a little
    return {"notes": notes, "beats": beats, "downbeats": beats[:-1:4]}


CASES = {
    "pickup": (_pickup, {}),
    "compound": (_compound, {}),
    "triplet-fill": (lambda: {**_repeated(), "notes": _groove(2, fill_last=True)}, {}),
    "simplified-repeats": (_repeated, {"simplify_bars": True, "repeats": True}),
    "ghosts": (_pickup, {"ghost_velocity": 50}),
}


@pytest.mark.parametrize("style", notation.STYLES)
@pytest.mark.parametrize("case", sorted(CASES))
def test_the_drums_sheet_is_unchanged(case, style):
    make, options = CASES[case]
    song = make()
    xml = notation.engrave(
        song["notes"], song["beats"], song["downbeats"], title="T", style=style, **options
    ).musicxml
    snapshot = SNAPSHOTS / f"{case}.{style}.musicxml"
    if os.environ.get("STICKLER_UPDATE_SNAPSHOTS") == "1":
        snapshot.write_text(xml, encoding="utf-8")
    assert xml == snapshot.read_text(encoding="utf-8")
