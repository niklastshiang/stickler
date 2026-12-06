"""The benchmark matrix and its result rows: defaults, ids, cache hits, the shape of each row."""

import json
import logging
from dataclasses import dataclass
from pathlib import Path

import pytest

from stickler import adapters, runner
from stickler.classes import load_schemes

FIXTURES = Path(__file__).parent / "fixtures" / "adapters"
SCHEMES = load_schemes(Path(__file__).resolve().parents[1] / "src" / "stickler" / "classes.yaml")


@dataclass(frozen=True)
class FakeTrack:
    id: str
    mix: Path
    drums: Path | None
    notes: tuple = ((0.5, 36), (1.0, 38), (1.5, 42))
    excluded: tuple = ()

    def reference_notes(self):
        return list(self.notes)


@pytest.fixture
def setup(tmp_path):
    mix = tmp_path / "song_mix.wav"
    mix.write_bytes(b"mix")
    stem = tmp_path / "song_drums.wav"
    stem.write_bytes(b"stem")
    return {
        "tracks": {"fake": [FakeTrack("song", mix, stem)]},
        "registry": adapters.discover(FIXTURES),
        "cache": tmp_path / "cache",
    }


# --- run_matrix -----------------------------------------------------------------------------------


def test_by_default_the_matrix_computes_on_the_best_device(setup, monkeypatch):
    seen = []

    def fake(spec, audio, cache, device, execute, timeout=None, cancel=None):
        seen.append((spec.id, device, execute))
        return adapters.AdapterResult(False, None, None, "stop")

    monkeypatch.setattr(runner, "cached_or_run", fake)
    runner.run_matrix(setup["tracks"], ["none"], ["dummy"], setup["registry"], setup["cache"])
    assert seen == [("dummy", "auto", True)]


def test_a_transcriber_id_is_never_taken_for_a_built_in_separator(setup):
    for stage_ids in (["none"], ["oracle"]):
        with pytest.raises(ValueError, match="adapter 'none'|adapter 'oracle'"):
            runner.run_matrix(
                setup["tracks"], ["none"], stage_ids, setup["registry"], setup["cache"]
            )


def test_the_built_in_separators_report_their_outcome(setup):
    track = setup["tracks"]["fake"][0]
    args = (setup["registry"], setup["cache"], "cpu", True, None)
    none = runner._separate(track, "none", *args)
    oracle = runner._separate(track, "oracle", *args)
    assert (none.ok, none.output, none.error) == (True, track.mix, None)
    assert (oracle.ok, oracle.output, oracle.error) == (True, track.drums, None)
    no_stem = FakeTrack("s", track.mix, None)
    missing = runner._separate(no_stem, "oracle", *args)
    assert missing.ok is False and missing.output is None and missing.error


# --- cached_or_run --------------------------------------------------------------------------------


def _prepare_entry(setup, *, output=True, meta=True):
    spec = setup["registry"]["dummy"]
    audio = setup["tracks"]["fake"][0].mix
    folder = runner.cache_dir_for(setup["cache"], spec, audio)
    folder.mkdir(parents=True)
    if output:
        (folder / spec.expected_output).write_bytes(b"midi")
    if meta:
        (folder / "meta.json").write_text(json.dumps({"seconds": 4.5, "ä": "ö"}), encoding="utf-8")
    return spec, audio, folder


def test_a_cached_result_hands_back_its_output_and_its_metadata(setup):
    spec, audio, folder = _prepare_entry(setup)
    result = runner.cached_or_run(spec, audio, setup["cache"], "cpu", execute=False)
    assert result.ok is True and result.cached is True and result.error is None
    assert result.output == folder / spec.expected_output
    assert result.meta == {"seconds": 4.5, "ä": "ö"}


def test_the_metadata_is_read_as_utf8(setup, monkeypatch):
    spec, audio, _ = _prepare_entry(setup)
    encodings = []
    read_text = Path.read_text

    def spy(self, encoding=None, errors=None):
        encodings.append((self.name, encoding))
        return read_text(self, encoding=encoding, errors=errors)

    monkeypatch.setattr(Path, "read_text", spy)
    runner.cached_or_run(spec, audio, setup["cache"], "cpu", execute=False)
    assert ("meta.json", "utf-8") in encodings


@pytest.mark.parametrize("missing", ["output", "meta"])
def test_an_entry_missing_its_output_or_its_metadata_is_not_a_cache_hit(setup, missing):
    spec, audio, _ = _prepare_entry(setup, output=missing != "output", meta=missing != "meta")
    result = runner.cached_or_run(spec, audio, setup["cache"], "cpu", execute=False)
    assert result.ok is False and result.cached is False and result.output is None
    assert result.error == "dummy: not computed"


def test_the_adapter_gets_the_device_the_limit_and_a_readable_file(setup, monkeypatch):
    from stickler import audio as audio_mod

    spec = setup["registry"]["dummy"]
    mix = setup["tracks"]["fake"][0].mix
    cancel = object()
    calls = {}
    monkeypatch.setattr(
        audio_mod, "readable", lambda path, cache: calls.update(readable=(path, cache)) or path
    )

    def fake_run(spec, audio_in, out_dir, device="auto", timeout=None, cancel=None):
        calls.update(device=device, timeout=timeout, cancel=cancel)
        return adapters.AdapterResult(True, None, None, None)

    monkeypatch.setattr(adapters, "run_adapter", fake_run)
    runner.cached_or_run(
        spec, mix, setup["cache"], "gpu", True, timeout={"transcribers": 7.0}, cancel=cancel
    )
    assert calls == {
        "readable": (mix, setup["cache"]),
        "device": "gpu",
        "timeout": 7.0,
        "cancel": cancel,
    }


def test_audio_that_cannot_be_decoded_is_a_failed_result_not_an_exception(setup, monkeypatch):
    from stickler import audio as audio_mod

    def refuse(path, cache):
        raise RuntimeError("ffmpeg cannot decode song_mix.wav")

    monkeypatch.setattr(audio_mod, "readable", refuse)
    result = runner.cached_or_run(
        setup["registry"]["dummy"], setup["tracks"]["fake"][0].mix, setup["cache"], "cpu", True
    )
    assert result.ok is False and result.output is None
    assert result.error == "dummy: ffmpeg cannot decode song_mix.wav"


# --- score_records --------------------------------------------------------------------------------

ROW_KEYS = {
    "dataset",
    "track",
    "separator",
    "transcriber",
    "device",
    "sep_seconds",
    "trans_seconds",
    "audio_seconds",
    "peak_rss_mb",
    "error",
    "scheme",
    "class",
    "tp",
    "fp",
    "fn",
    "precision",
    "recall",
    "f1",
}


def test_a_scored_row_carries_its_record_its_timings_and_its_counts(setup):
    sep_meta = {"seconds": 2.5, "peak_rss_mb": 100.0}
    trans_meta = {"seconds": 3.5, "peak_rss_mb": 50.0, "device": "cuda"}
    rec = runner.Record(
        "fake",
        "song",
        "demucs",
        "dummy",
        None,
        None,
        sep_meta,
        trans_meta,
        None,
        notes=((0.5, 36), (1.0, 38), (1.5, 42)),
    )
    rows = runner.score_records(
        [rec], setup["tracks"], SCHEMES, read_notes=lambda _: [], duration=lambda _: 61.0
    )
    assert all(set(r) == ROW_KEYS for r in rows)
    micro = next(r for r in rows if r["scheme"] == "5" and r["class"] == "micro")
    assert micro | {"precision": 0, "recall": 0, "f1": 0} == {
        "dataset": "fake",
        "track": "song",
        "separator": "demucs",
        "transcriber": "dummy",
        "device": "cuda",
        "sep_seconds": 2.5,
        "trans_seconds": 3.5,
        "audio_seconds": 61.0,
        "peak_rss_mb": 100.0,
        "error": "",
        "scheme": "5",
        "class": "micro",
        "tp": 3,
        "fp": 0,
        "fn": 0,
        "precision": 0,
        "recall": 0,
        "f1": 0,
    }
    assert (micro["precision"], micro["recall"], micro["f1"]) == (1.0, 1.0, 1.0)


def test_precision_recall_and_f1_of_a_row_come_from_its_counts(setup):
    rec = runner.Record("fake", "song", "none", "dummy", None, None, None, None, None)
    est = [(0.5, 36), (1.0, 38), (9.0, 42), (9.5, 42)]  # 2 of 3 found, 2 wrong
    rows = runner.score_records(
        [rec], setup["tracks"], SCHEMES, read_notes=lambda _: est, duration=lambda _: 1.0
    )
    micro = next(r for r in rows if r["scheme"] == "5" and r["class"] == "micro")
    assert (micro["tp"], micro["fp"], micro["fn"]) == (2, 2, 1)
    assert micro["precision"] == pytest.approx(0.5)
    assert micro["recall"] == pytest.approx(2 / 3)
    assert micro["f1"] == pytest.approx(4 / 7)
    macro = next(r for r in rows if r["scheme"] == "5" and r["class"] == "macro")
    assert (macro["tp"], macro["fp"], macro["fn"]) == (0, 0, 0)
    assert (macro["precision"], macro["recall"]) == (0.0, 0.0)
    assert macro["f1"] > 0


def test_a_failed_record_gives_one_empty_row_per_scheme_and_does_not_stop_the_next(setup):
    failed = runner.Record("fake", "song", "none", "broken", None, None, None, None, "it broke")
    failed_too = runner.Record("fake", "song", "none", "other", None, None, None, None, "again")
    rows = runner.score_records(
        [failed, failed_too], setup["tracks"], SCHEMES, duration=lambda _: pytest.fail("no")
    )
    assert len(rows) == 2 * len(SCHEMES)
    assert {r["scheme"] for r in rows} == set(SCHEMES)
    assert {r["transcriber"] for r in rows} == {"broken", "other"}
    for row in rows:
        assert set(row) == ROW_KEYS
        assert row["class"] == ""
        assert (row["tp"], row["fp"], row["fn"]) == (0, 0, 0)
        assert (row["precision"], row["recall"], row["f1"]) == (0.0, 0.0, 0.0)
        assert (row["device"], row["sep_seconds"], row["trans_seconds"]) == ("", 0.0, 0.0)
        assert row["error"] in {"it broke", "again"}


def test_an_unreadable_duration_is_logged_with_the_track_and_counts_as_zero(setup, caplog):
    rec = runner.Record("fake", "song", "none", "dummy", None, None, None, None, None)

    def unreadable(path):
        raise RuntimeError("ffprobe: no duration")

    with caplog.at_level(logging.WARNING, logger="stickler.runner"):
        rows = runner.score_records(
            [rec], setup["tracks"], SCHEMES, read_notes=lambda _: [], duration=unreadable
        )
    assert {r["audio_seconds"] for r in rows} == {0.0}
    assert [r.getMessage() for r in caplog.records if r.name == "stickler.runner"] != []
    assert "fake/song" in caplog.records[0].getMessage()


# --- excluded regions ----------------------------------------------------------------------------


def test_an_excluded_interval_starts_at_its_first_instant_and_ends_before_its_last():
    notes = [(1.9, 36), (2.0, 36), (2.5, 36), (3.0, 36), (3.1, 36)]
    assert runner._outside(notes, ((2.0, 3.0),)) == [(1.9, 36), (3.0, 36), (3.1, 36)]


def test_peak_ram_is_zero_when_no_stage_reported_any_and_the_larger_one_otherwise(setup):
    def peak(sep_meta, trans_meta):
        rec = runner.Record(
            "fake", "song", "none", "dummy", None, None, sep_meta, trans_meta, None, notes=()
        )
        (row, *_) = runner.score_records(
            [rec], setup["tracks"], SCHEMES, read_notes=lambda _: [], duration=lambda _: 1.0
        )
        return row["peak_rss_mb"]

    assert peak(None, {"seconds": 1.0}) == 0.0
    assert peak({"peak_rss_mb": 7.0}, {"seconds": 1.0}) == 7.0
