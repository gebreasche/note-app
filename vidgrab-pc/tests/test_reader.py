import os
import time
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest
from PySide6.QtWidgets import QApplication

from vidgrab.media import MediaError
from vidgrab.reader_doc import BookDoc
from vidgrab.reader_view import GAP, MARGIN, PageView


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def spin(app, ms=300):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.005)


def make_pdf(path, pages, size=(595, 842)):
    d = pymupdf.open()
    for i in range(pages):
        pg = d.new_page(width=size[0], height=size[1])
        pg.insert_text((72, 100), f"Page number {i + 1}", fontsize=24)
    d.save(path)
    return path


def make_epub(path, paragraphs=400):
    body = "".join(f"<p>Paragraph {i}. The quick brown fox jumps over the lazy dog again and again.</p>"
                   for i in range(paragraphs))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                   '<rootfiles><rootfile full-path="c.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("c.opf",
                   '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="i">'
                   '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>My Story</dc:title>'
                   '<dc:identifier id="i">x</dc:identifier><dc:language>en</dc:language></metadata><manifest>'
                   '<item id="c" href="c.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="c"/>'
                   "</spine></package>")
        z.writestr("c.xhtml", f'<html xmlns="http://www.w3.org/1999/xhtml"><head><title>c</title></head><body>'
                              f"<h1>Chapter One</h1>{body}</body></html>")
    return path


# ------------------------------------------------------------------ BookDoc
def test_pdf_doc(tmp_path):
    d = BookDoc(make_pdf(tmp_path / "a.pdf", 5))
    assert d.page_count == 5 and not d.reflowable and d.is_pdf
    assert d.page_sizes()[0] == (595, 842)
    data, w, h, stride = d.render(0, 1.0)
    assert (w, h) == (595, 842) and len(data) == stride * h
    data2x = d.render(0, 2.0)
    assert data2x[1] == 1190


def test_mixed_page_sizes(tmp_path):
    p = tmp_path / "m.pdf"
    d = pymupdf.open()
    d.new_page(width=300, height=400)
    d.new_page(width=600, height=200)
    d.save(p)
    assert BookDoc(p).page_sizes() == [(300, 400), (600, 200)]


def test_epub_reflows_and_text_size(tmp_path):
    d = BookDoc(make_epub(tmp_path / "b.epub"))
    assert d.reflowable and d.title == "My Story"
    n = d.page_count
    assert n > 3
    d.set_font_size(d.font_size + 4)
    assert d.page_count > n          # bigger text -> more pages
    assert d.outline() == [] or d.outline()[0].page >= 0


def test_outline(tmp_path):
    p = make_pdf(tmp_path / "t.pdf", 4)
    d = pymupdf.open(p)
    d.set_toc([[1, "Intro", 1], [2, "Part", 3], [1, "End", 4]])
    d.saveIncr()
    o = BookDoc(p).outline()
    assert [(x.level, x.title, x.page) for x in o] == [(1, "Intro", 0), (2, "Part", 2), (1, "End", 3)]


def test_errors(tmp_path):
    with pytest.raises(MediaError, match="can't be opened here yet"):
        BookDoc(tmp_path / "x.docx")
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"nope")
    with pytest.raises(MediaError):
        BookDoc(bad)
    enc = tmp_path / "enc.pdf"
    d = pymupdf.open()
    d.new_page()
    d.save(enc, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="secret")
    with pytest.raises(MediaError, match="password"):
        BookDoc(enc)


# ------------------------------------------------------------------ PageView
@pytest.fixture()
def view(app, tmp_path):
    v = PageView()
    v.resize(800, 600)
    v.show()
    spin(app, 50)
    return v


def test_layout_and_fit_width(app, view, tmp_path):
    view.set_doc(BookDoc(make_pdf(tmp_path / "a.pdf", 10)))
    spin(app, 100)
    assert view.fit_width
    assert view.zoom == pytest.approx((view.viewport().width() - 2 * MARGIN) / 595, rel=1e-3)
    assert view.offsets[0] == MARGIN
    h0 = round(842 * view.zoom)
    assert view.offsets[1] - view.offsets[0] == h0 + GAP
    assert view.verticalScrollBar().maximum() == view.total_h - view.viewport().height()


def test_fit_width_is_capped(app, tmp_path):
    v = PageView()
    v.resize(2400, 700)
    v.show()
    v.set_doc(BookDoc(make_pdf(tmp_path / "w.pdf", 3)))
    assert v.zoom == 1.5 and v.fit_width
    v.close()


def test_goto_page_and_signal(app, view, tmp_path):
    view.set_doc(BookDoc(make_pdf(tmp_path / "a.pdf", 20)))
    got = []
    view.page_changed.connect(got.append)
    view.goto_page(7)
    spin(app, 50)
    assert view.current_page() == 7 and got[-1] == 7
    view.goto_page(999)
    assert view.current_page() == 19
    view.goto_page(-5)
    assert view.current_page() == 0


def test_zoom_keeps_reading_position(app, view, tmp_path):
    view.set_doc(BookDoc(make_pdf(tmp_path / "a.pdf", 30)))
    view.goto_page(12)
    spin(app, 50)
    before = view.current_page()
    view.set_zoom(2.0)
    spin(app, 50)
    assert view.zoom == 2.0 and not view.fit_width
    assert view.current_page() == before
    view.set_zoom(0.01)
    assert view.zoom == 0.2          # clamped
    view.set_fit_width()
    assert view.fit_width


def test_renders_visible_pages_and_bounds_cache(app, view, tmp_path):
    view.set_doc(BookDoc(make_pdf(tmp_path / "big.pdf", 300)))
    spin(app, 400)
    first, last = view.visible_range()
    assert first == 0 and last >= 0
    assert all(view._key(i) in view.cache for i in range(first, last + 1))
    for p in range(0, 300, 7):          # scroll through the whole book
        view.goto_page(p)
        spin(app, 15)
    spin(app, 300)
    assert len(view.cache) <= 40
    assert all(view._key(i) in view.cache for i in range(*[view.visible_range()[0], view.visible_range()[1] + 1]))


def test_rendered_page_contains_text(app, view, tmp_path):
    view.set_doc(BookDoc(make_pdf(tmp_path / "a.pdf", 2)))
    spin(app, 300)
    img = view.cache[view._key(0)].toImage()
    dark = sum(1 for x in range(0, img.width(), 2) for y in range(0, img.height(), 2)
               if img.pixelColor(x, y).value() < 100)
    assert dark > 50                      # black text pixels on white paper


def test_text_size_keeps_progress(app, view, tmp_path):
    doc = BookDoc(make_epub(tmp_path / "b.epub", 600))
    view.set_doc(doc)
    n = doc.page_count
    view.goto_page(n // 2)
    prog = view.progress()
    doc.set_font_size(doc.font_size + 3)
    view.relayout_keep_position(prog)
    assert abs(view.progress() - prog) < 0.05
    assert doc.page_count > n


def test_many_pages_open_fast(app, tmp_path):
    p = make_pdf(tmp_path / "long.pdf", 2000)
    t = time.time()
    d = BookDoc(p)
    d.page_sizes()
    assert time.time() - t < 8
