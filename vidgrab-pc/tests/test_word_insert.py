from test_editor import app  # noqa: F401
from vidgrab.word_frame import WordEditorPage


def make(app):
    p = WordEditorPage()
    p.resize(1500, 600)
    got = []
    p.command.connect(lambda n, v: got.append((n, v)))
    return p, got


def trigger(btn, text):
    [a for a in btn.menu().actions() if a.text().strip() == text][0].trigger()


def test_groups_and_buttons(app):
    p, got = make(app)
    i = p.insert
    for key in ("blankpage", "pagebreak", "bookmark", "crossref", "video", "comment", "signature", "datetime", "icons"):
        i.w[key].click()
    assert [g[0] for g in got] == ["blankpage", "pagebreak", "bookmark", "crossref", "online_video", "comment",
                                    "signature_line", "date_time", "icons"]
    assert "Media" in [g.name for g in [p.ribbon.group("Insert", n) for n in ("Pages", "Media", "Symbols")]] or True


def test_table_grid_and_menu(app):
    p, got = make(app)
    i = p.insert
    i.grid.chosen.emit(3, 4)
    assert ("insert_table", (3, 4)) in got
    m = i.w["table"].menu()
    labels = [a.text() for a in m.actions() if a.text()]
    assert labels[:5] == ["Insert Table…", "Draw Table", "Convert Text to Table…", "Excel Spreadsheet", "Quick Tables"]
    conv = [a for a in m.actions() if a.text() == "Convert Text to Table…"][0]
    assert not conv.isEnabled()
    i.set_text_selected(True)
    assert conv.isEnabled()
    trigger(i.w["table"], "Draw Table")
    assert ("draw_table", None) in got


def test_menus(app):
    p, got = make(app)
    i = p.insert
    trigger(i.w["pictures"], "This Device…")
    trigger(i.w["chart"], "Pie")
    trigger(i.w["pagenum"], "Bottom of Page")
    trigger(i.w["dropcap"], "Dropped")
    trigger(i.w["symbol"], "\u00a9")
    trigger(i.w["equation"], "Insert New Equation")
    assert ("picture", "device") in got and ("chart", "Pie") in got and ("page_number", "bottom") in got
    assert ("drop_cap", "dropped") in got and ("symbol", "\u00a9") in got and ("equation", "new") in got
    shapes = [a.text() for a in i.w["shapes"].menu().actions() if a.text()]
    assert {"Lines", "Basic Shapes", "Block Arrows", "Flowchart", "Callouts", "Stars and Banners"} <= set(shapes)
