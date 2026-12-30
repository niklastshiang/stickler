"""Adapter contract: models run as a subprocess in their own uv environment.

Aufruf:  uv run --project <adapter> python <adapter>/run.py --in <audio> --out <dir> --device <d>
Result: stage output + meta.json, error.log on failure. The harness never aborts.

GPU (AMD ROCm): adapters that declare `[tool.stickler.rocm]` in their pyproject.toml get a
second environment `.venv-rocm` via `setup_adapter(spec, device="rocm")`. In it, the CPU torch
packages are replaced by AMD's ROCm wheels; all other versions come from the lock.

GPU (NVIDIA CUDA, e.g. a rented RunPod GPU): `setup_adapter(spec, device="cuda")` builds
`.venv-cuda` for any adapter without touching its files: every package at its `uv.lock`
version, the packages from the PyTorch CPU index at the same version from a CUDA index. The
apps build it for their two separators when the reader wants the graphics card used (SPEC.md,
module `graphics-card`). On a Mac the plain environment already runs on the graphics chip.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

OUTPUTS = {"separators": "drums.wav", "transcribers": "drums.mid", "beats": "beats.json"}
# What an adapter is for ([tool.stickler] instrument, default "drums"): a separator writes
# `<instrument>.wav`, a transcriber `<instrument>.mid`; beats are the same for every instrument.
INSTRUMENTS = ("drums", "piano")
DEVICES = ("auto", "cpu", "gpu")
SETUP_DEVICES = ("cpu", "rocm", "cuda")
ROCM_ENV = ".venv-rocm"
CUDA_ENV = ".venv-cuda"
PYTORCH_CPU_INDEX = "https://download.pytorch.org/whl/cpu"
# Tried in this order; newer torch releases are not built for every CUDA version. torch 2.15.0
# has CUDA wheels only on cu132 (checked 2026-11-16); cu132 needs a driver for CUDA 13.2.
CUDA_INDEXES = tuple(
    f"https://download.pytorch.org/whl/{v}" for v in ("cu132", "cu128", "cu130", "cu126")
)


@dataclass(frozen=True)
class AdapterSpec:
    id: str
    stage: str
    path: Path

    @property
    def expected_output(self) -> str:
        if self.stage == "beats":
            return OUTPUTS[self.stage]
        return f"{self.instrument}.{'wav' if self.stage == 'separators' else 'mid'}"

    def _stickler(self) -> dict:
        pyproject = self.path / "pyproject.toml"
        if not pyproject.exists():
            return {}
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        return data.get("tool", {}).get("stickler", {})

    @property
    def needs_stem(self) -> bool:
        """True if the model only accepts drum stems ([tool.stickler] input = "stem")."""
        return self._stickler().get("input", "any") == "stem"

    @property
    def instrument(self) -> str:
        """The instrument the adapter separates or transcribes ([tool.stickler] instrument)."""
        instrument = self._stickler().get("instrument", "drums")
        if instrument not in INSTRUMENTS:
            raise ValueError(
                f"{self.id}: instrument {instrument!r} unknown (known: {', '.join(INSTRUMENTS)})"
            )
        return instrument


def check_pair(separator: AdapterSpec | None, transcriber: AdapterSpec) -> None:
    """Refuses a separator and a transcriber of different instruments. `None` is the mix,
    which goes with every transcriber."""
    if separator is not None and separator.instrument != transcriber.instrument:
        raise ValueError(
            f"{separator.id} separates the {separator.instrument}, "
            f"{transcriber.id} transcribes the {transcriber.instrument}"
        )


@dataclass(frozen=True)
class RocmConfig:
    index: str
    replace: list[str]
    packages: list[str]
    # False: still use CPU with device="auto" (if the GPU is slower for this model)
    prefer_gpu: bool = True


def rocm_config(spec: AdapterSpec) -> RocmConfig | None:
    data = tomllib.loads((spec.path / "pyproject.toml").read_text(encoding="utf-8"))
    cfg = data.get("tool", {}).get("stickler", {}).get("rocm")
    if not cfg:
        return None
    return RocmConfig(
        index=cfg["index"],
        replace=list(cfg["replace"]),
        packages=list(cfg["packages"]),
        prefer_gpu=bool(cfg.get("prefer_gpu", True)),
    )


def _rocm_python(spec: AdapterSpec) -> Path:
    return spec.path / ROCM_ENV / "bin" / "python"


def _cuda_python(spec: AdapterSpec, platform: str = sys.platform) -> Path:
    inside = ("Scripts", "python.exe") if platform == "win32" else ("bin", "python")
    return spec.path.joinpath(CUDA_ENV, *inside)


# Written into the CUDA environment once everything is installed: the lock it was made from. A
# killed install leaves none, and after an update with another lock it no longer fits.
CUDA_MARKER = Path(CUDA_ENV) / ".stickler-lock"


def _lock_digest(spec: AdapterSpec) -> str:
    return hashlib.sha256((spec.path / "uv.lock").read_bytes()).hexdigest()


def _cuda_ready(spec: AdapterSpec) -> bool:
    try:
        made_from = (spec.path / CUDA_MARKER).read_text(encoding="utf-8")
        return _cuda_python(spec).exists() and made_from == _lock_digest(spec)
    except OSError:
        return False


def env_variant(spec: AdapterSpec, device: str, platform: str | None = None) -> str | None:
    """Which environment runs. 'cpu' if requested (the CUDA environment, which runs on the CPU
    too, when it is the only one there); a built CUDA environment always wins (only built on
    machines with an NVIDIA GPU); then 'rocm' (with 'auto' only if `prefer_gpu`). On a Mac the
    CPU environment is the GPU's as well. None if 'gpu' is requested but no GPU environment
    exists."""
    has_rocm = _rocm_python(spec).exists()
    if device == "cpu":
        only_cuda = not (spec.path / ".venv").is_dir() and _cuda_ready(spec)
        return "cuda" if only_cuda else "cpu"
    if _cuda_ready(spec):
        return "cuda"
    if device == "gpu":
        if has_rocm:
            return "rocm"
        return "cpu" if (platform or sys.platform) == "darwin" else None
    cfg = rocm_config(spec) if has_rocm else None
    return "rocm" if cfg and cfg.prefer_gpu else "cpu"


def rocm_requirements(spec: AdapterSpec, replace: list[str]) -> list[str]:
    """Direct dependencies from pyproject.toml without the packages to be replaced.

    Deliberately not the CPU lock: its transitive pins (e.g. setuptools) do not match the
    ROCm wheels. Path sources from [tool.uv.sources] become `-e <path>`.
    """
    data = tomllib.loads((spec.path / "pyproject.toml").read_text(encoding="utf-8"))
    sources = data.get("tool", {}).get("uv", {}).get("sources", {})
    reqs = []
    for dep in data.get("project", {}).get("dependencies", []):
        name = re.split(r"[=<>~!;\[ ]", dep, maxsplit=1)[0].strip().lower()
        if name in replace:
            continue
        source = sources.get(name, {})
        reqs.append(f"-e {source['path']}" if "path" in source else dep)
    return reqs


@dataclass(frozen=True)
class AdapterResult:
    ok: bool
    output: Path | None
    meta: dict | None
    error: str | None
    cached: bool = False  # taken from the cache, nothing was computed


def discover(root: Path) -> dict[str, AdapterSpec]:
    """Finds `root/<stage>/<id>/run.py`. Folders starting with `_` are skipped."""
    found: dict[str, AdapterSpec] = {}
    for run_py in sorted(root.glob("*/*/run.py")):
        adapter_dir = run_py.parent
        stage = adapter_dir.parent.name
        if stage.startswith("_"):
            continue
        if stage not in OUTPUTS:
            raise ValueError(f"Unknown stage {stage!r} in {adapter_dir}")
        found[adapter_dir.name] = AdapterSpec(id=adapter_dir.name, stage=stage, path=adapter_dir)
    return found


# uv settings that point at the harness's own Python or environment. Inherited by an adapter's
# `uv run` or `uv sync`, they would run it on the wrong Python or build it in the wrong place.
HARNESS_ONLY_ENV = ("UV_PYTHON", "UV_PROJECT_ENVIRONMENT", "UV_PROJECT", "VIRTUAL_ENV")


def adapter_env(platform: str = sys.platform) -> dict[str, str]:
    """The environment for adapter processes: the harness's, without HARNESS_ONLY_ENV. On
    Windows (default text encoding cp1252) with PYTHONUTF8=1, so the models' Python reads and
    writes UTF-8."""
    env = {k: v for k, v in os.environ.items() if k not in HARNESS_ONLY_ENV}
    if platform == "win32":
        env["PYTHONUTF8"] = "1"
    return env


class CancelToken(threading.Event):
    """Set from any thread (`cancel()`) to stop a running call: the adapter's whole process
    group is killed and the call raises Cancelled."""

    def cancel(self) -> None:
        self.set()


class Cancelled(Exception):
    """A call was stopped through its CancelToken."""


CANCEL_POLL = 0.05  # seconds between looks at the cancel token while an adapter runs
PROGRESS_POLL = 0.25  # seconds between looks at the progress file when nothing is cancelled
# The file a separator writes into its output folder while it runs: {"done": n, "total": m}
# (SPEC.md "Progress of a separation"). Removed when the run ends.
PROGRESS_FILE = "progress.json"


def read_progress(out_dir: Path) -> float | None:
    """The share (0 to 1) a running adapter has reported in `out_dir`; None when it has not, or
    the file cannot be read (it is replaced whole, but a reader may still lose a race)."""
    try:
        reported = json.loads((out_dir / PROGRESS_FILE).read_text(encoding="utf-8"))
        done, total = float(reported["done"]), float(reported["total"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if total <= 0:
        return None
    return min(max(done / total, 0.0), 1.0)


def progress_watch(out_dir: Path, on_progress: Callable[[float], None]) -> Callable[[], None]:
    """A look at the progress file that passes a share on when it is new."""
    last: list[float | None] = [None]

    def watch() -> None:
        share = read_progress(out_dir)
        if share is not None and share != last[0]:
            last[0] = share
            on_progress(share)

    return watch


def _kill_group(
    proc: subprocess.Popen,
    platform: str = sys.platform,
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> None:
    if platform == "win32":
        # no process group to signal there: taskkill ends `uv` and the model below it (/T),
        # by force (/F); a tree that has just ended is fine (its exit code is not looked at)
        run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, check=False)
    else:
        with contextlib.suppress(ProcessLookupError):  # the whole group may have just exited
            os.killpg(proc.pid, signal.SIGKILL)
    proc.communicate()


def _run_group(
    cmd: list[str],
    timeout: float | None,
    cancel: threading.Event | None = None,
    watch: Callable[[], None] | None = None,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess | None:
    """Starts the adapter in its own process group (Windows has none: `start_new_session` does
    nothing there, and the tree below `uv` is ended instead). On timeout or cancel the whole
    group is killed: `uv run` starts the model as a grandchild process that would otherwise
    keep running. Returns None on timeout, raises Cancelled on cancel. `watch` is called between
    the looks at the process (every PROGRESS_POLL seconds, every CANCEL_POLL with a token)."""
    deadline = None if timeout is None else time.monotonic() + timeout
    with subprocess.Popen(
        cmd,
        # not the caller's stdin: the bridge reads its own all the time, and on Windows a
        # program that inherits that pipe (uv, Python) waits on it as soon as it starts
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        start_new_session=True,
        env=adapter_env(),
        cwd=cwd,
    ) as proc:
        while True:
            remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
            wait = remaining
            if cancel is not None or watch is not None:
                poll = CANCEL_POLL if cancel is not None else PROGRESS_POLL
                wait = poll if remaining is None else min(poll, remaining)
            try:
                stdout, stderr = proc.communicate(timeout=wait)
                break
            except subprocess.TimeoutExpired:  # retrying communicate loses no output
                if cancel is not None and cancel.is_set():
                    _kill_group(proc)
                    raise Cancelled("cancelled") from None
                if deadline is not None and time.monotonic() >= deadline:
                    _kill_group(proc)
                    return None
                if watch is not None:
                    watch()
    return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)


def _fail(out_dir: Path, message: str) -> AdapterResult:
    log.warning(message)
    (out_dir / "error.log").write_text(message, encoding="utf-8")
    return AdapterResult(ok=False, output=None, meta=None, error=message)


def cpu_python(spec: AdapterSpec) -> list[str]:
    """Command that runs Python in the adapter's CPU environment; once that environment
    exists, without touching the network. A plain `uv run` revalidates the metadata of direct
    URL dependencies over HTTP (ADTOF's GitHub tarball) and failed offline although everything
    was installed (2026-11-17). `--offline` still checks the lock against pyproject.toml, from
    uv's cache, so a changed adapter never runs in its old environment (`--frozen` would);
    what the cache cannot resolve fails, and `stickler setup` (online) fixes it. Before the
    environment exists uv may go online to make it, a Python included, as before."""
    offline = ["--offline"] if (spec.path / ".venv").is_dir() else []
    return ["uv", "run", *offline, "--quiet", "--project", str(spec.path), "python"]


def run_adapter(
    spec: AdapterSpec,
    audio: Path,
    out_dir: Path,
    device: str = "auto",
    timeout: float | None = None,
    cancel: threading.Event | None = None,
    on_progress: Callable[[float], None] | None = None,
) -> AdapterResult:
    """Runs the adapter on `audio` into `out_dir`. A set `cancel` token kills it and raises
    Cancelled; `out_dir` is then removed, so nothing half-written passes for a result.
    `on_progress` gets the share (0 to 1) of the work a separator reports while it runs."""
    if device not in DEVICES:
        raise ValueError(f"device must be one of {DEVICES}, not {device!r}")
    out_dir.mkdir(parents=True, exist_ok=True)
    variant = env_variant(spec, device)
    if variant is None:
        return _fail(
            out_dir,
            f"{spec.id}: GPU requested, but no GPU environment. "
            f"First run: stickler setup --adapter {spec.id} --device rocm (or cuda)",
        )
    if variant == "rocm":
        python = [str(_rocm_python(spec))]
    elif variant == "cuda":
        python = [str(_cuda_python(spec))]
    else:
        python = cpu_python(spec)
    args = ["--in", str(audio), "--out", str(out_dir), "--device", device]
    cmd = [*python, str(spec.path / "run.py"), *args]
    log.info("%s: %s", spec.id, audio.name)
    watch = None if on_progress is None else progress_watch(out_dir, on_progress)
    (out_dir / PROGRESS_FILE).unlink(missing_ok=True)  # one of an earlier run
    try:
        proc = _run_group(cmd, timeout, cancel, watch)
    except Cancelled:
        shutil.rmtree(out_dir, ignore_errors=True)
        raise Cancelled(f"{spec.id}: cancelled") from None
    finally:
        (out_dir / PROGRESS_FILE).unlink(missing_ok=True)
    if proc is None:
        return _fail(out_dir, f"{spec.id}: time limit of {timeout} s exceeded")
    if proc.returncode != 0:
        tail = "\n".join(proc.stderr.strip().splitlines()[-20:])
        return _fail(out_dir, f"{spec.id} (exit {proc.returncode}):\n{tail}")
    output = out_dir / spec.expected_output
    meta_path = out_dir / "meta.json"
    if not output.exists() or not meta_path.exists():
        return _fail(out_dir, f"{spec.id}: {spec.expected_output} or meta.json missing")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    return AdapterResult(ok=True, output=output, meta=meta, error=None)


def _check(cmd: list[str], spec: AdapterSpec, **kw) -> str:
    proc = subprocess.run(
        cmd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=adapter_env(),
        **kw,
    )
    if proc.returncode != 0:
        tail = "\n".join(proc.stderr.strip().splitlines()[-20:])
        raise RuntimeError(f"Setup of {spec.id} failed ({cmd[0]} {cmd[1]}):\n{tail}")
    return proc.stdout


@contextlib.contextmanager
def _requirements_file(lines: list[str]) -> Iterator[Path]:
    """A requirements file for `uv pip install -r`, removed again when the install is over."""
    with tempfile.TemporaryDirectory(prefix="stickler-requirements-") as folder:
        path = Path(folder) / "requirements.txt"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        yield path


def _uv(
    cmd: list[str], spec: AdapterSpec, cancel: threading.Event | None
) -> subprocess.CompletedProcess:
    """Runs uv in the adapter's folder; a set `cancel` kills it (raises Cancelled)."""
    if cancel is not None:
        try:
            return _run_group(cmd, None, cancel, cwd=spec.path)
        except Cancelled:
            raise Cancelled(f"{spec.id}: setup cancelled") from None
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=spec.path,
        env=adapter_env(),
    )


def _pip_install(python: Path, index: str, requirements: Path, packages: list[str]) -> list[str]:
    """`uv pip install` of the requirements file and then `packages` from `index` into the
    environment of `python`."""
    return [
        "uv",
        "pip",
        "install",
        "--quiet",
        "--python",
        str(python),
        "--index",
        index,
        "--index-strategy",
        "unsafe-best-match",
        "-r",
        str(requirements),
        *packages,
    ]


def _make_environment(spec: AdapterSpec, python: Path, name: str) -> None:
    """`uv venv` of the adapter's Python as `name` in the adapter's folder, unless it exists."""
    if not python.exists():
        _check(
            ["uv", "venv", "--quiet", "--python", adapter_python(spec.path), name],
            spec,
            cwd=spec.path,
        )


def _setup_rocm(spec: AdapterSpec) -> Path:
    cfg = rocm_config(spec)
    if cfg is None:
        raise RuntimeError(f"{spec.id} declares no ROCm packages ([tool.stickler.rocm])")
    python = _rocm_python(spec)
    _make_environment(spec, python, ROCM_ENV)
    with _requirements_file(rocm_requirements(spec, cfg.replace)) as requirements:
        _check(_pip_install(python, cfg.index, requirements, cfg.packages), spec, cwd=spec.path)
    return python


def cuda_pins(spec: AdapterSpec) -> list[str]:
    """`name==version` for every locked package from the PyTorch CPU index (local version
    label such as `+cpu` removed), to be installed from a CUDA index instead."""
    lock = tomllib.loads((spec.path / "uv.lock").read_text(encoding="utf-8"))
    pins = {}
    for pkg in lock.get("package", []):
        if pkg.get("source", {}).get("registry") == PYTORCH_CPU_INDEX:
            pins[pkg["name"]] = pkg["version"].split("+")[0]
    return [f"{name}=={version}" for name, version in sorted(pins.items())]


def cuda_requirements(export: str, replace: set[str]) -> list[str]:
    """Requirement lines from `uv export` without the packages in `replace`."""
    reqs = []
    for raw in export.splitlines():
        line = raw.split(" \\")[0].strip()
        if not line or line.startswith("#"):
            continue
        name = re.split(r"[=<>~!;\[ ]", line, maxsplit=1)[0].strip().lower()
        if line.startswith("-e") or name not in replace:
            reqs.append(line)
    return reqs


def _setup_cuda(spec: AdapterSpec, cancel: threading.Event | None = None) -> Path:
    python = _cuda_python(spec)
    (spec.path / CUDA_MARKER).unlink(missing_ok=True)
    _make_environment(spec, python, CUDA_ENV)
    pins = cuda_pins(spec)
    export = _check(
        [
            "uv",
            "export",
            "--frozen",
            "--no-hashes",
            "--no-emit-project",
            "--project",
            str(spec.path),
        ],
        spec,
    )
    replace = {p.split("==")[0] for p in pins}
    errors = []
    with _requirements_file(cuda_requirements(export, replace)) as requirements:
        for index in CUDA_INDEXES:
            proc = _uv(_pip_install(python, index, requirements, pins), spec, cancel)
            if proc.returncode == 0:
                (spec.path / CUDA_ENV).mkdir(exist_ok=True)
                (spec.path / CUDA_MARKER).write_text(_lock_digest(spec), encoding="utf-8")
                return python
            errors.append(f"{index}: {proc.stderr.strip().splitlines()[-1:] or proc.returncode}")
    raise RuntimeError(f"CUDA setup of {spec.id} failed for {pins}: " + "; ".join(errors))


# Written by the harness once setup.py has finished. It lives in the git-ignored weights
# folder, so deleting the weights also drops it, and it is not part of any cache key.
def adapter_python(adapter: Path) -> str:
    """The adapter's Python: its `.python-version` (3.14 for the app's models since 2026-11-15),
    else 3.12, which the others keep."""
    pin = adapter / ".python-version"
    return pin.read_text(encoding="utf-8").strip() if pin.is_file() else "3.12"


SETUP_MARKER = Path("weights") / ".setup-complete"


def _environment_ready(spec: AdapterSpec, device: str) -> bool:
    """The environment that would run on `device` is complete. For the CPU environment that
    is what `uv sync --check --offline` says: a killed `uv sync` leaves a `.venv` behind
    without the packages."""
    variant = env_variant(spec, device)
    if variant == "rocm":
        return _rocm_python(spec).exists()
    if variant == "cuda":
        return True  # `env_variant` names it only when it is complete
    # without dependencies `uv sync --check` passes even when there is no environment at all
    if variant is None or not (spec.path / ".venv").is_dir():
        return False
    cmd = ["uv", "sync", "--check", "--offline", "--quiet", "--project", str(spec.path)]
    try:
        proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, env=adapter_env())
    except OSError:  # no uv: nothing can run
        return False
    return proc.returncode == 0


def missing_setup(spec: AdapterSpec, device: str = "auto") -> list[str]:
    """What keeps the adapter from running on `device`: "environment" and/or "weights"
    (empty: set up). Weights count only once setup.py has finished (SETUP_MARKER)."""
    missing = [] if _environment_ready(spec, device) else ["environment"]
    if (spec.path / "setup.py").exists() and not (spec.path / SETUP_MARKER).exists():
        missing.append("weights")
    return missing


def _check_group(cmd: list[str], spec: AdapterSpec, cancel: threading.Event | None) -> None:
    """Like _check, in its own process group, so a set `cancel` kills it (raises Cancelled)."""
    try:
        proc = _run_group(cmd, None, cancel)
    except Cancelled:
        raise Cancelled(f"{spec.id}: setup cancelled") from None
    if proc.returncode != 0:
        tail = "\n".join(proc.stderr.strip().splitlines()[-20:])
        raise RuntimeError(f"Setup of {spec.id} failed ({cmd[0]} {cmd[1]}):\n{tail}")


def needs_weights(spec: AdapterSpec) -> bool:
    """The adapter downloads weights in a setup.py."""
    return (spec.path / "setup.py").exists()


def setup_environment(
    spec: AdapterSpec, device: str = "cpu", cancel: threading.Event | None = None
) -> list[str]:
    """Builds the environment (cpu: uv sync, rocm: .venv-rocm, cuda: .venv-cuda); returns the
    command that runs Python in it. `cancel` kills a running `uv sync` or the install of the
    CUDA packages; building the ROCm environment (a developer tool) is not cancelled midway."""
    if device not in SETUP_DEVICES:
        raise ValueError(f"device must be one of {SETUP_DEVICES}, not {device!r}")
    if device == "rocm":
        return [str(_setup_rocm(spec))]
    if device == "cuda":
        return [str(_setup_cuda(spec, cancel))]
    _check_group(["uv", "sync", "--quiet", "--project", str(spec.path)], spec, cancel)
    return cpu_python(spec)


def setup_weights(
    spec: AdapterSpec, python: list[str], cancel: threading.Event | None = None
) -> None:
    """Runs setup.py with `python` (from setup_environment). Stray `*.partial` downloads of an
    interrupted setup are removed first; SETUP_MARKER is written once setup.py has succeeded,
    so a failed or cancelled run leaves the weights not set up."""
    if not needs_weights(spec):
        return
    marker = spec.path / SETUP_MARKER
    marker.unlink(missing_ok=True)
    for partial in (spec.path / "weights").rglob("*.partial"):
        partial.unlink()
    _check_group([*python, str(spec.path / "setup.py")], spec, cancel)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("", encoding="utf-8")


def setup_adapter(
    spec: AdapterSpec, device: str = "cpu", cancel: threading.Event | None = None
) -> None:
    """setup_environment, then setup_weights."""
    setup_weights(spec, setup_environment(spec, device, cancel), cancel)
    log.info("%s: setup (%s) done", spec.id, device)
