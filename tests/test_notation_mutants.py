"""Exact small cases for the rules of notation: the bar lines, the grids, the MusicXML elements.

The MusicXML of a sheet is a contract (MuseScore and Verovio read it): these tests parse it with
ElementTree and look at elements, attributes and their order, not at whole strings.
"""

import xml.etree.ElementTree as ET

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from stickler import notation
from stickler.notation import QNote

KICK, SNARE, HAT, CRASH, RIDE, OPEN_HAT, FLOOR = 36, 38, 42, 49, 51, 46, 43


def steady_then_shift(num: int, gap: int, before: int = 14, after: int = 14):
    """Downbeats every `num` beats, then one `gap` after the last, then every `num` again."""
    marks = [num * k for k in range(before)]
    marks.append(marks[-1] + gap)
    marks.extend(marks[-1] + num * k for k in range(1, after))
    return set(marks), marks[-1]


def odd_lengths(lines: list[int], num: int) -> list[int]:
    return [b - a for a, b in zip(lines, lines[1:], strict=False) if b - a != num]


@pytest.mark.parametrize(
    ("num", "gap", "odd"),
    [
        (4, 1, [1]),
        (4, 3, [3]),
        (4, 5, [5]),
        (4, 7, [7]),
        (4, 9, [5]),  # nine beats are no bar for a bar of four: four and five
        (4, 11, [7]),
        (5, 9, [9]),  # but for a bar of five they are, as far as twice its length less one
        (5, 11, [6]),
    ],
)
def test_a_lasting_shift_of_the_downbeats_is_one_bar_of_another_length(num, gap, odd):
    marks, last = steady_then_shift(num, gap)
    assert odd_lengths(notation._bar_lines(marks, last, num), num) == odd


@pytest.mark.parametrize(
    ("marks", "n_beats", "num", "lines"),
    [
        # a stray downbeat before the real ones is skipped, not turned into a bar
        ({0, 4, 5}, 7, 6, [4, 10]),
        ({5, 13, 17}, 15, 6, [5, 11, 17]),
        # the last bar may end exactly where the beats end, without a downbeat there
        ({5, 11}, 40, 7, [5, 12, 19, 26, 33, 40]),
        # scattered downbeats give regular bars through the first mark, as close to them as can be
        ({2, 6, 11, 13, 15, 20, 21}, 37, 3, [2, 5, 8, 11, 14, 17, 20, 23, 26, 29, 32, 35, 38]),
        # regular downbeats give bars counted from the first of them
        ({3, 7, 11}, 12, 4, [3, 7, 11, 15]),
        ({0, 4, 8, 12, 16, 20}, 20, 4, [0, 4, 8, 12, 16, 20]),
        ({0, 4, 8, 12, 16, 20}, 22, 4, [0, 4, 8, 12, 16, 20, 24]),
    ],
)
def test_bar_lines_follow_the_downbeats_at_the_least_cost(marks, n_beats, num, lines):
    assert notation._bar_lines(marks, n_beats, num) == lines


def test_a_single_downbeat_beyond_the_beats_is_the_only_bar_line():
    assert notation._bar_lines({5}, 3, 4) == [5]


def even_beats(n: int, step: float = 0.3) -> list[float]:
    return [round(i * step, 6) for i in range(n)]


def test_without_downbeats_the_bars_are_regular_from_the_first_beat_and_the_last_runs_past():
    assert notation.bar_layout(even_beats(10), []).bars == [
        [0, 1, 2, 3],
        [4, 5, 6, 7],
        [8, 9, 10, 11],
    ]
    assert notation.bar_layout(even_beats(8), []).bars == [[0, 1, 2, 3], [4, 5, 6, 7]]


def test_a_downbeat_is_placed_on_the_index_of_the_closest_beat():
    beats = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0]
    assert notation.time_signature(beats, [0.4, 4.4, 8.6]) == (4, 4)
    assert notation.time_signature(beats, [0.6, 3.6, 6.4]) == (3, 4)
    assert notation.time_signature(beats, [-3.0, 3.1]) == (3, 4)


def test_a_time_signature_ignores_downbeats_that_fall_on_the_same_beat():
    """Two downbeats nearest to one beat make a gap of 0, which is no bar length."""
    beats = [k * 0.5 for k in range(13)]
    assert notation.time_signature(beats, [0.0, 0.01, 2.0, 2.01, 4.0]) == (4, 4)


def test_a_time_signature_is_the_most_common_distance_between_downbeats():
    beats = [k * 0.5 for k in range(25)]
    downbeats = [0.0, 1.5, 3.0, 4.5, 7.0, 9.5]  # 3, 3, 3, 5, 5
    assert notation.time_signature(beats, downbeats) == (3, 4)


def test_the_time_signature_without_two_downbeats_is_four_four():
    assert notation.time_signature([0.0, 0.5, 1.0], [0.0]) == (4, 4)
    assert notation.time_signature([0.0, 0.5, 1.0], []) == (4, 4)


def test_beat_time_runs_on_at_the_average_beat_past_the_last_beat():
    assert notation._beat_time(np.array([0.0, 1.0, 2.0]), 1) == 1.0
    assert notation._beat_time(np.array([0.0, 1.0, 2.0]), 4) == 4.0
    assert notation._beat_time(np.array([0.0, 1.0]), 3) == 3.0  # two beats are enough to average
    assert notation._beat_time(np.array([5.0]), 3) == 6.5  # one beat: half a second each
    assert notation._beat_time(np.array([1.0, 2.0, 3.0]), 5) == 6.0  # the grid need not start at 0


def test_the_tempo_is_the_beats_per_minute_of_the_whole_grid():
    assert notation._tempo(np.array([0.0, 0.5, 1.0])) == 120.0
    assert notation._tempo(np.array([0.0, 1.0])) == 60.0
    assert notation._tempo(np.array([3.0])) == 120.0  # no interval: the default
    assert notation._tempo(np.array([10.0, 10.5, 11.0])) == 120.0  # the grid need not start at 0


def test_the_jaccard_similarity_of_two_patterns():
    a, b = frozenset({1, 2, 3}), frozenset({2, 3, 4})
    assert notation._similarity(a, b) == 0.5
    assert notation._similarity(a, a) == 1.0
    assert notation._similarity(frozenset(), frozenset()) == 1.0
    assert notation._similarity(a, frozenset()) == 0.0


def test_a_measure_rest_is_for_voice_one_unless_told_otherwise():
    default = ET.fromstring(notation._measure_rest_xml(48))
    assert default.find("voice").text == "1"
    assert default.find("duration").text == "48"
    assert default.find("rest").get("measure") == "yes"
    assert ET.fromstring(notation._measure_rest_xml(36, 2)).find("voice").text == "2"


def bar_of(num: int, first: int = 0, pickup: int = 0) -> notation.BarLayout:
    bars = [list(range(pickup))] if pickup else []
    bars += [list(range(s, s + num)) for s in range(first, first + 2 * num, num)]
    return notation.BarLayout(bars, pickup, num, 4, first)


def test_six_beats_to_a_bar_need_at_least_four_beats_and_the_pace_of_140_to_be_eighths():
    assert notation._counted_in_eighths(even_beats(4, 0.3), bar_of(6))  # four beats are enough
    assert not notation._counted_in_eighths(even_beats(3, 0.3), bar_of(6))
    assert not notation._counted_in_eighths(even_beats(20, 0.3), bar_of(3))
    assert not notation._counted_in_eighths(even_beats(20, 0.43), bar_of(6))  # 139.5 per minute
    exactly = 60 / 140
    assert 60.0 / exactly == notation.EIGHTH_BEAT_TEMPO
    assert notation._counted_in_eighths([0.0, exactly, 2 * exactly, 4 * exactly], bar_of(6))


@pytest.mark.parametrize(
    ("n", "downbeats", "kept", "lines"),
    [
        (13, [0, 6, 12], [0.0, 0.9, 1.8, 2.7, 3.6], [0.0, 1.8]),
        (9, [0, 6], [0.0, 0.9, 1.8, 2.7], [0.0, 1.8]),
        (7, [0, 6], [0.0, 0.9, 1.8], [0.0]),
        # the beats do not divide by three: one beat is added at the end
        (15, [0, 6, 12], [0.0, 0.9, 1.8, 2.7, 3.6, 4.5], [0.0, 1.8, 3.6]),
        # the first "one" is not on the first beat: one beat is added before the song
        (14, [2, 8], [-0.3, 0.6, 1.5, 2.4, 3.3, 4.2], [0.6, 2.4]),
        (15, [1, 7, 13], [-0.6, 0.3, 1.2, 2.1, 3.0, 3.9, 4.8], [0.3, 2.1, 3.9]),
    ],
)
def test_a_song_counted_in_eighths_is_regridded_by_dotted_quarters(n, downbeats, kept, lines):
    beats = even_beats(n)
    layout = notation.bar_layout(beats, [beats[i] for i in downbeats])
    got_kept, got_lines = notation._dotted_grid(beats, layout)
    assert got_kept == pytest.approx(kept)
    assert got_lines == pytest.approx(lines)


def triplet_beats(first: int, count: int) -> list[QNote]:
    return [QNote(b, (1, 3), SNARE, 90) for b in range(first, first + count)]


def sixteenth_beats(first: int, count: int) -> list[QNote]:
    return [QNote(b, (1, 4), SNARE, 90) for b in range(first, first + count)]


def test_a_song_is_in_compound_time_when_most_of_its_subdivided_beats_are_in_three():
    assert notation.divided_in_three(triplet_beats(0, 8))  # eight is enough
    assert not notation.divided_in_three(triplet_beats(0, 7))  # one fill is no metre
    assert not notation.divided_in_three(triplet_beats(0, 8) + sixteenth_beats(8, 8))  # half only
    assert notation.divided_in_three(triplet_beats(0, 9) + sixteenth_beats(9, 8))


def test_beats_that_only_have_their_downbeat_are_not_subdivided_at_all():
    plain = [QNote(b, (0, 4), KICK, 90) for b in range(8, 16)]
    assert notation.divided_in_three(triplet_beats(0, 8) + plain)


def test_the_voice_of_a_drum_is_hands_up_and_feet_down_or_cymbals_up_after_gould():
    assert [notation.voice_of(p) for p in (KICK, SNARE, HAT, 44, 99)] == [2, 1, 1, 2, 1]
    assert [notation.voice_of(p, "gould") for p in (HAT, CRASH, RIDE, 52, 55)] == [1] * 5
    assert [notation.voice_of(p, "gould") for p in (KICK, SNARE, FLOOR, 44, 99)] == [2] * 5


# --- quantize ---


def positions(q: list[QNote]) -> list[tuple[int, tuple[int, int], int]]:
    return [(n.beat, n.position, n.pitch) for n in q]


def test_a_hit_exactly_on_a_beat_is_judged_with_that_beat_not_the_one_before():
    """Beat 0 holds triplets, beat 1 only its own downbeat: that beat has the usual grid."""
    notes = [(0.0, SNARE, 90), (1 / 3, SNARE, 90), (2 / 3, SNARE, 90), (1.0, KICK, 90)]
    q = notation.quantize(notes, [0.0, 1.0, 2.0, 3.0])
    assert positions(q) == [
        (0, (0, 3), SNARE),
        (0, (1, 3), SNARE),
        (0, (2, 3), SNARE),
        (1, (0, 4), KICK),
    ]


def test_a_hit_just_before_a_beat_takes_the_grid_of_the_beat_it_joins():
    """The hit at 0.99 belongs to beat 1, which is in sixteenths: its position is on that grid."""
    notes = [
        (0.0, SNARE, 90),
        (1 / 3, SNARE, 90),
        (0.99, KICK, 90),  # beat 0 is triplets: this joins beat 1, which is in sixteenths
        (1.25, HAT, 90),
        (1.5, HAT, 90),
    ]
    q = notation.quantize(notes, [0.0, 1.0, 2.0, 3.0])
    assert (1, (0, 4), KICK) in positions(q)
    assert (0, (1, 3), SNARE) in positions(q)


def test_a_hit_just_before_the_last_beat_is_dropped_and_does_not_end_the_beat():
    notes = [(1.99, KICK, 90), (1.5, SNARE, 90)]
    assert positions(notation.quantize(notes, [0.0, 1.0, 2.0])) == [(1, (2, 4), SNARE)]


@pytest.mark.parametrize(
    ("beats", "t", "kept"),
    [
        ([1.0, 2.0, 3.0], 0.9, True),  # a hair before the first beat: half a sixteenth
        ([1.0, 2.0, 3.0], 0.875, True),  # exactly half a sixteenth still counts
        ([1.0, 2.0, 3.0], 0.85, False),
        ([1.0, 2.0, 3.0], 0.8, False),
        ([1.0, 2.0, 3.0], 0.7, False),
        ([1.0, 2.0], 0.99, True),  # one beat interval is a grid
        ([1.0], 0.99, False),  # none is not
    ],
)
def test_only_a_hit_a_hair_before_the_first_beat_snaps_to_it(beats, t, kept):
    q = notation.quantize([(t, SNARE, 90)], beats)
    assert (positions(q) == [(0, (0, 4), SNARE)]) is kept
    assert kept or q == []


def test_hits_as_quiet_as_the_minimum_velocity_are_kept():
    notes = [(0.0, SNARE, 50), (0.5, SNARE, 49)]
    q = notation.quantize(notes, [0.0, 1.0, 2.0], min_velocity=50)
    assert [(n.position, n.velocity) for n in q] == [((0, 4), 50)]


def test_a_silent_hit_keeps_its_velocity_of_zero():
    q = notation.quantize([(0.0, SNARE, 0)], [0.0, 1.0, 2.0])
    assert q == [QNote(0, (0, 4), SNARE, 0)]


# --- the grid of a beat ---


@pytest.mark.parametrize(
    ("slots", "grid"),
    [
        ({0, 4, 8}, 3),  # triplet eighths
        ({4, 8}, 3),
        ({0, 3, 6, 9}, 4),  # sixteenths
        ({0}, 4),  # a downbeat alone says nothing: the usual grid
        ({0, 4, 3}, None),  # both: no grid
        ({1}, None),
    ],
)
def test_the_grid_of_a_beat_is_read_from_its_slots(slots, grid):
    assert notation._beat_grid(slots) == grid


@pytest.mark.parametrize(
    ("slots", "grid"),
    [
        ({0, 6, 12}, 3),  # eighths of a dotted quarter
        ({6, 12}, 3),
        ({0}, 3),
        ({0, 3, 6}, 6),  # sixteenths
        ({3}, 6),
        ({12}, 3),
    ],
)
def test_the_grid_of_a_dotted_quarter_beat_is_in_three_or_six(slots, grid):
    assert notation._beat_grid(slots, notation.COMPOUND_BEAT) == grid


# --- bar-repeat blocks ---


def bar(content: str, *, meta: str = "", implicit: bool = False, empty: bool = False):
    return notation._Measure(implicit, empty, meta, content)


@pytest.mark.parametrize(
    ("bars", "blocks"),
    [
        ([bar("a"), bar("a"), bar("a")], [(0, 1, 3)]),
        ([bar("a"), bar("b")], [(0, 1, 1), (1, 1, 1)]),  # nothing saved: bar by bar
        ([bar("a")], [(0, 1, 1)]),
        # a pickup bar is never inside repeat signs, nor is an empty bar
        ([bar("a", implicit=True), bar("a")], [(0, 1, 1), (1, 1, 1)]),
        ([bar("a"), bar("a", implicit=True), bar("a")], [(0, 1, 1), (1, 1, 1), (2, 1, 1)]),
        ([bar("b"), bar("b"), bar("a", implicit=True)], [(0, 1, 2), (2, 1, 1)]),
        ([bar("b"), bar("b", empty=True)], [(0, 1, 1), (1, 1, 1)]),
        # only the first bar of a phrase may carry attributes
        ([bar("a"), bar("b", meta="<time/>"), bar("a"), bar("b")], [(k, 1, 1) for k in range(4)]),
        ([bar("a", meta="<time/>"), bar("b"), bar("a"), bar("b")], [(0, 2, 2)]),
        # the phrase that saves the most bars wins
        ([bar("a"), bar("b"), bar("a"), bar("b")], [(0, 2, 2)]),
    ],
)
def test_repeat_blocks_cover_the_bars_in_order_with_the_phrase_that_saves_the_most(bars, blocks):
    assert notation._repeat_blocks(bars) == blocks


def test_a_phrase_of_eight_bars_can_be_repeated_but_not_one_of_nine():
    eight = [bar(c) for c in "abcdefgh"]
    assert notation._repeat_blocks(eight * 2) == [(0, 8, 2)]
    nine = [bar(c) for c in "abcdefghi"]
    assert notation._repeat_blocks(nine * 2) == [(k, 1, 1) for k in range(18)]


# --- corrected_grid ---

SECONDS = [float(k) for k in range(12)]


def test_half_tempo_without_downbeats_keeps_the_beats_from_the_first_one():
    assert notation.corrected_grid(SECONDS, [], tempo="half") == ([0, 2, 4, 6, 8, 10], [])


def test_half_tempo_of_two_beats_keeps_the_first():
    assert notation.corrected_grid([0.0, 1.0], [], tempo="half") == ([0.0], [])


def test_half_tempo_keeps_the_first_one_on_an_even_beat_without_adding_a_beat():
    beats, downbeats = notation.corrected_grid(SECONDS, [2.0, 6.0], tempo="half")
    assert beats == [0, 2, 4, 6, 8, 10]
    assert downbeats == [2.0, 6.0]


def test_half_tempo_adds_one_beat_before_a_first_one_on_an_odd_beat():
    beats, downbeats = notation.corrected_grid([0.0, 1.0, 2.0, 3.0], [1.0], tempo="half")
    assert beats == [-1.0, 1.0, 3.0]
    assert downbeats == [1.0]


def test_half_tempo_of_a_short_song_extends_the_grid_backwards():
    """The first "one" is the second beat, so the beat before the song is added: it lies a
    half-tempo beat (two beats) before it, as in a longer song."""
    assert notation.corrected_grid([0.0, 1.0, 2.0], [1.0], tempo="half")[0] == [-1.0, 1.0]
    assert notation.corrected_grid([0.0, 1.0], [1.0], tempo="half")[0] == [-1.0, 1.0]
    # Off zero and half a second apart, so that no wrong formula lands on the same beat.
    assert notation.corrected_grid([2.0, 2.5, 3.0], [2.5], tempo="half")[0] == [1.5, 2.5]


def test_half_tempo_of_a_longer_song_steps_back_by_its_own_second_half_beat():
    """From four beats on, the step back is the distance from the second beat to the fourth."""
    grid, _ = notation.corrected_grid([0.0, 1.0, 2.0, 3.5], [1.0], tempo="half")
    assert grid == [-1.5, 1.0, 3.5]


@settings(max_examples=100)
@given(
    gaps=st.lists(st.floats(0.2, 1.5), min_size=1, max_size=11),
    one=st.integers(0, 11),
    tempo=st.sampled_from(["normal", "half", "double"]),
)
def test_a_corrected_grid_still_rises(gaps, one, tempo):
    beats = list(np.concatenate([[1.0], 1.0 + np.cumsum(gaps)]))
    grid, _ = notation.corrected_grid(beats, [beats[one % len(beats)]], tempo=tempo)
    assert all(a < b for a, b in zip(grid, grid[1:], strict=False))


@pytest.mark.parametrize(
    ("tempo", "per_bar", "downbeats", "expected"),
    [
        ("half", 2, [3.0, 7.0], [3.0, 7.0, 11.0]),  # odd: a beat is added, the "one" stays on it
        ("half", 2, [2.0, 6.0], [2.0, 6.0, 10.0]),
        ("double", 4, [2.0, 6.0], [2.0, 4.0, 6.0]),
    ],
)
def test_the_bars_of_a_tempo_correction_still_start_on_the_first_one(
    tempo, per_bar, downbeats, expected
):
    _, bars = notation.corrected_grid(SECONDS, downbeats, tempo=tempo, beats_per_bar=per_bar)
    assert bars[:3] == expected


def test_the_meter_of_the_reader_counts_from_the_detected_first_one():
    _, bars = notation.corrected_grid(SECONDS, [0.0, 3.0, 6.0, 9.0], beats_per_bar=1)
    assert bars == SECONDS


def test_the_detected_meter_gives_the_bars_when_only_the_first_one_is_set():
    _, bars = notation.corrected_grid(SECONDS, [0.0, 3.0, 6.0, 9.0], first_downbeat=2)
    assert bars == [1.0, 4.0, 7.0, 10.0]


@pytest.mark.parametrize("first_downbeat", [1, 12])
def test_the_first_and_the_last_beat_can_be_the_first_one(first_downbeat):
    _, bars = notation.corrected_grid(SECONDS, [], beats_per_bar=4, first_downbeat=first_downbeat)
    assert bars[0] == SECONDS[first_downbeat - 1]


def test_a_beats_per_bar_below_one_is_rejected():
    with pytest.raises(ValueError, match="beats_per_bar"):
        notation.corrected_grid(SECONDS, [], beats_per_bar=0)


@pytest.mark.parametrize("first_downbeat", [0, 13])
def test_a_first_downbeat_outside_the_beats_is_rejected(first_downbeat):
    with pytest.raises(ValueError, match="first_downbeat"):
        notation.corrected_grid(SECONDS, [], first_downbeat=first_downbeat)


def test_an_unknown_tempo_is_rejected():
    with pytest.raises(ValueError, match="tempo"):
        notation.corrected_grid(SECONDS, [], tempo="triple")


# --- simplify ---

EIGHTHS = [(b, 4, s, HAT) for b in range(4) for s in (0, 2)]  # (beat, per beat, slot, pitch)


def bars_of(count: int, length: int = 4) -> list[list[int]]:
    return [list(range(k * length, (k + 1) * length)) for k in range(count)]


def play(bar: int, hits, velocity: int = 90, length: int = 4) -> list[QNote]:
    return [QNote(bar * length + b, (s, per), p, velocity) for b, per, s, p in hits]


def simplified(notes, bars, **kw):
    return notation.simplify(sorted(notes), bars, **kw)


def test_a_stray_hit_in_one_of_three_similar_bars_is_removed_and_nothing_else():
    notes = sum((play(k, EIGHTHS) for k in range(3)), []) + [QNote(5, (1, 4), SNARE, 90)]
    assert simplified(notes, bars_of(3)) == sorted(sum((play(k, EIGHTHS) for k in range(3)), []))


def test_a_hit_that_half_of_the_bars_have_stays_in_all_of_them():
    extra = [(1, 4, 1, SNARE)]
    notes = sum((play(k, EIGHTHS + (extra if k < 2 else [])) for k in range(4)), [])
    out = simplified(notes, bars_of(4))
    assert sorted(n.beat for n in out if n.pitch == SNARE) == [1, 5, 9, 13]
    assert simplified(notes[:0], bars_of(4)) == []


def test_a_group_of_exactly_the_minimum_size_is_simplified_and_a_smaller_one_is_not():
    odd = EIGHTHS + [(1, 4, 1, SNARE)]
    three = sum((play(k, odd if k == 0 else EIGHTHS) for k in range(3)), [])
    assert not any(n.pitch == SNARE for n in simplified(three, bars_of(3)))
    two = sum((play(k, odd if k == 0 else EIGHTHS) for k in range(2)), [])
    assert any(n.pitch == SNARE for n in simplified(two, bars_of(2)))


def test_bars_with_a_similarity_of_exactly_the_threshold_form_one_group():
    """Four hits against the same four and one more: 4 / 5 = 0.8."""
    base = [(0, 4, 0, KICK), (1, 4, 0, SNARE), (2, 4, 0, KICK), (3, 4, 0, SNARE)]
    notes = play(0, base) + play(1, base + [(1, 4, 2, HAT)]) + play(2, base) + play(3, base)
    out = simplified(notes, bars_of(4))
    assert not any(n.pitch == HAT for n in out)
    assert notation.SIMILARITY == 0.8


def test_notes_outside_every_bar_are_kept_as_they_are():
    stray = QNote(30, (2, 4), CRASH, 77)
    notes = sum((play(k, EIGHTHS) for k in range(3)), []) + [stray]
    assert stray in simplified(notes, bars_of(3))


def test_an_empty_bar_between_similar_bars_does_not_stop_the_grouping():
    notes = play(0, EIGHTHS) + play(2, EIGHTHS) + play(3, EIGHTHS + [(1, 4, 1, SNARE)])
    out = simplified(notes, bars_of(4))
    assert sorted({n.beat // 4 for n in out}) == [0, 2, 3]
    assert not any(n.pitch == SNARE for n in out)  # the third bar joined the other two


def test_bars_of_another_length_are_never_in_one_group():
    three_beats = EIGHTHS[:6] + [(b, 4, 0, KICK) for b in range(3)]
    long = three_beats + [(3, 4, 0, HAT), (3, 4, 1, SNARE)]  # four beats; the last beat differs
    short = three_beats  # three beats of the same hits
    bars = [[0, 1, 2, 3], [4, 5, 6, 7], [8, 9, 10, 11], [12, 13, 14], [15, 16, 17], [18, 19, 20]]
    notes = []
    for k in range(3):
        notes += play(k, long)
    for k in range(3):
        notes += [QNote(12 + 3 * k + b, (s, per), p, 90) for b, per, s, p in short]
    out = simplified(notes, bars)
    assert not [n for n in out if n.beat >= 12 and (n.beat - 12) % 3 == 0 and n.pitch == SNARE]
    assert len([n for n in out if n.beat >= 12]) == 3 * len(short)


def test_a_hit_beyond_the_last_beat_is_never_added():
    notes = sum((play(k, EIGHTHS) for k in range(3)), [])
    last = simplified(notes, bars_of(3), n_beats=11)  # the last bar's beat 3 is beat 11: none
    assert max(n.beat for n in last) == 10
    kept = simplified(notes, bars_of(3), n_beats=12)
    assert max(n.beat for n in kept) == 11


def test_positions_stay_whole_numbers_on_the_grid_of_the_beat():
    triplets = [(b, 3, s, HAT) for b in range(4) for s in (0, 1, 2)]
    notes = sum((play(k, triplets) for k in range(3)), [])
    for n in simplified(notes, bars_of(3)):
        assert type(n.position[0]) is int
        assert n.position[1] == 3
    for n in simplified(sum((play(k, EIGHTHS) for k in range(3)), []), bars_of(3)):
        assert (type(n.position[0]), n.position[1]) == (int, 4)


def test_the_velocity_of_a_simplified_hit_is_the_median_of_its_bars():
    notes = []
    for k, v in enumerate((50, 80, 60, 70)):
        notes += play(k, EIGHTHS, velocity=v)
    assert {n.velocity for n in simplified(notes, bars_of(4))} == {70}


def test_a_beat_where_the_majority_mixes_sixteenths_and_triplets_keeps_each_bars_own_hits():
    common = EIGHTHS[2:] + [(b, 4, 0, KICK) for b in range(4)]  # as they are in every bar
    variants = [(0, 4, 1, SNARE), (0, 3, 1, SNARE)]  # a sixteenth, a triplet: both in beat 0
    notes = []
    for k in range(4):
        notes += play(k, common + [(0, 4, 0, HAT), variants[k % 2]])
    out = simplified(notes, bars_of(4))
    for k in range(4):
        snare = [n for n in out if n.pitch == SNARE and n.beat == 4 * k]
        assert [n.position for n in snare] == [(1, variants[k % 2][1])]
    assert len(out) == len(notes)


def test_a_beat_with_nothing_in_the_majority_loses_a_stray_hit_there():
    notes = sum((play(k, EIGHTHS[:6]) for k in range(3)), []) + [QNote(3, (1, 4), SNARE, 90)]
    out = simplified(notes, bars_of(3))
    assert not any(n.beat == 3 for n in out)


def test_two_short_bars_are_not_pulled_into_a_group_of_long_bars_with_the_same_hits():
    bars = [[0, 1, 2, 3], [4, 5, 6, 7], [8, 9, 10, 11], [12, 13, 14], [15, 16, 17]]
    pattern = EIGHTHS[:5] + [(2, 4, 0, KICK)]
    notes = [QNote(b + 4 * k, (s, per), p, 90) for k in range(3) for b, per, s, p in pattern]
    notes += [QNote(b + 12 + 3 * k, (s, per), p, 40) for k in range(2) for b, per, s, p in pattern]
    assert simplified(notes, bars) == sorted(notes)


def test_a_bar_joins_the_group_of_its_own_length_not_the_one_of_a_short_bar_before_it():
    bars = [[0, 1, 2, 3], [4, 5, 6, 7], [8, 9, 10, 11], [12, 13, 14], [15, 16, 17, 18]]
    pattern = EIGHTHS[:5] + [(2, 4, 0, KICK)]
    notes = [QNote(b + 4 * k, (s, per), p, 90) for k in range(3) for b, per, s, p in pattern]
    notes += [QNote(b + 12, (s, per), p, 90) for b, per, s, p in pattern]
    notes += [QNote(b + 15, (s, per), p, 90) for b, per, s, p in pattern]
    notes.append(QNote(16, (1, 4), SNARE, 90))  # a stray hit in the last bar
    out = simplified(notes, bars)
    assert not any(n.pitch == SNARE for n in out)


# --- notes, beats and voices as MusicXML elements ---


def notes_in(parts: list[str]) -> list[ET.Element]:
    return list(ET.fromstring("<x>" + "".join(parts) + "</x>"))


def parse_clean(xml: str) -> ET.Element:
    """Parse one element and check that no stray text sits between its children."""
    root = ET.fromstring(xml)
    for el in root.iter():
        if len(el):
            assert not (el.text or "").strip(), el.tag
        assert not (el.tail or "").strip(), el.tag
    return root


def sketch(note: ET.Element) -> dict:
    """The parts of a note that a reader of the sheet sees."""
    beam = note.find("beam")
    out = {
        "what": "rest"
        if note.find("rest") is not None
        else note.find("unpitched/display-step").text,
        "duration": note.find("duration").text,
        "type": note.find("type").text,
        "voice": note.find("voice").text,
        "dots": len(note.findall("dot")),
    }
    if beam is not None:
        out["beam"] = beam.text
    tuplet = note.find("notations/tuplet")
    if tuplet is not None:
        out["tuplet"] = tuplet.get("type")
    return out


def test_a_note_lists_its_elements_in_the_order_musicxml_wants():
    xml = notation._note_xml(
        notation.STAFF[SNARE], 3, False, chord=True, beam="begin", voice=1, instrument="P1-I38"
    )
    note = parse_clean(xml)
    assert [c.tag for c in note] == [
        "chord",
        "unpitched",
        "duration",
        "instrument",
        "voice",
        "type",
        "stem",
        "notehead",
        "beam",
    ]
    assert note.find("unpitched/display-step").text == "C"
    assert note.find("unpitched/display-octave").text == "5"
    assert note.find("instrument").get("id") == "P1-I38"
    assert note.find("type").text == "16th"
    assert note.find("stem").text == "up"
    assert note.find("notehead").text == "normal"
    assert (note.find("beam").get("number"), note.find("beam").text) == ("1", "begin")


def test_a_feet_voice_has_stems_down_and_a_rest_has_no_stem_or_notehead():
    kick = parse_clean(notation._note_xml(notation.STAFF[KICK], 12, False, voice=2))
    assert kick.find("stem").text == "down"
    assert kick.find("voice").text == "2"
    rest = parse_clean(notation._note_xml(None, 12, False))
    assert [c.tag for c in rest] == ["rest", "duration", "voice", "type"]


def test_a_triplet_note_carries_the_time_modification_of_three_in_the_time_of_two():
    note = parse_clean(notation._note_xml(notation.STAFF[SNARE], 4, True))
    assert note.find("type").text == "eighth"
    modification = note.find("time-modification")
    assert [(c.tag, c.text) for c in modification] == [("actual-notes", "3"), ("normal-notes", "2")]
    assert [c.tag for c in note].index("time-modification") == [c.tag for c in note].index(
        "type"
    ) + 1


def test_a_triplet_flag_does_not_change_a_note_value_that_has_no_tuplet_form():
    note = parse_clean(notation._note_xml(notation.STAFF[SNARE], 12, True))
    assert note.find("type").text == "quarter"
    assert note.find("time-modification") is None


def test_dotted_values_write_the_dots_after_the_type():
    note = parse_clean(notation._note_xml(None, 9, False))
    assert [c.tag for c in note][-2:] == ["type", "dot"]
    assert note.find("type").text == "eighth"
    assert parse_clean(notation._note_xml(None, 18, False)).find("type").text == "quarter"


def test_a_ghost_note_has_parentheses_around_its_notehead():
    ghost = parse_clean(notation._note_xml(notation.STAFF[SNARE], 3, False, ghost=True))
    assert ghost.find("notehead").attrib == {"parentheses": "yes"}
    plain = parse_clean(notation._note_xml(notation.STAFF[SNARE], 3, False))
    assert plain.find("notehead").attrib == {}


def test_an_open_hi_hat_after_gould_is_a_cross_with_an_o_above():
    note = parse_clean(notation._note_xml(notation.STAFF[OPEN_HAT], 12, False, open_hat=True))
    assert note.find("notehead").text == "x"
    assert [c.tag for c in note.find("notations")] == ["technical"]
    assert [c.tag for c in note.find("notations/technical")] == ["open-string"]
    plain = parse_clean(notation._note_xml(notation.STAFF[OPEN_HAT], 12, False))
    assert plain.find("notehead").text == "circle-x"
    assert plain.find("notations") is None


def test_notations_are_listed_in_the_order_tie_tuplet_technical():
    note = parse_clean(
        notation._note_xml(notation.STAFF[CRASH], 4, True, tuplet="stop", ring=True, open_hat=True)
    )
    tags = [(c.tag, c.get("type")) for c in note.find("notations")]
    assert tags == [("tied", "let-ring"), ("tuplet", "stop"), ("technical", None)]


def test_a_note_with_a_tuplet_mark_and_nothing_else_has_only_the_tuplet_in_its_notations():
    note = parse_clean(notation._note_xml(notation.STAFF[SNARE], 4, True, tuplet="start"))
    assert [(c.tag, c.get("type")) for c in note.find("notations")] == [("tuplet", "start")]


def hits_at(*spec) -> list[QNote]:
    """(slot, per beat, pitch) → hits in beat 0."""
    return [QNote(0, (slot, per), pitch, 90) for slot, per, pitch in spec]


def beat_notes(hits, **kw):
    return [sketch(n) for n in notes_in(notation._beat_xml(hits, 1, 0, **kw))]


def test_an_empty_beat_is_one_quarter_rest():
    assert beat_notes([]) == [
        {"what": "rest", "duration": "12", "type": "quarter", "voice": "1", "dots": 0}
    ]


def test_a_hit_on_the_third_sixteenth_has_a_dotted_eighth_rest_before_it():
    notes = beat_notes(hits_at((3, 4, SNARE)))
    assert [(n["what"], n["duration"], n["type"], n["dots"]) for n in notes] == [
        ("rest", "9", "eighth", 1),
        ("C", "3", "16th", 0),
    ]


def test_durations_of_a_beat_are_whole_numbers_that_add_up_to_the_beat():
    for spec in ([(0, 4, SNARE), (2, 4, HAT)], [(1, 3, SNARE)], [(1, 4, SNARE), (3, 4, HAT)]):
        durations = [n["duration"] for n in beat_notes(hits_at(*spec))]
        assert all(d.isdigit() for d in durations)
        assert sum(map(int, durations)) == 12


def test_a_single_hit_on_a_triplet_beat_is_a_plain_quarter_without_a_tuplet():
    assert beat_notes(hits_at((0, 3, SNARE))) == [
        {"what": "C", "duration": "12", "type": "quarter", "voice": "1", "dots": 0}
    ]


def test_three_triplet_eighths_have_a_tuplet_starting_at_the_first_and_stopping_at_the_last():
    notes = beat_notes(hits_at((0, 3, SNARE), (1, 3, SNARE), (2, 3, SNARE)))
    assert [n.get("tuplet") for n in notes] == ["start", None, "stop"]
    assert [n["type"] for n in notes] == ["eighth"] * 3
    assert [n["beam"] for n in notes] == ["begin", "continue", "end"]


def test_the_rests_of_a_triplet_beat_are_part_of_the_tuplet():
    xml = notation._beat_xml(hits_at((1, 3, SNARE)), 2, 0)
    notes = notes_in(xml)
    assert [sketch(n) for n in notes] == [
        {
            "what": "rest",
            "duration": "4",
            "type": "eighth",
            "voice": "2",
            "dots": 0,
            "tuplet": "start",
        },
        {
            "what": "C",
            "duration": "8",
            "type": "quarter",
            "voice": "2",
            "dots": 0,
            "tuplet": "stop",
        },
    ]
    assert all(n.find("time-modification") is not None for n in notes)


def test_hits_at_one_position_are_a_chord_in_the_order_of_their_pitch():
    hits = hits_at((0, 4, HAT), (0, 4, KICK), (0, 4, SNARE))
    notes = notes_in(notation._beat_xml(hits, 1, 0))
    assert [n.find("instrument").get("id") for n in notes] == ["P1-I36", "P1-I38", "P1-I42"]
    assert [n.find("chord") is not None for n in notes] == [False, True, True]
    assert [n.find("duration").text for n in notes] == ["12"] * 3


def test_a_hit_quieter_than_the_ghost_velocity_is_parenthesized():
    loud, quiet = QNote(0, (0, 4), SNARE, 90), QNote(0, (2, 4), SNARE, 40)
    notes = notes_in(notation._beat_xml([loud, quiet], 1, 40))
    assert [n.find("notehead").get("parentheses") for n in notes] == [None, None]
    notes = notes_in(notation._beat_xml([loud, quiet], 1, 41))
    assert [n.find("notehead").get("parentheses") for n in notes] == [None, "yes"]


def tied(xml: list[str]) -> list[bool]:
    return [n.find("notations/tied") is not None for n in notes_in(xml)]


def test_after_gould_a_ringing_cymbal_before_a_rest_inside_the_beat_gets_an_open_tie():
    """In compound time one sixteenth after the first: five sixteenths are a quarter and a rest."""
    beat = notation.COMPOUND_BEAT
    hits = [QNote(0, (1, 6), CRASH, 90)]
    xml = notation._beat_xml(hits, 1, 0, beat=beat, gould=True)
    assert [sketch(n)["what"] for n in notes_in(xml)] == ["rest", "A", "rest"]
    assert tied(xml) == [False, True, False]
    assert tied(notation._beat_xml(hits, 1, 0, beat=beat)) == [False] * 3  # not after Gould


def test_after_gould_the_tie_depends_on_what_follows_the_cymbal_not_what_precedes_it():
    beat = notation.COMPOUND_BEAT
    crash_then_note = [QNote(0, (0, 6), CRASH, 90), QNote(0, (3, 6), SNARE, 90)]
    assert tied(notation._beat_xml(crash_then_note, 1, 0, beat=beat, gould=True)) == [False] * 2
    rest_then_crash = [QNote(0, (3, 6), CRASH, 90)]
    assert tied(notation._beat_xml(rest_then_crash, 1, 0, beat=beat, gould=True))[-1] is False
    # the cymbal is followed by a chord, though a rest comes at the end of the beat
    crash_chord_rest = [QNote(0, (0, 6), CRASH, 90), QNote(0, (1, 6), SNARE, 90)]
    xml = notation._beat_xml(crash_chord_rest, 1, 0, beat=beat, gould=True)
    assert [sketch(n)["what"] for n in notes_in(xml)] == ["A", "C", "rest"]
    assert tied(xml) == [False, False, False]


@pytest.mark.parametrize(
    ("rings", "pitch", "expected"),
    [(True, CRASH, True), (False, CRASH, False), (True, SNARE, False)],
)
def test_after_gould_the_last_note_of_a_beat_is_tied_when_a_rest_follows_the_beat(
    rings, pitch, expected
):
    xml = notation._beat_xml(hits_at((0, 4, pitch)), 1, 0, rings=rings, gould=True)
    assert tied(xml) == [expected]


def test_after_gould_an_open_hi_hat_is_a_cross_and_before_it_the_staffs_own_notehead():
    notes = notes_in(notation._beat_xml(hits_at((0, 4, OPEN_HAT)), 1, 0, gould=True))
    assert notes[0].find("notehead").text == "x"
    notes = notes_in(notation._beat_xml(hits_at((0, 4, OPEN_HAT)), 1, 0))
    assert notes[0].find("notehead").text == "circle-x"


def voice_notes(bar, hits, *, voice=1, merge=True, beat=12, rings=None):
    return notes_in(notation._voice_xml(bar, hits, voice, 0, merge, beat, rings))


def eighths(beat_index: int, *pitches: int) -> list[QNote]:
    return [QNote(beat_index, (s, 4), p, 90) for s, p in zip((0, 2), pitches, strict=True)]


def test_two_empty_beats_that_form_half_a_bar_are_one_half_rest_in_the_voice():
    notes = [sketch(n) for n in voice_notes([0, 1, 2, 3], {}, voice=2)]
    assert [(n["duration"], n["type"], n["voice"]) for n in notes] == [("24", "half", "2")] * 2


def test_a_bar_with_an_odd_number_of_beats_ends_in_a_quarter_rest():
    notes = [sketch(n) for n in voice_notes([0, 1, 2], {})]
    assert [(n["duration"], n["type"]) for n in notes] == [("24", "half"), ("12", "quarter")]


def test_without_merging_every_empty_beat_is_a_quarter_rest():
    notes = [sketch(n) for n in voice_notes([0, 1, 2, 3], {}, merge=False)]
    assert [n["duration"] for n in notes] == ["12"] * 4


def test_a_half_that_has_a_hit_is_not_a_half_rest():
    hits = {1: [QNote(1, (0, 4), KICK, 90)]}
    notes = [sketch(n) for n in voice_notes([0, 1, 2, 3], hits, voice=2)]
    assert [(n["what"], n["duration"]) for n in notes] == [
        ("rest", "12"),
        ("F", "12"),
        ("rest", "24"),
    ]


def test_two_beats_of_eighths_share_one_beam_across_the_beat_line():
    hits = {0: eighths(0, HAT, HAT), 1: eighths(1, HAT, HAT)}
    notes = voice_notes([0, 1], hits)
    assert [n.find("beam").text for n in notes] == ["begin", "continue", "continue", "end"]


def test_an_eighth_rest_and_an_eighth_open_a_beam_into_the_next_beat():
    hits = {0: [QNote(0, (2, 4), HAT, 90)], 1: eighths(1, HAT, HAT)}
    notes = voice_notes([0, 1], hits)
    assert [
        (sketch(n)["what"], n.find("beam").text if n.find("beam") is not None else None)
        for n in notes
    ] == [
        ("rest", None),
        ("G", "begin"),
        ("G", "continue"),
        ("G", "end"),
    ]


def test_beats_of_eighths_that_do_not_form_half_a_bar_are_beamed_one_beat_at_a_time():
    hits = {1: eighths(1, HAT, HAT), 2: eighths(2, HAT, HAT)}
    notes = voice_notes([0, 1, 2, 3], hits)
    assert [n.find("beam").text if n.find("beam") is not None else None for n in notes] == [
        None,
        "begin",
        "end",
        "begin",
        "end",
        None,
    ]


def test_after_gould_both_beats_of_a_beamed_pair_write_their_open_ties_and_open_hats():
    bar = [0, 1, 2, 3]
    hits = {
        2: [QNote(2, (0, 4), OPEN_HAT, 90), QNote(2, (2, 4), HAT, 90)],
        3: [QNote(3, (0, 4), HAT, 90), QNote(3, (2, 4), CRASH, 90)],
    }
    notes = voice_notes(bar, hits, rings=lambda i: i == 3)[1:]  # after the half rest
    assert [n.find("notehead").text for n in notes] == ["x", "x", "x", "x"]
    assert tied_notes(notes) == [False, False, False, True]
    assert notes[0].find("notations/technical") is not None


def tied_notes(notes: list[ET.Element]) -> list[bool]:
    return [n.find("notations/tied") is not None for n in notes]


def test_the_beat_that_ends_a_beamed_pair_asks_about_its_own_ring():
    """`rings` is asked about the beat of the second half, not the one before it."""
    asked = []

    def rings(i: int) -> bool:
        asked.append(i)
        return i == 3

    hits = {2: eighths(2, HAT, HAT), 3: [QNote(3, (0, 4), HAT, 90), QNote(3, (2, 4), CRASH, 90)]}
    notes = voice_notes([0, 1, 2, 3], hits, rings=rings)
    assert tied_notes(notes)[-1] is True
    assert 3 in asked


def test_a_bar_of_six_quarters_after_gould_rests_in_two_halves_of_three():
    notes = [sketch(n) for n in voice_notes([0, 1, 2, 3, 4, 5], {}, rings=lambda i: False)]
    assert [(n["duration"], n["type"], n["dots"]) for n in notes] == [("36", "half", 1)] * 2


def test_three_empty_beats_before_a_hit_in_a_bar_of_six_are_one_dotted_half_rest():
    hits = {4: [QNote(4, (0, 4), SNARE, 90)]}
    notes = [sketch(n) for n in voice_notes([0, 1, 2, 3, 4, 5], hits, rings=lambda i: False)]
    assert [(n["what"], n["duration"]) for n in notes] == [
        ("rest", "36"),
        ("rest", "12"),
        ("C", "12"),
        ("rest", "12"),
    ]


def test_a_hit_on_the_fourth_beat_of_a_bar_of_six_does_not_stop_the_first_three_resting_as_one():
    hits = {3: [QNote(3, (0, 4), SNARE, 90)]}
    notes = [
        sketch(n) for n in voice_notes([0, 1, 2, 3, 4, 5], hits, voice=2, rings=lambda i: False)
    ]
    assert [(n["what"], n["duration"], n["voice"]) for n in notes] == [
        ("rest", "36", "2"),
        ("C", "12", "2"),
        ("rest", "12", "2"),
        ("rest", "12", "2"),
    ]


def test_a_bar_of_six_with_hits_in_the_first_half_keeps_the_first_three_beats_as_notes():
    hits = {2: [QNote(2, (0, 4), SNARE, 90)]}
    notes = [sketch(n) for n in voice_notes([0, 1, 2, 3, 4, 5], hits, rings=lambda i: False)]
    assert [(n["what"], n["duration"]) for n in notes] == [
        ("rest", "12"),
        ("rest", "12"),
        ("C", "12"),
        ("rest", "36"),
    ]


def test_the_beat_of_a_voice_decides_the_length_of_its_notes_and_rests():
    hits = {0: eighths(0, HAT, HAT), 1: eighths(1, HAT, HAT)}
    notes = [sketch(n) for n in voice_notes([0, 1], hits, beat=24)]
    assert [n["duration"] for n in notes] == ["12"] * 4
    assert [sketch(n)["duration"] for n in voice_notes([0, 1, 2, 3], {}, beat=24)] == ["48", "48"]


# --- the whole sheet ---

HEADER = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
    '"http://www.musicxml.org/dtds/partwise.dtd">\n'
)


def grid_of(bars: int, per_bar: int = 4, step: float = 0.5) -> tuple[list[float], list[float]]:
    beats = [k * step for k in range(per_bar * bars + 1)]
    return beats, beats[:-1:per_bar]


def at(bar: int, quarter: int = 0, sixteenth: int = 0, *, per_bar: int = 4) -> float:
    """Seconds of a hit in a song with a beat every half second."""
    return (bar * per_bar + quarter) * 0.5 + sixteenth * 0.125


def groove_bar(bar: int, extra=()) -> list[tuple[float, int, int]]:
    notes = [(at(bar, q, s), HAT, 90) for q in range(4) for s in (0, 2)]
    notes += [(at(bar, 0), KICK, 100), (at(bar, 2), KICK, 100), (at(bar, 1), SNARE, 100)]
    return notes + list(extra)


def engraved(notes, bars: int = 4, **kw) -> notation.Engraving:
    beats, downbeats = grid_of(bars)
    return notation.engrave(notes, beats, downbeats, **kw)


def sheet_root(e: notation.Engraving) -> ET.Element:
    assert e.musicxml.startswith(HEADER + '<score-partwise version="4.0">')
    assert e.musicxml.endswith("</score-partwise>\n")
    return parse_clean(e.musicxml.split("\n", 2)[2])


def sheet_measures(e: notation.Engraving) -> list[ET.Element]:
    return sheet_root(e).findall("part/measure")


def song(bars: int) -> list[tuple[float, int, int]]:
    return sum((groove_bar(b) for b in range(bars)), [])


def barlines(measure: ET.Element) -> list[tuple[str, dict]]:
    return [
        (b.get("location"), {r.tag: r.attrib for r in b if r.tag == "repeat"})
        for b in measure.findall("barline")
    ]


def test_the_sheet_starts_with_the_declaration_and_doctype_of_musicxml_four():
    e = engraved(song(1), 1)
    assert e.musicxml.startswith(HEADER + '<score-partwise version="4.0"><work>')
    legend = notation.legend_musicxml([notation.STAFF[SNARE]], ["Snare"])
    assert legend.startswith(HEADER + '<score-partwise version="4.0"><part-list>')
    assert legend.endswith("</score-partwise>\n")


@pytest.mark.parametrize(
    "case",
    ["plain", "titled", "repeats", "gould", "gould-repeats", "compound", "silent", "simplified"],
)
def test_every_kind_of_sheet_has_nothing_but_elements_between_its_elements(case):
    notes = song(4)
    kw = {
        "plain": {},
        "titled": {"title": "A & B <1>", "artist": "C"},
        "repeats": {"repeats": True},
        "gould": {"style": "gould"},
        "gould-repeats": {"style": "gould", "repeats": True},
        "compound": {"divided_in": 3, "repeats": True},
        "silent": {},
        "simplified": {"simplify_bars": True, "repeats": True},
    }[case]
    if case == "silent":
        notes = [n for n in notes if not 2.0 <= n[0] < 6.0]  # two silent bars
    sheet_root(engraved(notes, 4, **kw))


def test_a_sheet_with_a_pickup_a_bar_of_another_length_and_phrases_is_well_formed():
    beats = [k * 0.5 for k in range(120)]
    lines = [1, *range(5, 61, 4), 64, *range(68, 119, 4)]
    notes = [(beats[b], KICK if i % 2 else SNARE, 90) for i, b in enumerate(range(0, 118, 2))]
    e = notation.engrave(notes, beats, [beats[b] for b in lines], repeats=True)
    root = sheet_root(e)
    assert root.find("part/measure").get("implicit") == "yes"
    assert [m.get("implicit") for m in root.findall("part/measure")].count("yes") == 1


def test_the_part_lists_each_pitch_as_an_instrument_with_its_midi_unpitched_number():
    notes = [(at(0), KICK, 90), (at(0, 1), SNARE, 90), (at(0, 2), 77, 90)]
    root = sheet_root(engraved(notes, 1))
    score = root.find("part-list/score-part")
    assert score.get("id") == "P1"
    assert score.find("part-name").text == "Drumset"
    assert [
        (i.get("id"), i.find("instrument-name").text) for i in score.findall("score-instrument")
    ] == [
        ("P1-I36", "GM 36"),
        ("P1-I38", "GM 38"),
        ("P1-I77", "GM 77"),
    ]
    midi = score.findall("midi-instrument")
    assert [
        (m.get("id"), m.find("midi-channel").text, m.find("midi-unpitched").text) for m in midi
    ] == [
        ("P1-I36", "10", "37"),
        ("P1-I38", "10", "39"),
        ("P1-I77", "10", "78"),
    ]
    assert [c.tag for c in score][:2] == ["part-name", "score-instrument"]


def test_title_and_artist_are_written_as_work_credits_and_composer():
    root = sheet_root(engraved(song(1), 1, title="A & B", artist="C <d>"))
    assert root.find("work/work-title").text == "A & B"
    assert root.find("identification/creator").attrib == {"type": "composer"}
    assert root.find("identification/creator").text == "C <d>"
    title, composer = root.findall("credit")
    assert title.find("credit-type").text == "title"
    assert title.find("credit-words").attrib == {
        "justify": "center",
        "valign": "top",
        "font-size": "20",
    }
    assert title.find("credit-words").text == "A & B"
    assert composer.find("credit-type").text == "composer"
    assert composer.find("credit-words").attrib == {"justify": "right", "valign": "bottom"}
    assert [c.tag for c in title] == ["credit-type", "credit-words"]
    assert [c.tag for c in root][:5] == ["work", "identification", "credit", "credit", "part-list"]


def test_without_an_artist_there_is_only_the_title_credit():
    root = sheet_root(engraved(song(1), 1, title="T"))
    assert [c.find("credit-type").text for c in root.findall("credit")] == ["title"]
    assert root.find("identification") is None


def test_the_first_bar_has_the_tempo_mark_then_divisions_key_time_and_clef():
    first = sheet_measures(engraved(song(2), 2))[0]
    assert [c.tag for c in first][:2] == ["direction", "attributes"]
    metronome = first.find("direction/direction-type/metronome")
    assert [(c.tag, c.text) for c in metronome] == [("beat-unit", "quarter"), ("per-minute", "120")]
    assert first.find("direction").get("placement") == "above"
    assert first.find("direction/sound").get("tempo") == "120"
    assert [(c.tag, c.text) for c in first.find("attributes")][:2] == [
        ("divisions", "12"),
        ("key", None),
    ]
    attributes = first.find("attributes")
    assert [c.tag for c in attributes] == ["divisions", "key", "time", "clef"]
    assert attributes.find("key/fifths").text == "0"
    assert [(c.tag, c.text) for c in attributes.find("time")] == [
        ("beats", "4"),
        ("beat-type", "4"),
    ]
    assert [(c.tag, c.text) for c in attributes.find("clef")] == [
        ("sign", "percussion"),
        ("line", "2"),
    ]


def test_compound_time_writes_a_dotted_quarter_beat_and_the_tempo_of_the_quarters():
    e = engraved(song(4), 4, divided_in=3)
    assert e.dotted and e.meter == (12, 8)
    first = sheet_measures(e)[0]
    metronome = first.find("direction/direction-type/metronome")
    assert [c.tag for c in metronome] == ["beat-unit", "beat-unit-dot", "per-minute"]
    assert metronome.find("per-minute").text == str(e.tempo)
    assert first.find("direction/sound").get("tempo") == str(round(1.5 * e.tempo))
    time = first.find("attributes/time")
    assert [(c.tag, c.text) for c in time] == [("beats", "12"), ("beat-type", "8")]


def test_hits_quieter_than_the_minimum_velocity_are_left_out():
    notes = [(at(0), KICK, 30), (at(0, 1), SNARE, 80)]
    e = engraved(notes, 1, min_velocity=50)
    assert e.notes == 1
    names = [
        i.find("instrument-name").text
        for i in sheet_root(e).findall("part-list/score-part/score-instrument")
    ]
    assert names == ["GM 38"]
    assert engraved(notes, 1).notes == 2


def test_only_the_pickup_bar_is_marked_implicit():
    beats = [k * 0.5 for k in range(10)]
    downbeats = [beats[1], beats[5]]
    e = notation.engrave([(0.0, KICK, 90), (2.0, KICK, 90)], beats, downbeats)
    flags = [m.get("implicit") for m in sheet_root(e).findall("part/measure")]
    assert flags == ["yes", None, None]
    assert [m.get("number") for m in sheet_root(e).findall("part/measure")] == ["0", "1", "2"]


def test_a_bar_with_only_feet_has_a_whole_bar_rest_in_the_hands_voice_and_then_the_feet():
    e = engraved([(at(0, 0), KICK, 90), (at(0, 2), KICK, 90)], 1)
    (bar,) = sheet_measures(e)
    tags = [c.tag for c in bar]
    assert tags[tags.index("note")] == "note" and tags.count("backup") == 1
    assert tags.index("backup") == tags.index("note") + 1  # the one rest, then back up
    rest = bar.find("note")
    assert rest.find("rest").get("measure") == "yes"
    assert (rest.find("duration").text, rest.find("voice").text) == ("48", "1")
    assert bar.find("backup/duration").text == "48"
    feet = [n for n in bar.findall("note")][1:]
    assert {n.find("voice").text for n in feet} == {"2"}


def test_a_bar_with_only_hands_has_no_second_voice():
    (bar,) = sheet_measures(engraved([(at(0, 1), SNARE, 90)], 1))
    assert bar.find("backup") is None
    assert {n.find("voice").text for n in bar.findall("note")} == {"1"}


def test_silent_bars_after_a_pickup_are_still_one_multi_measure_rest():
    beats = [k * 0.5 for k in range(26)]
    downbeats = [beats[1 + 4 * k] for k in range(6)]
    notes = [(0.0, SNARE, 90), (beats[1], KICK, 90), (beats[21], KICK, 90)]
    e = notation.engrave(notes, beats, downbeats)
    counts = [
        m.find("attributes/measure-style/multiple-rest")
        for m in sheet_root(e).findall("part/measure")
    ]
    assert [c.text if c is not None else None for c in counts] == [None, None, "4"] + [None] * 4


def test_silent_bars_are_never_written_between_repeat_signs():
    notes = song(1)
    e = engraved(notes, 4, repeats=True)
    measures = sheet_measures(e)
    assert [m.find("attributes/measure-style/multiple-rest") is not None for m in measures] == [
        False,
        True,
        False,
        False,
    ]
    assert not any(m.findall("barline") for m in measures)
    assert [b.written for b in e.bars] == [1, 2, 2, 2]


def test_a_run_of_equal_bars_is_one_bar_between_repeat_barlines_with_its_count_above():
    e = engraved(song(3), 3, repeats=True)
    (bar,) = sheet_measures(e)
    assert barlines(bar) == [
        ("left", {"repeat": {"direction": "forward"}}),
        ("right", {"repeat": {"direction": "backward", "times": "3"}}),
    ]
    assert [c.tag for c in bar][0] == "barline" and [c.tag for c in bar][-1] == "barline"
    assert bar.find("barline[@location='right']/bar-style").text == "light-heavy"
    assert bar.find("direction/direction-type/words").text == "3×"
    assert [b.written for b in e.bars] == [1, 1, 1]


def test_two_equal_bars_between_repeat_barlines_have_no_count_above():
    e = engraved(song(2), 2, repeats=True)
    (bar,) = sheet_measures(e)
    assert barlines(bar)[0][0] == "left"
    assert barlines(bar)[1] == ("right", {"repeat": {"direction": "backward", "times": "2"}})
    assert bar.find("direction/direction-type/words") is None


def test_after_gould_two_equal_bars_are_the_bar_and_one_repeat_sign():
    e = engraved(song(2), 2, repeats=True, style="gould")
    first, second = sheet_measures(e)
    assert not first.findall("barline") and not second.findall("barline")
    assert second.find("attributes/measure-style/measure-repeat").get("type") == "start"
    assert second.find("attributes/measure-style/measure-repeat").text == "1"
    assert first.find("attributes/measure-style") is None
    assert [b.written for b in e.bars] == [1, 2]


def test_after_gould_a_bar_that_is_not_repeated_has_no_sign_and_no_stop_after_it():
    e = engraved(song(3), 3, style="gould", repeats=True)
    assert "measure-repeat" in e.musicxml
    single = engraved(song(1), 1, style="gould", repeats=True)
    assert "measure-repeat" not in single.musicxml
    other = [(at(1, 1), SNARE, 90)]
    two = engraved(song(1) + other, 2, style="gould", repeats=True)
    assert "measure-repeat" not in two.musicxml


def test_after_gould_the_sign_stops_in_the_bar_after_the_run_and_the_next_bar_is_clean():
    notes = song(3) + [(at(3, 1), SNARE, 90)]
    measures = sheet_measures(engraved(notes, 4, style="gould", repeats=True))
    stops = [
        m.find("attributes/measure-style/measure-repeat[@type='stop']") is not None
        for m in measures
    ]
    starts = [
        m.find("attributes/measure-style/measure-repeat[@type='start']") is not None
        for m in measures
    ]
    assert starts == [False, True, False, False]
    assert stops == [False, False, False, True]


def test_the_time_signature_changes_where_the_bar_length_does_and_returns_with_the_usual_one():
    beats = [k * 0.5 for k in range(116)]
    marks = [*range(0, 52, 4), 51, *range(55, 112, 4)]
    notes = [(beats[b], KICK, 90) for b in range(0, 110, 2)]
    e = notation.engrave(notes, beats, [beats[b] for b in marks])
    times = [
        (m.get("number"), [c.text for c in m.find("attributes/time")])
        for m in sheet_root(e).findall("part/measure")
        if m.find("attributes/time") is not None
    ]
    assert times == [("1", ["4", "4"]), ("13", ["3", "4"]), ("14", ["4", "4"])]


def test_after_a_pickup_a_run_of_silent_bars_starting_with_the_first_full_bar_is_one_rest():
    beats = [k * 0.5 for k in range(26)]
    downbeats = [beats[1 + 4 * k] for k in range(6)]
    notes = [(0.0, SNARE, 90), (beats[21], KICK, 90)]  # a pickup hit; bars 1 to 5 silent
    e = notation.engrave(notes, beats, downbeats)
    runs = [
        m.find("attributes/measure-style/multiple-rest")
        for m in sheet_root(e).findall("part/measure")
    ]
    assert [r.text if r is not None else None for r in runs] == [None, "5"] + [None] * 5


def test_after_gould_a_cymbal_is_tied_only_when_the_next_beat_does_not_start_with_a_hit():
    notes = [
        (at(0, 0), CRASH, 90),  # beat 2 is hit on its downbeat: no tie, though beat 3 is empty
        (at(0, 1), HAT, 90),
        (at(0, 3), CRASH, 90),  # the bar ends: a rest follows
    ]
    e = engraved(notes, 1, style="gould")
    (bar,) = sheet_measures(e)
    tied = [
        (n.find("unpitched/display-step").text, n.find("notations/tied") is not None)
        for n in bar.findall("note")
        if n.find("rest") is None
    ]
    assert tied == [("A", False), ("G", False), ("A", True)]


def test_after_gould_a_cymbal_before_a_beat_that_starts_with_a_rest_is_tied_to_it():
    notes = [(at(0, 0), CRASH, 90), (at(0, 1, 2), HAT, 90), (at(0, 3), SNARE, 90)]
    (bar,) = sheet_measures(engraved(notes, 1, style="gould"))
    crash = next(n for n in bar.findall("note") if n.find("rest") is None)
    assert crash.find("notations/tied").get("type") == "let-ring"


def test_in_compound_time_six_beats_to_a_bar_are_not_paired_into_half_bar_rests():
    beats = [k * 0.5 for k in range(25)]
    e = notation.engrave([(0.0, SNARE, 90)], beats, beats[:-1:6], divided_in=3)
    first = sheet_measures(e)[0]
    notes = first.findall("note")
    assert [n.find("duration").text for n in notes] == ["18"] * 6
    four = notation.engrave([(0.0, SNARE, 90)], beats, beats[:-1:4], divided_in=3)
    assert [n.find("duration").text for n in sheet_measures(four)[0].findall("note")] == [
        "18",
        "18",
        "36",
    ]


def test_simplifying_adds_no_hit_beyond_the_last_beat_of_the_grid():
    """Bars 1 to 3 have a hit on beat 2; bar 4 has only its first beat in the grid."""
    beats = [k * 0.5 for k in range(14)]  # 13 intervals: bar 4 has beat 13 only
    start = [(at(b, 0), KICK, 90) for b in range(4)] + [(at(b, 0), SNARE, 90) for b in range(4)]
    start += [(at(b, 0), HAT, 90) for b in range(4)] + [(at(b, 0, 2), HAT, 90) for b in range(4)]
    start += [(at(b, 0, 1), HAT, 90) for b in range(4)]
    later = [(at(b, 1), KICK, 90) for b in range(3)]  # on beat 2 of bars 1 to 3
    notes = [n for n in start if n[0] < 6.5] + later
    plain = notation.engrave(notes, beats, beats[:-1:4])
    simple = notation.engrave(notes, beats, beats[:-1:4], simplify_bars=True)
    assert simple.notes == plain.notes


COMPOUND_BEAT_SECONDS = 0.5


def compound_bar(bar: int, extra=()) -> list[tuple[float, int, int]]:
    """Four dotted-quarter beats with a kick, then two sixteenths of the six in the beat."""
    notes = []
    for q in range(4):
        t = (bar * 4 + q) * COMPOUND_BEAT_SECONDS
        notes += [(t, KICK, 90), (t + COMPOUND_BEAT_SECONDS / 6, HAT, 90)]
        notes.append((t + 2 * COMPOUND_BEAT_SECONDS / 6, HAT, 90))
    return notes + list(extra)


def test_simplified_sixteenths_in_compound_time_keep_their_grid_of_six():
    beats, downbeats = grid_of(3)
    notes = sum((compound_bar(b) for b in range(3)), [])
    plain = notation.engrave(notes, beats, downbeats, divided_in=3)
    simple = notation.engrave(notes, beats, downbeats, divided_in=3, simplify_bars=True)
    assert plain.notes == 3 * 12
    assert simple.musicxml == plain.musicxml


def test_a_stray_hit_in_one_of_three_compound_bars_is_simplified_away():
    beats, downbeats = grid_of(3)
    notes = sum((compound_bar(b) for b in range(3)), [])
    notes.append((at(2, 1, 1), SNARE, 90))
    e = notation.engrave(notes, beats, downbeats, divided_in=3, simplify_bars=True)
    assert e.notes == 3 * 12


# --- the legend ---


def legend_root(positions, labels, **kw) -> ET.Element:
    xml = notation.legend_musicxml(positions, labels, **kw)
    assert xml.startswith(HEADER + '<score-partwise version="4.0">')
    return parse_clean(xml.split("\n", 2)[2])


def test_the_legend_has_one_measure_with_a_hidden_time_signature_of_one_beat_per_position():
    positions = [notation.STAFF[CRASH], notation.STAFF[SNARE], notation.STAFF[KICK]]
    root = legend_root(positions, ["Crash", "Snare", "Kick"])
    assert [c.tag for c in root] == ["part-list", "part"]
    name = root.find("part-list/score-part/part-name")
    assert (name.text, name.get("print-object")) == ("Legend", "no")
    (measure,) = root.findall("part/measure")
    assert measure.get("number") == "1"
    attributes = measure.find("attributes")
    assert [c.tag for c in attributes] == ["divisions", "key", "time", "clef"]
    assert attributes.find("divisions").text == "12"
    time = attributes.find("time")
    assert time.get("print-object") == "no"
    assert [(c.tag, c.text) for c in time] == [("beats", "3"), ("beat-type", "4")]
    assert [(c.tag, c.text) for c in attributes.find("clef")] == [
        ("sign", "percussion"),
        ("line", "2"),
    ]


def test_the_legend_writes_each_position_as_a_stemless_quarter_with_its_name_as_a_lyric():
    positions = [notation.STAFF[CRASH], notation.STAFF[SNARE]]
    root = legend_root(positions, ["Crash & ride", "Snare"])
    notes = root.findall("part/measure/note")
    assert [c.tag for c in notes[0]] == [
        "unpitched",
        "duration",
        "voice",
        "type",
        "stem",
        "notehead",
        "lyric",
    ]
    assert [
        (n.find("unpitched/display-step").text, n.find("unpitched/display-octave").text)
        for n in notes
    ] == [("A", "5"), ("C", "5")]
    assert [n.find("notehead").text for n in notes] == ["x", "normal"]
    assert {
        (n.find("duration").text, n.find("voice").text, n.find("type").text, n.find("stem").text)
        for n in notes
    } == {("12", "1", "quarter", "none")}
    lyric = notes[0].find("lyric")
    assert lyric.get("number") == "1"
    assert [(c.tag, c.text) for c in lyric] == [("syllabic", "single"), ("text", "Crash & ride")]


def test_an_empty_legend_still_has_a_one_beat_measure():
    root = legend_root([], [])
    assert root.find("part/measure/attributes/time/beats").text == "1"
    assert root.findall("part/measure/note") == []


def test_the_legend_marks_an_open_hi_hat_only_when_the_sheet_does():
    open_hat = notation.STAFF[OPEN_HAT]
    marked = legend_root([open_hat], ["Open"], open_hat_marked=True).find("part/measure/note")
    assert marked.find("notehead").text == "x"
    assert [c.tag for c in marked.find("notations/technical")] == ["open-string"]
    plain = legend_root([open_hat], ["Open"]).find("part/measure/note")
    assert plain.find("notehead").text == "circle-x"
    assert plain.find("notations") is None
    other = legend_root([notation.STAFF[HAT]], ["Hat"], open_hat_marked=True).find(
        "part/measure/note"
    )
    assert other.find("notehead").text == "x" and other.find("notations") is None
    ride_bell = legend_root([notation.STAFF[53]], ["Bell"], open_hat_marked=True).find(
        "part/measure/note"
    )
    assert ride_bell.find("notehead").text == "diamond"


# --- invariants ---

hit_times = st.lists(
    st.tuples(
        st.floats(min_value=-0.2, max_value=8.2, allow_nan=False),
        st.sampled_from([KICK, SNARE, HAT, CRASH, 77]),
        st.integers(min_value=0, max_value=127),
    ),
    max_size=40,
)


@settings(max_examples=120, deadline=None)
@given(hit_times, st.integers(min_value=0, max_value=100))
def test_quantized_hits_sit_on_a_slot_of_a_beat_of_the_grid_exactly_once(notes, min_velocity):
    beats = [k * 0.5 for k in range(17)]
    q = notation.quantize(notes, beats, min_velocity)
    assert q == sorted(q)
    assert len({(n.beat, n.position, n.pitch) for n in q}) == len(q)
    for n in q:
        slot, per_beat = n.position
        assert per_beat in notation.GRIDS
        assert 0 <= slot < per_beat
        assert 0 <= n.beat < len(beats) - 1
        assert n.velocity >= min_velocity


@settings(max_examples=60, deadline=None)
@given(hit_times, st.booleans())
def test_every_voice_of_every_bar_adds_up_to_the_length_of_the_bar(notes, simplify_bars):
    beats, downbeats = grid_of(4)
    e = notation.engrave(notes, beats, downbeats, simplify_bars=simplify_bars)
    for measure in sheet_measures(e):
        per_voice: dict[str, int] = {}
        for note in measure.findall("note"):
            if note.find("chord") is None:
                voice = note.find("voice").text
                per_voice[voice] = per_voice.get(voice, 0) + int(note.find("duration").text)
        assert set(per_voice) <= {"1", "2"}
        assert set(per_voice.values()) <= {48}


@settings(max_examples=80, deadline=None)
@given(
    st.lists(
        st.tuples(
            st.integers(0, 15),
            st.sampled_from([(0, 4), (1, 4), (2, 4), (3, 4), (1, 3)]),
            st.sampled_from([KICK, SNARE, HAT]),
        ),
        max_size=30,
    )
)
def test_simplifying_keeps_the_hits_in_bars_the_grid_and_the_order(spec):
    notes = [QNote(beat, pos, pitch, 90) for beat, pos, pitch in spec]
    bars = bars_of(4)
    out = notation.simplify(sorted(notes), bars, n_beats=16)
    assert out == sorted(out)
    assert all(0 <= n.beat < 16 for n in out)
    assert all(type(n.position[0]) is int and 0 <= n.position[0] < n.position[1] for n in out)
