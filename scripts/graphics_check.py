"""The two separators set up as the apps do it for a graphics card, and run on a 10 s clip
(SPEC.md, module `graphics-card`; workflow `models-graphics`).

    uv run python scripts/graphics_check.py cuda   # an NVIDIA card's programs, here on the CPU
    uv run python scripts/graphics_check.py metal  # the graphics chip of a Mac

GitHub's runners have no NVIDIA card: `cuda` shows that the programs install from the locks, are
PyTorch for CUDA, and compute. `metal` fails when a model does not run on the chip.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from stickler import adapters, gpu

ROOT = Path(__file__).resolve().parents[1]


def clip(path: Path) -> Path:
    """Ten seconds of a chord with noise, in stereo."""
    sound = "sine=f=220:d=10[a];sine=f=330:d=10[b];anoisesrc=d=10:a=0.1[c];[a][b][c]amix=3"
    cmd = ["ffmpeg", "-v", "error", "-filter_complex", sound, "-ac", "2", "-ar", "44100", str(path)]
    subprocess.run(cmd, check=True)
    return path


def torch_version(spec: adapters.AdapterSpec) -> str:
    found = subprocess.run(
        [str(adapters._cuda_python(spec)), "-c", "import torch; print(torch.__version__)"],
        check=True,
        capture_output=True,
        text=True,
    )
    return found.stdout.strip()


def size_gb(folder: Path) -> float:
    return sum(p.stat().st_size for p in folder.rglob("*") if p.is_file()) / 1e9


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("card", choices=["cuda", "metal"])
    card = parser.parse_args().card
    found = adapters.discover(ROOT / "adapters")
    failed = []
    print("| Model | Programs | Usual ones | Computed on | Seconds |\n|---|---|---|---|---|")
    with tempfile.TemporaryDirectory() as tmp:
        song = clip(Path(tmp) / "clip.wav")
        for name in gpu.ADAPTERS:
            spec = found[name]
            environment, version = ".venv", "Metal"
            if card == "cuda":
                environment, version = adapters.CUDA_ENV, torch_version(spec)
            device = "auto" if card == "cuda" else "gpu"
            result = adapters.run_adapter(spec, song, Path(tmp) / name, device=device)
            meta = result.meta or {}
            size = size_gb(spec.path / environment)
            ran = f"{meta.get('device')} | {meta.get('seconds')}"
            usual = size_gb(spec.path / ".venv")
            print(f"| {name} | {version}, {size:.2f} GB | {usual:.2f} GB | {ran} |")
            if not result.ok:
                failed.append(f"{name}: {result.error}")
            elif card == "cuda" and "+cu" not in version:
                failed.append(f"{name}: PyTorch {version} is not for CUDA")
            elif card == "metal" and meta.get("device") != "gpu":
                failed.append(f"{name}: did not compute on the graphics chip")
    print("\n".join(failed), file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
