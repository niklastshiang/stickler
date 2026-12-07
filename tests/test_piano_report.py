"""The report's piano sections: note F1, registers, the weakest song, agreement, no piano."""

from html import escape

from stickler import piano_score, report, results


def row(dataset="slakh_piano/acoustic", separator="none", scheme="onset", f1=0.5, **kw):
    return {
        "dataset": dataset,
        "separator": separator,
        "transcriber": "transkun",
        "scheme": scheme,
        "tracks": 20,
        "errors": 0,
        "micro_f1": f1,
        "macro_f1": 0.123,
        **{f"f1_{r}": f1 + i / 100 for i, r in enumerate(piano_score.REGISTERS)},
        "sep_seconds": 100.0,
        "trans_seconds": 20.0,
        "audio_seconds": 240.0,
        "peak_rss_mb": 2048.0,
        "device": "cpu",
        "notes_found": 50,
        "notes_written": 80,
        "notes_reference": 120,
        "precision": 0.625,
        "recall": 0.417,
        "mean_f1": 0.456,
        "weakest_f1": 0.201,
        "weakest": "Track01881",
    } | kw


def page(tmp_path, *rows):
    """Through the CSV, as `stickler report` reads it."""
    results.write_csv(tmp_path / "summary.csv", list(rows))
    return report.render({"piano": report.read_summary(tmp_path / "summary.csv")})


def test_the_piano_is_ranked_by_note_f1_with_the_mean_and_the_weakest_song(tmp_path):
    html = page(tmp_path, row(), row(separator="oracle", f1=0.9), row(separator="app", f1=0.7))
    places = [html.index(f"{s} + transkun") for s in ("oracle", "app", "none")]
    assert places == sorted(places)
    for text in ("<th>Note F1</th>", "0.625", "0.417", "0.456", "0.201 (Track01881)"):
        assert text in html
    assert "acro-F1" not in html and "0.123" not in html  # a mean of registers says nothing
    assert "Songs rendered from MIDI" in html


def test_the_registers_stand_from_the_lowest_key_up(tmp_path):
    html = page(tmp_path, row())
    places = [html.index(f"<th>{r}</th>") for r in piano_score.REGISTERS]
    assert places == sorted(places)
    assert "<h4>Note F1 per register</h4>" in html


def test_groups_and_schemes_keep_the_config_s_order_and_stay_apart(tmp_path):
    schemes = ("onset", "offset", "offset_pedal")
    datasets = ("slakh_piano/acoustic", "slakh_piano/electric")
    html = page(tmp_path, *(row(dataset=d, scheme=s) for d in datasets for s in schemes))
    places = [html.index(f"Dataset: {d}") for d in datasets]
    assert places == sorted(places)
    titles = [html.index(escape(report.PIANO_SCHEMES[s])) for s in schemes]
    assert titles == sorted(titles)
    assert html.count("<h4>Runtime") == 2  # once per dataset, not per scheme


def test_every_scheme_has_a_title():
    assert set(report.PIANO_SCHEMES) == set(piano_score.SCHEMES)


def test_rwc_is_agreement_and_not_accuracy(tmp_path):
    html = page(tmp_path, row(dataset="rwc_piano/with_drums"))
    assert "Agreement (F1)" in html and "Note F1" not in html
    assert "not how accurate the piano is" in html


def test_songs_without_a_piano_count_notes_per_minute(tmp_path):
    html = page(tmp_path, row(dataset="no_piano", notes_reference=0, notes_found=0))
    assert "<th>Notes written</th><th>Per minute</th>" in html
    assert "20.0" in html  # 80 notes in 240 seconds
    assert "Note F1" not in html


def test_a_pipeline_that_failed_everywhere_shows_dashes(tmp_path):
    failed = {f"f1_{r}": "" for r in piano_score.REGISTERS} | {
        "separator": "roformer_piano",
        "f1": 0.0,
        "weakest": "",
        "audio_seconds": 0.0,
        "errors": 20,
        "tracks": 0,
    }
    html = page(tmp_path, row(**failed), row())
    html_of_failed = html[html.index("roformer_piano + transkun") :]
    assert html_of_failed.index("&ndash;") < html_of_failed.index("</tr>")
    # F1, precision, recall, mean, the registers and the RTF
    assert html.count("<td>&ndash;</td>") == 4 + len(piano_score.REGISTERS) + 1
    assert '<td class="l">–</td>' in html
    assert "Incomplete:" in html


def test_without_errors_nothing_is_called_incomplete(tmp_path):
    assert "Incomplete:" not in page(tmp_path, row())


def test_a_set_where_everything_failed_is_not_a_set_without_a_piano(tmp_path):
    html = page(tmp_path, row(tracks=0, errors=20, notes_reference=0, notes_written=0))
    assert "<th>Note F1</th>" in html and "Notes written" not in html


def test_a_failed_pipeline_did_not_write_zero_notes(tmp_path):
    failed = row("no_piano", notes_reference=0, notes_written=0, tracks=0, audio_seconds=0.0)
    html = page(tmp_path, failed)
    assert html.count("<td>&ndash;</td>") == 3  # written, per minute, RTF


def test_the_report_names_what_the_note_ends_follow(tmp_path):
    def ends(key, pedal, separator="oracle"):
        return page(
            tmp_path,
            row(separator=separator, scheme="offset", f1=key),
            row(separator=separator, scheme="offset_pedal", f1=pedal),
        )

    assert "note ends follow the key: on the clean piano 0.700" in ends(0.7, 0.6)
    assert "note ends follow the pedal" in ends(0.6, 0.7)
    assert "do not tell the key from the pedal" in ends(0.6, 0.6)
    assert "note ends" not in ends(0.6, 0.7, separator="none")


def test_without_audio_there_is_no_rate_per_minute(tmp_path):
    html = page(tmp_path, row(dataset="no_piano", notes_reference=0, audio_seconds=0.0))
    assert "<td>&ndash;</td>" in html


def test_drums_and_piano_stand_in_one_report(tmp_path):
    results.write_csv(tmp_path / "summary.csv", [row()])
    piano = report.read_summary(tmp_path / "summary.csv")
    drums = [{k: v for k, v in piano[0].items() if k not in report.PIANO_NUMERIC}]
    html = report.render({"default": drums, "piano": piano})
    assert html.index("Ranking by macro-F1") < html.index("<th>Note F1</th>")
