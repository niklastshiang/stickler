"""The playback bar under the sheet (SPEC.md, module `playback`; design screen 6): play/pause,
the time, a position slider, the song's length, the bar that sounds, what to hear and how loud.
The pipeline is loaded on the first play, so showing a result never waits for GStreamer."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from gi.repository import Adw, GLib, Gtk

from stickler import api
from stickler_app import playback, settings, without
from stickler_app.i18n import _
from stickler_gtk.ui.helpers import children
from stickler_gtk.ui.player import Player
from stickler_gtk.ui.worker import run

TICK_MS = 50  # how often the time, the slider and the marker follow the song
PLAY_ICON = "media-playback-start-symbolic"
PAUSE_ICON = "media-playback-pause-symbolic"


class PlayBar(Gtk.Box):
    def __init__(self, on_position: Callable[[float], None]) -> None:
        super().__init__(spacing=12, margin_top=6, margin_bottom=6, margin_start=12, margin_end=12)
        self.rows = [Gtk.Box(spacing=12, hexpand=True), Gtk.Box(spacing=12)]
        for row in self.rows:
            self.append(row)
        self.on_position = on_position  # the window marks the sounding bar
        self.player = Player(on_end=self._ended, on_error=self._failed)
        self.on_error: Callable[[str], None] | None = None
        self.song: Path | None = None
        self.clicks: Path | None = None
        self.sound: Path | None = None  # what plays for the song: itself, or an MP3's decoded copy
        self.source: Path | None = None  # the song without its instrument, while that is heard
        self.allowed = True  # the song without the instrument can be made now
        self.bars: list[api.BarTime] = []
        self.loaded = False
        self.at_end = False
        # Play was pressed before the song's copy was made and the last press wants it to play
        # (each press while the copy is made says the other wish, as in the Mac and Windows apps)
        self.waiting = False
        self._generation = 0  # which song's copy is being made
        self._preparing = False
        self._ticking = 0

        self.play = Gtk.Button(
            icon_name=PLAY_ICON,
            action_name="win.play",
            tooltip_text=_("Play"),
            valign=Gtk.Align.CENTER,
            css_classes=["circular"],
        )
        self.time = Gtk.Label(label=playback.clock(0), css_classes=["numeric"])
        self.position = Gtk.Scale(hexpand=True, draw_value=False)
        self.position.update_property([Gtk.AccessibleProperty.LABEL], [_("Position")])
        self.position.connect("change-value", self._dragged)
        self.length = Gtk.Label(label=playback.clock(0), css_classes=["numeric", "dim-label"])
        self.bar = Gtk.Label(css_classes=["numeric", "dim-label"])
        self.hear = Adw.ToggleGroup(valign=Gtk.Align.CENTER)
        self.hear.update_property([Gtk.AccessibleProperty.LABEL], [_("What to Hear")])
        for name, label in (("song", _("Song")), ("hits", _("Hits")), ("both", _("Both"))):
            self.hear.add(Adw.Toggle(name=name, label=label))
        self.hear.set_active_name("both")
        self.chosen = "both"  # what the reader wants to hear, also while there are no notes
        self.notes = True
        self.hear.connect("notify::active-name", lambda *_a: self._hear_changed())
        # design board 20: right of "Song · Hits · Both", the accent when on; its label follows
        # the instrument shown. The window decides what turning it on does.
        self.instrument = "drums"
        self.narrow = None
        self.compact = False
        self.without = Gtk.ToggleButton(valign=Gtk.Align.CENTER)
        self.without_content = Adw.ButtonContent(icon_name="audio-volume-muted-symbolic")
        self.without.set_child(self.without_content)
        self._show_without()
        stored = settings.load(settings.store_path())
        self.song_volume = self._slider(stored.song_volume)
        self.hits_volume = self._slider(stored.hits_volume)
        self.volume = Gtk.MenuButton(
            icon_name="audio-volume-high-symbolic",
            tooltip_text=_("Volume"),
            valign=Gtk.Align.CENTER,
            popover=Gtk.Popover(child=self._volume_grid()),
        )
        self.set_narrow(False)

    def set_narrow(self, narrow: bool) -> None:
        """Design screen 6 has one row; a narrow window (screen 10) two: the time and slider
        above, play, what to hear and the volume below, without the bar number."""
        if narrow == self.narrow:
            return
        self.narrow = narrow
        for row in self.rows:
            for child in children(row):
                row.remove(child)
        self.set_orientation(Gtk.Orientation.VERTICAL if narrow else Gtk.Orientation.HORIZONTAL)
        if narrow:
            layout = (
                (self.time, self.position, self.length),
                (self.play, self.hear, self.without, self.volume),
            )
        else:
            layout = (
                (self.play, self.time, self.position, self.length),
                (self.bar, self.volume, self.hear, self.without),
            )
        for row, widgets in zip(self.rows, layout, strict=True):
            for widget in widgets:
                row.append(widget)
        self.bar.set_visible(not narrow)
        self.hear.set_hexpand(narrow)
        self._show_without()

    def _show_without(self) -> None:
        name = without.label(self.instrument)
        # below 760 sp (where the header turns to icons) and in the two rows of a narrow window
        # there is no room for the words: the icon alone, named by its tooltip and its
        # accessible label
        self.without_content.set_label("" if self.narrow or self.compact else name)
        self.without.set_tooltip_text(without.hint(self.instrument))
        self.without.update_property([Gtk.AccessibleProperty.LABEL], [name])

    def set_compact(self, compact: bool) -> None:
        """A window narrower than the header's icon breakpoint: the switch shows its icon."""
        if compact != self.compact:
            self.compact = compact
            self._show_without()

    def sync_without(self) -> None:
        """Greyed out while only the hits are heard, or when it cannot be made now."""
        self.without.set_sensitive(
            without.sensitive(self.hear.get_active_name() or "both", allowed=self.allowed)
        )

    def _slider(self, value: float) -> Gtk.Scale:
        slider = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.05)
        slider.set_value(value)
        slider.set_size_request(160, -1)
        slider.connect("value-changed", lambda *_a: self._volume_changed())
        return slider

    def _volume_grid(self) -> Gtk.Grid:
        """Design screen 6: one slider for the song, one for the detected hits; for the piano
        (screen 14) its notes, with a line on what they sound like."""
        grid = Gtk.Grid(column_spacing=12, row_spacing=6, margin_top=6, margin_bottom=6)
        self.hits_name = Gtk.Label(label=_("Detected hits"), xalign=0)
        song_name = Gtk.Label(label=_("Song"), xalign=0)
        for row, (name, slider) in enumerate(
            ((song_name, self.song_volume), (self.hits_name, self.hits_volume))
        ):
            slider.update_property([Gtk.AccessibleProperty.LABEL], [name.get_label()])
            grid.attach(name, 0, row, 1, 1)
            grid.attach(slider, 1, row, 1, 1)
        self.about_notes = Gtk.Label(
            label=_("The notes are plain tones, as loud and as long as they were played."),
            wrap=True,
            max_width_chars=32,
            xalign=0,
            visible=False,
            css_classes=["caption", "dim-label"],
        )
        grid.attach(self.about_notes, 0, 2, 2, 1)
        return grid

    # what the window asks

    def set_song(self, song: Path, clicks: Path | None, seconds: float, bars) -> None:
        """A new result: stopped at the start, nothing loaded yet."""
        self.stop()
        self.song, self.clicks, self.bars = song, clicks, list(bars)
        self.source = None
        self._generation += 1
        self._preparing = False
        self.sound = None
        if playback.plays_a_copy(song):
            self._prepare()  # in a thread: the first copy of a song takes about a second
        else:
            self.sound = song
        self.position.set_range(0, max(seconds, 0.001))
        self.length.set_label(playback.clock(seconds))
        self._show(0.0)

    def set_bars(self, bars) -> None:
        """A corrected notation of the same song: playing goes on, the bars are new."""
        self.bars = list(bars)
        self._show(self.now())

    def set_side(self, clicks: Path | None, *, instrument: str, notes: bool = True) -> None:
        """Another side of the same song (SPEC.md, module `piano-app`): its notes are heard from
        here on, the song goes on at its place. Without `notes` (the piano is not written yet,
        or none was found) only the song can be heard."""
        piano = instrument == "piano"
        self.instrument = instrument
        self._show_without()
        self.hear.get_toggle_by_name("hits").set_label(_("Notes") if piano else _("Hits"))
        name = _("Detected notes") if piano else _("Detected hits")
        self.hits_name.set_label(name)
        self.hits_volume.update_property([Gtk.AccessibleProperty.LABEL], [name])
        self.about_notes.set_visible(piano)
        for toggle in ("hits", "both"):
            self.hear.get_toggle_by_name(toggle).set_enabled(notes)
        self.notes = notes
        self.hear.set_active_name(self.chosen if notes else "song")
        self.sync_without()
        if clicks == self.clicks:
            return
        now, playing = self.now(), self.player.playing()
        self.clicks = clicks
        if self.loaded:
            self._load(now)
            if playing:
                self.player.play()

    def set_source(self, path: Path | None) -> None:
        """The song's sound is `path` (the song without its instrument) or, with None, the song
        itself again: the clicks stay, playing goes on at its place."""
        if path == self.source:
            return
        now, playing = self.now(), self.player.playing()
        self.source = path
        if self.loaded:
            self._load(now)
            if playing:
                self.player.play()

    def _load(self, seconds: float) -> None:
        clicks = self.clicks if self.clicks is not None and self.clicks.exists() else None
        self.player.load(self.source or self.sound, clicks)
        self.loaded = True
        self._apply_volumes()
        self.player.seek(seconds)

    def _prepare(self) -> None:
        """Makes the song's copy (an MP3 is never played from the MP3: SPEC.md, module
        `same-audio`, decision 5) while the window goes on; Play starts when it is there."""
        if self._preparing or self.song is None:
            return
        self._preparing = True
        generation, song = self._generation, self.song
        run(
            lambda: playback.sound_file(song),
            lambda path: self._prepared(generation, path),
            lambda error: self._unprepared(generation, error),
        )

    def _prepared(self, generation: int, path: Path) -> None:
        if generation != self._generation:
            return  # another song was shown meanwhile
        self._preparing = False
        self.sound = path
        if self.waiting:
            self.waiting = False
            self.toggle()

    def _unprepared(self, generation: int, error: BaseException) -> None:
        if generation != self._generation:
            return
        self._preparing = False
        if self.waiting:  # no copy, no sound: the next Play tries again
            self.waiting = False
            if self.on_error is not None:
                self.on_error(str(error))

    def toggle(self) -> None:
        if self.song is None:
            return
        if self.player.playing():
            self.player.pause()
            self._stopped_ticking()
            return
        if self.sound is None:
            self.waiting = not self.waiting  # off, on, off ...: the last press counts
            self._prepare()  # a copy being made is not made twice
            return
        if not self.loaded:
            self._load(self.position.get_value())
        if self.at_end:
            self.at_end = False
            self.player.seek(0.0)
        self.player.play()
        self.play.set_icon_name(PAUSE_ICON)
        self.play.set_tooltip_text(_("Pause"))
        if not self._ticking:
            self._ticking = GLib.timeout_add(TICK_MS, self._tick)

    def seek(self, seconds: float) -> None:
        seconds = min(max(seconds, 0.0), self.position.get_adjustment().get_upper())
        self.at_end = False
        if self.loaded:
            self.player.seek(seconds)
        self._show(seconds)

    def now(self) -> float:
        return self.player.position() if self.loaded else self.position.get_value()

    def stop(self) -> None:
        """Nothing plays or holds the sound device any more (a new song, closing)."""
        self.player.stop()
        self.loaded = self.at_end = self.waiting = False
        self._stopped_ticking()

    # what GStreamer and the user tell it

    def _hear_changed(self) -> None:
        if self.notes:
            self.chosen = self.hear.get_active_name() or "both"
        self.sync_without()
        self._apply_volumes()

    def _volume_changed(self) -> None:
        self._apply_volumes()
        song, hits = self.song_volume.get_value(), self.hits_volume.get_value()
        # unsaved, the volumes still work for this session
        settings.try_update(settings.store_path(), song_volume=song, hits_volume=hits)

    def _apply_volumes(self) -> None:
        if self.loaded:
            self.player.set_volumes(
                *playback.volumes(
                    self.hear.get_active_name() or "both",
                    song=self.song_volume.get_value(),
                    hits=self.hits_volume.get_value(),
                )
            )

    def _dragged(self, _scale, _scroll, value: float) -> bool:
        self.seek(value)
        return True

    def _tick(self) -> bool:
        self._show(self.player.position())
        return GLib.SOURCE_CONTINUE

    def _ended(self) -> None:
        self.player.pause()
        self.at_end = True
        self._stopped_ticking()

    def _failed(self, message: str) -> None:
        self.stop()
        if self.on_error is not None:
            self.on_error(message)

    def _stopped_ticking(self) -> None:
        if self._ticking:
            GLib.source_remove(self._ticking)
            self._ticking = 0
        self.play.set_icon_name(PLAY_ICON)
        self.play.set_tooltip_text(_("Play"))

    def _show(self, seconds: float) -> None:
        self.position.set_value(seconds)
        self.time.set_label(playback.clock(seconds))
        self.bar.set_label(playback.bar_label(self.bars, seconds))
        self.on_position(seconds)
