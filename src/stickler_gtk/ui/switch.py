"""The switch "Drums | Piano" (SPEC.md, module `piano-app`, scope 1; design screens 14 to 19):
in the header, or in a narrow window in a bar of its own under it."""

from __future__ import annotations

from collections.abc import Callable

from gi.repository import Adw, Gtk

from stickler_app.i18n import N_, _

# instrument → its name on the switch and its tooltip with the shortcut
NAMES = {
    "drums": (N_("Drums"), N_("Drums (Ctrl+1)")),
    "piano": (N_("Piano"), N_("Piano (Ctrl+2)")),
}


PADDING = 10


class InstrumentSwitch(Adw.Bin):
    """Holds its toggle group in `group`: libadwaita's cannot be subclassed."""

    def __init__(self, on_choice: Callable[[str], None], **group) -> None:
        self.group = Adw.ToggleGroup(valign=Gtk.Align.CENTER, **group)
        super().__init__(child=self.group)
        self.on_choice = on_choice
        self._showing = False  # set by the window, not by the reader
        self.group.update_property([Gtk.AccessibleProperty.LABEL], [_("Instrument")])
        self.writing = Adw.Spinner(visible=False, tooltip_text=_("Being written"))
        for name, (label, hint) in NAMES.items():
            # a toggle with a child of its own has no padding: the space a label has
            content = Gtk.Box(
                spacing=6, halign=Gtk.Align.CENTER, margin_start=PADDING, margin_end=PADDING
            )
            content.append(Gtk.Label(label=_(label)))
            if name == "piano":
                content.append(self.writing)
            self.group.add(Adw.Toggle(name=name, label=_(label), child=content, tooltip=_(hint)))
        self.group.connect("notify::active-name", lambda *_a: self._chosen())

    def show_side(self, instrument: str, *, writing: bool) -> None:
        """The side shown; `writing`: a ring beside "Piano" while it is being written."""
        self._showing = True
        try:
            self.group.set_active_name(instrument)
        finally:
            self._showing = False
        self.writing.set_visible(writing)

    def _chosen(self) -> None:
        name = self.group.get_active_name()
        if not self._showing and name is not None:
            self.on_choice(name)
