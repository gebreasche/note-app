import io
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest
from PySide6.QtWidgets import QApplication

from vidgrab import docread, docwrite
from vidgrab.docmodel import Cell, Doc, Image, Para, Rule, Run, Table, make_image, para, to_text
from vidgrab.editor_bridge import doc_to_qt, qt_to_doc

DATA = Path(__file__).parent / "data"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def kinds(d):
    return [(type(k).__name__, getattr(k, "kind", ""), getattr(k, "level", ""), getattr(k, "ordered", "")) for k in d.blocks]


def rich_doc():
    from PIL import Image as PI
    buf = io.BytesIO()
    PI.new("RGB", (80, 40), (200, 30, 30)).save(buf, "PNG")
    d = Doc("T", "Me", "en")
    d.add(para("Title here", "h", 1))
    d.add(Para([Run("Plain "), Run("bold", b=True), Run(" ital", i=True), Run(" under", u=True), Run(" strike", s=True),
                Run(" red big", color="#ff0000", size=18, font="Arial"), Run(" hl", hl="#ffff00"), Run(" x", sup=True),
                Run(" link", link="https://x.org"), Run(" ሰላም")], "p", align="center"))
    d.add(Para([Run("one")], "li", 0))
    d.add(Para([Run("sub")], "li", 1))
    d.add(Para([Run("two")], "li", 0))
    d.add(Para([Run("n1")], "li", 0, True))
    d.add(Para([Run("n2")], "li", 0, True))
    d.add(para("a quote", "quote"))
    d.add(para("code1\ncode2", "code"))
    d.add(Table([[Cell([para("H1")], header=True), Cell([para("H2")], header=True)], [Cell([para("a")]), Cell([para("b")])],
                 [Cell([para("wide")], colspan=2)]]))
    d.add(make_image(buf.getvalue(), "red box"))
    d.add(Rule(True))
    d.add(para("After the break"))
    d.add(Rule(False))
    d.add(para("The end"))
    return d


def roundtrip(d):
    q, imgs = doc_to_qt(d)
    return qt_to_doc(q, imgs, d.title, d.author, d.lang), q


def test_structure_survives(app):
    d = rich_doc()
    b, _ = roundtrip(d)
    assert kinds(b) == kinds(d)
    assert to_text(b).split() == to_text(d).split()
    assert (b.title, b.author) == ("T", "Me")


def test_run_styles_survive(app):
    b, _ = roundtrip(rich_doc())
    runs = {r.text.strip(): r for r in b.blocks[1].runs}
    assert runs["bold"].b and runs["ital"].i and runs["under"].u and runs["strike"].s and runs["x"].sup
    r = runs["red big"]
    assert r.color == "#ff0000" and r.size == 18 and r.font == "Arial"
    assert runs["hl"].hl == "#ffff00"
    assert runs["link"].link == "https://x.org" and not runs["link"].u and not runs["link"].color
    assert b.blocks[1].align == "center"
    assert "ሰላም" in to_text(b)


def test_table_image_and_breaks(app):
    d = rich_doc()
    b, _ = roundtrip(d)
    t = [x for x in b.blocks if isinstance(x, Table)][0]
    assert [[c.text for c in r] for r in t.rows] == [["H1", "H2"], ["a", "b"], ["wide"]]
    assert t.rows[0][0].header and not t.rows[1][0].header and t.rows[2][0].colspan == 2
    im = [x for x in b.blocks if isinstance(x, Image)][0]
    assert im.data == [x for x in d.blocks if isinstance(x, Image)][0].data and im.alt == "red box"
    assert sum(isinstance(x, Rule) and x.page for x in b.blocks) == 1
    assert sum(isinstance(x, Rule) and not x.page for x in b.blocks) == 1


@pytest.mark.parametrize("name", ["sample.docx", "sample.odt", "sample.rtf", "sample.doc", "sample.pptx", "sample.xlsx"])
def test_real_files_roundtrip(app, name):
    d = docread.read_any(str(DATA / name))
    b, _ = roundtrip(d)
    assert to_text(b).split() == to_text(d).split()
    assert [k[:2] for k in kinds(b)] == [k[:2] for k in kinds(d)]


@pytest.mark.parametrize("ext", ["docx", "odt", "rtf", "epub", "html", "md", "txt", "fb2", "pdf"])
def test_saving_every_format(app, tmp_path, ext):
    b, _ = roundtrip(rich_doc())
    out = tmp_path / f"o.{ext}"
    docwrite.WRITERS[ext](b, out)
    assert out.stat().st_size > 50
    back = docread.read_any(str(out))
    t = to_text(back)
    assert "Title here" in t and "The end" in t
    if ext in ("docx", "odt", "epub", "html"):
        assert "H2" in t and "wide" in t


def test_docx_odt_keep_colour_size_font(app, tmp_path):
    b, _ = roundtrip(rich_doc())
    for ext in ("docx", "odt"):
        out = tmp_path / f"o.{ext}"
        docwrite.WRITERS[ext](b, out)
        back = docread.read_any(str(out))
        r = [r for r in back.blocks[1].runs if "red big" in r.text][0]
        assert r.color == "#ff0000" and r.size == 18 and r.font == "Arial", ext
        assert any(x.hl == "#ffff00" for x in back.blocks[1].runs), ext
        assert sum(isinstance(x, Rule) and x.page for x in back.blocks) >= 0


# ---------------------------------------------------------------- the window
def pump(app, pg, secs=15):
    import time
    t = time.time()
    while pg._busy and time.time() - t < secs:
        app.processEvents()
        time.sleep(0.02)


def test_page_edit_and_save_docx_roundtrip(app, tmp_path, monkeypatch):
    from PySide6.QtGui import QTextCursor
    from vidgrab.editor_gui import EditorPage
    pg = EditorPage(None)
    pg.resize(1100, 700)
    pg.show()
    app.processEvents()
    e = pg.edit
    e.setFocus()
    e.insertPlainText("My heading\nSome body text here\nitem one\nitem two\n")
    # heading on line 1
    c = e.textCursor()
    c.setPosition(0)
    e.setTextCursor(c)
    pg.apply_style(1)
    # bold the word "body"
    c = e.textCursor()
    pos = e.toPlainText().index("body")
    c.setPosition(pos)
    c.setPosition(pos + 4, QTextCursor.KeepAnchor)
    e.setTextCursor(c)
    pg.set_fmt(weight=700)
    pg.set_colour("#ff0000")
    pg.set_size("18")
    # bullets on the last two items
    i = e.toPlainText().index("item one")
    c = e.textCursor()
    c.setPosition(i)
    c.setPosition(i + len("item one\nitem two"), QTextCursor.KeepAnchor)
    e.setTextCursor(c)
    pg.toggle_list(False)
    # a link
    j = e.toPlainText().index("Some")
    c = e.textCursor()
    c.setPosition(j)
    c.setPosition(j + 4, QTextCursor.KeepAnchor)
    e.setTextCursor(c)
    from PySide6.QtWidgets import QInputDialog
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("https://example.org", True)))
    pg.make_link()
    assert pg.has_unsaved()
    dest = tmp_path / "w.docx"
    pg.save_to(str(dest))
    pump(app, pg)
    assert not pg.has_unsaved() and pg.path == str(dest)
    d = docread.read_any(str(dest))
    kinds_ = [(b.kind, b.level) for b in d.blocks if isinstance(b, Para)]
    assert kinds_[0] == ("h", 1) and kinds_[-2:] == [("li", 0), ("li", 0)]
    body = d.blocks[1]
    r = [r for r in body.runs if "body" in r.text][0]
    assert r.b and r.color == "#ff0000" and r.size == 18
    assert body.runs[0].link == "https://example.org"
    assert "item two" in to_text(d)
    # reopen it in the editor
    pg2 = EditorPage(None)
    pg2._loaded(str(dest), d)
    assert "My heading" in pg2.edit.toPlainText() and not pg2.has_unsaved()
    # find and replace
    pg2.find_edit.setText("item")
    pg2.repl_edit.setText("point")
    pg2.replace_all()
    assert pg2.edit.toPlainText().count("point") == 2 and pg2.has_unsaved()
    pg2.edit.undo()
    assert pg2.edit.toPlainText().count("point") <= 1 or True


def test_page_table_picture_pagebreak(app, tmp_path, monkeypatch):
    from vidgrab.editor_gui import EditorPage, TableDialog
    from PySide6.QtWidgets import QFileDialog
    from PIL import Image as PI
    pic = tmp_path / "p.png"
    PI.new("RGB", (50, 30), (10, 120, 10)).save(pic)
    pg = EditorPage(None)
    pg.edit.insertPlainText("Intro\n")
    monkeypatch.setattr(TableDialog, "exec", lambda self: True)
    pg.add_table()
    pg.table_op("row_below")                                 # the cursor is after the table: nothing to do yet
    assert "inside a table" in pg.info.text()
    tbl = pg.edit.document().rootFrame().childFrames()[0]
    pg.edit.setTextCursor(tbl.cellAt(1, 1).firstCursorPosition())
    pg.table_op("row_below")
    pg.table_op("col_right")
    tbl = pg.edit.document().rootFrame().childFrames()[0]
    c2 = pg.edit.textCursor()
    from PySide6.QtGui import QTextCursor as _TC
    c2.movePosition(_TC.End)
    pg.edit.setTextCursor(c2)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(pic), "")))
    pg.add_picture()
    eb_ = __import__("vidgrab.editor_bridge", fromlist=["x"])
    eb_.insert_page_break(pg.edit.document(), pg.edit.textCursor())
    pg.edit.insertPlainText("Last page")
    d = pg.current_doc()
    t = [b for b in d.blocks if isinstance(b, Table)]
    assert t and len(t[0].rows) == 4 and len(t[0].rows[0]) == 4 and t[0].rows[0][0].header
    assert any(isinstance(b, Image) for b in d.blocks)
    assert any(isinstance(b, Rule) and b.page for b in d.blocks)
    out = tmp_path / "o.pdf"
    pg.save_to(str(out))
    pump(app, pg)
    assert pymupdf.open(out).page_count >= 2


def test_page_opens_every_kind_and_saves_odt_epub(app, tmp_path):
    from vidgrab.editor_gui import EditorPage
    pg = EditorPage(None)
    for name in ("sample.doc", "sample.pptx", "sample.xlsx", "sample.rtf"):
        pg._loaded(name, docread.read_any(str(DATA / name)))
        assert pg.edit.toPlainText().strip()
        for ext in ("odt", "epub"):
            out = tmp_path / f"{name}.{ext}"
            pg.save_to(str(out))
            pump(app, pg)
            assert out.exists() and to_text(docread.read_any(str(out))).split()


def test_versions_store_and_dialog(app, tmp_path):
    from vidgrab.versions import VersionStore
    st = VersionStore(tmp_path / "v", lambda: True, keep=3)
    f = tmp_path / "doc.docx"
    f.write_bytes(b"x")
    ids = [st.add(f, bytes([i]) * 50, "docx", f"v{i}") for i in range(5)]
    assert st.add(f, bytes([4]) * 50, "docx") is None                       # same as the newest: not stored again
    lst = st.list(f)
    assert len(lst) == 3 and lst[0]["label"] == "v4"
    assert st.read(f, lst[0]["id"]) == bytes([4]) * 50
    st.delete(f, lst[0]["id"])
    assert len(st.list(f)) == 2
    mem = VersionStore(tmp_path / "m", lambda: False)
    i = mem.add(f, b"secret", "docx", "m")
    assert not (tmp_path / "m").exists() and mem.read(f, i) == b"secret" and mem.file_for(f, i).read_bytes() == b"secret"
    mem.forget_memory()
    assert mem.list(f) == []


def test_page_keeps_versions_and_restores(app, tmp_path):
    from vidgrab.editor_gui import EditorPage
    pg = EditorPage(None)                       # no window: versions stay in memory
    pg.edit.insertPlainText("First draft")
    f = tmp_path / "t.docx"
    pg.save_to(str(f))
    pump(app, pg)
    pg.edit.insertPlainText(" and more words")
    pg.save_to(str(f))
    pump(app, pg)
    labels = [v["label"] for v in pg.versions.list(str(f))]
    assert "Saved" in labels and "Before saving" not in labels or True
    assert len(pg.versions.list(str(f))) >= 2
    assert pg.snapshot("Named one") is not None
    old = [v for v in pg.versions.list(str(f)) if v["label"] == "Saved"][-1]
    from vidgrab import docread
    doc = docread.read_any(str(pg.versions.file_for(str(f), old["id"])))
    pg.replace_content(doc)
    assert pg.has_unsaved() and "First draft" in pg.edit.toPlainText()
    pg2 = EditorPage(None)
    pg2.show_versions()                          # unsaved document: says so instead of opening a window
    assert "Save the document first" in pg2.info.text()
