"""The Windows app is framework-dependent on Microsoft's Windows App Runtime, which the installer
brings at install time (SPEC.md, module `win-package`, Task 336). These tests read the files that
carry the pins, so the installer, the CI script and the project cannot drift apart."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = (ROOT / "win" / "installer" / "Stickler.iss").read_text(encoding="utf-8")
CI_SCRIPT = (ROOT / "scripts" / "win_runtime.ps1").read_text(encoding="utf-8")
PROJECT = (ROOT / "win" / "Stickler" / "Stickler.csproj").read_text(encoding="utf-8")
URL = "https://aka.ms/windowsappsdk/2.7/2.7.2/windowsappruntimeinstall-x64.exe"
SHA256 = "868f590fb7c3d714f00de4131b2c2b7108147fe3f52e4c6cb00a343918305f4f"


def test_the_installer_and_the_ci_script_pin_the_same_download():
    for text in (INSTALLER, CI_SCRIPT):
        assert URL in text
        assert SHA256 in text
        assert "Microsoft Corporation" in text
        assert "Microsoft.WindowsAppRuntime.2" in text
        assert "2.7.2.0" in text


def test_the_runtime_is_downloaded_checked_and_never_shipped():
    assert "CreateDownloadPage" in INSTALLER
    assert "RuntimeDownload.Add(RuntimeUrl, RuntimeFile, RuntimeSha256)" in INSTALLER
    assert "Get-AuthenticodeSignature" in INSTALLER
    assert "'--quiet'" in INSTALLER
    # Microsoft's installer is not part of Stickler's: no [Files] entry, nothing for it to remove
    files = INSTALLER.split("[Files]")[1].split("[Icons]")[0]
    assert "WindowsAppRuntime" not in files
    assert "RuntimeInstall" not in INSTALLER.split("[UninstallDelete]")[1].split("[Code]")[0]


def test_the_exit_code_alone_does_not_decide():
    """Without administrator rights Microsoft's installer may return 0x80070005 although it
    installed the runtime for the user: the registration is looked at again."""
    assert "(Code <> 0) and not RuntimeInstalled()" in INSTALLER
    assert "Result := RuntimeFailure(" in INSTALLER


def test_the_installer_texts_exist_in_every_language():
    messages = (ROOT / "win" / "installer" / "Messages.iss").read_text(encoding="utf-8")
    names = re.findall(r"CustomMessage\('(Runtime\w+)'\)", INSTALLER)
    assert set(names) == {
        "RuntimeTitle",
        "RuntimeWhy",
        "RuntimeInstalling",
        "RuntimeFailed",
        "RuntimeDownloadFailed",
        "RuntimeNotSigned",
        "RuntimeStopped",
    }
    for name in set(names):
        for language in ("english", "german", "spanish", "french"):
            assert f"\n{language}.{name}=" in messages, (language, name)


def test_the_app_is_framework_dependent_and_asks_for_a_missing_runtime():
    assert "<WindowsAppSDKSelfContained>false</WindowsAppSDKSelfContained>" in PROJECT
    assert "<SelfContained>true</SelfContained>" in PROJECT
    assert "<WindowsPackageType>None</WindowsPackageType>" in PROJECT
    assert "<WindowsAppSDKBootstrapAutoInitializeOptions_OnNoMatch_ShowUI>true<" in PROJECT
    assert 'Include="Microsoft.WindowsAppSDK" Version="2.7.2"' in PROJECT


def test_the_release_job_records_whether_the_runner_had_the_runtime():
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "win_runtime.ps1 -Check" in workflow
    assert "Windows App Runtime 2.7.2 on the runner before the installer" in workflow
    windows = (ROOT / ".github" / "workflows" / "win.yml").read_text(encoding="utf-8")
    assert windows.rindex("scripts/win_runtime.ps1") < windows.rindex("scripts/win_screens.ps1")


def test_no_line_of_the_script_reads_as_a_section_tag():
    """Inno reads a line that begins with "[" as a section (run 48803146703 stopped on one)."""
    tags = {"Setup", "Languages", "InstallDelete", "Files", "Icons", "Tasks", "Run", "Code"}
    tags |= {"UninstallDelete", "Messages", "CustomMessages"}
    for number, line in enumerate(INSTALLER.splitlines(), 1):
        if line.lstrip().startswith("["):
            assert re.fullmatch(r"\[(\w+)\]", line.strip()), number
            assert line.strip(" []") in tags, number
            assert not line.startswith(" "), number


def test_a_path_string_ends_in_its_backslash():
    """A backslash is no escape in Inno's Pascal: a string that ends in one stays as it is."""
    assert INSTALLER.count("ExpandConstant('{localappdata}\\Stickler\\')") == 2
    assert not re.search(r"\\''", INSTALLER)  # a backslash turned into a quote
