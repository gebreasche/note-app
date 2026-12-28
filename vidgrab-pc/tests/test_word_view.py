from test_editor import app  # noqa: F401
from vidgrab.word_frame import WordEditorPage
from vidgrab.word_view import ZoomDialog


def make(app):
    p = WordEditorPage()
    p.resize(1700, 700)
    p.show()
    app.processEvents()
    got = []
    p.command.connect(lambda n, v: got.append((n, v)))
    return p, got


def test_views_really_switch_and_follow_the_page(app):
    p, got = make(app)
    V = p.view_tab
    assert V.view_btns["print"].isChecked()
    V.view_btns["read"].click()
    assert p.mode == "read" and V.view_btns["read"].isChecked()
    p._escape()
    assert p.mode == "print" and V.view_btns["print"].isChecked()
    V.view_btns["web"].click()
    assert p.mode == "web"
    V.view_btns["draft"].click()
    assert V.view_btns["draft"].isChecked() and ("view", "draft") in got
    p.set_view("web")                                       # e.g. the status bar button
    p.set_view("print")
    assert V.view_btns["print"].isChecked() and not V.view_btns["draft"].isChecked()
    V.view_btns["outline"].click()
    assert ("view", "outline") in got and p.mode == "print"


def test_focus_ruler_navigation(app):
    p, got = make(app)
    V = p.view_tab
    V.w["focus"].click()
    assert p.mode == "focus" and V.w["focus"].isChecked()
    p._escape()
    assert p.mode == "print" and not V.w["focus"].isChecked()
    assert p.hruler.isVisible()
    V.w["show_ruler"].click()
    assert not p.hruler.isVisible() and not p.vruler.isVisible()
    V.w["show_ruler"].click()
    assert p.hruler.isVisible()
    V.w["navigation_pane"].click()
    assert p.nav_pane.isVisible()
    V.w["gridlines"].click()
    assert ("gridlines", True) in got


def test_zoom_buttons_and_dialog(app):
    p, got = make(app)
    V = p.view_tab
    p.set_zoom(2.0)
    V.w["zoom_100"].click()
    assert p.canvas.zoom == 1.0
    V.w["page_width"].click()
    w = p.canvas.zoom
    V.w["one_page"].click()
    one = p.canvas.zoom
    V.w["many_pages"].click()
    assert one <= w and p.canvas.zoom <= one
    d = ZoomDialog(p, 75)
    assert d.choice() == ("percent", 75)
    d.spin.setValue(130)
    assert d.choice() == ("percent", 130)
    V.apply_zoom(d.choice())
    assert abs(p.canvas.zoom - 1.3) < 0.01
    d.radios[3].setChecked(True)
    assert d.choice() == ("fit", "page_width")


def test_window_group_and_greyed_items(app):
    p, got = make(app)
    V = p.view_tab
    for k in ("arrange_all", "side_by_side", "sync_scroll", "reset_window"):
        assert not V.w[k].isEnabled(), k
    V.set_windows(["Document1", "Report"], 0)
    assert V.w["arrange_all"].isEnabled() and V.w["side_by_side"].isEnabled() and not V.w["sync_scroll"].isEnabled()
    V.w["side_by_side"].click()
    assert V.w["sync_scroll"].isEnabled() and V.w["reset_window"].isEnabled() and ("side_by_side", True) in got
    [a for a in V.w["switch_windows"].menu().actions() if "Report" in a.text()][0].trigger()
    assert ("switch_window", "Report") in got
    V.w["new_window"].click()
    V.w["split"].click()
    V.w["vertical"].click()
    V.w["side_to_side"].click()
    assert ("new_window", None) in got and ("split", True) in got and ("page_movement", "side") in got
    assert not V.w["macros"].isEnabled() and not V.w["properties"].isEnabled()
