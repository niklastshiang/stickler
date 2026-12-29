"""Command line: only parse arguments, call stickler.api, print the result."""

from __future__ import annotations

import contextlib
import logging
import signal
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

import typer

from stickler import api

app = typer.Typer(help="Stickler: benchmark for drum transcription", no_args_is_help=True)

DataDir = Annotated[Path, typer.Option("--data-dir", help="Storage location for datasets")]


CANCELLED = 130  # exit code after Ctrl+C, as the shell reports it


@contextlib.contextmanager
def _ctrl_c_cancels() -> Iterator[api.CancelToken]:
    """Ctrl+C sets the token (the running model or setup process is ended); a second Ctrl+C
    stops at once, for steps that are not cancelled midway."""
    token = api.CancelToken()

    def on_ctrl_c(signum, frame) -> None:
        if token.is_set():
            raise KeyboardInterrupt
        token.cancel()

    previous = signal.signal(signal.SIGINT, on_ctrl_c)
    try:
        yield token
    finally:
        signal.signal(signal.SIGINT, previous)


def _cancelled(exc: api.Cancelled) -> typer.Exit:
    typer.echo("\nCancelled", err=True)
    return typer.Exit(CANCELLED)


@app.callback()
def main(verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False) -> None:
    logging.basicConfig(level=logging.INFO if verbose else logging.WARNING, format="%(message)s")


@app.command()
def fetch(name: str, data_dir: DataDir = Path("data")) -> None:
    """Download a dataset (mdb, enst, slakh_piano, rwc_piano) or build one (piano_mix)."""
    try:
        count = api.fetch_dataset(name, data_dir)
    except (ValueError, RuntimeError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"{name}: {count} tracks in {data_dir / name}")


@app.command()
def setup(
    adapter: Annotated[str | None, typer.Option(help="Adapter ID; all if omitted")] = None,
    device: Annotated[str, typer.Option(help="cpu | rocm (AMD GPU) | cuda (NVIDIA GPU)")] = "cpu",
) -> None:
    """Build the adapter environment and download weights."""
    try:
        with _ctrl_c_cancels() as cancel:
            done = api.setup_adapters(adapter, device=device, progress=_print_step, cancel=cancel)
    except api.Cancelled as exc:
        raise _cancelled(exc) from exc
    except (ValueError, RuntimeError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"Set up: {', '.join(done)}")


Device = Annotated[str | None, typer.Option(help="auto | cpu | gpu (overrides the config)")]


ConfigOpt = Annotated[Path | None, typer.Option("--config", help="default: config/benchmark.yaml")]


Only = Annotated[str | None, typer.Option(help="comma-separated track ids to restrict to")]


def _only(raw: str | None) -> set[str] | None:
    return {t for t in raw.split(",") if t} if raw else None


@app.command("run")
def run_cmd(device: Device = None, config: ConfigOpt = None, only: Only = None) -> None:
    """Compute the benchmark matrix (results are cached)."""

    def progress(done: int, total: int, label: str) -> None:
        typer.echo(f"[{done}/{total}] {label}")

    try:
        records = api.run_benchmark(
            config or api.CONFIG, device=device, progress=progress, only=_only(only)
        )
    except (ValueError, RuntimeError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc
    failed = [r for r in records if not r.ok]
    typer.echo(f"{len(records)} combinations, {len(failed)} errors")
    for r in failed:
        typer.echo(f"  {r.dataset}/{r.track} {r.separator} → {r.transcriber}: {r.error}")


def _print_piano(summary: list[dict]) -> None:
    typer.echo(
        f"{'Dataset':22} {'Separator':15} {'Transcriber':14} {'Scheme':9} Note-F1  "
        "Mean of songs  Weakest song"
    )
    for s in sorted(summary, key=lambda s: (s["dataset"], s["scheme"], -s["micro_f1"])):
        typer.echo(
            f"{s['dataset']:22} {s['separator']:15} {s['transcriber']:14} {s['scheme']:9} "
            f"{s['micro_f1']:7.3f}  {s['mean_f1']:13.3f}  {s['weakest_f1']:.3f} {s['weakest']}  "
            f"({s['tracks']} tracks, {s['errors']} errors)"
        )
    if any(s["errors"] for s in summary):
        typer.echo("\nIncomplete: a figure with errors leaves the failed songs out.")


@app.command("eval")
def eval_cmd(config: ConfigOpt = None, only: Only = None) -> None:
    """Score cached results → metrics.csv and summary.csv in results/ (or results/<config>/)."""
    cfg = config or api.CONFIG
    try:
        summary = api.evaluate_benchmark(
            cfg, results_dir=api.results_dir_for(cfg), only=_only(only)
        )
    except (ValueError, RuntimeError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc
    if summary and "mean_f1" in summary[0]:
        _print_piano(summary)
        return
    typer.echo(f"{'Dataset':10} {'Separator':10} {'Transcriber':14} Scheme  Micro-F1  Macro-F1")
    for s in sorted(summary, key=lambda s: -s["macro_f1"]):
        typer.echo(
            f"{s['dataset']:10} {s['separator']:10} {s['transcriber']:14} {s['scheme']:6} "
            f"{s['micro_f1']:9.3f} {s['macro_f1']:9.3f}  "
            f"({s['tracks']} tracks, {s['errors']} errors)"
        )


@app.command("errors")
def errors_cmd(
    config: ConfigOpt = None,
    pipeline: Annotated[
        list[str] | None,
        typer.Option(help="separator+transcriber to analyse (repeatable); default: Fast, Quality"),
    ] = None,
    only: Only = None,
) -> None:
    """Break the errors down: missed, invented, off time, confused with another drum."""
    cfg = config or api.CONFIG
    out = api.results_dir_for(cfg)
    try:
        pooled = api.error_breakdown(
            cfg,
            tuple(pipeline) if pipeline else api.ERROR_PIPELINES,
            results_dir=out,
            only=_only(only),
        )
    except (ValueError, RuntimeError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(
        f"{'Pipeline':16} {'Class':5} {'Hits':>6} {'Missed':>7} {'Invented':>9} {'Off time':>9}"
        f" {'Confused':>9}  Most often written as"
    )
    for r in pooled:
        written = {k.removeprefix("ref_as_"): v for k, v in r.items() if k.startswith("ref_as_")}
        top = max(written, key=written.get, default=None)
        most = f"{r['class']}→{top} {written[top]}" if top and written[top] else "–"
        typer.echo(
            f"{r['pipeline']:16} {r['class']:5} {r['tp']:6} {r['missed']:7} {r['invented']:9}"
            f" {r['off_time']:9} {r['confused_ref']:9}  {most}"
        )
    typer.echo(f"Per song: {out / 'errors.csv'}")


ANSWERS = {"y": "yes", "n": "no", "u": "unclear"}
KEYS = "y = yes, n = no, u = unclear | r = passage, l = normal speed, s = half speed, q = quit"


def _echo_all(texts: list[str]) -> None:
    for text in texts:
        typer.echo(f"\n{text}")


@app.command("listen")
def listen_cmd() -> None:
    """Judge the error spots of the own songs by ear, blind (the sample is drawn once)."""
    try:
        spot = api.next_listening_spot()
    except (ValueError, RuntimeError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc
    total = spot.total if spot else 0
    if spot is not None:
        _echo_all(api.record_listening_event("session"))
    while spot is not None:
        typer.echo(f"\n[{spot.n}/{spot.total}] {spot.question}")
        playing = api.play(spot.loop, loop=True, half_speed=True)  # the spot, slowly, until
        while True:  # the answer
            key = typer.prompt(KEYS, default="", show_default=False).strip().lower()
            if key not in ANSWERS and key not in ("q", "r", "l", "s"):
                continue
            playing.terminate()
            playing.wait()
            if key in ANSWERS:
                _echo_all(api.record_verdict(spot.n, ANSWERS[key]))
                break
            if key == "q":
                typer.echo(f"Stopped: {spot.n - 1} of {spot.total} judged; run it again to go on.")
                typer.echo(f"\n{api.badge_collection()}")
                return
            _echo_all(api.record_listening_event("replay"))
            if key == "r":
                api.play(spot.snippet).wait()
            playing = api.play(spot.loop, loop=True, half_speed=key != "l")
        spot = api.next_listening_spot()
    typer.echo(f"\nAll {total} spots judged." if total else "All spots are judged.")
    try:
        finale = api.finale()
    except (ValueError, RuntimeError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"\n{finale or api.badge_collection()}")


@app.command("report")
def report_cmd() -> None:
    """Write results/report.html from all available summary.csv files."""
    path = api.write_report()
    typer.echo(f"Report: {path}")


@app.command("align")
def align_cmd(song: Annotated[str | None, typer.Argument()] = None) -> None:
    """Lay own songs' notes onto the recordings and check them → data/own/<song>/click.wav."""
    try:
        reports = api.align_songs(song)
    except (ValueError, RuntimeError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc
    for r in reports:
        if r.error:
            typer.echo(f"✗ {r.song:24} {r.error}")
            continue
        q = r.quality
        typer.echo(
            f"{'✓' if r.passed else '✗'} {r.song:24} Beats {q['beat_fit']:.3f}  "
            f"coverage {q['coverage']:.3f}  explained {q['explained']:.3f}  "
            f"evaluated {q['evaluated_seconds']:.0f} s"
        )
        typer.echo(
            f"    excluded: {q['excluded_strong']:.1%} of clear onsets, "
            f"{r.excluded_seconds:.0f} s (info)"
        )
        if q.get("score_unmatched", 0) > 0:
            typer.echo(
                f"    score passages not in the recording: {q['score_unmatched']:.1%} (info)"
            )
        for reason in r.reasons:
            typer.echo(f"    {reason}")
        if r.approved_by_ear:
            typer.echo(f"    approved by ear: {r.approved_by_ear}")
        typer.echo(f"    Check: {r.click}")


@app.command("bar-lines")
def bar_lines_cmd(song: Annotated[str | None, typer.Argument()] = None) -> None:
    """Compare the sheet's bar lines with the own songs' scores (from the cache only)."""
    try:
        reports = api.bar_lines(song)
    except (ValueError, RuntimeError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc
    for r in reports:
        if r.fit is None or r.downbeats is None:
            typer.echo(f"✗ {r.song:36} {r.reason}")
            continue
        typer.echo(
            f"{'✓' if r.usable else '✗'} {r.song:36} F1 {r.fit.f1:.2f}  "
            f"(downbeats as detected {r.downbeats.f1:.2f})  {r.bars:3} bars  "
            f"{','.join(r.meters):14} other lengths: {r.other_lengths}"
        )
        if r.reason:
            typer.echo(f"    not counted: {r.reason}")
    scores = sorted(r.fit.f1 for r in reports if r.usable and r.fit)
    if scores:
        mean, median = sum(scores) / len(scores), scores[len(scores) // 2]
        if len(scores) % 2 == 0:
            median = (scores[len(scores) // 2 - 1] + median) / 2
        typer.echo(
            f"\n{len(scores)} of {len(reports)} songs counted: mean F1 {mean:.2f}, "
            f"median {median:.2f}, below 0.5: {sum(1 for s in scores if s < 0.5)}, "
            f"0.95 or more: {sum(1 for s in scores if s >= 0.95)}"
        )


def _print_step(step: api.Step) -> None:
    """`[2/4] transcribe (adtof) … done` as the step starts and ends."""
    if step.share is not None:
        return  # more of a running step: the line is already there
    if step.state == "started":
        model = f" ({step.adapter})" if step.adapter and step.adapter not in step.id else ""
        typer.echo(f"[{step.index}/{step.total}] {step.id}{model} …", nl=False)
    else:
        typer.echo(" cached" if step.cached else " done")


@app.command("notate")
def notate_cmd(
    audio: Annotated[Path, typer.Argument(help="song (MP3, FLAC, WAV, …)")],
    out: Annotated[Path | None, typer.Option("--out", help="MusicXML file")] = None,
    mode: Annotated[
        str, typer.Option(help="fast (ADTOF on the mix, seconds) or quality (minutes)")
    ] = api.DEFAULT_MODE,
    pipeline: Annotated[
        str | None, typer.Option(help="separator+transcriber instead of a mode (experts)")
    ] = None,
    title: Annotated[str | None, typer.Option(help="default: from the file's tags")] = None,
    artist: Annotated[str | None, typer.Option(help="default: from the file's tags")] = None,
    drums: Annotated[
        Path | None, typer.Option("--drums", help="also save the drum track (.wav/.flac/…)")
    ] = None,
    pdf: Annotated[bool, typer.Option("--pdf/--no-pdf", help="PDF via MuseScore")] = True,
    simplify: Annotated[
        bool,
        typer.Option(
            "--simplify/--no-simplify",
            help="give nearly equal bars their common pattern (off: every hit as detected)",
        ),
    ] = True,
    repeats: Annotated[
        bool,
        typer.Option("--repeats/--no-repeats", help="write equal bars once with repeat signs"),
    ] = True,
    style: Annotated[
        str,
        typer.Option(
            help="compact (Stickler's own) or gould: stems, bar-repeat signs, rests as in the book"
        ),
    ] = "compact",
    instrument: Annotated[
        str, typer.Option(help="drums, or piano: the piano on two staves (its models: `setup`)")
    ] = "drums",
    device: Device = None,
) -> None:
    """Song → drum or piano sheet music (MusicXML, PDF if MuseScore is installed)."""
    if style not in api.NOTATION_STYLES:
        raise typer.BadParameter(f"one of {', '.join(api.NOTATION_STYLES)}", param_hint="--style")
    try:
        with _ctrl_c_cancels() as cancel:
            result = api.notate(
                audio,
                out,
                pipeline=pipeline,
                mode=mode,
                drums=drums is not None,
                title=title,
                artist=artist,
                pdf=pdf,
                simplify=simplify,
                repeats=repeats,
                style=style,
                instrument=instrument,
                device=device or api.default_device(),
                progress=_print_step,
                cancel=cancel,
            )
        stem = result.transcription.stem
        exported = api.export_drum_track(stem, drums) if drums and stem else None
    except api.Cancelled as exc:
        raise _cancelled(exc) from exc
    except (ValueError, RuntimeError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc
    t = result.transcription
    if isinstance(t, api.PianoTranscription):
        typer.echo(f"Instrument: piano, {len(t.notes)} notes")
    else:
        typer.echo(f"Mode: {t.pipeline}, {len(t.hits)} hits")
    typer.echo(f"MusicXML: {result.musicxml}")
    typer.echo(f"PDF: {result.pdf}" if result.pdf else f"PDF: – ({result.pdf_error or 'off'})")
    if exported:
        typer.echo(f"Drum track: {exported}")


@app.command("piano")
def piano_cmd(
    audio: Annotated[Path, typer.Argument(help="song (MP3, FLAC, WAV, …)")],
    out: Annotated[Path, typer.Option("--out", help="folder for piano.mid and piano.wav")],
    device: Device = None,
) -> None:
    """Song → its piano: the separated piano (piano.wav) and its notes (piano.mid)."""
    try:
        with _ctrl_c_cancels() as cancel:
            result = api.transcribe_piano(
                audio, device=device or api.default_device(), progress=_print_step, cancel=cancel
            )
            if not result.stem.exists():  # the notes were found without it (a restored backup)
                api.separate_piano(
                    audio,
                    device=device or api.default_device(),
                    progress=_print_step,
                    cancel=cancel,
                )
        midi, wav = api.save_piano(result, out)
    except api.Cancelled as exc:
        raise _cancelled(exc) from exc
    except (ValueError, RuntimeError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"Notes: {len(result.notes)}")
    typer.echo(f"MIDI: {midi}")
    typer.echo(f"Piano: {wav}")


@app.command("remote")
def remote_cmd(
    host: Annotated[str, typer.Argument(help="user@address of the GPU machine, e.g. a pod")],
    port: Annotated[int, typer.Option(help="SSH port")] = 22,
    config: ConfigOpt = None,
    pod_id: Annotated[
        str | None, typer.Option("--pod-id", help="RunPod pod to stop afterwards")
    ] = None,
    wipe: Annotated[
        bool,
        typer.Option(
            "--wipe",
            help="delete everything uploaded from the host afterwards, also on failure "
            "(licensed data such as ENST, own songs)",
        ),
    ] = False,
) -> None:
    """Run a benchmark config on a rented GPU and fetch the results (development only)."""
    try:
        done = api.run_remote(host, port, config or api.CONFIG, pod_id=pod_id, wipe=wipe)
    except (ValueError, RuntimeError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc
    if done == []:
        typer.echo("Nothing to compute: every job of this config is in the cache.")
        return
    typer.echo("Done: new results are in cache/; run `stickler eval` and `stickler report`.")


@app.command("tune")
def tune_cmd(
    configs: Annotated[
        list[Path], typer.Option("--config", help="tuning data, e.g. config/benchmark.yaml")
    ],
    inputs: Annotated[str, typer.Option(help="separators to fuse, the first is the baseline")] = (
        "none,demucs"
    ),
    transcriber: Annotated[
        str, typer.Option(help="whose activations: adtof, drumsep_onset or sad")
    ] = "adtof",
    name: Annotated[str, typer.Option(help="name of the fusion in the printed YAML")] = "fused",
    step: Annotated[float, typer.Option(help="weight grid step")] = 0.25,
) -> None:
    """Tune fusion weights and thresholds per class on cached activations (ADTOF or
    drumsep_onset, sad); prints a `fusions` entry for a benchmark config."""
    try:
        r = api.tune_fusion(configs, inputs.split(","), transcriber=transcriber, step=step)
    except ValueError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"{r.tracks} tracks, inputs {', '.join(r.inputs)}")
    typer.echo(f"{'class':6} {'default':>14} {'tuned':>7}  weights / threshold")
    for cls, t in r.tuned.items():
        d = r.default[cls]
        w = "/".join(f"{x:g}" for x in t.weights)
        typer.echo(f"{cls:6} {d.f1:14.3f} {t.f1:7.3f}  {w} / {t.threshold:g}")
    typer.echo("")
    typer.echo(r.yaml(name))


@app.command("cache-migrate")
def cache_migrate_cmd(
    dry_run: Annotated[bool, typer.Option("--dry-run", help="only report")] = False,
    rekey_from: Annotated[
        Path | None,
        typer.Option(
            "--rekey-from",
            help="digest snapshot (stickler cache-digests) taken before an edit that does not "
            "change behaviour, e.g. a translation; never use it after a real code change",
        ),
    ] = None,
) -> None:
    """Move cache entries to the current (device-independent) keys; nothing is deleted."""
    r = api.migrate_cache(dry_run=dry_run, rekey_from=rekey_from)
    prefix = "would move" if dry_run else "moved"
    typer.echo(
        f"{prefix} {r.moved}, set aside {r.superseded} duplicates and {r.orphaned} unknown "
        f"entries, {r.current} already current"
    )


@app.command("cache-digests")
def cache_digests_cmd(out: Path) -> None:
    """Save every adapter's code digest, before a behaviour-neutral edit (see cache-migrate)."""
    api.save_digests(out)
    typer.echo(f"Digests: {out}")


@app.command("doctor")
def doctor_cmd() -> None:
    """System check: GPU, adapter environments, weights, HF login, MuseScore, datasets."""
    for check in api.run_doctor():
        typer.echo(f"{'✓' if check.ok else '✗'} {check.name:22} {check.detail}")
