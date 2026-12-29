"""Builds Stickler's `.deb`, `.rpm` and Linux archive (SPEC.md, module `linux-packages`).

The system brings Python, GTK, libadwaita, GStreamer, ffmpeg and PyYAML (packaging/nfpm.yaml);
the packages bring the app, the wheels from uv.lock the systems lack (one folder per Python
minor version: Ubuntu 26.04 and Fedora 44 have 3.14, Fedora 45 has 3.15), uv, the adapters'
sources (no environments, no weights) and the files every desktop app installs. Every download
is pinned by version and SHA-256. They are built for the computer this runs on, x86_64 or
aarch64 (module `linux-arm`).

The archive `Stickler-<v>-<arch>-cp314.tar.gz` is for FlatPark's package (module `flatpark`):
one Python, every wheel including PyYAML unpacked beside the app, uv and `share/`, under one
top folder, reproducible, and no launcher (the package brings its own).

    uv run python scripts/linux_packages.py build     # dist/Stickler-<v>_<arch>.deb, .rpm, .tar.gz
    uv run python scripts/linux_packages.py test      # the archive imported with this Python, the
                                                      # packages in clean containers (podman)
    uv run python scripts/linux_packages.py check-archive <archive> [python]
"""

from __future__ import annotations

import gzip
import hashlib
import importlib.util
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.request
import zipfile
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
STAGE = Path("dist/linux-stage")  # relative to ROOT, as packaging/nfpm.yaml names it
DOWNLOADS = Path("dist/downloads")

PINS = dict(
    re.findall(r"^([A-Z_0-9]+)=(\S+)", (ROOT / "scripts" / "pins.env").read_text("utf-8"), re.M)
)
UV_VERSION = PINS["UV_VERSION"]  # one uv in every package (scripts/pins.env)
NFPM_VERSION = "2.49.0"  # goreleaser/nfpm, MIT, released 2026-11-12


class Arch(NamedTuple):
    """One architecture, named as `uname -m`, the wheels, uv and the `.rpm` name it."""

    name: str
    debian: str  # the `.deb`'s name for it, and nFPM's
    uv_sha256: str
    nfpm: str  # in the name of nFPM's own download
    nfpm_sha256: str


ARCHES = {
    arch.name: arch
    for arch in (
        Arch(
            "x86_64",
            "amd64",
            PINS["UV_SHA256_LINUX"],
            "x86_64",
            "2afaa5ffb5e3493402e31e7c67a5a1fb42133e3f66fc315ca0051934125561c7",
        ),
        Arch(
            "aarch64",
            "arm64",
            PINS["UV_SHA256_LINUX_AARCH64"],
            "arm64",
            "d4eee71839e92c68cbd3b101640bad32d2856fc551acae0635be9118e48c9d9c",
        ),
    )
}

# what the app imports that the systems do not have; PyYAML is the system's (no cp315 wheel)
PACKAGES = ["numpy", "mido", "packaging", "verovio"]
PYTHONS = {"3.14": "cp314", "3.15": "cp315"}
# One archive per entry, for FlatPark's runtime (org.gnome.Platform//51: Python 3.14). When GNOME's
# runtime moves to a new Python, list both for a release or two, so FlatPark can switch the
# runtime and the asset in one PR.
TARBALL_PYTHONS = {"3.14": "cp314"}
# the archive takes PyYAML from PyPI's wheel too: the runtime lacks it
ARCHIVE_PACKAGES = [*PACKAGES, "pyyaml"]
# the archive's layout, which the FlatPark package (packaging/flatpark/) unpacks and finds again
ARCHIVE_APP = "lib/stickler"
ARCHIVE_ADAPTERS = "share/stickler/adapters"
ARCHIVE_FONTS = "share/fonts/stickler"
FIXED_EPOCH = 1_767_225_600  # 2026-01-01, when SOURCE_DATE_EPOCH is not set
SKIPPED = {"__pycache__", ".venv", "weights"}
# What the app never runs from NumPy, relative to the folder the wheels are unpacked into. The
# first pattern is scripts/mac_bundle_tools.py's (MAC_PRUNE, WINDOWS_PRUNE); the stubs, the
# typing marker and f2py (Fortran wrapper tooling) come on top. The wheel's .dist-info stays,
# with its licences; its RECORD still lists what was removed, which nothing reads at run time.
NUMPY_PRUNE = ("numpy/**/tests", "numpy/**/*.pyi", "numpy/**/py.typed", "numpy/f2py")
SHARED = "shared"  # in lib/stickler: the wheels that serve every Python minor version


def _flatpak_deps():
    spec = importlib.util.spec_from_file_location("flatpak_deps", ROOT / "scripts/flatpak_deps.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def wheels(
    lock: Path, python_tag: str, packages: list[str] = PACKAGES, arch: str = "x86_64"
) -> list[dict]:
    """The locked wheel (URL and hash) of each package for CPython `python_tag` on `arch`."""
    locked = {p["name"]: p for p in tomllib.loads(lock.read_text(encoding="utf-8"))["package"]}
    pick = _flatpak_deps().pick
    return [pick(locked[name].get("wheels", []), python_tag, arch) for name in packages]


def file_name(kind: str, version: str, arch: str = "x86_64") -> str:
    if kind == "deb":
        return f"Stickler-{version}_{ARCHES[arch].debian}.deb"
    return f"Stickler-{version}.{arch}.rpm"


def archive_name(version: str, python_tag: str, arch: str = "x86_64") -> str:
    return f"{archive_folder(version, python_tag, arch)}.tar.gz"


def archive_folder(version: str, python_tag: str, arch: str = "x86_64") -> str:
    return f"Stickler-{version}-{arch}-{python_tag}"


def adapter_files(root: Path) -> list[Path]:
    """The adapters' tracked files: never a local environment, weights or a scratch file."""
    listed = subprocess.run(
        ["git", "ls-files", "adapters"],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    ).stdout.split()
    return sorted(Path(p) for p in listed)


def _copy_tree(source: Path, target: Path) -> None:
    shutil.copytree(source, target, ignore=shutil.ignore_patterns(*SKIPPED, "*.pyc"))


def _install(source: Path, target: Path, mode: int = 0o644) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    target.chmod(mode)


def _stage_common(root: Path, prefix: Path, uv: Path) -> None:
    """What the `.deb` (prefix `usr`) and the archive (its top folder) share: the app's packages,
    uv with its licences, the adapters' sources and the files every desktop app installs."""
    lib = prefix / "lib/stickler"
    for package in ("stickler", "stickler_app", "stickler_gtk"):
        _copy_tree(root / "src" / package, lib / package)
    _install(uv, lib / "bin/uv", 0o755)
    for name in ("LICENSE-MIT", "LICENSE-APACHE"):  # Astral's archive ships neither
        _install(
            root / "packaging/licenses/uv" / name, prefix / "share/licenses/stickler/uv" / name
        )
    for relative in adapter_files(root):
        if not SKIPPED.intersection(relative.parts):
            _install(root / relative, prefix / "share/stickler" / relative)
    share = {
        "packaging/fonts/Leipzig.ttf": "fonts/stickler/Leipzig.ttf",
        "packaging/icons/ng.tshia.Stickler.svg": (
            "icons/hicolor/scalable/apps/ng.tshia.Stickler.svg"
        ),
        "packaging/icons/ng.tshia.Stickler-symbolic.svg": (
            "icons/hicolor/symbolic/apps/ng.tshia.Stickler-symbolic.svg"
        ),
        "packaging/icons/ng.tshia.Stickler.piano-symbolic.svg": (
            "icons/hicolor/symbolic/apps/ng.tshia.Stickler.piano-symbolic.svg"
        ),
        "packaging/ng.tshia.Stickler.desktop": "applications/ng.tshia.Stickler.desktop",
        "packaging/ng.tshia.Stickler.metainfo.xml": "metainfo/ng.tshia.Stickler.metainfo.xml",
        "LICENSE": "licenses/stickler/LICENSE",
    }
    for source, target in share.items():
        _install(root / source, prefix / "share" / target)
    for po in sorted((root / "po").glob("*.po")):
        mo = prefix / "share/locale" / po.stem / "LC_MESSAGES/stickler.mo"
        mo.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["msgfmt", "--check", "-o", str(mo), str(po)], check=True)


def _unzip(wheel_files: list[Path], folder: Path) -> None:
    """The wheels' files in `folder`; their .dist-info folders stay: they carry the licence texts
    (NumPy's include OpenBLAS and gfortran) and are not importable, so the imports do not change."""
    folder.mkdir(parents=True, exist_ok=True)
    for wheel in wheel_files:
        with zipfile.ZipFile(wheel) as archive:
            archive.extractall(folder)
    for pattern in NUMPY_PRUNE:
        for path in sorted(folder.glob(pattern), reverse=True):
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink()


def is_portable(wheel: Path) -> bool:
    """Whether the wheel's tags (name-version-python-abi-platform.whl) fit every Python 3 minor
    version: pure Python (`py3-none-any`) or the stable ABI (`cp310-abi3-...`)."""
    tags = wheel.stem.split("-")
    if len(tags) < 5:
        return False
    python, abi, platform = tags[-3:]
    return abi == "abi3" or (abi == "none" and platform == "any" and python.startswith("py3"))


def _normalise_modes(tree: Path) -> None:
    # the builder's umask must not reach the package (a umask of 002 made files group-writable)
    for path in [tree, *tree.rglob("*")]:
        executable = path.is_dir() or path.stat().st_mode & 0o100
        path.chmod(0o755 if executable else 0o644)


def stage(root: Path, tree: Path, wheel_files: dict[str, list[Path]], uv: Path) -> None:
    """Lays out the installed files under `tree`/usr, as nFPM packs them."""
    if tree.exists():
        shutil.rmtree(tree)
    usr = tree / "usr"
    _stage_common(root, usr, uv)
    lib = usr / "lib/stickler"
    # a portable wheel the file of every Python names alike is unpacked once, for all of them
    common = set.intersection(*map(set, wheel_files.values())) if wheel_files else set()
    common = {w for w in common if is_portable(w)}
    _unzip(sorted(common), lib / SHARED)
    for version, files in wheel_files.items():
        _unzip([w for w in files if w not in common], lib / f"python{version}")
    _install(root / "packaging/linux/stickler-gtk", usr / "bin/stickler-gtk", 0o755)
    _normalise_modes(tree)


def stage_archive(root: Path, tree: Path, wheel_files: list[Path], uv: Path, python: str) -> None:
    """Lays out the archive's top folder `tree`: the same files as the `.deb`, but the wheels of
    the one Python beside the app's packages (one folder on sys.path), the Python minor in
    `lib/stickler/python-version`, and no `bin/stickler-gtk`: its launcher hardcodes /usr."""
    if tree.exists():
        shutil.rmtree(tree)
    _stage_common(root, tree, uv)
    _unzip(wheel_files, tree / ARCHIVE_APP)
    (tree / ARCHIVE_APP / "python-version").write_text(f"{python}\n", encoding="utf-8")
    _normalise_modes(tree)


def archive_epoch() -> int:
    return int(os.environ.get("SOURCE_DATE_EPOCH", FIXED_EPOCH))


def write_archive(tree: Path, target: Path, epoch: int | None = None) -> None:
    """`tree` as a `.tar.gz` below its own name, the same bytes whenever and wherever it is
    built: sorted entries, one fixed time, owner 0 without names, gzip's header without a time."""
    epoch = archive_epoch() if epoch is None else epoch
    target.parent.mkdir(parents=True, exist_ok=True)
    paths = {tree.name: tree}
    paths.update({f"{tree.name}/{p.relative_to(tree).as_posix()}": p for p in tree.rglob("*")})
    with (
        target.open("wb") as raw,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=9, mtime=0) as gz,
        tarfile.open(fileobj=gz, mode="w", format=tarfile.GNU_FORMAT) as tar,
    ):
        for name in sorted(paths):
            path = paths[name]
            info = tarfile.TarInfo(name)
            info.mtime = epoch
            info.mode = path.stat().st_mode & 0o777
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            if path.is_dir():
                info.type = tarfile.DIRTYPE
                tar.addfile(info)
            else:
                info.size = path.stat().st_size
                with path.open("rb") as content:
                    tar.addfile(info, content)


def archive_problems(tree: Path, python: str) -> list[str]:
    """What the unpacked archive lacks to run on Python `python`: its wheels' .dist-info folders,
    uv and its two licences, the app's main module and the adapters' sources."""
    problems = []
    built = (tree / ARCHIVE_APP / "python-version").read_text(encoding="utf-8").strip()
    if built != python:
        problems.append(f"built for Python {built}, run with Python {python}")
    lib = tree / ARCHIVE_APP
    for name in ARCHIVE_PACKAGES:
        pattern = re.compile(rf"{re.escape(name)}-[^-]+\.dist-info", re.IGNORECASE)
        if not any(pattern.fullmatch(p.name) for p in lib.glob("*.dist-info")):
            problems.append(f"no .dist-info for {name}")
    for needed in (
        f"{ARCHIVE_APP}/stickler_gtk/main.py",
        f"{ARCHIVE_APP}/bin/uv",
        ARCHIVE_ADAPTERS,
        "share/licenses/stickler/LICENSE",
        "share/licenses/stickler/uv/LICENSE-MIT",
        "share/licenses/stickler/uv/LICENSE-APACHE",
    ):
        if not (tree / needed).exists():
            problems.append(f"missing: {needed}")
    return problems


# run by the check with `python -I`, so only the archive's folder is on sys.path: the app's
# modules that need no GTK, and what the wheels bring
_IMPORT_CHECK = """
import importlib, pkgutil, sys
SKIP = {"stickler.cli", "stickler.__main__"}
sys.path.insert(0, sys.argv[1])
for name in ("numpy", "verovio", "mido", "yaml", "packaging"):
    importlib.import_module(name)
for package in ("stickler", "stickler_app"):
    root = importlib.import_module(package)
    for module in pkgutil.walk_packages(root.__path__, package + "."):
        if module.name not in SKIP:  # the command line is the developers' (typer), not the app's
            importlib.import_module(module.name)
import yaml
assert yaml.__file__.startswith(sys.argv[1]), yaml.__file__
"""


def check_archive(archive: Path, python: str = sys.executable) -> None:
    """Unpacks `archive` and imports the app from it alone with `python`; exits on a problem."""
    version = subprocess.run(
        [python, "-I", "-c", "import sys; print('%d.%d' % sys.version_info[:2])"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    with tempfile.TemporaryDirectory() as work:
        with tarfile.open(archive) as tar:
            tar.extractall(work, filter="data")
        (tree,) = Path(work).iterdir()
        problems = archive_problems(tree, version)
        if not problems:
            done = subprocess.run(
                [python, "-I", "-c", _IMPORT_CHECK, str(tree / ARCHIVE_APP)],
                capture_output=True,
                text=True,
                cwd=work,
            )
            if done.returncode:
                problems.append(f"the import failed:\n{done.stderr}")
    if problems:
        sys.exit(f"{archive.name}: " + "; ".join(problems))
    print(f"{archive.name}: imports with Python {version} alone")


def _download(url: str, sha256: str, folder: Path) -> Path:
    target = folder / url.rsplit("/", 1)[-1]
    if not target.exists() or hashlib.sha256(target.read_bytes()).hexdigest() != sha256:
        folder.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=120) as response:
            target.write_bytes(response.read())
    if hashlib.sha256(target.read_bytes()).hexdigest() != sha256:
        target.unlink()
        sys.exit(f"{url}: the SHA-256 does not match the pin")
    return target


def _unpack(archive: Path, member: str, folder: Path) -> Path:
    with tarfile.open(archive) as tar:
        found = next(m for m in tar.getmembers() if m.name.endswith(member) and m.isfile())
        tar.extract(found, folder, filter="data")
    return folder / found.name


def build(machine: str) -> list[Path]:
    """The packages for `machine` (`uname -m`); nFPM and the tests run on it too."""
    if machine not in ARCHES:
        sys.exit(f"no packages for {machine}: {' or '.join(ARCHES)} only")
    arch = ARCHES[machine]
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]
    downloads = ROOT / DOWNLOADS
    wheel_files = {
        python: [
            _download(w["url"], w["hash"].removeprefix("sha256:"), downloads / "wheels")
            for w in wheels(ROOT / "uv.lock", tag, arch=arch.name)
        ]
        for python, tag in PYTHONS.items()
    }
    uv_archive = _download(
        f"https://github.com/astral-sh/uv/releases/download/{UV_VERSION}/"
        f"uv-{arch.name}-unknown-linux-musl.tar.gz",
        arch.uv_sha256,
        downloads,
    )
    nfpm_archive = _download(
        f"https://github.com/goreleaser/nfpm/releases/download/v{NFPM_VERSION}/"
        f"nfpm_{NFPM_VERSION}_Linux_{arch.nfpm}.tar.gz",
        arch.nfpm_sha256,
        downloads,
    )
    uv = _unpack(uv_archive, "/uv", downloads / "uv")
    nfpm = _unpack(nfpm_archive, "nfpm", downloads / "nfpm")
    stage(ROOT, ROOT / STAGE, wheel_files, uv)
    built = []
    for python, tag in TARBALL_PYTHONS.items():
        files = [
            _download(w["url"], w["hash"].removeprefix("sha256:"), downloads / "wheels")
            for w in wheels(ROOT / "uv.lock", tag, ARCHIVE_PACKAGES, arch.name)
        ]
        tree = ROOT / "dist/archive-stage" / archive_folder(version, tag, arch.name)
        stage_archive(ROOT, tree, files, uv, python)
        target = ROOT / "dist" / archive_name(version, tag, arch.name)
        write_archive(tree, target)
        print(f"{target.relative_to(ROOT)}  {target.stat().st_size / 1e6:.1f} MB")
        built.append(target)
    for kind in ("deb", "rpm"):
        target = ROOT / "dist" / file_name(kind, version, arch.name)
        target.unlink(missing_ok=True)
        subprocess.run(
            [str(nfpm), "package", "-f", "packaging/nfpm.yaml", "-p", kind, "-t", str(target)],
            cwd=ROOT,
            env={"VERSION": version, "ARCH": arch.debian, "PATH": "/usr/bin:/bin"},
            check=True,
        )
        print(f"{target.relative_to(ROOT)}  {target.stat().st_size / 1e6:.1f} MB")
        built.append(target)
    return built


# clean systems the packages promise to run on (SPEC.md, module `linux-packages`, assumption 1);
# Ubuntu first: it makes the MP3 and AAC clips the others decode
CONTAINERS = [
    ("docker.io/library/ubuntu:26.04", "deb"),
    ("registry.fedoraproject.org/fedora:44", "rpm"),
    ("registry.fedoraproject.org/fedora:45", "rpm"),
]


def container_command(image: str, family: str, package: Path, clips: Path) -> list[str]:
    """podman runs packaging/linux/container-test.sh in a fresh container of `image`."""
    script = ROOT / "packaging/linux/container-test.sh"
    return [
        "podman",
        "run",
        "--rm",
        "--pull=newer",
        "-v",
        f"{package}:/test/{package.name}:ro,Z",
        "-v",
        f"{script}:/test/container-test.sh:ro,Z",
        "-v",
        f"{clips}:/test/clips:Z",
        image,
        "sh",
        "/test/container-test.sh",
        family,
        f"/test/{package.name}",
        "/test/clips",
    ]


def test(packages: list[Path]) -> int:
    """Imports the archives with this Python, then installs, starts and removes each package in
    its clean containers; 0 if all pass."""
    for archive in (p for p in packages if p.name.endswith(".tar.gz")):
        check_archive(archive)
    clips = ROOT / "dist/clips"
    shutil.rmtree(clips, ignore_errors=True)
    clips.mkdir(parents=True)
    by_family = {p.suffix.removeprefix("."): p for p in packages if p.suffix in (".deb", ".rpm")}
    failed = []
    for image, family in CONTAINERS:
        print(f"== {image}", flush=True)
        done = subprocess.run(container_command(image, family, by_family[family], clips))
        if done.returncode:
            failed.append(image)
    print("failed: " + ", ".join(failed) if failed else "all containers passed")
    return 1 if failed else 0


def main(argv: list[str]) -> int:
    if argv[1:] == ["build"]:
        build(platform.machine())
        return 0
    if argv[1:] == ["test"]:
        return test(build(platform.machine()))
    if argv[1:2] == ["check-archive"] and len(argv) in (3, 4):
        check_archive(Path(argv[2]), *argv[3:])
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
