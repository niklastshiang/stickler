"""The piano in the benchmark (SPEC.md, module `piano-benchmark`): the config's instrument, the
oracle's stem, the time offset, the rows and the summary, with fake adapters."""

import csv
import json
from dataclasses import replace

import mido
import pytest
from typer.testing import CliRunner

from stickler import adapters, api, cli, piano_bench, piano_score, results, runner
from stickler.datasets import piano as piano_data
from stickler.datasets.piano import PianoTrack
from stickler.grid import BeatGrid


def write_midi(path, notes):
    """Notes (onset, offset, pitch) in seconds, at 1000 ticks per second."""
    midi = mido.MidiFile(ticks_per_beat=500)  # 120 bpm: a beat is 0.5 s
    events = sorted(
        [(round(a * 1000), 1, p) for a, _, p in notes]
        + [(round(b * 1000), 0, p) for _, b, p in notes]
    )
    track, now = mido.MidiTrack(), 0
    for tick, on, pitch in events:
        kind = "note_on" if on else "note_off"
        track.append(mido.Message(kind, note=pitch, velocity=64 * on, time=tick - now))
        now = tick
    midi.tracks.append(track)
    path.parent.mkdir(parents=True, exist_ok=True)
    midi.save(path)
    return path


def late(notes, seconds):
    return [(a + seconds, b + seconds, p) for a, b, p in notes]


SONG = [(1.0, 1.4, 40), (1.5, 1.9, 60), (2.0, 2.4, 64), (2.5, 2.9, 76)]


def record(midi, *, dataset="set", track="a", separator="none", transcriber="transkun", **kw):
    return runner.Record(
        dataset, track, separator, transcriber, None, midi, None, None, kw.pop("error", None), **kw
    )


def piano_track(tmp_path, track_id="a", notes=SONG, **kw):
    references = (write_midi(tmp_path / f"{track_id}.ref.mid", notes),) if notes else ()
    return PianoTrack(track_id, tmp_path / f"{track_id}.wav", None, references, **kw)


def micro(rows, **wanted):
    (row,) = [
        r for r in rows if r["class"] == "micro" and all(r[k] == v for k, v in wanted.items())
    ]
    return row


# --- tracks --------------------------------------------------------------------------------


def test_several_pianos_of_a_song_are_one_reference(tmp_path):
    files = (
        write_midi(tmp_path / "1.mid", [(1.0, 1.5, 60)]),
        write_midi(tmp_path / "2.mid", [(0.5, 1.0, 48), (1.0, 1.4, 60)]),
    )
    track = PianoTrack("a", tmp_path / "a.wav", None, files)
    assert track.reference().pitches.tolist() == [48, 60]  # the doubled key counts once


def test_a_key_two_pianos_strike_together_is_one_note_to_the_later_end():
    one = [(1.0, 1.2, 60), (2.0, 2.5, 62), (3.0, 3.1, 64), (3.03, 3.2, 64)]
    two = [(1.049, 1.9, 60), (2.06, 2.4, 62), (3.02, 3.4, 64), (1.0, 1.1, 61)]
    notes = piano_data.one_piano([one, two])
    found = [(*map(float, i), int(p)) for i, p in zip(notes.intervals, notes.pitches, strict=True)]
    assert found == [
        (1.0, 1.1, 61),
        (1.0, 1.9, 60),  # 49 ms apart
        (2.0, 2.5, 62),
        (2.06, 2.4, 62),  # 60 ms apart: two notes
        (3.0, 3.4, 64),
        (3.03, 3.2, 64),  # the first piano again
    ]


def test_groups_are_kept_apart_under_their_dataset_s_name():
    a, b, c = (PianoTrack(i, None, None, (), group=g) for i, g in ("xp", "ye", "zp"))
    assert piano_data.grouped("slakh", [a, b, c]) == {"slakh/p": [a, c], "slakh/e": [b]}
    plain = PianoTrack("w", None, None, ())
    assert piano_data.grouped("none", [plain]) == {"none": [plain]}


def test_the_oracle_takes_a_piano_track_s_piano(tmp_path):
    stem = tmp_path / "stem.wav"
    stem.write_bytes(b"piano")
    track = PianoTrack("a", tmp_path / "a.wav", stem, ())
    result = runner._separate(track, "oracle", {}, tmp_path, "cpu", True, None)
    assert (result.ok, result.output) == (True, stem)
    without = PianoTrack("a", tmp_path / "a.wav", None, ())
    assert not runner._separate(without, "oracle", {}, tmp_path, "cpu", True, None).ok


# --- the time offset -----------------------------------------------------------------------


def test_notes_are_taken_as_they_are_when_the_dataset_fits(tmp_path):
    tracks = {"set": [piano_track(tmp_path)]}
    r = record(write_midi(tmp_path / "est.mid", late(SONG, 0.2)))
    assert piano_bench.shifts([r], tracks) == {("set", "a", "transkun"): 0.0}


def test_a_song_s_own_offset_comes_from_its_clean_piano(tmp_path):
    notes = [(0.5 + i * 0.4, 0.8 + i * 0.4, 50 + i) for i in range(20)]
    tracks = {"mix": [piano_track(tmp_path, notes=notes, alignment=piano_data.PER_SONG)]}
    clean = record(
        write_midi(tmp_path / "clean.mid", late(notes, 0.1)), dataset="mix", separator="oracle"
    )
    app = record(
        write_midi(tmp_path / "app.mid", late(notes, 0.3)), dataset="mix", separator="roformer"
    )
    moved = piano_bench.shifts([clean, app], tracks)
    assert moved[("mix", "a", "transkun")] == pytest.approx(-0.1, abs=0.002)


def test_one_offset_holds_for_a_whole_dataset_across_its_groups(tmp_path):
    per_set = {"alignment": piano_data.PER_SET}
    tracks = {
        "slakh/acoustic": [piano_track(tmp_path, "a", group="acoustic", **per_set)],
        "slakh/electric": [piano_track(tmp_path, "b", SONG[:1], group="electric", **per_set)],
    }
    records = [
        record(
            write_midi(tmp_path / "a.mid", late(SONG, 0.02)),
            dataset="slakh/acoustic",
            separator="oracle",
        ),
        record(
            write_midi(tmp_path / "b.mid", late(SONG[:1], 0.06)),
            dataset="slakh/electric",
            track="b",
            separator="oracle",
        ),
    ]
    moved = piano_bench.shifts(records, tracks)
    assert moved[("slakh/acoustic", "a", "transkun")] == pytest.approx(-0.02)
    assert moved[("slakh/electric", "b", "transkun")] == pytest.approx(-0.02)


def test_written_notes_move_with_their_transcriber(tmp_path):
    tracks = {"slakh": [piano_track(tmp_path, alignment=piano_data.PER_SET)]}
    clean = write_midi(tmp_path / "c.mid", late(SONG, 0.03))
    records = [
        record(clean, dataset="slakh", separator="oracle"),
        record(None, dataset="slakh", transcriber="transkun@grid", notes=tuple(SONG)),
    ]
    moved = piano_bench.shifts(records, tracks)
    assert moved[("slakh", "a", "transkun@grid")] == pytest.approx(-0.03)


def test_the_offset_is_measured_on_the_notes_as_heard_not_as_written(tmp_path):
    tracks = {"slakh": [piano_track(tmp_path, alignment=piano_data.PER_SET)]}
    clean = record(
        write_midi(tmp_path / "c.mid", late(SONG, 0.04)), dataset="slakh", separator="oracle"
    )
    written = replace(clean, transcriber="transkun@grid", notes=tuple(SONG))
    moved = piano_bench.shifts([clean, written], tracks)
    assert list(moved.values()) == pytest.approx([-0.04, -0.04])


def test_a_song_scored_alone_keeps_the_set_s_offset(tmp_path):
    per_set = {"alignment": piano_data.PER_SET}
    many = [(i * 0.5, i * 0.5 + 0.3, 40 + i) for i in range(20)]
    tracks = {"slakh": [piano_track(tmp_path, "a", many, **per_set), piano_track(tmp_path, "b")]}
    tracks["slakh"][1] = replace(tracks["slakh"][1], **per_set)
    records = [
        record(
            write_midi(tmp_path / f"{t}.mid", notes), dataset="slakh", track=t, separator="oracle"
        )
        for t, notes in (("a", many), ("b", late(SONG, 0.07)))
    ]
    rows = piano_bench.score_records(
        records, tracks, ["onset"], duration=lambda p: 60.0, only={"b"}
    )
    assert {r["track"] for r in rows} == {"b"}
    assert (micro(rows)["shift_ms"], micro(rows)["tp"]) == (0, 0)  # 70 ms late, and counted so


@pytest.mark.parametrize("alignment", [piano_data.PER_SONG, piano_data.PER_SET])
def test_without_the_clean_piano_the_song_is_an_error_and_not_a_guess(tmp_path, alignment):
    tracks = {"set": [piano_track(tmp_path, alignment=alignment)]}
    r = record(write_midi(tmp_path / "est.mid", SONG))
    rows = piano_bench.score_records([r], tracks, ["onset"], duration=lambda p: 60.0)
    assert [row["error"] for row in rows] == [
        "time offset unknown: oracle+transkun is not computed"
    ]
    (summary,) = piano_bench.summarize_songs(rows)
    assert (summary["tracks"], summary["errors"], summary["micro_f1"]) == (0, 1, 0.0)


# --- rows and summary ----------------------------------------------------------------------


def test_a_record_gives_a_row_per_scheme_and_register_and_one_over_all(tmp_path):
    tracks = {"set": [piano_track(tmp_path)]}
    found = [SONG[0], SONG[1], (2.0, 2.4, 65), (2.5, 4.0, 76)]  # a wrong key, a note held too long
    r = record(write_midi(tmp_path / "est.mid", found))
    rows = piano_bench.score_records([r], tracks, ["onset", "offset"], duration=lambda p: 60.0)
    assert [(x["scheme"], x["class"]) for x in rows] == [
        (scheme, name)
        for scheme in ("onset", "offset")
        for name in (*piano_score.REGISTERS, "micro")
    ]
    onset, offset = micro(rows, scheme="onset"), micro(rows, scheme="offset")
    assert (onset["tp"], onset["fp"], onset["fn"]) == (3, 1, 1)
    assert (offset["tp"], offset["fp"], offset["fn"]) == (2, 2, 2)
    assert onset["f1"] == pytest.approx(0.75)
    assert (onset["audio_seconds"], onset["shift_ms"], onset["error"]) == (60.0, 0, "")


def test_a_failed_record_is_an_error_row_per_scheme(tmp_path):
    tracks = {"set": [piano_track(tmp_path)]}
    rows = piano_bench.score_records([record(None, error="boom")], tracks, ["onset", "offset"])
    assert [(r["scheme"], r["class"], r["error"]) for r in rows] == [
        ("onset", "", "boom"),
        ("offset", "", "boom"),
    ]


def test_the_summary_names_the_mean_and_the_weakest_song(tmp_path):
    long = [(i * 0.5, i * 0.5 + 0.3, 40 + i % 40) for i in range(60)]
    tracks = {"set": [piano_track(tmp_path, "long", long), piano_track(tmp_path, "short")]}
    records = [
        record(write_midi(tmp_path / "l.mid", long), track="long"),
        record(write_midi(tmp_path / "s.mid", SONG[:1]), track="short"),
    ]
    rows = piano_bench.score_records(records, tracks, ["onset"], duration=lambda p: 60.0)
    (s,) = piano_bench.summarize_songs(rows)
    assert (s["notes_found"], s["notes_written"], s["notes_reference"]) == (61, 61, 64)
    assert (s["precision"], s["recall"]) == (1.0, pytest.approx(61 / 64))
    assert s["micro_f1"] == pytest.approx(122 / 125)  # the long song hides the short one
    assert s["mean_f1"] == pytest.approx((1.0 + 0.4) / 2)
    assert (s["weakest"], s["weakest_f1"]) == ("short", pytest.approx(0.4))


def test_a_pipeline_that_failed_everywhere_has_the_others_columns(tmp_path):
    tracks = {"set": [piano_track(tmp_path)]}
    records = [record(None, error="boom"), record(write_midi(tmp_path / "e.mid", SONG))]
    records[0] = replace(records[0], separator="roformer_piano")
    rows = piano_bench.score_records(records, tracks, ["onset"], duration=lambda p: 60.0)
    failed, fine = piano_bench.summarize_songs(rows)
    assert (set(failed), failed["f1_A0-B2"], fine["f1_A0-B2"]) == (set(fine), "", 1.0)
    results.write_csv(tmp_path / "summary.csv", [failed, fine])


def test_a_note_s_end_is_scored_with_the_key_and_with_the_pedal(tmp_path):
    reference = write_midi(tmp_path / "ref.mid", [(1.0, 1.4, 60)])
    midi = mido.MidiFile(reference)
    pedal = mido.Message("control_change", control=64, value=127, time=0)
    midi.tracks[0].insert(0, pedal)
    midi.tracks[0].append(pedal.copy(value=0, time=1600))  # up at 3 s
    midi.save(reference)
    tracks = {"set": [PianoTrack("a", tmp_path / "a.wav", None, (reference,))]}
    r = record(write_midi(tmp_path / "est.mid", [(1.0, 2.9, 60)]))
    schemes = ["onset", "offset", "offset_pedal"]
    rows = piano_bench.score_records([r], tracks, schemes, duration=lambda p: 60.0)
    assert [micro(rows, scheme=s)["tp"] for s in schemes] == [1, 0, 1]


# --- the notes as written ------------------------------------------------------------------

BEATS = BeatGrid([i * 0.5 for i in range(12)], [0.0, 2.0, 4.0])


def test_a_configured_pipeline_is_also_scored_as_written(tmp_path):
    heard = [(1.03, 1.46, 60), (1.49, 2.02, 64), (90.0, 91.0, 67)]  # the last beyond the beats
    midi = write_midi(tmp_path / "est.mid", heard)
    records = [record(midi, separator="roformer_piano"), record(midi, separator="none")]
    (written,) = piano_bench.written_records(
        records, [("roformer_piano", "transkun")], {("set", "a"): BEATS}
    )
    assert (written.separator, written.transcriber) == ("roformer_piano", "transkun@grid")
    assert written.notes == ((1.0, 1.5, 60), (1.5, 2.0, 64))


def test_without_beats_the_written_notes_are_an_error_and_an_error_stays_one(tmp_path):
    records = [
        record(write_midi(tmp_path / "est.mid", SONG)),
        record(None, track="b", error="boom"),
    ]
    written = piano_bench.written_records(records, [("none", "transkun")], {("set", "a"): None})
    assert [(r.error, r.notes) for r in written] == [
        ("beats missing: run `stickler run` for this config", None),
        ("boom", None),
    ]


def test_a_song_without_a_piano_counts_its_written_notes(tmp_path):
    tracks = {"no_piano": [piano_track(tmp_path, notes=None)]}
    r = record(write_midi(tmp_path / "est.mid", SONG), dataset="no_piano")
    (s,) = piano_bench.summarize_songs(
        piano_bench.score_records([r], tracks, ["onset"], duration=lambda p: 120.0)
    )
    assert (s["notes_written"], s["notes_reference"], s["audio_seconds"]) == (4, 0, 120.0)
    assert (s["precision"], s["recall"], s["micro_f1"]) == (0.0, 0.0, 0.0)


# --- the config ----------------------------------------------------------------------------


def config(tmp_path, text="", transcribers="[transkun]", separators="[none, oracle]"):
    path = tmp_path / "piano.yaml"
    path.write_text(
        f"instrument: piano\ndatasets: [fake]\nseparators: {separators}\n"
        f"transcribers: {transcribers}\n{text}",
        encoding="utf-8",
    )
    return path


def test_a_piano_config_has_the_piano_s_schemes(tmp_path):
    cfg = api.load_benchmark_config(config(tmp_path))
    assert (cfg.instrument, cfg.schemes) == ("piano", ["onset", "offset"])
    cfg = api.load_benchmark_config(config(tmp_path, "schemes: [onset, onset100]\n"))
    assert cfg.schemes == ["onset", "onset100"]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("schemes: ['5']\n", "schemes unknown for the piano: 5"),
        (
            "combos: {q: {none+transkun: [KD]}}\nsimplify: true\n",
            "only for the drums: combos, simp",
        ),
    ],
)
def test_what_is_built_on_drum_classes_is_refused(tmp_path, text, message):
    with pytest.raises(ValueError, match=message):
        api.load_benchmark_config(config(tmp_path, text))


def test_an_unknown_instrument_is_refused(tmp_path):
    path = tmp_path / "c.yaml"
    path.write_text("instrument: tuba\ndatasets: [x]\nseparators: [none]\ntranscribers: [y]\n")
    with pytest.raises(ValueError, match="instrument 'tuba' unknown .known: drums, piano."):
        api.load_benchmark_config(path)


def test_an_unknown_or_missing_piano_dataset_says_what_to_do(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "PIANO_DATASETS", {"fake": lambda data: []})
    with pytest.raises(ValueError, match="'mdb' unknown for the piano .available: fake."):
        api.load_piano_tracks("mdb", tmp_path)
    with pytest.raises(ValueError, match="run `stickler fetch fake` first"):
        api.load_piano_tracks("fake", tmp_path)


# --- the whole way -------------------------------------------------------------------------


@pytest.fixture
def bench(tmp_path, monkeypatch):
    """One song of a dataset in two groups, a fake Transkun that hears the oracle's stem 20 ms
    late and loses a note in the mix, and a drum transcriber that has no business here."""
    stem = tmp_path / "stem.wav"
    stem.write_bytes(b"stem")
    track = piano_track(tmp_path, group="acoustic", alignment=piano_data.PER_SET)
    track = PianoTrack(track.id, track.mix, stem, track.references, track.group, track.alignment)
    track.mix.write_bytes(b"mix")
    monkeypatch.setattr(api, "PIANO_DATASETS", {"fake": lambda data: [track]})
    root = tmp_path / "adapters"
    for name, instrument in (("transkun", "piano"), ("adtof", "drums")):
        folder = root / "transcribers" / name
        folder.mkdir(parents=True)
        (folder / "run.py").write_text("", encoding="utf-8")
        (folder / "pyproject.toml").write_text(
            f'[tool.stickler]\ninstrument = "{instrument}"\n', encoding="utf-8"
        )

    beats = root / "beats" / "beat_this"
    beats.mkdir(parents=True)
    (beats / "run.py").write_text("", encoding="utf-8")
    (beats / "pyproject.toml").write_text("[tool.stickler]\n", encoding="utf-8")

    def run(spec, audio, out_dir, device="auto", timeout=None, cancel=None):
        out = out_dir / spec.expected_output
        if spec.id == "beat_this":
            beats = {"beats": [i * 0.5 + 0.02 for i in range(12)], "downbeats": [0.02, 2.02, 4.02]}
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(beats), encoding="utf-8")
        else:
            write_midi(out, late(SONG if audio == stem else SONG[1:], 0.02))
        meta = {"seconds": 3.0, "device": "cpu", "peak_rss_mb": 100.0}
        (out_dir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
        return adapters.AdapterResult(True, out, meta, None)

    monkeypatch.setattr(adapters, "run_adapter", run)
    monkeypatch.setattr(runner.audio_mod, "readable", lambda audio, cache: audio)
    return {"data_dir": tmp_path, "cache_dir": tmp_path / "cache", "adapters_root": root}


def test_run_and_eval_write_the_drums_files_for_the_piano(bench, tmp_path):
    cfg, out = config(tmp_path), tmp_path / "results"
    assert all(r.ok for r in api.run_benchmark(cfg, **bench))
    summary = api.evaluate_benchmark(cfg, results_dir=out, **bench)
    f1 = {(s["separator"], s["scheme"]): s["micro_f1"] for s in summary}
    assert f1[("oracle", "onset")] == 1.0
    assert f1[("none", "onset")] == pytest.approx(6 / 7)
    assert {s["dataset"] for s in summary} == {"fake/acoustic"}
    with (out / "metrics.csv").open(encoding="utf-8", newline="") as f:
        metrics = list(csv.DictReader(f))
    assert {r["shift_ms"] for r in metrics} == {"-20"}
    with (out / "summary.csv").open(encoding="utf-8", newline="") as f:
        assert [r["weakest"] for r in csv.DictReader(f)] == ["a"] * 4


def test_run_computes_the_beats_and_eval_scores_the_written_notes(bench, tmp_path):
    cfg = config(tmp_path, "grid: [none+transkun]\n")
    api.run_benchmark(cfg, **bench)
    summary = api.evaluate_benchmark(cfg, results_dir=tmp_path / "results", **bench)
    f1 = {(s["separator"], s["transcriber"]): s["micro_f1"] for s in summary}
    assert f1[("none", "transkun@grid")] == f1[("none", "transkun")] == pytest.approx(6 / 7)
    assert ("oracle", "transkun@grid") not in f1


def test_eval_measures_the_offset_on_all_songs_and_scores_only_the_asked(
    bench, tmp_path, monkeypatch
):
    seen = {}

    def score(records, tracks, schemes, only):
        seen.update(tracks=[r.track for r in records], only=only)
        return []

    monkeypatch.setattr(piano_bench, "score_records", score)
    api.evaluate_benchmark(config(tmp_path), results_dir=tmp_path / "r", only={"x"}, **bench)
    assert seen == {"tracks": ["a", "a"], "only": {"x"}}


def test_only_restricts_a_piano_run_to_its_songs(bench, tmp_path):
    assert api.run_benchmark(config(tmp_path), only={"other"}, **bench) == []


def test_a_drum_adapter_in_a_piano_config_is_refused_before_anything_runs(bench, tmp_path):
    with pytest.raises(ValueError, match="piano.yaml scores the piano, adtof is for the drums"):
        api.run_benchmark(config(tmp_path, transcribers="[adtof]"), **bench)
    assert not bench["cache_dir"].exists()


def test_the_drums_tools_refuse_a_piano_config(bench, tmp_path):
    cfg = config(tmp_path)
    with pytest.raises(ValueError, match="for the drums only"):
        api.error_breakdowns(cfg, **bench)
    with pytest.raises(ValueError, match="only the drums' thresholds"):
        api.tune_fusion([cfg], ["none"], **bench)
    with pytest.raises(ValueError, match="runs on this computer only"):
        api.run_remote("host", 22, cfg)


def test_eval_prints_the_note_f1_the_mean_and_the_weakest_song(monkeypatch):
    summary = [
        {
            "dataset": "slakh_piano/acoustic",
            "separator": "roformer_piano",
            "transcriber": "transkun",
            "scheme": "onset",
            "tracks": 20,
            "errors": 0,
            "micro_f1": 0.812,
            "mean_f1": 0.793,
            "weakest_f1": 0.404,
            "weakest": "Track01881",
        }
    ]
    monkeypatch.setattr(api, "evaluate_benchmark", lambda cfg, results_dir=None, only=None: summary)
    result = CliRunner().invoke(cli.app, ["eval"])
    assert result.exit_code == 0, result.output
    assert "Note-F1" in result.output and "Macro" not in result.output
    for text in ("slakh_piano/acoustic", "0.812", "0.793", "0.404 Track01881", "20 tracks"):
        assert text in result.output
    assert "Incomplete" not in result.output
    summary[0]["errors"] = 1
    assert "leaves the failed songs out" in CliRunner().invoke(cli.app, ["eval"]).output
