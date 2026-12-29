"""The graphics card in the window (SPEC.md, module `graphics-card`): a box on the consent page and
a menu entry, both one choice, and neither without a card."""

import pytest
from test_widgets import _find, _labels, _wait

from stickler import api, gpu
from stickler_app import settings

pytestmark = pytest.mark.gtk

RTX = gpu.Card("NVIDIA GeForce RTX 4060", "nvidia")
LABEL = "Use the Graphics Card (NVIDIA GeForce RTX 4060)"


@pytest.fixture
def window(monkeypatch):
    """The window at the first start, with the card given to it."""
    from stickler_gtk.ui.window import Window

    monkeypatch.setattr(api, "mode_ready", lambda *a, **kw: ["adtof", "beat_this"])
    made = []

    def show(card):
        monkeypatch.setattr(gpu, "card", lambda: card)
        made.append(Window())
        assert _wait(lambda: made[0].pages.get_visible_child_name() == "consent")
        return made[0]

    yield show
    for one in made:
        one.close()


def _boxes(window):
    from gi.repository import Gtk

    return [
        box
        for box in _find(window.consent, lambda w: isinstance(w, Gtk.CheckButton))
        if box.get_action_name() == "win.graphics"
    ]


def test_the_box_and_the_menu_entry_are_one_choice_remembered_at_once(window):
    shown = window(RTX)
    assert _wait(lambda: LABEL in _labels(shown.consent))
    assert shown.graphics_section.get_n_items() == 1
    (box,) = _boxes(shown)
    assert not box.get_active()
    box.activate()
    assert _wait(lambda: settings.load(settings.store_path()).graphics is True)
    assert box.get_active() and shown.graphics.get_state().get_boolean()
    shown.activate_action("win.graphics", None)  # the menu entry
    assert settings.load(settings.store_path()).graphics is False
    assert not box.get_active()


def test_without_a_card_nothing_is_offered(window):
    shown = window(None)
    assert not _wait(lambda: _boxes(shown), seconds=0.3)
    assert shown.graphics_section.get_n_items() == 0
