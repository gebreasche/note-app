import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import shutil
from pathlib import Path

import pymupdf
import pytest
from PIL import Image, ImageDraw, ImageFont
from PySide6.QtWidgets import QApplication

from vidgrab import helpers
from test_ocr import DATA, FONT, needs_ocr, scan_page, scanned_pdf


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


def spin(app, ms=200):
    import time
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def wait_for(app, cond, secs=60):
    import time
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.05)
    return False


def text_pdf(path):
    d = pymupdf.open()
    d.new_page().insert_text((72, 100), "Plenty of ordinary text sits on this page of the book.", fontsize=12)
    d.save(path)


def test_looks_scanned(tmp_path):
    from vidgrab.reader_doc import BookDoc
    s, t = tmp_path / "s.pdf", tmp_path / "t.pdf"
    scanned_pdf(s, [scan_page(["words here"])] * 3)
    text_pdf(t)
    a, b = BookDoc(str(s)), BookDoc(str(t))
    try:
        assert a.looks_scanned() and not b.looks_scanned()
    finally:
        a.close()
        b.close()


def test_banner_shows_only_for_scans(app, tmp_path):
    from vidgrab.reader_gui import ReaderPage
    s, t = tmp_path / "s.pdf", tmp_path / "t.pdf"
    scanned_pdf(s, [scan_page(["words here"])])
    text_pdf(t)
    page = ReaderPage(None)
    page.resize(900, 700)
    page.show()
    page.open_path(str(s))
    tab = page.tabs.currentWidget()
    assert tab.scan_bar.isVisible()
    tab.scan_x.click()
    assert not tab.scan_bar.isVisible()
    page.open_path(str(t))
    assert not page.tabs.currentWidget().scan_bar.isVisible()
    page.shutdown()


def test_text_recognition_only_for_pdf_and_pictures(app, tmp_path):
    from vidgrab.reader_gui import ReaderPage
    f = tmp_path / "b.txt"
    f.write_text("hello")
    page = ReaderPage(None)
    page.recognise(str(f))
    assert "PDF files and pictures" in page.msg.text()
    page.shutdown()


def test_dialog_choices(app, tmp_path):
    from vidgrab.ocr_gui import OcrDialog, default_output
    s = tmp_path / "Old Book.pdf"
    scanned_pdf(s, [scan_page(["x"])])
    dlg = OcrDialog(None, str(s))
    assert dlg.langs() == ["eng", "amh"]
    dlg.amh.setChecked(False)
    dlg.other.setCurrentIndex(dlg.other.findData("fra"))
    assert dlg.langs() == ["eng", "fra"]
    assert dlg.out.text().endswith("Old Book (searchable).pdf") == (default_output(str(s)) == dlg.out.text())
    assert dlg.mode.currentData() == "auto" and dlg.pages.currentData() is True


@needs_ocr
def test_dialog_runs_and_the_copy_opens(app, tmp_path):
    from vidgrab.ocr_gui import OcrDialog
    from vidgrab.reader_gui import ReaderPage
    s = tmp_path / "scan.pdf"
    scanned_pdf(s, [scan_page(["The quick brown fox jumps", "over the lazy dog"])])
    dlg = OcrDialog(None, str(s))
    dlg.amh.setChecked(False)
    dlg.start()
    assert wait_for(app, lambda: dlg.result_path is not None, 90), dlg.status.text()
    assert Path(dlg.result_path).is_file() and "Done" in dlg.status.text()
    page = ReaderPage(None)
    page.open_path(dlg.result_path)
    tab = page.tabs.currentWidget()
    assert not tab.scan_bar.isVisible()                     # now it has text
    assert "quick brown fox" in tab.doc.page_text(0)
    page.shutdown()


@needs_ocr
def test_dialog_does_not_overwrite_the_original(app, tmp_path):
    from vidgrab.ocr_gui import OcrDialog
    s = tmp_path / "scan.pdf"
    scanned_pdf(s, [scan_page(["The quick brown fox jumps"])])
    before = s.read_bytes()
    dlg = OcrDialog(None, str(s))
    dlg.amh.setChecked(False)
    dlg.out.setText(str(s))
    dlg.start()
    assert wait_for(app, lambda: dlg.result_path is not None, 90), dlg.status.text()
    assert dlg.result_path != str(s) and s.read_bytes() == before


@needs_ocr
def test_dialog_cancel(app, tmp_path):
    from vidgrab.ocr_gui import OcrDialog
    s = tmp_path / "scan.pdf"
    scanned_pdf(s, [scan_page(["a few words on this scanned page"])] * 6)
    dlg = OcrDialog(None, str(s))
    dlg.amh.setChecked(False)
    dlg.start()
    spin(app, 300)
    dlg._cancel()
    assert wait_for(app, lambda: dlg.worker is None, 60)
    assert "Cancelled" in dlg.status.text() and dlg.result_path is None
    assert not Path(dlg.out.text()).exists()


@needs_ocr
def test_batch_makes_copies_skips_existing_and_library_forgets_done_scans(app, tmp_path):
    from vidgrab.ocr_gui import BatchOcrDialog, default_output
    from vidgrab.library_index import LibraryIndex, IndexJob
    a, b, c = tmp_path / "a.pdf", tmp_path / "b.pdf", tmp_path / "c.pdf"
    scanned_pdf(a, [scan_page(["The quick brown fox jumps"])])
    scanned_pdf(b, [scan_page(["over the lazy dog near here"])])
    text_pdf(c)
    Path(default_output(b)).write_bytes(b"already")              # b already has a copy: skipped
    dlg = BatchOcrDialog(None, [a, b, c])
    dlg.amh.setChecked(False)
    dlg.start()
    assert wait_for(app, lambda: dlg.worker is None and dlg.bar.value() == 1000, 120), dlg.status.text()
    assert Path(default_output(a)).is_file()
    assert Path(default_output(b)).read_bytes() == b"already"
    assert "Finished: 1 of 3" in dlg.status.text()
    assert dlg.items[str(c)].text().startswith("–")
    assert "quick brown fox" in pymupdf.open(default_output(a))[0].get_text()


def test_library_does_not_list_scans_that_have_a_copy(tmp_path):
    from vidgrab.library_index import LibraryIndex
    from vidgrab.ocr_gui import default_output
    idx = LibraryIndex(tmp_path / "idx.sqlite")
    s = tmp_path / "scan.pdf"
    scanned_pdf(s, [scan_page(["x"])])
    idx.db.execute("INSERT INTO files VALUES (?,?,?,?,?,?,?,0)", (str(s), 1, 1, 1, 1, "scan", 0))
    idx.db.execute("UPDATE files SET ok=1, textpages=0 WHERE path=?", (str(s),))
    assert idx.textless() == [str(s)] and idx.stats()[1] == 1
    Path(default_output(str(s))).write_bytes(b"x")
    assert idx.textless() == [] and idx.stats()[1] == 0
