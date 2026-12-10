"""Tests for quantization and MusicXML drum notation."""

import re

import music21
import pytest

from stickler import notation

KICK, SNARE, HAT, CRASH, RIDE, FLOOR = 36, 38, 42, 49, 51, 43
BEATS = [k * 0.5 for k in range(17)]  # 120 BPM, 4 bars of 4/4 plus closing beat
DOWNBEATS = BEATS[:-1:4]


def groove(bars=4, jitter=0.0):
    notes = []
    for bar in range(bars):
        t0 = bar * 2.0
        for k in range(8):
            notes.append((t0 + k * 0.25 + (jitter if k % 2 else -jitter), HAT, 90))
        notes += [(t0, KICK, 100), (t0 + 1.0, KICK, 100), (t0 + 0.5, SNARE, 100)]
        notes.append((t0 + 1.5, SNARE, 100))
    return notes


def parse(xml: str):
    return music21.converter.parse(xml, format="musicxml")


def test_quantize_snaps_jittered_hits_to_sixteenths():
    q = notation.quantize(groove(jitter=0.015), BEATS)
    hats = sorted((n.beat, n.position) for n in q if n.pitch == HAT)
    assert hats[:4] == [(0, (0, 4)), (0, (2, 4)), (1, (0, 4)), (1, (2, 4))]


def test_quantize_detects_triplets():
    notes = [(0.0, SNARE, 100), (0.5 / 3, SNARE, 100), (1.0 / 3, SNARE, 100)]
    q = notation.quantize(notes, BEATS)
    assert [n.position for n in q] == [(0, 3), (1, 3), (2, 3)]


def test_hits_without_a_beat_grid_are_dropped_not_a_crash():
    """A 30 s sine tone in Stickler 12: Beat This! found no beat, ADTOF one hit, and the
    analysis failed with "index 0 is out of bounds" (an empty grid has n_beats = -1)."""
    assert notation.quantize([(5.0, SNARE, 100)], []) == []
    assert notation.quantize([(5.0, SNARE, 100)], [1.0]) == []  # one beat is no grid either
    sheet = notation.engrave([(5.0, SNARE, 100)], [], [], simplify_bars=True, repeats=True)
    assert sheet.bars == []
    assert "<score-partwise" in sheet.musicxml


def test_hit_just_before_the_beat_belongs_to_it():
    q = notation.quantize([(0.49, SNARE, 100)], BEATS)
    assert [(n.beat, n.position) for n in q] == [(1, (0, 4))]


def test_duplicates_are_merged():
    q = notation.quantize([(0.0, KICK, 100), (0.01, KICK, 80)], BEATS)
    assert len(q) == 1 and q[0].velocity == 100


def test_hits_outside_the_beat_grid_are_dropped():
    q = notation.quantize([(-1.0, KICK, 100), (99.0, KICK, 100), (0.0, KICK, 100)], BEATS)
    assert len(q) == 1


@pytest.mark.parametrize(("per_bar", "expected"), [(4, (4, 4)), (3, (3, 4))])
def test_time_signature_from_downbeats(per_bar, expected):
    assert notation.time_signature(BEATS, BEATS[::per_bar]) == expected


def test_musicxml_is_valid_percussion_score():
    xml = notation.to_musicxml(groove(), BEATS, DOWNBEATS, title="Groove")
    score = parse(xml)
    part = score.parts[0]
    measures = part.getElementsByClass("Measure")
    assert len(measures) == 4
    assert part.recurse().getElementsByClass("TimeSignature")[0].ratioString == "4/4"
    assert isinstance(part.recurse().getElementsByClass("Clef")[0], music21.clef.PercussionClef)
    assert score.metadata.title == "Groove"


def test_every_hit_appears_once_and_measures_are_full():
    xml = notation.to_musicxml(groove(), BEATS, DOWNBEATS)
    part = parse(xml).parts[0]
    hits = sum(len(n.notes) if hasattr(n, "notes") else 1 for n in part.recurse().notes)
    assert hits == len(groove())
    for m in part.getElementsByClass("Measure"):
        for voice in m.voices or [m]:
            assert voice.duration.quarterLength == pytest.approx(4.0)


def test_cymbals_use_x_noteheads_and_kick_stems_down():
    xml = notation.to_musicxml(groove(), BEATS, DOWNBEATS)
    assert "<notehead>x</notehead>" in xml
    kick = notation.STAFF[KICK]
    assert kick.voice == 2 and kick.step == "F" and kick.octave == 4


def test_triplets_are_written_as_tuplets():
    notes = [(0.0, SNARE, 100), (0.5 / 3, SNARE, 100), (1.0 / 3, SNARE, 100)]
    xml = notation.to_musicxml(notes, BEATS, DOWNBEATS)
    assert "<actual-notes>3</actual-notes>" in xml
    part = parse(xml).parts[0]
    first = [n for n in part.recurse().notes][:3]
    assert all(n.duration.quarterLength == pytest.approx(1 / 3) for n in first)


def test_ghost_notes_are_parenthesized_and_quiet_hits_dropped():
    notes = [(0.0, SNARE, 100), (0.25, SNARE, 30), (0.5, SNARE, 5)]
    q = notation.quantize(notes, BEATS, min_velocity=10)
    assert len(q) == 2
    xml = notation.to_musicxml(notes, BEATS, DOWNBEATS, min_velocity=10, ghost_velocity=40)
    assert 'parentheses="yes"' in xml


def test_pickup_beats_before_first_downbeat_form_an_anacrusis():
    beats = [k * 0.5 for k in range(19)]
    downbeats = beats[2:-1:4]  # two pickup beats
    notes = [(0.0, SNARE, 100), (1.0, KICK, 100)]
    part = parse(notation.to_musicxml(notes, beats, downbeats)).parts[0]
    first = part.getElementsByClass("Measure")[0]
    assert first.duration.quarterLength == pytest.approx(2.0)


def test_tempo_from_beats():
    xml = notation.to_musicxml(groove(), BEATS, DOWNBEATS)
    assert 'tempo="120"' in xml


def test_unknown_pitch_falls_back_to_a_neutral_position():
    xml = notation.to_musicxml([(0.0, 81, 100)], BEATS, DOWNBEATS)
    assert len(parse(xml).parts[0].recurse().notes) == 1


def test_hit_a_hair_before_the_first_beat_snaps_to_it():
    q = notation.quantize([(-0.02, KICK, 100), (-0.2, SNARE, 100)], BEATS)
    assert [(n.beat, n.position, n.pitch) for n in q] == [(0, (0, 4), KICK)]


def test_tempo_uses_the_average_beat_not_the_20ms_grid():
    """Beat This! rounds to 20 ms: at 140 BPM most gaps read 0.42 s (143 BPM) or 0.44 s."""
    import numpy as np

    true = np.arange(200) * 60 / 140
    beats = list(np.round(true / 0.02) * 0.02)
    xml = notation.to_musicxml([(0.0, KICK, 100)], beats, beats[::4])
    assert 'tempo="140"' in xml


def test_artist_is_written_as_composer():
    xml = notation.to_musicxml(groove(), BEATS, DOWNBEATS, title="RATATATA", artist="A & B")
    assert '<creator type="composer">A &amp; B</creator>' in xml
    assert parse(xml).metadata.composer == "A & B"


def test_title_and_artist_are_credits_for_the_printed_page():
    """Verovio engraves credits, not the composer of the metadata (owner: the PDF lacked the
    band, 2026-11-15); notation programs read them too."""
    xml = notation.to_musicxml(groove(), BEATS, DOWNBEATS, title="RATATATA", artist="A & B")
    assert "<credit-type>title</credit-type>" in xml and ">RATATATA</credit-words>" in xml
    assert "<credit-type>composer</credit-type>" in xml and ">A &amp; B</credit-words>" in xml
    assert xml.index("<identification>") < xml.index("<credit ") < xml.index("<part-list>")


def test_no_artist_no_creator():
    xml = notation.to_musicxml(groove(), BEATS, DOWNBEATS)
    assert "<creator" not in xml and "<credit-type>composer" not in xml


def _measures(xml: str) -> list[str]:
    return xml.split("<measure ")[1:]


def test_empty_bars_become_one_multi_measure_rest():
    notes = [n for n in groove(4) if not 2.0 <= n[0] < 6.0]  # bars 2 and 3 empty
    xml = notation.to_musicxml(notes, BEATS, DOWNBEATS)
    second, third = _measures(xml)[1:3]
    for m in (second, third):
        assert m.count("<note>") == 1 and '<rest measure="yes"/>' in m
    assert "<multiple-rest>2</multiple-rest>" in second and "multiple-rest" not in third
    for m in parse(xml).parts[0].getElementsByClass("Measure"):
        for voice in m.voices or [m]:
            assert voice.duration.quarterLength == pytest.approx(4.0)


def test_a_song_that_starts_with_empty_bars_keeps_its_first_bar_out_of_the_rest():
    """The tempo mark stands over bar 1 and a multi-measure rest's count over its middle: in one
    bar they ran into each other ("= 9722" for Majesty's 22 bars, owner 2026-11-19)."""
    beats = [k * 0.5 for k in range(21)]  # five bars
    notes = [n for n in groove(5) if n[0] >= 6.0]  # bars 1 to 3 empty
    e = notation.engrave(notes, beats, beats[:-1:4])
    first, second, third = _measures(e.musicxml)[:3]
    assert "<metronome>" in first and "multiple-rest" not in first
    assert '<rest measure="yes"/>' in first
    assert "<multiple-rest>2</multiple-rest>" in second and "multiple-rest" not in third
    assert [b.written for b in e.bars] == [1, 2, 2, 4, 5]
    assert _rises_without_gaps(e.bars)


def test_two_empty_bars_at_the_start_are_two_whole_bar_rests():
    notes = [n for n in groove(4) if n[0] >= 4.0]  # bars 1 and 2 empty
    xml = notation.to_musicxml(notes, BEATS, DOWNBEATS)
    assert "multiple-rest" not in xml
    for m in _measures(xml)[:2]:
        assert m.count("<note>") == 1 and '<rest measure="yes"/>' in m


def test_a_single_empty_bar_is_a_whole_bar_rest_without_multi_rest():
    notes = [n for n in groove(4) if not 2.0 <= n[0] < 4.0]  # only bar 2 empty
    second = _measures(notation.to_musicxml(notes, BEATS, DOWNBEATS))[1]
    assert second.count("<note>") == 1 and "multiple-rest" not in second


def test_empty_half_of_a_bar_is_one_half_rest():
    xml = notation.to_musicxml([(0.0, SNARE, 100)], BEATS[:5], DOWNBEATS[:1])
    (bar,) = _measures(xml)
    assert bar.count("<rest") == 2  # beat 2: quarter rest, beats 3-4: half rest
    assert "<type>half</type>" in bar and "<voice>2</voice>" not in bar


BEATS8 = [k * 0.5 for k in range(33)]  # 8 bars of 4/4 plus closing beat
DOWNBEATS8 = BEATS8[:-1:4]


def _bar_keys(q, bars):
    return [
        frozenset(
            (n.beat - bar[0], n.position[0] * 12 // n.position[1], n.pitch)
            for n in q
            if bar[0] <= n.beat <= bar[-1]
        )
        for bar in bars
    ]


def test_similar_bars_get_their_majority_pattern_and_fills_stay():
    notes = groove(8)
    notes.remove((2 * 2.0 + 0.25, HAT, 90))  # bar 3 misses a hi-hat (beat 1 "and")
    notes.append((4 * 2.0 + 0.75, FLOOR, 80))  # bar 5 has an extra floor tom
    notes = [n for n in notes if not 14.0 <= n[0] < 16.0]  # bar 8: a fill instead
    notes += [(14.0 + k * 0.25, FLOOR, 100) for k in range(8)]
    q = notation.quantize(notes, BEATS8)
    layout = notation.bar_layout(BEATS8, DOWNBEATS8)
    simple = notation.simplify(q, layout.bars)
    keys = _bar_keys(simple, layout.bars)
    assert len(set(keys[:7])) == 1  # bars 1-7: one groove
    assert keys[7] == _bar_keys(q, layout.bars)[7]  # the fill is untouched
    assert keys[0] == _bar_keys(q, layout.bars)[0]  # the majority is the plain groove


def test_small_groups_are_left_alone():
    notes = groove(2) + [(4.0 + k * 0.5, FLOOR, 100) for k in range(4)]
    beats, downbeats = BEATS8[:13], DOWNBEATS8[:3]
    q = notation.quantize(notes, beats)
    layout = notation.bar_layout(beats, downbeats)
    assert notation.simplify(q, layout.bars) == q  # only two similar bars


def test_repeated_bars_are_written_once_with_repeat_signs():
    xml = notation.to_musicxml(groove(4), BEATS, DOWNBEATS, repeats=True)
    (bar,) = _measures(xml)
    assert '<repeat direction="forward"/>' in bar
    assert '<repeat direction="backward" times="4"/>' in bar and "4×" in bar
    for m in parse(xml).parts[0].getElementsByClass("Measure"):
        for voice in m.voices or [m]:
            assert voice.duration.quarterLength == pytest.approx(4.0)


def test_a_repeated_two_bar_phrase_is_written_once():
    a, b = groove(1), [(0.0 + k * 0.5, FLOOR, 100) for k in range(4)]
    notes = [
        (t + 4.0 * k, p, v) for k in range(3) for t, p, v in a + [(t + 2.0, p, v) for t, p, v in b]
    ]
    beats = [k * 0.5 for k in range(25)]
    xml = notation.to_musicxml(notes, beats, beats[:-1:4], repeats=True)
    first, second = _measures(xml)
    assert '<repeat direction="forward"/>' in first and 'times="3"' in second


def test_without_repeats_every_bar_is_written_out():
    assert len(_measures(notation.to_musicxml(groove(4), BEATS, DOWNBEATS))) == 4


def _triplet_beat(t0):
    return [(t0 + k * 0.5 / 3, SNARE, 100) for k in range(3)]


def test_simplified_triplet_beats_stay_triplets():
    notes = [n for n in groove(4) if not (n[0] % 2.0 >= 1.5)]  # beat 4 of every bar: empty
    for bar in range(4):
        notes += _triplet_beat(bar * 2.0 + 1.5)
    q = notation.quantize(notes, BEATS)
    layout = notation.bar_layout(BEATS, DOWNBEATS)
    simple = notation.simplify(q, layout.bars)
    assert sorted(simple) == sorted(q)  # identical bars: nothing changes
    xml = notation.to_musicxml(notes, BEATS, DOWNBEATS, simplify_bars=True)
    for m in parse(xml).parts[0].getElementsByClass("Measure"):
        for voice in m.voices or [m]:
            assert voice.duration.quarterLength == pytest.approx(4.0)


def test_a_beat_mixing_sixteenths_and_triplets_keeps_each_bars_own_hits():
    notes = [n for n in groove(4) if not (n[0] % 2.0 >= 1.5)]
    for bar in range(4):  # beat 4: triplets in bars 1-2, sixteenths in bars 3-4
        t0 = bar * 2.0 + 1.5
        notes += (
            _triplet_beat(t0)
            if bar < 2
            else [(t0, SNARE, 100), (t0 + 0.125, SNARE, 100), (t0 + 0.375, SNARE, 100)]
        )
    xml = notation.to_musicxml(notes, BEATS, DOWNBEATS, simplify_bars=True)
    for m in parse(xml).parts[0].getElementsByClass("Measure"):
        for voice in m.voices or [m]:
            assert voice.duration.quarterLength == pytest.approx(4.0)


def test_simplify_never_adds_hits_beyond_the_last_beat():
    notes = [n for n in groove(4) if n[0] < 7.0]  # the last bar has only 2 tracked beats
    beats = BEATS[:15]
    q = notation.quantize(notes, beats)
    layout = notation.bar_layout(beats, DOWNBEATS)
    assert max(layout.bars[-1]) >= len(beats) - 1  # the last bar reaches past the beats
    simple = notation.simplify(q, layout.bars, n_beats=len(beats) - 1)
    assert max(n.beat for n in simple) < len(beats) - 1


def _beams(xml: str) -> list[str]:
    return [m.split("<")[0] for m in xml.split('<beam number="1">')[1:]]


def test_four_plain_eighths_filling_half_a_bar_share_a_beam():
    xml = notation.to_musicxml(groove(bars=1), BEATS[:5], DOWNBEATS[:1])
    # the hi-hat eighths; kick and snare are quarters
    assert _beams(xml) == ["begin", "continue", "continue", "end"] * 2
    assert xml.count("<beam") == 8  # a chord carries its beam once, on its first note


def test_eighths_are_beamed_per_beat_next_to_other_rhythms_and_across_the_bar_middle():
    eighths = [(k * 0.25, HAT, 90) for k in range(2, 6)]  # beats 2 and 3 of the bar
    assert _beams(notation.to_musicxml(eighths, BEATS, DOWNBEATS)) == ["begin", "end"] * 2
    mixed = [(0.0, HAT, 90), (0.25, HAT, 90), (0.5, HAT, 90), (0.75, HAT, 90), (0.875, HAT, 90)]
    assert _beams(notation.to_musicxml(mixed, BEATS, DOWNBEATS)) == [
        *["begin", "end"],
        *["begin", "continue", "end"],
    ]


def test_three_eighths_after_an_eighth_rest_share_a_beam():
    notes = [(0.25, HAT, 90), (0.5, HAT, 90), (0.75, HAT, 90)]
    assert _beams(notation.to_musicxml(notes, BEATS, DOWNBEATS)) == ["begin", "continue", "end"]
    notes = [(0.0, HAT, 90), (0.25, HAT, 90), (0.75, HAT, 90)]  # the rest comes second: no join
    assert _beams(notation.to_musicxml(notes, BEATS, DOWNBEATS)) == ["begin", "end"]


def test_three_four_time_beams_per_beat():
    beats = [k * 0.5 for k in range(7)]  # two bars of 3/4
    eighths = [(k * 0.25, HAT, 90) for k in range(6)]
    xml = notation.to_musicxml(eighths, beats, beats[:-1:3])
    assert _beams(xml) == ["begin", "end"] * 3


def test_four_sixteenths_are_one_beam_group():
    notes = [(k * 0.125, SNARE, 100) for k in range(4)]
    xml = notation.to_musicxml(notes, BEATS, DOWNBEATS)
    assert _beams(xml) == ["begin", "continue", "continue", "end"]
    assert xml.index("</notehead>") < xml.index("<beam") < xml.index("</note>")


def test_a_rest_breaks_the_beam_and_a_single_note_keeps_its_flag():
    notes = [(0.0, SNARE, 100), (0.25, SNARE, 100), (0.375, SNARE, 100)]  # 8th, 16th, 16th
    assert _beams(notation.to_musicxml(notes, BEATS, DOWNBEATS)) == ["begin", "continue", "end"]
    notes = [(0.125, SNARE, 100), (0.375, SNARE, 100)]  # rest, 8th note, 16th: all one group
    assert _beams(notation.to_musicxml(notes, BEATS, DOWNBEATS)) == ["begin", "end"]
    notes = [(0.25, SNARE, 100)]  # an eighth rest, then one eighth
    assert _beams(notation.to_musicxml(notes, BEATS, DOWNBEATS)) == []


def test_triplet_eighths_are_beamed_and_beams_come_before_the_tuplet():
    notes = [(0.0, SNARE, 100), (0.5 / 3, SNARE, 100), (1.0 / 3, SNARE, 100)]
    xml = notation.to_musicxml(notes, BEATS, DOWNBEATS)
    assert _beams(xml) == ["begin", "continue", "end"]
    assert xml.index("<beam") < xml.index("<notations>")
    assert len(parse(xml).parts[0].recurse().notes) == 3  # still valid for music21


def test_quarter_notes_have_no_beams():
    notes = [(k * 0.5, KICK, 100) for k in range(4)]
    assert _beams(notation.to_musicxml(notes, BEATS, DOWNBEATS)) == []


def _bar_map(engraving):
    return [(b.start, b.end, b.written) for b in engraving.bars]


def _rises_without_gaps(bars) -> bool:
    return all(a.end == b.start for a, b in zip(bars, bars[1:], strict=False)) and all(
        b.start < b.end for b in bars
    )


def test_bar_map_without_repeats_numbers_every_bar():
    e = notation.engrave(groove(4), BEATS, DOWNBEATS)
    assert e.musicxml == notation.to_musicxml(groove(4), BEATS, DOWNBEATS)
    assert _bar_map(e) == [(0.0, 2.0, 1), (2.0, 4.0, 2), (4.0, 6.0, 3), (6.0, 8.0, 4)]


def test_bar_map_sends_repeated_bars_to_the_written_bar():
    e = notation.engrave(groove(4), BEATS, DOWNBEATS, repeats=True)
    assert [b.written for b in e.bars] == [1, 1, 1, 1]
    assert _rises_without_gaps(e.bars) and e.bars[-1].end == 8.0


def test_bar_map_of_a_repeated_phrase_alternates_its_bars():
    a, b = groove(1), [(0.0 + k * 0.5, FLOOR, 100) for k in range(4)]
    notes = [
        (t + 4.0 * k, p, v) for k in range(3) for t, p, v in a + [(t + 2.0, p, v) for t, p, v in b]
    ]
    beats = [k * 0.5 for k in range(25)]
    e = notation.engrave(notes, beats, beats[:-1:4], repeats=True)
    assert [b.written for b in e.bars] == [1, 2, 1, 2, 1, 2]
    assert _rises_without_gaps(e.bars)


def test_bar_map_gives_the_pickup_bar_number_zero():
    beats = [k * 0.5 for k in range(19)]
    notes = [(0.0, SNARE, 100)] + [(t, KICK, 100) for t in (1.0, 3.0, 5.0, 7.0)]
    e = notation.engrave(notes, beats, beats[2:-1:4])
    assert _bar_map(e) == [
        (0.0, 1.0, 0),
        (1.0, 3.0, 1),
        (3.0, 5.0, 2),
        (5.0, 7.0, 3),
        (7.0, 9.0, 4),
    ]


def test_bar_map_sends_a_multi_bar_rest_to_its_first_bar():
    beats = [k * 0.5 for k in range(25)]  # six bars
    notes = [n for n in groove(6) if not 2.0 <= n[0] < 6.0]  # bars 2 and 3: one rest
    e = notation.engrave(notes, beats, beats[:-1:4])
    assert [b.written for b in e.bars] == [1, 2, 2, 4, 5, 6]
    assert _rises_without_gaps(e.bars)


def test_bar_map_extends_a_last_bar_that_runs_past_the_last_beat():
    beats = [k * 0.5 for k in range(19)]  # 18 beats: the fifth bar has only two
    e = notation.engrave([(0.0, KICK, 100)], beats, beats[:-1:4])
    assert e.bars[-1].start == 8.0 and e.bars[-1].end == 10.0


def test_bar_map_expanded_along_the_written_bars_gives_back_every_song_bar():
    """The written bar of each song bar holds that song bar's notes."""
    a, b = groove(1), [(0.0 + k * 0.5, FLOOR, 100) for k in range(4)]
    notes = [(t + 2.0, p, v) for t, p, v in b] + [
        (t + 4.0 * k + 4.0, p, v)
        for k in range(2)
        for t, p, v in a + [(t + 2.0, p, v) for t, p, v in b]
    ]
    beats = [k * 0.5 for k in range(25)]
    plain = _measures(notation.to_musicxml(notes, beats, beats[:-1:4]))
    folded = notation.engrave(notes, beats, beats[:-1:4], repeats=True)
    written = {int(m.split('"')[1]): m for m in _measures(folded.musicxml)}

    def pitches(measure: str) -> list[str]:
        return [n.split("</")[0] for n in measure.split("<display-step>")[1:]]

    assert len(folded.bars) == len(plain) == 6
    for song_bar, bar in zip(plain, folded.bars, strict=True):
        assert pitches(written[bar.written]) == pitches(song_bar)


def test_half_then_double_tempo_is_the_original_grid():
    beats, downbeats = notation.corrected_grid(BEATS, DOWNBEATS, tempo="half")
    assert beats == BEATS[::2] and downbeats == DOWNBEATS
    beats, downbeats = notation.corrected_grid(beats, downbeats, tempo="double")
    assert beats == pytest.approx(BEATS) and downbeats == DOWNBEATS


def test_double_then_half_tempo_is_the_original_grid():
    doubled = notation.corrected_grid(BEATS, DOWNBEATS, tempo="double")
    assert len(doubled[0]) == 2 * len(BEATS) - 1
    assert notation.corrected_grid(*doubled, tempo="half") == (BEATS, DOWNBEATS)


def test_half_tempo_keeps_a_downbeat_on_an_odd_beat_and_loses_no_beat_at_the_start():
    downbeats = BEATS[1:-1:4]
    beats, _ = notation.corrected_grid(BEATS, downbeats, tempo="half")
    assert beats[0] == -0.5 and beats[1:] == BEATS[1::2]  # one beat added before the song
    layout = notation.bar_layout(beats, downbeats)
    assert layout.num == 2 and layout.pickup == 1


def test_meter_override_sets_the_beats_per_bar():
    beats, downbeats = notation.corrected_grid(BEATS, DOWNBEATS, beats_per_bar=3)
    assert beats == BEATS and downbeats == BEATS[0::3]
    layout = notation.bar_layout(beats, downbeats)
    assert (layout.num, layout.pickup) == (3, 0)


def test_first_downbeat_override_sets_the_pickup():
    _, downbeats = notation.corrected_grid(BEATS, DOWNBEATS, first_downbeat=2)
    assert downbeats == BEATS[1::4]
    layout = notation.bar_layout(BEATS, downbeats)
    assert (layout.num, layout.pickup) == (4, 1)


def test_corrections_combine_tempo_meter_and_downbeat():
    beats, downbeats = notation.corrected_grid(
        BEATS, DOWNBEATS, tempo="double", beats_per_bar=6, first_downbeat=3
    )
    assert downbeats == beats[2::6]
    layout = notation.bar_layout(beats, downbeats)
    assert (layout.num, layout.pickup) == (6, 2)


def test_no_correction_keeps_the_grid():
    assert notation.corrected_grid(BEATS, DOWNBEATS) == (BEATS, DOWNBEATS)


@pytest.mark.parametrize(
    "kw",
    [{"tempo": "triple"}, {"beats_per_bar": 0}, {"first_downbeat": 0}, {"first_downbeat": 99}],
)
def test_impossible_corrections_are_rejected(kw):
    with pytest.raises(ValueError):
        notation.corrected_grid(BEATS, DOWNBEATS, **kw)


def test_engraving_reports_tempo_and_meter_of_the_grid_it_used():
    e = notation.engrave(groove(4), BEATS, DOWNBEATS)
    assert (e.tempo, e.meter) == (120, (4, 4))
    beats, downbeats = notation.corrected_grid(BEATS, DOWNBEATS, tempo="half", beats_per_bar=3)
    e = notation.engrave(groove(4), beats, downbeats)
    assert (e.tempo, e.meter) == (60, (3, 4))


def test_the_tempo_mark_comes_before_the_attributes_of_the_first_bar():
    """Verovio dropped a tempo mark that followed the attributes of a bar starting a
    multi-measure rest (Eye of the Tiger, when bar 1 could start one); before them every
    reader keeps it."""
    notes = [n for n in groove(4) if n[0] >= 4.0]  # bars 1 and 2 empty
    first = _measures(notation.to_musicxml(notes, BEATS, DOWNBEATS))[0]
    assert first.index("<metronome>") < first.index("<attributes>")


def _sheet(pitches):
    """A two-bar sheet hitting each pitch once on its own beat."""
    beats = [k * 0.5 for k in range(9)]
    notes = [(i * 0.5, p, 100) for i, p in enumerate(pitches)]
    return notation.engrave(notes, beats, beats[:-1:4]).musicxml


def test_legend_positions_run_from_the_top_of_the_staff_down():
    positions = notation.legend_positions(_sheet([36, 38, 42]))
    assert positions == [notation.STAFF[42], notation.STAFF[38], notation.STAFF[36]]


def test_legend_positions_merge_pitches_on_one_position_and_keep_others_apart():
    positions = notation.legend_positions(_sheet([35, 36, 37, 38, 41, 45, 48, 70]))
    assert positions == [
        notation.STAFF[48],  # high tom, E5
        notation.STAFF[45],  # mid tom, D5
        notation.STAFF[37],  # side stick, C5 (before the snare: STAFF's order)
        notation.STAFF[38],  # snare, C5
        notation.OTHER,  # B4
        notation.STAFF[41],  # floor tom, A4
        notation.STAFF[36],  # kick, F4 (35 and 36 are one position)
    ]


def test_a_sheet_without_hits_has_no_legend():
    assert notation.legend_positions(_sheet([])) == []


def test_the_legend_score_writes_each_position_stemless_with_its_name():
    positions = [notation.STAFF[49], notation.STAFF[42], notation.STAFF[36]]
    xml = notation.legend_musicxml(positions, ["Cymbal", "Hi-Hat", "Bass Drum"])
    notes = list(parse(xml).recurse().notes)
    assert len(notes) == 3
    assert [n.lyric for n in notes] == ["Cymbal", "Hi-Hat", "Bass Drum"]
    assert xml.count("<stem>none</stem>") == 3
    assert "<notehead>x</notehead>" in xml and "<notehead>normal</notehead>" in xml
    assert '<time print-object="no">' in xml
    steps = [s for s in xml.split("<display-step>")[1:]]
    assert [s[0] for s in steps] == ["A", "G", "F"]


def test_the_legend_writes_the_open_hi_hat_as_the_sheet_does():
    """After Gould the sheet writes an open hi-hat as a cross with "o"; so does its legend."""
    positions = [notation.STAFF[46], notation.STAFF[42]]
    today = notation.legend_musicxml(positions, ["Open Hi-Hat", "Hi-Hat"])
    assert "circle-x" in today and "open-string" not in today
    gould = notation.legend_musicxml(positions, ["Open Hi-Hat", "Hi-Hat"], open_hat_marked=True)
    assert "circle-x" not in gould and gould.count("<technical><open-string/></technical>") == 1
    assert gould.count("<notehead>x</notehead>") == 2


def test_the_legend_needs_one_name_per_position():
    with pytest.raises(ValueError, match="name"):
        notation.legend_musicxml([notation.STAFF[36]], [])


# --- Bars follow the downbeats (SPEC.md, module `bar-anchor`) ---------------------------------


def _grid(n_beats: int, ones: list[int]) -> tuple[list[float], list[float]]:
    beats = [k * 0.5 for k in range(n_beats + 1)]
    return beats, [beats[i] for i in ones]


def _lengths(layout) -> list[int]:
    return [len(bar) for bar in layout.bars]


def test_regular_downbeats_give_the_bars_counted_from_the_first_one():
    layout = notation.bar_layout(*_grid(40, list(range(1, 40, 4))))
    assert (layout.pickup, layout.first, layout.num) == (1, 1, 4)
    assert layout.bars[0] == [0] and layout.bars[1] == [1, 2, 3, 4]
    assert set(_lengths(layout)[1:]) == {4}


def test_before_a_late_first_one_the_bars_are_counted_back_and_the_pickup_opens_the_song():
    """Until release 13 the short bar stood right before the first downbeat, after full bars,
    without a time signature of its own."""
    layout = notation.bar_layout(*_grid(41, list(range(9, 41, 4))))
    assert (layout.pickup, layout.first) == (1, 9)
    assert [bar[0] for bar in layout.bars[:4]] == [0, 1, 5, 9] and _lengths(layout)[0] == 1
    xml = notation.to_musicxml([(4.5, KICK, 100)], *_grid(41, list(range(9, 41, 4))))
    assert xml.count("<time>") == 1 and 'number="0" implicit="yes"' in xml


def test_half_tempo_keeps_the_beats_of_the_layouts_first_one():
    beats, downbeats = _grid(43, [0, *range(3, 43, 4)])  # the first downbeat is a stray one
    halved, _ = notation.corrected_grid(beats, downbeats, tempo="half")
    assert halved[1:4] == [beats[1], beats[3], beats[5]]


def test_a_short_first_gap_becomes_the_pickup():
    """As in "What I've Done": the first two downbeats 3 beats apart, the others 4."""
    layout = notation.bar_layout(*_grid(43, [0, *range(3, 43, 4)]))
    assert (layout.pickup, layout.first) == (3, 3)
    assert _lengths(layout) == [3] + [4] * 10


def test_one_stray_downbeat_changes_nothing():
    ones = [0, 4, 8, 13, 16, 20, 24, 28, 32, 36]
    layout = notation.bar_layout(*_grid(40, ones))
    assert _lengths(layout) == [4] * 10 and layout.pickup == 0


def test_downbeats_that_move_for_good_get_one_bar_of_another_length():
    ones = [*range(0, 36, 4), *range(37, 73, 4)]
    layout = notation.bar_layout(*_grid(73, ones))
    assert _lengths(layout) == [4] * 8 + [5] + [4] * 9
    assert [bar[0] for bar in layout.bars[8:11]] == [32, 37, 41]


def test_a_few_bars_before_a_move_do_not_earn_a_bar_of_another_length():
    """The layout is the cheapest as a whole: three bars before the move count as stray."""
    ones = [0, 4, 8, 12, *range(17, 61, 4)]
    layout = notation.bar_layout(*_grid(61, ones))
    assert (layout.first, _lengths(layout)) == (1, [1] + [4] * 15)


def test_a_move_that_only_two_bars_follow_is_not_written():
    ones = [*range(0, 36, 4), 37, 41]
    layout = notation.bar_layout(*_grid(45, ones))
    assert set(_lengths(layout)) == {4}


def test_the_layout_of_a_long_song_takes_no_time():
    import time

    ones = [i for i in range(0, 3000, 4)] + [i for i in range(1501, 3000, 97)]
    grid = _grid(3000, sorted(set(ones)))
    start = time.perf_counter()
    notation.bar_layout(*grid)
    assert time.perf_counter() - start < 0.5


def _moved():
    """Eighteen bars of the groove; the ninth has a fifth beat, and the downbeats after it
    follow."""
    ones = [*range(0, 36, 4), *range(37, 73, 4)]
    beats, downbeats = _grid(73, ones)
    notes = []
    for one in ones:
        t0 = one * 0.5
        notes += [(t0 + k * 0.25, HAT, 90) for k in range(8)]
        notes += [(t0, KICK, 100), (t0 + 1.0, KICK, 100), (t0 + 0.5, SNARE, 100)]
        notes.append((t0 + 1.5, SNARE, 100))
    notes.append((18.0, CRASH, 100))  # the fifth beat of the long bar
    return notes, beats, downbeats


def _times(measure: str) -> list[str]:
    return [t.split("</beats>")[0] for t in measure.split("<time><beats>")[1:]]


def test_a_bar_of_another_length_carries_its_time_signature_and_the_usual_one_returns():
    engraving = notation.engrave(*_moved())
    measures = _measures(engraving.musicxml)
    assert [_times(m) for m in measures[:11]] == [["4"], *[[]] * 7, ["5"], ["4"], []]
    assert engraving.meter == (4, 4)
    assert [(b.start, b.end) for b in engraving.bars[8:10]] == [(16.0, 18.5), (18.5, 20.5)]
    score = parse(engraving.musicxml)
    lengths = [m.barDuration.quarterLength for m in score.parts[0].getElementsByClass("Measure")]
    assert lengths[7:10] == [4.0, 5.0, 4.0]


def test_no_repeat_encloses_a_change_of_the_time_signature():
    xml = notation.to_musicxml(*_moved(), repeats=True)
    measures = _measures(xml)
    assert any('<repeat direction="forward"/>' in m for m in measures)  # the groove repeats
    open_since = None
    for k, m in enumerate(measures):
        if '<repeat direction="forward"/>' in m:
            open_since = k
        if k and _times(m):
            assert open_since in (None, k), f"bar {k} changes the metre inside a repeat"
        if '<repeat direction="backward"' in m:
            open_since = None


def test_a_multi_measure_rest_ends_where_the_bar_length_changes():
    notes, beats, downbeats = _moved()
    xml = notation.to_musicxml([n for n in notes if n[0] < 2.0], beats, downbeats)
    measures = _measures(xml)
    rests = [m.split("<multiple-rest>")[1].split("<")[0] for m in measures if "multiple-rest" in m]
    assert rests == ["7", "9"]  # bars 2-8, the long bar alone, bars 10-18
    long_bar = next(m for m in measures if _times(m) == ["5"])
    assert 'measure="yes"' in long_bar and "<duration>60</duration>" in long_bar


def test_the_readers_bar_length_gives_regular_bars():
    _, beats, downbeats = _moved()
    fixed = notation.corrected_grid(beats, downbeats, beats_per_bar=4)
    assert set(_lengths(notation.bar_layout(*fixed))) == {4}


# --- Compound time (SPEC.md "Compound time") ---------------------------------------------------


def in_three(bars=6, beats_per_bar=2, beat=0.6):
    """A groove whose beats divide in three: hi-hat on every third of a beat."""
    notes = []
    for k in range(bars * beats_per_bar):
        t0 = k * beat
        notes += [(t0 + j * beat / 3, HAT, 90) for j in range(3)]
        notes.append((t0, SNARE if k % 2 else KICK, 100))
    beats = [k * beat for k in range(bars * beats_per_bar + 1)]
    return notes, beats, beats[:-1:beats_per_bar]


def in_eighths(bars=6, beat=0.4):
    """A 6/8 groove tracked by the eighth: six beats per bar at 150 per minute."""
    notes = []
    for k in range(bars * 6):
        notes.append((k * beat, HAT, 90))
        if k % 6 in (0, 3):
            notes.append((k * beat, KICK if k % 6 == 0 else SNARE, 100))
    beats = [k * beat for k in range(bars * 6 + 1)]
    return notes, beats, beats[:-1:6]


def test_beats_in_three_are_written_in_six_eight_without_brackets():
    e = notation.engrave(*in_three())
    assert e.meter == (6, 8) and e.dotted and e.beats_per_bar == 2
    assert "<time><beats>6</beats><beat-type>8</beat-type></time>" in e.musicxml
    assert "tuplet" not in e.musicxml and "time-modification" not in e.musicxml
    assert e.tempo == 100  # dotted quarters per minute
    assert (
        "<beat-unit>quarter</beat-unit><beat-unit-dot/><per-minute>100</per-minute>" in e.musicxml
    )
    assert '<sound tempo="150"/>' in e.musicxml
    part = parse(e.musicxml).parts[0]
    for m in part.getElementsByClass("Measure"):
        for voice in m.voices or [m]:
            assert voice.duration.quarterLength == pytest.approx(3.0)
    hats = [n for n in part.recurse().notes if n.duration.quarterLength == pytest.approx(0.5)]
    assert len(hats) >= 6 * 2 * 2  # eighths, three to a beat


def test_four_beats_in_three_are_twelve_eight_and_half_a_bar_rests_as_one():
    notes, beats, downbeats = in_three(bars=4, beats_per_bar=4)
    notes = [n for n in notes if not 0.6 * 2 <= n[0] < 0.6 * 4]  # bar 1: second half empty
    e = notation.engrave(notes, beats, downbeats)
    assert e.meter == (12, 8)
    first = e.musicxml.split("</measure>")[0]
    assert "<rest/><duration>36</duration><voice>1</voice><type>half</type><dot/>" in first


def test_a_beat_in_three_is_beamed_as_one_group():
    xml = notation.to_musicxml(*in_three())
    first = xml.split("</measure>")[0].split("<backup>")[0]
    assert re.findall(r'<beam number="1">(\w+)</beam>', first) == ["begin", "continue", "end"] * 2


def test_sixteenths_in_compound_time_where_they_fit_clearly_better():
    notes, beats, downbeats = in_three()
    notes.append((0.6 * 4 + 0.1, SNARE, 100))  # a sixth of a beat after the fifth beat
    q = notation.quantize(notes, beats, grids=notation.COMPOUND_GRIDS)
    assert notation.QNote(4, (1, 6), SNARE, 100) in q
    assert all(n.position[1] == 3 for n in q if n.beat != 4)
    assert "<type>16th</type>" in notation.to_musicxml(notes, beats, downbeats)


def test_a_length_of_five_sixteenths_is_written_as_values_that_exist():
    assert notation._values(15, notation.COMPOUND_BEAT) == [12, 3]
    assert notation._values(9, notation.DIVISIONS) == [9]


def test_a_shuffle_stays_in_simple_time_with_triplets():
    notes, beats, downbeats = in_three(bars=8, beats_per_bar=4)
    straight = [(k * 0.6 + 0.3, HAT, 90) for k in range(32, 96)]  # twice as many beats in two
    beats = [k * 0.6 for k in range(97)]
    e = notation.engrave(notes + straight, beats, beats[:-1:4])
    assert e.meter == (4, 4) and not e.dotted
    assert "<actual-notes>3</actual-notes>" in e.musicxml


def test_one_triplet_fill_is_no_compound_time():
    notes = [(k * 0.5 + j * 0.5 / 3, SNARE, 100) for k in range(4) for j in range(3)]
    e = notation.engrave(notes, BEATS, DOWNBEATS)
    assert e.meter == (4, 4) and "<actual-notes>3</actual-notes>" in e.musicxml


def test_six_fast_beats_per_bar_are_six_eight_by_dotted_quarters():
    notes, beats, downbeats = in_eighths()
    e = notation.engrave(notes, beats, downbeats)
    assert e.meter == (6, 8) and e.dotted
    assert e.beats_per_bar == 6  # the reader's corrections count the tracked beats
    assert e.tempo == 50 and len(e.bars) == 6
    assert [round(bar.start, 3) for bar in e.bars] == [round(k * 2.4, 3) for k in range(6)]
    assert e.notes == len(notes)


def test_six_slow_beats_or_three_fast_ones_stay_in_quarters():
    notes, beats, downbeats = in_eighths(beat=0.5)  # 120 per minute
    assert notation.engrave(notes, beats, downbeats).meter == (6, 4)
    notes, beats, downbeats = in_eighths()
    assert notation.engrave(notes, beats, beats[:-1:3]).meter == (3, 4)


def test_counted_in_eighths_with_a_pickup_keeps_every_hit():
    notes, beats, downbeats = in_eighths()
    e = notation.engrave(notes, beats, beats[4:-1:6])  # the first "one" is the fifth beat
    assert e.meter == (6, 8) and e.notes == len(notes)
    assert round(e.bars[1].start, 3) == round(beats[4], 3)


def test_the_readers_word_on_the_division_wins():
    notes, beats, downbeats = in_three()
    e = notation.engrave(notes, beats, downbeats, divided_in=2)
    assert e.meter == (2, 4) and not e.dotted and "<actual-notes>3</actual-notes>" in e.musicxml
    e = notation.engrave(groove(), BEATS, DOWNBEATS, divided_in=3)
    assert e.meter == (12, 8) and e.dotted and e.notes
    notes, beats, downbeats = in_eighths()
    assert notation.engrave(notes, beats, downbeats, divided_in=2).meter == (6, 4)
    with pytest.raises(ValueError, match="divided_in"):
        notation.engrave(notes, beats, downbeats, divided_in=4)


def test_a_bar_of_another_length_in_compound_time_shows_its_time_signature():
    notes, beats, _ = in_three(bars=19)
    downbeats = [beats[k] for k in [*range(0, 18, 2), *range(19, 38, 2)]]  # one bar of three
    e = notation.engrave(notes, beats, downbeats)
    assert e.meter == (6, 8)
    assert "<time><beats>9</beats><beat-type>8</beat-type></time>" in e.musicxml


def test_simplify_and_repeats_work_on_the_compound_grid():
    notes, beats, downbeats = in_three(bars=8)
    notes.append((0.6 * 6 + 0.2, SNARE, 60))  # one bar differs by one hit
    e = notation.engrave(notes, beats, downbeats, simplify_bars=True, repeats=True)
    assert 'times="8"' in e.musicxml and "tuplet" not in e.musicxml
    assert [bar.written for bar in e.bars] == [1] * 8


# --- Notation after Gould (SPEC.md "Notation after Gould") -------------------------------------


def voices(xml: str) -> dict[str, set[str]]:
    """Display step and octave of the notes → the stem directions they are written with."""
    found: dict[str, set[str]] = {}
    for step, octave, stem in re.findall(
        r"<display-step>(\w)</display-step><display-octave>(\d)</display-octave>"
        r".*?<stem>(\w+)</stem>",
        xml,
    ):
        found.setdefault(step + octave, set()).add(stem)
    return found


def test_the_default_style_is_sticklers_and_an_unknown_one_is_refused():
    plain = notation.to_musicxml(groove(), BEATS, DOWNBEATS, repeats=True)
    assert notation.to_musicxml(groove(), BEATS, DOWNBEATS, repeats=True, style="compact") == plain
    with pytest.raises(ValueError, match="style"):
        notation.to_musicxml(groove(), BEATS, DOWNBEATS, style="other")


def test_after_gould_cymbals_have_stems_up_and_every_drum_down():
    notes = [*groove(), (0.25, FLOOR, 90), (0.75, 44, 90)]  # a tom and the pedal hi-hat
    today = voices(notation.to_musicxml(notes, BEATS, DOWNBEATS))
    assert today["C5"] == {"up"} and today["A4"] == {"up"} and today["F4"] == {"down"}
    gould = voices(notation.to_musicxml(notes, BEATS, DOWNBEATS, style="gould"))
    assert gould["G5"] == {"up"}  # hi-hat
    assert gould["C5"] == gould["A4"] == gould["F4"] == gould["D4"] == {"down"}
    assert notation.voice_of(SNARE) == 1 and notation.voice_of(SNARE, "gould") == 2
    assert notation.voice_of(CRASH, "gould") == 1 and notation.voice_of(44, "gould") == 2


def test_after_gould_a_bar_of_drums_alone_is_one_part():
    notes = [(k * 0.5, KICK if k % 2 == 0 else SNARE, 100) for k in range(16)]
    xml = notation.to_musicxml(notes, BEATS, DOWNBEATS, style="gould")
    assert "<backup>" not in xml and 'measure="yes"' not in xml
    assert set(re.findall(r"<voice>(\d)</voice>", xml)) == {"2"}
    part = parse(xml).parts[0]
    assert len(list(part.recurse().notes)) == 16


def test_after_gould_a_repeated_bar_is_written_once_and_then_as_signs():
    e = notation.engrave(groove(), BEATS, DOWNBEATS, repeats=True, style="gould")
    assert "<repeat " not in e.musicxml and "4×" not in e.musicxml
    assert e.musicxml.count('<measure-repeat type="start">1</measure-repeat>') == 1
    measures = e.musicxml.split("<measure ")[1:]
    assert len(measures) == 4 and "measure-repeat" not in measures[0]
    assert 'measure-repeat type="start"' in measures[1]
    assert [bar.written for bar in e.bars] == [1, 2, 3, 4]  # each sign is a bar of its own
    today = notation.engrave(groove(), BEATS, DOWNBEATS, repeats=True)
    assert [bar.written for bar in today.bars] == [1, 1, 1, 1]


def test_a_run_of_signs_ends_in_the_bar_after_it_and_a_phrase_keeps_its_repeat_barlines():
    beats = [k * 0.5 for k in range(49)]  # 12 bars
    notes = groove(4)  # bars 1-4 equal
    for bar in range(4, 12):  # bars 5-12: a phrase of two bars, four times
        t0 = bar * 2.0
        notes += [(t0, KICK, 100), (t0 + (0.5 if bar % 2 else 1.0), SNARE, 100)]
    e = notation.engrave(notes, beats, beats[:-1:4], repeats=True, style="gould")
    measures = e.musicxml.split("<measure ")[1:]
    assert len(measures) == 6  # the bar, three signs, the phrase of two
    assert '<measure-repeat type="stop"/>' in measures[4]
    assert '<repeat direction="forward"/>' in measures[4]
    assert 'times="4"' in measures[5] and "4×" in measures[5]
    assert [bar.written for bar in e.bars] == [1, 2, 3, 4, 5, 6, 5, 6, 5, 6, 5, 6]


def test_after_gould_a_time_signature_stands_only_in_the_first_bar_of_a_run():
    e = notation.engrave(groove(), BEATS, DOWNBEATS, repeats=True, style="gould")
    assert e.musicxml.count("<time>") == 1 and e.musicxml.count("<metronome>") == 1


def test_after_gould_a_ringing_cymbal_before_a_rest_gets_an_open_tie():
    notes = [(0.0, CRASH, 100), (0.0, KICK, 100), (1.0, CRASH, 100), (1.5, HAT, 90)]
    xml = notation.to_musicxml(notes, BEATS, DOWNBEATS, style="gould")
    assert xml.count('<tied type="let-ring"/>') == 1  # the first: a rest follows on beat 2
    assert "let-ring" not in notation.to_musicxml(notes, BEATS, DOWNBEATS)
    hat_only = [(0.0, HAT, 90)]
    assert "let-ring" not in notation.to_musicxml(hat_only, BEATS, DOWNBEATS, style="gould")


def test_after_gould_an_open_hi_hat_is_a_cross_with_an_o():
    notes = [(0.0, 46, 90), (0.5, HAT, 90)]
    xml = notation.to_musicxml(notes, BEATS, DOWNBEATS, style="gould")
    assert "circle-x" not in xml and xml.count("<technical><open-string/></technical>") == 1
    today = notation.to_musicxml(notes, BEATS, DOWNBEATS)
    assert "circle-x" in today and "open-string" not in today


def test_after_gould_a_bar_of_six_quarters_rests_in_two_halves_of_three():
    beats = [k * 0.5 for k in range(13)]  # two bars of 6/4
    notes = [(0.0, HAT, 90), (0.5, HAT, 90), (1.0, HAT, 90), (3.0, HAT, 90)]
    today = notation.to_musicxml(notes, beats, [0.0, 3.0])
    assert "<duration>24</duration><voice>1</voice><type>half</type>" in today
    xml = notation.to_musicxml(notes, beats, [0.0, 3.0], style="gould")
    first = xml.split("</measure>")[0]
    assert "<rest/><duration>36</duration><voice>1</voice><type>half</type><dot/>" in first
    assert "<duration>24</duration>" not in xml
    for m in parse(xml).parts[0].getElementsByClass("Measure"):
        assert (m.voices[0] if m.voices else m).duration.quarterLength == pytest.approx(6.0)


# --- Uncertain notes (SPEC.md "Play without your instrument, and uncertain notes") ---


def marked_notes(e):
    """(written bar, GM pitch) of every note the marked MusicXML gives an uncertain id."""
    found = []
    for number, body in re.findall(r'<measure number="(\d+)"[^>]*>(.*?)</measure>', e.marked, re.S):
        for pitch in re.findall(r'<note id="uncertain-\d+">.*?<instrument id="P1-I(\d+)"/>', body):
            found.append((int(number), int(pitch)))
    return found


def stripped(e):
    return re.sub(r' id="uncertain-\d+"', "", e.marked)


def test_quantize_marks_the_uncertain_hits():
    notes = [(0.0, KICK, 100), (0.5, SNARE, 100), (1.0, KICK, 100)]
    q = notation.quantize(notes, BEATS, uncertain={(0.5, SNARE)})
    assert [(n.pitch, n.weak) for n in q] == [(KICK, False), (SNARE, True), (KICK, False)]
    assert not any(n.weak for n in notation.quantize(notes, BEATS))


def test_of_two_hits_on_one_slot_the_certain_one_stands():
    notes = [(0.5, SNARE, 100), (0.51, SNARE, 100)]
    assert not notation.quantize(notes, BEATS, uncertain={(0.5, SNARE)})[0].weak
    assert notation.quantize(notes, BEATS, uncertain={(0.5, SNARE), (0.51, SNARE)})[0].weak
    louder = [(0.5, SNARE, 100), (0.51, SNARE, 60)]  # the louder hit is the one written
    assert notation.quantize(louder, BEATS, uncertain={(0.5, SNARE)})[0].weak


def test_uncertain_notes_get_an_id_in_the_marked_copy_only():
    notes = [(0.0, KICK, 100), (0.0, HAT, 100), (0.5, SNARE, 100), (2.5, SNARE, 100)]
    plain = notation.engrave(notes, BEATS, DOWNBEATS)
    e = notation.engrave(notes, BEATS, DOWNBEATS, uncertain={(0.0, HAT), (2.5, SNARE)})
    assert e.musicxml == plain.musicxml and "uncertain" not in e.musicxml
    assert plain.marked is None and plain.uncertain == 0
    assert e.uncertain == 2 and marked_notes(e) == [(1, HAT), (2, SNARE)]
    assert re.sub(r' id="uncertain-\d+"', "", e.marked) == e.musicxml
    ids = re.findall(r'id="(uncertain-\d+)"', e.marked)
    assert len(set(ids)) == 2
    parse(e.marked)  # still MusicXML


def test_a_repeated_bars_note_is_uncertain_when_more_than_half_of_its_hits_are():
    notes = groove(4)
    snare_two = [(bar * 2.0 + 0.5, SNARE) for bar in range(4)]
    plain = notation.engrave(notes, BEATS, DOWNBEATS, repeats=True)
    one = notation.engrave(notes, BEATS, DOWNBEATS, repeats=True, uncertain=set(snare_two[:1]))
    half = notation.engrave(notes, BEATS, DOWNBEATS, repeats=True, uncertain=set(snare_two[:2]))
    most = notation.engrave(notes, BEATS, DOWNBEATS, repeats=True, uncertain=set(snare_two[:3]))
    assert one.musicxml == half.musicxml == most.musicxml == plain.musicxml  # the same sheet
    assert 'times="4"' in plain.musicxml
    assert one.marked is None and half.marked is None
    assert most.uncertain == 1 and marked_notes(most) == [(1, SNARE)]
    assert stripped(most) == most.musicxml


def test_bar_repeat_signs_after_gould_stand_for_the_majority_too():
    notes = groove(4)
    weak = {(bar * 2.0 + 0.5, SNARE) for bar in range(3)}
    plain = notation.engrave(notes, BEATS, DOWNBEATS, repeats=True, style="gould")
    e = notation.engrave(notes, BEATS, DOWNBEATS, repeats=True, style="gould", uncertain=weak)
    assert e.musicxml == plain.musicxml
    assert e.uncertain == 1 and marked_notes(e) == [(1, SNARE)]  # the bar that is written out
    assert stripped(e) == e.musicxml


def test_simplified_bars_keep_their_own_notes_certainty():
    notes = groove(4)
    weak = {(2.5, SNARE)}  # bar 2's first snare
    plain = notation.engrave(notes, BEATS, DOWNBEATS, simplify_bars=True)
    e = notation.engrave(notes, BEATS, DOWNBEATS, simplify_bars=True, uncertain=weak)
    assert e.musicxml == plain.musicxml
    assert marked_notes(e) == [(2, SNARE)]
    assert stripped(e) == e.musicxml


def test_a_note_the_majority_pattern_adds_takes_the_groups_certainty():
    full = groove(4)
    missing = [n for n in full if n[:2] != (0.5, SNARE)]  # bar 1 lost its first snare
    others = {(bar * 2.0 + 0.5, SNARE) for bar in (1, 2, 3)}
    e = notation.engrave(missing, BEATS, DOWNBEATS, simplify_bars=True, uncertain=others)
    assert marked_notes(e) == [(1, SNARE), (2, SNARE), (3, SNARE), (4, SNARE)]
    assert stripped(e) == e.musicxml
    sure = notation.engrave(missing, BEATS, DOWNBEATS, simplify_bars=True, uncertain=set())
    assert sure.marked is None


def test_gould_bar_repeat_signs_lose_no_note_in_the_marked_copy():
    weak = {(bar * 2.0 + 0.5, SNARE) for bar in range(3)}
    e = notation.engrave(groove(4), BEATS, DOWNBEATS, repeats=True, style="gould", uncertain=weak)
    assert stripped(e) == e.musicxml


@pytest.mark.parametrize("simplify", [False, True])
@pytest.mark.parametrize("repeats", [False, True])
@pytest.mark.parametrize("style", ["compact", "gould"])
def test_the_marked_copy_is_the_sheet_with_ids(style, repeats, simplify):
    notes = groove(4)
    weak = {(bar * 2.0 + 0.5, SNARE) for bar in (0, 1, 2)} | {(1.0, KICK), (0.25, HAT), (6.0, KICK)}
    options = {"repeats": repeats, "style": style, "simplify_bars": simplify}
    plain = notation.engrave(notes, BEATS, DOWNBEATS, **options)
    e = notation.engrave(notes, BEATS, DOWNBEATS, uncertain=weak, **options)
    assert e.musicxml == plain.musicxml
    assert e.uncertain > 0 and stripped(e) == e.musicxml
    assert len(re.findall(r' id="uncertain-\d+"', e.marked)) == e.uncertain
