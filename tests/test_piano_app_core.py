"""What the apps need of the core for the piano (SPEC.md, module `piano-app`): the notes as
tones, the stem's record, the pace of earlier analyses, one answer on compound time."""

import json
import wave
import zipfile

import mido
import numpy as np
import pytest

from stickler import adapters, api, audio, notation, piano, piano_notation, runner
from stickler_app import backup, paths

SR = 22050


# --- audio.tones, piano.sounding, api.render_notes (scope 6) ---


def _pitch_at(signal: np.ndarray, second: float) -> float:
    """The strongest frequency in the 0.2 s from `second`."""
    part = signal[int(second * SR) : int((second + 0.2) * SR)]
    spectrum = np.abs(np.fft.rfft(part * np.hanning(len(part)), 4 * SR))
    return float(np.fft.rfftfreq(4 * SR, 1 / SR)[int(np.argmax(spectrum))])


def _loudness(signal: np.ndarray, start: float, end: float) -> float:
    return float(np.sqrt(np.mean(signal[int(start * SR) : int(end * SR)] ** 2)))


def test_a_tone_stands_at_its_time_with_its_pitch_and_ends_there():
    out = audio.tones([(0.5, 1.0, 69, 100), (1.5, 2.0, 60, 100)], 3 * SR, SR)
    assert len(out) == 3 * SR and out.dtype == np.float32
    assert _pitch_at(out, 0.55) == pytest.approx(440.0, abs=1)
    assert _pitch_at(out, 1.55) == pytest.approx(261.63, abs=1)
    assert not out[: int(0.5 * SR)].any()
    assert not out[int((1.0 + audio.TONE_RELEASE) * SR) + 2 : int(1.5 * SR)].any()


def test_a_tone_fades_and_is_louder_for_a_higher_velocity():
    soft, loud = (audio.tones([(0.0, 2.0, 60, v)], 3 * SR, SR) for v in (40, 110))
    assert _loudness(loud, 0.0, 0.2) > 2 * _loudness(soft, 0.0, 0.2)
    assert _loudness(loud, 1.5, 1.7) < 0.5 * _loudness(loud, 0.1, 0.3)


def test_tones_outside_the_song_are_dropped_or_cut():
    assert not audio.tones([(-0.5, 0.2, 60, 100), (2.0, 3.0, 60, 100)], SR, SR).any()
    cut = audio.tones([(0.9, 5.0, 60, 100)], SR, SR)
    assert len(cut) == SR and cut[-100:].any()
    assert not audio.tones([], SR, SR).any()


def test_the_highest_key_has_no_overtone_past_half_the_sample_rate():
    out = audio.tones([(0.0, 1.0, 108, 100)], SR, SR)
    spectrum = np.abs(np.fft.rfft(out))
    peaks = np.flatnonzero(spectrum > 0.1 * spectrum.max())
    assert all(min(abs(p - 4186), abs(p - 2 * 4186)) < 30 for p in peaks)


def test_the_pedal_holds_a_note_until_it_comes_up_or_the_key_is_struck_again():
    notes = [
        piano.Note(0.0, 0.5, 60, 80),
        piano.Note(0.0, 0.5, 64, 81),
        piano.Note(1.0, 1.2, 60, 82),
        piano.Note(3.0, 3.5, 67, 83),
    ]
    assert piano.sounding(notes, [(0.3, 2.0)]) == [
        (0.0, 1.0, 60, 80),  # struck again
        (0.0, 2.0, 64, 81),  # the pedal
        (1.0, 2.0, 60, 82),
        (3.0, 3.5, 67, 83),  # the key alone
    ]


def _song(path, seconds=2.0, level=0.1) -> None:
    t = np.arange(int(seconds * SR)) / SR
    audio.write_wav(path, level * np.sin(2 * np.pi * 110 * t), SR)


def _heard(song, notes, pedal=()) -> api.PianoTranscription:
    nowhere = song.parent / "none"
    return api.PianoTranscription(song, nowhere, nowhere, list(notes), list(pedal), [], [])


@pytest.mark.parametrize("level", [0.01, 0.3])
def test_the_notes_are_as_long_as_the_song_above_it_and_never_clip(tmp_path, level):
    song = tmp_path / "song.wav"
    _song(song, level=level)
    chord = [piano.Note(0.5, 1.0, p, 120) for p in range(40, 80, 3)]
    dest = api.render_notes(_heard(song, chord), tmp_path / "new" / "notes.wav")
    made = audio.load_mono(dest, SR)
    assert len(made) == 2 * SR
    assert np.abs(made).max() < 1.0
    over = audio.level_at(made, [0.5], SR) - audio.level_at(audio.load_mono(song, SR), [0.5], SR)
    assert over == pytest.approx(api.CLICK_OVER_SONG_DB, abs=0.5)


# --- the stem's record (scope 9) ---

SHA = "a" * 40


def test_a_record_is_read_back_and_a_broken_one_is_none(tmp_path):
    stem = tmp_path / "k" / "piano.wav"
    stem.parent.mkdir()
    stem.write_bytes(b"stem")
    runner.record_stem(stem)
    assert runner.recorded_stem(stem.parent) == runner._sha1_file(stem)
    runner.record_stem(tmp_path / "gone" / "piano.wav", SHA)
    assert runner.recorded_stem(tmp_path / "gone") == SHA
    (stem.parent / runner.STEM_RECORD).write_text("../../etc", encoding="utf-8")
    assert runner.recorded_stem(stem.parent) is None
    assert runner.recorded_stem(tmp_path / "nowhere") is None
    runner.record_stem(tmp_path / "missing" / "piano.wav")  # nothing to hash: no record
    assert runner.recorded_stem(tmp_path / "missing") is None


@pytest.fixture
def models(tmp_path, monkeypatch):
    """The piano's two models and Beat This! as folders, run by a fake that writes results."""
    root = tmp_path / "adapters"
    for stage, name in (
        ("separators", "roformer_piano"),
        ("transcribers", "transkun"),
        ("beats", "beat_this"),
    ):
        folder = root / stage / name
        folder.mkdir(parents=True)
        (folder / "run.py").write_text(f"NAME = {name!r}\n", encoding="utf-8")
        piano_only = '[tool.stickler]\ninstrument = "piano"\n' if name != "beat_this" else ""
        (folder / "pyproject.toml").write_text(piano_only, encoding="utf-8")
    song = tmp_path / "song.wav"
    _song(song)
    ran: list[str] = []
    stems = iter([b"the first stem", b"another stem"])

    def run(spec, source, out_dir, device="auto", timeout=None, cancel=None, on_progress=None):
        ran.append(spec.id)
        out_dir.mkdir(parents=True, exist_ok=True)
        if cancel is not None and cancel.is_set():
            for path in out_dir.iterdir():
                path.unlink()
            out_dir.rmdir()
            raise adapters.Cancelled(spec.id)
        output = out_dir / spec.expected_output
        if spec.stage == "separators":
            output.write_bytes(next(stems))
        elif spec.stage == "beats":
            beats = [k * 0.5 for k in range(5)]
            output.write_text(json.dumps({"beats": beats, "downbeats": [0.0]}), "utf-8")
        else:
            made = mido.MidiFile(ticks_per_beat=480)
            made.tracks.append(
                mido.MidiTrack(
                    [
                        mido.Message("note_on", note=60, velocity=70, time=0),
                        mido.Message("note_off", note=60, time=480),
                    ]
                )
            )
            made.save(output)
        (out_dir / "meta.json").write_text('{"seconds": 4.0}', encoding="utf-8")
        return adapters.AdapterResult(True, output, {}, None)

    monkeypatch.setattr(adapters, "run_adapter", run)
    monkeypatch.setattr(adapters, "missing_setup", lambda spec, device="auto": [])
    return {"root": root, "song": song, "ran": ran, "cache": tmp_path / "cache"}


def _transcribe(models, **kw):
    return api.transcribe_piano(
        models["song"], cache_dir=models["cache"], adapters_root=models["root"], **kw
    )


def _stem(models):
    return api.piano_stem(models["song"], cache_dir=models["cache"], adapters_root=models["root"])


def _separate(models, **kw):
    return api.separate_piano(
        models["song"], cache_dir=models["cache"], adapters_root=models["root"], **kw
    )


def test_without_the_stem_its_record_finds_the_transcription(models):
    first = _transcribe(models)
    assert models["ran"] == ["roformer_piano", "transkun", "beat_this"]
    assert _stem(models) == first.stem
    first.stem.unlink()  # as after a restored backup, which has the record alone
    (first.stem.parent / "meta.json").unlink()
    steps: list[api.Step] = []
    again = _transcribe(models, progress=steps.append)
    assert len(models["ran"]) == 3  # no model ran
    assert again.notes == first.notes and _stem(models) is None
    assert [(s.id, s.cached) for s in steps if s.state == "done"] == [
        ("separate", True),
        ("transcribe", True),
        ("beats", True),
    ]


def test_a_song_whose_results_are_all_there_needs_no_model_set_up(models, monkeypatch):
    first = _transcribe(models)
    monkeypatch.setattr(adapters, "missing_setup", lambda spec, device="auto": ["weights"])
    assert _transcribe(models).notes == first.notes
    assert len(models["ran"]) == 3
    (beats,) = (models["cache"] / "beat_this").glob("*/beats.json")
    beats.unlink()
    with pytest.raises(api.SetupMissing) as err:
        _transcribe(models)
    assert err.value.adapters == ["roformer_piano", "transkun", "beat_this"]
    assert len(models["ran"]) == 3  # nothing ran


def test_a_record_without_a_transcription_runs_the_models_again(models):
    first = _transcribe(models)
    first.stem.unlink()
    first.midi.unlink()
    _transcribe(models)
    assert models["ran"] == ["roformer_piano", "transkun", "beat_this", "roformer_piano"] + [
        "transkun"
    ]


def test_the_piano_separated_again_keeps_the_songs_transcription(models):
    first = _transcribe(models)
    assert _separate(models) == first.stem and len(models["ran"]) == 3  # it is there
    first.stem.unlink()
    assert _separate(models).read_bytes() == b"another stem"
    assert models["ran"][3:] == ["roformer_piano"]
    _transcribe(models)
    assert models["ran"][3:] == ["roformer_piano"]  # still found, though the stem differs


def test_a_cancelled_separation_keeps_the_record(models):
    first = _transcribe(models)
    first.stem.unlink()
    token = api.CancelToken()

    def cancel(step: api.Step) -> None:
        token.cancel()

    with pytest.raises(api.Cancelled):
        _separate(models, progress=cancel, cancel=token)
    _transcribe(models)
    assert models["ran"].count("transkun") == 1


def test_a_separation_names_a_missing_model_unless_the_stem_is_there(models, monkeypatch):
    stem = _transcribe(models).stem
    monkeypatch.setattr(adapters, "missing_setup", lambda spec, device="auto": ["weights"])
    assert _separate(models) == stem
    stem.unlink()
    with pytest.raises(api.SetupMissing) as err:
        _separate(models)
    assert err.value.adapters == ["roformer_piano"]


# --- how long it takes here (scope 3) ---


def test_the_pace_is_the_median_of_this_computers_separations(tmp_path):
    assert api.piano_pace(cache_dir=tmp_path) is None
    for name, seconds in (("a", 20.0), ("b", 43.0), ("c", 900.0)):
        folder = tmp_path / "roformer_piano" / name
        folder.mkdir(parents=True)
        _song(folder / "piano.wav", seconds=10.0)
        (folder / "meta.json").write_text(json.dumps({"seconds": seconds}), encoding="utf-8")
    broken = tmp_path / "roformer_piano" / "d"
    broken.mkdir()
    (broken / "meta.json").write_text("{}", encoding="utf-8")
    assert api.piano_pace(cache_dir=tmp_path) == pytest.approx(4.3 * 2.48 / 2.15)


def test_the_pace_can_be_asked_for_the_card_or_the_processor(tmp_path):
    for device, seconds in (("cpu", 21.5), ("gpu", 2.15), (None, 21.5)):  # None: before release 22
        folder = tmp_path / "roformer_piano" / str(device)
        folder.mkdir(parents=True)
        _song(folder / "piano.wav", seconds=10.0)
        ran = {"seconds": seconds} | ({"device": device} if device else {})
        (folder / "meta.json").write_text(json.dumps(ran), encoding="utf-8")
    assert api.piano_pace(cache_dir=tmp_path, device="cpu") == pytest.approx(2.48)
    assert api.piano_pace(cache_dir=tmp_path, device="gpu") == pytest.approx(0.248)


def test_the_stem_the_models_write_can_be_measured(tmp_path):
    """RoFormer's stem has 24 bits: the wave module reads its length."""
    folder = tmp_path / "roformer_piano" / "a"
    folder.mkdir(parents=True)
    with wave.open(str(folder / "piano.wav"), "wb") as stem:
        stem.setnchannels(2)
        stem.setsampwidth(3)
        stem.setframerate(44100)
        stem.writeframes(bytes(6 * 44100))
    (folder / "meta.json").write_text('{"seconds": 2.15}', encoding="utf-8")
    assert api.piano_pace(cache_dir=tmp_path) == pytest.approx(2.48)


# --- one answer on compound time, and few notes (scope 5 and 7) ---

BEATS = [k * 0.5 for k in range(33)]


def _thirds(pitch):
    return [(b + k * 0.5 / 3, pitch) for b in BEATS[:-1] for k in range(3)]


def _eighths(pitch):
    return [(b + k * 0.25, pitch) for b in BEATS[:-1] for k in range(2)]


def test_the_drums_decide_whether_the_piano_is_in_compound_time():
    notes = [piano.Note(t, t + 0.1, p, 80) for t, p in _eighths(60)]

    def written(**kw):
        return piano_notation.engrave_piano(notes, [], BEATS, BEATS[:-1:4], **kw)

    assert not written().dotted
    assert written(in_three=True).dotted and written(in_three=True).meter == (12, 8)
    assert not written(in_three=True, divided_in=2).dotted  # the reader's word comes first
    in_three = [piano.Note(t, t + 0.1, p, 80) for t, p in _thirds(60)]
    own = piano_notation.engrave_piano(in_three, [], BEATS, BEATS[:-1:4])
    told = piano_notation.engrave_piano(in_three, [], BEATS, BEATS[:-1:4], in_three=False)
    assert own.dotted and not told.dotted


@pytest.mark.parametrize(("pattern", "dotted"), [(_thirds, True), (_eighths, False)])
def test_notate_asks_the_drums_beside_the_piano(models, monkeypatch, tmp_path, pattern, dotted):
    hits = [(t, p, 100) for t, p in pattern(42)]
    drums = api.SongTranscription(models["song"], "fast", None, BEATS, BEATS[:-1:4], hits)
    assert notation.divided_in_three(notation.quantize(hits, BEATS)) is dotted
    part = piano.PianoPart([piano.Note(t, t + 0.1, p, 80) for t, p in _eighths(60)], [])
    monkeypatch.setattr(api.piano, "read_piano", lambda path: part)
    given = {"beats": BEATS, "downbeats": BEATS[:-1:4]}
    monkeypatch.setattr(api.json, "loads", lambda text: given if "beats" in text else {})

    def made(**kw):
        return api.notate(
            models["song"],
            tmp_path / "out.musicxml",
            instrument="piano",
            pdf=False,
            cache_dir=models["cache"],
            adapters_root=models["root"],
            **kw,
        )

    assert made(beside=drums).dotted is dotted
    assert made().dotted is False  # alone, the piano's own eighths
    assert made(beside=drums, corrections=api.Corrections(divided_in=2)).dotted is False


def test_a_few_notes_over_a_whole_song_are_no_piano(tmp_path):
    song = tmp_path / "song.wav"
    beats = [k * 0.5 for k in range(480)]  # four minutes

    def heard(count):
        notes = [piano.Note(k * 2.0, k * 2.0 + 1, 60, 80) for k in range(count)]
        return api.PianoTranscription(song, song, song, notes, [], beats, [])

    assert api.too_few_notes(heard(0)) and api.too_few_notes(heard(11))  # "Supernova"'s band
    assert api.too_few_notes(heard(29))  # 7.2 a minute, as the bleed in "Believer"
    assert not api.too_few_notes(heard(45))
    short = api.PianoTranscription(song, song, song, heard(1).notes, [], [], [])
    assert not api.too_few_notes(short)  # one note in one second


def test_a_restored_backup_gives_the_pianos_sheet_without_a_model_running(models, tmp_path):
    old = {"HOME": str(tmp_path / "old"), "STICKLER_PACKAGED": "macos"}
    new = {"HOME": str(tmp_path / "new"), "STICKLER_PACKAGED": "macos"}
    models["cache"] = paths.results_cache(old)
    first = _transcribe(models)
    backup.write(tmp_path / "b.zip", old)
    with zipfile.ZipFile(tmp_path / "b.zip") as made:
        separated = [n for n in made.namelist() if "/roformer_piano/" in n]
    assert separated == [f"results/roformer_piano/{first.stem.parent.name}/stem.sha1"]
    backup.restore(tmp_path / "b.zip", new)
    sheet = api.notate(
        models["song"],
        tmp_path / "out.musicxml",
        instrument="piano",
        pdf=False,
        cache_dir=paths.results_cache(new),
        adapters_root=models["root"],
    )
    assert len(models["ran"]) == 3  # the first analysis's only
    assert sheet.empty is None and sheet.transcription.notes == first.notes
