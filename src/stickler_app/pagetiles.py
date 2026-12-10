"""Which tiles of a sheet page a drawing needs (SPEC.md, module `sheet-view`). Cairo's image
surfaces are limited to 32767 px a side and a song's page is one long page, so the view draws it
in horizontal tiles of a few thousand device pixels, only those a clip touches. Pure arithmetic,
in the page's layout pixels."""

from __future__ import annotations

import math
from typing import NamedTuple

TILE = 2048  # device pixels a tile is high at most, far below cairo's 32767


class Tile(NamedTuple):
    index: int
    top: int  # layout pixels from the page's top
    height: int  # layout pixels; times the pixel density it is at most `TILE` device pixels


def needed(
    page_height: float, density: int, clip_top: float, clip_bottom: float, tile: int = TILE
) -> list[Tile]:
    """The tiles of a page `page_height` layout pixels high, drawn at `density` device pixels
    per layout pixel, that the rows from `clip_top` to `clip_bottom` touch."""
    rows = math.ceil(page_height)
    step = max(1, tile // density)  # layout pixels per tile
    top, bottom = max(clip_top, 0), min(clip_bottom, rows)
    if bottom <= top:
        return []
    first, last = int(top // step), math.ceil(bottom / step) - 1
    return [Tile(k, k * step, min(step, rows - k * step)) for k in range(first, last + 1)]
