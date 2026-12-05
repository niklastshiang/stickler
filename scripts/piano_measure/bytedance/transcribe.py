"""A piano MIDI with ByteDance's transcription, for piano-measure (scripts/piano_measure.py).
Runs in this folder's environment; fetches the weights (Zenodo 4034264, CC BY 4.0) to the
given path on first use.

    transcribe.py <checkpoint.pth> <audio> <out.mid>
"""

import sys
from pathlib import Path

import librosa
import torch
from piano_transcription_inference import PianoTranscription, sample_rate

if __name__ == "__main__":
    checkpoint, audio_path, out = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    checkpoint.parent.mkdir(parents=True, exist_ok=True)
    # the package's load_audio calls a librosa function that no longer exists; librosa.load
    # gives the same: mono at the model's 16 kHz
    audio, _ = librosa.load(audio_path, sr=sample_rate, mono=True)
    model = PianoTranscription(checkpoint_path=str(checkpoint), device=torch.device("cpu"))
    model.transcribe(audio, out)
