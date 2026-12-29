"""The analysis job the window runs in a worker thread: read the song, then notate it."""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from pathlib import Path

from stickler import api
from stickler_app import graphics, paths, settings


class Unreadable(Exception):
    """The song cannot be read (not audio, or damaged); nothing was analysed."""


def analyse(
    song: Path,
    out: Path,
    progress: Callable[[api.Step], None],
    cancel: api.CancelToken,
    clicks: Path | None = None,
    corrections: api.Corrections | None = None,
    info: api.SongInfo | None = None,
    style: str | None = None,
    *,
    instrument: str = "drums",
    beside: api.SongTranscription | None = None,
) -> tuple[api.SongInfo, api.Notation]:
    """Fast mode without PDF, the MusicXML at `out`, the detected hits as clicks at `clicks`
    (for playback); raises Unreadable, api.SetupMissing, api.Cancelled or the analysis's own
    error. Clicks that cannot be written are left out: the song still plays on its own.
    `corrections` fix the beat (SPEC.md, module `corrections`); the transcription is cached.
    `info`: the song's tags as read before, so a correction does not read the song again (a
    second of each correction on a Windows laptop, 2026-11-30). `style`: how the drums are
    written; left out, the app's setting (SPEC.md "Notation after Gould").
    `instrument` "piano" (SPEC.md, module `piano-app`): its sheet, its notes as tones at
    `clicks`, never the drums' style; `beside`: the drums of the same song (api.notate)."""
    part = {"instrument": instrument, "beside": beside} if instrument == "piano" else {}
    if instrument == "drums":
        part["style"] = style or settings.load(settings.store_path()).notation_style
    if info is None:
        try:
            info = api.song_info(song)
        except RuntimeError as exc:
            raise Unreadable(str(exc)) from exc
    notation = api.notate(
        song,
        out,
        title=info.title,
        artist=info.artist,
        pdf=False,
        progress=progress,
        cancel=cancel,
        corrections=corrections,
        adapters_root=paths.adapters_root(),
        cache_dir=paths.results_cache(),
        device=graphics.device(),
        **part,
    )
    if clicks is not None:
        with contextlib.suppress(OSError, RuntimeError):
            render = api.render_notes if instrument == "piano" else api.render_hits
            render(notation.transcription, clicks)
    return info, notation
