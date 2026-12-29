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

from stickler import release_number
from stickler_app import settings
from stickler_app.i18n import N_, _

RELEASE = 21
HEADLINE = N_("Stickler flexes its ARM: it now runs on Linux computers with an ARM processor, too")
ITEMS = (
    N_(
        "The About window links to Stickler’s website, its author’s Telegram channel and the page "
        "to report a problem"
    ),
    N_("It also thanks the open models that Stickler works with"),
)


def current_release() -> int | str:
    import stickler

    return release_number.parse(stickler.__version__).wire


def payload(store: Path) -> dict[str, Any] | None:
    """The window's content for the apps, translated; None when there is nothing to show
    (`ITEMS` is empty). The title is also the notice's text."""
    if not ITEMS:
        return None
    # Translators: What's New window, its title and the notice's text (title case in English)
    title = _("What’s New in Stickler {release}").format(release=RELEASE)
    return {
        "release": release_number.parse(str(RELEASE)).wire,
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


def due(store: Path, *, current: int | str | None = None) -> bool:
    """Whether the window (or the notice) is to be shown at this start. Where the rules say
    "nothing", `news_seen` is recorded here, so the news of an earlier release never shows
    later; a failed write only means the same answer at the next start."""
    current = current_release() if current is None else current
    chosen = settings.load(store)
    seen = release_number.parse(str(chosen.news_seen))
    if seen >= release_number.parse(str(current)):  # the same release, or a downgrade
        return False
    first_install = seen.major == 0 and not (chosen.setup_agreed or chosen.piano_agreed)
    if first_install or not chosen.whats_new or not ITEMS:
        settings.try_update(store, news_seen=current)
        return False
    return True


def sent(store: Path, *, current: int | str | None = None) -> bool:
    """Records that the window was sent, so a crash does not bring it back at every start.
    False when the settings cannot be written: it is then shown again at the next start."""
    current = current_release() if current is None else current
    return settings.try_update(store, news_seen=current)
