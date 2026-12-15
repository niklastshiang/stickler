"""Playback decisions without GStreamer (SPEC.md, module `playback`)."""

from pathlib import Path

import pytest

from stickler import api, audio
from stickler_app import paths, playback

# 6 song bars of 2 s; written bars 1 2 1 2 (a repeated phrase), then 3, then 4
BARS = [
    api.BarTime(0.0, 2.0, 1),
    api.BarTime(2.0, 4.0, 2),
    api.BarTime(4.0, 6.0, 1),
    api.BarTime(6.0, 8.0, 2),
    api.BarTime(8.0, 10.0, 3),
    api.BarTime(10.0, 12.0, 4),
]


@pytest.mark.parametrize(
    ("hear", "expected"),
    [("song", (0.8, 0.0)), ("hits", (0.0, 0.5)), ("both", (0.8, 0.5))],
)
def test_what_to_hear_mutes_one_source_or_none(hear, expected):
    assert playback.volumes(hear, song=0.8, hits=0.5) == expected


def test_a_bar_click_jumps_to_its_next_pass_then_back_to_the_first():
    assert playback.jump_target(BARS, 1, now=0.5) == 4.0  # the next pass of bar 1
    assert playback.jump_target(BARS, 1, now=5.0) == 0.0  # after its last pass: the first
    assert playback.jump_target(BARS, 3, now=0.0) == 8.0
    assert playback.jump_target(BARS, 3, now=9.0) == 8.0  # inside its only pass: its start
    assert playback.jump_target(BARS, 7, now=0.0) is None  # not in the song


def test_the_arrow_keys_go_one_song_bar_back_or_on():
    assert playback.step(BARS, now=5.0, by=1) == 6.0
    assert playback.step(BARS, now=5.0, by=-1) == 2.0
    assert playback.step(BARS, now=0.5, by=-1) == 0.0  # no bar before the first
    assert playback.step(BARS, now=11.0, by=1) == 10.0  # none after the last
    assert playback.step([], now=3.0, by=1) == 3.0


def test_the_bar_shows_the_time_and_the_song_bar():
    assert playback.clock(6.4) == "0:06"
    assert playback.clock(246.0) == "4:06"
    assert playback.clock(3725.0) == "1:02:05"
    assert playback.bar_label(BARS, 5.0) == "Bar 3 of 6"
    assert playback.bar_label(BARS, 99.0) == "Bar 6 of 6"
    assert playback.bar_label([], 1.0) == ""


def test_the_clicks_of_a_song_go_to_the_apps_cache(tmp_path):
    env = {"XDG_CACHE_HOME": str(tmp_path)}
    wav = paths.hits_path(Path("/music/a/Song.flac"), env)
    assert wav.parent == tmp_path / "stickler" / "hits" and wav.suffix == ".wav"
    assert wav.stem == paths.score_path(Path("/music/a/Song.flac"), env).stem


def test_every_song_bar_has_its_label():
    assert playback.labels(BARS) == [f"Bar {n} of 6" for n in range(1, 7)]
    assert playback.labels([]) == []


def test_a_playable_copy_goes_to_the_apps_cache_named_by_the_songs_content(tmp_path):
    env = {"XDG_CACHE_HOME": str(tmp_path / "cache")}
    song = tmp_path / "Song.ogg"
    song.write_bytes(b"first")
    copy = paths.playable_path(song, env)
    assert copy.parent == tmp_path / "cache" / "stickler" / "playable" and copy.suffix == ".flac"
    assert copy.name == f"{paths.song_digest(song)}{audio.COPY_SUFFIX}"
    song.write_bytes(b"another song at the same place")
    assert paths.playable_path(song, env) != copy  # not the old song's copy
    gone = tmp_path / "Gone.ogg"  # unreadable: named by its place, ffmpeg then says why
    assert (
        paths.playable_path(gone, env).name
        == f"{paths.score_path(gone, env).stem}{audio.COPY_SUFFIX}"
    )


def _tone(path: Path) -> None:
    import wave

    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x10" * 8000)


def test_a_song_is_decoded_to_flac_once(tmp_path):
    song, dest = tmp_path / "song.wav", tmp_path / "playable" / "song.v2.flac"
    _tone(song)
    assert playback.playable(song, dest) == dest
    assert dest.read_bytes()[:4] == b"fLaC"
    made = dest.stat().st_mtime_ns
    assert playback.playable(song, dest) == dest and dest.stat().st_mtime_ns == made
    assert not list(dest.parent.glob("*.part*"))


def test_a_playable_copy_made_before_the_recipe_is_deleted(tmp_path):
    song, folder = tmp_path / "song.wav", tmp_path / "playable"
    _tone(song)
    folder.mkdir()
    (folder / "abc.flac").write_bytes(b"cut by an ffmpeg 9.1")
    playback.playable(song, folder / f"abc{audio.COPY_SUFFIX}")
    assert [p.name for p in folder.iterdir()] == [f"abc{audio.COPY_SUFFIX}"]


def test_a_song_that_cannot_be_decoded_leaves_nothing(tmp_path):
    song, dest = tmp_path / "song.wav", tmp_path / "playable" / "song.v2.flac"
    song.write_bytes(b"not a sound")
    with pytest.raises(RuntimeError, match="song.wav"):
        playback.playable(song, dest)
    assert not dest.exists() and not list(dest.parent.glob("*"))
