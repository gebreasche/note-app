"""Editor: paragraph spacing and indents, small capitals, page setup, header/footer/page numbers; saved and reopened."""
import re
import zipfile

import pymupdf
import pytest

from vidgrab import docread, docwrite, editor_bridge as eb
from vidgrab import editor_page_gui as pg
from vidgrab.docmodel import Doc, Para, Run

from test_editor import app, pump        # noqa: F401  (the shared Qt application fixture)


def _page(app):
    from vidgrab.editor_gui import EditorPage
    p = EditorPage(None)
    p.resize(1000, 700)
    p.show()
    app.processEvents()
    return p


def test_spacing_and_indents_round_trip_through_qt():
    d = Doc(blocks=[Para([Run("Hello world")], "p", 1, False, "justify", fmt={"before": 12, "after": 6, "line": 1.5, "left": 36, "first": 18})])
    q, im = eb.doc_to_qt(d)
    back = eb.qt_to_doc(q, im).blocks[0]
    assert back.fmt["line"] == 1.5 and back.fmt["left"] == 36 and back.fmt["first"] == 18 and back.fmt["before"] == 12


def test_untouched_paragraphs_carry_no_format():
    q, im = eb.doc_to_qt(Doc(blocks=[Para([Run("plain")])]))
    assert eb.qt_to_doc(q, im).blocks[0].fmt == {}


def test_small_caps_round_trip():
    q, im = eb.doc_to_qt(Doc(blocks=[Para([Run("Hello", caps="small"), Run(" and "), Run("shout", caps="all")])]))
    runs = eb.qt_to_doc(q, im).blocks[0].runs
    assert [r.caps for r in runs] == ["small", "", "all"]


def test_page_header_footer_builders():
    h, f = pg.build_header_footer("Report", "center", "Confidential", "", 6, 2)
    assert h[0].align == "center" and [r.field for r in f[1].runs] == ["", "PAGE", "", "NUMPAGES"] and f[1].align == "right"
    assert pg.parse_header_footer(h, f) == ("Report", "center", "Confidential", "", 6, 2)


def test_editor_sets_spacing_page_and_footer_and_saves_every_format(app, tmp_path, monkeypatch):
    p = _page(app)
    p.edit.insertPlainText("First paragraph of text\nSecond one")
    p.edit.selectAll()
    monkeypatch.setattr(pg.ParagraphDialog, "exec", lambda self: 1)
    monkeypatch.setattr(pg.ParagraphDialog, "result_fmt", lambda self: {"before": 10.0, "after": 10.0, "left": 20.0, "right": 0.0, "first": 15.0, "line": 2.0})
    p.paragraph_dialog()
    p.set_caps("small")
    monkeypatch.setattr(pg.PageSetupDialog, "exec", lambda self: 1)
    monkeypatch.setattr(pg.PageSetupDialog, "result_page", lambda self, old: {**old, "w": 612.0, "h": 792.0, "ml": 90.0, "mr": 90.0, "mt": 80.0, "mb": 80.0})
    p.page_setup()
    h, f = pg.build_header_footer("My header", "center", "", "", 6, 2)
    monkeypatch.setattr(pg.HeaderFooterDialog, "exec", lambda self: 1)
    monkeypatch.setattr(pg.HeaderFooterDialog, "result", lambda self: (h, f, False))
    p.header_footer()
    d = p.current_doc()
    assert d.page["w"] == 612 and d.header and d.footer
    assert d.blocks[0].fmt["line"] == 2.0 and d.blocks[0].runs[0].caps == "small"

    docx = tmp_path / "e.docx"
    docwrite.write_docx(d, str(docx))
    x = zipfile.ZipFile(docx).read("word/document.xml").decode()
    assert 'w:pgSz w:w="12240" w:h="15840"' in x and "w:smallCaps" in x and 'w:line="480"' in x and 'w:firstLine="300"' in x
    assert "PAGE" in zipfile.ZipFile(docx).read("word/footer1.xml").decode()
    back = docread.read_any(str(docx))                      # and the Editor can read its own file again
    assert back.page["w"] == 612 and back.blocks[0].fmt["line"] == 2.0 and back.blocks[0].runs[0].caps == "small"
    assert back.header[0].text.strip() == "My header" and any(r.field == "PAGE" for r in back.footer[-1].runs)
    p2 = _page(app)
    p2._loaded(str(docx), back)
    assert p2.page["w"] == 612 and p2.header and p2.current_doc().blocks[0].fmt["first"] == 15.0

    pdf = tmp_path / "e.pdf"
    docwrite.write_pdf(d, str(pdf))
    t = pymupdf.open(str(pdf))
    assert round(t[0].rect.width) == 612 and "My header" in t[0].get_text() and "Page 1 of 1" in t[0].get_text()
    odt = tmp_path / "e.odt"
    docwrite.write_odt(d, str(odt))
    z = zipfile.ZipFile(odt)
    assert 'fo:page-width="612pt"' in z.read("styles.xml").decode() and "text:page-number" in z.read("styles.xml").decode()
    assert 'fo:line-height="200%"' in z.read("content.xml").decode()
    rtf = tmp_path / "e.rtf"
    docwrite.write_rtf(d, str(rtf))
    r = rtf.read_text()
    assert "\\paperw12240" in r and "{\\header" in r and "\\scaps" in r
