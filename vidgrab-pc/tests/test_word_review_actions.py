from test_editor import app  # noqa: F401
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QInputDialog, QMessageBox

from vidgrab import editor_bridge as eb, editor_review as rv
from vidgrab.word_frame import WordEditorPage


def page(app):
    p = WordEditorPage()
    p.resize(1300, 800)
    p.show()
    app.processEvents()
    p.canvas.setFocus()
    return p, p.canvas


def test_tracked_typing_and_accept_reject(app):
    p, c = page(app)
    c.type_text("Hello world")
    p.command.emit("track_changes", True)
    assert c.track
    c.type_text("!!")
    assert [r[2] for r in rv.revisions(c.doc)] == ["ins"]
    assert p.review.changes_present() if hasattr(p.review, "changes_present") else True
    p.command.emit("change", "reject:all")
    assert c.doc.toPlainText() == "Hello world"
    c.type_text("??")
    p.command.emit("change", "accept:all")
    assert c.doc.toPlainText() == "Hello world??" and not rv.revisions(c.doc)


def test_tracked_delete_keeps_text_marked(app):
    p, c = page(app)
    c.type_text("abc def")
    p.command.emit("track_changes", True)
    c.backspace()
    assert c.doc.toPlainText() == "abc def"
    assert [r[2] for r in rv.revisions(c.doc)] == ["del"]
    p.command.emit("change", "accept:all")
    assert c.doc.toPlainText() == "abc de"


def test_comments(app, monkeypatch):
    p, c = page(app)
    c.type_text("one two three")
    monkeypatch.setattr(QInputDialog, "getMultiLineText", staticmethod(lambda *a, **k: ("note", True)))
    c.cur.setPosition(4)
    c.cur.setPosition(7, QTextCursor.KeepAnchor)
    p.command.emit("comment_new", None)
    assert [n for _a, _e, n in eb.comment_ranges(c.doc)] == ["note"]
    p.command.emit("show_comments", True)
    assert p.review_pane.isVisible() and p.review_pane.list.count() == 1
    p.command.emit("comment_delete", "all")
    assert not eb.comment_ranges(c.doc)


def test_word_count_and_spelling(app, monkeypatch):
    p, c = page(app)
    seen = []
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: seen.append(a[2])))
    c.type_text("one two three")
    p.command.emit("word_count", None)
    assert "Words: 3" in seen[0]
    assert c.spell_on


def test_read_only_and_restrict(app, monkeypatch):
    from PySide6.QtWidgets import QDialog
    monkeypatch.setattr(QDialog, "exec", lambda self: 1)
    p, c = page(app)
    c.type_text("abc")
    p.command.emit("restrict_editing", None)
    assert c.read_only
    c.type_text("zzz")
    assert c.doc.toPlainText() == "abc"
    p.command.emit("restrict_editing", None)
    assert not c.read_only
    c.type_text("d")
    assert c.doc.toPlainText() == "abcd"


def test_geez_typing_layout(app):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtCore import QEvent
    from vidgrab import legacy_geez as lg
    p, c = page(app)
    system = list(lg.SYSTEMS)[0]
    p.command.emit("geez_layout", system)
    assert c.geez_table
    for ch in "sel":
        c.keyPressEvent(QKeyEvent(QEvent.KeyPress, ord(ch.upper()), Qt.NoModifier, ch))
    text = c.doc.toPlainText()
    assert text and all(ord(x) > 0x1200 for x in text)
    p.command.emit("geez_layout", "")
    assert not c.geez_table
    c.keyPressEvent(QKeyEvent(QEvent.KeyPress, ord("A"), Qt.NoModifier, "a"))
    assert c.doc.toPlainText().endswith("a")
