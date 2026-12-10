"""What the window shows, as states that change only through these functions (pure; the
widgets draw the current state). Each analysis has a job number: reports of a job that was
cancelled or replaced change nothing.

A song has two sides (SPEC.md, module `piano-app`): the drums, with which it opens, and the
piano. The shown `Result` carries the other side's; every other state of the piano (its
consent, download, analysis, failure) has the drums' result as `previous`."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, replace
from pathlib import Path

from stickler import api
from stickler_app import analysis, steps
from stickler_app.i18n import _

_jobs = itertools.count(1)
DETECTED = api.Corrections()  # nothing corrected
INSTRUMENTS = ("drums", "piano")  # what the switch shows, in its order


@dataclass(frozen=True)
class Empty:
    pass


@dataclass(frozen=True)
class Analysing:
    song: Path
    steps: tuple[steps.StepRow, ...]
    job: int
    previous: State  # where "Cancel" goes back to
    corrections: api.Corrections = DETECTED  # the song's stored ones
    instrument: str = "drums"


@dataclass(frozen=True)
class Pending:
    """A correction being notated: its job number and the values the controls show."""

    job: int
    corrections: api.Corrections


@dataclass(frozen=True)
class Result:
    song: Path
    info: api.SongInfo
    notation: api.Notation
    corrections: api.Corrections = DETECTED  # what `notation` was made with
    pending: Pending | None = None
    sheet: int = 0  # the job that wrote `notation`: changes with each new one, for the Mac app
    instrument: str = "drums"
    other: Result | None = None  # the song's other side once written; its own `other` is None
    writing: str | None = None  # "piano": it is being written while the drums are shown
    style: str | None = None  # how the drums of `notation` are written; None: not known

    @property
    def wanted(self) -> api.Corrections:
        """What the controls show: the newest change, even before its sheet is ready."""
        return self.pending.corrections if self.pending else self.corrections

    @property
    def title(self) -> str:
        return self.info.title

    @property
    def subtitle(self) -> str:
        """Artist, tempo and meter for the header: the page cannot show the tempo mark. A
        sheet without notes has neither: its tempo and meter are the engraver's defaults."""
        if self.notation.empty:
            return self.info.artist
        num, den = self.notation.meter
        beat = "♩." if self.notation.dotted else "♩"
        parts = [self.info.artist, f"{beat} = {self.notation.tempo}", f"{num}/{den}"]
        return " · ".join(p for p in parts if p)


@dataclass(frozen=True)
class Exporting:
    """A drum or piano track being separated and saved; "Cancel" goes back to the result."""

    song: Path
    steps: tuple[steps.StepRow, ...]
    job: int
    previous: Result
    dest: Path
    instrument: str = "drums"
    # what the file is: the instrument's "track"; "without", the song without it, saved at
    # `dest`; "play", the same made for playback, where `dest` is the app's own cache file
    purpose: str = "track"


@dataclass(frozen=True)
class Failed:
    song: Path
    kind: str  # "unreadable", "analysis" or "export"
    title: str
    description: str
    details: str  # the command to run, or the technical message
    previous: State
    instrument: str = "drums"

    @property
    def can_retry(self) -> bool:
        return self.kind == "analysis"


@dataclass(frozen=True)
class Consent:
    """Design screen 1, or 15 for the piano's: may the models be downloaded?"""

    missing: tuple[str, ...]  # the adapters not set up
    song: Path | None = None  # opened once they are
    instrument: str = "drums"
    previous: Result | None = None  # the piano's: the drums of the open song


@dataclass(frozen=True)
class SettingUp:
    """Design screen 2: the models are downloaded."""

    steps: tuple[steps.StepRow, ...]
    job: int
    song: Path | None = None
    missing: tuple[str, ...] = ()  # what is set up, for "Try Again"
    grown: int = 0  # bytes the running step has used so far
    instrument: str = "drums"
    previous: Result | None = None


@dataclass(frozen=True)
class SetupFailed:
    """Design screen 3: a download did not work; what is done stays."""

    steps: tuple[steps.StepRow, ...]
    step: str  # the step that failed
    details: str  # the error, for "Technical details"
    missing: tuple[str, ...]
    song: Path | None = None
    instrument: str = "drums"
    previous: Result | None = None


State = Empty | Analysing | Result | Exporting | Failed | Consent | SettingUp | SetupFailed


BUSY = Analysing | Exporting | SettingUp  # a job runs: Cancel stops it


def shows_song(state: State) -> bool:
    """A song is in the window (analysed, shown, exported or failed), so "Close Song" fits.
    The setup screens have their own buttons ("Not Now", "Cancel"); the piano's stand over an
    open song."""
    return isinstance(state, Analysing | Result | Exporting | Failed) or _piano_page(state)


def instrument(state: State) -> str:
    """Which side of the song the state shows."""
    return getattr(state, "instrument", "drums")


def _piano_page(state: State) -> bool:
    """A page in place of the piano's sheet: the drums are one switch away."""
    if isinstance(state, Failed) and state.kind == "export":
        return False
    pages = Analysing | Failed | Consent | SettingUp | SetupFailed
    return isinstance(state, pages) and state.instrument == "piano"


def plays(state: State) -> bool:
    """The playback bar works: on a result, and on a page of the piano that waits (consent,
    download, analysis) where the song goes on. Not where the piano failed: there is no piano to
    hear or to leave out, as when the drums' analysis fails."""
    if isinstance(state, Failed | SetupFailed):
        return False
    return isinstance(state, Result) or _piano_page(state)


def shown_song(state: State) -> Result | None:
    """The open song's result: the one shown or, on a page of the piano, the drums'."""
    if isinstance(state, Result):
        return state
    return state.previous if _piano_page(state) or isinstance(state, Exporting) else None


@dataclass(frozen=True)
class Abilities:
    """What a state allows: one rule for both apps (the GTK window's actions, the bridge's
    `can_*` fields for the Mac app), so their buttons never differ."""

    open: bool
    cancel: bool
    retry: bool
    close: bool
    export: bool  # the export menu: the sheet if `export_sheet`, the track if `export_track`
    export_sheet: bool  # the PDF and MusicXML: not of a sheet without notes
    export_track: bool  # the drum or piano track: not while the piano is being written
    agree: bool
    not_now: bool
    retry_setup: bool
    remove_models: bool
    show_instrument: bool  # the switch "Drums | Piano"


def abilities(state: State, *, installed: bool, removing: bool) -> Abilities:
    """`installed`: the packaged app, which may remove its own models; `removing`: a removal
    runs. Only then does removing the models depend on more than the state."""
    busy = isinstance(state, BUSY) or (isinstance(state, Result) and state.writing is not None)
    return Abilities(
        open=True,  # a new song cancels what runs
        cancel=isinstance(state, BUSY),
        retry=isinstance(state, Failed) and state.can_retry,
        close=shows_song(state),
        export=isinstance(state, Result),
        export_sheet=isinstance(state, Result) and getattr(state.notation, "empty", None) is None,
        # two models at once need too much memory
        export_track=isinstance(state, Result) and state.writing is None,
        agree=isinstance(state, Consent),
        not_now=isinstance(state, Consent | SetupFailed),
        retry_setup=isinstance(state, SetupFailed),
        remove_models=installed and not removing and not busy,
        show_instrument=isinstance(state, Result) or _piano_page(state),
    )


def open_song(song: Path, previous: State, corrections: api.Corrections = DETECTED) -> Analysing:
    if isinstance(previous, Analysing | Exporting | Failed) or _piano_page(previous):
        previous = previous.previous
    if isinstance(previous, Result) and previous.writing:  # a new song stops the piano's job
        previous = replace(previous, writing=None)
    return Analysing(song, steps.planned(steps.FAST), next(_jobs), previous, corrections)


def write_piano(drums: Result, separation: str) -> Analysing:
    """The piano of the open song; `separation`: how long its first step takes (steps.estimate)."""
    rows = steps.with_detail(steps.planned(steps.PIANO, "piano"), "separate", separation)
    return Analysing(
        drums.song, rows, next(_jobs), replace(drums, writing=None), drums.wanted, "piano"
    )


def at_rest(result: Result) -> Result:
    """The side as it is kept behind the other: without a change still being written."""
    if result.pending is None and result.other is None and result.writing is None:
        return result
    return replace(result, pending=None, other=None, writing=None)


def turned(result: Result) -> Result:
    """The song's other side, this one behind it."""
    if result.other is None:
        raise ValueError("the other side is not written")
    return replace(result.other, other=at_rest(result))


def heard_drums(side: Result) -> api.SongTranscription | None:
    """The drums beside the piano, whose answer on compound time holds for the song; None when
    they have no sheet."""
    drums = side if side.instrument == "drums" else side.other
    return None if drums is None or drums.notation.empty else drums.notation.transcription


def export_drums(result: Result, dest: Path, *, setup: bool) -> Exporting:
    """`setup`: the separator is downloaded first."""
    separator = api.DRUM_TRACK_SEPARATOR
    ids = (f"environment:{separator}", f"weights:{separator}") if setup else ()
    return Exporting(result.song, steps.planned((*ids, "separate")), next(_jobs), result, dest)


def export_piano(result: Result, dest: Path, separation: str, *, setup: bool) -> Exporting:
    """The piano separated again for its track, as the analysis's is gone."""
    separator = api.PIANO_SEPARATOR
    ids = (f"environment:{separator}", f"weights:{separator}") if setup else ()
    rows = steps.planned((*ids, "separate"), "piano")
    rows = steps.with_detail(rows, "separate", separation)
    return Exporting(result.song, rows, next(_jobs), result, dest, "piano")


def song_without(
    result: Result, dest: Path, separation: str, *, setup: bool, purpose: str
) -> Exporting:
    """The song without the shown instrument, whose stem is to be separated first: the steps
    of that instrument's track export (`separation` is the piano's, as for `export_piano`)."""
    if result.instrument == "piano":
        state = export_piano(result, dest, separation, setup=setup)
    else:
        state = export_drums(result, dest, setup=setup)
    return replace(state, purpose=purpose)


def without_failed(instrument: str, name: str) -> str:
    """Why the page says a song without its drums or piano was not made."""
    if instrument == "piano":
        return _("Making the song without the piano of “{name}” did not work.").format(name=name)
    return _("Making the song without the drums of “{name}” did not work.").format(name=name)


def holds(state: State | None, job: int) -> bool:
    """The state is the one whose job has this number."""
    return state is not None and _current(state, job)


def _current(state: State, job: int) -> bool:
    return isinstance(state, Analysing | Exporting | SettingUp) and state.job == job


def consent(missing: tuple[str, ...], song: Path | None = None) -> Consent:
    return Consent(tuple(missing), song)


def start_setup(
    ids: tuple[str, ...],
    song: Path | None = None,
    missing: tuple[str, ...] = (),
    drums: Result | None = None,
) -> SettingUp:
    """`drums`: the download is the piano's, over the open song's drums."""
    state = SettingUp(steps.planned(ids), next(_jobs), song, tuple(missing))
    if drums is None:
        return state
    return replace(state, instrument="piano", previous=replace(drums, writing=None))


def on_setup_step(state: State, job: int, step: api.Step) -> State:
    if not _current(state, job):
        return state
    return replace(state, steps=steps.report_by_id(state.steps, step), grown=0)


def setup_grew(state: State, job: int, grown: int) -> State:
    return replace(state, grown=grown) if _current(state, job) else state


def setup_done(state: State, job: int) -> State:
    """Set up: the empty window (the window then opens the song it was for, if any)."""
    return Empty() if _current(state, job) else state


def on_step(state: State, job: int, step: api.Step) -> State:
    if not _current(state, job):
        return state
    if isinstance(state, Exporting):
        return replace(state, steps=steps.report_by_id(state.steps, step))
    return replace(state, steps=steps.report(state.steps, step))


def step_detail(state: State, job: int, step_id: str, detail: str) -> State:
    """Another line under a step: how long it took."""
    if not _current(state, job):
        return state
    return replace(state, steps=steps.with_detail(state.steps, step_id, detail))


def exported(state: State, job: int) -> State:
    return state.previous if _current(state, job) else state


def finished(
    state: State, job: int, info: api.SongInfo, notation: api.Notation, style: str | None = None
) -> State:
    if not _current(state, job):
        return state
    side = Result(state.song, info, notation, state.corrections, sheet=job, style=style)
    if state.instrument == "piano":
        return replace(side, instrument="piano", other=at_rest(state.previous))
    return side


def correct(result: Result, corrections: api.Corrections) -> Result:
    """A change in the sidebar: the sheet stays until the new one is ready."""
    return replace(result, pending=Pending(next(_jobs), corrections))


def correcting(state: State, job: int) -> bool:
    return isinstance(state, Result) and state.pending is not None and state.pending.job == job


def corrected(state: State, job: int, notation: api.Notation, style: str | None = None) -> State:
    """The newest correction's sheet; an older one finishing late changes nothing."""
    if not correcting(state, job):
        return state
    done = state.pending
    return replace(
        state,
        notation=notation,
        corrections=done.corrections,
        pending=None,
        sheet=done.job,
        style=style,
    )


def correction_failed(state: State, job: int) -> State:
    """The last sheet stays, and so do the values it was made with."""
    return replace(state, pending=None) if correcting(state, job) else state


def cancel(state: State) -> State:
    """What is done stays; a cancelled setup goes on at the next start (the piano's at the next
    switch, its drums are shown again)."""
    if isinstance(state, SettingUp):
        return state.previous or Empty()
    return state.previous if isinstance(state, Analysing | Exporting) else state


def failed(state: State, job: int, error: BaseException) -> State:
    if not _current(state, job):
        return state
    if isinstance(state, SettingUp):
        if isinstance(error, api.Cancelled):
            return state.previous or Empty()
        running = [r.id for r in state.steps if r.state == "running"]
        waiting = [r.id for r in state.steps if r.state == "waiting"]
        step = (running or waiting or [state.steps[-1].id])[0]
        return SetupFailed(
            state.steps,
            step,
            str(error),
            state.missing,
            state.song,
            state.instrument,
            state.previous,
        )
    if isinstance(error, api.Cancelled):
        return state.previous
    name = state.song.name
    if isinstance(error, api.SetupMissing):  # the setup assistant asks, then opens the song
        missing = tuple(error.adapters)
        if isinstance(state, Analysing) and state.instrument == "piano":
            return Consent(missing, state.song, "piano", state.previous)
        return Consent(missing, state.song)
    if isinstance(error, analysis.Unreadable):
        description = _("“{name}” cannot be read. Is it a complete sound file?").format(name=name)
        return Failed(
            state.song,
            "unreadable",
            _("Cannot Read This File"),
            description,
            str(error),
            state.previous,
        )
    if isinstance(state, Exporting):
        if state.purpose != "track":
            description = without_failed(state.instrument, name)
        elif state.instrument == "piano":
            description = _("Saving the piano track of “{name}” did not work.").format(name=name)
        else:
            description = _("Saving the drum track of “{name}” did not work.").format(name=name)
        return Failed(
            state.song,
            "export",
            _("The Export Failed"),
            description,
            str(error),
            state.previous,
            state.instrument,
        )
    description = _("Something went wrong while listening to “{name}”.").format(name=name)
    return Failed(
        state.song,
        "analysis",
        _("The Analysis Failed"),
        description,
        str(error),
        state.previous,
        state.instrument,
    )


def retry(state: Failed) -> Analysing:
    return open_song(state.song, state.previous)
