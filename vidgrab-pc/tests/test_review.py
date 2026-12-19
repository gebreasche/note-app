import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication

from vidgrab import a11y, docread, docwrite
from vidgrab.docmodel import Cell, Doc, Image, Para, Run, Table, make_image, para
from vidgrab.editor_bridge import comment_ranges, doc_to_qt, qt_to_doc


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def commented():
    d = Doc("T", "Me", "en")
    d.add(Para([Run("plain "), Run("commented words", note="Check this!"), Run(" end")]))
    d.add(Para([Run("second", note="Two\nlines")]))
    return d


@pytest.mark.parametrize("ext", ["docx", "odt"])
def test_comments_round_trip_in_files(tmp_path, ext):
    f = tmp_path / ("c." + ext)
    docwrite.WRITERS[ext](commented(), str(f))
    r = docread.read_any(str(f))
    got = [(x.text, x.note) for b in r.blocks for x in b.runs if x.note]
    assert ("commented words", "Check this!") in got
    assert ("second", "Two\nlines") in got


def test_comments_through_the_editor(app):
    qd, imgs = doc_to_qt(commented())
    rng = comment_ranges(qd)
    assert [n for _, _, n in rng] == ["Check this!", "Two\nlines"]
    back = qt_to_doc(qd, imgs, "T", "Me", "en")
    assert [(x.text, x.note) for b in back.blocks for x in b.runs if x.note][0] == ("commented words", "Check this!")


def test_editor_add_and_delete_comment(app):
    from vidgrab.editor_gui import EditorPage
    pg = EditorPage(None)
    pg.edit.insertPlainText("Hello brave new world")
    c = pg.edit.textCursor()
    c.setPosition(6)
    c.setPosition(11, QTextCursor.KeepAnchor)
    pg._set_comment(6, 11, "nice word")
    assert pg._comment_at(8)[2] == "nice word"
    d = pg.current_doc()
    assert [(x.text, x.note) for b in d.blocks for x in b.runs if x.note] == [("brave", "nice word")]
    assert not any(x.u for b in d.blocks for x in b.runs)      # the dashed mark is not saved as underline
    pg._set_comment(6, 11, "")
    assert comment_ranges(pg.edit.document()) == []
    assert not any(x.note for b in pg.current_doc().blocks for x in b.runs)


def test_comments_dialog(app):
    from vidgrab.editor_comments_gui import CommentsDialog
    from vidgrab.editor_gui import EditorPage
    pg = EditorPage(None)
    pg.edit.insertPlainText("Hello brave new world")
    pg._set_comment(6, 11, "nice word")
    dlg = CommentsDialog(pg)
    assert dlg.list.count() == 1 and "brave" in dlg.list.item(0).text()
    dlg.list.setCurrentRow(0)
    dlg.go()
    assert pg.edit.textCursor().selectedText() == "brave"
    dlg.delete()
    assert dlg.list.count() == 0


def test_contrast():
    assert a11y.contrast("#000000") == pytest.approx(21, rel=0.01)
    assert a11y.contrast("#ffffff") == pytest.approx(1, rel=0.01)
    assert a11y.contrast("#aaaaaa") < 4.5


def test_doc_checks():
    from PIL import Image as PI
    import io
    buf = io.BytesIO()
    PI.new("RGB", (10, 10)).save(buf, "PNG")
    d = Doc("", "", "")
    d.add(para("Intro", "h", 1))
    d.add(para("Deep", "h", 3))
    d.add(make_image(buf.getvalue()))
    d.add(Para([Run("click here", link="https://x.org")]))
    d.add(Para([Run("pale", color="#cccccc")]))
    d.add(Table([[Cell([para("A")]), Cell([para("B")])], [Cell([para("1")]), Cell([para("2")])]]))
    for _ in range(4):
        d.add(Para([Run("")]))
    d.add(para("end"))
    titles = " | ".join(i.title for i in a11y.check_doc(d))
    for want in ("no title", "language", "jumps from 1 to 3", "no description", "does not say where", "Low contrast", "no header row", "empty paragraphs"):
        assert want in titles, want
    good = Doc("Good", "", "en")
    good.add(para("Intro", "h", 1))
    good.add(para("Hello world"))
    assert a11y.check_doc(good) == []
    assert "No problems" in a11y.summary([])


def test_pdf_checks_and_fix(tmp_path):
    d = pymupdf.open()
    for i in range(2):
        d.new_page().insert_text((72, 72), "Hello text page %d" % i)
    pg = d.new_page()
    pg.insert_image(pymupdf.Rect(50, 50, 200, 200), pixmap=pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False))
    data = d.tobytes()
    d.close()
    titles = " | ".join(i.title for i in a11y.check_pdf(data))
    assert "no title" in titles and "language is not set" in titles and "not tagged" in titles and "no real text" in titles
    out = str(tmp_path / "o.pdf")
    a11y.fix_pdf(data, out, "My title", "en")
    t2 = " | ".join(i.title for i in a11y.check_pdf(open(out, "rb").read()))
    assert "no title" not in t2 and "language is not set" not in t2


def test_access_dialog_and_page(app, tmp_path):
    from vidgrab.a11y_gui import AccessDialog, AccessPage
    dlg = AccessDialog(Doc(), None)
    assert dlg.issues
    pg = AccessPage(None)
    assert pg.fix_btn.isEnabled() is False
