"""Every conversion keeps Amharic text (letters, ።, ፤ and the Ge'ez numerals), and Word/OpenDocument/RTF/Excel/PowerPoint files
become PDFs that look like the original pages."""
import queue
from pathlib import Path

import pymupdf
import pytest

from vidgrab import books, docread, docwrite, geez
from vidgrab.docmodel import Doc, Para, Run

AM1 = "ሰላም ለዓለም። ይህ የአማርኛ ፈተና ነው፤ ቁጥሮች ፩፪፫ እና 123።"
WORDS = ("ሰላም", "የአማርኛ", "ኢትዮጵያ", "፩፪፫", "።", "፤")
FORMATS = ("epub", "pdf", "docx", "odt", "txt", "md", "html", "fb2", "rtf")
DATA = Path(__file__).parent / "data"


@pytest.fixture(scope="module")
def sources(tmp_path_factory):
    d = tmp_path_factory.mktemp("am")
    doc = Doc()
    doc.blocks = [Para([Run("የአማርኛ ርዕስ")], kind="h", level=1), Para([Run(AM1)]), Para([Run("ኢትዮጵያ ታላቅ ሀገር ናት።")])]
    out = {}
    for t in FORMATS:
        docwrite.WRITERS[t](doc, str(d / f"src.{t}"))
        out[t] = d / f"src.{t}"
    return out


def text_of(p):
    p = Path(p)
    if p.suffix == ".pdf":
        return "".join(pg.get_text() for pg in pymupdf.open(p))
    d = docread.read_any(str(p))
    return "\n".join("".join(r.text for r in b.runs) for b in d.blocks if hasattr(b, "runs"))


@pytest.mark.parametrize("src", FORMATS)
@pytest.mark.parametrize("target", FORMATS)
def test_amharic_survives_every_conversion(sources, tmp_path, src, target):
    if src == target:
        pytest.skip("same format")
    out = tmp_path / f"o.{target}"
    how = books.plan("." + src, target)
    fn = books._convert_builtin if how == "builtin" else books._convert_doc
    fn(str(sources[src]), str(out), target, "A5 (book)", queue.Queue())
    tx = text_of(out)
    missing = [w for w in WORDS if w not in tx]
    assert not missing, (src, target, missing, tx[:200])
    assert "\ufffd" not in tx


def test_geez_numerals_use_a_font_that_has_them(tmp_path):
    if geez.numeral_font() is None:
        pytest.skip("no installed font has the Ge'ez numerals")
    arch = pymupdf.Archive()
    html, css = geez.prep("<p>፩፪፫ ፲ ፻ ፼</p>", "", arch)
    d = pymupdf.open()
    pg = d.new_page()
    pg.insert_htmlbox(pymupdf.Rect(50, 50, 500, 200), html, css=css, archive=arch)
    got = pg.get_text()
    assert "፩፪፫ ፲ ፻ ፼" in got, (geez._FONT.get("name"), ascii(got))


@pytest.mark.parametrize("name,pages", [("sample.docx", None), ("rich.doc", 1), ("deck.pptx", 3), ("styled.xlsx", 2), ("sample.odt", None),
                                        ("sample.rtf", None), ("deck.odp", 3), ("styled.ods", None)])
def test_office_files_convert_to_pdf_with_their_own_pages(tmp_path, name, pages):
    out = tmp_path / "o.pdf"
    books._convert_doc(str(DATA / name), str(out), "pdf", "A5 (book)", queue.Queue())
    d = pymupdf.open(out)
    if pages:
        assert d.page_count == pages
    if name.startswith("deck"):
        assert d[0].rect.width > 700 and d[0].rect.width > d[0].rect.height      # a slide is a landscape page, not an A5 book page
    else:
        assert abs(d[0].rect.width - 595) < 2 or abs(d[0].rect.width - 612) < 2 or d[0].rect.width > 590     # not the A5 book size
    assert d[0].get_text().strip()


def test_faithful_pdf_falls_back_for_other_files(tmp_path):
    from vidgrab.reader_convert import faithful_pdf
    from vidgrab.media import MediaError
    with pytest.raises(MediaError):
        faithful_pdf(tmp_path / "a.epub", tmp_path / "o.pdf")
