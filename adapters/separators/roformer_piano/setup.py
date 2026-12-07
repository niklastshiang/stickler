"""Puts BS-Roformer-SW into weights/: from the drums' RoFormer when it is set up (the same
SHA-256), else downloaded by audio-separator; then loads it once, so audio-separator fetches
whatever small files it still wants beside it."""

import tempfile
from pathlib import Path

import certifi
from audio_separator.separator import Separator
from certificates import trust_system_certificates
from common import DRUMS_WEIGHTS, MODEL, SHA256, WEIGHTS
from weights import take_or_fetch


def load() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        Separator(model_file_dir=str(WEIGHTS), output_dir=tmp).load_model(model_filename=MODEL)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as certificates:
        trust_system_certificates(Path(certifi.where()), Path(certificates) / "trusted.pem")
        how = take_or_fetch(WEIGHTS, DRUMS_WEIGHTS, MODEL, SHA256, load)
        load()
    print(f"{MODEL} in {WEIGHTS} ({how})")
