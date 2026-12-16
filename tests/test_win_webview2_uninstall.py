"""The uninstaller leaves no WebView2 folder behind (SPEC.md, module `win-package`, Task 338): the
browser processes outlive the app for a moment, so the first deletion fails; release run
48851367144 failed its check on it. These tests read the script and the workflow."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = (ROOT / "win" / "installer" / "Stickler.iss").read_text(encoding="utf-8")
WORKFLOW = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")


def _procedure() -> str:
    return INSTALLER.split("procedure RemoveWebView2Folder();")[1].split("\nend;\n")[0]


def test_the_folder_is_deleted_again_until_it_is_gone_with_a_bound():
    body = _procedure()
    assert "{localappdata}\\Stickler\\WebView2" in body
    assert "while DirExists(Folder) and (Tries < 60)" in body
    assert "Sleep(500)" in body
    assert "DelTree(Folder, True, True, True)" in body


def test_it_runs_for_every_uninstall_before_the_silent_exit():
    step = INSTALLER.split("procedure CurUninstallStepChanged")[1]
    assert step.index("usPostUninstall") < step.index("if UninstallSilent() then")
    assert "RemoveWebView2Folder();" in step


def test_no_process_is_stopped():
    body = _procedure()
    for word in ("taskkill", "Stop-Process", "Kill", "msedgewebview2"):
        assert word not in body
    assert "taskkill" not in INSTALLER.lower()


def test_the_check_stays_and_says_what_is_left_and_who_holds_it():
    assert '(-not (Test-Path "$data\\WebView2"))' in WORKFLOW
    assert "WebView2's folder is gone (left:" in WORKFLOW
    assert "msedgewebview2.exe" in WORKFLOW
