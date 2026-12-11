"""Small helpers the widgets share."""

from __future__ import annotations

from types import TracebackType

from gi.repository import Gtk


def children(widget: Gtk.Widget) -> list[Gtk.Widget]:
    """A widget's children, first to last."""
    found, child = [], widget.get_first_child()
    while child is not None:
        found.append(child)
        child = child.get_next_sibling()
    return found


class Quiet:
    """True inside its `with` block: set while the code sets a control, so that the control's
    signal is not taken for the reader's own change."""

    def __init__(self) -> None:
        self.on = False

    def __bool__(self) -> bool:
        return self.on

    def __enter__(self) -> None:
        self.on = True

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self.on = False
