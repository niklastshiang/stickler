"""The FlatPark package (SPEC.md, module `flatpark`; ADR 0010): it stays in step with Stickler's
own Flatpak, its `.deb` and its MetaInfo, so a change there cannot leave it behind unnoticed."""

import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from xml.etree import ElementTree

import pytest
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
    assert descriptor["upstream"]["manifest"] == OURS.relative_to(ROOT).as_posix()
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


posix_only = pytest.mark.skipif(
    sys.platform == "win32",
    reason="the launcher is a POSIX shell script for the Flatpak's sandbox, with POSIX paths",
)


@posix_only
def test_the_launcher_starts_the_app_and_leaves_its_folders_out_of_the_models_environment(
    tmp_path,
):
    """The models run on Pythons of their own (the piano's separator on 3.12): with the app's
    wheels in PYTHONPATH they import its numpy, built for the runtime's Python, and fail. So
    the launcher puts the folders on sys.path, as the .deb's own does, and exports none; nor
    does the app's "no bytecode" reach them."""
    app = tmp_path / "stickler" / "lib" / "stickler"
    wheels = app / f"python{sys.version_info[0]}.{sys.version_info[1]}"
    for folder, module in ((app / "stickler_gtk", "__init__"), (wheels, "a_wheel")):
        folder.mkdir(parents=True)
        (folder / f"{module}.py").write_text("", encoding="utf-8")
    (tmp_path / "pyyaml").mkdir()
    (tmp_path / "pyyaml" / "yaml.py").write_text("", encoding="utf-8")
    (app / "stickler_gtk" / "main.py").write_text(
        "import json, os, subprocess, sys\n"
        "import a_wheel, yaml\n"
        "def main():\n"
        "    asks = 'import sys; print(sys.dont_write_bytecode)'\n"
        "    child = subprocess.run([sys.executable, '-c', asks], capture_output=True, text=True)\n"
        "    child = child.stdout.strip()\n"
        "    print(json.dumps({'argv': sys.argv, 'path': os.environ['PATH'], 'child': child,\n"
        "        'yaml': yaml.__file__, 'bytecode': sys.dont_write_bytecode,\n"
        "        'python': sorted(k for k in os.environ if k.startswith('PYTHON'))}))\n"
        "    return 0\n",
        encoding="utf-8",
    )
    launcher = tmp_path / "stickler-gtk"
    text = (PACKAGE / "stickler-wrapper").read_text(encoding="utf-8")
    assert "/app/extra/" in text
    launcher.write_text(text.replace("/app/extra/", f"{tmp_path}/"), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    done = subprocess.run(
        ["sh", str(launcher), "song.mp3"], capture_output=True, text=True, env=env, check=False
    )
    assert done.returncode == 0, done.stderr
    seen = json.loads(done.stdout)
    assert seen["argv"] == ["stickler-gtk", "song.mp3"]
    assert seen["path"].split(os.pathsep)[0] == str(app / "bin")  # uv
    assert seen["yaml"] == str(tmp_path / "pyyaml" / "yaml.py")
    assert seen["bytecode"] is True  # /app/extra is read-only
    assert seen["python"] == []
    assert seen["child"] == "False"
    env_args = _env(_yaml(PACKAGE / "ng.tshia.Stickler.yml")["finish-args"])
    assert not [name for name in env_args if name.startswith("PYTHON")]


@posix_only
def test_the_launcher_says_which_python_the_deb_has_no_wheels_for(tmp_path):
    (tmp_path / "stickler" / "lib" / "stickler").mkdir(parents=True)
    launcher = tmp_path / "stickler-gtk"
    text = (PACKAGE / "stickler-wrapper").read_text(encoding="utf-8")
    launcher.write_text(text.replace("/app/extra/", f"{tmp_path}/"), encoding="utf-8")
    done = subprocess.run(["sh", str(launcher)], capture_output=True, text=True, check=False)
    assert done.returncode != 0
    version = f"{sys.version_info[0]}.{sys.version_info[1]}"
    assert f"no wheels for Python {version}" in done.stderr
