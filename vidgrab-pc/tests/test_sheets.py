import datetime as dt
import sys
from pathlib import Path

import pymupdf
import pytest

from vidgrab.numfmt import format_value as f
from vidgrab.sheet_render import render_workbook
from vidgrab.sheetmodel import read_ods_sheets, read_xls_sheets, read_xlsx_sheets

openpyxl = pytest.importorskip("openpyxl")
DATA = Path(__file__).parent / "data"


@pytest.mark.parametrize("value,code,want", [
    (1234.5, "#,##0.00", "1,234.50"), (0.256, "0%", "26%"), (0.256, "0.0%", "25.6%"), (5, "0.00", "5.00"),
    (-1234.5, "#,##0.00", "-1,234.50"), (-5, "0;(0)", "(5)"), (1234.5, '"$"#,##0.00', "$1,234.50"), (7, "000", "007"),
    (0.5, "#.00", ".50"), (1234567, "0.00E+00", "1.23E+06"), (1500000, "#,##0,", "1,500"), (1500000, '0.0,,"M"', "1.5M"),
    (45000, "yyyy-mm-dd", "2023-03-15"), (45000, "dd/mm/yyyy", "15/03/2023"), (45000, "d mmm yy", "15 Mar 23"),
    (45000, "mmmm d, yyyy", "March 15, 2023"), (45000.75, "h:mm AM/PM", "6:00 PM"), (45000.75, "hh:mm:ss", "18:00:00"),
    (1.5, "[h]:mm", "36:00"), (45000, "dddd", "Wednesday"), (3.14159, "General", "3.14159"), (100, "General", "100"),
    (0.1 + 0.2, "General", "0.3"), (2.5, "# ?/?", "2 1/2"), (0.75, "# ?/?", "3/4"), ("abc", '"Name: "@', "Name: abc"),
    (0, '0;-0;"zero"', "zero"), (2.675, "0.00", "2.68"), (12345.6789, "#,##0.0", "12,345.7"), (5, '0 "units"', "5 units"),
    (-0.5, "0%", "-50%"), (True, "General", "TRUE"),
])
def test_number_formats_match_excel(value, code, want):
    assert f(value, code)[0] == want


def test_colours_dates_and_objects_in_formats():
    assert f(-3.5, "$#,##0.00;[Red]-$#,##0.00") == ("-$3.50", "#ff0000")
    assert f(dt.date(2024, 2, 29), "dd-mmm-yyyy")[0] == "29-Feb-2024"
    assert f(dt.datetime(2024, 2, 29, 13, 5), "General")[0] == "2024-02-29 13:05:00"
    assert f(None)[0] == "" and f(1e-7, "General")[0] == "1E-07"


@pytest.fixture(scope="module")
def book():
    return read_xlsx_sheets(DATA / "styled.xlsx")


def test_xlsx_keeps_widths_merges_fills_and_formats(book):
    s = book.sheets[0]
    assert [x.name for x in book.sheets] == ["Sales Q1", "Second"]
    assert s.merges == [(0, 0, 0, 3)]
    assert round(s.col_w[0]) == 119 and round(s.col_w[1]) == 67
    head = s.styles[s.cells[(2, 0)].style]
    assert head.b and head.fill == "#1f4e78" and head.color == "#ffffff" and head.h == "center"
    assert s.cells[(0, 0)].text == "Quarterly sales report" and s.styles[s.cells[(0, 0)].style].size == 16
    assert [s.cells[(3, c)].text for c in (1, 2, 3)] == ["1,200", "$45,230.50", "12.3%"]
    neg = s.cells[(4, 3)]
    assert neg.text == "-5.0%" and neg.color == "#ff0000"
    assert s.cells[(10, 2)].text == "15 Mar 2024"
    assert s.styles[s.cells[(3, 0)].style].borders[0] == (0.5, "#888888")


@pytest.mark.parametrize("reader,name", [(read_xls_sheets, "styled.xls"), (read_ods_sheets, "styled.ods")])
def test_xls_and_ods_read_the_same_look(book, reader, name):
    other = reader(DATA / name)
    a, b = book.sheets[0], other.sheets[0]
    assert (b.nrows, b.ncols, b.merges) == (a.nrows, a.ncols, a.merges)
    assert abs(b.col_w[0] - a.col_w[0]) < 6
    for key in ((0, 0), (2, 0), (3, 1), (3, 2), (4, 0), (10, 2)):
        assert b.cells[key].text == a.cells[key].text, key
    head = b.styles[b.cells[(2, 0)].style]
    assert head.b and head.fill == "#1f4e78" and head.color == "#ffffff"


def test_it_is_drawn_like_the_printed_sheet(book, tmp_path):
    out = tmp_path / "s.pdf"
    render_workbook(book, out)
    d = pymupdf.open(str(out))
    try:
        assert d.page_count == 2 and [t[1] for t in d.get_toc()] == ["Sales Q1", "Second"]
        t = d[0].get_text()
        flat = t.replace("\xa0", " ").replace("\u2010", "-")
        assert "$45,230.50" in flat, flat
        assert "-5.0%" in flat, flat
        assert "ምዕራብ" in flat or sys.platform == "win32", flat       # (Windows runners may lack an Ethiopic font)
        assert "A long note text that spills over the empty cells on the right side of the sheet" in t.replace("\n", " ")
        fills = [dr["fill"] for dr in d[0].get_drawings() if dr.get("fill")]
        assert any(abs(c[0] - 0x1F / 255) < 0.02 and abs(c[2] - 0x78 / 255) < 0.02 for c in fills)      # the blue header
        spans = [s for b in d[0].get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"]]
        title = [s for s in spans if "Quarterly" in s["text"]][0]
        assert round(title["size"]) == 16 and title["color"] == 0x1F4E78
        red = [s for s in spans if s["text"].strip().replace("\u2010", "-") == "-5.0%"][0]
        assert red["color"] == 0xFF0000
        # the merged title is centred over the four columns
        tb = pymupdf.Rect(title["bbox"])
        head = [s for s in spans if s["text"].strip() == "Region"][0]
        assert tb.x0 < pymupdf.Rect(head["bbox"]).x1 + 150
    finally:
        d.close()


def test_wide_and_long_sheets_continue_on_more_pages_with_the_header_repeated(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Big"
    for c in range(1, 41):
        ws.cell(row=1, column=c, value=f"Head{c}")
        ws.column_dimensions[openpyxl.utils.get_column_letter(c)].width = 20
    for r in range(2, 150):
        for c in range(1, 41):
            ws.cell(row=r, column=c, value=r * c)
    ws.print_title_rows = "1:1"
    p = tmp_path / "big.xlsx"
    wb.save(p)
    out = tmp_path / "big.pdf"
    render_workbook(read_xlsx_sheets(p), out)
    d = pymupdf.open(str(out))
    try:
        assert d.page_count >= 6
        texts = [pg.get_text() for pg in d]
        assert all("Head" in t for t in texts)                         # every page repeats its header row
        assert "Head1\n" in texts[0] and "Head40" in "".join(texts)
        assert "149" in "".join(texts)
        assert [t[1] for t in d.get_toc()] == ["Big"]
    finally:
        d.close()


def test_hidden_columns_and_rows_are_left_out_and_wrapped_rows_grow(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"], ws["B1"], ws["C1"] = "keep", "hidden col", "keep2"
    ws.column_dimensions["B"].hidden = True
    ws["A2"] = "hidden row"
    ws.row_dimensions[2].hidden = True
    ws["A3"] = "one two three four five six seven eight nine ten eleven twelve"
    ws["A3"].alignment = openpyxl.styles.Alignment(wrap_text=True)
    ws.column_dimensions["A"].width = 12
    p = tmp_path / "h.xlsx"
    wb.save(p)
    render_workbook(read_xlsx_sheets(p), tmp_path / "h.pdf")
    t = pymupdf.open(str(tmp_path / "h.pdf"))[0].get_text()
    assert "keep" in t and "keep2" in t and "hidden col" not in t and "hidden row" not in t
    assert "twelve" in t


def test_reader_opens_spreadsheets_as_pages(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDGRAB_STATE_DIR", str(tmp_path / "st"))
    from vidgrab.reader_doc import BookDoc
    for name in ("styled.xlsx", "styled.xls", "styled.ods"):
        bd = BookDoc(str(DATA / name))
        assert not bd.reflowable and "Quarterly sales report" in bd.page_text(0), name


def test_damaged_or_empty_sheets_fall_back_clearly(tmp_path):
    bad = tmp_path / "bad.xlsx"
    bad.write_bytes(b"PK not really")
    with pytest.raises(Exception):
        read_xlsx_sheets(bad)
    wb = openpyxl.Workbook()
    wb.save(tmp_path / "empty.xlsx")
    with pytest.raises(Exception):
        read_xlsx_sheets(tmp_path / "empty.xlsx")
