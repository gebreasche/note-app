from test_editor import app  # noqa: F401
from vidgrab.word_frame import WordEditorPage


def make(app):
    p = WordEditorPage()
    p.resize(1500, 600)
    got = []
    p.command.connect(lambda n, v: got.append((n, v)))
    return p, got


def act(btn, text):
    [a for a in btn.menu().actions() if a.text().strip().startswith(text)][0].trigger()


def test_document_formatting(app):
    p, got = make(app)
    d = p.design
    act(d.w["colors"], "Grayscale")
    act(d.w["fonts"], "Georgia")
    act(d.w["paragraph_spacing"], "Compact")
    act(d.w["effects"], "Glossy")
    act(d.w["themes"], "Save Current Theme")
    d.w["set_default"].click()
    assert ("colors", "Grayscale") in got
    assert ("fonts", dict(name="Georgia", heading="Georgia", body="Georgia")) in got
    assert ("paragraph_spacing", "Compact") in got and ("effects", "Glossy") in got
    assert ("theme_save", None) in got and ("set_default", None) in got
    names = [a.text() for a in d.w["colors"].menu().actions() if a.text()]
    assert "Slipstream" in names and "Customize Colors…" in names


def test_theme_and_style_set_galleries(app):
    p, got = make(app)
    d = p.design
    d.set_boxes[2].click()
    assert ("style_set", "Basic (Stylish)") in got and d.style_set == "Basic (Stylish)"
    d.w["set_down"].click()
    assert d.set_boxes[0].toolTip() == "Casual" or d.set_boxes[0].toolTip() != "Default"
    m = d.w["themes"].menu()
    from PySide6.QtWidgets import QToolButton
    btns = m.actions()[0].defaultWidget().findChildren(QToolButton)
    assert len(btns) == 29 and btns[1].toolTip() == "Facet"
    btns[1].click()
    assert ("theme", "Facet") in got


def test_page_background(app):
    p, got = make(app)
    d = p.design
    d.w["page_borders"].click()
    act(d.w["page_color"], "No Color")
    act(d.w["page_color"], "Fill Effects")
    act(d.w["watermark"], "Remove Watermark")
    act(d.w["watermark"], "Custom Watermark")
    assert ("page_borders", None) in got and ("page_color", None) in got and ("fill_effects", None) in got
    assert ("watermark", None) in got and ("watermark_custom", None) in got
    from PySide6.QtWidgets import QToolButton
    marks = d.w["watermark"].menu().actions()[0].defaultWidget().findChildren(QToolButton)
    assert len(marks) == 12
    marks[4].click()
    assert ("watermark", ("DRAFT", "diagonal")) in got
    sw = d.w["page_color"].menu().actions()[0].defaultWidget().findChildren(QToolButton)
    sw[1].click()
    assert got[-1] == ("page_color", "#000000")
    save = [a for a in d.w["watermark"].menu().actions() if a.text().startswith("Save Selection")][0]
    assert not save.isEnabled()
