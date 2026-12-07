"""What "Remove Downloaded Models…" deletes (SPEC.md, module `polish`): only the installed
app's own folders, never the checkout's models."""

import os
from pathlib import Path

import pytest

from stickler_app import removal

HOME = "/home/me"
APPIMAGE = {
    "APPIMAGE": "/x/Stickler.AppImage",
    "SHARUN_DIR": "/tmp/.mount_x",
    "HOME": HOME,
    "XDG_DATA_HOME": f"{HOME}/.local/share",
    "XDG_CACHE_HOME": f"{HOME}/.cache",
    "XDG_CONFIG_HOME": f"{HOME}/.config",
}
APP = f"{HOME}/.var/app/ng.tshia.Stickler"
FLATPAK = {
    "FLATPAK_ID": "ng.tshia.Stickler",
    "HOME": HOME,
    "XDG_DATA_HOME": f"{APP}/data",
    "XDG_CACHE_HOME": f"{APP}/cache",
    "XDG_CONFIG_HOME": f"{APP}/config",
}


def test_from_the_checkout_nothing_is_removed():
    assert removal.targets({"HOME": HOME}, everything=False) == []
    assert removal.targets({"HOME": HOME}, everything=True) == []


def test_an_appimage_removes_its_models_python_and_analyses_by_default():
    assert removal.targets(APPIMAGE, everything=False) == [
        Path(f"{HOME}/.local/share/stickler/adapters"),
        Path(f"{HOME}/.local/share/stickler/python"),
        Path(f"{HOME}/.cache/stickler"),
    ]


def test_everything_means_stickler_s_three_folders():
    assert removal.targets(APPIMAGE, everything=True) == [
        Path(f"{HOME}/.local/share/stickler"),
        Path(f"{HOME}/.cache/stickler"),
        Path(f"{HOME}/.config/stickler"),
    ]


def test_the_flatpak_also_removes_the_uv_cache_inside_its_sandbox_folder():
    assert removal.targets(FLATPAK, everything=False) == [
        Path(f"{APP}/data/stickler/adapters"),
        Path(f"{APP}/data/stickler/python"),
        Path(f"{APP}/cache/stickler"),
        Path(f"{APP}/cache/uv"),
    ]
    shared = {**FLATPAK, "XDG_CACHE_HOME": f"{HOME}/.cache"}  # not the sandbox's own folder
    assert Path(f"{HOME}/.cache/uv") not in removal.targets(shared, everything=False)


def test_the_windows_app_removes_its_models_python_and_caches_but_not_its_settings(tmp_path):
    local = tmp_path / "AppData" / "Local" / "Stickler"
    env = {"STICKLER_PACKAGED": "windows", "LOCALAPPDATA": str(tmp_path / "AppData" / "Local")}
    # the analyses sit in the cache folder; config (settings) and data/recent.json stay
    assert removal.targets(env, everything=False) == [
        local / "data" / "adapters",
        local / "data" / "python",
        local / "cache",
    ]
    assert removal.targets(env, everything=True) == [
        local / "data",
        local / "cache",
        local / "config",
    ]


def test_size_and_removal_of_real_folders(tmp_path):
    env = {**APPIMAGE, "XDG_DATA_HOME": str(tmp_path / "d"), "XDG_CACHE_HOME": str(tmp_path / "c")}
    env["XDG_CONFIG_HOME"] = str(tmp_path / "f")
    model = tmp_path / "d" / "stickler" / "adapters" / "beats" / "beat_this" / "weights"
    model.mkdir(parents=True)
    (model / "w.ckpt").write_bytes(b"x" * 1000)
    (tmp_path / "c" / "stickler" / "scores").mkdir(parents=True)
    (tmp_path / "c" / "stickler" / "scores" / "a.musicxml").write_bytes(b"x" * 24)
    recent = tmp_path / "d" / "stickler" / "recent.json"
    recent.write_text("[]", encoding="utf-8")
    chosen = removal.targets(env, everything=False)
    assert removal.size(chosen) == 1024
    removal.remove(chosen)
    assert not (tmp_path / "d" / "stickler" / "adapters").exists()
    assert not (tmp_path / "c" / "stickler").exists() and recent.exists()
    removal.remove(chosen)  # again: nothing left, no error


def _folder_link(link: Path, target: Path) -> None:
    """A junction on Windows, as uv makes them (a symbolic link needs a right users lack there),
    a symbolic link elsewhere."""
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def _uv_python(tmp_path):
    """A folder as uv lays out its Pythons: the version's folder and a link to it named by the
    minor version, plus links that lead out of the folder."""
    python = tmp_path / "data" / "python"
    real = python / "cpython-3.14.10-windows-x86_64-none"
    real.mkdir(parents=True)
    (real / "python.exe").write_bytes(b"x" * 100)
    _folder_link(python / "cpython-3.14-windows-x86_64-none", real)
    outside = tmp_path / "songs"
    outside.mkdir()
    (outside / "song.flac").write_bytes(b"x" * 5000)
    _folder_link(python / "songs", outside)
    if os.name != "nt":
        (python / "song.flac").symlink_to(outside / "song.flac")
    return python, outside


def test_links_go_before_what_they_point_to_and_lead_nowhere_else(tmp_path, monkeypatch):
    """On Windows a junction whose target was deleted first could no longer be removed (found
    2026-11-30): rmtree must find no link left in the folder."""
    python, outside = _uv_python(tmp_path)
    rmtree = removal.shutil.rmtree

    def checked(folder, *args, **kwargs):
        links = [p for p in Path(folder).rglob("*") if p.is_symlink() or p.is_junction()]
        assert links == []
        rmtree(folder, *args, **kwargs)

    monkeypatch.setattr(removal.shutil, "rmtree", checked)
    removal.remove([tmp_path / "data"])
    assert not (tmp_path / "data").exists()
    assert (outside / "song.flac").read_bytes() == b"x" * 5000


def test_a_folder_that_is_itself_a_link_is_refused_and_nothing_inside_it_goes(tmp_path):
    """Review of 2026-11-30: the links inside the real folder must stay, as before the fix."""
    python, _outside = _uv_python(tmp_path / "elsewhere")
    linked = tmp_path / "python"
    _folder_link(linked, python)
    with pytest.raises(OSError):
        removal.remove([linked])
    assert os.path.lexists(python / "cpython-3.14-windows-x86_64-none")
    os.unlink(linked)  # links before their targets, also in the cleanup
    removal.remove([python])  # pytest's own cleanup would leave the junctions on Windows


def _in_use(monkeypatch, name):
    """Files of this name cannot be deleted, as one another program has open on Windows."""
    unlink = os.unlink

    def refused(path, *args, **kwargs):
        if Path(path).name == name:
            raise PermissionError(13, "in use", str(path))
        unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "unlink", refused)


def test_one_file_in_use_keeps_nothing_else_and_is_the_one_named(tmp_path, monkeypatch):
    """Review of 2026-12-07: the first locked file stopped the removal, and the Windows
    uninstaller then removed the program: up to 2.5 GB stayed with nothing to remove them."""
    adapters, cache = tmp_path / "data" / "adapters", tmp_path / "cache"
    for file in ("a/locked.bin", "a/z.bin", "b/c/w.bin"):
        (adapters / file).parent.mkdir(parents=True, exist_ok=True)
        (adapters / file).write_bytes(b"x")
    (cache / "results").mkdir(parents=True)
    (cache / "results" / "s.json").write_bytes(b"x")
    with monkeypatch.context() as patch:
        _in_use(patch, "locked.bin")
        with pytest.raises(PermissionError) as error:
            removal.remove([adapters, cache])
    assert error.value.filename == str(adapters / "a" / "locked.bin")
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == [adapters / "a" / "locked.bin"]
    assert not cache.exists()
    removal.remove([adapters, cache])  # no longer in use: the next try ends it
    assert not adapters.exists()


def test_a_link_that_cannot_be_deleted_keeps_nothing_else(tmp_path, monkeypatch):
    python, outside = _uv_python(tmp_path)
    with monkeypatch.context() as patch:
        _in_use(patch, "songs")
        with pytest.raises(PermissionError):
            removal.remove([python])
    assert [p.name for p in python.iterdir()] == ["songs"]
    assert (outside / "song.flac").read_bytes() == b"x" * 5000
    removal.remove([python])  # pytest's own cleanup would leave the junctions on Windows


def test_the_size_counts_no_link_and_no_missing_folder(tmp_path):
    python, _outside = _uv_python(tmp_path)
    assert removal.size([python, tmp_path / "gone"]) == 100
    removal.remove([python])  # pytest's own cleanup would leave the junctions on Windows
