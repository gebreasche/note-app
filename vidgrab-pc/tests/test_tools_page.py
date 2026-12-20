import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QWidget

from vidgrab import pdforganize as po


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def book(tmp_path):
    d = pymupdf.open()
    for i in range(5):
        d.new_page().insert_text((72, 72), f"Page {i + 1}")
    p = tmp_path / "book.pdf"
    d.save(p)
    return p


def spin(app, secs=0.3):
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def test_flow_layout_wraps(app):
    from vidgrab.widgets import FlowLayout
    w = QWidget()
    lay = FlowLayout(w, spacing=6)
    for i in range(8):
        lay.addWidget(QPushButton(f"A fairly long button {i}"))
    wide, narrow = lay.heightForWidth(3000), lay.heightForWidth(420)
    assert narrow > wide * 2 - 1                                # a narrow window wraps onto more lines
    widest = max(b.sizeHint().width() for b in w.findChildren(QPushButton))
    assert lay.minimumSize().width() <= widest + 8              # and never asks for more than its widest item
    w.resize(420, narrow)
    w.show()
    spin(app, 0.1)
    xs = {b.geometry().right() for b in w.findChildren(QPushButton)}
    assert max(xs) <= 420                                       # nothing sticks out sideways


def test_tools_menu_is_two_lines(app, tmp_path, monkeypatch):
    monkeypatch.setenv("VIDGRAB_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("VIDGRAB_NOTES_DIR", str(tmp_path / "notes"))
    from vidgrab.tools_gui import ToolsPage
    t = ToolsPage(None)
    # a window wide enough for the longer of the two lines, whatever the font size of this computer is
    need = max(sum(b.sizeHint().width() + 6 for k, b in t.btns.items() if k in grp) for grp in (
        {"convert", "cut", "merge", "chapters", "books", "bookcut", "filemerge"},
        {"organize", "markup", "protect", "editor", "compare", "access", "sync"})) + 200
    t.resize(need, 800)
    t.show()
    spin(app, 0.2)
    assert set(t.btns) == set(t.pages) and len(t.btns) == 14
    ys = sorted({b.mapTo(t, b.rect().topLeft()).y() for b in t.btns.values()})
    assert len(ys) == 2                                          # exactly two lines in a wide window
    media = {"convert", "cut", "merge", "chapters", "books", "bookcut", "filemerge"}
    top = {k for k, b in t.btns.items() if b.mapTo(t, b.rect().topLeft()).y() == ys[0]}
    assert top == media
    narrow = max(need // 2, t.minimumSizeHint().width() + 40)
    t.resize(narrow, 800)
    spin(app, 0.2)
    ys2 = {b.mapTo(t, b.rect().topLeft()).y() for b in t.btns.values()}
    assert len(ys2) > 2                                          # lines wrap onto more lines in a narrow window
    assert max(b.mapTo(t, b.rect().bottomRight()).x() for b in t.btns.values()) <= narrow
    t.show_page("compare")
    assert t.btns["compare"].isChecked() and not t.btns["convert"].isChecked()
    t.close()


def test_organise_close_file(app, book, monkeypatch):
    from vidgrab.pdforganize_gui import OrganizePage
    pg = OrganizePage(None)
    assert not pg.close_btn.isEnabled()
    pg._opened(str(book), po.load_pdf_bytes(book))
    spin(app, 0.2)
    assert pg.close_btn.isEnabled() and pg.list.count() == 5
    pg.list.item(0).setSelected(True)
    pg.delete()
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(1) or QMessageBox.No)
    pg.close_file()                                              # changed and "No": nothing happens
    assert asked and pg.list.count() == 4
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    pg.close_file()
    assert pg.list.count() == 0 and pg.sources == [] and not pg.close_btn.isEnabled()
    assert pg.info.text() == "No file opened yet" and not pg.save_btn.isEnabled()
    assert book.exists()                                         # the original is never touched


def test_markup_and_protect_close_file(app, book, monkeypatch):
    from vidgrab.pdfmarkup_gui import MarkupPage
    from vidgrab.pdfprotect_gui import ProtectPage
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    data = po.load_pdf_bytes(book)
    m = MarkupPage(None)
    m._opened(str(book), data)
    assert m.close_btn.isEnabled() and m.view.doc is not None
    m.close_file()
    assert m.view.doc is None and m.data is None and not m.close_btn.isEnabled() and not m.save_btn.isEnabled()
    p = ProtectPage(None)
    p._opened(str(book), data, False)
    p.user_pw.setText("secret")
    p.owner_pw.setText("owner")
    p.close_file()
    assert p.view.doc is None and p.data is None and p.user_pw.text() == "" and p.owner_pw.text() == ""
    assert not p.close_btn.isEnabled() and p.info.text() == "No file opened yet"
    assert book.exists()


def test_cut_pages_close_file(app, book):
    from vidgrab.pdftools_gui import BookCutPage
    pg = BookCutPage(None)
    pg.add_files([str(book)])
    spin(app, 0.4)
    assert pg.close_btn.isEnabled() and pg.preview.doc is not None
    pg.ranges.setText("1-2")
    pg.close_file()
    assert pg.path == "" and pg.preview.doc is None and pg.ranges.text() == "" and not pg.close_btn.isEnabled()
    assert pg.title.text() == "No book chosen yet" and book.exists()


def test_compare_remove_a_file(app, tmp_path):
    from vidgrab.compare_gui import ComparePage
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    a.write_text("One two three.\n")
    b.write_text("One two four.\n")
    pg = ComparePage(None)
    pg.add_files([str(a), str(b)])
    spin(app, 0.6)
    assert pg.result is not None and all(x.isEnabled() for x in pg.x_btns)
    pg.clear_slot(1)
    assert pg.paths == [str(a), ""] and pg.result is None and not pg.save_btn.isEnabled()
    assert pg.names[1].text() == "No file chosen" and not pg.x_btns[1].isEnabled() and pg.x_btns[0].isEnabled()
    assert pg.view.toPlainText() == "" and a.exists() and b.exists()


def test_accessibility_and_media_pages_close_file(app, book):
    from vidgrab.a11y_gui import AccessPage
    pg = AccessPage(None)
    pg.add_files([str(book)])
    spin(app, 0.8)
    assert pg.close_btn.isEnabled() and pg.view.toPlainText()
    pg.close_file()
    assert pg.path == "" and pg.view.toPlainText() == "" and not pg.close_btn.isEnabled() and pg.name.text() == "No file chosen"
    from vidgrab.tools_gui import ChaptersPage, CutPage
    c = CutPage(None)
    c.path = "x.mp3"
    c.close_btn.setEnabled(True)
    c.start.setText("0:01:00.000")
    c.close_file()
    assert c.path == "" and c.start.text() == "0:00:00.000" and not c.close_btn.isEnabled()
    ch = ChaptersPage(None)
    ch.path = "x.mp3"
    ch.close_btn.setEnabled(True)
    ch.table.setRowCount(3)
    ch.close_file()
    assert ch.path == "" and ch.table.rowCount() == 0 and not ch.close_btn.isEnabled()


def test_tools_page_does_not_force_a_wide_window(app, tmp_path, monkeypatch):
    """The menu and the toolbars of every tool wrap, so no page makes the window wider than a laptop screen needs."""
    monkeypatch.setenv("VIDGRAB_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("VIDGRAB_NOTES_DIR", str(tmp_path / "notes"))
    from vidgrab.tools_gui import ToolsPage
    t = ToolsPage(None)
    widest = {k: p.minimumSizeHint().width() for k, p in t.pages.items()}
    assert max(widest.values()) <= 950, widest            # it was 1100-1400 on Windows before rows wrapped
    assert t.minimumSizeHint().width() <= 950


def test_menu_texts_keep_their_ampersand(app, tmp_path, monkeypatch):
    monkeypatch.setenv("VIDGRAB_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("VIDGRAB_NOTES_DIR", str(tmp_path / "notes"))
    from vidgrab.tools_gui import ToolsPage
    t = ToolsPage(None)
    for key, shown in (("protect", "Protect & redact"), ("editor", "Write & edit")):
        assert shown in t.btns[key].text().replace("&&", "&")           # "&&" is how Qt shows a real "&"
        assert "&&" in t.btns[key].text()
