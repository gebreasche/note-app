"""PDF to DOCX keeps the page: size, margins, columns, tables, alignment, headers and footers with page numbers."""
import re
import zipfile

import pymupdf
import pytest

from vidgrab import books, docwrite, pdf_layout
from vidgrab.docmodel import Image, Para, Section, Table
from vidgrab.media import Job

LOREM = ("The quick brown fox jumps over the lazy dog while the committee reviews the annual figures for every region. " * 6)


def _make_pdf(path, pages=3):
    doc = pymupdf.open()
    for n in range(pages):
        pg = doc.new_page(width=595, height=842)
        pg.insert_htmlbox(pymupdf.Rect(72, 80, 523, 700),
                          f"<h1 style='text-align:center'>Chapter {n + 1}</h1>"
                          f"<p style='text-align:justify;text-indent:20pt'>{LOREM}</p>"
                          f"<p style='text-align:justify'>{LOREM}</p>"
                          "<table style='border-collapse:collapse'><tr>"
                          "<td style='border:1px solid black;width:120pt;background:#dddddd'><b>Region</b></td>"
                          "<td style='border:1px solid black;width:120pt;background:#dddddd'><b>Sales</b></td></tr>"
                          "<tr><td style='border:1px solid black'>North</td><td style='border:1px solid black'>1200</td></tr>"
                          "<tr><td style='border:1px solid black'>South</td><td style='border:1px solid black'>900</td></tr></table>")
        pg.insert_text((72, 40), "Annual Report 2026", fontsize=9)
        pg.insert_text((290, 810), f"Page {n + 1}", fontsize=9)
    doc.save(path)
    return path


def _xml(docx, part="word/document.xml"):
    return zipfile.ZipFile(docx).read(part).decode("utf8")


@pytest.fixture(scope="module")
def layout(tmp_path_factory):
    d = tmp_path_factory.mktemp("lay")
    pdf = _make_pdf(str(d / "r.pdf"))
    doc = pdf_layout.read_pdf_layout(pdf)
    out = d / "r.docx"
    docwrite.write_docx(doc, str(out))
    return doc, out


def test_page_size_and_margins(layout):
    doc, out = layout
    assert round(doc.page["w"]) == 595 and round(doc.page["h"]) == 842
    assert 60 <= doc.page["ml"] <= 80
    x = _xml(out)
    assert 'w:pgSz w:w="11900"' in x or 'w:w="11906"' in x


def test_alignment_and_indents(layout):
    doc, _ = layout
    paras = [b for b in doc.blocks if isinstance(b, Para) and b.runs and b.runs[0].text.startswith("The quick")]
    assert paras and all(p.align == "justify" for p in paras)
    assert any(p.fmt.get("first", 0) > 10 for p in paras)             # the first-line indent survives
    heads = [b for b in doc.blocks if isinstance(b, Para) and b.kind == "h"]
    assert heads and heads[0].align == "center"


def test_real_table_with_widths_and_shading(layout):
    doc, out = layout
    tables = [b for b in doc.blocks if isinstance(b, Table)]
    assert len(tables) == 3
    x = _xml(out)
    assert x.count("<w:tbl>") == 3 and "w:shd" in x and "w:tblLayout" in x


def test_header_and_footer_with_live_page_number(layout):
    doc, out = layout
    assert doc.header and doc.footer
    f = _xml(out, "word/footer1.xml")
    assert "PAGE" in f
    assert "Annual Report 2026" in _xml(out, "word/header1.xml")
    body = re.sub(r"<[^>]+>", " ", _xml(out))
    assert "Annual Report 2026" not in body                          # not repeated in the text of every page


def test_same_page_count_after_round_trip(layout, tmp_path):
    soffice = __import__("shutil").which("soffice")
    if not soffice:
        pytest.skip("no LibreOffice to draw the result")
    import subprocess
    _, out = layout
    subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(tmp_path), str(out)], capture_output=True, timeout=120)
    assert pymupdf.open(str(tmp_path / "r.pdf")).page_count == 3


def test_two_columns_continue_across_pages(tmp_path):
    pdf = pymupdf.open()
    for _ in range(2):
        pg = pdf.new_page(width=595, height=842)
        pg.insert_htmlbox(pymupdf.Rect(72, 72, 523, 770), "<p>" + LOREM * 12 + "</p>", css="body{column-count:2;column-gap:24pt}") if False else None
        for x0 in (72, 310):
            pg.insert_htmlbox(pymupdf.Rect(x0, 72, x0 + 213, 770), "<p style='text-align:justify'>" + LOREM * 5 + "</p>")
    p = str(tmp_path / "c.pdf")
    pdf.save(p)
    doc = pdf_layout.read_pdf_layout(p)
    secs = [b for b in doc.blocks if isinstance(b, Section)]
    assert secs and len(secs[0].cols) == 2
    out = tmp_path / "c.docx"
    docwrite.write_docx(doc, str(out))
    assert 'w:cols w:num="2"' in _xml(out)


def test_scan_gets_a_note_not_silence(tmp_path):
    src = pymupdf.open()
    pg = src.new_page()
    pg.draw_rect(pymupdf.Rect(100, 100, 300, 300), fill=(0.8, 0.8, 0.8))
    p = str(tmp_path / "s.pdf")
    src.save(p)
    doc = pdf_layout.read_pdf_layout(p)
    assert any("no text layer" in "".join(r.text for r in b.runs) for b in doc.blocks if isinstance(b, Para))


def test_amharic_survives(tmp_path):
    pdf = pymupdf.open()
    pg = pdf.new_page()
    pg.insert_htmlbox(pymupdf.Rect(72, 72, 523, 300), "<p>ኢትዮጵያ ታላቅ ሀገር ናት። ቁጥሮች ፩፪፫ እና 123</p>")
    p = str(tmp_path / "a.pdf")
    pdf.save(p)
    out = books.convert_book(p, tmp_path, "Word (DOCX)", Job())
    text = re.sub(r"<[^>]+>", "", _xml(out))
    assert "ኢትዮጵያ" in text and "ታላቅ" in text


@pytest.mark.parametrize("label", ["Word (DOCX)", "OpenDocument (ODT)", "Rich text (RTF)"])
def test_conversion_uses_layout_reader(tmp_path, label):
    p = _make_pdf(str(tmp_path / "r.pdf"), 2)
    out = books.convert_book(p, tmp_path, label, Job())
    assert str(out).endswith({"Word (DOCX)": ".docx", "OpenDocument (ODT)": ".odt", "Rich text (RTF)": ".rtf"}[label])
    if label.startswith("Word"):
        assert "w:tbl" in _xml(out) and "w:jc" in _xml(out)


def test_simplify_drops_sections_for_other_formats(layout):
    from vidgrab.docmodel import simplify
    doc, _ = layout
    s = simplify(doc)
    assert not any(isinstance(b, Section) for b in s.blocks)
    assert not any(isinstance(b, Image) and b.anchor for b in s.blocks)
