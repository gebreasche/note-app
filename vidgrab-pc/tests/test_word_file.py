import time
from pathlib import Path

from test_editor import app  # noqa: F401
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt

from vidgrab import docread, docwrite
from vidgrab.docmodel import Doc, para
from vidgrab.word_frame import WordEditorPage


def page(app):
    p = WordEditorPage()
    p.resize(1300, 800)
    p.show()
    app.processEvents()
    return p


def wait(app, cond, t=20):
    end = time.time() + t
    while time.time() < end and not cond():
        app.processEvents()
        time.sleep(0.02)
    assert cond()


def test_open_edit_save_round_trip(app, tmp_path):
    src = tmp_path / "a.docx"
    d = Doc(title="T", author="Me", blocks=[para("Heading", "h", 1), para("Body text here.")])
    docwrite.WRITERS["docx"](d, str(src))
    p = page(app)
    p.files._opened(str(src), docread.read_any(str(src)))
    assert p.canvas.doc.toPlainText().startswith("Heading")
    assert p.title_lbl.text() == "a.docx - Editor" and not p.files.has_unsaved()
    p.canvas.setFocus()
    p.canvas.cur.movePosition(p.canvas.cur.MoveOperation.End)
    QTest.keyClicks(p.canvas, " More.")
    assert p.files.has_unsaved()
    out = tmp_path / "b.docx"
    p.files.save_to(str(out))
    wait(app, lambda: out.exists() and not p.files.busy)
    assert p.files.path == str(out) and not p.files.has_unsaved()
    back = docread.read_any(str(out))
    assert any("More." in getattr(b, "text", "") for b in back.blocks) and back.title == "T" and back.author == "Me"


def test_export_is_a_copy(app, tmp_path):
    p = page(app)
    p.canvas.setFocus()
    QTest.keyClicks(p.canvas, "hello export")
    out = tmp_path / "x.txt"
    p.files.save_to(str(out), export=True)
    wait(app, lambda: out.exists() and not p.files.busy)
    assert "hello export" in out.read_text(encoding="utf-8")
    assert p.files.path == "" and p.files.has_unsaved()


def test_pdf_export_and_new(app, tmp_path):
    p = page(app)
    p.canvas.setFocus()
    QTest.keyClicks(p.canvas, "to pdf")
    out = tmp_path / "x.pdf"
    p.files.save_to(str(out), export=True)
    wait(app, lambda: out.exists() and not p.files.busy)
    assert out.read_bytes()[:4] == b"%PDF"
    assert p.files.new(force=True) and p.canvas.doc.toPlainText() == ""


def test_nothing_remembered_without_a_window(app, tmp_path, monkeypatch):
    p = page(app)
    monkeypatch.setattr(p.files, "_dir", lambda n: tmp_path / n)
    assert not p.files.persist()
    p.files._remember("/tmp/zzz.docx")
    assert not (tmp_path / "word_recent.json").exists()
    p.files.autosave()
    assert not (tmp_path / "autosave_word").exists()


def test_file_screen_panes_and_actions(app):
    p = page(app)
    p.open_backstage()
    assert set(p.backstage_items) == {"Info", "Open", "Print", "Export"}
    p.files.refresh_info()
    assert "0 words" in p.files.info_stats.text()
    assert p.files.activate("Info") is False and p.files.activate("New") is True
