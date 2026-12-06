"""Piano notation (SPEC.md, module `piano-notation`), one rule per test: the grid and the hands."""

from stickler import piano_notation as pn
from stickler.piano import Note

BEATS = [k * 0.5 for k in range(17)]  # 120 BPM, four bars of 4/4
Q = pn.DIVISIONS  # a quarter (one beat) in divisions


def note(onset, offset, pitch, velocity=80):
    return Note(onset, offset, pitch, velocity)


def test_a_note_is_placed_on_the_beat_grid_with_its_end():
    placed = pn.place([note(0.51, 0.98, 60)], BEATS)
    assert [(p.start, p.end, p.pitch) for p in placed] == [(Q, 2 * Q, 60)]


def test_eighths_and_sixteenths_land_on_their_slots():
    notes = [note(0.0, 0.25, 60), note(0.25, 0.375, 62), note(0.375, 0.5, 64)]
    assert [p.start for p in pn.place(notes, BEATS)] == [0, Q // 2, 3 * Q // 4]


def test_a_beat_of_triplets_is_written_in_triplets():
    notes = [note(k / 6, (k + 1) / 6, 60 + k) for k in range(3)]
    assert [p.start for p in pn.place(notes, BEATS)] == [0, Q // 3, 2 * Q // 3]


def test_a_note_just_before_a_beat_belongs_to_it():
    assert pn.place([note(0.49, 0.9, 60)], BEATS)[0].start == Q


def test_a_note_lasts_at_least_one_slot():
    assert pn.place([note(0.5, 0.505, 60)], BEATS)[0].end == Q + Q // 4


def test_a_note_outside_the_grid_is_left_out():
    assert pn.place([note(9.0, 9.5, 60)], BEATS) == []


def test_a_note_ringing_past_the_last_beat_ends_there():
    assert pn.place([note(7.5, 9.0, 60)], BEATS)[0].end == 16 * Q


def test_one_key_struck_twice_on_one_slot_is_one_note():
    placed = pn.place([note(0.0, 0.2, 60, 50), note(0.01, 0.5, 60, 90)], BEATS)
    assert [(p.start, p.end, p.velocity) for p in placed] == [(0, Q, 90)]


def test_a_note_keeps_its_index_in_the_transcription():
    placed = pn.place([note(1.0, 1.5, 64), note(0.0, 0.5, 60)], BEATS)
    assert [(p.pitch, p.index) for p in placed] == [(60, 1), (64, 0)]


def _placed(*notes):
    """(start in beats, pitch[, length in beats]) → placed notes."""
    out = []
    for i, n in enumerate(notes):
        start, pitch, length = (*n, 1) if len(n) == 2 else n
        out.append(pn.Placed(int(start * Q), int((start + length) * Q), pitch, 80, i))
    return out


def _pitches(placed):
    return sorted(p.pitch for p in placed)


def test_low_notes_go_left_and_high_notes_right():
    hands = pn.split_hands(_placed((0, 43), (0, 67), (0, 72), (1, 50), (1, 76)))
    assert _pitches(hands.left) == [43, 50] and _pitches(hands.right) == [67, 72, 76]


def test_a_hand_plays_no_more_than_it_can_reach():
    # a chord over two octaves at one moment is split, even high up
    hands = pn.split_hands(_placed((0, 60), (0, 64), (0, 79), (0, 84)))
    assert _pitches(hands.left) == [60, 64] and _pitches(hands.right) == [79, 84]


def test_a_hand_follows_where_it_plays():
    # the right hand plays low for a while: its notes near middle C stay right
    run = [(k, 55 + (k % 3)) for k in range(8)]
    hands = pn.split_hands(_placed(*[(k, 36) for k in range(8)], *run, (8, 55), (8, 34)))
    assert 55 in _pitches(hands.right) and _pitches(hands.left).count(36) == 8


def test_a_hand_is_where_most_of_its_last_notes_are():
    assert pn.place_of([], 48) == 48
    assert pn.place_of([45] * 11 + [21], 48) == 45  # one stray note does not move it
    assert pn.place_of([30] * 20 + [50] * 12, 48) == 50  # only the last twelve count


def test_a_stray_low_note_is_written_in_the_left_hand():
    bass = [(k, 45) for k in range(12)]
    hands = pn.split_hands(_placed(*bass, (12, 21, 0.25), (13, 45)))
    assert _pitches(hands.left) == [21] + [45] * 13 and hands.right == []


def test_a_gap_in_the_beats_is_filled_with_beats():
    beats = [k * 0.5 for k in range(10)] + [4.5 + 2.5 + k * 0.5 for k in range(10)]  # 5 missing
    filled = pn.fill_gaps(beats)
    assert len(filled) == len(beats) + 4
    assert max(b - a for a, b in zip(filled, filled[1:], strict=False)) == 0.5


def test_a_slower_stretch_of_beats_is_no_gap():
    # a rubato intro: beats half as long again as the song's are kept as they are
    beats = [k * 0.75 for k in range(8)] + [5.25 + k * 0.5 for k in range(20)]
    assert pn.fill_gaps(beats) == beats


def test_an_interval_between_two_counts_is_no_gap():
    beats = [k * 0.5 for k in range(10)] + [4.5 + 0.85 + k * 0.5 for k in range(10)]  # 1.7 beats
    assert pn.fill_gaps(beats) == beats


def test_too_few_beats_have_no_gaps():
    assert pn.fill_gaps([0.0, 0.5, 3.0]) == [0.0, 0.5, 3.0]
