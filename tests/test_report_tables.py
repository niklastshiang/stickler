"""The report's table structure: columns, their order, units, number formats, which rows appear.

The page is parsed back into tables, so the tests assert on cells rather than on prose.
"""

import csv
from html.parser import HTMLParser

from stickler import report

CLASSES_5 = ("KD", "SD", "TT", "HH", "CY")


def srow(dataset="mdb", sep="none", trans="adtof", scheme="5", macro=0.5, **kw):
    row = {
        "dataset": dataset,
        "separator": sep,
        "transcriber": trans,
        "scheme": scheme,
        "tracks": 20,
        "errors": 1,
        "micro_f1": 0.6,
        "macro_f1": macro,
        "sep_seconds": 100.0,
        "trans_seconds": 50.0,
        "audio_seconds": 1500.0,
        "peak_rss_mb": 2048.0,
        "device": "cpu",
    }
    classes = CLASSES_5 if scheme == "5" else ("KD", "SD", "HH")
    row.update({f"f1_{c}": 0.4 for c in classes})
    row.update(kw)
    return row


def crow(pipeline="none+adtof", cls="macro", **kw):
    row = {"pipeline": pipeline, "class": cls, "measured": 0.77, "corrected": 0.82}
    row |= {"low": 0.79, "high": 0.85, "bound_low": 0.80, "bound_high": 0.84}
    row |= {"n_ref": 50, "n_est": 40, "unclear": 6}
    row.update(kw)
    return row


class Table:
    def __init__(self, heading: str):
        self.heading = heading
        self.headers: list[str] = []
        self.header_classes: list[str] = []
        self.rows: list[list[str]] = []
        self.cell_classes: list[list[str]] = []

    def best(self) -> dict[str, list[str]]:
        """{first cell of the row: headers of the highlighted cells}."""
        return {
            r[0]: [h for h, c in zip(self.headers, cls, strict=True) if c == "best"]
            for r, cls in zip(self.rows, self.cell_classes, strict=True)
        }


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables: list[Table] = []
        self.heading = ""
        self._tag = ""
        self._attrs: dict = {}
        self._text = ""

    def handle_starttag(self, tag, attrs):
        if tag in ("h2", "h3", "h4", "th", "td"):
            self._tag, self._attrs, self._text = tag, dict(attrs), ""
        if tag == "table":
            self.tables.append(Table(self.heading))
        if tag == "tr" and self.tables:
            self.tables[-1].rows.append([])
            self.tables[-1].cell_classes.append([])

    def handle_data(self, data):
        self._text += data

    def handle_endtag(self, tag):
        table = self.tables[-1] if self.tables else None
        if tag in ("h2", "h3", "h4"):
            self.heading = self._text
        elif tag == "th" and table:
            table.headers.append(self._text)
            table.header_classes.append(self._attrs.get("class", ""))
        elif tag == "td" and table:
            table.rows[-1].append(self._text)
            table.cell_classes[-1].append(self._attrs.get("class", ""))
        if tag == "tr" and table and not table.rows[-1]:  # the header row has no td cells
            table.rows.pop()
            table.cell_classes.pop()


def tables(html: str) -> list[Table]:
    parser = PageParser()
    parser.feed(html)
    return parser.tables


def page(rows, corrected=None, name="default"):
    return report.render({name: rows}, corrected)


def three(html: str) -> tuple[Table, Table, Table]:
    ranking, per_class, runtime = tables(html)
    return ranking, per_class, runtime


def test_a_scheme_has_a_ranking_a_per_class_and_a_runtime_table_in_this_column_order():
    ranking, per_class, runtime = three(page([srow()]))
    assert ranking.headers == ["Pipeline", "Macro-F1", "Micro-F1", "Tracks", "Errors"]
    assert per_class.headers == ["Pipeline", "KD", "SD", "TT", "HH", "CY"]
    assert runtime.headers == [
        "Pipeline",
        "Device",
        "Separator s",
        "Transcriber s",
        "RTF",
        "Peak RAM",
    ]


def test_text_columns_are_left_aligned_and_numeric_columns_are_not():
    ranking, per_class, runtime = three(page([srow()]))
    assert ranking.header_classes == ["l", "", "", "", ""]
    assert ranking.cell_classes[0] == ["l", "best", "best", "", ""]
    assert runtime.header_classes == ["l", "l", "", "", "", ""]
    assert per_class.header_classes == ["l", "", "", "", "", ""]


def test_ranking_row_uses_three_decimals_for_f1_and_integers_for_counts():
    ranking, _, _ = three(page([srow(sep="demucs", macro=0.5, micro_f1=0.61234)]))
    assert ranking.rows == [["demucs + adtof", "0.500", "0.612", "20", "1"]]


def test_runtime_row_formats_seconds_rtf_and_ram_in_gigabytes():
    *_, runtime = three(page([srow(sep_seconds=100.4, trans_seconds=50.6)]))
    # RTF = (100.4 + 50.6) / 1500 = 0.1007
    assert runtime.rows == [["none + adtof", "cpu", "100", "51", "0.10", "2.0 GB"]]


def test_ram_is_shown_in_binary_gigabytes():
    *_, runtime = three(page([srow(peak_rss_mb=102400.0)]))
    assert runtime.rows[0][-1] == "100.0 GB"


def test_one_megabyte_of_peak_ram_is_a_real_measurement():
    *_, runtime = three(page([srow(peak_rss_mb=1.0)]))
    assert runtime.rows[0][-1] == "0.0 GB"


def test_zero_peak_ram_means_not_measured():
    *_, runtime = three(page([srow(peak_rss_mb=0.0)]))
    assert runtime.rows[0][-1] == "–"
    assert runtime.cell_classes[0][-1] == ""


def test_one_second_of_audio_still_gives_an_rtf():
    *_, runtime = three(page([srow(audio_seconds=1.0)]))
    assert runtime.rows[0][4] == "150.00"


def test_zero_audio_seconds_means_no_rtf():
    *_, runtime = three(page([srow(audio_seconds=0.0)]))
    assert runtime.rows[0][4] == "–"


def test_missing_device_is_shown_as_a_question_mark():
    *_, runtime = three(page([srow(device="")]))
    assert runtime.rows[0][1] == "?"


def test_missing_class_score_shows_a_dash_and_is_never_the_best():
    rows = [srow(trans="a", f1_KD=None), srow(trans="b", f1_KD=0.2)]
    _, per_class, _ = three(page(rows))
    cells = {r[0]: r[1] for r in per_class.rows}
    assert cells == {"none + a": "–", "none + b": "0.200"}
    assert per_class.best()["none + b"][0] == "KD"
    assert "KD" not in per_class.best()["none + a"]


def test_class_columns_are_the_known_classes_in_drum_order_then_others_alphabetically():
    row = srow(f1_KD=0.4, f1_SD=None, f1_TT=None, f1_HH=0.5, f1_CY=0.1, f1_ZZ=0.2, f1_AA=0.3)
    row["f1_BB"] = 0.6
    _, per_class, _ = three(page([row]))
    assert per_class.headers == ["Pipeline", "KD", "HH", "CY", "AA", "BB", "ZZ"]


def test_a_class_without_any_score_gets_no_column_and_other_fields_are_not_classes():
    row = srow(scheme="3")
    row["f1_CY"] = None
    row["note"] = "x"
    _, per_class, _ = three(page([row]))
    assert per_class.headers == ["Pipeline", "KD", "SD", "HH"]


def test_best_is_the_highest_f1_and_the_lowest_rtf_and_ram():
    rows = [
        srow(trans="slow", macro=0.4, micro_f1=0.9, sep_seconds=500.0, peak_rss_mb=8192.0),
        srow(trans="fast", macro=0.8, micro_f1=0.1, sep_seconds=10.0, peak_rss_mb=1024.0),
    ]
    ranking, per_class, runtime = three(page(rows))
    assert ranking.best() == {"none + fast": ["Macro-F1"], "none + slow": ["Micro-F1"]}
    assert runtime.best() == {
        "none + fast": ["RTF", "Peak RAM"],
        "none + slow": [],
    }
    assert per_class.rows[0][0] == "none + fast"


def test_best_per_class_is_the_highest_value_and_ties_are_all_highlighted():
    rows = [srow(trans="a", f1_SD=0.7), srow(trans="b", f1_SD=0.7), srow(trans="c", f1_SD=0.3)]
    _, per_class, _ = three(page(rows))
    sd = per_class.headers.index("SD")
    assert [c[sd] for c in per_class.cell_classes] == ["best", "best", ""]


def test_a_dataset_and_scheme_table_only_holds_its_own_rows():
    rows = [
        srow(dataset="mdb", scheme="5", trans="mdb5"),
        srow(dataset="own", scheme="5", trans="own5"),
        srow(dataset="mdb", scheme="3", trans="mdb3"),
    ]
    found = tables(page(rows))
    assert len(found) == 9  # (mdb, 3), (mdb, 5), (own, 5), three tables each
    ranking_rows = [t.rows for t in found[0::3]]
    assert ranking_rows[0][0][0] == "none + mdb3" and len(ranking_rows[0]) == 1
    assert ranking_rows[1][0][0] == "none + mdb5" and len(ranking_rows[1]) == 1
    assert ranking_rows[2][0][0] == "none + own5" and len(ranking_rows[2]) == 1


def test_cpu_only_note_also_covers_combined_devices_of_one_kind():
    cpu_only = page([srow(device="cpu+cpu")])
    assert 'class="muted">Devices: only CPU' in cpu_only
    mixed = page([srow(device="cpu+gpu")])
    assert "only CPU" not in mixed


def test_cpu_only_note_is_not_shown_without_any_device():
    assert "only CPU" not in page([srow(device="")])


def test_sections_are_joined_without_filler():
    html = report.render({"a": [srow()], "b": [srow(dataset="own")]}, {"b": [crow()]})
    assert "XX" not in html
    assert "XX" not in page([srow(device="gpu")])
    assert "XX" not in report.render({})


def test_the_empty_page_points_to_stickler_eval():
    assert "<code>stickler eval</code>" in report.render({})


def test_the_page_declares_charset_viewport_and_color_scheme():
    html = page([srow()])
    assert '<meta charset="utf-8">' in html
    assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in html
    assert '<meta name="color-scheme" content="light dark">' in html
    assert html.startswith("<!doctype html>") and "<title>Stickler report</title>" in html


def test_corrected_table_columns_and_number_formats():
    html = report.render({"own": [srow(dataset="own")]}, {"own": [crow(), crow(cls="SD")]})
    corrected = tables(html)[-1]
    assert corrected.headers == [
        "Pipeline",
        "Class",
        "Measured F1",
        "Corrected F1",
        "95 % interval",
        "Unclear either way",
        "Spots ref / model",
        "Unclear",
    ]
    assert corrected.header_classes == ["l", "l", "", "", "l", "l", "l", ""]
    assert corrected.rows[0] == [
        "none+adtof",
        "macro",
        "0.770",
        "0.820",
        "0.790–0.850",
        "0.800–0.840",
        "50 / 40",
        "6",
    ]
    assert corrected.rows[1][:2] == ["none+adtof", "SD"]


def test_every_corrected_config_gets_its_own_table_after_the_results():
    html = report.render({"a": [srow()]}, {"a": [crow(pipeline="p1")], "b": [crow(pipeline="p2")]})
    found = tables(html)
    assert [t.rows[0][0] for t in found[3:]] == ["p1", "p2"]


def write_csv(path, header: str, line: str) -> None:
    path.write_bytes((header + "\r\n" + line + "\r\n").encode("utf-8"))


def test_summary_csv_keeps_the_device_and_reads_utf8(tmp_path):
    path = tmp_path / "summary.csv"
    write_csv(
        path,
        "dataset,separator,transcriber,scheme,tracks,errors,micro_f1,macro_f1,device",
        'mdb,none,adtof,5,3,0,0.5,0.4,"GPU – Ünï"',
    )
    (row,) = report.read_summary(path)
    assert row["device"] == "GPU – Ünï"


def test_summary_csv_quoted_fields_keep_their_line_breaks(tmp_path):
    path = tmp_path / "summary.csv"
    write_csv(
        path,
        "dataset,separator,transcriber,scheme,tracks,errors,micro_f1,macro_f1,device",
        'mdb,none,adtof,5,3,0,0.5,0.4,"a\r\nb"',
    )
    (row,) = report.read_summary(path)
    assert row["device"] == "a\r\nb"


def test_corrected_csv_reads_utf8_and_keeps_quoted_line_breaks(tmp_path):
    path = tmp_path / "corrected.csv"
    header = "pipeline,class,measured,corrected,low,high,bound_low,bound_high,n_ref,n_est,unclear"
    write_csv(path, header, '"Ünï\r\nx",macro,0.1,0.2,0.3,0.4,0.5,0.6,7,8,9')
    (row,) = report.read_corrected(path)
    assert row["pipeline"] == "Ünï\r\nx"
    assert (row["n_ref"], row["n_est"], row["unclear"]) == (7, 8, 9)
    assert row["bound_high"] == 0.6


def test_summary_round_trips_through_a_csv_written_by_the_csv_module(tmp_path):
    path = tmp_path / "summary.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(srow()))
        writer.writeheader()
        writer.writerow(srow(device="cpu"))
    (row,) = report.read_summary(path)
    assert row["device"] == "cpu" and row["peak_rss_mb"] == 2048.0 and row["tracks"] == 20
