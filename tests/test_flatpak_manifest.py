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


UV_LICENCES = {  # of uv 0.13.9's tag
    "LICENSE-MIT": "860e3d7a86b84e6a7012c7a635fc64df475cebc6cce34dfeb73a5982ec58176c",
    "LICENSE-APACHE": "c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4",
}


def test_both_licences_of_uv_ship_in_the_flatpak_from_the_repo():
    """uv is MIT or Apache-2.0 and its release archive carries neither text."""
    manifest = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    module = next(m for m in manifest["modules"] if isinstance(m, dict) and m["name"] == "uv")
    commands = "\n".join(module["build-commands"])
    archive = next(s for s in module["sources"] if s["type"] == "archive")
    assert "/0.13.9/" in archive["url"]  # another uv: compare its tag's licences, then the hashes
    for name in ("LICENSE-MIT", "LICENSE-APACHE"):
        assert f"/app/share/licenses/ng.tshia.Stickler/uv-{name}" in commands
        # the repository's own copy, not a download: raw.githubusercontent.com broke a build
        source = next(s for s in module["sources"] if s.get("path", "").endswith(f"/{name}"))
        text = (MANIFEST.parent / source["path"]).read_bytes()
        assert hashlib.sha256(text).hexdigest() == UV_LICENCES[name]
