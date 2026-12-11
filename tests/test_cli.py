"""The CLI is a thin layer over stickler.api (success criterion 9)."""

import ast
from pathlib import Path

import pytest
from procs import Processes
from typer.testing import CliRunner

from stickler import api, cli

CLI_SOURCE = Path(cli.__file__).read_text(encoding="utf-8")


def test_cli_imports_only_the_api_from_stickler():
    imported = set()
    for node in ast.walk(ast.parse(CLI_SOURCE)):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("stickler"):
            imported.update(f"{node.module}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Import):
            imported.update(a.name for a in node.names if a.name.startswith("stickler"))
    assert imported == {"stickler.api"}


def test_fetch_delegates_to_api(monkeypatch, tmp_path):
    calls = []

    def fake_fetch(name, data_dir):
        calls.append((name, data_dir))
        return 23

    monkeypatch.setattr(api, "fetch_dataset", fake_fetch)
    result = CliRunner().invoke(cli.app, ["fetch", "mdb", "--data-dir", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert calls == [("mdb", tmp_path)]
    assert "23" in result.output


def test_unknown_dataset_gives_error(tmp_path):
    result = CliRunner().invoke(cli.app, ["fetch", "gibtsnicht", "--data-dir", str(tmp_path)])
    assert result.exit_code != 0
    assert "gibtsnicht" in result.output


def test_setup_delegates_to_api(monkeypatch):
    calls = []
    monkeypatch.setattr(
        api,
        "setup_adapters",
        lambda adapter, device, progress=None, cancel=None: (
            calls.append((adapter, device)) or [adapter]
        ),
    )
    result = CliRunner().invoke(cli.app, ["setup", "--adapter", "adt_str", "--device", "rocm"])
    assert result.exit_code == 0, result.output
    assert calls == [("adt_str", "rocm")]
    assert "adt_str" in result.output


def test_run_and_eval_delegate_to_api(monkeypatch, tmp_path):
    from stickler.runner import Record

    rec = Record("mdb", "t", "none", "adt_str", None, None, None, None, "kaputt")
    monkeypatch.setattr(
        api,
        "run_benchmark",
        lambda cfg, device=None, progress=None, only=None: progress(1, 1, "x") or [rec],
    )
    result = CliRunner().invoke(cli.app, ["run", "--device", "cpu"])
    assert result.exit_code == 0, result.output
    assert "1 combinations, 1 errors" in result.output
    assert "kaputt" in result.output

    summary = [
        {
            "dataset": "mdb",
            "separator": "none",
            "transcriber": "adt_str",
            "scheme": "5",
            "tracks": 23,
            "errors": 0,
            "micro_f1": 0.7,
            "macro_f1": 0.6,
        }
    ]
    monkeypatch.setattr(api, "evaluate_benchmark", lambda cfg, results_dir=None, only=None: summary)
    result = CliRunner().invoke(cli.app, ["eval"])
    assert result.exit_code == 0, result.output
    assert "adt_str" in result.output and "0.700" in result.output


def test_doctor_prints_checks(monkeypatch):
    from stickler.doctor import Check

    monkeypatch.setattr(
        api, "run_doctor", lambda: [Check("gpu", True, "AMD"), Check("x", False, "fehlt")]
    )
    result = CliRunner().invoke(cli.app, ["doctor"])
    assert result.exit_code == 0
    assert "✓ gpu" in result.output and "✗ x" in result.output


def test_bar_lines_prints_each_song_and_the_sum(monkeypatch):
    from stickler.barlines import Fit

    reports = [
        api.BarLineReport("gut", "G", True, None, ("4/4",), 100, Fit(1.0, 1.0), Fit(0.9, 0.9), 1),
        api.BarLineReport("halb", "H", True, None, ("4/4", "6/4"), 80, Fit(0.5, 0.5), Fit(1, 1)),
        api.BarLineReport(
            "anders", "A", False, "another beat", ("6/8",), 90, Fit(0.0, 0.0), Fit(0.0, 0.0)
        ),
        api.BarLineReport("ohne", "O", False, "Score missing"),
    ]
    monkeypatch.setattr(api, "bar_lines", lambda song=None: reports)
    out = CliRunner().invoke(cli.app, ["bar-lines"]).output
    assert "✓ gut" in out and "F1 1.00" in out and "other lengths: 1" in out
    assert "4/4,6/4" in out and "✗ anders" in out and "not counted: another beat" in out
    assert "✗ ohne" in out and "Score missing" in out
    assert "2 of 4 songs counted: mean F1 0.75, median 0.75, below 0.5: 0, 0.95 or more: 1" in out


def test_bar_lines_reports_an_unknown_song(monkeypatch):
    def unknown(song=None):
        raise ValueError("Song 'nix' unknown")

    monkeypatch.setattr(api, "bar_lines", unknown)
    result = CliRunner().invoke(cli.app, ["bar-lines", "nix"])
    assert result.exit_code == 1 and "unknown" in result.output


def test_align_prints_quality_and_reasons(monkeypatch, tmp_path):
    q = {
        "beat_fit": 1.0,
        "coverage": 0.6,
        "explained": 0.95,
        "evaluated_seconds": 140.0,
        "excluded_strong": 0.05,
        "score_unmatched": 0.08,
    }
    reports = [
        api.AlignReport("gut", "Gut", True, {**q, "coverage": 0.99}, [], 3.0, tmp_path / "c.wav"),
        api.AlignReport("schlecht", "S", False, q, ["coverage = 0.600 (limit ≥ 0.85)"], 0, None),
        api.AlignReport("ohne", "O", False, {}, [], 0.0, None, "Score missing"),
        api.AlignReport(
            "ohr",
            "E",
            True,
            q,
            ["explained = 0.700 (limit ≥ 0.9)"],
            0,
            None,
            approved_by_ear="checked click.wav",
        ),
    ]
    monkeypatch.setattr(api, "align_songs", lambda song=None: reports)
    result = CliRunner().invoke(cli.app, ["align"])
    assert result.exit_code == 0
    assert "✓ gut" in result.output and "✗ schlecht" in result.output
    assert "limit ≥ 0.85" in result.output and "Score missing" in result.output
    assert "score passages not in the recording: 8.0% (info)" in result.output
    assert "✓ ohr" in result.output and "approved by ear: checked click.wav" in result.output


def test_run_and_eval_accept_another_config(monkeypatch, tmp_path):
    cfg = tmp_path / "own.yaml"
    seen = {}
    monkeypatch.setattr(
        api,
        "run_benchmark",
        lambda c, device=None, progress=None, only=None: seen.setdefault("run", c) and [],
    )
    monkeypatch.setattr(
        api,
        "evaluate_benchmark",
        lambda c, results_dir=None, only=None: seen.update(eval=c, out=results_dir) or [],
    )
    assert CliRunner().invoke(cli.app, ["run", "--config", str(cfg)]).exit_code == 0
    assert CliRunner().invoke(cli.app, ["eval", "--config", str(cfg)]).exit_code == 0
    assert seen == {"run": cfg, "eval": cfg, "out": api.RESULTS_DIR / "own"}


def test_errors_prints_the_breakdown_per_pipeline(monkeypatch, tmp_path):
    cfg = tmp_path / "own.yaml"
    seen = {}
    row = {"pipeline": "none+adtof", "class": "HH", "tp": 900, "missed": 40, "invented": 30}
    row |= {"off_time": 5, "confused_ref": 25, "confused_est": 3}
    row |= {"ref_as_KD": 0, "ref_as_SD": 2, "ref_as_HH": 0, "ref_as_CY": 23}

    def fake(c, pipelines, results_dir=None, only=None):
        seen.update(config=c, pipelines=pipelines, out=results_dir)
        return [row]

    monkeypatch.setattr(api, "error_breakdown", fake)
    result = CliRunner().invoke(cli.app, ["errors", "--config", str(cfg)])
    assert result.exit_code == 0, result.output
    assert seen == {"config": cfg, "pipelines": api.ERROR_PIPELINES, "out": api.RESULTS_DIR / "own"}
    line = next(x for x in result.output.splitlines() if "HH" in x and "900" in x)
    assert "HH→CY 23" in line and "none+adtof" in line
    assert "errors.csv" in result.output


def test_errors_reports_a_bad_pipeline(monkeypatch):
    def boom(c, pipelines, results_dir=None, only=None):
        raise ValueError("not in benchmark.yaml: none+nix")

    monkeypatch.setattr(api, "error_breakdown", boom)
    result = CliRunner().invoke(cli.app, ["errors", "--pipeline", "none+nix"])
    assert result.exit_code == 1 and "none+nix" in result.output


def test_run_and_eval_restricted_to_some_tracks(monkeypatch):
    seen = {}
    monkeypatch.setattr(
        api,
        "run_benchmark",
        lambda c, device=None, progress=None, only=None: seen.update(run=only) or [],
    )
    monkeypatch.setattr(
        api, "evaluate_benchmark", lambda c, results_dir=None, only=None: seen.update(ev=only) or []
    )
    assert CliRunner().invoke(cli.app, ["run", "--only", "a,b"]).exit_code == 0
    assert CliRunner().invoke(cli.app, ["eval", "--only", "b"]).exit_code == 0
    assert seen == {"run": {"a", "b"}, "ev": {"b"}}


def test_report_delegates_to_api(monkeypatch, tmp_path):
    monkeypatch.setattr(api, "write_report", lambda: tmp_path / "report.html")
    result = CliRunner().invoke(cli.app, ["report"])
    assert result.exit_code == 0, result.output
    assert "report.html" in result.output


def test_notate_prints_outputs_and_exports_drums(monkeypatch, tmp_path):
    from stickler.api import Notation, SongTranscription

    t = SongTranscription(
        tmp_path / "s.mp3",
        "quality",
        tmp_path / "drums.wav",
        [0.0, 0.5],
        [0.0],
        [(0.0, 36, 100)],
    )
    seen = {}

    def fake_notate(audio, out=None, *, pipeline, mode, drums, pdf=True, **kw):
        seen.update(audio=audio, out=out, pipeline=pipeline, mode=mode, want_drums=drums, pdf=pdf)
        seen.update(kw)
        return Notation(tmp_path / "s.musicxml", None, "MuseScore not installed", t)

    monkeypatch.setattr(api, "notate", fake_notate)
    monkeypatch.setattr(
        api, "export_drum_track", lambda stem, dest: seen.setdefault("drums", (stem, dest))[1]
    )
    result = CliRunner().invoke(
        cli.app,
        [
            "notate",
            str(tmp_path / "s.mp3"),
            "--mode",
            "quality",
            "--drums",
            str(tmp_path / "d.flac"),
            "--no-pdf",
        ],
    )
    assert result.exit_code == 0, result.output
    assert seen["mode"] == "quality" and seen["pipeline"] is None and seen["pdf"] is False
    assert seen["want_drums"] is True and "quality" in result.output
    assert seen["simplify"] is True and seen["repeats"] is True
    assert seen["drums"] == (tmp_path / "drums.wav", tmp_path / "d.flac")
    assert "s.musicxml" in result.output and "MuseScore not installed" in result.output


def test_notate_prints_each_step(monkeypatch, tmp_path):
    from stickler.api import Notation, SongTranscription, Step

    t = SongTranscription(tmp_path / "s.mp3", "fast", None, [0.0, 0.5], [0.0], [])

    def fake_notate(audio, out=None, *, progress, **kw):
        progress(Step("transcribe", 1, 2, "started", adapter="adtof"))
        progress(Step("transcribe", 1, 2, "done", cached=True, adapter="adtof"))
        progress(Step("engrave", 2, 2, "started"))
        progress(Step("engrave", 2, 2, "done"))
        return Notation(tmp_path / "s.musicxml", None, None, t)

    monkeypatch.setattr(api, "notate", fake_notate)
    result = CliRunner().invoke(cli.app, ["notate", str(tmp_path / "s.mp3"), "--no-pdf"])
    assert result.exit_code == 0, result.output
    assert "[1/2] transcribe (adtof) … cached" in result.output
    assert "[2/2] engrave … done" in result.output


def test_notate_prints_a_step_once_however_often_it_reports_its_share(monkeypatch, tmp_path):
    from stickler.api import Notation, SongTranscription, Step

    t = SongTranscription(tmp_path / "s.mp3", "fast", None, [0.0, 0.5], [0.0], [])

    def fake_notate(audio, out=None, *, progress, **kw):
        progress(Step("separate", 1, 1, "started", adapter="demucs"))
        progress(Step("separate", 1, 1, "started", adapter="demucs", share=0.5))
        progress(Step("separate", 1, 1, "done", adapter="demucs"))
        return Notation(tmp_path / "s.musicxml", None, None, t)

    monkeypatch.setattr(api, "notate", fake_notate)
    result = CliRunner().invoke(cli.app, ["notate", str(tmp_path / "s.mp3"), "--no-pdf"])
    assert result.exit_code == 0, result.output
    assert result.output.count("[1/1] separate") == 1


def test_setup_prints_each_step(monkeypatch):
    from stickler.api import Step

    def fake_setup(adapter, device, progress, cancel=None):
        for index, step_id in enumerate(("environment:beat_this", "weights:beat_this"), 1):
            progress(Step(step_id, index, 2, "started", adapter="beat_this"))
            progress(Step(step_id, index, 2, "done", adapter="beat_this"))
        return [adapter]

    monkeypatch.setattr(api, "setup_adapters", fake_setup)
    result = CliRunner().invoke(cli.app, ["setup", "--adapter", "beat_this"])
    assert result.exit_code == 0, result.output
    assert "[1/2] environment:beat_this … done" in result.output
    assert "[2/2] weights:beat_this … done" in result.output


def test_notate_can_write_every_bar_exactly(monkeypatch, tmp_path):
    seen = {}

    def fake_notate(audio, out=None, **kw):
        seen.update(kw)
        raise ValueError("stop here")

    monkeypatch.setattr(api, "notate", fake_notate)
    args = ["notate", str(tmp_path / "s.mp3"), "--no-simplify", "--no-repeats"]
    CliRunner().invoke(cli.app, args)
    assert seen["simplify"] is False and seen["repeats"] is False


def test_notate_can_write_after_gould(monkeypatch, tmp_path):
    seen = {}

    def fake_notate(audio, out=None, **kw):
        seen.update(kw)
        raise ValueError("stop here")

    monkeypatch.setattr(api, "notate", fake_notate)
    CliRunner().invoke(cli.app, ["notate", str(tmp_path / "s.mp3")])
    assert seen["style"] == "compact"
    CliRunner().invoke(cli.app, ["notate", str(tmp_path / "s.mp3"), "--style", "gould"])
    assert seen["style"] == "gould"
    seen.clear()
    result = CliRunner().invoke(cli.app, ["notate", str(tmp_path / "s.mp3"), "--style", "x"])
    assert result.exit_code == 2 and not seen


def test_notate_error_exits_nonzero(monkeypatch, tmp_path):
    def boom(audio, out=None, **kw):
        raise ValueError("pipeline: unknown transcriber 'nix'")

    monkeypatch.setattr(api, "notate", boom)
    result = CliRunner().invoke(cli.app, ["notate", str(tmp_path / "s.mp3")])
    assert result.exit_code == 1 and "unknown transcriber" in result.output


def test_remote_delegates_to_api(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(
        api,
        "run_remote",
        lambda host, port, config, pod_id=None, wipe=False: seen.update(
            host=host, port=port, config=config, pod=pod_id, wipe=wipe
        ),
    )
    result = CliRunner().invoke(
        cli.app,
        [
            "remote",
            "root@h",
            "--port",
            "2222",
            "--config",
            "config/own.yaml",
            "--pod-id",
            "p1",
            "--wipe",
        ],
    )
    assert result.exit_code == 0, result.output
    assert seen == {
        "host": "root@h",
        "port": 2222,
        "config": Path("config/own.yaml"),
        "pod": "p1",
        "wipe": True,
    }


def test_cache_migrate_reports(monkeypatch):
    from stickler.cachemigration import Report

    seen = {}

    def fake(dry_run, rekey_from):
        seen.update(dry_run=dry_run, rekey_from=rekey_from)
        return Report(3, 1, 2, 4)

    monkeypatch.setattr(api, "migrate_cache", fake)
    result = CliRunner().invoke(cli.app, ["cache-migrate", "--dry-run", "--rekey-from", "d.json"])
    assert result.exit_code == 0
    assert "would move 3" in result.output and "1 duplicates" in result.output
    assert seen == {"dry_run": True, "rekey_from": Path("d.json")}


def test_cache_digests_writes_snapshot(monkeypatch):
    seen = []
    monkeypatch.setattr(api, "save_digests", seen.append)
    result = CliRunner().invoke(cli.app, ["cache-digests", "d.json"])
    assert result.exit_code == 0 and seen == [Path("d.json")]


def test_remote_with_nothing_missing_says_so(monkeypatch):
    monkeypatch.setattr(api, "run_remote", lambda *a, **k: [])
    result = CliRunner().invoke(cli.app, ["remote", "root@h", "--config", "config/own.yaml"])
    assert result.exit_code == 0 and "Nothing to compute" in result.output


class _FakeProcess:
    def __init__(self, log, what):
        self.log, self.what = log, what

    def wait(self):
        self.log.append(("done", self.what))

    def terminate(self):
        self.log.append(("stopped", self.what))


def _fake_listening(monkeypatch, tmp_path, total=2):
    from stickler.errors import Spot

    log, verdicts = [], {}

    def next_spot():
        n = len(verdicts) + 1
        if n > total:
            return None
        spot = Spot("song", float(n), "HH", "ref", frozenset({"none+adtof"}))
        return api.ListeningSpot(
            n, total, spot, "Is there a hi-hat hit?", tmp_path / f"{n}.wav", tmp_path / f"{n}l.wav"
        )

    def play(path, loop=False, half_speed=False):
        what = (path.name, loop, half_speed)
        log.append(("play", what))
        return _FakeProcess(log, what)

    monkeypatch.setattr(api, "next_listening_spot", next_spot)
    monkeypatch.setattr(api, "play", play)

    def verdict(n, v):
        verdicts[n] = v
        return ["BANNER first hit"] if n == 1 else []

    def event(kind):
        log.append(("event", kind))
        return [f"BANNER {kind}"] if kind == "replay" else []

    monkeypatch.setattr(api, "record_verdict", verdict)
    monkeypatch.setattr(api, "record_listening_event", event)
    monkeypatch.setattr(api, "badge_collection", lambda: f"Badges: {len(verdicts)} of 11")
    monkeypatch.setattr(api, "finale", lambda: f"SHOWDOWN\nBadges: {len(verdicts)} of 11")
    return log, verdicts


def test_listen_loops_each_spot_at_half_speed_until_the_answer(monkeypatch, tmp_path):
    log, verdicts = _fake_listening(monkeypatch, tmp_path)
    result = CliRunner().invoke(cli.app, ["listen"], input="y\nu\n")
    assert result.exit_code == 0, result.output
    assert verdicts == {1: "yes", 2: "unclear"}
    assert "[1/2] Is there a hi-hat hit?" in result.output and "ref" not in result.output
    assert log == [
        ("event", "session"),
        ("play", ("1l.wav", True, True)),  # straight into the slow loop
        ("stopped", ("1l.wav", True, True)),  # the answer stops it
        ("done", ("1l.wav", True, True)),
        ("play", ("2l.wav", True, True)),
        ("stopped", ("2l.wav", True, True)),
        ("done", ("2l.wav", True, True)),
    ]
    assert "All 2 spots judged" in result.output and "BANNER first hit" in result.output
    assert "SHOWDOWN" in result.output
    assert "Badges: 2 of 11" in result.output


def test_listen_offers_the_passage_and_normal_speed(monkeypatch, tmp_path):
    log, verdicts = _fake_listening(monkeypatch, tmp_path, total=1)
    result = CliRunner().invoke(cli.app, ["listen"], input="r\nl\ns\nx\nn\n")
    assert result.exit_code == 0, result.output
    plays = [what for kind, what in log if kind == "play"]
    assert plays == [
        ("1l.wav", True, True),
        ("1.wav", False, False),  # r: the whole passage once ...
        ("1l.wav", True, True),  # ... then back to the slow loop
        ("1l.wav", True, False),  # l: normal speed
        ("1l.wav", True, True),  # s: half speed again (an unknown key changes nothing)
    ]
    assert [x for x in log if x[0] == "event"].count(("event", "replay")) == 3
    assert verdicts == {1: "no"} and "BANNER replay" in result.output


def test_listen_can_stop_and_says_how_far_it_got(monkeypatch, tmp_path):
    log, verdicts = _fake_listening(monkeypatch, tmp_path, total=3)
    result = CliRunner().invoke(cli.app, ["listen"], input="n\nq\n")
    assert result.exit_code == 0, result.output
    assert verdicts == {1: "no"} and log[-2:] == [
        ("stopped", ("2l.wav", True, True)),
        ("done", ("2l.wav", True, True)),
    ]
    assert "1 of 3 judged" in result.output and "Badges: 1 of 11" in result.output


def test_listen_when_everything_is_judged(monkeypatch, tmp_path):
    _fake_listening(monkeypatch, tmp_path, total=0)
    result = CliRunner().invoke(cli.app, ["listen"])
    assert result.exit_code == 0 and "All spots are judged" in result.output
    assert "SHOWDOWN" in result.output and "Badges" in result.output


def test_listen_reports_a_missing_stem(monkeypatch):
    def boom():
        raise RuntimeError("song: no cached drum stem")

    monkeypatch.setattr(api, "next_listening_spot", boom)
    result = CliRunner().invoke(cli.app, ["listen"])
    assert result.exit_code == 1 and "drum stem" in result.output


def _ctrl_c_when(pid_file: Path, seen: dict) -> None:
    """Presses Ctrl+C (SIGINT to this process) once the process writing `pid_file` runs."""
    import signal
    import threading
    import time

    def press() -> None:
        while not (pid_file.exists() and pid_file.read_text(encoding="utf-8")):
            time.sleep(0.01)
        seen["pid"] = int(pid_file.read_text(encoding="utf-8"))
        seen["group"] = Processes.group(seen["pid"])
        # not os.kill(os.getpid(), SIGINT): on Windows that ends this process outright
        signal.raise_signal(signal.SIGINT)

    threading.Thread(target=press, daemon=True).start()


def test_ctrl_c_cancels_notate_and_ends_the_model(
    monkeypatch, tmp_path, processes, adapter_fixtures
):
    import signal

    from stickler import adapters, runner

    spec = adapters.discover(adapter_fixtures)["sleepy"]
    adapters.setup_adapter(spec)
    song = tmp_path / "s.wav"
    song.write_bytes(b"x")
    real = api.notate
    fixed = {"pipeline": "none+sleepy", "cache_dir": tmp_path, "adapters_root": adapter_fixtures}
    monkeypatch.setattr(api, "notate", lambda a, o=None, **kw: real(a, o, **{**kw, **fixed}))
    seen = {}
    _ctrl_c_when(runner.cache_dir_for(tmp_path, spec, song) / "pid", seen)
    result = CliRunner().invoke(cli.app, ["notate", str(song), "--no-pdf"])
    assert result.exit_code == 130, result.output
    assert "Cancelled" in result.output
    assert processes.group_gone(seen["group"]), "the model keeps running after Ctrl+C"
    assert not processes.running(seen["pid"]), "the model keeps running after Ctrl+C"
    assert signal.getsignal(signal.SIGINT) is signal.default_int_handler


def test_ctrl_c_cancels_setup_and_ends_setup_py(monkeypatch, tmp_path, processes):
    d = tmp_path / "transcribers" / "slow"
    d.mkdir(parents=True)
    (d / "run.py").write_text("", encoding="utf-8")
    (d / "pyproject.toml").write_text(
        '[project]\nname = "slow"\nversion = "0"\nrequires-python = ">=3.12,<3.13"\n',
        encoding="utf-8",
    )
    (d / "setup.py").write_text(
        "import os, time\nfrom pathlib import Path\n"
        "(Path(__file__).parent / 'pid').write_text(str(os.getpid()))\ntime.sleep(60)\n",
        encoding="utf-8",
    )
    real = api.setup_adapters
    monkeypatch.setattr(
        api, "setup_adapters", lambda a, device, **kw: real(a, device, tmp_path, **kw)
    )
    seen = {}
    _ctrl_c_when(d / "pid", seen)
    result = CliRunner().invoke(cli.app, ["setup", "--adapter", "slow"])
    assert result.exit_code == 130, result.output
    assert "Cancelled" in result.output
    assert processes.group_gone(seen["group"]), "setup.py keeps running after Ctrl+C"
    assert not processes.running(seen["pid"]), "setup.py keeps running after Ctrl+C"


def test_a_second_ctrl_c_stops_at_once():
    import signal

    with cli._ctrl_c_cancels() as token:
        signal.raise_signal(signal.SIGINT)
        assert token.is_set()
        with pytest.raises(KeyboardInterrupt):
            signal.raise_signal(signal.SIGINT)


def test_piano_prints_its_steps_and_saves_both_files(monkeypatch, tmp_path):
    from stickler.api import PianoTranscription, Step

    seen = {}
    song = tmp_path / "s.mp3"
    (tmp_path / "p.wav").write_bytes(b"sound")
    result = PianoTranscription(song, tmp_path / "p.wav", tmp_path / "p.mid", [], [], [], [])

    def fake_piano(audio, *, device, progress, cancel):
        seen.update(audio=audio, device=device)
        progress(Step("separate", 1, 3, "started", adapter="roformer_piano"))
        progress(Step("separate", 1, 3, "done", adapter="roformer_piano"))
        return result

    def fake_save(transcription, folder):
        seen.update(saved=(transcription, folder))
        return [folder / "piano.mid", folder / "piano.wav"]

    monkeypatch.setattr(api, "transcribe_piano", fake_piano)
    monkeypatch.setattr(api, "save_piano", fake_save)
    out = CliRunner().invoke(cli.app, ["piano", str(song), "--out", str(tmp_path / "o")])
    assert out.exit_code == 0, out.output
    assert seen == {"audio": song, "device": "auto", "saved": (result, tmp_path / "o")}
    assert "[1/3] separate (roformer_piano) … done" in out.output
    assert f"Notes: 0\nMIDI: {tmp_path / 'o' / 'piano.mid'}" in out.output


def test_piano_separates_again_when_only_the_notes_are_left(monkeypatch, tmp_path):
    from stickler.api import PianoTranscription

    song, stem, midi = (tmp_path / name for name in ("s.mp3", "piano.wav", "piano.mid"))
    midi.write_bytes(b"notes")
    heard = PianoTranscription(song, stem, midi, [], [], [], [])

    def separate(audio, **kw):
        assert audio == song and kw["device"] == "auto"
        stem.write_bytes(b"sound")
        return stem

    monkeypatch.setattr(api, "transcribe_piano", lambda audio, **kw: heard)
    monkeypatch.setattr(api, "separate_piano", separate)
    out = CliRunner().invoke(cli.app, ["piano", str(song), "--out", str(tmp_path / "o")])
    assert out.exit_code == 0, out.output
    assert (tmp_path / "o" / "piano.wav").read_bytes() == b"sound"


def test_piano_without_its_models_says_how_to_set_them_up(monkeypatch, tmp_path):
    def missing(audio, **kw):
        raise api.SetupMissing(["roformer_piano", "transkun"])

    monkeypatch.setattr(api, "transcribe_piano", missing)
    out = CliRunner().invoke(cli.app, ["piano", str(tmp_path / "s.mp3"), "--out", "o"])
    assert out.exit_code == 1
    assert "stickler setup --adapter roformer_piano" in out.output


def test_notate_writes_the_piano_when_asked(monkeypatch, tmp_path):
    from stickler.api import Notation, PianoTranscription

    seen = {}
    song = tmp_path / "s.mp3"
    heard = PianoTranscription(song, tmp_path / "p.wav", tmp_path / "p.mid", [], [], [0.0], [])

    def fake_notate(audio, out=None, **kw):
        seen.update(kw)
        return Notation(tmp_path / "s.piano.musicxml", None, "off", heard)

    monkeypatch.setattr(api, "notate", fake_notate)
    result = CliRunner().invoke(cli.app, ["notate", str(song), "--instrument", "piano", "--no-pdf"])
    assert result.exit_code == 0, result.output
    assert seen["instrument"] == "piano"
    assert "Instrument: piano, 0 notes" in result.output
    assert f"MusicXML: {tmp_path / 's.piano.musicxml'}" in result.output
