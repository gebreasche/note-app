"""Editor page view: separate A4 sheets, margins, header/footer on every sheet, clicks and scrolling mapped onto them."""
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from vidgrab import editor_page_gui as pg
from vidgrab.editor_pages import PageGeometry

from test_editor import app          # noqa: F401  (the shared Qt application fixture)


def _page(app, w=1100, h=800, lines=120):
    from vidgrab.editor_gui import EditorPage
    p = EditorPage(None)
    p.resize(w, h)
    p.show()
    app.processEvents()
    if lines:
        p.edit.insertPlainText("\n".join(f"Line number {i} of the long test document with some words." for i in range(lines)))
        app.processEvents()
    return p


def test_default_sheet_is_a4_with_inch_margins():
    g = PageGeometry({})
    assert round(g.W / (96 / 72)) == 595 and round(g.H / (96 / 72)) == 842
    assert round(g.ml / (96 / 72)) == 72 and round(g.tw + g.ml + g.mr) == round(g.W)


def test_coordinates_round_trip_across_sheets():
    g = PageGeometry({})
    for y in (0.0, 10.0, g.th - 2, g.th + 5, 2.5 * g.th):
        vx, vy = g.doc_to_vis(30.0, y)
        dx, dy = g.vis_to_doc(vx, vy, 4)
        assert abs(dx - 30.0) < 1e-6 and abs(dy - y) < 1e-6
    # the desk between two sheets and the margins fall back to the nearest text
    _, dy = g.vis_to_doc(100, g.sheet_top(1) - 5, 4)
    assert dy <= g.th


def test_text_is_cut_into_pages_and_survives_a_resize(app):
    p = _page(app)
    n = p.edit.page_count()
    assert n >= 3
    p.resize(700, 500)
    app.processEvents()
    assert p.edit.page_count() == n and p.edit.document().pageSize().height() == pytest.approx(p.edit.geo.th)


def test_click_lands_on_the_line_drawn_there(app):
    p = _page(app)
    e = p.edit
    for off in (0, 1300):
        e._bar.setValue(off)
        app.processEvents()
        pos = QPoint(e.viewport().width() // 2 - 80, 300)
        QTest.mouseClick(e.viewport(), Qt.LeftButton, Qt.NoModifier, pos)
        app.processEvents()
        at = e.to_view(0, e.cursorRect().top() + e.verticalScrollBar().value())
        assert abs(at.y() - 300) < 30


def test_drag_selects_across_the_page_edge(app):
    p = _page(app)
    e = p.edit
    e._bar.setValue(900)
    app.processEvents()
    QTest.mousePress(e.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(300, 100))
    QTest.mouseMove(e.viewport(), QPoint(300, 500))
    QTest.mouseRelease(e.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(300, 500))
    sel = e.textCursor().selectedText()
    assert len(sel) > 200 and "\u2029" in sel


def test_keyboard_keeps_the_cursor_on_screen(app):
    p = _page(app)
    e = p.edit
    QTest.keyClick(e, Qt.Key_End, Qt.ControlModifier)
    QTest.qWait(60)
    app.processEvents()
    y = e.to_view(0, e.cursorRect().top() + e.verticalScrollBar().value()).y()
    assert 0 <= y <= e.viewport().height()
    assert e._bar.value() > 0
    assert str(e.page_count()) in p.count.text() and f"Page {e.page_count()} of" in p.count.text()


def test_header_and_footer_are_drawn_on_every_sheet(app):
    p = _page(app, lines=100)
    e = p.edit
    plain = {}
    for name in ("none", "hf"):
        if name == "hf":
            h, f = pg.build_header_footer("MY HEADER TEXT", "center", "", "", 6, 2)
            p.page, p.header, p.footer = {}, h, f
            e.set_page(p.page, h, f)
        for i in (0, 1):
            e.scroll_to_page(i)
            app.processEvents()
            img = e.viewport().grab().toImage()
            g, z = e.geo, e._scale()
            top = int((g.sheet_top(i) * z) - e._bar.value())
            band = [img.pixelColor(x, top + y).lightness() for x in range(int(e._origin_x()) + 60, int(e._origin_x()) + 560, 3)
                    for y in range(int(g.hdr * z), int((g.hdr + 14) * z), 2) if 0 <= top + y < img.height()]
            plain[(name, i)] = sum(1 for v in band if v < 140)
    assert plain[("none", 0)] == 0 and plain[("hf", 0)] > 5 and plain[("hf", 1)] > 5


def test_page_setup_changes_the_sheet(app):
    p = _page(app, lines=10)
    p.edit.set_page({"w": 841.9, "h": 595.3, "ml": 36.0, "mr": 36.0, "mt": 36.0, "mb": 36.0}, [], [])
    assert p.edit.geo.W > p.edit.geo.H
    assert p.edit.document().pageSize().width() == pytest.approx(p.edit.geo.tw)


def test_first_page_can_be_left_bare(app):
    p = _page(app, lines=60)
    assert p.edit.geo.first_blank is False
    p.edit.set_page({"first_blank": True}, [], [])
    assert p.edit.geo.first_blank is True
