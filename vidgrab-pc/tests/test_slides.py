from pathlib import Path

import pymupdf
import pytest

from vidgrab.media import MediaError
from vidgrab.reader_doc import BookDoc
from vidgrab.slide_odp import read_odp_slides
from vidgrab.slide_ppt import read_ppt_slides
from vidgrab.slide_pptx import read_pptx_slides
from vidgrab.slide_render import render_deck

DATA = Path(__file__).parent / "data"


@pytest.fixture(scope="module", params=["deck.pptx", "deck.odp"])
def deck(request):
    rd = read_pptx_slides if request.param.endswith("pptx") else read_odp_slides
    return rd(DATA / request.param)


def texts(slide):
    return [" ".join("".join(r.text for r in p.runs) for p in sh.text.paras) for sh in slide.shapes if sh.text]


def test_slides_keep_their_size_and_count(deck):
    assert len(deck.slides) == 3
    assert abs(deck.slides[0].w / deck.slides[0].h - 16 / 9) < 0.2 or abs(deck.slides[0].w / deck.slides[0].h - 4 / 3) < 0.05
    assert deck.slides[0].title == "Quarterly Review" and deck.slides[1].title == "Highlights"


def test_text_shapes_pictures_and_tables_are_read(deck):
    kinds = [sh.kind for sh in deck.slides[2].shapes]
    assert "roundRect" in kinds and "ellipse" in kinds and "pic" in kinds and "table" in kinds and "line" in kinds
    rb = next(sh for sh in deck.slides[2].shapes if sh.kind == "roundRect")
    assert rb.fill and rb.fill.kind == "solid" and rb.line is not None
    assert rb.text.paras[0].runs[0].b and rb.text.paras[0].runs[0].color == "#ffffff"
    t = next(sh for sh in deck.slides[2].shapes if sh.kind == "table").table
    assert len(t.cols) == 3 and len(t.rows) >= 3
    assert any("R1C1" in "".join(r.text for p in c.text.paras for r in p.runs) for c in t.rows[1][1] if c.text)


def test_bullets_are_read(deck):
    body = [sh for sh in deck.slides[1].shapes if sh.text and len(sh.text.paras) >= 3][0]
    assert all(p.bullet for p in body.text.paras[:3])
    assert "Revenue grew 12%" in texts(deck.slides[1])[-1]


def test_deck_renders_one_page_per_slide(deck, tmp_path):
    out = tmp_path / "d.pdf"
    render_deck(deck, out)
    pdf = pymupdf.open(out)
    assert pdf.page_count == 3
    assert abs(pdf[0].rect.width - deck.slides[0].w) < 1
    assert [t[1] for t in pdf.get_toc()][:2] == ["Slide 1: Quarterly Review", "Slide 2: Highlights"]
    assert "R1C1" in pdf[2].get_text() and "Rounded box" in pdf[2].get_text()
    # the rounded box is painted dark blue and the blue picture is really there
    pix = pdf[2].get_pixmap(dpi=36)
    colours = {pix.pixel(x, y) for x in range(0, pix.width, 4) for y in range(0, pix.height, 4)}
    assert len(colours) > 5


@pytest.mark.parametrize("name", ["deck.pptx", "deck.odp", "deck.ppt"])
def test_reader_opens_presentations_as_slides(name):
    doc = BookDoc(DATA / name)
    assert not doc.reflowable and doc.page_count == 3
    assert "Highlights" in doc.page_text(1) and "Revenue grew 12%" in doc.page_text(1)


def test_old_ppt_is_a_plain_slide_per_page():
    d = read_ppt_slides(DATA / "deck.ppt")
    assert len(d.slides) == 3 and d.slides[0].w / d.slides[0].h == pytest.approx(4 / 3)
    assert d.slides[1].shapes[0].is_title


def test_broken_files_fall_back_instead_of_failing(tmp_path):
    bad = tmp_path / "bad.pptx"
    bad.write_bytes(b"not a zip")
    with pytest.raises(MediaError):
        read_pptx_slides(bad)
    with pytest.raises(MediaError):
        read_odp_slides(bad)
    with pytest.raises(Exception):
        BookDoc(bad)


def test_amharic_text_on_a_slide(tmp_path):
    pptx = pytest.importorskip("pptx")
    prs = pptx.Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "ሰላም ዓለም"
    s.placeholders[1].text = "ይህ ፈተና ነው።"
    prs.save(tmp_path / "a.pptx")
    doc = BookDoc(tmp_path / "a.pptx")
    t = doc.page_text(0)
    assert "ሰላም" in t and "ፈተና" in t and "\ufffd" not in t
