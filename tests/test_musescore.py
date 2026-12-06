"""Tests for the optional MuseScore PDF export (subprocess mocked)."""

import subprocess
import sys

import pytest

from stickler import musescore

# The stand-ins below are shell scripts; Windows starts only an .exe or .cmd by such a name.
shell_stand_in = pytest.mark.skipif(sys.platform == "win32", reason="shell-script stand-in")


def test_find_prefers_binary_then_flatpak():
    assert musescore.find(
        which=lambda n: "/usr/bin/mscore" if n == "mscore" else None, flatpak_ids=set
    ) == ["/usr/bin/mscore"]
    flat = musescore.find(which=lambda n: None, flatpak_ids=lambda: {musescore.FLATPAK_ID})
    assert flat == ["flatpak", "run", musescore.FLATPAK_ID]
    assert musescore.find(which=lambda n: None, flatpak_ids=set) is None


def test_export_pdf_runs_musescore_with_file_access(tmp_path, monkeypatch):
    seen = []

    def fake_run(cmd, **kw):
        seen.append(cmd)
        (tmp_path / "out.pdf").write_bytes(b"%PDF")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(musescore.subprocess, "run", fake_run)
    xml = tmp_path / "song.musicxml"
    pdf = musescore.export_pdf(xml, tmp_path / "out.pdf", ["flatpak", "run", musescore.FLATPAK_ID])
    assert pdf == tmp_path / "out.pdf"
    assert seen[0][:3] == ["flatpak", "run", f"--filesystem={tmp_path}"]
    assert seen[0][-3:] == ["-o", str(tmp_path / "out.pdf"), str(xml)]


def test_export_pdf_failure_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(
        musescore.subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "kaputt"),
    )
    with pytest.raises(RuntimeError, match="MuseScore"):
        musescore.export_pdf(tmp_path / "a.musicxml", tmp_path / "a.pdf", ["mscore"])


def _script(tmp_path, name, body):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    script = bin_dir / name
    script.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    script.chmod(0o755)
    return script


@shell_stand_in
def test_installed_flatpak_apps_are_listed_by_application_id(tmp_path, monkeypatch):
    """Only `flatpak list --app --columns=application` answers; its output may hold bad bytes."""
    _script(
        tmp_path,
        "flatpak",
        'if [ "$*" = "list --app --columns=application" ]; then '
        'printf "org.a.One\\norg.musescore.MuseScore \\377\\n"; fi',
    )
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    assert musescore.flatpak_ids() == {"org.a.One", "org.musescore.MuseScore", "�"}


def test_without_flatpak_no_apps_are_listed(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    assert musescore.flatpak_ids() == set()


def test_export_pdf_grants_both_folders_to_the_flatpak_sandbox(tmp_path, monkeypatch):
    seen = []

    def fake_run(cmd, **kw):
        seen.append(cmd)
        (tmp_path / "pdf" / "out.pdf").write_bytes(b"%PDF")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    (tmp_path / "xml").mkdir()
    (tmp_path / "pdf").mkdir()
    monkeypatch.setattr(musescore.subprocess, "run", fake_run)
    xml = tmp_path / "xml" / "song.musicxml"
    musescore.export_pdf(xml, tmp_path / "pdf" / "out.pdf", ["flatpak", "run", "org.x.App", "-x"])
    assert seen == [
        [
            "flatpak",
            "run",
            f"--filesystem={tmp_path / 'pdf'}",
            f"--filesystem={tmp_path / 'xml'}",
            "org.x.App",
            "-x",
            "-o",
            str(tmp_path / "pdf" / "out.pdf"),
            str(xml),
        ]
    ]


@shell_stand_in
def test_a_plain_command_runs_unchanged(tmp_path, monkeypatch):
    script = _script(tmp_path, "mscore", 'printf "%s\\n" "$@" > "$(dirname "$0")/args"; : > "$2"')
    out = tmp_path / "o.pdf"
    assert musescore.export_pdf(tmp_path / "s.musicxml", out, [str(script)]) == out
    args = (tmp_path / "bin" / "args").read_text(encoding="utf-8").split("\n")[:-1]
    assert args == ["-o", str(out), str(tmp_path / "s.musicxml")]


def _failing(tmp_path, body):
    return [str(_script(tmp_path, "mscore", body))]


def _export(tmp_path, command):
    with pytest.raises(RuntimeError) as caught:
        musescore.export_pdf(tmp_path / "s.musicxml", tmp_path / "o.pdf", command)
    return str(caught.value)


@shell_stand_in
def test_a_zero_exit_without_a_pdf_is_a_failure(tmp_path):
    assert "exit code 0" in _export(tmp_path, _failing(tmp_path, "exit 0"))


@shell_stand_in
def test_a_nonzero_exit_fails_even_if_a_pdf_exists(tmp_path):
    (tmp_path / "o.pdf").write_bytes(b"%PDF old")
    assert "exit code 3" in _export(tmp_path, _failing(tmp_path, "exit 3"))


@shell_stand_in
def test_the_failure_shows_stderr_before_stdout_and_decodes_leniently(tmp_path):
    body = 'printf "out text\\n"; printf "err text \\377\\n" >&2; exit 1'
    message = _export(tmp_path, _failing(tmp_path, body))
    assert message.endswith("err text �") and "out text" not in message


@shell_stand_in
def test_stdout_explains_the_failure_when_stderr_is_empty(tmp_path):
    message = _export(tmp_path, _failing(tmp_path, 'printf "only out\\n"; exit 1'))
    assert message.endswith("only out")


@shell_stand_in
def test_the_failure_keeps_the_last_300_characters(tmp_path):
    body = 'printf "Q" >&2; head -c 300 /dev/zero | tr "\\0" t >&2; exit 1'
    message = _export(tmp_path, _failing(tmp_path, body))
    assert message.endswith("t" * 300) and not message.endswith("Q" + "t" * 300)


@shell_stand_in
def test_export_pdf_failure_text_is_decoded_text(tmp_path):
    message = _export(tmp_path, _failing(tmp_path, 'printf "x" >&2; exit 1'))
    assert message.endswith(": x")
