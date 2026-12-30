"""The main window (design screens 4 and 5, the result header of 6). Its flows (analysis,
setup, exports, corrections, recent songs, removal) live in `stickler_app.controller`, shared
with the Mac app's bridge; the window turns clicks into the controller's commands and draws
the state, recent songs and notices it reports (SPEC.md, module `core-bridge`, scope 7)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date
from pathlib import Path

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from stickler import api
from stickler_app import (
    APP_ID,
    APP_NAME,
    backup,
    controller,
    corrections,
    emptysheet,
    engraving,
    exports,
    graphics,
    paths,
    playback,
    recent,
    removal,
    session,
    settings,
    setup,
    steps,
    uninstall,
    updates,
    without,
    zoom,
)
from stickler_app.i18n import _
from stickler_app.steps import StepRow
from stickler_gtk.ui import corrections as corrections_ui
from stickler_gtk.ui import menu, packagekit, pdf, worker
from stickler_gtk.ui import news as news_ui
from stickler_gtk.ui import setup as setup_ui
from stickler_gtk.ui.helpers import Quiet, children
from stickler_gtk.ui.playbar import PlayBar
from stickler_gtk.ui.sheet import Sheet
from stickler_gtk.ui.switch import InstrumentSwitch

log = logging.getLogger(__name__)

DEFAULT_SIZE = (1000, 700)
MINIMUM_SIZE = (360, 294)  # GNOME HIG: the smallest a window should get
# below this the window has its narrow layout (design screens 11, 19); above it the header with
# icons and the switch needs up to 551 (German, with Fedora's fonts)
NARROW = "max-width: 560sp"
# below this the header keeps icon buttons only: with the switch "Drums | Piano" beside them, the
# labelled ones need up to 720 (German)
ICONS = "max-width: 760sp"
# below this, with the corrections beside the sheet (340 px), the playback bar in one row (up to
# 650 px in German) no longer fits: it takes its two rows and the switch its icon (release 18)
TIGHT = "max-width: 1000sp"


def _open_button(label: str) -> Gtk.Button:
    button = Gtk.Button(label=label, halign=Gtk.Align.CENTER, action_name="win.open")
    button.add_css_class("pill")
    button.add_css_class("suggested-action")
    return button


def _empty_page(recent_songs: Gtk.Widget) -> Gtk.Widget:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=36)
    box.append(_open_button(_("Open a Song…")))
    box.append(Adw.Clamp(maximum_size=560, child=recent_songs))
    page = Adw.StatusPage(
        icon_name="audio-x-generic-symbolic",
        title=_("Drop a Song Here"),
        description=_(
            "Stickler listens to a song and writes its drums as sheet music, and its piano if "
            "you like. MP3, M4A, FLAC, WAV or OGG; the drums take about 15 seconds."
        ),
        child=box,
    )
    page.add_css_class("drop-area")
    return page


def _ask(
    heading: str,
    body: str,
    accept: tuple[str, str],
    on_accept: Callable[[], None],
    *,
    appearance: Adw.ResponseAppearance | None = None,
    default: str | None = None,
    on_cancel: Callable[[], None] | None = None,
    extra_child: Gtk.Widget | None = None,
) -> Adw.AlertDialog:
    """A question with Cancel and one answer, `accept` (response id, label); Cancel is also
    what closing it answers. Not shown yet."""
    alert = Adw.AlertDialog(heading=heading, body=body, extra_child=extra_child)
    alert.add_response("cancel", _("Cancel"))
    alert.add_response(*accept)
    if appearance is not None:
        alert.set_response_appearance(accept[0], appearance)
    alert.set_default_response(default or accept[0])
    alert.set_close_response("cancel")

    def answered(_alert: Adw.AlertDialog, answer: str) -> None:
        if answer == accept[0]:
            on_accept()
        elif on_cancel is not None:
            on_cancel()

    alert.connect("response", answered)
    return alert


def _step_row(step: StepRow) -> Adw.ActionRow:
    row = Adw.ActionRow(title=step.label, subtitle=step.detail)
    if step.state == "done":
        icon = Gtk.Image(icon_name="object-select-symbolic", tooltip_text=_("Done"))
        icon.add_css_class("success")
        row.add_prefix(icon)
    elif step.state == "running":
        row.add_prefix(Adw.Spinner())
        row.add_css_class("property")
        if step.progress is not None:  # a download or a separation that knows how far it is
            row.bar = Gtk.ProgressBar(fraction=step.progress, valign=Gtk.Align.CENTER)
            row.bar.set_size_request(120, -1)
            row.add_suffix(row.bar)
    else:
        row.add_prefix(Gtk.Image(icon_name="content-loading-symbolic", opacity=0.4))
        row.add_suffix(Gtk.Label(label=_("Waiting"), css_classes=["dim-label"]))
    return row


def _same_row(shown: StepRow, step: StepRow) -> bool:
    """Whether the row drawn for `shown` can stay for `step`: the same state, and a bar that is
    there in both or in neither (its fraction is set in place)."""
    return shown.state == step.state and (shown.progress is None) == (step.progress is None)


class Window(Adw.ApplicationWindow):
    def __init__(self, **kwargs) -> None:
        super().__init__(title=APP_NAME, **kwargs)
        self.set_default_size(*DEFAULT_SIZE)
        self.set_size_request(*MINIMUM_SIZE)
        self.state: session.State = session.Empty()  # the state drawn
        self.controller = controller.Controller(post=worker.to_main_loop(self._on_event))

        self.track_buttons: list[tuple[str, Gtk.Button]] = []  # (instrument, its menu row)
        self.note_size = settings.load(settings.store_path()).zoom
        self.playbar = PlayBar(on_position=self.show_position)
        # the song without its instrument (release 18): the song and instrument the switch was
        # turned on for, and whether the file is still being made
        self._without_for: without.Shown | None = None
        self._without_pending = False
        self._without_quiet = Quiet()  # on while the code sets the switch, not the reader
        self.playbar.without.connect("toggled", self._without_toggled)
        self.zoom_label = Gtk.Label(label=zoom.percent(self.note_size))
        self.heading = Adw.WindowTitle(title=APP_NAME)
        header = Adw.HeaderBar(title_widget=self.heading)
        # Wide windows show labelled buttons, narrow ones icon buttons (design screen 10)
        self.export_wide = Gtk.MenuButton(label=_("Export"), popover=self._export_menu())
        self.export_narrow = Gtk.MenuButton(
            icon_name="document-save-symbolic",
            popover=self._export_menu(),
            tooltip_text=_("Export"),
            visible=False,
        )
        self.export_box = Gtk.Box(visible=False)
        self.export_box.append(self.export_wide)
        self.export_box.append(self.export_narrow)
        self.graphics_section = Gio.Menu()  # filled when there is a graphics card
        header.pack_end(
            menu.main_menu(
                self.zoom_label,
                removable=paths.packaged() is not None,
                graphics=self.graphics_section,
            )
        )
        self.corrections_button = Gtk.ToggleButton(
            icon_name="sidebar-show-right-symbolic",
            tooltip_text=_("Corrections"),
            visible=False,
        )
        header.pack_end(self.corrections_button)
        header.pack_end(self.export_box)
        self.open_wide = Gtk.Button(
            child=Adw.ButtonContent(icon_name="document-open-symbolic", label=_("Open…")),
            action_name="win.open",
            tooltip_text=_("Open a Song"),
        )
        self.open_narrow = Gtk.Button(
            icon_name="document-open-symbolic",
            action_name="win.open",
            tooltip_text=_("Open a Song"),
            visible=False,
        )
        header.pack_start(self.open_wide)
        header.pack_start(self.open_narrow)
        # "Drums | Piano" (design screen 14): in the header, or in a narrow window (screen 19) in
        # a bar of its own under it; each inside a slot, as the breakpoint shows one of the two
        in_header = InstrumentSwitch(self.show_instrument)
        in_bar = InstrumentSwitch(
            self.show_instrument,
            hexpand=True,
            homogeneous=True,
            margin_start=6,
            margin_end=6,
            margin_bottom=6,
        )
        self.switches = (in_header, in_bar)
        self.switch_wide = Adw.Bin(child=in_header)
        self.switch_narrow = Adw.Bin(child=in_bar, visible=False)
        header.pack_start(self.switch_wide)
        # only one breakpoint applies at a time, the last one added that fits
        tight = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(TIGHT))  # sets nothing itself
        icons = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(ICONS))
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(NARROW))
        for wide_one, narrow_one, breakpoints in (
            (self.open_wide, self.open_narrow, (icons, narrow)),
            (self.export_wide, self.export_narrow, (icons, narrow)),
            (self.switch_wide, self.switch_narrow, (narrow,)),
        ):
            for breakpoint_ in breakpoints:
                breakpoint_.add_setter(wide_one, "visible", False)
                breakpoint_.add_setter(narrow_one, "visible", True)
        narrow.connect("apply", lambda _b: self._set_narrow(True))
        narrow.connect("unapply", lambda _b: self._set_narrow(False))
        self.add_breakpoint(tight)
        self.add_breakpoint(icons)
        self.add_breakpoint(narrow)
        self._tight = tight
        self.connect("notify::current-breakpoint", lambda *_a: self._fit_playbar())

        self.steps = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        cancel_button = Gtk.Button(
            label=_("Cancel"), halign=Gtk.Align.CENTER, action_name="win.cancel"
        )
        cancel_button.add_css_class("pill")
        analysing_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        analysing_box.append(Adw.Clamp(maximum_size=460, child=self.steps))
        analysing_box.append(cancel_button)
        self.analysing = Adw.StatusPage(
            title=steps.analysing_words("drums")[0], child=analysing_box
        )

        self.error_details = Gtk.Label(selectable=True, wrap=True, xalign=0)
        self.error_details.add_css_class("monospace")
        self.error_expander = Gtk.Expander(label=_("Technical Details"))
        self.error_expander.set_child(self.error_details)
        self.retry_button = Gtk.Button(label=_("Try Again"), action_name="win.retry")
        self.retry_button.add_css_class("pill")
        self.retry_button.add_css_class("suggested-action")
        other_button = Gtk.Button(label=_("Open Another Song…"), action_name="win.open")
        other_button.add_css_class("pill")
        # side by side, or one under the other in a narrow window
        buttons = Adw.WrapBox(child_spacing=12, line_spacing=12, align=0.5)
        buttons.append(other_button)
        buttons.append(self.retry_button)
        error_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        error_box.append(Adw.Clamp(maximum_size=560, child=self.error_expander))
        error_box.append(buttons)
        self.error = Adw.StatusPage(icon_name="dialog-warning-symbolic", child=error_box)
        self.sheet = Sheet(self.note_size, on_zoom=self._zoom_changed)
        self.pages = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.recent_group = Adw.PreferencesGroup(title=_("Recent"))
        self.recent_rows: list[Gtk.Widget] = []
        self._show_recent()
        self.pages.add_named(_empty_page(self.recent_group), "empty")
        self.pages.add_named(self.analysing, "analysing")
        self.playbar.on_error = lambda reason: self.toast(
            _("The song cannot be played: {reason}").format(reason=reason)
        )
        self.sheet.on_bar = self.jump_to_bar
        # design screen 12: a sheet without notes says why, in place of the sheet (SPEC.md
        # "Say why a sheet is empty"); the song still plays below it
        another = Gtk.Button(
            label=_("Open Another Song…"), action_name="win.open", css_classes=["pill"]
        )
        # a song without drums may have a piano (design screen 18)
        self.write_piano = Gtk.Button(
            label=_("Write the Piano"), css_classes=["pill", "suggested-action"]
        )
        self.write_piano.set_detailed_action_name("win.instrument::piano")
        empty_buttons = Adw.WrapBox(child_spacing=12, line_spacing=12, align=0.5)
        empty_buttons.append(another)
        empty_buttons.append(self.write_piano)
        self.empty_sheet = Adw.StatusPage(
            icon_name="audio-x-generic-symbolic", child=empty_buttons, vexpand=True
        )
        self.sheet_or_empty = Gtk.Stack(vexpand=True)
        self.sheet_or_empty.add_named(self.sheet, "sheet")
        self.sheet_or_empty.add_named(self.empty_sheet, "empty")
        self.song_bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.song_bar.append(Gtk.Separator())
        self.song_bar.append(self.playbar)
        self.result_page = result_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        result_page.append(self.sheet_or_empty)
        result_page.append(self.song_bar)
        self.panel = corrections_ui.CorrectionsPanel(
            on_change=self.change_corrections,
            on_style=self.change_notation_style,
            on_uncertain=self.change_uncertain_notes,
        )
        self.panel.show_style(settings.load(settings.store_path()).notation_style)
        self.panel.show_uncertain(settings.load(settings.store_path()).uncertain_notes)
        # One set of controls: in the sidebar, or in a narrow window in a bottom sheet
        # (design screens 7 and 11); the header toggle and F9 open whichever is in use.
        self.sidebar_scroller = Gtk.ScrolledWindow(
            child=self.panel,
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            propagate_natural_width=True,
        )
        self.sheet_scroller = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True
        )
        self.bottom_sheet = Adw.BottomSheet(content=result_page, sheet=self.sheet_scroller)
        self.split = Adw.OverlaySplitView(
            content=self.bottom_sheet,
            sidebar=self.sidebar_scroller,
            sidebar_position=Gtk.PackType.END,
            show_sidebar=False,
            min_sidebar_width=corrections_ui.WIDTH,
            max_sidebar_width=corrections_ui.WIDTH,
        )
        self.corrections_narrow = False
        self.corrections_button.connect(
            "toggled", lambda b: self.set_corrections_open(b.get_active())
        )
        for widget, prop in ((self.split, "show-sidebar"), (self.bottom_sheet, "open")):
            widget.connect(f"notify::{prop}", lambda *_a: self._sync_corrections_button())
        self.split.connect("notify::show-sidebar", lambda *_a: self._fit_playbar())
        self.pages.add_named(self.split, "result")
        self.pages.add_named(self.error, "error")
        self.consent = Adw.Bin()  # filled with the missing models (design screen 1)
        self.pages.add_named(self.consent, "consent")
        self.setup_error = Adw.Bin()  # design screen 3
        self.pages.add_named(self.setup_error, "setup-error")

        # the piano's pages have the playback bar below them (design screens 15 and 16)
        self.pages.set_vexpand(True)
        self.pages_and_bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.pages_and_bar.append(self.pages)
        self.toasts = Adw.ToastOverlay(child=self.pages_and_bar)
        view = Adw.ToolbarView(content=self.toasts)
        view.add_top_bar(header)
        view.add_top_bar(self.switch_narrow)
        self.set_content(view)

        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", self._on_drop)
        self.pages.add_controller(drop)

        self._shown: api.Notation | None = None  # the notation on the sheet
        self._shown_info: api.SongInfo | None = None  # a correction keeps it, a new analysis not
        self.actions: dict[str, Gio.SimpleAction] = {}
        for name, handler in (
            ("open", self.choose_song),
            ("cancel", self.cancel),
            ("retry", self.retry),
            ("export", self._open_export_menu),
            ("export-pdf", self.export_pdf),
            ("export-musicxml", self.export_musicxml),
            ("open-with", self.open_with),
            ("export-drums", self.export_track),
            ("export-piano", self.export_track),
            ("export-without", self.export_without),
            ("close", self.close_song_or_window),
            ("close-song", self.controller.close),
            ("play", self.playbar.toggle),
            (
                "corrections",
                lambda: self.set_corrections_open(not self.corrections_open()),
            ),
            ("previous-bar", lambda: self.step_bars(-1)),
            ("next-bar", lambda: self.step_bars(1)),
            ("to-start", lambda: self.playbar.seek(0.0)),
            ("zoom-in", lambda: self.sheet.set_zoom(zoom.zoom_in(self.sheet.zoom))),
            ("zoom-out", lambda: self.sheet.set_zoom(zoom.zoom_out(self.sheet.zoom))),
            ("zoom-reset", lambda: self.sheet.set_zoom(1.0)),
            ("setup-download", lambda: self.controller.agree(self._check_updates_box())),
            ("setup-later", lambda: self.controller.not_now(self._check_updates_box())),
            ("setup-retry", self.controller.retry_setup),
            ("remove-models", self.ask_to_remove_models),
            ("back-up", self.ask_where_to_back_up),
            ("restore", self.ask_which_backup),
            ("uninstall", self.ask_to_uninstall),
        ):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _action, _param, run=handler: run())
            self.add_action(action)
            self.actions[name] = action
        # the side shown: the menu's two items, Ctrl+1 and Ctrl+2
        self.instrument = Gio.SimpleAction.new_stateful(
            "instrument", GLib.VariantType.new("s"), GLib.Variant.new_string("drums")
        )
        self.instrument.connect(
            "activate", lambda _a, name: self.show_instrument(name.get_string())
        )
        self.add_action(self.instrument)
        # the welcome page's box "Check for updates at every start" (SPEC.md "Check for updates")
        self.check_updates = Gio.SimpleAction.new_stateful(
            "check-updates-at-start", None, GLib.Variant.new_boolean(True)
        )
        self.add_action(self.check_updates)
        # the graphics card (SPEC.md, module `graphics-card`): the consent pages' box and the menu
        self.graphics = Gio.SimpleAction.new_stateful(
            "graphics", None, GLib.Variant.new_boolean(False)
        )
        self.graphics.connect("change-state", self._on_graphics)
        self.add_action(self.graphics)
        self.graphics_choice: graphics.Choice | None = None
        self.connect("close-request", self._on_close)
        self._side_toast: Adw.Toast | None = None  # "The piano part is ready", for this song
        self.news_toast: Adw.Toast | None = None  # What's New's notice, over a song's result
        self.news_dialog: news_ui.NewsDialog | None = None
        self._consent_for: tuple[str, ...] = ()
        self._step_rows: list[tuple[StepRow, Adw.ActionRow]] = []  # what the step list shows
        self.show(self.state)
        # looked for in a thread, as the driver may take a moment to wake the card
        worker.run(
            graphics.choice, self._show_graphics, lambda exc: log.warning("graphics: %s", exc)
        )
        self.controller.start()  # are the models there? (in a thread)

    def _show_graphics(self, choice: graphics.Choice | None) -> None:
        """The card found: its menu entry, and its box on a consent page already shown."""
        self.graphics_choice = choice
        if choice is None:
            return
        self.graphics_section.append(choice.label, "win.graphics")
        self.graphics.set_state(GLib.Variant.new_boolean(choice.on))
        if isinstance(self.state, session.Consent):
            self._consent_for = ()
            self._show_consent(self.state)

    def _on_graphics(self, action: Gio.SimpleAction, wanted: GLib.Variant) -> None:
        if self.controller.set_graphics(wanted.get_boolean()):  # else a notice says why
            action.set_state(wanted)

    def _check_updates_box(self) -> bool | None:
        """The welcome page's box, while the welcome page is shown; None otherwise ("Later"
        after a failed download has no box)."""
        if not isinstance(self.state, session.Consent):
            return None
        return self.check_updates.get_state().get_boolean()

    def _export_menu(self) -> Gtk.Popover:
        """Design screen 8: each export with a line on what it is for. The track is the shown
        side's."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for action, title, detail in (
            ("win.export-pdf", _("Sheet Music (PDF)…"), _("To print or to read on a tablet")),
            (
                "win.export-musicxml",
                _("MusicXML…"),
                _("To edit in MuseScore or another notation program"),
            ),
            ("win.export-drums", _("Drum Track…"), _("As FLAC or WAV")),
            ("win.export-without", *without.export_entry("drums")),
            ("win.export-piano", _("Piano Track…"), _("As FLAC or WAV")),
            ("win.export-without", *without.export_entry("piano")),
            ("win.open-with", _("Open With…"), _("The MusicXML in another program")),
        ):
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            text.append(Gtk.Label(label=title, xalign=0))
            text.append(Gtk.Label(label=detail, xalign=0, css_classes=["caption", "dim-label"]))
            button = Gtk.Button(child=text, action_name=action, css_classes=["flat"])
            box.append(button)
            # the entries of the shown side only (design board 22: the song without the
            # instrument right under its track)
            if action in ("win.export-drums", "win.export-piano"):
                side = action.removeprefix("win.export-")
                self.track_buttons.append((side, button))
            elif action == "win.export-without":
                side = "piano" if title == without.export_entry("piano")[0] else "drums"
                self.track_buttons.append((side, button))
        popover = Gtk.Popover(child=box)
        for button in children(box):
            button.connect("clicked", lambda _b: popover.popdown())
        return popover

    def _open_export_menu(self) -> None:
        wide = self.export_wide.get_visible()
        (self.export_wide if wide else self.export_narrow).popup()

    # what the user does

    def choose_song(self) -> None:
        audio = Gtk.FileFilter(name=_("Songs"))
        audio.add_mime_type("audio/*")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(audio)
        dialog = Gtk.FileDialog(title=_("Open a Song"), filters=filters, default_filter=audio)
        dialog.open(self, None, self._on_chosen)

    def _on_chosen(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
        try:
            chosen = dialog.open_finish(result)
        except Exception:  # dismissed: GLib reports it as an error
            return
        if chosen is not None and chosen.get_path():
            self.open_song(Path(chosen.get_path()))

    def _on_drop(self, _target, files: Gdk.FileList, _x: float, _y: float) -> bool:
        dropped = [Path(f.get_path()) for f in files.get_files() if f.get_path()]
        songs = [p for p in dropped if paths.is_audio(p)]
        if not songs:
            self.toast(_("Not an audio file"))
            return False
        self.open_song(songs[0])
        return True

    def open_song(self, song: Path) -> None:
        self.controller.open(song)

    def show_instrument(self, name: str) -> None:
        """The switch, the menu and the notice "The piano part is ready". Refused, the switch
        goes back to the side shown."""
        if not self.controller.show_instrument(name):
            self._show_side(self.state)

    def retry(self) -> None:
        self.controller.retry()

    def cancel(self) -> None:
        if self.controller.cancel() and self._without_pending:
            self._without_off()

    def close_song_or_window(self) -> None:
        """Ctrl+W: closes the song back to the empty window; on the empty window (or a
        setup screen), the window itself."""
        if session.shows_song(self.state):
            self.controller.close()
        else:
            self.close()

    def _on_close(self, _window) -> bool:
        self.playbar.stop()
        self.wait_for_job(2.0)  # a cancel takes well under a second
        return False  # close

    def _save_dialog(self, name: str, then) -> None:
        dialog = Gtk.FileDialog(title=_("Save As"), initial_name=name)

        def saved(dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
            try:
                chosen = dialog.save_finish(result)
            except Exception:  # dismissed: GLib reports it as an error
                return
            if chosen is not None and chosen.get_path():
                then(Path(chosen.get_path()))

        dialog.save(self, None, saved)

    def _zoom_changed(self, value: float) -> None:
        """Every song is shown at the chosen note size; the menu shows it."""
        self.zoom_label.set_label(zoom.percent(value))
        # unsaved, the size still works for this session; a toast on every zoom step would nag
        settings.try_update(settings.store_path(), zoom=value)

    def show_position(self, seconds: float) -> None:
        """Marks the bar sounding at `seconds` (for `playback`, which follows the song)."""
        if isinstance(self.state, session.Result):
            self.sheet.mark_time(self.state.notation.bars, seconds)

    def _fit_playbar(self, narrow: bool | None = None) -> None:
        """The playback bar's layout for the window's width and the corrections beside the
        sheet: the icon where the header has icons, two rows in a narrow window and where the
        open corrections leave too little room."""
        current = self.get_current_breakpoint()
        self.playbar.set_compact(current is not None and current is not self._tight)
        beside = current is not None and self.split.get_show_sidebar()
        self.playbar.set_narrow((self.corrections_narrow if narrow is None else narrow) or beside)

    def _set_narrow(self, narrow: bool) -> None:
        self._fit_playbar(narrow)
        if narrow == self.corrections_narrow:
            return
        was_open = self.corrections_open()
        self.split.set_show_sidebar(False)
        self.bottom_sheet.set_open(False)
        viewport = self.panel.get_parent()  # the scroller wraps the panel in a viewport
        viewport.set_child(None)
        (self.sidebar_scroller if narrow else self.sheet_scroller).set_child(None)
        self.corrections_narrow = narrow
        self._fit_playbar()  # the sidebar's notifications above saw the old state
        (self.sheet_scroller if narrow else self.sidebar_scroller).set_child(self.panel)
        self.set_corrections_open(was_open)

    def corrections_open(self) -> bool:
        if self.corrections_narrow:
            return self.bottom_sheet.get_open()
        return self.split.get_show_sidebar()

    def set_corrections_open(self, open_it: bool) -> None:
        if self.corrections_narrow:
            self.bottom_sheet.set_open(open_it)
        else:
            self.split.set_show_sidebar(open_it)
        self._sync_corrections_button()

    def _sync_corrections_button(self) -> None:
        if self.corrections_button.get_active() != self.corrections_open():
            self.corrections_button.set_active(self.corrections_open())

    def change_corrections(self, fix: api.Corrections) -> None:
        """A change in the sidebar: the controls show it at once, the sheet follows once the
        changes pause (a few quick clicks make one run)."""
        self.controller.correct(fix)

    def change_notation_style(self, style: str) -> None:
        """The row "Notation": for every song; the open one is written again. Unsaved, the row
        goes back to the stored style (the controller says why)."""
        if not self.controller.set_notation_style(style):
            self.panel.show_style(settings.load(settings.store_path()).notation_style)

    def change_uncertain_notes(self, on: bool) -> None:
        """The row "Uncertain Notes": for every song; the sheet is drawn again, nothing is
        written anew. Unsaved, the row goes back to the stored value (the controller says
        why)."""
        if not self.controller.set_uncertain_notes(on):
            self.panel.show_uncertain(settings.load(settings.store_path()).uncertain_notes)
            return
        result = self.state
        if isinstance(result, session.Result) and result.notation.marked is not None:
            self._show_sheet(result)

    def _show_sheet(self, result: session.Result) -> None:
        on = settings.load(settings.store_path()).uncertain_notes
        xml = engraving.screen_musicxml(result.notation, on)
        self.sheet.show_musicxml(xml, uncertain=on)

    # the song without its instrument (release 18)

    def _without_toggled(self, button: Gtk.ToggleButton) -> None:
        if self._without_quiet:
            return
        result = self.state
        if not button.get_active():
            self._without_off()
            return
        cost = self.controller.track_cost("play")
        if not isinstance(result, session.Result) or cost is None:
            self._without_off()
            return
        asked = without.question(result.instrument, cost)
        if asked is None:
            self._start_without(result)
            return
        _ask(
            asked.heading,
            asked.body,
            ("separate", asked.accept),
            lambda: self._start_without(result),
            appearance=Adw.ResponseAppearance.SUGGESTED,
            on_cancel=self._without_off,
        ).present(self)

    def _start_without(self, result: session.Result) -> None:
        """The switch is on from the start of the separation; the file is played when it
        arrives. Refused (the piano is being written), it goes off again."""
        self._without_for = (result.song, result.instrument)
        self._without_pending = True
        if not self.controller.play_without():
            self._without_off()

    def _without_off(self) -> None:
        """The song itself again; the switch off."""
        self._without_for = None
        self._without_pending = False
        self.playbar.set_source(None)
        if self.playbar.without.get_active():
            with self._without_quiet:
                self.playbar.without.set_active(False)

    def _without_arrived(self, event: controller.WithoutReady) -> None:
        self._without_pending = False
        if without.arrived(event, wanted=self._without_for):
            self.playbar.set_source(event.path)

    def step_bars(self, by: int) -> None:
        """Left and Right: one song bar back or on."""
        if isinstance(self.state, session.Result):
            bars = self.state.notation.bars
            self.playbar.seek(playback.step(bars, self.playbar.now(), by))

    def jump_to_bar(self, written: int) -> None:
        """A click on a bar: playback goes to its next pass (owner, 2026-11-15)."""
        if isinstance(self.state, session.Result):
            target = playback.jump_target(self.state.notation.bars, written, self.playbar.now())
            if target is not None:
                self.playbar.seek(target)

    def _still_shown(self, asked: session.Result) -> bool:
        """Whether the song and the side a dialog was opened for are still shown: its question
        or file chooser can stay open (they do not block the window) while the reader opens
        another song or switches the side; then nothing is saved."""
        now = self.state
        return (
            isinstance(now, session.Result)
            and now.song == asked.song
            and now.instrument == asked.instrument
        )

    def export_pdf(self) -> None:
        result = self.state
        if not isinstance(result, session.Result):
            return

        def save(dest: Path) -> None:
            if not self._still_shown(result):
                return
            try:
                xml = result.notation.musicxml.read_text(encoding="utf-8")
                # the legend (module `legend`) is deferred (owner, 2026-11-17); to switch it
                # back on: engraving.a4_pages(xml, legend=legend.score(xml))
                pages = engraving.a4_pages(xml)
                pdf.write_pdf(pages, dest, title=result.title)
            except OSError as exc:
                self.toast(_("Could not save: {reason}").format(reason=exc.strerror))
                return
            self._saved(_("Saved “{name}”").format(name=dest.name), dest)

        self._save_dialog(exports.pdf_name(result.song, result.instrument), save)

    def open_with(self) -> None:
        """The system's app chooser for the MusicXML (OpenURI portal in the Flatpak)."""
        if isinstance(self.state, session.Result):
            musicxml = Gio.File.new_for_path(str(self.state.notation.musicxml))
            Gtk.FileLauncher(file=musicxml, always_ask=True).launch(self, None, None, None)

    def export_musicxml(self) -> None:
        result = self.state
        if isinstance(result, session.Result):
            name = exports.musicxml_name(result.song, result.instrument)
            self._save_dialog(
                name,
                lambda dest: self._still_shown(result) and self.controller.export_musicxml(dest),
            )

    def export_track(self) -> None:
        """The shown side's track: its cost is said first (always for the drums, which are
        separated again; for the piano only when its separated stem is gone)."""
        self._export_file("track")

    def export_without(self) -> None:
        """The song without the shown instrument: its track's question when a separation is
        needed, then the file chooser (FLAC or WAV by the name's ending)."""
        self._export_file("without")

    def _export_file(self, purpose: str) -> None:
        """The file chooser for an exported track, after the question what it costs. The
        controller checks again whether a result is shown and whether Demucs is missing (the
        cost the dialog named is only what it saw then)."""
        result = self.state
        cost = self.controller.track_cost(purpose)
        if not isinstance(result, session.Result) or cost is None:
            return
        names = exports.names(result.song, result.instrument)
        name = names.without if purpose == "without" else names.track

        def choose() -> None:
            if self._still_shown(result):
                self._save_dialog(
                    name,
                    lambda dest: (
                        self._still_shown(result) and self.controller.export_track(dest, purpose)
                    ),
                )

        if cost.minutes or (purpose == "track" and result.instrument == "drums"):
            heading, accept = without.words(result.instrument, purpose)
            _ask(
                heading,
                cost.text,
                ("save", accept),
                choose,
                appearance=Adw.ResponseAppearance.SUGGESTED,
            ).present(self)
        else:
            choose()

    def _saved(self, text: str, dest: Path) -> None:
        toast = Adw.Toast(title=text, button_label=_("Open"), timeout=8)
        toast.connect(
            "button-clicked",
            lambda _t: Gtk.FileLauncher.new(Gio.File.new_for_path(str(dest))).launch(
                self, None, None, None
            ),
        )
        self.toasts.add_toast(toast)

    @property
    def recent(self) -> list[recent.Recent]:
        return list(self.controller.recent)

    @property
    def _removing(self) -> bool:
        return self.controller.removing

    def _on_event(self, event: controller.Event) -> None:
        """What the controller reports, on the main loop. A late event (queued from a thread
        while a click changed things here) draws the newest state and list, not its own."""
        if isinstance(event, controller.Changed):
            self.show(self.controller.state)
        elif isinstance(event, controller.WithoutReady):
            self._without_arrived(event)
        elif isinstance(event, controller.RecentChanged):
            self._show_recent()
        elif isinstance(event, controller.News):
            self._news_arrived(event)
        elif event.opens is not None:
            self._saved(event.text, event.opens)
        elif event.shows is not None:
            toast = Adw.Toast(title=event.text, button_label=_("Show"), timeout=10)
            toast.connect("button-clicked", lambda _t, side=event.shows: self.show_instrument(side))
            self.toasts.add_toast(toast)
            self._side_toast = toast
        else:
            if self._without_pending:  # the song without it could not be made
                self._without_off()
            self.toast(event.text)

    def _news_arrived(self, event: controller.News) -> None:
        """What's New: the window over the empty page, or a notice whose "Show" opens it."""
        shown = event.news
        if event.form == "window":
            self.news_dialog = self._present_news(shown)
            return
        self.news_toast = toast = Adw.Toast(
            title=shown["notice"], button_label=shown["notice_button"], timeout=10
        )
        toast.connect("button-clicked", lambda _t: self._present_news(shown))
        self.toasts.add_toast(toast)

    def _present_news(self, shown: dict) -> news_ui.NewsDialog:
        self.news_dialog = dialog = news_ui.NewsDialog(shown)
        dialog.present(self)
        return dialog

    def _show_recent(self) -> None:
        for row in self.recent_rows:
            self.recent_group.remove(row)
        self.recent_rows = []
        for entry in recent.rows(self.controller.recent):
            row = Adw.ActionRow(title=entry.title, subtitle=entry.detail)
            if entry.missing:
                row.add_css_class("dim-label")
                button = Gtk.Button(
                    icon_name="user-trash-symbolic",
                    tooltip_text=_("Remove from the List"),
                    valign=Gtk.Align.CENTER,
                    css_classes=["flat"],
                )
                button.connect(
                    "clicked",
                    lambda _b, path=entry.path: self.controller.forget_recent(path),
                )
                row.add_suffix(button)
            else:
                row.set_activatable(True)
                row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
                row.connect("activated", lambda _r, path=entry.path: self.open_song(path))
            self.recent_group.add(row)
            self.recent_rows.append(row)
        self.recent_group.set_visible(bool(self.recent_rows))

    def wait_for_job(self, seconds: float) -> None:
        """Cancels the running job and waits until it has cleaned up (its half-written cache
        folder removed), so that quitting leaves nothing behind."""
        self.controller.shutdown(seconds)

    # what the window shows

    def toast(self, text: str) -> None:
        self.toasts.add_toast(Adw.Toast(title=text))

    def _show_steps(self, rows) -> None:
        """Rows whose step and state stay are kept, so a running spinner is not restarted by
        each progress report (the download reports twice a second); only their line changes."""
        shown = self._step_rows
        if [(r.id, r.label) for r in rows] != [(r.id, r.label) for r, _w in shown]:
            self.steps.remove_all()
            shown = []
        kept = []
        for k, step in enumerate(rows):
            if k < len(shown) and _same_row(shown[k][0], step):
                widget = shown[k][1]
                if widget.get_subtitle() != step.detail:
                    widget.set_subtitle(step.detail)
                if step.progress is not None:
                    widget.bar.set_fraction(step.progress)
            else:
                widget = _step_row(step)
                if k < len(shown):
                    self.steps.remove(shown[k][1])
                self.steps.insert(widget, k)
            kept.append((step, widget))
        self._step_rows = kept
        self.pages.set_visible_child_name("analysing")

    # removing the downloaded models (SPEC.md, module `polish`)

    def ask_to_remove_models(self) -> None:
        """Measures what would go (in the worker), then asks."""
        worker.run(
            self.controller.removal_sizes,
            lambda sizes: self._ask_to_remove(*sizes),
            lambda exc: self.toast(_("Could not check the models: {reason}").format(reason=exc)),
        )

    def _ask_to_remove(self, models: int, everything: int) -> None:
        def body(all_of_it: bool) -> str:
            return removal.question(GLib.format_size(everything if all_of_it else models))

        also = Gtk.CheckButton(label=_("Also remove settings, recent songs and corrections"))
        alert = _ask(
            _("Remove Downloaded Models?"),
            body(False),
            ("remove", _("Remove")),
            lambda: self.remove_models_now(also.get_active()),
            appearance=Adw.ResponseAppearance.DESTRUCTIVE,
            default="cancel",
            extra_child=also,
        )
        also.connect("toggled", lambda b: alert.set_body(body(b.get_active())))
        alert.present(self)

    def remove_models_now(self, everything: bool) -> None:
        """The alert's answer. Something may have started while it was open (a download
        that goes on by itself): then nothing is removed, and the reader is told why."""
        if not self.controller.remove_models(everything):
            self.toast(_("The models can be removed once the current work is done"))
            return
        self.playbar.stop()

    # Back Up… and Restore Backup… (SPEC.md "Release 10 (proposed): keep and remove")

    def ask_where_to_back_up(self) -> None:
        self._save_dialog(backup.file_name(date.today()), self.controller.back_up)

    def ask_which_backup(self) -> None:
        zips = Gtk.FileFilter(name=_("Backups"))
        zips.add_suffix("zip")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(zips)
        dialog = Gtk.FileDialog(title=_("Restore Backup"), filters=filters, default_filter=zips)

        def chosen(dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
            try:
                picked = dialog.open_finish(result)
            except Exception:  # dismissed: GLib reports it as an error
                return
            if picked is not None and picked.get_path():
                self._ask_to_restore(Path(picked.get_path()))

        dialog.open(self, None, chosen)

    def _ask_to_restore(self, src: Path) -> None:
        """Reads what the backup holds (in the worker), then asks."""
        worker.run(
            lambda: self.controller.backup_summary(src),
            lambda summary: self._restore_question(src, summary),
            lambda exc: self.toast(_("This is no Stickler backup: {reason}").format(reason=exc)),
        )

    def _restore_question(self, src: Path, summary: backup.Summary) -> None:
        body = backup.question(summary, GLib.format_size(summary.size))
        _ask(
            _("Restore Backup?"), body, ("restore", _("Restore")), lambda: self.restore_now(src)
        ).present(self)

    def restore_now(self, src: Path) -> None:
        if not self.controller.restore(src):
            self.toast(_("The backup can be restored once the current work is done"))

    # Uninstall Stickler… (SPEC.md "Release 10 (proposed): keep and remove", scope B)

    def ask_to_uninstall(self) -> None:
        """Measures what would go (in the worker), then asks."""
        worker.run(
            lambda: (uninstall.plan(keep_settings=True), uninstall.plan(keep_settings=False)),
            lambda plans: self._ask_to_uninstall(*plans),
            lambda exc: self.toast(_("Could not check the models: {reason}").format(reason=exc)),
        )

    def _ask_to_uninstall(self, keeping: uninstall.Plan, everything: uninstall.Plan) -> None:
        self.uninstall_question(keeping, everything).present(self)

    def uninstall_question(
        self, keeping: uninstall.Plan, everything: uninstall.Plan
    ) -> Adw.AlertDialog:
        """The question with the size and the box (off). The Flatpak's has neither: the Software
        app it opens asks whether the data goes (owner, 2026-11-22)."""
        also = None
        if keeping.kind == "flatpak":
            text = _(
                "The Software app opens on Stickler’s page. Uninstall it there; it asks"
                " whether Stickler’s data goes too."
            )
        else:

            def body(all_of_it: bool) -> str:
                return uninstall.question(
                    GLib.format_size((everything if all_of_it else keeping).size)
                )

            text = body(False)
            also = Gtk.CheckButton(label=_("Also remove my settings, recent songs and corrections"))
        alert = _ask(
            _("Uninstall Stickler?"),
            text,
            ("uninstall", _("Uninstall")),
            lambda: self.uninstall_now(everything if also and also.get_active() else keeping),
            appearance=Adw.ResponseAppearance.DESTRUCTIVE,
            default="cancel",
            extra_child=also,
        )
        if also is not None:
            also.connect("toggled", lambda b: alert.set_body(body(b.get_active())))
        return alert

    def uninstall_now(self, chosen: uninstall.Plan) -> None:
        """Per package (scope B2), the app held until it ends (`begin_uninstall`). The
        `.deb`/`.rpm`: PackageKit first, Stickler's folders only after it removed the package (a
        cancelled password prompt changes nothing). The folders go in the worker; an error there
        is told and the app goes on."""
        if not self.controller.begin_uninstall():
            self.toast(_("Stickler can be uninstalled once the current work is done"))
            return
        self.playbar.stop()
        if chosen.kind == "system":
            packagekit.remove(uninstall.PACKAGE, lambda reason: self._removed(chosen, reason))
        elif chosen.kind == "appimage":

            def remove_all() -> None:
                uninstall.remove(chosen)
                if chosen.program:  # empty when $APPIMAGE is no AppImage: then it stays
                    self._trash(Path(chosen.program))

            worker.run(remove_all, lambda _r: self._finish(), self._uninstall_failed)
        elif chosen.kind == "flatpak":  # removes nothing itself: the Software app does
            Gio.AppInfo.launch_default_for_uri_async(
                f"appstream:{APP_ID}", None, None, self._software_opened
            )
        else:
            self.controller.end_uninstall()

    def _uninstall_failed(self, exc: BaseException) -> None:
        self.controller.end_uninstall()
        self.toast(_("Stickler could not be uninstalled: {reason}").format(reason=exc))

    def _removed(self, chosen: uninstall.Plan, reason: str | None) -> None:
        """A refused or cancelled password prompt changes nothing; a package PackageKit cannot
        find or remove gets the terminal line, and Stickler's folders stay until it is gone."""
        if reason is None:
            worker.run(
                lambda: uninstall.remove(chosen), lambda _r: self._finish(), self._uninstall_failed
            )
            return
        self.controller.end_uninstall()
        alert = Adw.AlertDialog(
            heading=_("Stickler could not be uninstalled: {reason}").format(reason=reason),
            body=_("To remove it, run in a terminal:") + f"\n\n{uninstall.terminal_command()}",
        )
        alert.set_body_use_markup(False)
        alert.add_response("close", _("Close"))
        alert.present(self)

    @staticmethod
    def _trash(image: Path) -> None:
        """The AppImage to the Bin; where there is none (another file system), deleted: the
        user asked for it to go. It keeps running until the app quits."""
        try:
            Gio.File.new_for_path(str(image)).trash(None)
        except GLib.Error:
            image.unlink(missing_ok=True)

    def _software_opened(self, _source, result: Gio.AsyncResult) -> None:
        """The Flatpak: the Software app shows Stickler's page with its uninstall button; where
        no app opens `appstream:` links, the command to copy."""
        try:
            Gio.AppInfo.launch_default_for_uri_finish(result)
        except GLib.Error:
            command = uninstall.flatpak_command()
            alert = Adw.AlertDialog(
                heading=_("Remove the Flatpak"),
                body=_(
                    "No Software app opens Stickler’s page here. To remove Stickler, run in a"
                    " terminal (without --delete-data its models, settings and recent songs"
                    " stay):"
                )
                + f"\n\n{command}",
            )
            alert.set_body_use_markup(False)
            alert.add_response("close", _("Close"))
            alert.connect("response", lambda *_a: self.controller.end_uninstall())
            alert.present(self)
            return
        self._finish()

    def _finish(self) -> None:
        application = self.get_application()
        if application is not None:
            application.quit()
        else:
            self.close()

    # the setup assistant (SPEC.md, module `setup-assistant`)

    def _show_side(self, state: session.State) -> None:
        """Which side the switch, the menu, the export menu and the corrections show."""
        side = session.instrument(state)
        writing = getattr(state, "writing", None) == "piano" or (
            side == "piano" and isinstance(state, session.Analysing | session.SettingUp)
        )
        for switch in self.switches:
            switch.show_side(side, writing=writing)
        self.instrument.set_state(GLib.Variant.new_string(side))
        for instrument, button in self.track_buttons:
            button.set_visible(instrument == side)
        self.panel.show_instrument(side)
        result = state if isinstance(state, session.Result) else None
        self.panel.enable_uncertain(
            result is not None and corrections.has_uncertain(result.notation)
        )

    def _place_song_bar(self, below_pages: bool) -> None:
        """The playback bar stands under the sheet, beside the corrections, or under a page of
        the piano."""
        target = self.pages_and_bar if below_pages else self.result_page
        if self.song_bar.get_parent() is not target:
            self.song_bar.get_parent().remove(self.song_bar)
            target.append(self.song_bar)

    def _show_piano_page(self, state: session.State) -> None:
        """The header and the playback bar of the open song over a page of its piano."""
        drums = state.previous
        self._title(drums.title, drums.subtitle)
        if session.plays(state):  # not where the piano failed: nothing to play or to leave out
            self.playbar.set_side(None, instrument="piano", notes=False)
            if self.playbar.bars:
                self.playbar.set_bars([])

    def show(self, state: session.State) -> None:
        self.state = state
        # one rule for both apps: what the Mac app gets from the bridge as can_* (task 125)
        can = session.abilities(
            state, installed=paths.packaged() is not None, removing=self._removing
        )
        self.actions["retry"].set_enabled(can.retry)
        side = session.instrument(state)
        is_result = can.export  # a result: its exports, playback, bars and corrections
        piano_page = can.show_instrument and not is_result  # its consent, steps or failure
        plays = is_result or session.plays(state)  # the playback bar works
        same_song = can.show_instrument or isinstance(state, session.Exporting)
        if self._side_toast is not None and not same_song:
            self._side_toast.dismiss()  # its "Show" would write the next song's piano
            self._side_toast = None
        self.actions["export"].set_enabled(is_result)
        for name in ("export-drums", "export-piano", "export-without"):
            self.actions[name].set_enabled(can.export_track)
        self.playbar.allowed = can.export_track
        self.playbar.sync_without()
        if self._without_for is not None and (
            isinstance(state, session.Failed)
            or not without.stays_on(self._without_for, (getattr(state, "song", None), side))
        ):
            self._without_off()  # another song or instrument, or the separation failed
        for name in ("play", "to-start"):
            self.actions[name].set_enabled(plays)
        self.instrument.set_enabled(can.show_instrument)
        for switch in self.switches:
            switch.set_visible(can.show_instrument)
        self._show_side(state)
        # a sheet without notes has nothing to print, open, correct or step through
        sheet = ("export-pdf", "export-musicxml", "open-with", "corrections")
        for name in (*sheet, "previous-bar", "next-bar"):
            self.actions[name].set_enabled(can.export_sheet)
        if not plays:
            self.playbar.stop()
        self._place_song_bar(below_pages=piano_page and plays)
        self.export_box.set_visible(is_result)
        self.corrections_button.set_visible(can.export_sheet)
        if is_result and not can.export_sheet:
            self.set_corrections_open(False)
        self.actions["cancel"].set_enabled(can.cancel)
        self.actions["close-song"].set_enabled(can.close)
        self.actions["remove-models"].set_enabled(can.remove_models)
        self.actions["restore"].set_enabled(can.remove_models)  # the same folders
        self.actions["uninstall"].set_enabled(can.remove_models)
        self.analysing.set_description("")
        if isinstance(state, session.Consent):
            self._show_consent(state)
        elif isinstance(state, session.SetupFailed):
            self._show_setup_failed(state)
        elif isinstance(state, session.SettingUp):
            self._show_setting_up(state, piano_page=piano_page)
        elif isinstance(state, session.Exporting):
            self._show_exporting(state)
        elif isinstance(state, session.Analysing):
            self._show_analysing(state, piano_page=piano_page)
        elif isinstance(state, session.Result):
            self._show_result(state)
        elif isinstance(state, session.Failed):
            self._show_failed(state)
        else:
            self._title(APP_NAME)
            self.pages.set_visible_child_name("empty")
        if piano_page:
            self._show_piano_page(state)

    def _title(self, title: str, subtitle: str = "") -> None:
        self.heading.set_title(title)
        self.heading.set_subtitle(subtitle)

    def _show_consent(self, state: session.Consent) -> None:
        self._title(APP_NAME)
        asked = (state.instrument, *state.missing)
        if self.consent.get_child() is None or self._consent_for != asked:
            self._consent_for = asked
            offered = updates.offered(settings.load(settings.store_path()))
            self.check_updates.set_state(GLib.Variant.new_boolean(offered))
            self.consent.set_child(
                setup_ui.consent_page(state.missing, state.instrument, self.graphics_choice)
            )
        self.pages.set_visible_child_name("consent")

    def _show_setup_failed(self, state: session.SetupFailed) -> None:
        self._title(APP_NAME)
        page = setup_ui.error_page(
            state.steps, setup.server(state.step), setup.details(state.details)
        )
        self.setup_error.set_child(page)
        self.pages.set_visible_child_name("setup-error")

    def _show_setting_up(self, state: session.SettingUp, *, piano_page: bool) -> None:
        self._title(APP_NAME)
        title, text = steps.setting_up_words("piano" if piano_page else "drums")
        self.analysing.set_title(title)
        self.analysing.set_description(text)
        self._show_steps(setup.rows(state))

    def _show_exporting(self, state: session.Exporting) -> None:
        self._title(state.previous.title, state.previous.subtitle)
        self.analysing.set_title(without.steps_title(state.instrument, state.purpose))
        self._show_steps(state.steps)

    def _show_analysing(self, state: session.Analysing, *, piano_page: bool) -> None:
        self._title(state.song.stem)
        title, text = steps.analysing_words("piano" if piano_page else "drums")
        self.analysing.set_title(title)
        self.analysing.set_description(text)
        self._show_steps(state.steps)

    def _show_result(self, state: session.Result) -> None:
        self._title(state.title, state.subtitle)
        if state.notation is not self._shown:
            corrected = state.info is self._shown_info  # same analysis, new notation
            self._shown, self._shown_info = state.notation, state.info
            if state.notation.empty:
                page = emptysheet.page(state.notation.empty, state.instrument)
                self.empty_sheet.set_title(page.title)
                self.empty_sheet.set_description(page.description)
                self.sheet_or_empty.set_visible_child_name("empty")
            else:
                self.sheet_or_empty.set_visible_child_name("sheet")
                self._show_sheet(state)
            if not corrected:
                self._without_off()
                self.playbar.set_song(
                    state.song,
                    paths.hits_path(state.song, instrument=state.instrument),
                    state.info.seconds,
                    state.notation.bars,
                )
        # a correction or the other side: the music goes on, the marker follows the new bars
        self.playbar.set_side(
            paths.hits_path(state.song, instrument=state.instrument),
            instrument=state.instrument,
            notes=state.instrument == "drums" or not state.notation.empty,
        )
        if self.playbar.bars != state.notation.bars:
            self.playbar.set_bars(state.notation.bars)
        # offered until the piano is written or being written
        no_drums = state.notation.empty == "no_drums"
        self.write_piano.set_visible(no_drums and not state.writing and state.other is None)
        self.panel.show_values(
            state.wanted,
            beats_per_bar=state.notation.beats_per_bar,
            first_one=state.notation.first_downbeat,
        )
        self.pages.set_visible_child_name("result")

    def _show_failed(self, state: session.Failed) -> None:
        self._title(state.song.stem)
        self.error.set_title(state.title)
        self.error.set_description(state.description)
        self.error_details.set_label(state.details)
        self.error_expander.set_expanded(False)
        self.retry_button.set_visible(state.can_retry)
        self.pages.set_visible_child_name("error")
