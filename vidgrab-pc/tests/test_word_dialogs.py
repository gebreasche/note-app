from test_editor import app  # noqa: F401
from PySide6.QtWidgets import QDialog

from vidgrab.word_frame import WordEditorPage


def page(app):
    p = WordEditorPage()
    p.resize(1300, 800)
    p.show()
    app.processEvents()
    p.canvas.setFocus()
    return p, p.canvas


def test_font_dialog_applies_everything(app, monkeypatch):
    from vidgrab import word_dialogs as wd
    p, c = page(app)
    c.type_text("hello world")
    c.do("select_all", None)
    monkeypatch.setattr(QDialog, "exec", lambda self: (self.family.setCurrentText("Arial"), self.size.setValue(20), self.style.setCurrentIndex(3),
                                                         self.underline.setChecked(True), self.fx["allcaps"].setChecked(True),
                                                         self.fx["shadow"].setChecked(True), setattr(self, "color", "#336699"), 1)[-1]
                        if isinstance(self, wd.FontDialog) else 0)
    p.command.emit("dialog", "Font")
    s = c.font_now()
    assert s["font"] == "Arial" and s["size"] == 20 and s["bold"] and s["italic"] and s["underline"]
    assert s["allcaps"] and s["shadow"] and s["color"] == "#336699"


def test_paragraph_dialog_applies_indents_and_spacing(app, monkeypatch):
    from vidgrab import word_dialogs as wd
    p, c = page(app)
    c.type_text("para")
    monkeypatch.setattr(QDialog, "exec", lambda self: (self.align.setCurrentIndex(3), self.left.setValue(2.0), self.special.setCurrentIndex(2),
                                                         self.by.setValue(1.0), self.before.setValue(6), self.after.setValue(12),
                                                         self.line.setCurrentIndex(2), 1)[-1] if isinstance(self, wd.ParagraphDialog) else 0)
    p.command.emit("dialog", "Paragraph")
    n = c.para_now()
    assert n["align"] == "justify" and abs(n["left"] - 2.0) < 0.05 and abs(n["first"] - 1.0) < 0.05
    assert abs(n["before"] - 6) < 0.2 and abs(n["after"] - 12) < 0.2 and abs(n["line"] - 2.0) < 0.01
    m = c.to_model("t")
    assert m.blocks[0].fmt.get("after") is not None
