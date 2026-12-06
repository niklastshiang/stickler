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


# --- voices, written lengths, values, ties and rests (task 286) ---

BAR = 4 * Q
BARS = [(k * BAR, (k + 1) * BAR) for k in range(4)]  # four bars of 4/4


def _notes(*spec):
    """(start in beats, length in beats, pitch) → placed notes."""
    return [pn.Placed(int(s * Q), int((s + n) * Q), p, 80, i) for i, (s, n, p) in enumerate(spec)]


def test_a_note_held_under_moving_ones_gets_the_lower_voice():
    upper, lower = pn.voices(_notes((0, 4, 48), (0, 1, 55), (1, 1, 57), (2, 1, 59), (3, 1, 60)))
    assert [n.pitch for n in lower] == [48]
    assert [n.pitch for n in upper] == [55, 57, 59, 60]


def test_a_note_held_over_moving_ones_keeps_the_upper_voice():
    upper, lower = pn.voices(_notes((0, 4, 76), (0, 1, 60), (1, 1, 62), (2, 1, 64)))
    assert [n.pitch for n in upper] == [76]
    assert [n.pitch for n in lower] == [60, 62, 64]


def test_without_a_held_note_a_hand_has_one_voice():
    upper, lower = pn.voices(_notes((0, 1, 60), (0, 1, 64), (1, 2, 62), (3, 1, 60)))
    assert len(upper) == 4 and lower == []


def test_a_long_note_with_one_note_over_it_is_a_chord_not_a_voice():
    upper, lower = pn.voices(_notes((0, 2, 48), (1, 1, 55)))
    assert lower == []


def test_a_chord_takes_the_length_most_of_its_notes_sound():
    chords = pn.chords(_notes((0, 2, 60), (0, 2, 64), (0, 1, 67)), BARS)
    assert chords == [pn.Chord(0, 2 * Q, (60, 64, 67))]


def test_a_note_sounding_half_the_time_to_the_next_lasts_until_it():
    chords = pn.chords(_notes((0, 1, 60), (2, 1, 62)), BARS)
    assert [(c.start, c.end) for c in chords] == [(0, 2 * Q), (2 * Q, 3 * Q)]


def test_a_short_note_lasts_to_the_end_of_its_beat():
    chords = pn.chords(_notes((0, 0.25, 60), (3, 1, 62)), BARS)
    assert (chords[0].start, chords[0].end) == (0, Q)


def test_a_note_that_does_not_really_sound_into_the_next_bar_ends_at_the_bar_line():
    chords = pn.chords(_notes((3, 1.25, 60), (6, 1, 62)), BARS)
    assert chords[0].end == BAR


def test_one_voice_never_overlaps_itself():
    chords = pn.chords(_notes((0, 3, 60), (1, 1, 62)), BARS)
    assert chords[0].end == Q


def _values(spec, bars=BARS, beat=Q):
    """(start, length, pitch) chords in beats → (start, length, pitches or rest, tied) per item."""
    chords = [pn.Chord(int(s * beat), int((s + n) * beat), (p,)) for s, n, p in spec]
    return [(w.start, w.length, w.pitches, w.tied) for w in pn.written(chords, bars, beat=beat)]


def test_an_empty_bar_is_a_whole_bar_rest():
    items = pn.written([], BARS[:1])
    assert [(w.length, w.pitches, w.measure) for w in items] == [(BAR, (), True)]


def test_a_note_of_a_whole_bar_is_a_whole_note():
    assert _values([(0, 4, 60)], BARS[:1]) == [(0, BAR, (60,), False)]


def test_a_note_across_the_bar_line_is_tied():
    assert _values([(2, 4, 60)], BARS[:2]) == [
        (0, 2 * Q, (), False),
        (2 * Q, 2 * Q, (60,), True),
        (BAR, 2 * Q, (60,), False),
        (BAR + 2 * Q, 2 * Q, (), False),
    ]


def test_a_value_does_not_hide_the_middle_of_a_four_four_bar():
    # three beats from beat 2: a quarter tied to a half, not a dotted half
    assert _values([(1, 3, 60)], BARS[:1])[1:] == [
        (Q, Q, (60,), True),
        (2 * Q, 2 * Q, (60,), False),
    ]


def test_eighth_quarter_eighth_is_written_as_one_quarter():
    items = _values([(0, 0.5, 60), (0.5, 1, 62), (1.5, 0.5, 64), (2, 2, 65)], BARS[:1])
    assert (Q // 2, Q, (62,), False) in items


def test_quarter_half_quarter_is_written_as_one_half():
    items = _values([(0, 1, 60), (1, 2, 62), (3, 1, 64)], BARS[:1])
    assert (Q, 2 * Q, (62,), False) in items


def test_a_dotted_quarter_on_the_first_beat_is_one_value_and_on_the_second_is_tied():
    first = _values([(0, 1.5, 60), (1.5, 2.5, 62)], BARS[:1])
    assert first[0] == (0, Q + Q // 2, (60,), False)
    second = _values([(1, 1.5, 60), (2.5, 1.5, 62)], BARS[:1])
    assert second[1:3] == [(Q, Q, (60,), True), (2 * Q, Q // 2, (60,), False)]


def test_rests_leave_the_middle_of_a_four_four_bar_visible():
    # beats 2 and 3 empty: two quarter rests, not a half rest across the middle
    items = _values([(0, 1, 60), (3, 1, 62)], BARS[:1])
    assert items[1:3] == [(Q, Q, (), False), (2 * Q, Q, (), False)]
    # beats 3 and 4 empty: one half rest
    assert _values([(0, 2, 60)], BARS[:1])[1] == (2 * Q, 2 * Q, (), False)


def test_three_four_has_no_two_beat_rest():
    bars = [(0, 3 * Q)]
    assert _values([(0, 1, 60)], bars)[1:] == [(Q, Q, (), False), (2 * Q, Q, (), False)]


def test_a_dotted_rest_only_starts_a_beat():
    # a sixteenth, then rest to the beat: a sixteenth rest and an eighth rest
    items = _values([(0, 0.25, 60), (1, 3, 62)], BARS[:1])
    assert items[:3] == [(0, 3, (60,), False), (3, 3, (), False), (6, 6, (), False)]


def test_triplet_values_are_marked():
    chords = [pn.Chord(k * Q // 3, (k + 1) * Q // 3, (60 + k,)) for k in range(3)]
    chords.append(pn.Chord(Q, BAR, (65,)))
    items = pn.written(chords, BARS[:1])
    assert [w.triplet for w in items] == [True, True, True, False, False]


def test_six_eight_writes_whole_beats_and_splits_at_the_beat():
    beat = 18  # a dotted quarter
    bars = [(0, 2 * beat), (2 * beat, 4 * beat)]
    assert _values([(0, 2, 60)], bars[:1], beat) == [(0, 2 * beat, (60,), False)]
    # from the second eighth of the first beat to the end of the bar
    items = _values([(0, 1 / 3, 60), (1 / 3, 5 / 3, 62)], bars[:1], beat)
    assert items[1:] == [(6, 12, (62,), True), (beat, beat, (62,), False)]


def test_the_lower_voice_rests_only_in_its_own_bars():
    chords = [pn.Chord(0, 2 * Q, (48,))]
    items = pn.written(chords, BARS[:2], fill_empty=False)
    assert [(w.start, w.length, w.pitches) for w in items] == [
        (0, 2 * Q, (48,)),
        (2 * Q, 2 * Q, ()),
    ]
