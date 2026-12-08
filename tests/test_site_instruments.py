"""The website shows every instrument alike (SPEC.md "Website", "Change 2026-12-08")."""

import re
from pathlib import Path

import pytest

SITE = Path(__file__).resolve().parents[1] / "site"
INSTRUMENTS = ["drums", "piano"]  # in the order of the app's switch


def _section(html: str, name: str) -> str:
    part = html[html.index(f'<section id="{name}"') :]
    return part[: part.index("</section>")]


def _parts(section: str) -> dict[str, list[str]]:
    """Each instrument's tags, in order, from its `data-instrument` to the next one's."""
    pieces = re.split(r'<\w+[^>]*data-instrument="(\w+)"[^>]*>', section)[1:]
    names, bodies = pieces[::2], pieces[1::2]
    assert len(set(names)) == len(names)
    return {n: re.findall(r"<(h\d|svg|dl|dt|p)\b", b) for n, b in zip(names, bodies, strict=True)}


@pytest.mark.parametrize("folder", ["", "de/"])
def test_every_instrument_has_the_same_place_on_the_start_page(folder):
    html = (SITE / folder / "index.html").read_text(encoding="utf-8")
    assert list(_parts(_section(html, "needs"))) == INSTRUMENTS
    for name in ("instruments", "good"):
        parts = _parts(_section(html, name))
        assert list(parts) == INSTRUMENTS
        shapes = [p[: len(parts["drums"])] for p in parts.values()]
        assert all(shape == shapes[0] for shape in shapes), (name, parts)
    # the choice of the instrument comes before everything that depends on it
    assert html.index('id="instruments"') < html.index('id="how"') < html.index('id="good"')


@pytest.mark.parametrize("folder", ["", "de/"])
def test_every_instrument_has_its_own_part_on_the_accuracy_page(folder):
    html = (SITE / folder / "accuracy.html").read_text(encoding="utf-8")
    found = re.findall(r'<h2 id="(\w+)">', html)
    assert found == ["works", *INSTRUMENTS]
    start = (SITE / folder / "index.html").read_text(encoding="utf-8")
    for name in INSTRUMENTS:
        assert f'href="accuracy.html#{name}"' in _section(start, "good")


@pytest.mark.parametrize("folder", ["", "de/"])
def test_the_first_view_puts_no_instrument_before_the_others(folder):
    """The title, the description's first words and the hero speak of sheet music; whoever names
    one instrument there names them all."""
    html = (SITE / folder / "index.html").read_text(encoding="utf-8")
    hero = html[html.index('<section class="wrap hero"') :]
    hero = hero[: hero.index("</section>")]
    words = {"drums": r"drum|Schlagzeug", "piano": r"pian|Klavier"}
    for text in (
        re.search(r"<title>(.*?)</title>", html).group(1),
        re.search(r'name="description" content="(.*?)"', html).group(1),
        *re.findall(
            r"<(?:p|li|h1|figcaption)\b[^>]*>(.*?)</(?:p|li|h1|figcaption)>", hero, re.DOTALL
        ),
    ):
        named = {name for name, word in words.items() if re.search(word, text, re.IGNORECASE)}
        assert named in (set(), set(INSTRUMENTS)), text
