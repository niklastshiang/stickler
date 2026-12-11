"""Task 335: the package FlatPark builds from a release is tested before the release is a draft."""

import importlib.util
import json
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
    assert seen["command"] == ["flatpak", "run", "--user", "ng.tshia.Stickler"]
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
    assert calls[0][0][:5] == ["flatpak", "run", "--user", "--command=python3", fc.APP_ID]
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
    assert job["runs-on"] == "ubuntu-26.04"
    assert "flatpark-package" in jobs["attach"]["needs"]


def test_the_job_takes_the_fresh_archive_and_pins_flatparks_script_by_commit():
    job = _workflow()["jobs"]["flatpark-package"]
    uses = [step["uses"] for step in job["steps"] if "uses" in step]
    assert any(u.startswith("actions/download-artifact@") for u in uses)
    text = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    assert "scripts/check-apply-extra.sh" in text
    assert "FLATPARK_COMMIT: " in text
    commit = text.split("FLATPARK_COMMIT: ")[1].split()[0]
    assert len(commit) == 40 and set(commit) <= set("0123456789abcdef")
    for command in ("prepare", "launcher", "bridge"):
        assert f"flatpark_check.py {command}" in text


def test_the_programs_sent_to_the_sandbox_are_valid_python():
    """A syntax error in them only showed in CI once: compile them here."""
    for source in (fc.BRIDGE, fc.ENGRAVE, fc.BOOT):
        compile(source, "<sandbox>", "exec")
    assert "stickler_app.bridge" in fc.BOOT and fc.LIB in fc.BOOT


def test_the_bridge_gets_a_stand_in_for_stickler_own_metadata():
    assert "stickler-0.dist-info" in fc.BRIDGE and "STICKLER_SHIM" in fc.BOOT
