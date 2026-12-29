from test_editor import app  # noqa: F401
from PySide6.QtWidgets import QMessageBox

from vidgrab.docmodel import Rule
from vidgrab.word_frame import WordEditorPage


def page(app):
    p = WordEditorPage()
    p.resize(1300, 800)
    p.show()
    app.processEvents()
    p.canvas.setFocus()
    return p, p.canvas


def setup(p, c):
    c.set_recipients(["First_Name", "Last_Name", "City"], [["Abebe", "Kebede", "Addis"], ["Sara", "Tadesse", "Hawassa"], ["Dawit", "Bekele", "Adama"]])


def test_csv_list_and_fields(app, tmp_path):
    p, c = page(app)
    f = tmp_path / "l.csv"
    f.write_text("First Name,Last Name\nAbebe,Kebede\nSara,Tadesse\n", encoding="utf-8")
    c.load_recipients(str(f))
    assert c.mm["fields"] == ["First_Name", "Last_Name"] and len(c.mm["rows"]) == 2
    assert p.mailings.w["insert_field"].isEnabled()
    p.command.emit("greeting_line", None)
    assert "\u00abFirst_Name\u00bb" in c.doc.toPlainText()


def test_preview_and_records(app):
    p, c = page(app)
    setup(p, c)
    p.command.emit("greeting_line", None)
    p.command.emit("preview", True)
    assert c.doc.toPlainText() == "Dear Abebe,"
    p.command.emit("record", "next")
    assert c.doc.toPlainText() == "Dear Sara,"
    p.command.emit("record", "last")
    assert c.doc.toPlainText() == "Dear Dawit,"
    p.command.emit("preview", False)
    assert c.doc.toPlainText() == "Dear \u00abFirst_Name\u00bb,"


def test_finish_merge_one_page_each_and_docx_field(app, tmp_path):
    from vidgrab import docread, docwrite
    p, c = page(app)
    setup(p, c)
    p.command.emit("greeting_line", None)
    m = c.merged_model()
    assert [b.text for b in m.blocks if not isinstance(b, Rule)] == ["Dear Abebe,", "Dear Sara,", "Dear Dawit,"]
    assert sum(isinstance(b, Rule) for b in m.blocks) == 2
    out = tmp_path / "t.docx"
    docwrite.write_docx(c.to_model("t"), str(out))
    back = docread.read_document(str(out))
    assert any(r.field == "MERGEFIELD First_Name" for b in back.blocks for r in getattr(b, "runs", []))
    p.command.emit("finish", "edit")
    assert "Dear Sara," in c.doc.toPlainText() and "Dear Dawit," in c.doc.toPlainText()


def test_address_block_and_check_errors(app, monkeypatch):
    p, c = page(app)
    setup(p, c)
    p.command.emit("address_block", None)
    assert c.doc.toPlainText().splitlines()[0] == "\u00abFirst_Name\u00bb \u00abLast_Name\u00bb"
    seen = []
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: seen.append(a[2])))
    p.command.emit("check_errors", None)
    assert seen[0].startswith("No errors")


def test_labels_merge_into_table(app):
    p, c = page(app)
    c.cmd_labels  # dialog is cancelled in tests; build the labels sheet by hand
    c.mm = {"type": "labels", "fields": [], "rows": [], "use": [], "preview": False, "rec": 0, "hl": False}
    setup(p, c)
    c.mm["type"] = "labels"
    c.type_text("")
    c.insert_field("First_Name")
    m = c.merged_model()
    from vidgrab.docmodel import Table
    t = m.blocks[0]
    assert isinstance(t, Table) and t.rows[0][0].text == "Abebe" and t.rows[0][2].text == "Dawit"
