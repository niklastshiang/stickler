"""Tests for the ENST-Drums loader (minus-one tracks with accompaniment)."""

import hashlib
import os
import subprocess
import sys

import numpy as np
import pytest

from stickler.audio import load_mono, write_wav
from stickler.datasets import enst

# The stand-ins below are shell scripts; Windows starts only an .exe or .cmd by such a name.
shell_stand_in = pytest.mark.skipif(sys.platform == "win32", reason="shell-script stand-in")

SR = 8000


@pytest.fixture
def root(tmp_path):
    """A fake ENST tree: one minus-one track per drummer 1, one hits track that is ignored."""
    d = tmp_path / "enst" / "drummer_1"
    for sub in ("annotation", "audio/wet_mix", "audio/accompaniment"):
        (d / sub).mkdir(parents=True)
    name = "107_minus-one_salsa_sticks"
    (d / "annotation" / f"{name}.txt").write_text(
        "0.444 cb\n0.446 bd\n0.737 sd-\n1.0 chh\n1.1 rc3\n1.2 lmt\n1.3 cs\n1.4 sweep\n",
        encoding="utf-8",
    )
    (d / "annotation" / "001_hits_snare-drum_sticks_x6.txt").write_text(
        "0.1 sd\n", encoding="utf-8"
    )
    t = np.arange(SR) / SR
    write_wav(d / "audio/wet_mix" / f"{name}.wav", np.stack([0.6 * np.ones_like(t)] * 2, 1), SR)
    write_wav(
        d / "audio/accompaniment" / f"{name}.wav", np.stack([0.3 * np.ones_like(t)] * 2, 1), SR
    )
    return tmp_path / "enst"


def test_labels_map_to_gm_and_unknown_raise(tmp_path):
    ann = tmp_path / "a.txt"
    ann.write_text("0.5 bd\n0.6 cr2\n0.7 ohh\n0.8 sweep\n0.9 mtr\n", encoding="utf-8")
    assert enst.read_annotation(ann) == [(0.5, 36), (0.6, 49), (0.7, 46), (0.9, 48)]
    ann.write_text("0.5 xyz\n", encoding="utf-8")
    with pytest.raises(ValueError, match="xyz"):
        enst.read_annotation(ann)


def test_tracks_need_a_prepared_mix(root):
    assert enst.tracks(root) == []
    assert enst.prepare(root) == 1
    (track,) = enst.tracks(root)
    assert track.id == "d1_107_minus-one_salsa_sticks"
    assert track.drums.name == "107_minus-one_salsa_sticks.wav"
    assert [p for _, p in track.reference_notes()] == [56, 36, 38, 42, 51, 47, 37]
    assert enst.prepare(root) == 1  # idempotent


def test_mix_is_two_thirds_drums_one_third_accompaniment(root):
    enst.prepare(root)
    (track,) = enst.tracks(root)
    mix = load_mono(track.mix, sr=SR)
    assert mix[100:-100].mean() == pytest.approx(2 / 3 * 0.6 + 1 / 3 * 0.3, abs=1e-3)


def test_prepare_without_data_explains_how_to_get_it(tmp_path):
    with pytest.raises(RuntimeError, match="stickler fetch enst"):
        enst.prepare(tmp_path / "missing")


def _archive(tmp_path, root):
    """The fake ENST tree packed like the Zenodo archive (top folder enst_drums_public/)."""
    import hashlib
    import shutil
    import subprocess

    src = tmp_path / "pack" / "enst_drums_public"
    shutil.copytree(root, src)
    (src / "drummer_1" / "video").mkdir()
    (src / "drummer_1" / "video" / "big.mp4").write_bytes(b"not needed")
    archive = tmp_path / "enst.tar.zst"
    subprocess.run(
        ["tar", "--zstd", "-cf", str(archive), "-C", str(tmp_path / "pack"), "enst_drums_public"],
        check=True,
    )
    return archive, hashlib.md5(archive.read_bytes()).hexdigest()


def test_fetch_downloads_checks_and_unpacks_only_what_is_needed(tmp_path, root, monkeypatch):
    archive, md5 = _archive(tmp_path, root)
    monkeypatch.setattr(enst, "MD5", md5)
    calls = []

    def fake_download(url, dest):
        calls.append(url)
        dest.write_bytes(archive.read_bytes())

    monkeypatch.setattr(enst, "_download", fake_download)
    target = tmp_path / "data" / "enst"
    assert enst.fetch(target) == 1
    assert calls == [enst.URL]
    assert not list(target.rglob("*.mp4")) and not list(target.glob("*.tar.zst"))
    (track,) = enst.tracks(target)
    assert track.mix.exists()
    assert enst.fetch(target) == 1 and len(calls) == 1  # already there: no second download


def test_fetch_rejects_a_damaged_download(tmp_path, root, monkeypatch):
    archive, _ = _archive(tmp_path, root)
    monkeypatch.setattr(enst, "MD5", "0" * 32)
    monkeypatch.setattr(enst, "_download", lambda url, dest: dest.write_bytes(archive.read_bytes()))
    with pytest.raises(RuntimeError, match="checksum"):
        enst.fetch(tmp_path / "data" / "enst")


def test_only_gnu_tar_gets_the_wildcards_option(tmp_path):
    """macOS has BSD tar, which matches the patterns anyway and rejects --wildcards."""
    gnu = enst.unpack_command(tmp_path / "a.tar.zst", tmp_path, "tar (GNU tar) 1.35")
    bsd = enst.unpack_command(tmp_path / "a.tar.zst", tmp_path, "bsdtar 3.7.4 - libarchive 3.7.4")
    assert "--wildcards" in gnu and "--wildcards" not in bsd
    assert gnu[-len(enst.NEEDED) :] == list(enst.NEEDED) == bsd[-len(enst.NEEDED) :]


def test_a_track_needs_both_its_wet_mix_and_its_accompaniment(root):
    """Half a track (no accompaniment) is not offered, because the mix cannot be built."""
    drummer = root / "drummer_1"
    (drummer / "audio/accompaniment" / "107_minus-one_salsa_sticks.wav").unlink()
    assert enst._sources(root) == []
    (drummer / "audio/accompaniment" / "107_minus-one_salsa_sticks.wav").write_bytes(b"x")
    (drummer / "audio/wet_mix" / "107_minus-one_salsa_sticks.wav").unlink()
    assert enst._sources(root) == []


def test_blank_lines_in_an_annotation_are_skipped(tmp_path):
    ann = tmp_path / "a.txt"
    ann.write_text("0.5 bd\n\n   \n0.7 sd\n", encoding="utf-8")
    assert enst.read_annotation(ann) == [(0.5, 36), (0.7, 38)]


def test_prepare_builds_the_missing_mixes_after_an_existing_one(root):
    """Two tracks, the first already mixed: the second is still built."""
    drummer = root / "drummer_1"
    for sub in ("annotation", "audio/wet_mix", "audio/accompaniment"):
        suffix = ".txt" if sub == "annotation" else ".wav"
        src = drummer / sub / f"107_minus-one_salsa_sticks{suffix}"
        (drummer / sub / f"200_minus-one_rock_sticks{suffix}").write_bytes(src.read_bytes())
    (root / enst.MIX_DIR).mkdir()
    first = root / enst.MIX_DIR / "d1_107_minus-one_salsa_sticks.wav"
    first.write_bytes(b"already there")
    assert enst.prepare(root) == 2
    assert first.read_bytes() == b"already there"
    assert (root / enst.MIX_DIR / "d1_200_minus-one_rock_sticks.wav").stat().st_size > 1000


def test_prepare_fails_loudly_on_unreadable_audio(root):
    wet = root / "drummer_1/audio/wet_mix/107_minus-one_salsa_sticks.wav"
    wet.write_bytes(b"not audio")
    with pytest.raises(subprocess.CalledProcessError) as caught:
        enst.prepare(root)
    assert caught.value.stderr  # ffmpeg's complaint was captured for the caller
    assert not list((root / enst.MIX_DIR).glob("*.wav"))


def test_fetch_works_when_the_target_folder_already_exists(tmp_path, root, monkeypatch):
    archive, md5 = _archive(tmp_path, root)
    monkeypatch.setattr(enst, "MD5", md5)
    monkeypatch.setattr(enst, "_download", lambda url, dest: dest.write_bytes(archive.read_bytes()))
    target = tmp_path / "data" / "enst"
    target.mkdir(parents=True)
    assert enst.fetch(target) == 1


def test_fetch_creates_missing_parent_folders(tmp_path, root, monkeypatch):
    archive, md5 = _archive(tmp_path, root)
    monkeypatch.setattr(enst, "MD5", md5)
    monkeypatch.setattr(enst, "_download", lambda url, dest: dest.write_bytes(archive.read_bytes()))
    assert enst.fetch(tmp_path / "deep" / "down" / "enst") == 1


def test_the_download_goes_to_a_part_file_next_to_the_archive(tmp_path, monkeypatch):
    seen = []

    def fake_download(url, dest):
        seen.append(dest)
        dest.write_bytes(b"x")

    monkeypatch.setattr(enst, "_download", fake_download)
    with pytest.raises(RuntimeError, match="checksum"):
        enst.fetch(tmp_path / "enst")
    assert seen == [tmp_path / "enst" / "enst_drums_v1_1.tar.zst.part"]
    assert not seen[0].exists()  # the damaged download is removed


def test_an_archive_that_tar_cannot_unpack_fails_loudly_with_its_message(tmp_path, monkeypatch):
    junk = b"not a zstd archive"
    monkeypatch.setattr(enst, "MD5", hashlib.md5(junk).hexdigest())
    monkeypatch.setattr(enst, "_download", lambda url, dest: dest.write_bytes(junk))
    with pytest.raises(subprocess.CalledProcessError) as caught:
        enst.fetch(tmp_path / "enst")
    assert caught.value.stderr  # tar's complaint was captured for the caller


def _fake_tar(tmp_path, monkeypatch, body):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    tar = bin_dir / "tar"
    tar.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    tar.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir))


@shell_stand_in
def test_the_installed_tar_decides_about_wildcards(tmp_path, monkeypatch):
    """`tar --version` is asked (only that) and its output may contain bytes that are no UTF-8."""
    _fake_tar(
        tmp_path,
        monkeypatch,
        'if [ "$1" = "--version" ]; then printf "tar (GNU tar) 1.35 \\377\\n"; fi',
    )
    assert "--wildcards" in enst.unpack_command(tmp_path / "a.tar.zst", tmp_path)
    (tmp_path / "bin" / "tar").write_text('#!/bin/sh\nprintf "bsdtar 3.7.4\\n"\n', encoding="utf-8")
    assert "--wildcards" not in enst.unpack_command(tmp_path / "a.tar.zst", tmp_path)


def test_annotations_are_read_as_utf8_whatever_the_locale(tmp_path):
    """A C locale reads ASCII by default; the label error must still show the real label."""
    ann = tmp_path / "a.txt"
    ann.write_text("0.5 b\u00e4ss\n", encoding="utf-8")
    code = (
        "import sys, pathlib\n"
        "from stickler.datasets import enst\n"
        "try:\n"
        "    enst.read_annotation(pathlib.Path(sys.argv[1]))\n"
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
    assert "unknown ENST label" in out and "b\\xe4ss" in out
