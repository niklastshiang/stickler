"""Stickler adapter: Demucs v4 (htdemucs_ft) separates the drum stem from the mix.

Uses the official Python API `demucs.api.Separator` with the command line's defaults
(split, overlap 0.25, shifts 1). htdemucs_ft is a bag of four fine-tuned models.

While it works, the segments done are written to progress.json (the Separator's callback), which
the runner shows as the separation's progress; the stems are the same without it.
"""

from pathlib import Path

import demucs
import demucs.api
import soundfile
from common import MODEL, report_progress, segments_done
from stickler_adapter import run, torch_device

OVERLAP = 0.25  # the command line's default, which the segments' count rests on


def separate(audio: Path, out_dir: Path, device: str) -> None:
    separator = demucs.api.Separator(
        model=MODEL, device=torch_device(device), overlap=OVERLAP, progress=False
    )
    segment = int(separator.samplerate * separator.model.models[0].segment)
    separator.update_parameter(
        callback=segments_done(
            lambda done, total: report_progress(out_dir, done, total),
            stride=int((1 - OVERLAP) * segment),
        )
    )
    _, stems = separator.separate_audio_file(audio)
    drums = stems["drums"].cpu().numpy().T  # (samples, channels)
    soundfile.write(out_dir / "drums.wav", drums, separator.samplerate, subtype="PCM_24")


if __name__ == "__main__":
    run(separate, stage="separators", adapter="demucs", version=f"{demucs.__version__}/{MODEL}")
