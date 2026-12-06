"""Stickler adapter: BS-RoFormer (checkpoint "SW", six stems) separates the piano into piano.wav.

The drums' `roformer` adapter with the piano's stem and one window over each sample instead of
the checkpoint's two (`piano-measure`'s addendum: half the time, note F1 0.886 and 0.897
against 0.888 and 0.904). The output file with "(piano)" in its name is chosen, regardless of
case.
"""

import tempfile
from importlib.metadata import version
from pathlib import Path

import soundfile
from audio_separator.separator import Separator
from common import MODEL, WEIGHTS, WINDOWS
from stickler_adapter import run


def separate(audio: Path, out_dir: Path, device: str) -> None:
    # Device: audio-separator uses the GPU by itself if torch sees one; this adapter has only
    # the CPU environment (SPEC.md, module `piano-adapter`, assumption 5).
    with tempfile.TemporaryDirectory() as tmp:
        separator = Separator(
            model_file_dir=str(WEIGHTS),
            output_dir=tmp,
            output_format="WAV",
            output_single_stem="piano",
            mdxc_params={
                "segment_size": 256,
                "override_model_segment_size": False,
                "batch_size": None,
                "overlap": WINDOWS,
                "pitch_shift": 0,
            },
        )
        separator.load_model(model_filename=MODEL)
        outputs = separator.separate(str(audio))
        piano = [f for f in outputs if "(piano)" in Path(f).name.lower()]
        if len(piano) != 1:
            raise RuntimeError(f"Piano stem is ambiguous in {outputs}")
        samples, sample_rate = soundfile.read(Path(tmp) / Path(piano[0]).name, always_2d=True)
    soundfile.write(out_dir / "piano.wav", samples, sample_rate, subtype="PCM_24")


if __name__ == "__main__":
    run(
        separate,
        stage="separators",
        adapter="roformer_piano",
        version=f"audio-separator {version('audio-separator')}/{MODEL}/windows={WINDOWS}",
    )
