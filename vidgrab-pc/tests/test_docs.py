"""The built-in document engine: every reader, every writer, and the trip between them (no outside program)."""
import io
import zipfile
from pathlib import Path

import pymupdf
import pytest
from PIL import Image as PILImage

from vidgrab import docmodel as M
from vidgrab import docread, docwrite
from vidgrab.media import MediaError

DATA = Path(__file__).parent / "data"


def text(doc):
    return M.to_text(doc)


def png_bytes(color=(30, 120, 200), size=(300, 120)):
    b = io.BytesIO()
    PILImage.new("RGB", size, color).save(b, "PNG")
    return b.getvalue()


def sample_doc():
    d = M.Doc(title="Test book", author="Me")
    d.add(M.Para([M.Run("Chapter one")], "h", 1))
    d.add(M.Para([M.Run("Hello "), M.Run("bold", b=True), M.Run(" and "), M.Run("italic", i=True), M.Run(" ሰላም ዓለም ኢትዮጵያ ታላቅ ሀገር ናት። "),
                  M.Run("link", link="https://example.com")]))
    d.add(M.Para([M.Run("first")], "li", 0, False))
    d.add(M.Para([M.Run("second")], "li", 0, False))
    d.add(M.Para([M.Run("one")], "li", 0, True))
    d.add(M.Para([M.Run("two")], "li", 0, True))
    d.add(M.Table([[M.Cell([M.Para([M.Run("Name")])], 1, True), M.Cell([M.Para([M.Run("Qty")])], 1, True)],
                   [M.Cell([M.Para([M.Run("Apples")])]), M.Cell([M.Para([M.Run("3")])])]]))
    d.add(M.make_image(png_bytes()))
    d.add(M.Rule(True))
    d.add(M.Para([M.Run("Chapter two")], "h", 1))
    d.add(M.Para([M.Run("More words here. " * 30)]))
    d.add(M.Para([M.Run("Section 2.1")], "h", 2))
    return d


# ------------------------------------------------------------------ readers
@pytest.mark.parametrize("ext", ["docx", "doc", "rtf", "odt"])
def test_word_processor_files(ext):
    d = docread.read_document(DATA / f"sample.{ext}")
    t = text(d)
    assert "Quarterly Report" in t and "Hello world from the first paragraph" in t and "ሰላም ዓለም" in t
    assert "Item\tCost" in t and "Pens\t12" in t and "Paper\t30" in t            # the table came through as a table
    assert any(isinstance(b, M.Table) for b in d.blocks)
    assert "Closing words" in t
    if ext != "doc":                                                             # old .doc keeps no heading or list styles
        assert [b.kind for b in d.blocks if isinstance(b, M.Para)][:1] == ["h"]
        assert "• First point" in t


@pytest.mark.parametrize("ext", ["xlsx", "xls", "ods"])
def test_spreadsheets(ext):
    d = docread.read_document(DATA / f"sample.{ext}")
    t = text(d)
    assert "Sales" in t and "Month\tUnits\tPrice" in t and "Jan\t10\t2.5" in t and "Feb\t20\t3.75" in t
    assert "Notes" in t and "Remember\tthe milk" in t
    assert sum(isinstance(b, M.Table) for b in d.blocks) == 2


@pytest.mark.parametrize("ext", ["pptx", "ppt", "odp"])
def test_presentations(ext):
    d = docread.read_document(DATA / f"sample.{ext}")
    t = text(d)
    assert "Slide 1: Welcome Slide" in t and "Point one" in t and "Point two" in t
    assert "Slide 2: Second Slide" in t and "Final remarks here" in t


def test_word6_and_wrong_extension(tmp_path):
    assert "quick brown fox" in text(docread.read_document(DATA / "word6.doc"))
    fake = tmp_path / "really_a_docx.doc"                       # the name lies; the content decides
    fake.write_bytes((DATA / "sample.docx").read_bytes())
    assert "Quarterly Report" in text(docread.read_document(fake))


def test_cyrillic_doc_is_not_garbled(tmp_path):
    # Word 6/95 style text in code page 1251 with the document language set to English
    raw = "Привет, мир! Это тест документа на русском языке. ".encode("cp1251") * 4
    from vidgrab.docread_legacy import _guess_codepage
    assert _guess_codepage(raw, 0x409) == "cp1251"
    assert _guess_codepage(b"Plain English text with caf\xe9 once. " * 5, 0x409) == "cp1252"


def test_damaged_and_protected_files_say_so(tmp_path):
    for name, data in (("a.docx", b"PK\x03\x04junk"), ("b.doc", b"\xd0\xcf\x11\xe0" + b"\0" * 600), ("c.xlsx", b"nope"),
                       ("d.rtf", b"{\\rtf1 }"), ("e.pptx", b"")):
        f = tmp_path / name
        f.write_bytes(data)
        with pytest.raises(MediaError):
            docread.read_document(f)
    with pytest.raises(MediaError, match="not found"):
        docread.read_any(tmp_path / "missing.epub")


def test_rtf_features(tmp_path):
    f = tmp_path / "x.rtf"
    f.write_bytes(rb"{\rtf1\ansi\ansicpg1252{\fonttbl{\f0 Arial;}}\pard Plain {\b bold} {\i ital}\par caf\'e9 \u1234? \u8364?\par}")
    d = docread.read_document(f)
    t = text(d)
    assert "café" in t and "\u04d2" in t and "€" in t
    runs = d.blocks[0].runs
    assert any(r.b and r.text.strip() == "bold" for r in runs) and any(r.i for r in runs)


def test_html_epub_fb2_markdown_text_readers(tmp_path):
    d = sample_doc()
    ep, fb = tmp_path / "b.epub", tmp_path / "b.fb2"
    docwrite.write_epub(d, ep)
    docwrite.write_fb2(d, fb)
    for f in (ep, fb):
        t = text(docread.read_any(f))
        assert "Chapter one" in t and "Hello bold and italic" in t and "Apples" in t
    md = tmp_path / "n.md"
    md.write_text("# Title\n\nSome *emphasis* and **strong** text.\n\n- a\n- b\n\n1. x\n2. y\n\n| h1 | h2 |\n|---|---|\n| c1 | c2 |\n")
    r = docread.read_any(md)
    kinds = [type(b).__name__ + (":" + b.kind if isinstance(b, M.Para) else "") for b in r.blocks]
    assert kinds[:2] == ["Para:h", "Para:p"] and "Para:li" in kinds and "Table" in kinds
    h = tmp_path / "p.html"
    h.write_text("<html><body><h2>Head</h2><p>One <b>two</b></p><ul><li>x</li></ul><table><tr><td>1</td><td>2</td></tr></table></body></html>")
    t = text(docread.read_any(h))
    assert "Head" in t and "One two" in t and "• x" in t and "1\t2" in t
    txt = tmp_path / "t.txt"
    txt.write_text("First paragraph wrapped\nacross two lines that are long enough to count as wrapped prose here.\n\nSecond one.\n")
    assert len(docread.read_any(txt).blocks) == 2


def test_pdf_reader_rebuilds_headings_and_paragraphs(tmp_path):
    src = tmp_path / "book.pdf"
    docwrite.write_pdf(sample_doc(), src)
    r = docread.read_any(src)
    kinds = [(b.kind, b.text.strip()) for b in r.blocks if isinstance(b, M.Para)]
    assert ("h", "Chapter one") in kinds and ("h", "Chapter two") in kinds
    body = [t for k, t in kinds if k == "p" and t.startswith("More words")]
    assert len(body) == 1 and body[0].count("More words here.") >= 25         # one paragraph, not 30 line fragments
    assert any(isinstance(b, M.Image) for b in r.blocks)


def test_pdf_without_text_asks_for_ocr(tmp_path):
    d = pymupdf.open()
    pg = d.new_page()
    pg.insert_image(pg.rect, stream=png_bytes(size=(600, 800)))
    f = tmp_path / "scan.pdf"
    d.save(f)
    r = docread.read_any(f)                                    # the picture alone is fine…
    assert any(isinstance(b, M.Image) for b in r.blocks)
    blank = pymupdf.open()
    blank.new_page()
    g = tmp_path / "blank.pdf"
    blank.save(g)
    with pytest.raises(MediaError, match="Recognise text"):
        docread.read_any(g)


# ------------------------------------------------------------------ writers
@pytest.mark.parametrize("kind", ["epub", "docx", "pdf", "fb2", "rtf", "txt", "md", "html"])
def test_every_writer_makes_a_file_that_reads_back(tmp_path, kind):
    out = tmp_path / f"o.{kind}"
    docwrite.WRITERS[kind](sample_doc(), out)
    assert out.stat().st_size > 100
    if kind in ("html", "md"):
        s = out.read_text(encoding="utf-8")
        assert "Chapter one" in s and "Apples" in s
        return
    if kind == "txt":
        assert "ሰላም ዓለም" in out.read_text(encoding="utf-8")
        return
    t = text(docread.read_any(out))
    assert "Chapter one" in t and "Hello" in t and "Apples" in t
    if kind in ("docx", "epub", "fb2"):
        assert "ሰላም ዓለም" in t


def test_docx_is_valid_for_other_programs(tmp_path):
    docx = pytest.importorskip("docx")
    out = tmp_path / "o.docx"
    docwrite.write_docx(sample_doc(), out)
    d = docx.Document(str(out))
    styles = [p.style.name for p in d.paragraphs]
    assert "Heading 1" in styles and "Heading 2" in styles and styles.count("List Paragraph") == 4
    assert len(d.tables) == 1 and d.tables[0].cell(1, 0).text == "Apples"
    assert len(d.inline_shapes) == 1
    nums = {p._p.pPr.numPr.numId.val for p in d.paragraphs if p.style.name == "List Paragraph"}
    assert len(nums) == 2                                       # bullets and a numbered list are different lists


def test_epub_structure(tmp_path):
    out = tmp_path / "o.epub"
    docwrite.write_epub(sample_doc(), out)
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        assert names[0] == "mimetype" and z.getinfo("mimetype").compress_type == zipfile.ZIP_STORED
        assert "OEBPS/nav.xhtml" in names and "OEBPS/toc.ncx" in names and "OEBPS/ch0002.xhtml" in names
        assert any(n.startswith("OEBPS/images/") for n in names)
        import xml.dom.minidom as md
        for n in names:
            if n.endswith((".xhtml", ".opf", ".ncx", ".xml")):
                md.parseString(z.read(n))                     # every part is well-formed XML
    ref = pymupdf.open(str(out))
    assert [t[1] for t in ref.get_toc()] == ["Chapter one", "Chapter two"]
    assert ref.metadata["title"] == "Test book"


def test_pdf_has_bookmarks_and_page_sizes(tmp_path):
    out = tmp_path / "o.pdf"
    docwrite.write_pdf(sample_doc(), out, page="A4")
    d = pymupdf.open(str(out))
    assert abs(d[0].rect.width - 595.3) < 1 and [t[1] for t in d.get_toc()][:2] == ["Chapter one", "Chapter two"]
    assert "ሰላም" in d[0].get_text()


def test_text_and_markdown_forms():
    d = sample_doc()
    md = M.to_markdown(d)
    assert md.startswith("# Chapter one") and "**bold**" in md and "*italic*" in md and "| Name | Qty |" in md
    assert "1. one" in md and "2. two" in md and "- first" in md
    t = M.to_text(d)
    assert "• first" in t and "1. one" in t and "2. two" in t


def test_round_trip_docx_to_epub_to_pdf(tmp_path):
    ep = tmp_path / "a.epub"
    docwrite.write_epub(docread.read_document(DATA / "sample.docx"), ep)
    pdf = tmp_path / "a.pdf"
    docwrite.write_pdf(docread.read_any(ep), pdf)
    s = pymupdf.open(str(pdf))[0].get_text()
    assert "Quarterly Report" in s and "Pens" in s
