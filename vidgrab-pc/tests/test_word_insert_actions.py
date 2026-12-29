from test_editor import app  # noqa: F401
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog

from vidgrab import docread, docwrite
from vidgrab.word_frame import WordEditorPage
from vidgrab.word_insert_actions import hf_para, hf_parts


def page(app):
    p = WordEditorPage()
    p.resize(1300, 800)
    p.show()
    app.processEvents()
    p.canvas.setFocus()
    return p, p.canvas


def test_insert_table_and_type_in_cells(app):
    p, c = page(app)
    QTest.keyClicks(c, "before")
    p.command.emit("insert_table", (2, 3))
    QTest.keyClicks(c, "a")
    t = c.cur.currentTable()
    assert t is not None and (t.rows(), t.columns()) == (2, 3)
    m = c.to_model()
    tbl = [b for b in m.blocks if hasattr(b, "rows")][0]
    assert len(tbl.rows) == 2 and len(tbl.rows[0]) == 3 and tbl.rows[0][0].blocks[0].text == "a"


def test_convert_text_to_table(app):
    p, c = page(app)
    QTest.keyClicks(c, "a\tb")
    QTest.keyClick(c, Qt.Key_Return)
    QTest.keyClicks(c, "c\td")
    QTest.keyClick(c, Qt.Key_A, Qt.ControlModifier)
    p.command.emit("convert_to_table", None)
    tbl = [b for b in c.to_model().blocks if hasattr(b, "rows")]
    assert len(tbl) == 1 and len(tbl[0].rows) == 2 and len(tbl[0].rows[0]) == 2
    assert tbl[0].rows[1][1].blocks[0].text == "d"


def test_picture_link_bookmark_symbol(app, tmp_path, monkeypatch):
    p, c = page(app)
    img = tmp_path / "p.png"
    q = QImage(40, 30, QImage.Format_RGB32)
    q.fill(0xFF00AA00)
    q.save(str(img))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: (str(img), "")))
    p.command.emit("picture", "device")
    assert "\ufffc" in c.doc.toPlainText()
    m = c.to_model()
    assert any(type(b).__name__ == "Image" for b in m.blocks)
    p.command.emit("symbol", "©")
    assert "©" in c.doc.toPlainText()
    monkeypatch.setattr("vidgrab.word_insert_actions.QInputDialog.getText", staticmethod(lambda *a, **k: ("my mark", True)))
    p.command.emit("bookmark", None)
    assert any(getattr(b, "fmt", {}).get("bm") == "my_mark" for b in c.to_model().blocks)


def test_header_footer_page_numbers_and_save(app, tmp_path):
    p, c = page(app)
    QTest.keyClicks(c, "x")
    p.command.emit("footer", "blank")
    p.command.emit("page_number", "bottom")
    assert hf_parts(c.meta["footer"]) == ("", "", "{page}")
    d1 = c.hf_document("footer", 1)
    d3 = c.hf_document("footer", 3)
    assert d1.toPlainText().strip().endswith("1") and d3.toPlainText().strip().endswith("3")
    p.command.emit("page_number", "top")
    assert hf_parts(c.meta["header"]) == ("", "", "{page}")
    out = tmp_path / "h.docx"
    docwrite.WRITERS["docx"](c.to_model(), str(out))
    back = docread.read_any(str(out))
    assert any(r.field == "PAGE" for b in back.footer for r in b.runs)
    p.command.emit("page_number", None)
    assert not any(r.field for b in c.meta["footer"] for r in b.runs)
    p.command.emit("header", None)
    assert c.meta["header"] == []


def test_hf_para_round_trip():
    p = hf_para("L", "C {page}", "R {pages}")
    assert hf_parts([p]) == ("L", "C {page}", "R {pages}")


def test_page_break_leaves_a_table_and_unbuilt_commands_say_so(app):
    p, c = page(app)
    p.command.emit("insert_table", (1, 1))
    p.command.emit("pagebreak", None)
    assert c.cur.currentTable() is None and len(c.starts()) == 2
    p.command.emit("chart", "Column")
    assert "isn't available yet" in p._flash.text()
