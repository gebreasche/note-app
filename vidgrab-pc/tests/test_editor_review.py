"""Editor review tools: tracked changes, spelling, wildcard search, bookmarks, inspector, format painter, autosave."""
import types
import zipfile

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent, QTextCharFormat, QTextCursor

from vidgrab import docread, docread_ooxml, docwrite, editor_bridge as eb, editor_review as rv
from vidgrab.docmodel import Doc, Para, Run
from vidgrab.editor_pages import PageEdit

from test_editor import app          # noqa: F401


def _edit(text="Hello big world"):
    e = PageEdit()
    e.resize(800, 600)
    q, im = eb.doc_to_qt(Doc(blocks=[Para([Run(text)])]))
    e.setDocument(q)
    e.images = im
    return e


def _key(e, key, text="", mods=Qt.NoModifier):
    e.keyPressEvent(QKeyEvent(QEvent.KeyPress, key, mods, text))


def _select(e, a, b):
    c = QTextCursor(e.document())
    c.setPosition(a)
    c.setPosition(b, QTextCursor.KeepAnchor)
    e.setTextCursor(c)


def _model(e):
    return eb.qt_to_doc(e.document(), e.images, "t", "", "")


def _type(e, s):
    for ch in s:
        _key(e, Qt.Key_A, ch)


def test_tracked_replace_keeps_old_text_and_accepts_or_rejects(app):
    e = _edit()
    e.track = "Me"
    _select(e, 6, 10)
    _key(e, Qt.Key_Delete)
    _type(e, "tiny ")
    assert e.document().toPlainText() == "Hello big tiny world"
    assert [(r[2], r[3]) for r in rv.revisions(e.document())] == [("del", "Me"), ("ins", "Me")]
    runs = _model(e).blocks[0].runs
    assert [(r.text, r.rev.split("|")[0]) for r in runs] == [("Hello ", ""), ("big ", "del"), ("tiny ", "ins"), ("world", "")]
    assert not any(r.u or r.s or r.color for r in runs)            # the colours are only for showing it
    e2 = _edit()
    e2.setDocument(eb.doc_to_qt(_model(e))[0])
    rv.resolve(e2.document(), 0, e2.document().characterCount(), True)
    assert e2.document().toPlainText() == "Hello tiny world"
    e3 = _edit()
    e3.setDocument(eb.doc_to_qt(_model(e))[0])
    rv.resolve(e3.document(), 0, e3.document().characterCount(), False)
    assert e3.document().toPlainText() == "Hello big world"


def test_backspace_over_own_insertion_really_deletes(app):
    e = _edit("ab")
    e.track = "Me"
    c = e.textCursor()
    c.movePosition(QTextCursor.End)
    e.setTextCursor(c)
    _type(e, "xyz")
    _key(e, Qt.Key_Backspace)
    assert e.document().toPlainText() == "abxy"
    _key(e, Qt.Key_Backspace)
    _key(e, Qt.Key_Backspace)
    _key(e, Qt.Key_Backspace)                       # now over original text: marked, not removed
    assert e.document().toPlainText() == "ab"
    assert [r[2] for r in rv.revisions(e.document())] == ["del"]


def test_tracked_changes_survive_docx_and_other_formats_get_final_text(app, tmp_path):
    e = _edit()
    e.track = "Me"
    _select(e, 6, 10)
    _key(e, Qt.Key_Delete)
    _type(e, "tiny ")
    d = _model(e)
    path = str(tmp_path / "t.docx")
    docwrite.write_docx(d, path)
    xml = zipfile.ZipFile(path).read("word/document.xml").decode()
    assert "<w:del " in xml and "<w:delText" in xml and "<w:ins " in xml
    plain = docread.read_any(path)                    # everyone else reads the final text
    assert "".join(r.text for r in plain.blocks[0].runs) == "Hello tiny world"
    docread_ooxml.KEEP_REVISIONS = True
    try:
        kept = docread.read_any(path)
    finally:
        docread_ooxml.KEEP_REVISIONS = False
    assert [r.rev.split("|")[0] for r in kept.blocks[0].runs] == ["", "del", "ins", ""]
    assert rv.model_has_revisions(kept)
    rv.resolve_model(kept)
    assert "".join(r.text for r in kept.blocks[0].runs) == "Hello tiny world" and not rv.model_has_revisions(kept)


def test_wildcards_and_regex(app):
    q, py = rv.compile_search("<c?t>", "wildcard", False)
    assert [m.group() for m in py.finditer("cat cart cot")] == ["cat", "cot"]
    q, py = rv.compile_search("(Smith), (J*.)", "wildcard", True)
    assert rv.expand(py, "Smith, John.", r"\2 \1", "wildcard") == "John. Smith"
    assert rv.compile_search("a[!x]b", "wildcard", True)[1].search("acb") and not rv.compile_search("a[!x]b", "wildcard", True)[1].search("axb")
    assert rv.compile_search("(", "regex", True) is None
    assert rv.compile_search("a.b", "plain", True)[1].search("a.b") and not rv.compile_search("a.b", "plain", True)[1].search("axb")


def test_spelling(app):
    assert rv.is_misspelled("helo") and not rv.is_misspelled("hello") and not rv.is_misspelled("NASA")
    assert "hello" in rv.suggestions("helo")
    e = _edit("This is a sentense with an eror.")
    hit = rv.next_misspelling(e.document(), 0)
    assert hit[2] == "sentense"
    rv.ignored.add("sentense")
    assert rv.next_misspelling(e.document(), 0)[2] == "eror"
    rv.ignored.discard("sentense")
    assert rv.lang_code("am") is None and rv.lang_code("en-US") == "en" and rv.lang_code("") == "en"


def test_bookmarks(app):
    e = _edit("Text")
    d = e.document()
    assert rv.add_bookmark(d, d.firstBlock(), "bad name")
    assert rv.add_bookmark(d, d.firstBlock(), "start") == ""
    assert [n for n, _b in rv.user_bookmarks(d)] == ["start"]
    assert _model(e).blocks[0].fmt.get("bm") == "start"
    rv.delete_bookmark(d.firstBlock())
    assert not rv.user_bookmarks(d)


def test_format_painter_copies_character_and_paragraph_format(app):
    e = _edit("Bold part. Plain part.")
    c = QTextCursor(e.document())
    c.setPosition(0)
    c.setPosition(4, QTextCursor.KeepAnchor)
    f = QTextCharFormat()
    f.setFontWeight(700)
    f.setFontItalic(True)
    c.mergeCharFormat(f)
    e.setTextCursor(QTextCursor(e.document()))
    _select(e, 0, 4)
    saved = rv.capture_format(e)
    _select(e, 11, 16)
    rv.apply_format(e, saved)
    runs = _model(e).blocks[0].runs
    assert any(r.b and r.i and r.text == "Plain" for r in runs)


def test_inspector_and_comment_removal(app):
    d = Doc(blocks=[Para([Run("Hello "), Run("there", note="check this")], "p"), Para([Run("Head")], "h", 1)])
    stats, comments = rv.inspect_model(d, "Me", "T")
    assert stats["comments"] == 1 and comments == ["check this"] and stats["headings"] == 1 and stats["words"] == 3
    e = _edit()
    q, im = eb.doc_to_qt(d)
    e.setDocument(q)
    assert rv.strip_comments(q) == 1
    assert not any(r.note for b in eb.qt_to_doc(q, im, "", "", "").blocks for r in b.runs)


def test_symbols_cover_common_and_geez(app):
    assert "©" in rv.SYMBOLS["Common"] and "።" in rv.SYMBOLS["Ge'ez punctuation"]


def test_editor_page_review_menu_marks_nav_and_autosave(app, tmp_path, monkeypatch):
    from vidgrab import paths
    from vidgrab.editor_gui import EditorPage
    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)
    win = types.SimpleNamespace(settings=types.SimpleNamespace(incognito=False))
    pg = EditorPage(win)
    pg._load(Doc(blocks=[Para([Run("One")], "h", 1), Para([Run("text")]), Para([Run("Two")], "h", 2)]), "")
    pg.show_nav(True)
    assert [pg.nav_list.item(i).text().strip() for i in range(pg.nav_list.count())] == ["One", "Two"]
    pg.show_marks(True)
    assert pg.edit.document().defaultTextOption().flags() & pg.edit.document().defaultTextOption().flags().__class__.ShowTabsAndSpaces
    pg.edit.document().setModified(True)
    pg.edit.textCursor().insertText("x")
    pg._autosave()
    import time
    for _ in range(50):
        if list((tmp_path / "autosave").glob("*.docx")):
            break
        time.sleep(0.1)
        app.processEvents()
    assert list((tmp_path / "autosave").glob("*.docx"))
    pg._remove_autosave()
    assert not list((tmp_path / "autosave").glob("*.docx"))
    win.settings.incognito = True                    # Incognito: nothing is written
    pg.edit.textCursor().insertText("y")
    pg._autosave()
    time.sleep(0.3)
    app.processEvents()
    assert not list((tmp_path / "autosave").glob("*.docx"))


def test_find_and_replace_with_wildcards_in_the_page(app):
    from vidgrab.editor_gui import EditorPage
    pg = EditorPage(None)
    pg._load(Doc(blocks=[Para([Run("Smith, John and Lee, Ann")])]), "")
    pg.mode_box.setCurrentIndex(1)
    pg.case_box.setChecked(True)
    pg.find_edit.setText("(<[A-Z]*>), (<[A-Z]*>)")
    pg.repl_edit.setText(r"\2 \1")
    pg.replace_all()
    assert pg.edit.document().toPlainText() == "John Smith and Ann Lee"
    pg.mode_box.setCurrentIndex(2)
    pg.find_edit.setText(r"(\w+) (\w+)")
    pg.repl_edit.setText(r"\2, \1")
    pg.replace_all()
    assert pg.edit.document().toPlainText().startswith("Smith, John")
