"""Release numbers, `N` or `N.M` (owner, 2026-12-29): the one parser the app and the scripts use."""

import pytest

from stickler import release_number


@pytest.mark.parametrize(
    ("text", "pair"),
    [("21", (21, 0)), ("21.0", (21, 0)), ("21.1", (21, 1)), ("22.10", (22, 10)), ("0", (0, 0))],
)
def test_both_forms_are_read_and_written_back_as_they_came(text, pair):
    release = release_number.parse(text)
    assert (release.major, release.minor) == pair
    assert str(release) == text


def test_releases_compare_as_pairs():
    ordered = ["21", "21.1", "21.2", "21.10", "22.0", "22.1", "100"]
    parsed = [release_number.parse(t) for t in ordered]
    assert sorted(reversed(parsed)) == parsed
    assert release_number.parse("21.0") == release_number.parse("21")


@pytest.mark.parametrize(
    "text",
    ["", "21.1.0", "21.01", "021", "21.", ".1", "v21", " 21", "21\n", "-1", "+1", "²", "1_0"],
)
def test_anything_else_is_refused(text):
    with pytest.raises(ValueError):
        release_number.parse(text)


def test_on_the_wire_a_dotted_number_is_text_and_a_plain_one_a_number():
    assert release_number.parse("21").wire == 21
    assert release_number.parse("22.10").wire == "22.10"
    assert release_number.parse("22.0").wire == "22.0"
    for value in (21, "22.10", "22.0"):
        assert release_number.parse(str(value)).wire == value
