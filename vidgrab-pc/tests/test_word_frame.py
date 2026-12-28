"""The new Editor's frame: tabs in order, ribbon collapse, rulers, zoom, view modes, File screen, contextual tabs."""
import pytest

from test_editor import app          # noqa: F401
from vidgrab.word_frame import TABS, WordEditorPage


@pytest.fixture()
def page(app):
    w = WordEditorPage()
    w.resize(1100, 720)
    w.show()
    app.processEvents()
    yield w
    w.close()


def test_tabs_are_in_word_order_and_home_is_open(page):
    assert TABS == ["File", "Home", "Insert", "Draw", "Design", "Layout", "References", "Mailings", "Review", "View", "Developer", "Help", "PDF"]
    assert list(page.tab_buttons)[:13] == TABS
    assert page.share_btn.isVisible() and page.comments_btn.isVisible() and page.edit_btn.isVisible()
    assert page.disp_btn.isVisible() and page.ribbon.arrow.isVisible() and "Accessibility" in page.access_lbl.text()
    assert page.current_tab == "Home" and page.tab_buttons["Home"].isChecked()
    page._tab_clicked("Review")
    assert page.ribbon.stack.currentWidget() is page.ribbon.pages["Review"]
    assert "Tracking" in page.ribbon.pages["Review"].groups and "Clipboard" in page.ribbon.pages["Home"].groups


def test_ribbon_collapses_and_a_clicked_tab_opens_it_for_a_moment(page, app):
    assert page.ribbon.isVisible()
    page.toggle_ribbon()
    assert not page.ribbon.isVisible()
    page._tab_clicked("Insert")
    assert page.ribbon.isVisible() and page.current_tab == "Insert"
    page._page_clicked()
    assert not page.ribbon.isVisible()
    page.toggle_ribbon()
    assert page.ribbon.isVisible()


def test_zoom_slider_and_labels(page):
    page.set_zoom(0.5)
    assert page.zoom_lbl.text() == "50%" and page.slider.value() == 50
    page.slider.setValue(150)
    assert page.canvas.zoom == 1.5 and page.zoom_lbl.text() == "150%"
    page.set_zoom(99)
    assert page.canvas.zoom == 5.0


def test_status_bar_reports_page_of_pages(page, app):
    page.canvas.cur.insertText("one")
    page.canvas.do("page_break")
    page.canvas.cur.insertText("two")
    page.canvas._fit()
    app.processEvents()
    assert page.page_lbl.text() == "Page 1 of 2"
    sb = page.scroll.verticalScrollBar()
    sb.setValue(sb.maximum())
    app.processEvents()
    assert page.page_lbl.text() == "Page 2 of 2"


def test_ruler_follows_zoom_and_margins_can_be_dragged(page, app):
    r = page.hruler
    page.set_zoom(1.0)
    start, span = r.pages[0]
    assert abs(span - 21.0 * 96 / 2.54) < 1
    hit = r._hit(__import__("PySide6.QtCore", fromlist=["QPointF"]).QPointF(start + 2.54 * 96 / 2.54, 5))
    assert hit is not None and hit[1] == 0
    got = []
    r.margins_changed.connect(lambda a, b: got.append((a, b)))
    from PySide6.QtCore import QPointF
    r._drag = hit
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import QEvent, Qt
    ev = QMouseEvent(QEvent.MouseMove, QPointF(start + 3.5 * 96 / 2.54, 5), Qt.NoButton, Qt.NoButton, Qt.NoModifier)
    r.mouseMoveEvent(ev)
    assert got and abs(got[-1][0] - 3.5) < 0.05 and page.canvas.margins_cm[0] == got[-1][0]


def test_view_modes_hide_and_show_parts(page, app):
    page.set_view("read")
    assert not page.ribbon.isVisible() and not page.hruler.isVisible() and page.status.isVisible()
    page.set_view("focus")
    assert not page.status.isVisible()
    page._escape()
    assert page.mode == "print" and page.ribbon.isVisible() and page.hruler.isVisible() and page.status.isVisible()
    page.set_view("web")
    assert not page.hruler.isVisible() and page.canvas.mode == "web"


def test_file_screen_opens_and_closes(page, app):
    page.open_backstage()
    assert page.backstage.isVisible()
    assert [n for n in page.backstage_items] == ["Info", "New", "Open", "Save", "Save As", "Print", "Export", "Close"]
    page._escape()
    assert not page.backstage.isVisible()


def test_contextual_tabs_and_display_options(page, app):
    page.add_contextual("picture", "Picture Format")
    assert not page.ctx_buttons["picture"].isVisible()
    page.show_contextual("picture", True)
    page._tab_clicked_ctx("picture")
    assert page.current_tab == "picture"
    page.show_contextual("picture", False)
    assert page.current_tab == "Home"
    page.set_display("tabs")
    assert page.tab_row.isVisible() and not page.ribbon.isVisible()
    page.set_display("auto")
    assert not page.tab_row.isVisible()
    page.set_display("full")
    assert page.tab_row.isVisible() and page.ribbon.isVisible()


def test_ribbon_groups_collapse_like_word(app):
    from vidgrab.word_frame import WordEditorPage
    p = WordEditorPage()
    p.resize(2300, 500)
    p.show()
    p._select("References")
    app.processEvents()
    tab = p.ribbon.stack.currentWidget()
    assert not any(g.collapsed for g in tab.groups.values())          # a wide window shows everything
    p.resize(1000, 500)
    app.processEvents()
    gone = [g for g in tab.groups.values() if g.collapsed]
    assert gone and tab.groups["Table of Authorities"].collapsed       # the right-most go first
    assert not tab.groups["Table of Contents"].collapsed
    g = gone[0]
    assert g.button.isVisible() and not g.inner.isVisible()
    g._open_popup()
    assert g.popup.isVisible() and g.inner.parent() is g.popup          # the group opens in a popup
    g.popup.hide()
    right = max(x.geometry().right() for x in tab.groups.values())
    assert right <= tab.width()                                         # nothing is cut off any more
    p.resize(2300, 500)
    app.processEvents()
    assert not any(x.collapsed for x in tab.groups.values()) and g.inner.parent() is g   # and they come back
