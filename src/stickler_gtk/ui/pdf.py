"""Sheet music as PDF (SPEC.md, module `sheet-view`): Verovio's A4 pages drawn with librsvg into
a cairo PDF. The Leipzig font reaches librsvg through fontconfig, so the tempo mark is drawn.

Without Leipzig (a script outside scripts/gtk.sh, a broken install) Pango draws the tempo mark's
note as a stand-in box with its code, which cairo embeds as a Type 3 font whose glyph reaches
past its bounding box; Ghostscript and Poppler then draw a black bar down every page (found
2026-12-06). The PDF then leaves out the note instead: "= 140" rather than a ruined page."""

from __future__ import annotations

import re
from pathlib import Path

import cairo
from gi.repository import PangoCairo, Rsvg

from stickler_app import engraving

A4_POINTS = (595.28, 841.89)  # 210 × 297 mm
MUSIC_FONT = "Leipzig"  # Verovio's font for the music symbols in text (the tempo mark's note)
_MUSIC_TEXT = re.compile(f'<tspan font-family="{MUSIC_FONT}"[^>]*>[^<]*</tspan>')


def has_font(family: str) -> bool:
    """Whether Pango, and so librsvg, can draw text in `family`."""
    return any(f.get_name() == family for f in PangoCairo.FontMap.get_default().list_families())


def without_music_text(svg: str) -> str:
    """The page without the text set in the music font."""
    return _MUSIC_TEXT.sub("", svg)


def write_pdf(pages: list[engraving.Page], dest: Path, *, title: str = "") -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    surface = cairo.PDFSurface(str(dest), *A4_POINTS)
    if title:
        surface.set_metadata(cairo.PDFMetadata.TITLE, title)
    surface.set_metadata(cairo.PDFMetadata.CREATOR, "Stickler")
    cr = cairo.Context(surface)
    viewport = Rsvg.Rectangle()
    viewport.x, viewport.y = 0, 0
    viewport.width, viewport.height = A4_POINTS
    music_font = has_font(MUSIC_FONT)
    for page in pages:
        svg = page.svg if music_font else without_music_text(page.svg)
        Rsvg.Handle.new_from_data(svg.encode()).render_document(cr, viewport)
        cr.show_page()
    surface.finish()
    return dest
