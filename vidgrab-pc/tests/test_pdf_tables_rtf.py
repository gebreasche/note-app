import io
import queue
import zipfile

import pymupdf

from vidgrab import books, docread, docwrite
from vidgrab import docread_books as B
from vidgrab.docmodel import Cell, Doc, Para, Run, Table
from vidgrab.docread_legacy import read_rtf

CSS = "td,th{border:1px solid #000;padding:3px 6px} table{border-collapse:collapse}"


def pdf_of(html, css="", pages=1, tmp=None):
    st = pymupdf.Story(html=html, user_css=css)
    b = io.BytesIO()
    w = pymupdf.DocumentWriter(b)
    st.write(w, lambda n, f: (pymupdf.paper_rect("a4"), pymupdf.Rect(50, 50, 540, 790), None))
    w.close()
    return b.getvalue()


def read(data, tmp_path, name="a.pdf"):
    p = tmp_path / name
    p.write_bytes(data)
    return B.read_pdf(p)


def tables(doc):
    return [b for b in doc.blocks if isinstance(b, Table)]


def test_ruled_table_in_a_pdf_becomes_a_real_table(tmp_path):
    html = ("<h1>Report</h1><p>Intro text here.</p><table><tr><th>Name</th><th>Qty</th><th>Price</th></tr>"
            "<tr><td>Apple</td><td>3</td><td>1.20</td></tr><tr><td>Pear</td><td>5</td><td>2.00</td></tr></table><p>After the table.</p>")
    d = read(pdf_of(html, CSS), tmp_path)
    t = tables(d)
    assert len(t) == 1 and len(t[0].rows) == 3 and len(t[0].rows[0]) == 3
    assert [c.text for c in t[0].rows[1]] == ["Apple", "3", "1.20"] and t[0].rows[0][0].header
    texts = [b.text for b in d.blocks if isinstance(b, Para)]
    assert "Intro text here." in texts and "After the table." in texts and not any("Apple" in x for x in texts)
    assert d.blocks.index(t[0]) == 2                                     # between the intro and the last paragraph


def test_table_without_lines_is_found_from_aligned_columns(tmp_path):
    pad = "padding:4px 40px 4px 0"
    rows = "".join(f"<tr><td style='{pad}'>{a}</td><td style='{pad}'>{b}</td><td>{c}</td></tr>"
                   for a, b, c in (("<b>Region</b>", "<b>Sales</b>", "<b>Growth</b>"), ("North", "1200", "5%"), ("South", "900", "-2%"), ("East", "1500", "8%")))
    d = read(pdf_of(f"<p>Numbers follow.</p><table>{rows}</table><p>A closing paragraph.</p>"), tmp_path)
    t = tables(d)
    assert len(t) == 1 and [c.text for c in t[0].rows[2]] == ["South", "900", "-2%"]


def test_ordinary_text_is_never_turned_into_a_table(tmp_path):
    txt = "Lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor incididunt ut labore. " * 8
    doc = pymupdf.open()
    pg = doc.new_page()
    pg.insert_htmlbox(pymupdf.Rect(50, 50, 290, 780), "<p>" + txt + "</p>")
    pg.insert_htmlbox(pymupdf.Rect(310, 50, 550, 780), "<p>" + txt + "</p>")
    assert not tables(read(doc.tobytes(), tmp_path))


def test_a_table_over_several_pages_stays_one_table(tmp_path):
    rows = "".join(f"<tr><td>Item {i}</td><td>{i * 3}</td></tr>" for i in range(80))
    data = pdf_of("<p>Start</p><table><tr><th>Item</th><th>Value</th></tr>" + rows + "</table><p>End</p>", CSS)
    assert pymupdf.open("pdf", data).page_count >= 2
    t = tables(read(data, tmp_path))
    assert len(t) == 1 and len(t[0].rows) == 81 and t[0].rows[-1][0].text == "Item 79"


def test_pdf_table_reaches_docx_and_rtf(tmp_path):
    html = "<table><tr><th>A</th><th>B</th></tr><tr><td>one</td><td>two</td></tr><tr><td>three</td><td>four</td></tr></table>"
    src = tmp_path / "t.pdf"
    src.write_bytes(pdf_of(html, CSS))
    for target in ("docx", "rtf", "odt", "html", "epub"):
        out = tmp_path / f"o.{target}"
        books._convert_doc(str(src), str(out), target, "A5 (book)", queue.Queue())
        assert tables(docread.read_any(str(out))), target


def test_pdf_page_look_carries_into_docx(tmp_path):
    doc = pymupdf.open()
    pg = doc.new_page(width=500, height=700)
    pg.insert_htmlbox(pymupdf.Rect(60, 60, 440, 300), "<h1 style='text-align:center'>Centered Title</h1><p>Body text of the page.</p>"
                      "<ul><li>first</li><li>second <b>bold</b></li></ul>")
    src = tmp_path / "p.pdf"
    doc.save(src)
    out = tmp_path / "o.docx"
    books._convert_doc(str(src), str(out), "docx", "A5 (book)", queue.Queue())
    z = zipfile.ZipFile(out)
    xml = z.read("word/document.xml").decode()
    assert 'w:pgSz w:w="10000" w:h="14000"' in xml                      # the PDF's own page size (500 x 700 pt)
    assert 'w:jc w:val="center"' in xml
    back = docread.read_any(str(out))
    li = [b for b in back.blocks if isinstance(b, Para) and b.kind == "li"]
    assert len(li) == 2 and any(r.b for r in li[1].runs)


def sample():
    d = Doc()
    d.blocks = [Para([Run("Chapter")], "h", 1), Para([Run("Section")], "h", 2), Para([Run("Intro "), Run("bold", b=True)]),
                Para([Run("apple")], "li", 0), Para([Run("green")], "li", 1), Para([Run("pear")], "li", 0),
                Para([Run("first")], "li", 0, True), Para([Run("second")], "li", 0, True), Para([Run("break")]),
                Para([Run("again one")], "li", 0, True), Para([Run("again two")], "li", 0, True)]
    return d


def test_rtf_keeps_headings_and_lists(tmp_path):
    p = tmp_path / "a.rtf"
    docwrite.write_rtf(sample(), p)
    raw = p.read_text("latin-1")
    assert "\\outlinelevel0" in raw and "heading 2" in raw and "\\listtable" in raw
    back = read_rtf(p)
    kinds = [(b.kind, b.level, b.ordered) for b in back.blocks if isinstance(b, Para)]
    assert kinds[:2] == [("h", 1, False), ("h", 2, False)]
    assert kinds[3:6] == [("li", 0, False), ("li", 1, False), ("li", 0, False)]
    assert kinds[6:8] == [("li", 0, True), ("li", 0, True)] and kinds[9][2] is True
    assert any(r.b for r in back.blocks[2].runs)


def test_rtf_numbers_restart_after_a_break(tmp_path):
    p = tmp_path / "a.rtf"
    docwrite.write_rtf(sample(), p)
    raw = p.read_text("latin-1")
    # two separate numbered lists: two list overrides pointing at two different list definitions
    assert raw.count("\\listoverride\\listid") >= 3


def test_rtf_carries_pictures_links_footnotes_and_amharic(tmp_path):
    import base64
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
    from vidgrab.docmodel import Image
    d = Doc()
    d.blocks = [Para([Run("ሰላም ፩፪፫ "), Run("site", link="http://example.com/x"), Run("1", sup=True, foot="A note")]), Image(png, "png", 1, 1)]
    p = tmp_path / "a.rtf"
    docwrite.write_rtf(d, p)
    back = read_rtf(p)
    assert "ሰላም ፩፪፫" in back.blocks[0].text
    assert any(b.__class__.__name__ == "Image" for b in back.blocks)
    assert any(r.foot == "A note" for r in back.blocks[0].runs)
