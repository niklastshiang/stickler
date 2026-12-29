"""Building the `.deb` and `.rpm` (SPEC.md, module `linux-packages`): the wheels from uv.lock per
Python minor version, the staged tree, the pins, and the dependencies of both formats."""

import importlib.util
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
_FILE = ROOT / "scripts" / "linux_packages.py"
_spec = importlib.util.spec_from_file_location("linux_packages", _FILE)
lp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lp)

LOCK = ROOT / "uv.lock"


def test_each_python_gets_its_own_wheels_and_pyyaml_comes_from_the_system():
    for tag in ("cp314", "cp315"):
        names = [w["url"].rsplit("/", 1)[-1] for w in lp.wheels(LOCK, tag)]
        assert len(names) == 4, names
        assert next(n for n in names if n.startswith("numpy-")).split("-")[2] == tag
        assert any(n.startswith("verovio-") and "-abi3-" in n for n in names)
        assert any(n.startswith("mido-") for n in names)
        assert any(n.startswith("packaging-") for n in names)
        assert not any(n.lower().startswith("pyyaml") for n in names)


def _wheel(path: Path, package: str, dist: str | None = None) -> Path:
    """A wheel of one module; `dist` is the distribution's name where it differs (PyYAML)."""
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(f"{package}/__init__.py", "")
        archive.writestr(f"{dist or package}-1.dist-info/METADATA", "Name: x\n")
    return path


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="stages the locale files with msgfmt (GNU gettext), which Windows lacks",
)
def test_the_staged_tree_has_everything_the_app_needs_and_nothing_else(tmp_path):
    uv = tmp_path / "uv"
    uv.write_text("uv", encoding="utf-8")
    wheels = {
        "3.14": [_wheel(tmp_path / "numpy314.whl", "numpy")],
        "3.15": [_wheel(tmp_path / "numpy315.whl", "numpy")],
    }
    tree = tmp_path / "tree"
    lp.stage(ROOT, tree, wheels, uv)
    lib = tree / "usr/lib/stickler"
    for needed in (
        "usr/bin/stickler-gtk",
        "usr/lib/stickler/stickler_gtk/main.py",
        "usr/lib/stickler/stickler_app/paths.py",
        "usr/lib/stickler/stickler/api.py",
        "usr/lib/stickler/python3.14/numpy/__init__.py",
        "usr/lib/stickler/python3.15/numpy/__init__.py",
        "usr/lib/stickler/bin/uv",
        "usr/share/stickler/adapters/_common/pyproject.toml",
        "usr/share/stickler/adapters/transcribers/adtof/run.py",
        "usr/share/fonts/stickler/Leipzig.ttf",
        "usr/share/icons/hicolor/scalable/apps/ng.tshia.Stickler.svg",
        "usr/share/icons/hicolor/symbolic/apps/ng.tshia.Stickler-symbolic.svg",
        "usr/share/icons/hicolor/symbolic/apps/ng.tshia.Stickler.piano-symbolic.svg",
        "usr/share/applications/ng.tshia.Stickler.desktop",
        "usr/share/metainfo/ng.tshia.Stickler.metainfo.xml",
        "usr/share/licenses/stickler/LICENSE",
        "usr/share/locale/de/LC_MESSAGES/stickler.mo",
        "usr/share/locale/es/LC_MESSAGES/stickler.mo",
        "usr/share/locale/fr/LC_MESSAGES/stickler.mo",
    ):
        assert (tree / needed).is_file(), needed
    for program in (tree / "usr/bin/stickler-gtk", lib / "bin/uv"):
        assert program.stat().st_mode & stat.S_IXOTH
    files = [p.relative_to(tree) for p in tree.rglob("*")]
    for unwanted in (".venv", "weights", "__pycache__", "uv.lock.tmp"):
        assert not any(unwanted in p.parts for p in files), unwanted
    assert not any(p.suffix in (".pyc", ".ckpt", ".pth", ".safetensors") for p in files)
    # the same modes whatever the builder's umask: nothing writable but by its owner (root)
    modes = {p.stat().st_mode & 0o777 for p in tree.rglob("*")}
    assert modes <= {0o644, 0o755}, sorted(oct(m) for m in modes)


def _licensed_wheel(path: Path, package: str, licences: dict[str, str]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(f"{package}/__init__.py", "")
        archive.writestr(f"{package}-1.dist-info/METADATA", "Name: x\n")
        archive.writestr(f"{package}-1.dist-info/RECORD", "")
        for name, text in licences.items():
            archive.writestr(f"{package}-1.dist-info/{name}", text)
    return path


@pytest.mark.skipif(sys.platform == "win32", reason="stages the locale files with msgfmt")
def test_the_licences_of_every_bundled_wheel_and_of_uv_ship_in_the_package(tmp_path):
    uv = tmp_path / "uv"
    uv.write_text("uv", encoding="utf-8")
    numpy = {"licenses/LICENSE.txt": "numpy + OpenBLAS", "licenses/numpy/fft/LICENSE.md": "fft"}
    mido = {"LICENSE": "mido licence"}
    wheels = {
        version: [
            _licensed_wheel(tmp_path / f"numpy{version}.whl", "numpy", numpy),
            _licensed_wheel(tmp_path / f"mido{version}.whl", "mido", mido),
        ]
        for version in ("3.14", "3.15")
    }
    tree = tmp_path / "tree"
    lp.stage(ROOT, tree, wheels, uv)
    for version in ("3.14", "3.15"):
        site = tree / f"usr/lib/stickler/python{version}"
        for package, licences in (("numpy", numpy), ("mido", mido)):
            for name, text in licences.items():
                kept = site / f"{package}-1.dist-info" / name
                assert kept.read_text(encoding="utf-8") == text, kept
    licences = tree / "usr/share/licenses/stickler/uv"
    for name in ("LICENSE-MIT", "LICENSE-APACHE"):
        shipped = (licences / name).read_text(encoding="utf-8")
        assert shipped == (ROOT / "packaging/licenses/uv" / name).read_text(encoding="utf-8")
        assert len(shipped) > 500


def test_the_adapters_are_exactly_the_tracked_files():
    tracked = subprocess.run(
        ["git", "ls-files", "adapters"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout.split()
    assert lp.adapter_files(ROOT) == sorted(Path(p) for p in tracked)


def test_uv_is_the_appimages_and_every_download_is_pinned():
    appimage = (ROOT / "scripts" / "appimage.sh").read_text(encoding="utf-8")
    pins = (ROOT / "scripts" / "pins.env").read_text(encoding="utf-8")
    assert re.search(r"^UV_VERSION=(\S+)", pins, re.MULTILINE).group(1) == lp.UV_VERSION
    for name, pin in (("x86_64", "UV_SHA256_LINUX"), ("aarch64", "UV_SHA256_LINUX_AARCH64")):
        arch = lp.ARCHES[name]
        assert re.search(rf"^{pin}=(\S+)", pins, re.MULTILINE).group(1) == arch.uv_sha256
        assert f"{name}) UV_SHA256=${pin} ;;" in appimage  # the AppImage takes the same pin
        assert re.fullmatch(r"[0-9a-f]{64}", arch.uv_sha256)
        assert re.fullmatch(r"[0-9a-f]{64}", arch.nfpm_sha256)
    assert re.fullmatch(r"\d+\.\d+\.\d+", lp.NFPM_VERSION)


def test_both_formats_need_libadwaita_18_and_take_ffmpeg_from_the_system():
    config = yaml.safe_load((ROOT / "packaging" / "nfpm.yaml").read_text(encoding="utf-8"))
    deb = config["overrides"]["deb"]["depends"]
    rpm = config["overrides"]["rpm"]["depends"]
    assert "gir1.2-adw-1 (>= 1.8)" in deb and "libadwaita >= 1.8" in rpm
    assert "python3 (>= 3.14)" in deb and "python3 (<< 3.16)" in deb  # the wheels' versions
    assert "(python(abi) = 3.14 or python(abi) = 3.15)" in rpm
    assert (
        "gstreamer1.0-pipewire | gstreamer1.0-pulseaudio"
        in config["overrides"]["deb"]["recommends"]
    )
    assert "ffmpeg" in deb and "/usr/bin/ffmpeg" in rpm and "/usr/bin/ffprobe" in rpm
    assert "python3-yaml" in deb and "python3-pyyaml" in rpm
    assert config["name"] == "stickler" and config["arch"] == "${ARCH}"
    assert config["version_schema"] == "none"  # nFPM would make 9 into 9.0.0
    assert lp.STAGE.as_posix() == "dist/linux-stage"


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="stages the locale files with msgfmt (GNU gettext), which Windows lacks",
)
def test_the_packages_own_only_sticklers_folders_and_every_staged_file(tmp_path):
    """Trees only for Stickler's own folders; a tree of /usr would make the packages own
    /usr/share/fonts, the icon theme's folders and the locale folders."""
    config = yaml.safe_load((ROOT / "packaging" / "nfpm.yaml").read_text(encoding="utf-8"))
    own = ("/usr/lib/stickler", "/usr/share/stickler", "/usr/share/fonts/stickler")
    own += ("/usr/share/licenses/stickler",)
    for entry in config["contents"]:
        assert entry["src"] == f"dist/linux-stage{entry['dst']}"
        if entry.get("type") == "tree":
            assert entry["dst"] in own
    uv = tmp_path / "uv"
    uv.write_text("uv", encoding="utf-8")
    lp.stage(ROOT, tmp_path / "tree", {}, uv)
    staged = {f"/{p.relative_to(tmp_path / 'tree')}" for p in (tmp_path / "tree").rglob("*")}
    staged = {p for p in staged if (tmp_path / "tree" / p.lstrip("/")).is_file()}
    covered = {
        p
        for p in staged
        for entry in config["contents"]
        if p == entry["dst"] or p.startswith(entry["dst"] + "/")
    }
    assert staged == covered


def test_the_file_names_follow_the_other_packages():
    assert lp.file_name("deb", "9") == "Stickler-9_amd64.deb"
    assert lp.file_name("rpm", "9") == "Stickler-9.x86_64.rpm"
    assert lp.file_name("deb", "21", "aarch64") == "Stickler-21_arm64.deb"
    assert lp.file_name("rpm", "21", "aarch64") == "Stickler-21.aarch64.rpm"
    assert lp.archive_name("21", "cp314", "aarch64") == "Stickler-21-aarch64-cp314.tar.gz"


@pytest.mark.parametrize("tag", ["cp314", "cp315"])
def test_linux_on_arm_gets_wheels_of_its_own(tag):
    names = [w["url"].rsplit("/", 1)[-1] for w in lp.wheels(LOCK, tag, arch="aarch64")]
    assert not any("x86_64" in n for n in names)
    assert sum("aarch64" in n for n in names) == 2, names  # numpy and verovio; the rest is pure


def test_another_architecture_is_refused():
    with pytest.raises(SystemExit, match="riscv64"):
        lp.build("riscv64")


def test_every_promised_system_is_tested_and_ubuntu_makes_the_clips_first():
    assert [image.rsplit(":", 1)[1] for image, _ in lp.CONTAINERS] == ["26.04", "44", "45"]
    assert lp.CONTAINERS[0][1] == "deb"
    command = lp.container_command(
        "fedora:45", "rpm", Path("/x/Stickler-9.x86_64.rpm"), Path("/x/clips")
    )
    assert command[-4:] == [
        "/test/container-test.sh",
        "rpm",
        "/test/Stickler-9.x86_64.rpm",
        "/test/clips",
    ]
    rpm = Path("/x/Stickler-9.x86_64.rpm")  # the host's own spelling of the mounted path
    assert f"{rpm}:/test/Stickler-9.x86_64.rpm:ro,Z" in command


def test_a_release_attaches_both_packages_after_their_container_test():
    workflow = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8"))
    job = workflow["jobs"]["linux-packages"]
    assert any(step.get("run") == "python3 scripts/linux_packages.py test" for step in job["steps"])
    assert "linux-packages" in workflow["jobs"]["attach"]["needs"]


def test_only_a_manual_run_can_leave_out_the_mac_and_windows():
    """On a tag the input is empty, so every job runs and the draft waits for all of them."""
    text = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    jobs = yaml.safe_load(text)["jobs"]
    left_out = {name for name, job in jobs.items() if "linux_only" in str(job.get("if", ""))}
    assert left_out == {"mac", "windows-ffmpeg"}  # the installer's job needs windows-ffmpeg
    assert "      linux_only:" in text.split("workflow_dispatch:")[1].split("permissions:")[0]


def test_every_linux_file_is_built_on_both_architectures():
    workflow = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8"))
    for name in ("flatpak", "appimage", "linux-packages"):
        job = workflow["jobs"][name]
        assert job["strategy"]["matrix"]["arch"] == list(lp.ARCHES), name
        upload = next(s for s in job["steps"] if "upload-artifact" in s.get("uses", ""))
        assert upload["with"]["name"].endswith("-${{ matrix.arch }}"), name


def test_the_icons_begin_with_their_svg_element():
    """Ubuntu's appstream-compose 1.1.2 knows an SVG by an `<svg` near the file's start; a long
    comment before it made the release's Flatpak fail ("Unrecognized image file format",
    2026-12-05). Comments go inside the element."""
    for path in sorted((ROOT / "packaging" / "icons").glob("*.svg")):
        name, head = path.name, path.read_text(encoding="utf-8")[:200]
        assert "<svg " in head, name
        assert "<!--" not in head.split("<svg ", 1)[0], name


def test_the_appimage_ships_uvs_licences_next_to_its_binary():
    script = (ROOT / "scripts" / "appimage.sh").read_text(encoding="utf-8")
    assert "for name in LICENSE-MIT LICENSE-APACHE; do" in script
    assert 'packaging/licenses/uv/$name" "./AppDir/share/licenses/stickler/uv/$name"' in script
    for name in ("LICENSE-MIT", "LICENSE-APACHE"):
        assert f"share/licenses/stickler/uv/{name}" in script  # the "must be there" check
        assert (ROOT / "packaging/licenses/uv" / name).is_file()


# The archive for FlatPark's package (SPEC.md, module `flatpark`, scope 6)

MSGFMT = pytest.mark.skipif(
    sys.platform == "win32", reason="stages the locale files with msgfmt (GNU gettext)"
)


def _archive_tree(tmp_path: Path, python: str = "3.14") -> Path:
    uv = tmp_path / "uv"
    uv.write_text("uv", encoding="utf-8")
    files = [
        _wheel(tmp_path / f"{name}.whl", name) for name in ("numpy", "mido", "packaging", "verovio")
    ]
    files.append(_wheel(tmp_path / "pyyaml.whl", "yaml", "pyyaml"))
    tree = tmp_path / "Stickler-9-x86_64-cp314"
    lp.stage_archive(ROOT, tree, files, uv, python)
    return tree


def test_the_archive_is_one_python_and_has_pyyaml_the_deb_takes_from_the_system():
    assert lp.TARBALL_PYTHONS == {"3.14": "cp314"}
    names = [w["url"].rsplit("/", 1)[-1] for w in lp.wheels(LOCK, "cp314", lp.ARCHIVE_PACKAGES)]
    assert len(names) == 5, names
    assert any(n.lower().startswith("pyyaml-") and "-cp314-cp314-" in n for n in names)
    assert not any("cp315" in n for n in names)


def test_the_archive_is_named_for_the_version_and_the_python_tag():
    assert lp.archive_name("9", "cp314") == "Stickler-9-x86_64-cp314.tar.gz"
    assert lp.archive_folder("9", "cp314") == "Stickler-9-x86_64-cp314"


@MSGFMT
def test_the_archive_tree_has_the_apps_files_and_every_wheel_side_by_side(tmp_path):
    tree = _archive_tree(tmp_path)
    for needed in (
        "lib/stickler/stickler_gtk/main.py",
        "lib/stickler/stickler_app/paths.py",
        "lib/stickler/stickler/api.py",
        "lib/stickler/numpy/__init__.py",
        "lib/stickler/yaml/__init__.py",
        "lib/stickler/pyyaml-1.dist-info/METADATA",
        "lib/stickler/numpy-1.dist-info/METADATA",
        "lib/stickler/bin/uv",
        "share/stickler/adapters/_common/pyproject.toml",
        "share/stickler/adapters/transcribers/adtof/run.py",
        "share/fonts/stickler/Leipzig.ttf",
        "share/icons/hicolor/scalable/apps/ng.tshia.Stickler.svg",
        "share/applications/ng.tshia.Stickler.desktop",
        "share/metainfo/ng.tshia.Stickler.metainfo.xml",
        "share/licenses/stickler/LICENSE",
        "share/licenses/stickler/uv/LICENSE-MIT",
        "share/licenses/stickler/uv/LICENSE-APACHE",
        "share/locale/de/LC_MESSAGES/stickler.mo",
    ):
        assert (tree / needed).is_file(), needed
    assert (tree / "lib/stickler/python-version").read_text(encoding="utf-8") == "3.14\n"
    assert not (tree / "bin").exists()  # the .deb's launcher hardcodes /usr
    assert not list((tree / "lib/stickler").glob("python3.*"))
    assert (tree / "lib/stickler/bin/uv").stat().st_mode & stat.S_IXOTH
    modes = {p.stat().st_mode & 0o777 for p in [tree, *tree.rglob("*")]}
    assert modes <= {0o644, 0o755}, sorted(oct(m) for m in modes)


@MSGFMT
def test_the_archives_share_is_what_the_deb_has_under_usr_share(tmp_path):
    uv = tmp_path / "uv"
    uv.write_text("uv", encoding="utf-8")
    lp.stage(ROOT, tmp_path / "deb", {}, uv)
    tree = _archive_tree(tmp_path)

    def files(base: Path) -> set[str]:
        return {p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file()}

    assert files(tree / "share") == files(tmp_path / "deb/usr/share")


@MSGFMT
def test_the_deb_keeps_its_folders_per_python(tmp_path):
    uv = tmp_path / "uv"
    uv.write_text("uv", encoding="utf-8")
    wheels = {v: [_wheel(tmp_path / f"n{v}.whl", "numpy")] for v in ("3.14", "3.15")}
    lp.stage(ROOT, tmp_path / "deb", wheels, uv)
    lib = tmp_path / "deb/usr/lib/stickler"
    assert (lib / "python3.14/numpy/__init__.py").is_file()
    assert (lib / "python3.15/numpy/__init__.py").is_file()
    assert not (lib / "python-version").exists() and not (lib / "numpy").exists()


@MSGFMT
def test_the_deb_unpacks_a_portable_wheel_once_for_every_python(tmp_path):
    uv = tmp_path / "uv"
    uv.write_text("uv", encoding="utf-8")
    pure = _wheel(tmp_path / "mido-1.3.3-py3-none-any.whl", "mido")
    abi3 = _wheel(tmp_path / "verovio-6.4-cp310-abi3-manylinux_2_17_x86_64.whl", "verovio")
    wheels = {
        v: [
            pure,
            abi3,
            _wheel(tmp_path / f"numpy-2-cp3{v[-2:]}-cp3{v[-2:]}-linux_x86_64.whl", "numpy"),
        ]
        for v in ("3.14", "3.15")
    }
    lp.stage(ROOT, tmp_path / "deb", wheels, uv)
    lib = tmp_path / "deb/usr/lib/stickler"
    for portable in ("mido/__init__.py", "verovio/__init__.py", "mido-1.dist-info/METADATA"):
        assert (lib / "shared" / portable).is_file(), portable
        assert not (lib / "python3.14" / portable).exists()
        assert not (lib / "python3.15" / portable).exists()
    for version in ("3.14", "3.15"):  # NumPy's wheel is built for one Python
        assert (lib / f"python{version}/numpy/__init__.py").is_file()
        assert not (lib / "shared/numpy").exists()


def test_a_wheel_is_portable_by_its_tags_not_by_its_name():
    portable = lp.is_portable
    assert portable(Path("mido-1.3.3-py3-none-any.whl"))
    assert portable(Path("verovio-6.4.1-cp310-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl"))
    assert not portable(Path("numpy-2.5.4-cp314-cp314-manylinux_2_27_x86_64.whl"))
    assert not portable(Path("numpy.whl"))
    real = {w["url"].rsplit("/", 1)[-1] for t in ("cp314", "cp315") for w in lp.wheels(LOCK, t)}
    assert {n.split("-")[0] for n in real if portable(Path(n))} == {"mido", "packaging", "verovio"}


def _numpy_wheel(path: Path) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name in (
            "numpy/__init__.py",
            "numpy/__init__.pyi",
            "numpy/py.typed",
            "numpy/_core/multiarray.py",
            "numpy/_core/multiarray.pyi",
            "numpy/_core/tests/test_x.py",
            "numpy/lib/tests/data/y.npy",
            "numpy/f2py/__init__.py",
            "numpy/f2py/tests/test_z.py",
            "numpy-1.dist-info/METADATA",
            "numpy-1.dist-info/RECORD",
            "numpy.libs/libscipy_openblas.so",
        ):
            archive.writestr(name, "")
    return path


@MSGFMT
def test_numpys_tests_stubs_and_f2py_stay_out_of_the_deb_and_the_archive(tmp_path):
    uv = tmp_path / "uv"
    uv.write_text("uv", encoding="utf-8")
    numpy = _numpy_wheel(tmp_path / "numpy.whl")
    lp.stage(ROOT, tmp_path / "deb", {"3.14": [numpy]}, uv)
    tree = tmp_path / "Stickler-9-x86_64-cp314"
    lp.stage_archive(ROOT, tree, [numpy], uv, "3.14")
    for folder in (tmp_path / "deb/usr/lib/stickler/python3.14", tree / "lib/stickler"):
        left = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
        assert {p for p in left if p.startswith(("numpy/", "numpy-", "numpy."))} == {
            "numpy/__init__.py",
            "numpy/_core/multiarray.py",
            "numpy-1.dist-info/METADATA",
            "numpy-1.dist-info/RECORD",
            "numpy.libs/libscipy_openblas.so",
        }


@MSGFMT
def test_the_archive_is_reproducible_and_owned_by_nobody(tmp_path):
    tree = _archive_tree(tmp_path)
    first, second = tmp_path / "a" / "x.tar.gz", tmp_path / "b" / "x.tar.gz"
    lp.write_archive(tree, first, epoch=1_700_000_000)
    for path in tree.rglob("*"):  # a later build touches every file
        path.touch()
    lp.write_archive(tree, second, epoch=1_700_000_000)
    assert first.read_bytes() == second.read_bytes()
    with tarfile.open(first) as tar:
        members = tar.getmembers()
    names = [m.name for m in members]
    assert names[0] == tree.name and names == sorted(names)
    assert all(m.name == tree.name or m.name.startswith(tree.name + "/") for m in members)
    for m in members:
        assert (m.uid, m.gid, m.uname, m.gname, m.mtime) == (0, 0, "", "", 1_700_000_000)
    assert first.read_bytes()[4:8] == b"\0\0\0\0"  # gzip's header carries no time


def test_the_archive_epoch_is_source_date_epoch_or_a_fixed_day(monkeypatch):
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1234")
    assert lp.archive_epoch() == 1234
    monkeypatch.delenv("SOURCE_DATE_EPOCH")
    assert lp.archive_epoch() == lp.FIXED_EPOCH


@MSGFMT
def test_the_check_names_a_missing_dist_info_and_a_missing_licence(tmp_path):
    tree = _archive_tree(tmp_path)
    assert lp.archive_problems(tree, "3.14") == []
    for info in (tree / "lib/stickler").glob("pyyaml-*.dist-info"):
        shutil.rmtree(info)
    (tree / "share/licenses/stickler/uv/LICENSE-MIT").unlink()
    problems = " ".join(lp.archive_problems(tree, "3.14"))
    assert "pyyaml" in problems and "LICENSE-MIT" in problems
    assert any("3.15" in p for p in lp.archive_problems(tree, "3.15"))
