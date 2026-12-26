import io

import pymupdf
import pytest

docx = pytest.importorskip("docx")
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from PIL import Image

from vidgrab import fonts
from vidgrab.docx_render import fmt_number, render_docx
from vidgrab.media import MediaError


def page_field(par):
    r = par.add_run()
    for typ, txt in (("begin", None), ("instr", " PAGE "), ("end", None)):
        if typ == "instr":
            it = OxmlElement("w:instrText")
            it.text = txt
            r._r.append(it)
        else:
            fc = OxmlElement("w:fldChar")
            fc.set(qn("w:fldCharType"), typ)
            r._r.append(fc)


@pytest.fixture()
def rich(tmp_path):
    d = docx.Document()
    d.core_properties.title = "Rich test"
    d.styles["Normal"].font.name = "Times New Roman"
    d.styles["Normal"].font.size = Pt(12)
    s = d.sections[0]
    s.left_margin = s.right_margin = Inches(1.5)
    hp = s.header.paragraphs[0]
    hp.text = "Header text, page "
    page_field(hp)
    d.add_heading("Main Title", 1)
    p = d.add_paragraph("Plain ")
    r = p.add_run("RED")
    r.font.color.rgb = RGBColor(200, 0, 0)
    r.font.size = Pt(20)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    d.add_paragraph("alpha", style="List Number")
    d.add_paragraph("beta", style="List Number")
    d.add_paragraph("dot", style="List Bullet")
    t = d.add_table(rows=2, cols=2)
    t.style = "Table Grid"
    for i in range(2):
        for j in range(2):
            t.cell(i, j).text = f"c{i}{j}"
    tc = t.cell(0, 0)._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd")
    sh.set(qn("w:val"), "clear")
    sh.set(qn("w:fill"), "FFE699")
    tc.append(sh)
    b = io.BytesIO()
    Image.new("RGB", (200, 100), (10, 100, 200)).save(b, "PNG")
    b.seek(0)
    d.add_picture(b, width=Inches(2))
    d.add_page_break()
    d.add_heading("Second", 1)
    ns = d.add_section(WD_SECTION.NEW_PAGE)
    ns.orientation = WD_ORIENT.LANDSCAPE
    ns.page_width, ns.page_height = ns.page_height, ns.page_width
    d.add_paragraph("Landscape")
    path = tmp_path / "rich.docx"
    d.save(str(path))
    return path


def test_pages_look_like_the_word_file(rich, tmp_path):
    out = tmp_path / "o.pdf"
    render_docx(rich, out)
    d = pymupdf.open(str(out))
    try:
        assert d.page_count == 3
        assert tuple(round(x) for x in d[0].rect) == (0, 0, 612, 792)           # Letter, as the file says
        assert tuple(round(x) for x in d[2].rect) == (0, 0, 792, 612)           # the landscape section
        assert d.metadata["title"] == "Rich test"
        assert [t[1] for t in d.get_toc()] == ["Main Title", "Second"]
        first = d[0].get_text("dict")
        spans = [s for b in first["blocks"] for l in b.get("lines", []) for s in l["spans"]]
        red = [s for s in spans if s["text"].strip() == "RED"][0]
        assert red["color"] == 0xC80000 and round(red["size"]) == 20            # colour and size kept
        text = d[0].get_text()
        assert "Header text, page 1" in text and "Header text, page 2" in d[1].get_text()   # page number field
        assert "1." in text and "2." in text and "•" in text                    # list markers
        assert "c00" in text and "c11" in text
        assert d[0].get_images()                                                # the picture
        left = min(s["bbox"][0] for s in spans if s["text"].strip().startswith("Main"))
        assert round(left) == 108                                               # 1.5 inch margin
        shaded = [dr for dr in d[0].get_drawings() if dr.get("fill") and abs(dr["fill"][0] - 1.0) < 0.01 and abs(dr["fill"][2] - 0.6) < 0.05]
        assert shaded                                                           # the table cell's yellow fill
    finally:
        d.close()


def test_reader_opens_word_files_as_pages(rich, tmp_path, monkeypatch):
    monkeypatch.setenv("VIDGRAB_STATE_DIR", str(tmp_path / "st"))
    from vidgrab.reader_doc import BookDoc
    doc = BookDoc(str(rich))
    assert not doc.reflowable and doc.page_count == 3
    assert "Second" in doc.page_text(1) or "Second" in doc.page_text(2)
    assert doc.title == "rich" or doc.title


def test_numbers_and_fonts():
    assert [fmt_number(n, "lowerRoman") for n in (1, 4, 9)] == ["i", "iv", "ix"]
    assert fmt_number(28, "upperLetter") == "AB" and fmt_number(3, "decimalZero") == "03" and fmt_number(2, "ordinal") == "2nd"
    assert fonts.resolve("Calibri") in ("calibri", "carlito", None)
    assert fonts.generic_for("Cambria") == "serif" and fonts.generic_for("Consolas") == "monospace"


def test_broken_files_raise_a_clear_error(tmp_path):
    bad = tmp_path / "bad.docx"
    bad.write_bytes(b"not a zip")
    with pytest.raises(MediaError):
        render_docx(bad, tmp_path / "x.pdf")
    import zipfile
    z = tmp_path / "empty.docx"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("hello.txt", "x")
    with pytest.raises(MediaError):
        render_docx(z, tmp_path / "y.pdf")


def test_two_columns_and_footnote_free_empty_document(tmp_path):
    d = docx.Document()
    d.add_paragraph("")
    p = tmp_path / "blank.docx"
    d.save(str(p))
    render_docx(p, tmp_path / "blank.pdf")
    assert pymupdf.open(str(tmp_path / "blank.pdf")).page_count == 1


def test_rtf_opens_as_pages_with_its_own_look(tmp_path, monkeypatch):
    from pathlib import Path
    monkeypatch.setenv("VIDGRAB_STATE_DIR", str(tmp_path / "st"))
    from vidgrab import docread
    from vidgrab.docmodel_render import render_model
    sample = Path(__file__).parent / "data" / "sample.rtf"
    doc = docread.read_any(str(sample))
    assert doc.page["w"] == 612 and doc.page["ml"] == 90                   # the file's own page
    colours = {r.color for b in doc.blocks for r in getattr(b, "runs", []) if r.color}
    assert "#365f91" in colours
    out = tmp_path / "r.pdf"
    render_model(doc, out)
    d = pymupdf.open(str(out))
    try:
        assert [t[1] for t in d.get_toc()] == ["Quarterly Report", "Details"]
        spans = [s for b in d[0].get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"]]
        title = [s for s in spans if s["text"].startswith("Quarterly")][0]
        assert title["color"] == 0x365F91 and round(title["bbox"][0]) == 90
    finally:
        d.close()
    from vidgrab.reader_doc import BookDoc
    bd = BookDoc(str(sample))
    assert not bd.reflowable and "Quarterly" in bd.page_text(0)


def test_tab_stops_make_aligned_columns(tmp_path):
    from docx.enum.text import WD_TAB_ALIGNMENT, WD_TAB_LEADER
    d = docx.Document()
    p = d.add_paragraph()
    p.paragraph_format.tab_stops.add_tab_stop(Inches(6), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
    p.add_run("Chapter one\t12")
    path = tmp_path / "tab.docx"
    d.save(str(path))
    out = tmp_path / "tab.pdf"
    render_docx(path, out)
    pg = pymupdf.open(str(out))[0]
    words = {w[4]: w for w in pg.get_text("words")}
    assert abs(words["12"][2] - (90 + 432)) < 6                           # the page number ends at the 6-inch tab stop
    assert "...." in pg.get_text()                                         # dotted leader


def test_font_cleaning_keeps_spaces_and_bullets_searchable():
    """Windows fonts map space and no-break space (and private-use bullets) to one glyph: the PDF then stored every
    space as a no-break space. The cleaned font must give back plain spaces."""
    import glob
    from fontTools.ttLib import TTFont
    paths = [p for p in glob.glob("/usr/share/fonts/**/*.ttf", recursive=True) + glob.glob("C:/Windows/Fonts/times.ttf")
             if p.endswith(("LiberationSerif-Regular.ttf", "times.ttf"))]
    if not paths:
        pytest.skip("no serif font to test with")
    t = TTFont(paths[0])
    for tb in t["cmap"].tables:
        if tb.isUnicode():
            tb.cmap[0xA0] = tb.cmap[0x20]
            tb.cmap[0xF0B7] = tb.cmap[0x2022]
    buf = io.BytesIO()
    t.save(buf)

    def text_of(data):
        arch = pymupdf.Archive()
        arch.add(data, "f.ttf")
        st = pymupdf.Story(html="<p>Hello world \u2022 bullet</p>", user_css="@font-face{font-family:X;src:url(f.ttf)} p{font-family:X}", archive=arch)
        out = io.BytesIO()
        w = pymupdf.DocumentWriter(out)
        st.write(w, lambda n, f: (pymupdf.paper_rect("a5"), pymupdf.Rect(20, 20, 300, 300), None))
        w.close()
        return pymupdf.open("pdf", out.getvalue())[0].get_text()
    assert text_of(fonts.sanitize(buf.getvalue())).strip() == "Hello world \u2022 bullet"


def test_table_columns_keep_the_width_the_file_gives(tmp_path):
    """A 5 cm column is 5 cm: the cell margins are inside the grid width, not added to it."""
    import docx
    from docx.shared import Cm
    from vidgrab.docx_render import render_docx
    d = docx.Document()
    t = d.add_table(rows=2, cols=3)
    t.style = "Table Grid"
    for r in t.rows:
        for i, c in enumerate(r.cells):
            c.width = Cm(5)
            c.text = f"c{i}"
    src, out = tmp_path / "w.docx", tmp_path / "w.pdf"
    d.save(src)
    render_docx(src, out)
    import pymupdf
    w = {x[4]: x for x in pymupdf.open(out)[0].get_text("words")}
    assert abs((w["c1"][0] - w["c0"][0]) - 141.7) < 5 and abs((w["c2"][0] - w["c1"][0]) - 141.7) < 5


def test_right_tab_stop_inside_the_line_ends_at_its_stop(tmp_path):
    import docx
    from docx.enum.text import WD_TAB_ALIGNMENT, WD_TAB_LEADER
    from docx.shared import Cm
    from vidgrab.docx_render import render_docx
    d = docx.Document()
    p = d.add_paragraph("Chapter one\t5")
    p.paragraph_format.tab_stops.add_tab_stop(Cm(8), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
    src, out = tmp_path / "t.docx", tmp_path / "t.pdf"
    d.save(src)
    render_docx(src, out)
    import pymupdf
    pg = pymupdf.open(out)[0]
    five = [w for w in pg.get_text("words") if w[4] == "5"][0]
    left = [w for w in pg.get_text("words") if w[4] == "Chapter"][0][0]
    assert abs((five[2] - left) - 8 / 2.54 * 72) < 8


def _page_with_notes(pdf, count, mark_prefix="End"):
    """Each note must be on the page where the text before its mark ends, and low on that page."""
    d = pymupdf.open(str(pdf))
    try:
        assert d.page_count >= 2
        seen = 0
        for pg in d:
            t = pg.get_text()
            for i in range(1, count + 1):
                if f"Note number {i}" in t:
                    seen += 1
                    assert f"{mark_prefix}{i}x" in t, f"note {i} is not on the page of its mark"
                    assert pg.search_for(f"Note number {i}")[0].y0 > pg.rect.height * 0.5
        assert seen == count
    finally:
        d.close()


def test_word_footnotes_sit_at_the_bottom_of_their_page(tmp_path):
    import zipfile
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    filler = "Lorem ipsum dolor sit amet. " * 40
    paras = "".join(f'<w:p><w:r><w:t>Para {i} {filler}End{i}x</w:t></w:r><w:r><w:footnoteReference w:id="{i}"/></w:r></w:p>'
                    for i in range(1, 9))
    notes = ('<w:footnote w:type="separator" w:id="-1"><w:p/></w:footnote>' +
             "".join(f'<w:footnote w:id="{i}"><w:p><w:r><w:t>Note number {i}</w:t></w:r></w:p></w:footnote>' for i in range(1, 9)))
    p = tmp_path / "fn.docx"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", f'<?xml version="1.0"?><w:document {ns}><w:body>{paras}</w:body></w:document>')
        z.writestr("word/footnotes.xml", f'<?xml version="1.0"?><w:footnotes {ns}>{notes}</w:footnotes>')
    render_docx(p, tmp_path / "fn.pdf")
    _page_with_notes(tmp_path / "fn.pdf", 8)


def test_rtf_footnotes_are_kept_and_sit_at_the_bottom_of_their_page(tmp_path):
    from vidgrab.docmodel_render import render_model
    from vidgrab.docread import read_any
    filler = "Lorem ipsum dolor sit amet. " * 40
    body = "".join(r"\pard Para %d %sEnd%dx{\super\chftn}{\footnote \pard\plain {\super\chftn} Note number %d}\par " % (i, filler, i, i)
                   for i in range(1, 9))
    p = tmp_path / "fn.rtf"
    p.write_text(r"{\rtf1\ansi\deff0{\fonttbl{\f0 Times New Roman;}}\paperw11906\paperh16838\margl1440\margr1440\margt1440\margb1440 " + body + "}")
    doc = read_any(str(p))
    assert sum(1 for b in doc.blocks for r in getattr(b, "runs", []) if r.foot) == 8
    render_model(doc, tmp_path / "fn.pdf")
    _page_with_notes(tmp_path / "fn.pdf", 8)


def _long_table_doc(path):
    d = docx.Document()
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text, t.rows[0].cells[1].text = "HEADCOL", "Other"
    trpr = t.rows[0]._tr.get_or_add_trPr()
    trpr.append(OxmlElement("w:tblHeader"))
    for c in t.rows[0].cells:
        tcpr = c._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear"); shd.set(qn("w:fill"), "1F3864")
        tcpr.append(shd)
    for i in range(110):
        r = t.add_row()
        r.cells[0].text, r.cells[1].text = "row %d" % i, "value"
        for c in r.cells:
            b = OxmlElement("w:tcBorders")
            for side in ("top", "left", "bottom", "right"):
                e = OxmlElement("w:" + side)
                e.set(qn("w:val"), "single"); e.set(qn("w:sz"), "4"); e.set(qn("w:color"), "7F7F7F")
                b.append(e)
            c._tc.get_or_add_tcPr().append(b)
    d.save(path)


def test_table_header_rows_repeat_on_every_page(tmp_path):
    _long_table_doc(str(tmp_path / "t.docx"))
    render_docx(str(tmp_path / "t.docx"), str(tmp_path / "t.pdf"))
    pdf = pymupdf.open(str(tmp_path / "t.pdf"))
    assert pdf.page_count >= 3
    for pg in pdf:
        assert "HEADCOL" in pg.get_text()
    assert "row 0" in pdf[0].get_text() and "row 109" in pdf[-1].get_text()


def test_cell_lines_use_their_own_colour_and_old_fills_are_not_redrawn(tmp_path):
    _long_table_doc(str(tmp_path / "t.docx"))
    render_docx(str(tmp_path / "t.docx"), str(tmp_path / "t.pdf"))
    pdf = pymupdf.open(str(tmp_path / "t.pdf"))
    navy = lambda f: f and tuple(round(x, 2) for x in f) == (0.12, 0.22, 0.39)
    for pg in pdf:
        fills = [d for d in pg.get_drawings() if navy(d.get("fill"))]
        assert all(d["rect"].y0 < 80 for d in fills)             # only the header cells at the top of each page, no old fills
    lines = {tuple(round(x, 2) for x in d["fill"]) for d in pdf[1].get_drawings() if d.get("fill") and min(d["rect"].width, d["rect"].height) < 1.5}
    assert (0.5, 0.5, 0.5) in lines and (0.0, 0.0, 0.0) not in lines


def test_page_number_keeps_the_size_of_its_footer(tmp_path):
    d = docx.Document()
    p = d.sections[0].footer.paragraphs[0]
    p.add_run("Page ").font.size = Pt(7.5)
    r = p.add_run()
    r.font.size = Pt(7.5)
    for typ in ("begin", "instr", "end"):
        if typ == "instr":
            it = OxmlElement("w:instrText"); it.text = " PAGE "; r._r.append(it)
        else:
            fc = OxmlElement("w:fldChar"); fc.set(qn("w:fldCharType"), typ); r._r.append(fc)
    d.add_paragraph("body")
    d.save(str(tmp_path / "f.docx"))
    render_docx(str(tmp_path / "f.docx"), str(tmp_path / "f.pdf"))
    spans = [s for b in pymupdf.open(str(tmp_path / "f.pdf"))[0].get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"] if "Page" in s["text"] or s["text"].strip() == "1"]
    assert spans and all(abs(s["size"] - 7.5) < 0.6 for s in spans)
