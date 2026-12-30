"""The window's flows without a window (SPEC.md, module `core-bridge`): one controller owns the
current `session.State`, runs long work in a thread and reports every change to its host.

The host passes `post`, which the controller calls with each `Event` in the order the changes
happen, from whichever thread made them; `post` must not block (GTK: at once on the main
thread, else `GLib.idle_add`; the bridge: a queue its writer drains). The flows are the GTK
window's of release 7, copied, not redesigned: one job at a time, a new song cancels the
running job, a correction waits for the changes to pause, the setup's download is measured
twice a second.

The piano (SPEC.md, module `piano-app`) is the one exception to one job at a time: while it is
written, its state can stand behind the drums' (`_behind`), which stay usable. Its job has a
cancel token of its own."""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from stickler import adapters, api, gpu
from stickler_app import (
    analysis,
    backup,
    corrections,
    emptysheet,
    exports,
    graphics,
    news,
    paths,
    recent,
    removal,
    session,
    settings,
    setup,
    steps,
)
from stickler_app.i18n import _

CORRECT_AFTER = 0.25  # seconds a correction waits for the changes to pause
SAMPLE = 0.5  # seconds between two measurements of a download
BUSY = session.BUSY  # kept here for the controller's callers


@dataclass(frozen=True)
class Changed:
    """The state the window shows now."""

    state: session.State


@dataclass(frozen=True)
class RecentChanged:
    """The recent songs changed (newest first)."""

    songs: tuple[recent.Recent, ...]


@dataclass(frozen=True)
class Notice:
    """A short message for the reader (a toast in GTK); the state stays as it is. `opens`: a
    file just saved, which the host may offer to open; `shows`: the instrument the message is
    about, which the host may offer to show (`show_instrument`)."""

    text: str
    opens: Path | None = None
    shows: str | None = None


@dataclass(frozen=True)
class TrackCost:
    """What a drum or piano track costs, said before it starts (design screen 8)."""

    minutes: int  # 0: nothing to wait for, the separated piano is there
    text: str
    download: bool  # the separator is downloaded first


@dataclass(frozen=True)
class WithoutReady:
    """The song without its `instrument` (`api.song_without`) is a file at `path`, which the
    host may play; asked for with `play_without`. `song` is the song it was made for: the
    host plays it only while that song and instrument are still shown."""

    song: Path
    instrument: str
    path: Path


@dataclass(frozen=True)
class News:
    """What's New is due and the app is quiet (SPEC.md "What's New after an update"): `form` is
    "window" (the empty page is shown) or "notice" (a song's result is shown, so a notice with
    "Show" first); `news` is `news.payload`, which the host keeps for "Show"."""

    form: str
    news: dict[str, Any]


Event = Changed | RecentChanged | Notice | WithoutReady | News


class Controller:
    def __init__(self, post: Callable[[Event], Any]) -> None:
        self._post = post
        self._lock = threading.RLock()
        self._state: session.State = session.Empty()
        self._recent_store = recent.store_path()
        self._recent = recent.load(self._recent_store)
        self._digests: dict[Path, str] = {}  # each opened song's content (paths.song_digest)
        self._token: api.CancelToken | None = None
        # the piano's job while the drums are shown, or the page on which it failed
        self._behind: session.State | None = None
        self._piano_token: api.CancelToken | None = None
        self._threads: set[threading.Thread] = set()  # jobs still running, replaced ones too
        self._closed = False  # after `shutdown` no job starts
        self._timer: threading.Timer | None = None  # a correction waiting for a pause
        self._sampling: threading.Event | None = None  # set to stop measuring a download
        self._grown: Callable[[], int] = lambda: 0  # what the running setup step has added
        self._removing = False  # models being removed
        # What's New: asked once at `start`, sent at the first quiet moment, once per start
        self._news_due = False
        self._checked = False  # the start's model check has ended
        self._song_opened = False  # a song was opened this start: a notice, never a window

    @property
    def state(self) -> session.State:
        with self._lock:
            return self._state

    @property
    def recent(self) -> tuple[recent.Recent, ...]:
        with self._lock:
            return tuple(self._recent)

    @property
    def removing(self) -> bool:
        """The downloaded models are being removed."""
        with self._lock:
            return self._removing

    @property
    def can_remove_models(self) -> bool:
        """Only an installed app removes its models, and not while something runs."""
        with self._lock:
            return session.abilities(
                self._state, installed=paths.packaged() is not None, removing=self._removing
            ).remove_models

    # what the reader does

    def open(self, song: Path) -> None:
        """Analyses `song` with its stored corrections; a running job is cancelled."""
        with self._lock:
            self._start(session.open_song(song, self._state, self._stored(song)))

    def retry(self) -> bool:
        """Analyses a failed song again; False when the state has nothing to retry."""
        with self._lock:
            state = self._state
            if not (isinstance(state, session.Failed) and state.can_retry):
                return False
            if state.instrument == "piano":
                self._write_piano(state.previous)
                return True
            self._start(session.open_song(state.song, state.previous, self._stored(state.song)))
            return True

    def cancel(self) -> bool:
        """Stops the running job and goes back to where it started; False when nothing runs."""
        with self._lock:
            if not isinstance(self._state, BUSY):
                return False
            self._stop_all()
            self._go_back(session.cancel(self._state))
            return True

    def close(self) -> None:
        """Back to the empty window; a running job is cancelled."""
        with self._lock:
            self._stop_all()
            self._set(session.Empty())

    def show_instrument(self, name: str) -> bool:
        """The switch "Drums | Piano". The piano is written at the first switch (its models are
        asked for if they are missing); back at the drums it goes on behind them. Each side
        keeps its sheet and is written again only when the corrections have changed. False
        when there is nothing to switch, and while the models are removed or a backup is
        restored: the piano's analysis would use the same folders."""
        with self._lock:
            state = self._state
            allowed = session.abilities(state, installed=False, removing=self._removing)
            if name not in session.INSTRUMENTS or not allowed.show_instrument:
                return False
            if name == session.instrument(state):
                return True
            if not isinstance(state, session.Result):  # a page of the piano
                if not isinstance(state, session.Consent):
                    self._behind = state
                running = isinstance(state, BUSY)
                drums = replace(state.previous, writing="piano" if running else None)
                self._show_side(drums, drums.wanted)
                return True
            if state.other is None and self._removing:
                return False
            self._leave(state)
            if state.other is not None:
                self._show_side(session.turned(state), state.wanted)
            elif self._behind is not None:
                page, self._behind = self._behind, None
                self._set(replace(page, previous=replace(state, writing=None)))
            else:
                self._write_piano(state)
            return True

    def forget_recent(self, song: Path) -> None:
        with self._lock:
            self._set_recent(recent.remove(self._recent, song))

    def correct(self, fix: api.Corrections) -> bool:
        """A change of the beat: shown at once (`Result.wanted`), notated once the changes
        pause, so a few quick changes make one run; the newest wins and is stored for the
        song. False without a result, and for a sheet without notes: no correction adds a
        beat or a hit."""
        with self._lock:
            if not isinstance(self._state, session.Result) or self._state.notation.empty:
                return False
            self._set(session.correct(self._state, fix))
            if self._timer is not None:
                self._timer.cancel()
            self._timer = threading.Timer(CORRECT_AFTER, self._start_correction)
            self._timer.daemon = True
            self._timer.start()
            return True

    def set_notation_style(self, style: str) -> bool:
        """How drums are written, for every song (SPEC.md "Notation after Gould"): remembered,
        and the open song is written again from what was heard, as after a correction. False
        if the setting could not be saved (it then holds for nothing)."""
        try:
            settings.update(settings.store_path(), notation_style=style)
        except OSError as exc:
            self._notice(_("The setting could not be saved: {reason}").format(reason=exc.strerror))
            return False
        with self._lock:
            result = self._state
        if isinstance(result, session.Result) and result.instrument == "drums":
            self.correct(result.wanted)  # behind the piano they follow when they are shown
        return True

    def set_uncertain_notes(self, on: bool) -> bool:
        """Whether the notes the model was not sure of are drawn paler on the screen, for every
        song: remembered. The host draws the sheet again (`engraving.screen_musicxml`); nothing
        is written anew. False if the setting could not be saved (it then holds for nothing)."""
        try:
            settings.update(settings.store_path(), uncertain_notes=on)
        except OSError as exc:
            self._notice(_("The setting could not be saved: {reason}").format(reason=exc.strerror))
            return False
        return True

    def set_graphics(self, on: bool) -> bool:
        """Whether the separators run on the graphics card, from the next separation on:
        remembered. What is missing for it is downloaded then. False without a card or if the
        setting could not be saved (it then holds for nothing)."""
        if graphics.choice() is None:
            return False
        try:
            settings.update(settings.store_path(), graphics=on)
        except OSError as exc:
            self._notice(_("The setting could not be saved: {reason}").format(reason=exc.strerror))
            return False
        return True

    # the setup assistant (SPEC.md, module `setup-assistant`)

    def start(self) -> None:
        """At start, in a thread: are the models there? (a few uv checks, under 0.1 s) A
        packaged app first copies its shipped adapters' sources into its models folder. Leads
        to the consent, the download (agreed before, interrupted) or stays empty."""
        root = paths.adapters_root()
        with self._lock:
            # before the reader can agree to the download: a first install is no update
            self._news_due = news.due(settings.store_path())

        def check() -> list[str]:
            shipped = paths.adapter_sources()
            if shipped is not None:
                setup.sync_adapters(shipped, root)
            gpu.card()  # looked for here, off the interface's thread
            return api.mode_ready(adapters_root=root)

        def checked(missing: list[str]) -> None:
            self._checked = True
            if not isinstance(self._state, session.Empty):
                self._tell_news()  # a song the reader opened meanwhile may be shown already
                return  # the reader has started something meanwhile
            agreed = settings.load(settings.store_path()).setup_agreed
            page = setup.start_page(missing, agreed=agreed)
            if page == "download" and setup.prerequisite() is not None:
                page = "consent"  # nothing would download: say why
            if page == "consent":
                self._set(session.consent(tuple(missing)))
            elif page == "download":
                self._start_setup(tuple(missing), None)
            else:
                self._tell_news()

        self._run(
            check,
            checked,
            lambda exc: self._notice(_("Could not check the models: {reason}").format(reason=exc)),
            job=False,
        )

    def agree(self, check_updates: bool | None = None) -> bool:
        """The models may be downloaded: remembered, and the download starts. `check_updates`
        is the welcome page's box "Check for updates at every start", remembered with it."""
        with self._lock:
            state = self._state
            if not isinstance(state, session.Consent) or setup.prerequisite() is not None:
                return False
            if state.instrument == "piano":  # its own consent, without the updates' box
                agreed = {"piano_agreed": True}
            else:
                agreed = {"setup_agreed": True, **_box(check_updates)}
            # unsaved, the download still runs now
            settings.try_update(settings.store_path(), **agreed)
            self._start_setup(state.missing, state.song, state.previous)
            return True

    def not_now(self, check_updates: bool | None = None) -> bool:
        """ "Not Now" on the consent, "Later" after a failed download: the empty window, or the
        open song's drums when it was the piano's. The welcome page's box is remembered either
        way; "Later" has none."""
        with self._lock:
            if not isinstance(self._state, session.Consent | session.SetupFailed):
                return False
            if self._state.previous is not None:
                self._go_back(self._state.previous)
                return True
            if isinstance(self._state, session.Consent) and check_updates is not None:
                settings.try_update(settings.store_path(), **_box(check_updates))
            self._set(session.Empty())
            return True

    def retry_setup(self) -> bool:
        """Goes on from where it failed: steps already done are quick (api.setup_adapters)."""
        with self._lock:
            state = self._state
            if not isinstance(state, session.SetupFailed):
                return False
            self._start_setup(state.missing, state.song, state.previous)
            return True

    # exports (design screen 8)

    def export_musicxml(self, dest: Path) -> bool:
        """Copies the result's MusicXML to `dest`; False without a result."""
        with self._lock:
            result = self._state
            if not isinstance(result, session.Result) or result.pending is not None:
                return False  # a correction's notes are still being written
            if result.notation.empty:
                return False  # no note to save (SPEC.md "Say why a sheet is empty")
            try:
                exports.save_musicxml(result.notation.musicxml, dest)
            except OSError as exc:
                self._notice(_("Could not save: {reason}").format(reason=exc.strerror))
            else:
                self._saved(dest)
            return True

    def drum_track_cost(self) -> TrackCost | None:
        """What saving the drum track would cost now; None without a result."""
        with self._lock:
            result = self._state
            if not isinstance(result, session.Result):
                return None
            download = self._separator_missing()
            cost = exports.drum_track_cost(result.info.seconds, download=download)
            return TrackCost(cost.minutes, cost.text, download)

    def piano_track_cost(self) -> TrackCost | None:
        """What saving the piano track would cost now: nothing while the analysis's separated
        piano is there. None without the piano's result."""
        with self._lock:
            result = self._state
            if not isinstance(result, session.Result) or result.instrument != "piano":
                return None
            if self._stem("piano", result.song) is not None:
                return TrackCost(0, "", False)
            download = self._piano_separator_missing()
            pace = api.piano_pace(cache_dir=paths.results_cache(), device=graphics.ran_on())
            cost = exports.piano_track_cost(result.info.seconds, pace=pace, download=download)
            return TrackCost(cost.minutes, cost.text, download)

    def without_cost(self, *, saving: bool = False) -> TrackCost | None:
        """What the song without the shown instrument costs now: nothing when its file or the
        instrument's separated stem is there; else what the instrument's track costs. To play
        (not `saving`), the drums' text adds that afterwards it plays at once (SPEC.md decision
        11). None without a result."""
        with self._lock:
            result = self._state
            if not isinstance(result, session.Result):
                return None
            if paths.without_path(result.song, instrument=result.instrument).is_file():
                return TrackCost(0, "", False)
            if result.instrument == "piano":
                return self.piano_track_cost()  # nothing while the analysis's piano is there
            if self._stem("drums", result.song) is not None:
                return TrackCost(0, "", False)
            cost = self.drum_track_cost()
            if saving:
                return cost
            after = _("Afterwards the song plays without its drums at once.")
            return replace(cost, text=f"{cost.text} {after}")

    def track_cost(self, purpose: str) -> TrackCost | None:
        """What the shown side's file costs now, for what it is: the instrument's track
        ("track"), the song without it saved ("without") or made to play ("play"). None without
        a result."""
        with self._lock:
            if purpose != "track":
                return self.without_cost(saving=purpose == "without")
            if session.instrument(self._state) == "piano":
                return self.piano_track_cost()
            return self.drum_track_cost()

    def export_track(self, dest: Path, purpose: str) -> bool:
        """Saves the shown side's track ("track") or the song without it ("without") at `dest`."""
        with self._lock:
            if purpose == "without":
                return self.export_song_without(dest)
            if session.instrument(self._state) == "piano":
                return self.export_piano_track(dest)
            return self.export_drum_track(dest)

    def play_without(self) -> bool:
        """Makes the song without the shown instrument for playback and reports it as
        `WithoutReady` (at once when it is made or its stem is there; else with the steps and
        Cancel of the track export, and back to the result after). False without a result, and
        while the piano is being written."""
        return self._without(None)

    def export_song_without(self, dest: Path) -> bool:
        """Saves the song without the shown instrument at `dest` (FLAC, WAV, OGG or MP3 by its
        suffix, as the instrument's track); the same cost and refusals as `play_without`."""
        return self._without(dest)

    def _without(self, dest: Path | None) -> bool:
        with self._lock:
            result = self._exportable(session.instrument(self._state))
            if result is None:
                return False
            song, instrument = result.song, result.instrument
            made = paths.without_path(song, instrument=instrument)
            target = made if dest is None else dest
            purpose = "play" if dest is None else "without"
            stem = None if made.is_file() else self._stem(instrument, song)
            if stem is None and not made.is_file():
                cost = self.without_cost(saving=dest is not None)
                about = steps.about(cost.minutes)
                state = session.song_without(
                    result, target, about, setup=cost.download, purpose=purpose
                )
                self._export(state, cost.download)
                return True

            def failed(exc: BaseException) -> None:
                self._notice(_("Could not make the song without it: {reason}").format(reason=exc))

            self._run(
                lambda: exports.song_without_from(song, stem, made, target),
                lambda saved: self._delivered(song, instrument, purpose, saved),
                failed,
            )
            return True

    def _delivered(self, song: Path, instrument: str, purpose: str, saved: Path) -> None:
        if purpose == "play":
            self._post(WithoutReady(song, instrument, saved))
        else:
            self._saved(saved)

    def export_drum_track(self, dest: Path) -> bool:
        """Separates the drums (Demucs downloaded first if missing) and saves them at `dest`,
        with steps and Cancel; back to the result after. False without a result, and while the
        piano is being written (two models at once need too much memory)."""
        with self._lock:
            result = self._exportable("drums")
            if result is None:
                return False
            download = self._separator_missing()
            self._export(session.export_drums(result, dest, setup=download), download)
            return True

    def export_piano_track(self, dest: Path) -> bool:
        """Saves the separated piano at `dest`: at once from the analysis's, or separated again
        when that is gone (see `piano_track_cost`). False without the piano's result."""
        with self._lock:
            result = self._exportable("piano")
            if result is None:
                return False
            stem = self._stem("piano", result.song)
            if stem is None:
                cost = self.piano_track_cost()
                about = steps.about(cost.minutes)
                state = session.export_piano(result, dest, about, setup=cost.download)
                self._export(state, cost.download)
                return True

            def failed(exc: BaseException) -> None:
                self._notice(_("Could not save: {reason}").format(reason=exc))

            self._run(lambda: api.export_drum_track(stem, dest), self._saved, failed)
            return True

    def _exportable(self, instrument: str) -> session.Result | None:
        """The result whose track can be saved now. While a correction is being written the
        export would cancel it and keep it pending."""
        result = self._state
        if not isinstance(result, session.Result) or result.instrument != instrument:
            return None
        return result if result.pending is None and result.writing is None else None

    def _export(self, state: session.Exporting, download: bool) -> None:
        self._stop_job()
        self._token = token = api.CancelToken()
        job = state.job
        self._set(state)
        made = paths.without_path(state.song, instrument=state.instrument)

        def save(song, dest, report, token, *, setup):
            if state.purpose != "track":
                return exports.song_without(
                    song, state.instrument, made, dest, report, token, setup=setup
                )
            track = exports.piano_track if state.instrument == "piano" else exports.drum_track
            return track(song, dest, report, token, setup=setup)

        def report(step: api.Step) -> None:
            with self._lock:
                self._set(session.on_step(self._state, job, step))

        def done(saved: Path) -> None:
            after = session.exported(self._state, job)
            if after is not self._state:
                self._set(after)
                self._delivered(state.song, state.instrument, state.purpose, saved)

        self._run(
            lambda: save(state.song, state.dest, report, token, setup=download),
            done,
            lambda exc: self._set(session.failed(self._state, job, exc)),
        )

    # removing the downloaded models (SPEC.md, module `polish`)

    @staticmethod
    def removal_sizes() -> tuple[int, int]:
        """Bytes that would go: the models alone, and everything (settings, recent songs and
        corrections too). Walks the folders: call it off the interface's thread."""
        return (
            removal.size(removal.targets(everything=False)),
            removal.size(removal.targets(everything=True)),
        )

    def remove_models(self, everything: bool) -> bool:
        """Removes the models in a thread; the next download is asked for again. With
        `everything`, the settings, recent songs and corrections go too. False when it cannot
        run now (see `can_remove_models`)."""
        with self._lock:
            if not self.can_remove_models:
                return False
            self._stop_all()
            self._removing = True
            self._set(session.Empty())
            chosen = removal.targets(everything=everything)

            def remove() -> None:
                try:
                    removal.remove(chosen)
                finally:  # an error leaves only what could not be deleted
                    shipped = paths.adapter_sources()
                    if shipped is not None:  # the models' sources went too; no song runs without
                        setup.sync_adapters(shipped, paths.adapters_root())

            def ended(text: str) -> None:
                self._removing = False
                if everything:
                    self._recent = recent.load(self._recent_store)
                    self._post(RecentChanged(tuple(self._recent)))
                else:
                    # unsaved, it asks again before the next download all the same
                    settings.try_update(
                        settings.store_path(), setup_agreed=False, piano_agreed=False
                    )
                self._set(session.Empty())
                self._notice(text)

            def done(_result: None) -> None:
                ended(_("The downloaded models are removed"))

            def failed(exc: BaseException) -> None:
                ended(_("Could not remove everything: {reason}").format(reason=exc))

            self._run(remove, done, failed)
            return True

    # Uninstall Stickler… (SPEC.md "Release 10 (proposed): keep and remove", scope B)

    def begin_uninstall(self) -> bool:
        """Holds the app for an uninstall: nothing starts until `end_uninstall` (the system may
        ask for a password for minutes). False while something runs."""
        with self._lock:
            if not self.can_remove_models:
                return False
            self._stop_all()
            self._removing = True
            self._set(session.Empty())
            return True

    def end_uninstall(self) -> None:
        """The uninstall did not happen (a cancelled password prompt, an error): the app goes
        on. The state is the same, what the user can do is not: it is sent again."""
        with self._lock:
            self._removing = False
            self._post(Changed(self._state))

    # Back Up… and Restore Backup… (SPEC.md "Release 10 (proposed): keep and remove", scope A)

    def back_up(self, dest: Path) -> None:
        """Writes the backup in a thread and says when it is saved or why it is not."""

        def done(_summary: backup.Summary) -> None:
            self._notice(_("Backup saved"), dest)

        def failed(exc: BaseException) -> None:
            self._notice(_("The backup could not be saved: {reason}").format(reason=exc))

        self._run(lambda: backup.write(dest), done, failed, job=False)

    @staticmethod
    def backup_summary(src: Path) -> backup.Summary:
        """What a backup holds, for the question before the restore; raises
        backup.NotABackup. Reads the file: call it off the interface's thread."""
        return backup.read(src)

    def restore(self, src: Path) -> bool:
        """Restores a backup in a thread; the recent songs show at once. False while something
        runs (as for the removal: an analysis writes the same folders)."""
        with self._lock:
            if not self.can_remove_models:
                return False
            self._removing = True

            def done(_result: None) -> None:
                self._removing = False
                self._recent = recent.load(self._recent_store)
                self._post(RecentChanged(tuple(self._recent)))
                self._set(self._state)
                self._notice(_("Backup restored"))

            def failed(exc: BaseException) -> None:
                self._removing = False
                self._set(self._state)
                if isinstance(exc, backup.NotABackup):
                    text = _("This is no Stickler backup: {reason}")
                else:
                    text = _("The backup could not be restored: {reason}")
                self._notice(text.format(reason=exc))

            self._run(lambda: backup.restore(src), done, failed)
            return True

    def shutdown(self, seconds: float = 2.0) -> None:
        """Cancels the running job and waits until every job, a replaced one too, has cleaned
        up (its half-written cache folder removed), at most `seconds` in all, so that quitting
        leaves nothing behind. No job starts after it (a setup ending meanwhile opens no song)."""
        with self._lock:
            self._closed = True
            self._stop_sampling()
            self._stop_all()
            threads = list(self._threads)
        deadline = time.monotonic() + seconds
        for thread in threads:
            thread.join(max(0.0, deadline - time.monotonic()))

    # the flows

    def _stored(self, song: Path) -> api.Corrections:
        """The song's remembered corrections (SPEC.md, module `corrections`), by its path or, when
        it moved, by its content (SPEC.md "Release 10", scope A3)."""
        digest = self._digests[song] = paths.song_digest(song)
        return corrections.lookup(corrections.store_path(), song.absolute(), digest)

    def _start(self, state: session.Analysing) -> None:
        if self._closed:
            return
        self._stop_all()
        self._song_opened = True
        self._token = token = api.CancelToken()
        job, song, style = state.job, state.song, _style()
        self._set(state)

        def report(step: api.Step) -> None:
            with self._lock:
                self._set(session.on_step(self._state, job, step))

        def done(finished: tuple[api.SongInfo, api.Notation]) -> None:
            info, notation = finished
            state = session.finished(self._state, job, info, notation, style)
            if isinstance(state, session.Result):
                digest = self._digests.get(state.song, "")
                entry = recent.opened_now(state.song, info.title, info.artist, digest)
                self._set_recent(recent.add(self._recent, entry))
            self._set(state)

        def failed(exc: BaseException) -> None:
            self._set(session.failed(self._state, job, exc))

        self._run(
            lambda: analysis.analyse(
                song,
                _draft(song, "drums", job),
                report,
                token,
                paths.hits_path(song),
                state.corrections,
                style=style,
            ),
            _sheet(song, "drums", lambda: session.holds(self._state, job), done, failed),
            failed,
        )

    # the piano (SPEC.md, module `piano-app`)

    def _write_piano(
        self, drums: session.Result, *, behind: bool = False, set_up: bool = False
    ) -> None:
        """Analyses the open song's piano, shown or `behind` the drums. Missing models lead to
        the consent or, once agreed, to their download; not again right after one (`set_up`)."""
        if self._closed:
            return
        self._stop_piano()
        self._piano_token = token = api.CancelToken()
        pace = api.piano_pace(cache_dir=paths.results_cache(), device=graphics.ran_on())
        state = session.write_piano(drums, steps.estimate(drums.info.seconds, pace))
        job, song, info, fix = state.job, state.song, drums.info, state.corrections
        beside = session.heard_drums(drums)
        self._put(state, behind=behind)
        begun = time.monotonic()

        def report(step: api.Step) -> None:
            with self._lock:
                self._change(job, lambda s: session.on_step(s, job, step))
                if step.id == "separate" and step.state == "done":
                    seconds = time.monotonic() - begun
                    detail = _("Already done") if step.cached else steps.took(seconds)
                    self._change(job, lambda s: session.step_detail(s, job, step.id, detail))

        def done(finished: tuple[api.SongInfo, api.Notation]) -> None:
            if session.holds(self._state, job):
                wanted = self._state.previous.wanted  # corrected meanwhile, perhaps
                self._show_side(session.finished(self._state, job, *finished), wanted)
            elif session.holds(self._behind, job):
                side = session.finished(self._behind, job, *finished)
                self._behind = None
                self._set(replace(self._state, other=session.at_rest(side), writing=None))
                none = side.notation.empty
                text = emptysheet.page(none).title if none else _("The piano part is ready")
                self._notice(text, shows="piano")

        def failed(exc: BaseException) -> None:
            behind = session.holds(self._behind, job)
            held = self._behind if behind else self._state
            page = session.failed(held, job, exc)
            if page is held:
                return  # cancelled or replaced
            agreed = settings.load(settings.store_path()).piano_agreed and not set_up
            if isinstance(page, session.Consent) and agreed and setup.prerequisite() is None:
                under = self._state if behind else page.previous
                self._start_setup(page.missing, song, under, behind=behind)
            else:
                self._broke_off(page, behind=behind)

        def current() -> bool:
            return any(session.holds(s, job) for s in (self._state, self._behind))

        self._run(
            lambda: analysis.analyse(
                song,
                _draft(song, "piano", job),
                report,
                token,
                paths.hits_path(song, instrument="piano"),
                fix,
                info,
                instrument="piano",
                beside=beside,
            ),
            _sheet(song, "piano", current, done, failed),
            failed,
        )

    def _broke_off(self, page: session.State, *, behind: bool) -> None:
        """The piano's job failed: its page, at once or at the next switch (then a notice says
        so). A consent asked for behind the drums waits for the next switch, which asks anew."""
        if not behind:
            self._set(page)
            return
        failed = isinstance(page, session.Failed | session.SetupFailed)
        self._behind = page if failed else None
        self._set(replace(self._state, writing=None))
        if failed:
            self._notice(_("The piano part could not be written"), shows="piano")

    def _put(self, state: session.State, *, behind: bool) -> None:
        if behind:
            self._behind = state
        else:
            self._set(state)

    def _change(self, job: int, change: Callable[[session.State], session.State]) -> None:
        """Changes the state whose job this is, shown or behind the drums."""
        if session.holds(self._behind, job):
            self._behind = change(self._behind)
        else:
            self._set(change(self._state))

    def _leave(self, result: session.Result) -> None:
        """Another side or page takes the result's place: a correction still being written is
        stored and stops; the side shown next is written with it."""
        self._stop_timer()
        self._stop_job()
        if result.pending is not None:
            self._remember(result.song, result.pending.corrections)

    def _go_back(self, state: session.State) -> None:
        if isinstance(state, session.Result):
            self._show_side(state, state.wanted)
        else:
            self._set(state)

    def _show_side(self, side: session.Result, wanted: api.Corrections) -> None:
        """Shows a side of the song with the `wanted` corrections: written again when its sheet
        has others, or the drums another style than is set now. A sheet without notes only
        takes them over."""
        if side.pending is not None:
            side = replace(side, pending=None)
        other_style = side.style is not None and side.style != _style()
        if side.notation.empty:
            if side.corrections != wanted:
                side = replace(side, corrections=wanted)
            self._set(side)
        elif side.corrections == wanted and not other_style:
            self._set(side)
        else:
            self._set(session.correct(side, wanted))
            self._write_correction()

    def _stem(self, instrument: str, song: Path) -> Path | None:
        """The instrument's separated stem if it is on the disk."""
        find = api.piano_stem if instrument == "piano" else api.drum_stem
        try:
            return find(song, cache_dir=paths.results_cache(), adapters_root=paths.adapters_root())
        except OSError:  # the song is gone
            return None

    def _piano_separator_missing(self) -> bool:
        missing = api.mode_ready(
            api.PIANO, device=graphics.device(), adapters_root=paths.adapters_root()
        )
        return api.PIANO_SEPARATOR in missing

    def _start_correction(self) -> None:
        with self._lock:
            if self._timer is not threading.current_thread():
                return  # replaced by a newer change while it waited for the lock
            self._timer = None
            self._write_correction()

    def _write_correction(self) -> None:
        """Writes the shown sheet with its pending corrections."""
        result = self._state
        if not isinstance(result, session.Result) or result.pending is None:
            return
        job, fix, song, info = (
            result.pending.job,
            result.pending.corrections,
            result.song,
            result.info,
        )
        piano = result.instrument == "piano"
        style = None if piano else _style()
        beside = session.heard_drums(result) if piano else None
        self._stop_job()
        self._token = token = api.CancelToken()

        def done(finished: tuple[api.SongInfo, api.Notation]) -> None:
            state = session.corrected(self._state, job, finished[1], style)
            if state is not self._state:
                self._set(state)
                self._remember(song, fix)

        def failed(exc: BaseException) -> None:
            state = session.correction_failed(self._state, job)
            if state is not self._state:
                self._set(state)
                if state.other is not None:  # it worked on the other side, which follows this one
                    self._remember(song, state.wanted)
                self._notice(_("The correction did not work: {reason}").format(reason=exc))

        self._run(
            lambda: analysis.analyse(
                song,
                _draft(song, result.instrument, job),
                lambda _step: None,
                token,
                corrections=fix,
                info=info,
                style=style,
                instrument=result.instrument,
                beside=beside,
            ),
            _sheet(
                song,
                result.instrument,
                lambda: session.correcting(self._state, job),
                done,
                failed,
            ),
            failed,
        )

    def _remember(self, song: Path, fix: api.Corrections) -> None:
        try:
            digest = self._digests.get(song, "")
            corrections.remember(corrections.store_path(), song.absolute(), fix, digest)
        except OSError as exc:  # the correction still shows for this session
            self._notice(
                _("The correction could not be saved: {reason}").format(reason=exc.strerror)
            )

    def _set_recent(self, songs: list[recent.Recent]) -> None:
        self._recent = songs
        try:
            recent.save(self._recent_store, songs)
        except OSError as exc:  # the list still works for this session
            self._notice(_("Recent songs could not be saved: {reason}").format(reason=exc.strerror))
        self._post(RecentChanged(tuple(songs)))

    def _start_setup(
        self,
        missing: tuple[str, ...],
        song: Path | None,
        drums: session.Result | None = None,
        *,
        behind: bool = False,
    ) -> None:
        """Downloads the missing models, then opens `song`; with `drums` the piano's, whose
        analysis follows, shown or `behind` them."""
        if self._closed:
            return
        root = paths.adapters_root()
        registry = adapters.discover(root)
        ids = setup.step_ids(list(missing), lambda a: adapters.needs_weights(registry[a]))
        token = api.CancelToken()
        if drums is None:
            self._stop_job()
            self._token = token
        else:
            self._stop_piano()
            self._piano_token = token
        state = session.start_setup(ids, song, missing, drums)
        job = state.job
        self._put(state, behind=behind)

        def step(reported: api.Step) -> None:
            with self._lock:
                if reported.state == "started" and reported.adapter in registry:
                    folder = registry[reported.adapter].path
                    self._grown = setup.meter(reported.id, root, folder)
                self._change(job, lambda s: session.on_setup_step(s, job, reported))

        def run_setup() -> None:
            for adapter in missing:
                device = graphics.setup_device(adapter)
                api.setup_adapters(adapter, device, root, progress=step, cancel=token)

        def done(_result: None) -> None:
            if drums is not None:
                if session.holds(self._state, job):
                    self._write_piano(self._state.previous, set_up=True)
                elif session.holds(self._behind, job):
                    self._write_piano(self._state, behind=True, set_up=True)
                return
            state = session.setup_done(self._state, job)
            if state is not self._state:
                self._set(state)
                if song is not None:
                    self.open(song)

        def failed(exc: BaseException) -> None:
            behind = session.holds(self._behind, job)
            held = self._behind if behind else self._state
            page = session.failed(held, job, exc)
            if page is not held:
                self._broke_off(page, behind=behind)

        self._sample(job)
        self._run(run_setup, done, failed)

    def _sample(self, job: int) -> None:
        """Measures the running download twice a second until its setup ends."""
        self._stop_sampling()
        self._sampling = stop = threading.Event()

        def sample() -> None:
            while not stop.wait(SAMPLE):
                with self._lock:
                    if not any(session.holds(s, job) for s in (self._state, self._behind)):
                        return
                    grown = self._grown()
                    self._change(job, lambda s, grown=grown: session.setup_grew(s, job, grown))

        threading.Thread(target=sample, name="stickler-meter", daemon=True).start()

    def _stop_sampling(self) -> None:
        if self._sampling is not None:
            self._sampling.set()
            self._sampling = None

    def _separator_missing(self) -> bool:
        missing = api.mode_ready(
            drums=True, device=graphics.device(), adapters_root=paths.adapters_root()
        )
        return api.DRUM_TRACK_SEPARATOR in missing

    def _saved(self, dest: Path) -> None:
        self._notice(_("Saved “{name}”").format(name=dest.name), opens=dest)

    # plumbing; every change happens under the lock, so events reach `post` in order

    def _set(self, state: session.State) -> None:
        if state is not self._state:
            self._state = state
            self._post(Changed(state))
            self._tell_news()

    def _tell_news(self) -> None:
        """Sends What's New at the first quiet moment, once: the window over the empty page, or
        (once a song was opened this start) a notice with the result of a song that is shown
        and not being corrected or written. Never over the consent, a setup, its failure or an
        analysis. A failed song, and the empty page after it, wait for a later result."""
        if not (self._news_due and self._checked) or self._closed:
            return
        state = self._state
        if isinstance(state, session.Empty) and not self._song_opened:
            form = "window"
        elif isinstance(state, session.Result) and state.pending is None and state.writing is None:
            form = "notice"
        else:
            return
        store = settings.store_path()
        shown = news.payload(store)
        self._news_due = False
        if shown is not None:
            news.sent(store)
            self._post(News(form, shown))

    def _notice(self, text: str, opens: Path | None = None, shows: str | None = None) -> None:
        self._post(Notice(text, opens, shows))

    def _stop_job(self) -> None:
        """Stops the job of the shown state, not the piano's behind the drums."""
        if self._token is not None:
            self._token.cancel()  # the job ends the model's processes within a second
            self._token = None

    def _stop_piano(self) -> None:
        if self._piano_token is not None:
            self._piano_token.cancel()
            self._piano_token = None

    def _stop_timer(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _stop_all(self) -> None:
        """Nothing runs or waits any more, also not behind the drums."""
        self._stop_timer()
        self._stop_job()
        self._stop_piano()
        self._behind = None

    def _run(
        self,
        work: Callable[[], Any],
        done: Callable[[Any], None],
        failed: Callable[[BaseException], None],
        *,
        job: bool = True,
    ) -> None:
        """Runs `work` in a daemon thread; its value or exception is handled under the lock.
        `job`: the one job `shutdown` waits for (the start's model check is none)."""

        if self._closed:
            return

        def run() -> None:
            try:
                try:
                    value = work()
                except Exception as exc:  # becomes a state or a notice, as in the window
                    with self._lock:
                        failed(exc)
                    return
                with self._lock:
                    done(value)
            finally:
                with self._lock:
                    self._threads.discard(thread)

        thread = threading.Thread(target=run, name="stickler-job", daemon=True)
        if job:
            self._threads.add(thread)
        thread.start()


Finished = tuple[api.SongInfo, api.Notation]


def _draft(song: Path, instrument: str, job: int) -> Path:
    """Where a job writes its sheet. A stopped job can still write: the engraving does not look
    at the cancel token. Only the sheet that is shown takes the side's place (`_sheet`)."""
    score = paths.score_path(song, instrument=instrument)
    return score.with_name(f"{score.stem}-{job}{score.suffix}")


def _sheet(
    song: Path,
    instrument: str,
    current: Callable[[], bool],
    done: Callable[[Finished], None],
    failed: Callable[[BaseException], None],
) -> Callable[[Finished], None]:
    """`done` for a job that writes a sheet: its draft becomes the side's file while the job is
    still `current` and is thrown away otherwise. Runs under the lock, as `done` does."""

    def finish(finished: Finished) -> None:
        info, notation = finished
        draft, score = notation.musicxml, paths.score_path(song, instrument=instrument)
        if not current():
            draft.unlink(missing_ok=True)
            return
        try:
            try:
                os.replace(draft, score)
            except PermissionError:  # Windows, while another program has the old sheet open
                score.write_bytes(draft.read_bytes())
                draft.unlink()
        except OSError as exc:
            draft.unlink(missing_ok=True)
            failed(exc)
            return
        done((info, replace(notation, musicxml=score)))

    return finish


def _style() -> str:
    """How the drums are written now (the app's setting)."""
    return settings.load(settings.store_path()).notation_style


def _box(check_updates: bool | None) -> dict[str, bool]:
    """The settings the welcome page's box sets; none when it was not shown."""
    return {} if check_updates is None else {"check_updates": check_updates, "updates_asked": True}
