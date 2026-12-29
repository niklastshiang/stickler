"""A release number as text (owner, 2026-12-29): `N`, the form up to release 21 and read as major
N, minor 0, or `<major>.<minor>`. No third part, no leading zeros; not SemVer. A tag is `v` and
the number. Stdlib only: the release scripts load this file by itself, on the runner's Python."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_PART = r"(?:0|[1-9][0-9]*)"
PATTERN = rf"{_PART}(?:\.{_PART})?"


@dataclass(frozen=True, order=True)
class Release:
    """Compares as the pair (major, minor): `21` and `21.0` are the same release."""

    major: int
    minor: int = 0
    dotted: bool = field(default=False, compare=False)  # written with a minor part

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}" if self.dotted else str(self.major)

    @property
    def wire(self) -> int | str:
        """As the bridge sends it: a dotted number only as text, for as a JSON number 22.10
        would be 22.1."""
        return str(self) if self.dotted else self.major


def parse(text: str) -> Release:
    """The release `text` names; ValueError for anything else."""
    if not re.fullmatch(PATTERN, text):
        raise ValueError(f"{text!r} is no release number")
    major, dot, minor = text.partition(".")
    return Release(int(major), int(minor or 0), bool(dot))
