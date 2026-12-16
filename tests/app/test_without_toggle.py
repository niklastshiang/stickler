"""What the GTK app's switch "Without Drums" and the export entry decide (SPEC.md "Play without
your instrument, and uncertain notes", decisions 8-13), without GTK."""

from pathlib import Path

import pytest

from stickler_app import controller, exports, without
from stickler_app.controller import TrackCost

SONG = Path("/music/eye.flac")


def test_the_switch_names_the_instrument_that_is_shown():
    assert without.label("drums") == "Without Drums"
    assert without.label("piano") == "Without Piano"
    assert without.hint("drums") == "Play the song without its drums"
    assert without.hint("piano") == "Play the song without its piano"


def test_the_switch_is_greyed_out_while_only_the_hits_are_heard():
    assert without.sensitive("both", allowed=True)
    assert without.sensitive("song", allowed=True)
    assert not without.sensitive("hits", allowed=True)
    assert not without.sensitive("song", allowed=False)  # the piano is being written


def test_nothing_is_asked_when_the_song_without_it_is_at_hand():
    assert without.question("drums", TrackCost(0, "", False)) is None


def test_the_drums_ask_with_the_cost_text_and_name_the_separation():
    asked = without.question("drums", TrackCost(8, "It takes 8 minutes.", True))
    assert asked == without.Question(
        "Play Without the Drums?", "It takes 8 minutes.", "Separate the Drums"
    )


def test_the_piano_asks_when_its_separated_piano_is_gone():
    asked = without.question("piano", TrackCost(3, "Three minutes.", False))
    assert asked.heading == "Play Without the Piano?"
    assert asked.accept == "Separate the Piano"
    assert asked.body == "Three minutes."


def test_the_export_entry_follows_the_instrument():
    assert without.export_entry("drums") == ("Song without Drums…", "As FLAC or WAV")
    assert without.export_entry("piano") == ("Song without Piano…", "As FLAC or WAV")


def test_the_export_asks_what_the_track_asks():
    assert without.words("drums", "track") == ("Save the Drum Track?", "Choose Where to Save…")
    assert without.words("piano", "track") == ("Save the Piano Track?", "Choose Where to Save…")


def test_the_saved_song_is_named_after_the_file_and_what_is_left_out():
    assert exports.song_without_name(SONG, "drums") == "eye (without drums).flac"
    assert exports.song_without_name(SONG, "piano") == "eye (without piano).flac"


@pytest.mark.parametrize(
    ("was", "now", "stays"),
    [
        ((SONG, "drums"), (SONG, "drums"), True),
        ((SONG, "drums"), (SONG, "piano"), False),  # decision 9: the other instrument
        ((SONG, "drums"), (Path("/music/other.flac"), "drums"), False),  # another song
        ((SONG, "drums"), (None, "drums"), False),  # closed
    ],
)
def test_the_switch_is_off_again_for_another_song_or_the_other_instrument(was, now, stays):
    assert without.stays_on(was, now) is stays


def test_the_file_is_played_only_while_its_song_and_instrument_are_still_shown_and_wanted():
    ready = controller.WithoutReady(SONG, "drums", Path("/cache/without.wav"))
    assert without.arrived(ready, wanted=(SONG, "drums"))
    assert not without.arrived(ready, wanted=None)  # turned off while it was made
    assert not without.arrived(ready, wanted=(SONG, "piano"))
    assert not without.arrived(ready, wanted=(Path("/music/other.flac"), "drums"))


@pytest.mark.parametrize(
    ("instrument", "purpose", "title"),
    [
        ("drums", "track", "Saving the Drum Track"),
        ("piano", "track", "Saving the Piano Track"),
        ("drums", "without", "Saving the Song without Drums"),
        ("piano", "without", "Saving the Song without Piano"),
        ("drums", "play", "Preparing the Song without Drums"),
        ("piano", "play", "Preparing the Song without Piano"),
    ],
)
def test_the_steps_page_names_what_is_made(instrument, purpose, title):
    assert without.steps_title(instrument, purpose) == title
