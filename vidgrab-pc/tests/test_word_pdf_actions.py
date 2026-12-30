from test_editor import app  # noqa: F401
import pymupdf
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QMessageBox

from vidgrab import editor_bridge as eb
from vidgrab.word_frame import WordEditorPage


def page(app, monkeypatch):
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda *a: True))
    p = WordEditorPage()
    p.resize(1300, 800)
    p.show()
    app.processEvents()
    p.canvas.setFocus()
    return p, p.canvas


def write_doc(p, c):
    p.command.emit("style", "h1")
    c.type_text("Chapter One")
    c.enter()
    c.type_text("Hello from the editor")


def test_create_pdf_with_bookmarks(app, monkeypatch, tmp_path):
    p, c = page(app, monkeypatch)
    write_doc(p, c)
    out = tmp_path / "a.pdf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(out), "")))
    p.pdf_tab.prefs["view_result"] = False
    p.pdf_tab.cmd("create_pdf", dict(p.pdf_tab.prefs))
    d = pymupdf.open(out)
    assert "Hello from the editor" in d[0].get_text()
    assert d.get_toc() and d.get_toc()[0][1] == "Chapter One"


def test_create_pdf_with_password_and_lock(app, monkeypatch, tmp_path):
    p, c = page(app, monkeypatch)
    write_doc(p, c)
    out = tmp_path / "b.pdf"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(out), "")))
    prefs = {**p.pdf_tab.prefs, "open_password": "open-sesame", "restrict": True, "permissions_password": "owner-pw", "allow_copying": False}
    p.command.emit("create_pdf", prefs)
    d = pymupdf.open(out)
    assert d.needs_pass
    assert d.authenticate("open-sesame")
    assert not (d.permissions & pymupdf.PDF_PERM_COPY)


def test_merge_to_pdf_one_file_each(app, monkeypatch, tmp_path):
    p, c = page(app, monkeypatch)
    c.set_recipients(["Name"], [["Abebe"], ["Sara"]])
    c.type_text("Dear ")
    c.insert_field("Name")
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(tmp_path)))
    p.command.emit("merge_to_pdf", dict(p.pdf_tab.prefs))
    files = sorted(tmp_path.glob("*.pdf"))
    assert [f.name for f in files] == ["001 Abebe.pdf", "002 Sara.pdf"]
    assert "Dear Sara" in pymupdf.open(files[1])[0].get_text()
    assert p.pdf_tab.w["merge_to_pdf"].isEnabled()


def test_import_pdf_comments(app, monkeypatch, tmp_path):
    p, c = page(app, monkeypatch)
    c.type_text("The quick brown fox")
    src = pymupdf.open()
    pg = src.new_page()
    pg.insert_text((72, 100), "The quick brown fox", fontsize=12)
    rect = pg.search_for("quick")[0]
    a = pg.add_highlight_annot(rect)
    a.set_info(content="Check this word", title="Reviewer")
    a.update()
    f = tmp_path / "r.pdf"
    src.save(f)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(f), "")))
    p.command.emit("import_pdf_comments", None)
    notes = eb.comment_ranges(c.doc)
    assert len(notes) == 1 and "Check this word" in notes[0][2]
    assert c.doc.toPlainText()[notes[0][0]:notes[0][1]] == "quick"
