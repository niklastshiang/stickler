"""Writing a JSON file atomically: the app's settings, recent songs and corrections."""

from __future__ import annotations

import json
from pathlib import Path


def write(store: Path, data: object, *, ensure_ascii: bool = True) -> None:
    """Writes `data` to `store` through a `.part` file, so a half-written file never replaces
    the old one (it would lose the list)."""
    store.parent.mkdir(parents=True, exist_ok=True)
    part = store.with_suffix(".json.part")
    part.write_text(json.dumps(data, ensure_ascii=ensure_ascii, indent=1), encoding="utf-8")
    part.replace(store)
