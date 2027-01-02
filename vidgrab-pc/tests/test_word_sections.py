from test_editor import app  # noqa: F401
from vidgrab.word_frame import WordEditorPage


def page(app):
    p = WordEditorPage()
    p.resize(1300, 800)
    p.show()
    return p


def build(p, kind, cols=1):
    c = p.canvas
    c.clear()
    c.set_columns(cols)
    c.cur.insertText("First section")
    c.do("break", kind)
    c.cur.insertText("Second section")
    c._fit()
    return c


def test_break_kinds_start_pages_correctly(app):
    p = page(app)
    assert build(p, "next").npages() == 2
    assert build(p, "continuous").npages() == 1
    assert build(p, "odd").npages() == 3          # page 2 would be even, so one blank page is added
    assert build(p, "even").npages() == 2


def test_section_kind_survives_docx(app, tmp_path):
    from vidgrab import docread, docwrite
    p = page(app)
    for kind in ("odd", "continuous"):
        c = build(p, kind)
        f = tmp_path / f"{kind}.docx"
        docwrite.write_docx(c.to_model("t"), str(f))
        back = docread.read_document(str(f))
        assert any(getattr(b, "sect", "") == kind for b in back.blocks)


def test_column_break(app, tmp_path):
    from vidgrab import docread, docwrite
    p = page(app)
    c = build(p, "column", 2)
    assert c.npages() == 1 and len(c.starts()) == 2         # the second section starts in the second column of the same page
    f = tmp_path / "col.docx"
    docwrite.write_docx(c.to_model("t"), str(f))
    back = docread.read_document(str(f))
    assert any(getattr(b, "sect", "") == "column" for b in back.blocks)
    assert build(p, "column").npages() == 2                  # in a single column it acts as a page break
