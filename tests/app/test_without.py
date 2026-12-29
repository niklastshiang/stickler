"""The song without its instrument, for playback and for export, and the switch for uncertain
notes (SPEC.md "Play without your instrument, and uncertain notes"): the shared parts that the
three apps call. stickler.api is faked."""

import dataclasses
import json
import re
from pathlib import Path

import pytest
from fakes import FakeApi, FakePiano, FakeSetup, groove_score, wait
from test_bridge import Running
from test_controller import Host, _made, _result
from test_piano_side import _both, _opened

from stickler import api, notation
from stickler_app import controller, exports, paths, session, settings, without

DRUMS_MISSING = "Separating the drums takes about 8 minutes on this computer."
AT_ONCE = " Afterwards the song plays without its drums at once."


@pytest.fixture
def host():
    return Host()


@pytest.fixture
def song(tmp_path):
    path = tmp_path / "eye.flac"
    path.write_bytes(b"a song")
    return path


class Stems:
    """The separated stems that are on the disk, and what is made of them."""

    def __init__(self, monkeypatch, tmp_path, drums=True, piano=True):
        self.drums = tmp_path / "drums.wav" if drums else None
        self.piano = tmp_path / "piano.wav" if piano else None
        for stem in (self.drums, self.piano):
            if stem:
                stem.write_bytes(b"stem")
        self.made: list[tuple[Path, Path, Path]] = []
        self.exported: list[tuple[Path, Path]] = []
        monkeypatch.setattr(api, "drum_stem", lambda song, **kw: self.drums)
        monkeypatch.setattr(api, "piano_stem", lambda song, **kw: self.piano)
        monkeypatch.setattr(api, "song_without", self.song_without)
        monkeypatch.setattr(api, "export_drum_track", self.export)

    def song_without(self, song, stem, dest):
        self.made.append((song, stem, dest))
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"without")
        return dest

    def export(self, source, dest):
        self.exported.append((source, dest))
        if dest.suffix not in (".wav", ".flac"):
            raise ValueError(f"unsupported format {dest.suffix!r}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(source.read_bytes())
        return dest

    @staticmethod
    def separated(monkeypatch, tmp_path, error=None):
        """A drum separation that is run (Fast does not make one) and the piano's, again."""
        stem = tmp_path / "separated.wav"
        stem.write_bytes(b"separated")
        runs = []

        def transcribe(song, *, drums, device, progress, cancel, adapters_root, cache_dir):
            progress(api.Step("separate", 1, 1, "started", False, "demucs"))
            if error is not None:
                raise error
            progress(api.Step("separate", 1, 1, "done", False, "demucs"))
            runs.append(("drums", song))
            return api.SongTranscription(song, "fast", stem, [], [], [])

        def separate(song, *, progress, cancel, **kw):
            if error is not None:
                raise error
            runs.append(("piano", song))
            return stem

        monkeypatch.setattr(api, "transcribe_song", transcribe)
        monkeypatch.setattr(api, "separate_piano", separate)
        return runs, stem


def _ready(host):
    with host.lock:
        return [e for e in host.events if isinstance(e, controller.WithoutReady)]


# --- what it costs ---


def test_the_song_without_the_drums_costs_what_their_track_costs_until_they_are_separated(
    monkeypatch, tmp_path, host, song
):
    FakeApi(monkeypatch)
    FakeSetup(monkeypatch, missing=())
    stems = Stems(monkeypatch, tmp_path, drums=False)
    ctl = _made(host)
    assert ctl.without_cost() is None
    _result(ctl, song)
    assert ctl.without_cost() == controller.TrackCost(8, DRUMS_MISSING + AT_ONCE, False)
    assert ctl.without_cost(saving=True) == ctl.drum_track_cost()  # the export: the track's text
    stems.drums = tmp_path / "drums.wav"
    stems.drums.write_bytes(b"x")
    assert ctl.without_cost() == controller.TrackCost(0, "", False)
    stems.drums = None
    made = paths.without_path(song)
    made.parent.mkdir(parents=True)
    made.write_bytes(b"made before")  # the file itself is there: nothing to wait for
    assert ctl.without_cost() == controller.TrackCost(0, "", False)


def test_the_song_without_the_piano_costs_nothing_while_the_analysis_has_it(
    monkeypatch, tmp_path, host, song
):
    FakePiano(monkeypatch)
    stems = Stems(monkeypatch, tmp_path)
    ctl = _both(host, song)
    assert ctl.without_cost() == controller.TrackCost(0, "", False)
    stems.piano = None
    cost = ctl.without_cost()
    assert cost == ctl.piano_track_cost() and cost.minutes == 9


def test_a_missing_song_has_no_separated_drums(monkeypatch, tmp_path, host):
    FakeApi(monkeypatch)
    FakeSetup(monkeypatch, missing=())

    def gone(song, **kw):
        raise OSError("gone")

    monkeypatch.setattr(api, "drum_stem", gone)
    ctl = _made(host)
    _result(ctl, tmp_path / "eye.flac")
    assert ctl.without_cost().minutes == 8


# --- playback ---


def test_the_song_without_the_drums_is_made_at_once_from_the_stem_and_announced(
    monkeypatch, tmp_path, host, song
):
    FakeApi(monkeypatch)
    stems = Stems(monkeypatch, tmp_path)
    ctl = _made(host)
    assert not ctl.play_without()  # no result
    result = _result(ctl, song)
    assert ctl.play_without()
    made = paths.without_path(song, instrument="drums")
    assert wait(lambda: _ready(host) == [controller.WithoutReady(song, "drums", made)])
    assert stems.made == [(song, stems.drums, made)] and made.read_bytes() == b"without"
    assert ctl.state is result and not any(isinstance(s, session.Exporting) for s in host.states())
    assert ctl.play_without()  # the second time the file is there
    assert wait(lambda: len(_ready(host)) == 2)
    assert len(stems.made) == 1 and host.notices() == []


def test_without_a_stem_the_drums_are_separated_with_steps_and_then_announced(
    monkeypatch, tmp_path, host, song
):
    FakeApi(monkeypatch)
    setup = FakeSetup(monkeypatch, missing=("demucs",))
    stems = Stems(monkeypatch, tmp_path, drums=False)
    runs, separated = Stems.separated(monkeypatch, tmp_path)
    ctl = _made(host)
    result = _result(ctl, song)
    assert ctl.play_without()
    assert wait(lambda: ctl.state is result and _ready(host))
    page = next(s for s in host.states() if isinstance(s, session.Exporting))
    assert (page.purpose, page.instrument) == ("play", "drums")
    assert [r.id for r in page.steps] == ["environment:demucs", "weights:demucs", "separate"]
    made = paths.without_path(song)
    assert page.dest == made and setup.done == ["demucs"]
    assert runs == [("drums", song)] and stems.made == [(song, separated, made)]
    assert _ready(host) == [controller.WithoutReady(song, "drums", made)]
    assert host.notices() == []  # no "Saved": nothing was saved for the reader


def test_the_song_without_the_piano_comes_from_the_analysis_or_a_new_separation(
    monkeypatch, tmp_path, host, song
):
    FakePiano(monkeypatch)
    stems = Stems(monkeypatch, tmp_path)
    ctl = _both(host, song)
    assert ctl.play_without()
    made = paths.without_path(song, instrument="piano")
    assert wait(lambda: _ready(host) == [controller.WithoutReady(song, "piano", made)])
    assert stems.made == [(song, stems.piano, made)]
    made.unlink()
    stems.piano = None
    runs, separated = Stems.separated(monkeypatch, tmp_path)
    piano = ctl.state
    assert ctl.play_without()
    assert wait(lambda: ctl.state == piano and len(_ready(host)) == 2)
    page = next(s for s in host.states() if isinstance(s, session.Exporting))
    assert (page.purpose, page.instrument) == ("play", "piano")
    assert runs == [("piano", song)] and stems.made[-1] == (song, separated, made)


def test_nothing_is_made_while_the_piano_is_written_or_a_correction_waits(
    monkeypatch, tmp_path, host, song
):
    fake = FakePiano(monkeypatch, hold=True)
    stems = Stems(monkeypatch, tmp_path)
    ctl = _opened(host, song)
    ctl.show_instrument("piano")
    assert wait(lambda: fake.piano_runs)
    assert ctl.show_instrument("drums") and ctl.state.writing == "piano"
    assert not ctl.play_without() and not ctl.export_song_without(tmp_path / "x.flac")
    assert stems.made == []
    fake.release.set()
    assert wait(lambda: ctl.state.writing is None)
    monkeypatch.setattr(controller, "CORRECT_AFTER", 5.0)
    assert ctl.correct(api.Corrections(tempo="half"))
    assert not ctl.play_without() and stems.made == []
    ctl.shutdown()


def test_a_failed_separation_says_what_was_not_made_and_can_be_cancelled(
    monkeypatch, tmp_path, host, song
):
    FakePiano(monkeypatch)
    FakeSetup(monkeypatch, missing=())
    Stems(monkeypatch, tmp_path, drums=False, piano=False)
    Stems.separated(monkeypatch, tmp_path, error=RuntimeError("demucs (exit 1)"))
    ctl = _opened(host, song)
    result = ctl.state
    ctl.play_without()
    assert wait(lambda: isinstance(ctl.state, session.Failed))
    assert ctl.state.kind == "export" and ctl.state.previous is result
    assert ctl.state.description == "Making the song without the drums of “eye.flac” did not work."
    other = _both(Host(), song.with_name("eye.flac"))
    piano = other.state
    other.export_song_without(tmp_path / "x.flac")
    assert wait(lambda: isinstance(other.state, session.Failed))
    assert other.state.description == (
        "Making the song without the piano of “eye.flac” did not work."
    )
    assert other.state.previous == piano


def test_a_cancelled_separation_goes_back_to_the_result_and_announces_nothing(
    monkeypatch, tmp_path, host, song
):
    FakeApi(monkeypatch)
    setup = FakeSetup(monkeypatch, missing=("demucs",), hold=True)
    Stems(monkeypatch, tmp_path, drums=False)
    ctl = _made(host)
    result = _result(ctl, song)
    ctl.play_without()
    assert wait(lambda: setup.attempts == ["demucs"])
    assert ctl.cancel() and ctl.state is result
    assert _ready(host) == []


def test_a_song_that_cannot_be_subtracted_is_a_notice_not_a_state(
    monkeypatch, tmp_path, host, song
):
    FakeApi(monkeypatch)
    Stems(monkeypatch, tmp_path)

    def broken(song, stem, dest):
        raise RuntimeError("ffmpeg: eye.flac: no audio")

    monkeypatch.setattr(api, "song_without", broken)
    ctl = _made(host)
    result = _result(ctl, song)
    assert ctl.play_without()
    assert wait(lambda: host.notices())
    assert host.notices() == ["Could not make the song without it: ffmpeg: eye.flac: no audio"]
    assert ctl.state is result and _ready(host) == []


# --- export ---


def test_the_song_without_the_drums_is_saved_in_the_format_of_the_name(
    monkeypatch, tmp_path, host, song
):
    FakeApi(monkeypatch)
    stems = Stems(monkeypatch, tmp_path)
    ctl = _made(host)
    assert not ctl.export_song_without(tmp_path / "x.flac")
    _result(ctl, song)
    flac, wav = tmp_path / "out" / "eye.flac", tmp_path / "out" / "eye.wav"
    assert ctl.export_song_without(flac)
    assert wait(lambda: host.notices() == ["Saved “eye.flac”"])
    assert ctl.export_song_without(wav)
    assert wait(lambda: len(host.notices()) == 2)
    made = paths.without_path(song)
    assert stems.exported == [(made, flac), (made, wav)]  # as the track: api.export_drum_track
    assert len(stems.made) == 1 and flac.read_bytes() == b"without"
    assert _ready(host) == []
    assert ctl.export_song_without(tmp_path / "x.txt")  # no such format
    assert wait(lambda: len(host.notices()) == 3)
    assert host.notices()[2].startswith("Could not make the song without it: unsupported")


def test_exporting_without_a_stem_separates_first_and_keeps_the_file_for_playback(
    monkeypatch, tmp_path, host, song
):
    FakeApi(monkeypatch)
    FakeSetup(monkeypatch, missing=())
    stems = Stems(monkeypatch, tmp_path, drums=False)
    runs, separated = Stems.separated(monkeypatch, tmp_path)
    ctl = _made(host)
    result = _result(ctl, song)
    dest = tmp_path / "eye (without drums).flac"
    assert ctl.export_song_without(dest)
    assert wait(lambda: ctl.state is result and host.notices())
    page = next(s for s in host.states() if isinstance(s, session.Exporting))
    assert (page.purpose, page.dest) == ("without", dest)
    made = paths.without_path(song)
    assert stems.exported == [(made, dest)] and runs == [("drums", song)]
    assert host.notices() == ["Saved “eye (without drums).flac”"]
    assert ctl.play_without()  # the cache has it now: no second separation
    assert wait(lambda: _ready(host)) and runs == [("drums", song)]


# --- the pieces ---


def test_the_cache_file_is_named_by_the_songs_content_and_the_instrument(tmp_path):
    env = {"XDG_CACHE_HOME": str(tmp_path / "cache")}
    song = tmp_path / "Song.ogg"
    song.write_bytes(b"first")
    drums = paths.without_path(song, env)
    assert drums.parent == tmp_path / "cache" / "stickler" / "without" and drums.suffix == ".wav"
    assert drums.stem == f"{paths.song_digest(song)}-drums"
    assert paths.without_path(song, env, instrument="piano") != drums
    song.write_bytes(b"another song at the same place")
    assert paths.without_path(song, env) != drums
    gone = tmp_path / "Gone.ogg"
    assert paths.without_path(gone, env).stem == f"{paths.score_path(gone, env).stem}-drums"


def test_the_job_without_a_stem_or_a_file_has_nothing_to_take_from_the_song(tmp_path):
    with pytest.raises(RuntimeError, match="stem"):
        exports.song_without_from(tmp_path / "s.flac", None, tmp_path / "m.wav", tmp_path / "m.wav")


def test_a_file_that_is_made_needs_no_separation(monkeypatch, tmp_path):
    made = tmp_path / "made.wav"
    made.write_bytes(b"made")

    def export(source, dest):
        dest.write_bytes(source.read_bytes())
        return dest

    monkeypatch.setattr(api, "export_drum_track", export)
    monkeypatch.setattr(api, "transcribe_song", lambda *a, **kw: pytest.fail("separated"))
    dest = tmp_path / "out.flac"
    token = api.CancelToken()
    assert exports.song_without(Path("s.flac"), "drums", made, dest, print, token) == dest
    assert exports.song_without(Path("s.flac"), "piano", made, made, print, token) == made
    assert dest.read_bytes() == b"made"


def test_the_separation_of_the_job_is_that_of_the_tracks_export(monkeypatch, tmp_path):
    calls = []
    stem = tmp_path / "s.wav"
    monkeypatch.setattr(api, "setup_adapters", lambda name, **kw: calls.append(("setup", name)))
    monkeypatch.setattr(
        api,
        "transcribe_song",
        lambda song, **kw: (
            calls.append(("drums", kw["drums"]))
            or api.SongTranscription(song, "fast", stem, [], [], [])
        ),
    )
    monkeypatch.setattr(api, "separate_piano", lambda s, **kw: calls.append(("piano",)) or stem)
    monkeypatch.setattr(api, "song_without", lambda song, st, dest: calls.append(("sub", st)))
    monkeypatch.setattr(Path, "is_file", lambda self: False)
    token, made = api.CancelToken(), tmp_path / "made.wav"
    exports.song_without(Path("s.flac"), "drums", made, made, print, token, setup=True)
    exports.song_without(Path("s.flac"), "piano", made, made, print, token, setup=True)
    assert calls == [
        ("setup", api.DRUM_TRACK_SEPARATOR),
        ("drums", True),
        ("sub", stem),
        ("setup", api.PIANO_SEPARATOR),
        ("piano",),
        ("sub", stem),
    ]


def test_a_song_without_its_stem_page_has_the_steps_of_the_track(tmp_path):
    result = _drums_result(tmp_path)
    page = session.song_without(result, tmp_path / "w.wav", "", setup=True, purpose="play")
    assert (page.purpose, page.instrument) == ("play", "drums")
    assert [r.id for r in page.steps][-1] == "separate" and len(page.steps) == 3
    plain = session.export_drums(result, tmp_path / "w.wav", setup=True)
    assert plain.purpose == "track" and dataclasses.replace(page, purpose="track", job=0) == (
        dataclasses.replace(plain, job=0)
    )
    piano = dataclasses.replace(result, instrument="piano")
    page = session.song_without(
        piano, tmp_path / "w.wav", "About 9 minutes", setup=False, purpose="without"
    )
    assert (page.instrument, page.purpose) == ("piano", "without")
    assert page.steps[-1].detail == "About 9 minutes"


def _drums_result(tmp_path):
    song = tmp_path / "eye.flac"
    state = session.open_song(song, session.Empty())
    t = api.SongTranscription(song, "fast", None, [], [], [])
    sheet = api.Notation(tmp_path / "e.musicxml", None, None, t, [], 109, (4, 4))
    return session.finished(state, state.job, api.SongInfo("Eye", "Survivor", 246.0), sheet)


# --- uncertain notes ---


def test_the_switch_for_uncertain_notes_is_remembered_for_every_song(host):
    ctl = _made(host)
    assert settings.load(settings.store_path()).uncertain_notes is True
    assert ctl.set_uncertain_notes(False)
    assert settings.load(settings.store_path()).uncertain_notes is False
    assert ctl.set_uncertain_notes(True)
    assert settings.load(settings.store_path()).uncertain_notes is True
    assert host.notices() == []


def test_a_switch_that_cannot_be_saved_says_so(monkeypatch, host):
    def full(store, **changes):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(settings, "update", full)
    assert not _made(host).set_uncertain_notes(False)
    assert host.notices() == ["The setting could not be saved: No space left on device"]


# --- the bridge ---


def _with_stems(monkeypatch, tmp_path, drums=True):
    FakeApi(monkeypatch)
    FakeSetup(monkeypatch, missing=())
    stems = Stems(monkeypatch, tmp_path, drums=drums)
    running = Running()
    running.send("open", path=str(tmp_path / "eye.flac"))
    running.until("result")
    return running, stems


def test_the_without_commands_need_a_result():
    running = Running()
    try:
        for cmd, args in (
            ("track_cost", {"purpose": "play"}),
            ("track_cost", {"purpose": "without"}),
            ("play_without", {}),
            ("export_track", {"dest": "/x.flac", "purpose": "without"}),
        ):
            assert running.send(cmd, **args)["error"]["code"] == "not_now", cmd
    finally:
        running.stop()


def test_the_bridge_says_the_cost_and_announces_the_file_with_an_event(monkeypatch, tmp_path):
    running, stems = _with_stems(monkeypatch, tmp_path, drums=False)
    try:
        assert running.send("track_cost", purpose="play") == {
            "id": 2,
            "ok": True,
            "minutes": 8,
            "text": DRUMS_MISSING + AT_ONCE,
            "download": False,
            "question": "Play Without the Drums?",
            "action": "Separate the Drums",
        }
        saving = running.send("track_cost", purpose="without")
        assert saving["text"] == DRUMS_MISSING
        assert (saving["question"], saving["action"]) == (
            "Save the Song Without the Drums?",
            "Choose Where to Save…",
        )
        assert running.send("track_cost", purpose="song")["error"]["code"] == "bad_argument"
        assert running.send("track_cost")["error"]["code"] == "bad_argument"
        stems.drums = tmp_path / "drums.wav"
        stems.drums.write_bytes(b"x")
        cost = running.send("track_cost", purpose="play")
        assert (cost["minutes"], cost["text"], cost["download"]) == (0, "", False)
        assert running.send("play_without") == {"id": 7, "ok": True}
        assert wait(lambda: running.events("without"))
        (event,) = running.events("without")
        made = str(paths.without_path(tmp_path / "eye.flac"))
        assert event == {
            "event": "without",
            "seq": event["seq"],
            "song": str(tmp_path / "eye.flac"),
            "instrument": "drums",
            "path": made,
        }
        assert Path(made).read_bytes() == b"without"
    finally:
        running.stop()


def test_the_bridge_saves_the_song_without_the_drums_and_shows_the_steps(monkeypatch, tmp_path):
    FakeApi(monkeypatch)
    FakeSetup(monkeypatch, missing=())
    Stems(monkeypatch, tmp_path, drums=False)
    Stems.separated(monkeypatch, tmp_path)
    running = Running()
    try:
        running.send("open", path=str(tmp_path / "eye.flac"))
        running.until("result")
        dest = tmp_path / "eye (without drums).flac"
        assert running.send("export_track", dest=str(dest), purpose="without")["ok"]
        assert wait(lambda: dest.is_file() and running.state()["kind"] == "result")
        page = next(s for s in running.states() if s["kind"] == "exporting")
        assert (page["purpose"], page["dest"]) == ("without", str(dest))
        assert running.send("export_track", purpose="without")["error"]["code"] == "bad_argument"
        assert running.send("export_track", dest=str(dest), purpose="play")["error"]["code"] == (
            "bad_argument"
        )
        assert running.events("without") == []
    finally:
        running.stop()


def _marking(monkeypatch):
    """FakeApi whose sheets carry one uncertain note."""
    fake = FakeApi(monkeypatch)
    plain = fake.notate

    def notate(*args, **kw):
        sheet = plain(*args, **kw)
        beats = [k * 0.5 for k in range(33)]
        notes = [(b * 2.0 + k * 0.5, 36 + (b % 2) * 2, 100) for b in range(8) for k in range(4)]
        marked = notation.engrave(
            notes, beats, beats[:-1:4], repeats=False, uncertain={(0.0, 36)}
        ).marked
        return dataclasses.replace(sheet, marked=marked)

    monkeypatch.setattr(api, "notate", notate)


def test_the_screen_pages_follow_the_switch_and_the_print_pages_never_do(monkeypatch, tmp_path):
    _marking(monkeypatch)
    running = Running()
    try:
        running.send("open", path=str(tmp_path / "eye.flac"))
        assert running.until("result")["has_uncertain"] is True

        def pale(reply):
            return len(re.findall(r'class="note uncertain"', reply["pages"][0]["svg"]))

        assert running.send("settings")["uncertain_notes"] is True
        assert pale(running.send("pages", width=800)) == 1
        assert running.send("set_uncertain_notes", on=False)["uncertain_notes"] is False
        assert running.send("settings")["uncertain_notes"] is False
        off = running.send("pages", width=800)
        assert pale(off) == 0 and "opacity=" not in off["pages"][0]["svg"]
        assert running.send("set_uncertain_notes", on=True)["uncertain_notes"] is True
        assert pale(running.send("pages", width=800)) == 1
        a4 = running.send("a4_pages")
        assert 'class="note uncertain"' not in json.dumps(a4) and "opacity=" not in json.dumps(a4)
        for bad in ({}, {"on": 1}, {"on": "yes"}):
            assert running.send("set_uncertain_notes", **bad)["error"]["code"] == "bad_argument"
    finally:
        running.stop()


def test_a_switch_that_cannot_be_saved_replies_with_the_value_still_stored(monkeypatch):
    def full(store, **changes):
        raise OSError(28, "No space left on device")

    running = Running()
    try:
        monkeypatch.setattr(settings, "update", full)
        reply = running.send("set_uncertain_notes", on=False)
        assert reply["uncertain_notes"] is True
        assert wait(lambda: running.events("notice"))
    finally:
        running.stop()


def test_a_sheet_without_marks_says_so(monkeypatch, tmp_path):
    FakeApi(monkeypatch)
    running = Running()
    try:
        running.send("open", path=str(tmp_path / "eye.flac"))
        assert running.until("result")["has_uncertain"] is False
        assert groove_score().marked is None
    finally:
        running.stop()


def test_the_question_before_a_separation_follows_what_the_file_is_for():
    assert without.words("drums", "play") == ("Play Without the Drums?", "Separate the Drums")
    assert without.words("piano", "play") == ("Play Without the Piano?", "Separate the Piano")
    save = "Choose Where to Save…"
    assert without.words("drums", "track") == ("Save the Drum Track?", save)
    assert without.words("piano", "track") == ("Save the Piano Track?", save)
    assert without.words("drums", "without") == ("Save the Song Without the Drums?", save)
    assert without.words("piano", "without") == ("Save the Song Without the Piano?", save)
    cost = controller.TrackCost(8, "It takes a while.", False)
    asked = without.question("drums", cost, "without")
    assert asked == without.Question("Save the Song Without the Drums?", "It takes a while.", save)
    assert without.question("drums", controller.TrackCost(0, "", False), "without") is None
