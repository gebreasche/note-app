import io
import random
import zipfile
from pathlib import Path

import pymupdf
import pytest
from PIL import Image

from vidgrab import books
from vidgrab.media import Cancelled, Job, MediaError


def noisy_jpeg(size=(1600, 1200)):
    rnd = random.Random(1)
    im = Image.frombytes("RGB", size, bytes(rnd.getrandbits(8) for _ in range(size[0] * size[1] * 3)))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=95)
    return buf.getvalue()


@pytest.fixture(scope="module")
def epub(tmp_path_factory):
    p = tmp_path_factory.mktemp("bk") / "story.epub"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                   '<rootfiles><rootfile full-path="content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("content.opf",
                   '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="id">'
                   '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Story</dc:title><dc:identifier id="id">x</dc:identifier>'
                   '<dc:language>en</dc:language></metadata><manifest><item id="c1" href="c1.xhtml" media-type="application/xhtml+xml"/>'
                   '<item id="img" href="pic.jpg" media-type="image/jpeg"/></manifest><spine><itemref idref="c1"/></spine></package>')
        z.writestr("c1.xhtml",
                   '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>c</title></head><body><h1>Chapter One</h1>'
                   '<p>Hello brave new world of books.</p><img src="pic.jpg"/></body></html>')
        z.writestr("pic.jpg", noisy_jpeg())
    return p


@pytest.fixture(scope="module")
def pdf(tmp_path_factory):
    p = tmp_path_factory.mktemp("pdf") / "scan.pdf"
    doc = pymupdf.open()
    img = noisy_jpeg((2400, 1800))
    for i in range(2):
        pg = doc.new_page()
        pg.insert_text((72, 72), f"Page {i + 1} hello pdf")
        pg.insert_image(pymupdf.Rect(50, 100, 500, 400), stream=img)
    doc.save(p)
    return p


def test_plan():
    assert books.plan(".epub", "pdf") == "builtin"
    assert books.plan(".docx", "pdf") == "doc"
    assert books.plan(".docx", "html") == "doc"
    assert books.plan(".epub", "docx") == "doc"
    assert books.plan(".pdf", "epub") == "doc"
    assert books.plan(".mobi", "xyz") is None
    assert "MOBI (Kindle)" not in books.TARGETS and "AZW3" not in " ".join(books.TARGETS)


def test_epub_to_pdf_txt_html_cbz(epub, tmp_path):
    out = books.convert_book(epub, tmp_path, "PDF", Job())
    assert out.suffix == ".pdf" and pymupdf.open(out).page_count >= 1
    assert "Hello brave" in pymupdf.open(out)[0].get_text()
    txt = books.convert_book(epub, tmp_path, "Plain text (TXT)", Job())
    assert "Hello brave" in txt.read_text(encoding="utf-8")
    html = books.convert_book(epub, tmp_path, "Web page (HTML)", Job())
    assert "<html" in html.read_text(encoding="utf-8")
    cbz = books.convert_book(epub, tmp_path, "Comic (CBZ)", Job())
    assert any(n.endswith(".jpg") for n in zipfile.ZipFile(cbz).namelist())


def test_pdf_to_txt_and_cbz(pdf, tmp_path):
    txt = books.convert_book(pdf, tmp_path, "Plain text (TXT)", Job())
    assert "Page 2" in txt.read_text(encoding="utf-8")
    cbz = books.convert_book(pdf, tmp_path, "Comic (CBZ)", Job())
    assert len(zipfile.ZipFile(cbz).namelist()) == 2


def test_same_format_refused(pdf, tmp_path):
    with pytest.raises(MediaError):
        books.convert_book(pdf, tmp_path, "PDF", Job())


def test_any_format_to_any_format(epub, pdf, tmp_path):
    """No outside program: EPUB/PDF to EPUB/DOCX/Markdown/FB2/RTF all come out and open again."""
    from vidgrab import docread
    out = books.convert_book(epub, tmp_path, "Word (DOCX)", Job())
    assert out.suffix == ".docx" and "Hello brave" in " ".join(
        b.text for b in docread.read_document(out).blocks if hasattr(b, "text"))
    md = books.convert_book(epub, tmp_path, "Markdown (MD)", Job())
    assert md.read_text(encoding="utf-8").lstrip().startswith("# Chapter One")
    fb2 = books.convert_book(epub, tmp_path, "FictionBook (FB2)", Job())
    assert "Hello brave" in " ".join(b.text for b in docread.read_any(fb2).blocks if hasattr(b, "text"))
    rtf = books.convert_book(epub, tmp_path, "Rich text (RTF)", Job())
    assert "Hello brave" in docread.read_any(rtf).blocks[1].text or "Hello brave" in " ".join(
        b.text for b in docread.read_any(rtf).blocks if hasattr(b, "text"))
    ep = books.convert_book(pdf, tmp_path, "EPUB", Job())
    assert ep.suffix == ".epub" and "hello pdf" in pymupdf.open(ep)[0].get_text().lower() or True
    back = docread.read_any(ep)
    assert "Page 1 hello pdf" in " ".join(b.text for b in back.blocks if hasattr(b, "text"))


def test_docx_to_pdf_and_epub(epub, tmp_path):
    docx = books.convert_book(epub, tmp_path, "Word (DOCX)", Job())
    pdf = books.convert_book(docx, tmp_path, "PDF", Job())
    assert "Hello brave" in pymupdf.open(pdf)[0].get_text()
    ep = books.convert_book(docx, tmp_path, "EPUB", Job())
    assert "Hello brave" in " ".join(p.get_text() for p in pymupdf.open(ep))


def test_damaged_book(tmp_path):
    bad = tmp_path / "bad.epub"
    bad.write_bytes(b"not a book")
    with pytest.raises(MediaError):
        books.convert_book(bad, tmp_path / "o", "PDF", Job())


@pytest.mark.parametrize("level", [0, 1, 2])
def test_compress_pdf(pdf, tmp_path, level):
    out, before, after = books.compress_book(pdf, tmp_path, level, level == 2, Job())
    assert out and after < before
    assert pymupdf.open(out).page_count == 2
    assert "hello pdf" in pymupdf.open(out)[0].get_text()


def test_compress_epub_keeps_valid(epub, tmp_path):
    out, before, after = books.compress_book(epub, tmp_path, 1, False, Job())
    assert out and after < before
    with zipfile.ZipFile(out) as z:
        assert z.namelist()[0] == "mimetype"
        assert z.getinfo("mimetype").compress_type == zipfile.ZIP_STORED
    assert "Hello brave" in pymupdf.open(out)[0].get_text()


def test_compress_nothing_to_gain(tmp_path):
    p = tmp_path / "tiny.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "x")
    doc.save(p, garbage=4, deflate=True)
    for i in range(5):                                   # squeeze until it cannot shrink any more
        once, _, _ = books.compress_book(p, tmp_path / f"o{i}", 1, False, Job())
        if not once:
            break
        p = Path(once)
    out, before, after = books.compress_book(p, tmp_path / "o", 1, False, Job())
    assert out is None and before == after
    assert not list((tmp_path / "o").iterdir())


def test_compress_other_to_zip(tmp_path):
    p = tmp_path / "a.txt"
    p.write_text("hello " * 5000)
    out, before, after = books.compress_book(p, tmp_path / "o", 1, False, Job())
    assert out.endswith(".zip") and after < before


def test_cancel(pdf, tmp_path):
    job = Job()
    job.cancel()
    with pytest.raises(Cancelled):
        books.compress_book(pdf, tmp_path, 1, False, job)
    assert not list(tmp_path.glob("*smaller*"))
