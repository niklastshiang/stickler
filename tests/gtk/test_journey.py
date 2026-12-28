"""The whole way through the app (SPEC.md, module `journey`): a song opened, corrected and saved
as a PDF, the app ended and started again, the correction still there. The app runs in processes of
its own on the stand-in models of scripts/bridge_stand_ins.py; only the file dialog is answered for
it (tests/gtk/journey.py)."""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.gtk

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("stand_ins", ROOT / "scripts/bridge_stand_ins.py")
assert _spec and _spec.loader
stand_ins = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(stand_ins)


def test_a_corrected_song_is_still_corrected_after_the_app_was_ended(tmp_path):
    song = stand_ins.quiet_song(tmp_path / "Groove.wav")
    pdf = tmp_path / "Groove.pdf"
    environment = {
        **os.environ,  # with the test's own XDG folders (conftest.py)
        "STICKLER_ADAPTERS": str(stand_ins.set_up(tmp_path / "models")),
        "STICKLER_RESULTS_CACHE": str(tmp_path / "results"),
        "LANGUAGE": "en",
        "PYTHONIOENCODING": "utf-8",
    }

    def app(*arguments) -> None:
        ran = subprocess.run(
            [sys.executable, str(ROOT / "tests/gtk/journey.py"), *map(str, arguments)],
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=330,
        )
        print(ran.stdout, ran.stderr, sep="\n")  # shown by pytest when the test fails
        assert ran.returncode == 0, f"{arguments[0]}: ended with {ran.returncode}"
        assert "CRITICAL" not in ran.stderr

    app("write", song, pdf)
    checked = subprocess.run(
        [sys.executable, str(ROOT / "scripts/check_pdf.py"), str(pdf), "--pages", "1"],
        capture_output=True,
        text=True,
    )
    assert checked.returncode == 0, checked.stdout + checked.stderr
    app("again", song)
