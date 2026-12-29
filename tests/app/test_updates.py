"""Check for updates (SPEC.md "Check for updates"): the request, the comparison, the hint per
install and the check at start. No test touches the network: the opener is scripted."""

import io
import json
import re
import ssl
import sys
import types
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from stickler_app import bridge, settings, updates

ROOT = Path(__file__).resolve().parents[2]


class Reply(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()


def opener_for(answer, seen=None):
    """An opener that answers `answer` (a dict as JSON, or an exception to raise)."""

    def opener(request, timeout):
        if seen is not None:
            seen.append((request, timeout))
        if isinstance(answer, BaseException):
            raise answer
        return Reply(json.dumps(answer).encode())

    return opener


def never(_request, timeout):
    raise AssertionError("no request may be made")


LATEST_12 = {
    "tag_name": "v12",
    "html_url": "https://github.com/niklastshiang/stickler/releases/tag/v12",
}


def _latest(tag):
    return opener_for({**LATEST_12, "tag_name": tag})


@pytest.mark.parametrize(("tag", "latest"), [("v22", 22), ("v21.1", "21.1"), ("v22.0", "22.0")])
def test_a_tag_in_either_form_is_newer_than_release_21(tag, latest):
    found = updates.check(env={"STICKLER_PACKAGED": "macos"}, opener=_latest(tag), current=21)
    assert (found.status, found.latest) == ("newer", latest)
    assert found.heading == f"Stickler {tag[1:]} Is Available"
    assert f"Stickler-{tag[1:]}.dmg" in found.body


def test_the_same_release_written_with_a_minor_zero_is_no_update():
    assert updates.check(env={}, opener=_latest("v21.0"), current=21).status == "current"


def test_a_dotted_release_compares_with_a_newer_tag():
    assert updates.check(env={}, opener=_latest("v22.10"), current="22.9").status == "newer"
    assert updates.check(env={}, opener=_latest("v22.1"), current="22.10").status == "current"


@pytest.mark.parametrize("tag", ["v21.1.0", "v21.01", "v021", "21.1"])
def test_another_form_of_tag_cannot_be_read(tag):
    found = updates.check(env={}, opener=_latest(tag), current=21)
    assert found.status == "failed" and found.latest is None


def test_a_dotted_release_is_shown_once_at_start(tmp_path):
    store = tmp_path / "settings.json"
    settings.update(store, check_updates=True, update_shown=21)
    first = updates.at_start(store, env={}, opener=_latest("v21.1"), current=21)
    again = updates.at_start(store, env={}, opener=_latest("v21.1"), current=21)
    assert first is not None and first.show and again is not None and not again.show


def test_one_request_to_githubs_latest_release_with_only_the_apps_version():
    seen = []
    updates.check(env={}, opener=opener_for(LATEST_12, seen), current=11)
    ((request, timeout),) = seen
    assert request.full_url == "https://api.github.com/repos/niklastshiang/stickler/releases/latest"
    assert request.get_method() == "GET"
    assert {k.lower(): v for k, v in request.header_items()} == {
        "user-agent": "Stickler/11",
        "accept": "application/vnd.github+json",
    }
    assert timeout == 10


def test_a_newer_release_names_itself_the_current_one_and_the_hint():
    found = updates.check(
        env={"STICKLER_PACKAGED": "macos"}, opener=opener_for(LATEST_12), current=11
    )
    assert found.status == "newer"
    assert (found.current, found.latest) == (11, 12)
    assert found.url == LATEST_12["html_url"]
    assert found.heading == "Stickler 12 Is Available"
    assert found.body.startswith("You have Stickler 11. ")
    assert "Stickler-12.dmg" in found.body
    assert found.notice == "Stickler 12 is available"


@pytest.mark.parametrize("current", [12, 13])
def test_the_same_or_an_older_release_is_up_to_date(current):
    found = updates.check(env={}, opener=opener_for(LATEST_12), current=current)
    assert found.status == "current"
    assert found.heading == "Stickler Is Up to Date"
    assert found.body == f"Stickler {current} is the newest release."
    assert found.notice == ""


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (
            urllib.error.URLError("no route"),
            "Stickler could not reach GitHub. Is this computer online?",
        ),
        (TimeoutError(), "Stickler could not reach GitHub. Is this computer online?"),
        (
            urllib.error.HTTPError("u", 403, "rate limit", {}, None),
            "GitHub answers only a few checks an hour. Try again later.",
        ),
        (
            urllib.error.HTTPError("u", 429, "too many", {}, None),
            "GitHub answers only a few checks an hour. Try again later.",
        ),
        (urllib.error.HTTPError("u", 500, "oops", {}, None), "GitHub’s answer could not be read."),
        ({"tag_name": "nightly"}, "GitHub’s answer could not be read."),
        ({"html_url": "x"}, "GitHub’s answer could not be read."),
        ([1, 2], "GitHub’s answer could not be read."),
    ],
)
def test_every_failure_becomes_one_plain_reason(answer, reason):
    found = updates.check(env={}, opener=opener_for(answer), current=11)
    assert found.status == "failed"
    assert found.heading == "Could Not Check for Updates"
    assert found.body == reason
    assert found.latest is None
    assert found.url == "https://github.com/niklastshiang/stickler/releases/latest"


def test_a_reply_that_is_not_json_is_a_plain_reason_too():
    def opener(_request, timeout):
        return Reply(b"<html>")

    assert updates.check(env={}, opener=opener, current=11).status == "failed"


@pytest.mark.parametrize(
    ("env", "debian", "words"),
    [
        ({"FLATPAK_ID": "ng.tshia.Stickler"}, False, "Download Stickler-12.flatpak and open it"),
        (
            {"APPIMAGE": "/a/S.AppImage", "SHARUN_DIR": "/x"},
            False,
            "Download Stickler-12-x86_64.AppImage and replace this file",
        ),
        ({"STICKLER_PACKAGED": "system"}, True, "Download Stickler-12_amd64.deb and open it"),
        ({"STICKLER_PACKAGED": "system"}, False, "Download Stickler-12.x86_64.rpm and open it"),
        (
            {"STICKLER_PACKAGED": "macos"},
            False,
            "Download Stickler-12.dmg and drag Stickler into Applications",
        ),
        ({"STICKLER_PACKAGED": "windows"}, False, "Download Stickler-12-setup.exe and run it"),
        ({}, False, "git pull"),
    ],
)
def test_the_hint_names_the_file_for_the_way_stickler_was_installed(tmp_path, env, debian, words):
    dpkg = tmp_path / "dpkg"
    if debian:
        (dpkg / "info").mkdir(parents=True)
        (dpkg / "info" / "stickler.list").write_text("/usr/bin/stickler-gtk\n")
    assert words in updates.hint(env, 12, dpkg=dpkg, machine="x86_64")


@pytest.mark.parametrize(
    ("branch", "words"),
    [
        ("master", "Download Stickler-12.flatpak and open it"),  # our file from a release
        ("stable", "flatpak update"),  # from a remote: FlatPark (module `flatpark`), Flathub
    ],
)
def test_a_flatpak_from_a_remote_is_updated_through_flatpak(tmp_path, branch, words):
    """A `.flatpak` file installs on branch `master`; a remote's package has its own branch
    and comes with updates, so no file is to be downloaded."""
    info = tmp_path / ".flatpak-info"
    info.write_text(
        f"[Application]\nname=ng.tshia.Stickler\n\n[Instance]\nbranch={branch}\narch=x86_64\n",
        encoding="utf-8",
    )
    env = {"FLATPAK_ID": "ng.tshia.Stickler"}
    said = updates.hint(env, 12, dpkg=Path("/nonexistent"), flatpak_info=info, machine="x86_64")
    assert words in said
    if branch != "master":
        assert ".flatpak" not in said.replace("flatpak update", "")
    # nothing to download from a remote: the dialog then offers no download page
    assert updates.updated_by_remote(env, info) is (branch != "master")


def test_only_a_flatpak_is_updated_by_a_remote(tmp_path):
    info = tmp_path / ".flatpak-info"
    info.write_text("[Instance]\nbranch=stable\n", encoding="utf-8")
    assert updates.updated_by_remote({"STICKLER_PACKAGED": "system"}, info) is False
    assert updates.updated_by_remote({}, info) is False


def test_without_its_flatpak_info_a_flatpak_is_taken_for_our_file(tmp_path):
    env = {"FLATPAK_ID": "ng.tshia.Stickler"}
    none = tmp_path / "none"
    said = updates.hint(env, 12, dpkg=Path("/x"), flatpak_info=none, machine="x86_64")
    assert "Download Stickler-12.flatpak" in said


@pytest.mark.parametrize(
    ("env", "debian", "name"),
    [
        ({"FLATPAK_ID": "ng.tshia.Stickler"}, False, "Stickler-21-aarch64.flatpak"),
        ({"APPIMAGE": "/a/S", "SHARUN_DIR": "/x"}, False, "Stickler-21-aarch64.AppImage"),
        ({"STICKLER_PACKAGED": "system"}, True, "Stickler-21_arm64.deb"),
        ({"STICKLER_PACKAGED": "system"}, False, "Stickler-21.aarch64.rpm"),
    ],
)
def test_on_arm_the_hint_names_the_file_for_arm(tmp_path, monkeypatch, env, debian, name):
    dpkg = tmp_path / "dpkg"
    if debian:
        (dpkg / "info").mkdir(parents=True)
        (dpkg / "info" / "stickler.list").write_text("/usr/bin/stickler-gtk\n")
    monkeypatch.setattr(updates.platform, "machine", lambda: "aarch64")
    said = updates.hint(env, 21, dpkg=dpkg, flatpak_info=tmp_path / "none")
    assert f"Download {name} and" in said


def test_the_hints_file_names_are_the_release_jobs():
    """The names the release job and the build scripts give the files (SPEC scope 2)."""
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    appimage = (ROOT / "scripts" / "appimage.sh").read_text(encoding="utf-8")
    linux = (ROOT / "scripts" / "linux_packages.py").read_text(encoding="utf-8")
    assert '"Stickler-$version.flatpak"' in release
    assert "Stickler-$version.dmg" in release
    assert "Stickler-$version-setup.exe" in release
    assert '"dist/Stickler-$VERSION-$ARCH.AppImage"' in appimage
    assert '"Stickler-$version-aarch64.flatpak"' in release
    assert 'f"Stickler-{version}_{ARCHES[arch].debian}.deb"' in linux
    assert 'f"Stickler-{version}.{arch}.rpm"' in linux
    names = set(
        re.findall(
            r"Stickler-12[\w.-]*\.(?:flatpak|AppImage|deb|rpm|dmg|exe)",
            " ".join(
                updates.hint(env, 12, dpkg=Path("/nonexistent"), machine="x86_64")
                for env in (
                    {"FLATPAK_ID": "ng.tshia.Stickler"},
                    {"APPIMAGE": "/a", "SHARUN_DIR": "/x"},
                    {"STICKLER_PACKAGED": "macos"},
                    {"STICKLER_PACKAGED": "windows"},
                    {"STICKLER_PACKAGED": "system"},
                )
            ),
        )
    )
    assert names == {
        "Stickler-12.flatpak",
        "Stickler-12-x86_64.AppImage",
        "Stickler-12.dmg",
        "Stickler-12-setup.exe",
        "Stickler-12.x86_64.rpm",
    }


def test_the_apps_version_is_the_release_number():
    assert updates.current_release() == int(__import__("stickler").__version__)


def test_with_the_option_off_nothing_is_asked_at_start(tmp_path):
    store = tmp_path / "settings.json"
    assert updates.at_start(store, env={}, opener=never) is None


def test_at_start_a_newer_release_is_shown_once(tmp_path):
    store = tmp_path / "settings.json"
    settings.update(store, check_updates=True)
    first = updates.at_start(store, env={}, opener=opener_for(LATEST_12), current=11)
    assert first is not None and first.status == "newer" and first.show
    assert settings.load(store).update_shown == "12"
    again = updates.at_start(store, env={}, opener=opener_for(LATEST_12), current=11)
    assert again is not None and not again.show  # asked again, but not shown twice
    later = updates.at_start(
        store, env={}, opener=opener_for({**LATEST_12, "tag_name": "v13"}), current=11
    )
    assert later is not None and later.show


@pytest.mark.parametrize(
    "answer", [{"tag_name": "v11", "html_url": "u"}, urllib.error.URLError("x")]
)
def test_at_start_nothing_is_shown_when_current_or_failed(tmp_path, answer):
    store = tmp_path / "settings.json"
    settings.update(store, check_updates=True)
    found = updates.at_start(store, env={}, opener=opener_for(answer), current=11)
    assert found is not None and not found.show
    assert settings.load(store).update_shown == "0"


def test_a_check_from_the_menu_is_always_shown():
    assert updates.check(env={}, opener=opener_for(LATEST_12), current=11).show


def test_the_result_as_the_bridge_sends_it():
    found = updates.check(
        env={"STICKLER_PACKAGED": "windows"}, opener=opener_for(LATEST_12), current=11
    )
    sent = found.encode()
    assert sent == {
        "status": "newer",
        "current": 11,
        "latest": 12,
        "url": LATEST_12["html_url"],
        "heading": "Stickler 12 Is Available",
        "body": found.body,
        "notice": "Stickler 12 is available",
        "show": True,
    }


def test_the_box_on_the_welcome_page_is_ticked_until_the_user_has_chosen():
    """SPEC.md "Check for updates", change 2026-11-28."""
    fresh = settings.Settings()
    assert updates.offered(fresh) is True
    assert updates.offered(settings.Settings(updates_asked=True)) is False
    assert updates.offered(settings.Settings(updates_asked=True, check_updates=True)) is True


# Which certificates the check trusts (SPEC.md "Check for updates", 2026-12-23): on Windows the
# context is truststore's, so Windows checks the chain and fetches a missing root.


class _WindowsContext:
    """Stands in for truststore.SSLContext."""

    def __init__(self, protocol):
        self.protocol = protocol


def _urlopen_calls(monkeypatch, platform, truststore, answer=LATEST_12):
    """Fakes the platform, the truststore module and urlopen; returns urlopen's keywords."""
    seen = []

    def urlopen(_request, **kwargs):
        seen.append(kwargs)
        return opener_for(answer)(_request, kwargs["timeout"])

    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setitem(sys.modules, "truststore", truststore)  # None: importing it fails
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return seen


def test_on_windows_the_check_lets_windows_check_the_certificates(monkeypatch):
    seen = _urlopen_calls(monkeypatch, "win32", types.SimpleNamespace(SSLContext=_WindowsContext))
    assert updates.check(env={}, current=11).status == "newer"
    ((timeout, context),) = [(call["timeout"], call["context"]) for call in seen]
    assert timeout == updates.TIMEOUT
    assert isinstance(context, _WindowsContext) and context.protocol == ssl.PROTOCOL_TLS_CLIENT


@pytest.mark.parametrize("platform", ["linux", "darwin"])
def test_elsewhere_the_check_is_as_before_without_truststore(monkeypatch, platform):
    seen = _urlopen_calls(monkeypatch, platform, None)
    assert updates.check(env={}, current=11).status == "newer"
    assert seen == [{"timeout": updates.TIMEOUT}]


def test_on_windows_a_certificate_failure_is_the_same_plain_reason(monkeypatch):
    error = urllib.error.URLError(ssl.SSLCertVerificationError("untrusted root"))
    stand_in = types.SimpleNamespace(SSLContext=_WindowsContext)
    _urlopen_calls(monkeypatch, "win32", stand_in, error)
    found = updates.check(env={}, current=11)
    assert found.body == "Stickler could not reach GitHub. Is this computer online?"


def test_the_bridge_asks_github_the_same_way():
    assert bridge.Bridge(io.StringIO(), io.StringIO()).update_opener is updates.open_url
