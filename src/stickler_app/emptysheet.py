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
    "no_piano": (
        # Translators: shown in place of the sheet music when no piano was heard
        N_("No Piano Found"),
        N_(
            "Stickler heard no piano in this song, or only a few notes that come from other "
            "instruments."
        ),
    ),
}
PIANO_NO_BEAT = N_(
    "Stickler heard a piano, but no steady beat to write it on, as in a free introduction or "
    "a song without a pulse."
)


@dataclass(frozen=True)
class Page:
    reason: str  # "no_drums", "no_piano" or "no_beat"
    title: str
    description: str


def page(reason: str, instrument: str = "drums") -> Page:
    """The page for `reason`, in the reader's language."""
    title, description = TEXTS[reason]
    if reason == "no_beat" and instrument == "piano":
        description = PIANO_NO_BEAT
    return Page(reason, _(title), _(description))
