"""Task 335: the package FlatPark builds from a release is tested before the release is a draft."""

import importlib.util
import json
import sys
import urllib.error
from pathlib import Path

import yaml

ROOT = Path(__file__).parent.parent
PACKAGE = ROOT / "packaging" / "flatpark" / "ng.tshia.Stickler"
URL = "http://127.0.0.1:8099"
_spec = importlib.util.spec_from_file_location("flatpark_check", ROOT / "scripts/flatpark_check.py")
fc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fc)


def _workflow() -> dict:
    return yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8"))


def test_both_copies_of_the_package_gate_the_release_draft():
    wf = _workflow()
    job = wf["jobs"]["flatpark-package"]
    copies = {entry["copy"] for entry in job["strategy"]["matrix"]["include"]}
    assert copies == {"ours", "flatpark"}
    assert job["strategy"]["fail-fast"] is False
    assert job["permissions"] == {"contents": "read"}
    assert "flatpark-package" in wf["jobs"]["attach"]["needs"]


def test_the_manifest_points_at_the_local_archive_with_its_real_pins(tmp_path):
    archive = tmp_path / "Stickler-19-x86_64-cp314.tar.gz"
    archive.write_bytes(b"not really a tar")
    text = (PACKAGE / "ng.tshia.Stickler.yml").read_text(encoding="utf-8")
    manifest = yaml.safe_load(fc.rewrite_manifest(text, archive, URL))
    extra = [s for s in manifest["modules"][0]["sources"] if s["type"] == "extra-data"]
    assert len(extra) == 1
    assert extra[0]["url"] == URL + "/Stickler-19-x86_64-cp314.tar.gz"
    assert extra[0]["size"] == 16
    assert len(extra[0]["sha256"]) == 64
    assert extra[0]["filename"] == "stickler.tar.gz"
    assert extra[0]["only-arches"] == ["x86_64"]


def test_an_archive_for_arm_is_pinned_for_arm(tmp_path):
    archive = tmp_path / "Stickler-21-aarch64-cp314.tar.gz"
    archive.write_bytes(b"x")
    text = (PACKAGE / "ng.tshia.Stickler.yml").read_text(encoding="utf-8")
    manifest = yaml.safe_load(fc.rewrite_manifest(text, archive, URL))
    (extra,) = [s for s in manifest["modules"][0]["sources"] if s["type"] == "extra-data"]
    assert extra["only-arches"] == ["aarch64"]


def test_nothing_but_the_block_changes(tmp_path):
    archive = tmp_path / "a.tar.gz"
    archive.write_bytes(b"x")
    text = (PACKAGE / "ng.tshia.Stickler.yml").read_text(encoding="utf-8")
    new = fc.rewrite_manifest(text, archive, URL)
    head, tail = text.split(fc.BEGIN)[0], text.split(fc.END)[1]
    assert new.startswith(head) and new.endswith(tail)


def test_a_manifest_without_its_block_is_refused(tmp_path):
    archive = tmp_path / "a.tar.gz"
    archive.write_bytes(b"x")
    try:
        fc.rewrite_manifest("id: x\n", archive, URL)
    except ValueError as error:
        assert "managed extra-data block" in str(error)
    else:
        raise AssertionError("accepted a manifest without the block")


def test_prepare_copies_the_package_and_leaves_the_committed_manifest_alone(tmp_path):
    archive = tmp_path / "a.tar.gz"
    archive.write_bytes(b"x")
    before = (PACKAGE / "ng.tshia.Stickler.yml").read_text(encoding="utf-8")
    for _ in range(2):  # twice: an earlier copy is replaced
        target = fc.prepare(PACKAGE, archive, tmp_path / "work", URL)
    assert target == tmp_path / "work" / "registry" / "ng.tshia.Stickler"
    assert (target / "apply_extra.sh").read_bytes() == (PACKAGE / "apply_extra.sh").read_bytes()
    assert (target / "stickler-wrapper").read_bytes() == (PACKAGE / "stickler-wrapper").read_bytes()
    assert URL in (target / "ng.tshia.Stickler.yml").read_text(encoding="utf-8")
    assert (PACKAGE / "ng.tshia.Stickler.yml").read_text(encoding="utf-8") == before


def test_main_prepares(tmp_path, capsys):
    archive = tmp_path / "a.tar.gz"
    archive.write_bytes(b"x")
    args = ["prepare", "--package", str(PACKAGE), "--archive", str(archive), "--base-url", URL]
    assert fc.main([*args, "--work", str(tmp_path / "w")]) == 0
    printed = Path(capsys.readouterr().out.strip())
    assert printed == tmp_path / "w" / "registry" / "ng.tshia.Stickler"


def test_a_launcher_that_stops_at_gtk_passes_and_one_that_stops_earlier_does_not():
    assert fc.launcher_verdict("Gtk-WARNING: cannot open display:") is None
    assert "failed before GTK" in fc.launcher_verdict(
        "Traceback (most recent call last):\nModuleNotFoundError: No module named 'x'"
    )
    assert "ImportError" in fc.launcher_verdict("ImportError: cannot import name 'Gtk'\nGtk")
    real = "Gdk-CRITICAL: GDK_IS_DISPLAY failed\nTraceback (most recent call last):\nTypeError: x\n"
    assert fc.launcher_verdict(real + "RuntimeError: Gtk couldn't be initialized.") is None
    assert "did not reach GTK" in fc.launcher_verdict("Stickler: python-version is missing")


def test_the_bridge_must_say_hello_and_pages_must_come_back():
    hello = json.dumps({"event": "hello"})
    pages = json.dumps({"pages": 2, "svg": 50000})
    assert fc.bridge_verdict(hello, pages) is None
    assert "not `hello`" in fc.bridge_verdict(json.dumps({"event": "state"}), pages)
    assert "no JSON" in fc.bridge_verdict("", pages)
    assert "no A4 pages" in fc.bridge_verdict(hello, json.dumps({"pages": 0, "svg": 0}))
    assert "no JSON" in fc.bridge_verdict(hello, "Traceback")


def test_the_sandbox_commands_run_without_a_display(monkeypatch):
    seen = {}

    class Done:
        stdout = "Gtk: cannot open display"
        stderr = ""

    def run(command, **kwargs):
        seen["command"], seen["env"] = command, kwargs["env"]
        return Done()

    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    monkeypatch.setattr(fc.subprocess, "run", run)
    assert fc.main(["launcher"]) == 0
    assert seen["command"] == [
        "flatpak",
        "run",
        "--user",
        "--nosocket=wayland",
        "--nosocket=fallback-x11",
        "--nosocket=x11",
        "ng.tshia.Stickler",
    ]
    assert "DISPLAY" not in seen["env"] and "WAYLAND_DISPLAY" not in seen["env"]


def test_the_bridge_check_runs_both_sandbox_programs(monkeypatch, tmp_path):
    fixture = tmp_path / "f.musicxml"
    fixture.write_text("<score-partwise/>", encoding="utf-8")
    calls = []

    class Done:
        def __init__(self, out):
            self.stdout, self.stderr = out, ""

    def run(command, **kwargs):
        calls.append((command, kwargs.get("input")))
        if len(calls) == 1:
            return Done(json.dumps({"event": "hello"}))
        return Done(json.dumps({"pages": 1, "svg": 9000}))

    monkeypatch.setattr(fc.subprocess, "run", run)
    assert fc.main(["bridge", "--fixture", str(fixture)]) == 0
    assert calls[0][0][:2] == ["flatpak", "run"] and "--nosocket=wayland" in calls[0][0]
    assert "--command=python3" in calls[0][0] and fc.APP_ID in calls[0][0]
    assert "-I" in calls[0][0] and "stickler_app.bridge" in calls[0][0][-1]
    assert calls[1][1] == "<score-partwise/>"
    assert "a4_pages" in calls[1][0][-1]


def test_a_bridge_without_pages_fails(monkeypatch, tmp_path, capsys):
    fixture = tmp_path / "f.musicxml"
    fixture.write_text("x", encoding="utf-8")

    class Done:
        stdout, stderr = "Traceback", ""

    monkeypatch.setattr(fc.subprocess, "run", lambda *a, **k: Done())
    assert fc.main(["bridge", "--fixture", str(fixture)]) == 1
    assert "::error::" in capsys.readouterr().err


def test_the_job_exists_and_the_draft_waits_for_it():
    jobs = _workflow()["jobs"]
    job = jobs["flatpark-package"]
    assert job["needs"] == "linux-packages"
    assert "ubuntu-26.04-arm" in job["runs-on"]
    tested = {(e["copy"], e["arch"]) for e in job["strategy"]["matrix"]["include"]}
    assert tested == {(c, a) for c in ("ours", "flatpark") for a in ("x86_64", "aarch64")}
    assert "flatpark-package" in jobs["attach"]["needs"]


def test_the_job_takes_the_fresh_archive_and_pins_flatparks_script_by_commit():
    job = _workflow()["jobs"]["flatpark-package"]
    uses = [step["uses"] for step in job["steps"] if "uses" in step]
    assert any(u.startswith("actions/download-artifact@") for u in uses)
    text = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    assert "scripts/check-apply-extra.sh" in text
    refs = {e["copy"]: e["ref"] for e in job["strategy"]["matrix"]["include"]}
    assert len(refs["ours"]) == 40 and set(refs["ours"]) <= set("0123456789abcdef")
    assert refs["flatpark"] == "HEAD"
    for command in ("fetch", "prepare", "launcher", "bridge"):
        assert f"flatpark_check.py {command}" in text


def test_the_programs_sent_to_the_sandbox_are_valid_python():
    """A syntax error in them only showed in CI once: compile them here."""
    for source in (fc.BRIDGE, fc.ENGRAVE, fc.BOOT):
        compile(source, "<sandbox>", "exec")
    assert "stickler_app.bridge" in fc.BOOT and fc.LIB in fc.BOOT


def test_the_bridge_gets_a_stand_in_for_stickler_own_metadata():
    assert "stickler-0.dist-info" in fc.BRIDGE and "STICKLER_SHIM" in fc.BOOT


# FlatPark's copy of the manifest: the same block, more comments around it
THEIRS = """\
# Stickler on FlatPark (flatpark.org).
id: ng.tshia.Stickler
finish-args:
  # FLATPARK_DROP: not here
  # - --env=X=/app/share
  - --env=X=/app/extra
modules:
  - name: stickler
    sources:
      # The archive Stickler-<n>-x86_64-cp314.tar.gz: cp314 is the runtime's Python.
      # BEGIN MANAGED EXTRA-DATA
      - type: extra-data
        filename: stickler.tar.gz
        only-arches:
          - x86_64
        url: https://github.com/x/y/releases/download/v18/Stickler-18-x86_64-cp314.tar.gz
        sha256: a5e205331b66db9af5cd68f8bb49b07f8a8163ba29dcdb64c0261782048491a1
        size: 42452883
      # END MANAGED EXTRA-DATA
      - type: file
        path: apply_extra.sh
"""


def test_a_manifest_shaped_like_flatparks_gets_the_local_archive(tmp_path):
    archive = tmp_path / "Stickler-19-x86_64-cp314.tar.gz"
    archive.write_bytes(b"x")
    new = fc.rewrite_manifest(THEIRS, archive, URL)
    extra = yaml.safe_load(new)["modules"][0]["sources"][0]
    assert extra["url"] == URL + "/" + archive.name and extra["size"] == 1
    assert new.startswith(THEIRS.split(fc.BEGIN)[0]) and new.endswith(THEIRS.split(fc.END)[1])
    assert "a5e20533" not in new and "- type: file" in new


SHA = "c" * 40
TREE = {
    "truncated": False,
    "tree": [
        {"path": "stickler-wrapper", "type": "blob", "mode": "100755"},
        {"path": "fonts.conf", "type": "blob", "mode": "100644"},
    ],
}


def _fake_get(tree=None, log=None):
    base = "https://api.github.com/repos/flatpark/flatpark"
    raw = f"https://raw.githubusercontent.com/flatpark/flatpark/{SHA}"
    files = {
        f"{base}/commits/HEAD": json.dumps({"sha": SHA, "commit": {}}).encode(),
        f"{base}/commits/{SHA}": json.dumps({"sha": SHA}).encode(),
        f"{base}/git/trees/{SHA}:registry/ng.tshia.Stickler": json.dumps(tree or TREE).encode(),
    }
    for path in [*fc.CHECK_FILES, "registry/ng.tshia.Stickler/stickler-wrapper"]:
        files[f"{raw}/{path}"] = b"#! " + path.encode()
    files[f"{raw}/registry/ng.tshia.Stickler/fonts.conf"] = b"<fonts/>"

    def get(url):
        if log is not None:
            log.append(url)
        return files[url]

    return get


def test_fetch_takes_the_package_and_the_check_files_at_one_commit(tmp_path, capsys):
    log = []
    sha = fc.fetch(tmp_path / "fp", "HEAD", tmp_path / "pkg", _fake_get(log=log))
    assert sha == SHA and SHA in capsys.readouterr().out
    assert (tmp_path / "pkg" / "fonts.conf").read_bytes() == b"<fonts/>"
    wrapper = tmp_path / "pkg" / "stickler-wrapper"
    if sys.platform != "win32":  # Windows keeps no executable bit; the job runs on Linux
        assert wrapper.stat().st_mode & 0o111
        assert not (tmp_path / "pkg" / "fonts.conf").stat().st_mode & 0o111
    for f in fc.CHECK_FILES:
        assert (tmp_path / "fp" / f).read_bytes() == b"#! " + f.encode()
    # the branch is resolved once; everything else is addressed by the sha
    assert [u for u in log if u.endswith("/commits/HEAD")] and len(
        [u for u in log if "HEAD" in u]
    ) == 1


def test_fetch_without_a_package_folder_takes_only_the_check_files(tmp_path):
    log = []
    fc.fetch(tmp_path, SHA, None, _fake_get(log=log))
    assert not any("git/trees" in u for u in log)
    assert (tmp_path / "scripts" / "check-apply-extra.sh").exists()


def test_a_ref_that_names_no_commit_is_refused(tmp_path):

    def get(url):
        return b'{"message": "Not Found"}'

    try:
        fc.fetch(tmp_path, "nope", None, get)
    except ValueError as error:
        assert "did not resolve" in str(error)
    else:
        raise AssertionError("accepted a ref without a commit")


def test_a_tree_that_is_cut_or_has_folders_is_refused(tmp_path):
    for bad in (
        {"truncated": True, "tree": []},
        {"truncated": False, "tree": [{"path": "x", "type": "tree", "mode": "040000"}]},
    ):
        try:
            fc.fetch(tmp_path, SHA, tmp_path / "p", _fake_get(bad))
        except ValueError as error:
            assert "registry/ng.tshia.Stickler" in str(error)
        else:
            raise AssertionError("accepted an incomplete listing")


class _Response:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.data


def test_the_getter_retries_and_sends_the_token(monkeypatch):
    seen, waits = [], []

    def opener(request, timeout):
        seen.append(request.get_header("Authorization"))
        if len(seen) < 3:
            raise urllib.error.URLError("flaky")
        return _Response(b"ok")

    get = fc.make_getter(opener, "tok", waits.append)
    assert get("https://x") == b"ok"
    assert seen == ["Bearer tok"] * 3 and len(waits) == 2


def test_the_getter_gives_up_after_its_tries_and_sends_no_empty_token():
    seen = []

    def opener(request, timeout):
        seen.append(request.get_header("Authorization"))
        raise urllib.error.URLError("down")

    get = fc.make_getter(opener, None, lambda s: None)
    try:
        get("https://x")
    except urllib.error.URLError:
        pass
    else:
        raise AssertionError("did not give up")
    assert seen == [None] * fc.TRIES


def test_main_fetches(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(fc, "make_getter", lambda *a, **k: _fake_get())
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    args = ["fetch", "--dest", str(tmp_path / "fp"), "--package-dest", str(tmp_path / "p")]
    assert fc.main(args) == 0
    assert (tmp_path / "p" / "stickler-wrapper").exists()
