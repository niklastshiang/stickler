"""The Mac app's "Open With" entry (SPEC.md, module `mac-shell`, "Open With in the Finder",
owner's decision 2026-12-16): Stickler is offered for the songs it reads, as a viewer of rank
Alternate, never as the default program. What macOS makes of the declaration is asked on
GitHub's runner (`scripts/mac_open_with.swift`); these tests keep the declaration and the formats
asked about right."""

import re
import tomllib
from pathlib import Path

import yaml

from stickler_app.paths import AUDIO_SUFFIXES

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ("mac.yml", "release.yml")


def _info() -> dict:
    spec = yaml.safe_load((ROOT / "mac" / "project.yml").read_text(encoding="utf-8"))
    return spec["targets"]["Stickler"]["info"]["properties"]


def _workflow(name: str) -> str:
    return (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")


def test_stickler_is_a_viewer_of_rank_alternate_for_audio_in_general():
    """Only the general type: with an exact one (org.xiph.flac) or an extension, Stickler became
    the default for FLAC, because QuickTime Player claims no more than public.audio."""
    (document,) = _info()["CFBundleDocumentTypes"]
    assert document["CFBundleTypeRole"] == "Viewer"
    assert document["LSHandlerRank"] == "Alternate"
    assert document["LSItemContentTypes"] == ["public.audio"]
    assert "CFBundleTypeExtensions" not in document
    assert "UTImportedTypeDeclarations" not in _info()


def _open_with_step(workflow: str) -> str:
    """The step's commands, up to the next step."""
    (step,) = re.findall(
        r"- name: The Finder offers the app under Open With.*?(?=\n      - )",
        _workflow(workflow),
        re.DOTALL,
    )
    return step


def test_the_runner_asks_macos_about_every_format_the_core_accepts():
    for name in WORKFLOWS:
        (asked,) = re.findall(r'mac_open_with\.swift "\$app" ([a-z0-9 ]+)', _open_with_step(name))
        suffixes = [f".{suffix}" for suffix in asked.split()]
        assert set(suffixes) == AUDIO_SUFFIXES
        assert len(suffixes) == len(AUDIO_SUFFIXES)


def test_the_runner_registers_the_built_app_before_it_asks():
    """Without lsregister, macOS may not know the app yet, or know another build of it."""
    for name in WORKFLOWS:
        step = _open_with_step(name)
        assert "/Build/Products/Release/Stickler.app" in step
        assert 'lsregister -f "$app"' in step
        assert step.index("lsregister -f") < step.index("mac_open_with.swift")


def test_the_runner_reads_role_and_rank_from_the_built_plist():
    for name in WORKFLOWS:
        step = _open_with_step(name)
        assert """CFBundleDocumentTypes:0:CFBundleTypeRole' "$plist")" = Viewer""" in step
        assert """CFBundleDocumentTypes:0:LSHandlerRank' "$plist")" = Alternate""" in step


def test_the_plist_keeps_the_projects_version():
    """XcodeGen fills a plist it writes with CFBundleShortVersionString "1.0" and CFBundleVersion
    "1" (InfoPlistGenerator.swift, 2.46.0), which would call Stickler 1.0; the plist names the
    build settings instead, which are the project's version."""
    info = _info()
    assert info["CFBundleShortVersionString"] == "$(MARKETING_VERSION)"
    assert info["CFBundleVersion"] == "$(CURRENT_PROJECT_VERSION)"
    base = yaml.safe_load((ROOT / "mac" / "project.yml").read_text(encoding="utf-8"))["settings"][
        "base"
    ]
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]
    assert base["MARKETING_VERSION"] == base["CURRENT_PROJECT_VERSION"] == version


def test_the_declaration_reaches_the_released_app():
    """CI and the release workflow both build from the generated project, so the declaration
    lives in project.yml; a hand-made Info.plist would not be the one the build uses."""
    target = yaml.safe_load((ROOT / "mac" / "project.yml").read_text(encoding="utf-8"))["targets"][
        "Stickler"
    ]
    assert target["info"]["path"]
    for workflow in WORKFLOWS:
        text = _workflow(workflow)
        assert "generate --spec mac/project.yml" in text
        assert "Print :CFBundleShortVersionString" in text
