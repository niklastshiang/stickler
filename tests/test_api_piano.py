"""`api.transcribe_piano` and `mode_ready("piano")` (SPEC.md, module `piano-adapter`), with
fake adapters: the steps, the results, the setup check, cancellation."""

import json

import mido
import pytest

from stickler import adapters, api, piano, runner


def _spec(tmp_path, adapter: str, stage: str, instrument: str | None) -> adapters.AdapterSpec:
    folder = tmp_path / "adapters" / stage / adapter
    folder.mkdir(parents=True)
    if instrument:
        (folder / "pyproject.toml").write_text(
            f'[tool.stickler]\ninstrument = "{instrument}"\n', encoding="utf-8"
        )
    return adapters.AdapterSpec(adapter, stage, folder)


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """The piano's two models and Beat This!, their results as if cached."""
    audio = tmp_path / "song.wav"
    audio.write_bytes(b"x")
    stem = tmp_path / "piano.wav"
    stem.write_bytes(b"stem")
    midi = mido.MidiFile(ticks_per_beat=480)
    midi.tracks.append(
        mido.MidiTrack(
            [
                mido.MetaMessage("set_tempo", tempo=500000, time=0),
                mido.Message("note_on", note=60, velocity=70, time=0),
                mido.Message("note_off", note=60, time=480),
                mido.Message("control_change", control=64, value=127, time=0),
                mido.Message("control_change", control=64, value=0, time=480),
            ]
        )
    )
    midi_path = tmp_path / "piano.mid"
    midi.save(midi_path)
    beats = tmp_path / "beats.json"
    beats.write_text(json.dumps({"beats": [0.0, 0.5, 1.0], "downbeats": [0.0]}), "utf-8")
    calls: list[tuple[str, object]] = []

    def run(spec, source, cache, device, execute, timeout=None, cancel=None, on_progress=None):
        calls.append((spec.id, source))
        out = {"separators": stem, "transcribers": midi_path, "beats": beats}[spec.stage]
        return adapters.AdapterResult(True, out, {}, None, cached=spec.id == "beat_this")

    registry = {
        "roformer_piano": _spec(tmp_path, "roformer_piano", "separators", "piano"),
        "transkun": _spec(tmp_path, "transkun", "transcribers", "piano"),
        "adtof": _spec(tmp_path, "adtof", "transcribers", None),
        "beat_this": _spec(tmp_path, "beat_this", "beats", None),
    }
    monkeypatch.setattr(runner, "cached_or_run", run)
    monkeypatch.setattr(api.adapters, "discover", lambda root: registry)
    monkeypatch.setattr(api.adapters, "missing_setup", lambda spec, device="auto": [])
    return {"audio": audio, "stem": stem, "midi": midi_path, "calls": calls}


def test_the_piano_is_separated_transcribed_and_its_beats_found(fake, tmp_path):
    result = api.transcribe_piano(fake["audio"], cache_dir=tmp_path)
    assert fake["calls"] == [
        ("roformer_piano", fake["audio"]),
        ("transkun", fake["stem"]),
        ("beat_this", fake["audio"]),
    ]
    assert result.audio == fake["audio"]
    assert (result.stem, result.midi) == (fake["stem"], fake["midi"])
    assert result.notes == [piano.Note(0.0, 0.5, 60, 70)]
    assert result.pedal == [(0.5, 1.0)]
    assert (result.beats, result.downbeats) == ([0.0, 0.5, 1.0], [0.0])


def test_the_pianos_steps_are_reported_in_order(fake, tmp_path):
    steps: list[api.Step] = []
    api.transcribe_piano(fake["audio"], cache_dir=tmp_path, progress=steps.append)
    assert [(s.id, s.adapter, s.state, s.index, s.total, s.cached) for s in steps] == [
        ("separate", "roformer_piano", "started", 1, 3, False),
        ("separate", "roformer_piano", "done", 1, 3, False),
        ("transcribe", "transkun", "started", 2, 3, False),
        ("transcribe", "transkun", "done", 2, 3, False),
        ("beats", "beat_this", "started", 3, 3, False),
        ("beats", "beat_this", "done", 3, 3, True),
    ]


def test_a_cancelled_piano_analysis_stops_before_its_next_step(fake, tmp_path):
    token = api.CancelToken()

    def on_step(step: api.Step) -> None:
        if step.id == "separate" and step.state == "done":
            token.cancel()

    with pytest.raises(api.Cancelled):
        api.transcribe_piano(fake["audio"], cache_dir=tmp_path, progress=on_step, cancel=token)
    assert [adapter for adapter, _ in fake["calls"]] == ["roformer_piano"]


def test_the_piano_says_which_models_are_not_set_up_before_anything_runs(fake, monkeypatch):
    monkeypatch.setattr(
        api.adapters,
        "missing_setup",
        lambda spec, device="auto": [] if spec.id == "beat_this" else ["environment"],
    )
    assert api.mode_ready("piano") == ["roformer_piano", "transkun"]
    with pytest.raises(api.SetupMissing) as err:
        api.transcribe_piano(fake["audio"])
    assert err.value.adapters == ["roformer_piano", "transkun"]
    assert fake["calls"] == []


def test_the_drums_modes_do_not_ask_for_the_pianos_models(fake, monkeypatch):
    monkeypatch.setattr(api.adapters, "missing_setup", lambda spec, device="auto": ["weights"])
    assert api.mode_ready("fast") == ["adtof", "beat_this"]
    assert api.mode_ready("piano") == ["roformer_piano", "transkun", "beat_this"]


def test_the_pianos_files_are_saved_into_a_folder(fake, tmp_path):
    result = api.transcribe_piano(fake["audio"], cache_dir=tmp_path)
    folder = tmp_path / "out" / "nested"
    saved = api.save_piano(result, folder)
    assert saved == [folder / "piano.mid", folder / "piano.wav"]
    assert (folder / "piano.mid").read_bytes() == fake["midi"].read_bytes()
    assert (folder / "piano.wav").read_bytes() == b"stem"


# --- notate(instrument="piano") (module `piano-notation`, task 289) ---


def test_the_piano_is_written_as_a_grand_staff_beside_the_song(fake, tmp_path):
    steps: list[api.Step] = []
    result = api.notate(
        fake["audio"], instrument="piano", pdf=False, cache_dir=tmp_path, progress=steps.append
    )
    assert result.musicxml == tmp_path / "song.piano.musicxml"
    xml = result.musicxml.read_text(encoding="utf-8")
    assert "<staves>2</staves>" in xml and "<step>C</step><octave>4</octave>" in xml
    assert result.transcription.notes == [piano.Note(0.0, 0.5, 60, 70)]
    assert result.empty is None and result.bars and result.tempo == 120
    assert [s.id for s in steps if s.state == "done"] == [
        "separate",
        "transcribe",
        "beats",
        "engrave",
    ]


def test_the_piano_sheet_goes_where_it_is_told(fake, tmp_path):
    target = tmp_path / "out" / "sheet.musicxml"
    assert (
        api.notate(
            fake["audio"], target, instrument="piano", pdf=False, cache_dir=tmp_path
        ).musicxml
        == target
    )
    assert target.exists()


def test_a_song_without_piano_notes_says_so(fake, tmp_path):
    mido.MidiFile(ticks_per_beat=480).save(fake["midi"])
    result = api.notate(fake["audio"], instrument="piano", pdf=False, cache_dir=tmp_path)
    assert result.empty == "no_piano"


def test_the_reader_s_corrections_hold_for_the_piano(fake, tmp_path):
    fix = api.Corrections(tempo="double")
    result = api.notate(
        fake["audio"], instrument="piano", pdf=False, cache_dir=tmp_path, corrections=fix
    )
    assert result.tempo == 240


def test_a_part_tracked_at_double_tempo_gets_the_piano_bars_of_the_rest(fake, tmp_path):
    """SPEC.md "One beat level per song": 12 s at 120, 8 s tracked at 240, 12 s at 120."""
    beats = [k * 0.25 for k in range(129) if k % 2 == 0 or 48 < k < 80]
    tracked = {"beats": beats, "downbeats": beats[::4]}  # half a bar apart at 240
    (tmp_path / "beats.json").write_text(json.dumps(tracked), "utf-8")
    midi = mido.MidiFile(ticks_per_beat=480)
    struck = [("note_on", 80), ("note_off", 0)] * 64
    midi.tracks.append(
        mido.MidiTrack(
            mido.Message(kind, note=60, velocity=v, time=480 if kind == "note_off" else 0)
            for kind, v in struck
        )
    )
    midi.save(fake["midi"])
    sheet = api.notate(fake["audio"], instrument="piano", pdf=False, cache_dir=tmp_path)
    assert sheet.tempo == 120 and sheet.meter == (4, 4)
    assert [(b.start, b.end) for b in sheet.bars] == [(2.0 * k, 2.0 * k + 2) for k in range(16)]


@pytest.mark.parametrize(
    "options",
    [{"drums": True}, {"style": "gould"}, {"pipeline": "demucs+adtof"}, {"mode": "quality"}],
)
def test_drum_options_are_refused_for_the_piano(fake, tmp_path, options):
    with pytest.raises(ValueError, match="piano"):
        api.notate(fake["audio"], instrument="piano", pdf=False, cache_dir=tmp_path, **options)
    assert fake["calls"] == []


def test_an_unknown_instrument_is_refused(fake, tmp_path):
    with pytest.raises(ValueError, match="instrument"):
        api.notate(fake["audio"], instrument="guitar", cache_dir=tmp_path)


def test_the_piano_sheet_takes_title_and_artist_from_the_tags_unless_given(
    fake, tmp_path, monkeypatch
):
    monkeypatch.setattr(api.audio, "tags", lambda p: {"title": "Tagged", "artist": "Band"})
    sheet = api.notate(fake["audio"], instrument="piano", pdf=False, cache_dir=tmp_path)
    xml = sheet.musicxml.read_text(encoding="utf-8")
    assert "<work-title>Tagged</work-title>" in xml and ">Band</creator>" in xml
    sheet = api.notate(
        fake["audio"], instrument="piano", pdf=False, cache_dir=tmp_path, title="T", artist="A"
    )
    xml = sheet.musicxml.read_text(encoding="utf-8")
    assert "<work-title>T</work-title>" in xml and ">A</creator>" in xml
