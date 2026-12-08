"""The song side of the API (align, bar lines, notate, exports, playback): what each function
passes on, writes and reports. Complements tests/test_api.py with exact small cases."""

from __future__ import annotations

import dataclasses
import json
import wave
from pathlib import Path
from types import SimpleNamespace

import mido
import numpy as np
import pytest
from test_api import _bench, _fake_mdb, _fake_pipeline, _own_synth

from stickler import adapters as ad
from stickler import align, api, audio, errors, evaluate, listen, notation, onsets, runner
from stickler.datasets import own

SR = 22050


# ---------------------------------------------------------------- a tiny own song


def _tiny_song(tmp_path, monkeypatch, extra="", fail=None):
    """An own song of 4 s with a score of eight notes (kick, snare, ... every 0.5 s). Stem and
    beats are "cached"; `fail` names a stage ("separators" or "beats") whose result is missing.
    Returns the folders for align_songs and the recorded cached_or_run calls."""
    wav = audio.write_wav(
        tmp_path / "song.wav", 0.2 * np.sin(2 * np.pi * 220 * np.arange(4 * SR) / SR), SR
    )
    refs, data = tmp_path / "references", tmp_path / "data"
    refs.mkdir()
    (data / "own" / "tiny").mkdir(parents=True)
    (refs / "tiny.yaml").write_text(
        f'title: "Tiny"\naudio: "{wav.as_posix()}"\n{extra}', encoding="utf-8"
    )
    mid = mido.MidiFile(ticks_per_beat=480)
    track = mido.MidiTrack()
    mid.tracks.append(track)
    track.append(mido.MetaMessage("set_tempo", tempo=500000, time=0))
    for k in range(8):
        pitch = 36 if k % 2 == 0 else 38
        track.append(
            mido.Message("note_on", channel=9, note=pitch, velocity=90, time=0 if k == 0 else 480)
        )
    mid.save(data / "own" / "tiny" / "score.mid")
    beats = tmp_path / "beats.json"
    beats.write_text(
        json.dumps({"beats": [k * 0.5 for k in range(9)], "downbeats": [0.0, 2.0]}),
        encoding="utf-8",
    )
    calls = []

    def fake(spec, audio_in, cache, device, execute, timeout=None):
        calls.append((spec.id, audio_in, cache, device, execute))
        if spec.stage == fail:
            return ad.AdapterResult(False, None, None, "boom")
        return ad.AdapterResult(True, beats if spec.stage == "beats" else wav, {}, None)

    registry = {
        "demucs": ad.AdapterSpec("demucs", "separators", tmp_path),
        "beat_this": ad.AdapterSpec("beat_this", "beats", tmp_path),
    }
    monkeypatch.setattr(runner, "cached_or_run", fake)
    monkeypatch.setattr(ad, "discover", lambda root: registry)
    folders = {"references_dir": refs, "data_dir": data, "cache_dir": tmp_path / "cache"}
    return folders, calls, wav


def _fake_align(monkeypatch, *, mapped=None, excluded=(), reasons=(), shift=0.0, **quality):
    """align.align replaced by a scripted result for the eight notes; the call is recorded."""
    seen = []

    def fake(score, beat_times, times, flux, exclude=()):
        seen.append(SimpleNamespace(beats=beat_times, exclude=exclude))
        base = {
            "beat_fit": 0.5,
            "coverage": 0.5,
            "explained": 0.5,
            "evaluated_seconds": 5.0,
            "excluded_strong": 0.0,
            "score_unmatched": 0.0,
            **quality,
        }
        result_quality = align.Quality(**base, reasons=list(reasons))
        times_of_notes = np.arange(len(score.notes)) * 0.5 if mapped is None else mapped
        return align.Alignment(times_of_notes, list(excluded), result_quality, shift)

    monkeypatch.setattr(align, "align", fake)
    return seen


# ---------------------------------------------------------------- align_songs


def test_a_song_without_a_score_is_reported_with_nothing_measured(tmp_path):
    refs = tmp_path / "references"
    refs.mkdir()
    (refs / "x.yaml").write_text('title: "The X"\naudio: "/a.mp3"\n', encoding="utf-8")
    (report,) = api.align_songs(references_dir=refs, data_dir=tmp_path, cache_dir=tmp_path)
    score = tmp_path / "own" / "x" / "score.mid"
    assert report == api.AlignReport(
        "x", "The X", False, {}, [], 0.0, None, report.error, approved_by_ear=None
    )
    assert str(score) in report.error


@pytest.mark.parametrize("stage", ["separators", "beats"])
def test_a_missing_stem_or_beat_result_is_reported_with_its_error(tmp_path, monkeypatch, stage):
    folders, _, _ = _tiny_song(tmp_path, monkeypatch, fail=stage)
    (report,) = api.align_songs(**folders)
    assert report == api.AlignReport("tiny", "Tiny", False, {}, [], 0.0, None, "boom")


def test_align_asks_the_cache_for_the_stem_and_the_beats_of_the_recording(tmp_path, monkeypatch):
    folders, calls, wav = _tiny_song(tmp_path, monkeypatch)
    _fake_align(monkeypatch)
    api.align_songs(device="cpu", **folders)
    cache = folders["cache_dir"]
    assert calls == [
        ("demucs", wav, cache, "cpu", True),
        ("beat_this", wav, cache, "cpu", True),
    ]
    calls.clear()
    api.align_songs(**folders)
    assert [c[3] for c in calls] == ["auto", "auto"]  # the default device


def test_align_gives_the_aligner_the_beats_the_excluded_regions_and_the_stems_onsets(
    tmp_path, monkeypatch
):
    folders, _, _ = _tiny_song(tmp_path, monkeypatch, extra="exclude: [[1.0, 2.0]]\n")
    seen = _fake_align(monkeypatch)
    rates = []
    real = onsets.band_flux
    monkeypatch.setattr(onsets, "band_flux", lambda y, sr: rates.append(sr) or real(y, sr))
    api.align_songs(**folders)
    (call,) = seen
    assert call.exclude == ((1.0, 2.0),)
    assert list(call.beats) == [k * 0.5 for k in range(9)]
    assert rates == [SR]  # the stem is decoded at SR, so the onsets are taken at SR


def test_only_the_named_song_is_aligned(tmp_path):
    refs = tmp_path / "references"
    refs.mkdir()
    for name in ("a", "b"):
        (refs / f"{name}.yaml").write_text(f'title: "{name}"\naudio: "/x.mp3"\n', encoding="utf-8")
    both = api.align_songs(references_dir=refs, data_dir=tmp_path, cache_dir=tmp_path)
    assert [r.song for r in both] == ["a", "b"]
    only = api.align_songs("b", references_dir=refs, data_dir=tmp_path, cache_dir=tmp_path)
    assert [r.song for r in only] == ["b"]


def test_the_notes_kept_are_the_mapped_ones_outside_the_half_open_excluded_regions(
    tmp_path, monkeypatch
):
    folders, _, _ = _tiny_song(tmp_path, monkeypatch)
    mapped = np.arange(8) * 0.5  # 0.0 ... 3.5
    mapped[1] = np.nan  # a note that cannot be placed
    _fake_align(monkeypatch, mapped=mapped, excluded=[(1.0, 2.0)])
    api.align_songs(**folders)
    (song,) = own.songs(folders["references_dir"], folders["data_dir"])
    notes = own.load_alignment(song)["notes"]
    # 1.0 and 1.5 are excluded; 2.0 is where the region ends and stays
    assert notes == [[0.0, 36], [2.0, 36], [2.5, 38], [3.0, 36], [3.5, 38]]


def test_fewer_mapped_times_than_notes_is_an_error_not_a_silent_cut(tmp_path, monkeypatch):
    folders, _, _ = _tiny_song(tmp_path, monkeypatch)
    _fake_align(monkeypatch, mapped=np.arange(7) * 0.5)
    with pytest.raises(ValueError):
        api.align_songs(**folders)


def test_the_excluded_seconds_are_those_inside_the_song(tmp_path, monkeypatch):
    folders, _, _ = _tiny_song(tmp_path, monkeypatch)  # 4 s long
    _fake_align(monkeypatch, excluded=[(1.0, 2.0), (3.0, 10.0), (6.0, 8.0)])
    (report,) = api.align_songs(**folders)
    assert report.excluded_seconds == pytest.approx(1.0 + 1.0, abs=0.05)  # the last: after the end


def test_the_saved_alignment_and_the_report_carry_the_quality_the_reasons_and_the_approval(
    tmp_path, monkeypatch
):
    folders, _, _ = _tiny_song(tmp_path, monkeypatch, extra='approved_by_ear: "sounds right"\n')
    _fake_align(
        monkeypatch,
        reasons=["coverage = 0.100 (limit)"],
        shift=0.25,
        beat_fit=0.123456789,
        coverage=0.1,
        explained=0.987654321,
        evaluated_seconds=100.123456,
        excluded_strong=0.333333,
        score_unmatched=0.0666667,
    )
    (report,) = api.align_songs(**folders)
    expected = {
        "beat_fit": 0.1235,
        "coverage": 0.1,
        "explained": 0.9877,
        "evaluated_seconds": 100.1235,
        "excluded_strong": 0.3333,
        "score_unmatched": 0.0667,
    }
    assert report.quality == expected
    assert report.reasons == ["coverage = 0.100 (limit)"]
    assert report.passed and report.approved_by_ear == "sounds right"  # approved after listening
    (song,) = own.songs(folders["references_dir"], folders["data_dir"])
    saved = own.load_alignment(song)
    assert saved["quality"] == expected and saved["shift"] == 0.25
    assert saved["reasons"] == ["coverage = 0.100 (limit)"]
    assert saved["approved_by_ear"] == "sounds right" and saved["passed"] is True


def test_an_approval_is_only_reported_for_a_song_that_failed_the_checks(tmp_path, monkeypatch):
    folders, _, _ = _tiny_song(tmp_path, monkeypatch, extra='approved_by_ear: "ok"\n')
    _fake_align(monkeypatch)  # no reasons: the checks passed
    (report,) = api.align_songs(**folders)
    assert report.passed and report.approved_by_ear is None
    assert report.song == "tiny" and report.title == "Tiny"
    assert report.click == folders["data_dir"] / "own" / "tiny" / "click.wav"
    assert report.click.is_file()


def test_a_failed_song_without_approval_does_not_pass(tmp_path, monkeypatch):
    folders, _, _ = _tiny_song(tmp_path, monkeypatch)
    _fake_align(monkeypatch, reasons=["coverage = 0.100 (limit)"])
    (report,) = api.align_songs(**folders)
    assert not report.passed and report.approved_by_ear is None


# ---------------------------------------------------------------- the click track


def test_the_check_wav_has_the_recording_left_and_the_clicks_right_at_the_click_rate(tmp_path):
    t = np.arange(44100) / 44100
    mix = audio.write_wav(tmp_path / "mix.wav", 0.5 * np.sin(2 * np.pi * 330 * t), 44100)
    song = SimpleNamespace(audio=mix, dir=tmp_path / "song")
    song.dir.mkdir()
    notes = [(0.25, 36), (0.5, 38), (0.75, 49)]
    out = api._click_track(song, notes)
    assert out == song.dir / "click.wav"
    with wave.open(str(out)) as w:
        assert (w.getnchannels(), w.getframerate()) == (2, api.CLICK_SR)
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2") / 32767
    left, right = pcm[0::2], pcm[1::2]
    heard = audio.load_mono(mix, sr=api.CLICK_SR)
    assert len(left) == len(heard)
    assert np.allclose(left, 0.7 * heard, atol=2e-3)
    clicks = audio.clicks([(0.25, 0), (0.5, 1), (0.75, 2)], len(heard), api.CLICK_SR)
    assert np.allclose(right, np.clip(clicks, -1, 1), atol=2e-3)


# ---------------------------------------------------------------- the beats of every track


def test_track_beats_reads_each_tracks_grid_and_leaves_a_failed_one_empty(tmp_path, monkeypatch):
    good = tmp_path / "good.json"
    good.write_text(json.dumps({"beats": [0.5, 1.0], "downbeats": [0.5]}), encoding="utf-8")
    seen = []

    def fake(spec, audio_in, cache, device, execute, timeout=None):
        seen.append((spec.id, audio_in, cache, device, execute))
        if audio_in.name == "b.wav":
            return ad.AdapterResult(False, None, None, "boom")
        return ad.AdapterResult(True, good, {}, None)

    monkeypatch.setattr(runner, "cached_or_run", fake)
    tracks = {
        "own": [
            SimpleNamespace(id="a", mix=Path("a.wav")),
            SimpleNamespace(id="b", mix=Path("b.wav")),
        ]
    }
    registry = {"beat_this": ad.AdapterSpec("beat_this", "beats", tmp_path)}
    found = api._track_beats(tracks, registry, tmp_path / "cache", "cpu", True)
    assert found == {("own", "a"): api.grid.BeatGrid([0.5, 1.0], [0.5]), ("own", "b"): None}
    assert found[("own", "b")] is None
    assert seen == [
        ("beat_this", Path("a.wav"), tmp_path / "cache", "cpu", True),
        ("beat_this", Path("b.wav"), tmp_path / "cache", "cpu", True),
    ]


# ---------------------------------------------------------------- bar lines


def test_bar_lines_asks_the_cache_only_and_gives_the_aligner_the_excluded_regions(
    tmp_path, monkeypatch
):
    folders = _own_synth(tmp_path, monkeypatch)
    with (folders["references_dir"] / "synth.yaml").open("a", encoding="utf-8") as f:
        f.write("exclude: [[0.0, 1.0]]\n")
    inner = runner.cached_or_run
    calls = []
    monkeypatch.setattr(
        runner, "cached_or_run", lambda *a, **k: calls.append(a[1:]) or inner(*a, **k)
    )
    rates, excludes, quarters = [], [], []
    real_flux, real_align, real_level = onsets.band_flux, align.align, align.on_beat_level
    monkeypatch.setattr(onsets, "band_flux", lambda y, sr: rates.append(sr) or real_flux(y, sr))
    monkeypatch.setattr(
        align, "align", lambda s, b, t, f, ex=(): excludes.append(ex) or real_align(s, b, t, f, ex)
    )
    monkeypatch.setattr(align, "on_beat_level", lambda s, q: quarters.append(q) or real_level(s, q))
    (report,) = api.bar_lines(**folders)
    audio_file = own.songs(folders["references_dir"], folders["data_dir"])[0].audio
    assert calls == [(audio_file, tmp_path, "auto", False)] * 2  # stem, then beats
    assert (report.song, report.title, report.usable) == ("synth", "Synth", True)
    assert rates == [SR] and excludes == [((0.0, 1.0),)] and quarters == [1.0]


def test_bar_lines_are_those_of_the_sheet_on_one_beat_level(tmp_path, monkeypatch):
    """Most beats tracked at double tempo, most of the time at the score's (as "Bat Country")."""
    folders = _own_synth(tmp_path, monkeypatch)
    tracked = [2.0 + k * 0.25 for k in range(513) if k % 2 == 0 or k < 240]
    grid = tmp_path / "levels.json"
    downbeats = [2.0 + 2.0 * k for k in range(64)]
    grid.write_text(json.dumps({"beats": tracked, "downbeats": downbeats}), encoding="utf-8")
    inner = runner.cached_or_run

    def cached(spec, *args, **kwargs):
        if spec.stage == "beats":
            return ad.AdapterResult(True, grid, {}, None)
        return inner(spec, *args, **kwargs)

    monkeypatch.setattr(runner, "cached_or_run", cached)
    (report,) = api.bar_lines(**folders)
    assert report.usable, report.reason
    assert report.fit.f1 == 1.0 and report.other_lengths == 0


def test_a_song_left_out_of_the_bar_lines_still_names_itself(tmp_path, monkeypatch):
    folders = _own_synth(tmp_path, monkeypatch, cached=False)
    (report,) = api.bar_lines(**folders)
    assert (report.song, report.title, report.usable) == ("synth", "Synth", False)
    (folders["data_dir"] / "own" / "synth" / "score.mid").unlink()
    (report,) = api.bar_lines(**folders)
    assert (report.song, report.title, report.usable) == ("synth", "Synth", False)


def test_the_bar_line_minimum_is_inclusive_and_a_sheet_below_it_keeps_what_was_measured(
    tmp_path, monkeypatch
):
    folders = _own_synth(tmp_path, monkeypatch)
    (base,) = api.bar_lines(**folders)
    assert base.usable and base.bars > 0
    monkeypatch.setattr(api.barlines, "MIN_BARS", base.bars)  # exactly enough bars
    (enough,) = api.bar_lines(**folders)
    assert enough.usable and enough.reason is None
    monkeypatch.setattr(api.barlines, "MIN_BARS", base.bars + 1)
    (few,) = api.bar_lines(**folders)
    assert not few.usable and few.bars == base.bars and few.fit is not None
    assert few.meters == ("4/4",)


# ---------------------------------------------------------------- the audio of a song


def test_the_audio_of_a_song_is_its_mix_and_its_cached_drum_stem_at_the_listening_rate(
    tmp_path, monkeypatch
):
    from test_audio import write_wav

    mix = write_wav(tmp_path / "mix.wav", 1.0)
    stem = write_wav(tmp_path / "stem.wav", 1.0, rate=16000)
    track = SimpleNamespace(id="song", mix=mix)
    other = SimpleNamespace(id="other", mix=tmp_path / "nix.wav")
    loaded, runs, roots = [], [], []
    monkeypatch.setattr(
        api, "load_tracks", lambda name, data_dir: loaded.append((name, data_dir)) or [other, track]
    )
    spec = ad.AdapterSpec("demucs", "separators", tmp_path)
    monkeypatch.setattr(
        api.adapters, "discover", lambda root: roots.append(root) or {"demucs": spec}
    )

    def fake(spec, audio_in, cache, device, execute, timeout=None):
        runs.append((spec.id, audio_in, cache, device, execute))
        return ad.AdapterResult(True, stem, {}, None)

    monkeypatch.setattr(runner, "cached_or_run", fake)
    rates = []
    real = audio.load_mono
    monkeypatch.setattr(
        api.audio, "load_mono", lambda path, sr=None: rates.append(sr) or real(path, sr or 22050)
    )
    heard_mix, heard_stem = api._song_audio("song", tmp_path / "d", tmp_path / "c", tmp_path / "a")
    assert rates == [listen.SR, listen.SR]  # both are asked for at the listening rate
    assert loaded == [("own", tmp_path / "d")] and roots == [tmp_path / "a"]
    assert runs == [("demucs", mix, tmp_path / "c", "auto", False)]
    assert len(heard_mix) == len(heard_stem) == listen.SR  # one second each, at the same rate
    with pytest.raises(ValueError, match="unknown own song"):
        api._song_audio("nix", tmp_path, tmp_path, tmp_path)
    monkeypatch.setattr(
        runner, "cached_or_run", lambda *a, **k: ad.AdapterResult(False, None, None, "x")
    )
    with pytest.raises(RuntimeError, match="no cached drum stem"):
        api._song_audio("song", tmp_path, tmp_path, tmp_path)


# ---------------------------------------------------------------- error breakdowns


def test_error_breakdowns_can_be_restricted_to_tracks_and_name_the_track_not_computed(
    monkeypatch, tmp_path
):
    fixtures = _fake_mdb(monkeypatch, tmp_path)
    cfg = _bench(tmp_path)
    kw = {"data_dir": tmp_path, "cache_dir": tmp_path / "cache", "adapters_root": fixtures}
    with pytest.raises(RuntimeError, match="mdb/t"):
        api.error_breakdowns(cfg, ["none+dummy"], **kw)
    api.run_benchmark(cfg, **kw)
    assert set(api.error_breakdowns(cfg, ["none+dummy"], only={"t"}, **kw)) == {
        ("mdb", "t", "none+dummy")
    }
    with pytest.raises(ValueError, match="not in"):  # no track "zzz": nothing was found
        api.error_breakdowns(cfg, ["none+dummy"], only={"zzz"}, **kw)


def test_error_breakdown_passes_its_folders_and_track_restriction_on(monkeypatch, tmp_path):
    seen = {}

    def fake(config_path, pipelines, **kw):
        seen.update(kw, pipelines=pipelines)
        return {}

    monkeypatch.setattr(api, "error_breakdowns", fake)
    kw = {"data_dir": tmp_path / "d", "cache_dir": tmp_path / "c", "adapters_root": tmp_path / "a"}
    api.error_breakdown(tmp_path / "x.yaml", ["p"], results_dir=tmp_path, only={"t"}, **kw)
    assert seen == {**kw, "only": {"t"}, "pipelines": ["p"]}
    assert (tmp_path / "errors.csv").exists()


def test_corrected_scores_count_every_error_kind_against_the_side_that_made_it(
    monkeypatch, tmp_path
):
    def hits(*times):
        return tuple(float(t) for t in times)

    per_class = {
        "KD": errors.ClassErrors(5, hits(1), hits(1, 2), ((1.0, 1.05), (2.0, 2.05), (3.0, 3.05)))
    }
    confused = tuple(errors.Confusion("KD", "SD", 1.0, 1.0) for _ in range(7)) + tuple(
        errors.Confusion("SD", "KD", 1.0, 1.0) for _ in range(4)
    )
    breakdown = errors.Breakdown(per_class, confused)
    seen = {}

    def fake_breakdowns(config_path, pipelines, **kw):
        seen.update(kw)
        return {("ds", "t", "p"): breakdown}

    monkeypatch.setattr(api, "error_breakdowns", fake_breakdowns)
    spot = errors.Spot("t", 1.0, "KD", "ref", frozenset({"p"}))
    monkeypatch.setattr(api, "load_listening_sample", lambda d: [spot])
    monkeypatch.setattr(api, "load_verdicts", lambda d: {1: "yes"})
    given = {}

    def fake_correct(counts, judged, label):
        given.update(counts)
        return {}

    monkeypatch.setattr(api.errors, "correct", fake_correct)
    kw = {"data_dir": tmp_path / "d", "cache_dir": tmp_path / "c", "adapters_root": tmp_path / "a"}
    assert api.corrected_scores(tmp_path / "x.yaml", ["p"], results_dir=tmp_path, **kw) == []
    assert seen == kw
    # fp: invented 2 + off-time 3 + written as KD instead of SD 4; fn: missed 1 + 3 + 7 not found
    assert given["KD"] == evaluate.PRF(tp=5, fp=2 + 3 + 4, fn=1 + 3 + 7)


# ---------------------------------------------------------------- playback


def test_play_starts_ffplay_with_exactly_these_arguments(monkeypatch, tmp_path):
    started = []
    monkeypatch.setattr(api.subprocess, "Popen", lambda cmd, **kw: started.append(cmd) or "proc")
    path = tmp_path / "x.wav"
    base = ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"]
    api.play(path)  # by default: once, at full speed
    api.play(path, loop=True, half_speed=True)
    assert started == [
        [*base, str(path)],
        [*base, "-loop", "0", "-af", "atempo=0.5", str(path)],
    ]


def test_rendered_hits_go_into_a_folder_that_does_not_exist_yet(tmp_path, monkeypatch):
    song = audio.write_wav(tmp_path / "song.wav", np.zeros(2 * 44100), 44100)
    t = api.SongTranscription(song, "fast", None, [], [], [(0.5, 36, 100)])
    rates = []
    real = audio.load_mono
    monkeypatch.setattr(
        api.audio, "load_mono", lambda path, sr=None: rates.append(sr) or real(path, sr or 22050)
    )
    dest = api.render_hits(t, tmp_path / "a" / "b" / "hits.wav")
    assert rates == [api.CLICK_SR]  # the song is measured at the rate the clicks are made at
    assert dest == tmp_path / "a" / "b" / "hits.wav" and dest.is_file()


# ---------------------------------------------------------------- the drum track export


@pytest.mark.parametrize("name", ["drums.wav", "DRUMS.WAV"])
def test_a_wav_drum_track_is_copied_byte_for_byte_into_new_folders(tmp_path, name):
    stem = tmp_path / "stem.wav"
    stem.write_bytes(b"not decodable, so ffmpeg would refuse it")
    out = api.export_drum_track(stem, tmp_path / "new" / "deeper" / name)
    assert out.read_bytes() == stem.read_bytes()


@pytest.mark.parametrize("suffix", [".flac", ".ogg", ".mp3"])
def test_other_formats_are_encoded_with_ffmpeg_and_its_complaint_is_raised(
    tmp_path, monkeypatch, suffix
):
    seen = []

    def fake(cmd, **kw):
        seen.append((cmd, kw))
        return SimpleNamespace(returncode=1, stderr="  broken input \n")

    monkeypatch.setattr(api.audio, "media_tool", fake)
    stem, dest = tmp_path / "stem.wav", tmp_path / "x" / f"out{suffix}"
    with pytest.raises(RuntimeError, match=f"ffmpeg: out{suffix}: broken input$"):
        api.export_drum_track(stem, dest)
    ((cmd, kw),) = seen
    assert cmd == ["ffmpeg", "-v", "error", "-y", "-i", str(stem), str(dest)]
    assert kw["capture_output"] is True and kw["text"] is True and kw["errors"] == "replace"
    assert kw["encoding"].lower() == "utf-8"
    assert dest.parent.is_dir()


# ---------------------------------------------------------------- the PDF


def test_the_pdf_is_written_next_to_the_musicxml_with_the_command_found(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(api.musescore, "find", lambda: ["mscore", "-x"])
    monkeypatch.setattr(
        api.musescore, "export_pdf", lambda xml, pdf, cmd: seen.append((xml, pdf, cmd)) or pdf
    )
    xml = tmp_path / "song.musicxml"
    assert api._export_pdf(xml) == (tmp_path / "song.pdf", None)
    assert seen == [(xml, tmp_path / "song.pdf", ["mscore", "-x"])]


# ---------------------------------------------------------------- notate


def _spy_engrave(monkeypatch):
    seen = []
    real = notation.engrave

    def spy(*args, **kw):
        seen.append(kw)
        return real(*args, **kw)

    monkeypatch.setattr(notation, "engrave", spy)
    return seen


def test_notate_hands_its_readability_options_to_the_engraver(tmp_path, monkeypatch):
    audio_path, _, _ = _fake_pipeline(tmp_path, monkeypatch)
    seen = _spy_engrave(monkeypatch)
    api.notate(audio_path, tmp_path / "a.musicxml", pdf=False, cache_dir=tmp_path)
    assert seen[-1]["simplify_bars"] is True and seen[-1]["repeats"] is True  # the defaults
    assert seen[-1]["divided_in"] is None and seen[-1]["style"] == "compact"
    api.notate(
        audio_path,
        tmp_path / "b.musicxml",
        pdf=False,
        cache_dir=tmp_path,
        simplify=False,
        repeats=False,
        style="gould",
    )
    assert seen[-1]["simplify_bars"] is False and seen[-1]["repeats"] is False
    assert seen[-1]["style"] == "gould"
    fix = api.Corrections(simplify=True, repeats=False, divided_in=2)
    api.notate(
        audio_path,
        tmp_path / "c.musicxml",
        pdf=False,
        cache_dir=tmp_path,
        simplify=False,
        repeats=True,
        corrections=fix,
    )
    assert seen[-1]["simplify_bars"] is True and seen[-1]["repeats"] is False  # corrections win
    assert seen[-1]["divided_in"] == 2


def test_notate_hands_the_tempo_and_bar_corrections_to_the_grid(tmp_path, monkeypatch):
    audio_path, _, _ = _fake_pipeline(tmp_path, monkeypatch)
    seen = []
    real = notation.corrected_grid
    monkeypatch.setattr(
        notation, "corrected_grid", lambda *a, **kw: seen.append(kw) or real(*a, **kw)
    )
    fix = api.Corrections(tempo="double", beats_per_bar=3, first_downbeat=2)
    api.notate(audio_path, tmp_path / "a.musicxml", pdf=False, cache_dir=tmp_path, corrections=fix)
    assert seen == [{"tempo": "double", "beats_per_bar": 3, "first_downbeat": 2}]


@pytest.mark.parametrize(
    ("title", "artist", "reads_tags", "expected"),
    [
        (None, None, True, ("Tagged", "Band")),
        ("T", "A", False, ("T", "A")),
        ("T", None, True, ("T", "Band")),
        (None, "A", True, ("Tagged", "A")),
        (None, "", True, ("Tagged", "")),  # an artist given as empty stays empty
    ],
)
def test_the_tags_are_read_only_for_what_the_caller_left_open(
    tmp_path, monkeypatch, title, artist, reads_tags, expected
):
    audio_path, _, _ = _fake_pipeline(tmp_path, monkeypatch)
    asked = []
    tags = {"title": "Tagged", "artist": "Band"}
    monkeypatch.setattr(api.audio, "tags", lambda p: asked.append(p) or tags)
    seen = _spy_engrave(monkeypatch)
    api.notate(
        audio_path,
        tmp_path / "o.musicxml",
        pdf=False,
        cache_dir=tmp_path,
        title=title,
        artist=artist,
    )
    assert asked == ([audio_path] if reads_tags else [])
    assert (seen[-1]["title"], seen[-1]["artist"]) == expected


def test_a_song_without_an_artist_tag_has_an_empty_artist(tmp_path, monkeypatch):
    audio_path, _, _ = _fake_pipeline(tmp_path, monkeypatch)
    monkeypatch.setattr(api.audio, "tags", lambda p: {"title": "Tagged"})
    seen = _spy_engrave(monkeypatch)
    api.notate(audio_path, tmp_path / "o.musicxml", pdf=False, cache_dir=tmp_path)
    assert seen[-1]["artist"] == ""


def test_notate_writes_utf8_into_a_folder_that_does_not_exist_yet(tmp_path, monkeypatch):
    audio_path, _, _ = _fake_pipeline(tmp_path, monkeypatch)
    written = []
    real = Path.write_text

    def spy(self, data, *args, **kw):
        written.append((self.name, kw.get("encoding")))
        return real(self, data, *args, **kw)

    monkeypatch.setattr(Path, "write_text", spy)
    out = tmp_path / "new" / "deeper" / "o.musicxml"
    api.notate(audio_path, out, pdf=False, cache_dir=tmp_path, title="Café ♪", artist="Zoë")
    assert "<work-title>Café ♪</work-title>" in out.read_bytes().decode("utf-8")
    (encoding,) = [e for name, e in written if name == "o.musicxml"]
    assert encoding.lower() == "utf-8"


def test_notate_plans_the_device_the_drum_track_and_the_label_of_the_analysis(
    tmp_path, monkeypatch
):
    audio_path, _, _ = _fake_pipeline(tmp_path, monkeypatch)
    devices, runs = [], []
    monkeypatch.setattr(
        api.adapters, "missing_setup", lambda spec, device="auto": devices.append(device) or []
    )
    inner = runner.cached_or_run
    monkeypatch.setattr(
        runner,
        "cached_or_run",
        lambda s, a, c, d, e, **k: runs.append(d) or inner(s, a, c, d, e, **k),
    )
    steps = []
    fast = api.notate(
        audio_path, tmp_path / "a.musicxml", pdf=False, cache_dir=tmp_path, device="cpu",
        drums=True, progress=steps.append,
    )  # fmt: skip
    assert set(devices) == {"cpu"} and set(runs) == {"cpu"}
    assert [s.adapter for s in steps if s.state == "done" and s.id == "separate"] == ["demucs"]
    assert fast.transcription.pipeline == "fast"
    devices.clear()
    runs.clear()
    named = api.notate(
        audio_path, tmp_path / "b.musicxml", pipeline="none+adtof", pdf=False, cache_dir=tmp_path
    )
    assert named.transcription.pipeline == "none+adtof"
    assert set(devices) == {"auto"} and set(runs) == {"auto"}  # the default device


def test_every_planned_step_is_reported_and_only_the_engraving_is_never_cached(
    tmp_path, monkeypatch
):
    audio_path, _, _ = _fake_pipeline(tmp_path, monkeypatch)
    steps = []
    api.notate(
        audio_path, tmp_path / "a.musicxml", pdf=False, cache_dir=tmp_path, progress=steps.append
    )
    assert {s.total for s in steps} == {3}  # no pdf step is planned without a pdf
    monkeypatch.setattr(api.musescore, "find", lambda: ["mscore"])
    monkeypatch.setattr(api.musescore, "export_pdf", lambda xml, pdf, cmd: pdf)
    inner = runner.cached_or_run
    monkeypatch.setattr(
        runner,
        "cached_or_run",
        lambda *a, **k: dataclasses.replace(inner(*a, **k), cached=True),
    )
    steps.clear()
    api.notate(audio_path, tmp_path / "b.musicxml", cache_dir=tmp_path, progress=steps.append)
    done = [(s.id, s.cached) for s in steps if s.state == "done"]
    assert done == [("transcribe", True), ("beats", True), ("engrave", False), ("pdf", False)]


def test_a_notation_with_a_pdf_carries_the_same_sheet_data_as_one_without(tmp_path, monkeypatch):
    audio_path, _, _ = _fake_pipeline(tmp_path, monkeypatch)
    monkeypatch.setattr(api.musescore, "find", lambda: ["mscore"])
    monkeypatch.setattr(api.musescore, "export_pdf", lambda xml, pdf, cmd: pdf)
    out = tmp_path / "o.musicxml"
    plain = api.notate(audio_path, out, pdf=False, cache_dir=tmp_path)
    with_pdf = api.notate(audio_path, out, cache_dir=tmp_path)
    assert with_pdf.pdf == out.with_suffix(".pdf") and plain.pdf is None
    assert with_pdf.transcription.audio == audio_path and with_pdf.transcription.hits
    same = dataclasses.replace(with_pdf, pdf=None, pdf_error=None)
    assert same == plain and plain.bars and plain.tempo > 0


def test_the_first_downbeat_is_one_unless_there_are_beats_and_downbeats_to_count(
    tmp_path, monkeypatch
):
    from test_api import _notate_with

    grid = [k * 0.5 for k in range(9)]
    hit = [(0.5, 38, 100)]
    assert _notate_with(tmp_path, monkeypatch, hit, [], []).first_downbeat == 1
    assert _notate_with(tmp_path, monkeypatch, hit, grid, []).first_downbeat == 1
    assert _notate_with(tmp_path, monkeypatch, hit, grid, [1.0, 3.0]).first_downbeat == 3
