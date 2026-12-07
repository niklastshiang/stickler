"""Tests for scripts/winstrings.py: po/ → the Windows app's string tables (SPEC.md, module
`win-shell`, scope 1)."""

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

from stickler_app import removal

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("winstrings", ROOT / "scripts" / "winstrings.py")
assert _spec and _spec.loader
winstrings = importlib.util.module_from_spec(_spec)
sys.modules["winstrings"] = winstrings
_spec.loader.exec_module(winstrings)

HEADER = 'msgid ""\nmsgstr ""\n"Content-Type: text/plain; charset=UTF-8\\n"\n'
PLURAL_HEADER = HEADER + '"Plural-Forms: nplurals=2; plural=(n != 1);\\n"\n'
PAGES = 'msgid "{count} page"\nmsgid_plural "{count} pages"\nmsgstr[0] ""\nmsgstr[1] ""\n'


def _tables(pot_entries: str, de_entries: str = "") -> dict:
    return winstrings.tables(HEADER + "\n" + pot_entries, {"de": PLURAL_HEADER + "\n" + de_entries})


def test_a_text_maps_its_english_to_the_translation_with_named_placeholders_kept():
    pot = 'msgid "Saved “{name}”"\nmsgstr ""\n\nmsgid "{a} of {b}"\nmsgstr ""\n'
    de = (
        'msgid "Saved “{name}”"\nmsgstr "„{name}“ gesichert"\n\n'
        'msgid "{a} of {b}"\nmsgstr "{b}: {a}"\n'
    )
    t = _tables(pot, de)
    assert t["de"] == {"Saved “{name}”": "„{name}“ gesichert", "{a} of {b}": "{b}: {a}"}
    assert t["en"] == {}  # English needs no table but for plurals


def test_a_text_with_a_count_has_both_forms_and_english_names_its_own():
    de = (
        'msgid "{count} page"\nmsgid_plural "{count} pages"\n'
        'msgstr[0] "{count} Seite"\nmsgstr[1] "{count} Seiten"\n'
    )
    t = _tables(PAGES, de)
    assert t["de"]["{count} page"] == {"one": "{count} Seite", "other": "{count} Seiten"}
    assert t["en"]["{count} page"] == {"one": "{count} page", "other": "{count} pages"}


def test_missing_and_fuzzy_translations_are_left_out():
    pot = 'msgid "A"\nmsgstr ""\n\nmsgid "B"\nmsgstr ""\n'
    de = 'msgid "A"\nmsgstr ""\n\n#, fuzzy\nmsgid "B"\nmsgstr "Be"\n'
    assert _tables(pot, de)["de"] == {}


def test_french_tables_carry_their_plural_rule_for_the_app():
    """French counts 0 as singular (`n > 1`); the table says so under the key "", where gettext
    keeps its header, and the app picks `one` for 0 and 1 by it."""
    fr = (
        HEADER
        + '"Plural-Forms: nplurals=2; plural=(n > 1);\\n"\n\n'
        + 'msgid "{count} page"\nmsgid_plural "{count} pages"\n'
        + 'msgstr[0] "{count} page"\nmsgstr[1] "{count} pages"\n'
    )
    t = winstrings.tables(HEADER + "\n" + PAGES, {"fr": fr, "de": PLURAL_HEADER})
    assert t["fr"][""] == "n > 1"
    assert t["fr"]["{count} page"] == {"one": "{count} page", "other": "{count} pages"}
    assert "" not in t["de"]  # the usual rule `n != 1` needs no word


def test_another_plural_rule_or_a_foreign_placeholder_stops_the_script():
    pl = HEADER + '"Plural-Forms: nplurals=3; plural=(n==1 ? 0 : 1);\\n"\n'
    with pytest.raises(ValueError, match="plural rule"):
        winstrings.tables(HEADER + "\n" + PAGES, {"pl": pl})
    with pytest.raises(ValueError, match="placeholder"):
        _tables(
            'msgid "Open {name}"\nmsgstr ""\n', 'msgid "Open {name}"\nmsgstr "{title} öffnen"\n'
        )


def test_the_tables_are_stable_json_ending_in_a_newline():
    text = winstrings.render({"b": "B", "a": {"other": "x", "one": "y"}})
    assert text == winstrings.render(json.loads(text))
    assert text.endswith("}\n") and text.index('"a"') < text.index('"b"')


def test_check_reports_stale_tables_and_writing_fixes_them(tmp_path):
    out = tmp_path / "Strings"
    po = ROOT / "po"
    paths = ["--po", str(po), "--out", str(out), "--installer", str(tmp_path / "Messages.iss")]
    assert winstrings.main([*paths, "--check"]) == 1
    (out / "old.json").parent.mkdir(parents=True)
    (out / "old.json").write_text("{}\n", encoding="utf-8")
    assert winstrings.main(paths) == 0
    assert not (out / "old.json").exists()  # a language no longer in po/LINGUAS goes
    assert winstrings.main([*paths, "--check"]) == 0
    (tmp_path / "Messages.iss").write_text("old", encoding="utf-8")
    assert winstrings.main([*paths, "--check"]) == 1  # the installer's texts count too


def test_the_committed_tables_are_current():
    """po/ changed without running scripts/i18n.sh (which writes the tables) fails here."""
    assert winstrings.main(["--check"]) == 0


def test_the_projects_po_files_give_every_language_every_text():
    po = ROOT / "po"
    languages = [
        x for x in (po / "LINGUAS").read_text(encoding="utf-8").split() if not x.startswith("#")
    ]
    pot = (po / "stickler.pot").read_text(encoding="utf-8")
    t = winstrings.tables(
        pot, {lang: (po / f"{lang}.po").read_text(encoding="utf-8") for lang in languages}
    )
    keys = {e.msgid for e in winstrings._xcstrings().read_po(pot)[1] if e.msgid}
    for lang in languages:
        assert set(t[lang]) - {""} == keys, lang  # "" holds a plural rule other than n != 1


def test_the_installer_gets_inno_messages_for_every_language_english_where_missing():
    """SPEC.md, module `win-package`, scopes 3 and 4."""
    languages = {
        "en": {},
        "de": {
            "Uninstall Stickler?": "Stickler deinstallieren?",
            winstrings.WINDOWS_11: "Stickler braucht Windows 11.",
        },
    }
    text = winstrings.installer_messages(languages)
    assert text.startswith("\ufeff;") and text.endswith("\n")  # UTF-8 with its mark for Inno
    lines = text.splitlines()
    assert lines.index("[Messages]") < lines.index("[CustomMessages]")
    assert "german.WindowsVersionNotSupported=Stickler braucht Windows 11." in lines
    assert "german.OnlyOnTheseArchitectures=Stickler braucht Windows 11." in lines
    confirm = next(line for line in lines if line.startswith("german.ConfirmUninstall="))
    # the question and its explanation as one message, the explanation still English
    assert confirm.startswith("german.ConfirmUninstall=Stickler deinstallieren?%n%nThis removes")
    assert any(line.startswith("english.RemoveSettings=Also remove") for line in lines)
    with pytest.raises(ValueError, match="Inno Setup language"):
        winstrings.installer_messages({"it": {}})


def test_placeholders_become_inno_numbers_in_the_english_order():
    assert winstrings.inno_text("Delete {folder}", "Delete {folder}") == "Delete %1"
    assert winstrings.inno_text("{b}: {a:n}", "{a} of {b}") == "%2: %1"
    assert winstrings.inno_text("one\ntwo", "x") == "one%ntwo"


def test_every_language_has_an_inno_name_and_the_script_includes_the_messages():
    languages = (ROOT / "po" / "LINGUAS").read_text(encoding="utf-8").split()
    assert set(languages) | {"en"} <= set(winstrings.INNO_LANGUAGES)
    script = (ROOT / "win" / "installer" / "Stickler.iss").read_text(encoding="utf-8")
    for name in winstrings.INNO_LANGUAGES.values():
        assert f'Name: "{name}"' in script
    assert '#include "Messages.iss"' in script


def test_the_uninstaller_names_only_what_was_to_go(tmp_path):
    """Review of 2026-12-07: after a removal that failed it told the reader to delete all of
    Stickler's folder, also when they had chosen to keep their settings and corrections."""
    script = (ROOT / "win" / "installer" / "Stickler.iss").read_text(encoding="utf-8")
    both = re.search(
        r"if RemoveEverything then\s+Result := (Still.+)\s+else\s+Result := (Still.+);", script
    )
    env = {"STICKLER_PACKAGED": "windows", "LOCALAPPDATA": str(tmp_path)}
    for named, everything in zip(both.groups(), (True, False), strict=True):
        folders = [
            tmp_path.joinpath("Stickler", *name.split("\\"))
            for name in re.findall(r"Still\('([^']+)'\)", named)
        ]
        assert folders == removal.targets(env, everything=everything)
    assert "[NotRemoved()]" in script and script.count("'DataNotRemoved'") == 1


def test_the_installers_box_writes_settings_the_app_reads(tmp_path):
    """SPEC.md "Check for updates": the installer's task on a fresh install becomes the app's
    settings, in the folder the Windows app reads them from."""
    from stickler_app import paths, settings

    script = (ROOT / "win" / "installer" / "Stickler.iss").read_text(encoding="utf-8")
    assert 'Name: "checkupdates"; Description: "{cm:CheckUpdates}"; Check: NoSettingsYet' in script
    assert "{localappdata}\\Stickler\\config\\settings.json" in script
    env = {"STICKLER_PACKAGED": "windows", "LOCALAPPDATA": str(tmp_path)}
    assert settings.store_path(env) == tmp_path / "Stickler" / "config" / "settings.json"
    line = """'{"check_updates": ' + Chosen + ', "updates_asked": true}'"""
    assert line in script, "the settings line"
    for chosen in ("true", "false"):
        store = settings.store_path(env)
        store.parent.mkdir(parents=True, exist_ok=True)
        store.write_text(f'{{"check_updates": {chosen}, "updates_asked": true}}', encoding="utf-8")
        loaded = settings.load(store)
        assert (loaded.check_updates, loaded.updates_asked) == (chosen == "true", True)
    assert paths.packaged(env) == "windows"
