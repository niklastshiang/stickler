"""Stickler adapter: BS-RoFormer (checkpoint "SW", six stems) separates the piano into piano.wav.

The drums' `roformer` adapter with the piano's stem and one window over each sample instead of
the checkpoint's two (`piano-measure`'s addendum: half the time, note F1 0.886 and 0.897
against 0.888 and 0.904). The output file with "(piano)" in its name is chosen, regardless of
case.

While it works, the chunks done are written to progress.json, which the runner shows as the
separation's progress: the library has no callback, so the `tqdm` its MDXC separator walks the
chunks with is replaced by one that counts them (a test on the adapter fails if that name is
gone). The stem is the same without it.
"""

import tempfile
from importlib.metadata import version
from pathlib import Path

import soundfile
from audio_separator.separator import Separator
from audio_separator.separator.architectures import mdxc_separator
from common import MODEL, WEIGHTS, WINDOWS, counting, report_progress
from stickler_adapter import run


def separate(audio: Path, out_dir: Path, device: str) -> None:
    # audio-separator takes a graphics card by itself if torch sees one; on the CPU it is told so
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
        if device == "cpu":
            separator.torch_device = separator.torch_device_cpu
        separator.load_model(model_filename=MODEL)
        real_tqdm = mdxc_separator.tqdm
        mdxc_separator.tqdm = counting(real_tqdm, lambda d, t: report_progress(out_dir, d, t))
        try:
            outputs = separator.separate(str(audio))
        finally:
            mdxc_separator.tqdm = real_tqdm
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
