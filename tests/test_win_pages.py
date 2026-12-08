"""The Windows app's pages (`win/Stickler/*.xaml`): what the compiler accepts and only a look at
the window shows. The app itself is built and photographed by the workflow `win`."""

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

PAGES = sorted((Path(__file__).resolve().parents[1] / "win" / "Stickler").glob("*.xaml"))


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_what_scrolls_is_not_limited_in_width_itself(page):
    """A ScrollViewer places a child with a MaxWidth by the child's own content, not in the
    middle: the steps of "Reach The Top" stood 135 pixels too far right (2026-12-08, release 16's
    test build). Inside a Grid, which fills the view, the same child stands in the middle."""
    for element in ET.parse(page).iter():
        if element.tag.endswith("}ScrollViewer"):
            for child in element:
                assert "MaxWidth" not in child.attrib, f"{page.name}: put it into a Grid"


def test_the_pages_are_found():
    assert "MainWindow.xaml" in [page.name for page in PAGES]
