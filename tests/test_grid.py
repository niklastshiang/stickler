"""Tests for scoring the end product: notes snapped to the beat grid like the sheet music."""

from dataclasses import replace
from pathlib import Path

import pytest

from stickler import grid
from stickler.notation import QNote
from stickler.runner import Record

BEATS = [0.0, 0.5, 1.0, 1.5, 2.0]  # 120 BPM


def test_grid_positions_map_back_to_times():
    q = [QNote(0, (0, 4), 36, 100), QNote(1, (2, 4), 38, 100), QNote(2, (1, 3), 42, 100)]
    assert grid.to_times(q, BEATS) == [(0.0, 36), (0.75, 38), (1.0 + 0.5 / 3, 42)]


def _record(track, trans="adtof", sep="none", error=None):
    return Record(
        "own",
        track,
        sep,
        trans,
        None,
        Path(f"{track}.mid"),
        {"seconds": 1.0},
        {"seconds": 2.0},
        error,
    )


def test_grid_records_for_the_configured_pipelines():
    records = [_record("a"), _record("b"), _record("a", trans="adt_str", sep="demucs")]
    beats = {("own", "a"): grid.BeatGrid(BEATS, [0.0, 2.0]), ("own", "b"): None}
    out = grid.grid_records(records, [("none", "adtof")], beats, read_notes=lambda p: [(0.02, 36)])
    assert [(r.track, r.transcriber, r.ok) for r in out] == [
        ("a", "adtof@grid", True),
        ("b", "adtof@grid", False),
    ]
    assert list(out[0].notes) == [(0.0, 36)] and "beats" in out[1].error
    assert out[0].transcriber_meta["seconds"] == 2.0


def test_a_part_at_half_tempo_is_snapped_to_the_sheet_s_beats():
    """SPEC.md "One beat level per song": on the tracked beats, 1 s apart from 12 s to 20 s, a
    sixteenth of the song (0.125 s) would have no place."""
    beats = [k * 0.5 for k in range(65) if not (24 < k < 40 and k % 2)]
    tracked = {("own", "a"): grid.BeatGrid(beats, [k * 2.0 for k in range(16)])}
    notes = [(14.13, 42), (15.0, 36)]
    out = grid.grid_records(
        [_record("a")],
        [("none", "adtof")],
        tracked,
        read_notes=lambda p: notes,
        consensus_params=grid.Consensus(0.8, 0.7, 0.0),
        simplify_bars=True,
    )
    assert [list(r.notes) for r in out] == [[(14.125, 42), (15.0, 36)]] * 3


def test_parse_grid_pipelines():
    assert grid.parse_pipelines(["none+adtof", "combo+quality"]) == [
        ("none", "adtof"),
        ("combo", "quality"),
    ]
    with pytest.raises(ValueError, match="separator\\+transcriber"):
        grid.parse_pipelines(["adtof"])


def _groove_bar(bar: int, *, skip_hh_on=None, extra=None):
    """4/4 bar of 4 beats: kick on 1 and 3, snare on 2 and 4, hi-hat eighths."""
    b0 = bar * 4
    notes = []
    for beat in range(4):
        notes.append(QNote(b0 + beat, (0, 4), 36 if beat % 2 == 0 else 38, 100))
        for slot in (0, 2):
            if (beat, slot) != skip_hh_on:
                notes.append(QNote(b0 + beat, (slot, 4), 42, 100))
    if extra:
        notes.append(QNote(b0 + extra[0], extra[1], extra[2], 100))
    return notes


def test_consensus_adds_a_hit_missing_in_one_of_many_equal_bars():
    notes = [
        n for bar in range(6) for n in _groove_bar(bar, skip_hh_on=(1, 2) if bar == 3 else None)
    ]
    downbeats = list(range(0, 24, 4))
    out = grid.consensus(notes, downbeats, similarity=0.7, add=0.6, remove=0.0)
    assert QNote(13, (2, 4), 42, 100) in out and len(out) == len(notes) + 1


def test_consensus_removes_a_lone_extra_hit_only_when_asked():
    notes = [
        n for bar in range(6) for n in _groove_bar(bar, extra=(1, (1, 4), 45) if bar == 2 else None)
    ]
    downbeats = list(range(0, 24, 4))
    kept = grid.consensus(notes, downbeats, similarity=0.7, add=1.1, remove=0.0)
    assert QNote(9, (1, 4), 45, 100) in kept
    removed = grid.consensus(notes, downbeats, similarity=0.7, add=1.1, remove=0.3)
    assert QNote(9, (1, 4), 45, 100) not in removed and len(removed) == len(notes) - 1


def test_consensus_leaves_dissimilar_bars_alone():
    fill = [QNote(20 + b, (s, 4), 45, 100) for b in range(4) for s in range(4)]
    notes = [n for bar in range(5) for n in _groove_bar(bar)] + fill
    out = grid.consensus(notes, list(range(0, 24, 4)), similarity=0.7, add=0.6, remove=0.3)
    assert sorted(out) == sorted(notes)


def test_triplet_and_sixteenth_positions_are_compared_on_one_grid():
    assert grid._slot((2, 4)) == grid._slot((6, 12)) and grid._slot((1, 3)) == 4


def test_grid_records_add_a_consensus_variant():
    beats = [i * 0.5 for i in range(25)]  # 24 beats, 6 bars of 4/4
    notes = [(b * 0.5, 36) for b in range(24) if b != 13]  # kick on every beat, one missed
    params = grid.Consensus(similarity=0.7, add=0.6, remove=0.0)
    out = grid.grid_records(
        [_record("a")],
        [("none", "adtof")],
        {("own", "a"): grid.BeatGrid(beats, [i * 2.0 for i in range(6)])},
        read_notes=lambda p: notes,
        consensus_params=params,
    )
    assert [r.transcriber for r in out] == ["adtof@grid", "adtof@rep"]
    assert len(out[0].notes) == 23 and len(out[1].notes) == 24


def test_downbeat_times_become_beat_indices():
    assert grid.downbeat_indices([0.0, 0.5, 1.0, 1.5, 2.0], [0.02, 0.98]) == [0, 2]


def test_consensus_never_adds_beyond_the_last_beat():
    # 5 full bars plus a last bar with only 2 of its 4 beats tracked
    notes = [n for bar in range(5) for n in _groove_bar(bar)] + _groove_bar(5)[:6]
    out = grid.consensus(
        notes, list(range(0, 24, 4)), similarity=0.0, add=0.5, remove=0.0, n_beats=22
    )
    assert max(n.beat for n in out) < 22


def test_grid_records_add_a_simplified_variant():
    beats = [i * 0.5 for i in range(25)]  # 24 beats, 6 bars of 4/4
    hats = [(e * 0.25, 42) for e in range(48)]  # hi-hat eighths
    notes = [(b * 0.5, 36) for b in range(24) if b != 13] + hats  # kick per beat, one missed
    out = grid.grid_records(
        [_record("a")],
        [("none", "adtof")],
        {("own", "a"): grid.BeatGrid(beats, [i * 2.0 for i in range(6)])},
        read_notes=lambda p: notes,
        simplify_bars=True,
    )
    assert [r.transcriber for r in out] == ["adtof@grid", "adtof@simple"]
    assert len(out[0].notes) == 71 and len(out[1].notes) == 72


def test_simplified_variant_of_a_failed_record_keeps_the_error():
    out = grid.grid_records(
        [_record("a", error="boom")], [("none", "adtof")], {}, lambda p: [], simplify_bars=True
    )
    assert [(r.transcriber, r.error) for r in out] == [
        ("adtof@grid", "boom"),
        ("adtof@simple", "boom"),
    ]


# --- the bar layout and the helpers of the consensus ---------------------------------------


def test_the_last_bar_is_as_long_as_the_one_before_or_runs_to_the_last_note():
    assert grid._bars([0, 4, 8], 9) == [(0, 4), (4, 4), (8, 4)]
    assert grid._bars([0, 4, 6], 7) == [(0, 4), (4, 2), (6, 2)]
    assert grid._bars([2], 5) == [(2, 4)]  # a single downbeat: up to the last note


def test_a_bar_that_starts_on_the_last_note_is_still_a_bar():
    assert grid._bars([0, 4], 4) == [(0, 4), (4, 4)]
    assert grid._bars([0, 4], 3) == [(0, 4)]


def test_without_downbeats_there_are_no_bars_and_the_notes_stay():
    notes = [QNote(0, (0, 4), 36, 100), QNote(3, (2, 4), 38, 100)]
    assert grid._bars([], 3) == []
    assert grid.consensus(notes, [], similarity=0.5, add=0.5, remove=0.5) == notes


def test_unsorted_and_repeated_downbeats_give_the_same_bars():
    assert grid._bars([8, 0, 4, 4], 9) == grid._bars([0, 4, 8], 9)


@pytest.mark.parametrize(
    ("slot", "position"),
    [(0, (0, 4)), (3, (1, 4)), (6, (2, 4)), (4, (1, 3)), (8, (2, 3)), (1, (1, 12)), (5, (5, 12))],
)
def test_a_slot_becomes_the_coarsest_position_that_holds_it(slot, position):
    assert grid._position(slot) == position
    assert all(type(x) is int for x in grid._position(slot))


def test_positions_survive_the_trip_through_slots():
    for position in [(0, 4), (1, 4), (3, 4), (1, 3), (2, 3)]:
        assert grid._position(grid._slot(position)) == position
        assert type(grid._slot(position)) is int


def test_the_similarity_of_two_bars_is_their_jaccard_index():
    a, b = {(0, 0, 36), (1, 0, 38)}, {(0, 0, 36), (2, 0, 42)}
    assert grid._similarity(a, b) == pytest.approx(1 / 3)
    assert grid._similarity(a, a) == 1.0
    assert grid._similarity(a, set()) == 0.0
    assert grid._similarity(set(), set()) == 1.0  # two empty bars are the same bar


_ERASE = {"similarity": 1.0, "add": 1.1, "remove": 1.0}  # bars equal in every hit lose them all


def _equal_bars(count):
    notes = [n for bar in range(count) for n in _groove_bar(bar)]
    return notes, list(range(0, 4 * count, 4))


def test_a_group_of_exactly_three_bars_is_corrected():
    notes, downbeats = _equal_bars(3)
    assert grid.consensus(notes, downbeats, **_ERASE) == []


def test_a_bar_needs_at_least_two_similar_ones_to_be_corrected():
    notes, downbeats = _equal_bars(2)
    out = grid.consensus(notes, downbeats, **_ERASE)
    assert out == sorted(notes)


def test_a_lone_bar_does_not_stop_the_correction_of_the_bars_after_it():
    fill = [QNote(b, (s, 4), 45, 100) for b in range(4) for s in range(4)]
    notes, downbeats = _equal_bars(3)
    shifted = [QNote(n.beat + 4, n.position, n.pitch, n.velocity) for n in notes]
    out = grid.consensus(fill + shifted, [0, *(d + 4 for d in downbeats)], **_ERASE)
    assert out == sorted(fill)


def test_a_hit_every_similar_bar_has_is_removed_when_remove_is_one():
    notes, downbeats = _equal_bars(4)
    assert grid.consensus(notes, downbeats, **_ERASE) == []


def test_a_hit_with_exactly_the_add_share_is_added():
    notes = [
        n for bar in range(4) for n in _groove_bar(bar, skip_hh_on=(1, 2) if bar == 3 else None)
    ]
    out = grid.consensus(notes, list(range(0, 16, 4)), similarity=0.5, add=0.75, remove=0.0)
    assert QNote(13, (2, 4), 42, 100) in out and len(out) == len(notes) + 1
    out = grid.consensus(notes, list(range(0, 16, 4)), similarity=0.5, add=0.76, remove=0.0)
    assert len(out) == len(notes)


# --- records through the grid: what is kept, what is read, how far the grid reaches --------


def test_records_of_other_pipelines_are_skipped_not_the_rest():
    records = [_record("a", trans="adt_str", sep="demucs"), _record("a")]
    beats = {("own", "a"): grid.BeatGrid(BEATS, [0.0])}
    out = grid.grid_records(records, [("none", "adtof")], beats, lambda p: [(0.0, 36)])
    assert [(r.separator, r.transcriber) for r in out] == [("none", "adtof@grid")]


def test_notes_in_memory_are_snapped_without_reading_the_midi_file():
    def read(path):
        raise AssertionError("the file must not be read")

    record = replace(_record("a"), notes=((0.02, 36),))
    beats = {("own", "a"): grid.BeatGrid(BEATS, [0.0])}
    (out,) = grid.grid_records([record], [("none", "adtof")], beats, read)
    assert out.notes == ((0.0, 36),)


def test_a_snapped_record_keeps_the_identity_and_metadata_of_its_original():
    record = replace(
        _record("a", sep="demucs"),
        stem=Path("stem.wav"),
        midi=Path("a.mid"),
        separator_meta={"seconds": 7.0},
    )
    beats = {("own", "a"): grid.BeatGrid(BEATS, [0.0])}
    (out,) = grid.grid_records([record], [("demucs", "adtof")], beats, lambda p: [])
    assert (out.dataset, out.track, out.separator, out.transcriber) == (
        "own",
        "a",
        "demucs",
        "adtof@grid",
    )
    assert (out.stem, out.midi) == (Path("stem.wav"), Path("a.mid"))
    assert out.separator_meta == {"seconds": 7.0} and out.transcriber_meta == {"seconds": 2.0}


def _tracked(n_intervals, notes):
    beats = [i * 0.5 for i in range(n_intervals + 1)]
    downbeats = [i * 2.0 for i in range((n_intervals + 3) // 4)]
    return {("own", "a"): grid.BeatGrid(beats, downbeats)}, notes


def test_the_consensus_variant_adds_up_to_the_last_tracked_beat_and_no_further():
    # 22 tracked beat intervals: the last bar has only beats 20 and 21 (and 21 has no hit)
    beats, notes = _tracked(22, [(b * 0.5, 36) for b in range(21)])
    params = grid.Consensus(similarity=0.2, add=0.5, remove=0.0)
    out = grid.grid_records(
        [_record("a")], [("none", "adtof")], beats, lambda p: notes, consensus_params=params
    )
    voted = out[1].notes
    assert [t for t, _ in voted] == [b * 0.5 for b in range(22)]


def test_the_simplified_variant_adds_up_to_the_last_tracked_beat_and_no_further():
    """Six bars of 5/4; the tracker stops one beat into the last bar's end, which a kick on
    every beat would otherwise be copied into."""
    beats = [i * 0.5 for i in range(30)]  # 29 beat intervals
    downbeats = [i * 2.5 for i in range(6)]
    notes = [(b * 0.5, 36) for b in range(29)]
    out = grid.grid_records(
        [_record("a")],
        [("none", "adtof")],
        {("own", "a"): grid.BeatGrid(beats, downbeats)},
        lambda p: notes,
        simplify_bars=True,
    )
    assert [t for t, _ in out[1].notes] == [b * 0.5 for b in range(29)]


def test_grid_records_move_notes_onto_the_grid_and_drop_those_outside_the_beats():
    notes = [(0.02, 36), (0.76, 38), (1.13, 42), (3.0, 36)]  # 1.13 → nearest sixteenth 1.125
    beats = {("own", "a"): grid.BeatGrid(BEATS, [0.0])}
    (out,) = grid.grid_records([_record("a")], [("none", "adtof")], beats, lambda p: notes)
    assert list(out.notes) == [(0.0, 36), (0.75, 38), (1.125, 42)]
    (out,) = grid.grid_records([_record("a")], [("none", "adtof")], beats, lambda p: [(3.0, 36)])
    assert list(out.notes) == []
