"""Old Ethiopic font encodings (Power Ge'ez …): conversion to Unicode, opening old files, and typing with an old layout."""
import zipfile

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent, QTextCharFormat, QTextCursor

from vidgrab import docread, docwrite, editor_bridge as eb, editor_review as rv, legacy_geez as lg
from vidgrab.docmodel import Doc, Para, Run
from vidgrab.editor_pages import PageEdit

from test_editor import app          # noqa: F401

PG = "mono/PowerGeez"


def test_power_geez_letters_marks_numbers_and_punctuation():
    assert lg.convert("cLU", PG) == "ሰላም"                         # ሰ ላ ም
    assert lg.convert("G<", PG) == "ሁ"                              # base glyph + mark glyph
    assert lg.convert("G", PG) == "ሀ"
    assert lg.convert("12", "bidi/PowerGeezNumbers") == "፩፪"
    assert lg.convert("cLU cLU", PG) == "ሰላም ሰላም"                 # spaces stay


def test_font_names_map_to_systems():
    assert lg.system_of_font("Ge'ez-1").startswith("Power")
    assert lg.system_of_font("Ge\u2019ez-2 Normal").startswith("Power")      # curly apostrophe
    assert lg.system_of_font("VG2 Main").startswith("Visual")
    assert lg.system_of_font("GeezNewB").startswith("Feedel")
    assert lg.system_of_font("Times New Roman") is None and lg.system_of_font("Nyala") is None


def test_every_table_converts_without_error():
    for t, rules in lg.TABLES.items():
        assert rules, t
        sample = "".join(next(iter(toks[0])) for _o, toks in rules[:40])
        lg.convert(sample, t)


def test_old_docx_opens_as_unicode(app, tmp_path):
    d = Doc(blocks=[Para([Run("cLU ", font="Ge'ez-1"), Run("G", font="Ge'ez-1"), Run("<", font="Ge'ez-1", b=True), Run(" and English", font="Times New Roman")])])
    path = str(tmp_path / "old.docx")
    docwrite.write_docx(d, path)
    back = docread.read_any(path)
    text = "".join(r.text for r in back.blocks[0].runs)
    assert text == "ሰላም ሁ and English"
    assert back.legacy_fonts == ["Ge'ez-1"]
    assert not any(lg.table_for_font(r.font) for r in back.blocks[0].runs)
    assert [r.font for r in back.blocks[0].runs][-1] == "Times New Roman"


def test_editor_converts_selection_and_forced_system(app):
    e = PageEdit()
    q, im = eb.doc_to_qt(Doc(blocks=[Para([Run("cLU", font="Ge'ez-1"), Run(" plain")])]))
    e.setDocument(q)
    assert rv.convert_old_fonts(q, 0, q.characterCount() - 1, None, "Nyala") == 3
    assert q.toPlainText() == "ሰላም plain"
    e2 = PageEdit()
    q2, _ = eb.doc_to_qt(Doc(blocks=[Para([Run("cLU")])]))                   # pasted text without the font name
    e2.setDocument(q2)
    assert rv.convert_old_fonts(q2, 0, 3, "Power Ge'ez (Ge'ez-1, -2, -3)", "Nyala") == 3
    assert q2.toPlainText() == "ሰላም"


def _key(e, ch):
    e.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_A, Qt.NoModifier, ch))


def test_typing_with_the_power_geez_layout(app):
    e = PageEdit()
    q, _ = eb.doc_to_qt(Doc(blocks=[Para([Run("")])]))
    e.setDocument(q)
    e.geez_table = PG
    for ch in "cLU":
        _key(e, ch)
    assert q.toPlainText() == "ሰላም"
    _key(e, " ")
    _key(e, "G")
    assert q.toPlainText().endswith("ሀ")
    _key(e, "<")                                      # the mark key changes the letter just typed
    assert q.toPlainText() == "ሰላም ሁ"
    _key(e, "<")                                      # a second mark key is just a key
    e.geez_table = ""
    _key(e, "c")
    assert q.toPlainText().endswith("c")


def test_table_corrections_and_unreadable_rules_now_read():
    c = lg.convert
    assert c("\xed", PG) == "ፃ" and c("\xed=", PG) == "ፂ" and c("\xed?", PG) == "ፄ"      # ፀ row: the bare glyph is ፃ
    assert c("\xfa", PG) == "ፒ" and c("\xfb", PG) == "ፓ"
    assert c("\xe7>", "mono/NCICAgafari") == "ጸለ" or c("\xe7\"", "mono/NCICAgafari") == "ጺ"
    fg = "mono/FeedelGeez"
    assert c("k?", fg) == "ኬ" and c("p?", fg) == "ፔ" and c("e?", fg) == "ዤ" and c("k\x8b", fg) == "ኵ"
    gz = "mono/FeedelGeezigna"
    assert c("s\xd6", gz) == "ሎ"                                  # \d6 in the rule file was a typo for \xd6
    assert c("\xbc>", gz) == "ዒ" and c("\xbc?", gz) == "ዔ"
    assert c("X<X>X_", "mono/GeezFont") == "ኹኺኼ"


def test_real_key_events_with_the_old_layout_and_undo(app):
    from PySide6.QtTest import QTest
    from vidgrab.editor_gui import EditorPage
    pg = EditorPage(None)
    pg._load(Doc(blocks=[Para([Run("")])]), "")
    pg.show()
    pg.edit.setFocus()
    layout_action = [a for a in pg.am_btn.menu().actions() if a.menu()][0].menu().actions()[1]       # first real layout: Power Ge'ez
    layout_action.trigger()
    assert pg.edit.geez_table == PG
    QTest.keyClicks(pg.edit, "cLU")
    QTest.keyClick(pg.edit, "G")
    assert pg.edit.document().toPlainText() == "ሰላምሀ"
    QTest.keyClick(pg.edit, "<")                                            # the mark key
    assert pg.edit.document().toPlainText() == "ሰላምሁ"
    QTest.keyClick(pg.edit, Qt.Key_Z, Qt.ControlModifier)                  # one undo takes the mark back
    assert pg.edit.document().toPlainText() == "ሰላምሀ"
    QTest.keyClick(pg.edit, Qt.Key_Backspace)
    assert pg.edit.document().toPlainText() == "ሰላም"
    pg.close()


def test_convert_dialog_through_the_menu(app):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QDialog
    from vidgrab.editor_gui import EditorPage
    pg = EditorPage(None)
    pg._load(Doc(blocks=[Para([Run("cLU", font="Ge'ez-1"), Run(" ok")])]), "")
    pg.convert_old_fonts_text = None

    def accept_dialog():
        for w in QApplication.topLevelWidgets():
            if isinstance(w, QDialog) and w.isVisible():
                w.accept()
    QTimer.singleShot(200, accept_dialog)
    [a for a in pg.am_btn.menu().actions() if "Convert old" in a.text()][0].trigger()
    assert pg.edit.document().toPlainText().startswith("ሰላም")


def _click_point(edit, pos):
    doc = edit.document()
    c = QTextCursor(doc)
    c.setPosition(pos)
    r = edit.cursorRect(c)
    return edit.to_view(r.x() + 6, r.y() + r.height() / 2).toPoint()


def test_real_mouse_double_click_opens_an_object_and_ctrl_click_follows_a_reference(app):
    from PySide6.QtCore import QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QDialog
    from vidgrab import editor_objects as eo, editor_refs as er
    from vidgrab.editor_gui import EditorPage
    pg = EditorPage(None)
    pg.resize(1100, 900)
    blocks = [Para([Run("See ")])] + [Para([Run("filler " * 40)]) for _ in range(30)] + [Para([Run("Target heading")], "h", 1)]
    pg._load(Doc(blocks=blocks), "")
    pg.show()
    app.processEvents()
    pg.edit.repaginate()
    e, doc = pg.edit, pg.edit.document()
    # a cross-reference in the first paragraph, then Ctrl+click on it
    c = QTextCursor(doc.firstBlock())
    c.movePosition(QTextCursor.EndOfBlock)
    e.setTextCursor(c)
    er.insert_xref(e, er.heading_blocks(doc)[0])
    e.verticalScrollBar().setValue(0)
    app.processEvents()
    QTest.mouseClick(e.viewport(), Qt.LeftButton, Qt.ControlModifier, _click_point(e, 8))
    assert e.textCursor().block().text() == "Target heading"
    # a shape picture, then a double-click on it opens its dialog
    c = QTextCursor(doc)
    c.setPosition(0)
    e.setTextCursor(c)
    from vidgrab import editor_bridge as eb
    eb.insert_image(doc, pg.images, c, eo.make_object("shape", {"shape": "Star", "w": 120, "h": 90}))
    e.verticalScrollBar().setValue(0)
    app.processEvents()
    seen = []

    def close_dialog():
        for w in QApplication.topLevelWidgets():
            if isinstance(w, QDialog) and w.isVisible():
                seen.append(w.windowTitle())
                w.reject()
    QTimer.singleShot(300, close_dialog)
    QTest.mouseDClick(e.viewport(), Qt.LeftButton, Qt.NoModifier, _click_point(e, 0) + __import__("PySide6.QtCore", fromlist=["QPoint"]).QPoint(30, 30))
    assert seen == ["Shape"]
    pg.close()


def test_real_keys_and_mouse_for_tracking_spelling_and_format_painter(app):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QMenu
    from vidgrab import editor_review as rv2
    from vidgrab.editor_gui import EditorPage
    pg = EditorPage(None)
    pg.resize(1100, 900)
    pg._load(Doc(blocks=[Para([Run("Hello wrold and more")])]), "")
    pg.show()
    app.processEvents()
    e = pg.edit
    # tracked change typed with real keys, then undone with Ctrl+Z
    pg.author = "Me"
    pg.track_act.setChecked(True)
    c = QTextCursor(e.document())
    c.setPosition(5)
    e.setTextCursor(c)
    e.setFocus()
    QTest.keyClicks(e, "XY")
    assert [r[2] for r in rv2.revisions(e.document())] == ["ins"]
    QTest.keyClick(e, Qt.Key_Z, Qt.ControlModifier)
    QTest.keyClick(e, Qt.Key_Z, Qt.ControlModifier)
    assert e.document().toPlainText() == "Hello wrold and more"
    pg.track_act.setChecked(False)
    # spelling: the right-click menu gets suggestions for a misspelled word
    pg.spell_act.setChecked(True)
    menu = QMenu()
    menu.addAction("Cut")
    pg._context_extras(menu, 8)
    assert any(a.text() == "world" for a in menu.actions()) and any("Add to dictionary" in a.text() for a in menu.actions())
    # format painter with a real mouse drag
    c = QTextCursor(e.document())
    c.setPosition(0)
    c.setPosition(5, QTextCursor.KeepAnchor)
    f = QTextCharFormat()
    f.setFontWeight(700)
    c.mergeCharFormat(f)
    e.setTextCursor(QTextCursor(e.document()))
    c.setPosition(0)
    c.setPosition(5, QTextCursor.KeepAnchor)
    e.setTextCursor(c)
    pg.format_painter()
    QTest.mousePress(e.viewport(), Qt.LeftButton, Qt.NoModifier, _click_point(e, 13))
    drag = QTextCursor(e.document())                                       # (the drag itself, as the mouse would select it)
    drag.setPosition(13)
    drag.setPosition(16, QTextCursor.KeepAnchor)
    e.setTextCursor(drag)
    QTest.mouseRelease(e.viewport(), Qt.LeftButton, Qt.NoModifier, _click_point(e, 16))
    app.processEvents()
    assert e.painter is None
    probe = QTextCursor(e.document())
    probe.setPosition(15)
    assert probe.charFormat().fontWeight() >= 700                     # the bold was copied onto the dragged text
    pg.close()
