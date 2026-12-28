"""What's New after an update (SPEC.md "What's New after an update", module `whats-new`): the
running release's news, in one place for the three apps, and when they are due. No GTK here: the
GTK app calls it directly, the Mac and Windows apps through the bridge, which only draws what
`payload` says. Nothing goes online.

Every release writes its own HEADLINE and ITEMS (at most three, each adding to the headline and
holding on every platform) and raises RELEASE; `scripts/whatsnew.py` prints the same words as
the MetaInfo's release entry, and a test compares them."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from stickler_app import settings
from stickler_app.i18n import N_, _

RELEASE = 20
HEADLINE = N_("Stickler found the beat")
ITEMS = (
    N_(
        "MP3s play in step with their sheet: the sound, the clicks and the marker start from the "
        "same place"
    ),
    N_(
        "This window comes once after an update. Untick its box to stop that; “What’s New…” in "
        "the menu opens it again"
    ),
)


def current_release() -> int:
    import stickler

    return int(stickler.__version__)


def payload(store: Path) -> dict[str, Any] | None:
    """The window's content for the apps, translated; None when there is nothing to show
    (`ITEMS` is empty). The title is also the notice's text."""
    if not ITEMS:
        return None
    # Translators: What's New window, its title and the notice's text (title case in English)
    title = _("What’s New in Stickler {release}").format(release=RELEASE)
    return {
        "release": RELEASE,
        "title": title,
        "headline": _(HEADLINE),
        "items": [_(item) for item in ITEMS],
        # Translators: What's New window, the box that keeps these windows coming
        "checkbox": _("Show what’s new after an update"),
        "on": settings.load(store).whats_new,
        "button": _("Continue"),
        "notice": title,
        "notice_button": _("Show"),
    }


def due(store: Path, *, current: int | None = None) -> bool:
    """Whether the window (or the notice) is to be shown at this start. Where the rules say
    "nothing", `news_seen` is recorded here, so the news of an earlier release never shows
    later; a failed write only means the same answer at the next start."""
    current = current_release() if current is None else current
    chosen = settings.load(store)
    if chosen.news_seen >= current:  # the same release, or a downgrade
        return False
    first_install = chosen.news_seen == 0 and not (chosen.setup_agreed or chosen.piano_agreed)
    if first_install or not chosen.whats_new or not ITEMS:
        settings.try_update(store, news_seen=current)
        return False
    return True


def sent(store: Path, *, current: int | None = None) -> bool:
    """Records that the window was sent, so a crash does not bring it back at every start.
    False when the settings cannot be written: it is then shown again at the next start."""
    current = current_release() if current is None else current
    return settings.try_update(store, news_seen=current)
