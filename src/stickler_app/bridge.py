"""`stickler-bridge`: the core as one subprocess speaking JSON lines (SPEC.md, module
`core-bridge`). The Mac app starts it once, sends commands on stdin and draws the states it
gets on stdout; everything the reader sees is decided and translated here.

Lines: one JSON object each, UTF-8. The first is `hello`; then every command gets exactly one
reply (`{"id", "ok": true, ...}` or `{"id", "ok": false, "error": {"code", "message"}}`), and
every change of the controller is an event (`state`, `recent`, `notice`) with a `seq` that grows
by one. Only the writer thread touches stdout, so lines never interleave. Logs go to stderr.
`quit`, or stdin closing, cancels the running job, waits for its clean-up and exits 0."""

from __future__ import annotations

import collections
import dataclasses
import json
import logging
import os
import sys
import threading
from collections.abc import Callable
from datetime import date
from importlib import metadata
from pathlib import Path
from typing import Any, TextIO

from stickler import notation
from stickler_app import (
    backup,
    controller,
    corrections,
    emptysheet,
    engraving,
    exports,
    graphics,
    i18n,
    news,
    paths,
    playback,
    recent,
    removal,
    session,
    settings,
    setup,
    steps,
    uninstall,
    updates,
    without,
    zoom,
)
from stickler_app.i18n import _

PROTOCOL = 1
QUIT_WAIT = 2.0  # seconds the running job gets to clean up, as the GTK window gives it
QUEUE_STATES = 64  # beyond this many unsent states only the newest are kept (each is whole)

log = logging.getLogger("stickler.bridge")

KINDS: dict[type, str] = {
    session.Empty: "empty",
    session.Consent: "consent",
    session.SettingUp: "setting_up",
    session.SetupFailed: "setup_failed",
    session.Analysing: "analysing",
    session.Result: "result",
    session.Exporting: "exporting",
    session.Failed: "failed",
}


# the state as JSON: one function per kind, the texts already translated


def _path(path: Path | None) -> str | None:
    return None if path is None else str(path)


def _rows(rows) -> list[dict[str, Any]]:
    return [
        {"id": r.id, "label": r.label, "detail": r.detail, "state": r.state, "progress": r.progress}
        for r in rows
    ]


def _side(state: session.State) -> dict[str, Any]:
    """Which instrument's page it is and, for the piano's, the song it stands over."""
    over = session.shown_song(state)
    song = over and {"title": over.title, "subtitle": over.subtitle, "seconds": over.info.seconds}
    return {"instrument": session.instrument(state), "open_song": song}


def _graphics() -> dict[str, Any] | None:
    """The choice of the graphics card (module `graphics-card`); None when there is none."""
    choice = graphics.choice()
    return None if choice is None else dataclasses.asdict(choice)


def _consent(state: session.Consent) -> dict[str, Any]:
    models = []
    for adapter in state.missing:
        does, licence = setup.model_text(adapter)
        models.append(
            {
                "id": adapter,
                "name": steps.model_name(adapter),
                "does": does,
                "licence": licence,
                "size": setup.model_size(adapter),
            }
        )
    needs = setup.prerequisite()
    heading, intro, note = setup.consent_words(state.missing, state.instrument)
    return {
        **_side(state),
        "song": _path(state.song),
        "heading": heading,
        "intro": intro,
        "note": note,
        "models": models,
        "total_size": setup.total_size(state.missing),
        "needs": None if needs is None else dataclasses.asdict(needs),
        "check_updates": updates.offered(settings.load(settings.store_path())),
    }


def _setting_up(state: session.SettingUp) -> dict[str, Any]:
    """The running step says how much it has downloaded (`setup.rows`)."""
    heading, text = steps.setting_up_words(state.instrument)
    return {
        **_side(state),
        "song": _path(state.song),
        "heading": heading,
        "text": text,
        "steps": _rows(setup.rows(state)),
    }


def _setup_failed(state: session.SetupFailed) -> dict[str, Any]:
    return {
        **_side(state),
        "song": _path(state.song),
        "steps": _rows(state.steps),
        "step": state.step,
        "server": setup.server(state.step),
        "details": setup.details(state.details),
    }


def _analysing(state: session.Analysing) -> dict[str, Any]:
    heading, text = steps.analysing_words(state.instrument)
    return {
        **_side(state),
        "song": str(state.song),
        "name": state.song.stem,
        "heading": heading,
        "text": text,
        "steps": _rows(state.steps),
    }


def _exporting(state: session.Exporting) -> dict[str, Any]:
    return {
        "instrument": state.instrument,
        "song": str(state.song),
        "title": state.previous.title,
        "subtitle": state.previous.subtitle,
        "dest": str(state.dest),
        "purpose": state.purpose,
        "heading": without.steps_title(state.instrument, state.purpose),
        "steps": _rows(state.steps),
    }


def _result(state: session.Result) -> dict[str, Any]:
    num, den = state.notation.meter
    clicks = paths.hits_path(state.song, instrument=state.instrument)
    return {
        "instrument": state.instrument,
        "writing": state.writing,
        "other_written": state.other is not None,
        "song": str(state.song),
        "title": state.title,
        "subtitle": state.subtitle,
        "artist": state.info.artist,
        "seconds": state.info.seconds,
        "tempo": state.notation.tempo,
        "meter": [num, den],
        "dotted": state.notation.dotted,  # the tempo counts dotted quarters (compound time)
        "musicxml": str(state.notation.musicxml),
        "has_uncertain": corrections.has_uncertain(
            state.notation
        ),  # notes the model was not sure of
        "corrections": dataclasses.asdict(state.wanted),
        "correcting": state.pending is not None,
        # none for a sheet without notes: no correction adds beats or hits
        "controls": None if state.notation.empty else dataclasses.asdict(_controls(state)),
        # why the sheet holds no note, with its page's texts; null for a sheet with notes
        "empty": _empty(state),
        "sheet": state.sheet,
        "clicks": _path(clicks if clicks.is_file() else None),
        "bars": _bars(state.notation.bars),
    }


def _empty(state: session.Result) -> dict[str, str] | None:
    reason = state.notation.empty
    return None if reason is None else dataclasses.asdict(emptysheet.page(reason, state.instrument))


def _controls(state: session.Result) -> corrections.Controls:
    """What the corrections controls show for the wanted values (SPEC.md "Mac corrections")."""
    engraved = state.notation
    return corrections.controls(
        state.wanted, beats_per_bar=engraved.beats_per_bar, first_one=engraved.first_downbeat
    )


def _bars(bars: list) -> list[dict[str, Any]]:
    """The song's bars in played order, each with the written bar it is engraved as and its
    "Bar n of N" (SPEC.md "Mac playback", scope 1)."""
    return [
        {"start": b.start, "end": b.end, "bar": b.written, "label": label}
        for b, label in zip(bars, playback.labels(bars), strict=True)
    ]


def _failed(state: session.Failed) -> dict[str, Any]:
    return {
        **_side(state),
        "song": str(state.song),
        "name": state.song.stem,
        "reason": state.kind,
        "title": state.title,
        "description": state.description,
        "details": state.details,
    }


ENCODERS: dict[type, Callable[[Any], dict[str, Any]]] = {
    session.Empty: lambda _state: {},
    session.Consent: _consent,
    session.SettingUp: _setting_up,
    session.SetupFailed: _setup_failed,
    session.Analysing: _analysing,
    session.Result: _result,
    session.Exporting: _exporting,
    session.Failed: _failed,
}


def can(state: session.State, *, remove_models: bool) -> dict[str, bool]:
    """Which commands fit now, so the Mac app enables its buttons and menu items from the
    state alone: `session.abilities`, the rule the GTK window uses too. `remove_models` is the
    controller's answer for this same state (`Controller.can_remove_models`, by that rule)."""
    found = session.abilities(state, installed=True, removing=False)
    sent = {f"can_{f.name}": getattr(found, f.name) for f in dataclasses.fields(found)}
    if sent["can_agree"] and setup.prerequisite() is not None:
        sent["can_agree"] = False  # the consent only tells what is missing
    return {**sent, "can_remove_models": remove_models}


def encode(state: session.State, *, remove_models: bool = False) -> dict[str, Any]:
    kind = type(state)
    return {"kind": KINDS[kind], **ENCODERS[kind](state), **can(state, remove_models=remove_models)}


def recent_rows(songs: tuple[recent.Recent, ...]) -> list[dict[str, Any]]:
    return [
        {"path": str(r.path), "title": r.title, "detail": r.detail, "missing": r.missing}
        for r in recent.rows(list(songs))
    ]


# errors: a stable code for Swift, a translated message for the reader


_LATER: dict[str, Any] = {}  # a handler's answer: "I reply myself, later" (compared by identity)


class CommandError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


def _not_now() -> CommandError:
    return CommandError("not_now", _("This is not possible right now."))


def _bad_argument(name: str) -> CommandError:
    return CommandError(
        "bad_argument", _("The value of “{argument}” is not valid.").format(argument=name)
    )


def _text(command: dict[str, Any], name: str) -> str:
    value = command.get(name)
    if not isinstance(value, str) or not value:
        raise _bad_argument(name)
    return value


def _number(command: dict[str, Any], name: str, default: float | None = None) -> float:
    """A positive, finite number; `default` when the argument is left out."""
    value = command.get(name, default)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _bad_argument(name)
    if not 0 < value < float("inf"):
        raise _bad_argument(name)
    return float(value)


def _seconds(command: dict[str, Any], name: str) -> float:
    """A finite time in seconds, 0 or later."""
    value = command.get(name)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _bad_argument(name)
    if not 0 <= value < float("inf"):
        raise _bad_argument(name)
    return float(value)


def _whole(command: dict[str, Any], name: str, lowest: int | None = None) -> int:
    value = command.get(name)
    if isinstance(value, bool) or not isinstance(value, int):
        raise _bad_argument(name)
    if lowest is not None and value < lowest:
        raise _bad_argument(name)
    return value


def _volume(command: dict[str, Any], name: str) -> float | None:
    """A volume from 0 to 1; None when the argument is left out."""
    if name not in command:
        return None
    value = command[name]
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value <= 1:
        raise _bad_argument(name)
    return float(value)


def _purpose(command: dict[str, Any], allowed: tuple[str, ...]) -> str:
    """What a file is for (`track_cost`, `export_track`): one of `allowed`."""
    value = command.get("purpose")
    if value not in allowed:
        raise _bad_argument("purpose")
    return value


def _box(command: dict[str, Any]) -> bool | None:
    """The welcome page's box "Check for updates at every start", if the app sent it."""
    return None if "check_updates" not in command else _flag(command, "check_updates")


def _flag(command: dict[str, Any], name: str) -> bool:
    value = command.get(name)
    if not isinstance(value, bool):
        raise _bad_argument(name)
    return value


def encode_page(page: engraving.Page) -> dict[str, Any]:
    """A page as SVG with its size in pixels and the written bars' rectangles, top to bottom
    (a click on one jumps there; the playing bar is marked on it)."""
    bars = [
        {
            "bar": number,
            "x": round(box.x, 2),
            "y": round(box.y, 2),
            "width": round(box.width, 2),
            "height": round(box.height, 2),
        }
        for number, box in sorted(page.bars.items())
    ]
    return {"svg": page.svg, "width": page.width, "height": page.height, "bars": bars}


def _zoom_reply(value: float) -> dict[str, Any]:
    return {"zoom": value, "percent": zoom.percent(value)}


# the outgoing lines


class Outbox:
    """What the writer sends, in order. A host that stops reading cannot block the core:
    beyond QUEUE_STATES unsent states the oldest are dropped (the newest is whole)."""

    def __init__(self) -> None:
        self._items: collections.deque[tuple[str, Any]] = collections.deque()
        self._ready = threading.Condition()
        self._states = 0
        self._closed = False

    def put(self, kind: str, item: Any) -> None:
        with self._ready:
            if kind == "state":
                self._states += 1
                if self._states > QUEUE_STATES:
                    oldest = next(i for i, (k, _item) in enumerate(self._items) if k == "state")
                    del self._items[oldest]
                    self._states -= 1
            self._items.append((kind, item))
            self._ready.notify()

    def close(self) -> None:
        with self._ready:
            self._closed = True
            self._ready.notify()

    def take(self) -> tuple[str, Any] | None:
        """The next item; None once closed and empty."""
        with self._ready:
            while not self._items and not self._closed:
                self._ready.wait()
            if not self._items:
                return None
            kind, item = self._items.popleft()
            if kind == "state":
                self._states -= 1
            return kind, item


class Bridge:
    def __init__(self, stdin: TextIO, stdout: TextIO) -> None:
        self._stdin, self._stdout = stdin, stdout
        self._outbox = Outbox()
        self._seq = 0
        self.controller: controller.Controller | None = None
        self._uninstalled = False  # Stickler's folders are gone: only `quit` is answered
        self.update_opener: updates.Opener = updates.open_url  # tests script it
        self._commands: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            "start": self._start,
            "agree": lambda c: self._fits(self._ctl.agree(_box(c))),
            "not_now": lambda c: self._fits(self._ctl.not_now(_box(c))),
            "retry_setup": lambda _c: self._fits(self._ctl.retry_setup()),
            "open": self._open,
            "cancel": lambda _c: self._fits(self._ctl.cancel()),
            "retry": lambda _c: self._fits(self._ctl.retry()),
            "close": self._close,
            "show_instrument": self._show_instrument,
            "pages": self._pages,
            "a4_pages": self._a4_pages,
            "export_musicxml": lambda c: self._fits(
                self._ctl.export_musicxml(Path(_text(c, "dest")))
            ),
            "track_cost": self._track_cost,
            "export_track": lambda c: self._fits(
                self._ctl.export_track(Path(_text(c, "dest")), _purpose(c, ("track", "without")))
            ),
            "file_names": self._file_names,
            "play_without": lambda _c: self._fits(self._ctl.play_without()),
            "forget_recent": self._forget_recent,
            "settings": self._settings,
            "set_zoom": lambda c: self._zoom(lambda _now: zoom.clamp(_number(c, "zoom"))),
            "zoom_in": lambda _c: self._zoom(zoom.zoom_in),
            "zoom_out": lambda _c: self._zoom(zoom.zoom_out),
            "actual_size": lambda _c: self._zoom(lambda _now: 1.0),
            "removal_sizes": self._removal_sizes,
            "remove_models": lambda c: self._fits(self._ctl.remove_models(_flag(c, "everything"))),
            "back_up": lambda c: self._back_up(Path(_text(c, "dest"))),
            "backup_name": lambda _c: {"name": backup.file_name(date.today())},
            "backup_summary": lambda c: self._backup_summary(Path(_text(c, "src"))),
            "restore": lambda c: self._fits(self._ctl.restore(Path(_text(c, "src")))),
            "uninstall_sizes": self._uninstall_sizes,
            "uninstall": lambda c: self._uninstall(_flag(c, "everything")),
            "jump": self._jump,
            "step": self._step,
            "volumes": self._volumes,
            "playable": self._playable,
            "correct": self._correct,
            "check_update": self._check_update,
            "set_check_updates": lambda c: self._set_check_updates(_flag(c, "on")),
            "set_graphics": self._set_graphics,
            "set_notation_style": self._set_notation_style,
            "set_uncertain_notes": self._set_uncertain_notes,
            "set_corrections_shown": lambda c: self._set_corrections_shown(_flag(c, "on")),
            "whats_new": lambda _c: {"news": news.payload(settings.store_path())},
            "set_whats_new": lambda c: self._set_whats_new(_flag(c, "on")),
            "quit": lambda _c: {},
        }

    @property
    def commands(self) -> frozenset[str]:
        return frozenset(self._commands)

    @property
    def _ctl(self) -> controller.Controller:
        assert self.controller is not None
        return self.controller

    def run(self) -> int:
        """Reads commands until `quit` or the end of stdin; returns the exit status."""
        writer = threading.Thread(target=self._write, name="stickler-writer", daemon=True)
        writer.start()
        self._outbox.put("line", hello())
        self.controller = ctl = controller.Controller(post=self._post)
        self._outbox.put("state", (ctl.state, ctl.can_remove_models))
        self._outbox.put("recent", ctl.recent)
        for line in self._stdin:
            if not line.strip():
                continue
            if self._handle(line) == "quit":
                break
        ctl.shutdown(QUIT_WAIT)
        self._outbox.close()
        writer.join()
        return 0

    def _handle(self, line: str) -> str | None:
        ident: Any = None
        try:
            command = json.loads(line)
            if not isinstance(command, dict):
                raise ValueError("not an object")
            ident = command.get("id")
            if not isinstance(ident, int) or isinstance(ident, bool):
                ident = None
                raise ValueError("no id")
            name = command.get("cmd")
            if not isinstance(name, str):
                raise ValueError("no cmd")
        except ValueError as exc:
            log.warning("bad request: %s", exc)
            self._reply_error(ident, "bad_request", _("The request could not be read."))
            return None
        handler = self._commands.get(name)
        if handler is None:
            message = _("Stickler does not know the command “{name}”.").format(name=name)
            self._reply_error(ident, "unknown_command", message)
            return None
        try:
            if self._uninstalled and name != "quit":
                raise _not_now()
            extra = handler(command)
            if extra is _LATER:  # the handler's own thread replies when it is done
                return name
        except CommandError as exc:
            self._reply_error(ident, exc.code, exc.message)
            return None
        except Exception:  # a bug: the reader gets an answer, the bridge goes on
            log.exception("command %s failed", name)
            self._reply_error(ident, "internal", _("Something went wrong inside Stickler."))
            return None
        self._outbox.put("line", {"id": ident, "ok": True, **extra})
        return name

    def _reply_error(self, ident: int | None, code: str, message: str) -> None:
        error = {"code": code, "message": message}
        self._outbox.put("line", {"id": ident, "ok": False, "error": error})

    # the commands

    @staticmethod
    def _fits(done: bool) -> dict[str, Any]:
        if not done:
            raise _not_now()
        return {}

    def _start(self, _command: dict[str, Any]) -> dict[str, Any]:
        self._ctl.start()
        return {}

    def _open(self, command: dict[str, Any]) -> dict[str, Any]:
        self._ctl.open(Path(_text(command, "path")))
        return {}

    def _close(self, _command: dict[str, Any]) -> dict[str, Any]:
        self._ctl.close()
        return {}

    def _show_instrument(self, command: dict[str, Any]) -> dict[str, Any]:
        """The switch "Drums, Piano" (SPEC.md, module `piano-app`, scope 1)."""
        name = command.get("instrument")
        if name not in session.INSTRUMENTS:
            raise _bad_argument("instrument")
        return self._fits(self._ctl.show_instrument(name))

    def _result(self) -> session.Result:
        state = self._ctl.state
        if not isinstance(state, session.Result):
            raise _not_now()
        return state

    def _musicxml(self) -> str:
        return self._result().notation.musicxml.read_text(encoding="utf-8")

    def _pages(self, command: dict[str, Any]) -> dict[str, Any]:
        """The sheet `width` pixels wide at `zoom` (the stored note size when left out)."""
        width = _number(command, "width")
        stored = settings.load(settings.store_path()).zoom
        size = zoom.clamp(_number(command, "zoom", stored))
        on = settings.load(settings.store_path()).uncertain_notes
        xml = engraving.screen_musicxml(self._result().notation, on)
        pages = engraving.engrave(xml, width, size, uncertain=on)
        return {"zoom": size, "pages": [encode_page(p) for p in pages]}

    def _a4_pages(self, _command: dict[str, Any]) -> dict[str, Any]:
        """The A4 pages for the PDF, which the app writes (SPEC point 3). The legend (module
        `legend`) is deferred, as in the GTK app."""
        result = self._result()
        if result.pending is not None:  # the PDF would have the notes before the correction
            raise _not_now()
        if result.notation.empty:  # no note to print (SPEC.md "Say why a sheet is empty")
            raise _not_now()
        pages = engraving.a4_pages(self._musicxml())
        return {"title": result.title, "pages": [encode_page(p) for p in pages]}

    def _track_cost(self, command: dict[str, Any]) -> dict[str, Any]:
        """What the shown side's file costs, with the question and the button for it."""
        purpose = _purpose(command, ("track", "without", "play"))
        cost = self._ctl.track_cost(purpose)
        if cost is None:
            raise _not_now()
        question, action = without.words(session.instrument(self._ctl.state), purpose)
        return {
            "minutes": cost.minutes,
            "text": cost.text,
            "download": cost.download,
            "question": question,
            "action": action,
        }

    def _file_names(self, _command: dict[str, Any]) -> dict[str, Any]:
        result = self._result()
        return dataclasses.asdict(exports.names(result.song, result.instrument))

    def _forget_recent(self, command: dict[str, Any]) -> dict[str, Any]:
        self._ctl.forget_recent(Path(_text(command, "path")))
        return {}

    @staticmethod
    def _settings(_command: dict[str, Any]) -> dict[str, Any]:
        chosen = settings.load(settings.store_path())
        return {**dataclasses.asdict(chosen), "percent": zoom.percent(chosen.zoom)}

    @staticmethod
    def _zoom(change: Callable[[float], float]) -> dict[str, Any]:
        """The note size for every song, remembered; unsaved it still holds for this run (the
        app keeps the value it is sent)."""
        new = change(settings.load(settings.store_path()).zoom)
        if not settings.try_update(settings.store_path(), zoom=new):
            log.warning("the note size could not be saved")
        return _zoom_reply(new)

    def _check_update(self, command: dict[str, Any]) -> dict[str, Any]:
        """Asks GitHub in the background (SPEC.md "Check for updates") and replies at once; the
        result comes as an `update` event. With `at_start` it asks only when the user turned the
        check on, and nothing is asked otherwise."""
        at_start = command.get("at_start", False)
        if not isinstance(at_start, bool):
            raise _bad_argument("at_start")
        store, opener = settings.store_path(), self.update_opener
        if at_start and not settings.load(store).check_updates:
            return {"checking": False}

        def ask() -> None:
            try:
                found = (
                    updates.at_start(store, opener=opener)
                    if at_start
                    else updates.check(opener=opener)
                )
            except Exception:  # a bug: no answer rather than a dead bridge
                log.exception("the check for updates failed")
                return
            if found is not None:
                self._outbox.put("update", (found, at_start))

        threading.Thread(target=ask, name="stickler-update", daemon=True).start()
        return {"checking": True}

    @staticmethod
    def _set_check_updates(on: bool) -> dict[str, Any]:
        """Turns the check at start on or off and remembers it."""
        if not settings.try_update(settings.store_path(), check_updates=on):
            log.warning("the check for updates could not be saved")
        return {"check_updates": on}

    def _set_graphics(self, command: dict[str, Any]) -> dict[str, Any]:
        """The menu's entry for the graphics card; the reply says what is stored."""
        self._ctl.set_graphics(_flag(command, "on"))
        return {"graphics": _graphics()}

    def _set_notation_style(self, command: dict[str, Any]) -> dict[str, Any]:
        """How drums are written, for every song (SPEC.md "Notation after Gould"): remembered,
        and an open song is written again as after a correction. The reply has the style now
        stored: the old one when it could not be saved (a `notice` says why)."""
        style = command.get("style")
        if style not in notation.STYLES:
            raise _bad_argument("style")
        self._ctl.set_notation_style(style)
        return {"notation_style": settings.load(settings.store_path()).notation_style}

    def _set_uncertain_notes(self, command: dict[str, Any]) -> dict[str, Any]:
        """Whether uncertain notes are drawn paler, for every song (release 18): remembered;
        the next `pages` follow it. The reply has the value now stored: the old one when it
        could not be saved (a `notice` says why)."""
        self._ctl.set_uncertain_notes(_flag(command, "on"))
        return {"uncertain_notes": settings.load(settings.store_path()).uncertain_notes}

    @staticmethod
    def _set_corrections_shown(on: bool) -> dict[str, Any]:
        """Whether the Windows app's corrections pane is open, remembered for the next start."""
        if not settings.try_update(settings.store_path(), corrections_shown=on):
            log.warning("the corrections pane's state could not be saved")
        return {"corrections_shown": on}

    @staticmethod
    def _set_whats_new(on: bool) -> dict[str, Any]:
        """The box "Show what's new after an update", remembered at once; the reply has the
        value now stored: the old one when it could not be saved."""
        if not settings.try_update(settings.store_path(), whats_new=on):
            log.warning("the box for what's new could not be saved")
        return {"whats_new": settings.load(settings.store_path()).whats_new}

    def _jump(self, command: dict[str, Any]) -> dict[str, Any]:
        """Where a click on a written bar goes from `at` (SPEC.md "Mac playback", scope 1);
        null when the song never plays it."""
        bar, at = _whole(command, "bar", lowest=0), _seconds(command, "at")
        return {"seconds": playback.jump_target(self._result().notation.bars, bar, at)}

    def _step(self, command: dict[str, Any]) -> dict[str, Any]:
        """The start of the song bar `by` bars away from `at` (the arrow keys)."""
        at, by = _seconds(command, "at"), _whole(command, "by")
        return {"seconds": playback.step(self._result().notation.bars, at, by)}

    def _correct(self, command: dict[str, Any]) -> dict[str, Any]:
        """One control's change (SPEC.md "Mac corrections", scope 1): shown at once, notated
        once the changes pause; one that changes nothing sends no state."""
        given = [name for name in corrections.CHANGES if name in command]
        if len(given) != 1:
            raise _bad_argument("change")
        name = given[0]
        value: str | int | bool
        if name == "tempo":
            value = _text(command, name)
            if value not in notation.TEMPOS:
                raise _bad_argument(name)
        elif name in ("beats_per_bar", "beats_per_bar_by", "first_one", "first_one_by"):
            value = _whole(command, name)
        elif name == "divided_in":
            value = _whole(command, name)
            if value not in (corrections.AUTOMATIC, 2, 3):
                raise _bad_argument(name)
        else:
            value = _flag(command, name)
            if name == "detected" and not value:
                raise _bad_argument(name)
        result = self._result()
        fix = corrections.change(result.wanted, name, value, shown=_controls(result))
        if fix == result.wanted:
            return {}
        return self._fits(self._ctl.correct(fix))

    @staticmethod
    def _volumes(command: dict[str, Any]) -> dict[str, Any]:
        """Remembers the volumes given (for every song, as the GTK app does) and answers the
        gains to play for `hear`; unsaved they still play for this run."""
        hear = command.get("hear")
        if hear not in playback.HEAR:
            raise _bad_argument("hear")
        changes = {
            key: value
            for key, value in (
                ("song_volume", _volume(command, "song")),
                ("hits_volume", _volume(command, "hits")),
            )
            if value is not None
        }
        chosen = settings.load(settings.store_path())
        if changes:
            chosen = dataclasses.replace(chosen, **changes)
            if not settings.try_update(settings.store_path(), **changes):
                log.warning("the volumes could not be saved")
        song, hits = playback.volumes(hear, song=chosen.song_volume, hits=chosen.hits_volume)
        return {"song": song, "hits": hits}

    def _playable(self, command: dict[str, Any]) -> dict[str, Any]:
        """The open song as FLAC, for a player that cannot read its format; decoded once into
        the cache. Takes a moment the first time, made in a thread: the reply comes when it is
        there, and other commands are answered meanwhile. With `as_is`, the file to play by the
        core's rule: an MP3's copy, any other format's own file."""
        shown = session.shown_song(self._ctl.state)
        if shown is None:
            raise _not_now()
        song = shown.song
        as_is = command.get("as_is", False)
        if not isinstance(as_is, bool):
            raise _bad_argument("as_is")
        ident = command["id"]

        def make() -> None:
            try:
                made = (
                    playback.sound_file(song)
                    if as_is
                    else playback.playable(song, paths.playable_path(song))
                )
            except RuntimeError as exc:
                log.warning("%s", exc)
                text = _("“{name}” cannot be played.").format(name=song.name)
                self._reply_error(ident, "not_playable", text)
            except Exception:  # a bug: the reader gets an answer, the bridge goes on
                log.exception("command playable failed")
                self._reply_error(ident, "internal", _("Something went wrong inside Stickler."))
            else:
                self._outbox.put("line", {"id": ident, "ok": True, "path": str(made)})

        # a copy takes about a second the first time: the command loop goes on meanwhile
        threading.Thread(target=make, name="stickler-playable", daemon=True).start()
        return _LATER

    def _back_up(self, dest: Path) -> dict[str, Any]:
        self._ctl.back_up(dest)  # a notice follows
        return {}

    def _backup_summary(self, src: Path) -> dict[str, Any]:
        """What a backup holds and the restore's question (SPEC.md "Release 10", scope A4)."""
        try:
            summary = self._ctl.backup_summary(src)
        except backup.NotABackup as exc:
            text = _("This is no Stickler backup: {reason}").format(reason=exc)
            raise CommandError("not_a_backup", text) from exc
        return {
            "created": summary.created.isoformat(),
            "songs": summary.songs,
            "size": summary.size,
            "text": backup.question(summary, setup.size_text(summary.size)),
        }

    def _uninstall_sizes(self, _command: dict[str, Any]) -> dict[str, Any]:
        """What "Uninstall Stickler…" frees (SPEC.md "Release 10", scope B1), with the dialog's
        text: the settings kept (the box not ticked) or everything."""
        keep = uninstall.plan(keep_settings=True).size
        everything = uninstall.plan(keep_settings=False).size

        return {
            "keep": keep,
            "everything": everything,
            "keep_text": uninstall.question(setup.size_text(keep)),
            "everything_text": uninstall.question(setup.size_text(everything)),
        }

    def _uninstall(self, everything: bool) -> dict[str, Any]:
        """Removes Stickler's folders before it replies, so the Mac app quits only once they
        are gone (it moves its own bundle to the Bin itself). Not while something runs, and not
        from the checkout. The song is closed first: the removal can take minutes, and nothing
        may be played, corrected or saved meanwhile. Once the folders are gone only `quit` is
        answered: a command sent during the removal would write the settings again."""
        if not self._ctl.begin_uninstall():
            raise _not_now()
        try:
            uninstall.remove(uninstall.plan(keep_settings=not everything))
            self._uninstalled = True
        except OSError as exc:  # the reason names the folder, so it can be deleted by hand
            reason = f"{exc.strerror}: {exc.filename}" if exc.filename else str(exc)
            text = _("Stickler could not be uninstalled: {reason}").format(reason=reason)
            raise CommandError("not_removed", text) from exc
        finally:
            if not self._uninstalled:
                self._ctl.end_uninstall()
        return {}

    def _removal_sizes(self, _command: dict[str, Any]) -> dict[str, Any]:
        """What "Remove Downloaded Models…" would free, with the dialog's text for each
        choice. Walks the folders: the reply can take a moment."""
        models, everything = self._ctl.removal_sizes()

        return {
            "models": models,
            "everything": everything,
            "models_text": removal.question(setup.size_text(models)),
            "everything_text": removal.question(setup.size_text(everything)),
        }

    # the writer side

    def _post(self, event: controller.Event) -> None:
        """Called by the controller under its lock, in order; never blocks."""
        if isinstance(event, controller.Changed):
            self._outbox.put("state", (event.state, self._ctl.can_remove_models))
        elif isinstance(event, controller.RecentChanged):
            self._outbox.put("recent", event.songs)
        elif isinstance(event, controller.WithoutReady):
            self._outbox.put("without", event)
        elif isinstance(event, controller.News):
            self._outbox.put("news", event)
        else:
            self._outbox.put("notice", event)

    def _write(self) -> None:
        while (item := self._outbox.take()) is not None:
            kind, payload = item
            try:
                line = payload if kind == "line" else self._event(kind, payload)
                self._stdout.write(json.dumps(line, ensure_ascii=False) + "\n")
                self._stdout.flush()
            except (OSError, ValueError):  # the app has gone; the reader ends with stdin
                log.exception("could not write a line")

    def _event(self, kind: str, payload: Any) -> dict[str, Any]:
        self._seq += 1
        line: dict[str, Any] = {"event": kind, "seq": self._seq}
        if kind == "state":
            state, remove_models = payload
            line["state"] = encode(state, remove_models=remove_models)
        elif kind == "recent":
            line["rows"] = recent_rows(payload)
        elif kind == "without":
            line["song"], line["instrument"] = str(payload.song), payload.instrument
            line["path"] = str(payload.path)
        elif kind == "news":
            line["form"], line["news"] = payload.form, payload.news
        elif kind == "update":
            found, at_start = payload
            line["at_start"], line["result"] = at_start, found.encode()
        else:
            line["text"], line["opens"] = payload.text, _path(payload.opens)
            line["shows"] = payload.shows
        return line


def hello() -> dict[str, Any]:
    info = i18n.translation().info()
    return {
        "event": "hello",
        "protocol": PROTOCOL,
        "version": metadata.version("stickler"),
        "language": info.get("language") or "en",
        "has_news": bool(news.ITEMS),  # enables the menu entry "What's New…"
        "graphics": _graphics(),
    }


def main() -> int:
    """Entry point `stickler-bridge`. The protocol keeps the real stdout; everything else
    written to file descriptor 1 (a library's print, a model's output) goes to stderr."""
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="bridge: %(message)s")
    os.environ.update(paths.packaged_env())
    i18n.setup()
    protocol = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n", buffering=1)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    sys.stdin.reconfigure(encoding="utf-8")
    return Bridge(sys.stdin, protocol).run()


if __name__ == "__main__":
    sys.exit(main())
