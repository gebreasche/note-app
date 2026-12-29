from test_editor import app  # noqa: F401
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QDialog, QInputDialog

from vidgrab import editor_bridge as eb, editor_refs as er
from vidgrab.word_frame import WordEditorPage


def page(app):
    p = WordEditorPage()
    p.resize(1300, 800)
    p.show()
    app.processEvents()
    p.canvas.setFocus()
    return p, p.canvas


def outline(p, c):
    p.command.emit("style", "h1")
    c.type_text("Intro")
    c.enter()
    c.type_text("Body text here")
    c.enter()
    p.command.emit("style", "h1")
    c.type_text("Second")
    c.enter()
    c.type_text("More")


def test_table_of_contents_lists_headings(app):
    p, c = page(app)
    outline(p, c)
    c.cur.setPosition(0)
    p.command.emit("toc", "auto1")
    text = c.doc.toPlainText()
    assert text.count("Intro") == 2 and text.count("Second") == 2
    assert er._region(c.doc, "toc")
    p.command.emit("toc_remove", None)
    assert not er._region(c.doc, "toc")
    assert c.doc.toPlainText().count("Intro") == 1


def test_footnote_and_endnote(app, monkeypatch):
    p, c = page(app)
    c.type_text("Word")
    monkeypatch.setattr(QInputDialog, "getMultiLineText", staticmethod(lambda *a, **k: ("my note", True)))
    p.command.emit("footnote", None)
    p.command.emit("endnote", None)
    assert [m[2] for m in er.note_marks(c.doc)] == ["my note"]
    assert [m[2] for m in er.note_marks(c.doc, True)] == ["my note"]
    c.cur.setPosition(0)
    p.command.emit("note_go", "next_footnote")
    assert c.cur.position() > 0
    model = c.to_model("t")
    assert any(r.foot for b in model.blocks for r in getattr(b, "runs", []))


def test_caption_and_cross_reference_and_figures(app, monkeypatch):
    p, c = page(app)
    c.type_text("Picture")

    class D:
        def __init__(self, *a, **k):
            from PySide6.QtWidgets import QComboBox, QLineEdit
            self.label, self.text, self.below = QComboBox(), QLineEdit(), QComboBox()
            self.label.setEditable(True)
            self.label.setEditText("Figure")
            self.text.setText("A cat")
            self.below.addItems(["Below", "Above"])

        def setWindowTitle(self, *_):
            pass

        def exec(self):
            return 1

        def result_values(self):
            return "Figure", "A cat", True
    monkeypatch.setattr("vidgrab.editor_refs_gui.CaptionDialog", D)
    p.command.emit("insert_caption", None)
    assert "Figure 1" in c.doc.toPlainText()
    p.command.emit("figures_table", None)
    assert c.doc.toPlainText().count("A cat") == 2


def test_sources_citation_bibliography(app, monkeypatch):
    p, c = page(app)
    c.type_text("Claim ")
    c.sources.append({"id": "S1", "author": "Smith, John", "title": "A Book", "year": "2020", "publisher": "P", "type": "Book"})
    p.command.emit("citation", "S1")
    assert "Smith" in c.doc.toPlainText()
    p.command.emit("citation_style", "IEEE")
    c.enter()
    p.command.emit("bibliography", "Bibliography")
    assert "A Book" in c.doc.toPlainText()
    p.references._fill_citations(p.references.cite_menu)
    assert p.references.cite_menu.actions()[0].text().endswith("A Book")


def test_footnote_text_sits_at_the_foot_of_its_page(app, monkeypatch):
    from PySide6.QtGui import QImage, QPainter
    p, c = page(app)
    c.type_text("Mark")
    monkeypatch.setattr(QInputDialog, "getMultiLineText", staticmethod(lambda *a, **k: ("NOTE TEXT " * 30, True)))
    p.command.emit("footnote", None)
    heights = c.note_heights()
    assert len(heights) == 1 and list(heights.values())[0] > 20
    for _ in range(80):
        c.enter()
    c.type_text("end")
    assert len(c.starts()) >= 2
    w, h = c.page_px_at(1.0)
    img = QImage(int(w), int(h), QImage.Format_RGB32)
    img.fill(0xffffff)
    pt = QPainter(img)
    c.draw_text(pt, 0, 0, 0, 1.0)
    pt.end()
    dark = [y for y in range(int(h * 0.80), int(h)) if any(img.pixelColor(x, y).lightness() < 140 for x in range(60, int(w) - 60, 3))]
    assert dark, "no footnote text near the bottom of page 1"


def fake_dialog(monkeypatch, values):
    """Auto-accept the small dialogs of Mark Entry / Mark Citation: fill the first line edits with values."""
    from PySide6.QtWidgets import QLineEdit

    def run(self):
        edits = self.findChildren(QLineEdit)
        for e, v in zip(edits, values):
            if v is not None:
                e.setText(v)
        return 1
    monkeypatch.setattr(QDialog, "exec", run)


def test_index_marks_build_and_save(app, monkeypatch, tmp_path):
    from PySide6.QtGui import QTextCursor
    from vidgrab import docread, docwrite
    p, c = page(app)
    c.type_text("apple pie")
    c.enter()
    c.type_text("banana apple")
    fake_dialog(monkeypatch, ["Apples", "pie"])
    c.cur.setPosition(0)
    c.cur.setPosition(5, QTextCursor.KeepAnchor)
    p.command.emit("mark_entry", None)
    fake_dialog(monkeypatch, ["Apples", ""])
    c.cur.setPosition(c.doc.characterCount() - 6)
    c.cur.setPosition(c.doc.characterCount() - 1, QTextCursor.KeepAnchor)
    p.command.emit("mark_entry", None)
    c.cur.setPosition(c.doc.characterCount() - 1)
    c.enter()
    p.command.emit("insert_index", None)
    text = c.doc.toPlainText()
    assert "Apples, 1" in text and "pie, 1" in text
    out = tmp_path / "i.docx"
    docwrite.write_docx(c.to_model("t"), str(out))
    back = docread.read_document(str(out))
    assert any(r.xe == "Apples|pie|idx" for b in back.blocks for r in getattr(b, "runs", []))


def test_table_of_authorities(app, monkeypatch):
    from PySide6.QtGui import QTextCursor
    p, c = page(app)
    c.type_text("Smith v. Jones")
    fake_dialog(monkeypatch, ["Smith v. Jones, 12 U.S. 3", "Smith"])
    c.cur.setPosition(0)
    c.cur.setPosition(14, QTextCursor.KeepAnchor)
    p.command.emit("mark_citation", None)
    c.cur.setPosition(c.doc.characterCount() - 1)
    c.enter()
    p.command.emit("insert_toa", "")
    text = c.doc.toPlainText()
    assert "Cases" in text and "Smith v. Jones, 12 U.S. 3" in text
    p.command.emit("update_toa", None)
    assert c.doc.toPlainText().count("Cases") == 1
