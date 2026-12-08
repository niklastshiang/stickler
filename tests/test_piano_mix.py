"""The songs without a piano, and the mixes of a rendered piano under them."""

import mido
import numpy as np
import pytest

from stickler import api, audio
from stickler.datasets import own, piano_mix
from stickler.datasets.piano import PER_SONG

RATE = piano_mix.RATE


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


# --- the mixes -----------------------------------------------------------------------------


def tone(frequency, level, seconds):
    t = np.arange(round(seconds * RATE)) / RATE
    return np.stack([level * np.sin(2 * np.pi * frequency * t)] * 2, axis=1)


def part(signal, frequency):
    """The loudness (RMS) of one frequency in the signal's first channel."""
    t = np.arange(len(signal)) / RATE
    return abs(np.mean(signal[:, 0] * np.exp(-2j * np.pi * frequency * t))) * np.sqrt(2)


def rms(signal):
    return np.sqrt(np.mean(np.square(signal)))


@pytest.mark.parametrize("below", [5.0, 10.44, 16.0])
def test_the_piano_lies_as_far_below_the_whole_mix_as_asked(below):
    mixed = piano_mix.mix(tone(440, 0.01, 1), tone(100, 0.3, 1), below)
    assert 20 * np.log10(part(mixed, 440) / rms(mixed)) == pytest.approx(-below, abs=0.01)


def test_a_mix_that_would_clip_is_turned_down_as_a_whole():
    mixed = piano_mix.mix(tone(440, 0.5, 1), tone(100, 0.98, 1), 5.0)
    assert np.abs(mixed).max() == pytest.approx(0.98)
    assert 20 * np.log10(part(mixed, 440) / rms(mixed)) == pytest.approx(-5, abs=0.01)


def test_a_quiet_mix_keeps_the_band_as_it_is():
    mixed = piano_mix.mix(tone(440, 0.5, 1), tone(100, 0.1, 1), 16.0)
    assert part(mixed, 100) == pytest.approx(0.1 / np.sqrt(2), abs=1e-4)


@pytest.mark.parametrize("seconds", [0.5, 2])
def test_the_mix_is_as_long_as_the_piano(seconds):
    assert len(piano_mix.mix(tone(440, 0.1, 1), tone(100, 0.1, seconds), 5.0)) == RATE


def rendering(folder, name, pitch, mixed):
    """What data/piano-measure/input/ has of a rendering, and its mix of the measuring."""
    folder.mkdir(parents=True, exist_ok=True)
    wav = audio.write_wav(folder / f"{name}.wav", tone(440, 0.2, 1), RATE)
    mp3 = ["ffmpeg", "-v", "error", "-i", str(wav), str(folder / f"{name}.clean.mp3")]
    audio.media_tool(mp3, check=True)
    wav.unlink()
    midi = mido.MidiFile()
    on = mido.Message("note_on", note=pitch, velocity=80, time=0)
    midi.tracks.append(mido.MidiTrack([on, mido.Message("note_off", note=pitch, time=480)]))
    midi.save(folder / f"{name}.ref.mid")
    if mixed:
        (folder / f"{name}.mix.wav").write_bytes(b"as measured")


@pytest.fixture
def renderings(data):
    """Real audio in place of the bands, and the two renderings that piano-measure had."""
    for band in piano_mix.BANDS:
        recording = next((data / "own" / band).iterdir())
        wav = audio.write_wav(data / "band.wav", tone(100, 0.3, 1.5), RATE)
        audio.media_tool(
            ["ffmpeg", "-v", "error", "-y", "-i", str(wav), str(recording)], check=True
        )
    folder = data / "piano-measure" / "input"
    rendering(folder, "dsmn", 60, mixed=True)
    rendering(folder, "wid", 62, mixed=True)
    return folder


def test_two_renderings_give_two_songs_at_three_levels(renderings, data, caplog):
    assert api.fetch_dataset("piano_mix", data) == 6
    assert "unfaithful left out: unfaithful.clean.mp3, unfaithful.ref.mid missing" in caplog.text
    groups = api.load_piano_tracks("piano_mix", data)
    assert list(groups) == ["piano_mix/5dB", "piano_mix/10.4dB", "piano_mix/16dB"]
    for tracks in groups.values():
        assert [(t.id, t.alignment) for t in tracks] == [("dsmn", PER_SONG), ("wid", PER_SONG)]
        assert [t.piano.name for t in tracks] == ["dsmn.clean.mp3", "wid.clean.mp3"]
        assert [t.reference().pitches.tolist() for t in tracks] == [[60], [62]]


def test_the_mixes_of_the_measuring_stay_as_they_are(renderings, data):
    api.fetch_dataset("piano_mix", data)
    for track in api.load_piano_tracks("piano_mix", data)["piano_mix/10.4dB"]:
        assert track.mix.read_bytes() == b"as measured"


def test_the_third_rendering_is_mixed_at_every_level(renderings, data):
    rendering(renderings, "unfaithful", 64, mixed=False)
    assert api.fetch_dataset("piano_mix", data) == 9
    mixes = [ts[-1].mix for ts in api.load_piano_tracks("piano_mix", data).values()]
    heard = [audio.load_mono(m, RATE)[:, None] for m in mixes]
    levels = [20 * np.log10(part(h, 440) / rms(h)) for h in heard]
    assert levels == pytest.approx([-5, -10.44, -16], abs=0.3)  # the MP3 is a little longer


def test_a_second_fetch_mixes_nothing(renderings, data, monkeypatch):
    api.fetch_dataset("piano_mix", data)
    monkeypatch.delattr(piano_mix, "mix")
    assert api.fetch_dataset("piano_mix", data) == 6


def test_a_part_of_the_mixes_is_no_set(renderings, data):
    with pytest.raises(ValueError, match="run `stickler fetch piano_mix` first"):
        api.load_piano_tracks("piano_mix", data)
    api.fetch_dataset("piano_mix", data)
    next((data / "piano_mix").glob("wid*")).unlink()
    with pytest.raises(ValueError, match="run `stickler fetch piano_mix` first"):
        api.load_piano_tracks("piano_mix", data)


@pytest.mark.parametrize("name", ["wid.clean.mp3", "wid.mix.wav"])
def test_a_missing_file_of_the_measuring_is_named(renderings, data, name):
    (renderings / name).unlink()
    with pytest.raises(ValueError, match=f"piano-measure/input.* {name}"):
        api.fetch_dataset("piano_mix", data)


def test_a_missing_band_is_named(renderings, data):
    gone = next((data / "own" / "everlong").iterdir())
    gone.unlink()
    with pytest.raises(ValueError, match=gone.name):
        api.fetch_dataset("piano_mix", data)


def test_an_unreadable_recording_is_named(renderings, data):
    recording = next((data / "own" / "everlong").iterdir())
    recording.write_bytes(b"no audio")
    with pytest.raises(RuntimeError, match=recording.name):
        api.fetch_dataset("piano_mix", data)
    assert not list((data / "piano_mix").glob("dsmn*"))


def test_the_mixes_config_has_the_three_pipelines():
    cfg = api.load_benchmark_config(api.PROJECT_ROOT / "config" / "piano_mix.yaml")
    assert (cfg.instrument, cfg.datasets) == ("piano", ["piano_mix"])
    assert cfg.separators == ["none", "oracle", "roformer_piano"]
    assert (cfg.transcribers, cfg.schemes) == (["transkun"], ["onset", "offset", "offset_pedal"])
