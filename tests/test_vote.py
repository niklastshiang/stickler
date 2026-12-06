"""Tests for voting across pipelines: a hit counts if at least k of n pipelines detect it."""

from pathlib import Path

import pytest

from stickler import vote
from stickler.classes import Scheme
from stickler.runner import Record

SCHEME = Scheme("5", {"KD": frozenset({35, 36}), "SD": frozenset({38}), "HH": frozenset({42})})


def test_two_of_three_agree():
    a = [(1.000, 36), (2.000, 38)]
    b = [(1.010, 35), (3.000, 42)]
    c = [(0.990, 36), (2.020, 38)]
    out = vote.vote([a, b, c], min_agree=2, scheme=SCHEME)
    assert [round(t, 3) for t, _ in out] == [1.0, 2.01]
    assert [p for _, p in out] == [36, 38]  # most common pitch of the cluster


def test_far_apart_hits_do_not_agree():
    out = vote.vote([[(1.0, 36)], [(1.06, 36)]], min_agree=2, scheme=SCHEME)
    assert out == []


def test_one_pipeline_cannot_vote_twice():
    out = vote.vote([[(1.0, 36), (1.01, 36)], [(5.0, 36)]], min_agree=2, scheme=SCHEME)
    assert out == []


def test_classes_vote_separately():
    out = vote.vote([[(1.0, 36)], [(1.0, 38)]], min_agree=2, scheme=SCHEME)
    assert out == []


def test_parse_votes():
    (v,) = vote.parse_votes({"v": {"pipelines": ["none+adtof", "demucs+adt_str"], "min_agree": 2}})
    assert v == vote.Vote("v", (("none", "adtof"), ("demucs", "adt_str")), 2)
    with pytest.raises(ValueError, match="min_agree"):
        vote.parse_votes({"v": {"pipelines": ["none+adtof"], "min_agree": 2}})


def _rec(sep, trans, notes, error=None):
    return Record(
        "own",
        "t",
        sep,
        trans,
        None,
        Path("x.mid"),
        {"seconds": 1.0},
        {"seconds": 2.0},
        error,
        tuple(notes),
    )


def test_vote_records():
    records = [_rec("none", "adtof", [(1.0, 36)]), _rec("demucs", "adt_str", [(1.01, 36)])]
    v = vote.Vote("v", (("none", "adtof"), ("demucs", "adt_str")), 2)
    (out,) = vote.vote_records(records, [v], SCHEME, read_notes=lambda p: [])
    assert (out.separator, out.transcriber, out.ok) == ("vote", "v", True)
    assert len(out.notes) == 1 and out.transcriber_meta["seconds"] == 4.0
    records[1] = _rec("demucs", "adt_str", [], error="boom")
    (out,) = vote.vote_records(records, [v], SCHEME, read_notes=lambda p: [])
    assert not out.ok


def test_a_hit_exactly_one_window_later_is_in_the_group():
    out = vote.vote([[(0.0, 36)], [(vote.WINDOW, 36)]], min_agree=2, scheme=SCHEME)
    assert out == [(vote.WINDOW / 2, 36)]


def test_a_vote_without_pipelines_or_min_agree_is_rejected():
    with pytest.raises(ValueError, match="min_agree"):
        vote.parse_votes({"v": {"min_agree": 1}})
    with pytest.raises(ValueError, match="min_agree"):
        vote.parse_votes({"v": {"pipelines": ["none+adtof"]}})


def test_min_agree_may_be_one_and_at_most_the_number_of_pipelines():
    (v,) = vote.parse_votes({"v": {"pipelines": ["none+adtof"], "min_agree": 1}})
    assert v.min_agree == 1
    with pytest.raises(ValueError, match="min_agree"):
        vote.parse_votes({"v": {"pipelines": ["none+adtof"], "min_agree": 0}})


def test_a_malformed_pipeline_names_the_vote_and_the_entry():
    with pytest.raises(ValueError, match="vote v.*adtof"):
        vote.parse_votes({"v": {"pipelines": ["adtof"], "min_agree": 1}})


def test_tracks_without_any_of_the_pipelines_are_skipped_not_the_rest():
    records = [
        Record("own", "t1", "other", "x", None, None, {}, {}, None, ((1.0, 36),)),
        Record("own", "t2", "none", "adtof", None, None, {}, {}, None, ((1.0, 36),)),
    ]
    v = vote.Vote("v", (("none", "adtof"),), 1)
    out = vote.vote_records(records, [v], SCHEME, read_notes=lambda p: [])
    assert [(r.track, r.ok) for r in out] == [("t2", True)]


def test_a_failed_vote_names_the_bad_pipelines_and_has_no_notes():
    records = [_rec("none", "adtof", [(1.0, 36)]), _rec("demucs", "adt_str", [], error="boom")]
    v = vote.Vote("v", (("none", "adtof"), ("demucs", "adt_str"), ("x", "y")), 2)
    (out,) = vote.vote_records(records, [v], SCHEME, read_notes=lambda p: [])
    assert out.notes is None and "demucs+adt_str" in out.error and "x+y" in out.error


def _meta_rec(sep, trans, sep_meta, trans_meta):
    return Record("own", "t", sep, trans, None, None, sep_meta, trans_meta, None, ((1.0, 36),))


def test_a_vote_costs_every_separator_once_and_every_transcriber():
    records = [
        _meta_rec("none", "a", {"seconds": 0.5}, {"seconds": 1.0}),
        _meta_rec("demucs", "b", {"seconds": 2.0}, {"seconds": 3.0}),
        _meta_rec("demucs", "c", {"seconds": 2.0}, {"seconds": 4.0}),
    ]
    v = vote.Vote("v", (("none", "a"), ("demucs", "b"), ("demucs", "c")), 2)
    (out,) = vote.vote_records(records, [v], SCHEME, read_notes=lambda p: [])
    assert out.separator_meta == {"seconds": 2.5}
    assert out.transcriber_meta == {"seconds": 8.0}


def test_parts_without_timings_cost_nothing():
    records = [_meta_rec("none", "a", None, None), _meta_rec("demucs", "b", {}, {})]
    v = vote.Vote("v", (("none", "a"), ("demucs", "b"), ("x", "y")), 2)
    (out,) = vote.vote_records(records, [v], SCHEME, read_notes=lambda p: [])
    assert out.separator_meta == {"seconds": 0.0} and out.transcriber_meta == {"seconds": 0.0}
