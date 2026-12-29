"""Public API of Stickler. The CLI and the later GTK interface only use these functions."""

from __future__ import annotations

import contextlib
import csv
import dataclasses
import json
import logging
import os
import shutil
import subprocess
import threading
import wave
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import get_args

import numpy as np
import yaml

from stickler import (
    adapters,
    align,
    audio,
    barlines,
    cachemigration,
    certainty,
    combine,
    doctor,
    errors,
    evaluate,
    fusion,
    gpu,
    grid,
    listen,
    musescore,
    notation,
    onsets,
    piano,
    piano_bench,
    piano_notation,
    piano_score,
    remote,
    report,
    rewards,
    runner,
    vote,
)
from stickler.beat_level import one_level
from stickler.classes import load_schemes, onsets_from_notes
from stickler.datasets import enst, mdb, own, piano_mix, rwc_piano, slakh_piano
from stickler.datasets.piano import PianoTrack, grouped
from stickler.midi import read_drum_hits
from stickler.results import summarize, write_csv

DATASETS = ("mdb", "enst", "own")
PIANO_DATASETS: dict[str, Callable[[Path], list[PianoTrack]]] = {
    "slakh_piano": lambda data: slakh_piano.tracks(data / "slakh_piano"),
    "rwc_piano": lambda data: rwc_piano.tracks(data / "rwc_piano"),
    "piano_mix": piano_mix.tracks,
    "no_piano": lambda data: piano_mix.without_piano(REFERENCES_DIR, data),
}
OWN_RECORDINGS = "the songs are in references/own, the recordings belong in your music folder"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
ADAPTERS_ROOT = PROJECT_ROOT / "adapters"
CONFIG = PROJECT_ROOT / "config" / "benchmark.yaml"
CLASSES = Path(__file__).parent / "classes.yaml"  # in the package: the app needs it installed
DATA_DIR = PROJECT_ROOT / "data"
CACHE_DIR = PROJECT_ROOT / "cache"
RESULTS_DIR = PROJECT_ROOT / "results"
REFERENCES_DIR = PROJECT_ROOT / "references" / "own"
log = logging.getLogger(__name__)

# Modes of `notate` (docs/report.md): which pipeline provides which class of the 5-class scheme.
# Fast: ADTOF on the mix. Quality: the benchmark's best combination (own songs and MDB).
ALL_CLASSES = ("KD", "SD", "TT", "HH", "CY")
MODES: dict[str, dict[str, tuple[str, ...]]] = {
    "fast": {"none+adtof": ALL_CLASSES},
    "quality": {"demucs+muscriptor_m": ("KD", "SD", "TT"), "none+adtof": ("HH", "CY")},
}
DEFAULT_MODE = "fast"
# The piano's analysis (SPEC.md "Piano", module `piano-adapter`): RoFormer's piano stem, Transkun
# V2 on it, and the beats. Not a drum mode: `mode_ready("piano")` and `transcribe_piano`.
PIANO = "piano"
PIANO_PIPELINE = "roformer_piano+transkun"
PIANO_SEPARATOR = PIANO_PIPELINE.partition("+")[0]
INSTRUMENTS = ("drums", PIANO)  # what `notate` writes
CERTAINTY_OF = ("none", "adtof")  # (separator, transcriber) whose hits can be uncertain
DRUM_TRACK_SEPARATOR = "demucs"  # for --drums when the mode itself separates nothing


@dataclass(frozen=True)
class BenchmarkConfig:
    datasets: list[str]
    separators: list[str]
    transcribers: list[str]
    device: str
    schemes: list[str]
    timeout: runner.Timeout = None  # seconds per adapter call, overall or per stage
    skip: frozenset[tuple[str, str]] = frozenset()  # (separator, transcriber) pairs not run
    combos: dict = field(default_factory=dict)  # combined pipelines (stickler.combine)
    fusions: dict = field(default_factory=dict)  # fused ADTOF activations (stickler.fusion)
    grid: list = field(default_factory=list)  # pipelines also scored on the beat grid
    consensus: grid.Consensus | None = None  # vote across repeated bars ("@rep")
    simplify: bool = False  # similar bars given their common pattern ("@simple")
    votes: dict = field(default_factory=dict)  # k of n pipelines must agree (stickler.vote)
    instrument: str = "drums"  # what is scored, and how (the piano: stickler.piano_bench)


def _parse_skip(raw: list) -> frozenset[tuple[str, str]]:
    """`["none+muscriptor_m", …]` → {("none", "muscriptor_m"), …}."""
    pairs = []
    for item in raw:
        parts = str(item).split("+")
        if len(parts) != 2:
            raise ValueError(f"skip: expected 'separator+transcriber', got {item!r}")
        pairs.append((parts[0], parts[1]))
    return frozenset(pairs)


def _parse_limit(stage: str, raw: object) -> float | runner.RelativeLimit:
    """`300` = fixed seconds, `{factor: 10, min: 120}` = 10 × audio duration, at least 120 s."""
    if not isinstance(raw, dict):
        return float(raw)
    if "factor" not in raw:
        raise ValueError(f"timeout.{stage}: relative time limit needs 'factor'")
    return runner.RelativeLimit(factor=float(raw["factor"]), minimum=float(raw.get("min", 0)))


def _parse_timeout(raw: object) -> runner.Timeout:
    if not raw:
        return None
    if isinstance(raw, dict):
        return {str(stage): _parse_limit(str(stage), limit) for stage, limit in raw.items()}
    return float(raw)


DRUMS_ONLY = ("combos", "fusions", "votes", "consensus", "simplify")  # built on drum classes


def _check_instrument(path: Path, raw: dict) -> str:
    """The config's instrument; ValueError for an unknown one and for what the piano cannot
    use: the drums' datasets, schemes and combined pipelines."""
    instrument = str(raw.get("instrument", INSTRUMENTS[0]))
    if instrument not in INSTRUMENTS:
        raise ValueError(
            f"{path.name}: instrument {instrument!r} unknown (known: {', '.join(INSTRUMENTS)})"
        )
    if instrument == PIANO:
        if given := [key for key in DRUMS_ONLY if raw.get(key)]:
            raise ValueError(f"{path.name}: only for the drums: {', '.join(given)}")
        known = piano_score.SCHEMES
        if unknown := [str(s) for s in raw.get("schemes") or [] if s not in known]:
            raise ValueError(
                f"{path.name}: schemes unknown for the piano: {', '.join(unknown)} "
                f"(known: {', '.join(known)})"
            )
    return instrument


def load_benchmark_config(path: Path = CONFIG) -> BenchmarkConfig:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    missing = [k for k in ("datasets", "separators", "transcribers") if not raw.get(k)]
    if missing:
        raise ValueError(f"{path.name}: missing entries: {', '.join(missing)}")
    instrument = _check_instrument(path, raw)
    schemes = piano_bench.DEFAULT_SCHEMES if instrument == PIANO else ("5", "3")
    return BenchmarkConfig(
        datasets=list(raw["datasets"]),
        separators=list(raw["separators"]),
        transcribers=list(raw["transcribers"]),
        device=raw.get("device", "auto"),
        schemes=[str(s) for s in raw.get("schemes", schemes)],
        timeout=_parse_timeout(raw.get("timeout")),
        skip=_parse_skip(raw.get("skip") or []),
        combos=dict(raw.get("combos") or {}),
        fusions=dict(raw.get("fusions") or {}),
        votes=dict(raw.get("votes") or {}),
        grid=list(raw.get("grid") or []),
        consensus=grid.Consensus(**raw["consensus"]) if raw.get("consensus") else None,
        simplify=bool(raw.get("simplify", False)),
        instrument=instrument,
    )


def load_tracks(name: str, data_dir: Path) -> list[runner.Track]:
    if name == "mdb":
        found = mdb.tracks(data_dir / "mdb")
    elif name == "enst":
        found = enst.tracks(data_dir / "enst")
    elif name == "own":
        found = own.tracks(REFERENCES_DIR, data_dir)
        if not found:
            raise ValueError("no own songs with a passed alignment: run `stickler align` first")
        return found
    else:
        raise ValueError(f"Dataset {name!r} unknown (available: {', '.join(DATASETS)})")
    if not found:
        raise ValueError(f"Dataset {name} missing: run `stickler fetch {name}` first")
    return found


def load_piano_tracks(name: str, data_dir: Path) -> dict[str, list[PianoTrack]]:
    """A piano dataset's tracks by group (`<dataset>/<group>`), as they are scored and reported."""
    if name not in PIANO_DATASETS:
        known = ", ".join(PIANO_DATASETS)
        raise ValueError(f"Dataset {name!r} unknown for the piano (available: {known})")
    found = PIANO_DATASETS[name](data_dir)
    if not found and name == "no_piano":
        raise ValueError(f"Dataset {name} missing: {OWN_RECORDINGS}")
    if not found:
        raise ValueError(f"Dataset {name} missing: run `stickler fetch {name}` first")
    return grouped(name, found)


def fetch_dataset(name: str, data_dir: Path) -> int:
    """Downloads a dataset to `data_dir/<name>` (ENST: from Zenodo, then builds the
    evaluation mixes); returns the number of tracks."""
    if name == "mdb":
        return mdb.fetch(data_dir / "mdb")
    if name == "enst":
        return enst.fetch(data_dir / "enst")
    if name == "slakh_piano":
        return slakh_piano.fetch(data_dir / "slakh_piano")
    if name == "rwc_piano":
        return rwc_piano.fetch(data_dir / "rwc_piano")
    if name == "piano_mix":
        return piano_mix.fetch(REFERENCES_DIR, data_dir)
    if name == "no_piano":
        raise ValueError(f"{name} is made of own recordings: {OWN_RECORDINGS}")
    known = ", ".join((*DATASETS, *PIANO_DATASETS))
    raise ValueError(f"Dataset {name!r} unknown (available: {known})")


def setup_adapters(
    adapter: str | None,
    device: str = "cpu",
    adapters_root: Path = ADAPTERS_ROOT,
    *,
    progress: Progress | None = None,
    cancel: CancelToken | None = None,
) -> list[str]:
    """Sets up one adapter (or all with None) for cpu, rocm or cuda; returns the IDs.
    For rocm without an adapter given, only adapters with a ROCm declaration are set up.
    `progress` receives the steps `environment:<adapter>` and, for adapters with weights,
    `weights:<adapter>`; setting `cancel` kills the running `uv sync` or setup.py and raises
    Cancelled (see Step, CancelToken)."""
    if device not in adapters.SETUP_DEVICES:
        raise ValueError(f"device must be one of {adapters.SETUP_DEVICES}, not {device!r}")
    registry = adapters.discover(adapters_root)
    if adapter is not None and adapter not in registry:
        raise ValueError(f"Adapter {adapter!r} unknown (available: {', '.join(registry)})")
    if adapter:
        ids = [adapter]
    elif device == "rocm":
        ids = sorted(i for i, spec in registry.items() if adapters.rocm_config(spec))
    else:
        ids = sorted(registry)
    specs = [registry[i] for i in ids]
    plan: list[tuple[str, str | None]] = []
    for spec in specs:
        plan.append((f"environment:{spec.id}", spec.id))
        if adapters.needs_weights(spec):
            plan.append((f"weights:{spec.id}", spec.id))
    steps = _Steps(plan, progress, cancel)
    for spec in specs:
        python = steps.run(lambda s=spec: (adapters.setup_environment(s, device, cancel), False))
        if adapters.needs_weights(spec):
            steps.run(lambda s=spec, py=python: (adapters.setup_weights(s, py, cancel), False))
    return ids


def run_benchmark(
    config_path: Path = CONFIG,
    *,
    device: str | None = None,
    data_dir: Path = DATA_DIR,
    cache_dir: Path = CACHE_DIR,
    adapters_root: Path = ADAPTERS_ROOT,
    execute: bool = True,
    progress: runner.Progress | None = None,
    cancel: threading.Event | None = None,
    only: set[str] | None = None,
) -> list[runner.Record]:
    """Computes the matrix from the configuration; results end up in the cache.
    `only`: track ids to restrict the run to (e.g. what a rented GPU still has to compute)."""
    cfg = load_benchmark_config(config_path)
    registry = adapters.discover(adapters_root)
    for adapter in (*cfg.separators, *cfg.transcribers):
        if adapter in registry and registry[adapter].instrument != cfg.instrument:
            raise ValueError(
                f"{config_path.name} scores the {cfg.instrument}, "
                f"{adapter} is for the {registry[adapter].instrument}"
            )
    tracks = _tracks(cfg, data_dir, only)
    records = runner.run_matrix(
        tracks,
        cfg.separators,
        cfg.transcribers,
        registry,
        cache_dir,
        device=device or cfg.device,
        execute=execute,
        progress=progress,
        cancel=cancel,
        timeout=cfg.timeout,
        skip=cfg.skip,
    )
    if cfg.grid and execute:
        _track_beats(tracks, registry, cache_dir, device or cfg.device, execute=True)
    return records


def _track_beats(
    tracks: dict[str, list], registry: dict, cache_dir: Path, device: str, execute: bool
) -> dict[tuple[str, str], grid.BeatGrid | None]:
    """Beat This! beats of every track's mix (None where they are missing or failed)."""
    out: dict[tuple[str, str], grid.BeatGrid | None] = {}
    for name, ts in tracks.items():
        for t in ts:
            res = runner.cached_or_run(registry["beat_this"], t.mix, cache_dir, device, execute)
            if res.ok:
                raw = json.loads(res.output.read_text(encoding="utf-8"))
                out[(name, t.id)] = grid.BeatGrid(list(raw["beats"]), list(raw["downbeats"]))
            else:
                out[(name, t.id)] = None
    return out


def _tracks(cfg: BenchmarkConfig, data_dir: Path, only: set[str] | None) -> dict:
    if cfg.instrument == PIANO:
        loaded = {k: v for n in cfg.datasets for k, v in load_piano_tracks(n, data_dir).items()}
    else:
        loaded = {name: load_tracks(name, data_dir) for name in cfg.datasets}
    return {name: [t for t in ts if only is None or t.id in only] for name, ts in loaded.items()}


def missing_tracks(
    config_path: Path,
    *,
    data_dir: Path = DATA_DIR,
    cache_dir: Path = CACHE_DIR,
    adapters_root: Path = ADAPTERS_ROOT,
) -> list[str]:
    """Ids of the tracks with at least one job of the config that is not in the cache."""
    records = run_benchmark(
        config_path,
        data_dir=data_dir,
        cache_dir=cache_dir,
        adapters_root=adapters_root,
        execute=False,
    )
    return sorted({r.track for r in records if not r.ok})


def results_dir_for(config_path: Path) -> Path:
    """results/ for the default config, results/<config name>/ for any other."""
    if config_path.resolve() == CONFIG.resolve():
        return RESULTS_DIR
    return RESULTS_DIR / config_path.stem


def evaluate_benchmark(
    config_path: Path = CONFIG,
    *,
    device: str | None = None,
    data_dir: Path = DATA_DIR,
    cache_dir: Path = CACHE_DIR,
    adapters_root: Path = ADAPTERS_ROOT,
    results_dir: Path = RESULTS_DIR,
    only: set[str] | None = None,
    listening_dir: Path | None = None,
) -> list[dict]:
    """Scores the cached results (computes nothing); writes metrics.csv and summary.csv, and
    for the own songs corrected.csv once every listening spot is judged."""
    listening_dir = listening_dir or LISTENING_DIR
    cfg, tracks, records = _all_records(
        config_path,
        device=device,
        data_dir=data_dir,
        cache_dir=cache_dir,
        adapters_root=adapters_root,
        only=only,
    )
    if cfg.instrument == PIANO:
        rows = piano_bench.score_records(records, tracks, cfg.schemes, only=only)
        summary = piano_bench.summarize_songs(rows)
    else:
        all_schemes = load_schemes(CLASSES)
        schemes = {name: all_schemes[name] for name in cfg.schemes}
        rows = runner.score_records(records, tracks, schemes)
        summary = summarize(rows)
    write_csv(results_dir / "metrics.csv", rows)
    write_csv(results_dir / "summary.csv", summary)
    if cfg.datasets == ["own"]:  # the listening sample is drawn from the own songs
        corrected_scores(
            config_path,
            listening_dir=listening_dir,
            results_dir=results_dir,
            data_dir=data_dir,
            cache_dir=cache_dir,
            adapters_root=adapters_root,
        )
    return summary


def _all_records(
    config_path: Path,
    *,
    device: str | None,
    data_dir: Path,
    cache_dir: Path,
    adapters_root: Path,
    only: set[str] | None,
) -> tuple[BenchmarkConfig, dict, list[runner.Record]]:
    """The cached records of a config plus its fusions, votes, combos and grid variants. The
    piano's are those of all songs, whatever `only` says: its time offset is measured on them."""
    cfg = load_benchmark_config(config_path)
    if cfg.instrument == PIANO:
        only = None
    tracks = _tracks(cfg, data_dir, only)
    records = run_benchmark(
        config_path,
        device=device,
        data_dir=data_dir,
        cache_dir=cache_dir,
        adapters_root=adapters_root,
        execute=False,
        only=only,
    )
    if cfg.instrument == PIANO:
        if cfg.grid:
            registry = adapters.discover(adapters_root)
            beats = _track_beats(tracks, registry, cache_dir, cfg.device, execute=False)
            pipelines = grid.parse_pipelines(cfg.grid)
            records += piano_bench.written_records(records, pipelines, beats)
        return cfg, tracks, records
    all_schemes = load_schemes(CLASSES)
    # Fusions and combos name classes of the 5-class scheme; scored in every configured scheme.
    # Fusions first, so that combos can use them ("fusion+<name>").
    five = all_schemes["5"]
    fusions = fusion.parse_fusions(cfg.fusions, list(five.classes))
    records += fusion.fused_records(records, fusions, _class_of(five))
    votes = vote.parse_votes(cfg.votes)
    records += vote.vote_records(records, votes, five, runner.read_drum_notes)
    combos = combine.parse_combos(cfg.combos, all_schemes["5"])
    records += combine.combine_records(records, combos, all_schemes["5"], runner.read_drum_notes)
    if cfg.grid:
        beats = _track_beats(
            tracks, adapters.discover(adapters_root), cache_dir, cfg.device, execute=False
        )
        pipelines = grid.parse_pipelines(cfg.grid)
        records += grid.grid_records(
            records, pipelines, beats, runner.read_drum_notes, cfg.consensus, cfg.simplify
        )
    return cfg, tracks, records


ERROR_PIPELINES = ("none+adtof", "combo+quality")  # Fast and Quality


def error_breakdowns(
    config_path: Path = CONFIG,
    pipelines: tuple[str, ...] | list[str] = ERROR_PIPELINES,
    *,
    data_dir: Path = DATA_DIR,
    cache_dir: Path = CACHE_DIR,
    adapters_root: Path = ADAPTERS_ROOT,
    only: set[str] | None = None,
) -> dict[tuple[str, str, str], errors.Breakdown]:
    """(dataset, track, pipeline) → the categorised errors in the 5-class scheme, from the same
    records `evaluate_benchmark` scores (computes nothing)."""
    cfg, tracks, records = _all_records(
        config_path,
        device=None,
        data_dir=data_dir,
        cache_dir=cache_dir,
        adapters_root=adapters_root,
        only=only,
    )
    if cfg.instrument == PIANO:
        raise ValueError(f"{config_path.name}: the errors are broken down for the drums only")
    five = load_schemes(CLASSES)["5"]
    by_id = {(ds, t.id): t for ds, ts in tracks.items() for t in ts}
    found, out = set(), {}
    for r in records:
        label = f"{r.separator}+{r.transcriber}"
        if label not in pipelines:
            continue
        found.add(label)
        if not r.ok:
            where = f"{r.dataset}/{r.track}"
            raise RuntimeError(f"{label} on {where}: not computed, run `stickler run`")
        ref, est = runner.record_notes(r, by_id[(r.dataset, r.track)])
        out[(r.dataset, r.track, label)] = errors.categorise(
            onsets_from_notes(ref, five), onsets_from_notes(est, five)
        )
    if unknown := [p for p in pipelines if p not in found]:
        raise ValueError(f"not in {config_path.name}: {', '.join(unknown)}")
    return out


LISTENING_DIR = DATA_DIR / "own" / "_listening"  # sample, verdicts, snippets: never in git
OWN_CONFIG = PROJECT_ROOT / "config" / "own.yaml"
SAMPLE_PER_CLASS_SIDE = 10  # 5 classes x 2 sides x 10 = 100 spots (SPEC.md, "Release 3")
_SAMPLE_FIELDS = ["n", "song", "time", "class", "side", "pipelines"]


def draw_listening_sample(
    config_path: Path = OWN_CONFIG,
    pipelines: tuple[str, ...] | list[str] = ERROR_PIPELINES,
    *,
    listening_dir: Path = LISTENING_DIR,
    per_class_side: int = SAMPLE_PER_CLASS_SIDE,
    seed: int = errors.SEED,
    data_dir: Path = DATA_DIR,
    cache_dir: Path = CACHE_DIR,
    adapters_root: Path = ADAPTERS_ROOT,
) -> list[errors.Spot]:
    """Draws the spots to judge by ear from the errors of the pipelines and writes sample.csv.
    Drawn once: a second call refuses, so the sample can never be redrawn after listening."""
    path = listening_dir / "sample.csv"
    if path.exists():
        raise RuntimeError(f"the sample is already drawn ({path}); it is never redrawn")
    found = error_breakdowns(
        config_path,
        pipelines,
        data_dir=data_dir,
        cache_dir=cache_dir,
        adapters_root=adapters_root,
    )
    sample = errors.draw_sample(errors.spots(found), per_class_side, seed)
    rows = [
        {
            "n": n,
            "song": s.song,
            "time": s.time,
            "class": s.cls,
            "side": s.side,
            "pipelines": "|".join(sorted(s.pipelines)),
        }
        for n, s in enumerate(sample, 1)
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=_SAMPLE_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return sample


def load_listening_sample(listening_dir: Path = LISTENING_DIR) -> list[errors.Spot]:
    """The drawn sample in its order (empty if none is drawn yet)."""
    path = listening_dir / "sample.csv"
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return [
            errors.Spot(
                r["song"],
                float(r["time"]),
                r["class"],
                r["side"],
                frozenset(r["pipelines"].split("|")),
            )
            for r in csv.DictReader(f)
        ]


def _song_audio(
    song: str, data_dir: Path, cache_dir: Path, adapters_root: Path
) -> tuple[np.ndarray, np.ndarray]:
    """Mix and cached Demucs drum stem of an own song, mono at listen.SR."""
    track = next((t for t in load_tracks("own", data_dir) if t.id == song), None)
    if track is None:
        raise ValueError(f"unknown own song {song!r}")
    spec = adapters.discover(adapters_root)[DRUM_TRACK_SEPARATOR]
    res = runner.cached_or_run(spec, track.mix, cache_dir, "auto", False)
    if not res.ok:
        raise RuntimeError(
            f"{song}: no cached drum stem, run `stickler run --config config/own.yaml` first"
        )
    return audio.load_mono(track.mix, listen.SR), audio.load_mono(res.output, listen.SR)


def corrected_scores(
    config_path: Path = OWN_CONFIG,
    pipelines: tuple[str, ...] | list[str] = ERROR_PIPELINES,
    *,
    listening_dir: Path = LISTENING_DIR,
    results_dir: Path = RESULTS_DIR / "own",
    data_dir: Path = DATA_DIR,
    cache_dir: Path = CACHE_DIR,
    adapters_root: Path = ADAPTERS_ROOT,
) -> list[dict] | None:
    """Measured and corrected F1 per pipeline and class (errors.correct), written to
    corrected.csv. None until every spot of the sample is judged: no interim results."""
    sample = load_listening_sample(listening_dir)
    verdicts = load_verdicts(listening_dir)
    if not sample or any(n not in verdicts for n in range(1, len(sample) + 1)):
        return None
    found = error_breakdowns(
        config_path, pipelines, data_dir=data_dir, cache_dir=cache_dir, adapters_root=adapters_root
    )
    classes = list(load_schemes(CLASSES)["5"].classes)
    pooled = errors.pool(
        [
            {"pipeline": label, **row}
            for (_, _, label), b in found.items()
            for row in errors.count_rows(b, classes)
        ]
    )
    judged = [(spot, verdicts[n]) for n, spot in enumerate(sample, 1)]
    rows = []
    for label in pipelines:
        counts = {
            r["class"]: evaluate.PRF(
                tp=r["tp"],
                fp=r["invented"] + r["off_time"] + r["confused_est"],
                fn=r["missed"] + r["off_time"] + r["confused_ref"],
            )
            for r in pooled
            if r["pipeline"] == label
        }
        for cls, c in errors.correct(counts, judged, label).items():
            rows.append({"pipeline": label, "class": cls, **dataclasses.asdict(c)})
    write_csv(results_dir / "corrected.csv", rows)
    return rows


def finale(
    config_path: Path = OWN_CONFIG,
    pipelines: tuple[str, ...] | list[str] = ERROR_PIPELINES,
    *,
    listening_dir: Path = LISTENING_DIR,
    results_dir: Path = RESULTS_DIR / "own",
    data_dir: Path = DATA_DIR,
    cache_dir: Path = CACHE_DIR,
    adapters_root: Path = ADAPTERS_ROOT,
) -> str | None:
    """The showdown of the pipelines with measured and corrected F1, and the badge collection;
    None until every spot is judged."""
    rows = corrected_scores(
        config_path,
        pipelines,
        listening_dir=listening_dir,
        results_dir=results_dir,
        data_dir=data_dir,
        cache_dir=cache_dir,
        adapters_root=adapters_root,
    )
    if rows is None:
        return None
    return f"{rewards.showdown(rows)}\n\n{rewards.collection(_earned(listening_dir))}"


def listening_snippet(
    song: str,
    time: float,
    out: Path,
    *,
    data_dir: Path = DATA_DIR,
    cache_dir: Path = CACHE_DIR,
    adapters_root: Path = ADAPTERS_ROOT,
    loop: bool = False,
) -> Path:
    """Writes the snippet for judging the spot at `time` seconds of an own song by ear (see
    stickler.listen), or with `loop` only the spot, to be played in a loop. Uses the cached
    Demucs drum stem; never runs a model."""
    mix, stem = _song_audio(song, data_dir, cache_dir, adapters_root)
    render = listen.render_loop if loop else listen.render
    return listen.write(out, render(mix, stem, time))


@dataclass(frozen=True)
class ListeningSpot:
    n: int  # 1-based position in the sample
    total: int
    spot: errors.Spot
    question: str  # blind: names the drum, never who claims the hit
    snippet: Path  # the passage, plain then with the click
    loop: Path  # just the spot, with the click, for a loop


def load_verdicts(listening_dir: Path = LISTENING_DIR) -> dict[int, str]:
    """Spot number → "yes" / "no" / "unclear", as judged so far."""
    path = listening_dir / "verdicts.csv"
    if not path.exists():
        return {}
    with path.open(newline="", encoding="utf-8") as f:
        return {int(r["n"]): r["verdict"] for r in csv.DictReader(f)}


def record_verdict(
    n: int, verdict: str, *, listening_dir: Path = LISTENING_DIR, now: datetime | None = None
) -> list[str]:
    """Appends the owner's answer for spot `n` to verdicts.csv and records that a spot was
    judged (without the answer); returns the banners of newly earned badges."""
    if verdict not in listen.VERDICTS:
        raise ValueError(f"verdict must be one of {', '.join(listen.VERDICTS)}, got {verdict!r}")
    path = listening_dir / "verdicts.csv"
    new = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if new:
            writer.writerow(["n", "verdict"])
        writer.writerow([n, verdict])
    return record_listening_event("judged", listening_dir=listening_dir, now=now)


def _listening_events(listening_dir: Path) -> list[rewards.Event]:
    path = listening_dir / "events.csv"
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return [
            rewards.Event(datetime.fromisoformat(r["when"]), r["kind"]) for r in csv.DictReader(f)
        ]


def _earned(listening_dir: Path) -> dict[str, datetime]:
    total = len(load_listening_sample(listening_dir))
    return rewards.earned(_listening_events(listening_dir), total)


def record_listening_event(
    kind: str, *, listening_dir: Path = LISTENING_DIR, now: datetime | None = None
) -> list[str]:
    """Logs a listening event to events.csv (when and what, never an answer: the badges must
    not bias the verdicts) and returns the banners of badges it earned."""
    if kind not in get_args(rewards.EventKind):
        raise ValueError(f"unknown listening event {kind!r}")
    before = _earned(listening_dir)
    path = listening_dir / "events.csv"
    new = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if new:
            writer.writerow(["when", "kind"])
        writer.writerow([(now or datetime.now()).isoformat(timespec="seconds"), kind])
    after = _earned(listening_dir)
    return [rewards.banner(b) for b in rewards.BADGES if b.name in after and b.name not in before]


def badge_collection(*, listening_dir: Path = LISTENING_DIR) -> str:
    """The badges earned so far (the others stay a mystery)."""
    return rewards.collection(_earned(listening_dir))


def next_listening_spot(
    *,
    listening_dir: Path = LISTENING_DIR,
    data_dir: Path = DATA_DIR,
    cache_dir: Path = CACHE_DIR,
    adapters_root: Path = ADAPTERS_ROOT,
) -> ListeningSpot | None:
    """The first spot without a verdict, with its snippet and loop written (None when all are
    judged). Draws the sample on the first start."""
    sample = load_listening_sample(listening_dir) or draw_listening_sample(
        listening_dir=listening_dir,
        data_dir=data_dir,
        cache_dir=cache_dir,
        adapters_root=adapters_root,
    )
    done = load_verdicts(listening_dir)
    n = next((k for k in range(1, len(sample) + 1) if k not in done), None)
    if n is None:
        return None
    spot = sample[n - 1]
    snippet = listening_dir / "snippets" / f"{n:03d}.wav"
    loop = listening_dir / "snippets" / f"{n:03d}-loop.wav"
    if not (snippet.exists() and loop.exists()):
        mix, stem = _song_audio(spot.song, data_dir, cache_dir, adapters_root)
        listen.write(snippet, listen.render(mix, stem, spot.time))
        listen.write(loop, listen.render_loop(mix, stem, spot.time))
    return ListeningSpot(n, len(sample), spot, listen.QUESTIONS[spot.cls], snippet, loop)


def play(path: Path, *, loop: bool = False, half_speed: bool = False) -> subprocess.Popen:
    """Starts playing a WAV with ffplay (no window); the caller waits for or stops it."""
    cmd = ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"]
    if loop:
        cmd += ["-loop", "0"]
    if half_speed:
        cmd += ["-af", "atempo=0.5"]
    return subprocess.Popen([*cmd, str(path)])


def error_breakdown(
    config_path: Path = CONFIG,
    pipelines: tuple[str, ...] | list[str] = ERROR_PIPELINES,
    *,
    results_dir: Path = RESULTS_DIR,
    data_dir: Path = DATA_DIR,
    cache_dir: Path = CACHE_DIR,
    adapters_root: Path = ADAPTERS_ROOT,
    only: set[str] | None = None,
) -> list[dict]:
    """Writes errors.csv (per track, pipeline and class) and returns the counts summed over the
    tracks, per pipeline and class."""
    found = error_breakdowns(
        config_path,
        pipelines,
        data_dir=data_dir,
        cache_dir=cache_dir,
        adapters_root=adapters_root,
        only=only,
    )
    classes = list(load_schemes(CLASSES)["5"].classes)
    rows = [
        {"dataset": ds, "track": track, "pipeline": label, **row}
        for (ds, track, label), b in found.items()
        for row in errors.count_rows(b, classes)
    ]
    write_csv(results_dir / "errors.csv", rows)
    return errors.pool(rows)


def _class_of(scheme) -> dict[int, str]:
    """Every GM pitch the scheme knows → its class (the activation labels of any transcriber)."""
    return {p: cls for cls, pitches in scheme.classes.items() for p in pitches}


@dataclass
class TuneReport:
    inputs: list[str]
    tracks: int
    default: dict  # class → fusion.Tuned for the transcriber's defaults on inputs[0]
    tuned: dict  # class → fusion.Tuned
    transcriber: str = "adtof"

    def yaml(self, name: str) -> str:
        lines = [
            "fusions:",
            f"  {name}:",
            f"    inputs: [{', '.join(self.inputs)}]",
        ]
        if self.transcriber != fusion.TRANSCRIBER:
            lines.append(f"    transcriber: {self.transcriber}")
        lines.append("    classes:")
        for cls, t in self.tuned.items():
            weights = ", ".join(f"{w:g}" if w != int(w) else f"{w:.1f}" for w in t.weights)
            lines.append(f"      {cls}: {{weights: [{weights}], threshold: {t.threshold:g}}}")
        return "\n".join(lines) + "\n"


def tune_fusion(
    config_paths: list[Path],
    inputs: list[str],
    *,
    transcriber: str = "adtof",
    data_dir: Path = DATA_DIR,
    cache_dir: Path = CACHE_DIR,
    adapters_root: Path = ADAPTERS_ROOT,
    step: float = 0.25,
    thresholds: list[float] | None = None,
) -> TuneReport:
    """Tunes fusion weights and thresholds per class on the transcriber's cached runs (its
    activations) of the given configs (use tuning data only, e.g. MDB and ENST; keep the own
    songs for the final check)."""
    if transcriber not in fusion.DEFAULT_THRESHOLDS:
        raise ValueError(f"no thresholds known for {transcriber}: it saves no activations")
    five = load_schemes(CLASSES)["5"]
    samples = []
    for path in config_paths:
        cfg = load_benchmark_config(path)
        if cfg.instrument == PIANO:
            raise ValueError(f"{path.name}: only the drums' thresholds can be tuned")
        tracks = {name: load_tracks(name, data_dir) for name in cfg.datasets}
        records = run_benchmark(
            path, data_dir=data_dir, cache_dir=cache_dir, adapters_root=adapters_root, execute=False
        )
        samples += fusion.samples_from_records(records, tracks, inputs, five, transcriber)
    if not samples:
        raise ValueError(
            f"no tracks with {transcriber} activations for all inputs: run {transcriber} first"
        )
    labels, class_of = list(samples[0].labels), _class_of(five)
    first = tuple(1.0 if i == 0 else 0.0 for i in range(len(inputs)))
    default = fusion.score_params(
        samples,
        labels,
        class_of,
        {
            c: fusion.ClassParams(first, t)
            for c, t in fusion.DEFAULT_THRESHOLDS[transcriber].items()
        },
    )
    grid = thresholds or [round(0.02 + 0.02 * i, 2) for i in range(30)]  # 0.02 … 0.60
    tuned = fusion.tune(
        samples, labels, class_of, weights=fusion.weight_grid(len(inputs), step), thresholds=grid
    )
    return TuneReport(list(inputs), len(samples), default, tuned, transcriber)


def write_report(config_paths: list[Path] | None = None, results_dir: Path = RESULTS_DIR) -> Path:
    """Writes `report.html` into `results_dir` from the available summary.csv files and
    returns its path. Without `config_paths`: the default config plus every subfolder of
    `results_dir` that has a summary.csv; otherwise the given configs' result folders."""
    if config_paths is None:
        folders = {"default": results_dir}
        folders.update({p.name: p for p in sorted(results_dir.glob("*/")) if p.is_dir()})
    else:
        folders = {}
        for p in config_paths:
            is_default = p.resolve() == CONFIG.resolve()
            folders["default" if is_default else p.stem] = (
                results_dir if is_default else results_dir / p.stem
            )
    configs = {
        name: report.read_summary(folder / "summary.csv")
        for name, folder in folders.items()
        if (folder / "summary.csv").is_file()
    }
    corrected = {
        name: report.read_corrected(folder / "corrected.csv")
        for name, folder in folders.items()
        if (folder / "corrected.csv").is_file()
    }
    path = results_dir / "report.html"
    results_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(report.render(configs, corrected), encoding="utf-8")
    return path


def run_doctor(
    adapters_root: Path = ADAPTERS_ROOT, data_dir: Path = DATA_DIR
) -> list[doctor.Check]:
    """Checks GPU, adapters, weights, Hugging Face login, MuseScore and datasets."""
    return doctor.run_all(adapters_root, data_dir)


@dataclass(frozen=True)
class AlignReport:
    song: str
    title: str
    passed: bool
    quality: dict
    reasons: list[str]
    excluded_seconds: float  # excluded duration within the song
    click: (
        Path | None
    )  # check WAV: recording on the left, clicks on the reference notes on the right
    error: str | None = None
    approved_by_ear: str | None = None  # owner overrode failed checks after listening


CLICK_SR = 22050  # clicks go up to 2800 Hz (audio.CLICK_FREQ)


def _click_track(song: own.Song, notes: list[tuple[float, int]]) -> Path:
    mix = audio.load_mono(song.audio, sr=CLICK_SR)
    clicks = audio.clicks([(t, align._group(p)) for t, p in notes], len(mix), CLICK_SR)
    stereo = np.stack([0.7 * mix, clicks], axis=1)
    return audio.write_wav(song.dir / "click.wav", stereo, CLICK_SR)


# Fuller than the listening clicks: those sat about 3 dB under a song (owner, 2026-11-15)
PLAYBACK_CLICK = {"seconds": 0.06, "decay": 50.0, "peak": 1.4}
# How far the clicks stand out over the song at its hits: Eye of the Tiger's level, which the
# owner liked; louder or quieter songs get the same distance (owner, 2026-11-15)
CLICK_OVER_SONG_DB = 4.0


def render_hits(transcription: SongTranscription, dest: Path) -> Path:
    """The detected hits as a mono WAV as long as the song: one click per hit, pitched for
    kick, snare/toms and cymbals, set CLICK_OVER_SONG_DB above the song where its hits are (one
    level per song); where clicks pile up they are limited softly (tanh), never clipped. The app
    mixes it with the song."""
    length = round(audio.duration(transcription.audio) * CLICK_SR)
    hits = [(t, align._group(pitch)) for t, pitch, _ in transcription.hits]
    dest.parent.mkdir(parents=True, exist_ok=True)
    raw = audio.clicks(hits, length, CLICK_SR, **PLAYBACK_CLICK)
    song = audio.load_mono(transcription.audio, CLICK_SR)
    times = [t for t, _ in hits]
    gain = audio.click_gain(song, raw, times, CLICK_SR, over_db=CLICK_OVER_SONG_DB)
    return audio.write_wav(dest, np.tanh(raw * gain), CLICK_SR)


def render_notes(transcription: PianoTranscription, dest: Path) -> Path:
    """The detected piano notes as a mono WAV as long as the song: a plain, fading tone per
    note, as loud as it was struck, held as long as the key or the pedal, set CLICK_OVER_SONG_DB
    above the song where its notes are, as render_hits does, and limited softly."""
    length = round(audio.duration(transcription.audio) * CLICK_SR)
    raw = audio.tones(piano.sounding(transcription.notes, transcription.pedal), length, CLICK_SR)
    dest.parent.mkdir(parents=True, exist_ok=True)
    song = audio.load_mono(transcription.audio, CLICK_SR)
    times = [n.onset for n in transcription.notes]
    gain = audio.click_gain(song, raw, times, CLICK_SR, over_db=CLICK_OVER_SONG_DB)
    return audio.write_wav(dest, np.tanh(raw * gain), CLICK_SR)


def _stem_and_beats(
    song: own.Song, registry: dict, cache_dir: Path, device: str, flag: bool
) -> tuple[np.ndarray, np.ndarray, dict] | str:
    """The song's cached Demucs stem and Beat This! beats as (frame times, band flux, the beats'
    JSON), or the error of the step that failed. `flag` is cached_or_run's last argument."""
    stem = runner.cached_or_run(registry["demucs"], song.audio, cache_dir, device, flag)
    beats = runner.cached_or_run(registry["beat_this"], song.audio, cache_dir, device, flag)
    for step in (stem, beats):
        if not step.ok:
            return step.error
    times, flux = onsets.band_flux(audio.load_mono(stem.output), 22050)
    return times, flux, json.loads(beats.output.read_text(encoding="utf-8"))


def _align_song(song: own.Song, registry: dict, cache_dir: Path, device: str) -> AlignReport:
    if not song.score.exists():
        return AlignReport(
            song.id, song.title, False, {}, [], 0.0, None, f"Score missing: {song.score}"
        )
    heard = _stem_and_beats(song, registry, cache_dir, device, True)
    if isinstance(heard, str):
        return AlignReport(song.id, song.title, False, {}, [], 0.0, None, heard)
    times, flux, grid = heard
    score = align.read_score(song.score)
    result = align.align(score, np.array(grid["beats"]), times, flux, song.exclude)
    notes = [
        (float(t), p)
        for t, (_, p) in zip(result.mapped_times, score.notes, strict=True)
        if not np.isnan(t) and not any(a <= t < b for a, b in result.excluded)
    ]
    q = result.quality
    info = ["excluded_strong", "score_unmatched"]
    quality = {k: round(getattr(q, k), 4) for k in [*align.THRESHOLDS, *info]}
    own.save_alignment(
        song,
        notes=notes,
        excluded=result.excluded,
        quality=quality,
        reasons=q.reasons,
        shift=result.shift,
        approved_by_ear=song.approved_by_ear,
    )
    end = audio.duration(song.audio)
    excluded_seconds = sum(min(b, end) - a for a, b in result.excluded if a < end)
    return AlignReport(
        song.id,
        song.title,
        q.passed or bool(song.approved_by_ear),
        quality,
        q.reasons,
        excluded_seconds,
        _click_track(song, notes),
        approved_by_ear=song.approved_by_ear if not q.passed else None,
    )


def align_songs(
    song: str | None = None,
    *,
    references_dir: Path | None = None,
    data_dir: Path = DATA_DIR,
    cache_dir: Path = CACHE_DIR,
    adapters_root: Path = ADAPTERS_ROOT,
    device: str = "auto",
) -> list[AlignReport]:
    """Lays the notes of own songs onto the recordings and checks the quality (Demucs stem and
    Beat This! beats come from the cache). Only passed songs go into the benchmark."""
    found = own.songs(references_dir or REFERENCES_DIR, data_dir)
    if song is not None:
        found = [s for s in found if s.id == song]
        if not found:
            raise ValueError(f"Song {song!r} unknown (references/own/{song}.yaml missing)")
    registry = adapters.discover(adapters_root)
    return [_align_song(s, registry, cache_dir, device) for s in found]


@dataclass(frozen=True)
class BarLineReport:
    """One own song's bar lines: the score's against the sheet's (stickler.barlines). `fit`
    is the sheet's (notation.bar_layout), `downbeats` the beat tracker's downbeats as they
    are. A song counts in a sum only if `usable`; `reason` says why it is not."""

    song: str
    title: str
    usable: bool
    reason: str | None = None
    meters: tuple[str, ...] = ()  # the score's time signatures in order of appearance
    bars: int = 0  # reference bar lines that could be compared
    fit: barlines.Fit | None = None
    downbeats: barlines.Fit | None = None
    other_lengths: int = 0  # bars of the sheet that have another length than the usual one


def _bar_lines_song(song: own.Song, registry: dict, cache_dir: Path) -> BarLineReport:
    def unusable(reason: str, **known) -> BarLineReport:
        return BarLineReport(song.id, song.title, False, reason, **known)

    if not song.score.exists():
        return unusable(f"Score missing: {song.score}")
    heard = _stem_and_beats(song, registry, cache_dir, "auto", False)
    if isinstance(heard, str):
        return unusable(heard)
    times, flux, grid = heard
    beats, downbeats = list(grid["beats"]), list(grid["downbeats"])
    score = align.read_score(song.score)
    score = align.on_beat_level(score, barlines.beat_quarters(score))
    result = align.align(score, np.array(beats), times, flux, song.exclude)
    ref = barlines.reference(score, result)
    beats, ones = one_level(beats, downbeats)  # as the sheet has them
    lines, other = barlines.sheet_lines(beats, ones)
    known = {
        "meters": tuple(f"{n}/{d}" for n, d in dict.fromkeys(score.meters)),
        "bars": len(ref),
        "fit": barlines.fit(ref, lines, result.excluded),
        "downbeats": barlines.fit(ref, downbeats, result.excluded),
        "other_lengths": other,
    }
    if not (result.quality.passed or song.approved_by_ear):
        return unusable("the notes could not be laid onto the recording", **known)
    if len(ref) < barlines.MIN_BARS:
        return unusable("too few bar lines could be laid onto the recording", **known)
    if not barlines.same_beat_level(score, beats):
        return unusable("the beat tracker counts another beat than the score", **known)
    return BarLineReport(song.id, song.title, True, None, **known)


def bar_lines(
    song: str | None = None,
    *,
    references_dir: Path | None = None,
    data_dir: Path = DATA_DIR,
    cache_dir: Path = CACHE_DIR,
    adapters_root: Path = ADAPTERS_ROOT,
) -> list[BarLineReport]:
    """How well the sheet's bar lines meet those of the own songs' scores (SPEC.md "Bars
    follow the downbeats"). The Demucs stem and the Beat This! beats come from the cache;
    nothing is run. In compound time the score is laid on its dotted-quarter beat."""
    found = own.songs(references_dir or REFERENCES_DIR, data_dir)
    if song is not None:
        found = [s for s in found if s.id == song]
        if not found:
            raise ValueError(f"Song {song!r} unknown (references/own/{song}.yaml missing)")
    registry = adapters.discover(adapters_root)
    return [_bar_lines_song(s, registry, cache_dir) for s in found]


@dataclass(frozen=True)
class Step:
    """One step of an analysis, reported as `started`, then `done`. A separation that reports
    how far it is gets more `started` reports between them, each with its `share`. All steps of
    a call are planned before the first one starts, so `total` never changes. Ids are stable and
    not translated: separate, transcribe, beats, engrave, pdf."""

    id: str
    index: int  # 1-based
    total: int
    state: str  # "started" or "done"
    cached: bool = False  # done without computing anything
    adapter: str | None = None  # the model that runs, for model steps
    share: float | None = None  # 0 to 1: how much of a running separation is done, as it says


Progress = Callable[[Step], None]

# Set from any thread to stop an analysis: the running model's process group is killed and the
# call raises Cancelled; a cancelled step leaves no cache entry behind.
CancelToken = adapters.CancelToken
Cancelled = adapters.Cancelled


class SetupMissing(RuntimeError):
    """Models an analysis needs are not set up (environment or weights missing)."""

    def __init__(self, missing: list[str]):
        self.adapters = missing
        commands = "; ".join(f"stickler setup --adapter {a}" for a in missing)
        super().__init__(f"not set up: {', '.join(missing)} → {commands}")


# `device` for the graphics card where it helps: the separators (gpu.ADAPTERS) run on it, the other
# models on the CPU, where they take seconds (SPEC.md, module `graphics-card`).
GRAPHICS = "graphics"


def model_device(adapter: str, device: str) -> str:
    """What `device` means for one adapter."""
    if device != GRAPHICS:
        return device
    return "gpu" if adapter in gpu.ADAPTERS else "cpu"


def default_device() -> str:
    """The command line's device when none is given: a Mac's graphics chip needs no further
    download, so the separators run on it."""
    card = gpu.card()
    return GRAPHICS if card is not None and card.kind == "apple" else "auto"


def _not_set_up(plan: _Analysis, registry: dict, device: str) -> list[str]:
    """The planned adapters that cannot run yet. Adapters missing from the registry are not
    listed: setup cannot fix a missing folder."""
    planned = dict.fromkeys(adapter for _, adapter in plan.steps if adapter in registry)
    return [a for a in planned if adapters.missing_setup(registry[a], model_device(a, device))]


def mode_ready(
    mode: str = DEFAULT_MODE,
    *,
    drums: bool = False,
    device: str = "auto",
    adapters_root: Path = ADAPTERS_ROOT,
) -> list[str]:
    """The adapters of `mode` that are not set up yet, in the order they run (empty: ready).
    `drums`: also the separator a drum track needs (transcribe_song's `drums`). "piano": the
    piano's models (transcribe_piano), which no drum mode asks for."""
    registry = adapters.discover(adapters_root)
    pipeline = PIANO_PIPELINE if mode == PIANO else None
    return _not_set_up(_analysis(pipeline, mode, drums, registry), registry, device)


class _Steps:
    """Runs planned steps in order, reports them to `progress` and stops before the next step
    once `cancel` is set."""

    def __init__(
        self,
        plan: list[tuple[str, str | None]],
        progress: Progress | None,
        cancel: CancelToken | None,
    ):
        self.plan, self.progress, self.cancel, self.done = plan, progress, cancel, 0

    def run[T](self, work: Callable[[], tuple[T, bool]]) -> T:
        """Runs the next planned step; `work` returns its value and whether it was cached."""
        step_id, adapter = self.plan[self.done]
        if self.cancel is not None and self.cancel.is_set():
            raise Cancelled(f"{step_id}: cancelled")
        self.done += 1
        self._report(step_id, adapter, "started", False)
        value, cached = work()
        self._report(step_id, adapter, "done", cached)
        return value

    def share(self, share: float) -> None:
        """The running step is `share` (0 to 1) done."""
        step_id, adapter = self.plan[self.done - 1]
        self._report(step_id, adapter, "started", False, share)

    def _report(
        self,
        step_id: str,
        adapter: str | None,
        state: str,
        cached: bool,
        share: float | None = None,
    ) -> None:
        if self.progress is not None:
            step = Step(step_id, self.done, len(self.plan), state, cached, adapter, share)
            self.progress(step)


@dataclass(frozen=True)
class SongTranscription:
    audio: Path
    pipeline: str  # the mode ("fast", "quality") or "separator+transcriber"
    stem: Path | None  # separated drum track; None if nothing was separated
    beats: list[float]
    downbeats: list[float]
    hits: list[tuple[float, int, int]]  # (seconds, GM pitch, velocity)
    # (seconds, GM pitch) of the hits the model was not sure of: ADTOF's on the mix, by the
    # activations it saved (certainty.py); none from other models or older analyses
    uncertain: frozenset[tuple[float, int]] = frozenset()


BarTime = notation.BarTime  # one song bar: start, end (seconds), number of its written bar


@dataclass(frozen=True)
class SongInfo:
    title: str  # from the tags, else the file name
    artist: str  # "" without a tag
    seconds: float


def song_info(path: Path) -> SongInfo:
    """What a window shows about a song before analysing it; RuntimeError if ffprobe cannot
    read the file."""
    found = audio.tags(path)
    return SongInfo(found.get("title") or path.stem, found.get("artist", ""), audio.duration(path))


NOTATION_STYLES = notation.STYLES  # how drums are written (SPEC.md "Notation after Gould")


@dataclass(frozen=True)
class Corrections:
    """The reader's fixes to a detected beat grid (notation.corrected_grid); the hits never
    change. `tempo`: "half", "normal" or "double"; `beats_per_bar` overrides the detected
    meter; `first_downbeat` (1-based, on the corrected beats) is the first "one", the beats
    before it form the pickup. `simplify` and `repeats` as in notate. `divided_in` (2 or 3)
    says what a beat divides in, instead of the detection: three is compound time (SPEC.md
    "Compound time")."""

    tempo: str = "normal"
    beats_per_bar: int | None = None
    first_downbeat: int | None = None
    simplify: bool = True
    repeats: bool = True
    divided_in: int | None = None

    def __post_init__(self) -> None:  # fail before any model runs
        if self.tempo not in notation.TEMPOS:
            raise ValueError(f"tempo must be one of {notation.TEMPOS}, not {self.tempo!r}")
        for name in ("beats_per_bar", "first_downbeat"):
            value = getattr(self, name)
            if value is not None and value < 1:
                raise ValueError(f"{name} must be at least 1, not {value}")
        if self.divided_in not in notation.DIVISIONS_IN:
            raise ValueError(
                f"divided_in must be one of {notation.DIVISIONS_IN}, not {self.divided_in!r}"
            )


@dataclass(frozen=True)
class Notation:
    musicxml: Path
    pdf: Path | None
    pdf_error: str | None  # why there is no PDF (MuseScore missing or failed)
    transcription: SongTranscription | PianoTranscription  # as the instrument was heard
    bars: list[BarTime] = field(default_factory=list)  # every song bar in played order
    tempo: int = 0  # beats per minute, as written (0: not engraved)
    meter: tuple[int, int] = (4, 4)  # time signature, as written
    first_downbeat: int = 1  # the beat (1-based, on the corrected beats) that is the first one
    # why the sheet holds no note (SPEC.md "Say why a sheet is empty"): "no_drums" (no hit was
    # heard) or "no_beat" (hits, but no beat grid to write them on), for the piano "no_piano"
    # (no note was heard, or too few) or "no_beat"; None: a sheet with notes
    empty: str | None = None
    dotted: bool = False  # compound time: the written beat (of `tempo`) is a dotted quarter
    beats_per_bar: int = 4  # on the corrected beats, which the corrections count (not `meter`)
    # The sheet's MusicXML with an id "uncertain-n" on every note the model was not sure of
    # (notation.Engraving.marked), for the screen only: the file at `musicxml` never has them.
    # None: no note is uncertain, or nothing is known about it.
    marked: str | None = None


def empty_reason(heard: SongTranscription, written: int) -> str | None:
    """Why `written` notes is none, or None when there are some."""
    if written:
        return None
    return "no_beat" if heard.hits else "no_drums"


def _parse_pipeline(pipeline: str, registry: dict) -> tuple[str, str]:
    parts = pipeline.split("+")
    if len(parts) != 2:
        raise ValueError(f"pipeline must look like 'separator+transcriber', got {pipeline!r}")
    sep, tr = parts
    if sep != "none" and (sep not in registry or registry[sep].stage != "separators"):
        raise ValueError(f"pipeline: unknown separator {sep!r}")
    if tr not in registry or registry[tr].stage != "transcribers":
        raise ValueError(f"pipeline: unknown transcriber {tr!r}")
    if sep == "none" and registry[tr].needs_stem:
        raise ValueError(f"pipeline: {tr} needs a separated drum stem, not the mix")
    adapters.check_pair(None if sep == "none" else registry[sep], registry[tr])
    return sep, tr


def _result(step: adapters.AdapterResult) -> Path:
    if not step.ok:
        raise RuntimeError(step.error or "adapter failed")
    return step.output


@dataclass(frozen=True)
class _Analysis:
    """What a transcription will run, worked out before anything starts."""

    parts: dict[str, tuple[str, ...]]  # pipeline label → the classes it provides
    pairs: dict[str, tuple[str, str]]  # pipeline label → (separator, transcriber)
    separators: list[str]  # in order, without "none"; the drum track separator if requested
    steps: list[tuple[str, str | None]]


def _analysis(pipeline: str | None, mode: str, drums: bool, registry: dict) -> _Analysis:
    if pipeline is not None:
        parts = {pipeline: ALL_CLASSES}
    elif mode in MODES:
        parts = MODES[mode]
    else:
        raise ValueError(f"unknown mode {mode!r} (available: {', '.join(MODES)})")
    pairs = {label: _parse_pipeline(label, registry) for label in parts}
    separators = list(dict.fromkeys(sep for sep, _ in pairs.values() if sep != "none"))
    steps: list[tuple[str, str | None]] = [("separate", sep) for sep in separators]
    steps += [("transcribe", tr) for _, tr in pairs.values()]
    if drums and not separators:
        separators.append(DRUM_TRACK_SEPARATOR)
        steps.append(("separate", DRUM_TRACK_SEPARATOR))
    steps.append(("beats", "beat_this"))
    return _Analysis(parts, pairs, separators, steps)


def _planned(
    pipeline: str | None, mode: str, drums: bool, registry: dict, device: str
) -> _Analysis:
    """The analysis to run, once every model it needs is set up (else SetupMissing)."""
    plan = _analysis(pipeline, mode, drums, registry)
    if missing := _not_set_up(plan, registry, device):
        raise SetupMissing(missing)
    return plan


def transcribe_song(
    audio_path: Path,
    pipeline: str | None = None,
    *,
    mode: str = DEFAULT_MODE,
    drums: bool = False,
    device: str = "auto",
    cache_dir: Path = CACHE_DIR,
    adapters_root: Path = ADAPTERS_ROOT,
    progress: Progress | None = None,
    cancel: CancelToken | None = None,
) -> SongTranscription:
    """Separation, transcription and beat tracking for one song (cached like the benchmark).
    `pipeline` ("separator+transcriber") overrides `mode`. In a mode with several parts, each
    part provides its classes; hits outside the five classes come from the first part.
    `drums`: also separate the drums if the mode itself does not (for the drum track export).
    `progress` receives every step as it starts and ends (see Step); setting `cancel` stops
    the call with Cancelled. Raises SetupMissing before anything runs if a model is not set
    up."""
    registry = adapters.discover(adapters_root)
    plan = _planned(pipeline, mode, drums, registry, device)
    steps = _Steps(plan.steps, progress, cancel)
    return _transcribe(audio_path, pipeline or mode, plan, registry, steps, device, cache_dir)


def _planned_piano(audio_path: Path, registry: dict, device: str, cache_dir: Path) -> _Analysis:
    """The piano's analysis to run. A song whose results are all there (a restored backup)
    needs no model set up."""
    plan = _analysis(PIANO_PIPELINE, PIANO, False, registry)
    missing = _not_set_up(plan, registry, device)
    if missing:
        ((separator, transcriber),) = plan.pairs.values()
        if _known_piano(registry[separator], registry[transcriber], audio_path, cache_dir) is None:
            raise SetupMissing(missing)
        # looked up, not run
        if not runner.cached_or_run(registry["beat_this"], audio_path, cache_dir, device, False).ok:
            raise SetupMissing(missing)
    return plan


def _step_runner(
    registry: dict, steps: _Steps, device: str, cache_dir: Path
) -> Callable[[str, Path], Path]:
    """Runs an adapter as the next planned step, from the cache when it can. What fails on the
    graphics card (too little memory, a driver) runs again on the CPU."""

    def run(adapter: str, source: Path) -> Path:
        def work() -> tuple[Path, bool]:
            listening = {} if steps.progress is None else {"on_progress": steps.share}

            def on(wanted: str) -> adapters.AdapterResult:
                return runner.cached_or_run(
                    registry[adapter],
                    source,
                    cache_dir,
                    wanted,
                    True,
                    cancel=steps.cancel,
                    **listening,
                )

            result = on(model_device(adapter, device))
            if not result.ok and device == GRAPHICS and adapter in gpu.ADAPTERS:
                log.warning("%s: failed on the graphics card, now on the CPU", adapter)
                result = on("cpu")
            return _result(result), result.cached

        return steps.run(work)

    return run


@dataclass(frozen=True)
class PianoTranscription:
    audio: Path
    stem: Path  # the separated piano (piano.wav); not there after a restored backup
    midi: Path  # the transcription (piano.mid)
    notes: list[piano.Note]  # by onset, then pitch
    pedal: list[tuple[float, float]]  # the sustain pedal: (down, up) in seconds
    beats: list[float]
    downbeats: list[float]


def transcribe_piano(
    audio_path: Path,
    *,
    device: str = "auto",
    cache_dir: Path = CACHE_DIR,
    adapters_root: Path = ADAPTERS_ROOT,
    progress: Progress | None = None,
    cancel: CancelToken | None = None,
) -> PianoTranscription:
    """The piano of a song: its stem, its notes and the song's beats (cached like
    transcribe_song, with the same steps, progress and cancellation). Raises SetupMissing
    before anything runs if a model is not set up and the results are not all there."""
    registry = adapters.discover(adapters_root)
    plan = _planned_piano(audio_path, registry, device, cache_dir)
    steps = _Steps(plan.steps, progress, cancel)
    return _transcribe_piano(audio_path, plan, registry, steps, device, cache_dir)


def _transcribe_piano(
    audio_path: Path, plan, registry: dict, steps: _Steps, device: str, cache_dir: Path
) -> PianoTranscription:
    ((separator, transcriber),) = plan.pairs.values()
    run = _step_runner(registry, steps, device, cache_dir)
    known = _known_piano(registry[separator], registry[transcriber], audio_path, cache_dir)
    if known is not None:  # also without the stem, which a backup leaves out
        stem, midi = (steps.run(lambda path=path: (path, True)) for path in known)
    else:
        stem = run(separator, audio_path)
        midi = run(transcriber, stem)
        runner.record_stem(stem)
    beats = json.loads(run("beat_this", audio_path).read_text(encoding="utf-8"))
    part = piano.read_piano(midi)
    return PianoTranscription(
        audio=audio_path,
        stem=stem,
        midi=midi,
        notes=part.notes,
        pedal=part.pedal,
        beats=list(beats["beats"]),
        downbeats=list(beats["downbeats"]),
    )


def _known_piano(
    separator: adapters.AdapterSpec,
    transcriber: adapters.AdapterSpec,
    audio_path: Path,
    cache_dir: Path,
) -> tuple[Path, Path] | None:
    """(stem, transcription) of a song transcribed before, found through the stem's record
    (runner.STEM_RECORD); None when there is no record or no transcription."""
    folder = runner.cache_dir_for(cache_dir, separator, audio_path)
    sha = runner.recorded_stem(folder)
    found = runner.cached_for(transcriber, cache_dir, sha) if sha else None
    return (folder / separator.expected_output, found.output) if found else None


def piano_stem(
    audio_path: Path, *, cache_dir: Path = CACHE_DIR, adapters_root: Path = ADAPTERS_ROOT
) -> Path | None:
    """The song's separated piano if it is on the disk (it is after an analysis, not after a
    restored backup)."""
    return _kept_stem(PIANO_SEPARATOR, audio_path, cache_dir, adapters_root)


def drum_stem(
    audio_path: Path, *, cache_dir: Path = CACHE_DIR, adapters_root: Path = ADAPTERS_ROOT
) -> Path | None:
    """The song's separated drums if they are on the disk (after a drum-track export or a
    Quality analysis, not after a restored backup); nothing is run or set up."""
    return _kept_stem(DRUM_TRACK_SEPARATOR, audio_path, cache_dir, adapters_root)


def _kept_stem(name: str, audio_path: Path, cache_dir: Path, adapters_root: Path) -> Path | None:
    separator = adapters.discover(adapters_root)[name]
    folder = runner.cache_dir_for(cache_dir, separator, audio_path)
    stem = folder / separator.expected_output
    return stem if stem.exists() and (folder / "meta.json").exists() else None


def separate_piano(
    audio_path: Path,
    *,
    device: str = "auto",
    cache_dir: Path = CACHE_DIR,
    adapters_root: Path = ADAPTERS_ROOT,
    progress: Progress | None = None,
    cancel: CancelToken | None = None,
) -> Path:
    """Only the piano's separation, for the export of its track: from the cache when it is
    there. A song's earlier transcription stays found, whatever the new stem's SHA-1 and also
    when the separation is cancelled (it removes the folder with the stem's record)."""
    registry = adapters.discover(adapters_root)
    separator = registry[PIANO_SEPARATOR]
    kept = piano_stem(audio_path, cache_dir=cache_dir, adapters_root=adapters_root)
    wanted = model_device(PIANO_SEPARATOR, device)
    if kept is None and adapters.missing_setup(separator, wanted):
        raise SetupMissing([PIANO_SEPARATOR])
    folder = runner.cache_dir_for(cache_dir, separator, audio_path)
    sha = runner.recorded_stem(folder)
    steps = _Steps([("separate", PIANO_SEPARATOR)], progress, cancel)
    try:
        return _step_runner(registry, steps, device, cache_dir)(PIANO_SEPARATOR, audio_path)
    finally:
        if sha is not None and runner.recorded_stem(folder) is None:
            runner.record_stem(folder / separator.expected_output, sha)


# The development laptop's seconds per second of song (docs/piano/measure.md): the separation,
# and the whole analysis with Transkun
PIANO_SEPARATION, PIANO_ANALYSIS = 2.15, 2.48


def piano_pace(*, cache_dir: Path = CACHE_DIR, device: str | None = None) -> float | None:
    """How many seconds a piano analysis takes per second of song on this computer: the median
    of its own separations (their meta.json and the stem's length), scaled to the whole
    analysis. `device` ("cpu" or "gpu"): only those that ran there. None before the first one."""
    paces = []
    for meta in (cache_dir / PIANO_SEPARATOR).glob("*/meta.json"):
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError, EOFError, wave.Error):
            ran = json.loads(meta.read_text(encoding="utf-8"))
            if device is not None and ran.get("device", "cpu") != device:
                continue
            seconds = float(ran["seconds"])
            with wave.open(str(meta.with_name("piano.wav")), "rb") as stem:
                length = stem.getnframes() / stem.getframerate()
            if seconds > 0 and length > 0:
                paces.append(seconds / length)
    return float(np.median(paces)) * PIANO_ANALYSIS / PIANO_SEPARATION if paces else None


def save_piano(transcription: PianoTranscription, folder: Path) -> list[Path]:
    """Copies piano.mid and piano.wav into `folder` (made if missing)."""
    folder.mkdir(parents=True, exist_ok=True)
    saved = [folder / "piano.mid", folder / "piano.wav"]
    shutil.copyfile(transcription.midi, saved[0])
    shutil.copyfile(transcription.stem, saved[1])
    return saved


def _transcribe(
    audio_path: Path,
    label: str,
    plan: _Analysis,
    registry: dict,
    steps: _Steps,
    device: str,
    cache_dir: Path,
) -> SongTranscription:
    run = _step_runner(registry, steps, device, cache_dir)

    pairs = plan.pairs
    stems: dict[str, Path] = {}
    mode_separators = {sep for sep, _ in pairs.values()}
    for sep in plan.separators:
        if sep in mode_separators:
            stems[sep] = run(sep, audio_path)
    five = load_schemes(CLASSES)["5"]
    hits: list[tuple[float, int, int]] = []
    doubted: set[tuple[float, int]] = set()
    for i, (part, (sep, tr)) in enumerate(pairs.items()):
        wanted = set(plan.parts[part])
        midi = run(tr, stems.get(sep, audio_path))
        kept = []
        for hit in read_drum_hits(midi):
            cls = five.class_of(hit[1])
            if cls in wanted or (cls is None and i == 0):
                kept.append(hit)
        hits.extend(kept)
        if (sep, tr) == CERTAINTY_OF:  # the limits were measured for this pipeline only
            doubted |= certainty.of_result(midi, kept)
    for sep in plan.separators:
        if sep not in mode_separators:  # only for the drum track
            stems[sep] = run(sep, audio_path)
    beats = json.loads(run("beat_this", audio_path).read_text(encoding="utf-8"))
    return SongTranscription(
        audio=audio_path,
        pipeline=label,
        stem=next(iter(stems.values()), None),
        beats=list(beats["beats"]),
        downbeats=list(beats["downbeats"]),
        hits=sorted(hits),
        uncertain=frozenset(doubted),
    )


def notate(
    audio_path: Path,
    out: Path | None = None,
    *,
    pipeline: str | None = None,
    mode: str = DEFAULT_MODE,
    drums: bool = False,
    title: str | None = None,
    artist: str | None = None,
    pdf: bool = True,
    simplify: bool = True,
    repeats: bool = True,
    device: str = "auto",
    cache_dir: Path = CACHE_DIR,
    adapters_root: Path = ADAPTERS_ROOT,
    progress: Progress | None = None,
    cancel: CancelToken | None = None,
    corrections: Corrections | None = None,
    style: str = "compact",
    instrument: str = "drums",
    beside: SongTranscription | None = None,
) -> Notation:
    """Song → drum sheet music as MusicXML (default: next to the song, <song>.musicxml), plus a
    PDF next to it if MuseScore is installed. `instrument` "piano": the piano on a grand staff
    instead (default <song>.piano.musicxml; SPEC.md, module `piano-notation`), from
    transcribe_piano's models; the drums' options (`pipeline`, `mode`, `drums`, `style`) do not
    apply to it. `beside`: the drums of the same song, when they have a sheet: whether the beats
    divide in three is then their answer (one per song).
    Title and artist default to the file's tags.
    For readability, `simplify` gives similar bars their common pattern and `repeats` writes
    runs of equal bars once between repeat signs (notation.to_musicxml). `corrections` fix the
    beat grid (see Corrections) and, when given, take over `simplify` and `repeats`; on a
    cached song they re-engrave without starting a model. `progress` receives every step as
    it starts and ends, including engraving and the PDF (see Step); setting `cancel` stops the
    call with Cancelled (a running model at once, otherwise before the next step). Raises
    SetupMissing before anything runs if a model is not set up. `style`: "compact" or "gould"
    (SPEC.md "Notation after Gould")."""
    if instrument not in INSTRUMENTS:  # fail before any model runs
        raise ValueError(f"instrument must be one of {INSTRUMENTS}, not {instrument!r}")
    if style not in notation.STYLES:
        raise ValueError(f"style must be one of {notation.STYLES}, not {style!r}")
    fix = corrections or Corrections(simplify=simplify, repeats=repeats)
    if instrument == PIANO:
        drum_options = {
            "pipeline": pipeline is not None,
            "mode": mode != DEFAULT_MODE,
            "drums": drums,
            "style": style != "compact",
        }
        if any(drum_options.values()):
            used = ", ".join(name for name, given in drum_options.items() if given)
            raise ValueError(f"the piano has no {used}: those are the drums' options")
        return _notate_piano(
            audio_path,
            out,
            title,
            artist,
            pdf,
            fix,
            device,
            cache_dir,
            adapters_root,
            progress,
            cancel,
            beside,
        )
    registry = adapters.discover(adapters_root)
    plan = _planned(pipeline, mode, drums, registry, device)
    planned = [*plan.steps, ("engrave", None), *([("pdf", None)] if pdf else [])]
    steps = _Steps(planned, progress, cancel)
    t = _transcribe(audio_path, pipeline or mode, plan, registry, steps, device, cache_dir)
    target = out or audio_path.with_suffix(".musicxml")

    def engrave() -> tuple[tuple[notation.Engraving, int], bool]:
        def build(beats, downbeats, **common):
            return notation.engrave(
                t.hits, beats, downbeats, **common, style=style, uncertain=t.uncertain
            )

        return _write_sheet(target, audio_path, t, title, artist, fix, build), False

    e, first = steps.run(engrave)
    empty = empty_reason(t, e.notes)
    bars = [] if empty else e.bars  # an empty sheet has no bar to mark or step through
    marked = None if empty else e.marked
    written = (bars, e.tempo, e.meter, first, empty, e.dotted, e.beats_per_bar, marked)
    if not pdf:
        return Notation(target, None, None, t, *written)
    pdf_path, pdf_error = _pdf_step(steps, target)
    return Notation(target, pdf_path, pdf_error, t, *written)


# Fewer notes per minute than this are bleed from other instruments, not a piano. Measured
# 2026-12-08: the three songs of `no_piano` give 0.2 at most, "Believer" 7.2 (24 notes, all but one
# shorter than 0.1 s); "In the End", with its piano, 56 (SPEC.md, module `piano-app`, scope 7).
FEWEST_PIANO_NOTES = 10.0


def too_few_notes(heard: PianoTranscription) -> bool:
    """No note, or so few over the song (as far as its beats and notes reach; its file is not
    read for it, which would slow each correction down) that no piano plays."""
    ends = [1.0, *heard.beats[-1:], *(n.offset for n in heard.notes)]
    return len(heard.notes) < FEWEST_PIANO_NOTES * max(ends) / 60


def _notate_piano(
    audio_path: Path,
    out: Path | None,
    title: str | None,
    artist: str | None,
    pdf: bool,
    fix: Corrections,
    device: str,
    cache_dir: Path,
    adapters_root: Path,
    progress: Progress | None,
    cancel: CancelToken | None,
    beside: SongTranscription | None,
) -> Notation:
    """notate's piano: transcribe_piano's steps, then the grand staff and its PDF."""
    registry = adapters.discover(adapters_root)
    plan = _planned_piano(audio_path, registry, device, cache_dir)
    planned = [*plan.steps, ("engrave", None), *([("pdf", None)] if pdf else [])]
    steps = _Steps(planned, progress, cancel)
    t = _transcribe_piano(audio_path, plan, registry, steps, device, cache_dir)
    target = out or audio_path.with_name(f"{audio_path.stem}.piano.musicxml")

    def engrave() -> tuple[tuple[notation.Engraving, int], bool]:
        def build(beats, downbeats, **common):
            in_three = None
            if beside is not None and fix.divided_in is None:
                in_three = notation.divided_in_three(notation.quantize(beside.hits, beats))
            return piano_notation.engrave_piano(
                t.notes, t.pedal, beats, downbeats, **common, in_three=in_three
            )

        return _write_sheet(target, audio_path, t, title, artist, fix, build), False

    e, first = steps.run(engrave)
    empty = None if e.notes else "no_beat"
    if too_few_notes(t):
        empty = "no_piano"
    bars = [] if empty else e.bars
    written = (bars, e.tempo, e.meter, first, empty, e.dotted, e.beats_per_bar)
    if not pdf:
        return Notation(target, None, None, t, *written)
    pdf_path, pdf_error = _pdf_step(steps, target)
    return Notation(target, pdf_path, pdf_error, t, *written)


def _write_sheet(
    target: Path,
    audio_path: Path,
    t: SongTranscription | PianoTranscription,
    title: str | None,
    artist: str | None,
    fix: Corrections,
    build: Callable[..., notation.Engraving],
) -> tuple[notation.Engraving, int]:
    """The engrave step of both sheets: the corrected grid, title and artist (the file's tags
    where not given), `build(beats, downbeats, **options)` for the engraving, the MusicXML file.
    Returns the engraving and the number of the first written bar."""
    target.parent.mkdir(parents=True, exist_ok=True)
    found = audio.tags(audio_path) if title is None or artist is None else {}
    beats, downbeats = notation.corrected_grid(
        *one_level(t.beats, t.downbeats),
        tempo=fix.tempo,
        beats_per_bar=fix.beats_per_bar,
        first_downbeat=fix.first_downbeat,
    )
    engraving = build(
        beats,
        downbeats,
        title=title or found.get("title") or audio_path.stem,
        artist=artist if artist is not None else found.get("artist", ""),
        simplify_bars=fix.simplify,
        repeats=fix.repeats,
        divided_in=fix.divided_in,
    )
    target.write_text(engraving.musicxml, encoding="utf-8")
    first = notation.bar_layout(beats, downbeats).first + 1 if downbeats and beats else 1
    return engraving, first


def _pdf_step(steps: _Steps, musicxml: Path) -> tuple[Path | None, str | None]:
    """The planned pdf step: (PDF, None) or (None, why there is none); never cached."""
    return steps.run(lambda: (_export_pdf(musicxml), False))


def _export_pdf(musicxml: Path) -> tuple[Path | None, str | None]:
    """(PDF, None) or (None, why there is none)."""
    command = musescore.find()
    if command is None:
        return None, "MuseScore not installed (Flathub: org.musescore.MuseScore)"
    try:
        return musescore.export_pdf(musicxml, musicxml.with_suffix(".pdf"), command), None
    except RuntimeError as exc:
        return None, str(exc)


DRUM_TRACK_FORMATS = (".wav", ".flac", ".ogg", ".mp3")


def export_drum_track(stem: Path, dest: Path) -> Path:
    """Saves the separated drum track: WAV is copied, other formats are encoded with ffmpeg."""
    if dest.suffix.lower() not in DRUM_TRACK_FORMATS:
        raise ValueError(
            f"unsupported format {dest.suffix!r} (use {', '.join(DRUM_TRACK_FORMATS)})"
        )
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.suffix.lower() == ".wav":
        shutil.copyfile(stem, dest)
        return dest
    proc = audio.media_tool(
        ["ffmpeg", "-v", "error", "-y", "-i", str(stem), str(dest)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg: {dest.name}: {proc.stderr.strip()}")
    return dest


def song_without(audio_path: Path, stem: Path, dest: Path) -> Path:
    """The song without the instrument of `stem` (its separated drums or piano) as a WAV at
    `dest`, for playing along and for the export. Written once: a `dest` that is there is
    kept. RuntimeError if the song or the stem cannot be decoded; nothing is left then."""
    if dest.exists():
        return dest
    rest, sr = audio.without(audio_path, stem)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    try:
        audio.write_wav(part, rest, sr)
        part.replace(dest)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return dest


RUNPOD_KEY_FILE = Path.home() / ".config" / "stickler" / "runpod.env"


def runpod_api_key() -> str:
    """RUNPOD_API_KEY from the environment, else from RUNPOD_KEY_FILE. The file is read as
    text, never executed: either the bare key or `[export ]RUNPOD_API_KEY=<key>`."""
    if key := os.environ.get("RUNPOD_API_KEY", ""):
        return key
    if not RUNPOD_KEY_FILE.exists():
        return ""
    for line in RUNPOD_KEY_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        value = line.split("=", 1)[1] if "=" in line else line
        return value.strip().strip("'\"")
    return ""


def cache_entries(
    config_path: Path,
    *,
    data_dir: Path = DATA_DIR,
    cache_dir: Path = CACHE_DIR,
    adapters_root: Path = ADAPTERS_ROOT,
    only: set[str] | None = None,
) -> list[str]:
    """Cache folders ("<adapter>/<key>") holding results the config uses: stems,
    transcriptions and the tracks' beats (of the `only` tracks). Only these go to a rented GPU."""
    records = run_benchmark(
        config_path,
        data_dir=data_dir,
        cache_dir=cache_dir,
        adapters_root=adapters_root,
        execute=False,
        only=only,
    )
    folders: set[Path] = set()
    for r in records:
        folders.update(p.parent for p in (r.stem, r.midi) if p is not None)
    registry = adapters.discover(adapters_root)
    if "beat_this" in registry:
        for name in load_benchmark_config(config_path).datasets:
            for t in load_tracks(name, data_dir):
                if only is None or t.id in only:
                    folders.add(runner.cache_dir_for(cache_dir, registry["beat_this"], t.mix))
    root = cache_dir.resolve()
    return sorted(
        f.resolve().relative_to(root).as_posix()
        for f in folders
        if f.is_dir() and f.resolve().is_relative_to(root)
    )


def restrict_plan(plan: remote.SyncPlan, only: list[str]) -> remote.SyncPlan:
    """Keeps only the own songs' files of the given tracks (song folder data/own/<id>)."""
    keep = set(only)
    return dataclasses.replace(
        plan,
        data_files=[f for f in plan.data_files if Path(f).parent.name in keep],
        audio=[(local, d) for local, d in plan.audio if Path(d).name in keep],
        only=list(only),
    )


def run_remote(
    host: str, port: int, config_path: Path, *, pod_id: str | None = None, wipe: bool = False
) -> list[str]:
    """Runs a benchmark config on a rented GPU over SSH and brings the new cache entries
    back (development only); returns the tracks it computed. Only tracks with missing jobs
    are uploaded and computed; with none, nothing is uploaded and the pod is only stopped.
    Secrets come from the environment: HF_TOKEN (or the file from `hf auth login`) and, to
    stop the pod afterwards, the RunPod key (`runpod_api_key`)."""
    if load_benchmark_config(config_path).instrument == PIANO:
        raise ValueError(
            f"{config_path.name}: the piano's benchmark runs on this computer only "
            "(SPEC.md, module `piano-benchmark`)"
        )
    api_key = runpod_api_key()
    if pod_id and not api_key:
        raise ValueError(f"--pod-id needs the RunPod API key (RUNPOD_API_KEY or {RUNPOD_KEY_FILE})")
    hf_token = os.environ.get("HF_TOKEN", "")
    if not hf_token and doctor.HF_TOKEN_FILE.exists():
        hf_token = doctor.HF_TOKEN_FILE.read_text(encoding="utf-8").strip()
    config = config_path.resolve()
    stop = (lambda: remote.stop_pod(pod_id, api_key)) if pod_id else None
    missing = missing_tracks(config)
    if not missing:
        if stop:
            stop()
        return []
    plan = remote.sync_plan(
        config,
        project_root=PROJECT_ROOT,
        references_dir=REFERENCES_DIR,
        data_dir=DATA_DIR,
    )
    plan = restrict_plan(plan, missing)
    plan = dataclasses.replace(plan, cache=cache_entries(config, only=set(missing)))
    remote.run_remote(
        remote.Host(host, port),
        config.relative_to(PROJECT_ROOT).as_posix(),
        remote.adapters_for(config),
        plan,
        project_root=PROJECT_ROOT,
        hf_token=hf_token,
        stop=stop,
        wipe=wipe,
    )
    return missing


def migrate_cache(
    *,
    dry_run: bool = False,
    cache_dir: Path = CACHE_DIR,
    data_dir: Path = DATA_DIR,
    adapters_root: Path = ADAPTERS_ROOT,
    rekey_from: Path | None = None,
) -> cachemigration.Report:
    """Moves cache entries from the old device-dependent keys to the current keys (see
    stickler.cachemigration). Inputs: MDB and ENST mixes and stems, the own songs' recordings;
    a dataset missing here would have all its entries set aside as unknown.
    `rekey_from`: digest snapshot (save_digests) taken before a behaviour-neutral edit."""
    inputs: list[Path] = []
    for track in mdb.tracks(data_dir / "mdb"):
        inputs += [track.mix, track.drums]
    for track in enst.tracks(data_dir / "enst"):
        inputs += [track.mix, track.drums]
    inputs += [song.audio for song in own.songs(REFERENCES_DIR, data_dir)]
    previous = cachemigration.load_digests(rekey_from) if rekey_from else None
    return cachemigration.migrate(
        cache_dir,
        adapters.discover(adapters_root),
        inputs,
        dry_run=dry_run,
        previous_digests=previous,
    )


def save_digests(path: Path, adapters_root: Path = ADAPTERS_ROOT) -> None:
    """Snapshot of every adapter's code digest, for `migrate_cache(rekey_from=...)`."""
    cachemigration.save_digests(path, adapters.discover(adapters_root))
