import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest
from PySide6.QtWidgets import QApplication

from vidgrab.reader_doc import BookDoc


def book(path, with_toc=False, headings=True):
    d = pymupdf.open()
    for i in range(12):
        pg = d.new_page(width=430, height=660)
        pg.insert_text((40, 40), "Running header", fontsize=9)
        y = 90
        if headings and i % 4 == 0:
            pg.insert_text((40, y), f"Chapter {i // 4 + 1}", fontsize=24, fontname="hebo")
            y += 40
        for k in range(12):
            pg.insert_text((40, y + k * 18), "Some ordinary body text on this line of the page.", fontsize=11)
    if with_toc:
        d.set_toc([[1, "Real", 1]])
    d.save(path)
    d.close()


def test_headings_are_found(tmp_path):
    f = tmp_path / "b.pdf"
    book(f)
    d = BookDoc(str(f))
    try:
        assert d.outline() == []
        g = d.guess_outline()
        assert [(o.title, o.page) for o in g] == [("Chapter 1", 0), ("Chapter 2", 4), ("Chapter 3", 8)]
        assert all(o.level == 1 for o in g)
    finally:
        d.close()


def test_no_headings_gives_nothing(tmp_path):
    f = tmp_path / "n.pdf"
    book(f, headings=False)
    d = BookDoc(str(f))
    try:
        assert d.guess_outline() == []
    finally:
        d.close()


def test_stop_returns_nothing(tmp_path):
    f = tmp_path / "b.pdf"
    book(f)
    d = BookDoc(str(f))
    try:
        assert d.guess_outline(should_stop=lambda: True) == []
    finally:
        d.close()


def test_panel_button_fills_the_contents(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDGRAB_STATE_DIR", str(tmp_path / "s"))
    monkeypatch.setenv("VIDGRAB_NOTES_DIR", str(tmp_path / "n"))
    app = QApplication.instance() or QApplication([])
    from vidgrab.reader_gui import ReaderPage

    class Win:
        def statusBar(self):
            return None
    f = tmp_path / "b.pdf"
    book(f)
    page = ReaderPage(None)
    page.open_path(str(f))
    tab = page.tabs.currentWidget()
    assert not tab.toc.isVisible() or tab.toc.topLevelItemCount() == 0
    assert not tab.toc_make.isHidden()
    tab.make_toc()
    assert tab.toc.topLevelItemCount() == 3
    assert tab.toc_make.isHidden()
    page.shutdown()
