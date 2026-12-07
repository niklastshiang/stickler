"""The piano in the benchmark (SPEC.md, module `piano-benchmark`): the drums' matrix, cache and
result files, scored by notes instead of drum classes.

A row's `class` is a register of the keyboard, its `scheme` one of `piano_score.SCHEMES`. The
figure to read is the note F1 over all notes (`micro`); beside it stand the mean over the songs
and the weakest song, as a few long songs can hide a bad one.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from functools import cache
from pathlib import Path

from stickler import piano_score, runner
from stickler.audio import duration as audio_duration
from stickler.datasets.piano import AS_IS, PER_SONG, PianoTrack
from stickler.piano_score import Notes
from stickler.results import GROUP, summarize

ORACLE = "oracle"
DEFAULT_SCHEMES = ("onset", "offset")

Tracks = Mapping[str, Sequence[PianoTrack]]


def estimate(record: runner.Record) -> Notes:
    """A record's notes: those it holds in memory (onset, offset, pitch), or its MIDI file's."""
    if record.notes is not None:
        return piano_score.notes_from_events(record.notes)
    return piano_score.read_midi(record.midi)


def _model(record: runner.Record) -> str:
    return record.transcriber.split("@")[0]  # "transkun@grid" is transkun's notes, written


def _dataset(record: runner.Record) -> str:
    return record.dataset.split("/")[0]


@cache
def _own_offset(references: tuple[Path, ...], midi: Path) -> float:
    """Kept per reference and transcription: one rendering lies under several mixes, and the
    search goes through 200 shifts."""
    track = PianoTrack("", midi, None, references)
    return piano_score.offset(track.reference(), piano_score.read_midi(midi))


def shifts(
    records: Sequence[runner.Record], tracks: Tracks
) -> dict[tuple[str, str, str], float | None]:
    """(dataset, track, transcriber) → the seconds its notes are moved before scoring, measured
    on the transcription of the clean piano (`oracle`) with the same transcriber; None where that
    is needed and missing."""
    by_id = {(name, t.id): t for name, ts in tracks.items() for t in ts}
    clean = {(r.dataset, r.track, _model(r)): r for r in records if r.separator == ORACLE and r.ok}
    sets: dict[tuple[str, str], list[tuple[Notes, Notes]]] = defaultdict(list)
    for (name, track_id, model), r in clean.items():
        track = by_id[(name, track_id)]
        if track.alignment not in (AS_IS, PER_SONG):
            sets[(_dataset(r), model)].append((track.reference(), estimate(r)))
    shared = {key: piano_score.shared_offset(pairs) for key, pairs in sets.items()}

    def shift(r: runner.Record) -> float | None:
        track = by_id[(r.dataset, r.track)]
        if track.alignment == AS_IS:
            return 0.0
        if track.alignment == PER_SONG:
            own = clean.get((r.dataset, r.track, _model(r)))
            return _own_offset(track.references, own.midi) if own else None
        return shared.get((_dataset(r), _model(r)))

    return {(r.dataset, r.track, r.transcriber): shift(r) for r in records}


def score_records(
    records: Sequence[runner.Record],
    tracks: Tracks,
    schemes: Sequence[str],
    duration: Callable[[Path], float] = audio_duration,
) -> list[dict]:
    """One row per record × scheme × register, plus `micro` over all notes; errors as their own
    rows, as the drums have them. `shift_ms`: how far the notes were moved (see `shifts`)."""
    moved = shifts(records, tracks)
    by_id = {(name, t.id): t for name, ts in tracks.items() for t in ts}
    rows: list[dict] = []
    for record, base in runner.row_bases(records, tracks, duration):
        shift = moved[(record.dataset, record.track, record.transcriber)]
        if record.ok and shift is None:
            base["error"] = f"time offset unknown: {ORACLE}+{_model(record)} is not computed"
        base["shift_ms"] = round((shift or 0.0) * 1000)
        if base["error"]:
            rows.extend(runner.result_row(base, name, "", None) for name in schemes)
            continue
        reference, notes = by_id[(record.dataset, record.track)].reference(), estimate(record)
        for name in schemes:
            s = piano_score.score(reference, notes, piano_score.SCHEMES[name], shift)
            for register, prf in [*s.per_class.items(), ("micro", s.micro)]:
                rows.append(runner.result_row(base, name, register, prf))
    return rows


def summarize_songs(rows: list[dict]) -> list[dict]:
    """The drums' summary per pipeline and scheme, with what the piano's report reads besides:
    the notes written, in the reference and found, precision and recall over all of them, the
    mean of the songs' F1 and the weakest song."""
    songs: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        if row["class"] == "micro":
            songs[tuple(row[k] for k in GROUP)].append(row)
    summary = []
    for group in summarize(rows):
        mine = songs[tuple(group[k] for k in GROUP)]
        found = sum(r["tp"] for r in mine)
        written = found + sum(r["fp"] for r in mine)
        there = found + sum(r["fn"] for r in mine)
        weakest = min(mine, key=lambda r: r["f1"], default=None)
        summary.append(
            {
                **group,
                "notes_found": found,
                "notes_written": written,
                "notes_reference": there,
                "precision": found / written if written else 0.0,
                "recall": found / there if there else 0.0,
                "mean_f1": sum(r["f1"] for r in mine) / len(mine) if mine else 0.0,
                "weakest_f1": weakest["f1"] if weakest else 0.0,
                "weakest": weakest["track"] if weakest else "",
            }
        )
    return summary
