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
