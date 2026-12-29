"""What's New over the bridge (SPEC.md "What's New after an update", decision 8): `has_news` in
`hello`, the event `news`, the commands `whats_new` and `set_whats_new`, the two settings."""

import pytest
from fakes import wait
from test_bridge import Running

from stickler_app import news, settings


@pytest.fixture
def running():
    made = Running()
    yield made
    made.stop()


def _updated(**values) -> None:
    store = settings.store_path()
    settings.update(
        store, **{"setup_agreed": True, "news_seen": news.current_release() - 1, **values}
    )


def test_hello_says_whether_there_are_news(monkeypatch):
    made = Running()
    try:
        assert wait(lambda: made.stdout.lines())
        assert made.stdout.lines()[0]["has_news"] is True
    finally:
        made.stop()
    monkeypatch.setattr(news, "ITEMS", ())
    made = Running()
    try:
        assert wait(lambda: made.stdout.lines())
        assert made.stdout.lines()[0]["has_news"] is False
    finally:
        made.stop()


def test_the_news_event_comes_once_with_the_whole_payload_when_due():
    _updated()
    made = Running()
    try:
        assert made.send("start") == {"id": 1, "ok": True}
        assert wait(lambda: made.events("news"))
        (event,) = made.events("news")
        assert event["form"] == "window"
        assert event["news"] == news.payload(settings.store_path())
        assert set(event) == {"event", "seq", "form", "news"}
        seqs = [e["seq"] for e in made.events() if e["event"] != "hello"]
        assert seqs == sorted(seqs) == list(range(1, len(seqs) + 1))
        assert settings.load(settings.store_path()).news_seen == str(news.current_release())
    finally:
        made.stop()


def test_no_event_when_nothing_is_due(running):
    assert running.send("start") == {"id": 1, "ok": True}  # fresh settings: a first install
    running.send("settings")
    assert running.events("news") == []


def test_whats_new_answers_with_the_payload_box_or_no_box(running):
    reply = running.send("whats_new")
    assert reply["ok"] is True and reply["news"] == news.payload(settings.store_path())
    assert reply["news"]["on"] is True
    running.send("set_whats_new", on=False)
    assert running.send("whats_new")["news"]["on"] is False


def test_whats_new_is_null_without_items(running, monkeypatch):
    monkeypatch.setattr(news, "ITEMS", ())
    assert running.send("whats_new") == {"id": 1, "ok": True, "news": None}


def test_set_whats_new_is_remembered_at_once_and_checks_its_argument(running):
    assert running.send("set_whats_new", on=False) == {"id": 1, "ok": True, "whats_new": False}
    assert settings.load(settings.store_path()).whats_new is False
    assert running.send("set_whats_new", on=True)["whats_new"] is True
    assert settings.load(settings.store_path()).whats_new is True
    for bad in ("yes", 1, None):
        reply = running.send("set_whats_new", on=bad)
        assert reply["ok"] is False and reply["error"]["code"] == "bad_argument"
    assert running.send("set_whats_new")["error"]["code"] == "bad_argument"


def test_the_settings_reply_carries_the_two_keys(running):
    _updated(whats_new=False)
    reply = running.send("settings")
    assert reply["whats_new"] is False
    assert reply["news_seen"] == str(news.current_release() - 1)
