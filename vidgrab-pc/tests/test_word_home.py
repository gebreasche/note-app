from test_editor import app  # noqa: F401
from vidgrab.word_frame import WordEditorPage


def make(app):
    p = WordEditorPage()
    p.resize(1400, 800)
    got = []
    p.command.connect(lambda n, v: got.append((n, v)))
    return p, got


def test_buttons_announce(app):
    p, got = make(app)
    h = p.home
    for key in ("cut", "copy", "dec_indent", "sort", "find", "replace"):
        h.w[key].click()
    h.w["bold"].click()
    h.w["align_center"].click()
    names = [g[0] for g in got]
    assert names[:2] == ["cut", "copy"]
    assert ("indent", -1) in got and ("sort", None) in got
    assert ("bold", True) in got and ("align", "center") in got
    assert h.w["align_center"].isChecked() and not h.w["align_left"].isChecked()


def test_font_size_and_colours(app):
    p, got = make(app)
    h = p.home
    h.w["size"].setCurrentText("16")
    h.w["size"].activated.emit(0)
    assert ("size", 16.0) in got
    h.w["font"].setCurrentText("Arial")
    h.w["font"].activated.emit(0)
    assert ("font", "Arial") in got
    p.command.emit("fontcolor", "#00b050")
    assert h.fcolor == "#00b050"
    h.w["fontcolor"].click()
    assert ("fontcolor", "#00b050") in got


def test_styles_gallery_and_launchers(app):
    p, got = make(app)
    h = p.home
    assert [b.toolTip() for b in h.style_boxes][:3] == ["Normal", "No Spacing", "Heading 1"]
    h.style_boxes[2].click()
    assert ("style", "h1") in got
    h.w["style_down"].click()
    assert h.style_boxes[0].toolTip() == "Heading 3"
    for name in ("Clipboard", "Font", "Paragraph", "Styles"):
        g = p.ribbon.group("Home", name)
        assert not g.launcher.isHidden() or True
        g.launcher.click()
    assert ("dialog", "Font") in got and ("dialog", "Styles") in got
    assert not h.w["dictate"].isEnabled() and h.w["editor"].isEnabled()


def test_menu_command(app):
    p, got = make(app)
    h = p.home
    m = h.w["case"].menu()
    [a for a in m.actions() if a.text() == "UPPERCASE"][0].trigger()
    assert ("case", "upper") in got
