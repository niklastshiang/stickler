"""The Mac app's "Open With" entry (SPEC.md, module `mac-shell`, "Open With in the Finder",
owner's decision 2026-12-16): Stickler is offered for the songs it reads, as a viewer of rank
Alternate, never as the default program. `mac/project.yml` declares the types; this test keeps
them equal to the formats the core accepts (`stickler_app.paths.AUDIO_SUFFIXES`)."""

import tomllib
from pathlib import Path

import yaml

from stickler_app.paths import AUDIO_SUFFIXES

ROOT = Path(__file__).resolve().parents[1]

# The type identifiers Apple documents for these formats (UTType.mp3, .wav, .aiff, .mpeg4Audio on
# developer.apple.com/documentation/uniformtypeidentifiers/system-declared-uniform-type-identifiers;
# AVFileType for .m4a, .aif, .wav). A file's own type may be a subtype (.m4a is
# com.apple.m4a-audio, which conforms to public.mpeg-4-audio), so a declared parent matches it.
SYSTEM_TYPES = {
    "public.mp3": {".mp3"},
    "com.microsoft.waveform-audio": {".wav"},
    "public.aiff-audio": {".aif", ".aiff"},
    "public.mpeg-4-audio": {".m4a"},
}
# FLAC has an identifier registered with IANA (audio/flac: org.xiph.flac, conforming to
# public.audio) but none in Apple's list of system types, so the app imports it.
IMPORTED_TYPES = {"org.xiph.flac": {".flac"}}
# Ogg, Opus and raw AAC: no identifier was found in Apple's list of system types or in IANA's
# registrations (checked 2026-12-16; a system or third-party identifier may exist), so the entry
# names their extensions.
EXTENSION_ONLY = {".ogg", ".oga", ".opus", ".aac"}


def _info() -> dict:
    spec = yaml.safe_load((ROOT / "mac" / "project.yml").read_text(encoding="utf-8"))
    return spec["targets"]["Stickler"]["info"]["properties"]


def _documents() -> list[dict]:
    return _info()["CFBundleDocumentTypes"]


def _suffixes(extensions: list[str]) -> set[str]:
    return {"." + extension.lower() for extension in extensions}


def _declared_suffixes() -> set[str]:
    found: set[str] = set()
    known = {**SYSTEM_TYPES, **IMPORTED_TYPES}
    for document in _documents():
        for identifier in document.get("LSItemContentTypes", []):
            assert identifier in known, f"{identifier} is neither a documented nor an imported type"
            found |= known[identifier]
        found |= _suffixes(document.get("CFBundleTypeExtensions", []))
    return found


def test_the_declared_types_are_the_formats_the_core_accepts():
    assert _declared_suffixes() == AUDIO_SUFFIXES


def test_the_tables_of_this_test_cover_the_accepted_formats_once():
    suffixes = [s for group in (*SYSTEM_TYPES.values(), *IMPORTED_TYPES.values()) for s in group]
    assert sorted([*suffixes, *EXTENSION_ONLY]) == sorted(AUDIO_SUFFIXES)


def test_stickler_is_a_viewer_of_rank_alternate_and_never_the_default():
    documents = _documents()
    assert documents
    for document in documents:
        assert document["CFBundleTypeRole"] == "Viewer"
        assert document["LSHandlerRank"] == "Alternate"


def test_a_document_type_names_its_formats_by_one_way_only():
    """LSItemContentTypes wins over CFBundleTypeExtensions where both are present, so an
    entry with both would silently drop its extensions."""
    for document in _documents():
        assert ("LSItemContentTypes" in document) != ("CFBundleTypeExtensions" in document)


def test_an_imported_type_is_audio_with_its_extension_and_only_where_needed():
    imported = _info()["UTImportedTypeDeclarations"]
    assert {t["UTTypeIdentifier"] for t in imported} == set(IMPORTED_TYPES)
    for declared in imported:
        assert declared["UTTypeConformsTo"] == ["public.audio"]
        extensions = declared["UTTypeTagSpecification"]["public.filename-extension"]
        assert _suffixes(extensions) == IMPORTED_TYPES[declared["UTTypeIdentifier"]]
    assert not set(IMPORTED_TYPES) & set(SYSTEM_TYPES)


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
    for workflow in ("mac.yml", "release.yml"):
        text = (ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
        assert "generate --spec mac/project.yml" in text
        assert "Print :CFBundleShortVersionString" in text
