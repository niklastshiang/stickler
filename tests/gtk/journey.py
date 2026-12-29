"""Drives the real app through one part of the journey of test_journey.py, in a process of its own.

    python tests/gtk/journey.py write <song> <pdf>    open the song, correct it, save the PDF, quit
    python tests/gtk/journey.py again <song>          the app started anew: the song is among the
                                                      recent ones and still corrected

Everything runs as for a user (the application, its models as processes, its files) but for the
system's file dialog, which no test can press: it answers with <song> and <pdf>. Prints each step
and ends with 1 and the reason when one does not come."""

import signal
import sys
import time
import traceback
from collections.abc import Callable, Iterator
from pathlib import Path

from stickler_app import i18n
from stickler_gtk.ui.application import Application  # pins the GTK versions, so it comes first

from gi.repository import Gio, GLib, Gtk  # isort: skip

LIMIT = 60  # seconds a step may take: far above what it needs, it only ends a hang
Step = tuple[str, Callable[[], object]]


class Dialog:
    """The system's file dialog, answered at once."""

    song: Path
    pdf: Path | None = None

    def __init__(self, **_properties):
        pass

    def open(self, _parent, _cancellable, chosen) -> None:
        GLib.idle_add(lambda: chosen(self, None))

    save = open

    def open_finish(self, _result) -> Gio.File:
        return Gio.File.new_for_path(str(self.song))

    def save_finish(self, _result) -> Gio.File:
        return Gio.File.new_for_path(str(self.pdf))


def written(pdf: Path) -> bool:
    """The PDF is whole: cairo writes its first part before the last page is drawn, and the app
    ended then leaves half a file."""
    return pdf.read_bytes().rstrip().endswith(b"%%EOF")


def below(widget: Gtk.Widget) -> Iterator[Gtk.Widget]:
    yield widget
    child = widget.get_first_child()
    while child is not None:
        yield from below(child)
        child = child.get_next_sibling()


def press(window: Gtk.Window, label: str) -> None:
    """Clicks the button a user sees."""
    for widget in below(window):
        if isinstance(widget, Gtk.Button) and widget.get_label() == label and widget.get_mapped():
            assert widget.get_sensitive(), f"the button {label!r} is greyed out"
            widget.emit("clicked")
            return
    raise AssertionError(f"no button {label!r} on the screen")


def sheet_at(window, tempo: str) -> Callable[[], bool]:
    """The result with engraved pages, at `tempo`, and nothing being written any more."""
    return lambda: (
        window.pages.get_visible_child_name() == "result"
        and window.sheet_or_empty.get_visible_child_name() == "sheet"
        and tempo in window.heading.get_subtitle()
        and window.state.pending is None
        and bool(window.state.notation.bars)
    )


def write(app: Application) -> Iterator[Step]:
    yield "the empty window", lambda: app.get_active_window() is not None
    window = app.get_active_window()
    yield "its page", lambda: window.pages.get_visible_child_name() == "empty"
    press(window, "Open a Song…")
    yield "the sheet, as detected", sheet_at(window, "♩ = 120")
    assert not window.corrections_open()
    window.corrections_button.emit("clicked")
    yield "the corrections", window.corrections_open
    window.panel.tempo.set_active_name("half")
    yield "the sheet at half the tempo", sheet_at(window, "♩ = 60")
    window.activate_action("win.export-pdf", None)
    yield "the PDF", lambda: Dialog.pdf.is_file() and written(Dialog.pdf)


def again(app: Application) -> Iterator[Step]:
    yield "the empty window", lambda: app.get_active_window() is not None
    window = app.get_active_window()
    yield "the recent song", lambda: [r.get_title() for r in window.recent_rows] == ["Groove"]
    window.recent_rows[0].emit("activated")
    yield "the sheet, still at half the tempo", sheet_at(window, "♩ = 60")
    assert window.panel.tempo.get_active_name() == "half"
    window.panel.back.emit("clicked")
    yield "the sheet, as detected again", sheet_at(window, "♩ = 120")


def main(part: str, song: str, pdf: str = "") -> int:
    Dialog.song, Dialog.pdf = Path(song), Path(pdf) if pdf else None
    Gtk.FileDialog = Dialog
    i18n.setup()
    app = Application()
    # never the Stickler that may already run on a developer's desktop
    app.set_flags(app.get_flags() | Gio.ApplicationFlags.NON_UNIQUE)
    steps = {"write": write, "again": again}[part](app)
    ended = {"ok": False}
    now: dict = {"step": None, "since": 0.0}

    def tick() -> bool:
        try:
            if now["step"] is not None:
                name, there = now["step"]
                waited = time.monotonic() - now["since"]
                if not there():
                    assert waited < LIMIT, f"{name}: not there after {LIMIT} s"
                    return GLib.SOURCE_CONTINUE
                print(f"{name}: {waited:.1f} s", flush=True)
            now.update(step=next(steps), since=time.monotonic())
            return GLib.SOURCE_CONTINUE
        except StopIteration:
            ended["ok"] = True
        except Exception:
            traceback.print_exc()
        app.activate_action("quit", None)
        return GLib.SOURCE_REMOVE

    GLib.timeout_add(50, tick)
    code = app.run(sys.argv[:1])
    return code or (0 if ended["ok"] else 1)


if __name__ == "__main__":
    signal.alarm(5 * LIMIT)  # a main loop that hangs runs no step and so meets no limit
    sys.exit(main(*sys.argv[1:]))
