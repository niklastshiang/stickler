"""What's New in the GTK app (SPEC.md "What's New after an update", decisions 5, 6 and 9): the
dialog (heading, body, the items, the box, one response), the notice's toast with "Show", the
menu entry after "Check for Updates…", the box saved at once."""

import pytest

pytestmark = pytest.mark.gtk


def _payload(**changes):
    from stickler_app import news, settings

    return {**news.payload(settings.store_path()), **changes}


def _descendants(widget):
    child = widget.get_first_child()
    while child is not None:
        yield child
        yield from _descendants(child)
        child = child.get_next_sibling()


def _labels(widget) -> list[str]:
    from gi.repository import Gtk

    return [w.get_label() for w in _descendants(widget) if isinstance(w, Gtk.Label)]


def _menu_actions() -> list[str | None]:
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
    return actions


def test_the_main_menu_has_whats_new_after_check_for_updates():
    actions = _menu_actions()
    assert actions[actions.index("app.check-updates") + 1] == "app.whats-new"


def test_the_dialog_has_the_heading_the_headline_the_items_and_one_response():
    from gi.repository import Adw

    from stickler_gtk.ui import news as news_ui

    shown = _payload(items=["First thing", "Second thing"])
    dialog = news_ui.NewsDialog(shown)
    assert dialog.get_heading() == shown["title"]
    assert dialog.get_body() == shown["headline"]
    texts = _labels(dialog.list)
    assert [t for t in texts if t != "•"] == ["First thing", "Second thing"]
    assert texts.count("•") == 2
    assert dialog.has_response("continue") and not dialog.has_response("cancel")
    assert dialog.get_response_label("continue") == "Continue"
    assert dialog.get_response_appearance("continue") == Adw.ResponseAppearance.SUGGESTED
    assert dialog.get_default_response() == dialog.get_close_response() == "continue"


def test_the_box_shows_its_state_and_is_saved_at_once():
    from stickler_app import settings
    from stickler_gtk.ui import news as news_ui

    dialog = news_ui.NewsDialog(_payload())
    assert dialog.box.get_label() == "Show what’s new after an update"
    assert dialog.box.get_active() is True
    dialog.box.set_active(False)
    assert settings.load(settings.store_path()).whats_new is False
    assert news_ui.NewsDialog(_payload()).box.get_active() is False  # shown as saved
    dialog.box.set_active(True)
    assert settings.load(settings.store_path()).whats_new is True


def test_the_items_are_a_list_and_the_bullets_are_hidden_from_a_screen_reader():
    from gi.repository import Gtk

    from stickler_gtk.ui import news as news_ui

    dialog = news_ui.NewsDialog(_payload(items=["One", "Two"]))
    assert dialog.list.get_accessible_role() == Gtk.AccessibleRole.LIST
    rows = list(_descendants(dialog.list))
    assert sum(w.get_accessible_role() == Gtk.AccessibleRole.LIST_ITEM for w in rows) == 2
    bullets = [w for w in rows if isinstance(w, Gtk.Label) and w.get_label() == "•"]
    assert len(bullets) == 2
    assert all(b.get_accessible_role() == Gtk.AccessibleRole.PRESENTATION for b in bullets)
    texts = [w for w in rows if isinstance(w, Gtk.Label) and w.get_label() != "•"]
    assert all(t.get_xalign() == 0 and t.get_wrap() for t in texts)  # left-aligned, wrapping


def test_the_window_event_opens_the_dialog_over_the_empty_page():
    from stickler_app import controller
    from stickler_gtk.ui.window import Window

    window = Window()
    try:
        shown = _payload()
        window._on_event(controller.News("window", shown))
        assert window.news_dialog is not None
        assert window.news_dialog.get_heading() == shown["title"]
    finally:
        window.close()


def test_the_notice_event_is_a_toast_whose_show_opens_the_dialog():
    from stickler_app import controller
    from stickler_gtk.ui.window import Window

    window = Window()
    try:
        shown = _payload()
        window._on_event(controller.News("notice", shown))
        assert window.news_dialog is None  # nothing over the song
        toast = window.news_toast
        assert toast.get_title() == shown["notice"]
        assert toast.get_button_label() == shown["notice_button"] == "Show"
        toast.emit("button-clicked")
        assert window.news_dialog.get_heading() == shown["title"]
    finally:
        window.close()


def test_the_menu_entry_opens_the_window_box_or_no_box_and_is_greyed_without_items(monkeypatch):
    from stickler_app import news, settings
    from stickler_gtk.ui import news as news_ui
    from stickler_gtk.ui.window import Window

    window = Window()
    try:
        settings.update(settings.store_path(), whats_new=False)
        assert news_ui.available() is True
        dialog = news_ui.whats_new(window)
        assert dialog is not None and dialog.box.get_active() is False
        monkeypatch.setattr(news, "ITEMS", ())
        assert news_ui.available() is False
        assert news_ui.whats_new(window) is None
    finally:
        window.close()
