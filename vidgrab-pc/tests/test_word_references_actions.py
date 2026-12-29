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
