"""Tests for the benchmark, the listening and the remote functions of the public API: what
reaches the pieces they call, what they write and which files and keys they name."""

import csv
import dataclasses
import json
import threading
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_api import _bench, _fake_mdb, _listening_setup, _plain_adapter

from stickler import adapters, api, errors, fusion, grid, remote, runner
from stickler.datasets import enst, mdb, own


@pytest.fixture
def text_files(monkeypatch):
    """Records how the code opens text files: the `encoding` and `newline` the caller passed
    (the platform default of an unnamed encoding differs: cp1252 on Windows)."""
    seen = []
    real_open, real_read, real_write = Path.open, Path.read_text, Path.write_text

    def spy_open(self, mode="r", buffering=-1, encoding=None, errors=None, newline=None):
        seen.append(
            SimpleNamespace(call="open", name=self.name, encoding=encoding, newline=newline)
        )
        return real_open(self, mode, buffering, encoding, errors, newline)

    def spy_read(self, *args, **kwargs):
        encoding = kwargs.get("encoding", args[0] if args else None)
        seen.append(SimpleNamespace(call="read", name=self.name, encoding=encoding, newline=""))
        return real_read(self, *args, **kwargs)

    def spy_write(self, data, *args, **kwargs):
        encoding = kwargs.get("encoding", args[0] if args else None)
        seen.append(SimpleNamespace(call="write", name=self.name, encoding=encoding, newline=""))
        return real_write(self, data, *args, **kwargs)

    monkeypatch.setattr(Path, "open", spy_open)
    monkeypatch.setattr(Path, "read_text", spy_read)
    monkeypatch.setattr(Path, "write_text", spy_write)
    return seen


def _is_utf8_csv(seen, name):
    """Every access to the file `name` used utf-8, and the csv ones kept their line ends."""
    mine = [s for s in seen if s.name == name and not (s.call == "open" and s.encoding is None)]
    asked = [s for s in seen if s.name == name]
    assert asked and len(mine) == len(asked)
    assert all(s.encoding.lower() == "utf-8" for s in asked)
    assert all(s.newline == "" for s in asked)


# --- the configuration -------------------------------------------------------------------


def test_a_full_config_is_read_key_by_key(tmp_path):
    cfg = tmp_path / "c.yaml"
    cfg.write_text(
        "datasets: [mdb, enst]\nseparators: [none, demucs]\ntranscribers: [adtof]\n"
        "device: cuda\nschemes: [3]\ntimeout: 60\nskip: ['none+adtof']\n"
        "combos: {c: {none+adtof: [KD]}}\nfusions: {f: {inputs: [none]}}\n"
        "votes: {v: {pipelines: [none+adtof], min_agree: 1}}\ngrid: [none+adtof]\n"
        "consensus: {similarity: 0.7, add: 0.6, remove: 0.1}\nsimplify: true\n",
        encoding="utf-8",
    )
    assert api.load_benchmark_config(cfg) == api.BenchmarkConfig(
        datasets=["mdb", "enst"],
        separators=["none", "demucs"],
        transcribers=["adtof"],
        device="cuda",
        schemes=["3"],
        timeout=60.0,
        skip=frozenset({("none", "adtof")}),
        combos={"c": {"none+adtof": ["KD"]}},
        fusions={"f": {"inputs": ["none"]}},
        votes={"v": {"pipelines": ["none+adtof"], "min_agree": 1}},
        grid=["none+adtof"],
        consensus=grid.Consensus(0.7, 0.6, 0.1),
        simplify=True,
    )


def test_a_minimal_config_gets_the_defaults(tmp_path):
    cfg = tmp_path / "c.yaml"
    cfg.write_text("datasets: [mdb]\nseparators: [none]\ntranscribers: [adtof]\n", encoding="utf-8")
    assert api.load_benchmark_config(cfg) == api.BenchmarkConfig(
        datasets=["mdb"],
        separators=["none"],
        transcribers=["adtof"],
        device="auto",
        schemes=["5", "3"],
    )


def test_the_config_is_read_as_utf8(tmp_path, text_files):
    cfg = _bench(tmp_path)
    api.load_benchmark_config(cfg)
    reads = [s for s in text_files if s.name == cfg.name and s.call == "read"]
    assert [s.encoding for s in reads] == ["utf-8"]


def test_a_relative_time_limit_without_a_minimum_has_none(tmp_path):
    cfg = _bench(tmp_path)
    cfg.write_text(
        cfg.read_text(encoding="utf-8") + "timeout:\n  transcribers: {factor: 10}\n",
        encoding="utf-8",
    )
    assert api.load_benchmark_config(cfg).timeout == {
        "transcribers": runner.RelativeLimit(factor=10.0, minimum=0.0)
    }


def test_a_time_limit_without_factor_names_its_stage(tmp_path):
    cfg = _bench(tmp_path)
    cfg.write_text(
        cfg.read_text(encoding="utf-8") + "timeout:\n  separators: {min: 5}\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match=r"timeout\.separators"):
        api.load_benchmark_config(cfg)


# --- the tracks ----------------------------------------------------------------------------


def test_the_datasets_are_read_from_their_folders_in_the_data_dir(monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(mdb, "tracks", lambda d: asked.append(("mdb", d)) or ["m"])
    monkeypatch.setattr(enst, "tracks", lambda d: asked.append(("enst", d)) or ["e"])
    assert api.load_tracks("mdb", tmp_path) == ["m"]
    assert api.load_tracks("enst", tmp_path) == ["e"]
    assert asked == [("mdb", tmp_path / "mdb"), ("enst", tmp_path / "enst")]


def test_the_own_songs_are_read_from_the_references_and_the_data_dir(monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(own, "tracks", lambda r, d: asked.append((r, d)) or ["o"])
    assert api.load_tracks("own", tmp_path) == ["o"]
    assert asked == [(api.REFERENCES_DIR, tmp_path)]


def test_an_unknown_dataset_is_listed_with_the_known_ones(tmp_path):
    with pytest.raises(ValueError, match="foo") as err:
        api.load_tracks("foo", tmp_path)
    assert all(name in str(err.value) for name in api.DATASETS)


def test_a_dataset_without_tracks_is_an_error_naming_it(monkeypatch, tmp_path):
    monkeypatch.setattr(enst, "tracks", lambda d: [])
    with pytest.raises(ValueError, match="stickler fetch enst"):
        api.load_tracks("enst", tmp_path)
    monkeypatch.setattr(own, "tracks", lambda r, d: [])
    with pytest.raises(ValueError, match="stickler align"):
        api.load_tracks("own", tmp_path)


# --- run_benchmark and the calls that read its results --------------------------------------


def _spy_run_benchmark(monkeypatch, result=()):
    asked = []

    def fake(*args, **kwargs):
        asked.append((args, kwargs))
        return list(result)

    monkeypatch.setattr(api, "run_benchmark", fake)
    return asked


def test_run_benchmark_hands_every_setting_to_the_matrix(monkeypatch, tmp_path):
    fixtures = _fake_mdb(monkeypatch, tmp_path)
    cfg = _bench(tmp_path)
    cfg.write_text(
        cfg.read_text(encoding="utf-8") + "timeout: 90\nskip: ['none+nix']\n", encoding="utf-8"
    )
    asked = []
    monkeypatch.setattr(runner, "run_matrix", lambda *a, **k: asked.append((a, k)) or [])
    progress, cancel = (lambda *a: None), threading.Event()
    api.run_benchmark(
        cfg,
        data_dir=tmp_path,
        cache_dir=tmp_path / "cache",
        adapters_root=fixtures,
        progress=progress,
        cancel=cancel,
        execute=False,
    )
    ((args, kwargs),) = asked
    tracks, separators, transcribers, registry, cache = args
    assert [t.id for t in tracks["mdb"]] == ["t"] and separators == ["none"]
    assert transcribers == ["dummy"] and "dummy" in registry and cache == tmp_path / "cache"
    assert kwargs == {
        "device": "cpu",
        "execute": False,
        "progress": progress,
        "cancel": cancel,
        "timeout": 90.0,
        "skip": frozenset({("none", "nix")}),
    }


def test_the_beats_of_a_grid_config_are_computed_with_the_chosen_device(monkeypatch, tmp_path):
    fixtures = _fake_mdb(monkeypatch, tmp_path)
    cfg = _bench(tmp_path)
    cfg.write_text(cfg.read_text(encoding="utf-8") + "grid: [none+dummy]\n", encoding="utf-8")
    asked = []
    monkeypatch.setattr(api, "_track_beats", lambda *a, **k: asked.append((a, k)) or {})
    monkeypatch.setattr(runner, "run_matrix", lambda *a, **k: [])
    kw = {"data_dir": tmp_path, "cache_dir": tmp_path / "cache", "adapters_root": fixtures}
    api.run_benchmark(cfg, device="cuda", **kw)
    api.run_benchmark(cfg, **kw)
    ((a1, k1), (a2, k2)) = asked
    assert [t.id for t in a1[0]["mdb"]] == ["t"] and "dummy" in a1[1]
    assert a1[2:] == (tmp_path / "cache", "cuda") and k1 == {"execute": True}
    assert a2[3] == "cpu"  # the config's device when none is given


def test_missing_tracks_only_look_into_the_cache(monkeypatch, tmp_path):
    asked = _spy_run_benchmark(monkeypatch)
    api.missing_tracks(
        tmp_path / "c.yaml",
        data_dir=tmp_path / "d",
        cache_dir=tmp_path / "c",
        adapters_root=tmp_path,
    )
    assert asked == [
        (
            (tmp_path / "c.yaml",),
            {
                "data_dir": tmp_path / "d",
                "cache_dir": tmp_path / "c",
                "adapters_root": tmp_path,
                "execute": False,
            },
        )
    ]


def test_all_records_look_into_the_cache_and_append_the_grid_variants(monkeypatch, tmp_path):
    cfg = _bench(tmp_path)
    cfg.write_text(
        cfg.read_text(encoding="utf-8") + "grid: [none+dummy]\n", encoding="utf-8"
    )  # device: cpu
    base = [runner.Record("d", "t", "none", "dummy", None, None, {}, {}, "not run")]
    extra = [runner.Record("d", "t", "none", "dummy@grid", None, None, {}, {}, "not run")]
    asked = _spy_run_benchmark(monkeypatch, base)
    seen = {}
    monkeypatch.setattr(
        api, "_tracks", lambda cfg, data_dir, only: seen.update(t=(data_dir, only)) or {"d": []}
    )
    monkeypatch.setattr(adapters, "discover", lambda root: {"root": root})
    monkeypatch.setattr(api, "_track_beats", lambda *a, **k: seen.update(b=(a, k)) or {"beats": 1})
    monkeypatch.setattr(grid, "grid_records", lambda records, *rest: list(extra))
    monkeypatch.setattr(grid, "parse_pipelines", lambda raw: raw)
    _, tracks, records = api._all_records(
        cfg,
        device="cuda",
        data_dir=tmp_path / "d",
        cache_dir=tmp_path / "c",
        adapters_root=tmp_path / "a",
        only={"t"},
    )
    assert records == [*base, *extra] and tracks == {"d": []}
    assert asked == [
        (
            (cfg,),
            {
                "device": "cuda",
                "data_dir": tmp_path / "d",
                "cache_dir": tmp_path / "c",
                "adapters_root": tmp_path / "a",
                "execute": False,
                "only": {"t"},
            },
        )
    ]
    assert seen["t"] == (tmp_path / "d", {"t"})
    assert seen["b"] == (
        ({"d": []}, {"root": tmp_path / "a"}, tmp_path / "c", "cpu"),
        {"execute": False},
    )


def test_cache_entries_only_look_into_the_cache(monkeypatch, tmp_path):
    asked = _spy_run_benchmark(monkeypatch)
    monkeypatch.setattr(adapters, "discover", lambda root: {})
    api.cache_entries(
        tmp_path / "c.yaml",
        data_dir=tmp_path / "d",
        cache_dir=tmp_path / "c",
        adapters_root=tmp_path / "a",
        only={"t"},
    )
    assert asked == [
        (
            (tmp_path / "c.yaml",),
            {
                "data_dir": tmp_path / "d",
                "cache_dir": tmp_path / "c",
                "adapters_root": tmp_path / "a",
                "execute": False,
                "only": {"t"},
            },
        )
    ]


def _beats_setup(monkeypatch, tmp_path):
    """A config on one MDB track "t" and one more "u"; the Beat This! cache folder of each."""
    root = tmp_path / "adapters"
    _plain_adapter(root, "transcribers", "adtof")
    beat_this = _plain_adapter(root, "beats", "beat_this")
    _fake_mdb(monkeypatch, tmp_path)
    first = mdb.tracks(tmp_path)[0]
    second = dataclasses.replace(first, id="u", mix=tmp_path / "other.wav")
    second.mix.write_bytes(b"y")
    monkeypatch.setattr(mdb, "tracks", lambda target: [first, second])
    cache = tmp_path / "cache"
    folders = {t.id: runner.cache_dir_for(cache, beat_this, t.mix) for t in (first, second)}
    for folder in folders.values():
        folder.mkdir(parents=True)
    kw = {"data_dir": tmp_path, "cache_dir": cache, "adapters_root": root}
    return _bench(tmp_path, "[adtof]"), folders, cache, kw


def test_the_beats_of_every_track_belong_to_the_cache_entries(monkeypatch, tmp_path):
    cfg, folders, cache, kw = _beats_setup(monkeypatch, tmp_path)
    wanted = sorted(f.relative_to(cache).as_posix() for f in folders.values())
    assert api.cache_entries(cfg, **kw) == wanted


def test_the_beats_of_the_other_tracks_stay_out_when_only_some_are_asked(monkeypatch, tmp_path):
    cfg, folders, cache, kw = _beats_setup(monkeypatch, tmp_path)
    assert api.cache_entries(cfg, only={"u"}, **kw) == [folders["u"].relative_to(cache).as_posix()]
    assert api.cache_entries(cfg, only=set(), **kw) == []


# --- evaluate_benchmark, finale ------------------------------------------------------------


def test_evaluate_writes_the_rows_it_returns(monkeypatch, tmp_path):
    fixtures = _fake_mdb(monkeypatch, tmp_path)
    cfg = _bench(tmp_path)
    kw = {"data_dir": tmp_path, "cache_dir": tmp_path / "cache", "adapters_root": fixtures}
    api.run_benchmark(cfg, **kw)
    out = tmp_path / "results"
    summary = api.evaluate_benchmark(cfg, results_dir=out, **kw)
    metrics = list(csv.DictReader((out / "metrics.csv").open(encoding="utf-8", newline="")))
    written = list(csv.DictReader((out / "summary.csv").open(encoding="utf-8", newline="")))
    assert metrics and {"track", "class"} <= metrics[0].keys()
    assert [r["micro_f1"] for r in written] == [str(r["micro_f1"]) for r in summary]


def test_evaluate_hands_its_settings_to_the_records_and_the_corrected_scores(monkeypatch, tmp_path):
    cfg = api.BenchmarkConfig(["own"], ["none"], ["adtof"], "cpu", ["5"])
    asked, corrected = [], []
    monkeypatch.setattr(api, "_all_records", lambda *a, **k: asked.append((a, k)) or (cfg, {}, []))
    monkeypatch.setattr(api, "corrected_scores", lambda *a, **k: corrected.append((a, k)))
    d = {"data_dir": tmp_path / "d", "cache_dir": tmp_path / "c", "adapters_root": tmp_path / "a"}
    api.evaluate_benchmark(
        tmp_path / "own.yaml",
        device="cuda",
        results_dir=tmp_path / "r",
        only={"s"},
        listening_dir=tmp_path / "l",
        **d,
    )
    api.evaluate_benchmark(tmp_path / "own.yaml", results_dir=tmp_path / "r", **d)
    assert asked[0] == ((tmp_path / "own.yaml",), {"device": "cuda", "only": {"s"}, **d})
    assert corrected[0] == (
        (tmp_path / "own.yaml",),
        {"listening_dir": tmp_path / "l", "results_dir": tmp_path / "r", **d},
    )
    assert corrected[1][1]["listening_dir"] == api.LISTENING_DIR  # none given: the default one


def test_the_finale_scores_the_given_pipelines_from_the_given_folders(monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(api, "corrected_scores", lambda *a, **k: asked.append((a, k)))
    d = {"data_dir": tmp_path / "d", "cache_dir": tmp_path / "c", "adapters_root": tmp_path / "a"}
    assert (
        api.finale(
            tmp_path / "c.yaml",
            ["p"],
            listening_dir=tmp_path / "l",
            results_dir=tmp_path / "r",
            **d,
        )
        is None
    )
    assert asked == [
        (
            (tmp_path / "c.yaml", ["p"]),
            {"listening_dir": tmp_path / "l", "results_dir": tmp_path / "r", **d},
        )
    ]


# --- tune_fusion ---------------------------------------------------------------------------


def _tune_setup(monkeypatch, tmp_path, samples=None):
    """tune_fusion with everything it calls recorded; returns the log."""
    log = SimpleNamespace(run=[], samples=[], default=[], tune=[])
    sample = SimpleNamespace(labels=(35, 38))
    cfg = _bench(tmp_path)
    monkeypatch.setattr(api, "load_tracks", lambda name, data_dir: [f"{name}-track"])

    def run(*a, **k):
        log.run.append((a, k))
        return ["record"]

    def from_records(records, tracks, inputs, scheme, transcriber):
        log.samples.append((records, tracks, inputs, transcriber))
        return [sample] if samples is None else samples

    def score(samples_, labels, class_of, params):
        log.default.append((labels, params))
        return {"KD": "default"}

    def tune(samples_, labels, class_of, *, weights, thresholds):
        log.tune.append((weights, thresholds))
        return {"KD": "tuned"}

    monkeypatch.setattr(api, "run_benchmark", run)
    monkeypatch.setattr(fusion, "samples_from_records", from_records)
    monkeypatch.setattr(fusion, "score_params", score)
    monkeypatch.setattr(fusion, "tune", tune)
    return cfg, log


def test_tuning_reads_the_cache_of_every_config_and_hands_on_its_records(monkeypatch, tmp_path):
    cfg, log = _tune_setup(monkeypatch, tmp_path)
    d = {"data_dir": tmp_path / "d", "cache_dir": tmp_path / "c", "adapters_root": tmp_path / "a"}
    report = api.tune_fusion([cfg, cfg], ["none", "demucs"], transcriber="adtof", **d)
    assert log.run == [((cfg,), {**d, "execute": False})] * 2
    assert log.samples == [(["record"], {"mdb": ["mdb-track"]}, ["none", "demucs"], "adtof")] * 2
    assert report.tracks == 2 and report.inputs == ["none", "demucs"]
    assert (report.default, report.tuned) == ({"KD": "default"}, {"KD": "tuned"})


def test_the_defaults_are_scored_on_the_first_input_alone(monkeypatch, tmp_path):
    cfg, log = _tune_setup(monkeypatch, tmp_path)
    api.tune_fusion([cfg], ["a", "b", "c"], transcriber="adtof")
    ((labels, params),) = log.default
    assert labels == [35, 38]
    assert params == {
        c: fusion.ClassParams((1.0, 0.0, 0.0), t) for c, t in fusion.ADTOF_THRESHOLDS.items()
    }


def test_thresholds_run_from_two_to_sixty_percent_unless_given(monkeypatch, tmp_path):
    cfg, log = _tune_setup(monkeypatch, tmp_path)
    api.tune_fusion([cfg], ["a", "b"], step=0.5)
    api.tune_fusion([cfg], ["a", "b"], step=0.5, thresholds=[0.3])
    (weights, thresholds), (_, given) = log.tune
    assert thresholds == [round(0.02 * i, 2) for i in range(1, 31)] and thresholds[-1] == 0.6
    assert weights == fusion.weight_grid(2, 0.5) and given == [0.3]


def test_tuning_without_samples_names_the_transcriber(monkeypatch, tmp_path):
    cfg, _ = _tune_setup(monkeypatch, tmp_path, samples=[])
    with pytest.raises(ValueError, match="adtof activations"):
        api.tune_fusion([cfg], ["none"])


def test_a_tuned_fusion_is_written_as_config_yaml():
    tuned = {
        "KD": SimpleNamespace(weights=(1.0, 0.0), threshold=0.3),
        "SD": SimpleNamespace(weights=(0.75, 0.25), threshold=0.05),
    }
    report = api.TuneReport(["none", "demucs"], 3, {}, tuned)
    assert report.yaml("mine") == (
        "fusions:\n"
        "  mine:\n"
        "    inputs: [none, demucs]\n"
        "    classes:\n"
        "      KD: {weights: [1.0, 0.0], threshold: 0.3}\n"
        "      SD: {weights: [0.75, 0.25], threshold: 0.05}\n"
    )


# --- write_report --------------------------------------------------------------------------


def test_a_config_other_than_the_default_reports_from_its_own_folder(tmp_path):
    from test_api import _write_summary

    _write_summary(tmp_path / "own_songs")  # nothing in the results folder itself
    html = api.write_report([tmp_path / "own_songs.yaml"], tmp_path).read_text(encoding="utf-8")
    assert "Config: own_songs" in html and "No results" not in html


def test_the_report_goes_into_a_new_nested_folder_and_over_an_old_one(tmp_path):
    out = tmp_path / "a" / "b"
    assert api.write_report(results_dir=out) == out / "report.html"
    assert api.write_report(results_dir=out).exists()  # the folder is there already


def test_the_report_is_written_as_utf8(tmp_path, text_files):
    api.write_report(results_dir=tmp_path)
    writes = [s for s in text_files if s.call == "write" and s.name == "report.html"]
    assert [s.encoding for s in writes] == ["utf-8"]


# --- the RunPod key and the rented GPU -------------------------------------------------------


def _key_file(monkeypatch, tmp_path, content):
    path = tmp_path / "runpod.env"
    path.write_text(content, encoding="utf-8")
    monkeypatch.delenv("RUNPOD_API_KEY", raising=False)
    monkeypatch.setattr(api, "RUNPOD_KEY_FILE", path)


@pytest.mark.parametrize(
    "content",
    [
        "# the key of the account\n\n  \nexport RUNPOD_API_KEY=abc\n",
        'RUNPOD_API_KEY="abc"\nOTHER=x\n',
        "  abc  \n",
    ],
)
def test_the_key_file_skips_comments_and_blank_lines_and_reads_the_first_entry(
    monkeypatch, tmp_path, content
):
    _key_file(monkeypatch, tmp_path, content)
    assert api.runpod_api_key() == "abc"


def test_a_key_with_an_equals_sign_inside_is_kept_whole(monkeypatch, tmp_path):
    _key_file(monkeypatch, tmp_path, "RUNPOD_API_KEY=ab=cd==\n")
    assert api.runpod_api_key() == "ab=cd=="


def test_a_key_file_without_an_entry_gives_no_key(monkeypatch, tmp_path):
    _key_file(monkeypatch, tmp_path, "# nothing yet\n\n")
    assert api.runpod_api_key() == ""
    monkeypatch.setattr(api, "RUNPOD_KEY_FILE", tmp_path / "missing.env")
    assert api.runpod_api_key() == ""


def test_the_key_file_is_read_as_utf8(monkeypatch, tmp_path, text_files):
    _key_file(monkeypatch, tmp_path, "abc\n")
    api.runpod_api_key()
    assert [s.encoding for s in text_files if s.call == "read"] == ["utf-8"]


class _Remote:
    """remote.sync_plan, run_remote and stop_pod replaced; records what they were given."""

    def __init__(self, monkeypatch, tmp_path):
        self.plan_asked, self.run_asked, self.cache_asked, self.missing_asked = [], [], [], []
        self.stopped = []
        monkeypatch.delenv("RUNPOD_API_KEY", raising=False)
        monkeypatch.delenv("HF_TOKEN", raising=False)
        monkeypatch.setattr(api, "RUNPOD_KEY_FILE", tmp_path / "no-key-file")
        monkeypatch.setattr(api.doctor, "HF_TOKEN_FILE", tmp_path / "no-token-file")
        monkeypatch.setattr(remote, "sync_plan", self._sync_plan)
        monkeypatch.setattr(remote, "run_remote", self._run)
        monkeypatch.setattr(remote, "stop_pod", lambda pod, key: self.stopped.append((pod, key)))
        monkeypatch.setattr(api, "missing_tracks", self._missing)
        monkeypatch.setattr(api, "cache_entries", self._cache)
        self.config = api.PROJECT_ROOT / "config" / "own.yaml"

    def _sync_plan(self, config, **kwargs):
        self.plan_asked.append((config, kwargs))
        return remote.SyncPlan(code=[])

    def _run(self, *args, **kwargs):
        self.run_asked.append((args, kwargs))

    def _missing(self, *args, **kwargs):
        self.missing_asked.append((args, kwargs))
        return ["song_a"]

    def _cache(self, *args, **kwargs):
        self.cache_asked.append((args, kwargs))
        return ["adtof/abc"]


def test_run_remote_hands_the_plan_and_the_config_to_the_host(monkeypatch, tmp_path):
    fake = _Remote(monkeypatch, tmp_path)
    assert api.run_remote("root@h", 22, fake.config) == ["song_a"]
    assert fake.missing_asked == [((fake.config.resolve(),), {})]
    assert fake.plan_asked == [
        (
            fake.config.resolve(),
            {
                "project_root": api.PROJECT_ROOT,
                "references_dir": api.REFERENCES_DIR,
                "data_dir": api.DATA_DIR,
            },
        )
    ]
    assert fake.cache_asked == [((fake.config.resolve(),), {"only": {"song_a"}})]
    ((args, kwargs),) = fake.run_asked
    host, config, adapter_ids, plan = args
    assert host == remote.Host("root@h", 22) and config == "config/own.yaml"
    assert adapter_ids == remote.adapters_for(fake.config.resolve())
    assert (plan.cache, plan.only) == (["adtof/abc"], ["song_a"])
    assert kwargs["project_root"] == api.PROJECT_ROOT and kwargs["wipe"] is False
    assert kwargs["stop"] is None and kwargs["hf_token"] == ""  # no pod to stop, no token


def test_the_token_comes_from_the_environment_before_the_token_file(monkeypatch, tmp_path):
    fake = _Remote(monkeypatch, tmp_path)
    (tmp_path / "token").write_text("from-file\n", encoding="utf-8")
    monkeypatch.setattr(api.doctor, "HF_TOKEN_FILE", tmp_path / "token")
    api.run_remote("root@h", 22, fake.config)
    assert fake.run_asked[-1][1]["hf_token"] == "from-file"  # without the line end
    monkeypatch.setenv("HF_TOKEN", "from-env")
    api.run_remote("root@h", 22, fake.config)
    assert fake.run_asked[-1][1]["hf_token"] == "from-env"


def test_the_token_file_is_read_as_utf8(monkeypatch, tmp_path, text_files):
    fake = _Remote(monkeypatch, tmp_path)
    (tmp_path / "token").write_text("t\n", encoding="utf-8")
    monkeypatch.setattr(api.doctor, "HF_TOKEN_FILE", tmp_path / "token")
    api.run_remote("root@h", 22, fake.config)
    assert [s.encoding for s in text_files if s.call == "read" and s.name == "token"] == ["utf-8"]


def test_a_pod_is_stopped_through_the_function_handed_to_the_host(monkeypatch, tmp_path):
    fake = _Remote(monkeypatch, tmp_path)
    monkeypatch.setenv("RUNPOD_API_KEY", "fake-key")
    api.run_remote("root@h", 22, fake.config, pod_id="pod1", wipe=True)
    ((_, kwargs),) = fake.run_asked
    assert kwargs["wipe"] is True and fake.stopped == []
    kwargs["stop"]()
    assert fake.stopped == [("pod1", "fake-key")]


# --- migrate_cache ---------------------------------------------------------------------------


def test_migrating_hands_over_every_input_and_the_cache(monkeypatch, tmp_path):
    from stickler import cachemigration

    mixes = [tmp_path / n for n in ("m1.wav", "m2.wav", "e1.wav", "e2.wav", "s1.mp3", "s2.mp3")]
    asked = {}
    monkeypatch.setattr(
        mdb,
        "tracks",
        lambda d: (
            asked.update(mdb=d)
            or [
                mdb.Track("a", mixes[0], tmp_path / "ms1", tmp_path),
                mdb.Track("b", mixes[1], tmp_path / "ms2", tmp_path),
            ]
        ),
    )
    monkeypatch.setattr(
        enst,
        "tracks",
        lambda d: (
            asked.update(enst=d)
            or [
                enst.Track("a", mixes[2], tmp_path / "es1", tmp_path),
                enst.Track("b", mixes[3], tmp_path / "es2", tmp_path),
            ]
        ),
    )
    monkeypatch.setattr(
        own,
        "songs",
        lambda r, d: (
            asked.update(own=(r, d))
            or [own.Song(n, n, p, tmp_path) for n, p in (("a", mixes[4]), ("b", mixes[5]))]
        ),
    )
    monkeypatch.setattr(adapters, "discover", lambda root: {"registry": root})
    monkeypatch.setattr(
        cachemigration,
        "migrate",
        lambda *a, **k: asked.update(migrate=(a, k)) or cachemigration.Report(moved=1),
    )
    api.migrate_cache(
        cache_dir=tmp_path / "cache", data_dir=tmp_path / "data", adapters_root=tmp_path / "ad"
    )
    assert asked["mdb"] == tmp_path / "data" / "mdb" and asked["enst"] == tmp_path / "data" / "enst"
    assert asked["own"] == (api.REFERENCES_DIR, tmp_path / "data")
    (args, kwargs) = asked["migrate"]
    assert args == (
        tmp_path / "cache",
        {"registry": tmp_path / "ad"},
        [
            mixes[0],
            tmp_path / "ms1",
            mixes[1],
            tmp_path / "ms2",
            mixes[2],
            tmp_path / "es1",
            mixes[3],
            tmp_path / "es2",
            mixes[4],
            mixes[5],
        ],
    )
    assert kwargs == {"dry_run": False, "previous_digests": None}


# --- setup_adapters --------------------------------------------------------------------------


def test_setup_gives_the_cancel_token_to_both_steps_and_reports_them_as_computed(
    monkeypatch, tmp_path
):
    root = tmp_path / "adapters"
    _plain_adapter(root, "transcribers", "adtof", weights=True)
    asked = []
    monkeypatch.setattr(
        adapters,
        "setup_environment",
        lambda spec, device, cancel: asked.append(("env", spec.id, device, cancel)) or ["python"],
    )
    monkeypatch.setattr(
        adapters,
        "setup_weights",
        lambda spec, python, cancel: asked.append(("weights", spec.id, python, cancel)),
    )
    token, steps = api.CancelToken(), []
    api.setup_adapters("adtof", "rocm", root, progress=steps.append, cancel=token)
    assert asked == [("env", "adtof", "rocm", token), ("weights", "adtof", ["python"], token)]
    assert [s.cached for s in steps if s.state == "done"] == [False, False]
    assert [s.cached for s in steps if s.state == "started"] == [False, False]


# --- analysis plans, modes and the device -------------------------------------------------------


def _devices_asked(monkeypatch):
    asked = []
    monkeypatch.setattr(
        api.adapters,
        "missing_setup",
        lambda spec, device="auto": asked.append(device) or ["environment"],
    )
    return asked


def test_mode_ready_asks_each_model_about_the_given_device(monkeypatch, tmp_path):
    root = tmp_path / "adapters"
    _plain_adapter(root, "transcribers", "adtof")
    _plain_adapter(root, "beats", "beat_this")
    asked = _devices_asked(monkeypatch)
    assert api.mode_ready("fast", device="cuda", adapters_root=root) == ["adtof", "beat_this"]
    assert asked == ["cuda", "cuda"]


def test_an_analysis_checks_the_setup_for_the_given_device(monkeypatch, tmp_path):
    root = tmp_path / "adapters"
    _plain_adapter(root, "transcribers", "adtof")
    _plain_adapter(root, "beats", "beat_this")
    asked = _devices_asked(monkeypatch)
    with pytest.raises(api.SetupMissing):
        api.transcribe_song(tmp_path / "x.wav", device="rocm", adapters_root=root)
    assert asked and set(asked) == {"rocm"}


def test_a_setup_missing_error_lists_the_commands_to_run(tmp_path):
    err = api.SetupMissing(["adtof", "beat_this"])
    assert str(err).startswith("not set up: adtof, beat_this")
    assert "stickler setup --adapter adtof; stickler setup --adapter beat_this" in str(err)


def test_a_separator_before_a_stem_only_model_is_fine_but_the_mix_is_not(tmp_path):
    root = tmp_path / "adapters"
    stem_only = _plain_adapter(root, "transcribers", "stem_only")
    (stem_only.path / "pyproject.toml").write_text(
        '[tool.stickler]\ninput = "stem"\n', encoding="utf-8"
    )
    _plain_adapter(root, "separators", "demucs")
    registry = adapters.discover(root)
    assert api._parse_pipeline("demucs+stem_only", registry) == ("demucs", "stem_only")
    with pytest.raises(ValueError, match="stem_only"):
        api._parse_pipeline("none+stem_only", registry)


def test_a_pipeline_mixing_the_piano_and_the_drums_is_refused(tmp_path):
    root = tmp_path / "adapters"
    piano = _plain_adapter(root, "separators", "roformer_piano")
    (piano.path / "pyproject.toml").write_text(
        '[tool.stickler]\ninstrument = "piano"\n', encoding="utf-8"
    )
    _plain_adapter(root, "transcribers", "adtof")
    registry = adapters.discover(root)
    with pytest.raises(ValueError, match="roformer_piano separates the piano, adtof transcribes"):
        api._parse_pipeline("roformer_piano+adtof", registry)


def test_a_failed_adapter_raises_its_own_message():
    failed = adapters.AdapterResult(False, None, {}, "out of memory")
    with pytest.raises(RuntimeError) as err:
        api._result(failed)
    assert str(err.value) == "out of memory"
    with pytest.raises(RuntimeError) as err:
        api._result(adapters.AdapterResult(False, None, {}, None))
    assert str(err.value) not in ("", "None")
    assert api._result(adapters.AdapterResult(True, Path("out"), {}, None)) == Path("out")


def test_a_cancelled_step_names_itself_and_started_steps_are_not_cached(tmp_path):
    token, seen = api.CancelToken(), []
    steps = api._Steps([("separate", "demucs"), ("beats", "beat_this")], seen.append, token)
    assert steps.run(lambda: ("v", False)) == "v"
    assert [(s.state, s.cached) for s in seen] == [("started", False), ("done", False)]
    assert seen[0].cached is False
    token.cancel()
    with pytest.raises(api.Cancelled, match="beats"):
        steps.run(lambda: ("w", False))


@pytest.mark.parametrize(
    ("kwargs", "name"),
    [
        ({"tempo": "fast"}, "tempo"),
        ({"beats_per_bar": 0}, "beats_per_bar"),
        ({"first_downbeat": 0}, "first_downbeat"),
        ({"divided_in": 4}, "divided_in"),
    ],
)
def test_impossible_corrections_say_which_setting_is_wrong(kwargs, name):
    with pytest.raises(ValueError, match=name):
        api.Corrections(**kwargs)


# --- what a transcription takes from each part ----------------------------------------------


def _hits_pipeline(tmp_path, monkeypatch, per_part):
    """transcribe_song in quality mode where each transcriber hears `per_part[name]` (pitches)."""
    import mido

    audio = tmp_path / "song.wav"
    audio.write_bytes(b"x")
    beats = tmp_path / "beats.json"
    beats.write_text(json.dumps({"beats": [0.0, 0.5], "downbeats": [0.0]}), encoding="utf-8")
    midis = {}
    for name, pitches in per_part.items():
        mid = mido.MidiFile(ticks_per_beat=480)
        track = mido.MidiTrack()
        mid.tracks.append(track)
        for k, pitch in enumerate(pitches):
            track.append(
                mido.Message("note_on", channel=9, note=pitch, velocity=90, time=480 * (k > 0))
            )
        midis[name] = tmp_path / f"{name}.mid"
        mid.save(midis[name])

    def fake(spec, source, cache, device, execute, timeout=None, cancel=None):
        out = {"demucs": tmp_path / "stem.wav", "beat_this": beats}.get(spec.id) or midis[spec.id]
        return adapters.AdapterResult(True, out, {}, None)

    registry = {
        n: adapters.AdapterSpec(n, stage, tmp_path)
        for n, stage in (
            ("demucs", "separators"),
            ("adtof", "transcribers"),
            ("muscriptor_m", "transcribers"),
            ("beat_this", "beats"),
        )
    }
    monkeypatch.setattr(runner, "cached_or_run", fake)
    monkeypatch.setattr(api.adapters, "discover", lambda root: registry)
    monkeypatch.setattr(api.adapters, "missing_setup", lambda spec, device="auto": [])
    return audio


def test_hits_outside_the_five_classes_come_from_the_first_part_only(tmp_path, monkeypatch):
    # quality mode: muscriptor_m (first part) keeps kick, snare, toms; adtof keeps hi-hat, cymbals
    audio = _hits_pipeline(
        tmp_path, monkeypatch, {"muscriptor_m": [36, 60, 42], "adtof": [42, 61, 49, 38]}
    )
    song = api.transcribe_song(audio, mode="quality", cache_dir=tmp_path)
    pitches = sorted(p for _, p, _ in song.hits)
    assert pitches == [
        36,
        42,
        49,
        60,
    ]  # 60 from the first part; 61, the kick and snare of adtof gone
    assert song.audio == audio and song.pipeline == "quality"


def test_a_part_that_hears_nothing_in_its_classes_adds_nothing(tmp_path, monkeypatch):
    audio = _hits_pipeline(tmp_path, monkeypatch, {"muscriptor_m": [60], "adtof": [60]})
    song = api.transcribe_song(audio, mode="quality", cache_dir=tmp_path)
    assert [p for _, p, _ in song.hits] == [60]


def test_the_beats_file_is_read_as_utf8(tmp_path, monkeypatch, text_files):
    audio = _hits_pipeline(tmp_path, monkeypatch, {"adtof": [36]})
    api.transcribe_song(audio, cache_dir=tmp_path)
    assert [s.encoding for s in text_files if s.call == "read" and s.name == "beats.json"] == [
        "utf-8"
    ]


# --- bar_lines -------------------------------------------------------------------------------


def test_bar_lines_hands_the_registry_and_the_cache_to_every_song(monkeypatch, tmp_path):
    songs = [own.Song(n, n, tmp_path / f"{n}.wav", tmp_path) for n in ("a", "b")]
    asked = []
    monkeypatch.setattr(own, "songs", lambda r, d: songs)
    monkeypatch.setattr(adapters, "discover", lambda root: {"registry": root})
    monkeypatch.setattr(api, "_bar_lines_song", lambda *a: asked.append(a) or a[0].id)
    out = api.bar_lines(cache_dir=tmp_path / "c", adapters_root=tmp_path / "a")
    assert out == ["a", "b"]
    assert asked == [(s, {"registry": tmp_path / "a"}, tmp_path / "c") for s in songs]


# --- the listening sample -------------------------------------------------------------------


def _spots():
    return [
        errors.Spot("s", 1.5, "SD", "ref", frozenset({"none+adtof", "combo+quality"})),
        errors.Spot("t", 2.0, "HH", "est", frozenset({"none+adtof"})),
    ]


def test_the_drawn_sample_is_written_in_order_and_read_back_whole(monkeypatch, tmp_path):
    asked = {}
    monkeypatch.setattr(
        api, "error_breakdowns", lambda *a, **k: asked.update(breakdowns=(a, k)) or {"found": 1}
    )
    monkeypatch.setattr(errors, "spots", lambda found: [found])
    monkeypatch.setattr(
        errors, "draw_sample", lambda *a, **k: asked.update(draw=(a, k)) or _spots()
    )
    where = tmp_path / "nested" / "listening"
    sample = api.draw_listening_sample(
        tmp_path / "c.yaml",
        ["none+adtof"],
        listening_dir=where,
        per_class_side=4,
        seed=7,
        data_dir=tmp_path / "d",
        cache_dir=tmp_path / "c",
        adapters_root=tmp_path / "a",
    )
    assert asked["breakdowns"] == (
        (tmp_path / "c.yaml", ["none+adtof"]),
        {"data_dir": tmp_path / "d", "cache_dir": tmp_path / "c", "adapters_root": tmp_path / "a"},
    )
    assert asked["draw"] == (([{"found": 1}], 4, 7), {})
    assert sample == _spots()
    rows = list(csv.DictReader((where / "sample.csv").open(encoding="utf-8", newline="")))
    assert [(r["n"], r["song"], r["class"], r["side"]) for r in rows] == [
        ("1", "s", "SD", "ref"),
        ("2", "t", "HH", "est"),
    ]
    assert rows[0]["pipelines"] == "combo+quality|none+adtof"  # sorted, bar-separated
    assert api.load_listening_sample(where) == sample


def test_the_sample_goes_into_an_existing_folder_too(monkeypatch, tmp_path):
    monkeypatch.setattr(api, "error_breakdowns", lambda *a, **k: {})
    monkeypatch.setattr(errors, "draw_sample", lambda *a, **k: _spots())
    tmp_path.joinpath("listening").mkdir()
    api.draw_listening_sample(listening_dir=tmp_path / "listening")
    assert (tmp_path / "listening" / "sample.csv").exists()


def test_the_default_draw_takes_ten_per_class_and_side_and_the_fixed_seed(monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(api, "error_breakdowns", lambda *a, **k: {})
    monkeypatch.setattr(errors, "draw_sample", lambda *a, **k: asked.append(a) or [])
    api.draw_listening_sample(listening_dir=tmp_path)
    assert asked == [([], api.SAMPLE_PER_CLASS_SIDE, errors.SEED)]


def test_the_sample_file_is_written_and_read_as_utf8_csv(monkeypatch, tmp_path, text_files):
    monkeypatch.setattr(api, "error_breakdowns", lambda *a, **k: {})
    monkeypatch.setattr(errors, "draw_sample", lambda *a, **k: _spots())
    api.draw_listening_sample(listening_dir=tmp_path)
    api.load_listening_sample(tmp_path)
    _is_utf8_csv(text_files, "sample.csv")


def test_the_verdict_file_is_written_and_read_as_utf8_csv(tmp_path, text_files):
    api.record_verdict(1, "yes", listening_dir=tmp_path)
    api.load_verdicts(tmp_path)
    _is_utf8_csv(text_files, "verdicts.csv")


def test_the_event_file_is_written_and_read_as_utf8_csv(tmp_path, text_files):
    api.record_listening_event("replay", listening_dir=tmp_path)
    api.record_listening_event("replay", listening_dir=tmp_path)  # reads what is there
    _is_utf8_csv(text_files, "events.csv")


def test_a_verdict_creates_missing_folders_and_appends_to_the_file(tmp_path):
    where = tmp_path / "a" / "b"
    api.record_verdict(1, "yes", listening_dir=where)
    api.record_verdict(2, "unclear", listening_dir=where)  # the folder exists by now
    assert (where / "verdicts.csv").read_text(encoding="utf-8").splitlines() == [
        "n,verdict",
        "1,yes",
        "2,unclear",
    ]
    assert api.load_verdicts(where) == {1: "yes", 2: "unclear"}


def test_an_event_creates_missing_folders_and_appends_to_the_file(tmp_path):
    where = tmp_path / "a" / "b"
    api.record_listening_event("replay", listening_dir=where, now=datetime(2026, 11, 14, 20, 0))
    api.record_listening_event("session", listening_dir=where, now=datetime(2026, 11, 15, 8, 30, 5))
    assert (where / "events.csv").read_text(encoding="utf-8").splitlines() == [
        "when,kind",
        "2026-11-14T20:00:00,replay",
        "2026-11-15T08:30:05,session",
    ]


def test_a_verdict_stamps_its_event_with_the_given_time(tmp_path):
    api.record_verdict(1, "no", listening_dir=tmp_path, now=datetime(2026, 11, 14, 20, 0))
    assert (tmp_path / "events.csv").read_text(encoding="utf-8").splitlines()[1] == (
        "2026-11-14T20:00:00,judged"
    )


def test_the_spots_of_the_sample_keep_every_pipeline(tmp_path):
    (tmp_path / "sample.csv").write_text(
        "n,song,time,class,side,pipelines\n1,s,1.5,SD,ref,none+adtof|combo+quality\n",
        encoding="utf-8",
    )
    (spot,) = api.load_listening_sample(tmp_path)
    assert spot.pipelines == frozenset({"none+adtof", "combo+quality"}) and spot.time == 1.5


# --- the next spot and its snippets ----------------------------------------------------------


def test_the_next_spot_is_drawn_from_the_given_folders_when_there_is_no_sample(
    monkeypatch, tmp_path
):
    asked = []
    monkeypatch.setattr(api, "draw_listening_sample", lambda **k: asked.append(k) or [])
    d = {"data_dir": tmp_path / "d", "cache_dir": tmp_path / "c", "adapters_root": tmp_path / "a"}
    assert api.next_listening_spot(listening_dir=tmp_path / "l", **d) is None
    assert asked == [{"listening_dir": tmp_path / "l", **d}]


def test_the_snippets_of_a_spot_are_written_into_the_snippets_folder(monkeypatch, tmp_path):
    kw = _listening_setup(monkeypatch, tmp_path)
    spot = api.next_listening_spot(**kw)
    folder = kw["listening_dir"] / "snippets"
    assert (spot.snippet, spot.loop) == (folder / "001.wav", folder / "001-loop.wav")
    assert spot.snippet.exists() and spot.loop.exists()


def test_a_missing_loop_is_written_again_but_a_complete_pair_is_left_alone(monkeypatch, tmp_path):
    kw = _listening_setup(monkeypatch, tmp_path)
    spot = api.next_listening_spot(**kw)
    spot.loop.unlink()
    assert api.next_listening_spot(**kw).loop.exists()
    spot.snippet.write_bytes(b"kept")
    api.next_listening_spot(**kw)
    assert spot.snippet.read_bytes() == b"kept"
    spot.snippet.unlink()
    assert api.next_listening_spot(**kw).snippet.exists()


def _silent_song(monkeypatch, asked):
    """_song_audio replaced: six seconds of silence for the mix and the stem."""
    import numpy as np

    silence = np.zeros(6 * api.listen.SR, dtype=np.float32)
    monkeypatch.setattr(api, "_song_audio", lambda *a: asked.append(a) or (silence, silence))


def test_the_snippets_come_from_the_song_of_the_spot(monkeypatch, tmp_path):
    kw = _listening_setup(monkeypatch, tmp_path)
    asked = []
    _silent_song(monkeypatch, asked)
    api.next_listening_spot(data_dir=tmp_path / "d", adapters_root=tmp_path / "a", **kw)
    assert asked == [("song", tmp_path / "d", tmp_path, tmp_path / "a")]


def test_a_listening_snippet_asks_for_the_song_in_the_given_folders(monkeypatch, tmp_path):
    asked = []
    _silent_song(monkeypatch, asked)
    api.listening_snippet(
        "song",
        3.0,
        tmp_path / "s.wav",
        data_dir=tmp_path / "d",
        cache_dir=tmp_path / "c",
        adapters_root=tmp_path / "a",
    )
    assert asked == [("song", tmp_path / "d", tmp_path / "c", tmp_path / "a")]


def test_the_plain_snippet_is_longer_than_the_loop(monkeypatch, tmp_path):
    _listening_setup(monkeypatch, tmp_path)
    plain = api.listening_snippet("song", 3.0, tmp_path / "p.wav", cache_dir=tmp_path)
    loop = api.listening_snippet("song", 3.0, tmp_path / "l.wav", cache_dir=tmp_path, loop=True)
    assert api.audio.duration(plain) > api.audio.duration(loop) + 1.0


def test_an_unknown_listening_event_is_named(tmp_path):
    with pytest.raises(ValueError, match="dance"):
        api.record_listening_event("dance", listening_dir=tmp_path)


def test_tuning_a_transcriber_without_activations_names_it(tmp_path):
    with pytest.raises(ValueError, match="nix"):
        api.tune_fusion([tmp_path / "c.yaml"], ["none"], transcriber="nix")
