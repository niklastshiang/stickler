"""Widget smoke tests: need GTK and a display, so they run on the system Python only
(`scripts/gtk.sh test`), not in the default run or CI."""

import dataclasses
import pathlib

import pytest

pytestmark = pytest.mark.gtk


def _labels(widget) -> list[str]:
    """Every label text and button label below `widget`."""
    found = []
    child = widget.get_first_child()
    while child is not None:
        for getter in ("get_label", "get_title"):
            text = getattr(child, getter, lambda: None)()
            if isinstance(text, str) and text:
                found.append(text)
        found.extend(_labels(child))
        child = child.get_next_sibling()
    return found


def test_the_empty_window_offers_to_open_a_song():
    from stickler_gtk.ui.window import Window

    window = Window()
    assert window.get_title() == "Stickler"
    labels = _labels(window)
    assert "Drop a Song Here" in labels
    assert "Open a Song…" in labels


def test_the_window_speaks_german(monkeypatch):
    from stickler_app import i18n
    from stickler_gtk.ui.window import Window

    monkeypatch.setenv("LANGUAGE", "de")
    i18n.setup()  # the catalogues scripts/gtk.sh builds into the app environment
    try:
        labels = _labels(Window())
    finally:
        monkeypatch.setenv("LANGUAGE", "en")
        i18n.setup()
    assert "Song hier ablegen" in labels
    assert "Song öffnen …" in labels


def _find(widget, predicate) -> list:
    """Every widget below `widget` (itself included) for which `predicate` holds."""
    found = [widget] if predicate(widget) else []
    child = widget.get_first_child()
    while child is not None:
        found += _find(child, predicate)
        child = child.get_next_sibling()
    return found


def _wait(predicate, seconds=5.0) -> bool:
    """Runs the main loop until `predicate()` holds (the worker reports through it)."""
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


def _groove_score():
    """Eight bars of a plain groove, engraved like the app's own results."""
    from stickler import notation

    beats = [k * 0.5 for k in range(33)]
    notes = [(b * 2.0 + k * 0.5, 36 + (b % 2) * 2, 100) for b in range(8) for k in range(4)]
    return notation.engrave(notes, beats, beats[:-1:4], repeats=False)


def _fake_analysis(monkeypatch, tmp_path, empty=None):
    """stickler.api without models: three steps, then a result in 4/4 at 109; with `empty`, a
    sheet without notes for that reason (SPEC.md "Say why a sheet is empty")."""
    from pathlib import Path

    from stickler import api

    seen = []
    corrected = _fake_analysis.corrected = []

    def notate(song, out, *, progress, **kw):
        for i, step_id in enumerate(("transcribe", "beats", "engrave"), 1):
            for state in ("started", "done"):
                step = api.Step(step_id, i, 3, state, False, None)
                seen.append(step)
                progress(step)
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        engraved = _groove_score()
        Path(out).write_text(engraved.musicxml, encoding="utf-8")
        t = api.SongTranscription(song, "fast", None, [], [], [])
        fix = kw.get("corrections") or api.Corrections()
        corrected.append(fix)
        tempo = {"half": 54, "normal": 109, "double": 218}[fix.tempo]
        bars = [] if empty else engraved.bars
        return api.Notation(Path(out), None, None, t, bars, tempo, (4, 4), empty=empty)

    monkeypatch.setattr(
        api, "song_info", lambda p: api.SongInfo("Eye of the Tiger", "Survivor", 246.0)
    )
    monkeypatch.setattr(api, "notate", notate)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    return seen


def test_opening_a_song_shows_the_steps_and_ends_on_the_result(monkeypatch, tmp_path):
    from stickler_gtk.ui.window import Window

    seen = _fake_analysis(monkeypatch, tmp_path)
    window = Window()
    window.open_song(tmp_path / "eye.flac")
    assert window.pages.get_visible_child_name() == "analysing"
    assert _wait(lambda: window.pages.get_visible_child_name() == "result")
    assert len(seen) == 6
    assert window.heading.get_title() == "Eye of the Tiger"
    assert window.heading.get_subtitle() == "Survivor · ♩ = 109 · 4/4"


@pytest.mark.parametrize(
    ("reason", "title"), [("no_drums", "No Drums Found"), ("no_beat", "No Beat Found")]
)
def test_a_sheet_without_notes_says_why_in_its_place(monkeypatch, tmp_path, reason, title):
    """Design screen 12: the page says why, the song still plays and its drum track can be
    exported; nothing to print, correct or step through."""
    from stickler_gtk.ui.window import Window

    _fake_analysis(monkeypatch, tmp_path, empty=reason)
    window = Window()
    window.set_corrections_open(True)
    window.open_song(tmp_path / "eye.flac")
    assert _wait(lambda: window.pages.get_visible_child_name() == "result")
    assert window.sheet_or_empty.get_visible_child_name() == "empty"
    assert window.empty_sheet.get_title() == title
    assert window.empty_sheet.get_description().startswith("Stickler heard ")
    assert window.heading.get_subtitle() == "Survivor"  # no tempo or meter: none was heard
    for name in ("play", "export", "export-drums", "open"):
        assert window.actions[name].get_enabled(), name
    sheet = ("export-pdf", "export-musicxml", "open-with", "corrections")
    for name in (*sheet, "previous-bar", "next-bar"):
        assert not window.actions[name].get_enabled(), name
    assert not window.corrections_button.get_visible() and not window.corrections_open()
    window.close()


def test_ctrl_w_closes_the_song_then_the_window(monkeypatch, tmp_path):
    from stickler_gtk.ui.window import Window

    _fake_analysis(monkeypatch, tmp_path)
    window = Window()
    closed = []
    monkeypatch.setattr(window, "close", lambda: closed.append(True))
    assert not window.actions["close-song"].get_enabled()
    window.open_song(tmp_path / "eye.flac")
    assert _wait(lambda: window.pages.get_visible_child_name() == "result")
    assert window.actions["close-song"].get_enabled()
    window.activate_action("win.close", None)
    assert _wait(lambda: window.pages.get_visible_child_name() == "empty")
    assert window.heading.get_title() == "Stickler" and not closed
    assert not window.actions["close-song"].get_enabled()
    window.activate_action("win.close", None)
    assert closed


def test_a_failed_analysis_shows_the_error_page_and_can_try_again(monkeypatch, tmp_path):
    from stickler import api
    from stickler_gtk.ui.window import Window

    attempts = []

    def broken(song, out, **kw):
        attempts.append(song)
        raise RuntimeError("adtof (exit 1): out of memory")

    monkeypatch.setattr(api, "song_info", lambda p: api.SongInfo("x", "", 1.0))
    monkeypatch.setattr(api, "notate", broken)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    window = Window()
    window.open_song(tmp_path / "x.flac")
    assert _wait(lambda: window.pages.get_visible_child_name() == "error")
    assert window.error_details.get_label() == "adtof (exit 1): out of memory"
    assert window.retry_button.get_visible()
    window.activate_action("win.retry", None)
    assert _wait(lambda: len(attempts) == 2)


def test_a_song_without_models_asks_for_them_and_opens_once_they_are_there(monkeypatch, tmp_path):
    from stickler import api
    from stickler_gtk.ui.window import Window

    _fake_analysis(monkeypatch, tmp_path)
    analysed = api.notate
    done = _fake_setup(monkeypatch, missing=("adtof",))

    def notate(song, out, **kw):
        if "adtof" not in done:
            raise api.SetupMissing(["adtof"])
        return analysed(song, out, **kw)

    monkeypatch.setattr(api, "notate", notate)
    window = Window()
    try:
        assert _wait(lambda: window.pages.get_visible_child_name() == "consent")
        window.activate_action("win.setup-later", None)  # Not Now
        window.open_song(tmp_path / "eye.flac")
        assert _wait(lambda: window.pages.get_visible_child_name() == "consent")
        assert window.state.song == tmp_path / "eye.flac"
        window.activate_action("win.setup-download", None)
        assert _wait(lambda: window.pages.get_visible_child_name() == "result")
        assert done == ["adtof"]
    finally:
        window.close()


def test_a_server_that_does_not_answer_is_named_and_the_download_can_be_retried(monkeypatch):
    from stickler import api
    from stickler_app import settings
    from stickler_gtk.ui.window import Window

    settings.update(settings.store_path(), setup_agreed=True)
    done = _fake_setup(monkeypatch, missing=("beat_this",))
    working = api.setup_adapters
    attempts = []

    def flaky(adapter, device="cpu", adapters_root=None, *, progress, cancel):
        attempts.append(adapter)
        if len(attempts) == 1:
            progress(api.Step("environment:beat_this", 1, 2, "started", False, None))
            progress(api.Step("environment:beat_this", 1, 2, "done", False, None))
            progress(api.Step("weights:beat_this", 2, 2, "started", False, None))
            raise RuntimeError("Beat This! model not downloaded. JKU Linz: 500")
        return working(adapter, device, adapters_root, progress=progress, cancel=cancel)

    monkeypatch.setattr(api, "setup_adapters", flaky)
    window = Window()
    try:
        assert _wait(lambda: window.pages.get_visible_child_name() == "setup-error")
        labels = _labels(window.pages.get_child_by_name("setup-error"))
        assert "A Download Server Is Not Answering" in labels
        assert any("cloud.cp.jku.at" in text for text in labels)
        assert "Try Again" in labels and "Later" in labels
        window.activate_action("win.setup-retry", None)
        assert _wait(lambda: window.pages.get_visible_child_name() == "empty")
        assert done == ["beat_this"] and len(attempts) == 2
    finally:
        window.close()


def test_cancel_returns_at_once_and_stops_the_job(monkeypatch, tmp_path):
    import time

    from stickler import api
    from stickler_gtk.ui.window import Window

    stopped = []

    def slow(song, out, *, cancel, **kw):
        cancel.wait(10)  # a model running until the token is set
        stopped.append(cancel.is_set())
        raise api.Cancelled("cancelled")

    monkeypatch.setattr(api, "song_info", lambda p: api.SongInfo("x", "", 1.0))
    monkeypatch.setattr(api, "notate", slow)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    window = Window()
    window.open_song(tmp_path / "x.flac")
    assert window.pages.get_visible_child_name() == "analysing"
    start = time.monotonic()
    window.activate_action("win.cancel", None)
    assert window.pages.get_visible_child_name() == "empty"
    assert _wait(lambda: stopped == [True], seconds=1)
    assert time.monotonic() - start < 1
    assert not window.actions["cancel"].get_enabled()


def test_recent_songs_open_or_can_be_removed(monkeypatch, tmp_path):
    import os
    from datetime import date
    from pathlib import Path

    from stickler_app import recent
    from stickler_gtk.ui.window import Window

    there = tmp_path / "there.flac"
    there.write_bytes(b"x")
    store = recent.store_path()
    recent.save(
        store,
        [
            recent.Recent(there, "There", "Band", date.today()),
            recent.Recent(tmp_path / "gone.flac", "Gone", "", date.today()),
        ],
    )
    seen = _fake_analysis(monkeypatch, tmp_path)
    window = Window()
    assert [r.get_title() for r in window.recent_rows] == ["There", "Gone"]
    (remove,) = _find(window.recent_rows[1], lambda w: "flat" in w.get_css_classes())
    remove.emit("clicked")
    assert [s.title for s in recent.load(store)] == ["There"]
    window.recent_rows[0].emit("activated")
    assert _wait(lambda: window.pages.get_visible_child_name() == "result")
    assert seen and os.path.samefile(recent.load(store)[0].path, there)
    assert recent.load(store)[0].title == "Eye of the Tiger"  # the analysis's own title
    assert Path(store).parent.is_relative_to(tmp_path)


def test_the_drum_track_export_runs_with_steps_and_returns_to_the_result(monkeypatch, tmp_path):
    from stickler import api
    from stickler_gtk.ui.window import Window

    _fake_analysis(monkeypatch, tmp_path)
    stem = tmp_path / "stem.wav"
    stem.write_bytes(b"RIFF")

    def transcribe(song, *, drums, device, progress, cancel, adapters_root, cache_dir):
        progress(api.Step("separate", 1, 1, "started", False, "demucs"))
        progress(api.Step("separate", 1, 1, "done", False, "demucs"))
        return api.SongTranscription(song, "fast", stem, [], [], [])

    def export(stem, dest):  # returns the path, as the real one does
        dest.write_bytes(stem.read_bytes())
        return dest

    monkeypatch.setattr(api, "transcribe_song", transcribe)
    monkeypatch.setattr(api, "export_drum_track", export)
    window = Window()
    assert not window.export_box.get_visible()
    window.open_song(tmp_path / "eye.flac")
    assert _wait(lambda: window.pages.get_visible_child_name() == "result")
    assert window.export_box.get_visible()
    dest = tmp_path / "out" / "Eye of the Tiger (drums).flac"
    dest.parent.mkdir()
    window.controller.export_drum_track(dest)
    assert window.pages.get_visible_child_name() == "analysing"
    assert window.analysing.get_title() == "Saving the Drum Track"
    assert _wait(lambda: window.pages.get_visible_child_name() == "result")
    assert dest.read_bytes() == b"RIFF"


def test_the_appearance_switch_applies_and_remembers_the_choice():
    from gi.repository import Adw, Gtk

    from stickler_app import settings
    from stickler_gtk.ui import menu
    from stickler_gtk.ui.window import Window

    window = Window()
    (button,) = _find(window, lambda w: isinstance(w, Gtk.MenuButton) and w.get_primary())
    (dark,) = _find(button.get_popover(), lambda w: "dark" in w.get_css_classes())
    dark.set_active(True)
    assert settings.load(settings.store_path()).appearance == "dark"
    assert Adw.StyleManager.get_default().get_color_scheme() == Adw.ColorScheme.FORCE_DARK
    menu.choose_appearance("system")
    assert Adw.StyleManager.get_default().get_color_scheme() == Adw.ColorScheme.DEFAULT


def test_the_shortcuts_dialog_lists_every_shortcut_and_about_names_the_version():
    import stickler
    from stickler_gtk.ui import menu
    from stickler_gtk.ui.application import ACCELS

    assert len(menu.SHORTCUTS) == 17
    keys = {key for key, _title in menu.SHORTCUTS}
    assert keys >= {"<Control>o", "<Control>q", "F10", "space", "Left", "Right", "Home", "F9"}
    assert all(any(key in accels for accels in ACCELS.values()) for key in keys - {"F10"})
    assert menu.shortcuts_dialog() is not None
    assert menu.about_dialog().get_version() == stickler.__version__


def test_a_narrow_window_keeps_icon_buttons_in_the_header():
    from stickler_gtk.ui.window import Window

    window = Window()
    assert window.get_size_request() == (360, 294)
    assert window.open_wide.get_visible() and not window.open_narrow.get_visible()
    window.set_default_size(400, 700)
    window.present()
    try:
        assert _wait(lambda: window.open_narrow.get_visible())
        assert not window.open_wide.get_visible()
        assert window.export_narrow.get_icon_name() == "document-save-symbolic"
    finally:
        window.close()


@pytest.mark.parametrize("language", ["en", "de", "es", "fr"])
def test_every_page_fits_the_narrowest_window(monkeypatch, language):
    """No page needs more than the minimum width, so nothing scrolls sideways (SPEC
    app-shell, criterion 7); German texts are longer, so both languages are measured. The
    playback bar's one-row layout must fit where the narrow breakpoint (560 sp) ends."""
    from gi.repository import Gtk

    from stickler_app import i18n, session, steps
    from stickler_gtk.ui.window import MINIMUM_SIZE, Window

    monkeypatch.setenv("LANGUAGE", language)
    i18n.setup()
    try:
        window = Window()
        window.playbar.set_compact(True)  # the switch shows its icon below 760 sp, so at 560 sp
        wide = window.pages.get_child_by_name("result").measure(Gtk.Orientation.HORIZONTAL, -1)[0]
        window.playbar.set_narrow(True)  # as the breakpoint does below 560 sp
        widths = {}
        for name in ("empty", "analysing", "result", "error"):
            page = window.pages.get_child_by_name(name)
            widths[name] = page.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
        window.show(session.consent(("adtof", "beat_this")))
        failed_steps = steps.planned(("environment:beat_this", "weights:beat_this"))
        window.show(session.SetupFailed(failed_steps, "weights:beat_this", "HTTP 500", ()))
        for name in ("consent", "setup-error"):
            page = window.pages.get_child_by_name(name)
            widths[name] = page.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
    finally:
        monkeypatch.setenv("LANGUAGE", "en")
        i18n.setup()
    assert all(w <= MINIMUM_SIZE[0] for w in widths.values()), widths
    assert wide <= 560, wide


def test_the_app_environment_finds_the_leipzig_font():
    """scripts/gtk.sh points fontconfig at the app's font folder (librsvg's only way in)."""
    import subprocess

    families = subprocess.run(
        ["fc-list", ":", "family"], capture_output=True, text=True, encoding="utf-8"
    ).stdout
    assert "Leipzig" in families


def test_the_about_dialog_names_what_the_app_ships_from_others():
    from stickler_gtk.ui import menu

    assert [title for title, *_rest in menu.LEGAL] == ["Verovio", "Leipzig"]
    assert menu.about_dialog() is not None


def test_the_about_dialog_links_to_the_apps_website_and_the_bug_reports():
    from stickler_app import about
    from stickler_gtk.ui import menu

    dialog = menu.about_dialog()
    assert dialog.get_website() == about.WEBSITE
    assert dialog.get_issue_url() == about.ISSUES


def test_the_result_page_shows_the_sheet_as_wide_as_the_window_and_zooms(monkeypatch, tmp_path):
    from stickler_gtk.ui.sheet import GUTTER
    from stickler_gtk.ui.window import Window

    _fake_analysis(monkeypatch, tmp_path)
    window = Window()
    window.set_default_size(900, 700)
    window.present()
    try:
        window.open_song(tmp_path / "eye.flac")
        assert _wait(lambda: window.pages.get_visible_child_name() == "result")
        assert _wait(lambda: bool(window.sheet.views))
        page = window.sheet.pages[0]
        assert abs(page.width - (window.sheet.get_width() - 2 * GUTTER)) <= 1
        assert len(page.bars) == 8
        normal = page.bars[1].height
        window.activate_action("win.zoom-in", None)
        assert window.sheet.pages[0].bars[1].height > normal
        window.activate_action("win.zoom-reset", None)
        assert abs(window.sheet.pages[0].bars[1].height - normal) < 0.5
    finally:
        window.close()


def _result_window(monkeypatch, tmp_path, width=900, height=700):
    from stickler_gtk.ui.window import Window

    _fake_analysis(monkeypatch, tmp_path)
    window = Window()
    window.set_default_size(width, height)
    window.present()
    window.open_song(tmp_path / "eye.flac")
    assert _wait(lambda: bool(window.sheet.views))
    return window


def test_a_click_marks_the_bar_under_it_and_the_mark_survives_a_zoom(monkeypatch, tmp_path):
    window = _result_window(monkeypatch, tmp_path)
    try:
        box = window.sheet.pages[0].bars[3]
        window.sheet.mark_at(0, box.x + box.width / 2, box.y + box.height / 2)
        assert window.sheet.marked == 3
        window.sheet.mark_at(0, -5, -5)  # beside every bar: the mark stays
        assert window.sheet.marked == 3
        window.activate_action("win.zoom-in", None)
        assert window.sheet.marked == 3 and window.sheet.marked_box() is not None
    finally:
        window.close()


def test_a_time_marks_its_bar_and_scrolls_it_into_view(monkeypatch, tmp_path):
    window = _result_window(monkeypatch, tmp_path, width=360, height=400)
    try:
        assert _wait(lambda: window.sheet.get_vadjustment().get_upper() > 600)
        window.show_position(15.0)  # bar 8, far below at 360 px
        assert window.sheet.marked == 8
        adjustment = window.sheet.get_vadjustment()
        assert adjustment.get_value() > 0
        window.show_position(0.5)
        assert window.sheet.marked == 1 and adjustment.get_value() == 0
        window.show_position(99.0)  # after the song: nothing sounds, nothing marked
        assert window.sheet.marked is None
    finally:
        window.close()


def test_the_pdf_has_one_a4_page_per_print_page(tmp_path):
    """Read back with Poppler (cairo compresses the page objects, so no text search)."""
    import gi

    gi.require_version("Poppler", "0.18")
    from gi.repository import Poppler

    from stickler_app import engraving
    from stickler_gtk.ui import pdf

    pages = engraving.a4_pages(_groove_score().musicxml)
    out = pdf.write_pdf(pages, tmp_path / "groove.pdf", title="Groove")
    document = Poppler.Document.new_from_file(out.as_uri(), None)
    assert document.get_n_pages() == len(pages)
    assert document.get_title() == "Groove"
    width, height = document.get_page(0).get_size()
    assert (round(width), round(height)) == (595, 842)


def _pdf_fonts(path) -> tuple[list[str], str]:
    """The type of every font in the PDF and page 1's text, as Poppler reads them."""
    import gi

    gi.require_version("Poppler", "0.18")
    from gi.repository import Poppler

    document = Poppler.Document.new_from_file(path.as_uri(), None)
    kinds = []
    _found, entry = Poppler.FontInfo.new(document).scan(document.get_n_pages())
    while entry is not None:
        kinds.append(entry.get_font_type().value_nick)
        if not entry.next():
            break
    return kinds, document.get_page(0).get_text()


METRONOME_QUARTER = "\ueca5"  # SMuFL's metronome quarter note, in Verovio's tempo mark


def test_the_pdf_draws_the_tempo_mark_s_note_in_leipzig(tmp_path):
    """The note of the tempo mark is a Leipzig glyph; a missing one would come in as a Type 3
    stand-in box, which PDF readers draw as a black bar down the page (found 2026-12-06)."""
    from stickler_app import engraving
    from stickler_gtk.ui import pdf

    pages = engraving.a4_pages(_groove_score().musicxml)
    kinds, text = _pdf_fonts(pdf.write_pdf(pages, tmp_path / "groove.pdf"))
    assert "type3" not in kinds, kinds
    assert METRONOME_QUARTER in text


def test_without_leipzig_the_pdf_leaves_out_the_note_and_nothing_else(tmp_path, monkeypatch):
    from stickler_app import engraving
    from stickler_gtk.ui import pdf

    monkeypatch.setattr(pdf, "has_font", lambda family: False)
    pages = engraving.a4_pages(_groove_score().musicxml)
    kinds, text = _pdf_fonts(pdf.write_pdf(pages, tmp_path / "groove.pdf"))
    assert kinds and "type3" not in kinds, kinds
    assert METRONOME_QUARTER not in text and "= " in text


def test_the_music_font_s_text_is_taken_out_of_a_page():
    from stickler_gtk.ui import pdf

    svg = (
        '<text><tspan class="text"><tspan font-family="Leipzig" font-size="720px">\ueca5</tspan>'
        '</tspan><tspan font-size="405px">= </tspan><tspan>140</tspan></text>'
    )
    assert pdf.without_music_text(svg) == (
        '<text><tspan class="text"></tspan><tspan font-size="405px">= </tspan>'
        "<tspan>140</tspan></text>"
    )


def test_the_pdf_has_the_legend_on_page_1_only(tmp_path):
    """Exported as the window does (module `legend`, Task 91): the names are text in the PDF,
    so Poppler finds them on page 1 and on no later page."""
    import gi

    gi.require_version("Poppler", "0.18")
    from gi.repository import Poppler

    from stickler import notation
    from stickler_app import engraving, legend
    from stickler_gtk.ui import pdf

    bars = 160  # three pages
    beats = [k * 0.5 for k in range(bars * 4 + 1)]
    notes = [(b * 2.0 + k * 0.5, 36 + (k % 2) * 2, 100) for b in range(bars) for k in range(4)]
    xml = notation.engrave(notes, beats, beats[:-1:4], repeats=False).musicxml
    pages = engraving.a4_pages(xml, legend=legend.score(xml))
    document = Poppler.Document.new_from_file(pdf.write_pdf(pages, tmp_path / "s.pdf").as_uri())
    texts = [document.get_page(i).get_text() for i in range(document.get_n_pages())]
    assert len(texts) >= 2
    assert "Snare" in texts[0] and "Bass Drum" in texts[0]
    assert not any("Snare" in t or "Bass Drum" in t for t in texts[1:])


def test_the_window_can_be_made_narrow_while_the_sheet_is_shown(monkeypatch, tmp_path):
    """The pages must not set the window's minimum width, or it cannot shrink and Verovio
    never lays the song out for the narrower width (found by the owner, 2026-11-15)."""
    from gi.repository import Gtk

    from stickler_gtk.ui.window import MINIMUM_SIZE

    window = _result_window(monkeypatch, tmp_path, width=1000)
    try:
        assert window.sheet.pages[0].width > 900
        assert window.sheet.measure(Gtk.Orientation.HORIZONTAL, -1)[0] <= MINIMUM_SIZE[0]
        # the labelled header buttons need a little more, but less than the width at which
        # they are swapped for icons (ICONS, 760sp; every language: test_piano_widgets.py)
        assert window.get_content().measure(Gtk.Orientation.HORIZONTAL, -1)[0] < 760
    finally:
        window.close()


def test_a_pinch_zooms_once_the_fingers_pause(monkeypatch, tmp_path):
    window = _result_window(monkeypatch, tmp_path)
    try:
        normal = window.sheet.pages[0].bars[1].height
        window.sheet._pinch_from = window.sheet.zoom
        window.sheet.pinch(1.6)
        assert window.sheet.zoom == 1.6
        assert _wait(lambda: window.sheet.pages[0].bars[1].height > normal * 1.4)
    finally:
        window.close()


def test_the_note_size_is_shown_in_the_menu_and_kept_for_the_next_song():
    from stickler_app import settings
    from stickler_gtk.ui.window import Window

    window = Window()
    assert window.zoom_label.get_label() == "100%"
    window.activate_action("win.zoom-in", None)  # works before any song, too
    assert window.zoom_label.get_label() == "125%"
    assert settings.load(settings.store_path()).zoom == 1.25
    assert Window().sheet.zoom == 1.25  # the next window starts at the chosen size
    window.activate_action("win.zoom-reset", None)
    assert settings.load(settings.store_path()).zoom == 1.0


def test_a_pinch_scales_the_drawn_pages_at_once_and_lays_them_out_after(monkeypatch, tmp_path):
    """Smooth zoom (owner, 2026-11-15: the pinch was not smooth): during the gesture the drawn
    page is scaled at once; Verovio lays it out anew once the fingers pause."""
    window = _result_window(monkeypatch, tmp_path)
    try:
        view = window.sheet.views[0]
        width = view.get_content_width()
        window.sheet._pinch_from = window.sheet.zoom
        window.sheet.pinch(1.5)
        assert window.sheet.views[0] is view  # same page, not laid out yet
        assert view.get_content_width() == round(width * 1.5)
        assert _wait(lambda: window.sheet.views[0] is not view)  # laid out anew
        assert abs(window.sheet.views[0].get_content_width() - width) <= 2  # as wide again
    finally:
        window.close()


def test_the_app_finds_its_own_icon():
    from gi.repository import Gdk, Gtk

    from stickler_app import APP_ID
    from stickler_gtk.ui import application

    application.register_icons()
    theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
    assert theme.has_icon(APP_ID) and theme.has_icon(f"{APP_ID}-symbolic")
    assert theme.has_icon(f"{APP_ID}.piano-symbolic")  # the piano's consent page


class _FakePlayer:
    """ui.player.Player's interface, without sound."""

    made: list = []

    def __init__(self, **kw):
        self.on_end, self.loaded, self.at, self.is_playing = kw.get("on_end"), None, 0.0, False
        _FakePlayer.made.append(self)

    def load(self, song, clicks):
        self.loaded, self.at = (song, clicks), 0.0

    def play(self):
        self.is_playing = True

    def pause(self):
        self.is_playing = False

    def seek(self, seconds):
        self.at = seconds

    def position(self):
        return self.at

    def playing(self):
        return self.is_playing

    def set_volumes(self, song, clicks):
        self.volumes = (song, clicks)

    def stop(self):
        self.loaded, self.is_playing = None, False


def _playing_window(monkeypatch, tmp_path):
    from stickler_gtk.ui import playbar

    _FakePlayer.made = []
    monkeypatch.setattr(playbar, "Player", _FakePlayer)
    return _result_window(monkeypatch, tmp_path)


def test_the_playback_bar_plays_follows_and_seeks(monkeypatch, tmp_path):
    from gi.repository import Gtk

    window = _playing_window(monkeypatch, tmp_path)
    try:
        bar = window.playbar
        assert bar.length.get_label() == "4:06" and bar.time.get_label() == "0:00"
        assert bar.bar.get_label() == "Bar 1 of 8"
        window.activate_action("win.play", None)
        player = _FakePlayer.made[-1]
        assert player.is_playing and player.loaded[0] == tmp_path / "eye.flac"
        assert bar.play.get_icon_name() == "media-playback-pause-symbolic"
        player.at = 5.0
        assert _wait(lambda: bar.time.get_label() == "0:05")
        assert bar.bar.get_label() == "Bar 3 of 8" and window.sheet.marked == 3
        bar.position.emit("change-value", Gtk.ScrollType.JUMP, 10.0)
        assert player.at == 10.0
        window.activate_action("win.play", None)
        assert not player.is_playing
        assert bar.play.get_icon_name() == "media-playback-start-symbolic"
    finally:
        window.close()


def _an_mp3_window(monkeypatch, tmp_path, sound_file):
    """The open song counts as an MP3: its sound is whatever the core's rule gives."""
    from stickler_app import playback

    monkeypatch.setattr(playback, "plays_a_copy", lambda song: True)
    monkeypatch.setattr(playback, "sound_file", sound_file)
    return _playing_window(monkeypatch, tmp_path)


def test_an_mp3_is_played_from_its_copy_made_once_and_never_from_the_mp3(monkeypatch, tmp_path):
    made: list = []

    def copy(song):
        made.append(song)
        return tmp_path / "copy.flac"

    window = _an_mp3_window(monkeypatch, tmp_path, copy)
    try:
        assert _wait(lambda: made == [tmp_path / "eye.flac"])  # prepared when the result shows
        window.activate_action("win.play", None)
        player = _FakePlayer.made[-1]
        assert _wait(lambda: player.is_playing)
        assert player.loaded[0] == tmp_path / "copy.flac"
        window.activate_action("win.play", None)
        window.activate_action("win.play", None)
        assert player.loaded[0] == tmp_path / "copy.flac" and made == [tmp_path / "eye.flac"]
    finally:
        window.close()


def test_a_play_before_the_copy_is_made_waits_for_it(monkeypatch, tmp_path):
    import threading

    release = threading.Event()

    def slow(song):
        release.wait(10)
        return tmp_path / "copy.flac"

    window = _an_mp3_window(monkeypatch, tmp_path, slow)
    try:
        window.activate_action("win.play", None)
        player = _FakePlayer.made[-1]
        assert _wait(lambda: window.get_visible())  # the window answers while it is made
        assert not player.is_playing and player.loaded is None
        release.set()
        assert _wait(lambda: player.is_playing)
        assert player.loaded[0] == tmp_path / "copy.flac"
    finally:
        release.set()
        window.close()


@pytest.mark.parametrize(("presses", "plays"), [(2, False), (3, True), (4, False), (5, True)])
def test_each_press_while_the_copy_is_made_says_the_other_wish(
    monkeypatch, tmp_path, presses, plays
):
    import threading

    release = threading.Event()
    made: list = []

    def held(song):
        made.append(song)
        release.wait(10)
        return tmp_path / "copy.flac"

    window = _an_mp3_window(monkeypatch, tmp_path, held)
    try:
        bar = window.playbar
        assert _wait(lambda: made == [tmp_path / "eye.flac"])
        for _ in range(presses):
            window.activate_action("win.play", None)
        player = _FakePlayer.made[-1]
        assert bar.waiting is plays
        assert not player.is_playing and player.loaded is None  # the copy is still held
        assert bar.play.get_icon_name() == "media-playback-start-symbolic"
        release.set()
        assert _wait(lambda: bar.sound == tmp_path / "copy.flac")
        assert _wait(lambda: player.is_playing is plays)
        assert made == [tmp_path / "eye.flac"]  # on, off, on never made a second copy
        if not plays:
            assert not bar.waiting and player.loaded is None  # the copy came, nothing started
            window.activate_action("win.play", None)  # the next Play starts at once
            assert player.is_playing and player.loaded[0] == tmp_path / "copy.flac"
    finally:
        release.set()
        window.close()


def test_a_copy_that_cannot_be_made_is_the_notice_not_the_mp3_and_the_next_play_tries_again(
    monkeypatch, tmp_path
):
    attempts: list = []

    def full(song):
        attempts.append(song)
        if len(attempts) <= 2:  # when the result shows, and again at the first Play
            raise RuntimeError("cannot make a playable copy of eye.flac: No space left on device")
        return tmp_path / "copy.flac"

    window = _an_mp3_window(monkeypatch, tmp_path, full)
    try:
        notices: list = []
        window.playbar.on_error = notices.append
        assert _wait(lambda: len(attempts) == 1)
        window.activate_action("win.play", None)
        player = _FakePlayer.made[-1]
        assert _wait(lambda: bool(notices))
        assert notices == ["cannot make a playable copy of eye.flac: No space left on device"]
        assert player.loaded is None and not player.is_playing
        window.activate_action("win.play", None)  # the disk has room again
        assert _wait(lambda: player.is_playing)
        assert player.loaded[0] == tmp_path / "copy.flac" and len(attempts) == 3
    finally:
        window.close()


def test_a_song_the_players_read_is_played_from_its_own_file_at_once(monkeypatch, tmp_path):
    from stickler_app import playback

    def never(song):
        raise AssertionError("no copy for a format the players read")

    monkeypatch.setattr(playback, "sound_file", never)
    window = _playing_window(monkeypatch, tmp_path)  # eye.flac
    try:
        window.activate_action("win.play", None)
        player = _FakePlayer.made[-1]
        assert player.is_playing and player.loaded[0] == tmp_path / "eye.flac"
    finally:
        window.close()


def test_at_the_end_playback_stops_and_starts_again_from_the_top(monkeypatch, tmp_path):
    window = _playing_window(monkeypatch, tmp_path)
    try:
        window.activate_action("win.play", None)
        player = _FakePlayer.made[-1]
        player.at = 16.0
        player.on_end()
        assert window.playbar.play.get_icon_name() == "media-playback-start-symbolic"
        window.activate_action("win.play", None)
        assert player.is_playing and player.at == 0.0
    finally:
        window.close()


def test_what_to_hear_and_the_volumes_reach_the_player_and_are_remembered(monkeypatch, tmp_path):
    from stickler_app import settings

    window = _playing_window(monkeypatch, tmp_path)
    try:
        bar = window.playbar
        window.activate_action("win.play", None)
        player = _FakePlayer.made[-1]
        assert player.volumes == (0.7, 1.0)  # both; the song a little down, so clicks stand out
        bar.song_volume.set_value(0.6)
        bar.hits_volume.set_value(0.3)
        assert player.volumes == (0.6, 0.3)
        bar.hear.set_active_name("song")
        assert player.volumes == (0.6, 0.0)
        bar.hear.set_active_name("hits")
        assert player.volumes == (0.0, 0.3)
        stored = settings.load(settings.store_path())
        assert (stored.song_volume, stored.hits_volume) == (0.6, 0.3)
    finally:
        window.close()


def test_a_click_on_a_bar_jumps_there(monkeypatch, tmp_path):
    window = _playing_window(monkeypatch, tmp_path)
    try:
        window.activate_action("win.play", None)
        player = _FakePlayer.made[-1]
        box = window.sheet.pages[0].bars[3]
        window.sheet.mark_at(0, box.x + box.width / 2, box.y + box.height / 2)
        assert player.at == 4.0  # bar 3 starts at 4 s
        assert window.playbar.time.get_label() == "0:04" and window.sheet.marked == 3
    finally:
        window.close()


def test_a_narrow_window_shows_the_playback_bar_in_two_rows(monkeypatch, tmp_path):
    from gi.repository import Gtk

    window = _playing_window(monkeypatch, tmp_path)
    window.set_default_size(400, 700)
    try:
        bar = window.playbar
        assert _wait(lambda: bar.narrow)
        assert bar.get_orientation() == Gtk.Orientation.VERTICAL and not bar.bar.get_visible()
        window.set_default_size(900, 700)
        assert _wait(lambda: not bar.narrow) and bar.bar.get_visible()
    finally:
        window.close()


def test_the_keys_play_and_move_bar_by_bar(monkeypatch, tmp_path):
    window = _playing_window(monkeypatch, tmp_path)
    try:
        bar = window.playbar
        window.activate_action("win.next-bar", None)
        window.activate_action("win.next-bar", None)
        assert bar.time.get_label() == "0:04" and window.sheet.marked == 3
        window.activate_action("win.previous-bar", None)
        assert bar.time.get_label() == "0:02"
        window.activate_action("win.play", None)
        player = _FakePlayer.made[-1]
        assert player.at == 2.0  # playing starts where the keys went
        window.activate_action("win.next-bar", None)
        assert player.at == 4.0
        window.activate_action("win.to-start", None)
        assert player.at == 0.0 and player.is_playing
    finally:
        window.close()


def test_playback_stops_for_another_song_and_on_close(monkeypatch, tmp_path):
    window = _playing_window(monkeypatch, tmp_path)
    window.activate_action("win.play", None)
    player = _FakePlayer.made[-1]
    window.open_song(tmp_path / "other.flac")
    assert player.loaded is None and not player.is_playing
    assert _wait(lambda: window.pages.get_visible_child_name() == "result")
    window.activate_action("win.play", None)
    assert player.is_playing
    window.close()
    assert player.loaded is None and not player.is_playing


def test_the_corrections_panel_shows_values_and_reports_each_change():
    from stickler import api
    from stickler_gtk.ui.corrections import CorrectionsPanel

    changes = []
    panel = CorrectionsPanel(on_change=changes.append)
    panel.show_values(api.Corrections(), beats_per_bar=4, first_one=1)
    assert panel.tempo.get_active_name() == "normal" and changes == []
    assert panel.beats.get_value() == 4 and panel.first_one.get_label() == "Beat 1"
    assert panel.simplify.get_active() and panel.repeats.get_active()
    assert not panel.back.get_sensitive()
    panel.beats.set_value(3)
    assert changes[-1] == api.Corrections(beats_per_bar=3)
    panel.later.emit("clicked")
    assert changes[-1].first_downbeat == 2
    panel.tempo.set_active_name("half")
    assert changes[-1].tempo == "half"
    panel.simplify.set_active(False)
    assert changes[-1].simplify is False
    assert panel.division.get_active_name() == "0"  # as detected
    panel.division.set_active_name("3")
    assert changes[-1].divided_in == 3
    panel.division.set_active_name("0")
    assert changes[-1].divided_in is None
    panel.show_values(changes[-1], beats_per_bar=3, first_one=1)
    assert panel.back.get_sensitive()
    count = len(changes)
    panel.back.emit("clicked")
    assert changes[-1] == api.Corrections() and len(changes) == count + 1


def test_the_corrections_panel_offers_the_notation_for_every_song():
    """SPEC.md "Notation after Gould": a row beside the corrections, not one of them."""
    from stickler import api
    from stickler_gtk.ui.corrections import CorrectionsPanel

    changes, styles = [], []
    panel = CorrectionsPanel(on_change=changes.append, on_style=styles.append)
    panel.show_style("gould")
    assert panel.notation.get_selected() == 1 and styles == []
    panel.notation.set_selected(0)
    assert styles == ["compact"] and changes == []
    panel.show_values(api.Corrections(tempo="half"), beats_per_bar=4, first_one=1)
    panel.back.emit("clicked")
    assert styles == ["compact"] and panel.notation.get_selected() == 0


def test_the_notation_row_writes_the_open_song_again_and_is_remembered(monkeypatch, tmp_path):
    from stickler_app import settings

    window = _playing_window(monkeypatch, tmp_path)
    try:
        assert window.panel.notation.get_selected() == 0  # compact, the default
        runs = len(_fake_analysis.corrected)
        window.panel.notation.set_selected(1)
        assert settings.load(settings.store_path()).notation_style == "gould"
        assert _wait(lambda: len(_fake_analysis.corrected) > runs)
    finally:
        window.close()


def test_f9_opens_and_closes_the_corrections_sidebar(monkeypatch, tmp_path):
    window = _playing_window(monkeypatch, tmp_path)
    try:
        assert not window.split.get_show_sidebar() and window.corrections_button.get_visible()
        window.activate_action("win.corrections", None)
        assert window.split.get_show_sidebar() and window.corrections_button.get_active()
        assert window.panel.beats.get_value() == 4
        window.activate_action("win.corrections", None)
        assert not window.split.get_show_sidebar()
    finally:
        window.close()


def test_a_correction_applies_at_once_is_remembered_and_can_be_taken_back(monkeypatch, tmp_path):
    from stickler import api
    from stickler_app import corrections

    window = _playing_window(monkeypatch, tmp_path)
    song = tmp_path / "eye.flac"
    try:
        window.activate_action("win.play", None)
        player = _FakePlayer.made[-1]
        window.panel.tempo.set_active_name("half")
        assert _wait(lambda: "♩ = 54" in window.heading.get_subtitle())
        assert _fake_analysis.corrected[-1] == api.Corrections(tempo="half")
        assert player.is_playing and player.loaded is not None  # the music goes on
        assert window.state.corrections == api.Corrections(tempo="half")
        stored = corrections.load(corrections.store_path())
        assert stored == {song: api.Corrections(tempo="half")}
        assert window.panel.back.get_sensitive()

        window.open_song(song)  # opened again: with its corrections
        assert _wait(lambda: window.pages.get_visible_child_name() == "result")
        assert _fake_analysis.corrected[-1] == api.Corrections(tempo="half")
        assert "♩ = 54" in window.heading.get_subtitle()

        window.panel.back.emit("clicked")
        assert _wait(lambda: "♩ = 109" in window.heading.get_subtitle())
        assert corrections.load(corrections.store_path()) == {}
        assert not window.panel.back.get_sensitive()
    finally:
        window.close()


def test_quick_changes_make_one_run(monkeypatch, tmp_path):
    from stickler import api

    window = _playing_window(monkeypatch, tmp_path)
    try:
        runs = len(_fake_analysis.corrected)
        for beats in (3, 5, 6):
            window.panel.beats.set_value(beats)
        assert _wait(lambda: window.state.pending is None and len(_fake_analysis.corrected) > runs)
        assert _fake_analysis.corrected[runs:] == [api.Corrections(beats_per_bar=6)]
    finally:
        window.close()


def test_a_narrow_window_shows_the_corrections_in_a_bottom_sheet(monkeypatch, tmp_path):
    window = _playing_window(monkeypatch, tmp_path)
    try:
        window.activate_action("win.corrections", None)  # open in the wide window
        window.set_default_size(400, 700)
        assert _wait(lambda: window.corrections_narrow)
        assert window.bottom_sheet.get_open() and not window.split.get_show_sidebar()
        assert window.panel.get_parent().get_parent() is window.sheet_scroller
        window.activate_action("win.corrections", None)
        assert not window.bottom_sheet.get_open() and not window.corrections_button.get_active()
        window.corrections_button.set_active(True)
        assert window.bottom_sheet.get_open()
        window.set_default_size(1000, 700)
        assert _wait(lambda: not window.corrections_narrow)
        assert window.split.get_show_sidebar() and not window.bottom_sheet.get_open()
        assert window.panel.get_parent().get_parent() is window.sidebar_scroller
    finally:
        window.close()


def _fake_setup(monkeypatch, missing=("adtof", "beat_this"), block=None):
    """api without downloads: `missing` are not set up; setup_adapters reports its steps."""
    from stickler import api

    done = []
    monkeypatch.setattr(api, "mode_ready", lambda *a, **kw: [m for m in missing if m not in done])

    def setup_adapters(adapter, device="cpu", adapters_root=None, *, progress, cancel):
        ids = [f"environment:{adapter}"] + (["weights:beat_this"] if adapter == "beat_this" else [])
        for i, step_id in enumerate(ids, 1):
            progress(api.Step(step_id, i, len(ids), "started", False, None))
            if block is not None:
                while not cancel.is_set():
                    block.wait(0.01)
                raise api.Cancelled()
            progress(api.Step(step_id, i, len(ids), "done", False, None))
        done.append(adapter)
        return [adapter]

    monkeypatch.setattr(api, "setup_adapters", setup_adapters)
    return done


def test_the_first_start_asks_then_downloads_then_shows_the_empty_window(monkeypatch):
    from stickler_app import settings, setup
    from stickler_gtk.ui.window import Window

    done = _fake_setup(monkeypatch)
    window = Window()
    try:
        assert _wait(lambda: window.pages.get_visible_child_name() == "consent")
        labels = _labels(window.pages.get_child_by_name("consent"))
        size = setup.total_size(["adtof", "beat_this"])  # "1.8 GB", "1,8 GB" by the locale
        assert f"Download {size}" in labels and "Not Now" in labels
        window.activate_action("win.setup-download", None)
        assert _wait(lambda: window.pages.get_visible_child_name() == "empty")
        assert done == ["adtof", "beat_this"]
        assert settings.load(settings.store_path()).setup_agreed
    finally:
        window.close()


def test_not_now_shows_the_empty_window(monkeypatch):
    from stickler_gtk.ui.window import Window

    _fake_setup(monkeypatch)
    window = Window()
    try:
        assert _wait(lambda: window.pages.get_visible_child_name() == "consent")
        window.activate_action("win.setup-later", None)
        assert window.pages.get_visible_child_name() == "empty"
    finally:
        window.close()


def test_an_agreed_setup_goes_on_by_itself_and_can_be_cancelled(monkeypatch):
    import threading

    from stickler_app import settings
    from stickler_gtk.ui.window import Window

    settings.update(settings.store_path(), setup_agreed=True)
    _fake_setup(monkeypatch, block=threading.Event())
    window = Window()
    try:
        assert _wait(lambda: window.pages.get_visible_child_name() == "analysing")
        assert window.analysing.get_title() == "Downloading the Models"
        assert _wait(lambda: window.state.steps[0].state == "running")
        window.activate_action("win.cancel", None)
        assert window.pages.get_visible_child_name() == "empty"
    finally:
        window.close()


def test_a_running_step_that_knows_how_far_it_is_shows_a_bar_that_moves_in_place():
    from stickler import api
    from stickler_app import session
    from stickler_gtk.ui.window import Window

    window = Window()
    try:
        state = session.open_song(pathlib.Path("song.flac"), session.Empty())
        started = api.Step("transcribe", 1, 3, "started", False, None)
        window.show(session.on_step(state, state.job, started))
        row = window.steps.get_row_at_index(0)
        assert not hasattr(row, "bar")  # it does not know yet: only the spinner
        shared = session.on_step(window.state, state.job, dataclasses.replace(started, share=0.25))
        window.show(shared)
        row = window.steps.get_row_at_index(0)  # the bar needs a row of its own
        assert row.bar.get_fraction() == 0.25
        window.show(
            session.on_step(window.state, state.job, dataclasses.replace(started, share=0.5))
        )
        assert window.steps.get_row_at_index(0) is row  # the same row: its spinner runs on
        assert row.bar.get_fraction() == 0.5
        done = dataclasses.replace(started, state="done")
        window.show(session.on_step(window.state, state.job, done))
        assert not hasattr(window.steps.get_row_at_index(0), "bar")
    finally:
        window.close()


def test_progress_updates_keep_the_running_steps_row_so_its_spinner_runs_on():
    """The owner saw the spinner stutter during the download: every report rebuilt the list."""
    from stickler import api
    from stickler_app import session
    from stickler_gtk.ui.window import Window

    window = Window()
    try:
        state = session.start_setup(("environment:adtof", "weights:beat_this"), None, ("adtof",))
        step = api.Step("environment:adtof", 1, 2, "started", False, None)
        window.show(session.on_setup_step(state, state.job, step))
        row = window.steps.get_row_at_index(0)
        window.show(session.setup_grew(window.state, state.job, 650_000_000))
        assert window.steps.get_row_at_index(0) is row  # the same row, its spinner untouched
        assert "650 MB" in row.get_subtitle()
        done = api.Step("environment:adtof", 1, 2, "done", False, None)
        window.show(session.on_setup_step(window.state, state.job, done))
        assert window.steps.get_row_at_index(0) is not row  # done: a check mark instead
        assert window.steps.get_row_at_index(1) is not None
    finally:
        window.close()


def _menu_actions(button):
    model = button.get_popover().get_menu_model()
    found = []
    for i in range(model.get_n_items()):
        section = model.get_item_link(i, "section")
        if section is not None:
            for k in range(section.get_n_items()):
                found.append(section.get_item_attribute_value(k, "action", None))
    return [a.get_string() for a in found if a is not None]


def test_the_remove_entry_shows_only_in_the_installed_app():
    from gi.repository import Gtk

    from stickler_gtk.ui import menu

    assert "win.remove-models" in _menu_actions(menu.main_menu(Gtk.Label(), removable=True))
    assert "win.remove-models" not in _menu_actions(menu.main_menu(Gtk.Label(), removable=False))


def test_the_backup_entries_show_only_in_the_installed_app():
    """SPEC.md "Release 10 (proposed): keep and remove", scope A1."""
    from gi.repository import Gtk

    from stickler_gtk.ui import menu

    installed = _menu_actions(menu.main_menu(Gtk.Label(), removable=True))
    assert {"win.back-up", "win.restore"} <= set(installed)
    checkout = _menu_actions(menu.main_menu(Gtk.Label(), removable=False))
    assert not {"win.back-up", "win.restore"} & set(checkout)


def test_a_restore_brings_back_the_recent_songs_and_waits_while_work_runs(monkeypatch, tmp_path):
    from pathlib import Path

    from stickler_app import backup, recent, session
    from stickler_gtk.ui.window import Window

    monkeypatch.setenv("APPIMAGE", "/x/Stickler.AppImage")
    monkeypatch.setenv("SHARUN_DIR", str(tmp_path / "mount"))
    recent.save(recent.store_path(), [recent.opened_now(Path("/m/a.flac"), "A", "", "abc")])
    made = tmp_path / "b.zip"
    backup.write(made)
    recent.store_path().unlink()
    window = Window()
    try:
        window.show(session.start_setup(("environment:adtof",), None, ("adtof",)))
        assert not window.actions["restore"].get_enabled()  # not while downloading
        window.show(session.Empty())
        assert window.actions["restore"].get_enabled()
        window.restore_now(made)
        assert _wait(lambda: [r.path for r in window.recent] == [Path("/m/a.flac")])
    finally:
        window.close()


def test_an_appimage_uninstalls_itself_its_entries_and_its_models(monkeypatch, tmp_path):
    """SPEC.md "Release 10 (proposed): keep and remove", scope B2: the AppImage to the Bin
    (the tests' private XDG data folder holds the Bin), its menu entry and its folders gone,
    the settings kept (the box not ticked)."""
    import hashlib
    import os
    from pathlib import Path

    from gi.repository import Gtk

    from stickler_app import paths, settings, uninstall
    from stickler_gtk.ui import menu
    from stickler_gtk.ui.window import Window

    assert "win.uninstall" in _menu_actions(menu.main_menu(Gtk.Label(), removable=True))
    home = Path(os.environ["XDG_DATA_HOME"]).parent
    image = home / "AppImages" / "Stickler.AppImage"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"\x7fELF" + b"\x00" * 4 + b"AI\x02")  # an AppImage's head
    monkeypatch.setenv("APPIMAGE", str(image))
    monkeypatch.setenv("SHARUN_DIR", str(tmp_path / "mount"))
    md5 = hashlib.md5(f"file://{image}".encode()).hexdigest()
    entry = Path(os.environ["XDG_DATA_HOME"]) / "applications" / f"appimagekit_{md5}-S.desktop"
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_text(
        f"[Desktop Entry]\nExec={image}\nX-AppImage-Identifier={md5}\n", encoding="utf-8"
    )
    weights = paths.adapters_root() / "beats" / "beat_this" / "weights"
    weights.mkdir(parents=True)
    (weights / "m.ckpt").write_bytes(b"x")
    settings.update(settings.store_path(), zoom=1.25)
    window = Window()
    try:
        assert window.actions["uninstall"].get_enabled()
        window.uninstall_now(uninstall.plan(keep_settings=True))
        assert _wait(lambda: not image.exists())
        assert not entry.exists() and not weights.exists()
        assert settings.load(settings.store_path()).zoom == 1.25
    finally:
        window.close()


def test_a_package_keeps_its_folders_until_packagekit_removed_it(monkeypatch, tmp_path):
    """SPEC.md "Release 10", scope B2 (review of 2026-11-22): a cancelled password prompt
    removes nothing and the app goes on; a removed package takes Stickler's folders with it."""
    from stickler_app import paths, uninstall
    from stickler_gtk.ui import packagekit
    from stickler_gtk.ui.window import Window

    monkeypatch.setenv("STICKLER_PACKAGED", "system")
    weights = paths.adapters_root() / "beats" / "beat_this" / "weights"
    weights.mkdir(parents=True)
    (weights / "m.ckpt").write_bytes(b"x")
    answers = ["Not authorized"]
    monkeypatch.setattr(packagekit, "remove", lambda name, done: done(answers.pop(0)))
    window = Window()
    try:
        window.uninstall_now(uninstall.plan(keep_settings=True))
        assert weights.exists() and window.controller.can_remove_models  # nothing removed
        answers.append(None)
        window.uninstall_now(uninstall.plan(keep_settings=True))
        assert _wait(lambda: not weights.exists())
    finally:
        window.close()


def test_the_flatpaks_question_has_no_box_and_the_others_have_one(monkeypatch, tmp_path):
    """Owner, 2026-11-22: in the Flatpak the Software app asks whether the data goes."""
    from stickler_app import uninstall
    from stickler_gtk.ui.window import Window

    window = Window()
    try:
        monkeypatch.setenv("FLATPAK_ID", "ng.tshia.Stickler")
        flatpak = uninstall.plan(keep_settings=True)
        question = window.uninstall_question(flatpak, uninstall.plan(keep_settings=False))
        assert question.get_extra_child() is None and "Software app" in question.get_body()
        monkeypatch.delenv("FLATPAK_ID")
        monkeypatch.setenv("STICKLER_PACKAGED", "system")
        system = uninstall.plan(keep_settings=True)
        question = window.uninstall_question(system, uninstall.plan(keep_settings=False))
        assert question.get_extra_child() is not None
    finally:
        window.close()


def test_removing_the_models_frees_them_and_asks_again_before_the_next_download(
    monkeypatch, tmp_path
):
    import os
    from pathlib import Path

    from stickler_app import paths, recent, session, settings
    from stickler_gtk.ui.window import Window

    monkeypatch.setenv("APPIMAGE", "/x/Stickler.AppImage")
    monkeypatch.setenv("SHARUN_DIR", str(tmp_path / "mount"))
    weights = paths.adapters_root() / "beats" / "beat_this" / "weights"
    weights.mkdir(parents=True)
    (weights / "final0.ckpt").write_bytes(b"x" * 2048)
    settings.update(settings.store_path(), setup_agreed=True, zoom=1.25)
    recent.save(recent.store_path(), [recent.opened_now(Path("/m/a.flac"), "A", "")])
    window = Window()
    try:
        assert window.actions["remove-models"].get_enabled()
        window.show(session.start_setup(("environment:adtof",), None, ("adtof",)))
        assert not window.actions["remove-models"].get_enabled()  # not while downloading
        window.show(session.Empty())
        window.remove_models_now(everything=False)
        assert _wait(lambda: not paths.adapters_root().exists())
        # the worker removes the folders first, then withdraws the consent
        assert _wait(lambda: not settings.load(settings.store_path()).setup_agreed)
        stored = settings.load(settings.store_path())
        assert (stored.setup_agreed, stored.zoom) == (False, 1.25)  # asks again, keeps the rest
        assert recent.load(recent.store_path()) and window.pages.get_visible_child_name() == "empty"
        window.remove_models_now(everything=True)
        assert _wait(lambda: not settings.store_path().exists())
        # the folders go one after the other; the list follows on the main loop once all are gone
        assert _wait(lambda: window.recent == [])
        assert not os.path.exists(recent.store_path()) and window.recent == []
    finally:
        window.close()


def test_removing_the_models_while_a_song_runs_says_why_nothing_happens(monkeypatch, tmp_path):
    """The menu item greys out while something runs, but the alert may already be open when a
    download starts (owner, 2026-11-18: a notice instead of nothing)."""
    from stickler import api
    from stickler_app import paths
    from stickler_gtk.ui.window import Window

    def slow(song, out, *, cancel, **kw):
        cancel.wait(10)
        raise api.Cancelled("cancelled")

    monkeypatch.setenv("APPIMAGE", "/x/Stickler.AppImage")
    monkeypatch.setenv("SHARUN_DIR", str(tmp_path / "mount"))
    weights = paths.adapters_root() / "beats" / "beat_this" / "weights"
    weights.mkdir(parents=True)
    monkeypatch.setattr(api, "song_info", lambda p: api.SongInfo("x", "", 1.0))
    monkeypatch.setattr(api, "notate", slow)
    window = Window()
    shown = []
    monkeypatch.setattr(window, "toast", shown.append)
    try:
        window.open_song(tmp_path / "x.flac")
        window.remove_models_now(everything=False)
        assert shown == ["The models can be removed once the current work is done"]
        assert weights.exists() and window.pages.get_visible_child_name() == "analysing"
    finally:
        window.close()


def test_after_removing_the_models_a_song_asks_for_them_instead_of_failing(monkeypatch, tmp_path):
    """The shipped model sources went with the models, so the next song failed with "unknown
    transcriber 'adtof'" until a restart (owner, 2026-11-15)."""
    from stickler_app import paths, session
    from stickler_gtk.ui.window import Window

    monkeypatch.setenv("APPIMAGE", "/x/Stickler.AppImage")
    monkeypatch.setenv("SHARUN_DIR", str(tmp_path / "mount"))
    shipped = tmp_path / "mount" / "share" / "stickler" / "adapters"
    (shipped / "transcribers" / "adtof").mkdir(parents=True)
    (shipped / "transcribers" / "adtof" / "run.py").write_text("print('adtof')\n", encoding="utf-8")
    monkeypatch.setenv("STICKLER_ADAPTER_SOURCES", str(shipped))
    source = paths.adapters_root() / "transcribers" / "adtof" / "run.py"
    window = Window()
    try:
        assert _wait(source.is_file)  # copied at start
        window.show(session.Empty())
        window.remove_models_now(everything=False)
        assert _wait(lambda: not window._removing)
        assert source.is_file()  # copied again: the next song finds its models missing
        window.remove_models_now(everything=True)
        assert _wait(lambda: not window._removing)
        assert source.is_file()
    finally:
        window.close()


def test_the_switch_without_the_instrument_swaps_the_songs_sound(monkeypatch, tmp_path):
    """Design boards 20 and 21: nothing to ask when the file is at hand; the file is played from
    where the song was, and off again plays the song."""
    from stickler_app import controller

    window = _playing_window(monkeypatch, tmp_path)
    try:
        bar, asked = window.playbar, []
        assert bar.without.get_sensitive() and not bar.without.get_active()
        assert bar.without_content.get_label() == "Without Drums"
        assert bar.without.get_tooltip_text() == "Play the song without its drums"
        bar.set_compact(True)  # below 760 sp: the icon alone, still named
        assert bar.without_content.get_label() == ""
        bar.set_compact(False)
        monkeypatch.setattr(
            window.controller, "without_cost", lambda **kw: controller.TrackCost(0, "", False)
        )
        monkeypatch.setattr(window.controller, "play_without", lambda: asked.append(1) or True)
        window.activate_action("win.play", None)
        player = _FakePlayer.made[-1]
        player.at = 7.0
        bar.without.set_active(True)
        assert asked == [1] and window._without_pending
        made = tmp_path / "without.wav"
        window._on_event(controller.WithoutReady(tmp_path / "eye.flac", "drums", made))
        assert player.loaded[0] == made and player.at == 7.0 and player.is_playing
        assert bar.without.get_active()
        bar.without.set_active(False)
        assert player.loaded[0] == tmp_path / "eye.flac" and player.at == 7.0
        bar.hear.set_active_name("hits")
        assert not bar.without.get_sensitive()
        bar.hear.set_active_name("song")
        assert bar.without.get_sensitive()
    finally:
        window.close()


def test_the_switch_goes_off_when_the_file_is_refused_or_arrives_too_late(monkeypatch, tmp_path):
    from stickler_app import controller

    window = _playing_window(monkeypatch, tmp_path)
    try:
        bar = window.playbar
        monkeypatch.setattr(
            window.controller, "without_cost", lambda **kw: controller.TrackCost(0, "", False)
        )
        monkeypatch.setattr(window.controller, "play_without", lambda: False)
        bar.without.set_active(True)
        assert not bar.without.get_active()  # refused: it stays off
        monkeypatch.setattr(window.controller, "play_without", lambda: True)
        bar.without.set_active(True)
        bar.without.set_active(False)  # turned off while the file is made
        window._on_event(controller.WithoutReady(tmp_path / "eye.flac", "drums", tmp_path / "w"))
        assert bar.source is None
    finally:
        window.close()


def test_the_switch_asks_before_the_separation_and_names_the_piano(monkeypatch, tmp_path):
    from stickler_app import controller

    window = _playing_window(monkeypatch, tmp_path)
    try:
        monkeypatch.setattr(
            window.controller, "without_cost", lambda **kw: controller.TrackCost(8, "8 min.", True)
        )
        started = []
        monkeypatch.setattr(window.controller, "play_without", lambda: started.append(1) or True)
        window.playbar.without.set_active(True)
        assert started == []  # asked first (board 21); answered below
        window._start_without(window.state)
        assert started == [1]
        window.playbar.set_side(None, instrument="piano")
        assert window.playbar.without_content.get_label() == "Without Piano"
    finally:
        window.close()


def _marked(notation):
    return dataclasses.replace(notation, marked=notation.musicxml.read_text(encoding="utf-8"))


def test_the_playbar_is_gone_where_the_pianos_analysis_failed(monkeypatch, tmp_path):
    from stickler_app import session

    window = _result_window(monkeypatch, tmp_path)
    try:
        drums = window.state
        waiting = session.write_piano(drums, "")
        window.show(waiting)
        assert window.song_bar.get_parent() is window.pages_and_bar  # the song plays meanwhile
        assert window.playbar.instrument == "piano"
        failed = session.Failed(
            drums.song,
            "analysis",
            "The Analysis Failed",
            "",
            "pipeline: unknown separator 'roformer_piano'",
            drums,
            instrument="piano",
        )
        window.show(failed)
        assert window.pages.get_visible_child_name() == "error"
        assert window.song_bar.get_parent() is window.result_page  # not under the error page
        assert not window.actions["play"].get_enabled()
        assert not window.playbar.player.playing()
    finally:
        window.close()


def test_the_export_menu_and_the_corrections_have_the_new_entries(monkeypatch, tmp_path):
    from stickler_app import settings

    window = _result_window(monkeypatch, tmp_path)
    try:
        labels = _labels(window.export_wide.get_popover())
        assert labels.index("Song without Drums…") == labels.index("Drum Track…") + 2
        panel = window.panel
        assert panel.uncertain.get_title() == "Uncertain Notes"
        assert panel.uncertain.get_subtitle() == "Paler on the screen, not in the PDF"
        assert panel.uncertain.get_active() and panel.uncertain.get_visible()
        # a song with no certainties (analysed before release 18): greyed out, keeps its state
        assert not panel.uncertain.get_sensitive()
        window.show(dataclasses.replace(window.state, notation=_marked(window.state.notation)))
        assert panel.uncertain.get_sensitive()
        window.show(window.state)
        panel.uncertain.set_active(False)
        assert not settings.load(settings.store_path()).uncertain_notes
        assert not window.sheet.uncertain or window.state.notation.marked is None
        panel.show_instrument("piano")
        assert not panel.uncertain.get_visible()
    finally:
        window.close()


@pytest.mark.parametrize("dark", [False, True])
def test_a_page_taller_than_cairos_surface_limit_draws_in_tiles(monkeypatch, dark):
    """A song's page is one long page (a narrow window, the piano's two staves, a pixel density
    of 2 made one over 32767 device pixels, which cairo's image surfaces cannot be): drawn in
    strips, only those a clip touches, so no error and no page-sized picture."""
    import cairo
    from gi.repository import Adw

    from stickler_app import engraving, pagetiles
    from stickler_gtk.ui.sheet import PageView

    height = 40000  # twice that is over 32767
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="300" height="{height}" '
        f'viewBox="0 0 300 {height}"><rect x="10" y="39990" width="50" height="5" fill="black"/>'
        '<rect x="10" y="5" width="50" height="5" fill="black"/></svg>'
    )
    page = engraving.Page(svg, 300, height, 1, {})
    monkeypatch.setattr(Adw.StyleManager.get_default().__class__, "get_dark", lambda _s: dark)
    view = PageView(page, lambda *_a: None)
    monkeypatch.setattr(view, "get_scale_factor", lambda: 2)
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 300, 200)
    cr = cairo.Context(surface)
    cr.rectangle(0, 0, 300, 200)
    cr.clip()  # the top of the page is what shows
    view._draw(view, cr, 300, height)
    assert set(view._tiles) == {0}  # only the strip the clip touches was made
    assert all(t.get_height() <= pagetiles.TILE for t in view._tiles.values())
    ink = surface.get_data()[(7 * 300 + 30) * 4 + 1]  # the rect at y 5..10
    assert (ink > 128) if dark else (ink < 128)
    cr = cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 300, 100))
    cr.translate(0, -39950)
    cr.rectangle(0, 39950, 300, 100)
    cr.clip()
    view._draw(view, cr, 300, height)  # the bottom of the same page, no error either
    assert max(view._tiles) > 0
    view.restyle()
    assert view._tiles == {}
