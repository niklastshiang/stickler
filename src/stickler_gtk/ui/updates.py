"""Check for Updates… and the check at start in the GTK app (SPEC.md "Check for updates").

The check itself is `stickler_app.updates`; it runs in a thread and its result reaches the
dialog on the main loop. The dialog shows the check while it runs, then its heading and body,
"Open Download Page" for a newer release and "Try Again" after a failure, and the box "Check
at every start" in every variant. At start (the box ticked) a newer release is shown once as a
toast whose "Details" opens the same dialog without asking GitHub again."""

from __future__ import annotations

import contextlib
import urllib.request
from collections.abc import Callable

from gi.repository import Adw, Gtk

from stickler_app import settings, updates
from stickler_app.i18n import _
from stickler_gtk.ui import worker

Opener = updates.Opener


class UpdateDialog(Adw.AlertDialog):
    """The dialog of "Check for Updates…". `found` shows a result already known (the toast's
    "Details"); otherwise it asks GitHub at once."""

    def __init__(
        self, opener: Opener = urllib.request.urlopen, found: updates.Check | None = None
    ) -> None:
        super().__init__()
        self.opener = opener
        self.found: updates.Check | None = None
        self.spinner = Adw.Spinner(height_request=32)
        self.at_start = Gtk.CheckButton(
            label=_("Check at every start"),
            active=settings.load(settings.store_path()).check_updates,
        )
        self.at_start.connect("toggled", self._remember)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.append(self.spinner)
        box.append(self.at_start)
        self.set_extra_child(box)
        self.connect("response", self._answered)
        if found is None:
            self.ask()
        else:
            self.show_result(found)

    def ask(self) -> None:
        self._responses({"cancel": _("Cancel")})
        self.set_heading(_("Checking for Updates…"))
        self.set_body("")
        self.spinner.set_visible(True)
        opener = self.opener
        worker.run(lambda: updates.check(opener=opener), self.show_result, self._bug)

    def show_result(self, found: updates.Check) -> None:
        """Also after Cancel, harmlessly: the dialog is closed by then."""
        self.found = found
        self.spinner.set_visible(False)
        self.set_heading(found.heading)
        self.set_body(found.body)
        if found.status == "newer" and updates.updated_by_remote():
            self._responses({"close": _("Close")})  # its Software app brings the release
        elif found.status == "newer":
            self._responses({"close": _("Close"), "open": _("Open Download Page")}, "open")
        elif found.status == "failed":
            self._responses({"close": _("Close"), "retry": _("Try Again")}, "retry")
        else:
            self._responses({"close": _("Close")})

    def _bug(self, _exc: BaseException) -> None:
        self.show_result(
            updates.Check(
                "failed",
                updates.current_release(),
                None,
                updates.RELEASES,
                _("Could Not Check for Updates"),
                _("Something went wrong inside Stickler."),
                "",
            )
        )

    def _responses(self, responses: dict[str, str], suggested: str | None = None) -> None:
        for gone in ("cancel", "close", "open", "retry"):
            if self.has_response(gone):
                self.remove_response(gone)
        for name, label in responses.items():
            self.add_response(name, label)
        if suggested:
            self.set_response_appearance(suggested, Adw.ResponseAppearance.SUGGESTED)
        default = suggested or next(iter(responses))
        self.set_default_response(default)
        self.set_close_response("cancel" if "cancel" in responses else "close")

    def _answered(self, _dialog: Adw.AlertDialog, response: str) -> None:
        if response == "open" and self.found is not None:
            Gtk.UriLauncher(uri=self.found.url).launch(self.get_root(), None, None, None)
        elif response == "retry":
            # an AlertDialog closes on every response: a fresh one asks again
            parent = self.get_root()
            worker.on_main_loop(lambda: UpdateDialog(self.opener).present(parent))()

    @staticmethod
    def _remember(box: Gtk.CheckButton) -> None:
        with contextlib.suppress(OSError):  # unsaved, the box shows the old value next time
            settings.update(settings.store_path(), check_updates=box.get_active())


def at_start(opener: Opener, shown: Callable[[updates.Check], None]) -> None:
    """The check at start, in a thread; `shown` gets a newer release not shown before, on the
    main loop. Nothing is asked unless the user ticked "Check at every start"."""
    store = settings.store_path()
    if not settings.load(store).check_updates:
        return

    def done(found: updates.Check | None) -> None:
        if found is not None and found.show:
            shown(found)

    worker.run(lambda: updates.at_start(store, opener=opener), done, lambda _exc: None)
