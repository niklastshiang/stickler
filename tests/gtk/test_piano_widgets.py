"""The piano in the GTK window (SPEC.md, module `piano-app`; design screens 14 to 19): the
switch, its pages with the playback bar below them, the drums meanwhile, the exports."""

import time

import pytest
from test_widgets import _FakePlayer, _labels, _wait

pytestmark = pytest.mark.gtk

MODELS = ("roformer_piano", "transkun")


@pytest.fixture
def made(monkeypatch, tmp_path):
    """Opens a song in a window with a fake core and player; closes the window."""
    from fakes import FakePiano, FakeSetup

    from stickler_gtk.ui import playbar
    from stickler_gtk.ui.window import Window

    _FakePlayer.made = []
    monkeypatch.setattr(playbar, "Player", _FakePlayer)
    windows = []

    def open_song(missing=(), hold=False, empty=None):
        models = FakeSetup(monkeypatch, missing=missing)
        monkeypatch.setattr("stickler.api.mode_ready", lambda *a, **kw: [])
        fake = FakePiano(monkeypatch, hold=hold, setup=models)
        fake.empty = empty
        window = Window()
        windows.append(window)
        song = tmp_path / "eye.flac"
        song.write_bytes(b"a song")
        window.open_song(song)
        assert _wait(lambda: _page(window) == "result")
        return window, fake

    yield open_song
    for window in windows:
        window.close()


def _page(window) -> str:
    return window.pages.get_visible_child_name()


def _side(window) -> str:
    """What the switch shows; the menu and both switches agree."""
    sides = {s.group.get_active_name() for s in window.switches}
    sides.add(window.instrument.get_state().get_string())
    (side,) = sides
    return side


def _settled(window, frames=3) -> bool:
    """Waits for the first frames of a presented window. A `set_default_size` while GTK is still
    in the first resize cycle of the new surface is lost (measured: about every third run of the
    narrow test, even 2 s later; the very same call with another value then worked), and an idle
    window draws no frames, so the clock is kept running while waiting."""
    clock = window.get_surface().get_frame_clock()
    clock.begin_updating()
    try:
        first = clock.get_frame_counter()
        return _wait(lambda: clock.get_frame_counter() >= first + frames)
    finally:
        clock.end_updating()


def _piano_shown(window) -> bool:
    return _page(window) == "result" and _side(window) == "piano"


def test_the_switch_shows_with_a_result_and_writes_the_piano(made):
    from gi.repository import GLib

    from stickler_gtk.ui.window import Window

    empty = Window()
    assert not any(s.get_visible() for s in empty.switches)
    assert not empty.instrument.get_enabled()
    empty.close()
    window, fake = made()
    assert all(s.get_visible() for s in window.switches) and _side(window) == "drums"
    window.switches[0].group.set_active_name("piano")  # a click
    assert _wait(lambda: _piano_shown(window))
    assert len(fake.piano_runs) == 1
    assert window.heading.get_title() == "Eye of the Tiger"
    window.activate_action("win.instrument", GLib.Variant("s", "drums"))  # Ctrl+1
    assert _side(window) == "drums" and _page(window) == "result"
    assert len(fake.runs) == 1


def test_the_consent_stands_under_the_songs_header_with_its_playback(made):
    window, _fake = made(missing=MODELS)
    window.activate_action("win.play", None)
    player = _FakePlayer.made[-1]
    player.at = 5.0
    window.show_instrument("piano")
    assert _wait(lambda: _page(window) == "consent")
    labels = _labels(window.consent)
    assert "The Piano Needs Two More Models" in labels and "Welcome to Stickler" not in labels
    assert "BS-RoFormer · separates the piano from the song" in labels
    assert labels.count("Licence unknown") == 2
    assert {"2 GB", "1 GB", "about 3 GB", "Download 3 GB", "Not Now"} <= set(labels)
    assert "Check for updates at every start" not in labels
    assert window.heading.get_title() == "Eye of the Tiger" and _side(window) == "piano"
    # the song goes on where it was, alone
    bar = window.playbar
    assert window.song_bar.get_parent() is window.pages_and_bar
    assert player.is_playing and player.at == 5.0 and player.loaded[1] is None
    assert bar.hear.get_active_name() == "song" and bar.bar.get_label() == ""
    assert not bar.hear.get_toggle_by_name("hits").get_enabled()
    window.activate_action("win.setup-later", None)
    assert _page(window) == "result" and _side(window) == "drums"
    assert window.song_bar.get_parent() is window.result_page
    assert player.is_playing and player.at == 5.0
    assert bar.hear.get_active_name() == "both" and bar.bar.get_label() == "Bar 3 of 8"


def test_the_download_is_followed_by_the_analysis_and_the_sheet(made):
    window, _fake = made(missing=MODELS)
    window.show_instrument("piano")
    assert _wait(lambda: _page(window) == "consent")
    window.activate_action("win.setup-download", None)
    assert _wait(lambda: _piano_shown(window))


def test_the_drums_meanwhile_and_the_notice_that_the_piano_is_ready(made, monkeypatch):
    from gi.repository import Adw

    window, fake = made(hold=True)
    toasts = []
    monkeypatch.setattr(window.toasts, "add_toast", toasts.append)
    window.show_instrument("piano")
    assert _wait(lambda: _page(window) == "analysing")
    assert window.analysing.get_title() == "Writing the Piano Part"
    assert window.analysing.get_description().startswith("You can go on with the drums.")
    rows = [row.get_title() for _step, row in window._step_rows]
    assert rows[:2] == ["Separate the piano", "Detect the notes"]
    assert all(s.writing.get_visible() for s in window.switches)
    window.show_instrument("drums")
    assert _page(window) == "result" and all(s.writing.get_visible() for s in window.switches)
    assert window.actions["export-pdf"].get_enabled()
    assert not window.actions["export-drums"].get_enabled()
    fake.release.set()
    assert _wait(lambda: toasts)
    assert isinstance(toasts[0], Adw.Toast)
    assert (toasts[0].get_title(), toasts[0].get_button_label()) == (
        "The piano part is ready",
        "Show",
    )
    assert not any(s.writing.get_visible() for s in window.switches)
    assert window.actions["export-drums"].get_enabled() and _side(window) == "drums"
    toasts[0].emit("button-clicked")
    assert _piano_shown(window)
    assert window._side_toast is toasts[0]
    window.controller.close()  # the next song's piano is not what its button is about
    assert _wait(lambda: window._side_toast is None)


def test_switching_sides_keeps_the_song_playing_with_the_other_notes(made):
    from stickler_app import paths

    window, _fake = made()
    window.activate_action("win.play", None)
    player = _FakePlayer.made[-1]
    player.at = 7.0
    song = window.state.song
    window.show_instrument("piano")
    assert _wait(lambda: _piano_shown(window))
    assert player.is_playing and player.at == 7.0
    assert player.loaded == (song, paths.hits_path(song, instrument="piano"))
    bar = window.playbar
    assert bar.hear.get_toggle_by_name("hits").get_label() == "Notes"
    assert bar.hits_name.get_label() == "Detected notes" and bar.about_notes.get_visible()
    bar.hear.set_active_name("hits")
    window.show_instrument("drums")
    assert player.loaded == (song, paths.hits_path(song)) and player.is_playing
    assert bar.hear.get_toggle_by_name("hits").get_label() == "Hits"
    assert bar.hear.get_active_name() == "hits" and not bar.about_notes.get_visible()


def test_the_piano_has_no_notation_style_and_its_own_track(made, monkeypatch, tmp_path):
    from stickler import api

    window, _fake = made()
    stem = tmp_path / "piano.wav"
    stem.write_bytes(b"the piano")
    monkeypatch.setattr(api, "piano_stem", lambda song, **kw: stem)
    asked = []
    monkeypatch.setattr(window, "_save_dialog", lambda name, then: asked.append((name, then)))

    def tracks():
        return {name for name, button in window.track_buttons if button.get_visible()}

    assert window.panel.notation.get_visible() and tracks() == {"drums"}
    window.show_instrument("piano")
    assert _wait(lambda: _piano_shown(window))
    assert not window.panel.notation.get_visible() and tracks() == {"piano"}
    for action in ("export-pdf", "export-musicxml", "export-piano"):
        window.activate_action(f"win.{action}", None)
    names = [name for name, _then in asked]
    assert names == ["eye (piano).pdf", "eye (piano).musicxml", "eye (piano).flac"]
    asked[2][1](tmp_path / "saved.wav")
    assert _wait(lambda: (tmp_path / "saved.wav").exists())


def test_a_track_is_not_saved_when_the_side_changed_while_the_chooser_was_open(
    made, monkeypatch, tmp_path
):
    from stickler import api

    window, _fake = made()
    stem = tmp_path / "piano.wav"
    stem.write_bytes(b"the piano")
    monkeypatch.setattr(api, "piano_stem", lambda song, **kw: stem)
    asked = []
    monkeypatch.setattr(window, "_save_dialog", lambda name, then: asked.append((name, then)))
    window.show_instrument("piano")
    assert _wait(lambda: _piano_shown(window))
    window.activate_action("win.export-piano", None)
    assert [name for name, _then in asked] == ["eye (piano).flac"]
    window.show_instrument("drums")  # the chooser stays open meanwhile
    assert _wait(lambda: not _piano_shown(window))
    asked[0][1](tmp_path / "late.wav")
    time.sleep(0.3)
    assert not (tmp_path / "late.wav").exists()


def test_a_sheet_is_not_saved_when_the_side_changed_while_the_chooser_was_open(made, tmp_path):
    window, _fake = made()
    asked = []
    window._save_dialog = lambda name, then: asked.append((name, then))
    window.activate_action("win.export-musicxml", None)
    window.activate_action("win.export-pdf", None)
    assert [name for name, _then in asked] == ["eye.musicxml", "eye.pdf"]
    window.show_instrument("piano")  # the choosers stay open meanwhile
    assert _wait(lambda: _piano_shown(window))
    for (_name, then), ending in zip(asked, ("musicxml", "pdf"), strict=True):
        then(tmp_path / f"late.{ending}")
    time.sleep(0.3)
    assert not list(tmp_path.glob("late.*"))
    window.activate_action("win.export-musicxml", None)  # the same, asked again, is saved
    asked[-1][1](tmp_path / "now.musicxml")
    assert _wait(lambda: (tmp_path / "now.musicxml").exists())


def test_no_drums_found_offers_the_piano_and_no_piano_found_says_so(made):
    window, fake = made(empty="no_drums")
    fake.no_piano = "no_piano"
    assert window.empty_sheet.get_title() == "No Drums Found" and window.write_piano.get_visible()
    window.write_piano.emit("clicked")
    assert _wait(lambda: _piano_shown(window))
    assert window.empty_sheet.get_title() == "No Piano Found"
    assert not window.write_piano.get_visible()
    assert window.playbar.hear.get_active_name() == "song"
    assert window.actions["play"].get_enabled() and not window.actions["next-bar"].get_enabled()
    window.show_instrument("drums")
    assert window.empty_sheet.get_title() == "No Drums Found"
    assert not window.write_piano.get_visible()  # tried already


def test_a_failed_piano_can_be_tried_again_or_left(made):
    window, fake = made()
    fake.piano_error = RuntimeError("out of memory")
    window.show_instrument("piano")
    assert _wait(lambda: _page(window) == "error")
    assert window.heading.get_subtitle() == "Survivor · ♩ = 109 · 4/4"
    assert window.song_bar.get_parent() is window.result_page  # no playback under a failure
    window.show_instrument("drums")
    assert _page(window) == "result" and _side(window) == "drums"
    window.show_instrument("piano")
    fake.piano_error = None
    window.activate_action("win.retry", None)
    assert _wait(lambda: _piano_shown(window))


def test_a_narrow_window_has_the_switch_in_a_bar_of_its_own(made):
    window, _fake = made()
    window.present()
    assert _wait(lambda: window.switch_wide.get_mapped() and not window.switch_narrow.get_mapped())
    assert _settled(window)
    window.set_default_size(400, 700)
    assert _wait(lambda: window.switch_narrow.get_mapped())
    assert not window.switch_wide.get_visible()
    (shown,) = [s for s in window.switches if s.get_mapped()]
    assert _wait(lambda: shown.group.get_width() > 350)  # over the whole width
    shown.group.set_active_name("piano")
    assert _wait(lambda: _piano_shown(window))


@pytest.mark.parametrize("language", ["en", "de", "es", "fr"])
def test_the_header_fits_with_the_switch_in_every_language(monkeypatch, made, language):
    """With labelled buttons where `ICONS` ends, with icons where `NARROW` ends, and in the
    narrowest window with the switch below it; the song's title gives way."""
    from gi.repository import Gtk

    from stickler_app import i18n
    from stickler_gtk.ui.window import ICONS, MINIMUM_SIZE, NARROW

    def needed(window) -> int:
        return window.get_content().measure(Gtk.Orientation.HORIZONTAL, -1)[0]

    monkeypatch.setenv("LANGUAGE", language)
    i18n.setup()
    try:
        window, _fake = made()
        widths = [needed(window)]
        for wide_one, narrow_one in (  # as the breakpoints do
            (window.open_wide, window.open_narrow),
            (window.export_wide, window.export_narrow),
        ):
            wide_one.set_visible(False)
            narrow_one.set_visible(True)
        window.playbar.set_compact(True)  # as the breakpoint does where the header turns to icons
        widths.append(needed(window))
        window.switch_wide.set_visible(False)
        window.switch_narrow.set_visible(True)
        window._set_narrow(True)
        widths.append(needed(window))
    finally:
        monkeypatch.setenv("LANGUAGE", "en")
        i18n.setup()
    ends = [int(b.removeprefix("max-width: ").removesuffix("sp")) for b in (ICONS, NARROW)]
    limits = [*ends, MINIMUM_SIZE[0]]
    assert all(w <= limit for w, limit in zip(widths, limits, strict=True)), (widths, limits)


def test_a_window_of_middle_width_has_icons_beside_the_switch(made):
    window, _fake = made()
    window.set_default_size(640, 700)
    window.present()
    assert _wait(lambda: window.open_narrow.get_mapped())
    assert window.switch_wide.get_mapped() and not window.switch_narrow.get_mapped()
    assert not window.corrections_narrow


@pytest.mark.parametrize("language", ["en", "de", "es", "fr"])
@pytest.mark.parametrize("width", [904, 800, 700, 600])
def test_the_playbar_with_its_toggle_fits_beside_the_open_corrections(
    monkeypatch, made, language, width
):
    """Release 18 put "Without Piano" into the playback bar; with the corrections open beside
    the sheet the window asked for 988 px where 904 were there (GTK's AdwToolbarView warning).
    Where the window is smaller than the bar and the sidebar together, the bar takes its two
    rows and the toggle its icon."""
    from gi.repository import Gtk

    from stickler_app import i18n

    monkeypatch.setenv("LANGUAGE", language)
    i18n.setup()
    try:
        window, _fake = made()
        window.switches[0].group.set_active_name("piano")
        assert _wait(lambda: _piano_shown(window))
        window.set_default_size(width, 700)
        window.present()
        assert _wait(lambda: window.get_width() == width)
        window.set_corrections_open(True)
        assert _wait(lambda: window.playbar.narrow)
        needed = window.get_content().measure(Gtk.Orientation.HORIZONTAL, -1)[0]
    finally:
        monkeypatch.setenv("LANGUAGE", "en")
        i18n.setup()
    assert window.playbar.without_content.get_label() == ""
    # 340 px of corrections and the two-row bar fit from the width where the sidebar fits at all
    assert needed <= max(width, 700), (needed, width)


def test_a_roomy_window_keeps_the_playbar_in_one_row_with_the_toggle_named(made):
    window, _fake = made()
    window.switches[0].group.set_active_name("piano")
    assert _wait(lambda: _piano_shown(window))
    window.set_default_size(1200, 700)
    window.present()
    assert _wait(lambda: window.get_width() == 1200)
    window.set_corrections_open(True)
    assert not window.playbar.narrow
    assert window.playbar.without_content.get_label() == "Without Piano"
