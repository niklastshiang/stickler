"""The Mac app's bundled core (SPEC.md, module `mac-package`, scope 2; task 132): the parts of
its build that do not need a Mac. `scripts/mac_bundle.sh` runs them on the runner."""

import gettext
import importlib.util
import io
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))  # the tools import the po reader next to them
_spec = importlib.util.spec_from_file_location("tools", ROOT / "scripts" / "mac_bundle_tools.py")
assert _spec and _spec.loader
tools = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tools)

PO = """msgid ""
msgstr ""
"Content-Type: text/plain; charset=UTF-8\\n"
"Plural-Forms: nplurals=2; plural=(n != 1);\\n"

msgid "Open a Song…"
msgstr "Song öffnen …"

msgid "{count} page"
msgid_plural "{count} pages"
msgstr[0] "{count} Seite"
msgstr[1] "{count} Seiten"

#, fuzzy
msgid "Zoom In"
msgstr "Geraten"

msgid "Not translated"
msgstr ""
"""


def _catalogue(po: str) -> gettext.GNUTranslations:
    return gettext.GNUTranslations(io.BytesIO(tools.compile_mo(po)))


def test_a_catalogue_translates_plurals_too_and_keeps_guesses_out():
    de = _catalogue(PO)
    assert de.gettext("Open a Song…") == "Song öffnen …"
    assert de.ngettext("{count} page", "{count} pages", 1) == "{count} Seite"
    assert de.ngettext("{count} page", "{count} pages", 3) == "{count} Seiten"
    assert de.gettext("Zoom In") == "Zoom In"  # a fuzzy entry is a guess (as msgfmt)
    assert de.gettext("Not translated") == "Not translated"


@pytest.mark.parametrize("language", (ROOT / "po" / "LINGUAS").read_text(encoding="utf-8").split())
def test_every_translation_of_the_app_survives(language):
    import xcstrings

    text = (ROOT / "po" / f"{language}.po").read_text(encoding="utf-8")
    catalogue = _catalogue(text)
    _header, entries = xcstrings.read_po(text)
    checked = 0
    for entry in entries:
        if "fuzzy" in entry.flags or not all(entry.msgstr):
            continue
        if entry.msgid_plural is None:
            assert catalogue.gettext(entry.msgid) == entry.msgstr[0]
        else:
            assert catalogue.ngettext(entry.msgid, entry.msgid_plural, 1) == entry.msgstr[0]
            assert catalogue.ngettext(entry.msgid, entry.msgid_plural, 5) == entry.msgstr[1]
        checked += 1
    assert checked > 150


def _file(path: Path, text: str = "x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _core(root: Path) -> Path:
    """A made-up bundle that holds everything the real one must."""
    core = root / "core"
    site = core / "python" / "lib" / "python3.14" / "site-packages"
    for program in ("bin/uv", "bin/ffmpeg", "bin/ffprobe", "python/bin/python3"):
        _file(core / program)
        (core / program).chmod(0o755)
    for package in ("stickler", "stickler_app", "numpy", "verovio"):
        _file(site / package / "__init__.py")
    _file(site / "stickler-7.dist-info" / "METADATA", "Name: stickler\nVersion: 7\n")
    _file(site / "numpy-2.5.4.dist-info" / "METADATA", "Name: numpy\nVersion: 2.5.4\n")
    _file(site / "numpy-2.5.4.dist-info" / "LICENSE.txt", "BSD")
    _file(site / "verovio-6.4.1.dist-info" / "METADATA", "Name: verovio\nVersion: 6.4.1\n")
    _file(site / "verovio-6.4.1.dist-info" / "licenses" / "COPYING.LESSER", "LGPL")
    _file(core / "python" / "lib" / "python3.14" / "LICENSE.txt", "PSF")
    share = core / "python" / "share"
    _shared(share)
    return core


def _shared(share: Path) -> None:
    for adapter in tools.APP_ADAPTERS:
        for file in tools.ADAPTER_FILES:
            _file(share / "stickler" / "adapters" / adapter / file)
    _file(share / "stickler" / "adapters" / "_common" / "pyproject.toml")
    for language in ("de", "es"):
        _file(share / "locale" / language / "LC_MESSAGES" / "stickler.mo")


def _licensed(core: Path, tmp_path: Path, names: tuple[str, ...] = tools.OWN) -> None:
    extra = {}
    for name in names:
        _file(tmp_path / f"{name}-LICENSE", name)
        extra[name] = [tmp_path / f"{name}-LICENSE"]
    tools.collect_licenses(core, extra)


def test_the_licences_of_everything_shipped_are_collected(tmp_path):
    core = _core(tmp_path)
    _licensed(core, tmp_path)
    licences = core / "licenses"
    assert (licences / "numpy" / "LICENSE.txt").read_text(encoding="utf-8") == "BSD"
    assert (licences / "verovio" / "COPYING.LESSER").read_text(encoding="utf-8") == "LGPL"
    assert (licences / "python" / "LICENSE.txt").read_text(encoding="utf-8") == "PSF"
    assert (licences / "uv" / "uv-LICENSE").read_text(encoding="utf-8") == "uv"
    assert not (licences / "stickler" / "METADATA").exists()  # only what was handed over
    index = (licences / "README.txt").read_text(encoding="utf-8")
    for name in ("ffmpeg", "numpy 2.5.4", "python", "stickler", "uv", "verovio 6.4.1"):
        assert name in index


def test_licence_files_of_the_same_name_do_not_replace_each_other(tmp_path):
    """numpy's wheel has its own LICENSE.txt and, in folders below, those of what it bundles
    under the same name (seen in the spike's app: numpy's file was lapack_lite's)."""
    core = _core(tmp_path)
    site = core / "python" / "lib" / "python3.14" / "site-packages"
    inside = site / "numpy-2.5.4.dist-info" / "licenses"
    _file(inside / "numpy" / "linalg" / "lapack_lite" / "LICENSE.txt", "lapack_lite")
    _file(inside / "numpy" / "random" / "LICENSE.md", "random")
    _file(inside / "numpy" / "ma" / "LICENSE", "ma")
    _licensed(core, tmp_path)
    numpy = core / "licenses" / "numpy"
    assert (numpy / "LICENSE.txt").read_text(encoding="utf-8") == "BSD"
    assert (numpy / "numpy" / "linalg" / "lapack_lite" / "LICENSE.txt").read_text(
        encoding="utf-8"
    ) == "lapack_lite"
    assert (numpy / "numpy" / "random" / "LICENSE.md").read_text(encoding="utf-8") == "random"
    assert (numpy / "numpy" / "ma" / "LICENSE").read_text(encoding="utf-8") == "ma"
    assert sum(1 for p in numpy.rglob("*") if p.is_file()) == 4


def test_a_package_without_a_licence_file_stops_the_build(tmp_path):
    core = _core(tmp_path)
    site = core / "python" / "lib" / "python3.14" / "site-packages"
    _file(site / "mido-1.3.3.dist-info" / "METADATA", "Name: mido\nVersion: 1.3.3\n")
    with pytest.raises(ValueError, match="mido"):
        _licensed(core, tmp_path)


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="the bundle check reads the executable bit of its programs, which Windows files lack",
)
def test_a_complete_bundle_passes(tmp_path):
    core = _core(tmp_path)
    _licensed(core, tmp_path)
    assert tools.problems(core, languages=["de", "es"]) == []


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="the bundle check reads the executable bit of its programs, which Windows files lack",
)
@pytest.mark.parametrize(
    "extra",
    [
        "python/share/stickler/adapters/transcribers/adtof/.venv/bin/python",
        "python/share/stickler/adapters/transcribers/adtof/weights/model.ckpt",
        "python/lib/python3.14/site-packages/stickler/__pycache__/api.cpython-314.pyc",
        "python/share/stickler/adapters/beats/beat_this/.setup-done",
        "python/lib/python3.14/site-packages/pip/__init__.py",
    ],
)
def test_environments_weights_caches_and_pip_are_found(tmp_path, extra):
    core = _core(tmp_path)
    _licensed(core, tmp_path)
    _file(core / extra)
    found = tools.problems(core, languages=["de", "es"])
    assert len(found) == 1 and found[0].startswith("must not ship: "), found
    assert found[0].removeprefix("must not ship: ") in extra


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="the bundle check reads the executable bit of its programs, which Windows files lack",
)
@pytest.mark.parametrize(
    "missing",
    [
        "bin/uv",
        "bin/ffprobe",
        "python/share/locale/es/LC_MESSAGES/stickler.mo",
        "python/share/stickler/adapters/separators/demucs/pyproject.toml",
        "python/share/stickler/adapters/_common/pyproject.toml",
        "licenses/ffmpeg/ffmpeg-LICENSE",
        "licenses/python-libraries/python-libraries-LICENSE",
        "python/lib/python3.14/site-packages/stickler_app/__init__.py",
    ],
)
def test_a_missing_part_is_named(tmp_path, missing):
    core = _core(tmp_path)
    _licensed(core, tmp_path)
    (core / missing).unlink()
    found = tools.problems(core, languages=["de", "es"])
    assert found and any(missing in line or str(Path(missing).parent) in line for line in found)


def test_a_program_that_cannot_run_is_named(tmp_path):
    core = _core(tmp_path)
    _licensed(core, tmp_path)
    (core / "bin" / "ffmpeg").chmod(0o644)
    assert any("ffmpeg" in line for line in tools.problems(core, languages=["de", "es"]))


def test_python_loses_what_the_core_never_runs(tmp_path):
    python = tmp_path / "python"
    lib = python / "lib" / "python3.14"
    kept = [
        lib / "json" / "__init__.py",
        lib / "site-packages" / "numpy" / "__init__.py",
        lib / "site-packages" / "numpy-2.5.4.dist-info" / "METADATA",
        lib / "lib-dynload" / "_struct.cpython-314-darwin.so",
        python / "bin" / "python3.14",
    ]
    gone = [
        lib / "test" / "test_os.py",
        lib / "idlelib" / "idle.py",
        lib / "tkinter" / "__init__.py",
        lib / "turtledemo" / "clock.py",
        lib / "ensurepip" / "__init__.py",
        lib / "lib-dynload" / "_tkinter.cpython-314-darwin.so",
        lib / "site-packages" / "pip" / "__init__.py",
        lib / "site-packages" / "pip-26.0.dist-info" / "METADATA",
        lib / "site-packages" / "numpy" / "_core" / "tests" / "test_multiarray.py",
        lib / "site-packages" / "numpy" / "__pycache__" / "x.pyc",
        python / "lib" / "tcl9.0" / "init.tcl",
        python / "lib" / "tk9.0" / "tk.tcl",
        python / "lib" / "libtcl9.0.dylib",
        python / "include" / "python3.14" / "Python.h",
        python / "share" / "man" / "man1" / "python3.1",
        python / "bin" / "pip3",
        python / "bin" / "idle3.14",
    ]
    for path in kept + gone:
        _file(path)
    tools.prune(python)
    assert all(path.exists() for path in kept)
    assert not any(path.exists() for path in gone)


def test_uv_and_python_are_one_pinned_version_in_every_package():
    """`scripts/pins.env` is the one place; each script takes its platform's checksums from it."""
    mac = (ROOT / "scripts" / "mac_bundle.sh").read_text(encoding="utf-8")
    appimage = (ROOT / "scripts" / "appimage.sh").read_text(encoding="utf-8")
    windows = (ROOT / "scripts" / "win_bundle.sh").read_text(encoding="utf-8")
    flatpak = (ROOT / "packaging" / "flatpak" / "ng.tshia.Stickler.yml").read_text("utf-8")
    text = (ROOT / "scripts" / "pins.env").read_text(encoding="utf-8")
    pins = dict(re.findall(r"^([A-Z_0-9]+)=(\S+)", text, re.MULTILINE))
    assert re.fullmatch(r"\d+\.\d+\.\d+", pins["UV_VERSION"])
    assert re.fullmatch(r"\d+\.\d+\.\d+", pins["PYTHON_VERSION"])
    assert re.fullmatch(r"\d{8}", pins["PYTHON_BUILD"])
    sums = {name: value for name, value in pins.items() if "_SHA256" in name}
    assert len(sums) == 9 and all(re.fullmatch(r"[0-9a-f]{64}", v) for v in sums.values())
    assert len(set(sums.values())) == len(sums)  # no checksum copied to the wrong platform
    for script in (mac, appimage, windows):
        assert ". scripts/pins.env" in script
        assert not re.search(r"^(UV|PYTHON)_(VERSION|BUILD)=", script, re.MULTILINE)
        assert not re.search(r"^(UV|PYTHON)\w*_SHA256=[0-9a-f]{64}", script, re.MULTILINE)
    assert set(re.findall(r"astral-sh/uv/(?:releases/download/)?([0-9.]+)/", flatpak)) == {
        pins["UV_VERSION"]
    }
    for arch, pin in (("x86_64", "UV_SHA256_LINUX"), ("aarch64", "UV_SHA256_LINUX_AARCH64")):
        assert f"uv-{arch}-unknown-linux-musl.tar.gz\n        sha256: {pins[pin]}" in flatpak
    for script in (mac, (ROOT / "scripts" / "mac_ffmpeg.sh").read_text(encoding="utf-8")):
        found = re.findall(r"^[A-Z_]+_SHA256=(\S+)", script, re.MULTILINE)
        assert all(re.fullmatch(r"[0-9a-f]{64}|\$\w+", pin) for pin in found)
        # nothing is fetched without a checksum: every curl goes through fetch or a check
        assert script.count("curl ") == script.count("shasum -a 256 -c")
    assert "brew" not in mac  # the runner's Homebrew is not a pinned source
    # the Windows installer's core (module `win-package`): ffmpeg is built, not downloaded
    assert "gyan" not in windows and "ffmpeg.zip" not in windows
    assert windows.count("curl ") == windows.count("sha256sum -c") == 1


def test_mac_and_windows_build_one_ffmpeg_from_one_source():
    """Task 333: the Windows installer's ffmpeg is the Mac app's, cross-compiled: the pinned source
    is in scripts/pins.env, the configure flags in scripts/ffmpeg_flags.sh, in no script of its
    own; and the build stays LGPL (no GPL, no non-free parts)."""
    scripts = ROOT / "scripts"
    pins = (scripts / "pins.env").read_text(encoding="utf-8")
    assert re.search(r"^FFMPEG_VERSION=\d+\.\d+\.\d+", pins, re.MULTILINE)
    assert re.search(r"^FFMPEG_SHA256=[0-9a-f]{64}", pins, re.MULTILINE)
    flags = (scripts / "ffmpeg_flags.sh").read_text(encoding="utf-8")
    assert "--disable-autodetect" in flags and "--enable-decoder=mp3" in flags
    code = re.sub(r"^#.*$", "", flags, flags=re.MULTILINE)
    assert not re.search(r"--enable-(gpl|nonfree|version3)", code)
    for name, tail in (("mac_ffmpeg.sh", "shasum -a 256"), ("win_ffmpeg.sh", "sha256sum")):
        script = (scripts / name).read_text(encoding="utf-8")
        assert '. "$here/pins.env"' in script and '. "$here/ffmpeg_flags.sh"' in script
        assert '"${FFMPEG_FLAGS[@]}"' in script
        assert not re.search(r"^FFMPEG_(VERSION|SHA256)=", script, re.MULTILINE)
        assert not re.search(r"--(en|dis)able-(decoder|demuxer|protocol)", script)
        other = "sha256sum" if tail == "shasum -a 256" else "shasum -a 256"
        assert script.count("curl ") == script.count(f"{tail} -c") == 1
        assert other not in script
    windows = (scripts / "win_ffmpeg.sh").read_text(encoding="utf-8")
    assert "--target-os=mingw32" in windows and "-static" in windows
    assert "COPYING.LGPLv2.1" in windows and "objdump" in windows


def test_the_check_names_files_the_repository_really_has():
    """The check once asked for a file that never existed and failed every build."""
    for adapter in tools.APP_ADAPTERS:
        for file in tools.ADAPTER_FILES:
            assert (ROOT / "adapters" / adapter / file).is_file()
    assert (ROOT / "adapters" / "_common" / "pyproject.toml").is_file()


def _windows_core(root: Path) -> Path:
    """A made-up core folder of the Windows installer (SPEC.md, module `win-package`, scope 1):
    python-build-standalone's Windows layout, programs as `.exe` without an executable bit."""
    core = root / "core"
    site = core / "python" / "Lib" / "site-packages"
    for program in tools.WINDOWS_PROGRAMS:
        _file(core / program)
    for package in ("stickler", "stickler_app", "numpy"):
        _file(site / package / "__init__.py")
    _file(site / "stickler-11.dist-info" / "METADATA", "Name: stickler\nVersion: 11\n")
    _file(site / "numpy-2.5.4.dist-info" / "METADATA", "Name: numpy\nVersion: 2.5.4\n")
    _file(site / "numpy-2.5.4.dist-info" / "LICENSE.txt", "BSD")
    _file(core / "python" / "LICENSE.txt", "PSF")  # next to python.exe, not in Lib
    share = core / "python" / "share"
    _shared(share)
    libraries = {
        "Stickler/1.0.0": {"type": "project"},
        "runtimepack.Microsoft.NETCore.App.Runtime.win-x64/10.0.15": {"type": "runtimepack"},
        "Microsoft.WindowsAppSDK.WinUI/2.7.0": {"type": "package"},
    }
    _file(root / "Stickler.deps.json", json.dumps({"libraries": libraries}))
    return core


RUNTIMES = ("microsoft.netcore.app.runtime.win-x64", "microsoft.windowsappsdk.winui")
WINDOWS_LICENCES = (*tools.WINDOWS_OWN, *RUNTIMES)


def test_a_complete_windows_core_passes_without_executable_bits(tmp_path):
    core = _windows_core(tmp_path)
    assert tools.is_windows(core) and not tools.is_windows(_core(tmp_path / "mac"))
    _licensed(core, tmp_path, WINDOWS_LICENCES)
    assert (core / "licenses" / "python" / "LICENSE.txt").read_text(encoding="utf-8") == "PSF"
    assert tools.problems(core, languages=["de", "es"]) == []


@pytest.mark.parametrize(
    "missing",
    [
        "bin/uv.exe",
        "bin/ffmpeg.exe",
        "python/python.exe",
        "python/Lib/site-packages/stickler/__init__.py",
        "python/share/stickler/adapters/beats/beat_this/uv.lock",
        "python/share/stickler/adapters/separators/demucs/run.py",
    ],
)
def test_a_missing_part_of_the_windows_core_is_named(tmp_path, missing):
    core = _windows_core(tmp_path)
    _licensed(core, tmp_path, WINDOWS_LICENCES)
    (core / missing).unlink()
    found = tools.problems(core, languages=["de", "es"])
    assert found and any(missing in line for line in found), found


# without Stickler's own the collecting stops already (its package has no licence file)
@pytest.mark.parametrize("missing", [name for name in WINDOWS_LICENCES if name != "stickler"])
def test_a_licence_missing_from_the_windows_installer_is_named(tmp_path, missing):
    """Review of 2026-12-07: without one licence of the app's runtimes, its player or its font
    the check still passed, and the music font's was never shipped."""
    core = _windows_core(tmp_path)
    _licensed(core, tmp_path, tuple(name for name in WINDOWS_LICENCES if name != missing))
    found = tools.problems(core, languages=["de", "es"])
    assert found == [f"missing: licenses/{missing} (no licence file)"]


def test_a_windows_core_without_the_app_next_to_it_is_named(tmp_path):
    core = _windows_core(tmp_path)
    _licensed(core, tmp_path, WINDOWS_LICENCES)
    (tmp_path / "Stickler.deps.json").unlink()
    assert tools.problems(core, languages=[]) == ["missing: Stickler.deps.json next to core"]


def _python_libraries(script: str) -> dict[str, str]:
    """The pinned licence texts of what is linked into Python: library → SHA-256."""
    rows = re.search(r'^PYTHON_LIBRARIES="\n(.+?)\n"$', script, re.M | re.S).group(1).split("\n")
    assert all(re.fullmatch(r"[a-z0-9-]+ [0-9a-f]{64}", row) for row in rows)
    return dict(row.split() for row in rows)


def test_the_windows_build_hands_over_every_licence_and_stops_without_one():
    script = (ROOT / "scripts" / "win_bundle.sh").read_text(encoding="utf-8")
    for name in tools.WINDOWS_OWN:
        assert f'"{name}=' in script, name
    assert not re.search(r"< <\(\s*tool", script)  # bash ignores how such a command ends
    assert {"openssl-3", "libffi", "sqlite"} <= set(_python_libraries(script))


def test_the_mac_build_hands_over_every_licence():
    """Up to release 15 the Mac app had no licence text of the libraries linked into its Python.
    The nine are the static links python-build-standalone names for this build."""
    script = (ROOT / "scripts" / "mac_bundle.sh").read_text(encoding="utf-8")
    for name in tools.OWN:
        assert f'"{name}=' in script, name
    assert '"${libraries[@]}"' in script
    assert set(_python_libraries(script)) == {
        "bzip2",
        "expat",
        "libffi",
        "liblzma",
        "libuuid",
        "mpdecimal",
        "openssl-3",
        "sqlite",
        "zstd",
    }


def test_a_windows_core_without_packages_is_named(tmp_path):
    core = _windows_core(tmp_path)
    shutil.rmtree(core / "python" / "Lib")
    assert "missing: python/Lib/site-packages" in tools.problems(core, languages=[])


def test_windows_python_loses_what_the_core_never_runs(tmp_path):
    python = tmp_path / "python"
    kept = [
        python / "python.exe",
        python / "python314.dll",
        python / "DLLs" / "_ctypes.pyd",
        python / "Lib" / "json" / "__init__.py",
        python / "Lib" / "site-packages" / "numpy" / "__init__.py",
        # the Mac's `lib/thread*` (Tcl) must not take these on a file system without case
        python / "Lib" / "threading.py",
        python / "Lib" / "tomllib" / "__init__.py",
    ]
    gone = [
        python / "Lib" / "test" / "test_os.py",
        python / "Lib" / "idlelib" / "idle.py",
        python / "Lib" / "tkinter" / "__init__.py",
        python / "Lib" / "turtledemo" / "clock.py",
        python / "Lib" / "ensurepip" / "__init__.py",
        python / "Lib" / "site-packages" / "pip" / "__init__.py",
        python / "Lib" / "site-packages" / "pip-26.0.dist-info" / "METADATA",
        python / "Lib" / "site-packages" / "numpy" / "_core" / "tests" / "test_a.py",
        python / "Lib" / "__pycache__" / "os.cpython-314.pyc",
        python / "DLLs" / "_tkinter.pyd",
        python / "DLLs" / "tcl86t.dll",
        python / "DLLs" / "tk86t.dll",
        python / "tcl" / "tcl8.6" / "init.tcl",
        python / "libs" / "python314.lib",
        python / "include" / "Python.h",
        python / "Scripts" / "pip.exe",
    ]
    for path in kept + gone:
        _file(path)
    tools.prune(python)
    assert all(path.exists() for path in kept)
    assert not any(path.exists() for path in gone)


def test_the_windows_apps_runtimes_bring_their_licences(tmp_path):
    """Module `win-package`: the .NET runtime and the Windows App SDK the self-contained app
    carries are named in its deps.json; each one's licence goes into `licenses`."""
    deps = tmp_path / "Stickler.deps.json"
    libraries = {
        "Stickler/1.0.0": {"type": "project"},
        "runtimepack.Microsoft.NETCore.App.Runtime.win-x64/10.0.15": {"type": "runtimepack"},
        "Microsoft.WindowsAppSDK.WinUI/2.7.0": {"type": "package"},
        "Microsoft.Web.WebView2.Core.Projection/1.0.3719.77": {"type": "reference"},
    }
    deps.write_text(json.dumps({"libraries": libraries}), encoding="utf-8")
    packages = tmp_path / "packages"
    runtime = packages / "microsoft.netcore.app.runtime.win-x64" / "10.0.15"
    _file(runtime / "LICENSE.TXT", "MIT")
    _file(runtime / "THIRD-PARTY-NOTICES.TXT", "notices")
    _file(runtime / "PACKAGE.md", "not a licence")
    winui = packages / "microsoft.windowsappsdk.winui" / "2.7.0"
    _file(winui / "license.txt", "Microsoft Software License Terms")
    pairs = tools.app_licences(deps, packages, tmp_path / "notes")
    assert sorted(pairs) == [
        f"microsoft.netcore.app.runtime.win-x64={runtime / 'LICENSE.TXT'}",
        f"microsoft.netcore.app.runtime.win-x64={runtime / 'THIRD-PARTY-NOTICES.TXT'}",
        f"microsoft.windowsappsdk.winui={winui / 'license.txt'}",
    ]
    # only a link in its .nuspec (the Windows SDK's projection): a note with the link
    (winui / "license.txt").unlink()
    link = "<licenseUrl>https://aka.ms/WinSDKLicenseURL</licenseUrl>"
    _file(
        winui / "x.nuspec",
        f"<package><licenseUrl>https://aka.ms/deprecateLicenseUrl</licenseUrl>{link}</package>",
    )
    pairs = tools.app_licences(deps, packages, tmp_path / "notes")
    note = tmp_path / "notes" / "microsoft.windowsappsdk.winui-LICENSE-LINK.txt"
    assert f"microsoft.windowsappsdk.winui={note}" in pairs
    assert "https://aka.ms/WinSDKLicenseURL" in note.read_text(encoding="utf-8")
    (winui / "x.nuspec").unlink()
    with pytest.raises(ValueError, match="WinUI 2.7.0 ships no licence"):
        tools.app_licences(deps, packages, tmp_path / "notes")


def test_a_package_the_app_does_not_carry_needs_no_licence(tmp_path):
    """Module `win-package`, Task 336: the framework-dependent app compiles against the Windows
    App SDK's native parts and Windows ML but ships none of their files, so none of their licences
    goes into the folder either; a package with a managed projection still does."""
    deps = tmp_path / "Stickler.deps.json"
    libraries = {
        "Stickler/1.0.0": {"type": "project"},
        "Microsoft.WindowsAppSDK.WinUI/2.7.2": {"type": "package"},
        "Microsoft.WindowsAppSDK.ML/2.7.2": {"type": "package"},
        "runtimepack.Microsoft.NETCore.App.Runtime.win-x64/10.0.15": {"type": "runtimepack"},
    }
    targets = {
        ".NETCoreApp,Version=v10.0/win-x64": {
            "Microsoft.WindowsAppSDK.WinUI/2.7.2": {"runtime": {"lib/Microsoft.WinUI.dll": {}}},
            "Microsoft.WindowsAppSDK.ML/2.7.2": {"dependencies": {"x": "1"}},
            "runtimepack.Microsoft.NETCore.App.Runtime.win-x64/10.0.15": {"native": {"a.dll": {}}},
        }
    }
    deps.write_text(json.dumps({"libraries": libraries, "targets": targets}), encoding="utf-8")
    assert tools.app_packages(deps) == [
        ("Microsoft.WindowsAppSDK.WinUI", "2.7.2"),
        ("Microsoft.NETCore.App.Runtime.win-x64", "10.0.15"),
    ]
