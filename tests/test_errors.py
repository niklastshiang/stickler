"""Tests for the error breakdown: missed, invented, confused and off-time hits."""

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from stickler import errors, evaluate
from stickler.classes import Onsets


def onsets(**by_class):
    return Onsets({c: np.asarray(t, dtype=float) for c, t in by_class.items()})


def test_matched_hits_are_no_errors():
    b = errors.categorise(onsets(KD=[1.0, 2.0]), onsets(KD=[1.01, 2.02]))
    assert b.per_class["KD"].tp == 2
    assert b.counts("KD") == {
        "tp": 2,
        "missed": 0,
        "invented": 0,
        "off_time": 0,
        "confused_ref": 0,
        "confused_est": 0,
    }


def test_unmatched_hits_are_missed_and_invented():
    b = errors.categorise(onsets(SD=[1.0]), onsets(SD=[3.0]))
    assert b.per_class["SD"].missed == (1.0,) and b.per_class["SD"].invented == (3.0,)


def test_another_drum_at_the_same_moment_is_a_confusion():
    b = errors.categorise(onsets(HH=[1.0]), onsets(CY=[1.01]))
    assert b.confused == (errors.Confusion("HH", "CY", 1.0, 1.01),)
    assert b.counts("HH")["missed"] == 0 and b.counts("CY")["invented"] == 0
    assert b.counts("HH")["confused_ref"] == 1 and b.counts("CY")["confused_est"] == 1


def test_same_drum_50_to_100_ms_away_is_off_time():
    b = errors.categorise(onsets(SD=[1.0, 5.0]), onsets(SD=[1.07, 5.12]))
    assert b.per_class["SD"].off_time == ((1.0, 1.07),)
    assert b.per_class["SD"].missed == (5.0,) and b.per_class["SD"].invented == (5.12,)


def test_each_hit_is_confused_at_most_once():
    b = errors.categorise(onsets(HH=[1.0]), onsets(CY=[1.0], TT=[1.02]))
    assert len(b.confused) == 1
    assert b.counts("CY")["invented"] + b.counts("TT")["invented"] == 1


def test_confusion_comes_before_off_time():
    b = errors.categorise(onsets(SD=[1.0]), onsets(HH=[1.0], SD=[1.08]))
    assert b.confused == (errors.Confusion("SD", "HH", 1.0, 1.0),)
    assert b.per_class["SD"].off_time == () and b.per_class["SD"].invented == (1.08,)


def test_confusions_are_paired_as_many_as_possible_not_greedily():
    # nearest first would pair the kick at 1.00 with the hi-hat at 1.04 (40 ms, nearer than
    # 45 ms) and leave the kick at 1.08 without its only partner
    b = errors.categorise(onsets(KD=[1.0, 1.08]), onsets(HH=[0.955, 1.04]))
    assert sorted((c.ref_time, c.est_time) for c in b.confused) == [(1.0, 0.955), (1.08, 1.04)]


def test_a_class_only_the_model_has():
    b = errors.categorise(onsets(KD=[1.0]), onsets(KD=[1.0], TT=[2.0]))
    assert b.counts("TT")["invented"] == 1 and b.counts("TT")["tp"] == 0


@pytest.mark.parametrize("seed", range(20))
def test_categories_add_up_to_the_scores_errors(seed):
    rng = np.random.default_rng(seed)
    classes = ["KD", "SD", "TT", "HH", "CY"]
    ref = onsets(**{c: np.sort(rng.uniform(0, 10, rng.integers(0, 30))) for c in classes})
    est = onsets(**{c: np.sort(rng.uniform(0, 10, rng.integers(0, 30))) for c in classes})
    b = errors.categorise(ref, est)
    scores = evaluate.score(ref, est)
    for c in classes:
        k, prf = b.counts(c), scores.per_class[c]
        assert k["tp"] == prf.tp
        assert k["missed"] + k["off_time"] + k["confused_ref"] == prf.fn
        assert k["invented"] + k["off_time"] + k["confused_est"] == prf.fp


def test_count_rows_split_confusions_by_the_drum_written_instead():
    b = errors.categorise(onsets(HH=[1.0, 2.0, 3.0]), onsets(CY=[1.0, 2.0], SD=[3.0]))
    (hh,) = [r for r in errors.count_rows(b, ["KD", "SD", "HH", "CY"]) if r["class"] == "HH"]
    assert hh["confused_ref"] == 3 and hh["ref_as_CY"] == 2 and hh["ref_as_SD"] == 1
    assert hh["ref_as_KD"] == 0 and hh["ref_as_HH"] == 0


def test_every_error_becomes_a_spot_with_the_side_that_claims_the_hit():
    b = errors.categorise(onsets(SD=[1.0, 5.0], HH=[3.0]), onsets(SD=[5.07, 7.0], CY=[3.0]))
    spots = errors.spots({("own", "song", "none+adtof"): b})
    got = sorted((s.time, s.cls, s.side) for s in spots)
    assert got == [
        (1.0, "SD", "ref"),  # missed
        (3.0, "CY", "est"),  # confused: the model wrote a cymbal ...
        (3.0, "HH", "ref"),  # ... where the reference has a hi-hat
        (5.0, "SD", "ref"),  # off time: both sides
        (5.07, "SD", "est"),
        (7.0, "SD", "est"),  # invented
    ]
    assert all(s.song == "song" and s.pipelines == frozenset({"none+adtof"}) for s in spots)


def test_spots_of_several_pipelines_are_merged():
    ref = onsets(KD=[1.0])
    fast = errors.categorise(ref, onsets(KD=[], HH=[2.0]))
    quality = errors.categorise(ref, onsets(KD=[], HH=[2.0], TT=[4.0]))
    spots = errors.spots({("own", "s", "fast"): fast, ("own", "s", "quality"): quality})
    by = {(s.time, s.cls): s.pipelines for s in spots}
    assert by[(1.0, "KD")] == by[(2.0, "HH")] == frozenset({"fast", "quality"})
    assert by[(4.0, "TT")] == frozenset({"quality"})


def _many_spots():
    return [
        errors.Spot(f"song{k % 3}", float(k), cls, side, frozenset({"p"}))
        for cls in ("KD", "SD", "TT", "HH", "CY")
        for side in ("ref", "est")
        for k in range(30)
    ] + [errors.Spot("song0", 99.0, "TT", "est", frozenset({"p"}))]


def test_the_sample_has_the_same_number_of_spots_per_class_and_side():
    sample = errors.draw_sample(_many_spots(), per_class_side=10, seed=1)
    assert len(sample) == 100 and len(set(sample)) == 100
    for cls in ("KD", "SD", "TT", "HH", "CY"):
        for side in ("ref", "est"):
            assert sum(s.cls == cls and s.side == side for s in sample) == 10


def test_the_sample_is_reproducible_and_shuffled():
    spots = _many_spots()
    first = errors.draw_sample(spots, per_class_side=10, seed=1)
    assert errors.draw_sample(list(reversed(spots)), per_class_side=10, seed=1) == first
    assert errors.draw_sample(spots, per_class_side=10, seed=2) != first
    assert [s.cls for s in first[:10]] != ["KD"] * 10  # classes are mixed, not in blocks


def test_a_small_group_is_taken_whole():
    spots = [errors.Spot("s", 1.0, "TT", "ref", frozenset({"p"}))]
    assert errors.draw_sample(spots, per_class_side=10, seed=1) == spots


def _judged(cls, side, verdicts, pipelines=("fast",)):
    return [
        (errors.Spot("s", float(k), cls, side, frozenset(pipelines)), v)
        for k, v in enumerate(verdicts)
    ]


COUNTS = {"SD": evaluate.PRF(tp=8, fp=2, fn=2)}


def test_correction_by_hand():
    judged = _judged("SD", "ref", ["no", "no", "yes", "yes"])
    judged += _judged("SD", "est", ["yes", "no", "no", "no"])
    c = errors.correct(COUNTS, judged, "fast")["SD"]
    assert c.measured == pytest.approx(0.8)
    assert (c.r_ref, c.r_est) == (0.5, 0.25)
    assert c.corrected == pytest.approx(17 / 19.5)  # tp 8.5, fp 1.5, fn 1
    assert (c.n_ref, c.n_est, c.unclear) == (4, 4, 0)


def test_without_verdicts_nothing_is_corrected():
    c = errors.correct(COUNTS, [], "fast")["SD"]
    assert c.corrected == c.measured == c.low == c.high and c.r_ref is None


def test_only_the_pipelines_own_spots_count():
    judged = _judged("SD", "ref", ["no", "no"], pipelines=("quality",))
    assert errors.correct(COUNTS, judged, "fast")["SD"].corrected == pytest.approx(0.8)


def test_unclear_is_left_out_but_bounds_count_it_either_way():
    judged = _judged("SD", "ref", ["no", "yes", "unclear", "unclear"])
    c = errors.correct(COUNTS, judged, "fast")["SD"]
    assert c.r_ref == 0.5 and c.unclear == 2
    as_ref_errors = 16 / (16 + 2 + 2 * (1 - 3 / 4))  # unclear = "no": 3 of 4 reference errors
    as_model_errors = 16 / (16 + 2 + 2 * (1 - 1 / 4))
    assert (c.bound_low, c.bound_high) == pytest.approx((as_model_errors, as_ref_errors))


def test_unanimous_verdicts_leave_no_room_for_the_bootstrap():
    c = errors.correct(COUNTS, _judged("SD", "ref", ["no"] * 5), "fast")["SD"]
    assert c.low == pytest.approx(c.corrected) == pytest.approx(c.high)


def test_bootstrap_interval_contains_the_estimate_and_is_reproducible():
    judged = _judged("SD", "ref", ["no", "yes"] * 5) + _judged("SD", "est", ["yes", "no", "no"])
    a = errors.correct(COUNTS, judged, "fast")["SD"]
    assert a.low < a.corrected < a.high
    assert errors.correct(COUNTS, judged, "fast")["SD"] == a


def test_macro_is_the_mean_over_classes_with_reference_hits():
    counts = {**COUNTS, "TT": evaluate.PRF(tp=1, fp=1, fn=0), "CY": evaluate.PRF(0, 3, 0)}
    c = errors.correct(counts, _judged("SD", "ref", ["no", "yes"]), "fast")
    expected = (c["SD"].corrected + c["TT"].corrected) / 2  # CY has no reference hits
    assert c["macro"].corrected == pytest.approx(expected)
    assert c["macro"].measured == pytest.approx((0.8 + 2 / 3) / 2)


def test_a_class_whose_only_reference_hits_were_wrong_is_perfect():
    # the reference claims one snare the model rightly left out: nothing to find, nothing found
    counts = {"SD": evaluate.PRF(tp=0, fp=0, fn=1)}
    assert errors.correct(counts, _judged("SD", "ref", ["no"]), "fast")["SD"].corrected == 1.0


def test_a_class_nobody_wrote_has_no_counts():
    b = errors.categorise(onsets(KD=[1.0]), onsets(KD=[1.0]))
    assert b.counts("TT") == dict.fromkeys(b.counts("KD"), 0)


def test_pool_adds_the_counts_of_rows_with_the_same_keys():
    rows = [
        {"pipeline": "p", "class": "KD", "tp": 2, "missed": 1, "label": "x"},
        {"pipeline": "p", "class": "KD", "tp": 3, "missed": 0, "label": "y"},
        {"pipeline": "p", "class": "SD", "tp": 5, "missed": 4, "label": "z"},
    ]
    assert errors.pool(rows) == [
        {"pipeline": "p", "class": "KD", "tp": 5, "missed": 1},
        {"pipeline": "p", "class": "SD", "tp": 5, "missed": 4},
    ]


def test_claims_a_tenth_of_a_millisecond_apart_are_one_spot():
    def breakdown(time):
        return errors.Breakdown({"KD": errors.ClassErrors(0, (time,), (), ())}, ())

    both = errors.spots(
        {("own", "s", "fast"): breakdown(1.00001), ("own", "s", "quality"): breakdown(1.00004)}
    )
    assert [(s.time, s.pipelines) for s in both] == [(1.0, frozenset({"fast", "quality"}))]
    apart = errors.spots(
        {("own", "s", "fast"): breakdown(1.0), ("own", "s", "quality"): breakdown(1.0002)}
    )
    assert [s.time for s in apart] == [1.0, 1.0002]


def _best_pairing(fns, fps, window):
    """Size of a maximum one-to-one pairing by trying every assignment."""
    ok = [[j for j, (u, k) in enumerate(fps) if k != c and abs(u - t) <= window] for t, c in fns]

    def best(i, used):
        if i == len(fns):
            return 0
        return max(
            [best(i + 1, used)] + [1 + best(i + 1, used | {j}) for j in ok[i] if j not in used]
        )

    return best(0, frozenset())


_events = st.lists(
    st.tuples(st.integers(0, 12).map(lambda k: k / 100), st.sampled_from("ABC")), max_size=6
)


@settings(max_examples=150, deadline=None)
@given(fns=_events, fps=_events)
def test_confusions_are_a_maximum_one_to_one_pairing_of_different_drums_in_the_window(fns, fps):
    fns, fps = sorted(fns), sorted(fps)
    paired = errors._pair_confusions(fns, fps, 0.045)
    assert len(set(paired.values())) == len(paired)  # no false positive twice
    for i, j in paired.items():
        assert fns[i][1] != fps[j][1] and abs(fns[i][0] - fps[j][0]) <= 0.045
    assert len(paired) == _best_pairing(fns, fps, 0.045)


def test_a_pairing_can_need_a_chain_of_swaps():
    # kicks at 0.00 and 0.09 each fit only one hi-hat, the kick at 0.04 fits both: a greedy
    # pairing that gives 0.04 the first hi-hat must let go of it for the kick at 0.00
    fns = [(0.0, "KD"), (0.04, "KD"), (0.09, "KD")]
    fps = [(0.01, "HH"), (0.07, "HH")]
    assert len(errors._pair_confusions(fns, fps, 0.05)) == 2


def test_nothing_is_unmatched_without_any_hits():
    assert errors._unmatched(np.empty(0), np.empty(0), 0.05) == ([], [], [])
    assert errors._unmatched(np.array([1.0]), np.empty(0), 0.05) == ([], [0], [])
    assert errors._unmatched(np.empty(0), np.array([1.0, 2.0]), 0.05) == ([], [], [0, 1])


def _f1_of(tp, fp, fn, r_ref, r_est):
    tp, fp, fn = tp + fp * r_est, fp * (1 - r_est), fn * (1 - r_ref)
    return 2 * tp / (2 * tp + fp + fn)


def test_a_class_with_as_many_false_positives_as_false_negatives_is_not_perfect():
    c = errors.correct({"SD": evaluate.PRF(tp=0, fp=1, fn=1)}, [], "fast")["SD"]
    assert c.measured == c.corrected == 0.0


def test_a_class_with_a_hit_and_a_miss_counts_in_the_macro_mean():
    counts = {"SD": evaluate.PRF(tp=1, fp=0, fn=1), "KD": evaluate.PRF(tp=2, fp=0, fn=0)}
    c = errors.correct(counts, [], "fast")
    assert c["macro"].measured == pytest.approx((2 / 3 + 1.0) / 2)


def test_the_macro_of_classes_without_reference_hits_is_zero():
    counts = {"SD": evaluate.PRF(tp=0, fp=3, fn=0)}
    c = errors.correct(counts, _judged("SD", "est", ["yes"]), "fast")["macro"]
    assert (c.measured, c.corrected, c.bound_low, c.bound_high) == (0.0, 0.0, 0.0, 0.0)


def test_unclear_answers_bound_the_score_by_the_side_that_claims_the_hit():
    # unclear as "the model is wrong" (reference right: ref "yes", pipeline "no") against
    # unclear as "the reference is wrong" (ref "no", pipeline "yes")
    judged = _judged("SD", "ref", ["no", "yes", "unclear"])
    judged += _judged("SD", "est", ["yes", "no", "unclear"])
    c = errors.correct(COUNTS, judged, "fast")["SD"]
    as_model_errors = _f1_of(8, 2, 2, r_ref=1 / 3, r_est=1 / 3)
    as_reference_errors = _f1_of(8, 2, 2, r_ref=2 / 3, r_est=2 / 3)
    assert as_model_errors < as_reference_errors
    assert (c.bound_low, c.bound_high) == pytest.approx((as_model_errors, as_reference_errors))
    assert (c.r_ref, c.r_est) == (0.5, 0.5) and c.unclear == 2


def test_the_interval_runs_from_the_2_5th_to_the_97_5th_percentile():
    # two resamples of two verdicts: each resample's score is one of three known values, and
    # the percentiles interpolate linearly between the two results
    judged = _judged("SD", "ref", ["no", "yes"])
    c = errors.correct(COUNTS, judged, "fast", n_boot=2, seed=3)["SD"]
    possible = [_f1_of(8, 2, 2, r_ref=r, r_est=0.0) for r in (0.0, 0.5, 1.0)]
    spread = (c.high - c.low) / 0.95
    lowest = c.low - 0.025 * spread
    assert spread > 0
    assert lowest == pytest.approx(min(possible, key=lambda v: abs(v - lowest)))
    assert lowest + spread == pytest.approx(min(possible, key=lambda v: abs(v - lowest - spread)))


def test_the_macro_row_counts_the_spots_and_unclear_answers_of_every_class():
    counts = {"SD": evaluate.PRF(tp=8, fp=2, fn=2), "KD": evaluate.PRF(tp=4, fp=1, fn=1)}
    judged = _judged("SD", "ref", ["no", "unclear"]) + _judged("SD", "est", ["yes"])
    judged += _judged("KD", "ref", ["yes", "yes", "unclear"]) + _judged("KD", "est", ["no"] * 4)
    out = errors.correct(counts, judged, "fast")
    assert (out["SD"].n_ref, out["SD"].n_est, out["SD"].unclear) == (2, 1, 1)
    assert (out["KD"].n_ref, out["KD"].n_est, out["KD"].unclear) == (3, 4, 1)
    assert (out["macro"].n_ref, out["macro"].n_est, out["macro"].unclear) == (5, 5, 2)
    assert out["macro"].r_ref is None and out["macro"].r_est is None
