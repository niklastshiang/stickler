"""Tests for the commands, requirements and process arguments adapters.py hands to uv and to
the operating system. Nothing here starts uv or a model: `subprocess.run` and `Popen` are
replaced by recorders."""

import logging
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from stickler import adapters

CHECK_KWARGS = {
    "stdin": subprocess.DEVNULL,
    "capture_output": True,
    "text": True,
    "encoding": "utf-8",
    "errors": "replace",
}


def _spec(path: Path, name: str = "t") -> adapters.AdapterSpec:
    path.mkdir(parents=True, exist_ok=True)
    return adapters.AdapterSpec(id=name, stage="transcribers", path=path)


class Recorder:
    """Stands in for subprocess.run: records every call; `answer(cmd)` gives the result as
    (returncode, stdout, stderr). The text of the `-r` requirements file is kept, since that
    file does not outlive the call in real use."""

    def __init__(self, answer=None):
        self.answer = answer or (lambda cmd: (0, "", ""))
        self.calls: list[tuple[list[str], dict]] = []
        self.requirements: list[str] = []
        self.files: list[str] = []

    def __call__(self, cmd, **kwargs):
        self.calls.append((cmd, kwargs))
        if "-r" in cmd:
            path = Path(cmd[cmd.index("-r") + 1])
            self.files.append(str(path))
            self.requirements.append(path.read_text(encoding="utf-8"))
        returncode, stdout, stderr = self.answer(cmd)
        return subprocess.CompletedProcess(cmd, returncode, stdout, stderr)


@pytest.fixture
def uv(monkeypatch):
    monkeypatch.setenv("UV_PYTHON", "/harness/python")  # must never reach uv
    recorder = Recorder()
    monkeypatch.setattr(adapters.subprocess, "run", recorder)
    yield recorder
    for name in recorder.files:
        Path(name).unlink(missing_ok=True)


@pytest.fixture
def text_encodings(monkeypatch) -> list[tuple[str, str, str | None]]:
    """(method, file name, encoding) of every Path.read_text / write_text call."""
    seen: list[tuple[str, str, str | None]] = []

    def spy(method: str):
        original = getattr(Path, method)

        def wrapper(self, *args, **kwargs):
            seen.append((method, self.name, kwargs.get("encoding")))
            return original(self, *args, **kwargs)

        monkeypatch.setattr(Path, method, wrapper)

    spy("read_text")
    spy("write_text")
    return seen


def _write_gpu_adapter(root: Path) -> adapters.AdapterSpec:
    spec = _spec(root)
    (spec.path / "pyproject.toml").write_text(
        '[project]\nname = "t"\nversion = "0"\n'
        'dependencies = ["torch>=2", "numpy<3", "Demo[extra]==1", "local-pkg"]\n'
        '[tool.uv.sources]\nlocal-pkg = { path = "../local", editable = true }\n'
        '[tool.stickler.rocm]\nindex = "https://example.org/rocm"\n'
        'replace = ["torch"]\npackages = ["torch==2.1.0", "torchaudio==2.1.0"]\n',
        encoding="utf-8",
    )
    (spec.path / "uv.lock").write_text(
        '[[package]]\nname = "torch"\nversion = "2.1.0+cpu"\n'
        '[package.source]\nregistry = "https://download.pytorch.org/whl/cpu"\n'
        '[[package]]\nname = "torchaudio"\nversion = "2.1.0"\n'
        '[package.source]\nregistry = "https://download.pytorch.org/whl/cpu"\n'
        '[[package]]\nname = "numpy"\nversion = "2.0.0"\n'
        '[package.source]\nregistry = "https://pypi.org/simple"\n',
        encoding="utf-8",
    )
    return spec


# --- _check -------------------------------------------------------------------------------


def test_check_runs_uv_without_stdin_with_captured_utf8_text_and_the_adapter_env(uv):
    spec = _spec(Path("unused"))
    uv.answer = lambda cmd: (0, "out", "")
    assert adapters._check(["uv", "sync"], spec, cwd="somewhere") == "out"
    [(cmd, kwargs)] = uv.calls
    assert cmd == ["uv", "sync"]
    assert kwargs == {**CHECK_KWARGS, "env": adapters.adapter_env(), "cwd": "somewhere"}
    assert "UV_PYTHON" not in kwargs["env"]


def test_a_failed_check_names_the_adapter_and_command_and_keeps_the_last_20_stderr_lines(uv):
    lines = [f"line {n}" for n in range(1, 26)]
    uv.answer = lambda cmd: (2, "", "\n".join(lines) + "\n")
    spec = adapters.AdapterSpec(id="demo", stage="transcribers", path=Path("."))
    with pytest.raises(RuntimeError) as failure:
        adapters._check(["uv", "sync", "--quiet"], spec)
    assert str(failure.value) == "Setup of demo failed (uv sync):\n" + "\n".join(lines[5:])


# --- _check_group -------------------------------------------------------------------------


def test_a_failed_group_check_keeps_the_last_20_stderr_lines(monkeypatch):
    lines = [f"line {n}" for n in range(1, 26)]
    done = subprocess.CompletedProcess([], 1, "", "\n".join(lines) + "\n")
    monkeypatch.setattr(adapters, "_run_group", lambda cmd, timeout, cancel: done)
    spec = adapters.AdapterSpec(id="demo", stage="transcribers", path=Path("."))
    with pytest.raises(RuntimeError) as failure:
        adapters._check_group(["uv", "sync", "--quiet"], spec, None)
    assert str(failure.value) == "Setup of demo failed (uv sync):\n" + "\n".join(lines[5:])


def test_a_cancelled_group_check_names_the_adapter(monkeypatch):
    def cancelled(cmd, timeout, cancel):
        raise adapters.Cancelled("cancelled")

    monkeypatch.setattr(adapters, "_run_group", cancelled)
    spec = adapters.AdapterSpec(id="demo", stage="transcribers", path=Path("."))
    with pytest.raises(adapters.Cancelled, match=r"^demo: setup cancelled$"):
        adapters._check_group(["uv", "sync"], spec, threading.Event())


# --- _environment_ready / missing_setup ---------------------------------------------------


def test_a_built_gpu_environment_is_ready_for_a_gpu_device(tmp_path):
    rocm = _spec(tmp_path / "rocm")
    (rocm.path / ".venv-rocm" / "bin").mkdir(parents=True)
    (rocm.path / ".venv-rocm" / "bin" / "python").write_bytes(b"")
    assert adapters._environment_ready(rocm, "gpu")
    cuda = _spec(tmp_path / "cuda")
    (cuda.path / ".venv-cuda" / "bin").mkdir(parents=True)
    (cuda.path / ".venv-cuda" / "bin" / "python").write_bytes(b"")
    (cuda.path / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    assert not adapters._environment_ready(cuda, "gpu")  # an install that was killed
    (cuda.path / adapters.CUDA_MARKER).write_text(adapters._lock_digest(cuda), encoding="utf-8")
    assert adapters._environment_ready(cuda, "auto")
    assert adapters._environment_ready(cuda, "cpu")  # it runs on the CPU too
    (cuda.path / "uv.lock").write_text("version = 2\n", encoding="utf-8")
    assert not adapters._environment_ready(cuda, "gpu")  # an update brought another lock


def test_only_the_cpu_environment_counts_when_the_cpu_is_asked_for(tmp_path):
    spec = _spec(tmp_path)
    (spec.path / ".venv-rocm" / "bin").mkdir(parents=True)
    (spec.path / ".venv-rocm" / "bin" / "python").write_bytes(b"")
    assert not adapters._environment_ready(spec, "cpu")
    assert adapters.missing_setup(spec, "cpu") == ["environment"]


def test_no_gpu_environment_is_not_ready_for_a_gpu_device(tmp_path):
    assert not adapters._environment_ready(_spec(tmp_path), "gpu")


def test_the_cpu_environment_is_checked_offline_without_the_callers_stdin(tmp_path, uv):
    spec = _spec(tmp_path)
    (spec.path / ".venv").mkdir()
    assert adapters._environment_ready(spec, "cpu")
    [(cmd, kwargs)] = uv.calls
    assert cmd == ["uv", "sync", "--check", "--offline", "--quiet", "--project", str(spec.path)]
    assert kwargs == {
        "stdin": subprocess.DEVNULL,
        "capture_output": True,
        "env": adapters.adapter_env(),
    }


def test_a_cpu_environment_that_uv_finds_incomplete_is_not_ready(tmp_path, uv):
    spec = _spec(tmp_path)
    (spec.path / ".venv").mkdir()
    uv.answer = lambda cmd: (2, "", "")
    assert not adapters._environment_ready(spec, "cpu")


def test_without_uv_nothing_is_ready(tmp_path, monkeypatch):
    spec = _spec(tmp_path)
    (spec.path / ".venv").mkdir()

    def no_uv(cmd, **kwargs):
        raise FileNotFoundError("uv")

    monkeypatch.setattr(adapters.subprocess, "run", no_uv)
    assert not adapters._environment_ready(spec, "cpu")


# --- _fail --------------------------------------------------------------------------------


def test_a_failure_is_logged_written_as_utf8_and_returned(tmp_path, caplog, text_encodings):
    caplog.set_level(logging.WARNING, logger="stickler.adapters")
    result = adapters._fail(tmp_path, "t: Zerstörung")
    assert result.ok is False
    assert result.output is None
    assert result.meta is None
    assert result.error == "t: Zerstörung"
    assert [r.getMessage() for r in caplog.records] == ["t: Zerstörung"]
    assert (tmp_path / "error.log").read_bytes() == "t: Zerstörung".encode()
    assert ("write_text", "error.log", "utf-8") in text_encodings


# --- _kill_group, _run_group --------------------------------------------------------------


def test_taskkill_output_is_captured_and_its_exit_code_is_not_raised():
    seen = {}

    def run(cmd, **kwargs):
        seen.update(kwargs)
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    started = SimpleNamespace(pid=7, communicate=lambda: ("", ""))
    adapters._kill_group(started, platform="win32", run=run)
    assert seen == {"capture_output": True, "check": False}


def test_a_group_that_has_just_exited_is_still_reaped_on_posix(monkeypatch):
    def gone(pid, sig):
        raise ProcessLookupError

    monkeypatch.setattr(adapters.os, "killpg", gone, raising=False)
    monkeypatch.setattr(adapters.signal, "SIGKILL", 9, raising=False)  # Windows has none
    reaped = []
    started = SimpleNamespace(pid=7, communicate=lambda: reaped.append(True))
    adapters._kill_group(started, platform="linux")
    assert reaped == [True]


class _FakePopen:
    """Stands in for subprocess.Popen: `script` lists what each communicate() does, an
    exception to raise or a (stdout, stderr) pair to return."""

    instances: list["_FakePopen"] = []
    script: list = []

    def __init__(self, cmd, **kwargs):
        self.cmd, self.kwargs, self.returncode = cmd, kwargs, 0
        self.timeouts: list = []
        _FakePopen.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def communicate(self, timeout=None):
        self.timeouts.append(timeout)
        step = _FakePopen.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


@pytest.fixture
def popen(monkeypatch):
    _FakePopen.instances, _FakePopen.script = [], [("out", "err")]
    monkeypatch.setattr(adapters.subprocess, "Popen", _FakePopen)
    killed = []
    monkeypatch.setattr(adapters, "_kill_group", killed.append)
    _FakePopen.killed = killed
    return _FakePopen


def _clock(monkeypatch, now: list[float]) -> None:
    monkeypatch.setattr(adapters, "time", SimpleNamespace(monotonic=lambda: now[0]))


def test_the_adapter_starts_in_its_own_session_on_pipes_without_the_callers_stdin(popen):
    env = adapters.adapter_env()
    done = adapters._run_group(["prog", "arg"], None)
    [started] = popen.instances
    assert started.cmd == ["prog", "arg"]
    assert started.kwargs == {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "start_new_session": True,
        "env": env,
        "cwd": None,
    }
    assert done is not None
    assert done.args == ["prog", "arg"]
    assert (done.returncode, done.stdout, done.stderr) == (0, "out", "err")


def test_a_cancel_token_shortens_the_wait_to_what_is_left_of_the_time_limit(popen, monkeypatch):
    now = [0.0]
    _clock(monkeypatch, now)

    popen.script = [subprocess.TimeoutExpired("prog", 0.01)]
    popen.instances = []
    # the clock moves on after the first look, so the limit is reached
    original = _FakePopen.communicate

    def communicate(self, timeout=None):
        try:
            return original(self, timeout)
        finally:
            now[0] = 5.0

    monkeypatch.setattr(_FakePopen, "communicate", communicate)
    assert adapters._run_group(["prog"], 0.01, threading.Event()) is None
    assert popen.instances[0].timeouts == [0.01]


def test_a_time_limit_that_is_reached_kills_the_group_and_gives_none(popen, monkeypatch):
    _clock(monkeypatch, [0.0])
    popen.script = [subprocess.TimeoutExpired("prog", 0)]
    assert adapters._run_group(["prog"], 0, None) is None
    assert popen.killed == [popen.instances[0]]


def test_a_set_cancel_token_kills_the_group_and_raises_cancelled(popen):
    popen.script = [subprocess.TimeoutExpired("prog", 0.05)]
    token = threading.Event()
    token.set()
    with pytest.raises(adapters.Cancelled, match="cancelled"):
        adapters._run_group(["prog"], None, token)
    assert popen.killed == [popen.instances[0]]


# --- run_adapter --------------------------------------------------------------------------


def _fake_group(monkeypatch, returncode=0, stderr="", create=(), meta=None):
    def run_group(cmd, timeout, cancel, watch=None):
        out = Path(cmd[cmd.index("--out") + 1])
        for name in create:
            (out / name).write_bytes(b"x")
        if meta is not None:
            (out / "meta.json").write_text(meta, encoding="utf-8")
        return subprocess.CompletedProcess(cmd, returncode, "", stderr)

    monkeypatch.setattr(adapters, "_run_group", run_group)


def test_a_run_into_an_existing_output_folder_works(tmp_path, monkeypatch):
    spec = _spec(tmp_path / "t")
    out = tmp_path / "out"
    out.mkdir()
    _fake_group(monkeypatch, returncode=3, stderr="boom\n")
    result = adapters.run_adapter(spec, tmp_path / "in.wav", out, device="cpu")
    assert not result.ok
    assert result.error == "t (exit 3):\nboom"


def test_a_failed_run_reports_the_last_20_stderr_lines(tmp_path, monkeypatch):
    spec = _spec(tmp_path / "t")
    lines = [f"line {n}" for n in range(1, 26)]
    _fake_group(monkeypatch, returncode=1, stderr="\n".join(lines))
    result = adapters.run_adapter(spec, tmp_path / "in.wav", tmp_path / "out", device="cpu")
    assert result.error == "t (exit 1):\n" + "\n".join(lines[5:])


def test_a_run_is_logged_with_the_adapter_and_the_audio_name(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="stickler.adapters")
    _fake_group(monkeypatch, returncode=1)
    adapters.run_adapter(_spec(tmp_path / "t"), tmp_path / "in.wav", tmp_path / "o", device="cpu")
    assert "t: in.wav" in [r.getMessage() for r in caplog.records]


def test_a_cancelled_run_still_raises_when_its_folder_is_already_gone(tmp_path, monkeypatch):
    spec = _spec(tmp_path / "t")
    out = tmp_path / "out"

    def cancelled(cmd, timeout, cancel, watch=None):
        out.rmdir()
        raise adapters.Cancelled("cancelled")

    monkeypatch.setattr(adapters, "_run_group", cancelled)
    with pytest.raises(adapters.Cancelled, match=r"^t: cancelled$"):
        adapters.run_adapter(spec, tmp_path / "in.wav", out, device="cpu")
    assert not out.exists()


def test_a_run_that_wrote_only_the_output_but_no_meta_fails(tmp_path, monkeypatch):
    _fake_group(monkeypatch, create=("drums.mid",))
    result = adapters.run_adapter(
        _spec(tmp_path / "t"), tmp_path / "in.wav", tmp_path / "out", device="cpu"
    )
    assert not result.ok
    assert "meta.json missing" in result.error


def test_a_finished_run_reads_meta_json_as_utf8(tmp_path, monkeypatch, text_encodings):
    _fake_group(monkeypatch, create=("drums.mid",), meta='{"note": "Zerstörung"}')
    result = adapters.run_adapter(
        _spec(tmp_path / "t"), tmp_path / "in.wav", tmp_path / "out", device="cpu"
    )
    assert result.ok
    assert result.meta == {"note": "Zerstörung"}
    assert ("read_text", "meta.json", "utf-8") in text_encodings


# --- setup_weights, setup_adapter ---------------------------------------------------------


def test_setup_writes_an_empty_utf8_marker_once_setup_py_finished(
    tmp_path, monkeypatch, text_encodings
):
    spec = _spec(tmp_path)
    (spec.path / "setup.py").write_text("", encoding="utf-8")
    monkeypatch.setattr(adapters, "_check_group", lambda cmd, spec, cancel: None)
    adapters.setup_weights(spec, ["python"])
    marker = spec.path / adapters.SETUP_MARKER
    assert marker.read_bytes() == b""
    assert ("write_text", ".setup-complete", "utf-8") in text_encodings


def test_setup_adapter_builds_then_downloads_and_says_so(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="stickler.adapters")
    spec = _spec(tmp_path, "demo")
    token = threading.Event()
    calls = []
    monkeypatch.setattr(
        adapters, "setup_environment", lambda s, d, c: calls.append(("env", d, c)) or ["py"]
    )
    monkeypatch.setattr(adapters, "setup_weights", lambda s, p, c: calls.append(("weights", p, c)))
    adapters.setup_adapter(spec, "cpu", token)
    assert calls == [("env", "cpu", token), ("weights", ["py"], token)]
    assert "demo: setup (cpu) done" in [r.getMessage() for r in caplog.records]


# --- requirements and pins ----------------------------------------------------------------


def test_discover_goes_on_after_a_skipped_folder(tmp_path):
    for stage in ("_common", "transcribers"):
        (tmp_path / stage / "x").mkdir(parents=True)
        (tmp_path / stage / "x" / "run.py").write_text("", encoding="utf-8")
    assert list(adapters.discover(tmp_path)) == ["x"]


def test_the_cpu_command_runs_python_in_the_project_offline_once_it_exists(tmp_path):
    spec = _spec(tmp_path)
    base = ["uv", "run", "--quiet", "--project", str(tmp_path), "python"]
    assert adapters.cpu_python(spec) == base
    (tmp_path / ".venv").mkdir()
    assert adapters.cpu_python(spec) == ["uv", "run", "--offline", *base[2:]]


def test_the_pinned_python_version_is_read_as_utf8(tmp_path, text_encodings):
    (tmp_path / ".python-version").write_text("3.14\n", encoding="utf-8")
    assert adapters.adapter_python(tmp_path) == "3.14"
    assert ("read_text", ".python-version", "utf-8") in text_encodings


def test_rocm_requirements_are_the_direct_dependencies_without_the_replaced_ones(tmp_path):
    spec = _write_gpu_adapter(tmp_path)
    assert adapters.rocm_requirements(spec, ["torch"]) == [
        "numpy<3",
        "Demo[extra]==1",
        "-e ../local",
    ]


@pytest.mark.parametrize(
    "pyproject, expected",
    [
        ('[project]\nname = "t"\ndependencies = ["a>=1"]\n', ["a>=1"]),
        ('[project]\nname = "t"\ndependencies = ["a>=1"]\n[tool.stickler]\nx = 1\n', ["a>=1"]),
        (
            '[project]\nname = "t"\ndependencies = ["a>=1"]\n[tool.uv]\nmanaged = true\n',
            ["a>=1"],
        ),
        ('[project]\nname = "t"\n', []),
        ("[tool.uv]\nmanaged = true\n", []),
        ("", []),
    ],
    ids=[
        "no tool table",
        "tool without uv",
        "uv without sources",
        "no deps",
        "no project",
        "empty",
    ],
)
def test_rocm_requirements_cope_with_missing_tables(tmp_path, pyproject, expected):
    spec = _spec(tmp_path)
    (spec.path / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    assert adapters.rocm_requirements(spec, []) == expected


def test_the_rocm_settings_are_read_as_utf8(tmp_path, text_encodings):
    spec = _write_gpu_adapter(tmp_path)
    cfg = adapters.rocm_config(spec)
    assert cfg is not None
    assert cfg.index == "https://example.org/rocm"
    assert adapters.rocm_requirements(spec, [])
    assert [e for m, n, e in text_encodings if m == "read_text" and n == "pyproject.toml"] == [
        "utf-8",
        "utf-8",
    ]


def test_cuda_pins_are_the_cpu_index_packages_without_their_local_label(tmp_path, text_encodings):
    spec = _write_gpu_adapter(tmp_path)
    assert adapters.cuda_pins(spec) == ["torch==2.1.0", "torchaudio==2.1.0"]
    assert ("read_text", "uv.lock", "utf-8") in text_encodings


def test_a_lock_without_packages_or_sources_gives_no_pins(tmp_path):
    spec = _spec(tmp_path)
    (spec.path / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    assert adapters.cuda_pins(spec) == []
    (spec.path / "uv.lock").write_text('[[package]]\nname = "a"\nversion = "1"\n', encoding="utf-8")
    assert adapters.cuda_pins(spec) == []


def test_cuda_requirements_drop_continuations_comments_blank_lines_and_replaced_packages():
    export = (
        "# generated by uv\n"
        "\n"
        "torch==2.1.0 \\\n"
        "Numpy==2.0.0 ; python_version >= '3.12' \\\n"
        "   \n"
        "-e ../local\n"
    )
    assert adapters.cuda_requirements(export, {"torch"}) == [
        "Numpy==2.0.0 ; python_version >= '3.12'",
        "-e ../local",
    ]


def test_cuda_requirements_never_drop_an_editable_line():
    assert adapters.cuda_requirements("-e ../x\n", {"-e"}) == ["-e ../x"]


# --- _setup_rocm / _setup_cuda ------------------------------------------------------------

PIP_HEAD = ["uv", "pip", "install", "--quiet", "--python"]


def test_the_rocm_environment_is_made_with_the_adapters_python_then_filled(tmp_path, uv):
    spec = _write_gpu_adapter(tmp_path)
    (spec.path / ".python-version").write_text("3.14\n", encoding="utf-8")
    python = adapters._setup_rocm(spec)
    assert python == spec.path / ".venv-rocm" / "bin" / "python"
    venv, pip = uv.calls
    assert venv[0] == ["uv", "venv", "--quiet", "--python", "3.14", ".venv-rocm"]
    name = pip[0][pip[0].index("-r") + 1]
    assert pip[0] == [
        *PIP_HEAD,
        str(python),
        "--index",
        "https://example.org/rocm",
        "--index-strategy",
        "unsafe-best-match",
        "-r",
        name,
        "torch==2.1.0",
        "torchaudio==2.1.0",
    ]
    assert venv[1]["cwd"] == pip[1]["cwd"] == spec.path
    assert uv.requirements == ["numpy<3\nDemo[extra]==1\n-e ../local\n"]
    assert name.endswith(".txt")
    assert [Path(f).exists() for f in uv.files] == [False]  # no temp file is left behind


def test_an_existing_rocm_environment_is_not_made_again(tmp_path, uv):
    spec = _write_gpu_adapter(tmp_path)
    (spec.path / ".venv-rocm" / "bin").mkdir(parents=True)
    (spec.path / ".venv-rocm" / "bin" / "python").write_bytes(b"")
    adapters._setup_rocm(spec)
    [(cmd, _)] = uv.calls
    assert cmd[:3] == ["uv", "pip", "install"]


@pytest.mark.parametrize("failing", ["venv", "pip"])
def test_a_failing_rocm_step_names_the_adapter(tmp_path, uv, failing):
    spec = _write_gpu_adapter(tmp_path / "demo")
    uv.answer = lambda cmd: (1, "", "no good") if cmd[1] == failing else (0, "", "")
    with pytest.raises(RuntimeError, match=rf"Setup of t failed \(uv {failing}\)"):
        adapters._setup_rocm(spec)


def _cuda_answer(export: str):
    def answer(cmd):
        return (0, export, "") if cmd[1] == "export" else (0, "", "")

    return answer


EXPORT = "torch==2.1.0 \\\n    --hash=sha256:abc\nnumpy==2.0.0\n# note\n-e ../local\n"


def test_the_cuda_environment_is_exported_from_the_lock_and_filled_from_the_first_index(
    tmp_path, uv
):
    spec = _write_gpu_adapter(tmp_path)
    uv.answer = _cuda_answer(EXPORT)
    python = adapters._setup_cuda(spec)
    assert python == spec.path / ".venv-cuda" / "bin" / "python"
    venv, export, pip = uv.calls
    assert venv[0] == ["uv", "venv", "--quiet", "--python", "3.12", ".venv-cuda"]
    assert venv[1]["cwd"] == spec.path
    assert export[0] == [
        "uv",
        "export",
        "--frozen",
        "--no-hashes",
        "--no-emit-project",
        "--project",
        str(spec.path),
    ]
    name = pip[0][pip[0].index("-r") + 1]
    assert pip[0] == [
        *PIP_HEAD,
        str(python),
        "--index",
        adapters.CUDA_INDEXES[0],
        "--index-strategy",
        "unsafe-best-match",
        "-r",
        name,
        "torch==2.1.0",
        "torchaudio==2.1.0",
    ]
    assert pip[1] == {
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "cwd": spec.path,
        "env": adapters.adapter_env(),
    }
    assert uv.requirements == ["--hash=sha256:abc\nnumpy==2.0.0\n-e ../local\n"]
    assert [Path(f).exists() for f in uv.files] == [False]  # no temp file is left behind


def test_the_next_cuda_index_is_tried_when_one_fails(tmp_path, uv):
    spec = _write_gpu_adapter(tmp_path)
    (spec.path / ".venv-cuda" / "bin").mkdir(parents=True)
    (spec.path / ".venv-cuda" / "bin" / "python").write_bytes(b"")

    def answer(cmd):
        if cmd[1] == "export":
            return 0, EXPORT, ""
        return (0, "", "") if adapters.CUDA_INDEXES[1] in cmd else (1, "", "no wheel")

    uv.answer = answer
    adapters._setup_cuda(spec)
    pips = [cmd for cmd, _ in uv.calls if cmd[1] == "pip"]
    assert [cmd[cmd.index("--index") + 1] for cmd in pips] == list(adapters.CUDA_INDEXES[:2])
    assert not any(cmd[1] == "venv" for cmd, _ in uv.calls)


def test_when_no_cuda_index_works_the_last_stderr_line_of_each_is_reported(tmp_path, uv):
    spec = _write_gpu_adapter(tmp_path)

    def answer(cmd):
        if cmd[1] == "export":
            return 0, EXPORT, ""
        if cmd[1] == "pip":
            return 1, "", "first\nlast of " + cmd[cmd.index("--index") + 1] + "\n"
        return 0, "", ""

    uv.answer = answer
    with pytest.raises(RuntimeError) as failure:
        adapters._setup_cuda(spec)
    parts = [f"{i}: ['last of {i}']" for i in adapters.CUDA_INDEXES]
    expected = "CUDA setup of t failed for ['torch==2.1.0', 'torchaudio==2.1.0']: "
    assert str(failure.value) == expected + "; ".join(parts)


def test_a_silent_cuda_failure_reports_the_exit_code(tmp_path, uv):
    spec = _write_gpu_adapter(tmp_path)
    uv.answer = lambda cmd: (
        (0, EXPORT, "") if cmd[1] == "export" else (5, "", "") if cmd[1] == "pip" else (0, "", "")
    )
    with pytest.raises(RuntimeError) as failure:
        adapters._setup_cuda(spec)
    assert f"{adapters.CUDA_INDEXES[0]}: 5; " in str(failure.value)


@pytest.mark.parametrize("failing", ["venv", "export"])
def test_a_failing_cuda_step_names_the_adapter(tmp_path, uv, failing):
    spec = _write_gpu_adapter(tmp_path / "demo")
    uv.answer = lambda cmd: (1, "", "no good") if cmd[1] == failing else (0, "", "")
    with pytest.raises(RuntimeError, match=rf"Setup of t failed \(uv {failing}\)"):
        adapters._setup_cuda(spec)


# --- the share of a running adapter (SPEC.md "Progress of a separation") ------------------


def test_the_share_is_read_from_the_progress_file(tmp_path):
    (tmp_path / "progress.json").write_text('{"done": 3, "total": 12}', encoding="utf-8")
    assert adapters.read_progress(tmp_path) == 0.25


@pytest.mark.parametrize(
    "text",
    [None, "", "{", "[]", '{"done": 1}', '{"done": "a", "total": 2}', '{"done": 1, "total": 0}'],
)
def test_no_share_without_a_readable_progress_file(tmp_path, text):
    if text is not None:
        (tmp_path / "progress.json").write_text(text, encoding="utf-8")
    assert adapters.read_progress(tmp_path) is None


def test_a_share_stays_within_zero_and_one(tmp_path):
    (tmp_path / "progress.json").write_text('{"done": 9, "total": 4}', encoding="utf-8")
    assert adapters.read_progress(tmp_path) == 1.0
    (tmp_path / "progress.json").write_text('{"done": -1, "total": 4}', encoding="utf-8")
    assert adapters.read_progress(tmp_path) == 0.0


def test_the_watch_passes_each_new_share_once(tmp_path):
    seen: list[float] = []
    watch = adapters.progress_watch(tmp_path, seen.append)
    watch()  # no file yet
    (tmp_path / "progress.json").write_text('{"done": 1, "total": 4}', encoding="utf-8")
    watch()
    watch()  # unchanged
    (tmp_path / "progress.json").write_text('{"done": 2, "total": 4}', encoding="utf-8")
    watch()
    assert seen == [0.25, 0.5]


def test_a_watch_makes_the_wait_short_and_is_called_after_each_look(popen, monkeypatch):
    _clock(monkeypatch, [0.0])
    popen.script = [
        subprocess.TimeoutExpired("prog", 0.25),
        subprocess.TimeoutExpired("prog", 0.25),
    ]
    popen.script.append(("out", "err"))
    looks: list[int] = []
    done = adapters._run_group(["prog"], None, None, lambda: looks.append(1))
    assert done is not None
    assert popen.instances[0].timeouts == [adapters.PROGRESS_POLL] * 3
    assert len(looks) == 2


def test_a_run_reports_the_share_and_leaves_no_progress_file(tmp_path, monkeypatch):
    spec = _spec(tmp_path / "t")
    out = tmp_path / "out"
    seen: list[float] = []

    def run_group(cmd, timeout, cancel, watch=None):
        (out / "drums.mid").write_bytes(b"x")
        (out / "meta.json").write_text("{}", encoding="utf-8")
        (out / "progress.json").write_text('{"done": 1, "total": 2}', encoding="utf-8")
        watch()
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(adapters, "_run_group", run_group)
    result = adapters.run_adapter(
        spec, tmp_path / "in.wav", out, device="cpu", on_progress=seen.append
    )
    assert result.ok
    assert seen == [0.5]
    assert not (out / "progress.json").exists()


def test_a_run_without_a_listener_does_not_watch(tmp_path, monkeypatch):
    given = []

    def run_group(cmd, timeout, cancel, watch=None):
        given.append(watch)
        return subprocess.CompletedProcess(cmd, 1, "", "")

    monkeypatch.setattr(adapters, "_run_group", run_group)
    adapters.run_adapter(_spec(tmp_path / "t"), tmp_path / "in.wav", tmp_path / "o", device="cpu")
    assert given == [None]
