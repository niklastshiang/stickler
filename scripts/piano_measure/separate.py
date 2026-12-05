"""The piano stem of a song, for piano-measure (scripts/piano_measure.py). Runs in a drum
adapter's environment: Demucs's for `htdemucs_6s`, RoFormer's for `roformer`.

    separate.py htdemucs_6s|roformer <weights folder> <audio> <out.wav>
"""

import os
import shutil
import sys
import tempfile
from pathlib import Path


def demucs_piano(weights: Path, audio: Path, out: Path) -> None:
    os.environ["HF_HUB_CACHE"] = str(weights)  # the six-stem weights apart from the adapter's
    import demucs.api

    separator = demucs.api.Separator(model="htdemucs_6s", device="cpu", progress=False)
    _, stems = separator.separate_audio_file(audio)
    demucs.api.save_audio(stems["piano"], out, samplerate=separator.samplerate)


def roformer_piano(weights: Path, audio: Path, out: Path) -> None:
    from audio_separator.separator import Separator

    with tempfile.TemporaryDirectory() as tmp:
        separator = Separator(
            model_file_dir=str(weights),
            output_dir=tmp,
            output_format="WAV",
            output_single_stem="piano",
        )
        separator.load_model(model_filename="BS-Roformer-SW.ckpt")
        written = [name for name in separator.separate(str(audio)) if "(piano)" in name.lower()]
        if len(written) != 1:
            raise SystemExit(f"expected one piano stem, got {written}")
        shutil.copy(Path(tmp) / Path(written[0]).name, out)


if __name__ == "__main__":
    kind, weights, audio, out = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
    {"htdemucs_6s": demucs_piano, "roformer": roformer_piano}[kind](weights, audio, out)
