"""Every app plays an MP3 from Stickler's decoded copy (SPEC.md, module `same-audio`, decision 5):
what an MP3 is, and the file the core gives a player."""

import hashlib
import subprocess

import pytest
from test_id3_skip import FRAME, SAMPLES, frames_of, mp3, smpb, tag

from stickler import audio
from stickler_app import paths, playback


@pytest.mark.parametrize(
    "content",
    [
        mp3(),
        mp3(tags=tag(3, smpb())),
        mp3(tags=tag(4, smpb(4), padding=64)),
        mp3(tags=tag(2, smpb(2))),
        FRAME,
    ],
    ids=["frames", "id3v2.3", "id3v2.4", "id3v2.2", "one frame"],
)
@pytest.mark.parametrize("name", ["a.mp3", "a.MP3", "a.m4a", "a.bin"])
def test_an_mp3_is_told_by_its_content_not_its_name(tmp_path, name, content):
    song = tmp_path / name
    song.write_bytes(content)
    assert audio.is_mp3(song)


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("a.aac", b"\xff\xf1\x50\x80" + bytes(100)),  # ADTS: layer bits 00
        ("a.m4a", bytes(4) + b"ftypM4A " + bytes(100)),
        ("a.flac", b"fLaC" + bytes(100)),
        ("a.wav", b"RIFF" + bytes(4) + b"WAVEfmt " + bytes(100)),
        ("a.ogg", b"OggS" + bytes(100)),
        ("a.flac", b""),
        ("a.mp3.flac", b"\xff\xfb\xf0\x00"),  # a bitrate no MP3 has
        ("a.flac", b"\xff\xfb\x9c\x00"),  # a sample rate no MP3 has
        ("a.flac", b"\xff\xeb\x90\x00"),  # the MPEG version 01 is reserved
    ],
)
def test_other_formats_are_not_an_mp3(tmp_path, name, content):
    song = tmp_path / name
    song.write_bytes(content)
    assert not audio.is_mp3(song)


def test_a_file_that_cannot_be_read_is_an_mp3_by_its_suffix_only(tmp_path):
    assert audio.is_mp3(tmp_path / "gone.mp3")
    assert not audio.is_mp3(tmp_path / "gone.flac")


def test_a_damaged_mp3_with_its_suffix_still_gets_its_copy_or_its_notice(tmp_path):
    song = tmp_path / "broken.mp3"
    song.write_bytes(b"garbage" * 20)
    assert audio.is_mp3(song)


def test_only_an_mp3_plays_a_copy(tmp_path):
    song = tmp_path / "a.mp3"
    song.write_bytes(mp3())
    assert playback.plays_a_copy(song)
    other = tmp_path / "a.flac"
    other.write_bytes(b"fLaC" + bytes(40))
    assert not playback.plays_a_copy(other)


def test_another_format_is_played_from_its_own_file_without_ffmpeg(monkeypatch, tmp_path):
    def never(*_args, **_kwargs):
        raise AssertionError("no copy for a format the players read")

    monkeypatch.setattr(playback, "playable", never)
    song = tmp_path / "a.flac"
    song.write_bytes(b"fLaC" + bytes(40))
    assert playback.sound_file(song, {"XDG_CACHE_HOME": str(tmp_path / "cache")}) == song


def test_an_mp3_is_played_from_its_decoded_copy_made_once(tmp_path):
    env = {"XDG_CACHE_HOME": str(tmp_path / "cache")}
    song = tmp_path / "Song.mp3"
    song.write_bytes(mp3(tags=tag(3, smpb())))
    copy = playback.sound_file(song, env)
    digest = hashlib.sha1(song.read_bytes()).hexdigest()
    assert copy == paths.playable_path(song, env) and copy != song
    assert copy.name == f"{digest}{audio.COPY_SUFFIX}"
    assert frames_of(copy) == SAMPLES  # our decode: the timeline the notes are laid on
    made = copy.stat().st_mtime_ns
    assert playback.sound_file(song, env) == copy and copy.stat().st_mtime_ns == made


def test_an_mp3_that_cannot_be_decoded_leaves_nothing_and_is_not_played_from_the_mp3(tmp_path):
    env = {"XDG_CACHE_HOME": str(tmp_path / "cache")}
    song = tmp_path / "broken.mp3"
    song.write_bytes(b"garbage" * 20)
    with pytest.raises(RuntimeError, match="broken.mp3"):
        playback.sound_file(song, env)
    folder = paths.playable_path(song, env).parent
    assert not folder.exists() or not list(folder.glob("*"))


@pytest.mark.parametrize(
    "copy_of",
    [
        lambda song, folder: playback.playable(song, folder / f"s{audio.COPY_SUFFIX}"),
        audio.readable,
    ],
    ids=["playable", "readable"],
)
def test_the_copy_of_an_mp3_with_an_encoders_header_has_blocks_of_4096(tmp_path, copy_of):
    """ffmpeg 9 takes the FLAC block size from the first decoded frame, which the encoder's delay
    cuts to 47 samples, and Windows takes about 25 s to start a 3-minute song of such blocks."""
    song = tmp_path / "song.mp3"
    sine = ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=1"]
    subprocess.run(["ffmpeg", "-v", "error", *sine, "-c:a", "libmp3lame", str(song)], check=True)
    plain = tmp_path / "plain.flac"  # the same decode, the block size left to ffmpeg
    decode = ["ffmpeg", "-v", "error", "-i", str(song), "-map", "0:a:0", "-c:a", "flac"]
    subprocess.run([*decode, str(plain)], check=True)

    info = copy_of(song, tmp_path / "copies").read_bytes()[:42]  # "fLaC" and STREAMINFO

    assert [int.from_bytes(info[i : i + 2], "big") for i in (8, 10)] == [4096, 4096]
    assert info[26:42] == plain.read_bytes()[26:42]  # the MD5 of the samples: the same


def test_a_copy_that_cannot_be_written_is_a_runtime_error_too(monkeypatch, tmp_path):
    def full_disk(song, dest):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(playback, "playable", full_disk)
    song = tmp_path / "Song.mp3"
    song.write_bytes(mp3())
    with pytest.raises(RuntimeError, match="Song.mp3"):
        playback.sound_file(song, {"XDG_CACHE_HOME": str(tmp_path / "cache")})
