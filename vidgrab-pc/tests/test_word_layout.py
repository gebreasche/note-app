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


def test_page_setup(app):
    p, got = make(app)
    L = p.layout_tab
    assert L.size_actions["A4"].isChecked()
    act(L.w["margins"], "Narrow")
    assert ("margins", dict(top=1.27, bottom=1.27, left=1.27, right=1.27, mirrored=False)) in got
    act(L.w["margins"], "Custom Margins")
    act(L.w["orientation"], "Landscape")
    act(L.w["size"], "A5")
    act(L.w["columns"], "Two")
    act(L.w["breaks"], "Odd Page")
    act(L.w["breaks"], "Column")
    act(L.w["line_numbers"], "Restart Each Page")
    act(L.w["hyphenation"], "Automatic")
    assert ("orientation", "landscape") in got and ("columns", "two") in got
    assert ("break", "odd") in got and ("break", "column") in got
    assert ("line_numbers", "page") in got and ("hyphenation", "auto") in got
    assert ("paper_size", dict(name="A5", w=14.8, h=21.0)) in got
    assert L.size_actions["A5"].isChecked() and not L.size_actions["A4"].isChecked()
    L.set_page_setup("A3", "landscape")
    assert L.size_actions["A3"].isChecked() and not L.size_actions["A4"].isChecked()
    labels = [a.text() for a in L.w["breaks"].menu().actions()]
    assert "Page Breaks" in labels and "Section Breaks" in labels


def test_paragraph_boxes(app):
    p, got = make(app)
    L = p.layout_tab
    L.spins["space_after"].setValue(12)
    L.spins["indent_left"].setValue(1.5)
    assert ("space_after", 12.0) in got and ("indent_left", 1.5) in got
    n = len(got)
    L.set_paragraph(left=0, before=6)
    assert len(got) == n and L.spins["space_before"].value() == 6


def test_arrange_needs_an_object(app):
    p, got = make(app)
    L = p.layout_tab
    assert not L.w["position"].isEnabled() and not L.w["align"].isEnabled()
    assert L.w["selection_pane"].isEnabled()
    L.set_object_selected(True)
    act(L.w["wrap"], "Square")
    act(L.w["bring"], "Bring to Front")
    act(L.w["rotate"], "Flip Horizontal")
    act(L.w["group"], "Ungroup")
    act(L.w["position"], "Top Right")
    assert ("wrap", "square") in got and ("bring", "front") in got and ("flip", "h") in got
    assert ("group", "ungroup") in got and ("position", "TR") in got
    L.w["selection_pane"].click()
    assert ("selection_pane", True) in got
