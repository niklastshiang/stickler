"""The piano beside the drums (SPEC.md, module `piano-app`): the switch, its consent and
download, the drums meanwhile, one set of corrections, the exports; stickler.api faked."""

import threading
import time
from pathlib import Path

import pytest
from fakes import FakePiano, FakeSetup, wait
from test_controller import Host

from stickler import api
from stickler_app import controller, corrections, exports, paths, session, settings, setup, steps

MODELS = ("roformer_piano", "transkun")


@pytest.fixture
def host():
    return Host()


@pytest.fixture
def song(tmp_path):
    path = tmp_path / "eye.flac"
    path.write_bytes(b"a song")
    return path


def _opened(host, song) -> controller.Controller:
    ctl = controller.Controller(post=host.post)
    ctl.open(song)
    assert wait(lambda: isinstance(ctl.state, session.Result))
    return ctl


def _at(ctl, kind, instrument) -> bool:
    return wait(lambda: isinstance(ctl.state, kind) and session.instrument(ctl.state) == instrument)


def _both(host, song) -> controller.Controller:
    ctl = _opened(host, song)
    assert ctl.show_instrument("piano")
    assert _at(ctl, session.Result, "piano")
    return ctl


# --- the switch (scope 1) ---


def test_the_first_switch_writes_the_piano_and_the_next_ones_show_what_is_there(
    monkeypatch, host, song
):
    fake = FakePiano(monkeypatch)
    ctl = _opened(host, song)
    drums = ctl.state
    assert ctl.show_instrument("piano")
    page = host.states()[-1] if not isinstance(ctl.state, session.Result) else None
    assert page is None or isinstance(page, session.Analysing)
    assert _at(ctl, session.Result, "piano")
    piano = ctl.state
    assert piano.song == song and piano.info == drums.info and piano.other == drums
    assert ctl.show_instrument("drums")
    assert ctl.state.instrument == "drums" and ctl.state.sheet == drums.sheet
    assert ctl.show_instrument("piano") and ctl.state.sheet == piano.sheet
    assert len(fake.runs) == 1 and len(fake.piano_runs) == 1  # nothing written twice
    assert [s.path for s in ctl.recent] == [song]


def test_the_two_sides_have_files_of_their_own(monkeypatch, host, song):
    FakePiano(monkeypatch)
    ctl = _both(host, song)
    assert ctl.state.notation.musicxml != ctl.state.other.notation.musicxml
    assert ctl.state.other.notation.musicxml == paths.score_path(song)
    assert paths.hits_path(song).read_bytes() == b"clicks"
    assert paths.hits_path(song, instrument="piano").read_bytes() == b"tones"


def test_the_piano_gets_the_drums_beside_it_but_never_their_style(monkeypatch, host, song):
    fake = FakePiano(monkeypatch)
    settings.update(settings.store_path(), notation_style="gould")
    ctl = _both(host, song)
    assert fake.styles == ["gould"]
    assert "style" not in fake.piano_options[0]
    assert fake.piano_options[0]["beside"] is ctl.state.other.notation.transcription


def test_a_song_without_drums_gives_its_piano_alone(monkeypatch, host, song):
    fake = FakePiano(monkeypatch)
    fake.empty = "no_drums"
    _both(host, song)
    assert fake.piano_options[0]["beside"] is None


def test_there_is_nothing_to_switch_without_a_result(monkeypatch, host, song):
    fake = FakePiano(monkeypatch)
    ctl = controller.Controller(post=host.post)
    assert not ctl.show_instrument("piano")
    fake.hold = True
    ctl.open(song)
    assert not ctl.show_instrument("piano")
    fake.release.set()
    assert _at(ctl, session.Result, "drums")
    assert not ctl.show_instrument("bass")
    assert ctl.show_instrument("drums") and not fake.piano_runs  # already there


def test_nothing_is_written_while_the_models_are_removed_or_a_backup_is_restored(
    monkeypatch, host, song
):
    fake = FakePiano(monkeypatch)
    ctl = _opened(host, song)
    monkeypatch.setattr(ctl, "_removing", True)
    assert not ctl.show_instrument("piano") and not fake.piano_runs
    assert ctl.state.instrument == "drums"
    monkeypatch.setattr(ctl, "_removing", False)
    assert ctl.show_instrument("piano")
    assert _at(ctl, session.Result, "piano")
    monkeypatch.setattr(ctl, "_removing", True)
    assert ctl.show_instrument("drums")  # there already: nothing runs


# --- the consent and the download (scope 2) ---


def test_the_first_switch_asks_and_not_now_leads_back_to_the_drums(monkeypatch, host, song):
    models = FakeSetup(monkeypatch, missing=MODELS)
    FakePiano(monkeypatch, setup=models)
    settings.update(settings.store_path(), setup_agreed=True)  # the first start's does not count
    ctl = _opened(host, song)
    drums = ctl.state
    ctl.show_instrument("piano")
    assert _at(ctl, session.Consent, "piano")
    assert ctl.state.missing == MODELS and ctl.state.previous == drums
    assert ctl.not_now(check_updates=True)
    assert ctl.state == drums and not models.attempts
    stored = settings.load(settings.store_path())
    assert not stored.check_updates and not stored.piano_agreed  # this page has no such box
    ctl.show_instrument("piano")  # asked again
    assert _at(ctl, session.Consent, "piano")
    assert ctl.show_instrument("drums") and ctl.state == drums


def test_after_the_download_the_analysis_starts_by_itself(monkeypatch, host, song):
    models = FakeSetup(monkeypatch, missing=MODELS)
    fake = FakePiano(monkeypatch, setup=models)
    ctl = _opened(host, song)
    ctl.show_instrument("piano")
    assert _at(ctl, session.Consent, "piano")
    assert ctl.agree()
    assert _at(ctl, session.Result, "piano")
    assert models.attempts == list(MODELS) and len(fake.piano_runs) == 1
    stored = settings.load(settings.store_path())
    assert stored.piano_agreed and not stored.setup_agreed


def test_a_cancelled_download_goes_on_at_the_next_switch_not_at_the_next_start(
    monkeypatch, host, song
):
    models = FakeSetup(monkeypatch, missing=MODELS, hold=True)
    FakePiano(monkeypatch, setup=models)
    ctl = _opened(host, song)
    drums = ctl.state
    ctl.show_instrument("piano")
    assert _at(ctl, session.Consent, "piano")
    ctl.agree()
    assert _at(ctl, session.SettingUp, "piano") and wait(lambda: models.attempts)
    assert ctl.cancel() and ctl.state == drums
    assert wait(lambda: models.cancelled)
    models.hold = False
    ctl.show_instrument("piano")  # agreed before: no question
    assert _at(ctl, session.Result, "piano")
    assert sum(isinstance(s, session.Consent) for s in host.states()) == 1


def test_a_failed_download_can_be_tried_again_or_left(monkeypatch, host, song):
    models = FakeSetup(monkeypatch, missing=MODELS, fail="environment:transkun")
    FakePiano(monkeypatch, setup=models)
    ctl = _opened(host, song)
    drums = ctl.state
    ctl.show_instrument("piano")
    assert _at(ctl, session.Consent, "piano")
    ctl.agree()
    assert _at(ctl, session.SetupFailed, "piano")
    failed = ctl.state
    assert failed.step == "environment:transkun" and failed.previous == drums
    assert ctl.show_instrument("drums") and ctl.state == drums
    assert ctl.show_instrument("piano") and ctl.state == failed  # the page is still there
    assert ctl.not_now() and ctl.state == drums
    ctl.show_instrument("piano")
    assert _at(ctl, session.Result, "piano")


def test_models_still_missing_after_their_download_are_asked_for_not_loaded_for_ever(
    monkeypatch, host, song
):
    models = FakeSetup(monkeypatch, missing=MODELS)
    FakePiano(monkeypatch, setup=models)
    monkeypatch.setattr(api, "setup_adapters", lambda a, *x, **kw: models.attempts.append(a) or [a])
    settings.update(settings.store_path(), piano_agreed=True)
    ctl = _opened(host, song)
    ctl.show_instrument("piano")
    assert _at(ctl, session.Consent, "piano")
    assert models.attempts == list(MODELS)


def test_nothing_is_downloaded_while_the_pc_lacks_something(monkeypatch, host, song):
    models = FakeSetup(monkeypatch, missing=MODELS)
    FakePiano(monkeypatch, setup=models)
    settings.update(settings.store_path(), piano_agreed=True)
    monkeypatch.setattr(setup, "prerequisite", lambda: setup.Prerequisite("x", "y", "z"))
    ctl = _opened(host, song)
    ctl.show_instrument("piano")
    assert _at(ctl, session.Consent, "piano")
    assert not ctl.agree() and not models.attempts


def test_the_pianos_models_have_sizes_names_and_licences():
    assert [setup.model_size(m) for m in MODELS] == ["2.1 GB", "1.1 GB"]
    assert setup.total_size(MODELS) == "3.2 GB"
    assert [steps.model_name(m) for m in MODELS] == ["BS-RoFormer", "Transkun"]
    for model in MODELS:
        does, licence = setup.model_text(model)
        assert does and licence == "Licence unknown"


# --- the drums meanwhile (scope 3 and 4) ---


def test_the_steps_say_how_long_the_piano_takes(monkeypatch, host, song):
    fake = FakePiano(monkeypatch, hold=True)
    ctl = _opened(host, song)
    ctl.show_instrument("piano")
    assert wait(lambda: fake.piano_runs)
    rows = ctl.state.steps
    assert [r.label for r in rows] == [
        "Separate the piano",
        "Detect the notes",
        "Find the beat and the bars",
        "Write the notes",
    ]
    assert rows[0].detail == "About 10 minutes, longer on a slower computer"  # 246 s of song
    fake.release.set()
    assert _at(ctl, session.Result, "piano")
    page = [s for s in host.states() if isinstance(s, session.Analysing)][-1]
    assert page.steps[0].detail == "Took 1 minute"
    assert steps.estimate(240.0, 5.0) == "About 20 minutes on this computer"
    assert steps.estimate(10.0, None) == "About 1 minute, longer on a slower computer"


def test_the_drums_can_be_used_while_the_piano_is_written(monkeypatch, host, song):
    fake = FakePiano(monkeypatch, hold=True)
    ctl = _opened(host, song)
    ctl.show_instrument("piano")
    assert wait(lambda: fake.piano_runs)
    assert ctl.show_instrument("drums")
    assert ctl.state.writing == "piano" and ctl.state.other is None
    allowed = session.abilities(ctl.state, installed=True, removing=False)
    assert allowed.export_sheet and not allowed.export_track and not allowed.remove_models
    assert not ctl.export_drum_track(song.with_name("drums.flac"))
    ctl.correct(api.Corrections(tempo="half"))
    assert wait(lambda: ctl.state.notation.tempo == 54)
    assert ctl.state.writing == "piano" and not fake.cancelled  # the piano's job goes on
    sheet = ctl.state.sheet
    fake.release.set()
    assert wait(lambda: ctl.state.other is not None)
    assert ctl.state.writing is None and ctl.state.sheet == sheet  # the drums stay shown
    ready = [e for e in host.events if isinstance(e, controller.Notice)][-1]
    assert ready.text == "The piano part is ready" and ready.shows == "piano"
    ctl.show_instrument("piano")  # written with the drums' correction first
    assert ctl.state.wanted.tempo == "half"
    assert wait(lambda: ctl.state.notation.tempo == 54 and ctl.state.pending is None)


def test_a_piano_not_found_behind_the_drums_is_not_called_ready(monkeypatch, host, song):
    fake = FakePiano(monkeypatch, hold=True)
    fake.no_piano = "no_piano"
    ctl = _opened(host, song)
    ctl.show_instrument("piano")
    assert wait(lambda: fake.piano_runs)
    ctl.show_instrument("drums")
    fake.release.set()
    assert wait(lambda: ctl.state.other is not None)
    told = [e for e in host.events if isinstance(e, controller.Notice)]
    assert [(e.text, e.shows) for e in told] == [("No Piano Found", "piano")]


def test_switching_back_shows_the_running_steps_again(monkeypatch, host, song):
    fake = FakePiano(monkeypatch, hold=True)
    ctl = _opened(host, song)
    ctl.show_instrument("piano")
    assert wait(lambda: ctl.state.steps[0].state == "running")
    ctl.show_instrument("drums")
    ctl.show_instrument("piano")
    assert isinstance(ctl.state, session.Analysing) and ctl.state.steps[0].state == "running"
    fake.release.set()
    assert _at(ctl, session.Result, "piano")
    assert len(fake.piano_runs) == 1 and not host.notices()


def test_a_correction_made_meanwhile_reaches_the_piano_that_ends_while_it_is_shown(
    monkeypatch, host, song
):
    fake = FakePiano(monkeypatch, hold=True)
    ctl = _opened(host, song)
    ctl.show_instrument("piano")
    assert wait(lambda: fake.piano_runs)
    ctl.show_instrument("drums")
    ctl.correct(api.Corrections(tempo="half"))
    ctl.show_instrument("piano")  # before the drums are written again
    stored = corrections.load(corrections.store_path())
    assert stored[song.absolute()].tempo == "half"
    fake.release.set()
    assert wait(lambda: isinstance(ctl.state, session.Result) and ctl.state.pending is None)
    assert ctl.state.instrument == "piano" and ctl.state.notation.tempo == 54
    ctl.show_instrument("drums")
    assert wait(lambda: ctl.state.notation.tempo == 54 and ctl.state.pending is None)


@pytest.mark.parametrize("behind", [False, True])
def test_another_song_stops_the_piano(monkeypatch, host, song, tmp_path, behind):
    fake = FakePiano(monkeypatch, hold=True)
    ctl = _opened(host, song)
    ctl.show_instrument("piano")
    assert wait(lambda: fake.piano_runs)
    if behind:
        ctl.show_instrument("drums")
    other = tmp_path / "other.flac"
    ctl.open(other)
    page = next(s for s in host.states() if isinstance(s, session.Analysing) and s.song == other)
    previous = page.previous
    assert isinstance(previous, session.Result) and previous.writing is None
    assert wait(lambda: fake.cancelled == [song])
    assert wait(lambda: isinstance(ctl.state, session.Result) and ctl.state.song == other)
    assert ctl.state.other is None and ctl.state.writing is None


@pytest.mark.parametrize("behind", [False, True])
def test_closing_and_quitting_stop_the_piano(monkeypatch, host, song, behind):
    fake = FakePiano(monkeypatch, hold=True)
    ctl = _opened(host, song)
    for end in (ctl.close, ctl.shutdown):
        if not isinstance(ctl.state, session.Result):
            ctl.open(song)
            assert _at(ctl, session.Result, "drums")
        before = len(fake.piano_runs)
        ctl.show_instrument("piano")
        assert wait(lambda before=before: len(fake.piano_runs) > before)
        if behind:
            ctl.show_instrument("drums")
        stopped = len(fake.cancelled)
        end()
        assert wait(lambda stopped=stopped: len(fake.cancelled) > stopped)
    assert not ctl._threads
    assert not host.notices()


def test_cancel_stops_the_piano_and_shows_the_drums(monkeypatch, host, song):
    fake = FakePiano(monkeypatch, hold=True)
    ctl = _opened(host, song)
    drums = ctl.state
    ctl.show_instrument("piano")
    assert wait(lambda: fake.piano_runs)
    assert ctl.cancel() and ctl.state == drums
    assert wait(lambda: fake.cancelled == [song])
    time.sleep(0.05)
    assert ctl.state == drums


def test_a_failure_behind_the_drums_is_said_and_shown_at_the_next_switch(monkeypatch, host, song):
    fake = FakePiano(monkeypatch, hold=True)
    ctl = _opened(host, song)
    ctl.show_instrument("piano")
    assert wait(lambda: fake.piano_runs)
    ctl.show_instrument("drums")
    fake.piano_error = RuntimeError("roformer_piano (exit 1): out of memory")
    fake.release.set()
    assert wait(lambda: host.notices() == ["The piano part could not be written"])
    assert ctl.state.writing is None
    ctl.show_instrument("piano")
    failed = ctl.state
    assert isinstance(failed, session.Failed) and failed.can_retry
    assert failed.details == "roformer_piano (exit 1): out of memory"
    fake.piano_error = None
    assert ctl.retry()
    assert _at(ctl, session.Result, "piano")


def test_the_download_goes_on_behind_the_drums_and_the_analysis_after_it(monkeypatch, host, song):
    models = FakeSetup(monkeypatch, missing=MODELS, hold=True)
    fake = FakePiano(monkeypatch, setup=models)
    monkeypatch.setattr(controller, "SAMPLE", 0.01)
    ctl = _opened(host, song)
    ctl.show_instrument("piano")
    assert _at(ctl, session.Consent, "piano")
    ctl.agree()
    assert _at(ctl, session.SettingUp, "piano")
    ctl.show_instrument("drums")
    assert ctl.state.writing == "piano"
    models.release.set()
    assert wait(lambda: ctl.state.other is not None)
    assert len(fake.piano_runs) == 1 and host.notices() == ["The piano part is ready"]


# --- one set of corrections (scope 5) ---


def test_a_change_on_one_sheet_is_on_the_other_when_it_is_shown(monkeypatch, host, song):
    fake = FakePiano(monkeypatch)
    ctl = _both(host, song)
    half = api.Corrections(tempo="half", repeats=False)
    assert ctl.correct(half)
    assert wait(lambda: ctl.state.corrections == half)
    assert fake.piano_runs[-1] == (song, half)
    assert fake.piano_options[-1]["beside"] is not None
    ctl.show_instrument("drums")
    assert ctl.state.instrument == "drums" and ctl.state.wanted == half
    assert wait(lambda: ctl.state.corrections == half)
    assert fake.runs[-1] == (song, half)
    ctl.show_instrument("piano")
    assert ctl.state.pending is None  # it has them already


class Engraver:
    """api.notate whose sheets say their tempo; `late` holds a run back after its last look at
    the cancel token, as the real engraving does: it writes its file although it was stopped."""

    def __init__(self, monkeypatch, fake):
        self.fake, self.late = fake, False
        self.writing, self.go_on = threading.Event(), threading.Event()
        monkeypatch.setattr(api, "notate", self.notate)

    def notate(self, song, out, **kw):
        late = self.late
        written = self.fake.notate(song, out, **kw)
        if late:
            self.writing.set()
            assert self.go_on.wait(5)
        Path(out).write_text(f"tempo {written.tempo}", encoding="utf-8")
        return written


def _sheet(state) -> str:
    return state.notation.musicxml.read_text(encoding="utf-8")


@pytest.mark.parametrize("side", ["drums", "piano"])
def test_a_stopped_correction_does_not_touch_the_sheet(monkeypatch, host, song, side):
    engraver = Engraver(monkeypatch, FakePiano(monkeypatch))
    ctl = _both(host, song)
    ctl.show_instrument(side)
    engraver.late = True
    ctl.correct(api.Corrections(tempo="half"))
    assert engraver.writing.wait(5)
    engraver.late = False
    other = "drums" if side == "piano" else "piano"
    assert ctl.show_instrument(other)  # the correction is stopped and follows here
    ctl.correct(api.Corrections())  # taken back
    engraver.go_on.set()
    assert wait(lambda: ctl.state.pending is None and not ctl._threads)
    assert ctl.show_instrument(side)
    assert ctl.state.pending is None and ctl.state.notation.tempo == 109
    assert _sheet(ctl.state) == "tempo 109"
    assert ctl.state.notation.musicxml == paths.score_path(song, instrument=side)
    assert len(list(paths.score_path(song).parent.iterdir())) == 2  # no draft is left


def test_a_sheet_another_program_reads_is_written_all_the_same(monkeypatch, host, song):
    Engraver(monkeypatch, FakePiano(monkeypatch))
    ctl = _opened(host, song)

    def in_use(*_a):
        raise PermissionError(13, "in use")  # Windows, while another program has it open

    monkeypatch.setattr(controller.os, "replace", in_use)
    ctl.correct(api.Corrections(tempo="half"))
    assert wait(lambda: ctl.state.pending is None and ctl.state.notation.tempo == 54)
    assert _sheet(ctl.state) == "tempo 54"


def test_a_sheet_that_cannot_be_put_in_place_is_a_failed_correction(monkeypatch, host, song):
    Engraver(monkeypatch, FakePiano(monkeypatch))
    ctl = _opened(host, song)

    def full(*_a):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(controller.os, "replace", full)
    ctl.correct(api.Corrections(tempo="half"))
    assert wait(lambda: ctl.state.pending is None)
    assert ctl.state.corrections == api.Corrections() and _sheet(ctl.state) == "tempo 109"
    assert "No space left" in host.events[-1].text


def test_a_correction_that_fails_on_one_side_is_gone_on_both_and_in_the_store(
    monkeypatch, host, song
):
    fake = FakePiano(monkeypatch)
    ctl = _both(host, song)
    ctl.correct(api.Corrections(tempo="half"))
    assert wait(lambda: ctl.state.notation.tempo == 54)
    fake.error = RuntimeError("no space")
    assert ctl.show_instrument("drums")
    assert wait(lambda: ctl.state.pending is None)
    assert ctl.state.wanted == api.Corrections()
    stored = corrections.lookup(corrections.store_path(), song.absolute(), paths.song_digest(song))
    assert stored == api.Corrections()
    assert ctl.show_instrument("piano")
    assert wait(lambda: ctl.state.pending is None and ctl.state.notation.tempo == 109)


def test_a_style_set_at_the_piano_reaches_the_drums_when_they_are_shown(monkeypatch, host, song):
    fake = FakePiano(monkeypatch)
    ctl = _both(host, song)
    assert ctl.set_notation_style("gould")
    assert ctl.state.pending is None and fake.styles == ["compact"]
    ctl.show_instrument("drums")
    assert wait(lambda: ctl.state.pending is None and fake.styles == ["compact", "gould"])
    ctl.show_instrument("piano")
    ctl.show_instrument("drums")
    assert ctl.state.pending is None  # written once


def test_a_sheet_without_notes_only_takes_the_corrections_over(monkeypatch, host, song):
    fake = FakePiano(monkeypatch)
    fake.empty = "no_drums"
    ctl = _both(host, song)
    half = api.Corrections(tempo="half")
    ctl.correct(half)
    assert wait(lambda: ctl.state.corrections == half)
    ctl.show_instrument("drums")
    assert ctl.state.corrections == half and ctl.state.pending is None
    assert len(fake.runs) == 1


def test_a_song_left_with_a_correction_still_being_written_is_written_when_it_returns(
    monkeypatch, host, song, tmp_path
):
    fake = FakePiano(monkeypatch)
    ctl = _opened(host, song)
    fake.hold = True
    ctl.correct(api.Corrections(tempo="half"))
    ctl.open(tmp_path / "other.flac")
    assert ctl.cancel()
    fake.release.set()
    assert wait(lambda: ctl.state.pending is None and ctl.state.notation.tempo == 54)


# --- the exports (scope 8) ---


def test_the_pianos_files_have_names_of_their_own():
    song = Path("/music/Eye.flac")
    assert exports.pdf_name(song) == "Eye.pdf"
    assert exports.pdf_name(song, "piano") == "Eye (piano).pdf"
    assert exports.musicxml_name(song, "piano") == "Eye (piano).musicxml"
    assert exports.piano_track_name(song) == "Eye (piano).flac"


def test_the_piano_track_comes_from_the_analysis_without_a_wait(monkeypatch, host, song, tmp_path):
    FakePiano(monkeypatch)
    stem = tmp_path / "piano.wav"
    stem.write_bytes(b"the piano")
    monkeypatch.setattr(api, "piano_stem", lambda song, **kw: stem)
    ctl = _opened(host, song)
    dest = tmp_path / "out" / "Eye (piano).wav"
    assert ctl.piano_track_cost() is None and not ctl.export_piano_track(dest)  # the drums
    ctl.show_instrument("piano")
    assert _at(ctl, session.Result, "piano")
    assert ctl.piano_track_cost() == controller.TrackCost(0, "", False)
    assert not ctl.export_drum_track(dest)
    assert ctl.export_piano_track(dest)
    assert wait(lambda: host.notices() == ["Saved “Eye (piano).wav”"])
    assert dest.read_bytes() == b"the piano"
    assert not any(isinstance(s, session.Exporting) for s in host.states())
    assert ctl.export_piano_track(tmp_path / "x.txt")  # no such format
    assert wait(lambda: len(host.notices()) == 2)
    assert host.notices()[1].startswith("Could not save: ")


def test_a_piano_track_gone_is_separated_again_after_its_cost_is_said(
    monkeypatch, host, song, tmp_path
):
    models = FakeSetup(monkeypatch, missing=())
    FakePiano(monkeypatch, setup=models)
    stem = tmp_path / "piano.wav"
    stem.write_bytes(b"again")

    def separate(song, *, progress, cancel, **kw):
        progress(api.Step("separate", 1, 1, "started", False, "roformer_piano"))
        return stem

    monkeypatch.setattr(api, "piano_stem", lambda song, **kw: None)
    monkeypatch.setattr(api, "separate_piano", separate)
    ctl = _both(host, song)
    piano = ctl.state
    models.missing = ["roformer_piano"]
    cost = ctl.piano_track_cost()
    assert cost.minutes == 9 and cost.download
    assert cost.text == (
        "Separating the piano takes about 9 minutes on this computer. Before that, BS-RoFormer "
        "is downloaded once (about 2.1 GB)."
    )
    assert ctl.export_piano_track(tmp_path / "Eye (piano).wav")
    assert wait(lambda: ctl.state == piano)
    assert models.attempts == ["roformer_piano"]
    page = next(s for s in host.states() if isinstance(s, session.Exporting))
    assert page.instrument == "piano"
    assert [r.id for r in page.steps][-1] == "separate"
    assert (page.steps[-1].label, page.steps[-1].detail) == (
        "Separate the piano",
        "About 9 minutes",
    )

    def fails(*a, **kw):
        raise RuntimeError("disk full")

    monkeypatch.setattr(api, "separate_piano", fails)
    ctl.export_piano_track(tmp_path / "b.wav")
    assert wait(lambda: isinstance(ctl.state, session.Failed))
    assert ctl.state.description == "Saving the piano track of “eye.flac” did not work."
    assert ctl.state.previous == piano
