"""RWC's songs with a live piano: the piano's track out of the song's MIDI, the archive's fetch."""

import hashlib
import zipfile

import mido
import pytest

from stickler import api
from stickler.datasets import rwc_piano as rwc
from stickler.datasets.piano import AS_IS
from stickler.piano_score import read_midi


def part(channel, program, *pitches):
    track = mido.MidiTrack([mido.Message("program_change", channel=channel, program=program)])
    for pitch in pitches:
        track.append(mido.Message("note_on", channel=channel, note=pitch, velocity=80, time=480))
        track.append(mido.Message("note_off", channel=channel, note=pitch, time=480))
    return track


def song(path, *parts):
    """A song at 60 bpm, so a beat is a second; the tempo stands in the first track."""
    tempo = mido.MidiTrack([mido.MetaMessage("set_tempo", tempo=1_000_000)])
    midi = mido.MidiFile(type=1, ticks_per_beat=480)
    midi.tracks.extend([tempo, *parts])
    path.parent.mkdir(parents=True, exist_ok=True)
    midi.save(path)
    return path


BASS, DRUMS = part(1, 33, 30, 31), part(9, 0, 36, 38)


def test_the_piano_is_found_by_its_program_and_keeps_its_times(tmp_path):
    midi = song(tmp_path / "s.mid", BASS, part(0, 1, 60, 64), DRUMS)
    assert rwc.piano_only(midi, tmp_path / "out" / "p.mid")
    notes = read_midi(tmp_path / "out" / "p.mid")
    assert notes.pitches.tolist() == [60, 64]
    assert notes.intervals.tolist() == [[1.0, 2.0], [3.0, 4.0]]


def test_an_electric_piano_and_a_drum_kit_are_no_piano(tmp_path):
    midi = song(tmp_path / "s.mid", BASS, part(0, 4, 60), DRUMS)
    assert not rwc.piano_only(midi, tmp_path / "p.mid")
    assert not (tmp_path / "p.mid").exists()


def test_the_songs_are_the_spec_s():
    groups = {song: group for song, (group, _) in rwc.SONGS.items()}
    assert [s for s, g in groups.items() if g == rwc.WITH_DRUMS] == [
        "RWC_P051",
        "RWC_P066",
        "RWC_P070",
    ]
    assert len(groups) == 8


@pytest.fixture
def source(tmp_path, monkeypatch):
    """Two songs, the second without a piano, and an archive with a third besides."""
    root = tmp_path / "source"
    song(root / "A.mid", part(0, 0, 60), DRUMS)
    song(root / "B.mid", BASS)
    with zipfile.ZipFile(root / "RWC-P.zip", "w") as z:
        for name in "ABC":
            z.writestr(f"RWC-P/{name}.wav", name * 9)
    digest = {n: hashlib.sha256((root / f"{n}.mid").read_bytes()).hexdigest() for n in "AB"}
    groups = {"A": rwc.WITH_DRUMS, "B": rwc.WITHOUT_DRUMS}
    monkeypatch.setattr(rwc, "SONGS", {n: (groups[n], digest[n]) for n in "AB"})
    md5 = hashlib.md5((root / "RWC-P.zip").read_bytes()).hexdigest()
    monkeypatch.setattr(rwc, "ARCHIVE_MD5", md5)
    return (root / "RWC-P.zip").as_uri(), root.as_uri()


def test_fetch_keeps_the_songs_and_names_the_one_without_a_piano(source, tmp_path, caplog):
    target = tmp_path / "rwc"
    assert rwc.fetch(target, *source) == 1
    assert "B left out: its MIDI has no track of a piano" in caplog.text
    (track,) = rwc.tracks(target)
    assert (track.id, track.group, track.alignment) == ("A", "with_drums", AS_IS)
    assert (track.mix.read_text(), track.piano) == ("A" * 9, None)
    assert track.reference().pitches.tolist() == [60]
    assert sorted(p.name for p in target.rglob("*") if p.is_file()) == [
        *("A.mid", "A.mid", "A.wav", "B.mid", "B.wav")  # no archive, no third song
    ]


def test_a_second_fetch_needs_no_archive(source, tmp_path):
    rwc.fetch(tmp_path / "rwc", *source)
    assert rwc.fetch(tmp_path / "rwc", "file:///gone.zip", "file:///gone") == 1


def test_a_damaged_archive_is_refused(source, tmp_path, monkeypatch):
    monkeypatch.setattr(rwc, "ARCHIVE_MD5", "00")
    with pytest.raises(RuntimeError, match="RWC-P.zip: download damaged"):
        rwc.fetch(tmp_path / "rwc", *source)
    assert rwc.tracks(tmp_path / "rwc") == []


def test_the_config_scores_agreement_at_two_tolerances_without_stems(monkeypatch, tmp_path):
    cfg = api.load_benchmark_config(api.PROJECT_ROOT / "config" / "piano_rwc.yaml")
    assert (cfg.instrument, cfg.datasets) == ("piano", ["rwc_piano"])
    assert (cfg.separators, cfg.schemes) == (["none", "roformer_piano"], ["onset", "onset100"])
    with pytest.raises(ValueError, match="run `stickler fetch rwc_piano` first"):
        api.load_piano_tracks("rwc_piano", tmp_path)
    monkeypatch.setattr(rwc, "fetch", lambda target: len(target.name))
    assert api.fetch_dataset("rwc_piano", tmp_path) == len("rwc_piano")
