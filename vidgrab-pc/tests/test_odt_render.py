import io
import os
import zipfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest

from vidgrab import odt_render
from vidgrab.media import MediaError

NS = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
      'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
      'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
      'xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" '
      'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0"')

LAYOUT = ('<style:page-layout style:name="pm1"><style:page-layout-properties fo:page-width="21cm" fo:page-height="14.8cm" '
          'fo:margin-top="1.5cm" fo:margin-bottom="1.5cm" fo:margin-left="2cm" fo:margin-right="2cm" style:print-orientation="landscape"/>'
          '<style:header-style><style:header-footer-properties fo:min-height="0.6cm" fo:margin-bottom="0.3cm"/></style:header-style>'
          '<style:footer-style><style:header-footer-properties fo:min-height="0.6cm" fo:margin-top="0.3cm"/></style:footer-style>'
          '</style:page-layout>'
          '<style:page-layout style:name="pm2"><style:page-layout-properties fo:page-width="10cm" fo:page-height="20cm" '
          'fo:margin-top="1cm" fo:margin-bottom="1cm" fo:margin-left="1cm" fo:margin-right="1cm"/></style:page-layout>')
MASTER = ('<style:master-page style:name="Standard" style:page-layout-name="pm1">'
          '<style:header><text:p text:style-name="Standard">Header text</text:p></style:header>'
          '<style:footer><text:p text:style-name="Standard">Page <text:page-number/> of <text:page-count/></text:p></style:footer>'
          '</style:master-page>'
          '<style:master-page style:name="Tall" style:page-layout-name="pm2"/>')
BASE = ('<style:default-style style:family="paragraph"><style:paragraph-properties style:tab-stop-distance="1.25cm"/>'
        '<style:text-properties style:font-name="Liberation Serif" fo:font-size="12pt" style:font-name-complex="Noto Sans Ethiopic" '
        'style:font-size-complex="18pt"/></style:default-style>'
        '<style:style style:name="Standard" style:family="paragraph"/>'
        '<style:style style:name="Base" style:family="paragraph" style:parent-style-name="Standard">'
        '<style:text-properties fo:font-size="20pt" fo:font-weight="bold" fo:color="#0000ff"/></style:style>'
        '<style:style style:name="Child" style:family="paragraph" style:parent-style-name="Base">'
        '<style:text-properties fo:font-weight="normal"/></style:style>')


def make_odt(path, body, auto="", pics=None, styles_extra="", title="T"):
    content = (f'<?xml version="1.0" encoding="UTF-8"?><office:document-content {NS} office:version="1.2">'
               f'<office:automatic-styles>{auto}</office:automatic-styles><office:body><office:text>{body}</office:text>'
               f'</office:body></office:document-content>')
    styles = (f'<?xml version="1.0" encoding="UTF-8"?><office:document-styles {NS} office:version="1.2">'
              f'<office:styles>{BASE}{styles_extra}</office:styles><office:automatic-styles>{LAYOUT}</office:automatic-styles>'
              f'<office:master-styles>{MASTER}</office:master-styles></office:document-styles>')
    meta = (f'<?xml version="1.0" encoding="UTF-8"?><office:document-meta {NS}><office:meta><dc:title>{title}</dc:title>'
            f'</office:meta></office:document-meta>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/vnd.oasis.opendocument.text")
        z.writestr("content.xml", content, zipfile.ZIP_DEFLATED)
        z.writestr("styles.xml", styles, zipfile.ZIP_DEFLATED)
        z.writestr("meta.xml", meta, zipfile.ZIP_DEFLATED)
        for n, d in (pics or {}).items():
            z.writestr(n, d)
    return path


def render(tmp_path, body, **kw):
    src = make_odt(tmp_path / "t.odt", body, **kw)
    out = tmp_path / "t.pdf"
    odt_render.render_odt(src, out)
    return pymupdf.open(out)


def spans(page):
    out = []
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            for s in l["spans"]:
                out.append(s)
    return out


def test_page_setup_header_footer_and_numbers(tmp_path):
    body = "".join(f'<text:p text:style-name="Standard">{"Lorem ipsum dolor sit amet. " * 30}</text:p>' for _ in range(6))
    d = render(tmp_path, body)
    assert d.page_count >= 2
    r = d[0].rect                                                      # A5 landscape from the page layout
    assert abs(r.width - 595.3) < 1 and abs(r.height - 419.5) < 1
    for i in range(d.page_count):
        t = d[i].get_text()
        assert "Header text" in t and f"Page {i + 1} of {d.page_count}" in t
    words = {w[4]: w for w in d[0].get_text("words")}
    assert words["Header"][1] < 60                                       # in the top margin area, above the text
    body_words = [w for w in d[0].get_text("words") if w[4] == "Lorem"]
    assert abs(min(w[0] for w in body_words) - 56.7) < 2                # 2 cm left margin
    assert d.metadata["title"] == "T"


def test_style_inheritance_and_spans(tmp_path):
    auto = ('<style:style style:name="S1" style:family="text"><style:text-properties fo:font-weight="bold" fo:color="#cc0000"/></style:style>'
            '<style:style style:name="S2" style:family="text"><style:text-properties style:text-position="super 58%"/></style:style>')
    body = ('<text:p text:style-name="Child">Plain <text:span text:style-name="S1">red bold</text:span> end</text:p>'
            '<text:p text:style-name="Base">Heavy</text:p>'
            '<text:p text:style-name="Standard">E=mc<text:span text:style-name="S2">2</text:span></text:p>')
    d = render(tmp_path, body, auto=auto)
    sp = {s["text"].strip(): s for s in spans(d[0]) if s["text"].strip()}
    plain = sp["Plain"]
    assert abs(plain["size"] - 20) < 0.5 and not plain["flags"] & 16          # from Base (20pt), Child turned bold off
    assert plain["color"] == 0x0000FF
    red = sp["red bold"]
    assert red["flags"] & 16 and red["color"] == 0xCC0000
    assert sp["Heavy"]["flags"] & 16 and abs(sp["Heavy"]["size"] - 20) < 0.5
    sup = sp["2"]
    assert sup["size"] < 12 * 0.8                                            # raised, smaller


def test_complex_script_uses_its_own_size(tmp_path):
    """Amharic is set in the 'complex' font and size the file names for it (18 pt here), Latin text in the normal one."""
    body = '<text:p text:style-name="Standard">Hello ፌዴራል ነጋሪት ጋዜጣ። world</text:p>'
    d = render(tmp_path, body)
    t = d[0].get_text()
    assert "ፌዴራል ነጋሪት ጋዜጣ።" in t and "Hello" in t
    ss = spans(d[0])
    am = [s for s in ss if "ፌ" in s["text"]]
    la = [s for s in ss if "Hello" in s["text"]]
    assert am and abs(am[0]["size"] - 18) < 0.5
    assert la and abs(la[0]["size"] - 12) < 0.5
    assert "\ufffd" not in t and "'" not in t


def test_whitespace_follows_opendocument_rules(tmp_path):
    body = ('<text:p text:style-name="Standard">\n      one   two\n      <text:span text:style-name="Standard">three</text:span>'
            '<text:s text:c="3"/>four</text:p>')
    d = render(tmp_path, body)
    assert d[0].get_text().strip().split("\n")[0] == "one two three   four"


def test_lists_and_numbering(tmp_path):
    ls = ('<text:list-style style:name="L1"><text:list-level-style-number text:level="1" style:num-format="1" style:num-suffix=".">'
          '<style:list-level-properties text:space-before="0.5cm" text:min-label-width="0.8cm"/></text:list-level-style-number>'
          '<text:list-level-style-number text:level="2" style:num-format="1" text:display-levels="2">'
          '<style:list-level-properties text:space-before="1.3cm" text:min-label-width="1cm"/></text:list-level-style-number></text:list-style>'
          '<text:list-style style:name="L2"><text:list-level-style-bullet text:level="1" text:bullet-char="★">'
          '<style:list-level-properties text:space-before="0.5cm" text:min-label-width="0.6cm"/></text:list-level-style-bullet></text:list-style>')
    p = lambda t: f'<text:p text:style-name="Standard">{t}</text:p>'
    body = ('<text:list text:style-name="L1"><text:list-item>' + p("Alpha") +
            '<text:list><text:list-item>' + p("Sub a") + '</text:list-item><text:list-item>' + p("Sub b") + '</text:list-item></text:list>'
            '</text:list-item><text:list-item>' + p("Beta") + '</text:list-item></text:list>'
            + p("Break") +
            '<text:list text:style-name="L1"><text:list-item>' + p("Again") + '</text:list-item></text:list>'
            '<text:list text:style-name="L2"><text:list-item>' + p("Star") + '</text:list-item></text:list>')
    d = render(tmp_path, body, auto=ls)
    lines = [l.strip() for l in d[0].get_text().split("\n") if l.strip()]
    joined = " | ".join(" ".join(l.split()) for l in lines)
    assert "1. Alpha" in joined and "1.1 Sub a" in joined and "1.2 Sub b" in joined and "2. Beta" in joined
    assert "1. Again" in joined                                               # a new list after other text starts at 1 again
    assert "★ Star" in joined


def test_table_widths_borders_shading_and_spans(tmp_path):
    auto = ('<style:style style:name="T" style:family="table"><style:table-properties style:width="9cm" table:align="left"/></style:style>'
            '<style:style style:name="C1" style:family="table-column"><style:table-column-properties style:column-width="3cm"/></style:style>'
            '<style:style style:name="C2" style:family="table-column"><style:table-column-properties style:column-width="6cm"/></style:style>'
            '<style:style style:name="Cell" style:family="table-cell"><style:table-cell-properties fo:border="1pt solid #ff0000" '
            'fo:padding="0.1cm" fo:background-color="#ccffcc"/></style:style>')
    c = lambda t, extra="": f'<table:table-cell table:style-name="Cell"{extra}><text:p text:style-name="Standard">{t}</text:p></table:table-cell>'
    body = ('<table:table table:style-name="T"><table:table-column table:style-name="C1"/><table:table-column table:style-name="C2"/>'
            f'<table:table-row>{c("A1")}{c("B1")}</table:table-row>'
            f'<table:table-row>{c("Wide", " table:number-columns-spanned=\"2\"")}<table:covered-table-cell/></table:table-row></table:table>')
    d = render(tmp_path, body, auto=auto)
    words = {w[4]: w for w in d[0].get_text("words")}
    left = words["A1"][0]
    assert abs((words["B1"][0] - left) - 85.0) < 4                           # first column is 3 cm wide
    fills = [dr for dr in d[0].get_drawings() if dr.get("fill") and abs(dr["fill"][0] - 0.8) < 0.02 and abs(dr["fill"][1] - 1.0) < 0.02]
    assert fills                                                              # the cell shading was drawn
    reds = [dr for dr in d[0].get_drawings() if dr.get("fill") and dr["fill"][0] > 0.9 and dr["fill"][1] < 0.1]   # borders are thin boxes
    assert reds                                                               # and the red borders
    wide = [dr for dr in fills if dr["rect"].width > 240]
    assert wide                                                               # the spanning cell covers both columns (9 cm)


def test_tab_stops_with_leader(tmp_path):
    auto = ('<style:style style:name="Toc" style:family="paragraph"><style:paragraph-properties><style:tab-stops>'
            '<style:tab-stop style:position="10cm" style:type="right" style:leader-style="dotted" style:leader-text="."/>'
            '</style:tab-stops></style:paragraph-properties></style:style>')
    body = '<text:p text:style-name="Toc">Chapter one<text:tab/>5</text:p>'
    d = render(tmp_path, body, auto=auto)
    t = d[0].get_text()
    assert "Chapter one" in t and "..." in t
    five = [w for w in d[0].get_text("words") if w[4] == "5"][0]
    assert abs(five[2] - (56.7 + 283.5)) < 8                                  # right edge at the tab stop (2 cm margin + 10 cm)


def test_footnotes_page_breaks_and_style_switch(tmp_path):
    auto = ('<style:style style:name="Brk" style:family="paragraph" style:parent-style-name="Standard">'
            '<style:paragraph-properties fo:break-before="page"/></style:style>'
            '<style:style style:name="ToTall" style:family="paragraph" style:parent-style-name="Standard" style:master-page-name="Tall"/>')
    body = ('<text:p text:style-name="Standard">First<text:note text:note-class="footnote"><text:note-citation>1</text:note-citation>'
            '<text:note-body><text:p text:style-name="Standard">The note text.</text:p></text:note-body></text:note></text:p>'
            '<text:p text:style-name="Brk">Second page</text:p>'
            '<text:p text:style-name="ToTall">On a tall narrow page</text:p>')
    d = render(tmp_path, body, auto=auto)
    assert d.page_count == 3
    assert abs(d[0].rect.width - 595.3) < 1 and abs(d[2].rect.width - 283.5) < 1 and abs(d[2].rect.height - 566.9) < 1
    assert "Second page" in d[1].get_text() and "tall narrow" in d[2].get_text()
    assert "The note text." in d[0].get_text()          # the note is on the page of its mark
    assert "The note text." not in d[2].get_text()
    assert "First1" in d[0].get_text().replace("\n", "")


def test_pictures_and_headings_outline(tmp_path):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 30, 30)).save(buf, "PNG")
    frame = ('<draw:frame draw:name="p" text:anchor-type="as-char" svg:width="5cm" svg:height="3cm">'
             '<draw:image xlink:href="Pictures/p.png"/></draw:frame>')
    body = ('<text:h text:style-name="Standard" text:outline-level="1">Intro</text:h>'
            f'<text:p text:style-name="Standard">{frame}</text:p>'
            '<text:h text:style-name="Standard" text:outline-level="2">Details</text:h>')
    d = render(tmp_path, body, pics={"Pictures/p.png": buf.getvalue()})
    imgs = d[0].get_image_info()
    assert imgs and abs(imgs[0]["bbox"][2] - imgs[0]["bbox"][0] - 141.7) < 3 and abs(imgs[0]["bbox"][3] - imgs[0]["bbox"][1] - 85.0) < 3
    assert [t[:2] for t in d.get_toc()] == [[1, "Intro"], [2, "Details"]]


def test_bad_files_are_refused(tmp_path):
    p = tmp_path / "x.odt"
    p.write_bytes(b"not a zip at all")
    with pytest.raises(MediaError):
        odt_render.render_odt(p, tmp_path / "o.pdf")
    z = tmp_path / "empty.odt"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        f.writestr("meta.xml", "<a/>")
    with pytest.raises(MediaError):
        odt_render.render_odt(z, tmp_path / "o.pdf")


def test_documents_written_by_the_editor_render(tmp_path):
    """The ODT files VidGrab's own editor saves come back looking right."""
    from vidgrab.docmodel import Doc, Para, Run
    from vidgrab.docwrite_odt import write_odt
    d = Doc(title="Mine", blocks=[Para([Run("Title")], kind="h", level=1),
                                  Para([Run("Hello "), Run("bold", b=True), Run(" ፌዴራል ነጋሪት።")]),
                                  Para([Run("item")], kind="li", ordered=False)])
    src = tmp_path / "m.odt"
    write_odt(d, src)
    out = tmp_path / "m.pdf"
    odt_render.render_odt(src, out)
    t = pymupdf.open(out)[0].get_text()
    assert "Title" in t and "ፌዴራል ነጋሪት።" in t and "item" in t


def test_reader_opens_odt_as_real_pages_and_falls_back(tmp_path):
    from vidgrab.reader_doc import BookDoc
    body = "".join(f'<text:p text:style-name="Standard">{"Lorem ipsum. " * 40}</text:p>' for _ in range(6))
    src = make_odt(tmp_path / "book.odt", body)
    doc = BookDoc(src)
    assert not doc.reflowable and doc.page_count >= 2                          # fixed pages, like Word files
    assert abs(doc.doc[0].rect.width - 595.3) < 1
    assert "Header text" in doc.doc[0].get_text()
    # a file the page renderer cannot read still opens as reflowable text instead of failing
    bad = tmp_path / "odd.odt"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        z.writestr("content.xml", f'<?xml version="1.0"?><office:document-content {NS}><office:body><office:text>'
                                  f'<text:p>Plain words here</text:p></office:text></office:body></office:document-content>')
    from vidgrab.reader_convert import _odt_to_pdf
    try:
        _odt_to_pdf(str(bad), "k_test_odd")
    except Exception:
        pass
    assert BookDoc(bad).page_count >= 1


def _note(n, text):
    return (f'<text:note text:note-class="footnote"><text:note-citation>{n}</text:note-citation>'
            f'<text:note-body><text:p text:style-name="Standard">{text}</text:p></text:note-body></text:note>')


def test_footnotes_sit_at_the_bottom_of_their_own_page(tmp_path):
    filler = "Lorem ipsum dolor sit amet. " * 40
    paras = "".join(f'<text:p text:style-name="Standard">Para {i} {filler}End{i}x{_note(i + 1, f"Note number {i + 1}")}</text:p>'
                    for i in range(8))
    d = render(tmp_path, paras)
    assert d.page_count >= 2
    seen = 0
    for pg in d:
        t = pg.get_text()
        for i in range(1, 9):
            if f"Note number {i}" in t:
                seen += 1
                assert f"End{i - 1}x" in t, f"note {i} is not on the page of its mark"
                # and it is below the body text on that page
                ys = pg.search_for(f"Note number {i}")
                assert ys and ys[0].y0 > pg.rect.height * 0.5
    assert seen == 8


def test_endnotes_stay_at_the_end(tmp_path):
    en = _note(1, "An end note.").replace('"footnote"', '"endnote"')
    d = render(tmp_path, f'<text:p text:style-name="Standard">Body{en}</text:p>')
    assert "An end note." in d[d.page_count - 1].get_text()
