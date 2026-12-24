"""Editor references: footnotes and endnotes, captions, cross-references, contents, tables of figures, citations."""
import zipfile

from PySide6.QtGui import QTextCursor

from vidgrab import docread, docwrite, editor_bridge as eb, editor_refs as er
from vidgrab.docmodel import Doc, Para, Run
from vidgrab.editor_pages import PageEdit

from test_editor import app          # noqa: F401

SRC = [{"id": "s1", "author": "Smith, John", "year": "2020", "title": "A book", "publisher": "Press"},
       {"id": "s2", "author": "Lee, Ann; Wu, Bo", "year": "2018", "title": "Another", "publisher": "Univ"}]


def _edit(blocks, sources=None):
    e = PageEdit()
    e.resize(900, 700)
    q, im = eb.doc_to_qt(Doc(blocks=blocks))
    e.setDocument(q)
    e.sources = [dict(s) for s in (sources or [])]
    e.images = im
    return e


def _model(e):
    return eb.qt_to_doc(e.document(), e.images, "t", "", "")


def _at_end_of(e, n):
    c = QTextCursor(e.document().findBlockByNumber(n))
    c.movePosition(QTextCursor.EndOfBlock)
    e.setTextCursor(c)


def test_footnote_numbers_follow_reading_order_and_round_trip(app, tmp_path):
    e = _edit([Para([Run("First para.")]), Para([Run("Second para.")])])
    _at_end_of(e, 1)
    er.insert_note(e, "Second note.")
    _at_end_of(e, 0)
    er.insert_note(e, "First note.")
    er.insert_note(e, "An endnote.", True)
    d = _model(e)
    runs = [r for b in d.blocks for r in b.runs if r.foot]
    assert [(r.text, r.foot, r.fend) for r in runs] == [("1", "First note.", False), ("i", "An endnote.", True), ("2", "Second note.", False)]
    path = str(tmp_path / "n.docx")
    docwrite.write_docx(d, path)
    with zipfile.ZipFile(path) as z:
        assert "First note." in z.read("word/footnotes.xml").decode() and "An endnote." in z.read("word/endnotes.xml").decode()
    back = docread.read_any(path)
    got = [(r.foot, r.fend) for b in back.blocks for r in b.runs if r.foot]
    assert got == [("First note.", False), ("An endnote.", True), ("Second note.", False)]


def test_edit_note_text(app):
    e = _edit([Para([Run("Body text.")])])
    _at_end_of(e, 0)
    er.insert_note(e, "old")
    hit = er.note_at(e.document(), e.textCursor().position())
    assert hit[2] == "old"
    assert er.edit_note(e.document(), hit[0], "new")
    assert er.note_marks(e.document())[0][2] == "new"


def test_footnote_takes_room_at_the_foot_of_its_page(app):
    paras = [Para([Run(f"Paragraph {i} " + "word " * 12)]) for i in range(60)]
    e = _edit(paras)
    e.repaginate()
    before = list(e.geo.starts)
    _at_end_of(e, 20)
    er.insert_note(e, "A long footnote. " * 12)
    e.repaginate()
    page = e.geo.page_of(e.document().documentLayout().blockBoundingRect(e.document().findBlockByNumber(20)).top())
    assert e._notes and e.geo.starts[page + 1] < before[page + 1] if page + 1 < len(before) else True
    mark_y = e._notes[0][0]
    p0 = e.geo.page_of(mark_y)
    end = e.geo.starts[p0 + 1] if p0 + 1 < len(e.geo.starts) else e._doc_h
    assert end - e.geo.starts[p0] <= e.geo.th - e._notes[0][1]


def test_captions_number_themselves_and_cross_references_follow(app):
    e = _edit([Para([Run("Intro")], "h", 1), Para([Run("Text.")]), Para([Run("More text.")])])
    _at_end_of(e, 1)
    er.insert_caption(e, "Figure", "First")
    _at_end_of(e, 3)
    er.insert_caption(e, "Figure", "Second")
    texts = [b.text() for b in er.captions(e.document())]
    assert texts == ["Figure 1: First", "Figure 2: Second"]
    _at_end_of(e, 3)
    er.insert_xref(e, er.captions(e.document())[1])
    assert "Figure 2" in e.document().toPlainText()
    # a new caption in front moves the numbers and the reference
    _at_end_of(e, 0)
    er.insert_caption(e, "Figure", "Zero")
    er.update_fields(e)
    assert [b.text() for b in er.captions(e.document())] == ["Figure 1: Zero", "Figure 2: First", "Figure 3: Second"]
    assert any(b.text() == "More text.Figure 3" for b in (e.document().findBlockByNumber(i) for i in range(e.document().blockCount())))
    d = _model(e)
    refs = [r for b in d.blocks for r in b.runs if r.field.startswith("REF ")]
    assert refs and refs[0].text == "Figure 3"


def test_table_of_contents_lists_headings_with_pages_and_updates(app, tmp_path):
    blocks = [Para([Run("Chapter one")], "h", 1)] + [Para([Run("filler " * 30)]) for _ in range(40)] + \
             [Para([Run("Chapter two")], "h", 1), Para([Run("Section")], "h", 2), Para([Run("end")])]
    e = _edit(blocks)
    c = QTextCursor(e.document())
    e.setTextCursor(c)
    assert er.build_toc(e, 3) == 3
    er.update_fields(e)
    d = _model(e)
    entries = [b for b in d.blocks if b.fmt.get("toc")]
    assert len(entries) == 3 and entries[0].fmt.get("tocstart") and entries[-1].fmt.get("tocend")
    assert entries[0].runs[0].text.startswith("Chapter one") and entries[0].runs[-1].field.startswith("PAGEREF")
    assert int(entries[2].runs[-1].text) >= 2          # the sub-heading is on a later page
    # a new heading appears after regeneration
    c = QTextCursor(e.document().lastBlock())
    c.movePosition(QTextCursor.EndOfBlock)
    c.insertBlock()
    bf = c.blockFormat()
    bf.setHeadingLevel(1)
    c.setBlockFormat(bf)
    c.insertText("Chapter three")
    er.update_fields(e)
    assert len([b for b in _model(e).blocks if b.fmt.get("toc")]) == 4
    path = str(tmp_path / "t.docx")
    docwrite.write_docx(_model(e), path)
    xml = zipfile.ZipFile(path).read("word/document.xml").decode()
    assert "TOC \\o" in xml and "PAGEREF" in xml and "w:anchor" in xml
    back = docread.read_any(path)
    assert len([b for b in back.blocks if b.fmt.get("toc")]) == 4


def test_table_of_figures(app):
    e = _edit([Para([Run("Text.")]), Para([Run("Text 2.")])])
    _at_end_of(e, 0)
    er.insert_caption(e, "Figure", "Alpha")
    _at_end_of(e, 2)
    er.insert_caption(e, "Figure", "Beta")
    _at_end_of(e, 0)
    assert er.build_tof(e, "Figure") == 2
    er.update_fields(e)
    tof = [b for b in _model(e).blocks if b.fmt.get("tof")]
    assert len(tof) == 2 and tof[0].runs[0].text.startswith("Figure 1: Alpha")


def test_citation_styles_and_bibliography(app):
    assert er.format_citation(SRC[0], "APA") == "(Smith, 2020)"
    assert er.format_citation(SRC[1], "APA") == "(Lee & Wu, 2018)"
    assert er.format_citation(SRC[0], "MLA") == "(Smith)"
    assert er.format_citation(SRC[0], "Numbered", 3) == "[3]"
    assert er.format_bib(SRC[0], "APA") == "Smith, J. (2020). A book. Press."
    assert er.format_bib(SRC[1], "APA").startswith("Lee, A., & Wu, B. (2018). Another.")
    assert er.format_bib(SRC[0], "MLA") == "Smith, John. A book. Press, 2020."
    assert er.format_bib(SRC[0], "Numbered", 1).startswith("[1] J. Smith")
    e = _edit([Para([Run("Claim ")])], SRC)
    _at_end_of(e, 0)
    er.insert_citation(e, "s2", e.sources)
    er.insert_citation(e, "s1", e.sources)
    er.insert_bibliography(e, e.sources)
    text = e.document().toPlainText()
    assert "(Lee & Wu, 2018)" in text and "(Smith, 2020)" in text
    bib = [b.text() for b in er.bib_blocks(e.document())]
    assert bib[0].startswith("Lee, A.") and bib[1].startswith("Smith, J.")
    er.set_style(e.sources, "Numbered")
    er.update_fields(e)
    text = e.document().toPlainText()
    assert "[1][2]" in text and [b.text()[:3] for b in er.bib_blocks(e.document())] == ["[1]", "[2]"]


def test_sources_and_citations_survive_save(app, tmp_path):
    e = _edit([Para([Run("Claim ")])], SRC)
    _at_end_of(e, 0)
    er.insert_citation(e, "s1", e.sources)
    d = _model(e)
    d.sources = e.sources
    path = str(tmp_path / "c.docx")
    docwrite.write_docx(d, path)
    back = docread.read_any(path)
    assert [s["id"] for s in back.sources] == ["s1", "s2"]
    assert any(r.cite == "s1" for b in back.blocks for r in b.runs)


def test_odt_footnote_round_trip(app, tmp_path):
    e = _edit([Para([Run("Body.")])])
    _at_end_of(e, 0)
    er.insert_note(e, "ODT note")
    path = str(tmp_path / "n.odt")
    docwrite.write_odt(_model(e), path)
    back = docread.read_any(path)
    assert [r.foot for b in back.blocks for r in b.runs if r.foot] == ["ODT note"]


def test_endnotes_are_listed_after_the_last_paragraph(app):
    paras = [Para([Run(f"Paragraph {i} " + "word " * 12)]) for i in range(60)]
    e = _edit(paras)
    e.repaginate()
    pages = len(e.geo.starts)
    _at_end_of(e, 10)
    er.insert_note(e, "First endnote text.", True)
    _at_end_of(e, 30)
    er.insert_note(e, "Second endnote text.", True)
    e.repaginate()
    assert [x[1] for x in e._ends] == ["i", "ii"]
    assert e._doc_h > e._real_h + 20                       # the list takes room after the text
    assert not e._notes                                    # and none of them is drawn as a footnote
    img = e.viewport().grab().toImage()
    assert not img.isNull()
    # the last page really holds the list: painting it does not fail and the page count did not shrink
    e._bar.setValue(e._bar.maximum())
    assert not e.viewport().grab().toImage().isNull()
    assert len(e.geo.starts) >= pages


def test_endnote_list_moves_to_a_new_page_when_the_last_is_full(app):
    paras = [Para([Run(f"Paragraph {i} " + "word " * 12)]) for i in range(10)]
    e = _edit(paras)
    for k in range(10):
        _at_end_of(e, k)
        for _ in range(3):
            er.insert_note(e, "A long endnote. " * 40, True)
    e.repaginate()
    assert len(e.geo.starts) >= 2
    assert all(b - a <= e.geo.th + 1 for a, b in zip(e.geo.starts, e.geo.starts[1:] + [e._doc_h]))
