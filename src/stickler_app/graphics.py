"""Whether the two separators run on the graphics card (SPEC.md, module `graphics-card`): the
reader's choice, what it is called and what it costs. The card itself is `stickler.gpu`'s."""

from __future__ import annotations

import sys
from dataclasses import dataclass

from stickler import api, gpu
from stickler_app import settings
from stickler_app.i18n import _, number

# What PyTorch for an NVIDIA card takes on disk beyond the one for the CPU, per separator (both
# the same to 0.02 GB; `models-graphics` on GitHub's Linux and Windows, 2026-12-29)
NVIDIA_EXTRA = 2_600_000_000 if sys.platform == "win32" else 4_700_000_000


@dataclass(frozen=True)
class Choice:
    """The box on the consent pages and the menu's entry."""

    label: str
    detail: str
    on: bool


def chosen() -> bool:
    """The separators are to run on the card. Until the reader has chosen: on a Mac yes, since it
    costs nothing; with an NVIDIA card no, because of its download."""
    card = gpu.card()
    if card is None:
        return False
    wanted = settings.load(settings.store_path()).graphics
    return card.kind == "apple" if wanted is None else wanted


def choice() -> Choice | None:
    """None without a card the models can run on: then nothing is offered."""
    card = gpu.card()
    if card is None:
        return None
    if card.kind == "apple":
        # Translators: a box and a menu entry on the Mac; "graphics chip" is Apple silicon's GPU
        return Choice(
            _("Use the Mac’s Graphics Chip"),
            _("Separating the piano or the drums goes faster. Nothing more is downloaded."),
            chosen(),
        )
    # Translators: a box and a menu entry; {card} is the card's name, e.g. NVIDIA GeForce RTX 4060
    label = _("Use the Graphics Card ({card})").format(card=card.name)
    detail = _(
        "Separating the piano or the drums goes much faster. For each of the two, about "
        "{size:n} GB more are downloaded when it is first needed."
    ).format(size=number(NVIDIA_EXTRA / 1e9))
    return Choice(label, detail, chosen())


def device() -> str:
    """The `device` for stickler.api. Without a card "auto", as before there was a choice."""
    if chosen():
        return api.GRAPHICS
    return "auto" if gpu.card() is None else "cpu"


def ran_on() -> str:
    """What a separation's meta.json calls the device it would run on now."""
    return "gpu" if chosen() else "cpu"


def setup_device(adapter: str) -> str:
    """Which environment is set up for the adapter: PyTorch for the card only where it is used.
    On a Mac the plain one runs on the graphics chip as well."""
    card = gpu.card()
    nvidia = card is not None and card.kind == "nvidia"
    return "cuda" if nvidia and adapter in gpu.ADAPTERS and chosen() else "cpu"
