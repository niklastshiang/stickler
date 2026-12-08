#!/usr/bin/env python3
"""piano-measure (SPEC.md "Piano", module `piano-measure`): which separator and transcriber
Stickler's piano takes, decided by figures.

Four pipelines: Demucs `htdemucs_6s` or RoFormer `BS-Roformer-SW` for the piano stem, Transkun
V2 or ByteDance for the notes. On two mixes with an exact reference (a rendered piano under a
song without piano) they give note F1; on three own songs with a real piano, the time and how
far the pipelines agree. Every stage runs alone on the CPU, one after another, and is timed.

The separators run in the drum adapters' environments (`adapters/separators/*/.venv`), Transkun
in its adapter's (`stickler setup --adapter transkun`), ByteDance in
`scripts/piano_measure/bytedance/.venv` (`uv sync` there first). The figures of 2026-12-05 came
from Transkun's own command in an environment of its own, removed on 2026-12-08: it needed
setuptools < 81, which has open advisories. The adapter does the same as that command.
Input lies in `data/piano-measure/input/` (not in the repository):

    <name>.mix.wav, <name>.ref.mid, <name>.clean.mp3   for an exact mix
    <name>.<ext>                                       for an own song (listed in OWN)

Stems, MIDIs and `results.json` go to `data/piano-measure/`; finished stages are not run again.

    uv run python scripts/piano_measure.py run       # the pipelines (hours on a laptop)
    uv run python scripts/piano_measure.py report    # docs/piano/measure.md from results.json
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np

from stickler.piano_score import low_share, offset, read_midi, scores

ROOT = Path(__file__).resolve().parent.parent
HERE = ROOT / "scripts" / "piano_measure"
DATA = ROOT / "data" / "piano-measure"
INPUT = DATA / "input"
REPORT = ROOT / "docs" / "piano" / "measure.md"
CACHE = (
    Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "stickler" / "piano-measure"
)

EXACT = (
    "dsmn",
    "wid",
)  # Don't Stop Me Now over Everlong, What I've Done (live) over Highway to Hell
EXACT_TITLES = {
    "dsmn": "Don't Stop Me Now over Everlong",
    "wid": "What I've Done (live) over Highway to Hell",
}
OWN = {
    "queen_dont_stop_me_now": "Don't Stop Me Now (Queen)",
    "rihanna_unfaithful": "Unfaithful (Rihanna)",
    "evanescence_my_immortal": "My Immortal (Evanescence)",
}
SEPARATORS = ("htdemucs_6s", "roformer")
TRANSCRIBERS = ("transkun", "bytedance")
BASELINE = ("roformer", "transkun")  # the spike's best, the yardstick for agreement

FEW_MINUTES = 300.0  # seconds for the whole piano analysis of a 4-minute song
F1_FLOOR = 0.85  # success criterion 1 of the module `piano`
SEPARATOR_MARGIN = 0.03  # htdemucs_6s may be this much below RoFormer
TRANSCRIBER_MARGIN = 0.02  # ByteDance may be this much below Transkun
# Added after the figures, as the owner's "longer only without an alternative" asks, measured on
# the exact mixes with Transkun V2: RoFormer with one window per sample instead of BS-Roformer-SW's
# own two, and a small piano-only BS-RoFormer (the owner's "look for a faster one", 2026-12-06)
ONE_WINDOW = 1
SMALL = "tjpurdy/Piano-Separation-Model-small"  # CC BY-NC 4.0, weights never in the repository
SMALL_REVISION = "d9b10d71a9c24e116bd7404577cd2bfa67e4f67f"
SMALL_FILES = ("config.json", "model.safetensors", "inference.py")
ADDENDA = {
    f"roformer@{ONE_WINDOW}": "RoFormer, one window",
    "piano_small": "Piano-only small model",
}


# ---------------------------------------------------------------- the time scale


def per_four_minutes(seconds: float, duration: float) -> float:
    """A stage's time scaled to a song of 4 minutes."""
    return seconds * 240.0 / duration


# ---------------------------------------------------------------- the decision


def decide(results: dict) -> dict:
    """The module's rule, fixed before the figures (SPEC.md, `piano-measure`).

    `results["exact"][mix][separator][transcriber]["f1"]` and
    `results["minutes"][separator][transcriber]` (the whole analysis of a 4-minute song, the
    mean over every song) are what it reads."""
    exact, minutes = results["exact"], results["minutes"]

    def f1s(separator: str, transcriber: str) -> list[float]:
        return [exact[mix][separator][transcriber]["f1"] for mix in exact]

    def fast(separator: str, transcriber: str) -> bool:
        return minutes[separator][transcriber] * 60 <= FEW_MINUTES

    def separator_for(transcriber: str) -> str:
        demucs, roformer = f1s("htdemucs_6s", transcriber), f1s("roformer", transcriber)
        good = all(
            d >= F1_FLOOR and d >= r - SEPARATOR_MARGIN
            for d, r in zip(demucs, roformer, strict=True)
        )
        return "htdemucs_6s" if good else "roformer"

    separator = separator_for("transkun")
    reasons = [
        f"separator {separator}: htdemucs_6s F1 "
        + ", ".join(f"{f:.3f}" for f in f1s("htdemucs_6s", "transkun"))
        + " against RoFormer "
        + ", ".join(f"{f:.3f}" for f in f1s("roformer", "transkun"))
        + f" (needs ≥ {F1_FLOOR} and at most {SEPARATOR_MARGIN} below)"
    ]
    owner = False
    if not fast(separator, "transkun"):
        other = separator_for("bytedance")
        close = all(
            b >= t - TRANSCRIBER_MARGIN
            for b, t in zip(f1s(other, "bytedance"), f1s(separator, "transkun"), strict=True)
        )
        if fast(other, "bytedance") and close:
            owner = True
            reasons.append(
                f"Transkun takes {minutes[separator]['transkun']:.1f} min, ByteDance with "
                f"{other} {minutes[other]['bytedance']:.1f} min at about the same F1: "
                "the owner decides (decision 3)"
            )
        else:
            reasons.append(
                f"the analysis takes {minutes[separator]['transkun']:.1f} min, longer than a few; "
                "no other pipeline is both faster and as good"
            )
    return {
        "separator": separator,
        "transcriber": "transkun",
        "owner_decides": owner,
        "minutes": minutes[separator]["transkun"],
        "reasons": reasons,
    }


# ---------------------------------------------------------------- running the pipelines


def _python(environment: Path) -> str:
    return str(environment / ".venv" / "bin" / "python")


def _timed(command: list[str], **kwargs) -> float:
    start = time.monotonic()
    subprocess.run(command, check=True, **kwargs)
    return time.monotonic() - start


def _small_model() -> Path:
    """The small piano model's files at the pinned revision, in the cache."""
    folder = CACHE / "piano-small" / SMALL_REVISION
    folder.mkdir(parents=True, exist_ok=True)
    for name in SMALL_FILES:
        if not (folder / name).exists():
            url = f"https://huggingface.co/{SMALL}/resolve/{SMALL_REVISION}/{name}"
            subprocess.run(["curl", "-sfL", "-o", str(folder / name), url], check=True)
    return folder


def separate_small(audio: Path, out: Path) -> float:
    """The small piano model through its own inference.py (read before its first run)."""
    model = _small_model()
    with tempfile.TemporaryDirectory() as tmp:
        command = [
            _python(HERE / "piano_small"),
            "-I",
            str(model / "inference.py"),
            "--input_dir",
            str(audio),
            "--output_dir",
            tmp,
            "--checkpoint_path",
            str(model / "model.safetensors"),
            "--config_path",
            str(model / "config.json"),
        ]
        took = _timed(command)
        shutil.move(Path(tmp) / f"{audio.stem}_Piano.wav", out)
    return took


def separate(separator: str, audio: Path, out: Path, overlap: int | None = None) -> float:
    if separator == "piano_small":
        return separate_small(audio, out)
    script = HERE / "separate.py"
    if separator == "htdemucs_6s":
        environment = ROOT / "adapters" / "separators" / "demucs"
        weights = CACHE / "htdemucs_6s"
    else:
        environment = ROOT / "adapters" / "separators" / "roformer"
        weights = environment / "weights"
    weights.mkdir(parents=True, exist_ok=True)
    command = [_python(environment), str(script), separator, str(weights), str(audio), str(out)]
    if overlap is not None:
        command.append(str(overlap))
    return _timed(command)


def transcribe(transcriber: str, audio: Path, out: Path) -> float:
    if transcriber == "transkun":
        home = ROOT / "adapters" / "transcribers" / "transkun"
        with tempfile.TemporaryDirectory() as tmp:
            command = [_python(home), str(home / "run.py"), "--in", str(audio), "--out", tmp]
            took = _timed([*command, "--device", "cpu"])
            shutil.move(Path(tmp) / "piano.mid", out)
        return took
    checkpoint = CACHE / "bytedance" / "note_F1=0.9677_pedal_F1=0.9186.pth"
    script = HERE / "bytedance" / "transcribe.py"
    command = [_python(HERE / "bytedance"), str(script), str(checkpoint), str(audio), str(out)]
    return _timed(command)


def duration(audio: Path) -> float:
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(audio),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return float(probe.stdout.strip())


def _input(name: str, suffix: str = "") -> Path:
    found = sorted(INPUT.glob(f"{name}{suffix}.*")) if suffix else sorted(INPUT.glob(f"{name}.*"))
    found = [path for path in found if not path.name.endswith((".ref.mid", ".clean.mp3"))]
    if len(found) != 1:
        raise SystemExit(f"{INPUT}: expected one file for {name}{suffix}, found {found}")
    return found[0]


def run_all(log: Callable[[str], None] = print) -> dict:
    """Runs every stage that has no output yet and records its time in `times.json`."""
    times_path = DATA / "times.json"
    times = json.loads(times_path.read_text()) if times_path.exists() else {}

    def stage(key: str, out: Path, work: Callable[[], float]) -> None:
        if out.exists() and key in times:
            return
        log(f"{key} …")
        out.parent.mkdir(parents=True, exist_ok=True)
        times[key] = work()
        times_path.write_text(json.dumps(times, indent=1, sort_keys=True))
        log(f"{key}: {times[key]:.0f} s")

    songs = {name: _input(name, ".mix") for name in EXACT} | {name: _input(name) for name in OWN}
    for name in EXACT:
        clean = INPUT / f"{name}.clean.mp3"
        for transcriber in TRANSCRIBERS:
            out = DATA / name / f"clean.{transcriber}.mid"
            stage(
                f"{name}/clean/{transcriber}",
                out,
                lambda t=transcriber, o=out, c=clean: transcribe(t, c, o),
            )
    for name, audio in songs.items():
        times[f"{name}/duration"] = duration(audio)
        for separator in SEPARATORS:
            stem = DATA / name / f"{separator}.wav"
            stage(
                f"{name}/{separator}", stem, lambda s=separator, a=audio, o=stem: separate(s, a, o)
            )
            for transcriber in TRANSCRIBERS:
                out = DATA / name / f"{separator}.{transcriber}.mid"
                stage(
                    f"{name}/{separator}/{transcriber}",
                    out,
                    lambda t=transcriber, s=stem, o=out: transcribe(t, s, o),
                )
    for name in EXACT:
        for addendum in ADDENDA:
            separator, _, windows = addendum.partition("@")
            overlap = int(windows) if windows else None
            stem = DATA / name / f"{addendum}.wav"
            stage(
                f"{name}/{addendum}",
                stem,
                lambda s=separator, a=songs[name], o=stem, w=overlap: separate(s, a, o, w),
            )
            out = DATA / name / f"{addendum}.transkun.mid"
            stage(
                f"{name}/{addendum}/transkun",
                out,
                lambda s=stem, o=out: transcribe("transkun", s, o),
            )
    times_path.write_text(json.dumps(times, indent=1, sort_keys=True))
    return times


def evaluate(times: dict) -> dict:
    """Every figure of the report, from the MIDIs in DATA and the times."""
    exact: dict = {}
    for name in EXACT:
        reference = read_midi(INPUT / f"{name}.ref.mid")
        exact[name] = {"notes": len(reference)}
        for transcriber in TRANSCRIBERS:
            shift = offset(reference, read_midi(DATA / name / f"clean.{transcriber}.mid"))
            clean = read_midi(DATA / name / f"clean.{transcriber}.mid")
            exact[name].setdefault("clean", {})[transcriber] = scores(reference, clean, shift)
            for separator in SEPARATORS:
                estimate = read_midi(DATA / name / f"{separator}.{transcriber}.mid")
                figures = scores(reference, estimate, shift)
                figures["low"] = low_share(reference, estimate, shift)
                figures["notes"] = len(estimate)
                figures["shift_ms"] = round(shift * 1000)
                exact[name].setdefault(separator, {})[transcriber] = figures
    own: dict = {}
    for name in OWN:
        baseline = read_midi(DATA / name / f"{BASELINE[0]}.{BASELINE[1]}.mid")
        for separator in SEPARATORS:
            for transcriber in TRANSCRIBERS:
                estimate = read_midi(DATA / name / f"{separator}.{transcriber}.mid")
                own.setdefault(name, {}).setdefault(separator, {})[transcriber] = {
                    "agreement": scores(baseline, estimate)["f1"],
                    "notes": len(estimate),
                }
    minutes: dict = {}
    for separator in SEPARATORS:
        for transcriber in TRANSCRIBERS:
            per_song = [
                per_four_minutes(
                    times[f"{name}/{separator}"] + times[f"{name}/{separator}/{transcriber}"],
                    times[f"{name}/duration"],
                )
                / 60
                for name in (*EXACT, *OWN)
            ]
            minutes.setdefault(separator, {})[transcriber] = float(np.mean(per_song))
    stages: dict = {}
    for name in (*EXACT, *OWN):
        length = times[f"{name}/duration"]
        stages[name] = {"duration_s": length}
        for separator in SEPARATORS:
            stages[name][separator] = times[f"{name}/{separator}"]
            for transcriber in TRANSCRIBERS:
                stages[name][f"{separator}/{transcriber}"] = times[
                    f"{name}/{separator}/{transcriber}"
                ]
    results = {"exact": exact, "own": own, "minutes": minutes, "stages": stages}
    results["decision"] = decide(results)
    results["addenda"] = addenda(times)
    return results


def addenda(times: dict) -> dict:
    """The addenda's separators with Transkun V2 on the exact mixes, beside RoFormer's."""
    figures: dict = {}
    for name in EXACT:
        reference = read_midi(INPUT / f"{name}.ref.mid")
        shift = offset(reference, read_midi(DATA / name / "clean.transkun.mid"))
        for addendum in ("roformer", *ADDENDA):
            estimate = read_midi(DATA / name / f"{addendum}.transkun.mid")
            key = f"{name}/{addendum}"
            figures.setdefault(name, {})[addendum] = scores(reference, estimate, shift) | {
                "low": low_share(reference, estimate, shift),
                "notes": len(estimate),
                "separate_s": times[key],
                "minutes": per_four_minutes(
                    times[key] + times[f"{key}/transkun"], times[f"{name}/duration"]
                )
                / 60,
            }
    return figures


# ---------------------------------------------------------------- the report

NAMES = {
    "htdemucs_6s": "Demucs htdemucs_6s",
    "roformer": "RoFormer",
    "transkun": "Transkun V2",
    "bytedance": "ByteDance",
}


def report(results: dict, machine: str) -> str:
    lines = [
        "# piano-measure: the piano's separator and transcriber",
        "",
        'Module `piano-measure` (SPEC.md, "Piano"). Written by `scripts/piano_measure.py report`',
        f"from `data/piano-measure/results.json`; the times are this laptop's CPU ({machine}).",
        "",
        "## Note F1 on the exact mixes",
        "",
        "Pitch and onset within 50 ms (`mir_eval`, no offsets); precision / recall / F1; "
        '"below C3" is the share of the reference\'s notes under C3 that are found.',
        "",
        "| Mix | Pipeline | Notes | Precision | Recall | F1 | Below C3 |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for name in EXACT:
        figures = results["exact"][name]
        title = f"{EXACT_TITLES[name]} ({figures['notes']} notes)"
        for transcriber in TRANSCRIBERS:
            clean = figures["clean"][transcriber]
            lines.append(
                f"| {title} | the clean rendering, {NAMES[transcriber]} | | "
                f"{clean['precision']:.3f} | {clean['recall']:.3f} | {clean['f1']:.3f} | |"
            )
            title = ""
        for separator in SEPARATORS:
            for transcriber in TRANSCRIBERS:
                f = figures[separator][transcriber]
                lines.append(
                    f"| | {NAMES[separator]} + {NAMES[transcriber]} | {f['notes']} | "
                    f"{f['precision']:.3f} | {f['recall']:.3f} | **{f['f1']:.3f}** | "
                    f"{f['low']:.2f} |"
                )
    lines += [
        "",
        "## Time on the laptop",
        "",
        "Each stage alone, in seconds; the last rows scale the whole analysis (separation and "
        "transcription) to a song of 4 minutes, as the mean over the five songs.",
        "",
        "| Song | Length | "
        + " | ".join(NAMES[s] for s in SEPARATORS)
        + " | "
        + " | ".join(f"{NAMES[t]} on {NAMES[s]}" for s in SEPARATORS for t in TRANSCRIBERS)
        + " |",
        "|---|---:|" + "---:|" * (len(SEPARATORS) + len(SEPARATORS) * len(TRANSCRIBERS)),
    ]
    for name in (*EXACT, *OWN):
        stage = results["stages"][name]
        cells = [f"{stage[s]:.0f}" for s in SEPARATORS] + [
            f"{stage[f'{s}/{t}']:.0f}" for s in SEPARATORS for t in TRANSCRIBERS
        ]
        title = EXACT_TITLES.get(name) or OWN[name]
        lines.append(f"| {title} | {stage['duration_s']:.0f} s | " + " | ".join(cells) + " |")
    lines += ["", "| Pipeline | Minutes for a 4-minute song |", "|---|---:|"]
    for separator in SEPARATORS:
        for transcriber in TRANSCRIBERS:
            minutes = results["minutes"][separator][transcriber]
            lines.append(f"| {NAMES[separator]} + {NAMES[transcriber]} | {minutes:.1f} |")
    lines += [
        "",
        "## Agreement on the own songs",
        "",
        f"Note F1 of each pipeline against {NAMES[BASELINE[0]]} + {NAMES[BASELINE[1]]} (the "
        "spike's best; no exact reference exists for these songs), and the number of notes.",
        "",
        "| Song | "
        + " | ".join(f"{NAMES[s]} + {NAMES[t]}" for s in SEPARATORS for t in TRANSCRIBERS)
        + " |",
        "|---|" + "---:|" * (len(SEPARATORS) * len(TRANSCRIBERS)),
    ]
    for name in OWN:
        cells = []
        for separator in SEPARATORS:
            for transcriber in TRANSCRIBERS:
                f = results["own"][name][separator][transcriber]
                cells.append(f"{f['agreement']:.2f} ({f['notes']})")
        lines.append(f"| {OWN[name]} | " + " | ".join(cells) + " |")
    decision = results["decision"]
    lines += [
        "",
        "## Decision",
        "",
        "The rule, fixed before the figures (SPEC.md): at most 5 minutes for a 4-minute song; "
        f"htdemucs_6s if its F1 is at least {F1_FLOOR} on both mixes and at most "
        f"{SEPARATOR_MARGIN} below RoFormer's, else RoFormer; Transkun V2, unless it alone takes "
        "the analysis past 5 minutes while ByteDance stays within them at an F1 at most "
        f"{TRANSCRIBER_MARGIN} lower (then the owner decides).",
        "",
        f"- **Separator:** {NAMES[decision['separator']]}",
        f"- **Transcriber:** {NAMES[decision['transcriber']]}"
        + (" (the owner decides, see below)" if decision["owner_decides"] else ""),
        f"- **The piano analysis of a 4-minute song:** about {decision['minutes']:.1f} minutes",
    ]
    lines += [f"- {reason}" for reason in decision["reasons"]]
    if "addenda" in results:
        lines += [
            "",
            "## Addenda: faster separators",
            "",
            "Measured after the figures above, as the owner allows a longer analysis only when "
            "there is no alternative, on the exact mixes with Transkun V2 and the same laptop. "
            "**RoFormer, one window:** BS-Roformer-SW covers each sample with two windows (its "
            f"config's `num_overlap: 2`); with {ONE_WINDOW} the separation does half the work. "
            f"**Piano-only small model:** [{SMALL}](https://huggingface.co/{SMALL}) at revision "
            f"`{SMALL_REVISION[:7]}`, a BS-RoFormer of 17 MB trained on the piano alone (CC BY-NC "
            "4.0), through its own `inference.py` (overlap 0.25).",
            "",
            "| Mix | Separator | Notes | Precision | Recall | F1 | Below C3 | Separation | "
            "Minutes for 4 minutes |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
        names = {"roformer": "RoFormer, two windows"} | ADDENDA
        for name in EXACT:
            for index, addendum in enumerate(names):
                f = results["addenda"][name][addendum]
                lines.append(
                    f"| {EXACT_TITLES[name] if index == 0 else ''} | {names[addendum]} | "
                    f"{f['notes']} | {f['precision']:.3f} | {f['recall']:.3f} | "
                    f"**{f['f1']:.3f}** | {f['low']:.2f} | {f['separate_s']:.0f} s | "
                    f"{f['minutes']:.1f} |"
                )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("what", choices=("run", "report"))
    args = parser.parse_args(argv)
    if args.what == "run":
        times = run_all()
        results = evaluate(times)
        (DATA / "results.json").write_text(json.dumps(results, indent=1, sort_keys=True))
        print(json.dumps(results["decision"], indent=1))
        return 0
    results = json.loads((DATA / "results.json").read_text())
    machine = subprocess.run(
        ["sh", "-c", "grep -m1 'model name' /proc/cpuinfo | cut -d: -f2"],
        capture_output=True,
        text=True,
    ).stdout.strip()
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(report(results, machine or "unknown CPU"))
    print(REPORT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
