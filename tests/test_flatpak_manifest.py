"""The Flatpak's manifest (SPEC.md, module `packaging`)."""

import hashlib
import importlib.util
from pathlib import Path

import yaml

from stickler.adapters import adapter_python

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "packaging" / "flatpak" / "ng.tshia.Stickler.yml"

_spec = importlib.util.spec_from_file_location("tools", ROOT / "scripts" / "mac_bundle_tools.py")
tools = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tools)


def test_the_translations_stay_inside_the_app():
    """flatpak-builder moves share/locale into a separate .Locale extension by default, which a
    single-file bundle (`flatpak build-bundle`, the release's Stickler-<v>.flatpak) does not
    carry: the app then showed its own texts in English and GTK's in German (owner,
    2026-11-22). With separate-locales off, the .mo files ship inside the app."""
    manifest = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    assert manifest.get("separate-locales") is False


def test_every_model_of_the_app_finds_its_python_in_the_sandbox():
    """The piano's RoFormer needs Python 3.12 and the runtime has 3.14: with uv kept to the
    runtime's Python it could never have been set up (found 2026-12-07)."""
    arguments = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))["finish-args"]
    wanted = {adapter_python(ROOT / "adapters" / name) for name in tools.APP_ADAPTERS}
    assert wanted == {"3.12", "3.14"}
    assert "--env=UV_PYTHON_DOWNLOADS=automatic" in arguments  # for what the runtime lacks
    assert "--env=UV_PYTHON_PREFERENCE=system" in arguments  # the runtime's own where it fits
    assert "--share=network" in arguments


def test_both_licences_of_uv_ship_in_the_flatpak_and_match_the_ones_in_the_repo():
    """uv is MIT or Apache-2.0 and its release archive carries neither text."""
    manifest = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    module = next(m for m in manifest["modules"] if isinstance(m, dict) and m["name"] == "uv")
    commands = "\n".join(module["build-commands"])
    pins = (ROOT / "scripts" / "pins.env").read_text(encoding="utf-8")
    for name, pin in (("LICENSE-MIT", "UV_MIT_SHA256"), ("LICENSE-APACHE", "UV_APACHE_SHA256")):
        assert f"/app/share/licenses/ng.tshia.Stickler/uv-{name}" in commands
        source = next(s for s in module["sources"] if s.get("path", "").endswith(f"/{name}"))
        shipped = (MANIFEST.parent / source["path"]).resolve()
        assert shipped == (ROOT / "packaging/licenses/uv" / name).resolve()
        # the text of the pinned uv version
        assert f"{pin}={hashlib.sha256(shipped.read_bytes()).hexdigest()}" in pins
