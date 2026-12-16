import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pymupdf
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from vidgrab import ocr
from vidgrab.media import MediaError
from test_ocr import DATA, needs_ocr, scan_page, scanned_pdf


@pytest.fixture()
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDGRAB_HELPERS_DIR", str(tmp_path / "helpers"))
    monkeypatch.setenv("VIDGRAB_BUNDLED_DIR", str(tmp_path / "nobundle"))
    monkeypatch.setenv("VIDGRAB_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("VIDGRAB_NOTES_DIR", str(tmp_path / "notes"))
    if DATA.exists():
        monkeypatch.setenv("VIDGRAB_TESSDATA", str(DATA))


def fake_ocr_pdf(path, texts_conf):
    """A scanned-looking PDF with a stored word layer, made without Tesseract: words (text, conf) laid out on one line."""
    d = pymupdf.open()
    pages = {}
    for pno, items in enumerate(texts_conf):
        pg = d.new_page(width=612, height=792)
        words, x = [], 50.0
        for k, (t, c) in enumerate(items):
            words.append(ocr.Word(t, c, x, 100, x + 12 * len(t), 118, 1, 1, 1))
            x += 12 * len(t) + 8
        ocr.add_text_layer(pg, words, 1.0)
        pages[pno] = (612.0, 792.0, words)
    d.embfile_add(ocr.LAYER_NAME, ocr.words_to_json(pages).encode("utf-8"), filename=ocr.LAYER_NAME)
    d.save(path)
    d.close()


def test_review_needs_stored_words(app, tmp_path):
    from vidgrab.ocr_review import ReviewDialog
    p = tmp_path / "plain.pdf"
    d = pymupdf.open()
    d.new_page().insert_text((72, 100), "hello", fontsize=12)
    d.save(p)
    with pytest.raises(MediaError, match="no recognised-text data"):
        ReviewDialog(None, str(p))


def test_walk_through_doubts_and_correct(app, tmp_path):
    from vidgrab.ocr_review import ReviewDialog
    p = tmp_path / "o.pdf"
    fake_ocr_pdf(p, [[("The", 95), ("qnick", 41), ("brown", 90), ("fax", 55)], [("Second", 93), ("pagc", 30)]])
    dlg = ReviewDialog(None, str(p))
    assert dlg.count.text().startswith("2 doubtful word(s) on this page · 3 in the book")
    assert dlg.words()[dlg.sel].text == "qnick"                 # starts on the first doubt
    dlg.edit.setText("quick")
    dlg.accept_word()
    assert dlg.words()[dlg.sel].text == "fax"                    # moved to the next doubt
    dlg.edit.setText("fox")
    dlg.accept_word()
    assert dlg.cur == 1 and dlg.words()[dlg.sel].text == "pagc"   # crossed to the next page
    dlg.edit.setText("page")
    dlg.accept_word()
    assert dlg.total_flagged() == 0 and dlg.dirty
    out = dlg.save(str(tmp_path / "fixed.pdf"))
    d = pymupdf.open(out)
    assert "The quick brown fox" in d[0].get_text() and "Second page" in d[1].get_text()
    assert ocr.read_layer_full(d)[0][2][1].conf == 100.0
    dlg.dirty = False
    dlg.close()


def test_accepting_without_change_keeps_the_text_and_clears_the_flag(app, tmp_path):
    from vidgrab.ocr_review import ReviewDialog
    p = tmp_path / "o.pdf"
    fake_ocr_pdf(p, [[("Gebre", 50), ("Selassie", 60)]])
    dlg = ReviewDialog(None, str(p))
    dlg.accept_word()
    assert dlg.words()[0].text == "Gebre" and dlg.words()[0].conf == 100.0 and not dlg.text_changed
    dlg.dirty = False
    dlg.close()


def test_threshold_changes_what_is_flagged(app, tmp_path):
    from vidgrab.ocr_review import ReviewDialog
    p = tmp_path / "o.pdf"
    fake_ocr_pdf(p, [[("a", 95), ("b", 85), ("c", 60)]])
    dlg = ReviewDialog(None, str(p))
    assert len(dlg.flagged()) == 1
    dlg.thr.setValue(90)
    assert len(dlg.flagged()) == 2
    dlg.dirty = False
    dlg.close()


def test_delete_and_join(app, tmp_path):
    from vidgrab.ocr_review import ReviewDialog
    p = tmp_path / "o.pdf"
    fake_ocr_pdf(p, [[("junk", 20), ("Add", 90), ("is", 90), ("Ababa", 90)]])
    dlg = ReviewDialog(None, str(p))
    assert dlg.words()[dlg.sel].text == "junk"
    dlg.delete_word()
    assert [w.text for w in dlg.words()] == ["Add", "is", "Ababa"]
    dlg.select(0)
    dlg.edit.setText("Addis")
    dlg.join_next()                                             # "Addis" + "is" ... first fix: join Add + is
    assert dlg.words()[0].text == "Addisis"
    dlg.select(0)
    dlg.edit.setText("Addis")
    dlg.accept_word()
    out = dlg.save(str(tmp_path / "f.pdf"))
    t = pymupdf.open(out)[0].get_text()
    assert "Addis Ababa" in t and "junk" not in t
    dlg.dirty = False
    dlg.close()


def test_clicking_a_word_selects_it(app, tmp_path):
    from vidgrab.ocr_review import ReviewDialog
    p = tmp_path / "o.pdf"
    fake_ocr_pdf(p, [[("one", 95), ("two", 95), ("three", 95)]])
    dlg = ReviewDialog(None, str(p))
    r = dlg.canvas.box(2)
    QTest.mouseClick(dlg.canvas, Qt.LeftButton, Qt.NoModifier, QPoint(int(r.center().x()), int(r.center().y())))
    assert dlg.sel == 2 and dlg.edit.text() == "three"
    dlg.dirty = False
    dlg.close()


@needs_ocr
def test_reader_review_replaces_the_file_and_reopens(app, tmp_path, monkeypatch):
    from vidgrab.reader_gui import ReaderPage
    import vidgrab.ocr_review as rv
    src, o = tmp_path / "s.pdf", tmp_path / "o.pdf"
    scanned_pdf(src, [scan_page(["The quick brown fox jumps", "over the lazy dog"])])
    ocr.ocr_document(src, o, ["eng"])
    page = ReaderPage(None)
    page.open_path(str(o))
    tab = page.tabs.currentWidget()
    assert tab.review_btn.isVisibleTo(tab)

    class Auto(rv.ReviewDialog):
        def exec(self):
            self.layers[0][2][1].text = "slow"
            self.text_changed.add(0)
            self.dirty = True
            self.save()
            self.dirty = False
            self.close()
            return 1
    monkeypatch.setattr(rv, "ReviewDialog", Auto)
    page.review_text()
    cur = page.tabs.currentWidget()
    assert cur.path == str(o) and "The slow brown fox" in cur.doc.page_text(0)
    assert "Corrections saved" in page.msg.text()
    page.shutdown()


def test_export_text_docx_and_txt_include_corrections(app, tmp_path):
    import zipfile
    from vidgrab.ocr_review import ReviewDialog
    p = tmp_path / "o.pdf"
    fake_ocr_pdf(p, [[("Selam", 95), ("ኢትዮጽያ", 40)], [("Second", 90), ("page", 90)]])
    dlg = ReviewDialog(None, str(p))
    dlg.edit.setText("ኢትዮጵያ")
    dlg.accept_word()
    t = dlg.export_to(str(tmp_path / "out.txt"))
    txt = Path(t).read_text(encoding="utf-8")
    assert "Selam ኢትዮጵያ" in txt and "--- Page 2 ---" in txt and "Second page" in txt
    dx = dlg.export_to(str(tmp_path / "out.docx"))
    xml = zipfile.ZipFile(dx).read("word/document.xml").decode("utf-8")
    assert "ኢትዮጵያ" in xml and "Nyala" in xml and "Page 2" in xml
    assert dlg.doc.page_count == 2                             # the dialog's own document is still usable
    dlg.dirty = False
    dlg.close()
