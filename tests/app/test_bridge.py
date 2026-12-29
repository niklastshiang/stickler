"""The bridge in process: its loop reads and writes in-memory streams; stickler.api is faked
(SPEC.md, module `core-bridge`, Testing)."""

import dataclasses
import gettext
import json
import queue
import threading
import time
from datetime import date
from pathlib import Path

import pytest
from fakes import FakeApi, FakePiano, FakeSetup, groove_score, wait

import stickler
from stickler import api
from stickler_app import backup, bridge, i18n, news, playback, recent, session, steps


class Stdin:
    """Lines sent by the test, as a pipe gives them; `close()` is the app going away."""

    def __init__(self):
        self._lines: queue.Queue[str | None] = queue.Queue()

    def send(self, line: str) -> None:
        self._lines.put(line + "\n")

    def close(self) -> None:
        self._lines.put(None)

    def __iter__(self):
        while (line := self._lines.get()) is not None:
            yield line


class Stdout:
    """Collects the lines; each must be one whole JSON object."""

    def __init__(self):
        self.text = ""
        self.lock = threading.Lock()

    def write(self, text: str) -> int:
        with self.lock:
            self.text += text
        return len(text)

    def flush(self) -> None:
        pass

    def lines(self) -> list[dict]:
        with self.lock:
            return [json.loads(line) for line in self.text.splitlines()]


class Running:
    """A bridge in a thread, with helpers to send commands and wait for lines."""

    def __init__(self):
        self.stdin, self.stdout = Stdin(), Stdout()
        self.bridge = bridge.Bridge(self.stdin, self.stdout)
        self.status: list[int] = []
        self.thread = threading.Thread(target=lambda: self.status.append(self.bridge.run()))
        self.thread.start()
        self._next = 0

    def send(self, cmd: str, **args) -> dict:
        """Sends a command and returns its reply."""
        self._next += 1
        ident = self._next
        self.stdin.send(json.dumps({"id": ident, "cmd": cmd, **args}))
        assert wait(lambda: self.reply(ident) is not None), f"no reply to {cmd}"
        return self.reply(ident)

    def reply(self, ident) -> dict | None:
        found = [line for line in self.stdout.lines() if "id" in line and line["id"] == ident]
        assert len(found) <= 1, "one reply per command"
        return found[0] if found else None

    def events(self, kind=None) -> list[dict]:
        events = [line for line in self.stdout.lines() if "event" in line]
        return [e for e in events if kind is None or e["event"] == kind]

    def states(self) -> list[dict]:
        return [e["state"] for e in self.events("state")]

    def state(self) -> dict:
        return self.states()[-1]

    def until(self, kind: str, seconds=5.0) -> dict:
        assert wait(lambda: self.states() and self.state()["kind"] == kind, seconds), (
            f"no {kind} state, last: {self.states()[-1:]}"
        )
        return self.state()

    def stop(self) -> None:
        self.stdin.close()
        self.thread.join(5)
        assert not self.thread.is_alive()


@pytest.fixture
def running():
    made = Running()
    yield made
    made.stop()


def test_the_bridge_says_hello_then_sends_the_state_and_the_recent_songs(running):
    assert wait(lambda: len(running.stdout.lines()) >= 3)
    hello, state, songs = running.stdout.lines()[:3]
    assert hello == {
        "event": "hello",
        "protocol": 1,
        "version": stickler.__version__,  # the release's number, not one frozen here
        "language": "en",
        "has_news": True,
    }
    assert state["event"] == "state" and state["seq"] == 1
    assert state["state"] == {
        "kind": "empty",
        "can_open": True,
        "can_cancel": False,
        "can_retry": False,
        "can_close": False,
        "can_export": False,
        "can_export_sheet": False,
        "can_export_track": False,
        "can_agree": False,
        "can_not_now": False,
        "can_retry_setup": False,
        "can_remove_models": False,
        "can_show_instrument": False,
    }
    assert songs == {"event": "recent", "seq": 2, "rows": []}


def test_quit_is_answered_and_ends_the_bridge_with_status_0(running):
    assert running.send("quit") == {"id": 1, "ok": True}
    running.thread.join(5)
    assert running.status == [0]


def test_the_end_of_stdin_ends_the_bridge(running):
    running.stdin.close()
    running.thread.join(5)
    assert running.status == [0]


@pytest.mark.parametrize(
    "line",
    ["not json", "[1, 2]", '{"cmd": "start"}', '{"id": true, "cmd": "start"}', '{"id": "1"}'],
)
def test_a_line_that_is_no_command_gets_bad_request_and_the_bridge_goes_on(running, line):
    running.stdin.send(line)
    assert wait(lambda: any(not x.get("ok", True) for x in running.stdout.lines()))
    (error,) = [x for x in running.stdout.lines() if "ok" in x]
    assert error == {
        "id": None,
        "ok": False,
        "error": {"code": "bad_request", "message": "The request could not be read."},
    }
    assert running.send("close")["ok"]


def test_blank_lines_are_skipped(running):
    running.stdin.send("   ")
    assert running.send("close") == {"id": 1, "ok": True}
    assert not [x for x in running.stdout.lines() if "ok" in x and x["id"] is None]


def test_a_command_without_its_id_still_gets_an_answer_with_it(running):
    running.stdin.send('{"id": 7, "cmd": 3}')
    assert wait(lambda: running.reply(7) is not None)
    assert running.reply(7)["error"]["code"] == "bad_request"


def test_an_unknown_command_and_a_wrong_argument_are_named(running):
    reply = running.send("dance")
    assert reply == {
        "id": 1,
        "ok": False,
        "error": {
            "code": "unknown_command",
            "message": "Stickler does not know the command “dance”.",
        },
    }
    for args in ({}, {"path": ""}, {"path": 3}):
        reply = running.send("open", **args)
        assert reply["error"] == {
            "code": "bad_argument",
            "message": "The value of “path” is not valid.",
        }


@pytest.mark.parametrize("cmd", ["agree", "not_now", "retry_setup", "cancel", "retry"])
def test_a_command_that_does_not_fit_the_state_gets_not_now(running, cmd):
    assert running.send(cmd)["error"] == {
        "code": "not_now",
        "message": "This is not possible right now.",
    }
    assert running.state()["kind"] == "empty"


def test_a_song_becomes_a_result_with_events_in_order(monkeypatch, tmp_path):
    FakeApi(monkeypatch)
    running = Running()
    try:
        song = tmp_path / "Eye.flac"
        assert running.send("open", path=str(song)) == {"id": 1, "ok": True}
        result = running.until("result")
        assert result["title"] == "Eye of the Tiger"
        assert result["subtitle"] == "Survivor · ♩ = 109 · 4/4"
        assert result["tempo"] == 109 and result["meter"] == [4, 4]
        assert result["seconds"] == 246.0 and result["artist"] == "Survivor"
        assert Path(result["musicxml"]).is_file()
        assert result["corrections"] == {
            "tempo": "normal",
            "beats_per_bar": None,
            "first_downbeat": None,
            "simplify": True,
            "repeats": True,
            "divided_in": None,
        }
        assert result["dotted"] is False and result["controls"]["divided_in"] == 0
        assert not result["correcting"]
        assert result["can_export"] and result["can_close"] and not result["can_cancel"]
        analysing = [s for s in running.states() if s["kind"] == "analysing"]
        assert analysing[0]["name"] == "Eye" and analysing[0]["can_cancel"]
        assert [r["id"] for r in analysing[0]["steps"]] == ["transcribe", "beats", "engrave"]
        assert analysing[0]["steps"][0] == {
            "id": "transcribe",
            "label": "Detect the hits",
            "detail": "Kick, snare, toms, hi-hat, cymbals",
            "state": "waiting",
            "progress": None,
        }
        assert wait(lambda: len(running.events("recent")) == 2)
        assert running.events("recent")[-1]["rows"][0]["title"] == "Eye of the Tiger"
        seqs = [e["seq"] for e in running.events() if e["event"] != "hello"]
        assert seqs == list(range(1, len(seqs) + 1))
        assert running.send("close")["ok"]
        assert running.state()["kind"] == "empty"
    finally:
        running.stop()


def test_cancel_goes_back_at_once_and_stops_the_job(monkeypatch, tmp_path):
    fake = FakeApi(monkeypatch, hold=True)
    running = Running()
    try:
        running.send("open", path=str(tmp_path / "eye.flac"))
        assert wait(lambda: fake.runs)
        assert running.send("cancel") == {"id": 2, "ok": True}
        assert running.state()["kind"] == "empty"
        assert wait(lambda: fake.cancelled, seconds=1)
    finally:
        running.stop()


def test_stdin_closing_during_an_analysis_cancels_it_and_ends_the_bridge(monkeypatch, tmp_path):
    fake = FakeApi(monkeypatch, hold=True)
    running = Running()
    running.send("open", path=str(tmp_path / "eye.flac"))
    assert wait(lambda: fake.runs)
    start = time.monotonic()
    running.stop()
    assert fake.cancelled and running.status == [0]
    assert time.monotonic() - start < bridge.QUIT_WAIT


def test_a_failed_analysis_can_be_tried_again(monkeypatch, tmp_path):
    fake = FakeApi(monkeypatch)
    fake.error = RuntimeError("adtof (exit 1): out of memory")
    running = Running()
    try:
        running.send("open", path=str(tmp_path / "eye.flac"))
        failed = running.until("failed")
        assert failed["reason"] == "analysis" and failed["title"] == "The Analysis Failed"
        assert failed["details"] == "adtof (exit 1): out of memory"
        assert failed["can_retry"] and failed["name"] == "eye"
        fake.error = None
        assert running.send("retry")["ok"]
        running.until("result")
    finally:
        running.stop()


def test_the_first_start_asks_then_downloads(monkeypatch):
    fake = FakeSetup(monkeypatch, hold=True)
    running = Running()
    try:
        assert running.send("start")["ok"]
        consent = running.until("consent")
        assert consent["song"] is None and consent["can_agree"] and consent["can_not_now"]
        assert consent["total_size"] == "1.8 GB"
        assert consent["check_updates"] is True  # the box on the welcome page, ticked at first
        assert consent["models"][0] == {
            "id": "adtof",
            "name": "ADTOF",
            "does": "detects the hits",
            "licence": "Its trained model is free for non-commercial use only (CC BY-NC-SA 4.0).",
            "size": "0.9 GB",
        }
        assert running.send("agree", check_updates=False)["ok"]
        from stickler_app import settings

        chosen = settings.load(settings.store_path())
        assert (chosen.check_updates, chosen.updates_asked) == (False, True)
        setting_up = running.until("setting_up")
        assert setting_up["can_cancel"] and setting_up["song"] is None
        assert setting_up["steps"][0]["label"] == "Download the programs for ADTOF"
        fake.release.set()
        assert wait(lambda: running.state()["kind"] == "empty" and fake.done)
    finally:
        running.stop()


def test_a_failed_download_names_the_server_and_can_be_tried_again(monkeypatch):
    from stickler_app import settings

    settings.update(settings.store_path(), setup_agreed=True)
    FakeSetup(monkeypatch, missing=("beat_this",), fail="weights:beat_this")
    running = Running()
    try:
        running.send("start")
        failed = running.until("setup_failed")
        assert failed["step"] == "weights:beat_this"
        assert failed["server"] == "JKU Linz (cloud.cp.jku.at) and Stickler’s copy (github.com)"
        assert failed["details"] == "Beat This! model not downloaded. JKU Linz: 500"
        assert failed["can_retry_setup"] and failed["can_not_now"]
        assert running.send("retry_setup")["ok"]
        assert wait(lambda: running.state()["kind"] == "empty")
        running.send("start")
        assert running.send("not_now")["error"]["code"] == "not_now"
    finally:
        running.stop()


def test_a_notice_reaches_the_app(monkeypatch):
    def broken(*a, **kw):
        raise RuntimeError("uv not found")

    monkeypatch.setattr(api, "mode_ready", broken)
    running = Running()
    try:
        running.send("start")
        assert wait(lambda: running.events("notice"))
        (notice,) = running.events("notice")
        assert notice["text"] == "Could not check the models: uv not found"
        assert notice["opens"] is None and notice["seq"] == 3
    finally:
        running.stop()


def test_the_recent_songs_are_sent_with_their_rows(tmp_path):
    there = tmp_path / "there.flac"
    there.write_bytes(b"x")
    recent.save(recent.store_path(), [recent.opened_now(there, "There", "Band")])
    running = Running()
    try:
        assert wait(lambda: running.events("recent"))
        assert running.events("recent")[0]["rows"] == [
            {
                "path": str(there),
                "title": "There",
                "detail": "Band · opened today",
                "missing": False,
            }
        ]
    finally:
        running.stop()


# the states the commands of Task 103 do not reach yet, encoded directly


def _notation(tmp_path) -> api.Notation:
    score = tmp_path / "eye.musicxml"
    score.write_text(groove_score().musicxml, encoding="utf-8")
    t = api.SongTranscription(tmp_path / "eye.flac", "fast", None, [], [], [])
    return api.Notation(score, None, None, t, [], 54, (3, 4))


def test_an_export_a_correction_and_a_failed_export_are_encoded(tmp_path):
    song = tmp_path / "eye.flac"
    info = api.SongInfo("Eye of the Tiger", "", 246.0)
    result = session.Result(song, info, _notation(tmp_path))
    exporting = session.export_drums(result, tmp_path / "drums.flac", setup=False)
    encoded = bridge.encode(exporting)
    assert encoded["kind"] == "exporting" and encoded["can_cancel"]
    assert encoded["title"] == "Eye of the Tiger" and encoded["subtitle"] == "♩ = 54 · 3/4"
    assert encoded["dest"] == str(tmp_path / "drums.flac")
    assert [r["id"] for r in encoded["steps"]] == ["separate"]

    correcting = session.correct(result, api.Corrections(tempo="half"))
    encoded = bridge.encode(correcting, remove_models=True)
    assert encoded["correcting"] and encoded["corrections"]["tempo"] == "half"
    assert encoded["can_remove_models"]

    failed = session.failed(exporting, exporting.job, RuntimeError("disk full"))
    encoded = bridge.encode(failed)
    assert encoded["reason"] == "export" and not encoded["can_retry"]


def test_a_result_says_whether_and_why_its_sheet_is_empty(tmp_path):
    """SPEC.md "Say why a sheet is empty": the apps draw its page from `empty` alone; an empty
    sheet has no corrections to show and no PDF or MusicXML to export, but its drum track."""
    song = tmp_path / "eye.flac"
    info = api.SongInfo("Eye of the Tiger", "", 246.0)
    full = bridge.encode(session.Result(song, info, _notation(tmp_path)))
    assert full["empty"] is None and full["controls"] is not None and full["can_export_sheet"]
    for reason in ("no_drums", "no_beat"):
        silent = dataclasses.replace(_notation(tmp_path), empty=reason)
        encoded = bridge.encode(session.Result(song, info, silent))
        assert encoded["empty"]["reason"] == reason and encoded["controls"] is None
        assert encoded["subtitle"] == ""  # no artist, and no tempo or meter: none was heard
        assert encoded["can_export"] and not encoded["can_export_sheet"]
        assert encoded["bars"] == []


def test_a_running_download_says_how_much_it_has(tmp_path):
    state = session.start_setup(("environment:adtof", "weights:beat_this"))
    running_row = steps.row("environment:adtof", "running")
    state = session.SettingUp((running_row, *state.steps[1:]), state.job, grown=650_000_000)
    rows = bridge.encode(state)["steps"]
    assert rows[0]["detail"] == "650 MB of 900 MB"
    assert rows[0]["progress"] == pytest.approx(650 / 900) and rows[1]["progress"] is None
    assert rows[1]["detail"] == "Once; later songs use it too"  # waiting: its line stays


def test_every_state_kind_is_encoded():
    assert set(bridge.KINDS) == set(bridge.ENCODERS)
    assert len(set(bridge.KINDS.values())) == len(bridge.KINDS)


# the lines going out


def test_a_full_queue_keeps_only_the_newest_states_and_every_other_line(monkeypatch):
    monkeypatch.setattr(bridge, "QUEUE_STATES", 3)
    box = bridge.Outbox()
    box.put("line", "hello")
    for n in range(5):
        box.put("state", n)
        box.put("notice", f"n{n}")
    box.close()
    taken = []
    while (item := box.take()) is not None:
        taken.append(item)
    assert [i for k, i in taken if k == "state"] == [2, 3, 4]
    assert [i for k, i in taken if k == "notice"] == ["n0", "n1", "n2", "n3", "n4"]
    assert taken[0] == ("line", "hello")


def test_a_line_that_cannot_be_written_is_logged_and_the_bridge_goes_on(caplog):
    class Gone(Stdout):
        def write(self, text):
            raise BrokenPipeError(32, "Broken pipe")

    stdin = Stdin()
    stdin.send('{"id": 1, "cmd": "quit"}')
    assert bridge.Bridge(stdin, Gone()).run() == 0
    assert "could not write a line" in caplog.text


def test_hello_names_the_language_the_bridge_speaks(monkeypatch):
    class German(gettext.NullTranslations):
        def info(self):
            return {"language": "de"}

        def gettext(self, message):
            return {"This is not possible right now.": "Das geht gerade nicht."}.get(
                message, message
            )

    monkeypatch.setattr(i18n, "_translation", German())
    assert bridge.hello()["language"] == "de"
    running = Running()
    try:
        assert running.send("cancel")["error"]["message"] == "Das geht gerade nicht."
    finally:
        running.stop()


# the commands of Task 104


def _with_result(monkeypatch, tmp_path) -> Running:
    FakeApi(monkeypatch)
    running = Running()
    running.send("open", path=str(tmp_path / "eye.flac"))
    running.until("result")
    return running


@pytest.mark.parametrize(
    ("cmd", "args"),
    [
        ("pages", {"width": 800}),
        ("a4_pages", {}),
        ("export_musicxml", {"dest": "/x.musicxml"}),
        ("track_cost", {"purpose": "track"}),
        ("export_track", {"dest": "/x.flac", "purpose": "track"}),
        ("file_names", {}),
        ("remove_models", {"everything": False}),
    ],
)
def test_the_result_commands_need_a_result(running, cmd, args):
    assert running.send(cmd, **args)["error"]["code"] == "not_now"


def test_the_names_of_the_files_come_from_the_core(monkeypatch, tmp_path):
    running = _with_result(monkeypatch, tmp_path)
    try:
        assert running.send("file_names") == {
            "id": 2,
            "ok": True,
            "musicxml": "eye.musicxml",
            "pdf": "eye.pdf",
            "track": "eye (drums).flac",
            "without": "eye (without drums).flac",
        }
        name = running.send("backup_name")["name"]
        assert name == backup.file_name(date.today())
    finally:
        running.stop()


def test_the_states_carry_their_words(tmp_path):
    song = tmp_path / "eye.flac"
    consent = bridge.encode(session.consent(("adtof", "beat_this")))
    assert consent["heading"] == "Welcome to Stickler"
    assert consent["intro"].startswith("To hear the drums, Stickler needs 2 trained models.")
    assert consent["note"].startswith("By downloading, you accept that ADTOF")
    piano = bridge.encode(session.Consent(("transkun",), instrument="piano"))
    assert piano["heading"] == "The Piano Needs One More Model" and "10 minutes" in piano["note"]
    analysing = bridge.encode(session.open_song(song, session.Empty()))
    assert (analysing["heading"], analysing["text"]) == (
        "Writing the Drum Part",
        "Takes about 15 seconds",
    )
    setting_up = bridge.encode(session.start_setup(("environment:adtof",)))
    assert setting_up["heading"] == "Downloading the Models"
    assert setting_up["text"].endswith("the next time you open it.")


def test_the_pages_come_as_svg_with_their_bars(monkeypatch, tmp_path):
    from stickler_app import settings

    running = _with_result(monkeypatch, tmp_path)
    try:
        reply = running.send("pages", width=800)
        assert reply["zoom"] == 1.0
        (page,) = reply["pages"]
        assert page["svg"].startswith("<svg") and page["width"] == 800.0
        assert [b["bar"] for b in page["bars"]] == list(range(1, 9))
        assert set(page["bars"][0]) == {"bar", "x", "y", "width", "height"}
        settings.update(settings.store_path(), zoom=2.0)
        larger = running.send("pages", width=800)  # the stored note size
        assert larger["zoom"] == 2.0 and larger["pages"][0]["height"] > page["height"]
        assert running.send("pages", width=800, zoom=9)["zoom"] == 3.0  # clamped
        for bad in (
            {},
            {"width": 0},
            {"width": "800"},
            {"width": True},
            {"width": 800, "zoom": -1},
        ):
            assert running.send("pages", **bad)["error"]["code"] == "bad_argument"

        a4 = running.send("a4_pages")
        assert a4["title"] == "Eye of the Tiger"
        assert [(p["width"], p["height"]) for p in a4["pages"]] == [(1050.0, 1485.0)]
    finally:
        running.stop()


def test_a_sheet_without_notes_is_neither_printed_nor_saved(monkeypatch, tmp_path):
    FakeApi(monkeypatch).empty = "no_beat"
    running = Running()
    try:
        running.send("open", path=str(tmp_path / "tone.wav"))
        result = running.until("result")
        assert result["empty"] == {
            "reason": "no_beat",
            "title": "No Beat Found",
            "description": "Stickler heard drums, but no steady beat to write them on, as in a "
            "test tone or a song without a pulse.",
        }
        assert not result["can_export_sheet"]
        assert running.send("a4_pages")["error"]["code"] == "not_now"
        dest = tmp_path / "tone.musicxml"
        assert running.send("export_musicxml", dest=str(dest))["error"]["code"] == "not_now"
        assert running.send("correct", tempo="half")["error"]["code"] == "not_now"
        assert not dest.exists()
    finally:
        running.stop()


def test_the_musicxml_is_saved_and_a_notice_offers_to_open_it(monkeypatch, tmp_path):
    running = _with_result(monkeypatch, tmp_path)
    try:
        dest = tmp_path / "out" / "eye.musicxml"
        assert running.send("export_musicxml", dest=str(dest)) == {"id": 2, "ok": True}
        assert dest.is_file()
        assert wait(lambda: running.events("notice"))
        notice = running.events("notice")[-1]
        assert notice["text"] == "Saved “eye.musicxml”" and notice["opens"] == str(dest)
        assert running.send("export_musicxml")["error"]["code"] == "bad_argument"
    finally:
        running.stop()


def test_the_drum_track_says_its_cost_then_is_saved(monkeypatch, tmp_path):
    running = _with_result(monkeypatch, tmp_path)
    FakeSetup(monkeypatch, missing=())
    stem = tmp_path / "stem.wav"
    stem.write_bytes(b"RIFF")

    def transcribe(song, *, drums, progress, cancel, adapters_root, cache_dir):
        return api.SongTranscription(song, "fast", stem, [], [], [])

    def export(source, dest):
        dest.write_bytes(source.read_bytes())
        return dest

    monkeypatch.setattr(api, "transcribe_song", transcribe)
    monkeypatch.setattr(api, "export_drum_track", export)
    try:
        cost = running.send("track_cost", purpose="track")
        assert cost == {
            "id": 2,
            "ok": True,
            "minutes": 8,
            "text": "Separating the drums takes about 8 minutes on this computer.",
            "download": False,
            "question": "Save the Drum Track?",
            "action": "Choose Where to Save…",
        }
        dest = tmp_path / "drums.flac"
        assert running.send("export_track", dest=str(dest), purpose="track")["ok"]
        assert wait(lambda: dest.is_file() and running.state()["kind"] == "result")
        assert any(s["kind"] == "exporting" for s in running.states())
    finally:
        running.stop()


def test_a_recent_song_can_be_forgotten(tmp_path):
    gone = tmp_path / "gone.flac"
    recent.save(recent.store_path(), [recent.opened_now(gone, "Gone", "")])
    running = Running()
    try:
        assert running.send("forget_recent", path=str(gone))["ok"]
        assert wait(lambda: len(running.events("recent")) == 2)
        assert running.events("recent")[-1]["rows"] == []
    finally:
        running.stop()


def test_the_note_size_is_set_stepped_and_remembered(running):
    from stickler_app import settings

    assert running.send("settings") == {
        "id": 1,
        "ok": True,
        "appearance": "system",
        "zoom": 1.0,
        "song_volume": 0.7,
        "hits_volume": 1.0,
        "setup_agreed": False,
        "check_updates": False,
        "update_shown": "0",
        "updates_asked": False,
        "notation_style": "compact",
        "piano_agreed": False,
        "uncertain_notes": True,
        "corrections_shown": False,
        "whats_new": True,
        "news_seen": "0",
        "percent": "100%",
    }
    assert running.send("zoom_in")["zoom"] == 1.25
    assert running.send("zoom_in")["percent"] == "156%"
    assert running.send("zoom_out")["zoom"] == 1.25
    assert running.send("set_zoom", zoom=9)["zoom"] == 3.0
    assert running.send("actual_size") == {"id": 6, "ok": True, "zoom": 1.0, "percent": "100%"}
    assert running.send("set_zoom", zoom=0.6)["zoom"] == 0.6
    assert settings.load(settings.store_path()).zoom == 0.6
    assert running.send("set_zoom", zoom="big")["error"]["code"] == "bad_argument"


def test_a_note_size_that_cannot_be_saved_still_holds(monkeypatch, running, caplog):
    from stickler_app import settings

    def read_only(store, **changes):
        raise OSError(30, "Read-only file system")

    monkeypatch.setattr(settings, "update", read_only)
    assert running.send("zoom_in")["zoom"] == 1.25
    assert "could not be saved" in caplog.text


def test_removal_sizes_come_with_the_dialogs_texts(running):
    reply = running.send("removal_sizes")  # from the checkout nothing is removed
    assert reply == {
        "id": 1,
        "ok": True,
        "models": 0,
        "everything": 0,
        "models_text": "This frees 0 MB. Stickler asks before it downloads the models again.",
        "everything_text": "This frees 0 MB. Stickler asks before it downloads the models again.",
    }


def test_an_installed_app_removes_its_models(monkeypatch, tmp_path):
    from stickler_app import paths

    monkeypatch.setenv("STICKLER_PACKAGED", "macos")
    weights = paths.data_home() / "adapters" / "beats" / "beat_this" / "weights"
    weights.mkdir(parents=True)
    (weights / "model.ckpt").write_bytes(b"x" * 2_000_000)
    running = Running()
    try:
        assert wait(lambda: running.states())
        assert running.state()["can_remove_models"]
        sizes = running.send("removal_sizes")
        assert sizes["models"] == 2_000_000 and sizes["models_text"].startswith("This frees 2 MB.")
        assert running.send("remove_models")["error"]["code"] == "bad_argument"
        assert running.send("remove_models", everything=False)["ok"]
        assert wait(lambda: running.events("notice"))
        assert running.events("notice")[-1]["text"] == "The downloaded models are removed"
        assert not weights.exists()
    finally:
        running.stop()


def test_a_command_that_fails_unforeseen_gets_internal_and_the_bridge_goes_on(
    monkeypatch, running, caplog
):
    from stickler_app import controller

    def broken(self):
        raise KeyError("adtof")

    monkeypatch.setattr(controller.Controller, "start", broken)
    assert running.send("start")["error"] == {
        "code": "internal",
        "message": "Something went wrong inside Stickler.",
    }
    assert "command start failed" in caplog.text and "KeyError" in caplog.text
    assert running.send("close")["ok"]


def test_close_song_fits_only_while_a_song_is_in_the_window():
    song, failed = Path("eye.flac"), "analysis"
    with_song = (
        session.Analysing(song, (), 1, session.Empty()),
        session.Failed(song, failed, "Failed", "", "", session.Empty()),
    )
    without = (
        session.Empty(),
        session.Consent(("adtof",)),
        session.SettingUp((), 1),
        session.SetupFailed((), "weights:adtof", "", ("adtof",)),
    )
    for state in with_song:
        assert bridge.can(state, remove_models=False)["can_close"], state
    for state in without:
        assert not bridge.can(state, remove_models=False)["can_close"], state


# Back Up… and Restore Backup… for the Mac app (SPEC.md "Release 10 (proposed): keep and remove")


def test_a_backup_is_made_summed_up_and_restored_over_the_bridge(monkeypatch, tmp_path):
    from stickler_app import recent

    monkeypatch.setenv("STICKLER_PACKAGED", "macos")
    recent.save(recent.store_path(), [recent.opened_now(tmp_path / "a.flac", "A", "", "abc")])
    running = Running()
    try:
        assert wait(lambda: running.states())
        dest = tmp_path / "b.zip"
        assert running.send("back_up", dest=str(dest))["ok"]
        assert wait(lambda: running.events("notice"))
        assert running.events("notice")[-1]["text"] == "Backup saved"
        summary = running.send("backup_summary", src=str(dest))
        assert summary["ok"] and summary["songs"] == 0 and summary["created"]
        assert (
            summary["text"].startswith("Made on ")
            and "the settings are replaced" in summary["text"]
        )
        recent.store_path().unlink()
        assert running.send("restore", src=str(dest))["ok"]
        assert wait(lambda: len(running.events("notice")) == 2)
        assert running.events("notice")[-1]["text"] == "Backup restored"
        assert wait(lambda: running.events("recent") and running.events("recent")[-1]["rows"])
    finally:
        running.stop()


def test_a_file_that_is_no_backup_is_refused_with_its_reason(running, tmp_path):
    bad = tmp_path / "bad.zip"
    bad.write_text("hello", encoding="utf-8")
    reply = running.send("backup_summary", src=str(bad))
    assert reply["error"]["code"] == "not_a_backup"
    assert reply["error"]["message"].startswith("This is no Stickler backup:")
    assert running.send("back_up")["error"]["code"] == "bad_argument"


# Uninstall Stickler… for the Mac app (SPEC.md "Release 10 (proposed): keep and remove", B)


def test_the_mac_app_uninstalls_its_data_over_the_bridge_and_is_told_when_it_is_gone(
    monkeypatch, tmp_path
):
    from stickler_app import paths, settings

    monkeypatch.setenv("STICKLER_PACKAGED", "macos")
    weights = paths.data_home() / "adapters" / "beats" / "beat_this" / "weights"
    weights.mkdir(parents=True)
    (weights / "model.ckpt").write_bytes(b"x" * 2_000_000)
    settings.update(settings.store_path(), zoom=1.25)
    running = Running()
    try:
        assert wait(lambda: running.states())
        sizes = running.send("uninstall_sizes")
        assert sizes["keep"] >= 2_000_000 and sizes["everything"] >= sizes["keep"]
        assert sizes["keep_text"].startswith("This removes Stickler and frees 2 MB.")
        assert running.send("uninstall")["error"]["code"] == "bad_argument"
        assert running.send("uninstall", everything=False)["ok"]  # the reply: all is gone
        assert not weights.exists()
        assert settings.load(settings.store_path()).zoom == 1.25  # kept: the box not ticked
    finally:
        running.stop()


def test_nothing_is_written_again_once_stickler_is_uninstalled(monkeypatch, tmp_path):
    """Review of 2026-12-07: a zoom or a volume sent while the core removed the folders ran
    after it and wrote the settings anew, with "everything" chosen."""
    from stickler_app import paths, settings

    monkeypatch.setenv("STICKLER_PACKAGED", "macos")
    settings.update(settings.store_path(), zoom=1.25)
    running = Running()
    try:
        assert wait(lambda: running.states())
        assert running.send("uninstall", everything=True)["ok"]
        for command, fields in (
            ("zoom_in", {}),
            ("set_check_updates", {"on": True}),
            ("open", {"path": str(tmp_path / "song.flac")}),
        ):
            assert running.send(command, **fields)["error"]["code"] == "not_now"
        assert running.state()["can_remove_models"] is False
    finally:
        running.stop()
    assert not settings.store_path().exists() and not paths.data_home().exists()


def test_a_removal_that_fails_says_why_and_names_the_folder(monkeypatch, tmp_path):
    """Found on Windows (2026-11-30): a folder that could not be removed was "Something went
    wrong inside Stickler", and the app said nothing lasting."""
    from stickler_app import uninstall

    monkeypatch.setenv("STICKLER_PACKAGED", "macos")

    def refused(_plan, _env=None):
        raise OSError(145, "The directory is not empty", str(tmp_path / "python"))

    monkeypatch.setattr(uninstall, "remove", refused)
    running = Running()
    try:
        assert wait(lambda: running.states())
        error = running.send("uninstall", everything=True)["error"]
        assert error["code"] == "not_removed"
        assert error["message"] == (
            f"Stickler could not be uninstalled: The directory is not empty: {tmp_path / 'python'}"
        )
        assert running.send("zoom_in")["ok"]  # the app goes on
        assert wait(lambda: running.state()["can_remove_models"])
    finally:
        running.stop()


def test_from_the_checkout_nothing_is_uninstalled(running):
    assert running.send("uninstall", everything=True)["error"]["code"] == "not_now"


# playback for the Mac app (SPEC.md "Mac playback", scope 1)


def test_a_result_carries_its_bars_in_played_order_and_its_clicks(monkeypatch, tmp_path):
    from stickler_app import paths

    running = _with_result(monkeypatch, tmp_path)
    try:
        result = running.state()
        assert result["clicks"] is None  # the fake analysis writes no clicks
        assert len(result["bars"]) == 8
        assert result["bars"][0] == {"start": 0.0, "end": 2.0, "bar": 1, "label": "Bar 1 of 8"}
        assert result["bars"][7]["label"] == "Bar 8 of 8"
        clicks = paths.hits_path(tmp_path / "eye.flac")
        clicks.parent.mkdir(parents=True)
        clicks.write_bytes(b"RIFF")
        running.send("close")
        running.send("open", path=str(tmp_path / "eye.flac"))
        assert running.until("result")["clicks"] == str(clicks)
    finally:
        running.stop()


def test_jump_and_step_give_the_time_to_go_to(monkeypatch, tmp_path):
    running = _with_result(monkeypatch, tmp_path)
    try:
        assert running.send("jump", bar=3, at=0.5)["seconds"] == 4.0
        assert running.send("jump", bar=9, at=0.5)["seconds"] is None  # not in the song
        assert running.send("jump", bar=0, at=0)["seconds"] is None  # no pickup bar
        assert running.send("step", at=5.0, by=1)["seconds"] == 6.0
        assert running.send("step", at=5.0, by=-1)["seconds"] == 2.0
        assert running.send("step", at=0, by=-3)["seconds"] == 0.0
        for cmd, bad in (
            ("jump", {"at": 1.0}),
            ("jump", {"bar": "3", "at": 1.0}),
            ("jump", {"bar": -1, "at": 1.0}),
            ("jump", {"bar": True, "at": 1.0}),
            ("jump", {"bar": 3, "at": -1}),
            ("jump", {"bar": 3, "at": float("inf")}),
            ("step", {"at": 1.0}),
            ("step", {"at": 1.0, "by": 1.5}),
            ("step", {"by": 1}),
        ):
            assert running.send(cmd, **bad)["error"]["code"] == "bad_argument", (cmd, bad)
    finally:
        running.stop()


@pytest.mark.parametrize(
    ("cmd", "args"),
    [("jump", {"bar": 1, "at": 0}), ("step", {"at": 0, "by": 1}), ("playable", {})],
)
def test_the_playback_commands_need_a_result(running, cmd, args):
    assert running.send(cmd, **args)["error"]["code"] == "not_now"


def test_volumes_are_remembered_and_answered_as_the_gains_to_play(running):
    from stickler_app import settings

    assert running.send("volumes", hear="both") == {"id": 1, "ok": True, "song": 0.7, "hits": 1.0}
    assert running.send("volumes", hear="hits", song=0.4)["song"] == 0.0
    stored = settings.load(settings.store_path())
    assert (stored.song_volume, stored.hits_volume) == (0.4, 1.0)
    reply = running.send("volumes", hear="song", song=0.5, hits=0)
    assert (reply["song"], reply["hits"]) == (0.5, 0.0)
    assert settings.load(settings.store_path()).hits_volume == 0.0
    assert running.send("settings")["song_volume"] == 0.5
    for bad in (
        {},
        {"hear": "drums"},
        {"hear": "both", "song": 1.5},
        {"hear": "both", "hits": -0.1},
        {"hear": "both", "song": "loud"},
        {"hear": "both", "song": False},
    ):
        assert running.send("volumes", **bad)["error"]["code"] == "bad_argument", bad


def test_volumes_that_cannot_be_saved_still_play(monkeypatch, running, caplog):
    from stickler_app import settings

    def read_only(store, **changes):
        raise OSError(30, "Read-only file system")

    monkeypatch.setattr(settings, "update", read_only)
    reply = running.send("volumes", hear="both", song=0.2, hits=0.3)
    assert (reply["song"], reply["hits"]) == (0.2, 0.3)
    assert "volumes could not be saved" in caplog.text


def test_a_song_the_mac_cannot_play_is_decoded_once(monkeypatch, tmp_path):
    from stickler_app import paths, playback

    made: list[Path] = []

    def decode(song, dest):
        made.append(dest)
        return dest

    monkeypatch.setattr(playback, "playable", decode)
    running = _with_result(monkeypatch, tmp_path)
    try:
        reply = running.send("playable")
        assert reply["path"] == str(paths.playable_path(tmp_path / "eye.flac"))
        assert made == [paths.playable_path(tmp_path / "eye.flac")]
    finally:
        running.stop()


def test_as_is_gives_the_file_to_play_by_the_cores_rule(monkeypatch, tmp_path):
    from stickler_app import playback

    asked: list[Path] = []

    def rule(song, env=None):
        asked.append(song)
        return tmp_path / "copy.flac"

    monkeypatch.setattr(playback, "sound_file", rule)
    running = _with_result(monkeypatch, tmp_path)
    try:
        assert running.send("playable", as_is=True)["path"] == str(tmp_path / "copy.flac")
        assert asked == [tmp_path / "eye.flac"]
        for bad in ("yes", 1, None):
            assert running.send("playable", as_is=bad)["error"]["code"] == "bad_argument"
    finally:
        running.stop()


def test_the_copy_is_made_off_the_command_loop_so_other_commands_are_answered(
    monkeypatch, tmp_path
):
    from stickler_app import playback

    release = threading.Event()

    def slow(song, env=None):
        release.wait(10)
        return tmp_path / "copy.flac"

    monkeypatch.setattr(playback, "sound_file", slow)
    running = _with_result(monkeypatch, tmp_path)
    try:
        running._next += 1
        waiting = running._next
        running.stdin.send(json.dumps({"id": waiting, "cmd": "playable", "as_is": True}))
        # while the copy is made: a command is answered, the song's state still comes
        assert running.send("volumes", hear="both")["ok"] is True
        assert running.reply(waiting) is None
        release.set()
        assert wait(lambda: running.reply(waiting) is not None)
        assert running.reply(waiting) == {
            "id": waiting,
            "ok": True,
            "path": str(tmp_path / "copy.flac"),
        }
    finally:
        release.set()
        running.stop()


def test_as_is_leaves_a_format_the_players_read_where_it_is(monkeypatch, tmp_path):
    running = _with_result(monkeypatch, tmp_path)  # eye.flac
    try:
        assert running.send("playable", as_is=True)["path"] == str(tmp_path / "eye.flac")
        assert running.send("playable", as_is=False)["error"]["code"] == "not_playable"
    finally:
        running.stop()


def test_as_is_refuses_an_mp3_that_cannot_be_decoded(monkeypatch, tmp_path):
    from stickler_app import playback

    def failing(song, env=None):
        raise RuntimeError("ffmpeg cannot decode eye.flac: No space left on device")

    monkeypatch.setattr(playback, "sound_file", failing)
    running = _with_result(monkeypatch, tmp_path)
    try:
        error = running.send("playable", as_is=True)["error"]
        assert error["code"] == "not_playable"
        assert error["message"].startswith("“eye.flac” cannot be played.")
    finally:
        running.stop()


def test_a_song_that_cannot_be_decoded_is_refused_with_the_reason(monkeypatch, tmp_path):
    running = _with_result(monkeypatch, tmp_path)  # eye.flac does not exist
    try:
        error = running.send("playable")["error"]
        assert error["code"] == "not_playable"
        assert error["message"].startswith("“eye.flac” cannot be played.")
    finally:
        running.stop()


# corrections for the Mac app (SPEC.md "Mac corrections", scope 1)


def test_a_result_carries_what_the_corrections_controls_show_and_its_sheet(monkeypatch, tmp_path):
    running = _with_result(monkeypatch, tmp_path)
    try:
        result = running.state()
        assert result["controls"] == {
            "tempo": "normal",
            "beats_per_bar": 4,
            "fewer": True,
            "more": True,
            "first_one": 1,
            "first_one_label": "Beat 1",
            "earlier": False,
            "later": True,
            "simplify": True,
            "repeats": True,
            "corrected": False,
            "divided_in": 0,
        }
        assert isinstance(result["sheet"], int)
    finally:
        running.stop()


def test_a_correction_shows_at_once_and_its_sheet_follows(monkeypatch, tmp_path):
    running = _with_result(monkeypatch, tmp_path)
    try:
        first = running.state()
        seen = len(running.states())
        assert running.send("correct", tempo="half") == {"id": 2, "ok": True}
        started = running.states()[seen]  # sent before the reply
        assert started["correcting"] and started["controls"]["tempo"] == "half"
        assert started["controls"]["corrected"] and started["sheet"] == first["sheet"]
        assert wait(lambda: not running.state()["correcting"])
        done = running.state()
        assert done["sheet"] != first["sheet"] and done["tempo"] == 54
        assert running.send("correct", detected=True)["ok"]
        assert wait(lambda: not running.state()["correcting"])
        assert not running.state()["controls"]["corrected"]
    finally:
        running.stop()


def test_each_correction_is_kept_in_range_and_one_that_changes_nothing_sends_no_state(
    monkeypatch, tmp_path
):
    running = _with_result(monkeypatch, tmp_path)
    try:
        seen = len(running.states())
        assert running.send("correct", tempo="normal")["ok"]
        assert running.send("correct", simplify=True)["ok"]
        assert len(running.states()) == seen
        running.send("correct", beats_per_bar=30)
        assert running.state()["controls"]["beats_per_bar"] == 12
        running.send("correct", first_one=40)
        assert running.state()["controls"]["first_one"] == 12
        running.send("correct", beats_per_bar=3)
        assert running.state()["controls"]["first_one"] == 3  # the same place in a shorter bar
        running.send("correct", beats_per_bar_by=1)
        running.send("correct", beats_per_bar_by=1)  # two quick clicks, two steps
        assert running.state()["controls"]["beats_per_bar"] == 5
        running.send("correct", first_one_by=-1)
        assert running.state()["controls"]["first_one"] == 2
        running.send("correct", repeats=False)
        running.send("correct", simplify=False)
        shown = running.state()["controls"]
        assert (shown["repeats"], shown["simplify"]) == (False, False)
        running.send("correct", divided_in=3)
        assert running.state()["controls"]["divided_in"] == 3
        assert running.state()["corrections"]["divided_in"] == 3
        seen = len(running.states())
        assert running.send("correct", divided_in=3)["ok"]
        assert len(running.states()) == seen
        running.send("correct", divided_in=0)
        assert running.state()["corrections"]["divided_in"] is None
    finally:
        running.stop()


def test_a_correction_needs_one_valid_change(monkeypatch, tmp_path):
    running = _with_result(monkeypatch, tmp_path)
    try:
        for bad in (
            {},
            {"tempo": "half", "simplify": False},
            {"tempo": "triple"},
            {"tempo": 2},
            {"beats_per_bar": "4"},
            {"beats_per_bar": True},
            {"first_one": 1.5},
            {"first_one_by": "1"},
            {"beats_per_bar_by": None},
            {"simplify": "no"},
            {"repeats": 0},
            {"divided_in": 4},
            {"divided_in": "3"},
            {"divided_in": True},
            {"detected": False},
        ):
            assert running.send("correct", **bad)["error"]["code"] == "bad_argument", bad
    finally:
        running.stop()


def test_the_notation_style_is_remembered_without_a_song(running):
    """SPEC.md "Notation after Gould": a setting for every song, not a correction."""
    assert running.send("set_notation_style", style="gould")["notation_style"] == "gould"
    assert running.send("settings")["notation_style"] == "gould"


def test_the_notation_style_writes_the_open_song_again_and_back_to_detected_keeps_it(
    monkeypatch, tmp_path
):
    running = _with_result(monkeypatch, tmp_path)
    try:
        seen = len(running.states())
        assert running.send("set_notation_style", style="gould")["notation_style"] == "gould"
        assert running.states()[seen]["correcting"]  # sent before the reply, as a correction
        assert wait(lambda: not running.state()["correcting"])
        assert running.send("correct", tempo="half")["ok"]
        assert wait(lambda: not running.state()["correcting"])
        assert running.send("correct", detected=True)["ok"]
        assert wait(lambda: not running.state()["correcting"])
        assert running.send("settings")["notation_style"] == "gould"
    finally:
        running.stop()


def test_the_notation_style_must_be_one_of_the_two(running):
    assert running.send("set_notation_style")["error"]["code"] == "bad_argument"
    assert running.send("set_notation_style", style="musescore")["error"]["code"] == (
        "bad_argument"
    )
    assert running.send("settings")["notation_style"] == "compact"


def test_a_correction_needs_a_result(running):
    assert running.send("correct", tempo="half")["error"]["code"] == "not_now"


def test_no_export_starts_while_a_correction_is_being_written(monkeypatch, tmp_path):
    """An export would cancel the correction's run and leave it pending for ever, and the PDF
    and MusicXML would have the notes from before it (the review of task 194)."""
    FakeApi(monkeypatch, hold=False)
    running = Running()
    try:
        running.send("open", path=str(tmp_path / "eye.flac"))
        running.until("result")
        from stickler_app import controller

        monkeypatch.setattr(controller, "CORRECT_AFTER", 5.0)  # the change stays pending
        running.send("correct", tempo="half")
        assert running.state()["correcting"]
        for cmd, args in (
            ("export_track", {"dest": str(tmp_path / "d.flac"), "purpose": "track"}),
            ("export_musicxml", {"dest": str(tmp_path / "e.musicxml")}),
            ("a4_pages", {}),
        ):
            assert running.send(cmd, **args)["error"]["code"] == "not_now", cmd
        assert running.state()["kind"] == "result" and running.state()["correcting"]
    finally:
        running.stop()


def test_a_correction_is_refused_while_the_drum_track_is_saved(monkeypatch, tmp_path):
    from stickler_app import exports

    started = threading.Event()

    def slow(song, dest, report, token, *, setup):
        started.set()
        while not token.is_set():
            time.sleep(0.005)
        raise api.Cancelled("cancelled")

    monkeypatch.setattr(exports, "drum_track", slow)
    running = _with_result(monkeypatch, tmp_path)
    try:
        assert running.send("export_track", dest=str(tmp_path / "d.flac"), purpose="track")["ok"]
        assert started.wait(5)
        assert running.send("correct", tempo="half")["error"]["code"] == "not_now"
        running.send("cancel")
    finally:
        running.stop()


def test_a_missing_prerequisite_is_told_with_the_consent_and_blocks_agreeing(monkeypatch):
    from stickler_app import setup

    state = session.consent(("adtof",))
    assert bridge.encode(state)["needs"] is None and bridge.encode(state)["can_agree"]
    monkeypatch.setattr(
        setup, "prerequisite", lambda *a, **kw: setup.Prerequisite("lacks it", "https://x", "Get")
    )
    sent = bridge.encode(state)
    assert sent["needs"] == {"text": "lacks it", "link": "https://x", "label": "Get"}
    assert not sent["can_agree"] and sent["can_not_now"]


class _Reply:
    def __init__(self, data: bytes):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return None

    def read(self) -> bytes:
        return self.data


def _github(tag: str, asked: list | None = None):
    def opener(request, timeout):
        if asked is not None:
            asked.append(request.full_url)
        url = f"https://github.com/niklastshiang/stickler/releases/tag/{tag}"
        return _Reply(json.dumps({"tag_name": tag, "html_url": url}).encode())

    return opener


def test_check_update_replies_at_once_and_the_result_follows_as_an_event(running):
    running.bridge.update_opener = _github("v999")
    assert running.send("check_update") == {"id": 1, "ok": True, "checking": True}
    assert wait(lambda: running.events("update"))
    (event,) = running.events("update")
    assert event["at_start"] is False and event["seq"] > 0
    result = event["result"]
    assert result["status"] == "newer" and result["latest"] == 999 and result["show"] is True
    assert result["heading"] == "Stickler 999 Is Available"
    assert result["current"] == int(stickler.__version__)


def test_a_dotted_release_crosses_the_bridge_as_text(running, monkeypatch):
    """As a JSON number 22.10 would be 22.1."""
    monkeypatch.setattr(stickler, "__version__", "22.1")
    running.bridge.update_opener = _github("v22.10")
    running.send("check_update")
    assert wait(lambda: running.events("update"))
    result = running.events("update")[0]["result"]
    assert (result["current"], result["latest"]) == ("22.1", "22.10")
    monkeypatch.setattr(news, "RELEASE", "22.10")
    assert running.send("whats_new")["news"]["release"] == "22.10"


def test_at_start_nothing_is_asked_while_the_check_is_off(running):
    asked: list = []
    running.bridge.update_opener = _github("v999", asked)
    assert running.send("check_update", at_start=True)["checking"] is False
    time.sleep(0.2)
    assert asked == [] and running.events("update") == []


def test_the_check_at_start_is_turned_on_and_shows_a_release_once(running):
    asked: list = []
    running.bridge.update_opener = _github("v999", asked)
    assert running.send("set_check_updates", on=True)["check_updates"] is True
    assert running.send("settings")["check_updates"] is True
    assert running.send("check_update", at_start=True)["checking"] is True
    assert wait(lambda: running.events("update"))
    assert running.events("update")[0]["result"]["show"] is True
    assert running.send("settings")["update_shown"] == "999"
    running.send("check_update", at_start=True)
    assert wait(lambda: len(running.events("update")) == 2)
    assert running.events("update")[1]["result"]["show"] is False
    assert len(asked) == 2
    assert running.send("set_check_updates", on=False)["check_updates"] is False


def test_the_corrections_pane_state_is_remembered(running):
    assert running.send("set_corrections_shown", on=True)["corrections_shown"] is True
    assert running.send("settings")["corrections_shown"] is True
    assert running.send("set_corrections_shown", on=False)["corrections_shown"] is False
    assert running.send("settings")["corrections_shown"] is False
    assert running.send("set_corrections_shown")["error"]["code"] == "bad_argument"


def test_the_update_commands_check_their_arguments(running):
    assert running.send("check_update", at_start="yes")["error"]["code"] == "bad_argument"
    assert running.send("set_check_updates")["error"]["code"] == "bad_argument"
    assert running.send("set_check_updates", on=1)["error"]["code"] == "bad_argument"


def test_agree_and_not_now_check_the_box_argument(running):
    assert running.send("agree", check_updates="yes")["error"]["code"] == "bad_argument"
    assert running.send("not_now", check_updates=1)["error"]["code"] == "bad_argument"


# --- the piano beside the drums (SPEC.md, module `piano-app`, scope 11) ---


def test_the_piano_is_asked_for_downloaded_written_and_shown(monkeypatch, tmp_path, running):
    models = FakeSetup(monkeypatch, missing=("roformer_piano", "transkun"))
    FakePiano(monkeypatch, setup=models)
    song = tmp_path / "eye.flac"
    song.write_bytes(b"a song")
    assert running.send("show_instrument", instrument="piano")["error"]["code"] == "not_now"
    running.send("open", path=str(song))
    drums = running.until("result")
    assert drums["instrument"] == "drums" and drums["writing"] is None
    assert drums["can_show_instrument"] and drums["can_export_track"]
    for wrong in ({}, {"instrument": "bass"}, {"instrument": 1}):
        assert running.send("show_instrument", **wrong)["error"]["code"] == "bad_argument"
    assert running.send("show_instrument", instrument="piano")["ok"]
    asked = running.until("consent")
    over = {"title": "Eye of the Tiger", "subtitle": "Survivor · ♩ = 109 · 4/4", "seconds": 246.0}
    assert asked["instrument"] == "piano" and asked["open_song"] == over
    assert [m["size"] for m in asked["models"]] == ["2 GB", "1 GB"]
    assert asked["total_size"] == "3 GB"
    running.send("agree")
    assert wait(lambda: running.state().get("instrument") == "piano" and "sheet" in running.state())
    piano = running.state()
    assert piano["clicks"].endswith("-piano.wav") and piano["clicks"] != drums["clicks"]
    pages = [s for s in running.states() if s.get("instrument") == "piano" and "sheet" not in s]
    assert {s["kind"] for s in pages} == {"consent", "setting_up", "analysing"}
    assert all(s["open_song"] == over and s["can_show_instrument"] for s in pages)
    assert not drums["other_written"] and piano["other_written"]
    running.send("show_instrument", instrument="drums")
    assert running.state() == drums | {"other_written": True}


def test_a_notice_says_that_the_piano_is_ready(monkeypatch, tmp_path, running):
    fake = FakePiano(monkeypatch, hold=True)
    running.send("open", path=str(tmp_path / "eye.flac"))
    running.until("result")
    running.send("show_instrument", instrument="piano")
    running.until("analysing")
    running.send("show_instrument", instrument="drums")
    meanwhile = running.until("result")
    assert meanwhile["writing"] == "piano" and not meanwhile["can_export_track"]
    assert not meanwhile["other_written"]
    dest = str(tmp_path / "drums.flac")
    assert running.send("export_track", dest=dest, purpose="track")["error"]["code"] == "not_now"
    fake.release.set()
    assert wait(lambda: running.events("notice"))
    notice = running.events("notice")[0]
    assert (notice["text"], notice["opens"], notice["shows"]) == (
        "The piano part is ready",
        None,
        "piano",
    )
    assert running.state()["writing"] is None and running.state()["other_written"]


def test_the_open_song_can_be_made_playable_on_the_pianos_pages(monkeypatch, tmp_path, running):
    fake = FakePiano(monkeypatch, hold=True)
    monkeypatch.setattr(playback, "playable", lambda song, dest: dest)
    assert running.send("playable")["error"]["code"] == "not_now"
    running.send("open", path=str(tmp_path / "eye.flac"))
    running.until("result")
    running.send("show_instrument", instrument="piano")
    running.until("analysing")
    assert running.send("playable")["path"].endswith(".flac")
    fake.release.set()


def test_the_piano_track_costs_nothing_while_it_is_there(monkeypatch, tmp_path, running):
    FakePiano(monkeypatch)
    stem = tmp_path / "piano.wav"
    stem.write_bytes(b"the piano")
    monkeypatch.setattr(api, "piano_stem", lambda song, **kw: stem)
    running.send("open", path=str(tmp_path / "eye.flac"))
    running.until("result")
    drums = running.send("track_cost", purpose="track")  # the drums are shown: their cost
    assert drums["minutes"] > 0 and drums["question"] == "Save the Drum Track?"
    running.send("show_instrument", instrument="piano")
    assert wait(lambda: running.state().get("instrument") == "piano" and "sheet" in running.state())
    cost = running.send("track_cost", purpose="track")
    assert (cost["minutes"], cost["text"], cost["download"]) == (0, "", False)
    assert cost["question"] == "Save the Piano Track?"
    dest = tmp_path / "Eye (piano).wav"
    assert running.send("export_track", dest=str(dest), purpose="track")["ok"]
    assert wait(lambda: running.events("notice"))
    assert dest.read_bytes() == b"the piano"


def test_an_empty_piano_sheet_has_its_own_words(tmp_path):
    song = tmp_path / "eye.flac"
    info = api.SongInfo("Eye", "Survivor", 246.0)

    def empty(reason, instrument):
        silent = api.Notation(tmp_path / "s.musicxml", None, None, None, empty=reason)
        state = session.Result(song, info, silent, instrument=instrument)
        return bridge.encode(state)["empty"]

    assert empty("no_piano", "piano")["title"] == "No Piano Found"
    drums, piano = empty("no_beat", "drums"), empty("no_beat", "piano")
    assert drums["title"] == piano["title"] == "No Beat Found"
    assert "drums" in drums["description"] and "piano" in piano["description"]


def test_the_pianos_states_and_names_come_through_the_bridge(tmp_path):
    song = tmp_path / "eye.flac"
    info = api.SongInfo("Eye of the Tiger", "", 246.0)
    drums = session.Result(song, info, _notation(tmp_path))
    analysing = bridge.encode(session.write_piano(drums, "about 2 minutes"))
    assert analysing["instrument"] == "piano"
    assert (analysing["heading"], analysing["text"]) == (
        "Writing the Piano Part",
        "You can go on with the drums. Stickler tells you when the piano is ready.",
    )
    setting_up = bridge.encode(session.start_setup(("environment:transkun",), song, (), drums))
    assert setting_up["instrument"] == "piano"
    assert setting_up["heading"] == "Downloading the Models"
    assert setting_up["text"].startswith("You can go on with the drums. If this is interrupted")
    assert setting_up["text"].endswith("the next time you switch to the piano.")
    exporting = bridge.encode(
        session.export_piano(drums, tmp_path / "p.flac", "about 2 minutes", setup=False)
    )
    assert exporting["instrument"] == "piano"
    assert exporting["heading"] == "Saving the Piano Track"


def test_the_pianos_file_names_come_from_the_core(monkeypatch, tmp_path, running):
    FakePiano(monkeypatch)
    running.send("open", path=str(tmp_path / "eye.flac"))
    running.until("result")
    assert running.send("file_names")["track"] == "eye (drums).flac"
    running.send("show_instrument", instrument="piano")
    assert wait(lambda: running.state().get("instrument") == "piano" and "sheet" in running.state())
    names = running.send("file_names")
    assert (names["musicxml"], names["pdf"], names["track"], names["without"]) == (
        "eye (piano).musicxml",
        "eye (piano).pdf",
        "eye (piano).flac",
        "eye (without piano).flac",
    )
