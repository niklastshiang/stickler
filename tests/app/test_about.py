"""The About windows of the three apps link to the same places (SPEC.md, `about-links`)."""

import re
from pathlib import Path

import pytest

from stickler_app import about

ROOT = Path(__file__).resolve().parents[2]
PAIR = re.compile(r'\("([^"]+)", "(https://[^"]+)"\)')


@pytest.mark.parametrize(
    "file",
    ["mac/SticklerCore/Sources/SticklerCore/About.swift", "win/SticklerCore/About.cs"],
)
def test_the_mac_and_windows_apps_have_the_same_links_and_models(file):
    text = (ROOT / file).read_text(encoding="utf-8")
    assert tuple(PAIR.findall(text)) == (*about.LINKS, *about.MODELS)
    assert f'"{about.ISSUES}"' in text
    assert f'"{about.REPORT}"' in text and f'"{about.THANKS}"' in text


def test_every_address_is_https_and_named_once():
    addresses = [url for _name, url in (*about.LINKS, *about.MODELS)] + [about.ISSUES]
    assert len(set(addresses)) == len(addresses)
    assert all(url.startswith("https://") for url in addresses)
