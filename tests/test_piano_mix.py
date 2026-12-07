"""The songs without a piano: the own songs the mixes are built on."""

import pytest

from stickler import api
from stickler.datasets import own, piano_mix


@pytest.fixture
def data(tmp_path, monkeypatch):
    """The three recordings in data/own/, under the names the repository's song files give."""
    (tmp_path / "music").mkdir()
    monkeypatch.setenv(own.MUSIC_DIR_ENV, str(tmp_path / "music"))
    for song in own.songs(api.REFERENCES_DIR, tmp_path):
        if song.id in piano_mix.BANDS:
            song.dir.mkdir(parents=True)
            (song.dir / song.audio.name).write_bytes(b"audio")
    return tmp_path


def test_the_three_songs_have_no_reference_notes(data):
    tracks = api.load_piano_tracks("no_piano", data)["no_piano"]
    assert [t.id for t in tracks] == ["everlong", "highway_to_hell", "back_in_black"]
    assert all(t.mix.is_file() and t.piano is None and not len(t.reference()) for t in tracks)


def test_a_missing_recording_is_named_and_no_part_of_the_set_is_scored(data, caplog):
    gone = next((data / "own" / "everlong").iterdir())
    gone.unlink()
    with pytest.raises(ValueError, match="no_piano missing: .*references/own"):
        api.load_piano_tracks("no_piano", data)
    assert f"recordings missing: {gone.name}" in caplog.text


def test_the_config_runs_the_app_s_pipeline_only():
    cfg = api.load_benchmark_config(api.PROJECT_ROOT / "config" / "piano_none.yaml")
    assert (cfg.instrument, cfg.datasets) == ("piano", ["no_piano"])
    assert (cfg.separators, cfg.transcribers) == (["roformer_piano"], ["transkun"])


def test_there_is_nothing_to_fetch_for_own_recordings(tmp_path):
    with pytest.raises(ValueError, match="no_piano is made of own recordings"):
        api.fetch_dataset("no_piano", tmp_path)
