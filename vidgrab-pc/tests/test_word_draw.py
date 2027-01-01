from test_editor import app  # noqa: F401
from vidgrab.word_frame import WordEditorPage


def make(app):
    p = WordEditorPage()
    p.resize(1500, 600)
    got = []
    p.command.connect(lambda n, v: got.append((n, v)))
    return p, got


def test_tools_are_exclusive_and_announced(app):
    p, got = make(app)
    d = p.draw
    assert d.w["select_tool"].isChecked()
    d.w["lasso"].click()
    d.w["pen1"].click()
    assert ("tool", "lasso") in got and ("tool", "pen1") in got
    assert d.w["pen1"].isChecked() and not d.w["lasso"].isChecked()
    assert [n for n, _ in got if n == "pen"]
    assert len(d.pens) == 4 and [s.kind for s in d.pens] == ["pen", "pen", "pencil", "highlighter"]


def test_pen_panel_colour_thickness_effect(app):
    p, got = make(app)
    d = p.draw
    slot = d.pens[0]
    pn = d.panel(slot)
    pn.pick("#ff0000", None)
    assert slot.color == "#ff0000" and d.recent[0] == "#ff0000"
    pn.pick(None, "Galaxy")
    assert slot.effect == "Galaxy" and d.recent[0] == "fx:Galaxy"
    pn.set_thickness(4)
    pn.set_thickness(9)
    assert slot.size_index == 4 and slot.size == 3.5
    assert got[-1][0] == "pen" and got[-1][1]["effect"] == "Galaxy"
    pn.pick("#000000", None)
    assert slot.effect is None


def test_add_pen_eraser_and_buttons(app, monkeypatch):
    from PySide6.QtWidgets import QColorDialog
    monkeypatch.setattr(QColorDialog, "getColor", lambda *a, **k: a[0].__class__())
    p, got = make(app)
    d = p.draw
    [a for a in d.w["add_pen"].menu().actions() if a.text() == "Add Pencil"][0].trigger()
    assert len(d.pens) == 5 and d.pens[-1].kind == "pencil"
    d.w["eraser"].menu().actions()[0].trigger()
    assert d.tool == "eraser_stroke" and d.w["eraser"].isChecked()
    for key in ("ink_to_math", "drawing_canvas", "ink_replay"):
        d.w[key].click()
    d.w["ruler"].click()
    d.w["ink_to_shape"].click()
    assert ("ruler", True) in got and ("ink_to_shape", True) in got and ("ink_replay", None) in got
    [a for a in d.w["format_background"].menu().actions() if a.text() == "Page Color…"][0].trigger()
    assert ("page_color_more", None) in got
    sub = [a for a in d.w["format_background"].menu().actions() if a.text() == "Rule Lines"][0].menu()
    [a for a in sub.actions() if a.text() == "College"][0].trigger()
    assert ("page_lines", "college") in got
