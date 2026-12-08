#!/usr/bin/env python3
"""The pictures of the website's "How it works" story (SPEC.md "Website", "Change 2026-11-22"):
drawn from Stickler's real output for the example songs, one per instrument, not from screenshots.

    # once per instrument, needs the checkout's models; <start> in seconds
    uv run python scripts/site_story.py analyse <drums|piano> <song> [<start>]
    uv run python scripts/site_story.py draw             # the pictures from the stored data

`analyse` runs the app's Fast analysis of the song in private caches, from the same start as
scripts/site_clip.py, and keeps what the pictures need in `site/story/`: `<instrument>.json` (the
first seconds' loudness and hits or notes, the bars' places), `<instrument>.svg` (the first
systems of the engraved sheet music) and `<instrument>-example.svg` (the systems the clip plays,
for the section `#example`). `draw` turns that data into the inline pictures of both index pages,
between `<!-- story:NAME -->` and `<!-- /story:NAME -->`, and each hit's and bar's part of the
scroll into `site/story/story.css` (the site's Content-Security-Policy allows no style
attributes); it needs no models, and a test checks that the pages and the CSS hold what it draws.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
STORY = SITE / "story"
RANGES = STORY / "story.css"  # each hit's and bar's part of the scroll
PAGES = (SITE / "index.html", SITE / "de" / "index.html")

SECONDS = 20  # as the example clip (scripts/site_clip.py)
COLUMNS = 160  # loudness values over those seconds
GROUPS = ("kick", "snare", "cymbals")  # stickler.align._group: 0 kick, 1 snare and toms, 2 metals
NOTES_WIDTH = 900  # pixels the sheet music is engraved at
INSTRUMENTS = ("drums", "piano")  # in the order of the app's switch
SYSTEMS = {"drums": 2, "piano": 1}  # in the story; a piano's system is two staves high

# the waveform picture's own coordinates
WIDTH, WAVE_HEIGHT, LANE = 1000, 160, 26
DOT = 7  # a hit's radius
ROLL = 96  # the height of the piano's notes, highest to lowest
NOTE = 6  # a piano note's height


def data_file(instrument: str) -> Path:
    return STORY / f"{instrument}.json"


def notes_file(instrument: str) -> Path:
    return STORY / f"{instrument}.svg"


def sheet_file(instrument: str) -> Path:
    return STORY / f"{instrument}-example.svg"


# ---------- analyse: the song → its data and sheet music ----------


def envelope(samples, rate: int, seconds: float = SECONDS, columns: int = COLUMNS) -> list[float]:
    """The loudest sample of each column of the first `seconds`, scaled so the loudest is 1."""
    import numpy as np

    part = np.abs(np.asarray(samples[: round(seconds * rate)], dtype=float))
    peaks = [float(chunk.max()) if chunk.size else 0.0 for chunk in np.array_split(part, columns)]
    top = max(peaks) or 1.0
    return [round(p / top, 3) for p in peaks]


def first_hits(hits: list[tuple[float, int, int]], seconds: float = SECONDS) -> list[list]:
    """The hits of the first `seconds` as [time, group], the group as the clicks have it."""
    from stickler import align

    return [[round(t, 3), GROUPS[align._group(pitch)]] for t, pitch, _ in hits if t < seconds]


def first_notes(notes: list, seconds: float = SECONDS) -> list[list]:
    """The piano notes of the first `seconds` as [start, end, pitch]."""
    return [
        [round(n.onset, 3), round(min(n.offset, seconds), 3), n.pitch]
        for n in notes
        if n.onset < seconds
    ]


def systems_until(boxes: dict[int, tuple], downbeats: list[float], seconds: float = SECONDS) -> int:
    """How many systems hold the bars that begin in the first `seconds`."""
    last = sum(t < seconds for t in downbeats)
    return len({round(box[1]) for bar, box in boxes.items() if bar <= last})


def _drop_systems(svg: str, keep: int) -> str:
    """The SVG without the systems after the first `keep` (Verovio's `<g class="system">`),
    without the tempo mark (its note is the one glyph set in the music font Leipzig) and without
    the font itself, embedded as a `<style>` (58 kB): the kept notes are drawn as paths.
    Verovio's other `<style>` stays: it gives the staff lines and stems their colour."""
    import xml.etree.ElementTree as ET

    ET.register_namespace("", "http://www.w3.org/2000/svg")
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    root = ET.fromstring(svg)
    for parent in root.iter():
        systems = [child for child in parent if child.get("class") == "system"]
        for system in systems[keep:]:
            parent.remove(system)
        for tempo in [child for child in parent if child.get("class") == "tempo"]:
            parent.remove(tempo)
        for style in [child for child in parent if child.tag.endswith("}style")]:
            if "@font-face" in (style.text or ""):
                parent.remove(style)
    return ET.tostring(root, encoding="unicode")


def first_systems(svg: str, boxes: dict[int, tuple], systems: int) -> tuple[str, dict]:
    """The page cut below its `systems`-th system: the SVG with its new height and the bars of
    those systems as [left, top, width, height] fractions of the cut picture."""
    if not boxes:
        raise ValueError("the sheet music has no bars to show")
    rows = sorted({round(box[1]) for box in boxes.values()})[:systems]
    kept = {bar: box for bar, box in boxes.items() if round(box[1]) in rows}
    svg = _drop_systems(svg, systems)
    width = float(re.search(r'<svg[^>]*\bwidth="([\d.]+)px"', svg).group(1))
    old_height = float(re.search(r'<svg[^>]*\bheight="([\d.]+)px"', svg).group(1))
    height = round(max(y + h for _x, y, _w, h in kept.values()) + 24)
    svg = re.sub(r'(<svg[^>]*?\bheight=")[\d.]+px(")', rf"\g<1>{height}px\g<2>", svg, count=1)

    def scale(found: re.Match) -> str:  # Verovio's own units, cut by the same share
        units_w, units_h = float(found.group(2)), float(found.group(3))
        return f'{found.group(1)}0 0 {units_w:g} {round(units_h * height / old_height)}"'

    svg = re.sub(
        r'(<svg class="definition-scale"[^>]*?viewBox=")0 0 ([\d.]+) ([\d.]+)"', scale, svg, count=1
    )
    svg = svg.replace("<svg ", f'<svg viewBox="0 0 {width:g} {height}" ', 1)
    bars = {
        str(bar): [
            round(x / width, 4),
            round(y / height, 4),
            round(w / width, 4),
            round(h / height, 4),
        ]
        for bar, (x, y, w, h) in sorted(kept.items())
    }
    return svg, bars


def analyse(instrument: str, song: Path, start: float = 0.0) -> None:
    import site_clip  # beside this script

    with tempfile.TemporaryDirectory() as tmp:
        site_clip.private_caches(Path(tmp))
        from stickler import api, audio
        from stickler_app import analysis, engraving

        part = site_clip.example(song, start, Path(tmp))
        score = Path(tmp) / "score.musicxml"
        _info, notation = analysis.analyse(
            part, score, lambda _step: None, api.CancelToken(), instrument=instrument
        )
        rate = 8000
        loudness = envelope(audio.load_mono(part, rate), rate)
        (page, *_rest) = engraving.engrave(score.read_text(encoding="utf-8"), NOTES_WIDTH)
        boxes = {bar: (b.x, b.y, b.width, b.height) for bar, b in page.bars.items()}
        svg, bars = first_systems(page.svg, boxes, SYSTEMS[instrument])
        heard = notation.transcription
        sheet, _bars = first_systems(page.svg, boxes, systems_until(boxes, heard.downbeats))
    STORY.mkdir(parents=True, exist_ok=True)
    notes_file(instrument).write_text(svg, encoding="utf-8")
    sheet_file(instrument).write_text(sheet, encoding="utf-8")
    played = (
        {"notes": first_notes(heard.notes)}
        if instrument == "piano"
        else {"hits": first_hits(heard.hits)}
    )
    data = {
        "instrument": instrument,
        "song": song.name,
        "start": start,
        "seconds": SECONDS,
        "loudness": loudness,
        **played,
        "bars": bars,
    }
    stored = data_file(instrument)
    stored.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    print(f"site-story: {len(_played(data))} played, {len(bars)} bars in {stored.name}")


# ---------- draw: the data → the inline pictures ----------


def _played(data: dict) -> list[list]:
    """The drums' hits or the piano's notes; each begins with its time."""
    return data["notes"] if "notes" in data else data["hits"]


def _lanes(data: dict, top: float) -> tuple[str, float]:
    """The hits as dots in three lanes (kick, snare and toms, cymbals), and their height."""
    dots = []
    for t, group in data["hits"]:
        x = DOT + t / data["seconds"] * (WIDTH - 2 * DOT)  # the first and last dots stay whole
        y = top + LANE * GROUPS.index(group) + LANE / 2
        dots.append(f'<circle class="story-hit {group}" cx="{x:.1f}" cy="{y:.1f}" r="{DOT}"/>')
    lines = "".join(
        f'<path class="story-lane" d="M0 {top + LANE * k + LANE / 2:.1f}H{WIDTH}"/>'
        for k in range(len(GROUPS))
    )
    return lines + "".join(dots), LANE * len(GROUPS)


def _roll(data: dict, top: float) -> tuple[str, float]:
    """The piano's notes as bars, as long as the key is held and as high as their pitch."""
    pitches = [pitch for _start, _end, pitch in data["notes"]]
    high, span = max(pitches), max(max(pitches) - min(pitches), 1)
    scale = WIDTH / data["seconds"]
    notes = "".join(
        f'<rect class="story-hit note" x="{start * scale:.1f}" '
        f'y="{top + (high - pitch) / span * (ROLL - NOTE):.1f}" '
        f'width="{max((end - start) * scale, NOTE):.1f}" height="{NOTE}" rx="2"/>'
        for start, end, pitch in data["notes"]
    )
    return notes, ROLL


def waveform(data: dict) -> str:
    """The loudness as mirrored bars, and below it what the instrument plays."""
    loudness = data["loudness"]
    step = WIDTH / len(loudness)
    middle = WAVE_HEIGHT / 2
    bars = "".join(
        f"M{(i + 0.5) * step:.1f} {middle - max(v, 0.02) * middle * 0.9:.1f}"
        f"V{middle + max(v, 0.02) * middle * 0.9:.1f}"
        for i, v in enumerate(loudness)
    )
    top = WAVE_HEIGHT + 18
    played, height = (_roll if "notes" in data else _lanes)(data, top)
    return (
        f'<svg class="story-wave" viewBox="0 0 {WIDTH} {top + height:.0f}" aria-hidden="true">'
        f'<path class="story-loudness" d="{bars}" stroke-width="{step * 0.55:.1f}"/>'
        f"{played}</svg>"
    )


def bar_marks(data: dict) -> str:
    """One mark per bar of the shown systems over the sheet music."""
    marks = "".join(
        f'<rect class="story-bar" x="{x * 100:.2f}%" y="{y * 100:.2f}%" '
        f'width="{w * 100:.2f}%" height="{h * 100:.2f}%" rx="4"/>'
        for x, y, w, h in data["bars"].values()
    )
    return f'<svg class="story-marks" aria-hidden="true">{marks}</svg>'


def ranges(data: dict) -> str:
    """Each picture part's share of its step's view timeline: the hits or notes appear
    from 20 % to 74 % in the order of their times, the bar marks light one after the other from
    20 % and the last one stays to the end."""

    def rule(part: str, k: int, start: float, end: float) -> str:
        return (
            f".story-{data['instrument']} .{part}:nth-of-type({k}) "
            f"{{ animation-range: cover {start:.0f}% cover {end:.0f}%; }}"
        )

    lines = []
    for k, (t, *_what) in enumerate(_played(data), start=1):
        start = 20 + t / data["seconds"] * 50
        lines.append(rule("story-hit", k, start, start + 4))
    bars = len(data["bars"])
    for k in range(1, bars + 1):
        start = 20 + (k - 1) * 60 / bars
        lines.append(rule("story-bar", k, start, start + 60 / bars if k < bars else 100))
    return "\n".join(lines) + "\n"


def stylesheet(stored: list[dict]) -> str:
    head = "/* written by scripts/site_story.py draw from site/story/*.json */\n"
    return head + "".join(ranges(data) for data in stored)


def pictures(data: dict) -> dict[str, str]:
    name = data["instrument"]
    return {f"{name}-wave": waveform(data), f"{name}-marks": bar_marks(data)}


def fill(html: str, drawn: dict[str, str]) -> str:
    """The page with each `<!-- story:NAME -->…<!-- /story:NAME -->` holding its picture."""
    for name, picture in drawn.items():
        pattern = re.compile(rf"(<!-- story:{name} -->).*?(<!-- /story:{name} -->)", re.DOTALL)
        if not pattern.search(html):
            raise ValueError(f"the page has no place for the story's {name}")
        html = pattern.sub(lambda m, p=picture: m.group(1) + p + m.group(2), html)
    return html


def load() -> list[dict]:
    return [json.loads(data_file(name).read_text(encoding="utf-8")) for name in INSTRUMENTS]


def draw() -> None:
    stored = load()
    drawn = {name: picture for data in stored for name, picture in pictures(data).items()}
    # everything is made before anything is written: a page without its places changes nothing
    pages = {page: fill(page.read_text(encoding="utf-8"), drawn) for page in PAGES}
    RANGES.write_text(stylesheet(stored), encoding="utf-8")
    for page, html in pages.items():
        page.write_text(html, encoding="utf-8")
    print(f"site-story: {', '.join(drawn)} drawn into {len(PAGES)} pages, {RANGES.name} written")


def main(argv: list[str]) -> int:
    if argv[:1] == ["analyse"] and len(argv) in (3, 4) and argv[1] in INSTRUMENTS:
        analyse(argv[1], Path(argv[2]).resolve(), float(argv[3]) if len(argv) == 4 else 0.0)
        return 0
    if argv == ["draw"]:
        draw()
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
