import os
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from test_reader import make_epub
from vidgrab import reader_notes as rn
from vidgrab import reader_notes_gui as rng
from vidgrab.reader_gui import ReaderPage


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def notes_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDGRAB_NOTES_DIR", str(tmp_path / "Notes"))
    return tmp_path / "Notes"


def spin(app, ms=150):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.005)


@pytest.fixture()
def pdf(tmp_path):
    p = tmp_path / "study.pdf"
    d = pymupdf.open()
    for i in range(3):
        pg = d.new_page()
        pg.insert_text((72, 100), f"Page {i + 1}: Knowledge is power and study is the path.", fontsize=14)
        pg.insert_text((72, 130), "Second line of the book goes here today.", fontsize=14)
    d.save(p)
    return p


def reader(app, win=None):
    rp = ReaderPage(win)
    rp.resize(1200, 800)
    rp.show()
    spin(app, 50)
    return rp


def word_center(rp, page, k):
    w = rp.doc.page_words(page)[k]
    r = rp.view.page_rect(page)
    z = rp.view.zoom
    return QPoint(int(r.x() + (w[0] + w[2]) / 2 * z), int(r.y() + (w[1] + w[3]) / 2 * z))


def drag(app, rp, page, a, b):
    vp = rp.view.viewport()
    QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, word_center(rp, page, a))
    pb = word_center(rp, page, b)
    QTest.mouseMove(vp, QPoint(pb.x() - 20, pb.y()))
    QTest.mouseMove(vp, pb)
    QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, pb)
    spin(app, 50)


def test_drag_selects_words_and_shows_bar(app, pdf):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    drag(app, rp, 0, 2, 5)                      # "Knowledge is power and"
    assert rp.view.selected_text() == "Knowledge is power and"
    assert rp.notes.bar.isVisible() and not rp.notes.bar.del_btn.isVisible()
    # the bar stays inside the window
    assert rp.view.viewport().rect().contains(rp.notes.bar.geometry())


def test_drag_backwards_and_across_lines(app, pdf):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    words = rp.doc.page_words(0)
    second = next(i for i, w in enumerate(words) if w[4] == "Second")
    drag(app, rp, 0, second + 1, 8)             # from the second line back up to the first
    text = rp.view.selected_text()
    assert text.startswith("study") or "path." in text
    assert text.endswith("Second line")
    assert len(rp.view.selection_rects()) == 2


def test_plain_click_clears_selection_and_escape_too(app, pdf):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    drag(app, rp, 0, 3, 5)
    QTest.mouseClick(rp.view.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(5, 400))
    assert rp.view.sel is None and not rp.notes.bar.isVisible()
    drag(app, rp, 0, 3, 5)
    QTest.keyClick(rp.view, Qt.Key_Escape)
    assert rp.view.sel is None and not rp.notes.bar.isVisible()


def test_double_click_selects_one_word_and_copy_works(app, pdf):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    QTest.mouseDClick(rp.view.viewport(), Qt.LeftButton, Qt.NoModifier, word_center(rp, 0, 2))
    spin(app, 50)
    assert rp.view.selected_text() == "Knowledge"
    QGuiApplication.clipboard().clear()
    QTest.keyClick(rp.view, Qt.Key_C, Qt.ControlModifier)
    assert QGuiApplication.clipboard().text() == "Knowledge"


def test_highlight_is_created_saved_painted_and_comes_back(app, pdf, notes_folder):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    drag(app, rp, 0, 2, 5)
    rp.notes.bar.swatches["Green"].click()
    spin(app, 100)
    items = rp.notes.store.items
    assert len(items) == 1 and items[0].color == "Green" and items[0].text == "Knowledge is power and"
    assert rp.view.sel is None and not rp.notes.bar.isVisible()
    assert rp.notes.list.count() == 1 and "Notes (1)" in rp.tab_notes.text()
    files = list(notes_folder.glob("*.json"))
    assert len(files) == 1
    # painted: a green-ish pixel over the highlighted word
    spin(app, 200)
    img = rp.view.viewport().grab().toImage()
    c = img.pixelColor(word_center(rp, 0, 3) + QPoint(0, 6))
    assert c.green() > c.blue() + 30 and c.green() > 150, c.getRgb()
    # a new reader on the same file shows it again
    rp2 = reader(app)
    rp2.open_path(str(pdf))
    assert len(rp2.notes.store.items) == 1 and rp2.view.ann_marks[0]


def test_click_highlight_edit_colour_note_delete(app, pdf, monkeypatch):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    drag(app, rp, 0, 2, 5)
    rp.notes.bar.swatches["Yellow"].click()
    spin(app, 200)
    QTest.mouseClick(rp.view.viewport(), Qt.LeftButton, Qt.NoModifier, word_center(rp, 0, 4))
    spin(app, 50)
    assert rp.notes.bar.isVisible() and rp.notes.bar.del_btn.isVisible()
    rp.notes.bar.swatches["Pink"].click()
    assert rp.notes.store.items[0].color == "Pink"
    # note
    monkeypatch.setattr(rng.NoteDialog, "exec", lambda self: QDialog.Accepted)
    monkeypatch.setattr(rng.NoteDialog, "text", lambda self: "Remember this ✓ ሰላም")
    QTest.mouseClick(rp.view.viewport(), Qt.LeftButton, Qt.NoModifier, word_center(rp, 0, 4))
    rp.notes.bar.note_btn.click()
    assert rp.notes.store.items[0].note == "Remember this ✓ ሰላም"
    assert "📝 Remember this" in rp.notes.list.item(0).text()
    # delete
    QTest.mouseClick(rp.view.viewport(), Qt.LeftButton, Qt.NoModifier, word_center(rp, 0, 4))
    rp.notes.bar.del_btn.click()
    assert rp.notes.store.items == [] and rp.view.ann_marks == {} and rp.notes.list.count() == 0


def test_note_button_on_new_selection_creates_highlight_with_note(app, pdf, monkeypatch):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    monkeypatch.setattr(rng.NoteDialog, "exec", lambda self: QDialog.Accepted)
    monkeypatch.setattr(rng.NoteDialog, "text", lambda self: "my note")
    drag(app, rp, 1, 3, 5)
    rp.notes.bar.note_btn.click()
    a = rp.notes.store.items[0]
    assert a.page == 1 and a.note == "my note" and a.color == rn.DEFAULT_COLOR


def test_cancelled_note_keeps_highlight_without_note(app, pdf, monkeypatch):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    monkeypatch.setattr(rng.NoteDialog, "exec", lambda self: QDialog.Rejected)
    drag(app, rp, 0, 3, 5)
    rp.notes.bar.note_btn.click()
    assert len(rp.notes.store.items) == 1 and rp.notes.store.items[0].note == ""


def test_list_click_jumps_to_highlight(app, pdf):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    rp.view.goto_page(2)
    spin(app, 200)
    drag(app, rp, 2, 3, 5)
    rp.notes.bar.swatches["Blue"].click()
    rp.view.goto_page(0)
    spin(app, 100)
    rp.notes._list_clicked(rp.notes.list.item(0))
    spin(app, 100)
    assert rp.view.current_page() == 2


def test_incognito_does_not_save(app, pdf, notes_folder):
    win = SimpleNamespace(settings=SimpleNamespace(incognito=False))
    rp = reader(app, win)
    rp.set_incognito(True)
    rp.open_path(str(pdf))
    spin(app, 200)
    drag(app, rp, 0, 3, 5)
    rp.notes.bar.swatches["Yellow"].click()
    assert len(rp.notes.store.items) == 1 and not notes_folder.exists()
    assert "Incognito" in rp.notes.status.text()
    # turning it off does not save what was made in secret
    rp.set_incognito(False)
    drag(app, rp, 0, 8, 10)
    rp.notes.bar.swatches["Pink"].click()
    saved = rn.NoteStore(pdf, rp.doc.title)
    assert [a.color for a in saved.items] == ["Pink"]


def test_highlight_stays_on_its_words_when_text_size_changes(app, tmp_path):
    rp = reader(app)
    assert rp.open_path(str(make_epub(tmp_path / "b.epub", 300)))
    spin(app, 200)
    rp.view.goto_page(6)
    spin(app, 300)
    page = rp.view.current_page()
    drag(app, rp, page, 10, 13)
    expect = rp.view.selected_text()
    rp.notes.bar.swatches["Orange"].click()
    for _ in range(3):
        rp.bigger_text.click()
        spin(app, 200)
    ann = rp.notes.store.items[0]
    res = rp.notes._resolved[ann.id]
    assert res, "highlight lost after changing the text size"
    p = min(res)
    ws = rp.doc.page_words(p)
    r0 = res[p][0]
    got = " ".join(w[4] for w in ws if abs(w[1] - r0[1]) < 2 and w[0] >= r0[0] - 1 and w[2] <= r0[2] + 1)
    assert got and got.split()[0] == expect.split()[0]
    assert rp.view.ann_marks.get(p)


def test_reader_incognito_is_separate_from_the_app_one(app, pdf, notes_folder):
    win = SimpleNamespace(settings=SimpleNamespace(incognito=True))      # app-wide Incognito ON ...
    rp = reader(app, win)
    assert not rp.private and not rp.private_btn.isChecked()             # ... Reader still OFF by default
    rp.open_path(str(pdf))
    spin(app, 200)
    drag(app, rp, 0, 3, 5)
    rp.notes.bar.swatches["Yellow"].click()
    assert notes_folder.exists()                                         # saved: the app-wide switch is ignored
    rp.private_btn.click()                                               # the Reader's own button
    assert rp.private and rp.private_btn.text().endswith("ON")
    drag(app, rp, 0, 8, 10)
    rp.notes.bar.swatches["Pink"].click()
    saved = rn.NoteStore(pdf, rp.doc.title)
    assert [a.color for a in saved.items] == ["Yellow"]                  # the Pink one stayed private
    win.settings.incognito = False                                       # app switch off does not end Reader privacy
    assert rp.private
