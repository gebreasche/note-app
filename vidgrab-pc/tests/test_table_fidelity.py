"""Table shading, widths, lines, padding, merged cells, paragraph lines and footer fields survive reading and every writer."""
import zipfile

from test_editor import app          # noqa: F401
from vidgrab import editor_bridge as eb
from vidgrab.docmodel import Cell, Doc, Para, Run, Table, to_html
from vidgrab.docread import read_any, read_document
from vidgrab.docwrite import write_docx, write_epub, write_odt, write_rtf


def _doc():
    line = (1.5, "#c55a11")
    banner = Cell([Para([Run("Banner", color="#ffffff")], align="center")], 2, fill="#1f3864", valign="center",
                  borders={"t": None, "l": None, "b": None, "r": None}, pad=(8.0, 10.0, 8.0, 10.0))
    left_bar = Cell([Para([Run("Emphasis")])], 1, fill="#fbe5d6", borders={"t": None, "l": (3.0, "#c55a11"), "b": None, "r": None})
    tall = Cell([Para([Run("Tall")])], 1)
    tall.rowspan = 2
    under = Cell([Para([Run("")])], 1)
    under.vmerge = True
    t1 = Table([[banner], [Cell([Para([Run("x")])], 2)]], widths=[100.0, 200.0], heights=[30.0, 0.0])
    t2 = Table([[left_bar, Cell([Para([Run("b")])])], [tall, Cell([Para([Run("c")])])], [under, Cell([Para([Run("d")])])]], widths=[150.0, 150.0])
    t2.borders = False
    heading = Para([Run("Heading")], "h", 1, fmt={"bdr": {"b": (1.0, "#2e74b5", 2.0)}, "shade": "#eeeeee"})
    d = Doc(blocks=[heading, t1, t2, Para([Run("Styled", b=True, size=26.0, color="#1f4e79")])])
    d.footer = [Para([Run("Page "), Run("1", field="PAGE")], align="center")]
    d.page = {"w": 595.3, "h": 841.9, "ml": 72.0, "mr": 72.0, "mt": 72.0, "mb": 72.0}
    return d


def _tables(d):
    return [b for b in d.blocks if isinstance(b, Table)]


def _check(d, table_lines=True, spans=True):
    t1, t2 = _tables(d)
    c = t1.rows[0][0]
    assert c.fill == "#1f3864" and c.valign == "center" and (c.colspan == 2 or not spans)
    assert c.borders and all(v is None for v in c.borders.values())
    assert c.pad and abs(c.pad[1] - 10.0) < 0.2
    assert t1.widths and abs(sum(t1.widths) - 300.0) < 1.0
    e = t2.rows[0][0]
    assert e.fill == "#fbe5d6" and e.borders["l"] and abs(e.borders["l"][0] - 3.0) < 0.3 and e.borders["l"][1] == "#c55a11"
    assert t2.rows[1][0].rowspan == 2 and t2.rows[2][0].vmerge
    assert not table_lines or t2.borders is False       # (ODT keeps lines per cell, not per table)
    h = d.blocks[0]
    assert h.fmt.get("bdr", {}).get("b") and h.fmt.get("shade") == "#eeeeee"


def test_docx_round_trip(tmp_path):
    write_docx(_doc(), str(tmp_path / "t.docx"))
    d = read_document(str(tmp_path / "t.docx"))
    _check(d)
    assert [(r.text, r.field) for r in d.footer[0].runs][-1] == ("1", "PAGE")


def test_odt_round_trip(tmp_path):
    write_odt(_doc(), str(tmp_path / "t.odt"))
    d = read_document(str(tmp_path / "t.odt"))
    _check(d, False)
    r = d.blocks[-1].runs[0]                           # (table style names must not shadow text styles)
    assert (r.b, r.size, r.color) == (True, 26.0, "#1f4e79")
    assert d.page["w"] > 590 and any(r.field == "PAGE" for r in d.footer[0].runs)


def test_editor_round_trip(app):
    q, imgs = eb.doc_to_qt(_doc())
    _check(eb.qt_to_doc(q, imgs))


def test_rtf_has_shading_widths_and_merges(tmp_path):
    write_rtf(_doc(), str(tmp_path / "t.rtf"))
    s = (tmp_path / "t.rtf").read_text("ascii", "replace")
    assert "\\clcbpat" in s and "\\clvmgf" in s and "\\clvmrg" in s and "\\clvertalc" in s and "\\cellx6000" in s
    assert "\\brdrb\\brdrs" in s                       # the heading's line


def test_html_and_epub_carry_the_look(tmp_path):
    h = to_html(_doc(), fmt=True)
    assert "background-color:#1f3864" in h and "rowspan=\"2\"" in h and "border-bottom:1pt solid #2e74b5" in h
    write_epub(_doc(), str(tmp_path / "t.epub"))
    with zipfile.ZipFile(tmp_path / "t.epub") as z:
        assert any("#1f3864" in z.read(n).decode("utf8", "ignore") for n in z.namelist() if n.endswith("xhtml"))


def test_footer_field_without_stored_result(tmp_path):
    p = tmp_path / "f.docx"
    write_docx(_doc(), str(p))
    with zipfile.ZipFile(p) as z:
        names = {n: z.read(n) for n in z.namelist()}
    foot = next(n for n in names if "footer" in n and n.endswith(".xml") and b"PAGE" in names[n])
    import re
    x = names[foot].decode()
    x = re.sub(r'(<w:fldChar w:fldCharType="separate"/></w:r>)<w:r>.*?</w:r>(<w:r><w:fldChar w:fldCharType="end"/>)', r"\1\2", x, flags=re.S)
    names[foot] = x.encode()
    with zipfile.ZipFile(p, "w") as z:
        for n, b in names.items():
            z.writestr(n, b)
    d = read_document(str(p))
    assert any(r.field == "PAGE" for pp in d.footer for r in pp.runs)


def test_rtf_reader_round_trip(tmp_path):
    write_rtf(_doc(), str(tmp_path / "t.rtf"))
    d = read_any(str(tmp_path / "t.rtf"))
    _check(d, False, spans=False)      # (RTF has no column grid: a lone full-width row cannot show its split)
    assert any(r.field == "PAGE" for p in d.footer for r in p.runs)


def test_epub_reader_round_trip(tmp_path):
    write_epub(_doc(), str(tmp_path / "t.epub"))
    d = read_any(str(tmp_path / "t.epub"))
    ts = _tables(d)
    assert ts[0].rows[0][0].fill == "#1f3864"
    assert any(c.rowspan == 2 for row in ts[1].rows for c in row)
    assert ts[0].widths and abs(sum(ts[0].widths) - 300.0) < 2.0
    assert d.blocks[0].fmt.get("bdr", {}).get("b")


def test_header_footer_run_styles_survive(tmp_path):
    d = _doc()
    d.footer = [Para([Run("Page ", color="#c55a11", size=8.0, b=True), Run("1", field="PAGE", color="#c55a11", size=8.0)], align="center")]
    for writer, name in ((write_docx, "s.docx"), (write_odt, "s.odt")):
        writer(d, str(tmp_path / name))
        r = read_document(str(tmp_path / name)).footer[0].runs[0]
        assert r.color == "#c55a11" and r.size == 8.0 and r.b, name
