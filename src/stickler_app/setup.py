"""The setup assistant's decisions (SPEC.md, module `setup-assistant`; design screens 1–3),
without GTK: what the start shows, the steps of what is missing, a step's progress in bytes,
and which server a failed step names."""

from __future__ import annotations

import os
import shutil
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from stickler_app import graphics, session, steps
from stickler_app.i18n import N_, _, ngettext, number

# what a step adds on disk, from docs/requirements.md (uv's cache and the adapter's folder)
SIZES = {
    "environment:adtof": 900_000_000,  # its programs, the model included
    "environment:beat_this": 800_000_000,
    "weights:beat_this": 78_000_000,
    # the piano's two (SPEC.md, module `piano-app`, scope 2)
    "environment:roformer_piano": 1_300_000_000,
    "weights:roformer_piano": 700_000_000,
    "environment:transkun": 1_000_000_000,  # its programs, the model included
}
DETAIL_LINES = 8


def extra_size(adapter: str) -> int:
    """What the adapter's programs take beyond the usual when they are for an NVIDIA card."""
    return graphics.NVIDIA_EXTRA if graphics.setup_device(adapter) == "cuda" else 0


def step_size(step_id: str) -> int | None:
    """What the step adds on disk."""
    size = SIZES.get(step_id)
    kind, _sep, adapter = step_id.partition(":")
    return size + extra_size(adapter) if size is not None and kind == "environment" else size


@dataclass(frozen=True)
class Prerequisite:
    """Something the PC lacks before any model can be downloaded: what to say, where to get
    it, and the link's words."""

    text: str
    link: str
    label: str


def prerequisite(
    env: Mapping[str, str] = os.environ, platform: str = sys.platform
) -> Prerequisite | None:
    """Windows only: PyTorch needs Microsoft's Visual C++ Redistributable (msvcp140.dll in
    System32). Without it the download would fail late with a misleading message."""
    if platform != "win32":
        return None
    root = env.get("SystemRoot") or env.get("windir") or r"C:\Windows"
    if (Path(root) / "System32" / "msvcp140.dll").is_file():
        return None
    return Prerequisite(
        # Translators: shown on the Windows app's first-start dialog when the runtime that
        # PyTorch needs (Microsoft's Visual C++ Redistributable) is missing on the PC
        text=_(
            "Stickler needs Microsoft’s Visual C++ Redistributable, which this PC does not "
            "have. Install it, then start Stickler again."
        ),
        link="https://aka.ms/vs/17/release/vc_redist.x64.exe",
        # Translators: the text of the link to Microsoft's installer for that runtime
        label=_("Download from Microsoft"),
    )


def start_page(missing: list[str], *, agreed: bool) -> str:
    """ "none" when Fast is set up; else "consent", or "download" once agreed (an interrupted
    setup goes on by itself)."""
    if not missing:
        return "none"
    return "download" if agreed else "consent"


def step_ids(missing: list[str], has_weights: Callable[[str], bool]) -> tuple[str, ...]:
    """The order api.setup_adapters reports them in: each adapter's programs, then its model."""
    ids = []
    for adapter in missing:
        ids.append(f"environment:{adapter}")
        if has_weights(adapter):
            ids.append(f"weights:{adapter}")
    return tuple(ids)


def rows(state: session.SettingUp) -> list[steps.StepRow]:
    """The download's steps; the running one says how much it has downloaded."""
    shown = []
    for row in state.steps:
        done = amount(row.id, state.grown) if row.state == "running" else ""
        shown.append(
            replace(row, detail=done, progress=share(row.id, state.grown)) if done else row
        )
    return shown


def size_text(n: float) -> str:
    """ "650 MB" or "0.9 GB", in the reader's language."""
    if n >= 1_000_000_000:
        return _("{size:n} GB").format(size=number(round(n / 1e9, 1)))
    return _("{size:n} MB").format(size=number(round(n / 1e6)))


def share(step_id: str, grown: int) -> float:
    """How much of a running step's size it has used (0 to 1); its size must be known."""
    size = step_size(step_id)
    return min(max(grown, 0), size) / size


def amount(step_id: str, grown: int) -> str:
    """ "650 MB of 0.9 GB" for a running step."""
    size = step_size(step_id)
    if size is None:
        return ""
    done = min(max(grown, 0), size)
    return _("{done} of {total}").format(done=size_text(done), total=size_text(size))


def server(step_id: str) -> str:
    """Who a failed step needed (design screen 3)."""
    kind, _sep, adapter = step_id.partition(":")
    if kind == "environment":
        return _("the Python package servers (pypi.org, download.pytorch.org, github.com)")
    if adapter == "beat_this":
        return _("JKU Linz (cloud.cp.jku.at) and Stickler’s copy (github.com)")
    return _("the model’s server")


def details(error: str) -> str:
    lines = error.strip().splitlines()
    return "\n".join(lines[-DETAIL_LINES:])


def free_space(path: Path) -> int:
    """Free bytes on the disk that holds `path` (or its nearest existing parent). What a step
    used is the free space it took: cheap enough for twice a second, unlike walking uv's cache;
    other programs writing at the same time make it a little off."""
    while not path.exists() and path != path.parent:
        path = path.parent
    return shutil.disk_usage(path).free


def meter(step_id: str, root: Path, adapter_dir: Path) -> Callable[[], int]:
    """What a step has added so far, measured from when it starts. The programs: the free space
    they took. The model: the files under the adapter's weights/, since the free space also
    counted Python's first bytecode and showed "78 of 78 MB" half-way (owner, 2026-11-15)."""
    if step_id.startswith("weights:"):
        weights = adapter_dir / "weights"
        return lambda: sum(f.stat().st_size for f in weights.rglob("*") if f.is_file())
    before = free_space(root)
    return lambda: before - free_space(root)


# design screens 1 and 15: what each model does and its licence
MODELS = {
    "adtof": (
        N_("detects the hits"),
        N_("Its trained model is free for non-commercial use only (CC BY-NC-SA 4.0)."),
    ),
    "beat_this": (
        N_("finds the beat and the bars"),
        N_("MIT licence. Its model comes from the JKU Linz server."),
    ),
    "roformer_piano": (
        N_("separates the piano from the song"),
        N_("Licence unknown"),
    ),
    "transkun": (
        N_("detects the notes"),
        N_("Licence unknown"),
    ),
}


def model_text(adapter: str) -> tuple[str, str]:
    does, licence = MODELS.get(adapter, ("", ""))
    return (_(does) if does else "", _(licence) if licence else "")


def _model_bytes(adapter: str) -> int:
    return sum(size for step, size in SIZES.items() if step.endswith(f":{adapter}"))


def _gb(n: float) -> str:
    """Sizes on the consent page are in GB, as design screen 1 has them."""
    return _("{size:n} GB").format(size=number(round(n / 1e9, 1)))


def model_size(adapter: str, extra: int = 0) -> str:
    return _gb(_model_bytes(adapter) + extra)


def total_size(missing: Iterable[str]) -> str:
    return _gb(sum(_model_bytes(a) for a in missing))


def consent_words(missing: tuple[str, ...], instrument: str) -> tuple[str, str, str | None]:
    """The consent's heading, its first lines and the note under the list (design screens 1 and
    15): the first start's welcome with how many models are downloaded once; the piano's with
    what it needs (both models, or after an interrupted download perhaps one) and how long it
    takes; the drums' note names ADTOF's licence. None where there is no note."""
    count = len(missing)
    if instrument == "piano":
        note = _(
            "Writing the piano takes longer than the drums: about 10 minutes for a song of "
            "4 minutes, more on a slower computer."
        )
        if count == 1:
            return (
                _("The Piano Needs One More Model"),
                _(
                    "To write the piano part, Stickler needs one more trained model. It is "
                    "downloaded once; after that, everything runs on this computer, offline."
                ),
                note,
            )
        return (
            _("The Piano Needs Two More Models"),
            _(
                "To write the piano part, Stickler needs two more trained models. They are "
                "downloaded once; after that, everything runs on this computer, offline."
            ),
            note,
        )
    intro = ngettext(
        "To hear the drums, Stickler needs a trained model. It is downloaded once; after "
        "that, everything runs on this computer, offline.",
        "To hear the drums, Stickler needs {count} trained models. They are downloaded once; "
        "after that, everything runs on this computer, offline.",
        count,
    ).format(count=count)
    licence = None
    if "adtof" in missing:
        licence = _(
            "By downloading, you accept that ADTOF’s model is used for non-commercial "
            "purposes only."
        )
    return _("Welcome to Stickler"), intro, licence


SKIPPED = {"__pycache__", ".venv", "weights", ".pytest_cache"}  # never shipped, never replaced
WEIGHT_FILES = {"setup.py", "download.py", "common.py"}  # what decides an adapter's weights


def sync_adapters(shipped: Path, models: Path) -> int:
    """Copies the adapters' sources a packaged app ships into its writable models folder, file
    by file where they differ; the environments and weights there stay (uv sync and setup
    bring them up to date). Returns how many files were copied."""
    copied = 0
    for source in sorted(shipped.rglob("*")):
        relative = source.relative_to(shipped)
        if any(part in SKIPPED or part.startswith(".venv") for part in relative.parts):
            continue
        target = models / relative
        if source.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        elif not target.exists() or target.read_bytes() != source.read_bytes():
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_name(target.name + ".part")  # never a half-copied file
            shutil.copyfile(source, part)
            part.replace(target)
            copied += 1
            if source.name in WEIGHT_FILES and len(relative.parts) >= 3:
                # where the weights come from changed: setup must download them again
                adapter = models / relative.parts[0] / relative.parts[1]
                (adapter / "weights" / ".setup-complete").unlink(missing_ok=True)
    return copied
