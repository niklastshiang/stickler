"""The FlatPark package (SPEC.md, module `flatpark`; ADR 0010): it stays in step with Stickler's
own Flatpak, its `.deb` and its MetaInfo, so a change there cannot leave it behind unnoticed."""

import re
import tomllib
from pathlib import Path
from xml.etree import ElementTree

import yaml

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "packaging" / "flatpark" / "ng.tshia.Stickler"
OURS = ROOT / "packaging" / "flatpak" / "ng.tshia.Stickler.yml"


def _yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _env(arguments: list[str]) -> dict[str, str]:
    pairs = (a.removeprefix("--env=").split("=", 1) for a in arguments if a.startswith("--env="))
    return dict(pairs)


def _extra_data() -> dict[str, dict]:
    sources = _yaml(PACKAGE / "ng.tshia.Stickler.yml")["modules"][0]["sources"]
    return {s["filename"]: s for s in sources if s["type"] == "extra-data"}


def test_it_grants_what_our_flatpak_grants_and_runs_on_its_runtime():
    theirs, ours = _yaml(PACKAGE / "ng.tshia.Stickler.yml"), _yaml(OURS)
    grants = [a for a in theirs["finish-args"] if not a.startswith("--env=")]
    assert grants == [a for a in ours["finish-args"] if not a.startswith("--env=")]
    for key in ("id", "runtime", "runtime-version", "sdk", "command", "separate-locales"):
        assert theirs[key] == ours[key], key
    env = _env(theirs["finish-args"])
    for name, value in _env(ours["finish-args"]).items():
        if name.startswith("UV_"):
            assert env[name] == value, name


def test_the_models_sources_are_where_apply_extra_leaves_the_debs_tree():
    """apply_extra moves the .deb's usr tree to /app/extra/stickler; the .deb puts the models'
    sources under usr/share/stickler and the app under usr/lib/stickler (packaging/nfpm.yaml)."""
    env = _env(_yaml(PACKAGE / "ng.tshia.Stickler.yml")["finish-args"])
    nfpm = (ROOT / "packaging" / "nfpm.yaml").read_text(encoding="utf-8")
    assert "dst: /usr/share/stickler\n" in nfpm and "dst: /usr/lib/stickler\n" in nfpm
    unpack = (PACKAGE / "apply_extra.sh").read_text(encoding="utf-8")
    assert "mv stage/usr stickler\n" in unpack
    assert env["STICKLER_ADAPTER_SOURCES"] == "/app/extra/stickler/share/stickler/adapters"
    assert "app=/app/extra/stickler/lib/stickler\n" in (PACKAGE / "stickler-wrapper").read_text()
    fonts = (PACKAGE / "fonts.conf").read_text(encoding="utf-8")
    assert "<dir>/app/extra/stickler/share/fonts/stickler</dir>" in fonts
    assert "dst: /usr/share/fonts/stickler\n" in nfpm


def test_every_file_of_the_package_is_built_in_and_the_copies_are_ours():
    sources = _yaml(PACKAGE / "ng.tshia.Stickler.yml")["modules"][0]["sources"]
    named = {s["path"] for s in sources if s["type"] == "file"}
    beside = {"flatpark.yml", "ng.tshia.Stickler.yml", "resolve-update.sh"}
    assert named == {p.name for p in PACKAGE.iterdir()} - beside
    copies = {
        "ng.tshia.Stickler.desktop": ROOT / "packaging" / "ng.tshia.Stickler.desktop",
        "ng.tshia.Stickler.svg": ROOT / "packaging" / "icons" / "ng.tshia.Stickler.svg",
        "ng.tshia.Stickler-symbolic.svg": ROOT
        / "packaging"
        / "icons"
        / "ng.tshia.Stickler-symbolic.svg",
    }
    for name, original in copies.items():
        assert (PACKAGE / name).read_bytes() == original.read_bytes(), name


def test_the_modules_it_leaves_out_are_named_for_flatparks_comparison():
    descriptor = _yaml(PACKAGE / "flatpark.yml")
    assert descriptor["upstream"]["manifest"] == str(OURS.relative_to(ROOT))
    ours = {Path(m).stem if isinstance(m, str) else m["name"] for m in _yaml(OURS)["modules"]}
    theirs = {m["name"] for m in _yaml(PACKAGE / "ng.tshia.Stickler.yml")["modules"]}
    assert ours - theirs == set(descriptor["upstream"]["accept_missing_modules"])
    assert theirs <= ours


def test_the_metainfo_is_ours_with_the_release_it_pins():
    def read(path: Path) -> ElementTree.Element:
        return ElementTree.parse(path).getroot()

    theirs = read(PACKAGE / "ng.tshia.Stickler.metainfo.xml")
    ours = read(ROOT / "packaging" / "ng.tshia.Stickler.metainfo.xml")
    for tag in ("id", "name", "summary", "project_license", "launchable", "branding"):
        assert ElementTree.tostring(theirs.find(tag)) == ElementTree.tostring(ours.find(tag))
    assert [ElementTree.tostring(u) for u in theirs.iter("url")] == [
        ElementTree.tostring(u) for u in ours.iter("url")
    ]
    assert ElementTree.tostring(theirs.find("screenshots")) == ElementTree.tostring(
        ours.find("screenshots")
    )

    def words(element: ElementTree.Element) -> list[tuple[str, list[str]]]:
        return [(p.tag, " ".join(p.itertext()).split()) for p in element]

    ours_paragraphs = words(ours.find("description"))
    theirs_paragraphs = words(theirs.find("description"))
    assert theirs_paragraphs[: len(ours_paragraphs)] == ours_paragraphs
    (release,) = theirs.find("releases")
    version = release.get("version")
    deb = _extra_data()["stickler.deb"]["url"]
    assert deb.endswith(f"/v{version}/Stickler-{version}_amd64.deb")
    same = [r for r in ours.find("releases") if r.get("version") == version]
    assert same and same[0].get("date") == release.get("date")


def test_the_resolver_picks_the_debs_name_and_pyyaml_from_the_lock():
    resolver = (PACKAGE / "resolve-update.sh").read_text(encoding="utf-8")
    linux = (ROOT / "scripts" / "linux_packages.py").read_text(encoding="utf-8")
    assert 'f"Stickler-{version}_amd64.deb"' in linux
    assert '"Stickler-${version}_amd64.deb"' in resolver
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    (pyyaml,) = [p["version"] for p in lock["package"] if p["name"] == "pyyaml"]
    wheel = _extra_data()["pyyaml.whl"]["url"]
    assert f"/pyyaml-{pyyaml}-cp314-cp314-manylinux" in wheel and wheel.endswith("x86_64.whl")
    python = (ROOT / "packaging" / "nfpm.yaml").read_text(encoding="utf-8")
    assert re.search(r"python3 \(>= 3\.14\)", python)  # cp314: the runtime's and the .deb's
    assert "cp314-cp314" in resolver
