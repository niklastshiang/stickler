"""The scripts and workflows that take a release number from pyproject.toml or a tag read both
forms, `N` and `N.M` (owner, 2026-12-29). Their own lines are run here."""

import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]

# file → how often it reads the version with sed
SED_READERS = {
    "scripts/appimage.sh": 1,
    "scripts/mac_bundle.sh": 1,
    "scripts/win_bundle.sh": 1,
    ".github/workflows/mac.yml": 1,
    ".github/workflows/release.yml": 5,
}


@pytest.mark.parametrize(("name", "count"), SED_READERS.items())
def test_the_sed_line_reads_both_forms_and_no_third_part(tmp_path, name, count):
    scripts = re.findall(
        r"sed -n '(s/\^version = [^']*)' pyproject\.toml", (ROOT / name).read_text("utf-8")
    )
    assert len(scripts) == count
    for version, read in (("21", "21"), ("22.1", "22.1"), ("22.10", "22.10"), ("22.1.0", "")):
        (tmp_path / "pyproject.toml").write_text(f'version = "{version}"\n', encoding="utf-8")
        for script in scripts:
            done = subprocess.run(
                ["sed", "-n", script, "pyproject.toml"],
                cwd=tmp_path,
                capture_output=True,
                text=True,
                check=True,
            )
            assert done.stdout.strip() == read, (script, version)


@pytest.mark.parametrize(("version", "four"), [("21", "21.0.0.0"), ("22.1", "22.1.0.0")])
def test_the_windows_app_gets_a_file_version_of_four_parts(version, four):
    script = (ROOT / "scripts" / "win_bundle.sh").read_text(encoding="utf-8")
    (line,) = re.findall(r"^case \$version in .*esac$", script, re.MULTILINE)
    done = subprocess.run(
        ["sh", "-c", f'version={version}; {line}; echo "$file_version"'],
        capture_output=True,
        text=True,
        check=True,
    )
    assert done.stdout.strip() == four
    assert '-p:Version="$file_version"' in script


def test_the_installer_and_its_check_on_the_runner_use_four_parts():
    installer = (ROOT / "win" / "installer" / "Stickler.iss").read_text(encoding="utf-8")
    assert '#if Pos(".", AppVersion) > 0' in installer
    assert '#define FileVersion AppVersion + ".0.0"\n' in installer
    assert '#define FileVersion AppVersion + ".0.0.0"\n' in installer
    assert installer.count("={#FileVersion}") == 3
    assert "{#AppVersion}.0" not in installer
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "'^version = \"(\\d+(?:\\.\\d+)?)\"'" in workflow
    assert '$versions[1] -eq "Stickler $fileVersion"' in workflow


@pytest.mark.skipif(sys.platform == "win32", reason="runs the step's own bash, as Linux CI does")
@pytest.mark.parametrize(
    ("tag", "deploys"),
    [("v7", False), ("v8", True), ("v21", True), ("v22.1", True), ("v7.9", False)],
)
def test_the_website_is_deployed_from_release_8_on_by_the_major_part(tmp_path, tag, deploys):
    jobs = yaml.safe_load((ROOT / ".github/workflows/site.yml").read_text(encoding="utf-8"))["jobs"]
    (step,) = [
        s["run"]
        for job in jobs.values()
        for s in job["steps"]
        if "deploy=false" in s.get("run", "")
    ]
    output = tmp_path / "output"
    (tmp_path / "_site").mkdir()
    env = {**os.environ, "EVENT": "release", "TAG": tag, "GITHUB_OUTPUT": str(output)}
    subprocess.run(["bash", "-eo", "pipefail", "-c", step], cwd=tmp_path, env=env, check=True)
    assert output.read_text(encoding="utf-8").strip() == f"deploy={str(deploys).lower()}"


@pytest.mark.parametrize("version", ["21", "22.1"])
def test_the_badges_read_both_forms(version):
    spec = importlib.util.spec_from_file_location("badges", ROOT / "scripts" / "badges.py")
    assert spec and spec.loader
    badges = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(badges)
    assert badges.version_of(f'[project]\nversion = "{version}"\n') == version
