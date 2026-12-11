"""Piano notation (SPEC.md, module `piano-notation`): the piano's notes as a grand staff, after
docs/notation/piano-rules.md.

- The grid is the drums' (notation.py): per beat sixteenths, or eighth triplets where they fit
  clearly better; in compound time three or six to the dotted quarter. A note's onset and its end
  are placed on it, in divisions (DIVISIONS to the quarter).
- The hands: each moment's notes are split so that both hands stay near where they have been
  playing and within a hand's reach (the piano spike's rule). A hand's place is the median of its
  last 12 notes, so one stray note does not move it. Measured on the exact mixes (2026-12-06,
  `scripts/piano_notation_check.py`): 98.3 % and 99.0 % of the correctly detected notes on the
  right staff; the spike's running mean gave 97.1 % and 99.5 %. No note is dropped: a rule that
  dropped a short lone note far outside the hands took only correct notes there.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from html import escape
from statistics import median

import numpy as np

from stickler import notation, spelling
from stickler.beat_level import one_level
from stickler.piano import Note

DIVISIONS = notation.DIVISIONS  # per quarter note
REACH = 14  # semitones one hand plays at once (a ninth)
LEFT_START, RIGHT_START = 48, 72  # where the hands are before the first note (C3, C5)
RECENT = 12  # a hand's place: the median of its last RECENT notes
# the spike's costs: a hand stretched beyond its reach, a note on the other hand's side of the
# keyboard (the left hand from E4 up, the right below G3)
OVER_REACH, WRONG_SIDE = 40, 6
LEFT_TOP, RIGHT_BOTTOM = 64, 55


# Gaps in the beats: Beat This! sometimes misses beats where the band is quiet and the piano
# plays on (What I've Done, 179.6 s: five beats in one). An interval this close to a whole
# multiple of the beats around it is divided into that many beats; a slower stretch (a rubato
# intro, 1.6 beats) is no gap.
AROUND = 8  # intervals on each side that say how long a beat is there
GAP_TOLERANCE = 0.25  # how far from a whole multiple an interval may be


@dataclass(frozen=True)
class Placed:
    start: int  # divisions from the first beat
    end: int
    pitch: int
    velocity: int
    index: int  # the note's index in the transcription


@dataclass(frozen=True)
class Hands:
    right: list[Placed] = field(default_factory=list)
    left: list[Placed] = field(default_factory=list)


def fill_gaps(beats: Sequence[float]) -> list[float]:
    """The beats with evenly spaced ones put into each gap (see AROUND)."""
    intervals = np.diff(np.asarray(beats, dtype=float))
    filled = list(beats[:1])
    for i, length in enumerate(intervals):
        around = np.concatenate(
            (intervals[max(i - AROUND, 0) : i], intervals[i + 1 : i + 1 + AROUND])
        )
        count = 1
        if len(around) >= 3:
            ratio = length / float(np.median(around))
            if round(ratio) >= 2 and abs(ratio - round(ratio)) <= GAP_TOLERANCE:
                count = round(ratio)
        filled += [beats[i] + length * k / count for k in range(1, count)]
        filled.append(beats[i + 1])
    return filled


def _positions(beats: Sequence[float], grids: tuple[int, int]):
    """A time → its fractional beat index on the grid (None outside it), and the beat count."""
    b = np.asarray(beats, dtype=float)
    n_beats = len(b) - 1

    def position(t: float) -> float | None:
        i = int(np.searchsorted(b, t, side="right")) - 1
        if i == -1 and n_beats > 0 and b[0] - t <= (b[1] - b[0]) / (2 * grids[0]):
            return 0.0  # a hair before the first beat
        if not 0 <= i < n_beats:
            return None
        return i + (t - b[i]) / (b[i + 1] - b[i])

    return position, n_beats


def place(
    notes: Sequence[Note],
    beats: Sequence[float],
    *,
    beat: int = DIVISIONS,
    grids: tuple[int, int] = notation.GRIDS,
) -> list[Placed]:
    """The notes on the beat grid, by start and pitch. `beat`: a beat's length in divisions
    (DIVISIONS, or notation.COMPOUND_BEAT with notation.COMPOUND_GRIDS). A note that starts
    outside the grid is left out; one that rings past the last beat ends there; one key struck
    twice on one slot is one note, as long and as loud as the longer and the louder."""
    position, n_beats = _positions(beats, grids)
    if n_beats < 1:
        return []
    onsets = [(i, position(n.onset)) for i, n in enumerate(notes)]
    fractions: dict[int, list[float]] = {}
    for _, p in onsets:
        if p is not None:
            fractions.setdefault(int(p), []).append(p - int(p))
    grid = {i: notation._grid(fs, grids) for i, fs in fractions.items()}
    best: dict[tuple[int, int], Placed] = {}
    for index, p in onsets:
        if p is None:
            continue
        i, g = int(p), grid[int(p)]
        slot = round((p - i) * g)
        if slot == g:  # just before the next beat
            i, slot = i + 1, 0
            if i >= n_beats:
                continue
        start = i * beat + slot * beat // g
        end = _end(position(notes[index].offset), n_beats, beat, grid, grids[0])
        n = notes[index]
        placed = Placed(start, max(end, start + beat // g), n.pitch, n.velocity, index)
        old = best.get((start, n.pitch))
        if old is not None:
            louder = old if old.velocity >= placed.velocity else placed
            placed = Placed(start, max(old.end, placed.end), n.pitch, louder.velocity, louder.index)
        best[(start, n.pitch)] = placed
    return sorted(best.values(), key=lambda p: (p.start, p.pitch))


def _end(e: float | None, n_beats: int, beat: int, grid: dict[int, int], usual: int) -> int:
    if e is None or e >= n_beats:
        return n_beats * beat
    i = int(e)
    g = grid.get(i, usual)
    return i * beat + round((e - i) * g) * beat // g


def _cost(low: list[int], high: list[int], left: float, right: float) -> float:
    cost = sum(abs(p - left) for p in low) + sum(abs(p - right) for p in high)
    cost += OVER_REACH * sum(bool(h) and h[-1] - h[0] > REACH for h in (low, high))
    return cost + WRONG_SIDE * (
        sum(p >= LEFT_TOP for p in low) + sum(p < RIGHT_BOTTOM for p in high)
    )


def place_of(played: list[int], before: int) -> float:
    """Where a hand is: the median of its last RECENT notes, `before` the first one."""
    return median(played[-RECENT:]) if played else before


def split_hands(placed: Sequence[Placed]) -> Hands:
    """Each moment's notes go to the left and the right hand (see the module's docstring)."""
    hands = Hands()
    played: dict[str, list[int]] = {"left": [], "right": []}
    groups: dict[int, list[Placed]] = {}
    for p in placed:
        groups.setdefault(p.start, []).append(p)
    for start in sorted(groups):
        group = sorted(groups[start], key=lambda p: p.pitch)
        left = place_of(played["left"], LEFT_START)
        right = place_of(played["right"], RIGHT_START)
        pitches = [p.pitch for p in group]
        split = min(
            range(len(group) + 1),
            key=lambda k: _cost(pitches[:k], pitches[k:], left, right),
        )
        hands.left.extend(group[:split])
        hands.right.extend(group[split:])
        played["left"] += pitches[:split]
        played["right"] += pitches[split:]
    return hands


# --- voices, written lengths, values, ties and rests ---
# After docs/notation/piano-rules.md (Gould's pages in brackets). A hand has one voice, or two
# where a note is held under (or over) moving ones; each voice is a row of chords that do not
# overlap; each chord is written in values that leave the beats visible.

HELD_UNDER = 2  # notes a hand strikes while a note is held, that make it a voice of its own


@dataclass(frozen=True)
class Chord:
    start: int  # divisions
    end: int
    pitches: tuple[int, ...]


@dataclass(frozen=True)
class Written:
    start: int  # divisions
    length: int  # a value that exists (notation._TYPES, or a triplet's 4 and 8)
    pitches: tuple[int, ...]  # none: a rest
    tied: bool = False  # tied to the next item, the same pitches
    triplet: bool = False
    measure: bool = False  # a whole-bar rest
    onset: int = -1  # where its chord starts (a tied note's spelling is its chord's)


def voices(notes: Sequence[Placed], *, beat: int = DIVISIONS) -> tuple[list[Placed], list[Placed]]:
    """One hand's notes as an upper and a lower voice (stems up and down; 47, 52). A note held
    for at least a beat while the hand strikes at least HELD_UNDER other moments is a voice of
    its own: the lower one if it lies below the notes struck meanwhile, else the upper one, and
    those notes go to the other voice. Without such a note the hand has one voice, the upper."""
    lower: set[int] = set()
    moved: set[int] = set()  # struck under a held upper note
    for n in notes:
        during = [m for m in notes if n.start < m.start < n.end]
        if n.end - n.start < beat or len({m.start for m in during}) < HELD_UNDER:
            continue
        if n.pitch <= sum(m.pitch for m in during) / len(during):
            lower.add(n.index)
        else:  # the moving line, from the shorter notes struck with the held one
            moved.update(m.index for m in notes if n.start <= m.start < n.end and m.end < n.end)
    lower |= moved - lower
    return [n for n in notes if n.index not in lower], [n for n in notes if n.index in lower]


def _beat_end(position: int, beat: int) -> int:
    return (position // beat + 1) * beat


def chords(notes: Sequence[Placed], bars: Sequence[tuple[int, int]], *, beat: int = DIVISIONS):
    """One voice's notes as chords with written lengths (337): a chord sounds as long as most
    of its notes; it lasts until the next one if it sounds for at least half that time (the
    pedal holds it), else as long as it sounds and at least to the end of its beat; never
    over the next chord, nor into the next bar unless it sounds half a beat into it, nor past
    the end of the next bar."""
    starts = sorted({n.start for n in notes})
    out = []
    for k, start in enumerate(starts):
        group = [n for n in notes if n.start == start]
        ends = Counter(n.end for n in group)
        end = max(ends, key=lambda e: (ends[e], e))
        nxt = starts[k + 1] if k + 1 < len(starts) else None
        sounding = end - start
        if nxt is not None and 2 * sounding >= nxt - start:
            end = nxt
        else:
            end = max(end, _beat_end(start, beat))
            if nxt is not None:
                end = min(end, nxt)
        bar = next((i for i, (a, b) in enumerate(bars) if a <= start < b), None)
        if bar is not None:
            bar_end = bars[bar][1]
            if end > bar_end and start + sounding < bar_end + beat // 2:
                end = bar_end
            limit = bars[bar + 1][1] if bar + 1 < len(bars) else bar_end
            end = min(end, limit)
        out.append(Chord(start, end, tuple(sorted({n.pitch for n in group}))))
    return out


def _in_beat(offset: int, length: int, beat: int, rest: bool) -> list[int]:
    """Values for a stretch inside one beat. A dotted rest only at the beat's start (162)."""
    if beat != DIVISIONS:
        return notation._values(length, beat)
    if rest and offset and length == 3 * beat // 4:
        return [beat // 4, beat // 2]
    return [length]


def _values(
    position: int, length: int, bar: tuple[int, int], beat: int, rest: bool
) -> list[tuple[int, int]]:
    """(start, value) pieces for a note or a rest of `length` at `position` in `bar`, so the
    beats stay visible (159–171)."""
    out = []
    bar_start, bar_end = bar
    bar_length = bar_end - bar_start
    simple = beat == DIVISIONS
    four = simple and bar_length == 4 * beat
    three = simple and bar_length == 3 * beat
    while length > 0:
        inside = position - bar_start
        offset, k = inside % beat, inside // beat
        room = bar_end - position
        if offset:
            if not rest and simple and offset == beat // 2 and length == beat and room >= beat:
                pieces = [beat] if not four or k in (0, 2) else [beat - offset]
            else:
                pieces = _in_beat(offset, min(length, beat - offset), beat, rest)
        elif inside == 0 and length >= bar_length and bar_length in notation._TYPES:
            pieces = [bar_length]
        elif not simple:
            whole = min(length, room) // beat * beat
            pieces = (
                [max(v for v in notation._TYPES if v <= whole and v % beat == 0)]
                if whole
                else _in_beat(0, length, beat, rest)
            )
        elif (
            length >= 2 * beat
            and room >= 2 * beat
            and _half_fits(k, length, beat, four, three, rest)
        ):
            pieces = [3 * beat if four and k == 0 and length >= 3 * beat and not rest else 2 * beat]
        elif (
            not rest and length == beat + beat // 2 and room >= length and (not four or k % 2 == 0)
        ):
            pieces = [length]
        else:
            pieces = [min(length, beat)]
        for piece in pieces:
            out.append((position, piece))
            position += piece
            length -= piece
    return out


def _half_fits(k: int, length: int, beat: int, four: bool, three: bool, rest: bool) -> bool:
    """Whether two beats from beat k may be one value: in 4/4 from the first or third beat,
    a note from the second only as quarter–half–quarter (171); in 3/4 a note, never a rest
    (161); in other bars from an odd-numbered beat."""
    if four:
        return k % 2 == 0 or (not rest and k == 1 and length == 2 * beat)
    if three:
        return not rest
    return k % 2 == 0


def written(
    voice: Sequence[Chord],
    bars: Sequence[tuple[int, int]],
    *,
    beat: int = DIVISIONS,
    fill_empty: bool = True,
) -> list[Written]:
    """A voice's chords as written notes and rests, bar by bar: ties across beats and bar lines,
    rests between the chords, a whole-bar rest for an empty bar (159–160) where `fill_empty`
    (the upper voice; a lower voice only rests in the bars where it plays, 311–313)."""
    out: list[Written] = []
    for bar in bars:
        bar_start, bar_end = bar
        pieces = [
            (max(c.start, bar_start), min(c.end, bar_end), c)
            for c in voice
            if c.start < bar_end and c.end > bar_start
        ]
        if not pieces:
            if fill_empty:
                out.append(Written(bar_start, bar_end - bar_start, (), measure=True))
            continue
        position = bar_start
        for start, end, chord in [*pieces, (bar_end, bar_end, None)]:
            if start > position:
                out += [
                    Written(p, v, (), triplet=_triplet(v, beat))
                    for p, v in _values(position, start - position, bar, beat, True)
                ]
            if chord is None:
                break
            values = _values(start, end - start, bar, beat, False)
            for i, (p, v) in enumerate(values):
                tied = i + 1 < len(values) or (end == bar_end and chord.end > bar_end)
                out.append(Written(p, v, chord.pitches, tied, _triplet(v, beat), onset=chord.start))
            position = end
    return out


def _triplet(length: int, beat: int) -> bool:
    return beat == DIVISIONS and length % 3 != 0


# --- the grand staff in MusicXML ---
# Durations in DIVISIONS to the quarter, as the drums' sheet. Voices 1 and 2 on the upper staff,
# 5 and 6 on the lower (MuseScore's numbering). Beams and accidentals are written out: Verovio,
# which draws the sheet in the apps, does neither by itself.

PEDAL_SHARE = 0.5  # the pedal down for more of the song than this: "con Ped." (Gould 332–336)
SHARPS, FLATS = "FCGDAEB", "BEADGCF"  # the order of a key signature's signs
ACCIDENTALS = {-2: "flat-flat", -1: "flat", 0: "natural", 1: "sharp", 2: "double-sharp"}
VOICES = {1: (1, 2), 2: (5, 6)}  # staff → its upper and lower voice


def _key_alter(key: spelling.Key) -> dict[str, int]:
    """Each step's alter in the key signature."""
    if key.fifths >= 0:
        return {step: 1 for step in SHARPS[: key.fifths]}
    return {step: -1 for step in FLATS[: -key.fifths]}


def _accidentals(
    staff: list[tuple[Written, int, spelling.Spelling, bool]],
    spans: Sequence[tuple[int, int]],
    key: dict[str, int],
) -> set[tuple[int, int]]:
    """(item id, pitch) of the notes that show their accidental: a sign holds to the end of the
    bar for its step and octave on its staff, for every voice there; a tied note carries it
    without a sign of its own; the first such note of the next bar is reminded (78–83)."""
    shown: set[tuple[int, int]] = set()
    changed: set[tuple[str, int]] = set()  # altered from the key in the bar before
    for start, end in spans:
        state: dict[tuple[str, int], int] = {}
        reminded: set[tuple[str, int]] = set()
        for item, pitch, name, continued in sorted(
            (x for x in staff if start <= x[0].start < end), key=lambda x: x[0].start
        ):
            place = (name.step, name.octave)
            default = key.get(name.step, 0)
            current = state.get(place, default)
            if continued:
                continue
            courtesy = place in changed and place not in reminded and name.alter == default
            if name.alter != current or (courtesy and place not in state):
                shown.add((id(item), pitch))
            state[place] = name.alter
            reminded.add(place)
        changed = {place for place, alter in state.items() if alter != key.get(place[0], 0)}
    return shown


def _beat_groups(items: list[Written], beat: int) -> dict[int, tuple[str | None, str | None]]:
    """id(item) → (beam, tuplet) inside each beat: flagged notes in a row share a beam (rests
    break it), a beat's triplets get one bracket (153–164, 199–200)."""
    out: dict[int, tuple[str | None, str | None]] = {}
    by_beat: dict[int, list[Written]] = {}
    for w in items:
        if w.start // beat == (w.start + w.length - 1) // beat and not w.measure:
            by_beat.setdefault(w.start // beat, []).append(w)
    for group in by_beat.values():
        flagged = [bool(w.pitches) and _flag(w) for w in group]
        beams = notation._beams(flagged)
        triplets = [w for w in group if w.triplet]
        for k, w in enumerate(group):
            tuplet = None
            if triplets and w is triplets[0]:
                tuplet = "start"
            elif triplets and w is triplets[-1]:
                tuplet = "stop"
            out[id(w)] = (beams[k], tuplet)
    return out


def _flag(w: Written) -> bool:
    kind = notation._TRIPLET_TYPES[w.length] if w.triplet else notation._TYPES[w.length][0]
    return kind in ("16th", "eighth")


def _type_xml(w: Written) -> str:
    if w.triplet:
        return (
            f"<type>{notation._TRIPLET_TYPES[w.length]}</type><time-modification>"
            "<actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>"
        )
    kind, dots = notation._TYPES[w.length]
    return f"<type>{kind}</type>" + "<dot/>" * dots


def _item_xml(
    w: Written,
    staff: int,
    voice: int,
    stem: str | None,
    names: dict[tuple[int, int], spelling.Spelling],
    accidentals: set[tuple[int, int]],
    groups: dict[int, tuple[str | None, str | None]],
    stopped: bool,
) -> str:
    """A rest, or a chord's notes. `stopped`: the item continues a tie from the one before."""
    beam, tuplet = groups.get(id(w), (None, None))
    if not w.pitches:
        rest = '<rest measure="yes"/>' if w.measure else "<rest/>"
        kind = "" if w.measure else _type_xml(w)
        notations = f'<notations><tuplet type="{tuplet}"/></notations>' if tuplet else ""
        return (
            f"<note>{rest}<duration>{w.length}</duration><voice>{voice}</voice>{kind}"
            f"<staff>{staff}</staff>{notations}</note>"
        )
    out = []
    for c, pitch in enumerate(w.pitches):
        name = names[(w.onset, pitch)]
        alter = f"<alter>{name.alter}</alter>" if name.alter else ""
        ties = ('<tie type="stop"/>' if stopped else "") + ('<tie type="start"/>' if w.tied else "")
        tied = ('<tied type="stop"/>' if stopped else "") + (
            '<tied type="start"/>' if w.tied else ""
        )
        sign = (
            f"<accidental>{ACCIDENTALS[name.alter]}</accidental>"
            if (id(w), pitch) in accidentals
            else ""
        )
        notations = tied + (f'<tuplet type="{tuplet}"/>' if tuplet and c == 0 else "")
        out.append(
            "<note>"
            + ("<chord/>" if c else "")
            + f"<pitch><step>{name.step}</step>{alter}<octave>{name.octave}</octave></pitch>"
            + f"<duration>{w.length}</duration>{ties}<voice>{voice}</voice>{_type_xml(w)}{sign}"
            + (f"<stem>{stem}</stem>" if stem else "")
            + f"<staff>{staff}</staff>"
            + (f'<beam number="1">{beam}</beam>' if beam and c == 0 else "")
            + (f"<notations>{notations}</notations>" if notations else "")
            + "</note>"
        )
    return "".join(out)


def _pedal_share(pedal: Sequence[tuple[float, float]], beats: Sequence[float]) -> float:
    if len(beats) < 2:
        return 0.0
    first, last = beats[0], beats[-1]
    down = sum(max(0.0, min(up, last) - max(start, first)) for start, up in pedal)
    return down / (last - first)


def _grid(
    notes: Sequence[Note],
    beats: list[float],
    downbeats: list[float],
    divided_in: int | None,
    in_three: bool | None = None,
):
    """The song's beats, bars and whether it is in compound time, as for the drums, the beats
    per bar as tracked, and the beats the tempo mark counts: the tracked ones, without those
    filled in, so that it is the drums' number. `in_three`: the drums' answer to whether the
    beats divide in three, instead of these notes'."""
    counted = beats
    beats = fill_gaps(beats)
    layout = notation.bar_layout(beats, downbeats)
    beats_per_bar = layout.num
    if in_three is None:
        q = notation.quantize([(n.onset, n.pitch, n.velocity) for n in notes], beats)
        in_three = notation.divided_in_three(q)
    compound = divided_in == 3 or (divided_in is None and in_three)
    if divided_in is None and not compound and notation._counted_in_eighths(beats, layout):
        beats, downbeats = notation._dotted_grid(beats, layout)
        layout, compound = notation.bar_layout(beats, downbeats), True
        counted = beats
    return beats, layout, compound, beats_per_bar, counted


def as_written(
    notes: Sequence[Note], beats: Sequence[float], downbeats: Sequence[float]
) -> list[tuple[float, float, int]]:
    """(onset, offset, pitch) in seconds of the notes where the sheet puts them: placed on its
    grid as engrave_piano does without `simplify_bars`, then read back off it, linear within a
    beat. Notes the grid has no place for are missing, as they are on the sheet."""
    if len(beats) < 2:
        return []
    beats, _, compound, _, _ = _grid(notes, *one_level(beats, downbeats), None)
    beat = notation.COMPOUND_BEAT if compound else DIVISIONS
    grids = notation.COMPOUND_GRIDS if compound else notation.GRIDS
    index = np.arange(len(beats)) * beat

    def seconds(position: int) -> float:
        return float(np.interp(position, index, beats))

    placed = place(notes, beats, beat=beat, grids=grids)
    return [(seconds(p.start), seconds(p.end), p.pitch) for p in placed]


Staves = dict[int, tuple[list[Written], list[Written]]]


def _staves(placed: list[Placed], spans: list[tuple[int, int]], beat: int) -> Staves:
    """Each hand's two voices as written items: staff 1 the right hand, staff 2 the left."""
    hands = split_hands(placed)
    staves: Staves = {}
    for staff, hand in ((1, hands.right), (2, hands.left)):
        upper, lower = voices(hand, beat=beat)
        staves[staff] = (
            written(chords(upper, spans, beat=beat), spans, beat=beat),
            written(chords(lower, spans, beat=beat), spans, beat=beat, fill_empty=False),
        )
    return staves


@dataclass(frozen=True)
class _Marks:
    """What the items of the voices need on the page besides their notes: each pitch's name,
    where an accidental is shown, the beam groups and the notes a tie ends on."""

    names: dict[tuple[int, int], str]
    shown: set[tuple[int, int]]
    groups: dict[int, tuple[str | None, str | None]]
    stopped: set[int]


def _accidental_marks(
    staves: Staves,
    names: dict[tuple[int, int], str],
    spans: list[tuple[int, int]],
    key: spelling.Key,
    beat: int,
) -> tuple[set[tuple[int, int]], dict[int, tuple[str | None, str | None]], set[int]]:
    signs = _key_alter(key)
    shown: set[tuple[int, int]] = set()
    groups: dict[int, tuple[str | None, str | None]] = {}
    stopped: set[int] = set()
    for upper, lower in staves.values():
        entries = []
        for voice in (upper, lower):
            groups |= _beat_groups(voice, beat)
            for before, after in zip(voice, voice[1:], strict=False):
                if before.tied:
                    stopped.add(id(after))
            entries += [
                (w, p, names[(w.onset, p)], id(w) in stopped) for w in voice for p in w.pitches
            ]
        shown |= _accidentals(entries, spans, signs)
    return shown, groups, stopped


@dataclass(frozen=True)
class _Head:
    """What the first bar says about the whole piece."""

    key: spelling.Key
    compound: bool
    num: int
    den: int
    tempo: int
    sounding: int  # the tempo in quarter notes per minute
    pedal: bool  # "con Ped." under the first bar


def _piano_time_xml(length: int, head: _Head) -> str:
    over = (3 * length, 8) if head.compound else (length, head.den)
    return f"<time><beats>{over[0]}</beats><beat-type>{over[1]}</beat-type></time>"


def _piano_measures(
    layout: notation.BarLayout,
    spans: list[tuple[int, int]],
    staves: Staves,
    marks: _Marks,
    head: _Head,
) -> list[notation._Measure]:
    measures = []
    written_length = head.num
    for m, (bar, span) in enumerate(zip(layout.bars, spans, strict=True)):
        body = []
        attributes = ""
        if m == 0:
            body.append(
                '<direction placement="above"><direction-type><metronome>'
                f"<beat-unit>quarter</beat-unit>{'<beat-unit-dot/>' if head.compound else ''}"
                f"<per-minute>{head.tempo}</per-minute></metronome></direction-type>"
                f'<staff>1</staff><sound tempo="{head.sounding}"/></direction>'
            )
            attributes = (
                f"<divisions>{DIVISIONS}</divisions>"
                f"<key><fifths>{head.key.fifths}</fifths><mode>{head.key.mode}</mode></key>"
                f"{_piano_time_xml(head.num, head)}<staves>2</staves>"
                '<clef number="1"><sign>G</sign><line>2</line></clef>'
                '<clef number="2"><sign>F</sign><line>4</line></clef>'
            )
        elif len(bar) != written_length:
            written_length = len(bar)
            attributes = _piano_time_xml(len(bar), head)
        if attributes:
            body.insert(0, f"<attributes>{attributes}</attributes>")
        if m == 0 and head.pedal:
            body.append(
                '<direction placement="below"><direction-type><words>con Ped.</words>'
                "</direction-type><staff>2</staff></direction>"
            )
        parts = []
        empty = True
        for staff, (upper, lower) in staves.items():
            here = [[w for w in v if span[0] <= w.start < span[1]] for v in (upper, lower)]
            empty = empty and not any(w.pitches for v in here for w in v)
            for v, items in enumerate(here):
                if not items:
                    continue
                stem = ("up", "down")[v] if here[1] else None
                parts.append(
                    "".join(
                        _item_xml(
                            w,
                            staff,
                            VOICES[staff][v],
                            stem,
                            marks.names,
                            marks.shown,
                            marks.groups,
                            id(w) in marks.stopped,
                        )
                        for w in items
                    )
                )
        content = f"<backup><duration>{span[1] - span[0]}</duration></backup>".join(parts)
        implicit = m == 0 and layout.pickup > 0
        measures.append(notation._Measure(implicit, empty, "".join(body), content))
    return measures


def _piano_score(title: str, artist: str, out: list[str]) -> str:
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
        + notation._credits(title, artist)
        + '<part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list>'
        f'<part id="P1">{"".join(out)}</part></score-partwise>\n'
    )


def engrave_piano(
    notes: Sequence[Note],
    pedal: Sequence[tuple[float, float]],
    beats: Sequence[float],
    downbeats: Sequence[float],
    *,
    title: str = "",
    artist: str = "",
    simplify_bars: bool = False,
    repeats: bool = False,
    divided_in: int | None = None,
    in_three: bool | None = None,
) -> notation.Engraving:
    """MusicXML (partwise 4.0) of the piano on a grand staff, and the bar map, as
    notation.engrave gives the drums'. For readability, `simplify_bars` gives similar bars their
    common pattern (see simplify) and `repeats` writes runs of equal bars or phrases once, between
    repeat signs. `divided_in` (2 or 3): the reader's word on what a beat divides in, instead of
    the detection; `in_three`: what the drums of the same song say to it (SPEC.md, module
    `piano-app`, scope 5: one answer per song), None to ask these notes."""
    if divided_in not in notation.DIVISIONS_IN:
        raise ValueError(f"divided_in must be one of {notation.DIVISIONS_IN}, not {divided_in!r}")
    beats, layout, compound, beats_per_bar, counted = _grid(
        notes, list(beats), list(downbeats), divided_in, in_three
    )
    beat = notation.COMPOUND_BEAT if compound else DIVISIONS
    grids = notation.COMPOUND_GRIDS if compound else notation.GRIDS
    placed = place(notes, beats, beat=beat, grids=grids)
    spans = [(bar[0] * beat, (bar[-1] + 1) * beat) for bar in layout.bars]
    if simplify_bars:
        placed = simplify(placed, spans, beat=beat)
    key = spelling.estimate_key([(p.end - p.start, p.pitch) for p in placed])
    spelled = spelling.spell([(p.start, p.pitch) for p in placed], key=key)
    names = {(p.start, p.pitch): name for p, name in zip(placed, spelled, strict=True)}
    staves = _staves(placed, spans, beat)
    marks = _Marks(names, *_accidental_marks(staves, names, spans, key, beat))
    b = np.asarray(beats, dtype=float)
    pace = notation._tempo(np.asarray(counted, dtype=float))
    tempo = round(pace)
    num, den = layout.num, layout.den
    head = _Head(
        key=key,
        compound=compound,
        num=num,
        den=den,
        tempo=tempo,
        sounding=round(1.5 * pace) if compound else tempo,
        pedal=_pedal_share(pedal, beats) > PEDAL_SHARE,
    )
    measures = _piano_measures(layout, spans, staves, marks, head)
    out, written_bars = _with_repeats(measures, repeats, 0 if layout.pickup else 1)
    bar_map = [
        notation.BarTime(
            notation._beat_time(b, bar[0]), notation._beat_time(b, bar[-1] + 1), written_bars[m]
        )
        for m, bar in enumerate(layout.bars)
    ]
    musicxml = _piano_score(title, artist, out)
    meter = (3 * num, 8) if compound else (num, den)
    return notation.Engraving(musicxml, bar_map, tempo, meter, len(placed), compound, beats_per_bar)


def _bar_key(p: Placed, bar_start: int) -> tuple[int, int]:
    """A note as a bar's pattern sees it: where in the bar, which key. Not how long: a pianist
    lets go of the same figure a little differently each time (Unfaithful: 72 of 102 bars like
    another by this key, none with the length in it)."""
    return (p.start - bar_start, p.pitch)


def _one_grid(pattern: list[tuple[int, int, int]], beat: int) -> bool:
    """Whether each beat of a bar's (offset, length, pitch) notes keeps to one grid."""
    slots: dict[int, set[int]] = {}
    for offset, length, _ in pattern:
        for edge in (offset, offset + length):
            slots.setdefault(edge // beat, set()).add(edge % beat)
    return all(notation._beat_grid(s | {0}, beat) is not None or not any(s) for s in slots.values())


def simplify(
    placed: Sequence[Placed],
    spans: Sequence[tuple[int, int]],
    *,
    similarity: float = notation.SIMILARITY,
    min_group: int = notation.MIN_GROUP,
    beat: int = DIVISIONS,
) -> list[Placed]:
    """The drums' simplification on the piano's bars: bars of equal length whose notes (where
    in the bar, which key) are similar form a group, and every bar of a group of at least
    `min_group` gets the notes at least half of its bars have, each as long and as loud as it
    is in most of them (the median). A pattern that would mix sixteenths and triplets in a beat
    is left as it was."""
    in_bar: list[list[Placed]] = [[] for _ in spans]
    outside = []
    for p in placed:
        bar = next((k for k, (a, b) in enumerate(spans) if a <= p.start < b), None)
        (outside if bar is None else in_bar[bar]).append(p)
    keys = [frozenset(_bar_key(p, spans[k][0]) for p in in_bar[k]) for k in range(len(spans))]

    def majority(members: list[int]) -> frozenset:
        counts = Counter(key for k in members for key in keys[k])
        return frozenset(key for key, c in counts.items() if 2 * c >= len(members))

    groups: list[list[int]] = []
    reps: list[frozenset] = []
    for _ in range(2):  # assign, then reassign against the settled patterns
        assigned: list[list[int]] = [[] for _ in reps]
        for k, key in enumerate(keys):
            if not key:
                continue
            length = spans[k][1] - spans[k][0]
            best, score = None, similarity
            for g, rep in enumerate(reps):
                first = groups[g][0] if g < len(groups) and groups[g] else k
                same = spans[first][1] - spans[first][0] == length
                if same and (s := notation._similarity(key, rep)) >= score:
                    best, score = g, s
            if best is None:
                reps.append(key)
                groups.append([k])
                assigned.append([k])
            else:
                assigned[best].append(k)
        groups = [g for g in assigned if g]
        reps = [majority(g) for g in groups]
    out = list(outside)
    out += [p for k in range(len(spans)) if not keys[k] for p in in_bar[k]]
    made = 0
    for members, rep in zip(groups, reps, strict=True):
        found: dict[tuple[int, int], list[Placed]] = {}
        for k in members:
            for p in in_bar[k]:
                found.setdefault(_bar_key(p, spans[k][0]), []).append(p)
        pattern = []
        for offset, pitch in sorted(rep):
            lengths = sorted(p.end - p.start for p in found[(offset, pitch)])
            velocities = sorted(p.velocity for p in found[(offset, pitch)])
            pattern.append(
                (offset, lengths[len(lengths) // 2], pitch, velocities[len(velocities) // 2])
            )
        if len(members) < min_group or not _one_grid([p[:3] for p in pattern], beat):
            out += [p for k in members for p in in_bar[k]]
            continue
        for k in members:
            start = spans[k][0]
            for offset, length, pitch, velocity in pattern:
                made -= 1  # a note of no transcription: an index of its own, below zero
                out.append(Placed(start + offset, start + offset + length, pitch, velocity, made))
    return sorted(out, key=lambda p: (p.start, p.pitch))


def _with_repeats(measures: list, repeats: bool, first: int) -> tuple[list[str], list[int]]:
    """The bars as MusicXML, runs of equal bars or phrases written once between repeat signs
    (the drums' rule, notation._repeat_blocks), and the written bar of each song bar."""
    blocks = (
        notation._repeat_blocks(measures) if repeats else [(k, 1, 1) for k in range(len(measures))]
    )
    out = []
    written = [0] * len(measures)
    number = first
    for start, length, times in blocks:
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
                        f"<words>{times}×</words></direction-type><staff>1</staff></direction>"
                    )
            flag = ' implicit="yes"' if ms.implicit else ""
            out.append(
                f'<measure number="{number}"{flag}>{left}{ms.meta}{words}{ms.content}{right}'
                "</measure>"
            )
            number += 1
    return out, written
