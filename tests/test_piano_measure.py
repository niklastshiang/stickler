"""piano-measure's figures (SPEC.md "Piano", module `piano-measure`): reading MIDI, note F1,
the offset from a clean transcription, the low register, the time scale and the decision rule."""

import importlib.util
from pathlib import Path

import mido
import numpy as np
import pytest

from stickler.piano_score import Notes, notes_from_events

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "piano_measure", ROOT / "scripts" / "piano_measure.py"
)
assert _spec and _spec.loader
pm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pm)


def _notes(*events: tuple[float, int]) -> Notes:
    return notes_from_events([(onset, onset + 0.3, pitch) for onset, pitch in events])


REFERENCE = _notes((0.0, 60), (0.5, 64), (1.0, 67), (1.5, 40), (2.0, 43))


def test_transkun_runs_in_its_adapter_and_its_notes_get_the_stages_name(tmp_path, monkeypatch):
    """Its own environment here needed setuptools < 81, which has open advisories (2026-12-08)."""
    ran: list[list[str]] = []

    def adapter(command: list[str]) -> float:
        ran.append(command)
        (Path(command[command.index("--out") + 1]) / "piano.mid").write_bytes(b"notes")
        return 7.0

    monkeypatch.setattr(pm, "_timed", adapter)
    out = tmp_path / "song" / "clean.transkun.mid"
    out.parent.mkdir()
    assert pm.transcribe("transkun", tmp_path / "clean.wav", out) == 7.0
    assert out.read_bytes() == b"notes"
    home = ROOT / "adapters" / "transcribers" / "transkun"
    (command,) = ran
    assert command[:2] == [pm._python(home), str(home / "run.py")]
    assert command[command.index("--in") + 1] == str(tmp_path / "clean.wav")
    assert command[command.index("--device") + 1] == "cpu"


def test_a_midi_file_is_read_in_seconds_without_the_drums(tmp_path):
    midi = mido.MidiFile(ticks_per_beat=480)
    track = mido.MidiTrack()
    midi.tracks.append(track)
    track.append(mido.MetaMessage("set_tempo", tempo=500000, time=0))  # 120 bpm: a beat is 0.5 s
    track.append(mido.Message("note_on", note=60, velocity=80, time=0))
    track.append(mido.Message("note_on", note=36, velocity=80, channel=9, time=0))
    track.append(mido.Message("note_off", note=60, time=480))
    track.append(mido.Message("note_on", note=64, velocity=80, time=480))
    track.append(mido.Message("note_on", note=64, velocity=0, time=240))  # velocity 0 lets go
    path = tmp_path / "piece.mid"
    midi.save(path)

    notes = pm.read_midi(path)
    assert list(notes.pitches) == [60, 64]
    np.testing.assert_allclose(notes.intervals, [[0.0, 0.5], [1.0, 1.25]])


def test_the_same_key_struck_twice_at_once_counts_once():
    notes = notes_from_events([(1.0, 1.5, 60), (1.001, 1.4, 60), (1.0, 1.5, 64)])
    assert sorted(notes.pitches.tolist()) == [60, 64]


def test_note_f1_needs_the_pitch_and_an_onset_within_50_ms():
    estimate = _notes((0.03, 60), (0.5, 65), (1.08, 67), (1.5, 40))
    figures = pm.scores(REFERENCE, estimate)
    # 60 within 30 ms and 40 found; 65 is the wrong pitch, 67 is 80 ms late
    assert figures["precision"] == pytest.approx(2 / 4)
    assert figures["recall"] == pytest.approx(2 / 5)
    assert figures["f1"] == pytest.approx(2 * 0.5 * 0.4 / 0.9)


def test_the_offset_sits_in_the_middle_of_the_good_shifts():
    """A clean transcription 120 ms late with a few ms of jitter: the offset is −120 ms, not
    the edge of the range of shifts that all give F1 1 (the spike's correction)."""
    rng = np.random.default_rng(1)
    onsets = np.arange(0.0, 30.0, 0.25)
    reference = _notes(*[(t, 60 + i % 12) for i, t in enumerate(onsets)])
    clean = _notes(*[(t + 0.12 + rng.normal(0, 0.004), 60 + i % 12) for i, t in enumerate(onsets)])
    assert pm.offset(reference, clean) == pytest.approx(-0.12, abs=0.004)
    assert pm.scores(reference, clean, pm.offset(reference, clean))["f1"] == 1.0


def test_the_low_register_is_the_share_found_below_c3():
    estimate = _notes((0.0, 60), (1.5, 40))
    assert pm.low_share(REFERENCE, estimate) == pytest.approx(1 / 2)  # 40 found, 43 not
    assert np.isnan(pm.low_share(_notes((0.0, 60)), estimate))


def test_times_are_scaled_to_a_song_of_four_minutes():
    assert pm.per_four_minutes(60.0, 120.0) == 120.0


def _results(f1: dict, minutes: dict) -> dict:
    exact = {
        mix: {
            separator: {
                transcriber: {"f1": f1[separator][transcriber][i]} for transcriber in f1[separator]
            }
            for separator in f1
        }
        for i, mix in enumerate(("dsmn", "wid"))
    }
    return {"exact": exact, "minutes": minutes}


FAST = {
    "htdemucs_6s": {"transkun": 2.5, "bytedance": 3.5},
    "roformer": {"transkun": 21.0, "bytedance": 22.0},
}


def test_demucs_is_taken_when_it_is_good_enough_and_close_to_roformer():
    f1 = {
        "htdemucs_6s": {"transkun": (0.87, 0.88), "bytedance": (0.85, 0.86)},
        "roformer": {"transkun": (0.89, 0.90), "bytedance": (0.87, 0.88)},
    }
    decision = pm.decide(_results(f1, FAST))
    assert (decision["separator"], decision["transcriber"]) == ("htdemucs_6s", "transkun")
    assert not decision["owner_decides"]
    assert decision["minutes"] == 2.5


def test_roformer_is_taken_when_demucs_loses_notes():
    for demucs in ((0.84, 0.90), (0.86, 0.86)):  # under 0.85, or more than 0.03 below RoFormer
        f1 = {
            "htdemucs_6s": {"transkun": demucs, "bytedance": demucs},
            "roformer": {"transkun": (0.89, 0.90), "bytedance": (0.87, 0.88)},
        }
        decision = pm.decide(_results(f1, FAST))
        assert decision["separator"] == "roformer"
        assert decision["transcriber"] == "transkun"


def test_the_owner_decides_when_only_bytedance_keeps_it_to_a_few_minutes():
    f1 = {
        "htdemucs_6s": {"transkun": (0.88, 0.89), "bytedance": (0.87, 0.88)},
        "roformer": {"transkun": (0.89, 0.90), "bytedance": (0.88, 0.89)},
    }
    slow_transkun = {
        "htdemucs_6s": {"transkun": 6.0, "bytedance": 4.5},
        "roformer": FAST["roformer"],
    }
    decision = pm.decide(_results(f1, slow_transkun))
    assert decision["owner_decides"]
    assert decision["transcriber"] == "transkun"  # until the owner says otherwise
    assert any("owner decides" in reason for reason in decision["reasons"])


def test_a_slow_analysis_without_a_faster_equal_stays_with_transkun():
    f1 = {
        "htdemucs_6s": {"transkun": (0.80, 0.82), "bytedance": (0.78, 0.80)},
        "roformer": {"transkun": (0.89, 0.90), "bytedance": (0.84, 0.85)},
    }
    decision = pm.decide(_results(f1, FAST))
    assert decision["separator"] == "roformer"
    assert not decision["owner_decides"]
    assert any("longer than a few" in reason for reason in decision["reasons"])


def test_the_report_names_the_decision(tmp_path):
    f1 = {
        "htdemucs_6s": {"transkun": (0.87, 0.88), "bytedance": (0.85, 0.86)},
        "roformer": {"transkun": (0.89, 0.90), "bytedance": (0.87, 0.88)},
    }
    results = _results(f1, FAST)
    for mix in results["exact"]:
        results["exact"][mix]["notes"] = 100
        results["exact"][mix]["clean"] = {
            t: {"precision": 1.0, "recall": 1.0, "f1": 1.0} for t in pm.TRANSCRIBERS
        }
        for separator in pm.SEPARATORS:
            for transcriber in pm.TRANSCRIBERS:
                figures = results["exact"][mix][separator][transcriber]
                figures |= {"precision": 0.9, "recall": 0.8, "low": 0.5, "notes": 90}
    results["stages"] = {
        name: {"duration_s": 240.0}
        | {s: 60.0 for s in pm.SEPARATORS}
        | {f"{s}/{t}": 90.0 for s in pm.SEPARATORS for t in pm.TRANSCRIBERS}
        for name in (*pm.EXACT, *pm.OWN)
    }
    results["own"] = {
        name: {
            s: {t: {"agreement": 0.9, "notes": 500} for t in pm.TRANSCRIBERS} for s in pm.SEPARATORS
        }
        for name in pm.OWN
    }
    results["decision"] = pm.decide(results)
    text = pm.report(results, "a test CPU")
    assert "- **Separator:** Demucs htdemucs_6s" in text
    assert "- **Transcriber:** Transkun V2" in text
    assert "| Demucs htdemucs_6s + Transkun V2 | 2.5 |" in text
    assert "Addendum" not in text

    figures = {"precision": 0.9, "recall": 0.8, "f1": 0.85, "low": 0.5, "notes": 90}
    results["addenda"] = {
        mix: {
            "roformer": figures | {"separate_s": 957.0, "minutes": 18.8},
            "roformer@1": figures | {"separate_s": 471.0, "minutes": 9.9},
            "piano_small": figures | {"separate_s": 40.0, "minutes": 1.9},
        }
        for mix in pm.EXACT
    }
    text = pm.report(results, "a test CPU")
    assert "## Addenda: faster separators" in text
    assert (
        "|  | RoFormer, one window | 90 | 0.900 | 0.800 | **0.850** | 0.50 | 471 s | 9.9 |" in text
    )
    assert "|  | Piano-only small model | 90 |" in text
