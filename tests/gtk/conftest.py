"""The app's tests never read or write the user's real data, cache or settings."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))  # the app tests' fakes


@pytest.fixture(autouse=True)
def _private_xdg_folders(tmp_path, monkeypatch):
    for name in ("XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME"):
        folder = tmp_path / name.lower()
        folder.mkdir()
        monkeypatch.setenv(name, str(folder))


@pytest.fixture(autouse=True)
def _models_set_up(monkeypatch):
    """The models count as set up (CI has none); setup tests say otherwise."""
    from stickler import api

    monkeypatch.setattr(api, "mode_ready", lambda *a, **kw: [])
