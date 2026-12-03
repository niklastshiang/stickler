"""Translations through gettext, domain `stickler` (SPEC.md, module `app-shell`).

Every text the app shows goes through `_()`; `N_()` only marks a string for extraction where
it is translated later (constants). The catalogues are `<localedir>/<lang>/LC_MESSAGES/
stickler.mo`: in development `scripts/gtk.sh` builds them from `po/` into the app environment,
in the Flatpak they are installed under `/app/share/locale`. No GTK here: the app's logic uses
the same functions."""

from __future__ import annotations

import gettext
from dataclasses import dataclass
from pathlib import Path

DOMAIN = "stickler"
# the app's languages that write a decimal comma; English (and no catalogue) writes a point
DECIMAL_COMMA = frozenset({"de", "es", "fr"})

_translation: gettext.NullTranslations = gettext.NullTranslations()


def default_localedir() -> Path:
    import stickler_app

    return stickler_app.prefix() / "share" / "locale"


def setup(localedir: Path | None = None) -> None:
    """Loads the catalogue for the user's language (LANGUAGE, LC_ALL, LC_MESSAGES, LANG);
    without one, the English source texts stay."""
    global _translation
    _translation = gettext.translation(DOMAIN, localedir or default_localedir(), fallback=True)


def translation() -> gettext.NullTranslations:
    return _translation


def _(message: str) -> str:
    return _translation.gettext(message)


def ngettext(singular: str, plural: str, n: int) -> str:
    return _translation.ngettext(singular, plural, n)


def N_(message: str) -> str:
    return message


def language() -> str:
    """The language of the loaded catalogue ("de" for "de_DE"); "en" without one."""
    found = _translation.info().get("language", "")
    return found.replace("-", "_").split("_")[0].lower() or "en"


@dataclass(frozen=True)
class Number:
    """A number for a `{name:n}` placeholder, written with the decimal mark of the language
    the texts are in. Python's own `n` follows the process's LC_NUMERIC: GTK sets it, but the
    Mac and Windows apps start the core with LANGUAGE alone, so their German read "3.9 GB"."""

    value: float

    def __format__(self, spec: str) -> str:
        text = format(self.value, "g" if spec == "n" else spec)
        return text.replace(".", ",") if language() in DECIMAL_COMMA else text


def number(value: float) -> Number:
    return Number(value)
