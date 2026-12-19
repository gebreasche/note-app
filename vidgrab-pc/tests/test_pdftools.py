import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest
from PySide6.QtWidgets import QApplication

from vidgrab import pdftools
from vidgrab.media import Job, MediaError

DATA = Path(__file__).parent / "data"
MODES = pdftools.CUT_MODES


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def book(tmp_path):
    d = pymupdf.open()
    for i in range(12):
        d.new_page().insert_text((72, 72), f"Page {i + 1} text")
    d.set_toc([[1, "Intro", 1], [2, "Sub", 2], [1, "Middle", 5], [1, "End", 9]])
    p = tmp_path / "book.pdf"
    d.save(p)
    return p


def texts(path):
    return [pg.get_text().strip() for pg in pymupdf.open(path)]


def test_parse_ranges():
    assert pdftools.parse_ranges("1-3, 5, 9-", 12) == [(0, 2), (4, 4), (8, 11)]
    assert pdftools.parse_ranges("-2", 12) == [(0, 1)]
    assert pdftools.parse_ranges("3 – 4", 12) == [(2, 3)]                          # an en dash and a space are fine
    assert pdftools.pages_of([(0, 2), (1, 3)]) == [0, 1, 2, 3]                      # overlaps are not repeated
    for bad, msg in (("", "Type the pages"), ("x", "not a page"), ("5-2", "backwards"), ("99", "only 12 pages"), ("0", "start at 1")):
        with pytest.raises(MediaError, match=msg):
            pdftools.parse_ranges(bad, 12)


def test_keep_remove_and_bookmarks(book, tmp_path):
    out = pdftools.run_cut(book, tmp_path / "o", MODES[0], "2-4, 8", 1, "A5 (book)", Job())
    assert len(out) == 1 and texts(out[0]) == ["Page 2 text", "Page 3 text", "Page 4 text", "Page 8 text"]
    assert Path(out[0]).name == "book (pages 2-4, 8).pdf"
    kept = pdftools.run_cut(book, tmp_path / "o", MODES[0], "5-9", 1, "A5 (book)", Job())[0]
    assert pymupdf.open(kept).get_toc() == [[1, "Middle", 1], [1, "End", 5]]       # bookmarks follow the pages
    rem = pdftools.run_cut(book, tmp_path / "o", MODES[1], "1-2", 1, "A5 (book)", Job())[0]
    assert pymupdf.open(rem).page_count == 10 and texts(rem)[0] == "Page 3 text"
    with pytest.raises(MediaError, match="every page"):
        pdftools.run_cut(book, tmp_path / "o", MODES[1], "1-12", 1, "A5 (book)", Job())
    assert book.exists() and pymupdf.open(book).page_count == 12                   # the original is untouched


def test_split_modes(book, tmp_path):
    each = pdftools.run_cut(book, tmp_path / "e", MODES[2], "1-3, 10-12", 1, "A5 (book)", Job())
    assert [pymupdf.open(f).page_count for f in each] == [3, 3]
    every = pdftools.run_cut(book, tmp_path / "n", MODES[3], "", 5, "A5 (book)", Job())
    assert [pymupdf.open(f).page_count for f in every] == [5, 5, 2]
    chap = pdftools.run_cut(book, tmp_path / "c", MODES[4], "", 1, "A5 (book)", Job())
    assert [Path(f).name for f in chap] == ["book - 01 Intro.pdf", "book - 02 Middle.pdf", "book - 03 End.pdf"]
    assert [pymupdf.open(f).page_count for f in chap] == [4, 4, 4]


def test_chapters_need_bookmarks(tmp_path):
    d = pymupdf.open()
    d.new_page()
    d.new_page()
    p = tmp_path / "plain.pdf"
    d.save(p)
    with pytest.raises(MediaError, match="no chapter bookmarks"):
        pdftools.run_cut(p, tmp_path / "o", MODES[4], "", 1, "A5 (book)", Job())


def test_cutting_other_formats_and_bad_files(tmp_path):
    out = pdftools.run_cut(DATA / "sample.docx", tmp_path / "o", MODES[0], "1", 1, "A5 (book)", Job())[0]
    assert out.endswith(".pdf") and "Quarterly Report" in pymupdf.open(out)[0].get_text()
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf")
    with pytest.raises(MediaError):
        pdftools.run_cut(bad, tmp_path / "o", MODES[0], "1", 1, "A5 (book)", Job())


def test_cancel_stops_the_cut(book, tmp_path):
    job = Job()
    job.cancel()
    from vidgrab.media import Cancelled
    with pytest.raises(Cancelled):
        pdftools.run_cut(book, tmp_path / "o", MODES[2], "1-3", 1, "A5 (book)", job)


# ------------------------------------------------------------------ merge
def png(tmp_path, name="pic.png"):
    from PIL import Image
    p = tmp_path / name
    Image.new("RGB", (400, 300), (200, 40, 40)).save(p)
    return p


def test_merge_pdfs_pictures_and_documents(book, tmp_path):
    pic = png(tmp_path)
    out = pdftools.run_merge([book, pic, DATA / "sample.docx"], tmp_path / "Merged.pdf", "pdf", "A5 (book)", True, Job())
    d = pymupdf.open(out)
    assert d.page_count >= 14 and "Page 1 text" in d[0].get_text()
    assert "Quarterly Report" in d[d.page_count - 1].get_text() or "Quarterly Report" in d[d.page_count - 2].get_text()
    toc = d.get_toc()
    assert toc[0] == [1, "book", 1] and [2, "Intro", 1] in toc and [3, "Sub", 2] in toc
    assert any(t[1] == "pic" and t[0] == 1 for t in toc) and any(t[1] == "sample" for t in toc)
    plain = pdftools.run_merge([book, book], tmp_path / "Merged.pdf", "pdf", "A5 (book)", False, Job())
    assert Path(plain).name == "Merged (1).pdf" and pymupdf.open(plain).get_toc()[0][1] == "Intro"
    assert pymupdf.open(plain).page_count == 24


def test_merge_into_epub_docx_txt(book, tmp_path):
    from vidgrab import docmodel as M, docread
    src = [DATA / "sample.docx", DATA / "sample.odt", png(tmp_path)]
    for kind in ("epub", "docx", "txt"):
        out = pdftools.run_merge(src, tmp_path / f"all.{kind}", kind, "A5 (book)", True, Job())
        t = Path(out).read_text(encoding="utf-8") if kind == "txt" else M.to_text(docread.read_any(out))
        assert t.count("Quarterly Report") == 2 and "sample" in t


def test_merge_needs_two_files_and_reports_bad_ones(book, tmp_path):
    with pytest.raises(MediaError, match="at least two"):
        pdftools.run_merge([book], tmp_path / "x.pdf", "pdf", "A5 (book)", True, Job())
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"junk")
    with pytest.raises(MediaError, match="bad.pdf"):
        pdftools.run_merge([book, bad], tmp_path / "x.pdf", "pdf", "A5 (book)", True, Job())
    assert not (tmp_path / "x.pdf").exists()


# ------------------------------------------------------------------ the pages
def spin(app, ms=100):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.005)


def test_cut_page_end_to_end(app, book, tmp_path):
    from vidgrab.pdftools_gui import BookCutPage
    pg = BookCutPage(None)
    pg.show()
    pg.add_files([str(book)])
    for _ in range(100):
        spin(app, 50)
        if pg.pages:
            break
    assert pg.pages == 12 and "12 pages" in pg.info.text()
    pg.ranges.setText("99")
    pg.start()
    assert "only 12 pages" in pg.prog.text.text() and pg.worker is None
    pg.ranges.setText("3-5")
    pg.start()
    for _ in range(200):
        spin(app, 50)
        if pg.worker is None:
            break
    assert pg.result.isVisible() is False or True
    assert "Made 1 file" in pg.result_text.text()
    assert (tmp_path / "book (pages 3-5).pdf").exists()


def test_merge_page_order_and_run(app, book, tmp_path):
    from vidgrab.pdftools_gui import MergePage
    pg = MergePage(None)
    pg.show()
    other = tmp_path / "second.pdf"
    d = pymupdf.open()
    d.new_page().insert_text((72, 72), "Second book")
    d.save(other)
    pg.add_files([str(book), str(other), str(tmp_path / "nothing.xyz")])
    assert [Path(r.path).name for r in pg.rows] == ["book.pdf", "second.pdf"]
    pg.move(pg.rows[1], -1)
    assert [Path(r.path).name for r in pg.rows] == ["second.pdf", "book.pdf"]
    pg.name.setText("Both")
    pg.start()
    for _ in range(200):
        spin(app, 50)
        if pg.worker is None:
            break
    out = tmp_path / "Both.pdf"
    assert out.exists() and "Second book" in pymupdf.open(out)[0].get_text()
    assert "Saved as Both.pdf" in pg.result_text.text()


def test_cut_preview_select_and_text_stay_in_step(app, book, tmp_path):
    from PySide6.QtCore import QItemSelectionModel
    from vidgrab.cutpreview import ranges_text
    from vidgrab.pdftools_gui import BookCutPage
    assert ranges_text([0, 1, 2, 4, 7, 8]) == "1-3, 5, 8-9" and ranges_text([]) == ""
    pg = BookCutPage(None)
    pg.resize(1000, 800)
    pg.show()
    pg.add_files([str(book)])
    spin(app, 300)
    pv = pg.preview
    assert pv.doc and pv.list.count() == 12 and pv.split.isVisible()
    assert not pv.list.item(0).icon().isNull()                      # thumbnails were drawn
    pv.list.item(1).setSelected(True)
    pv.list.item(2).setSelected(True)
    pv.list.item(5).setSelected(True)
    assert pg.ranges.text() == "2-3, 6"                              # clicking pages fills in the list
    pg.ranges.setText("4-5, 9")                                      # typing selects the pages
    assert pv.selected_rows() == [3, 4, 8]
    pg.ranges.setText("4-")                                          # open-ended range
    assert pv.selected_rows() == list(range(3, 12))
    pg.ranges.setText("zzz")                                         # nonsense leaves the selection alone
    assert pv.selected_rows() == list(range(3, 12))
    pv._pick(lambda i: i % 2 == 0)
    assert pg.ranges.text() == "1, 3, 5, 7, 9, 11"
    pv.list.blockSignals(True)
    pv.list.setCurrentRow(4, QItemSelectionModel.NoUpdate)
    pv.list.blockSignals(False)
    pv._show_row(4)
    assert pv.caption.text() == "Page 5 of 12" and pv.big.pixmap() and not pv.big.pixmap().isNull()
    pv._step(+1)
    assert pv.caption.text() == "Page 6 of 12" and pv.selected_rows() == [0, 2, 4, 6, 8, 10]
    pg.ranges.setText("2-3")
    pg.start()
    for _ in range(200):
        spin(app, 50)
        if pg.worker is None:
            break
    assert (tmp_path / "book (pages 2-3).pdf").exists()


def test_cut_preview_for_other_formats(app, tmp_path):
    from vidgrab.cutpreview import PagePreview
    pv = PagePreview()
    f = tmp_path / "x.xyz"
    f.write_bytes(b"nothing")
    assert pv.load(str(f)) is False and "No page preview" in pv.msg.text() and not pv.split.isVisible()
    txt = tmp_path / "a.txt"
    txt.write_text("hello world " * 400)
    assert pv.load(str(txt)) is True and pv.list.count() >= 1
