from test_editor import app  # noqa: F401
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QClipboard, QGuiApplication, QTextCursor
from PySide6.QtTest import QTest

from vidgrab.docmodel import Doc, para
from vidgrab.word_frame import WordEditorPage


def page(app):
    p = WordEditorPage()
    p.resize(1300, 800)
    p.show()
    app.processEvents()
    p.canvas.setFocus()
    return p, p.canvas


def type_(c, s):
    QTest.keyClicks(c, s)


def test_typing_enter_backspace_undo(app):
    p, c = page(app)
    type_(c, "Hello")
    QTest.keyClick(c, Qt.Key_Return)
    type_(c, "World")
    assert c.doc.toPlainText() == "Hello\nWorld"
    QTest.keyClick(c, Qt.Key_Backspace)
    assert c.doc.toPlainText() == "Hello\nWorl"
    QTest.keyClick(c, Qt.Key_Z, Qt.ControlModifier)
    assert c.doc.toPlainText() != "Hello\nWorl"
    QTest.keyClick(c, Qt.Key_Home, Qt.ControlModifier)
    QTest.keyClick(c, Qt.Key_Delete)
    assert c.doc.toPlainText().startswith("ello")


def test_selection_keys_and_replace(app):
    p, c = page(app)
    type_(c, "one two three")
    QTest.keyClick(c, Qt.Key_Left, Qt.ControlModifier | Qt.ShiftModifier)
    assert c.cur.selectedText() == "three"
    type_(c, "four")
    assert c.doc.toPlainText() == "one two four"
    QTest.keyClick(c, Qt.Key_A, Qt.ControlModifier)
    assert c.cur.selectedText() == "one two four"


def test_bold_italic_size_font_from_ribbon(app):
    p, c = page(app)
    type_(c, "abc def")
    QTest.keyClick(c, Qt.Key_A, Qt.ControlModifier)
    p.home.w["bold"].click()
    p.home.w["italic"].click()
    p.command.emit("size", 20.0)
    p.command.emit("font", "Arial")
    p.command.emit("fontcolor", "#ff0000")
    s = c.state()
    assert s["bold"] and s["italic"] and s["size"] == 20.0 and s["font"] == "Arial"
    cf = c.cur.charFormat()
    c.cur.setPosition(2)
    assert c.cur.charFormat().foreground().color().name() == "#ff0000"
    p.command.emit("bold", False)
    assert not c.state()["bold"]


def test_typing_after_bold_with_no_selection_is_bold(app):
    p, c = page(app)
    p.command.emit("bold", True)
    type_(c, "xy")
    c.cur.setPosition(1)
    c.cur.setPosition(2, QTextCursor.KeepAnchor)
    assert c.state()["bold"]


def test_grow_shrink_and_ribbon_follows_caret(app):
    p, c = page(app)
    type_(c, "text")
    c.cur.select(QTextCursor.Document)
    p.command.emit("grow", None)
    assert c.state()["size"] == 14
    p.command.emit("shrink", None)
    p.command.emit("shrink", None)
    assert c.state()["size"] == 11
    p.command.emit("bold", True)
    c.cur.setPosition(0)
    c._moved()
    assert p.home.w["bold"].isChecked()


def test_align_list_and_styles(app):
    p, c = page(app)
    type_(c, "item")
    p.command.emit("align", "center")
    assert c.state()["align"] == "center"
    p.command.emit("bullets", "disc")
    assert c.cur.currentList() is not None
    p.command.emit("bullets", None)
    assert c.cur.currentList() is None
    p.command.emit("style", "h1")
    assert c.cur.blockFormat().headingLevel() == 1 and c.state()["style"] == "h1"
    QTest.keyClick(c, Qt.Key_End)
    QTest.keyClick(c, Qt.Key_Return)
    assert c.cur.blockFormat().headingLevel() == 0            # the line after a heading is body text
    p.command.emit("style", "normal")
    assert c.state()["style"] == "normal"


def test_copy_paste_keeps_formatting_and_cut(app):
    p, c = page(app)
    type_(c, "word")
    c.cur.select(QTextCursor.Document)
    p.command.emit("bold", True)
    p.command.emit("copy", None)
    c.cur.movePosition(QTextCursor.End)
    p.command.emit("paste", "keep")
    assert c.doc.toPlainText() == "wordword"
    c.cur.setPosition(6)
    assert c.state()["bold"]
    c.cur.select(QTextCursor.Document)
    p.command.emit("cut", None)
    assert c.doc.toPlainText() == ""
    p.command.emit("paste", "text")
    assert c.doc.toPlainText() == "wordword"


def test_pages_follow_the_text_and_cursor_maps_back(app):
    p, c = page(app)
    d = Doc(blocks=[para("P%d " % i + "lorem ipsum " * 40) for i in range(60)])
    d.page = {}
    c.set_model(d)
    app.processEvents()
    assert c.pages >= 3
    s = c.starts()
    assert s == sorted(s) and s[0] == 0
    c.cur.setPosition(c.doc.characterCount() - 1)
    r = c.cursor_view_rect()
    assert c.pos_at(r.center()) == c.cur.position() or abs(c.pos_at(r.center()) - c.cur.position()) < 60
    c.cur.setPosition(0)
    assert c.cursor_view_rect().y() < c.page_top(1)


def test_mouse_click_and_double_click(app):
    p, c = page(app)
    type_(c, "alpha beta gamma")
    c.cur.setPosition(0)
    r = c.cursor_view_rect()
    pos = c.to_view(c.cursor_rect().left() + 60, c.cursor_rect().top() + 5).toPoint()
    QTest.mouseClick(c, Qt.LeftButton, Qt.NoModifier, pos)
    assert 0 < c.cur.position() < 16
    QTest.mouseDClick(c, Qt.LeftButton, Qt.NoModifier, pos)
    assert c.cur.hasSelection() and " " not in c.cur.selectedText().strip()


def test_find_and_replace_all(app):
    p, c = page(app)
    type_(c, "cat dog Cat")
    assert c.find_next("cat")
    assert c.cur.selectedText().lower() == "cat"
    assert c.replace_all("cat", "bird") == 2
    assert c.doc.toPlainText() == "bird dog bird"
    c.undo()
    assert c.doc.toPlainText() == "cat dog Cat"


def test_status_shows_words(app):
    p, c = page(app)
    type_(c, "one two three")
    c._counted()
    assert p.words_lbl.text() == "3 words"
    QTest.keyClick(c, Qt.Key_A, Qt.ControlModifier)
    assert p.words_lbl.text() == "3 of 3 words"


def test_model_round_trip(app):
    p, c = page(app)
    type_(c, "Title text")
    p.command.emit("style", "h1")
    m = c.to_model()
    assert m.blocks[0].kind == "h" and m.blocks[0].text == "Title text"
    c.clear()
    assert c.doc.toPlainText() == ""
    c.set_model(m)
    assert c.doc.toPlainText() == "Title text"
