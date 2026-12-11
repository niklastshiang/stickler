"""Drum notation: quantize hits to the beat grid and write MusicXML.

- Grid per beat: sixteenths by default, eighth-note triplets only when they fit clearly better.
  A hit just before a beat belongs to that beat.
- Staff positions follow common drum notation (as used by MuseScore's drumset): hands in
  voice 1 (stems up), feet in voice 2 (stems down), cymbals with x noteheads.
- Beams are written explicitly, one group per beat and voice (rests break a group); plain
  eighths in half of a bar (four, or three after an eighth rest) share one beam, as MuseScore
  beams them. MuseScore would beam by
  itself; Verovio, which draws the sheet inside the app, would not. Only the primary beam is
  written: both derive the secondary beams from the note values.
- MusicXML is written with the standard library, durations in twelfths of a quarter so that
  sixteenths (3) and triplet eighths (4) are both exact.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from html import escape
from itertools import count

import numpy as np

DIVISIONS = 12  # per quarter note: 16th = 3, triplet 8th = 4
GRIDS = (4, 3)  # sixteenths, eighth-note triplets
TRIPLET_ADVANTAGE = 0.5  # triplets must halve the timing error to be chosen
# Compound time (SPEC.md "Compound time"): the beat is a dotted quarter of three eighths or,
# where they halve the timing error, six sixteenths.
COMPOUND_GRIDS = (3, 6)
COMPOUND_BEAT = 18  # a dotted quarter, in DIVISIONS
COMPOUND_SHARE = 0.5  # more than this share of the subdivided beats in three: compound time
COMPOUND_MIN_BEATS = 8  # and at least this many of them: one triplet fill is no metre
# A song counted in eighths: six beats per bar this fast are a 6/8 bar (measured 2026-12-04:
# recordings in 3/4 have three beats per bar at up to 200 per minute, the own songs in 6/8 and
# 12/8 that are tracked by the eighth have six at 158 and 188).
EIGHTH_BEATS_PER_BAR = 6
EIGHTH_BEAT_TEMPO = 140
# The tempo mark averages the intervals this close to the median one, as a share of it: half and
# double tempo and lost beats are outside, the tracker's 20 ms steps and a band's drift inside.
SAME_TEMPO = 0.25
DIVISIONS_IN = (None, 2, 3)  # the reader's "beat divided in": detected, two, three


@dataclass(frozen=True)
class Staff:
    step: str
    octave: int
    notehead: str  # MusicXML notehead value
    voice: int  # 1 = hands (stems up), 2 = feet (stems down)


_KICK = Staff("F", 4, "normal", 2)
_SNARE = Staff("C", 5, "normal", 1)
_FLOOR_TOM = Staff("A", 4, "normal", 1)
_MID_TOM = Staff("D", 5, "normal", 1)
_HIGH_TOM = Staff("E", 5, "normal", 1)
_CRASH = Staff("A", 5, "x", 1)
_RIDE = Staff("F", 5, "x", 1)
STAFF: dict[int, Staff] = {
    35: _KICK,
    36: _KICK,
    37: Staff("C", 5, "x", 1),  # side stick
    38: _SNARE,
    40: _SNARE,
    41: _FLOOR_TOM,
    43: _FLOOR_TOM,
    45: _MID_TOM,
    47: _MID_TOM,
    48: _HIGH_TOM,
    50: _HIGH_TOM,
    42: Staff("G", 5, "x", 1),  # closed hi-hat
    44: Staff("D", 4, "x", 2),  # pedal hi-hat
    46: Staff("G", 5, "circle-x", 1),  # open hi-hat
    49: _CRASH,
    57: _CRASH,
    51: _RIDE,
    59: _RIDE,
    53: Staff("F", 5, "diamond", 1),  # ride bell
    52: Staff("C", 6, "x", 1),  # china
    55: Staff("B", 5, "x", 1),  # splash
}
OTHER = Staff("B", 4, "triangle", 1)  # percussion without a standard drum-kit position

# The style of a sheet (SPEC.md "Notation after Gould"): "compact" (Stickler's own), or
# Elaine Gould's "Behind Bars" in the five points where the two differ.
STYLES = ("compact", "gould")
_CYMBALS = frozenset({42, 46, 49, 57, 51, 59, 53, 52, 55})  # stems up after Gould (p. 281)
_RINGING = frozenset({49, 57, 52, 55})  # crash, china, splash: an open tie before a rest
_OPEN_HI_HAT = 46


def voice_of(pitch: int, style: str = "compact") -> int:
    """The voice a drum is written in: hands (1, stems up) and feet (2); after Gould cymbals
    (1) and drums (2), the pedal hi-hat staying with the feet."""
    if style == "gould":
        return 1 if pitch in _CYMBALS else 2
    return STAFF.get(pitch, OTHER).voice


@dataclass(frozen=True, order=True)
class QNote:
    beat: int  # index of the beat interval
    position: tuple[int, int]  # (slot, slots per beat), e.g. (2, 4) = the "and"
    pitch: int
    velocity: int
    weak: bool = False  # the model was not sure of it (SPEC.md "uncertain notes")


def _grid(fracs: list[float], grids: tuple[int, int] = GRIDS) -> int:
    def error(g: int) -> float:
        return float(np.mean([abs(f - round(f * g) / g) for f in fracs]))

    usual, other = grids
    return other if error(other) < TRIPLET_ADVANTAGE * error(usual) else usual


def quantize(
    notes: list[tuple[float, int, int]],
    beats: list[float],
    min_velocity: int = 0,
    grids: tuple[int, int] = GRIDS,
    uncertain: Collection[tuple[float, int]] = (),
) -> list[QNote]:
    """(time, pitch, velocity) → hits on the beat grid. Hits outside the grid or quieter than
    `min_velocity` are dropped; the same drum twice on one slot keeps the louder hit. `grids`:
    the slots per beat, the usual ones and those that must fit clearly better (GRIDS in simple
    time, COMPOUND_GRIDS in compound time). `uncertain`: (time, pitch) of the hits the model
    was not sure of; their notes are `weak` (of two equally loud hits on a slot the certain
    one stands)."""
    doubted = set(uncertain)
    b = np.asarray(beats, dtype=float)
    n_beats = len(b) - 1
    per_beat: dict[int, list[tuple[float, int, int, bool]]] = {}
    for t, pitch, velocity in notes:
        i = int(np.searchsorted(b, t, side="right")) - 1
        if i == -1 and n_beats > 0 and b[0] - t <= (b[1] - b[0]) / (2 * GRIDS[0]):
            i = 0  # a hair before the first beat (beat tracker set it slightly late)
        if velocity < min_velocity or not 0 <= i < n_beats:
            continue
        sure = (t, pitch) not in doubted
        per_beat.setdefault(i, []).append(((t - b[i]) / (b[i + 1] - b[i]), pitch, velocity, sure))
    grid = {i: _grid([h[0] for h in hits], grids) for i, hits in per_beat.items()}
    best: dict[tuple[int, tuple[int, int], int], tuple[int, bool]] = {}
    for i, hits in per_beat.items():
        g = grid[i]
        for frac, pitch, velocity, sure in hits:
            slot, beat = round(frac * g), i
            if slot == g:  # just before the next beat
                beat, slot = i + 1, 0
                if beat >= n_beats:
                    continue
            key = (beat, (slot, grid.get(beat, g) if slot == 0 else g), pitch)
            best[key] = max((velocity, sure), best.get(key, (0, False)))
    return sorted(
        QNote(beat, pos, pitch, vel, not sure) for (beat, pos, pitch), (vel, sure) in best.items()
    )


def divided_in_three(q: list[QNote]) -> bool:
    """Whether most beats that are subdivided at all (simple grids) are divided in three, and
    more than a fill's worth of them."""
    grid = {n.beat: n.position[1] for n in q if n.position[0]}
    threes = sum(1 for g in grid.values() if g == 3)
    return threes >= COMPOUND_MIN_BEATS and threes > COMPOUND_SHARE * len(grid)


def _nearest_index(beats: np.ndarray, t: float) -> int:
    return int(np.argmin(np.abs(beats - t)))


def time_signature(beats: list[float], downbeats: list[float]) -> tuple[int, int]:
    """Beats per bar (most common distance between downbeats) over a quarter note."""
    b = np.asarray(beats, dtype=float)
    idx = [_nearest_index(b, d) for d in downbeats]
    gaps = [j - i for i, j in zip(idx, idx[1:], strict=False) if j > i]
    return (Counter(gaps).most_common(1)[0][0] if gaps else 4), 4


_TYPES = {
    3: ("16th", 0),
    6: ("eighth", 0),
    9: ("eighth", 1),
    12: ("quarter", 0),
    18: ("quarter", 1),
    24: ("half", 0),
    36: ("half", 1),
    48: ("whole", 0),
}
_TRIPLET_TYPES = {4: "eighth", 8: "quarter"}
_FLAGGED = {"16th", "eighth"}  # note values that can share a beam


def _flagged(duration: int, triplet: bool) -> bool:
    kind = _TRIPLET_TYPES.get(duration) if triplet else None
    return (kind or _TYPES[duration][0]) in _FLAGGED


def _beams(beamable: list[bool]) -> list[str | None]:
    """Beam value per item of a beat: runs of two or more beamable neighbours form a group."""
    out: list[str | None] = [None] * len(beamable)
    start = 0
    for k in range(1, len(beamable) + 1):
        if k < len(beamable) and beamable[k] and beamable[k - 1]:
            continue
        if k - start >= 2:
            out[start:k] = ["begin", *["continue"] * (k - start - 2), "end"]
        start = k
    return out


# Marks an uncertain note while a bar is put together; `engrave` takes it out again, so the
# MusicXML never carries it (it only ever gets an id, in the marked copy for the screen).
_WEAK = "\x00"
_NOTE_START = re.compile("<note(?=[>\x00])")


def _note_xml(
    staff: Staff | None,
    duration: int,
    triplet: bool,
    *,
    chord: bool = False,
    ghost: bool = False,
    tuplet: str | None = None,
    beam: str | None = None,
    voice: int = 1,
    instrument: str | None = None,
    ring: bool = False,
    open_hat: bool = False,
    weak: bool = False,
) -> str:
    """One note or rest. `ring`: an open tie (l.v.); `open_hat`: a cross with "o" above
    instead of the staff's own notehead (both after Gould)."""
    parts = ["<note" + (_WEAK if weak else "") + ">"]
    if chord:
        parts.append("<chord/>")
    if staff is None:
        parts.append("<rest/>")
    else:
        parts.append(
            f"<unpitched><display-step>{staff.step}</display-step>"
            f"<display-octave>{staff.octave}</display-octave></unpitched>"
        )
    parts.append(f"<duration>{duration}</duration>")
    if instrument:
        parts.append(f'<instrument id="{instrument}"/>')
    parts.append(f"<voice>{voice}</voice>")
    if triplet and duration in _TRIPLET_TYPES:
        parts.append(f"<type>{_TRIPLET_TYPES[duration]}</type>")
        parts.append(
            "<time-modification><actual-notes>3</actual-notes>"
            "<normal-notes>2</normal-notes></time-modification>"
        )
    else:
        kind, dots = _TYPES[duration]
        parts.append(f"<type>{kind}</type>" + "<dot/>" * dots)
    if staff is not None:
        parts.append(f"<stem>{'up' if voice == 1 else 'down'}</stem>")
        paren = ' parentheses="yes"' if ghost else ""
        parts.append(f"<notehead{paren}>{'x' if open_hat else staff.notehead}</notehead>")
    if beam:
        parts.append(f'<beam number="1">{beam}</beam>')
    notations = '<tied type="let-ring"/>' if ring else ""
    if tuplet:
        notations += f'<tuplet type="{tuplet}"/>'
    if open_hat:
        notations += "<technical><open-string/></technical>"
    if notations:
        parts.append(f"<notations>{notations}</notations>")
    parts.append("</note>")
    return "".join(parts)


def _measure_rest_xml(duration: int, voice: int = 1) -> str:
    return (
        f'<note><rest measure="yes"/><duration>{duration}</duration><voice>{voice}</voice></note>'
    )


def _voice_xml(
    bar: list[int],
    hits: dict[int, list[QNote]],
    voice: int,
    ghost: int,
    merge_halves: bool,
    beat: int = DIVISIONS,
    rings: Callable[[int], bool] | None = None,
) -> list[str]:
    """One voice of one bar. Two empty beats that form half of a bar (beats 1-2 or 3-4 of an
    even meter) become one half rest instead of two quarter rests; two beats of plain eighths
    that form half of a bar share one beam. `beat`: a beat's length in DIVISIONS. `rings`
    (after Gould only): whether a cymbal that ends the given beat rings into a rest; then a
    bar of six quarters also rests in two halves of three, not in three of two."""
    out: list[str] = []
    k = 0
    gould = rings is not None
    threes = gould and beat == DIVISIONS and len(bar) == 6 and merge_halves

    def ring(i: int) -> bool:
        return rings is not None and rings(bar[i])

    while k < len(bar):
        if threes and k % 3 == 0 and not any(hits.get(i) for i in bar[k : k + 3]):
            out.append(_note_xml(None, 3 * beat, False, voice=voice))
            k += 3
            continue
        pair = merge_halves and not threes and k % 2 == 0 and k + 1 < len(bar)
        if pair and not hits.get(bar[k]) and not hits.get(bar[k + 1]):
            out.append(_note_xml(None, 2 * beat, False, voice=voice))
            k += 2
            continue
        first = _EIGHTH_BEAMS.get(_slots(hits.get(bar[k], [])))
        if pair and first and _slots(hits.get(bar[k + 1], [])) == _TWO_EIGHTHS:
            out.extend(_beat_xml(hits[bar[k]], voice, ghost, first, beat, gould=gould))
            out.extend(
                _beat_xml(
                    hits[bar[k + 1]], voice, ghost, ["continue", "end"], beat, ring(k + 1), gould
                )
            )
            k += 2
            continue
        out.extend(_beat_xml(hits.get(bar[k], []), voice, ghost, None, beat, ring(k), gould))
        k += 1
    return out


_TWO_EIGHTHS = frozenset({(0, 4), (2, 4)})
# A beat of plain eighths that can open a beam running into the next beat: its positions and
# the beam values of its items (two eighths, or an eighth rest and an eighth).
_EIGHTH_BEAMS: dict[frozenset[tuple[int, int]], list[str | None]] = {
    _TWO_EIGHTHS: ["begin", "continue"],
    frozenset({(2, 4)}): [None, "begin"],
}


def _slots(hits: list[QNote]) -> frozenset[tuple[int, int]]:
    return frozenset(h.position for h in hits)


def _values(duration: int, beat: int) -> list[int]:
    """A length as note values that exist. In simple time every length inside a beat is one
    value; a dotted-quarter beat knows lengths that are not (five sixteenths: a quarter and a
    sixteenth)."""
    if beat == DIVISIONS:
        return [duration]
    out = []
    while duration:
        out.append(max(v for v in _TYPES if v <= duration))
        duration -= out[-1]
    return out


def _beat_xml(
    hits: list[QNote],
    voice: int,
    ghost_velocity: int,
    beams: list[str | None] | None = None,
    beat: int = DIVISIONS,
    rings: bool = False,
    gould: bool = False,
) -> list[str]:
    """One beat of one voice: rests and chords that add up to the beat (`beat` DIVISIONS: a
    quarter note, or a dotted quarter in compound time). `beams` replaces the beat's own beam
    values when the beam continues from or into a neighbouring beat. After Gould (`gould`): an
    open hi-hat is a cross with "o", and a crash, china or splash before a written rest gets
    an open tie; `rings` says that a rest follows this beat's last note."""
    if not hits:
        return [_note_xml(None, beat, False, voice=voice)]
    g = hits[0].position[1]
    unit = beat // g
    slots = sorted({h.position[0] for h in hits})
    items: list[tuple[int, list[QNote]]] = []
    if slots[0] > 0:
        items.extend((value, []) for value in _values(slots[0] * unit, beat))
    for k, slot in enumerate(slots):
        end = slots[k + 1] if k + 1 < len(slots) else g
        first, *rests = _values((end - slot) * unit, beat)
        items.append((first, [h for h in hits if h.position[0] == slot]))
        items.extend((value, []) for value in rests)
    triplet = beat == DIVISIONS and g == 3 and len(items) > 1
    if beams is None:
        beams = _beams([bool(chord) and _flagged(duration, triplet) for duration, chord in items])
    out = []
    for n, (duration, chord) in enumerate(items):
        tuplet = None
        if triplet and n == 0:
            tuplet = "start"
        elif triplet and n == len(items) - 1:
            tuplet = "stop"
        if not chord:
            out.append(_note_xml(None, duration, triplet, voice=voice, tuplet=tuplet))
            continue
        before_rest = not items[n + 1][1] if n + 1 < len(items) else rings
        for c, h in enumerate(sorted(chord, key=lambda h: h.pitch)):
            out.append(
                _note_xml(
                    STAFF.get(h.pitch, OTHER),
                    duration,
                    triplet,
                    chord=c > 0,
                    ghost=h.velocity < ghost_velocity,
                    tuplet=tuplet if c == 0 else None,
                    beam=beams[n] if c == 0 else None,
                    voice=voice,
                    instrument=f"P1-I{h.pitch}",
                    ring=gould and before_rest and h.pitch in _RINGING,
                    open_hat=gould and h.pitch == _OPEN_HI_HAT,
                    weak=h.weak,
                )
            )
    return out


@dataclass(frozen=True)
class _Measure:
    implicit: bool  # pickup bar
    empty: bool  # no hits at all
    meta: str  # attributes and tempo (first bar, multi-measure rests)
    content: str  # the voices' notes and rests


MAX_PHRASE = 8  # longest phrase (in bars) that repeat signs enclose
# A run of bar-repeat signs (after Gould): the bars after the first carry the bar again, and
# an engraver draws the sign for each (Verovio numbers them itself: 2, 3, 4 ...).
_REPEAT_START = (
    '<attributes><measure-style><measure-repeat type="start">1</measure-repeat>'
    "</measure-style></attributes>"
)
_REPEAT_STOP = (
    '<attributes><measure-style><measure-repeat type="stop"/></measure-style></attributes>'
)


def _repeat_blocks(measures: list[_Measure]) -> list[tuple[int, int, int]]:
    """(first bar, phrase length, times) covering all bars in order: at every bar, the phrase
    that saves the most bars when written once between repeat signs (none for empty bars,
    the pickup bar, or bars with attributes other than the first one)."""
    blocks, k = [], 0
    usable = [not m.implicit and not m.empty for m in measures]
    while k < len(measures):
        best = (1, 1, 0)  # length, times, bars saved
        for length in range(1, MAX_PHRASE + 1):
            phrase = measures[k : k + length]
            if len(phrase) < length or not all(usable[k : k + length]):
                break
            if any(m.meta for m in phrase[1:]):
                break
            times = 1
            while True:
                nxt = measures[k + times * length : k + (times + 1) * length]
                ok = len(nxt) == length and all(
                    usable[k + times * length : k + (times + 1) * length]
                )
                if not ok or [m.content for m in nxt] != [m.content for m in phrase]:
                    break
                if any(m.meta for m in nxt):
                    break
                times += 1
            saved = length * (times - 1)
            if saved > best[2]:
                best = (length, times, saved)
        length, times, _ = best
        blocks.append((k, length, times))
        k += length * times
    return blocks


TEMPOS = ("half", "normal", "double")


def corrected_grid(
    beats: list[float],
    downbeats: list[float],
    *,
    tempo: str = "normal",
    beats_per_bar: int | None = None,
    first_downbeat: int | None = None,
) -> tuple[list[float], list[float]]:
    """Beats and downbeats after the reader's corrections; the hits are not touched.
    `tempo`: "half" keeps every second beat (those on the parity of the first "one" of the
    layout, see bar_layout, plus one
    beat before the song if that drops the first beat, so no hit falls off the grid);
    "double" adds the midpoints. `beats_per_bar` overrides the detected meter;
    `first_downbeat` (1-based, counted on the corrected beats) says which beat is the first
    "one", so the beats before it form the pickup."""
    if tempo not in TEMPOS:
        raise ValueError(f"tempo must be one of {TEMPOS}, not {tempo!r}")
    b = list(beats)
    first = bar_layout(b, downbeats).first if downbeats else 0
    if tempo == "half" and len(b) > 1:
        kept = b[first % 2 :: 2]
        if first % 2:  # beat 0 would be dropped: extend the grid back by one (half) beat
            kept.insert(0, b[1] - (b[3] - b[1] if len(b) > 3 else 2 * (b[1] - b[0])))
        b, first = kept, (first + 1) // 2
    elif tempo == "double":
        mids = [(x + y) / 2 for x, y in zip(b, b[1:], strict=False)]
        b, first = [t for pair in zip(b, mids, strict=False) for t in pair] + b[-1:], 2 * first
    if beats_per_bar is None and first_downbeat is None:
        return b, list(downbeats)
    if beats_per_bar is not None and beats_per_bar < 1:
        raise ValueError(f"beats_per_bar must be at least 1, not {beats_per_bar}")
    if first_downbeat is not None and not 1 <= first_downbeat <= len(b):
        raise ValueError(f"first_downbeat must be a beat from 1 to {len(b)}, not {first_downbeat}")
    num = beats_per_bar or time_signature(b, downbeats)[0]
    start = first_downbeat - 1 if first_downbeat is not None else first
    return b, b[start::num]


@dataclass(frozen=True)
class BarLayout:
    bars: list[list[int]]  # beat indices per bar, in order
    pickup: int  # beats of the pickup bar before the first downbeat (0: none)
    num: int  # time signature: the usual bar; single bars may have another length
    den: int
    first: int = 0  # the beat (index) of the first bar line that is a "one"


# What a layout of the bars costs (SPEC.md "Bars follow the downbeats"; the costs of the spike
# of 2026-12-04, measured on the own songs: mean F1 of the bar lines 0.92, counted from the
# first downbeat 0.62). A bar of another length pays for itself when about seven later bars
# agree with it: each of them would otherwise have a downbeat inside and a bar line without one.
ODD_BAR = 5.0  # a bar that is not the usual length
INNER_DOWNBEAT = 0.5  # a detected downbeat that starts no bar
UNMARKED_LINE = 0.25  # a bar line where no downbeat was detected


def _bar_lines(marks: set[int], n_beats: int, num: int) -> list[int]:
    """The beats that start a bar, from the first "one" on: the cheapest way through the song
    (see the costs above). The last bar has the usual length and may run past the beats, or
    ends with them. Regular downbeats give the bars counted from the first of them."""
    start = min(marks)
    lengths = [num, *(n for n in range(1, max(7, 2 * num - 1) + 1) if n != num)]
    cost: dict[int, float] = {}
    back: dict[int, int | None] = {}
    skipped = 0.0
    for s in range(start, min(start + num, n_beats)):  # the first downbeats may be stray too
        cost[s] = skipped + (0.0 if s in marks else UNMARKED_LINE)
        back[s] = None
        skipped += INNER_DOWNBEAT if s in marks else 0.0
    if not cost:
        return [start]
    best: tuple[float, int] | None = None
    for p in range(start, n_beats):
        if p not in cost:
            continue
        for length in lengths:
            e = p + length
            if e > n_beats and length != num:
                continue
            c = cost[p] + (0.0 if length == num else ODD_BAR)
            c += INNER_DOWNBEAT * sum(1 for d in range(p + 1, min(e, n_beats)) if d in marks)
            if e < n_beats and e not in marks:
                c += UNMARKED_LINE
            if c < cost.get(e, float("inf")):
                cost[e], back[e] = c, p
    for e in range(n_beats, n_beats + num):
        if e in cost and (best is None or cost[e] < best[0]):
            best = (cost[e], e)
    lines: list[int] = [best[1]] if best else [start]
    while (prev := back.get(lines[-1])) is not None:
        lines.append(prev)
    return lines[::-1]


def bar_layout(beats: list[float], downbeats: list[float]) -> BarLayout:
    """Bars of the song's usual length, laid so that as many detected downbeats as possible
    start one; where the downbeats move to another beat for good, one bar of another length is
    written (see _bar_lines). Before the first "one" the bars are counted back from it; the
    beats that are left at the start form the pickup bar."""
    b = np.asarray(beats, dtype=float)
    num, den = time_signature(beats, downbeats)
    n_beats = len(b) - 1
    marks = {_nearest_index(b, d) for d in downbeats}
    lines = _bar_lines(marks, n_beats, num) if marks else [0, *range(num, n_beats + num, num)]
    first = lines[0]
    pickup = first % num
    bars = [list(range(pickup))] if pickup else []
    bars += [list(range(s, s + num)) for s in range(pickup, first, num)]
    bars += [list(range(s, e)) for s, e in zip(lines, lines[1:], strict=False)]
    return BarLayout(bars, pickup, num, den, first)


# Simplification for readability: bars that differ in only a few hits get the pattern most of
# them share (a missed hi-hat or a stray ghost note is mostly noise); bars that fit no group
# (fills, crashes at section starts) stay as they are. Measured as "@simple" (stickler.grid) on
# 2026-11-13, macro-F1 against the plain grid, and written bars of the 25 own songs (Fast mode,
# with repeat signs; 3354 written out, 3042 with repeat signs alone):
#   similarity 0.6: own -0.012, ENST -0.022, 2023 bars
#   similarity 0.8: own +-0.000, ENST -0.003, 2594 bars (chosen by the owner)
#   similarity 0.9: own +-0.000, ENST -0.001, 2889 bars
SIMILARITY = 0.8  # Jaccard index of the hit patterns
MIN_GROUP = 3


def _key(n: QNote, start: int, beat: int = DIVISIONS) -> tuple[int, int, int]:
    slot, per_beat = n.position
    return (n.beat - start, slot * beat // per_beat, n.pitch)


def _beat_grid(slots: set[int], beat: int = DIVISIONS) -> int | None:
    """Slots per beat for positions given in DIVISIONS: 3 if the beat has triplet eighths,
    4 for sixteenths, None if it mixes both. In compound time (`beat` is a dotted quarter): 3
    for eighths, 6 for sixteenths."""
    if beat == COMPOUND_BEAT:
        return 3 if all(s % (beat // 3) == 0 for s in slots) else 6
    if all(s % (DIVISIONS // 3) == 0 for s in slots) and any(s for s in slots):
        return 3
    if all(s % (DIVISIONS // 4) == 0 for s in slots):
        return 4
    return None


def _similarity(a: frozenset, b: frozenset) -> float:
    return len(a & b) / len(a | b) if a | b else 1.0


def simplify(
    notes: list[QNote],
    bars: list[list[int]],
    *,
    similarity: float = SIMILARITY,
    min_group: int = MIN_GROUP,
    n_beats: int | None = None,
    beat: int = DIVISIONS,
) -> list[QNote]:
    """Groups similar bars of equal length and gives every bar of a group with at least
    `min_group` bars the group's majority pattern (hits at least half of its bars have).
    `n_beats`: number of beat intervals; nothing is added at or beyond it (the last bar may
    reach past the tracked beats). `beat`: a beat's length in DIVISIONS (COMPOUND_BEAT for
    hits on the compound grids)."""
    in_bar: dict[int, list[QNote]] = {k: [] for k in range(len(bars))}
    bar_of = {beat: k for k, bar in enumerate(bars) for beat in bar}
    outside = []
    for n in notes:
        (in_bar[bar_of[n.beat]] if n.beat in bar_of else outside).append(n)
    keys = [frozenset(_key(n, bars[k][0], beat) for n in in_bar[k]) for k in range(len(bars))]

    groups: list[list[int]] = []
    reps: list[frozenset] = []

    def majority(members: list[int]) -> frozenset:
        counts: dict = {}
        for k in members:
            for key in keys[k]:
                counts[key] = counts.get(key, 0) + 1
        return frozenset(key for key, c in counts.items() if 2 * c >= len(members))

    for _ in range(2):  # assign, then reassign against the settled patterns
        assigned: list[list[int]] = [[] for _ in reps]
        for k in range(len(bars)):
            if not keys[k]:
                continue
            best, score = None, similarity
            for g, rep in enumerate(reps):
                same_length = len(bars[groups[g][0]]) == len(bars[k]) if groups[g] else True
                s = _similarity(keys[k], rep)
                if same_length and s >= score:
                    best, score = g, s
            if best is None:
                reps.append(keys[k])
                groups.append([k])
                assigned.append([k])
            else:
                assigned[best].append(k)
        groups = [g for g in assigned if g]
        reps = [majority(g) for g in groups]

    out = list(outside)
    for g, rep in zip(groups, reps, strict=True):
        velocity: dict[tuple[int, int, int], list[int]] = {}
        weak: dict[tuple[int, int, int], list[bool]] = {}
        for other in g:
            for n in in_bar[other]:
                velocity.setdefault(_key(n, bars[other][0], beat), []).append(n.velocity)
                weak.setdefault(_key(n, bars[other][0], beat), []).append(n.weak)
        slots_of: dict[int, set[int]] = {}
        for i, slot, _ in rep:
            slots_of.setdefault(i, set()).add(slot)
        grids = {i: _beat_grid(slots, beat) for i, slots in slots_of.items()}
        for k in g:
            if len(g) < min_group:
                out.extend(in_bar[k])
                continue
            start = bars[k][0]
            own = {_key(n, start, beat): n.weak for n in in_bar[k]}
            # a beat whose majority mixes sixteenths and triplets keeps the bar's own hits
            out.extend(n for n in in_bar[k] if grids.get(n.beat - start, 4) is None)
            for i, slot, pitch in sorted(rep):
                if (grid := grids[i]) is None or (n_beats is not None and start + i >= n_beats):
                    continue
                vels = sorted(velocity[(i, slot, pitch)])
                unit = beat // grid
                # the bar's own hit says how sure it is; a note the pattern adds, the group's
                shared = weak[(i, slot, pitch)]
                doubt = own.get((i, slot, pitch), 2 * sum(shared) > len(shared))
                position = (slot // unit, grid)
                out.append(QNote(start + i, position, pitch, vels[len(vels) // 2], doubt))
    out.extend(n for k in range(len(bars)) if not keys[k] for n in in_bar[k])
    return sorted(out)


@dataclass(frozen=True)
class BarTime:
    """One bar of the song in played order: when it sounds, and the number of the written bar
    it is engraved as (several song bars share one inside repeat signs; the bars of a
    multi-measure rest share its first bar; a pickup bar is number 0)."""

    start: float  # seconds
    end: float
    written: int


@dataclass(frozen=True)
class Engraving:
    musicxml: str
    bars: list[BarTime]
    tempo: int  # beats per minute, as written (quarter notes, or dotted quarters: `dotted`)
    meter: tuple[int, int]  # time signature, as written
    notes: int = 0  # the notes written; none: the sheet is empty (SPEC.md "empty-sheet")
    dotted: bool = False  # compound time: the written beat is a dotted quarter
    beats_per_bar: int = 4  # of the grid that was given (the reader's corrections count on it)
    # The same MusicXML with an id "uncertain-n" on every uncertain note, for the screen; None
    # when no note is uncertain. `uncertain`: how many notes it marks.
    marked: str | None = None
    uncertain: int = 0


def _credits(title: str, artist: str) -> str:
    """What the first printed page shows: the title centred, the artist on the right. Verovio
    engraves credits, not the composer of the metadata (the PDF lacked the band, 2026-11-15)."""
    out = (
        '<credit page="1"><credit-type>title</credit-type>'
        f'<credit-words justify="center" valign="top" font-size="20">{escape(title)}</credit-words>'
        "</credit>"
    )
    if artist:
        out += (
            '<credit page="1"><credit-type>composer</credit-type>'
            f'<credit-words justify="right" valign="bottom">{escape(artist)}</credit-words>'
            "</credit>"
        )
    return out


def to_musicxml(
    notes: list[tuple[float, int, int]],
    beats: list[float],
    downbeats: list[float],
    **options,
) -> str:
    """MusicXML (partwise 4.0) with one percussion staff; see engrave."""
    return engrave(notes, beats, downbeats, **options).musicxml


def _beat_time(b: np.ndarray, i: int) -> float:
    """Time of beat `i`; past the last beat the bar runs on at the average beat."""
    if i < len(b):
        return float(b[i])
    step = float(b[-1] - b[0]) / (len(b) - 1) if len(b) > 1 else 0.5
    return float(b[-1]) + (i - (len(b) - 1)) * step


def _tempo(b: np.ndarray) -> float:
    """Beats per minute at the level the song is mostly counted at (SPEC.md "The tempo mark"):
    the average beat without the parts tracked at half or double tempo and without gaps. The
    median is one of the intervals, the shorter of the middle two: their mean can be near none.
    The others are taken off the whole, so steady beats give exactly their average."""
    if len(b) < 2:
        return 120.0
    intervals = np.diff(b)
    median = np.sort(intervals)[(len(intervals) - 1) // 2]
    others = intervals[np.abs(intervals - median) > SAME_TEMPO * median]
    return 60.0 * (len(intervals) - len(others)) / float(b[-1] - b[0] - others.sum())


def _counted_in_eighths(beats: list[float], layout: BarLayout) -> bool:
    """Six fast beats to a bar: the tracker counts the eighths of a 6/8 bar. Fast by the
    median beat: where the tracker lost the beat for a while, the average says too little."""
    if layout.num != EIGHTH_BEATS_PER_BAR or len(beats) < 4:
        return False
    return 60.0 / float(np.median(np.diff(beats))) >= EIGHTH_BEAT_TEMPO


def _dotted_grid(beats: list[float], layout: BarLayout) -> tuple[list[float], list[float]]:
    """The grid of a song counted in eighths, by dotted quarters: every third beat, counted
    from the first "one" (one beat is added before the song or after it where that would drop
    a beat, so no hit falls off the grid), and the bar lines of the layout as downbeats."""
    b = list(beats)
    start = layout.first % 3
    kept = b[start::3]
    if start:
        kept.insert(0, kept[0] - (kept[1] - kept[0]))
    if (len(b) - 1 - start) % 3:
        kept.append(kept[-1] + (kept[-1] - kept[-2]))
    lines = [b[bar[0]] for bar in layout.bars if layout.first <= bar[0] < len(b)]
    return kept, lines


@dataclass(frozen=True)
class _Plan:
    """What `engrave` decides before it writes anything: the notes on their grid, the bars, and
    whether the song is written in compound time (SPEC.md "Compound time")."""

    q: list[QNote]
    layout: BarLayout
    beats: list[float]  # the grid the notes sit on: the dotted quarters of a 6/8 song counted fast
    compound: bool
    beats_per_bar: int  # of the beats as the tracker gave them, before any regrouping


def _plan(
    notes: list[tuple[float, int, int]],
    beats: list[float],
    downbeats: list[float],
    min_velocity: int,
    divided_in: int | None,
    uncertain: Collection[tuple[float, int]],
) -> _Plan:
    q = quantize(notes, beats, min_velocity, uncertain=uncertain)
    layout = bar_layout(beats, downbeats)
    beats_per_bar = layout.num
    compound = divided_in == 3 or (divided_in is None and divided_in_three(q))
    if divided_in is None and not compound and _counted_in_eighths(beats, layout):
        beats, downbeats = _dotted_grid(beats, layout)
        layout, compound = bar_layout(beats, downbeats), True
    if compound:
        q = quantize(notes, beats, min_velocity, COMPOUND_GRIDS, uncertain)
    return _Plan(q, layout, beats, compound, beats_per_bar)


def _time_xml(length: int, den: int, *, compound: bool) -> str:
    over = (3 * length, 8) if compound else (length, den)
    return f"<time><beats>{over[0]}</beats><beat-type>{over[1]}</beat-type></time>"


def _rest_runs(
    bars: list[list[int]], by_voice: dict[tuple[int, int], list[QNote]], *, pickup: bool
) -> tuple[list[bool], dict[int, int]]:
    """Readability: an empty bar is one whole-bar rest, a run of them one multi-measure rest.
    Returns which bars are empty and, for the first bar of each run, how long the run is."""
    empty = [
        not (m == 0 and pickup) and not any((v, i) in by_voice for v in (1, 2) for i in bar)
        for m, bar in enumerate(bars)
    ]
    # Bar 1 stays a rest of its own: the tempo mark stands over it, and a multi-measure rest's
    # count over the same bar ran into the mark ("= 9722", owner 2026-11-19)
    multi_rest: dict[int, int] = {}
    m = 1 if empty and empty[0] else 0
    while m < len(bars):
        run = 0
        while m + run < len(bars) and empty[m + run] and len(bars[m + run]) == len(bars[m]):
            run += 1  # a rest never runs across a change of the bar length
        if run >= 2:
            multi_rest[m] = run
        m += max(run, 1)
    return empty, multi_rest


@dataclass(frozen=True)
class _Style:
    """What the measures are written with, apart from the notes themselves."""

    gould: bool
    compound: bool
    beat: int  # divisions of a beat
    num: int
    den: int
    tempo: int
    sounding: int  # the tempo in quarter notes per minute
    ghost_velocity: int


def _measure_attributes(m: int, bar: list[int], written_length: int, style: _Style) -> str:
    """The first bar's clef, key and time; a time signature where the bar length changes."""
    if m == 0:
        return (
            f"<divisions>{DIVISIONS}</divisions><key><fifths>0</fifths></key>"
            f"{_time_xml(style.num, style.den, compound=style.compound)}"
            "<clef><sign>percussion</sign><line>2</line></clef>"
        )
    if len(bar) != written_length:  # a bar of another length, or the usual one again
        return _time_xml(len(bar), style.den, compound=style.compound)
    return ""


def _tempo_mark(style: _Style) -> str:
    return (
        '<direction placement="above"><direction-type><metronome>'
        f"<beat-unit>quarter</beat-unit>{'<beat-unit-dot/>' if style.compound else ''}"
        f"<per-minute>{style.tempo}</per-minute>"
        f'</metronome></direction-type><sound tempo="{style.sounding}"/></direction>'
    )


def _measures(
    bars: list[list[int]],
    pickup: int,
    by_voice: dict[tuple[int, int], list[QNote]],
    empty: list[bool],
    multi_rest: dict[int, int],
    style: _Style,
) -> tuple[list[_Measure], list[tuple[bool, ...]]]:
    """Each song bar as XML, and per bar whether its n-th note or rest is uncertain."""

    def into_rest(voice: int) -> Callable[[int], bool]:
        """Whether the voice starts the beat after `i` with a rest (or the song ends)."""
        return lambda i: not any(h.position[0] == 0 for h in by_voice.get((voice, i + 1), []))

    rings = {v: into_rest(v) if style.gould else None for v in (1, 2)}
    measures = []
    doubts: list[tuple[bool, ...]] = []
    written_length = style.num  # the bar length of the time signature in force
    for m, bar in enumerate(bars):
        implicit = m == 0 and pickup > 0
        body = []
        attributes = _measure_attributes(m, bar, written_length, style)
        if m > 0 and len(bar) != written_length:
            written_length = len(bar)
        if m in multi_rest:
            attributes += (
                f"<measure-style><multiple-rest>{multi_rest[m]}</multiple-rest></measure-style>"
            )
        if m == 0:  # before the attributes: Verovio dropped a tempo mark that followed the
            # attributes of a bar starting a multi-measure rest (MusicXML allows either order)
            body.append(_tempo_mark(style))
        if attributes:
            body.append(f"<attributes>{attributes}</attributes>")
        # half of a bar as one rest: of an even bar of quarters, of a 12/8 bar
        half = len(bar) == 4 if style.compound else style.den == 4 and len(bar) % 2 == 0
        merge = half and not implicit
        meta = "".join(body)
        body = []
        # after Gould a bar of drums alone is one part: no rest for the cymbals above it
        drums_alone = style.gould and not any((1, i) in by_voice for i in bar)
        drums_alone = drums_alone and any((2, i) in by_voice for i in bar)
        for voice in (2,) if drums_alone else (1, 2):
            hits = {i: by_voice[(voice, i)] for i in bar if (voice, i) in by_voice}
            if voice == 2 and not drums_alone:
                if not hits:
                    continue
                body.append(f"<backup><duration>{len(bar) * style.beat}</duration></backup>")
            if not hits and not implicit:
                body.append(_measure_rest_xml(len(bar) * style.beat, voice))
                continue
            body.extend(
                _voice_xml(bar, hits, voice, style.ghost_velocity, merge, style.beat, rings[voice])
            )
        content = "".join(body)
        doubts.append(tuple(p.startswith(_WEAK) for p in _NOTE_START.split(content)[1:]))
        measures.append(_Measure(implicit, empty[m], meta, content.replace(_WEAK, "")))
    return measures, doubts


def _written_bars(
    measures: list[_Measure],
    doubts: list[tuple[bool, ...]],
    *,
    repeats: bool,
    gould: bool,
    pickup: bool,
) -> tuple[list[str], list[tuple[bool, ...]], list[int]]:
    """The measures as written, with repeat signs where `repeats` finds runs of equal bars:
    their XML, per written bar whether its n-th note or rest is uncertain, and per song bar the
    number of its written bar."""
    blocks = _repeat_blocks(measures) if repeats else [(k, 1, 1) for k in range(len(measures))]
    out = []
    marks: list[tuple[bool, ...]] = []  # per written bar, as `doubts`

    def mostly(passes: Iterable[int]) -> tuple[bool, ...]:
        played = [doubts[p] for p in passes]
        return tuple(2 * sum(column) > len(played) for column in zip(*played, strict=True))

    number = 0 if pickup else 1
    written = [0] * len(measures)  # song bar → number of its written bar
    stop = ""  # ends a run of bar-repeat signs, in the bar after it
    for start, length, times in blocks:
        if gould and length == 1 and times > 1:  # Gould 232, 282: the bar, then its signs
            ms = measures[start]
            for t in range(times):
                written[start + t] = number
                sign = _REPEAT_START if t == 1 else ""
                meta = ms.meta if t == 0 else ""
                out.append(f'<measure number="{number}">{stop}{meta}{sign}{ms.content}</measure>')
                # the bars under a sign are not drawn: the bar written out stands for all
                marks.append(
                    mostly(range(start, start + times)) if t == 0 else (False,) * len(doubts[start])
                )
                stop = ""
                number += 1
            stop = _REPEAT_STOP
            continue
        for t in range(times):
            for j in range(length):
                written[start + t * length + j] = number + j
        for k in range(start, start + length):
            ms = measures[k]
            left = right = words = ""
            if times > 1 and k == start:
                left = '<barline location="left"><repeat direction="forward"/></barline>'
            if times > 1 and k == start + length - 1:
                right = (
                    '<barline location="right"><bar-style>light-heavy</bar-style>'
                    f'<repeat direction="backward" times="{times}"/></barline>'
                )
                if times > 2:
                    words = (
                        '<direction placement="above"><direction-type>'
                        f"<words>{times}×</words></direction-type></direction>"
                    )
            flag = ' implicit="yes"' if ms.implicit else ""
            out.append(
                f'<measure number="{number}"{flag}>{left}{stop}{ms.meta}{words}{ms.content}{right}'
                "</measure>"
            )
            marks.append(mostly(k + t * length for t in range(times)))
            stop = ""
            number += 1
    return out, marks, written


def _score_xml(title: str, artist: str, used: list[int], body: list[str]) -> str:
    """The MusicXML document around the written measures, one percussion part."""
    instruments = "".join(
        f'<score-instrument id="P1-I{p}"><instrument-name>GM {p}</instrument-name>'
        "</score-instrument>"
        for p in used
    ) + "".join(
        f'<midi-instrument id="P1-I{p}"><midi-channel>10</midi-channel>'
        f"<midi-unpitched>{p + 1}</midi-unpitched></midi-instrument>"
        for p in used
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
        '"http://www.musicxml.org/dtds/partwise.dtd">\n'
        '<score-partwise version="4.0">'
        f"<work><work-title>{escape(title)}</work-title></work>"
        + (
            f'<identification><creator type="composer">{escape(artist)}</creator></identification>'
            if artist
            else ""
        )
        + _credits(title, artist)
        + '<part-list><score-part id="P1"><part-name>Drumset</part-name>'
        f"{instruments}</score-part></part-list>"
        f'<part id="P1">{"".join(body)}</part></score-partwise>\n'
    )


def _with_uncertain_ids(out: list[str], marks: list[tuple[bool, ...]]) -> tuple[list[str], int]:
    """The written bars with an id on each uncertain note, and how many there are."""
    names = count(1)

    def named(measure: str, flags: tuple[bool, ...]) -> str:
        """The written bar with an id on its uncertain notes."""
        first, *rest = measure.split("<note>")
        opened = (f'<note id="uncertain-{next(names)}">' if flag else "<note>" for flag in flags)
        return first + "".join(a + b for a, b in zip(opened, rest, strict=True))

    marked = [named(measure, flags) for measure, flags in zip(out, marks, strict=True)]
    return marked, next(names) - 1


def engrave(
    notes: list[tuple[float, int, int]],
    beats: list[float],
    downbeats: list[float],
    *,
    title: str = "",
    artist: str = "",
    min_velocity: int = 0,
    ghost_velocity: int = 0,
    simplify_bars: bool = False,
    repeats: bool = False,
    divided_in: int | None = None,
    style: str = "compact",
    uncertain: Collection[tuple[float, int]] = (),
) -> Engraving:
    """MusicXML (partwise 4.0) with one percussion staff, and the bar map (BarTime per song
    bar). Bars start at the downbeats; beats before the first downbeat form a pickup bar. For
    readability, `simplify_bars` gives similar bars their common pattern (see simplify) and
    `repeats` writes runs of equal bars or phrases once, between repeat signs. A song whose
    beats divide in three, or that is counted in fast eighths, six to a bar, is written in
    compound time (SPEC.md "Compound time"); `divided_in` (2 or 3) is the reader's word on
    what a beat divides in, instead of the detection. `style`: "compact", Stickler's own way of
    writing drums, or "gould" for the book's (SPEC.md "Notation after Gould": stems, bar-repeat
    signs, open hi-hat, l.v. ties, the rests of a bar of six quarters). `uncertain`: (time,
    pitch) of the hits the model was not sure of; `marked` is the sheet with their notes named.
    A note that stands for several hits (repeat signs) is uncertain when more than half are.

    In stages: the grid (`_plan`), the bars' rests, the measures, the repeat signs, the document."""
    if style not in STYLES:
        raise ValueError(f"style must be one of {STYLES}, not {style!r}")
    if divided_in not in DIVISIONS_IN:
        raise ValueError(f"divided_in must be one of {DIVISIONS_IN}, not {divided_in!r}")
    plan = _plan(notes, beats, downbeats, min_velocity, divided_in, uncertain)
    q, layout, beats, compound = plan.q, plan.layout, plan.beats, plan.compound
    beat = COMPOUND_BEAT if compound else DIVISIONS
    bars, pickup = layout.bars, layout.pickup
    b = np.asarray(beats, dtype=float)
    if simplify_bars:
        q = simplify(q, bars, n_beats=len(beats) - 1, beat=beat)
    by_voice: dict[tuple[int, int], list[QNote]] = {}
    for n in q:
        by_voice.setdefault((voice_of(n.pitch, style), n.beat), []).append(n)
    tempo = round(_tempo(b))
    wording = _Style(
        gould=style == "gould",
        compound=compound,
        beat=beat,
        num=layout.num,
        den=layout.den,
        tempo=tempo,
        sounding=round(1.5 * _tempo(b)) if compound else tempo,
        ghost_velocity=ghost_velocity,
    )
    empty, multi_rest = _rest_runs(bars, by_voice, pickup=pickup > 0)
    measures, doubts = _measures(bars, pickup, by_voice, empty, multi_rest, wording)
    out, marks, written = _written_bars(
        measures, doubts, repeats=repeats, gould=wording.gould, pickup=pickup > 0
    )
    for k, run in multi_rest.items():  # empty bars are never inside repeat signs
        for r in range(k + 1, k + run):
            written[r] = written[k]
    bar_map = [
        BarTime(_beat_time(b, bar[0]), _beat_time(b, bar[-1] + 1), written[m])
        for m, bar in enumerate(bars)
    ]
    used = sorted({n.pitch for n in q})
    marked, uncertain_notes = _with_uncertain_ids(out, marks)
    meter = (3 * layout.num, 8) if compound else (layout.num, layout.den)
    return Engraving(
        _score_xml(title, artist, used, out),
        bar_map,
        tempo,
        meter,
        len(q),
        compound,
        plan.beats_per_bar,
        _score_xml(title, artist, used, marked) if uncertain_notes else None,
        uncertain_notes,
    )


# --- Legend (module `legend`): which staff positions a sheet uses, and a score that names them -


def _height(staff: Staff) -> int:
    return staff.octave * 7 + "CDEFGAB".index(staff.step)


def legend_positions(musicxml: str) -> list[Staff]:
    """The staff positions a sheet uses (one per distinct `Staff`: pitches written alike are one
    position), from the top of the staff down; at one height STAFF's order decides, `OTHER`
    last. Read from the sheet's instruments, so it is what remains after quantizing and
    simplifying, not the raw hits."""
    pitches = [int(p) for p in re.findall(r"<instrument-name>GM (\d+)</instrument-name>", musicxml)]
    used = {STAFF.get(p, OTHER) for p in pitches}
    order = list(dict.fromkeys([*STAFF.values(), OTHER]))
    return sorted(used, key=lambda s: (-_height(s), order.index(s)))


def legend_musicxml(
    positions: list[Staff], labels: list[str], open_hat_marked: bool = False
) -> str:
    """One measure with each position's notehead in its place, stemless, its label below as a
    lyric, and the time signature hidden; engraved like the sheet, it is the legend.
    `open_hat_marked`: the sheet writes an open hi-hat as a cross with "o" (after Gould), so
    the legend does too."""
    if len(labels) != len(positions):
        raise ValueError(f"{len(positions)} positions need as many names, got {len(labels)}")
    open_hat = STAFF[_OPEN_HI_HAT]

    def note(s: Staff, label: str) -> str:
        marked = open_hat_marked and s == open_hat
        return (
            "<note>"
            f"<unpitched><display-step>{s.step}</display-step>"
            f"<display-octave>{s.octave}</display-octave></unpitched>"
            f"<duration>{DIVISIONS}</duration><voice>1</voice><type>quarter</type>"
            f"<stem>none</stem><notehead>{'x' if marked else s.notehead}</notehead>"
            + ("<notations><technical><open-string/></technical></notations>" if marked else "")
            + f'<lyric number="1"><syllabic>single</syllabic><text>{escape(label)}</text></lyric>'
            "</note>"
        )

    notes = "".join(note(s, label) for s, label in zip(positions, labels, strict=True))
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
        '"http://www.musicxml.org/dtds/partwise.dtd">\n'
        '<score-partwise version="4.0">'
        '<part-list><score-part id="P1"><part-name print-object="no">Legend</part-name>'
        "</score-part></part-list>"
        '<part id="P1"><measure number="1"><attributes>'
        f"<divisions>{DIVISIONS}</divisions><key><fifths>0</fifths></key>"
        f'<time print-object="no"><beats>{max(1, len(positions))}</beats>'
        "<beat-type>4</beat-type></time>"
        "<clef><sign>percussion</sign><line>2</line></clef></attributes>"
        f"{notes}</measure></part></score-partwise>\n"
    )
