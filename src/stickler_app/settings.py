"""The app's settings: the appearance and the note size (design screen 9), the volumes, the
consent to download, the check for updates at start and the pale uncertain notes, stored as
JSON in $XDG_CONFIG_HOME/stickler/settings.json. A missing or bad value falls back to its
default without spoiling the others."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from stickler import notation, release_number
from stickler_app import jsonfile, paths, zoom

APPEARANCES = ("system", "light", "dark")


@dataclass(frozen=True)
class Settings:
    appearance: str = "system"  # follow the system's light or dark style
    zoom: float = 1.0  # note size: 1.0 is the window's width
    song_volume: float = 0.7  # playback, 0 to 1; a little down, so the clicks stand out
    hits_volume: float = 1.0
    setup_agreed: bool = False  # the models may be downloaded (setup-assistant, screen 1)
    check_updates: bool = False  # ask GitHub for a newer release at start ("Check for updates")
    # a release number as text, "0" for none; up to release 21 written as an integer
    update_shown: str = "0"  # the newest release the notice at start has shown
    updates_asked: bool = False  # the welcome page (or the Windows installer) offered the check
    # how drums are written: "compact" (Stickler's way) or "gould" (SPEC.md "Notation after Gould")
    notation_style: str = "compact"
    piano_agreed: bool = False  # the piano's two models may be downloaded (module piano-app)
    # notes the model was not sure of are drawn paler on the screen (release 18; never in the
    # PDF or the MusicXML)
    uncertain_notes: bool = True
    # the Windows app's corrections pane is open (it keeps this here, not in a file of its own)
    corrections_shown: bool = False
    # the What's New window after an update is wanted (module whats-new), and the newest release
    # whose news were sent or skipped on this computer (never lowered)
    whats_new: bool = True
    news_seen: str = "0"

    def __post_init__(self) -> None:
        """A release number handed over as an integer is kept as its text."""
        for name in ("update_shown", "news_seen"):
            object.__setattr__(self, name, _release(getattr(self, name)))


def store_path(env: Mapping[str, str] = os.environ) -> Path:
    """$XDG_CONFIG_HOME/stickler/settings.json; in the Mac app its data folder."""
    return paths.config_home(env) / "settings.json"


def load(store: Path) -> Settings:
    """The stored settings; the default for each one that is missing or cannot be read."""
    try:
        raw = json.loads(store.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings()
    if not isinstance(raw, dict):
        return Settings()
    appearance = raw.get("appearance")
    return Settings(
        appearance if appearance in APPEARANCES else Settings.appearance,
        _number(raw.get("zoom"), zoom.SMALLEST, zoom.LARGEST, Settings.zoom),
        _number(raw.get("song_volume"), 0.0, 1.0, Settings.song_volume),
        _number(raw.get("hits_volume"), 0.0, 1.0, Settings.hits_volume),
        raw.get("setup_agreed") is True,
        raw.get("check_updates") is True,
        _release(raw.get("update_shown")),
        raw.get("updates_asked") is True,
        style if (style := raw.get("notation_style")) in notation.STYLES else "compact",
        raw.get("piano_agreed") is True,
        raw.get("uncertain_notes") is not False,  # on unless it was turned off
        raw.get("corrections_shown") is True,
        raw.get("whats_new") is not False,  # on unless it was turned off
        _release(raw.get("news_seen")),
    )


def _release(value: object) -> str:
    """The release number stored: an integer as older releases wrote it, or text."""
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value) if value >= 0 else "0"
    if isinstance(value, str):
        try:
            release_number.parse(value)
        except ValueError:
            return "0"
        return value
    return "0"


def _number(value: object, lowest: float, highest: float, default: float) -> float:
    valid = isinstance(value, int | float) and not isinstance(value, bool)
    return float(value) if valid and lowest <= value <= highest else default


def save(store: Path, chosen: Settings) -> None:
    jsonfile.write(store, asdict(chosen))


def update(store: Path, **changes) -> Settings:
    """Changes some settings and keeps the others."""
    chosen = replace(load(store), **changes)
    save(store, chosen)
    return chosen


def try_update(store: Path, **changes) -> bool:
    """`update`, for a setting that still holds for this run when it cannot be saved: False
    then, instead of the error."""
    try:
        update(store, **changes)
    except OSError:
        return False
    return True
