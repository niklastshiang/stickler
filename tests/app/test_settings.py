"""The app's settings (appearance), kept in the XDG config folder."""

import json

import pytest

from stickler_app import settings


def test_appearance_follows_the_system_until_the_user_chooses(tmp_path):
    store = tmp_path / "settings.json"
    assert settings.load(store).appearance == "system"
    settings.save(store, settings.Settings(appearance="dark"))
    assert settings.load(store).appearance == "dark"


def test_a_damaged_or_unknown_setting_falls_back_to_the_default(tmp_path):
    store = tmp_path / "settings.json"
    for text in ("{", '"dark"', '{"appearance": "purple"}', '{"appearance": 3}'):
        store.write_text(text, encoding="utf-8")
        assert settings.load(store) == settings.Settings()


def test_settings_live_in_the_xdg_config_folder(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path)}
    assert settings.store_path(env) == tmp_path / "stickler" / "settings.json"
    assert settings.store_path({"HOME": str(tmp_path)}) == (
        tmp_path / ".config" / "stickler" / "settings.json"
    )


def test_only_the_three_appearances_exist():
    assert settings.APPEARANCES == ("system", "light", "dark")


def test_the_note_size_is_remembered_next_to_the_appearance(tmp_path):
    store = tmp_path / "settings.json"
    assert settings.load(store).zoom == 1.0
    settings.update(store, zoom=1.25)
    settings.update(store, appearance="dark")
    assert settings.load(store) == settings.Settings(appearance="dark", zoom=1.25)


def test_a_note_size_out_of_range_falls_back_to_the_window_width(tmp_path):
    store = tmp_path / "settings.json"
    for text in ('{"zoom": 40}', '{"zoom": "big"}', '{"appearance": "light", "zoom": -1}'):
        store.write_text(text, encoding="utf-8")
        assert settings.load(store).zoom == 1.0
    store.write_text('{"appearance": "light", "zoom": -1}', encoding="utf-8")
    assert settings.load(store).appearance == "light"  # one bad value spoils only itself


def test_the_two_volumes_are_remembered_and_bad_ones_fall_back(tmp_path):
    store = tmp_path / "settings.json"
    assert (settings.load(store).song_volume, settings.load(store).hits_volume) == (0.7, 1.0)
    settings.update(store, song_volume=0.6, hits_volume=0.3)
    assert (settings.load(store).song_volume, settings.load(store).hits_volume) == (0.6, 0.3)
    store.write_text('{"song_volume": 7, "hits_volume": "loud"}', encoding="utf-8")
    assert (settings.load(store).song_volume, settings.load(store).hits_volume) == (0.7, 1.0)


def test_the_check_for_updates_is_off_until_the_user_turns_it_on(tmp_path):
    store = tmp_path / "settings.json"
    assert settings.load(store).check_updates is False
    assert settings.load(store).update_shown == "0"
    settings.update(store, check_updates=True, update_shown=12)
    assert settings.load(store).check_updates is True
    assert settings.load(store).update_shown == "12"
    for bad in ('{"check_updates": "yes", "update_shown": -1}', '{"update_shown": true}'):
        store.write_text(bad, encoding="utf-8")
        assert (settings.load(store).check_updates, settings.load(store).update_shown) == (
            False,
            "0",
        )


def test_release_numbers_are_stored_as_text_and_release_21s_file_is_still_read(tmp_path):
    store = tmp_path / "settings.json"
    # as release 21 wrote it: plain integers
    store.write_text('{"update_shown": 21, "news_seen": 20}', encoding="utf-8")
    old = settings.load(store)
    assert (old.update_shown, old.news_seen) == ("21", "20")
    settings.update(store, news_seen=21)  # any write turns both into text
    written = json.loads(store.read_text(encoding="utf-8"))
    assert (written["update_shown"], written["news_seen"]) == ("21", "21")
    settings.update(store, update_shown="22.10", news_seen="22.0")
    new = settings.load(store)
    assert (new.update_shown, new.news_seen) == ("22.10", "22.0")


@pytest.mark.parametrize("bad", ['"x"', '"21.1.0"', '"021"', "21.1", "-1", "true", "null"])
def test_an_unreadable_release_number_counts_as_none(tmp_path, bad):
    store = tmp_path / "settings.json"
    store.write_text(f'{{"update_shown": {bad}, "news_seen": {bad}}}', encoding="utf-8")
    assert (settings.load(store).update_shown, settings.load(store).news_seen) == ("0", "0")


def test_whether_the_check_for_updates_was_offered_is_remembered(tmp_path):
    store = tmp_path / "settings.json"
    assert settings.load(store).updates_asked is False
    settings.update(store, updates_asked=True)
    assert settings.load(store).updates_asked is True
    store.write_text('{"updates_asked": 1}', encoding="utf-8")
    assert settings.load(store).updates_asked is False


def test_the_notation_style_is_compact_until_the_reader_chooses_goulds(tmp_path):
    store = tmp_path / "settings.json"
    assert settings.load(store).notation_style == "compact"
    settings.update(store, notation_style="gould")
    assert settings.load(store).notation_style == "gould"
    store.write_text('{"notation_style": "other", "zoom": 1.5}', encoding="utf-8")
    assert settings.load(store) == settings.Settings(zoom=1.5)


def test_uncertain_notes_are_on_until_the_reader_turns_them_off(tmp_path):
    store = tmp_path / "settings.json"
    assert settings.load(store).uncertain_notes is True  # no file, no choice yet
    settings.update(store, uncertain_notes=False)
    assert settings.load(store).uncertain_notes is False
    settings.update(store, uncertain_notes=True)
    assert settings.load(store).uncertain_notes is True
    for bad in ('{"uncertain_notes": 0}', '{"uncertain_notes": "no"}', '{"uncertain_notes": null}'):
        store.write_text(bad, encoding="utf-8")
        assert settings.load(store).uncertain_notes is True


def test_try_update_saves_and_says_false_where_the_file_cannot_be_written(tmp_path):
    store = tmp_path / "settings.json"
    assert settings.try_update(store, zoom=1.5) is True
    assert settings.load(store).zoom == 1.5
    blocked = tmp_path / "file"
    blocked.write_text("not a folder")
    assert settings.try_update(blocked / "settings.json", zoom=1.5) is False


def test_the_corrections_pane_is_closed_until_the_reader_opens_it(tmp_path):
    store = tmp_path / "settings.json"
    assert settings.load(store).corrections_shown is False
    settings.update(store, corrections_shown=True)
    assert settings.load(store).corrections_shown is True
    store.write_text('{"corrections_shown": 1}', encoding="utf-8")
    assert settings.load(store).corrections_shown is False
