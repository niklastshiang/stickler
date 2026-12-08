"""The piano's grand staff in MusicXML (SPEC.md, module `piano-notation`, task 287)."""

import xml.etree.ElementTree as ET

import pytest
import verovio

from stickler import notation
from stickler import piano_notation as pn
from stickler.piano import Note

BEATS = [k * 0.5 for k in range(17)]  # 120 BPM, four bars of 4/4
DOWNBEATS = BEATS[:-1:4]


def _engrave(notes, pedal=(), beats=BEATS, downbeats=DOWNBEATS, **options):
    return pn.engrave_piano(list(notes), list(pedal), beats, downbeats, title="T", **options)


def _xml(engraving):
    return ET.fromstring(engraving.musicxml.split("\n", 2)[2])


def _scale(start=0.0, pitches=(60, 62, 64, 65, 67, 69, 71, 72)):
    return [Note(start + k * 0.5, start + (k + 1) * 0.5, p, 80) for k, p in enumerate(pitches)]


def _durations_add_up(root) -> bool:
    """Every voice of every bar fills the bar (the bar's longest voice)."""
    for measure in root.iter("measure"):
        per_voice: dict[str, int] = {}
        for note in measure.iter("note"):
            if note.find("chord") is None:
                voice = note.findtext("voice")
                per_voice[voice] = per_voice.get(voice, 0) + int(note.findtext("duration"))
        if len(set(per_voice.values())) > 1:
            return False
    return True


def test_a_grand_staff_has_two_staves_with_their_clefs():
    root = _xml(_engrave(_scale() + [Note(0.0, 2.0, 48, 80)]))
    attributes = root.find("part/measure/attributes")
    assert attributes.findtext("staves") == "2"
    assert [c.findtext("sign") for c in attributes.findall("clef")] == ["G", "F"]


def test_the_hands_go_to_their_staves():
    root = _xml(_engrave(_scale() + [Note(0.0, 2.0, 43, 80)]))
    staves = {
        n.findtext("pitch/step") + n.findtext("pitch/octave"): n.findtext("staff")
        for n in root.iter("note")
        if n.find("pitch") is not None
    }
    assert staves["G2"] == "2" and staves["C4"] == "1"


def test_every_voice_fills_its_bars():
    notes = _scale() + _scale(4.0) + [Note(0.0, 4.0, 48, 80), Note(1.25, 1.5, 55, 80)]
    assert _durations_add_up(_xml(_engrave(notes)))


def test_the_key_signature_comes_from_the_notes():
    f_major = (65, 67, 69, 70, 72, 74, 76, 77)
    root = _xml(_engrave(_scale(pitches=f_major) + _scale(4.0, f_major)))
    assert root.findtext("part/measure/attributes/key/fifths") == "-1"


def test_an_accidental_holds_to_the_end_of_the_bar_on_its_staff():
    # bar 1: B-flat, A, B-flat, G; then two bars of C major
    notes = [Note(k * 0.5, (k + 1) * 0.5, p, 80) for k, p in enumerate((70, 69, 70, 67))]
    notes += _scale(2.0) + _scale(6.0)
    first = _xml(_engrave(notes)).find("part/measure")
    altered = [n for n in first.iter("note") if n.findtext("pitch/alter")]
    assert [n.findtext("accidental") for n in altered] == ["flat", None]


def test_a_courtesy_natural_follows_a_bar_with_an_accidental():
    notes = [Note(0.0, 0.5, 70, 80), Note(0.5, 2.0, 69, 80), Note(2.0, 2.5, 71, 80)]
    notes += _scale(2.5, (72, 74, 76, 77, 79, 77)) + _scale(6.0)
    second = _xml(_engrave(notes)).findall("part/measure")[1]
    b = next(n for n in second.iter("note") if n.findtext("pitch/step") == "B")
    assert b.findtext("accidental") == "natural"


def test_a_note_across_the_bar_line_is_tied():
    root = _xml(_engrave([Note(1.0, 3.0, 67, 80)] + _scale(4.0)))
    ties = [t.get("type") for n in root.iter("note") for t in n.findall("tie")]
    assert ties == ["start", "stop"]


def test_two_voices_on_a_staff_have_their_stems_up_and_down():
    held = [Note(0.0, 2.0, 60, 80)] + [Note(0.5 * k, 0.5 * (k + 1), 67 + k, 80) for k in range(4)]
    root = _xml(_engrave(held + _scale(4.0)))
    first = root.find("part/measure")
    stems = {
        n.findtext("voice"): n.findtext("stem")
        for n in first.iter("note")
        if n.find("pitch") is not None and n.findtext("staff") == "1"
    }
    assert stems == {"1": "up", "2": "down"}


def test_one_voice_leaves_its_stems_to_the_engraver():
    root = _xml(_engrave(_scale()))
    assert all(n.find("stem") is None for n in root.iter("note"))


def test_eighths_of_one_beat_share_a_beam():
    root = _xml(_engrave([Note(k * 0.25, (k + 1) * 0.25, 60 + k, 80) for k in range(8)]))
    beams = [
        n.findtext("beam")
        for n in root.find("part/measure").iter("note")
        if n.find("pitch") is not None
    ]
    assert beams[:4] == ["begin", "end", "begin", "end"]


def test_a_triplet_has_its_bracket():
    notes = [Note(k / 6, (k + 1) / 6, 60 + k, 80) for k in range(3)] + _scale(4.0)
    root = _xml(_engrave(notes))
    tuplets = [t.get("type") for n in root.iter("note") for t in n.iter("tuplet")]
    assert tuplets == ["start", "stop"]


def test_the_pedal_held_through_the_song_is_one_general_mark():
    root = _xml(_engrave(_scale() + _scale(4.0), pedal=[(0.0, 7.5)]))
    words = [w.text for w in root.iter("words")]
    assert words == ["con Ped."]


def test_a_little_pedal_gets_no_mark():
    root = _xml(_engrave(_scale() + _scale(4.0), pedal=[(0.0, 1.0)]))
    assert [w.text for w in root.iter("words")] == []


def test_a_pickup_bar_is_bar_zero():
    beats = [k * 0.5 for k in range(19)]
    e = _engrave(_scale(1.0), beats=beats, downbeats=beats[2:-1:4])
    first = _xml(e).find("part/measure")
    assert first.get("number") == "0" and first.get("implicit") == "yes"
    assert [b.written for b in e.bars[:2]] == [0, 1]


def test_the_bar_map_gives_each_bar_its_time():
    e = _engrave(_scale())
    assert [(b.start, b.end, b.written) for b in e.bars] == [
        (0.0, 2.0, 1),
        (2.0, 4.0, 2),
        (4.0, 6.0, 3),
        (6.0, 8.0, 4),
    ]
    assert (e.tempo, e.meter, e.notes) == (120, (4, 4), 8)


def test_a_song_divided_in_three_is_in_six_eight():
    beats = [k * 0.6 for k in range(17)]
    notes = [Note(b + k * 0.2, b + (k + 1) * 0.2, 60 + k, 80) for b in beats[:-1] for k in range(3)]
    e = _engrave(notes, beats=beats, downbeats=beats[:-1:2])
    assert e.meter == (6, 8) and e.dotted
    assert _durations_add_up(_xml(e))


@pytest.mark.parametrize("compound", [False, True])
def test_verovio_reads_the_sheet(compound):
    beats = [k * 0.6 for k in range(17)] if compound else BEATS
    notes = [
        Note(b + k * 0.2, b + (k + 1) * 0.2, 60 + 2 * k, 80) for b in beats[:-1] for k in range(3)
    ]
    notes += [Note(beats[0], beats[4], 41, 80), Note(beats[4], beats[8], 43, 80)]
    toolkit = verovio.toolkit(False)
    toolkit.setResourcePath(str(__import__("pathlib").Path(verovio.__file__).parent / "data"))
    assert toolkit.loadData(
        _engrave(notes, beats=beats, downbeats=beats[: -1 : 2 if compound else 4]).musicxml
    )
    assert toolkit.getPageCount() >= 1


def test_an_empty_song_is_an_empty_sheet():
    e = _engrave([])
    assert e.notes == 0 and _durations_add_up(_xml(e))


# --- simplify and repeat signs (task 288) ---


def _bar(start, pitches=(60, 64, 67, 72), bass=48):
    """One bar of 4/4 at 120 BPM: four quarters over a held bass note."""
    notes = [Note(start + k * 0.5, start + (k + 1) * 0.5, p, 80) for k, p in enumerate(pitches)]
    return notes + [Note(start, start + 2.0, bass, 80)]


def _contents(engraving):
    """Each written bar's notes, without its attributes and directions."""
    out = []
    for measure in _xml(engraving).iter("measure"):
        out.append([ET.tostring(n) for n in measure.iter("note")])
    return out


def test_similar_bars_get_their_common_pattern_when_simplified():
    notes = _bar(0.0) + _bar(2.0) + _bar(4.0) + [n for n in _bar(6.0) if n.pitch != 67]
    plain, simple = _engrave(notes), _engrave(notes, simplify_bars=True)
    assert _contents(plain)[3] != _contents(plain)[0]
    assert len({tuple(c) for c in _contents(simple)}) == 1


def test_a_bar_unlike_the_others_stays_as_it_is():
    odd = _bar(6.0, pitches=(72, 71, 69, 67), bass=43)
    e = _engrave(_bar(0.0) + _bar(2.0) + _bar(4.0) + odd, simplify_bars=True)
    pitches = [n.findtext("pitch/step") for n in list(_xml(e).iter("measure"))[3].iter("note")]
    assert "G" in pitches and pitches.count("C") == 1


def test_equal_bars_are_written_once_between_repeat_signs():
    e = _engrave(_bar(0.0) + _bar(2.0) + _bar(4.0) + _bar(6.0), repeats=True)
    root = _xml(e)
    assert len(list(root.iter("measure"))) == 1
    assert root.find(".//repeat[@direction='backward']").get("times") == "4"
    assert [b.written for b in e.bars] == [1, 1, 1, 1]


def test_a_repeated_phrase_of_two_bars_alternates_in_the_bar_map():
    a, b = _bar(0.0), _bar(2.0, pitches=(65, 69, 72, 77), bass=41)
    shifted = [Note(n.onset + 4.0, n.offset + 4.0, n.pitch, n.velocity) for n in a + b]
    e = _engrave(a + b + shifted, repeats=True)
    assert [b.written for b in e.bars] == [1, 2, 1, 2]


def test_without_repeats_every_bar_is_written():
    e = _engrave(_bar(0.0) + _bar(2.0) + _bar(4.0) + _bar(6.0))
    assert len(list(_xml(e).iter("measure"))) == 4


def test_simplified_bars_keep_a_held_note_in_its_own_voice():
    def bar(start, missing=None):
        moving = [p for p in (67, 69, 71, 72) if p != missing]
        notes = [Note(start, start + 2.0, 60, 80)]
        return notes + [
            Note(start + k * 0.5, start + (k + 1) * 0.5, p, 80) for k, p in enumerate(moving)
        ]

    e = _engrave(bar(0.0) + bar(2.0) + bar(4.0) + bar(6.0, missing=69), simplify_bars=True)
    for measure in _xml(e).iter("measure"):
        lower = [
            n.findtext("pitch/step")
            for n in measure.iter("note")
            if n.find("pitch") is not None and n.findtext("voice") == "2"
        ]
        assert lower == ["C"]


def test_bars_that_differ_only_in_how_long_keys_are_held_are_one_pattern():
    q = pn.DIVISIONS
    spans = [(k * 4 * q, (k + 1) * 4 * q) for k in range(4)]
    lengths = (q, q, q // 2, q)  # the third bar lets its notes go early
    placed = [
        pn.Placed(k * 4 * q + j * q, k * 4 * q + j * q + lengths[k], 60 + j, 80, 4 * k + j)
        for k in range(4)
        for j in range(4)
    ]
    simple = pn.simplify(placed, spans)
    assert {(p.start % (4 * q), p.end - p.start) for p in simple} == {(j * q, q) for j in range(4)}


# --- as_written: the same places as on the sheet, in seconds ---------------------------------


def _on_the_sheet(root) -> set[tuple[int, int]]:
    """(divisions from the first bar, pitch) of every note struck (a tied one once)."""
    steps = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
    struck, bar = set(), 0
    for measure in root.iter("measure"):
        now = start = longest = 0
        for item in measure:
            length = int(item.findtext("duration") or 0)
            if item.tag == "backup":
                now -= length
            elif item.tag == "forward":
                now += length
            elif item.tag == "note":
                if item.find("chord") is None:
                    start, now = now, now + length
                pitch = item.find("pitch")
                if pitch is not None and "stop" not in [t.get("type") for t in item.iter("tie")]:
                    octave = 12 * (int(pitch.findtext("octave")) + 1)
                    alter = int(pitch.findtext("alter") or 0)
                    struck.add((bar + start, octave + steps[pitch.findtext("step")] + alter))
            longest = max(longest, now)
        bar += longest
    return struck


def test_notes_as_written_lie_where_the_sheet_has_them_across_missing_beats():
    """Three beats the tracker missed: the sheet fills them in, so sixteenths keep their place."""
    notes = [
        Note(k * 0.125 + 0.01, k * 0.125 + 0.1, 60 + (0, 2, 4, 5, 7)[k % 5], 80) for k in range(60)
    ]
    beats = [b for b in BEATS if b not in (3.0, 3.5, 4.0)]
    written = pn.as_written(notes, beats, [0.0, 2.0, 6.0])
    sheet = _on_the_sheet(_xml(_engrave(notes, beats=beats, downbeats=[0.0, 2.0, 6.0])))
    assert {(round(a / 0.5 * pn.DIVISIONS), p) for a, _, p in written} == sheet
    assert [round(a, 3) for a, _, _ in written] == [k * 0.125 for k in range(60)]


def test_notes_as_written_lie_on_one_beat_level():
    """24 s tracked at half tempo, too long for fill_gaps: a sixteenth there keeps its place
    (SPEC.md "One beat level per song")."""
    beats = [k * 0.5 for k in range(129) if not (24 < k < 72 and k % 2)]
    notes = [Note(24.13, 24.25, 60, 80), Note(25.0, 25.5, 62, 80)]
    written = pn.as_written(notes, beats, [k * 2.0 for k in range(32)])
    assert [(a, p) for a, _, p in written] == [(24.125, 60), (25.0, 62)]


def test_notes_as_written_lie_where_the_sheet_has_them_in_compound_time():
    """6/8 with sixteenths among the eighths, which only a compound beat's grid has room for."""
    beats = [k * 0.6 for k in range(17)]
    thirds = [(k * 0.2, 60 + k % 12) for k in range(48)]
    sixths = [(k * 0.6 + 0.1, 80) for k in range(0, 16, 4)]
    notes = [Note(a, a + 0.1, p, 80) for a, p in thirds + sixths]
    written = pn.as_written(notes, beats, beats[:-1:2])
    root = _xml(_engrave(notes, beats=beats, downbeats=beats[:-1:2]))
    assert root.findtext("part/measure/attributes/time/beat-type") == "8"
    per_beat = notation.COMPOUND_BEAT
    assert {(round(a / 0.6 * per_beat), p) for a, _, p in written} == _on_the_sheet(root)
    heard = sorted((round(n.onset, 3), n.pitch) for n in notes)
    assert sorted((round(a, 3), p) for a, _, p in written) == heard


def test_without_beats_nothing_is_written():
    assert pn.as_written(_scale(), [0.5], []) == []
