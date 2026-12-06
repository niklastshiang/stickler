"""The checkpoint for setup.py: taken from the drums' RoFormer when it has the same file (the
same SHA-256), downloaded otherwise, and checked either way. Only the standard library, so the
harness's tests can load it."""

import hashlib
import shutil
from collections.abc import Callable
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _copy(source: Path, target: Path) -> None:
    """Through a `.partial` file, which an interrupted setup leaves to be removed."""
    partial = target.with_name(target.name + ".partial")
    shutil.copyfile(source, partial)
    partial.replace(target)


def take_or_fetch(own: Path, drums: Path, model: str, sha: str, fetch: Callable[[], None]) -> str:
    """ "present", "taken" (from `drums`, with its config beside it) or "downloaded" (`fetch`
    writes `own / model`). A download with another SHA-256 is removed and raises."""
    target = own / model
    if target.exists() and sha256(target) == sha:
        return "present"
    source = drums / model
    if source.exists() and sha256(source) == sha:
        own.mkdir(parents=True, exist_ok=True)
        _copy(source, target)
        config = source.with_suffix(".yaml")
        if config.exists():
            _copy(config, target.with_suffix(".yaml"))
        return "taken"
    fetch()
    if not target.exists() or sha256(target) != sha:
        target.unlink(missing_ok=True)
        raise RuntimeError(f"{model}: the download's SHA-256 is not {sha}")
    return "downloaded"
