"""Check for updates (SPEC.md "Check for updates"): asks GitHub for Stickler's latest release
and says how to get it for the way this Stickler was installed. No GTK here: the GTK app calls
it directly, the Mac and Windows apps through the bridge.

Stickler goes online for this only when the user clicks "Check for Updates…" or has turned on
the check at start (`settings.check_updates`, off by default). The request carries nothing but
the app's version in its User-Agent. The app downloads and installs nothing itself: the hint
names the release's file to take, and the dialog opens the release page."""

from __future__ import annotations

import json
import os
import platform
import ssl
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from stickler import release_number
from stickler_app import paths, settings
from stickler_app.i18n import _

LATEST = "https://api.github.com/repos/niklastshiang/stickler/releases/latest"
RELEASES = "https://github.com/niklastshiang/stickler/releases/latest"  # the page, as a fallback
TIMEOUT = 10  # seconds
DPKG = Path("/var/lib/dpkg")  # a `.deb` install leaves info/stickler.list here; an `.rpm` does not
FLATPAK_INFO = Path("/.flatpak-info")  # inside the sandbox: the app's ref, its branch

Opener = Callable[..., Any]


def open_url(request: urllib.request.Request, timeout: float) -> Any:
    """urlopen for the check. A fresh Windows fetches many root certificates only when its own
    check first needs them, which Python's never does, so there Windows checks the chain
    (truststore, installed on Windows only). Elsewhere it is urlopen as it is."""
    if sys.platform != "win32":
        return urllib.request.urlopen(request, timeout=timeout)
    import truststore

    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    return urllib.request.urlopen(request, timeout=timeout, context=context)


@dataclass(frozen=True)
class Check:
    status: str  # "newer", "current" or "failed"
    current: int | str  # a release number as `release_number.Release.wire` writes it
    latest: int | str | None
    url: str  # the release page to open
    heading: str
    body: str
    notice: str  # the short line for the notice at start; "" unless newer
    show: bool = True  # at start: only a newer release not shown before

    def encode(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "current": self.current,
            "latest": self.latest,
            "url": self.url,
            "heading": self.heading,
            "body": self.body,
            "notice": self.notice,
            "show": self.show,
        }


def offered(chosen: settings.Settings) -> bool:
    """The box "Check for updates at every start" on the welcome page: ticked until the user
    has chosen (SPEC.md "Check for updates", change 2026-11-28), then as chosen."""
    return chosen.check_updates if chosen.updates_asked else True


def current_release() -> int | str:
    import stickler

    return release_number.parse(stickler.__version__).wire


def from_remote(info: Path = FLATPAK_INFO) -> bool:
    """Whether this Flatpak came from a remote (FlatPark, module `flatpark`; later Flathub),
    which updates it, rather than from our `.flatpak` file: that installs on branch `master`,
    a remote's package on its own (`stable`). Unreadable, it is taken for our file."""
    import configparser

    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(info.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, configparser.Error):
        return False
    return parser.get("Instance", "branch", fallback="master") != "master"


def updated_by_remote(env: Mapping[str, str] = os.environ, info: Path = FLATPAK_INFO) -> bool:
    """This Stickler is a Flatpak from a remote: its Software app updates it, so there is no
    file to take and the dialog offers no download page."""
    return paths.packaged(env) == "flatpak" and from_remote(info)


def hint(
    env: Mapping[str, str],
    latest: int | str,
    *,
    dpkg: Path = DPKG,
    flatpak_info: Path = FLATPAK_INFO,
    machine: str | None = None,
) -> str:
    """What to do with release `latest` for this install (`paths.packaged`) on this computer
    (`machine`, as `uname -m`): Linux has files for x86_64 and for aarch64."""
    arm = (machine or platform.machine()) == "aarch64"
    arch = "aarch64" if arm else "x86_64"
    kind = paths.packaged(env)
    if updated_by_remote(env, flatpak_info):
        # Translators: check for updates, a Flatpak installed from a remote such as FlatPark;
        # "your Software app" is GNOME Software, KDE Discover, Bazaar or the like
        return _("Your Software app updates Stickler, or run “flatpak update”.")
    if kind == "flatpak":
        name = f"Stickler-{latest}-aarch64.flatpak" if arm else f"Stickler-{latest}.flatpak"
        # Translators: check for updates, the Flatpak; "your Software app" is GNOME Software,
        # KDE Discover, Bazaar or the like
        return _(
            "Download {file} and open it; your Software app installs it over this one."
        ).format(file=name)
    if kind == "appimage":
        name = f"Stickler-{latest}-{arch}.AppImage"
        return _("Download {file} and replace this file with it.").format(file=name)
    if kind == "system":
        debian = (dpkg / "info" / "stickler.list").exists()
        deb = f"Stickler-{latest}_{'arm64' if arm else 'amd64'}.deb"
        name = deb if debian else f"Stickler-{latest}.{arch}.rpm"
        # Translators: check for updates, the .deb or .rpm package
        return _("Download {file} and open it; your Software app updates Stickler.").format(
            file=name
        )
    if kind == "macos":
        name = f"Stickler-{latest}.dmg"
        return _("Download {file} and drag Stickler into Applications, replacing this one.").format(
            file=name
        )
    if kind == "windows":
        name = f"Stickler-{latest}-setup.exe"
        return _("Download {file} and run it; it installs over this one.").format(file=name)
    # Translators: check for updates, a developer's copy of Stickler run from its source code
    return _("This Stickler runs from its source code: run “git pull”.")


def check(
    env: Mapping[str, str] = os.environ,
    opener: Opener = open_url,
    *,
    current: int | str | None = None,
) -> Check:
    """One request to GitHub's latest release; every failure becomes a plain reason."""
    current = current_release() if current is None else current
    request = urllib.request.Request(
        LATEST,
        headers={"User-Agent": f"Stickler/{current}", "Accept": "application/vnd.github+json"},
    )
    try:
        with opener(request, timeout=TIMEOUT) as reply:
            answer = json.loads(reply.read().decode("utf-8"))
        tag, url = answer["tag_name"], answer["html_url"]
        if not (isinstance(tag, str) and tag.startswith("v")):
            raise ValueError(tag)
        newest = release_number.parse(tag[1:])
        latest = newest.wire
        if not isinstance(url, str):
            raise ValueError(url)
    except urllib.error.HTTPError as exc:
        reason = (
            _("GitHub answers only a few checks an hour. Try again later.")
            if exc.code in (403, 429)
            else _("GitHub’s answer could not be read.")
        )
        return failed(current, reason)
    except (urllib.error.URLError, OSError):
        return failed(current, _("Stickler could not reach GitHub. Is this computer online?"))
    except (ValueError, KeyError, TypeError):
        return failed(current, _("GitHub’s answer could not be read."))
    if newest <= release_number.parse(str(current)):
        body = _("Stickler {version} is the newest release.").format(version=current)
        return Check("current", current, latest, url, _("Stickler Is Up to Date"), body, "")
    have = _("You have Stickler {version}.").format(version=current)
    return Check(
        "newer",
        current,
        latest,
        url,
        # Translators: check for updates, the dialog's heading (title case in English)
        _("Stickler {version} Is Available").format(version=latest),
        f"{have} {hint(env, latest)}",
        # Translators: check for updates, the short notice at start (a toast or a bar)
        _("Stickler {version} is available").format(version=latest),
    )


def failed(current: int | str, reason: str) -> Check:
    return Check("failed", current, None, RELEASES, _("Could Not Check for Updates"), reason, "")


def at_start(
    store: Path,
    env: Mapping[str, str] = os.environ,
    opener: Opener = open_url,
    *,
    current: int | str | None = None,
) -> Check | None:
    """The check at start: None, without any request, unless the user turned it on. A newer
    release is shown once (`show`); it is then remembered as shown."""
    chosen = settings.load(store)
    if not chosen.check_updates:
        return None
    found = check(env, opener, current=current)
    fresh = found.status == "newer" and release_number.parse(
        str(found.latest)
    ) != release_number.parse(chosen.update_shown)
    if fresh:
        settings.try_update(store, update_shown=found.latest)  # unsaved, shown again next time
    return Check(**{**found.__dict__, "show": fresh})
