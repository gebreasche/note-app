import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

from test_reader_highlights import app, notes_folder, reader, spin, word_center  # noqa: F401


@pytest.fixture()
def pdf(tmp_path):
    p = tmp_path / "long.pdf"
    d = pymupdf.open()
    for i in range(4):
        pg = d.new_page(width=300, height=300)
        pg.insert_text((30, 60), f"Alpha{i} beta{i} gamma{i}", fontsize=14)
        pg.insert_text((30, 90), f"Delta{i} epsilon{i} zeta{i}", fontsize=14)
    d.save(p)
    return p


def drag_pages(rp, p0, a, p1, b):
    vp = rp.view.viewport()
    QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, word_center(rp, p0, a))
    QTest.mouseMove(vp, word_center(rp, p0, a) + QPoint(5, 0))
    QTest.mouseMove(vp, word_center(rp, p1, b))
    QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, word_center(rp, p1, b))


def both_visible(rp, app, n=2):
    rp.open_path(str(rp._pdf))
    spin(app, 200)


def test_drag_over_a_page_break(app, pdf):
    rp = reader(app)
    rp._pdf = pdf
    rp.resize(900, 1400)
    rp.open_path(str(pdf))
    spin(app, 200)
    rp.view.set_zoom(0.6)
    spin(app, 100)
    drag_pages(rp, 0, 4, 1, 1)           # "epsilon0" ... "beta1"
    spans = rp.view.spans()
    assert [s[0] for s in spans] == [0, 1]
    text = rp.view.selected_text()
    assert text.startswith("epsilon0") and text.endswith("beta1")
    assert "Alpha1" in text and "zeta0" in text
    rp.shutdown()


def test_backwards_over_a_page_break_and_copy(app, pdf):
    rp = reader(app)
    rp.resize(900, 1400)
    rp.open_path(str(pdf))
    spin(app, 200)
    rp.view.set_zoom(0.6)
    spin(app, 100)
    drag_pages(rp, 1, 1, 0, 4)
    assert rp.view.selected_text().startswith("epsilon0") and rp.view.selected_text().endswith("beta1")
    QTest.keyClick(rp.view, Qt.Key_C, Qt.ControlModifier)
    assert QGuiApplication.clipboard().text().endswith("beta1")
    QTest.keyClick(rp.view, Qt.Key_Escape)
    assert rp.view.sel is None and rp.view.spans() == []
    rp.shutdown()


def test_highlight_over_pages_makes_one_per_page(app, pdf):
    rp = reader(app)
    rp.resize(900, 1400)
    rp.open_path(str(pdf))
    spin(app, 200)
    rp.view.set_zoom(0.6)
    spin(app, 100)
    drag_pages(rp, 0, 4, 2, 1)
    assert rp.notes.bar.isVisible()
    rp.notes._color("yellow")
    pages = sorted(a.page for a in rp.notes.store.items)
    assert pages == [0, 1, 2]
    assert rp.view.sel is None
    rp.shutdown()


def test_dragging_below_the_window_scrolls_and_extends(app, pdf):
    rp = reader(app)
    rp.resize(900, 500)
    rp.open_path(str(pdf))
    spin(app, 200)
    vp = rp.view.viewport()
    start = word_center(rp, 0, 0)
    QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, start)
    QTest.mouseMove(vp, start + QPoint(5, 5))
    QTest.mouseMove(vp, QPoint(start.x(), vp.height() + 80))
    before = rp.view.verticalScrollBar().value()
    for _ in range(25):
        rp.view._autoscroll()
        spin(app, 10)
    assert rp.view.verticalScrollBar().value() > before
    assert len(rp.view.spans()) >= 2
    QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, QPoint(start.x(), vp.height() + 80))
    assert not rp.view._auto.isActive()
    rp.shutdown()
