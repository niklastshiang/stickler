"""The FlatPark package (SPEC.md, module `flatpark`; ADR 0010): it stays in step with Stickler's
own Flatpak, our Linux archive and its MetaInfo, so a change there cannot leave it behind
unnoticed."""

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "packaging" / "flatpark" / "ng.tshia.Stickler"
OURS = ROOT / "packaging" / "flatpak" / "ng.tshia.Stickler.yml"

_spec = importlib.util.spec_from_file_location("linux_packages", ROOT / "scripts/linux_packages.py")
lp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lp)


def _yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _env(arguments: list[str]) -> dict[str, str]:
    pairs = (a.removeprefix("--env=").split("=", 1) for a in arguments if a.startswith("--env="))
    return dict(pairs)


def _extra_data() -> dict[str, dict]:
    """The one download for each architecture: no .deb, no PyYAML wheel beside it."""
    sources = _yaml(PACKAGE / "ng.tshia.Stickler.yml")["modules"][0]["sources"]
    pins = [s for s in sources if s["type"] == "extra-data"]
    assert {s["filename"] for s in pins} == {"stickler.tar.gz"}
    found = {arch: s for s in pins for arch in s["only-arches"]}
    assert len(found) == len(pins)
    return found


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


def test_the_models_sources_are_where_apply_extra_leaves_the_archives_tree():
    """apply_extra strips the archive's top folder and leaves the rest at /app/extra/stickler;
    the folders are named by scripts/linux_packages.py, which builds the archive."""
    env = _env(_yaml(PACKAGE / "ng.tshia.Stickler.yml")["finish-args"])
    unpack = (PACKAGE / "apply_extra.sh").read_text(encoding="utf-8")
    assert "mkdir stickler\n" in unpack and "--strip-components=1 -xf stickler.tar.gz" in unpack
    assert "-C stickler\n" in unpack
    for needed in (f"{lp.ARCHIVE_APP}/stickler_gtk/main.py", f"{lp.ARCHIVE_APP}/bin/uv"):
        assert needed in unpack
    assert f"{lp.ARCHIVE_APP}/yaml/__init__.py" in unpack and lp.ARCHIVE_ADAPTERS in unpack
    adapters = env["STICKLER_ADAPTER_SOURCES"]
    assert adapters == f"/app/extra/stickler/{lp.ARCHIVE_ADAPTERS}"
    wrapper = (PACKAGE / "stickler-wrapper").read_text(encoding="utf-8")
    assert f"app=/app/extra/stickler/{lp.ARCHIVE_APP}\n" in wrapper
    fonts = (PACKAGE / "fonts.conf").read_text(encoding="utf-8")
    assert f"<dir>/app/extra/stickler/{lp.ARCHIVE_FONTS}</dir>" in fonts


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
    for arch, source in _extra_data().items():
        assert source["url"].endswith(f"/v{version}/{lp.archive_name(version, 'cp314', arch)}")
    same = [r for r in ours.find("releases") if r.get("version") == version]
    assert same and same[0].get("date") == release.get("date")


def test_each_download_is_the_archive_of_the_runtimes_python_and_the_resolver_finds_it():
    manifest = _yaml(PACKAGE / "ng.tshia.Stickler.yml")
    pins = _extra_data()
    assert list(pins) == _yaml(PACKAGE / "flatpark.yml")["build"]["arches"] == list(lp.ARCHES)
    for source in pins.values():
        assert re.fullmatch(r"[0-9a-f]{64}", source["sha256"]) and source["size"] > 0
    assert len({source["sha256"] for source in pins.values()}) == len(pins)
    managed = (PACKAGE / "ng.tshia.Stickler.yml").read_text(encoding="utf-8")
    assert managed.index("# BEGIN MANAGED EXTRA-DATA") < managed.index("stickler.tar.gz")
    assert managed.index("stickler.tar.gz") < managed.index("# END MANAGED EXTRA-DATA")
    # cp314 is the runtime's Python, in the archive's name, the resolver and the launcher's check
    assert manifest["runtime-version"] == "51" and "cp314" in lp.TARBALL_PYTHONS.values()
    tag = lp.TARBALL_PYTHONS["3.14"]
    resolver = (PACKAGE / "resolve-update.sh").read_text(encoding="utf-8")
    assert f'"{lp.archive_name("${version}", tag, "$1")}"' in resolver
    for arch in pins:
        assert f'{{filename: "stickler.tar.gz", arch: "{arch}", url: $' in resolver
    assert "uv.lock" not in resolver and "pypi" not in resolver.lower()
    pattern = r'[[ "$tag" =~ ^v[1-9][0-9]*(\.(0|[1-9][0-9]*))?$ ]]'
    assert f'{pattern} && [ -n "$x86_64" ] && [ -n "$aarch64" ]' in resolver


posix_only = pytest.mark.skipif(
    sys.platform == "win32",
    reason="the launcher is a POSIX shell script for the Flatpak's sandbox, with POSIX paths",
)


METAINFO = """<releases>
    <release version="2" date="2026-01-02">
      <description>
        <p>The second &amp; best</p>
        <ul>
          <li>One</li>
        </ul>
      </description>
    </release>
    <release version="1" date="2026-01-01">
      <description>
        <p>The first</p>
      </description>
    </release>
</releases>
"""


def _resolve(
    tmp_path: Path, version: str, metainfo: str | None, arches=("x86_64", "aarch64")
) -> dict:
    """What the resolver prints for a release, with a curl that answers from files."""
    release = {
        "tag_name": f"v{version}",
        "published_at": "2026-01-02T03:04:05Z",
        "assets": [
            {
                "name": f"Stickler-{version}-{arch}-cp314.tar.gz",
                "browser_download_url": f"https://example.org/{version}-{arch}.tar.gz",
            }
            for arch in arches
        ],
    }
    (tmp_path / "release.json").write_text(json.dumps(release), encoding="utf-8")
    if metainfo is not None:
        (tmp_path / "metainfo.xml").write_text(metainfo, encoding="utf-8")
    curl = tmp_path / "curl"
    curl.write_text(
        '#!/bin/sh\nfor url; do :; done\ncase "$url" in\n'
        f'  */releases/latest) cat "{tmp_path}/release.json" ;;\n'
        f"  */packaging/ng.tshia.Stickler.metainfo.xml?ref=v{version}) "
        f'cat "{tmp_path}/metainfo.xml" ;;\n'
        "  *) exit 22 ;;\nesac\n",
        encoding="utf-8",
    )
    curl.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}
    done = subprocess.run(
        ["bash", str(PACKAGE / "resolve-update.sh")],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(done.stdout)


@posix_only
def test_the_resolver_prints_this_releases_notes_from_our_metainfo(tmp_path):
    """SPEC.md, module `flatpark`, scope 8: FlatPark writes `releaseNotes` into its MetaInfo."""
    found = _resolve(tmp_path, "2", METAINFO)
    notes = ElementTree.fromstring(f"<d>{found['releaseNotes']}</d>")
    assert [e.text for e in notes.iter() if e.tag in ("p", "li")] == ["The second & best", "One"]
    assert found["version"] == "2" and found["releaseDate"] == "2026-01-02"
    assert found["sources"] == [
        {"filename": "stickler.tar.gz", "arch": arch, "url": f"https://example.org/2-{arch}.tar.gz"}
        for arch in ("x86_64", "aarch64")
    ]


@posix_only
@pytest.mark.parametrize("version", ["22.0", "22.10"])
def test_the_resolver_takes_a_release_with_a_minor_part(tmp_path, version):
    metainfo = METAINFO.replace('version="2"', f'version="{version}"')
    found = _resolve(tmp_path, version, metainfo)
    assert found["version"] == version and "releaseNotes" in found
    assert found["releaseUrl"].endswith(f"/v{version}")


@posix_only
@pytest.mark.parametrize("version", ["22.1.0", "22.01", "022"])
def test_the_resolver_refuses_any_other_form(tmp_path, version):
    with pytest.raises(subprocess.CalledProcessError):
        _resolve(tmp_path, version, METAINFO)


@posix_only
def test_a_release_without_one_of_the_archives_is_no_update(tmp_path):
    with pytest.raises(subprocess.CalledProcessError):
        _resolve(tmp_path, "2", METAINFO, arches=("x86_64",))


@posix_only
@pytest.mark.parametrize("metainfo", [None, METAINFO])
def test_missing_notes_do_not_hold_an_update_back(tmp_path, metainfo):
    found = _resolve(tmp_path, "3", metainfo)
    assert found["version"] == "3" and "releaseNotes" not in found


@posix_only
def test_the_resolver_finds_the_notes_of_the_version_in_our_own_metainfo(tmp_path):
    ours = (ROOT / "packaging" / "ng.tshia.Stickler.metainfo.xml").read_text(encoding="utf-8")
    version = ElementTree.fromstring(ours.encode()).find("releases")[0].get("version")
    notes = _resolve(tmp_path, version, ours)["releaseNotes"]
    assert notes.count("<p>") == 1 and "<li>" in notes and "<release" not in notes


def _launcher(tmp_path: Path) -> Path:
    launcher = tmp_path / "stickler-gtk"
    text = (PACKAGE / "stickler-wrapper").read_text(encoding="utf-8")
    assert "/app/extra/" in text
    launcher.write_text(text.replace("/app/extra/", f"{tmp_path}/"), encoding="utf-8")
    return launcher


def _running() -> str:
    return f"{sys.version_info[0]}.{sys.version_info[1]}"


@posix_only
def test_the_launcher_starts_the_app_and_leaves_its_folder_out_of_the_models_environment(
    tmp_path,
):
    """The models run on Pythons of their own (the piano's separator on 3.12): with the app's
    wheels in PYTHONPATH they import its numpy, built for the runtime's Python, and fail. So
    the launcher puts the one folder on sys.path and exports none; nor does the app's "no
    bytecode" reach them."""
    app = tmp_path / "stickler" / "lib" / "stickler"
    (app / "stickler_gtk").mkdir(parents=True)
    (app / "stickler_gtk" / "__init__.py").write_text("", encoding="utf-8")
    (app / "a_wheel.py").write_text("", encoding="utf-8")
    (app / "yaml.py").write_text("", encoding="utf-8")
    (app / "python-version").write_text(f"{_running()}\n", encoding="utf-8")
    (app / "stickler_gtk" / "main.py").write_text(
        "import json, os, subprocess, sys\n"
        "import a_wheel, yaml\n"
        "def main():\n"
        "    asks = 'import sys; print(sys.dont_write_bytecode)'\n"
        "    child = subprocess.run([sys.executable, '-c', asks], capture_output=True, text=True)\n"
        "    child = child.stdout.strip()\n"
        "    print(json.dumps({'argv': sys.argv, 'path': os.environ['PATH'], 'child': child,\n"
        "        'yaml': yaml.__file__, 'bytecode': sys.dont_write_bytecode,\n"
        "        'sys_path': sys.path,\n"
        "        'python': sorted(k for k in os.environ if k.startswith('PYTHON'))}))\n"
        "    return 0\n",
        encoding="utf-8",
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    done = subprocess.run(
        ["sh", str(_launcher(tmp_path)), "song.mp3"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    seen = json.loads(done.stdout)
    assert seen["argv"] == ["stickler-gtk", "song.mp3"]
    assert seen["path"].split(os.pathsep)[0] == str(app / "bin")  # uv
    assert seen["yaml"] == str(app / "yaml.py")
    assert seen["sys_path"][0] == str(app)  # the one folder
    assert seen["bytecode"] is True  # /app/extra is read-only
    assert seen["python"] == []
    assert seen["child"] == "False"
    env_args = _env(_yaml(PACKAGE / "ng.tshia.Stickler.yml")["finish-args"])
    assert not [name for name in env_args if name.startswith("PYTHON")]


@posix_only
def test_the_launcher_names_both_pythons_when_the_archive_was_built_for_another(tmp_path):
    app = tmp_path / "stickler" / "lib" / "stickler"
    app.mkdir(parents=True)
    (app / "python-version").write_text("2.7\n", encoding="utf-8")
    done = subprocess.run(
        ["sh", str(_launcher(tmp_path))], capture_output=True, text=True, check=False
    )
    assert done.returncode != 0
    assert "built for Python 2.7" in done.stderr and f"Python {_running()}" in done.stderr


@posix_only
def test_the_launcher_says_so_when_the_archive_has_no_python_version(tmp_path):
    (tmp_path / "stickler" / "lib" / "stickler").mkdir(parents=True)
    done = subprocess.run(
        ["sh", str(_launcher(tmp_path))], capture_output=True, text=True, check=False
    )
    assert done.returncode != 0
    assert "python-version is missing" in done.stderr and "Traceback" not in done.stderr


@posix_only
@pytest.mark.skipif(
    shutil.which("bsdtar") is None, reason="apply_extra runs on the runtime's bsdtar"
)
@pytest.mark.skipif(shutil.which("msgfmt") is None, reason="the archive's locale files need msgfmt")
def test_apply_extra_unpacks_an_archive_built_by_linux_packages(tmp_path):
    uv = tmp_path / "uv"
    uv.write_text("uv", encoding="utf-8")
    fake = tmp_path / "wheels"
    fake.mkdir()
    files = []
    for module, dist in (("numpy", "numpy"), ("yaml", "pyyaml")):
        wheel = fake / f"{dist}.whl"
        with zipfile.ZipFile(wheel, "w") as archive:
            archive.writestr(f"{module}/__init__.py", "")
            archive.writestr(f"{dist}-1.dist-info/METADATA", "Name: x\n")
        files.append(wheel)
    tree = tmp_path / lp.archive_folder("9", "cp314")
    lp.stage_archive(ROOT, tree, files, uv, "3.14")
    extra = tmp_path / "extra"
    extra.mkdir()
    lp.write_archive(tree, extra / "stickler.tar.gz")
    run = ["sh", str(PACKAGE / "apply_extra.sh")]
    done = subprocess.run(
        run, capture_output=True, text=True, env={**os.environ, "EXTRA_ROOT": str(extra)}
    )
    assert done.returncode == 0, done.stderr
    for needed in (
        f"{lp.ARCHIVE_APP}/stickler_gtk/main.py",
        f"{lp.ARCHIVE_APP}/bin/uv",
        f"{lp.ARCHIVE_APP}/yaml/__init__.py",
        f"{lp.ARCHIVE_ADAPTERS}/_common/pyproject.toml",
        f"{lp.ARCHIVE_FONTS}/Leipzig.ttf",
    ):
        assert (extra / "stickler" / needed).is_file(), needed
    assert not (extra / "stickler.tar.gz").exists()  # the download is removed
    # a tree without PyYAML is refused, and says which file it lacks
    shutil.rmtree(tree / lp.ARCHIVE_APP / "yaml")
    lp.write_archive(tree, extra / "stickler.tar.gz")
    done = subprocess.run(
        run, capture_output=True, text=True, env={**os.environ, "EXTRA_ROOT": str(extra)}
    )
    assert done.returncode != 0 and "yaml/__init__.py" in done.stderr
