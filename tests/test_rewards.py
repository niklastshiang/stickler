"""Tests for the badges of `stickler listen` (SPEC.md, "Gamification")."""

import dataclasses
from datetime import datetime, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from stickler import rewards

DAY = datetime(2026, 11, 14, 20, 0)


def judged(n, start=DAY):
    return [rewards.Event(start + timedelta(minutes=k), "judged") for k in range(n)]


def test_there_are_eleven_badges_with_a_line_each():
    assert len(rewards.BADGES) == 11
    assert all(b.name and b.line for b in rewards.BADGES)


def test_events_carry_no_answer():
    # the rewards cannot depend on yes/no/unclear: an event only knows when and what happened
    assert [f.name for f in dataclasses.fields(rewards.Event)] == ["when", "kind"]


def test_milestones_count_judged_spots():
    assert set(rewards.earned(judged(9), total=100)) == {"first hit"}
    assert set(rewards.earned(judged(10), total=100)) == {"first hit", "warmed up"}
    names = set(rewards.earned(judged(100), total=100))
    assert {"quarter note", "neighbours: annoyed", "three-quarter time", "encore"} <= names


def test_encore_needs_every_spot_of_the_sample():
    assert "encore" not in rewards.earned(judged(99), total=100)
    assert "encore" in rewards.earned(judged(3), total=3)


def test_a_badge_is_earned_at_the_event_that_triggers_it():
    events = judged(12)
    assert rewards.earned(events, total=100)["warmed up"] == events[9].when


def test_night_shift_and_early_bird_go_by_the_clock():
    night = [rewards.Event(datetime(2026, 11, 15, 0, 30), "judged")]
    early = [rewards.Event(datetime(2026, 11, 15, 6, 15), "judged")]
    late_evening = [rewards.Event(datetime(2026, 11, 14, 23, 59), "judged")]
    assert "night shift" in rewards.earned(night, total=100)
    assert "early bird" in rewards.earned(early, total=100)
    assert {"night shift", "early bird"}.isdisjoint(rewards.earned(late_evening, total=100))


def test_replay_badges():
    replays = [rewards.Event(DAY + timedelta(seconds=k), "replay") for k in range(10)]
    assert set(rewards.earned(replays[:1], total=100)) == {"second opinion"}
    assert "loop pedal" not in rewards.earned(replays[:9], total=100)
    assert "loop pedal" in rewards.earned(replays, total=100)


def test_comeback_tour_needs_a_session_on_a_later_day():
    same_day = [rewards.Event(DAY, "session"), rewards.Event(DAY + timedelta(hours=2), "session")]
    assert "comeback tour" not in rewards.earned(same_day, total=100)
    next_day = [*same_day, rewards.Event(DAY + timedelta(days=1), "session")]
    assert "comeback tour" in rewards.earned(next_day, total=100)


def test_banner_names_the_badge_and_its_line():
    badge = rewards.BADGES[0]
    text = rewards.banner(badge)
    assert badge.name in text and badge.line in text and "BADGE" in text


def test_collection_shows_earned_badges_and_hides_the_others():
    text = rewards.collection({"first hit": DAY})
    assert "1 of 11" in text and "first hit" in text
    assert "encore" not in text and "???" in text


def crow(pipeline, cls, corrected, measured=0.7, low=None, high=None, unclear=0):
    return {
        "pipeline": pipeline,
        "class": cls,
        "measured": measured,
        "corrected": corrected,
        "low": corrected - 0.02 if low is None else low,
        "high": corrected + 0.02 if high is None else high,
        "unclear": unclear,
        "n_ref": 50,
        "n_est": 40,
    }


def test_showdown_compares_fast_and_quality_with_both_numbers():
    rows = [
        crow("none+adtof", "macro", 0.812, measured=0.770, unclear=7),
        crow("combo+quality", "macro", 0.818, measured=0.776, unclear=5),
        crow("none+adtof", "SD", 0.90),
        crow("combo+quality", "SD", 0.93),
        crow("none+adtof", "HH", 0.80),
        crow("combo+quality", "HH", 0.80),
    ]
    text = rewards.showdown(rows)
    assert "SHOWDOWN" in text and "Fast" in text and "Quality" in text
    assert "0.770" in text and "0.812" in text and "0.792–0.832" in text
    assert "snare" in text and "hi-hat" in text and "tie" in text
    assert "Quality" in text.splitlines()[-2] and "+0.006" in text  # the overall winner
    assert "7 of 90" in text  # unclear answers of Fast's spots


def at(hour, minute=0, day=14):
    return rewards.Event(datetime(2026, 11, day, hour, minute), "judged")


def test_every_badge_carries_the_time_of_its_triggering_event():
    judged_events = judged(3)  # total 3: "first hit" at the first, "encore" at the third spot
    got = rewards.earned(judged_events, total=3)
    assert got == {"first hit": judged_events[0].when, "encore": judged_events[2].when}

    clock = [at(4, 59, day=15), at(5, 0, day=16), at(6, 59, day=17), at(7, 0, day=18)]
    got = rewards.earned(clock, total=100)
    assert got["night shift"] == clock[0].when and got["early bird"] == clock[1].when

    replays = [rewards.Event(DAY + timedelta(seconds=k), "replay") for k in range(10)]
    got = rewards.earned(replays, total=100)
    assert got["second opinion"] == replays[0].when and got["loop pedal"] == replays[9].when

    sessions = [rewards.Event(DAY, "session"), rewards.Event(DAY + timedelta(days=2), "session")]
    assert rewards.earned(sessions, total=100) == {"comeback tour": sessions[1].when}


def test_the_night_ends_at_five_and_the_early_morning_at_seven():
    def badges(hour, minute):
        return set(rewards.earned([at(hour, minute)], total=100)) - {"first hit"}

    assert badges(4, 59) == {"night shift"}
    assert badges(5, 0) == {"early bird"}
    assert badges(6, 59) == {"early bird"}
    assert badges(7, 0) == set()


def test_milestone_badges_are_awarded_in_the_order_of_the_events_not_of_the_list():
    events = list(reversed(judged(10)))
    assert rewards.earned(events, total=100)["warmed up"] == judged(10)[9].when


def test_banner_is_a_box_around_the_title_and_the_line():
    badge = rewards.Badge("ab", "cdefgh")
    assert rewards.banner(badge) == "\n".join(
        [
            "╔══════════════════════╗",
            "║  BADGE UNLOCKED: ab  ║",
            "║  cdefgh              ║",
            "╚══════════════════════╝",
        ]
    )


@settings(max_examples=100, deadline=None)
@given(
    name=st.text(alphabet="abcdefg :", min_size=1, max_size=40),
    line=st.text(alphabet="abcdefg .", min_size=1, max_size=60),
)
def test_banner_lines_are_equally_wide_and_hold_both_texts_left_aligned(name, line):
    top, title, text, bottom = rewards.banner(rewards.Badge(name, line)).split("\n")
    assert len({len(top), len(title), len(text), len(bottom)}) == 1
    assert title.startswith("║  BADGE UNLOCKED: " + name) and text.startswith("║  " + line)
    assert title.endswith("║") and text.endswith("║")
    assert len(top) >= len(line) + 6


def test_collection_lists_every_badge_as_earned_or_a_mystery():
    got = {"first hit": DAY, "encore": DAY}
    lines = rewards.collection(got).split("\n")
    assert lines[0] == "Badges: 2 of 11"
    assert lines[1:] == [f"  ✓ {b.name}" if b.name in got else "  · ???" for b in rewards.BADGES]


def _two(fast, quality, cls="SD"):
    return [crow("none+adtof", cls, fast), crow("combo+quality", cls, quality)]


def test_showdown_exact_output():
    rows = [
        crow("none+adtof", "macro", 0.5, measured=0.4, low=0.45, high=0.55, unclear=3),
        crow("combo+quality", "macro", 0.75, measured=0.6, low=0.7, high=0.8, unclear=1),
        *_two(0.25, 0.5, "SD"),
    ]
    assert rewards.showdown(rows).split("\n") == [
        "╔══════════════════════════════╗",
        "║        THE SHOWDOWN          ║",
        "╚══════════════════════════════╝",
        "  Fast  vs  Quality",
        "",
        "            measured  corrected   95 % interval   unclear answers",
        "  Fast         0.400      0.500   0.450–0.550     3 of 90",
        "  Quality      0.600      0.750   0.700–0.800     1 of 90",
        "",
        "  Round by round (corrected F1):",
        "    snare    Quality  (0.250 vs 0.500)",
        "",
        "  And the winner is: Quality (+0.250 corrected macro-F1). Encore!",
        "  (All numbers: stickler report → results/report.html)",
    ]


def test_showdown_declares_a_tie_when_the_macro_scores_are_equal():
    rows = [crow("none+adtof", "macro", 0.5), crow("combo+quality", "macro", 0.5), *_two(0.3, 0.4)]
    text = rewards.showdown(rows).split("\n")
    assert text[-3] == "" and "tie" in text[-2] and "winner" not in "\n".join(text)
    assert text[-4].split()[:2] == ["snare", "Quality"]  # the round itself has a winner


def test_scores_closer_than_the_tie_margin_are_a_tie_and_exactly_that_far_apart_are_not(
    monkeypatch,
):
    monkeypatch.setattr(rewards, "TIE", 0.25)  # exact in binary floating point
    close = [crow("none+adtof", "macro", 1.0), crow("combo+quality", "macro", 0.875)]
    exact = [crow("none+adtof", "macro", 1.0), crow("combo+quality", "macro", 0.75)]
    assert "tie" in rewards.showdown(close).split("\n")[-2]
    assert "winner is: Fast (+0.250" in rewards.showdown(exact)


def test_the_tie_margin_is_half_a_thousandth():
    assert rewards.TIE == 0.0005
