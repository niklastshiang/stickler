"""Stickler adapter: Transkun V2 transcribes the piano into piano.mid.

As transkun's own command (`transkun.transcribe.main`, version 2.0.1) does it, without its
argument parsing and its `pkg_resources` lookup of the weights (setuptools 81 removed
`pkg_resources`): the model and its config from the wheel's `pretrained/` folder, the audio read
by transkun's `readAudio` (pydub, so ffmpeg) and resampled with soxr to the model's 44.1 kHz,
`model.transcribe` with the config's segment sizes, and transkun's `writeMidi`. piano.mid holds
one Acoustic Grand Piano track: a note per key press (pitch, onset, offset, velocity) and the
sustain pedal as control 64, as Transkun gives them.
"""

import sys
from importlib import resources
from pathlib import Path
from types import ModuleType

import moduleconf
import soxr
import torch
from stickler_adapter import run, torch_device
from transkun.Data import writeMidi
from transkun.transcribe import readAudio

VERSION = "transkun==2.0.1/pretrained-2.0"


def leave_out_mir_eval() -> None:
    """transkun's model module star-imports `transkun.Evaluation`, which imports mir_eval (and so
    SciPy) at its top but uses them only in its metrics for training. A stand-in that raises when
    something uses it keeps both out of the environment (about 35 MB to download)."""

    class Absent(ModuleType):
        def __getattr__(self, name: str) -> object:
            raise AttributeError(f"mir_eval is not installed in this adapter (wanted {name})")

    sys.modules.setdefault("mir_eval", Absent("mir_eval"))


def load_model(device: str) -> torch.nn.Module:
    leave_out_mir_eval()
    pretrained = resources.files("transkun") / "pretrained"
    conf = moduleconf.parseFromFile(str(pretrained / "2.0.conf"))
    transkun = conf["Model"].module.TransKun
    model = transkun(conf=conf["Model"].config).to(device)
    checkpoint = torch.load(str(pretrained / "2.0.pt"), map_location=device)
    model.load_state_dict(
        checkpoint.get("best_state_dict", checkpoint.get("state_dict")), strict=False
    )
    return model.eval()


def transcribe(audio: Path, out_dir: Path, device: str) -> None:
    device = torch_device(device)
    model = load_model(device)
    torch.set_grad_enabled(False)
    rate, samples = readAudio(str(audio))
    if rate != model.fs:
        samples = soxr.resample(samples, rate, model.fs)
    notes = model.transcribe(
        torch.from_numpy(samples).to(device),
        stepInSecond=None,
        segmentSizeInSecond=None,
        discardSecondHalf=False,
    )
    writeMidi(notes).write(str(out_dir / "piano.mid"))


if __name__ == "__main__":
    run(transcribe, stage="transcribers", adapter="transkun", version=VERSION)
