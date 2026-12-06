"""Tests for the own-songs dataset (references/own/*.yaml + data/own/<song>/)."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from stickler.datasets import own

# The stand-ins below are shell scripts; Windows starts only an .exe or .cmd by such a name.
shell_stand_in = pytest.mark.skipif(sys.platform == "win32", reason="shell-script stand-in")


@pytest.fixture
def layout(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))  # Windows' Path.home()
    refs, data = tmp_path / "references", tmp_path / "data"
    refs.mkdir()
    (tmp_path / "home" / "Musik").mkdir(parents=True)
    (tmp_path / "home" / "Musik" / "a.mp3").write_bytes(b"x")
    (refs / "song_a.yaml").write_text(
        'title: "A"\naudio: "~/Musik/a.mp3"\nexclude: [[10, 20]]\n', encoding="utf-8"
    )
    (refs / "song_b.yaml").write_text('title: "B"\naudio: "/fehlt.mp3"\n', encoding="utf-8")
    return refs, data, tmp_path / "home"


def test_songs_are_read_with_expanded_paths(layout):
    refs, data, home = layout
    songs = {s.id: s for s in own.songs(refs, data)}
    assert songs["song_a"].audio == home / "Musik" / "a.mp3"
    assert songs["song_a"].score == data / "own" / "song_a" / "score.mid"
    assert songs["song_a"].exclude == ((10.0, 20.0),)
    assert songs["song_b"].exclude == ()


def test_only_passed_alignments_become_tracks(layout):
    refs, data, home = layout
    a, b = sorted(own.songs(refs, data), key=lambda s: s.id)
    own.save_alignment(
        a,
        notes=[(1.0, 36), (2.0, 38)],
        excluded=[(10.0, 20.0)],
        quality={"coverage": 0.99},
        reasons=[],
        shift=0.01,
    )
    own.save_alignment(
        b, notes=[(1.0, 36)], excluded=[], quality={}, reasons=["too poor"], shift=0.0
    )
    tracks = own.tracks(refs, data)
    assert [t.id for t in tracks] == ["song_a"]
    t = tracks[0]
    assert t.reference_notes() == [(1.0, 36), (2.0, 38)]
    assert t.excluded == ((10.0, 20.0),)
    assert t.mix == home / "Musik" / "a.mp3" and t.drums is None


def test_alignment_file_is_readable_json(layout):
    refs, data, _ = layout
    song = own.songs(refs, data)[0]
    path = own.save_alignment(
        song, notes=[], excluded=[(5.0, float("inf"))], quality={}, reasons=[], shift=0.0
    )
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["excluded"] == [[5.0, None]] and saved["passed"] is True
    assert own.load_alignment(song)["excluded"] == [(5.0, float("inf"))]


def test_approval_by_ear_overrides_failed_checks(layout):
    refs, data, _ = layout
    (refs / "song_c.yaml").write_text(
        'title: "C"\naudio: "/c.mp3"\napproved_by_ear: "bass bleed fools the check"\n',
        encoding="utf-8",
    )
    song = next(s for s in own.songs(refs, data) if s.id == "song_c")
    assert song.approved_by_ear == "bass bleed fools the check"
    own.save_alignment(
        song,
        notes=[(1.0, 36)],
        excluded=[],
        quality={},
        reasons=["explained"],
        shift=0.0,
        approved_by_ear=song.approved_by_ear,
    )
    saved = own.load_alignment(song)
    assert saved["passed"] is True and saved["reasons"] == ["explained"]
    assert saved["approved_by_ear"] == "bass bleed fools the check"
    assert "song_c" in [t.id for t in own.tracks(refs, data)]


@pytest.fixture
def library(tmp_path, monkeypatch):
    """A music folder with playlists, plus a song folder in data/own/."""
    music = tmp_path / "music"
    (music / "Playlist X" / "Band").mkdir(parents=True)
    (music / "Playlist X" / "Band" / "Band - Song.flac").write_bytes(b"x")
    (music / "Other").mkdir()
    (music / "Other" / "Twice.mp3").write_bytes(b"1")
    (music / "Playlist X" / "Twice.mp3").write_bytes(b"2")
    monkeypatch.setenv(own.MUSIC_DIR_ENV, str(music))
    refs, data = tmp_path / "references", tmp_path / "data"
    refs.mkdir()
    (data / "own" / "local").mkdir(parents=True)
    (data / "own" / "local" / "Local - Song.flac").write_bytes(b"y")
    return refs, data, music


def _song(refs, data, sid, audio):
    (refs / f"{sid}.yaml").write_text(
        f'title: "{sid}"\naudio: "{Path(audio).as_posix()}"\n', encoding="utf-8"
    )
    return {s.id: s for s in own.songs(refs, data)}[sid]


def test_a_bare_file_name_is_found_in_the_music_folder(library):
    refs, data, music = library
    song = _song(refs, data, "band", "Band - Song.flac")
    assert song.audio == music / "Playlist X" / "Band" / "Band - Song.flac"


def test_the_song_folder_is_searched_first(library):
    refs, data, _ = library
    song = _song(refs, data, "local", "Local - Song.flac")
    assert song.audio == data / "own" / "local" / "Local - Song.flac"


def test_an_ambiguous_name_takes_the_first_path_in_sorted_order(library):
    refs, data, music = library
    assert _song(refs, data, "twice", "Twice.mp3").audio == music / "Other" / "Twice.mp3"


def test_a_missing_recording_points_into_the_song_folder(library):
    refs, data, _ = library
    song = _song(refs, data, "gone", "Gone.flac")
    assert song.audio == data / "own" / "gone" / "Gone.flac" and not song.audio.exists()


def test_music_folder_defaults(monkeypatch, tmp_path):
    monkeypatch.delenv(own.MUSIC_DIR_ENV, raising=False)
    monkeypatch.setattr(own, "_xdg_music", lambda: tmp_path / "Musik")
    assert own.music_dir() == tmp_path / "Musik"
    monkeypatch.setattr(own, "_xdg_music", lambda: None)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))  # Windows' Path.home()
    assert own.music_dir() == tmp_path / "Music"


def test_a_path_is_used_as_given_and_never_searched(library):
    refs, data, music = library
    assert _song(refs, data, "abs", "/elsewhere/x.flac").audio == Path("/elsewhere/x.flac")
    assert _song(refs, data, "rel", "sub/Twice.mp3").audio == Path("sub/Twice.mp3")


def test_a_lone_tilde_is_the_home_folder(library, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "h"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "h"))
    refs, data, _ = library
    assert _song(refs, data, "home", "~").audio == tmp_path / "h"


def test_only_an_ambiguous_name_is_reported(library, caplog):
    refs, data, music = library
    with caplog.at_level("WARNING", logger=own.log.name):
        _song(refs, data, "band", "Band - Song.flac")
        assert not caplog.records
        _song(refs, data, "twice", "Twice.mp3")
    (record,) = caplog.records
    assert record.args == ("Twice.mp3", 2, music, music / "Other" / "Twice.mp3")


def test_title_defaults_to_the_id_and_is_text(layout):
    refs, data, _ = layout
    (refs / "song_d.yaml").write_text("audio: /d.mp3\n", encoding="utf-8")
    (refs / "song_e.yaml").write_text("title: 1984\naudio: /e.mp3\n", encoding="utf-8")
    songs = {s.id: s for s in own.songs(refs, data)}
    assert songs["song_d"].title == "song_d"
    assert songs["song_e"].title == "1984"
    assert songs["song_a"].title == "A"


def test_the_alignment_file_has_a_fixed_layout(layout):
    """Keys and the one-space indent are the format other tools read."""
    refs, data, _ = layout
    song = own.songs(refs, data)[0]
    path = own.save_alignment(
        song,
        notes=[(1.23456, 36)],
        excluded=[(1.0, 2.0)],
        quality={"coverage": 0.5},
        reasons=["müde"],
        shift=0.25,
    )
    text = path.read_text(encoding="utf-8")
    assert json.loads(text) == {
        "song": "song_a",
        "audio": str(song.audio),
        "passed": False,
        "reasons": ["müde"],
        "approved_by_ear": None,
        "quality": {"coverage": 0.5},
        "shift": 0.25,
        "excluded": [[1.0, 2.0]],
        "notes": [[1.2346, 36]],
    }
    assert text.startswith('{\n "song": "song_a",\n')
    assert '"müde"' in text  # not escaped as ü


def _fake_xdg(tmp_path, monkeypatch, body):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    script = bin_dir / "xdg-user-dir"
    script.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    script.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir))


@shell_stand_in
def test_the_xdg_music_folder_is_asked_for_by_name(tmp_path, monkeypatch):
    _fake_xdg(tmp_path, monkeypatch, 'if [ "$1" = MUSIC ]; then printf "/srv/Musik\\377\\n"; fi')
    assert own._xdg_music() == Path("/srv/Musik�")


@shell_stand_in
def test_an_empty_or_home_answer_from_xdg_means_no_music_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    _fake_xdg(tmp_path, monkeypatch, "echo")
    assert own._xdg_music() is None
    _fake_xdg(tmp_path, monkeypatch, f'echo "{tmp_path / "home"}"')
    assert own._xdg_music() is None


def test_without_xdg_user_dir_there_is_no_music_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    assert own._xdg_music() is None


def test_references_and_alignments_are_utf8_whatever_the_locale(tmp_path):
    """A C locale defaults to ASCII; titles and reasons with umlauts must survive."""
    code = (
        "import sys, pathlib\n"
        "from stickler.datasets import own\n"
        "root = pathlib.Path(sys.argv[1])\n"
        "(root / 'r').mkdir()\n"
        "(root / 'r' / 's.yaml').write_text('title: \"M\\u00fcde\"\\naudio: /s.mp3\\n',"
        " encoding='utf-8')\n"
        "song = own.songs(root / 'r', root / 'd')[0]\n"
        "own.save_alignment(song, notes=[], excluded=[], quality={}, reasons=['\\u00e4'],"
        " shift=0.0)\n"
        "print(ascii(own.load_alignment(song)['reasons']), ascii(song.title))\n"
    )
    env = {**os.environ, "LC_ALL": "C", "PYTHONCOERCECLOCALE": "0", "PYTHONUTF8": "0"}
    out = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout
    assert out.strip() == "['\\xe4'] 'M\\xfcde'"
    saved = (tmp_path / "d" / "own" / "s" / "aligned.json").read_bytes()
    assert "ä".encode() in saved
