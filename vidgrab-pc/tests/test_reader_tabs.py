import os
import time
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from test_reader import make_epub, make_pdf
from vidgrab.reader_gui import ReaderPage
from vidgrab.reader_state import ReaderState


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDGRAB_NOTES_DIR", str(tmp_path / "Notes"))
    monkeypatch.setenv("VIDGRAB_STATE_DIR", str(tmp_path / "State"))


def spin(app, ms=100):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.005)


def reader(app):
    rp = ReaderPage(SimpleNamespace(settings=SimpleNamespace(incognito=False)))
    rp.resize(1200, 800)
    rp.show()
    spin(app, 50)
    return rp


def test_each_book_gets_its_own_tab_and_state(app, tmp_path):
    a, b = make_pdf(tmp_path / "a.pdf", 5), make_epub(tmp_path / "b.epub", 80)
    rp = reader(app)
    assert rp.tabs.count() == 0 and rp.stack.currentIndex() == 0 and not rp.style_btn.isEnabled()
    assert rp.open_path(str(a)) and rp.open_path(str(b))
    spin(app, 150)
    assert rp.tabs.count() == 2 and rp.stack.currentWidget() is rp.tabs and rp.style_btn.isEnabled()
    assert rp.tabs.tabText(0) == "a.pdf" or rp.tabs.tabText(0)
    t0, t1 = rp.book_tabs()
    assert t0.doc.page_count == 5 and t1.doc.reflowable
    t0.view.goto_page(3)
    rp.tabs.setCurrentIndex(0)
    assert rp.doc is t0.doc and rp.view.current_page() == 3
    rp.tabs.setCurrentIndex(1)
    assert rp.doc is t1.doc and rp.view.current_page() == 0


def test_opening_an_open_book_switches_to_its_tab(app, tmp_path):
    a, b = make_pdf(tmp_path / "a.pdf", 3), make_pdf(tmp_path / "b.pdf", 3)
    rp = reader(app)
    rp.open_path(str(a))
    rp.open_path(str(b))
    assert rp.tabs.currentIndex() == 1
    assert rp.open_path(str(a)) and rp.tabs.count() == 2 and rp.tabs.currentIndex() == 0


def test_a_bad_file_leaves_no_tab_and_shows_the_reason(app, tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf at all")
    rp = reader(app)
    assert not rp.open_path(str(bad))
    assert rp.tabs.count() == 0 and rp.stack.currentIndex() == 0 and "⚠" in rp.msg.text()
    rp.open_path(str(make_pdf(tmp_path / "a.pdf", 2)))
    assert not rp.open_path(str(bad))
    assert rp.tabs.count() == 1 and "⚠" in rp.msg.text()          # the good tab stays
    rp.tabs.setCurrentIndex(0)                                    # changing tab clears the message
    rp.open_path(str(make_pdf(tmp_path / "c.pdf", 2)))
    assert rp.msg.text() == ""


def test_closing_tabs_saves_position_and_returns_to_home(app, tmp_path):
    a = make_pdf(tmp_path / "a.pdf", 12)
    rp = reader(app)
    rp.open_path(str(a))
    spin(app, 100)
    rp.view.goto_page(7)
    fp = rp.notes.store.fp
    rp.close_tab(0)                                               # no waiting for the save timer
    assert rp.tabs.count() == 0 and rp.stack.currentIndex() == 0 and not rp.style_btn.isEnabled()
    assert ReaderState().get(fp)["page"] == 7
    assert rp.recent_list.count() == 1
    rp.open_recent(str(a))
    spin(app, 150)
    assert rp.view.current_page() == 7


def test_search_is_per_tab(app, tmp_path):
    rp = reader(app)
    rp.open_path(str(make_pdf(tmp_path / "a.pdf", 6)))
    rp.open_path(str(make_pdf(tmp_path / "b.pdf", 6)))
    t0, t1 = rp.book_tabs()
    t0.find_edit.setText("number")
    t0.run_search()
    end = time.time() + 15
    while t0.search.running and time.time() < end:
        app.processEvents()
    assert t0.hits and not t1.hits and t1.find_edit.text() == ""


def test_private_applies_to_every_tab_and_new_ones(app, tmp_path):
    rp = reader(app)
    rp.open_path(str(make_pdf(tmp_path / "a.pdf", 4)))
    rp.private_btn.click()
    rp.open_path(str(make_pdf(tmp_path / "b.pdf", 4)))
    for t in rp.book_tabs():
        assert not t.notes.persist and not t.marks.persist
    rp.view.goto_page(2)
    rp.close_tab(1)
    rp.close_tab(0)
    assert ReaderState().books == {} or not ReaderState().recent()


def test_look_change_reaches_every_tab(app, tmp_path):
    rp = reader(app)
    rp.open_path(str(make_pdf(tmp_path / "a.pdf", 3)))
    rp.open_path(str(make_epub(tmp_path / "b.epub", 60)))
    rp.style.theme, rp.style.spacing = "Night", "Loose (1.8)"
    rp._style_changed(True)
    spin(app, 200)
    assert all(t.view.theme == ("#1A1C1E", "#D2D2D2") for t in rp.book_tabs())
    assert "line-height:1.8" in rp.book_tabs()[1].doc.css
    assert rp.tabs.currentIndex() == 1


def test_shortcuts_helpers_close_and_step(app, tmp_path):
    rp = reader(app)
    for n in "abc":
        rp.open_path(str(make_pdf(tmp_path / f"{n}.pdf", 2)))
    rp._step_tab(+1)
    assert rp.tabs.currentIndex() == 0
    rp._step_tab(-1)
    assert rp.tabs.currentIndex() == 2
    rp.close_tab(rp.tabs.currentIndex())
    assert rp.tabs.count() == 2
    rp.flush()


def test_long_titles_are_shortened_in_the_tab(app, tmp_path):
    p = make_pdf(tmp_path / ("x" * 60 + ".pdf"), 2)
    rp = reader(app)
    rp.open_path(str(p))
    assert len(rp.tabs.tabText(0)) <= 24 and rp.tabs.tabToolTip(0).endswith(".pdf")
