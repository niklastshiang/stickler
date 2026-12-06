"""Tests for the adapter contract (subprocess, meta.json, error log, extensibility)."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from procs import Processes

from stickler import adapters
from stickler.midi import read_drum_notes

FIXTURES = Path(__file__).parent / "fixtures" / "adapters"


@pytest.fixture(scope="module")
def registry():
    return adapters.discover(FIXTURES)


def test_discover_finds_adapters_by_folder(registry):
    assert set(registry) == {"dummy", "broken", "copysep", "stemonly", "sleepy"}
    assert registry["dummy"].stage == "transcribers"
    assert registry["dummy"].expected_output == "drums.mid"


def test_discover_ignores_folders_without_run_py(tmp_path):
    (tmp_path / "transcribers" / "halb").mkdir(parents=True)
    assert adapters.discover(tmp_path) == {}


def test_discover_rejects_unknown_stage(tmp_path):
    d = tmp_path / "mixers" / "x"
    d.mkdir(parents=True)
    (d / "run.py").write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="mixers"):
        adapters.discover(tmp_path)


def test_dummy_adapter_runs_and_writes_meta(registry, tmp_path):
    audio = tmp_path / "in.wav"
    audio.write_bytes(b"")
    result = adapters.run_adapter(registry["dummy"], audio, tmp_path / "out", device="cpu")
    assert result.ok, result.error
    assert result.output == tmp_path / "out" / "drums.mid"
    assert read_drum_notes(result.output) == [(0.5, 36), (1.0, 38)]
    meta = json.loads((tmp_path / "out" / "meta.json").read_text(encoding="utf-8"))
    assert meta["adapter"] == "dummy"
    assert meta["version"] == "1.0"
    assert meta["device"] == "cpu"
    assert meta["seconds"] >= 0
    assert meta["peak_rss_mb"] > 0
    assert result.meta == meta


def test_broken_adapter_is_logged_not_raised(registry, tmp_path):
    audio = tmp_path / "in.wav"
    audio.write_bytes(b"")
    result = adapters.run_adapter(registry["broken"], audio, tmp_path / "out", device="cpu")
    assert not result.ok
    assert "Model exploded" in result.error
    assert "Model exploded" in (tmp_path / "out" / "error.log").read_text(encoding="utf-8")


def test_missing_output_counts_as_error(tmp_path):
    spec = adapters.AdapterSpec(id="leer", stage="transcribers", path=tmp_path)
    (tmp_path / "run.py").write_text("", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "leer"\nversion = "0"\nrequires-python = ">=3.12,<3.13"\n',
        encoding="utf-8",
    )
    result = adapters.run_adapter(spec, tmp_path / "in.wav", tmp_path / "out", device="cpu")
    assert not result.ok
    assert "drums.mid" in result.error


def test_invalid_device_is_rejected(registry, tmp_path):
    with pytest.raises(ValueError, match="device"):
        adapters.run_adapter(registry["dummy"], tmp_path / "x.wav", tmp_path / "o", device="tpu")


def test_discover_skips_underscore_folders(tmp_path):
    d = tmp_path / "_common" / "helfer"
    d.mkdir(parents=True)
    (d / "run.py").write_text("", encoding="utf-8")
    assert adapters.discover(tmp_path) == {}


def test_timeout_is_logged(registry, tmp_path):
    result = adapters.run_adapter(
        registry["dummy"], tmp_path / "in.wav", tmp_path / "out", device="cpu", timeout=0.001
    )
    assert not result.ok
    assert "time limit" in result.error


def test_setup_adapter_syncs_and_runs_setup_py(registry):
    marker = registry["dummy"].path / ".setup-done"
    marker.unlink(missing_ok=True)
    adapters.setup_adapter(registry["dummy"])
    assert marker.read_text(encoding="utf-8") == "ok"


def test_setup_without_setup_py_only_syncs(registry):
    adapters.setup_adapter(registry["broken"])  # must not raise


def test_setup_failure_raises(tmp_path):
    (tmp_path / "pyproject.toml").write_text("kaputt = [", encoding="utf-8")
    spec = adapters.AdapterSpec(id="kaputt", stage="transcribers", path=tmp_path)
    with pytest.raises(RuntimeError, match="kaputt"):
        adapters.setup_adapter(spec)


def test_input_requirement_is_read(registry):
    assert registry["stemonly"].needs_stem
    assert not registry["dummy"].needs_stem


def test_timeout_kills_model_process_under_uv(registry, tmp_path, processes):
    import time

    out = tmp_path / "out"
    start = time.monotonic()
    result = adapters.run_adapter(registry["sleepy"], tmp_path / "a.wav", out, timeout=5)
    assert time.monotonic() - start < 20
    assert not result.ok and "time limit" in result.error
    pid = int((out / "pid").read_text(encoding="utf-8"))
    time.sleep(0.5)
    assert not processes.running(pid), "model process keeps running after the time limit"


def _cancel_when_running(pid_file: Path, token, seen: dict) -> None:
    """Sets `token` once the model process has written its pid; records the pid, its process
    group and the moment of cancelling in `seen`."""
    import threading
    import time

    def watch() -> None:
        while not (pid_file.exists() and pid_file.read_text(encoding="utf-8")):
            time.sleep(0.01)
        seen["pid"] = int(pid_file.read_text(encoding="utf-8"))
        seen["group"] = Processes.group(seen["pid"])
        seen["at"] = time.monotonic()
        token.cancel()

    threading.Thread(target=watch, daemon=True).start()


def test_cancel_ends_the_process_group_within_a_second(registry, tmp_path, processes):
    import time

    out = tmp_path / "out"
    token, seen = adapters.CancelToken(), {}
    _cancel_when_running(out / "pid", token, seen)
    with pytest.raises(adapters.Cancelled):
        adapters.run_adapter(registry["sleepy"], tmp_path / "a.wav", out, timeout=30, cancel=token)
    assert time.monotonic() - seen["at"] < 1
    assert processes.group_gone(seen["group"]), "a process of the adapter's group survived"
    assert not processes.running(seen["pid"]), "the model process survived"


def test_cancelled_run_leaves_no_output_behind(registry, tmp_path):
    out = tmp_path / "out"
    token, seen = adapters.CancelToken(), {}
    _cancel_when_running(out / "pid", token, seen)
    with pytest.raises(adapters.Cancelled):
        adapters.run_adapter(registry["sleepy"], tmp_path / "a.wav", out, timeout=30, cancel=token)
    assert not out.exists()


def test_an_unset_token_changes_nothing(registry, tmp_path):
    token = adapters.CancelToken()
    result = adapters.run_adapter(
        registry["dummy"], tmp_path / "in.wav", tmp_path / "out", device="cpu", cancel=token
    )
    assert result.ok, result.error
    assert not token.is_set()


COMMON = Path(__file__).parents[1] / "adapters" / "_common"


def _local_adapter(root: Path, name: str = "t", weights: bool = True) -> adapters.AdapterSpec:
    """An adapter outside the fixtures, set up offline: its only dependency is the local
    stickler-adapter package; its setup.py "downloads" weights."""
    d = root / "transcribers" / name
    d.mkdir(parents=True)
    (d / "run.py").write_text("", encoding="utf-8")
    (d / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "0"\nrequires-python = ">=3.12,<3.13"\n'
        'dependencies = ["stickler-adapter"]\n'
        "[tool.uv.sources]\n"
        f'stickler-adapter = {{ path = "{COMMON.as_posix()}", editable = true }}\n',
        encoding="utf-8",
    )
    if weights:
        (d / "setup.py").write_text(
            "from pathlib import Path\n"
            "w = Path(__file__).parent / 'weights' / 'hub'\n"
            "w.mkdir(parents=True, exist_ok=True)\n"
            "(w / 'model.ckpt').write_bytes(b'x')\n",
            encoding="utf-8",
        )
    return adapters.AdapterSpec(id=name, stage="transcribers", path=d)


def test_an_adapter_without_environment_is_not_set_up(tmp_path):
    spec = _local_adapter(tmp_path)
    assert adapters.missing_setup(spec) == ["environment", "weights"]


def test_an_empty_venv_left_by_a_killed_sync_does_not_count(tmp_path):
    spec = _local_adapter(tmp_path, weights=False)
    (spec.path / ".venv").mkdir()
    assert adapters.missing_setup(spec) == ["environment"]


def test_a_finished_setup_is_ready(tmp_path):
    spec = _local_adapter(tmp_path)
    adapters.setup_adapter(spec)
    assert adapters.missing_setup(spec) == []
    assert adapters.missing_setup(_local_adapter(tmp_path, "nw", weights=False)) == ["environment"]


def test_cancelling_the_weights_download_keeps_them_not_set_up(tmp_path, processes):
    """setup.py hangs mid-download; cancel kills its group. As measured in Task 32 the weights
    then do not count, and the next setup cleans up the partial file and finishes."""
    spec = _local_adapter(tmp_path)
    setup_py = spec.path / "setup.py"
    finishing = setup_py.read_text(encoding="utf-8")
    setup_py.write_text(
        "import os, time\nfrom pathlib import Path\n"
        "w = Path(__file__).parent / 'weights' / 'hub'\n"
        "w.mkdir(parents=True, exist_ok=True)\n"
        "(w / 'model.ckpt.1a2b.partial').write_bytes(b'half')\n"
        "(Path(__file__).parent / 'pid').write_text(str(os.getpid()))\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    token, seen = adapters.CancelToken(), {}
    _cancel_when_running(spec.path / "pid", token, seen)
    with pytest.raises(adapters.Cancelled):
        adapters.setup_adapter(spec, cancel=token)
    assert processes.group_gone(seen["group"])
    assert adapters.missing_setup(spec) == ["weights"]
    setup_py.write_text(finishing, encoding="utf-8")
    adapters.setup_adapter(spec)
    assert adapters.missing_setup(spec) == []
    assert not list((spec.path / "weights").rglob("*.partial"))


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="the stand-in for uv is a shell script; Windows starts only a uv.exe by that name",
)
def test_cancelling_uv_sync_leaves_the_environment_not_set_up(tmp_path, processes, monkeypatch):
    """A stand-in for `uv` that hangs: cancel kills it; the next setup with the real uv builds
    the environment (uv resumes, Task 32)."""
    spec = _local_adapter(tmp_path, weights=False)
    stub = tmp_path / "bin"
    stub.mkdir()
    (stub / "uv").write_text('#!/bin/sh\necho $$ > "$STUB_PID"\nexec sleep 60\n', encoding="utf-8")
    (stub / "uv").chmod(0o755)
    token, seen = adapters.CancelToken(), {}
    _cancel_when_running(tmp_path / "uv.pid", token, seen)
    with monkeypatch.context() as m:
        m.setenv("PATH", f"{stub}:{os.environ['PATH']}")
        m.setenv("STUB_PID", str(tmp_path / "uv.pid"))
        with pytest.raises(adapters.Cancelled):
            adapters.setup_adapter(spec, cancel=token)
    assert processes.group_gone(seen["group"])
    assert adapters.missing_setup(spec) == ["environment"]
    adapters.setup_adapter(spec)
    assert adapters.missing_setup(spec) == []


def test_setup_steps_can_run_one_by_one(tmp_path):
    spec = _local_adapter(tmp_path)
    assert adapters.needs_weights(spec)
    python = adapters.setup_environment(spec)
    assert adapters.missing_setup(spec) == ["weights"]
    adapters.setup_weights(spec, python)
    assert adapters.missing_setup(spec) == []
    assert not adapters.needs_weights(_local_adapter(tmp_path, "nw", weights=False))


def dead_network(monkeypatch) -> None:
    """Every HTTP request of uv goes to a closed local port."""
    for var in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY"):
        monkeypatch.setenv(var, "http://127.0.0.1:9")
    monkeypatch.setenv("UV_HTTP_RETRIES", "0")


def _python(spec: adapters.AdapterSpec, code: str) -> subprocess.CompletedProcess:
    cmd = [*adapters.cpu_python(spec), "-c", code]
    return subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", env=adapters.adapter_env()
    )


def test_a_set_up_adapter_starts_without_network(tmp_path, monkeypatch):
    """Offline, ADTOF failed to start (2026-11-17; the real case is in test_adapter_smoke).
    Without network a set-up adapter starts, and a changed pyproject.toml still reaches its
    lock (so it never runs in the old environment)."""
    spec = _local_adapter(tmp_path, weights=False)
    adapters.setup_adapter(spec)
    dead_network(monkeypatch)
    proc = _python(spec, "print('ok')")
    assert (proc.returncode, proc.stdout.strip()) == (0, "ok"), proc.stderr
    pyproject = spec.path / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8")
    pyproject.write_text(text.replace('version = "0"', 'version = "1"'), encoding="utf-8")
    assert _python(spec, "print('ok')").returncode == 0
    assert 'version = "1"' in (spec.path / "uv.lock").read_text(encoding="utf-8")


def test_an_adapter_without_environment_may_still_go_online_to_make_one(tmp_path):
    """`--offline` also forbids fetching a Python: an adapter run before its setup (a fresh
    checkout, CI on another Python) must let uv create its environment as before (CI on 3.14,
    2026-11-17)."""
    spec = _local_adapter(tmp_path, weights=False)
    assert "--offline" not in adapters.cpu_python(spec)
    adapters.setup_adapter(spec)
    assert "--offline" in adapters.cpu_python(spec)


def test_weights_count_only_after_setup_py_finished(tmp_path):
    spec = _local_adapter(tmp_path)
    adapters.setup_adapter(spec)
    (spec.path / adapters.SETUP_MARKER).unlink()  # as if setup.py had been killed
    assert adapters.missing_setup(spec) == ["weights"]


def test_setup_removes_stray_partial_downloads(tmp_path):
    spec = _local_adapter(tmp_path)
    partial = spec.path / "weights" / "hub" / "checkpoints" / "model.ckpt.1a2b.partial"
    partial.parent.mkdir(parents=True)
    partial.write_bytes(b"half")
    assert "weights" in adapters.missing_setup(spec)
    adapters.setup_adapter(spec)
    assert not partial.exists()
    assert adapters.missing_setup(spec) == []


def test_a_failed_setup_py_leaves_the_weights_not_set_up(tmp_path):
    spec = _local_adapter(tmp_path)
    adapters.setup_adapter(spec)
    (spec.path / "setup.py").write_text("raise SystemExit('server down')", encoding="utf-8")
    with pytest.raises(RuntimeError, match="Setup of t"):
        adapters.setup_adapter(spec)
    assert adapters.missing_setup(spec) == ["weights"]


def test_harness_uv_settings_do_not_reach_the_adapters(registry, tmp_path, monkeypatch):
    """The harness may run on another Python or in another environment (CI matrix, the GTK
    app); the adapters keep their own pinned Python and environment."""
    elsewhere = tmp_path / "harness-venv"
    monkeypatch.setenv("UV_PYTHON", "3.14")
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", str(elsewhere))
    monkeypatch.setenv("VIRTUAL_ENV", str(elsewhere))
    adapters.setup_adapter(registry["dummy"])
    result = adapters.run_adapter(registry["dummy"], tmp_path / "in.wav", tmp_path / "out")
    assert result.ok, result.error
    assert not elsewhere.exists(), "an adapter environment was built in the harness's place"


def test_gpu_environments_use_the_adapters_own_python(tmp_path):
    """ROCm and CUDA environments were built with 3.12 although ADTOF, Beat This! and Demucs
    moved to 3.14 (code review before release 5)."""
    from stickler import adapters as adapters_mod

    pinned = tmp_path / "pinned"
    pinned.mkdir()
    (pinned / ".python-version").write_text("3.14\n", encoding="utf-8")
    assert adapters_mod.adapter_python(pinned) == "3.14"
    assert adapters_mod.adapter_python(tmp_path / "unpinned") == "3.12"
    real = Path(__file__).parents[1] / "adapters"
    assert adapters_mod.adapter_python(real / "separators" / "demucs") == "3.14"
    assert adapters_mod.adapter_python(real / "transcribers" / "muscriptor_m") == "3.12"


class _Started:
    """Stands in for a started adapter: a pid, and whether it was reaped."""

    pid = 4711

    def __init__(self):
        self.reaped = False

    def communicate(self):
        self.reaped = True
        return "", ""


def test_on_windows_the_whole_tree_below_uv_is_ended_with_taskkill(monkeypatch):
    """Windows has no process groups to signal and neither os.killpg nor SIGKILL: taskkill ends
    `uv` and the model it started (/T), by force (/F). Real processes: the Windows job."""
    import os
    import signal

    monkeypatch.delattr(os, "killpg", raising=False)  # Windows has neither
    monkeypatch.delattr(signal, "SIGKILL", raising=False)
    commands = []

    def run(cmd, **kwargs):
        commands.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    proc = _Started()
    adapters._kill_group(proc, platform="win32", run=run)
    assert commands == [["taskkill", "/T", "/F", "/PID", "4711"]]
    assert proc.reaped


def test_on_windows_a_tree_that_has_just_ended_is_still_reaped():
    def run(cmd, **kwargs):  # taskkill: "the process not found", exit code 128
        return subprocess.CompletedProcess(cmd, 128, b"", b"ERROR: not found")

    proc = _Started()
    adapters._kill_group(proc, platform="win32", run=run)
    assert proc.reaped


def test_run_group_keeps_going_over_output_that_is_not_utf8():
    """A model's console output is not ours to police: one stray byte (Latin-1 "café") must
    not turn a finished adapter into a UnicodeDecodeError."""
    code = (
        "import sys\n"
        "sys.stdout.buffer.write(b'caf\\xe9\\n')\n"
        "sys.stderr.buffer.write(b'warn \\xff\\n')\n"
    )
    proc = adapters._run_group([sys.executable, "-c", code], timeout=60)
    assert proc is not None
    assert proc.returncode == 0
    assert proc.stdout == "caf�\n"
    assert proc.stderr == "warn �\n"


def test_adapter_env_forces_utf8_on_windows_only():
    """Windows decodes and encodes with cp1252 unless told otherwise; the adapters' own
    Python processes get UTF-8 mode there. Elsewhere the environment is left as it is."""
    plain = adapters.adapter_env(platform="linux")
    assert adapters.adapter_env(platform="darwin") == plain
    assert adapters.adapter_env() == adapters.adapter_env(platform=sys.platform)
    assert adapters.adapter_env(platform="win32") == {**plain, "PYTHONUTF8": "1"}


def test_an_adapter_does_not_get_the_callers_stdin():
    """The bridge reads its stdin all the time. A model that inherited that pipe waits on it:
    on Windows `uv` and Python already do so when they start, and the analysis never ended
    (found on the Windows runner, 2026-11-24). Here: a caller whose stdin is an open pipe starts
    a program that reads its stdin to the end; it must see the end at once."""
    code = (
        "import sys\n"
        "from stickler import adapters\n"
        "reader = [sys.executable, '-c', 'import sys; sys.stdin.read()']\n"
        "done = adapters._run_group(reader, 5)\n"
        "sys.exit(0 if done is not None and done.returncode == 0 else 1)\n"
    )
    caller = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE)
    try:
        assert caller.wait(30) == 0, "the program waited on the caller's stdin"
    finally:
        caller.stdin.close()
        caller.wait()


def _instrument_adapter(root: Path, stage: str, name: str, instrument: str | None):
    folder = root / stage / name
    folder.mkdir(parents=True)
    (folder / "run.py").write_text("", encoding="utf-8")
    if instrument is not None:
        (folder / "pyproject.toml").write_text(
            f'[tool.stickler]\ninstrument = "{instrument}"\n', encoding="utf-8"
        )
    return adapters.discover(root)[name]


def test_an_adapter_is_for_the_drums_unless_it_says_otherwise(tmp_path):
    plain = _instrument_adapter(tmp_path, "transcribers", "plain", None)
    assert plain.instrument == "drums"
    assert plain.expected_output == "drums.mid"


def test_a_piano_adapter_writes_the_pianos_files(tmp_path):
    separator = _instrument_adapter(tmp_path, "separators", "psep", "piano")
    transcriber = _instrument_adapter(tmp_path, "transcribers", "ptr", "piano")
    assert (separator.instrument, separator.expected_output) == ("piano", "piano.wav")
    assert (transcriber.instrument, transcriber.expected_output) == ("piano", "piano.mid")


def test_beats_are_beats_for_every_instrument(tmp_path):
    beats = _instrument_adapter(tmp_path, "beats", "b", "piano")
    assert beats.expected_output == "beats.json"


def test_an_unknown_instrument_is_refused(tmp_path):
    spec = _instrument_adapter(tmp_path, "transcribers", "bass", "bass")
    with pytest.raises(ValueError, match="bass.*drums, piano"):
        _ = spec.instrument


def test_a_pipeline_of_two_instruments_is_refused_with_its_reason(tmp_path):
    separator = _instrument_adapter(tmp_path, "separators", "psep", "piano")
    drums = _instrument_adapter(tmp_path, "transcribers", "dtr", None)
    with pytest.raises(ValueError) as err:
        adapters.check_pair(separator, drums)
    assert str(err.value) == "psep separates the piano, dtr transcribes the drums"
    adapters.check_pair(separator, _instrument_adapter(tmp_path, "transcribers", "ptr", "piano"))
    adapters.check_pair(None, drums)  # the mix ("none") goes with every transcriber
