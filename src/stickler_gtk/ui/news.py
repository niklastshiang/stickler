"""What's New in the GTK app (SPEC.md "What's New after an update", module `whats-new`): the
dialog of the update check's family, with the items and the box that keeps these windows coming.
The texts and when they are due come from `stickler_app.news`, which the controller asks."""

from __future__ import annotations

from typing import Any

from gi.repository import Adw, Gtk

from stickler_app import news, settings

BULLET = "•"  # not a text: the same in every language


class NewsDialog(Adw.AlertDialog):
    """The title as heading, the headline as body, the items with bullets and the box; one
    response, "Continue", which is the default and closes it. `shown` is `news.payload`."""

    def __init__(self, shown: dict[str, Any]) -> None:
        super().__init__(heading=shown["title"], body=shown["headline"])
        self.set_content_width(380)
        self.list = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=6, accessible_role=Gtk.AccessibleRole.LIST
        )
        for item in shown["items"]:
            self.list.append(self._row(item))
        self.box = Gtk.CheckButton(label=shown["checkbox"], active=shown["on"])
        self.box.connect("toggled", self._remember)
        extra = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        extra.append(self.list)
        extra.append(self.box)
        self.set_extra_child(extra)
        self.add_response("continue", shown["button"])
        self.set_response_appearance("continue", Adw.ResponseAppearance.SUGGESTED)
        self.set_default_response("continue")
        self.set_close_response("continue")

    @staticmethod
    def _row(item: str) -> Gtk.Widget:
        """A bullet and the item's text, which wraps under itself, left-aligned. The bullet is
        decoration: a screen reader reads the list's items."""
        bullet = Gtk.Label(
            label=BULLET, valign=Gtk.Align.START, accessible_role=Gtk.AccessibleRole.PRESENTATION
        )
        text = Gtk.Label(label=item, xalign=0, wrap=True, hexpand=True)
        row = Gtk.Box(spacing=8, accessible_role=Gtk.AccessibleRole.LIST_ITEM)
        row.append(bullet)
        row.append(text)
        return row

    @staticmethod
    def _remember(box: Gtk.CheckButton) -> None:
        # unsaved, the box shows the old value next time
        settings.try_update(settings.store_path(), whats_new=box.get_active())


def available() -> bool:
    """The menu entry is greyed out for a release without news."""
    return bool(news.ITEMS)


def whats_new(parent: Gtk.Widget | None) -> NewsDialog | None:
    """The running release's window, whatever the box says (the menu entry); None without news."""
    shown = news.payload(settings.store_path())
    if shown is None:
        return None
    dialog = NewsDialog(shown)
    dialog.present(parent)
    return dialog
