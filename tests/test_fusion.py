"""Tests for fusing frame activations of several inputs and tuning thresholds per class."""

import numpy as np
import pytest

from stickler import fusion

LABELS = [35, 38]  # KD, SD


def spikes(n, frames, value):
    a = np.zeros(n, dtype=np.float32)
    a[list(frames)] = value
    return a


def test_fuse_is_a_weighted_mean_over_the_common_length():
    a = np.ones((10, 2), dtype=np.float32)
    b = np.zeros((8, 2), dtype=np.float32)
    fused = fusion.fuse([a, b], [0.75, 0.25])
    assert fused.shape == (8, 2) and np.allclose(fused, 0.75)
    with pytest.raises(ValueError, match="weights"):
        fusion.fuse([a, b], [1.0])


def test_weight_grid_covers_the_simplex():
    assert fusion.weight_grid(2, step=0.5) == [(0.0, 1.0), (0.5, 0.5), (1.0, 0.0)]
    assert all(abs(sum(w) - 1) < 1e-9 for w in fusion.weight_grid(3, step=0.25))


def _sample():
    # Mix: kick clear, snare weak (0.3); stem: snare clear, a false kick at frame 70
    mix = np.stack([spikes(100, [10, 50], 0.9), spikes(100, [30], 0.3)], axis=1)
    stem = np.stack([spikes(100, [10, 50, 70], 0.9), spikes(100, [30], 0.9)], axis=1)
    ref = {"KD": np.array([0.10, 0.50]), "SD": np.array([0.30])}
    return fusion.Sample([mix, stem], ref, ())


def test_tune_picks_weights_and_threshold_per_class():
    best = fusion.tune(
        [_sample()],
        LABELS,
        {35: "KD", 38: "SD"},
        weights=fusion.weight_grid(2, 0.5),
        thresholds=[0.2, 0.5, 0.8],
    )
    assert best["KD"].f1 == 1.0 and best["KD"].weights[0] >= 0.5  # the stem adds a false kick
    assert best["SD"].f1 == 1.0
    assert best["SD"].counts == (1, 0, 0)


def test_excluded_regions_do_not_count():
    s = _sample()
    excluded = fusion.Sample(s.activations, {"KD": np.array([0.10])}, ((0.45, 0.75),))
    best = fusion.tune(
        [excluded], LABELS, {35: "KD", 38: "SD"}, weights=[(0.0, 1.0)], thresholds=[0.5]
    )
    assert best["KD"].counts == (1, 0, 0)  # kicks at 0.50 and 0.70 are excluded


def test_notes_apply_weights_and_thresholds_per_class():
    s = _sample()
    params = {
        "KD": fusion.ClassParams((1.0, 0.0), 0.5),
        "SD": fusion.ClassParams((0.0, 1.0), 0.5),
    }
    notes = fusion.notes(s.activations, params, LABELS, {35: "KD", 38: "SD"})
    assert notes == [(0.10, 35), (0.30, 38), (0.50, 35)]


def _records(tmp_path, track="t1", ok=True, transcriber="adtof", labels=LABELS):
    from stickler.runner import Record

    s = _sample()
    out = []
    for sep, act in zip(["none", "demucs"], s.activations, strict=True):
        d = tmp_path / f"{sep}-{track}-{transcriber}"
        d.mkdir()
        np.savez(d / "activations.npz", activations=act, fps=100, labels=np.asarray(labels))
        out.append(
            Record(
                "mdb",
                track,
                sep,
                transcriber,
                None,
                d / "drums.mid",
                {"seconds": 0.0 if sep == "none" else 3.0},
                {"seconds": 1.0, "device": "cpu"},
                None if ok else "boom",
            )
        )
    return out


def test_fusion_config_is_parsed_and_validated():
    raw = {
        "adtof_fused": {
            "inputs": ["none", "demucs"],
            "classes": {
                "KD": {"weights": [1, 0], "threshold": 0.5},
                "SD": {"weights": [0, 1], "threshold": 0.5},
            },
        }
    }
    (f,) = fusion.parse_fusions(raw, ["KD", "SD"])
    assert f.name == "adtof_fused" and f.inputs == ("none", "demucs")
    assert f.params["SD"] == fusion.ClassParams((0.0, 1.0), 0.5)
    raw["adtof_fused"]["classes"]["KD"]["weights"] = [1]
    with pytest.raises(ValueError, match="weights"):
        fusion.parse_fusions(raw, ["KD", "SD"])
    del raw["adtof_fused"]["classes"]["KD"]
    with pytest.raises(ValueError, match="KD"):
        fusion.parse_fusions(raw, ["KD", "SD"])


def test_fused_records_are_built_from_cached_activations(tmp_path):
    params = {"KD": fusion.ClassParams((1.0, 0.0), 0.5), "SD": fusion.ClassParams((0.0, 1.0), 0.5)}
    f = fusion.Fusion("adtof_fused", ("none", "demucs"), params)
    (rec,) = fusion.fused_records(_records(tmp_path), [f], {35: "KD", 38: "SD"})
    assert (rec.separator, rec.transcriber, rec.ok) == ("fusion", "adtof_fused", True)
    assert list(rec.notes) == [(0.10, 35), (0.30, 38), (0.50, 35)]
    assert rec.separator_meta["seconds"] == 3.0 and rec.transcriber_meta["seconds"] == 2.0


def test_fused_record_fails_if_an_input_failed(tmp_path):
    params = {"KD": fusion.ClassParams((1.0, 0.0), 0.5), "SD": fusion.ClassParams((0.0, 1.0), 0.5)}
    f = fusion.Fusion("adtof_fused", ("none", "demucs"), params)
    (rec,) = fusion.fused_records(_records(tmp_path, ok=False), [f], {35: "KD", 38: "SD"})
    assert not rec.ok and "none" in rec.error


def test_samples_from_records(tmp_path):
    class T:
        id, excluded = "t1", ((0.45, 0.75),)

        def reference_notes(self):
            return [(0.1, 36), (0.3, 38), (0.6, 36)]

    from stickler.classes import Scheme

    scheme = Scheme("5", {"KD": frozenset({35, 36}), "SD": frozenset({38})})
    (s,) = fusion.samples_from_records(
        _records(tmp_path), {"mdb": [T()]}, ("none", "demucs"), scheme
    )
    assert s.reference["KD"].tolist() == [0.1] and s.excluded == ((0.45, 0.75),)
    assert len(s.activations) == 2


def test_score_params_counts_fixed_settings():
    params = {"KD": fusion.ClassParams((0.0, 1.0), 0.5), "SD": fusion.ClassParams((1.0, 0.0), 0.5)}
    scored = fusion.score_params([_sample()], LABELS, {35: "KD", 38: "SD"}, params)
    assert scored["KD"].counts == (2, 1, 0)  # false kick from the stem
    assert scored["SD"].counts == (0, 0, 1)  # weak snare on the mix is missed


def test_a_fusion_names_its_transcriber_adtof_by_default():
    classes = {"KD": {"weights": [1], "threshold": 0.5}, "SD": {"weights": [1], "threshold": 0.5}}
    raw = {"a": {"inputs": ["none"], "classes": classes}}
    raw["d"] = {"inputs": ["oracle"], "transcriber": "drumsep_onset", "classes": classes}
    a, d = fusion.parse_fusions(raw, ["KD", "SD"])
    assert a.transcriber == "adtof" and d.transcriber == "drumsep_onset"


def test_fused_records_use_only_the_fusion_s_transcriber(tmp_path):
    params = {"KD": fusion.ClassParams((1.0, 0.0), 0.5), "SD": fusion.ClassParams((0.0, 1.0), 0.5)}
    records = _records(tmp_path) + _records(tmp_path, transcriber="drumsep_onset", labels=[36, 38])
    f = fusion.Fusion("ds", ("none", "demucs"), params, transcriber="drumsep_onset")
    (rec,) = fusion.fused_records(records, [f], {36: "KD", 38: "SD", 35: "KD"})
    assert list(rec.notes) == [(0.10, 36), (0.30, 38), (0.50, 36)]
    missing = fusion.Fusion("ds", ("none", "demucs"), params, transcriber="other")
    assert fusion.fused_records(records, [missing], {36: "KD", 38: "SD"}) == []


def test_samples_carry_the_labels_of_their_activations(tmp_path):
    class T:
        id, excluded = "t1", ()

        def reference_notes(self):
            return [(0.1, 36)]

    from stickler.classes import Scheme

    scheme = Scheme("5", {"KD": frozenset({35, 36}), "SD": frozenset({38})})
    records = _records(tmp_path) + _records(tmp_path, transcriber="drumsep_onset", labels=[36, 38])
    (s,) = fusion.samples_from_records(
        records, {"mdb": [T()]}, ("none",), scheme, transcriber="drumsep_onset"
    )
    assert s.labels == (36, 38)


# --- details of the fusion, scoring and tuning -----------------------------------------------


def test_the_default_weight_grid_has_a_step_of_a_quarter():
    grid = fusion.weight_grid(2)
    assert grid == [(0.0, 1.0), (0.25, 0.75), (0.5, 0.5), (0.75, 0.25), (1.0, 0.0)]


def test_fused_activations_are_float32_for_any_input_dtype():
    a = np.full((4, 2), 0.5)  # float64
    assert fusion.fuse([a], [1.0]).dtype == np.float32


def test_several_excluded_regions_all_apply():
    times = np.array([0.1, 0.5, 0.9])
    assert fusion._outside(times, [(0.0, 0.2), (0.8, 1.0)]).tolist() == [0.5]
    assert fusion._outside(times, []).tolist() == [0.1, 0.5, 0.9]


def test_scoring_uses_the_frame_rate_of_the_activations():
    # a spike at frame 25 is at 0.5 s at 50 frames per second (0.25 s at the default 100)
    a = spikes(100, [25], 0.9).reshape(-1, 1)
    sample = fusion.Sample([a], {"KD": np.array([0.5])}, (), (35,))
    params = {"KD": fusion.ClassParams((1.0,), 0.3)}
    scored = fusion.score_params([sample], [35], {35: "KD"}, params, fps=50)
    assert scored["KD"].counts == (1, 0, 0)
    best = fusion.tune([sample], [35], {35: "KD"}, weights=[(1.0,)], thresholds=[0.3], fps=50)
    assert best["KD"].counts == (1, 0, 0)


def test_a_class_without_reference_onsets_counts_every_estimate_as_false():
    a = spikes(100, [10], 0.9).reshape(-1, 1)
    sample = fusion.Sample([a], {}, (), (35,))
    params = {"KD": fusion.ClassParams((1.0,), 0.3)}
    scored = fusion.score_params([sample], [35], {35: "KD"}, params)
    assert scored["KD"].counts == (0, 1, 0)
    assert scored["KD"].f1 == 0.0


def test_scored_params_report_their_weights_and_f1():
    params = {"KD": fusion.ClassParams((0.0, 1.0), 0.5), "SD": fusion.ClassParams((1.0, 0.0), 0.5)}
    scored = fusion.score_params([_sample()], LABELS, {35: "KD", 38: "SD"}, params)
    assert scored["KD"].weights == (0.0, 1.0) and scored["KD"].threshold == 0.5
    assert scored["KD"].f1 == pytest.approx(0.8)  # tp 2, fp 1, fn 0: p 2/3, r 1
    assert scored["SD"].f1 == 0.0


def test_of_equal_f1_values_the_first_in_grid_order_wins():
    a = spikes(100, [10], 0.9).reshape(-1, 1)
    sample = fusion.Sample([a], {"KD": np.array([0.10])}, (), (35,))
    best = fusion.tune([sample], [35], {35: "KD"}, weights=[(1.0,)], thresholds=[0.2, 0.3, 0.4])
    assert best["KD"].threshold == 0.2


def test_notes_use_the_given_frame_rate():
    a = spikes(100, [25], 0.9).reshape(-1, 1)
    params = {"KD": fusion.ClassParams((1.0,), 0.3)}
    assert fusion.notes([a], params, [35], {35: "KD"}, fps=50) == [(0.5, 35)]


def test_a_fusion_without_inputs_is_rejected_as_a_value_error():
    classes = {"KD": {"weights": [1], "threshold": 0.5}}
    with pytest.raises(ValueError, match="inputs"):
        fusion.parse_fusions({"a": {"classes": classes}}, ["KD"])


def test_fused_records_keep_the_frame_rate_of_the_cached_activations(tmp_path):
    params = {"KD": fusion.ClassParams((1.0, 0.0), 0.5), "SD": fusion.ClassParams((0.0, 1.0), 0.5)}
    f = fusion.Fusion("adtof_fused", ("none", "demucs"), params)
    records = _records(tmp_path)
    for r in records:  # rewrite the cached activations at 50 frames per second
        z = np.load(r.midi.parent / "activations.npz")
        np.savez(
            r.midi.parent / "activations.npz",
            activations=z["activations"],
            fps=50,
            labels=z["labels"],
        )
    (rec,) = fusion.fused_records(records, [f], {35: "KD", 38: "SD"})
    assert list(rec.notes) == [(0.20, 35), (0.60, 38), (1.00, 35)]


def test_fused_records_add_up_times_and_collect_devices(tmp_path):
    from dataclasses import replace

    params = {"KD": fusion.ClassParams((1.0, 0.0), 0.5), "SD": fusion.ClassParams((0.0, 1.0), 0.5)}
    f = fusion.Fusion("adtof_fused", ("none", "demucs"), params)
    none, demucs = _records(tmp_path)
    none = replace(
        none, separator_meta={"seconds": 1.5}, transcriber_meta={"seconds": 2.0, "device": "cuda"}
    )
    demucs = replace(
        demucs, separator_meta=None, transcriber_meta={"seconds": 0.5, "device": "cpu"}
    )
    (rec,) = fusion.fused_records([none, demucs], [f], {35: "KD", 38: "SD"})
    assert rec.separator_meta == {"seconds": 1.5}
    assert rec.transcriber_meta == {"seconds": 2.5, "device": "cpu+cuda"}
    # inputs that report nothing add nothing and name no device
    bare = replace(none, separator_meta={}, transcriber_meta=None)
    (rec,) = fusion.fused_records(
        [bare, replace(demucs, transcriber_meta={})], [f], {35: "KD", 38: "SD"}
    )
    assert rec.separator_meta == {"seconds": 0.0}
    assert rec.transcriber_meta == {"seconds": 0.0, "device": ""}


def _track(excluded=()):
    class T:
        id = "t1"

        def reference_notes(self):
            return [(0.1, 36)]

    T.excluded = excluded
    return T()


def _scheme():
    from stickler.classes import Scheme

    return Scheme("5", {"KD": frozenset({35, 36}), "SD": frozenset({38})})


def _in_dir(tmp_path, name, **kwargs):
    (tmp_path / name).mkdir()
    return _records(tmp_path / name, **kwargs)


def test_samples_skip_unusable_tracks_but_keep_the_others(tmp_path):
    from dataclasses import replace

    scheme, inputs = _scheme(), ("none", "demucs")
    unknown = _in_dir(tmp_path, "unknown", track="t2")  # no such track in the dataset
    assert fusion.samples_from_records(unknown, {"mdb": [_track()]}, inputs, scheme) == []
    first, second = _in_dir(tmp_path, "failed")
    failed = [first, replace(second, error="boom")]  # a known track, one input failed
    assert fusion.samples_from_records(failed, {"mdb": [_track()]}, inputs, scheme) == []
    # an unusable track in front of a good one does not hide it
    good = _in_dir(tmp_path, "good")
    (s,) = fusion.samples_from_records(unknown + good, {"mdb": [_track()]}, inputs, scheme)
    assert s.reference["KD"].tolist() == [0.1]


def test_samples_skip_tracks_where_an_input_is_missing(tmp_path):
    first, _ = _records(tmp_path)
    assert (
        fusion.samples_from_records([first], {"mdb": [_track()]}, ("none", "demucs"), _scheme())
        == []
    )
