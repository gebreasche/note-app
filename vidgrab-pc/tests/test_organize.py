import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest
from PySide6.QtWidgets import QApplication

from vidgrab import pdforganize as po
from vidgrab.media import MediaError

DATA = Path(__file__).parent / "data"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def book(tmp_path):
    d = pymupdf.open()
    for i in range(6):
        d.new_page().insert_text((72, 72), f"Page {i + 1}")
    d.set_toc([[1, "Intro", 1], [1, "Middle", 3], [1, "End", 5]])
    d.set_metadata({"title": "My book", "author": "Me"})
    p = tmp_path / "book.pdf"
    d.save(p)
    return p


def texts(path):
    d = pymupdf.open(path)
    return [pg.get_text().strip() for pg in d]


def test_load_and_sizes(book):
    data = po.load_pdf_bytes(book)
    assert len(po.page_sizes(data)) == 6
    assert po.render_thumb(data, 0, 100)[:4] == b"\x89PNG"


def test_load_other_formats_and_errors(tmp_path):
    assert len(po.page_sizes(po.load_pdf_bytes(DATA / "sample.docx"))) >= 1
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"nope")
    with pytest.raises(MediaError):
        po.load_pdf_bytes(bad)
    with pytest.raises(MediaError):
        po.load_pdf_bytes(tmp_path / "missing.pdf")


def test_build_reorder_delete_rotate_duplicate_blank(book, tmp_path):
    data = po.load_pdf_bytes(book)
    items = [{"src": 0, "page": 5, "rot": 0}, {"src": 0, "page": 0, "rot": 90}, {"src": 0, "page": 0, "rot": 0},
             {"src": po.BLANK, "page": 0, "rot": 0}, {"src": 0, "page": 2, "rot": 180}]
    out = po.build([data], items, tmp_path / "o.pdf")
    d = pymupdf.open(out)
    assert d.page_count == 5
    assert [t for t in texts(out)] == ["Page 6", "Page 1", "Page 1", "", "Page 3"]
    assert [pg.rotation for pg in d] == [0, 90, 0, 0, 180]
    assert d[3].rect.width == pytest.approx(d[2].rect.width)
    # bookmarks follow their pages; the deleted ones are gone
    assert [(t[1], t[2]) for t in d.get_toc()] == [("Intro", 2), ("Middle", 5)]
    assert d.metadata["title"] == "My book"
    assert not (tmp_path / "o.pdf.part").exists()


def test_build_inserts_from_second_source_and_overwrites_original(book, tmp_path):
    a = po.load_pdf_bytes(book)
    b = po.load_pdf_bytes(DATA / "sample.docx")
    items = [{"src": 0, "page": 0, "rot": 0}, {"src": 1, "page": 0, "rot": 0}]
    out = po.build([a, b], items, book)                  # saving over the file it was read from works
    assert pymupdf.open(out).page_count == 2
    assert "Quarterly Report" in pymupdf.open(out)[1].get_text()


def test_build_rejects_empty_and_stale_plans(book, tmp_path):
    data = po.load_pdf_bytes(book)
    with pytest.raises(MediaError):
        po.build([data], [], tmp_path / "x.pdf")
    with pytest.raises(MediaError):
        po.build([data], [{"src": 0, "page": 99, "rot": 0}], tmp_path / "x.pdf")


def settle(page, app):
    import time
    t = time.time()
    while page.timer.isActive() and time.time() - t < 20:
        app.processEvents()


def test_window_edit_undo_save(app, book, tmp_path):
    from vidgrab.pdforganize_gui import OrganizePage
    pg = OrganizePage(None)
    pg._opened(str(book), po.load_pdf_bytes(book))
    settle(pg, app)
    assert pg.list.count() == 6 and not pg.list.item(0).icon().isNull()
    pg.list.item(1).setSelected(True)
    pg.list.item(2).setSelected(True)
    pg.delete()
    assert pg.list.count() == 4
    pg.do_undo()
    assert pg.list.count() == 6
    pg.do_redo()
    assert pg.list.count() == 4
    pg.list.clearSelection()
    pg.list.item(0).setSelected(True)
    pg.rotate(90)
    pg.duplicate()
    pg.add_blank()
    assert pg.list.count() == 6
    pg.list.clearSelection()
    pg.reverse()                                          # nothing selected -> every page
    settle(pg, app)
    dest = str(tmp_path / "w.pdf")
    pg.save_to(dest)
    import time
    t = time.time()
    while pg.worker and time.time() - t < 20:
        app.processEvents()
        time.sleep(0.02)
    d = pymupdf.open(dest)
    assert d.page_count == 6
    assert sorted(texts(dest)) == sorted(["", "Page 1", "Page 1", "Page 4", "Page 5", "Page 6"])
    assert sorted(pg_.rotation for pg_ in d) == [0, 0, 0, 0, 0, 90] or sorted(pg_.rotation for pg_ in d) == [0, 0, 0, 0, 90, 90]


def test_window_will_not_delete_everything(app, book):
    from vidgrab.pdforganize_gui import OrganizePage
    pg = OrganizePage(None)
    pg._opened(str(book), po.load_pdf_bytes(book))
    pg.list.selectAll()
    pg.delete()
    assert pg.list.count() == 6
