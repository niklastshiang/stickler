"""A private copy of the fixture adapters for a test (see `copy_adapter_fixtures`)."""

import functools
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from stickler.adapters import HARNESS_ONLY_ENV

ADAPTER_FIXTURES = Path(__file__).parent / "fixtures" / "adapters"
_IGNORED = shutil.ignore_patterns(".venv*", "__pycache__", "uv.lock", ".setup-done", "weights")


@functools.cache
def _lock_files() -> dict[Path, bytes]:
    """The `uv.lock` of every fixture adapter, made once per process.

    The cache key of an adapter covers its `uv.lock`, and the first `uv run` creates it. In a
    fresh copy the key would change between the first and the second run, so the copies get
    their locks up front (the file is not in git: it depends on the uv version)."""
    # as the runner does: the harness's own interpreter (UV_PYTHON in CI's matrix) is not the
    # fixtures' Python, and uv would refuse to lock for it
    env = {k: v for k, v in os.environ.items() if k not in HARNESS_ONLY_ENV}
    with tempfile.TemporaryDirectory(prefix="stickler-locks-") as tmp:
        root = _copy_tree(Path(tmp))
        locks = {}
        for pyproject in sorted(root.glob("*/*/pyproject.toml")):
            folder = pyproject.parent
            for extra in (["--offline"], []):
                done = subprocess.run(
                    ["uv", "lock", *extra], cwd=folder, env=env, capture_output=True
                )
                if done.returncode == 0:
                    break
            done.check_returncode()
            locks[folder.relative_to(root)] = (folder / "uv.lock").read_bytes()
        return locks


def _copy_tree(into: Path) -> Path:
    repo = Path(__file__).parents[1]
    root = into / "tests" / "fixtures" / "adapters"
    shutil.copytree(ADAPTER_FIXTURES, root, ignore=_IGNORED)
    shutil.copytree(repo / "adapters" / "_common", into / "adapters" / "_common", ignore=_IGNORED)
    return root


def copy_adapter_fixtures(into: Path) -> Path:
    """Copies the fixture adapters to `into` and returns the copy's adapters root.

    Running or setting up an adapter writes into its folder (`.venv`, `uv.lock`, `.setup-done`,
    `weights`, a GPU environment), and under `pytest -n auto` another worker copies or discovers
    the same folder meanwhile. So no test touches `tests/fixtures`; each one works on a copy.
    The fixtures' `pyproject.toml` reaches `adapters/_common` by a relative path, which the copy
    keeps by mirroring the folder depth."""
    root = _copy_tree(into)
    for folder, lock in _lock_files().items():
        (root / folder / "uv.lock").write_bytes(lock)
    return root
