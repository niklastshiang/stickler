"""Shared test setup."""

import os
from pathlib import Path

import pytest
from adapter_fixtures import copy_adapter_fixtures
from procs import Processes


@pytest.fixture(autouse=True)
def _isolate_from_outer_git(monkeypatch):
    """Under `git commit` the pre-commit hook inherits GIT_DIR, GIT_INDEX_FILE and friends.
    Tests that create their own repositories must not operate on the outer one."""
    for name in [n for n in os.environ if n.startswith("GIT_")]:
        monkeypatch.delenv(name)


@pytest.fixture(autouse=True)
def _no_graphics_card(monkeypatch):
    """The computer the tests run on has no graphics card (a Mac or a PC of ours has); tests of
    the card say otherwise."""
    from stickler import gpu

    monkeypatch.setattr(gpu, "card", lambda: None)


@pytest.fixture
def processes() -> type[Processes]:
    return Processes


@pytest.fixture
def adapter_fixtures(tmp_path_factory) -> Path:
    """The adapters root of a private copy of `tests/fixtures/adapters`."""
    return copy_adapter_fixtures(tmp_path_factory.mktemp("fixture-adapters"))
