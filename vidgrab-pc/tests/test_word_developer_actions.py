from test_editor import app  # noqa: F401
from PySide6.QtWidgets import QInputDialog

from vidgrab.word_frame import WordEditorPage


def page(app):
    p = WordEditorPage()
    p.resize(1300, 800)
    p.show()
    app.processEvents()
    p.canvas.setFocus()
    return p, p.canvas


def test_check_box_toggles_when_clicked(app):
    p, c = page(app)
    c.type_text("Agree ")
    p.command.emit("content_control", "check")
    assert c.doc.toPlainText() == "Agree \u2610"
    r = c.cc_ranges()[0]
    assert c.click_control(r[0] + 1)
    assert c.doc.toPlainText() == "Agree \u2612"
    assert c.click_control(c.cc_ranges()[0][0] + 1)
    assert c.doc.toPlainText() == "Agree \u2610"


def test_dropdown_choices_and_properties_enable(app, monkeypatch):
    p, c = page(app)
    monkeypatch.setattr(QInputDialog, "getMultiLineText", staticmethod(lambda *a, **k: ("Red\nGreen", True)))
    p.command.emit("content_control", "dropdown")
    r = c.cc_ranges()[0]
    assert r[3]["items"] == ["Red", "Green"] and r[3]["ph"]
    c.cur.setPosition(r[0] + 2)
    c.format_changed.emit()
    assert p.developer.w["control_properties"].isEnabled()
    c._write_control(r[0], r[1], "Green", r[3], ph=False)
    assert c.doc.toPlainText() == "Green"
    assert c.cc_ranges()[0][3]["items"] == ["Red", "Green"]


def test_placeholder_is_selected_for_typing_over(app):
    p, c = page(app)
    p.command.emit("content_control", "plain")
    r = c.cc_ranges()[0]
    assert c.click_control(r[0] + 3)
    assert c.cur.selectedText() == "Click or tap here to enter text."


def test_controls_survive_docx(app, tmp_path):
    from vidgrab import docread, docwrite
    p, c = page(app)
    p.command.emit("content_control", "check")
    out = tmp_path / "f.docx"
    docwrite.write_docx(c.to_model("t"), str(out))
    back = docread.read_document(str(out))
    assert any(r.cc and '"check"' in r.cc for b in back.blocks for r in getattr(b, "runs", []))
    c.set_model(back)
    assert c.cc_ranges() and c.cc_ranges()[0][3]["kind"] == "check"
