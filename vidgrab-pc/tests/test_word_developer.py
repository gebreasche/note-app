from test_editor import app  # noqa: F401
from vidgrab.word_frame import WordEditorPage


def make(app):
    p = WordEditorPage()
    p.resize(1700, 600)
    got = []
    p.command.connect(lambda n, v: got.append((n, v)))
    return p, got


def test_controls_work_as_commands(app):
    p, got = make(app)
    D = p.developer
    for kind in ("rich", "check", "date", "repeat"):
        D.control_btns[kind].click()
    assert [v for n, v in got if n == "content_control"] == ["rich", "check", "date", "repeat"]
    assert len(D.control_btns) == 9
    m = D.w["legacy_tools"].menu()
    texts = [a.text() for a in m.actions() if not a.isSeparator()]
    assert len(texts) == 18                                      # 6 legacy forms + 12 ActiveX controls
    [a for a in m.actions() if a.text() == "Check Box Form Field"][0].trigger()
    assert ("legacy_field", "check") in got
    activex = [a for a in m.actions() if a.text() == "Command Button"][0]
    assert not activex.isEnabled()
    p.canvas.clear()                      # the clicks above put real controls in the document; start from an empty one
    D.w["design_mode"].click()
    assert ("design_mode", True) in got
    assert not D.w["control_properties"].isEnabled() and not D.w["control_group"].isEnabled()
    D.set_control_selected(True)
    D.w["control_properties"].click()
    [a for a in D.w["control_group"].menu().actions() if a.text() == "Ungroup"][0].trigger()
    assert ("control_properties", None) in got and ("control_group", "ungroup") in got


def test_greyed_and_working_buttons(app):
    p, got = make(app)
    D = p.developer
    for k in ("visual_basic", "macros", "record_macro", "pause_recording", "macro_security", "add_ins", "word_addins", "com_addins",
              "xml_mapping", "block_authors"):
        assert not D.w[k].isEnabled(), k
    D.w["restrict_editing"].click()
    D.w["document_template"].click()
    assert ("restrict_editing", None) in got and ("document_template", None) in got
