"""The piano's grand staff in MusicXML (SPEC.md, module `piano-notation`, task 287)."""

import xml.etree.ElementTree as ET

import pytest
import verovio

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
