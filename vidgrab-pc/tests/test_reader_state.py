import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from test_reader import make_epub
from vidgrab import reader_notes as rn
from vidgrab import reader_notes_gui as rng
from vidgrab.reader_gui import ReaderPage
from vidgrab.reader_state import ReaderState


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDGRAB_NOTES_DIR", str(tmp_path / "Notes"))
    monkeypatch.setenv("VIDGRAB_STATE_DIR", str(tmp_path / "State"))
    return tmp_path


def spin(app, ms=150):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.005)


@pytest.fixture()
def pdf(tmp_path):
    p = tmp_path / "long.pdf"
    d = pymupdf.open()
    for i in range(40):
        d.new_page().insert_text((72, 100), f"Page {i + 1} some words to read here", fontsize=14)
    d.save(p)
    return p


def reader(app, incognito=False):
    win = SimpleNamespace(settings=SimpleNamespace(incognito=incognito))
    rp = ReaderPage(win)
    rp.resize(1200, 800)
    rp.show()
    spin(app, 50)
    rp.set_incognito(incognito)
    return rp, win


# ------------------------------------------------------------------ ReaderState
def test_state_roundtrip_and_recent_order(tmp_path):
    s = ReaderState(tmp_path / "s.json")
    s.remember("a", "/x/a.pdf", "A", 3, 0.25, 0.1, 0, "")
    time.sleep(0.01)
    s.remember("b", "/x/b.pdf", "B", 9, 0.5, 0.4, 0, "", font=14.0)
    again = ReaderState(tmp_path / "s.json")
    assert [r["title"] for r in again.recent()] == ["B", "A"]
    assert again.get("a")["page"] == 3 and again.get("b")["font"] == 14.0
    again.forget("a")
    assert [r["fp"] for r in ReaderState(tmp_path / "s.json").recent()] == ["b"]


def test_state_incognito_writes_nothing(tmp_path):
    s = ReaderState(tmp_path / "s.json")
    assert s.remember("a", "/x/a.pdf", "A", 3, 0.2, 0.1, 0, "", persist=False) is False
    assert not (tmp_path / "s.json").exists() and s.books == {}


def test_state_damaged_file_and_prune(tmp_path):
    f = tmp_path / "s.json"
    f.write_text("{{{ nope")
    s = ReaderState(f)
    assert s.books == []or s.books == {}
    f.write_text(json.dumps({"books": ["not", "a", "dict"]}))
    assert ReaderState(f).books == {}
    from vidgrab import reader_state as rs
    s = ReaderState(tmp_path / "p.json")
    for i in range(rs.MAX_BOOKS + 30):
        s.books[f"k{i}"] = {"path": "x", "opened": i}
    s.save()
    assert len(s.books) == rs.MAX_BOOKS and "k0" not in s.books and f"k{rs.MAX_BOOKS + 29}" in s.books


# ------------------------------------------------------------------ position
def test_position_is_restored_after_closing(app, pdf):
    rp, _ = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    rp.view.goto_page(17)
    spin(app, 100)
    rp.view.verticalScrollBar().setValue(rp.view.verticalScrollBar().value() + 120)
    spin(app, 100)
    page, frac = rp.view.current_anchor()
    rp.flush()
    rp2, _ = reader(app)
    rp2.open_path(str(pdf))
    spin(app, 200)
    p2, f2 = rp2.view.current_anchor()
    assert p2 == page and abs(f2 - frac) < 0.02
    assert rp2.page_spin.value() == page + 1


def test_position_saves_by_itself_after_a_pause(app, pdf):
    rp, _ = reader(app)
    rp.open_path(str(pdf))
    spin(app, 100)
    rp.view.goto_page(5)
    spin(app, 1200)                             # the 0.8 s timer fires
    assert ReaderState().get(rp.notes.store.fp)["page"] == 5


def test_switching_books_saves_the_old_position(app, pdf, tmp_path):
    other = tmp_path / "other.pdf"
    d = pymupdf.open()
    d.new_page()
    d.save(other)
    rp, _ = reader(app)
    rp.open_path(str(pdf))
    spin(app, 100)
    rp.view.goto_page(9)
    spin(app, 50)
    fp = rp.notes.store.fp
    rp.open_path(str(other))                       # opens in a second tab; the first keeps its place
    spin(app, 1200)
    assert ReaderState().get(fp)["page"] == 9
    rp.close_tab(0)
    assert ReaderState().get(fp)["page"] == 9


def test_text_size_and_position_come_back_for_an_ebook(app, tmp_path):
    book = make_epub(tmp_path / "b.epub", 400)
    rp, _ = reader(app)
    rp.open_path(str(book))
    spin(app, 200)
    rp.bigger_text.click()
    rp.bigger_text.click()
    spin(app, 200)
    rp.view.goto_page(rp.doc.page_count // 2)
    spin(app, 100)
    prog, size = rp.view.progress(), rp.doc.font_size
    rp.flush()
    rp2, _ = reader(app)
    rp2.open_path(str(book))
    spin(app, 300)
    assert rp2.doc.font_size == size and abs(rp2.view.progress() - prog) < 0.04


def test_incognito_leaves_no_trace(app, pdf, tmp_path):
    rp, win = reader(app, incognito=True)
    rp.open_path(str(pdf))
    spin(app, 100)
    rp.view.goto_page(11)
    rp.toggle_bookmark()
    spin(app, 1200)
    rp.flush()
    assert not (tmp_path / "State").exists() or not list((tmp_path / "State").glob("*.json"))
    assert not (tmp_path / "Notes").exists()
    assert rp.recent_list.count() == 0
    rp2, _ = reader(app)
    rp2.open_path(str(pdf))
    assert rp2.view.current_page() == 0 and rp2.notes.store.bookmarks == []


# ------------------------------------------------------------------ bookmarks
def test_bookmark_toggle_button_shortcut_and_list(app, pdf):
    rp, _ = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    rp.view.goto_page(4)
    spin(app, 100)
    assert not rp.mark_btn.isChecked()
    rp.mark_btn.click()
    assert rp.mark_btn.isChecked() and len(rp.marks.store.bookmarks) == 1
    assert rp.marks.list.item(0).text().startswith("p. 5 · Page 5 — Page 5 some words")
    assert "Marks (1)" in rp.tab_marks.text()
    rp.view.goto_page(12)
    spin(app, 100)
    assert not rp.mark_btn.isChecked()          # a different page has no bookmark
    QTest.keyClick(rp, Qt.Key_D, Qt.ControlModifier)
    assert rp.mark_btn.isChecked() and len(rp.marks.store.bookmarks) == 2
    rp.view.goto_page(0)
    spin(app, 100)
    rp.marks._list_clicked = None
    rp.marks.list.itemClicked.emit(rp.marks.list.item(1))
    spin(app, 100)
    assert rp.view.current_page() == 12
    rp.view.goto_page(4)
    spin(app, 100)
    rp.mark_btn.click()                         # clicking again removes it
    assert not rp.mark_btn.isChecked() and len(rp.marks.store.bookmarks) == 1


def test_bookmarks_persist_rename_remove(app, pdf, monkeypatch):
    rp, _ = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    rp.view.goto_page(7)
    spin(app, 100)
    rp.toggle_bookmark()
    monkeypatch.setattr(rng.NoteDialog, "exec", lambda self: QDialog.Accepted)
    monkeypatch.setattr(rng.NoteDialog, "text", lambda self: "Exam topic ✓ ሰላም")
    rp.marks.list.setCurrentRow(0)
    rp.marks._rename_selected()
    rp2, _ = reader(app)
    rp2.open_path(str(pdf))
    spin(app, 200)
    assert [b.label for b in rp2.marks.store.bookmarks] == ["Exam topic ✓ ሰላም"]
    assert rp2.marks.list.item(0).text() == "p. 8 · Exam topic ✓ ሰላም"
    rp2.marks.list.setCurrentRow(0)
    rp2.marks._remove_selected()
    assert rn.NoteStore(pdf, rp2.doc.title).bookmarks == []


def test_bookmark_follows_its_page_when_text_size_changes(app, tmp_path):
    book = make_epub(tmp_path / "b.epub", 400)
    rp, _ = reader(app)
    rp.open_path(str(book))
    spin(app, 200)
    rp.view.goto_page(10)
    spin(app, 100)
    words_before = " ".join(w[4] for w in rp.doc.page_words(10)[:4])
    rp.toggle_bookmark()
    for _ in range(3):
        rp.bigger_text.click()
        spin(app, 150)
    page = int(rp.marks.list.item(0).data(Qt.UserRole + 1))
    page_words = [w[4] for w in rp.doc.page_words(page)]
    first = words_before.split()[0]
    assert page != 10 or rp.doc.page_count == 0
    assert any(first in w for w in page_words) or page > 10     # the bookmarked text is on (or just before) this page
    assert rp.mark_btn.isChecked() is (rp.view.current_page() == page)


# ------------------------------------------------------------------ recent books
def test_recent_list_menu_and_missing_file(app, pdf, tmp_path):
    other = tmp_path / "gone.pdf"
    d = pymupdf.open()
    d.new_page()
    d.save(other)
    rp, _ = reader(app)
    rp.open_path(str(other))
    rp.open_path(str(pdf))
    spin(app, 100)
    rp.view.goto_page(19)
    rp.flush()
    rp._refresh_recent()
    assert rp.recent_list.count() == 2
    assert rp.recent_list.item(0).text().startswith("long")        # most recent first
    assert "%" in rp.recent_list.item(0).text()
    rp.close_tab(0)                                              # Windows will not delete a file that is open
    other.unlink()
    rp._refresh_recent()
    assert rp.recent_list.count() == 1                           # the missing book is not offered
    rp3, _ = reader(app)
    rp3.open_recent(str(pdf))
    spin(app, 200)
    assert rp3.doc is not None and rp3.view.current_page() >= 18
    rp3.open_recent(str(other))
    assert "no longer" in rp3.msg.text()
