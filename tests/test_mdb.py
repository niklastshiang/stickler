"""Tests for the MDB Drums loader. A local fake repo replaces GitHub (no network needed)."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from stickler.datasets import mdb

ROOT = "MDB Drums"


def git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def fake_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "remote"
    files = {
        f"{ROOT}/annotations/subclass/MusicDelta_Rock_subclass.txt": (
            "0.000000 \t KD \n0.020000 \t CHH \n0.528254 \t SD \n0.6 \t SST \n0.7 \t TMB \n"
        ),
        f"{ROOT}/annotations/subclass/MusicDelta_Punk_subclass.txt": "1.0 \t RDC \n",
        f"{ROOT}/audio/full_mix/MusicDelta_Rock_MIX.wav": "mix",
        f"{ROOT}/audio/drum_only/MusicDelta_Rock_Drum.wav": "drums",
        f"{ROOT}/audio/full_mix/MusicDelta_Punk_MIX.wav": "mix",
        f"{ROOT}/audio/drum_only/MusicDelta_Punk_Drum.wav": "drums",
        f"{ROOT}/audio/multi-tracks/MusicDelta_Rock/RAW/big.wav": "do not download",
        "README.md": "readme",
    }
    for rel, content in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    git("init", "-q", "-b", "master", cwd=repo)
    git("add", "-A", cwd=repo)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init", cwd=repo)
    return repo


def test_fetch_checks_out_only_needed_folders(fake_repo, tmp_path):
    target = tmp_path / "data" / "mdb"
    assert mdb.fetch(target, repo_url=str(fake_repo)) == 2
    assert (target / ROOT / "audio" / "full_mix" / "MusicDelta_Rock_MIX.wav").exists()
    assert not (target / ROOT / "audio" / "multi-tracks").exists()


def test_fetch_is_idempotent(fake_repo, tmp_path):
    target = tmp_path / "mdb"
    mdb.fetch(target, repo_url=str(fake_repo))
    assert mdb.fetch(target, repo_url="/gibt/es/nicht") == 2  # no second clone


def test_fetch_failure_raises(tmp_path):
    with pytest.raises(RuntimeError, match="MDB"):
        mdb.fetch(tmp_path / "mdb", repo_url=str(tmp_path / "fehlt"))


def test_tracks_are_listed_sorted_with_paths(fake_repo, tmp_path):
    target = tmp_path / "mdb"
    mdb.fetch(target, repo_url=str(fake_repo))
    tracks = mdb.tracks(target)
    assert [t.id for t in tracks] == ["MusicDelta_Punk", "MusicDelta_Rock"]
    assert tracks[1].mix.name == "MusicDelta_Rock_MIX.wav"
    assert tracks[1].drums.name == "MusicDelta_Rock_Drum.wav"


def test_reference_maps_subclasses_to_gm(fake_repo, tmp_path):
    target = tmp_path / "mdb"
    mdb.fetch(target, repo_url=str(fake_repo))
    rock = mdb.tracks(target)[1]
    # TMB (tambourine) has no class in the scheme → GM 54, ignored later during mapping
    assert rock.reference_notes() == [(0.0, 36), (0.02, 42), (0.528254, 38), (0.6, 37), (0.7, 54)]


def test_unknown_subclass_is_an_error(tmp_path):
    ann = tmp_path / "x_subclass.txt"
    ann.write_text("0.1 \t XYZ \n", encoding="utf-8")
    with pytest.raises(ValueError, match="XYZ"):
        mdb.read_subclass_file(ann)


def test_tracks_on_missing_dataset_is_empty(tmp_path):
    assert mdb.tracks(tmp_path / "leer") == []


def test_track_files_are_in_the_dataset_folders(fake_repo, tmp_path):
    target = tmp_path / "mdb"
    mdb.fetch(target, repo_url=str(fake_repo))
    punk = mdb.tracks(target)[0]
    audio = target / ROOT / "audio"
    assert punk.mix == audio / "full_mix" / "MusicDelta_Punk_MIX.wav"
    assert punk.drums == audio / "drum_only" / "MusicDelta_Punk_Drum.wav"
    assert punk.annotation == target / ROOT / "annotations" / "subclass" / (
        "MusicDelta_Punk_subclass.txt"
    )
    assert punk.mix.exists() and punk.drums.exists()


def test_blank_lines_in_a_subclass_file_are_skipped(tmp_path):
    ann = tmp_path / "x_subclass.txt"
    ann.write_text("0.1 \t KD \n\n  \n0.2 \t SD \n", encoding="utf-8")
    assert mdb.read_subclass_file(ann) == [(0.1, 36), (0.2, 38)]


def test_fetch_creates_missing_parent_folders(fake_repo, tmp_path):
    assert mdb.fetch(tmp_path / "a" / "b" / "mdb", repo_url=str(fake_repo)) == 2


def test_fetch_reports_how_many_tracks_were_already_there(fake_repo, tmp_path, caplog):
    target = tmp_path / "mdb"
    mdb.fetch(target, repo_url=str(fake_repo))
    with caplog.at_level("INFO", logger=mdb.log.name):
        mdb.fetch(target)
    (record,) = [r for r in caplog.records if r.name == mdb.log.name]
    assert "2" in record.getMessage()


def test_the_clone_is_shallow_and_blobless(fake_repo, tmp_path):
    target = tmp_path / "mdb"
    mdb.fetch(target, repo_url=str(fake_repo))
    config = subprocess.run(
        ["git", "-C", str(target), "config", "--get", "remote.origin.partialclonefilter"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert config.strip() == "blob:none"


@pytest.mark.skipif(
    sys.platform == "win32", reason="Windows paths cannot hold a byte that is no UTF-8"
)
def test_git_errors_carry_text_that_survives_undecodable_bytes(tmp_path):
    """The failure text is str, and a path with a non-UTF-8 byte in git's message is replaced."""
    missing = Path(os.fsdecode(b"/nonexistent-\xff"))
    with pytest.raises(subprocess.CalledProcessError) as caught:
        mdb._git("-C", str(missing), "status")
    assert isinstance(caught.value.stderr, str) and "\ufffd" in caught.value.stderr


def test_subclass_files_are_read_as_utf8_whatever_the_locale(tmp_path):
    """A C locale reads ASCII by default; the label error must still show the real label."""
    ann = tmp_path / "a_subclass.txt"
    ann.write_text("0.5 \t B\u00c4SS\n", encoding="utf-8")
    code = (
        "import sys, pathlib\n"
        "from stickler.datasets import mdb\n"
        "try:\n"
        "    mdb.read_subclass_file(pathlib.Path(sys.argv[1]))\n"
        "except ValueError as e:\n"
        "    print(ascii(str(e)))\n"
    )
    env = {**os.environ, "LC_ALL": "C", "PYTHONCOERCECLOCALE": "0", "PYTHONUTF8": "0"}
    out = subprocess.run(
        [sys.executable, "-c", code, str(ann)],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout
    assert "unknown MDB label" in out and "B\\xc4SS" in out
