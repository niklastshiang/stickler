"""Check for Updates… in the GTK app (SPEC.md "Check for updates"): the menu entry, the
dialog's variants, the box "Check at every start" and the check at start. The opener is
scripted: no test goes online."""

import io
import json

import pytest

pytestmark = pytest.mark.gtk


def _wait(predicate, seconds=5.0) -> bool:
    import time

    from gi.repository import GLib

    context, deadline = GLib.MainContext.default(), time.monotonic() + seconds
    while time.monotonic() < deadline:
        while context.pending():
            context.iteration(False)
        if predicate():
            return True
        time.sleep(0.01)
    return False


class _Reply(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()


def _github(tag, asked=None):
    def opener(request, timeout):
        if asked is not None:
            asked.append(request.full_url)
        if isinstance(tag, BaseException):
            raise tag
        url = f"https://github.com/niklastshiang/stickler/releases/tag/{tag}"
        return _Reply(json.dumps({"tag_name": tag, "html_url": url}).encode())

    return opener


def _responses(dialog) -> set[str]:
    return {r for r in ("cancel", "close", "open", "retry") if dialog.has_response(r)}


def test_the_main_menu_has_check_for_updates_after_about():
    from gi.repository import Gtk

    from stickler_gtk.ui import menu

    model = menu.main_menu(Gtk.Label()).get_popover().get_menu_model()
    actions = []
    for i in range(model.get_n_items()):
        section = model.get_item_link(i, "section")
        if section is not None:
            for k in range(section.get_n_items()):
                value = section.get_item_attribute_value(k, "action", None)
                actions.append(value.get_string() if value else None)
    assert actions[actions.index("app.about") + 1] == "app.check-updates"


def test_the_dialog_checks_then_names_a_newer_release_with_its_download_page():
    from stickler_gtk.ui import updates as updates_ui

    dialog = updates_ui.UpdateDialog(_github("v999"))
    assert _responses(dialog) == {"cancel"}
    assert dialog.get_heading() == "Checking for Updates…"
    assert _wait(lambda: dialog.found is not None)
    assert dialog.get_heading() == "Stickler 999 Is Available"
    assert "git pull" in dialog.get_body()  # the tests run from the checkout
    assert _responses(dialog) == {"close", "open"}
    assert dialog.get_default_response() == "open"
    assert not dialog.spinner.get_visible()


def test_a_flatpak_from_a_remote_gets_no_download_page(monkeypatch):
    """Its Software app updates it (module `flatpark`): the hint says so, and only "Close"."""
    from stickler_app import updates
    from stickler_gtk.ui import updates as updates_ui

    monkeypatch.setattr(updates, "updated_by_remote", lambda *_install: True)
    dialog = updates_ui.UpdateDialog(_github("v999"))
    assert _wait(lambda: dialog.found is not None)
    assert dialog.get_heading() == "Stickler 999 Is Available"
    assert "flatpak update" in dialog.get_body()
    assert _responses(dialog) == {"close"}
    assert dialog.get_default_response() == "close"


def test_up_to_date_offers_only_close_and_a_failure_offers_try_again():
    from stickler_gtk.ui import updates as updates_ui

    current = updates_ui.UpdateDialog(_github("v1"))
    assert _wait(lambda: current.found is not None)
    assert current.get_heading() == "Stickler Is Up to Date"
    assert _responses(current) == {"close"}

    import urllib.error

    failed = updates_ui.UpdateDialog(_github(urllib.error.URLError("offline")))
    assert _wait(lambda: failed.found is not None)
    assert failed.get_heading() == "Could Not Check for Updates"
    assert "online" in failed.get_body()
    assert _responses(failed) == {"close", "retry"}


def test_the_box_check_at_every_start_is_off_and_remembered():
    from stickler_app import settings
    from stickler_gtk.ui import updates as updates_ui

    dialog = updates_ui.UpdateDialog(_github("v1"))
    assert dialog.at_start.get_active() is False
    dialog.at_start.set_active(True)
    assert settings.load(settings.store_path()).check_updates is True
    assert updates_ui.UpdateDialog(_github("v1")).at_start.get_active() is True


def test_a_known_result_is_shown_without_asking_again():
    from stickler_app import updates
    from stickler_gtk.ui import updates as updates_ui

    asked = []
    found = updates.check(env={}, opener=_github("v999"), current=11)
    dialog = updates_ui.UpdateDialog(_github("v999", asked), found)
    assert dialog.get_heading() == "Stickler 999 Is Available"
    assert asked == []


def test_at_start_nothing_is_asked_unless_the_box_is_ticked():
    from stickler_app import settings
    from stickler_gtk.ui import updates as updates_ui

    asked, shown = [], []
    updates_ui.at_start(_github("v999", asked), shown.append)
    assert not _wait(lambda: asked or shown, seconds=0.3)

    settings.update(settings.store_path(), check_updates=True)
    updates_ui.at_start(_github("v999", asked), shown.append)
    assert _wait(lambda: shown)
    assert shown[0].notice == "Stickler 999 is available" and len(asked) == 1
    updates_ui.at_start(_github("v999", asked), shown.append)  # the same release: not again
    assert _wait(lambda: len(asked) == 2)
    assert not _wait(lambda: len(shown) > 1, seconds=0.3)


def test_the_welcome_page_has_the_box_ticked_and_downloading_remembers_it():
    """SPEC.md "Check for updates", change 2026-11-28."""
    from stickler_app import session, settings
    from stickler_gtk.ui.window import Window

    window = Window()
    try:
        window.show(session.Consent(("adtof", "beat_this")))
        assert window.check_updates.get_state().get_boolean() is True
        window.check_updates.activate(None)  # the reader unticks it
        assert window.check_updates.get_state().get_boolean() is False
        window.controller._state = session.Consent(("adtof", "beat_this"))
        window.state = window.controller._state
        window.actions["setup-later"].activate(None)
        chosen = settings.load(settings.store_path())
        assert (chosen.check_updates, chosen.updates_asked) == (False, True)
        # shown again, the box starts as chosen
        window._consent_for = ()
        window.show(session.Consent(("adtof", "beat_this")))
        assert window.check_updates.get_state().get_boolean() is False
    finally:
        window.close()
