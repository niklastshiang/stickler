"""Slakh's piano songs: the choice by what sounds, the pinned list, the checked download."""

import hashlib

import mido
import numpy as np
import pytest

from stickler import api, audio
from stickler.datasets import download as download_mod
from stickler.datasets import slakh_piano as slakh
from stickler.datasets.piano import PER_SET


def metadata(*pianos, rendered=True):
    """A song with a bass and these piano plugins."""
    stems = {"S00": {"inst_class": "Bass", "audio_rendered": True, "plugin_name": "bass.nkm"}}
    for i, plugin in enumerate(pianos, start=1):
        stems[f"S{i:02d}"] = {
            "inst_class": "Piano",
            "audio_rendered": rendered,
            "plugin_name": f"{plugin}.nkm",
        }
    return {"stems": stems}


# --- the choice ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("pianos", "group"),
    [
        (["concert_grand"], "acoustic"),
        (["upright_piano", "ragtime_piano"], "acoustic"),
        (["wurly_ep", "scarbee_mark_I"], "electric"),
        (["grand_piano", "wurly_ep"], None),
        (["scarbee_clavinet_full"], None),
        (["wurly_ep", "scarbee_clavinet_full"], None),
        (["grand_piano", "harpsichord"], None),
        ([], None),
    ],
)
def test_the_plugin_says_what_sounds(pianos, group):
    assert slakh.group(metadata(*pianos)) == group


def test_a_stem_that_was_not_rendered_is_no_piano_of_the_song():
    song = metadata("grand_piano", rendered=False)
    assert (slakh.piano_stems(song), slakh.group(song)) == ([], None)


def test_the_first_songs_with_enough_notes_are_chosen(monkeypatch):
    monkeypatch.setattr(slakh, "WANTED", {"acoustic": 2, "electric": 1})
    songs = {
        "T5": metadata("grand_piano"),  # the two acoustic places are taken
        "T1": metadata("grand_piano"),
        "T2": metadata("the_grandeur"),
        "T3": metadata("wurly_ep", "wurly_ep"),
        "T4": metadata("concert_grand"),
        "T6": metadata("wurly_ep"),
    }
    counts = {"T1": 200, "T2": 199, "T3": 900, "T4": 1000}
    asked = []

    def notes(song, stems):
        asked.append((song, stems))
        return counts[song]

    chosen = slakh.choose(songs.items(), notes)
    assert list(chosen.items()) == [("T1", "acoustic"), ("T3", "electric"), ("T4", "acoustic")]
    assert asked[2] == ("T3", ["S01", "S02"])
    assert slakh.choose(reversed(songs.items()), notes) == chosen


def test_the_list_in_the_repository_is_the_spec_s():
    songs = slakh.songs()
    groups = [s.group for s in songs]
    assert (groups.count("acoustic"), groups.count("electric")) == (20, 10)
    assert [s.id for s in songs] == sorted(s.id for s in songs)
    for song in songs:
        stems = song.stems()
        assert list(song.files) == [
            "mix.flac",
            *(f"stems/{s}.flac" for s in stems),
            *(f"MIDI/{s}.mid" for s in stems),
        ]
        assert stems and all(len(digest) == 64 for digest in song.files.values())


# --- the download --------------------------------------------------------------------------

RATE = 8000


def tone(path, frequency, level):
    t = np.arange(RATE) / RATE
    samples = (level * np.sin(2 * np.pi * frequency * t)).astype("<f4")
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(RATE), "-ac", "1", "-i", "-"]
    audio.media_tool([*cmd, str(path)], stdin=None, input=samples.tobytes(), check=True)


def note(path, pitch):
    midi = mido.MidiFile()
    midi.tracks.append(
        mido.MidiTrack(
            [
                mido.Message("note_on", note=pitch, velocity=80, time=0),
                mido.Message("note_off", note=pitch, time=480),
            ]
        )
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    midi.save(path)


@pytest.fixture
def source(tmp_path):
    """A folder in the copy's layout: T1 with one piano stem, T2 with two; and their list."""
    root, songs = tmp_path / "source", []
    for song, group, stems in (("T1", "acoustic", ["S01"]), ("T2", "electric", ["S03", "S04"])):
        tone(root / song / "mix.flac", 200, 0.5)
        for i, stem in enumerate(stems):
            tone(root / song / "stems" / f"{stem}.flac", 400, 0.2 + 0.1 * i)
            note(root / song / "MIDI" / f"{stem}.mid", 60 + i)
        names = [
            "mix.flac",
            *(f"stems/{s}.flac" for s in stems),
            *(f"MIDI/{s}.mid" for s in stems),
        ]
        files = {n: hashlib.sha256((root / song / n).read_bytes()).hexdigest() for n in names}
        songs.append(slakh.Song(song, group, files))
    return root, songs


def test_fetch_takes_the_songs_and_adds_several_pianos_up(source, tmp_path):
    root, songs = source
    target = tmp_path / "data" / "slakh_piano"
    assert slakh.fetch(target, root.as_uri(), songs) == 2
    one, two = slakh.tracks(target, songs)
    assert (one.id, one.group, one.alignment) == ("T1", "acoustic", PER_SET)
    assert one.piano == target / "T1" / "stems" / "S01.flac"
    assert (two.group, two.piano) == ("electric", target / "T2" / "piano.flac")
    assert two.reference().pitches.tolist() == [60, 61]
    assert np.abs(audio.load_mono(two.piano, RATE)).max() == pytest.approx(0.5, abs=0.01)


def test_a_second_fetch_downloads_nothing(source, tmp_path, monkeypatch):
    root, songs = source
    slakh.fetch(tmp_path / "d", root.as_uri(), songs)

    def refuse(*args, **kwargs):
        raise AssertionError("downloaded again")

    monkeypatch.setattr(download_mod.urllib.request, "urlopen", refuse)
    assert slakh.fetch(tmp_path / "d", root.as_uri(), songs) == 2


def test_a_file_with_another_checksum_is_refused_and_not_kept(source, tmp_path):
    root, songs = source
    (root / "T2" / "MIDI" / "S04.mid").write_bytes(b"changed")
    with pytest.raises(RuntimeError, match="S04.mid: download damaged: checksum"):
        slakh.fetch(tmp_path / "d", root.as_uri(), songs)
    assert not list((tmp_path / "d" / "T2" / "MIDI").glob("S04*"))
    assert slakh.tracks(tmp_path / "d", songs) == []  # one song of two is not the set


def test_a_failed_download_says_which_file(source, tmp_path, monkeypatch):
    root, songs = source
    monkeypatch.setattr(download_mod, "PAUSE", 0.0)
    (root / "T1" / "mix.flac").unlink()
    with pytest.raises(RuntimeError, match="mix.flac: download failed"):
        slakh.fetch(tmp_path / "d", root.as_uri(), songs)
    assert not list((tmp_path / "d").rglob("*.part"))


def test_stems_ffmpeg_cannot_read_are_named(source, tmp_path):
    root, songs = source
    broken = root / "T2" / "stems" / "S03.flac"
    broken.write_bytes(b"no audio")
    digest = hashlib.sha256(b"no audio").hexdigest()
    songs[1] = slakh.Song("T2", "electric", songs[1].files | {"stems/S03.flac": digest})
    with pytest.raises(RuntimeError, match="ffmpeg cannot add T2's stems"):
        slakh.fetch(tmp_path / "d", root.as_uri(), songs)


# --- in the benchmark ----------------------------------------------------------------------


def test_the_config_names_the_set_the_pipelines_and_the_schemes(tmp_path):
    cfg = api.load_benchmark_config(api.PROJECT_ROOT / "config" / "piano.yaml")
    assert (cfg.instrument, cfg.datasets) == ("piano", ["slakh_piano"])
    assert set(cfg.separators) == {"none", "oracle", "roformer_piano"}
    assert (cfg.transcribers, cfg.grid) == (["transkun"], ["roformer_piano+transkun"])
    assert cfg.schemes == ["onset", "offset", "offset_pedal"]
    with pytest.raises(ValueError, match="run `stickler fetch slakh_piano` first"):
        api.load_piano_tracks("slakh_piano", tmp_path)


def test_fetch_knows_the_dataset(monkeypatch, tmp_path):
    monkeypatch.setattr(slakh, "fetch", lambda target: len(target.name))
    assert api.fetch_dataset("slakh_piano", tmp_path) == len("slakh_piano")
    with pytest.raises(ValueError, match="available: mdb, enst, own, slakh_piano"):
        api.fetch_dataset("slakh", tmp_path)
