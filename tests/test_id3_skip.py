"""One timeline whatever ffmpeg is installed (SPEC.md, module `same-audio`): every decode of a
song starts behind its ID3v2 tag, so no ffmpeg acts on an MP3's "iTunSMPB" tag (9.1 does, 9.0
does not), and the tag is still read for titles and covers."""

import struct
import subprocess

import numpy as np
import pytest

from stickler import audio
from stickler_app import playback

FRAMES = 20
SAMPLES = FRAMES * 1152  # 23,040
FRAME = b"\xff\xfb\x90\x00" + bytes(413)  # MPEG-1 layer III, 128 kbit/s, 44.1 kHz, stereo: silent


def syncsafe(n: int) -> bytes:
    return bytes((n >> shift) & 0x7F for shift in (21, 14, 7, 0))


def tag(version: int = 3, body: bytes = b"", *, flags: int = 0, padding: int = 0) -> bytes:
    """An ID3v2 tag of the frames `body`, then `padding` zeros (flag 0x10: a 2.4 footer)."""
    inner = body + bytes(padding)
    footer = b"3DI" + bytes([version, 0, flags]) + syncsafe(len(inner)) if flags & 0x10 else b""
    return b"ID3" + bytes([version, 0, flags]) + syncsafe(len(inner)) + inner + footer


def smpb(
    version: int = 3, priming: int = 528, remainder: int = 1000, samples: int = 21512
) -> bytes:
    """The TXXX frame of Apple's "iTunSMPB" (ID3v2.2 names it TXX)."""
    value = f" 00000000 {priming:08X} {remainder:08X} {samples:016X}".encode()
    data = b"\x00iTunSMPB\x00" + value + b"\x00"
    if version == 2:
        return b"TXX" + len(data).to_bytes(3, "big") + data
    size = syncsafe(len(data)) if version == 4 else struct.pack(">I", len(data))
    return b"TXXX" + size + b"\x00\x00" + data


def xing_frame(frames: int, delay: int, padding: int) -> bytes:
    """The first frame of an encoder's file: an "Info" header (frame count, table of contents,
    quality) and the LAME tag with the encoder delay and padding, built without an encoder."""
    header = b"Info" + struct.pack(">II", 0x1 | 0x4 | 0x8, frames) + bytes(100) + bytes(4)
    lame = (
        b"LAME3.100"
        + bytes(1 + 1 + 4 + 2 + 2 + 1 + 1)
        + ((delay << 12) | padding).to_bytes(3, "big")
    )
    return (FRAME[:36] + header + lame).ljust(len(FRAME), b"\x00")


def mp3(*, tags: bytes = b"", info: bytes = b"") -> bytes:
    return tags + info + FRAME * FRAMES


def frames_of(flac_or_wav) -> int:
    return len(audio.load(flac_or_wav, 44100, 2))


@pytest.fixture
def silent(tmp_path):
    """The silent MP3 of 20 frames with an iTunSMPB tag (priming 528, remainder 1000): ffmpeg
    9.1 decodes 21,512 samples of it, 9.0 and 8.0 all 23,040."""
    path = tmp_path / "silent.mp3"
    path.write_bytes(mp3(tags=tag(3, smpb())))
    return path


def test_a_tagged_mp3_decodes_to_every_frame_in_every_call_that_decodes_a_song(tmp_path, silent):
    flac = audio.readable(silent, tmp_path / "cache")
    assert frames_of(flac) == SAMPLES
    assert len(audio.load(silent, 44100, 2)) == SAMPLES
    assert len(audio.load_mono(silent, 44100)) == SAMPLES
    played = playback.playable(silent, tmp_path / "playable" / "s.v2.flac")
    assert frames_of(played) == SAMPLES


def test_an_encoders_header_keeps_its_cut_with_or_without_the_tag(tmp_path):
    """The LAME header is in the first frame, behind the tag: its delay (576 + 529 decoder
    samples) and padding (1000) are cut as before, and the iTunSMPB tag does not add to them."""
    info = xing_frame(FRAMES, delay=576, padding=1000)
    plain = tmp_path / "plain.mp3"
    plain.write_bytes(mp3(info=info))
    tagged = tmp_path / "tagged.mp3"
    tagged.write_bytes(mp3(tags=tag(3, smpb()), info=info))
    expected = len(audio.load(plain, 44100, 2))
    assert expected < SAMPLES  # the header's cut is made
    assert len(audio.load(tagged, 44100, 2)) == expected
    assert frames_of(audio.readable(tagged, tmp_path / "cache")) == expected


@pytest.mark.parametrize("version", [2, 3, 4])
def test_every_id3v2_version_is_skipped(tmp_path, version):
    path = tmp_path / f"v{version}.mp3"
    path.write_bytes(mp3(tags=tag(version, smpb(version), padding=300)))
    assert audio.skip_id3(path) == [
        "-skip_initial_bytes",
        str(len(tag(version, smpb(version), padding=300))),
    ]
    assert len(audio.load(path, 44100, 2)) == SAMPLES


def test_a_footer_and_several_tags_in_a_row_are_skipped_together(tmp_path):
    first = tag(4, smpb(4), flags=0x10)  # ID3v2.4 with a footer
    second = tag(3, smpb(3, priming=1105), padding=50)
    path = tmp_path / "two.mp3"
    path.write_bytes(mp3(tags=first + second))
    assert audio.skip_id3(path) == ["-skip_initial_bytes", str(len(first) + len(second))]
    assert len(audio.load(path, 44100, 2)) == SAMPLES


def test_a_missing_file_adds_no_argument_and_ffmpeg_says_so(tmp_path):
    assert audio.skip_id3(tmp_path / "gone.mp3") == []
    with pytest.raises(RuntimeError, match="gone.mp3"):
        audio.load(tmp_path / "gone.mp3", 44100, 2)


def test_no_tag_adds_no_argument(tmp_path):
    path = tmp_path / "plain.mp3"
    path.write_bytes(mp3())
    assert audio.skip_id3(path) == []
    empty = tmp_path / "empty.mp3"
    empty.write_bytes(b"")
    assert audio.skip_id3(empty) == []


@pytest.mark.parametrize(
    "head",
    [
        b"ID3",  # shorter than a header
        b"ID3\x03\x00\x00",  # a header cut short
        b"ID3\x03\x00\x00\x00\x00\x7f\x7f",  # the size is far beyond the file
        b"ID3\x03\x00\x00\x80\x00\x00\x10",  # not a syncsafe size
        b"ID3\x05\x00\x00\x00\x00\x00\x10",  # a version that does not exist
        b"ID3\x03\xff\x00\x00\x00\x00\x10",  # nonsense revision
        b"id3\x03\x00\x00\x00\x00\x00\x10",  # not the magic
    ],
)
def test_a_damaged_or_nonsensical_tag_is_left_to_ffmpeg(tmp_path, head):
    path = tmp_path / "odd.mp3"
    path.write_bytes(head + FRAME * 3)
    assert audio.skip_id3(path) == []


def test_a_second_tag_that_runs_past_the_end_leaves_the_first_skipped(tmp_path):
    first = tag(3, smpb(), padding=20)
    path = tmp_path / "cut.mp3"
    path.write_bytes(first + b"ID3\x03\x00\x00\x00\x00\x7f\x7f" + FRAME)
    assert audio.skip_id3(path) == ["-skip_initial_bytes", str(len(first))]


def test_a_tag_with_nothing_behind_it_is_not_skipped(tmp_path):
    path = tmp_path / "only.mp3"
    path.write_bytes(tag(3, smpb(), padding=20))
    assert audio.skip_id3(path) == []


def _make(tmp_path, fmt: str, extra: list[str]) -> bytes:
    source = tmp_path / "source.wav"
    rate = 44100
    wave = (np.sin(np.arange(rate) * 2 * np.pi * 440 / rate) * 12000).astype("<i2")
    import wave as wave_module

    with wave_module.open(str(source), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(wave.tobytes())
    out = tmp_path / f"tone.{fmt}"
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(source), *extra, str(out)], check=True)
    return out.read_bytes()


@pytest.mark.parametrize(
    ("fmt", "extra"),
    [("aac", ["-f", "adts"]), ("flac", []), ("wav", []), ("aiff", [])],
)
def test_a_tag_in_front_of_another_format_changes_no_sample(tmp_path, fmt, extra):
    """ffmpeg reads these through the tag itself; skipping it must give the same samples."""
    body = _make(tmp_path, fmt, extra)
    bare = tmp_path / f"bare.{fmt}"
    bare.write_bytes(body)
    tagged = tmp_path / f"tagged.{fmt}"
    tagged.write_bytes(tag(3, smpb(), padding=100) + body)
    assert audio.skip_id3(tagged) != []
    want = audio.load(bare, 44100, 1)
    assert len(want) > 40000
    assert np.array_equal(audio.load(tagged, 44100, 1), want)


def test_an_m4a_and_a_file_that_is_no_audio_get_no_argument(tmp_path):
    m4a = tmp_path / "song.m4a"
    m4a.write_bytes(b"\x00\x00\x00\x18ftypM4A " + bytes(64))
    junk = tmp_path / "junk.mp3"
    junk.write_bytes(b"not audio at all")
    assert audio.skip_id3(m4a) == [] and audio.skip_id3(junk) == []


def test_titles_artists_and_covers_are_still_read_from_the_tag(tmp_path):
    title = b"TIT2" + struct.pack(">I", 6) + b"\x00\x00" + b"\x00Hello"
    artist = b"TPE1" + struct.pack(">I", 6) + b"\x00\x00" + b"\x00Alice"
    path = tmp_path / "tagged.mp3"
    path.write_bytes(mp3(tags=tag(3, title + artist + smpb(), padding=50)))
    assert audio.tags(path) == {"title": "Hello", "artist": "Alice"}
