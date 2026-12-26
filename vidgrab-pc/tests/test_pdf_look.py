"""A PDF converted to DOCX keeps what is drawn behind and around the text: banners, callout boxes, heading rules, table fills, and one footer row."""
import pymupdf

from test_editor import app          # noqa: F401
from vidgrab.docmodel import Table
from vidgrab.pdf_layout import read_for_conversion


def _pdf(path):
    d = pymupdf.open()
    for n in range(3):
        pg = d.new_page(width=612, height=792)
        pg.draw_rect(pymupdf.Rect(72, 100, 540, 140), color=None, fill=(0.12, 0.22, 0.39))
        pg.insert_text((80, 125), "BANNER TITLE %d" % n, fontsize=16, color=(1, 1, 1))
        pg.insert_text((72, 200), "A heading with a rule", fontsize=14)
        pg.draw_line((72, 208), (540, 208), color=(0.18, 0.45, 0.71), width=1.25)
        pg.draw_rect(pymupdf.Rect(72, 260, 540, 300), color=(0.77, 0.35, 0.07), fill=(0.98, 0.89, 0.84), width=0.5)
        pg.insert_text((80, 285), "Callout body text %d" % n, fontsize=11)
        for i, (x0, x1) in enumerate(((72, 200), (200, 540))):
            for j in range(3):
                r = pymupdf.Rect(x0, 340 + 24 * j, x1, 364 + 24 * j)
                pg.draw_rect(r, color=(0.5, 0.5, 0.5), fill=(0.12, 0.22, 0.39) if j == 0 else None, width=0.5)
                pg.insert_text((r.x0 + 4, r.y1 - 8), "cell %d%d" % (j, i), fontsize=10, color=(1, 1, 1) if j == 0 else (0, 0, 0))
        pg.insert_text((150, 760), "Notes | Page %d of 3" % (n + 1), fontsize=8)
    d.save(path)


def test_pdf_keeps_boxes_rules_and_fills(tmp_path, app):
    _pdf(str(tmp_path / "t.pdf"))
    doc = read_for_conversion(str(tmp_path / "t.pdf"))
    paras = [b for b in doc.blocks if hasattr(b, "fmt")]
    assert any(p.fmt.get("shade") == "#1f3863" for p in paras)                       # the banner
    assert any(p.fmt.get("shade") == "#fae3d6" and p.fmt.get("bdr") for p in paras)    # the callout box with its frame
    assert any(p.fmt.get("bdr", {}).get("b") and not p.fmt.get("shade") for p in paras)  # the heading's rule
    tables = [b for b in doc.blocks if isinstance(b, Table)]
    assert tables
    head = tables[0].rows[0]
    assert all(c.fill == "#1f3863" for c in head)                                    # fills sit on their own cells only
    assert all(not c.fill for c in tables[0].rows[1])
    assert len(doc.footer) == 1 and any(r.field == "PAGE" for r in doc.footer[0].runs)


def test_footer_wrapped_on_some_pages_is_one_row(tmp_path, app):
    d = pymupdf.open()
    for n in range(6):
        pg = d.new_page(width=612, height=792)
        pg.insert_text((72, 150), "Body text on page %d" % n, fontsize=12)
        if n < 3:
            pg.insert_text((100, 760), "Lecture Notes | School of Law | Page %d of 6" % (n + 1), fontsize=8)
        else:                                               # the same footer, wrapped onto two lines
            pg.insert_text((100, 752), "Lecture Notes | School of Law |", fontsize=8)
            pg.insert_text((100, 762), "Page %d of 6" % (n + 1), fontsize=8)
    d.save(str(tmp_path / "f.pdf"))
    doc = read_for_conversion(str(tmp_path / "f.pdf"))
    assert len(doc.footer) == 1
    assert sum(1 for r in doc.footer[0].runs if r.field == "PAGE") == 1
    assert not any("Lecture Notes" in b.text for b in doc.blocks if hasattr(b, "text") and not isinstance(b, Table))


def test_page_true_paragraphs_do_not_reflow(tmp_path, app):
    from vidgrab.docwrite import write_docx
    import zipfile
    _pdf(str(tmp_path / "t.pdf"))
    write_docx(read_for_conversion(str(tmp_path / "t.pdf")), str(tmp_path / "t.docx"))
    x = zipfile.ZipFile(tmp_path / "t.docx").read("word/document.xml").decode()
    assert '<w:widowControl w:val="0"/>' in x
