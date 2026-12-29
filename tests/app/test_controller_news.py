"""The quiet moment for What's New (SPEC.md "What's New after an update", decisions 4 and 5): the
controller asks news.due once at the start, holds the answer until the empty page is there (a
window) or, when a song was opened, until its result is on screen (a notice), never over the
consent, the setup, a failed setup or an analysis, and sends it at most once per start."""

import threading
import time

import pytest
from fakes import FakeApi, FakePiano, FakeSetup, wait
from test_controller import Host

from stickler import api
from stickler_app import controller, news, session, settings

RELEASE = news.current_release()


@pytest.fixture
def host():
    return Host()


@pytest.fixture
def song(tmp_path):
    path = tmp_path / "eye.flac"
    path.write_bytes(b"a song")
    return path


def _updated(**values) -> None:
    """An update from release 18 by someone who has used Stickler."""
    store = settings.store_path()
    settings.update(store, **{"setup_agreed": True, "news_seen": RELEASE - 1, **values})


def _news(host) -> list[controller.News]:
    with host.lock:
        return [e for e in host.events if isinstance(e, controller.News)]


def _seen() -> int:
    return int(settings.load(settings.store_path()).news_seen)


def _made(host) -> controller.Controller:
    return controller.Controller(post=host.post)


def _slow_check(monkeypatch, missing=()):
    """A model check that waits until released: the reader can act before it ends."""
    checked = threading.Event()

    def check(*_a, **_kw):
        checked.wait(5)
        return list(missing)

    monkeypatch.setattr(api, "mode_ready", check)
    return checked


def test_the_empty_page_gets_the_window_once_and_it_is_recorded_as_sent(host):
    _updated()
    ctl = _made(host)
    ctl.start()
    assert wait(lambda: _news(host))
    (event,) = _news(host)
    assert event.form == "window"
    assert event.news == news.payload(settings.store_path())
    assert _seen() == RELEASE
    ctl.close()  # the empty page again: not a second time
    time.sleep(0.1)
    assert len(_news(host)) == 1
    ctl.shutdown()


@pytest.mark.parametrize(
    "values",
    [
        {"news_seen": RELEASE},  # the same release
        {"news_seen": RELEASE + 1},  # a downgrade
        {"whats_new": False},
        {"setup_agreed": False, "news_seen": 0},  # a first install
    ],
)
def test_nothing_is_sent_when_it_is_not_due(host, values):
    _updated(**values)
    ctl = _made(host)
    ctl.start()
    time.sleep(0.2)
    assert _news(host) == []
    ctl.shutdown()


def test_it_is_asked_before_the_reader_can_agree_so_a_first_install_is_no_update(monkeypatch, host):
    FakeSetup(monkeypatch)
    ctl = _made(host)
    ctl.start()
    assert wait(lambda: isinstance(ctl.state, session.Consent))
    assert _seen() == RELEASE  # recorded as a first install, before the consent
    assert ctl.agree()
    assert wait(lambda: ctl.state == session.Empty())
    time.sleep(0.1)
    assert _news(host) == []  # setup_agreed is set now, but it was asked already
    ctl.shutdown()


def test_never_over_the_consent_and_the_window_comes_when_it_is_left(monkeypatch, host):
    FakeSetup(monkeypatch)
    _updated(setup_agreed=False, piano_agreed=True)  # used the piano, never agreed the drums
    ctl = _made(host)
    ctl.start()
    assert wait(lambda: isinstance(ctl.state, session.Consent))
    time.sleep(0.2)
    assert _news(host) == [] and _seen() == RELEASE - 1  # it waits: a later start shows it
    assert ctl.not_now()
    assert [e.form for e in _news(host)] == ["window"]
    assert _seen() == RELEASE
    ctl.shutdown()


def test_never_over_the_setup_and_the_window_follows_the_empty_page(monkeypatch, host):
    """The models set up again after the update, then the empty page."""
    fake = FakeSetup(monkeypatch, missing=("adtof",), hold=True)
    _updated()
    ctl = _made(host)
    ctl.start()
    assert wait(lambda: isinstance(ctl.state, session.SettingUp))
    time.sleep(0.2)
    assert _news(host) == []
    fake.release.set()
    assert wait(lambda: ctl.state == session.Empty())
    assert wait(lambda: _news(host))
    assert [e.form for e in _news(host)] == ["window"]
    ctl.shutdown()


def test_a_cancelled_setup_leads_to_the_empty_page_and_the_window(monkeypatch, host):
    FakeSetup(monkeypatch, hold=True)
    _updated()
    ctl = _made(host)
    ctl.start()
    assert wait(lambda: isinstance(ctl.state, session.SettingUp))
    assert _news(host) == []
    assert ctl.cancel()
    assert [e.form for e in _news(host)] == ["window"]
    ctl.shutdown()


def test_a_failed_setup_shows_nothing_until_the_empty_page_is_back(monkeypatch, host):
    FakeSetup(monkeypatch, missing=("adtof",), fail="environment:adtof")
    _updated()
    ctl = _made(host)
    ctl.start()
    assert wait(lambda: isinstance(ctl.state, session.SetupFailed))
    time.sleep(0.2)
    assert _news(host) == []
    assert ctl.not_now()
    assert [e.form for e in _news(host)] == ["window"]
    ctl.shutdown()


def test_a_song_handed_over_at_launch_gives_the_notice_with_its_result(monkeypatch, host, song):
    fake = FakeApi(monkeypatch, hold=True)
    checked = _slow_check(monkeypatch)
    _updated()
    ctl = _made(host)
    ctl.start()
    ctl.open(song)  # double click, Open With: before the check has ended
    assert wait(lambda: isinstance(ctl.state, session.Analysing))
    checked.set()
    time.sleep(0.2)
    assert _news(host) == []  # never over an analysis
    fake.release.set()
    assert wait(lambda: isinstance(ctl.state, session.Result))
    assert wait(lambda: _news(host))
    (event,) = _news(host)
    assert event.form == "notice" and event.news["title"] == event.news["notice"]
    assert _seen() == RELEASE
    ctl.shutdown()


def test_a_song_opened_by_hand_before_the_window_came_gets_a_notice_not_a_window(
    monkeypatch, host, song
):
    FakeApi(monkeypatch)
    checked = _slow_check(monkeypatch)
    _updated()
    ctl = _made(host)
    ctl.start()
    ctl.open(song)
    assert wait(lambda: isinstance(ctl.state, session.Result))
    checked.set()
    assert wait(lambda: _news(host))
    assert [e.form for e in _news(host)] == ["notice"]
    ctl.close()  # the empty page afterwards: no window, it was sent
    time.sleep(0.1)
    assert len(_news(host)) == 1
    ctl.shutdown()


def test_a_launch_song_that_fails_or_is_closed_waits_for_a_result_and_never_makes_a_window(
    monkeypatch, host, song
):
    """The least intrusive answer: once a song was opened this start, the news is a notice
    with some song's result; a failed song and the empty page after it show nothing."""
    fake = FakeApi(monkeypatch)
    fake.error = RuntimeError("oom")
    checked = _slow_check(monkeypatch)
    _updated()
    ctl = _made(host)
    ctl.start()
    ctl.open(song)
    assert wait(lambda: isinstance(ctl.state, session.Failed))
    checked.set()
    time.sleep(0.2)
    assert _news(host) == [] and _seen() == RELEASE - 1
    ctl.close()
    time.sleep(0.2)
    assert _news(host) == []  # not a window over the empty page
    fake.error = None
    ctl.open(song)
    assert wait(lambda: isinstance(ctl.state, session.Result))
    assert wait(lambda: _news(host))
    assert [e.form for e in _news(host)] == ["notice"]
    ctl.shutdown()


def test_not_while_the_piano_is_written_behind_the_drums(monkeypatch, host, song):
    fake = FakePiano(monkeypatch, hold=True)
    checked = _slow_check(monkeypatch)
    _updated()
    ctl = _made(host)
    ctl.start()
    ctl.open(song)
    assert wait(lambda: isinstance(ctl.state, session.Result))
    assert ctl.show_instrument("piano")
    assert wait(lambda: isinstance(ctl.state, session.Analysing))
    assert ctl.show_instrument("drums")  # the drums again, the piano goes on behind them
    assert wait(lambda: isinstance(ctl.state, session.Result) and ctl.state.writing == "piano")
    checked.set()
    time.sleep(0.2)
    assert _news(host) == []
    fake.release.set()
    assert wait(lambda: _news(host))
    assert [e.form for e in _news(host)] == ["notice"]
    assert ctl.state.writing is None
    ctl.shutdown()


def test_not_while_a_correction_is_notated_again(monkeypatch, host, song):
    fake = FakeApi(monkeypatch)
    checked = _slow_check(monkeypatch)
    _updated()
    ctl = _made(host)
    ctl.start()
    ctl.open(song)
    assert wait(lambda: isinstance(ctl.state, session.Result))
    fake.hold = True
    assert ctl.correct(api.Corrections(tempo="double"))
    assert ctl.state.pending is not None
    checked.set()
    time.sleep(controller.CORRECT_AFTER + 0.3)
    assert _news(host) == []
    fake.release.set()
    assert wait(lambda: ctl.state.pending is None)
    assert wait(lambda: _news(host))
    assert [e.form for e in _news(host)] == ["notice"]
    ctl.shutdown()


def test_nothing_is_sent_after_the_app_is_closed(monkeypatch, host):
    checked = _slow_check(monkeypatch)
    _updated()
    ctl = _made(host)
    ctl.start()
    ctl.shutdown()
    checked.set()
    time.sleep(0.2)
    assert _news(host) == [] and _seen() == RELEASE - 1


def test_a_release_without_items_sends_nothing_and_records_the_release(monkeypatch, host):
    monkeypatch.setattr(news, "ITEMS", ())
    _updated()
    ctl = _made(host)
    ctl.start()
    time.sleep(0.2)
    assert _news(host) == [] and _seen() == RELEASE
    ctl.shutdown()
