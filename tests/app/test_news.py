"""What's New after an update (SPEC.md "What's New after an update"): the texts, when the window
is due and what is recorded. No network and no GTK."""

import importlib.util
import json
from pathlib import Path
from xml.etree import ElementTree

import pytest

import stickler
from stickler_app import jsonfile, news, settings

ROOT = Path(__file__).resolve().parents[2]

_spec = importlib.util.spec_from_file_location("whatsnew", ROOT / "scripts" / "whatsnew.py")
whatsnew = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(whatsnew)


def stored(tmp_path, **values) -> Path:
    store = tmp_path / "stickler" / "settings.json"
    store.parent.mkdir(exist_ok=True)
    store.write_text(json.dumps(values), encoding="utf-8")
    return store


def seen(store: Path) -> int:
    return int(settings.load(store).news_seen)


def test_the_news_are_for_the_running_release_and_at_most_three_items():
    assert int(stickler.__version__) == news.RELEASE
    assert len(news.ITEMS) <= 3


def test_the_metainfo_entry_starts_with_the_headline_and_the_items():
    root = ElementTree.parse(ROOT / "packaging" / "ng.tshia.Stickler.metainfo.xml").getroot()
    (entry,) = [r for r in root.iter("release") if r.get("version") == str(news.RELEASE)]

    def plain(text: str) -> str:
        return " ".join(text.replace("’", "'").split())

    headline = plain(entry.find("description/p").text)
    listed = [plain("".join(li.itertext())) for li in entry.findall("description/ul/li")]
    wanted = [plain(item) for item in news.ITEMS]
    # a release with only fixes (no items) needs no matching entry
    assert not news.ITEMS or (headline == plain(news.HEADLINE) and listed[: len(wanted)] == wanted)


def test_the_script_prints_the_block_for_the_metainfo():
    block = whatsnew.block()
    assert block.startswith(f"<p>{news.HEADLINE}</p>")
    assert block.count("<li>") == len(news.ITEMS)


def test_the_running_release_is_the_default_for_the_comparison(tmp_path):
    store = stored(tmp_path, news_seen=news.current_release(), setup_agreed=True)
    assert news.due(store) is False
    settings.update(store, news_seen=news.current_release() - 1)
    assert news.due(store) is True
    assert news.sent(store) and seen(store) == news.current_release()


def test_the_payload_has_every_text_the_apps_draw(tmp_path):
    store = tmp_path / "settings.json"
    got = news.payload(store)
    assert set(got) == {
        "release", "title", "headline", "items", "checkbox", "on", "button", "notice",
        "notice_button",
    }  # fmt: skip
    assert got["release"] == news.RELEASE
    assert got["title"] == got["notice"] == f"What’s New in Stickler {news.RELEASE}"
    assert got["items"] == list(news.ITEMS) and got["on"] is True
    assert (got["button"], got["notice_button"]) == ("Continue", "Show")
    settings.update(store, whats_new=False)
    assert news.payload(store)["on"] is False


def test_the_payload_is_none_without_items(tmp_path, monkeypatch):
    monkeypatch.setattr(news, "ITEMS", ())
    assert news.payload(tmp_path / "settings.json") is None


def test_a_first_install_shows_nothing_and_records_the_release(tmp_path):
    store = tmp_path / "settings.json"  # none yet
    assert news.due(store, current=20) is False
    assert seen(store) == 20
    assert news.due(store, current=20) is False


def test_the_windows_installers_file_is_a_first_install(tmp_path):
    store = stored(tmp_path, updates_asked=True, check_updates=True)
    assert news.due(store, current=20) is False
    assert seen(store) == 20


@pytest.mark.parametrize("agreed", ["setup_agreed", "piano_agreed"])
def test_an_update_from_a_release_that_stored_nothing_shows_the_window_once(tmp_path, agreed):
    store = stored(tmp_path, **{agreed: True})
    assert news.due(store, current=20) is True
    assert seen(store) == 0  # recorded when it is sent
    assert news.sent(store, current=20) is True
    assert news.due(store, current=20) is False


def test_a_skipped_release_still_shows_the_running_ones_news_only(tmp_path):
    store = stored(tmp_path, news_seen=18)
    assert news.due(store, current=20) is True
    news.sent(store, current=20)
    assert seen(store) == 20


def test_the_same_release_and_a_downgrade_show_nothing_and_never_lower_it(tmp_path):
    store = stored(tmp_path, news_seen=20, setup_agreed=True)
    assert news.due(store, current=20) is False
    assert news.due(store, current=19) is False
    assert seen(store) == 20


def test_with_the_box_off_nothing_shows_but_the_release_is_recorded(tmp_path):
    store = stored(tmp_path, news_seen=18, whats_new=False)
    assert news.due(store, current=20) is False
    assert seen(store) == 20
    settings.update(store, whats_new=True)  # turned on later: nothing old
    assert news.due(store, current=21) is True
    assert news.due(store, current=20) is False


def test_dotted_releases_are_compared_as_pairs(tmp_path):
    store = stored(tmp_path, news_seen=21, setup_agreed=True)
    assert news.due(store, current="21.0") is False
    assert news.due(store, current="21.1") is True
    assert news.sent(store, current="22.9") is True
    assert news.due(store, current="22.10") is True
    assert news.due(store, current="22.1") is False


def test_a_dotted_releases_news_name_it_as_text(tmp_path, monkeypatch):
    monkeypatch.setattr(news, "RELEASE", "22.10")
    got = news.payload(stored(tmp_path))
    assert got is not None and got["release"] == "22.10"
    assert got["title"] == "What’s New in Stickler 22.10"


def test_a_release_without_items_shows_nothing_but_is_recorded(tmp_path, monkeypatch):
    monkeypatch.setattr(news, "ITEMS", ())
    store = stored(tmp_path, news_seen=18)
    assert news.due(store, current=20) is False
    assert seen(store) == 20


@pytest.mark.parametrize("bad", ["x", -3, 2.5, True, None, [20]])
def test_a_broken_value_falls_back_to_the_default(tmp_path, bad):
    store = stored(tmp_path, news_seen=bad, whats_new=bad, setup_agreed=True)
    assert settings.load(store).news_seen == "0"
    assert settings.load(store).whats_new is (bad is not False)
    assert news.due(store, current=20) is True  # as an update from 19


def test_a_settings_file_that_cannot_be_written_does_not_stop_the_start(tmp_path, monkeypatch):
    def refuse(*_args, **_kwargs):
        raise PermissionError("read only")

    monkeypatch.setattr(jsonfile, "write", refuse)
    first = stored(tmp_path)
    assert news.due(first, current=20) is False  # a first install, the record is lost
    updated = stored(tmp_path, news_seen=18)
    assert news.due(updated, current=20) is True
    assert news.sent(updated, current=20) is False  # shown again at the next start
    assert seen(updated) == 18
