"""What a sheet without notes says (SPEC.md "Say why a sheet is empty"): one title and one
sentence per reason, the same in every app. The GTK app shows them directly, the bridge sends
them translated, as it sends a failed analysis's."""

from __future__ import annotations

from dataclasses import dataclass

from stickler_app.i18n import N_, _

TEXTS = {
    "no_drums": (
        # Translators: shown in place of the sheet music when no drum hit was heard
        N_("No Drums Found"),
        N_(
            "Stickler heard no drums in this song. A song without drums, a very quiet one or "
            "a test tone gives no notes."
        ),
    ),
    "no_beat": (
        # Translators: shown in place of the sheet music when there were drum hits, but the
        # beat tracker found no beat to write them on
        N_("No Beat Found"),
        N_(
            "Stickler heard drums, but no steady beat to write them on, as in a test tone or "
            "a song without a pulse."
        ),
    ),
}


@dataclass(frozen=True)
class Page:
    reason: str  # "no_drums" or "no_beat"
    title: str
    description: str


def page(reason: str) -> Page:
    """The page for `reason`, in the reader's language."""
    title, description = TEXTS[reason]
    return Page(reason, _(title), _(description))
