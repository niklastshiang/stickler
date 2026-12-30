"""Export of the MusicXML and the drum or piano track (design screen 8). The app writes only
into its own folders; an export copies or encodes into the place the save dialog returned."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from stickler import api
from stickler_app import graphics, paths, setup
from stickler_app.i18n import _, ngettext, number

# Demucs on the development laptop's CPU (docs/requirements.md: real-time factor 1.84)
SEPARATION_PER_SECOND = 1.84
SEPARATOR_DOWNLOAD_GB = 1.2  # environment and weights of Demucs


# the save dialogs propose the opened file's name (owner, 2026-11-15), not the tags' title


def _file_name(song: Path) -> str:
    return song.stem.strip() or "Stickler"


def _sheet_name(song: Path, instrument: str) -> str:
    """The drums' sheet has the song's name alone, as before there was a piano."""
    name = _file_name(song)
    return _("{title} (piano)").format(title=name) if instrument == "piano" else name


def musicxml_name(song: Path, instrument: str = "drums") -> str:
    return f"{_sheet_name(song, instrument)}.musicxml"


def pdf_name(song: Path, instrument: str = "drums") -> str:
    return f"{_sheet_name(song, instrument)}.pdf"


def drum_track_name(song: Path) -> str:
    return _("{title} (drums)").format(title=_file_name(song)) + ".flac"


def piano_track_name(song: Path) -> str:
    return f"{_sheet_name(song, 'piano')}.flac"


def song_without_name(song: Path, instrument: str) -> str:
    """The song without its drums or piano, as the save dialog proposes it."""
    if instrument == "piano":
        return _("{title} (without piano)").format(title=_file_name(song)) + ".flac"
    return _("{title} (without drums)").format(title=_file_name(song)) + ".flac"


@dataclass(frozen=True)
class Names:
    """What the save dialogs propose for the song of the side shown."""

    musicxml: str
    pdf: str
    track: str  # the instrument's track
    without: str  # the song without the instrument


def names(song: Path, instrument: str) -> Names:
    return Names(
        musicxml_name(song, instrument),
        pdf_name(song, instrument),
        piano_track_name(song) if instrument == "piano" else drum_track_name(song),
        song_without_name(song, instrument),
    )


@dataclass(frozen=True)
class Cost:
    minutes: int
    text: str


def _faster(text: str) -> str:
    """The minutes are the processor's: no time on a graphics card is known beforehand."""
    return text + " " + _("On the graphics card it goes faster.") if graphics.chosen() else text


def drum_track_cost(song_seconds: float, *, download: bool) -> Cost:
    """What a drum track costs, said before it starts: Fast does not separate the drums."""
    minutes = max(1, round(song_seconds * SEPARATION_PER_SECOND / 60))
    text = ngettext(
        "Separating the drums takes about {minutes} minute on this computer.",
        "Separating the drums takes about {minutes} minutes on this computer.",
        minutes,
    ).format(minutes=minutes)
    if download:
        extra = setup.extra_size(api.DRUM_TRACK_SEPARATOR) / 1e9
        text += " " + _("Before that, Demucs is downloaded once (about {size:n} GB).").format(
            size=number(round(SEPARATOR_DOWNLOAD_GB + extra, 1))
        )
    return Cost(minutes, _faster(text))


def piano_track_cost(song_seconds: float, *, pace: float | None, download: bool) -> Cost:
    """What a piano track costs when the separated piano is gone (after a restored backup):
    `pace` as for steps.estimate, of which the separation is the larger part."""
    share = api.PIANO_SEPARATION / api.PIANO_ANALYSIS
    minutes = max(1, round(song_seconds * (pace or api.PIANO_ANALYSIS) * share / 60))
    text = ngettext(
        "Separating the piano takes about {minutes} minute on this computer.",
        "Separating the piano takes about {minutes} minutes on this computer.",
        minutes,
    ).format(minutes=minutes)
    if download:
        separator = api.PIANO_SEPARATOR
        size = setup.model_size(separator, setup.extra_size(separator))
        text += " " + _("Before that, BS-RoFormer is downloaded once (about {size}).").format(
            size=size
        )
    return Cost(minutes, text if pace else _faster(text))


def save_musicxml(source: Path, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)
    return dest


def drum_stem(
    song: Path,
    progress: Callable[[api.Step], None],
    cancel: api.CancelToken,
    *,
    setup: bool = False,
) -> Path:
    """The song's separated drums (Demucs set up first if `setup`; the transcription and beats
    come from the cache)."""
    if setup:
        api.setup_adapters(
            api.DRUM_TRACK_SEPARATOR,
            device=graphics.setup_device(api.DRUM_TRACK_SEPARATOR),
            adapters_root=paths.adapters_root(),
            progress=progress,
            cancel=cancel,
        )
    transcription = api.transcribe_song(
        song,
        drums=True,
        device=graphics.device(),
        adapters_root=paths.adapters_root(),
        cache_dir=paths.results_cache(),
        progress=progress,
        cancel=cancel,
    )
    if transcription.stem is None:
        raise RuntimeError("no drum track was separated")
    return transcription.stem


def piano_stem(
    song: Path,
    progress: Callable[[api.Step], None],
    cancel: api.CancelToken,
    *,
    setup: bool = False,
) -> Path:
    """The analysis's separated piano or, without it, the piano separated again (the separator
    set up first if `setup`)."""
    root, cache = paths.adapters_root(), paths.results_cache()
    if setup:
        api.setup_adapters(
            api.PIANO_SEPARATOR,
            device=graphics.setup_device(api.PIANO_SEPARATOR),
            adapters_root=root,
            progress=progress,
            cancel=cancel,
        )
    return api.separate_piano(
        song,
        device=graphics.device(),
        adapters_root=root,
        cache_dir=cache,
        progress=progress,
        cancel=cancel,
    )


def drum_track(
    song: Path,
    dest: Path,
    progress: Callable[[api.Step], None],
    cancel: api.CancelToken,
    *,
    setup: bool = False,
) -> Path:
    """Sets up the separator if `setup`, separates the drums (the transcription and beats come
    from the cache) and writes them to `dest` (FLAC, WAV, OGG or MP3 by its suffix)."""
    return api.export_drum_track(drum_stem(song, progress, cancel, setup=setup), dest)


def piano_track(
    song: Path,
    dest: Path,
    progress: Callable[[api.Step], None],
    cancel: api.CancelToken,
    *,
    setup: bool = False,
) -> Path:
    """The separated piano at `dest`, from the analysis's stem or, without it, separated again
    (the separator set up first if `setup`)."""
    return api.export_drum_track(piano_stem(song, progress, cancel, setup=setup), dest)


def song_without_from(song: Path, stem: Path | None, made: Path, dest: Path) -> Path:
    """The song without its instrument at `made` (the app's cache file; written from `stem`
    unless it is there already) and, when `dest` is another file, at `dest` in its format
    (FLAC, WAV, OGG or MP3 by the suffix, as the instrument's track). Returns `dest`."""
    if not made.is_file():
        if stem is None:
            raise RuntimeError("no separated stem to take from the song")
        api.song_without(song, stem, made)
    return made if dest == made else api.export_drum_track(made, dest)


def song_without(
    song: Path,
    instrument: str,
    made: Path,
    dest: Path,
    progress: Callable[[api.Step], None],
    cancel: api.CancelToken,
    *,
    setup: bool = False,
) -> Path:
    """Separates the instrument as its track export does (the separator set up first if
    `setup`), then `song_without_from`. The cache file `made` needs no separation."""
    if made.is_file():
        return song_without_from(song, None, made, dest)
    work = piano_stem if instrument == "piano" else drum_stem
    stem = work(song, progress, cancel, setup=setup)
    return song_without_from(song, stem, made, dest)
