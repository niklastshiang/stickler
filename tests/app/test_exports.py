"""Export of MusicXML and the drum track (design screen 8), without GTK."""

import gettext
from pathlib import Path

import pytest

from stickler import api
from stickler_app import exports, i18n, paths, session, steps


def _result(title="Eye of the Tiger", seconds=246.0):
    state = session.open_song(Path("/music/eye.flac"), session.Empty())
    t = api.SongTranscription(Path("/music/eye.flac"), "fast", None, [], [], [])
    notation = api.Notation(Path("/cache/eye.musicxml"), None, None, t, [], 109, (4, 4))
    return session.finished(state, state.job, api.SongInfo(title, "Survivor", seconds), notation)


def test_the_save_dialog_proposes_the_opened_files_name():
    """Named like the file that was opened, not its tags' title (owner, 2026-11-15)."""
    song = Path("/music/Survivor - Eye of the Tiger.flac")
    assert exports.musicxml_name(song) == "Survivor - Eye of the Tiger.musicxml"
    assert exports.drum_track_name(song) == "Survivor - Eye of the Tiger (drums).flac"
    assert exports.musicxml_name(Path("AC-DC - T.N.T..mp3")) == "AC-DC - T.N.T..musicxml"


def test_the_drum_track_names_its_cost_before_it_starts():
    ready = exports.drum_track_cost(246.0, download=False)
    assert ready.minutes == 8  # 1.84 × 4:06 ≈ 7.5 minutes on the laptop's CPU
    assert "8 minutes" in ready.text and "GB" not in ready.text
    first = exports.drum_track_cost(246.0, download=True)
    assert "8 minutes" in first.text and "1.2 GB" in first.text
    assert exports.drum_track_cost(10.0, download=False).minutes == 1  # never "0 minutes"


def test_a_musicxml_export_is_a_copy_of_the_apps_file(tmp_path):
    source = tmp_path / "cache" / "eye.musicxml"
    source.parent.mkdir()
    source.write_text("<score/>", encoding="utf-8")
    dest = exports.save_musicxml(source, tmp_path / "out" / "Eye.musicxml")
    assert dest.read_text(encoding="utf-8") == "<score/>"


def test_the_drum_track_job_sets_up_demucs_first_when_needed(monkeypatch, tmp_path):
    calls = []
    stem = tmp_path / "drums.wav"
    folders = []

    def setup_adapters(adapter, **kw):
        folders.append(kw["adapters_root"])
        calls.append(("setup", adapter))
        return [adapter]

    monkeypatch.setattr(api, "setup_adapters", setup_adapters)

    def transcribe(song, **kw):
        folders.append((kw["adapters_root"], kw["cache_dir"]))
        calls.append(("transcribe", kw["drums"]))
        return api.SongTranscription(song, "fast", stem, [], [], [])

    monkeypatch.setattr(api, "transcribe_song", transcribe)
    monkeypatch.setattr(api, "export_drum_track", lambda s, d: calls.append(("export", s)) or d)
    token, dest = api.CancelToken(), tmp_path / "Eye (drums).flac"
    assert exports.drum_track(Path("eye.flac"), dest, print, token, setup=True) == dest
    assert calls == [("setup", api.DRUM_TRACK_SEPARATOR), ("transcribe", True), ("export", stem)]
    assert folders == [paths.adapters_root(), (paths.adapters_root(), paths.results_cache())]
    calls.clear()
    exports.drum_track(Path("eye.flac"), dest, print, token, setup=False)
    assert calls[0] == ("transcribe", True)


def test_a_drum_track_job_without_a_separated_track_fails(monkeypatch, tmp_path):
    monkeypatch.setattr(
        api,
        "transcribe_song",
        lambda song, **kw: api.SongTranscription(song, "x", None, [], [], []),
    )
    with pytest.raises(RuntimeError, match="drum track"):
        exports.drum_track(Path("eye.flac"), tmp_path / "d.flac", print, api.CancelToken())


def test_exporting_lists_its_steps_and_returns_to_the_result():
    result = _result()
    state = session.export_drums(result, Path("/out/d.flac"), setup=True)
    assert [r.id for r in state.steps] == ["environment:demucs", "weights:demucs", "separate"]
    assert session.export_drums(result, Path("/d.flac"), setup=False).steps[0].id == "separate"
    # reports come with the API's own numbering; the rows follow their ids
    state = session.on_step(state, state.job, api.Step("transcribe", 1, 3, "done", True))
    state = session.on_step(state, state.job, api.Step("separate", 2, 3, "started"))
    assert [r.state for r in state.steps] == ["waiting", "waiting", "running"]
    done = session.exported(state, state.job)
    assert done is result
    assert session.cancel(state) is result
    failed = session.failed(state, state.job, RuntimeError("ffmpeg: disk full"))
    assert isinstance(failed, session.Failed) and failed.previous is result


def test_setup_steps_are_named_for_drummers():
    assert steps.row("environment:demucs").label == "Download the programs for Demucs"
    assert steps.row("weights:demucs").label == "Download the Demucs model"


def test_a_failed_export_says_so_and_does_not_offer_to_analyse_again():
    result = _result()
    state = session.export_drums(result, Path("/out/d.flac"), setup=False)
    failed = session.failed(state, state.job, RuntimeError("ffmpeg: disk full"))
    assert failed.kind == "export" and not failed.can_retry
    assert "eye.flac" in failed.description and failed.details == "ffmpeg: disk full"
    missing = session.failed(state, state.job, api.SetupMissing(["demucs"]))
    assert isinstance(missing, session.Consent) and missing.missing == ("demucs",)


def test_the_pdf_is_named_like_the_opened_file():
    assert exports.pdf_name(Path("/music/Survivor - Eye of the Tiger.flac")) == (
        "Survivor - Eye of the Tiger.pdf"
    )


class _German(gettext.NullTranslations):
    """The few texts the names are made of, as po/de.po translates them."""

    TEXTS = {
        "{title} (piano)": "{title} (Klavier)",
        "{title} (drums)": "{title} (Schlagzeug)",
        "{title} (without piano)": "{title} (ohne Klavier)",
        "{title} (without drums)": "{title} (ohne Schlagzeug)",
    }

    def gettext(self, message):
        return self.TEXTS.get(message, message)


def _names(song):
    return {
        "musicxml": (exports.musicxml_name(song), exports.musicxml_name(song, "piano")),
        "pdf": (exports.pdf_name(song), exports.pdf_name(song, "piano")),
        "track": (exports.drum_track_name(song), exports.piano_track_name(song)),
        "without": (
            exports.song_without_name(song, "drums"),
            exports.song_without_name(song, "piano"),
        ),
    }


def test_every_name_on_disk_is_pinned_in_english():
    """The names the save dialogs propose, as released: the drums' and the piano's of each."""
    assert _names(Path("/music/Eye of the Tiger.flac")) == {
        "musicxml": ("Eye of the Tiger.musicxml", "Eye of the Tiger (piano).musicxml"),
        "pdf": ("Eye of the Tiger.pdf", "Eye of the Tiger (piano).pdf"),
        "track": ("Eye of the Tiger (drums).flac", "Eye of the Tiger (piano).flac"),
        "without": (
            "Eye of the Tiger (without drums).flac",
            "Eye of the Tiger (without piano).flac",
        ),
    }


def test_every_name_on_disk_is_pinned_in_german(monkeypatch):
    monkeypatch.setattr(i18n, "_translation", _German())
    assert _names(Path("/music/Eye of the Tiger.flac")) == {
        "musicxml": ("Eye of the Tiger.musicxml", "Eye of the Tiger (Klavier).musicxml"),
        "pdf": ("Eye of the Tiger.pdf", "Eye of the Tiger (Klavier).pdf"),
        "track": ("Eye of the Tiger (Schlagzeug).flac", "Eye of the Tiger (Klavier).flac"),
        "without": (
            "Eye of the Tiger (ohne Schlagzeug).flac",
            "Eye of the Tiger (ohne Klavier).flac",
        ),
    }


def test_a_blank_file_name_becomes_stickler_and_only_the_last_suffix_goes():
    assert exports.musicxml_name(Path("/music/ .flac")) == "Stickler.musicxml"
    assert exports.drum_track_name(Path("/music/ .flac")) == "Stickler (drums).flac"
    assert exports.song_without_name(Path("/music/a.b.mp3"), "piano") == (
        "a.b (without piano).flac"
    )


def test_the_names_of_a_song_are_one_set_for_the_side_shown():
    song = Path("/music/Eye of the Tiger.flac")
    assert exports.names(song, "drums") == exports.Names(
        "Eye of the Tiger.musicxml",
        "Eye of the Tiger.pdf",
        "Eye of the Tiger (drums).flac",
        "Eye of the Tiger (without drums).flac",
    )
    assert exports.names(song, "piano") == exports.Names(
        "Eye of the Tiger (piano).musicxml",
        "Eye of the Tiger (piano).pdf",
        "Eye of the Tiger (piano).flac",
        "Eye of the Tiger (without piano).flac",
    )


def test_a_name_with_blanks_around_it_is_trimmed():
    song = Path("/m/ two words .mp3")
    assert exports.names(song, "drums") == exports.Names(
        "two words.musicxml",
        "two words.pdf",
        "two words (drums).flac",
        "two words (without drums).flac",
    )
    assert exports.musicxml_name(song, "piano") == "two words (piano).musicxml"


class _Catalogue(gettext.NullTranslations):
    """A language as po/<language>.po says it, read from the real catalogue."""

    def __init__(self, language):
        super().__init__()
        from test_translations import PO, _po_entries

        entries = _po_entries(PO / f"{language}.po")
        self.texts = {k: v for k, (v, fuzzy) in entries.items() if v and not fuzzy}

    def gettext(self, message):
        return self.texts.get(message, message)


@pytest.mark.parametrize(
    ("language", "drums", "piano", "without_drums", "without_piano"),
    [
        ("de", "Schlagzeug", "Klavier", "ohne Schlagzeug", "ohne Klavier"),
        ("es", "batería", "piano", "sin batería", "sin piano"),
        ("fr", "batterie", "piano", "sans batterie", "sans piano"),
    ],
)
def test_the_names_follow_the_real_catalogues(
    monkeypatch, language, drums, piano, without_drums, without_piano
):
    monkeypatch.setattr(i18n, "_translation", _Catalogue(language))
    song = Path("/music/Eye of the Tiger.flac")
    assert exports.names(song, "drums") == exports.Names(
        "Eye of the Tiger.musicxml",
        "Eye of the Tiger.pdf",
        f"Eye of the Tiger ({drums}).flac",
        f"Eye of the Tiger ({without_drums}).flac",
    )
    assert exports.names(song, "piano") == exports.Names(
        f"Eye of the Tiger ({piano}).musicxml",
        f"Eye of the Tiger ({piano}).pdf",
        f"Eye of the Tiger ({piano}).flac",
        f"Eye of the Tiger ({without_piano}).flac",
    )
