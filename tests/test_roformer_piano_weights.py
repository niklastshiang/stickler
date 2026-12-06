"""roformer_piano's checkpoint (SPEC.md, module `piano-adapter`, assumption 1): taken from the
drums' RoFormer when that one has it, downloaded otherwise, checked by SHA-256 either way."""

import hashlib
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "roformer_piano_weights", ROOT / "adapters" / "separators" / "roformer_piano" / "weights.py"
)
assert _spec and _spec.loader
weights = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(weights)

GOOD = b"the checkpoint"
SHA = hashlib.sha256(GOOD).hexdigest()


def _folders(tmp_path: Path) -> tuple[Path, Path]:
    own, drums = tmp_path / "roformer_piano" / "weights", tmp_path / "roformer" / "weights"
    drums.mkdir(parents=True)
    return own, drums


def _never() -> None:
    raise AssertionError("downloaded although the file was there")


def test_the_drums_checkpoint_and_its_config_are_taken(tmp_path):
    own, drums = _folders(tmp_path)
    (drums / "m.ckpt").write_bytes(GOOD)
    (drums / "m.yaml").write_text("config", encoding="utf-8")
    assert weights.take_or_fetch(own, drums, "m.ckpt", SHA, _never) == "taken"
    assert (own / "m.ckpt").read_bytes() == GOOD
    assert (own / "m.yaml").read_text(encoding="utf-8") == "config"
    assert not list(own.glob("*.partial"))


def test_a_wrong_file_of_the_drums_is_not_taken(tmp_path):
    own, drums = _folders(tmp_path)
    (drums / "m.ckpt").write_bytes(b"something else")
    fetched = []

    def fetch() -> None:
        own.mkdir(parents=True, exist_ok=True)
        (own / "m.ckpt").write_bytes(GOOD)
        fetched.append(True)

    assert weights.take_or_fetch(own, drums, "m.ckpt", SHA, fetch) == "downloaded"
    assert fetched == [True]


def test_without_the_drums_checkpoint_it_is_downloaded_and_checked(tmp_path):
    own, drums = _folders(tmp_path)

    def fetch_wrong() -> None:
        own.mkdir(parents=True, exist_ok=True)
        (own / "m.ckpt").write_bytes(b"corrupt")

    with pytest.raises(RuntimeError, match="SHA-256"):
        weights.take_or_fetch(own, drums, "m.ckpt", SHA, fetch_wrong)
    assert not (own / "m.ckpt").exists()


def test_a_checkpoint_already_there_is_kept(tmp_path):
    own, drums = _folders(tmp_path)
    own.mkdir(parents=True)
    (own / "m.ckpt").write_bytes(GOOD)
    assert weights.take_or_fetch(own, drums, "m.ckpt", SHA, _never) == "present"
