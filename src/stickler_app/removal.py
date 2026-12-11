"""What "Remove Downloaded Models…" deletes (SPEC.md, module `polish`), without GTK. Only the
installed app's own folders: from the checkout the models are the benchmark's, so nothing.

By default the models with their programs and downloads and the saved analyses go; settings,
recent songs and corrections stay. "Everything" removes Stickler's three folders, as a new
install would have them (owner, 2026-11-15)."""

from __future__ import annotations

import os
import shutil
from collections.abc import Mapping
from pathlib import Path

from stickler_app import APP_ID, paths, settings
from stickler_app.i18n import _


def targets(env: Mapping[str, str] = os.environ, *, everything: bool) -> list[Path]:
    if paths.packaged(env) is None:
        return []
    data, cache = paths.data_home(env), paths.cache_home(env)
    if everything:
        chosen = [data, cache, settings.store_path(env).parent]
    else:
        # the models and their environments, uv's Python (AppImage), analyses and uv's downloads
        chosen = [data / "adapters", data / "python", cache]
        if paths.packaged(env) == "macos":  # it keeps its analyses with its data
            chosen.append(data / "results")
    chosen = list(dict.fromkeys(chosen))  # the Mac app's settings sit in its data folder
    sandbox_cache = cache.parent  # in the Flatpak, uv keeps its downloads in the app's own cache
    if (
        paths.packaged(env) == "flatpak"
        and f"/.var/app/{APP_ID}/" in f"{sandbox_cache.as_posix()}/"
    ):
        chosen.append(sandbox_cache / "uv")
    return chosen


def question(freed: str) -> str:
    """The dialog's text for "Remove Downloaded Models…"; `freed` is the size, written as the
    app writes sizes."""
    return _("This frees {size}. Stickler asks before it downloads the models again.").format(
        size=freed
    )


def size(folders: list[Path]) -> int:
    """Bytes the folders hold (links not followed). The sizes come from the folder listing, so
    on Windows no file is opened: the models hold some 60,000 files, and one stat call each took
    over five minutes there with an antivirus watching (found 2026-11-30 on the owner's PC)."""
    total = 0
    pending = [str(folder) for folder in folders]
    while pending:
        for entry in _entries(pending.pop()):
            if _is_link(entry):
                continue
            if entry.is_dir(follow_symlinks=False):
                pending.append(entry.path)
            elif entry.is_file(follow_symlinks=False):
                total += entry.stat(follow_symlinks=False).st_size
    return total


def remove(folders: list[Path]) -> None:
    """Deletes the folders; what is already gone is fine. The links inside go first, never
    what they point to: rmtree deletes a folder's subfolders before the folder's own entries,
    so uv's junction `cpython-3.14-…` outlived the Python folder it points to, and on Windows
    with an antivirus such a junction could no longer be opened, not even to delete it; the
    removal stopped with "directory not empty" and left most of Stickler's data (found
    2026-11-30 on the owner's PC).

    What cannot be deleted (a file another program has open) does not keep the rest: all that
    can go goes, in every folder, and then the first error is raised. The Windows uninstaller
    removes the program afterwards either way, so nothing could try again."""
    errors: list[OSError] = []

    def kept(_call: object, path: str, exc: BaseException) -> None:
        if not isinstance(exc, OSError):
            raise exc
        exc.filename = path  # the whole path: rmtree may have worked with the name alone
        errors.append(exc)

    for folder in folders:
        if folder.exists():
            # a folder that is itself a link (moved elsewhere and linked back): nothing inside
            # it is touched, and rmtree refuses it as before
            if not (folder.is_symlink() or folder.is_junction()):
                _remove_links(str(folder), errors)
            shutil.rmtree(folder, onexc=kept)
    if errors:
        raise errors[0]


def _entries(folder: str) -> list[os.DirEntry[str]]:
    """A folder's entries; none when it is gone or cannot be read (the size leaves it out, as
    os.walk did, and rmtree then says why it cannot be removed)."""
    try:
        with os.scandir(folder) as found:
            return list(found)
    except OSError:
        return []


def _is_link(entry: os.DirEntry[str]) -> bool:
    return entry.is_symlink() or entry.is_junction()


def _remove_links(folder: str, errors: list[OSError]) -> None:
    for entry in _entries(folder):
        if _is_link(entry):
            try:
                os.unlink(entry.path)  # on Windows also a junction or a link to a folder
            except OSError as exc:
                errors.append(exc)
        elif entry.is_dir(follow_symlinks=False):
            _remove_links(entry.path, errors)
