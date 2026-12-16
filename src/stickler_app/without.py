"""The switch "Without Drums" / "Without Piano" in the playback bar and the export entry for
the song without the instrument (SPEC.md "Play without your instrument, and uncertain notes",
decisions 8-13), without GTK: what they say and when they are available. The files themselves
are made by the controller (`play_without`, `export_song_without`)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from stickler_app.controller import TrackCost, WithoutReady
from stickler_app.i18n import _

Shown = tuple[Path | None, str]  # the song and the instrument that is shown


@dataclass(frozen=True)
class Question:
    """The question before the instrument is separated (design board 21)."""

    heading: str
    body: str
    accept: str


def label(instrument: str) -> str:
    return _("Without Piano") if instrument == "piano" else _("Without Drums")


def hint(instrument: str) -> str:
    if instrument == "piano":
        return _("Play the song without its piano")
    return _("Play the song without its drums")


def sensitive(hear: str, *, allowed: bool) -> bool:
    """Greyed out while only the hits are heard (it keeps its state for "Song" and "Both"),
    and while the song without the instrument cannot be made (`allowed`)."""
    return allowed and hear != "hits"


def words(instrument: str, purpose: str) -> tuple[str, str]:
    """The heading of the question before a separation and the button that goes on, for what the
    file is: the instrument's track ("track"), the song without it saved ("without") or made to
    play ("play", whose button says what happens)."""
    piano = instrument == "piano"
    # Translators: the question before the instrument is separated for the first time, to play
    # the song without it; the time and the download follow as its text, then this button
    if purpose == "play":
        if piano:
            return _("Play Without the Piano?"), _("Separate the Piano")
        return _("Play Without the Drums?"), _("Separate the Drums")
    if purpose == "without":
        heading = (
            _("Save the Song Without the Piano?")
            if piano
            else _("Save the Song Without the Drums?")
        )
    else:
        heading = _("Save the Piano Track?") if piano else _("Save the Drum Track?")
    return heading, _("Choose Where to Save…")


def question(instrument: str, cost: TrackCost, purpose: str = "play") -> Question | None:
    """None when nothing has to be separated: the file or the stem is there."""
    if not cost.minutes:
        return None
    heading, accept = words(instrument, purpose)
    return Question(heading, cost.text, accept)


def export_entry(instrument: str) -> tuple[str, str]:
    """The entry's title and its line in the export menu."""
    title = _("Song without Piano…") if instrument == "piano" else _("Song without Drums…")
    return title, _("As FLAC or WAV")


def export_heading(instrument: str) -> str:
    """The question before a separation for the export is the instrument's track's."""
    return _("Save the Piano Track?") if instrument == "piano" else _("Save the Drum Track?")


def stays_on(was: Shown, now: Shown) -> bool:
    """Decision 9: off again when another song is opened or the other instrument is shown."""
    return was == now and now[0] is not None


def arrived(event: WithoutReady, *, wanted: Shown | None) -> bool:
    """Whether the file that was made is played: only while the switch is on for the song and
    the instrument it was made for."""
    return wanted is not None and wanted == (event.song, event.instrument)


def steps_title(instrument: str, purpose: str) -> str:
    """The steps page's title while an instrument is separated again: for its track, for the
    song without it saved, or for the song without it to play (`session.Exporting.purpose`)."""
    piano = instrument == "piano"
    if purpose == "without":
        return _("Saving the Song without Piano") if piano else _("Saving the Song without Drums")
    if purpose == "play":
        return (
            _("Preparing the Song without Piano")
            if piano
            else _("Preparing the Song without Drums")
        )
    return _("Saving the Piano Track") if piano else _("Saving the Drum Track")
