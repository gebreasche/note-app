from pathlib import Path

import pymupdf
import pytest

pytest.importorskip("olefile")
from vidgrab import docread
from vidgrab.docmodel import Image, Para, Rule, Table
from vidgrab.docmodel_render import render_model

DATA = Path(__file__).parent / "data"


@pytest.fixture(scope="module")
def rich():
    return docread.read_document(DATA / "rich.doc")


def paras(doc):
    return [b for b in doc.blocks if isinstance(b, Para)]


def test_page_size_and_margins_come_from_the_file(rich):
    assert round(rich.page["w"]) == 595 and round(rich.page["h"]) == 842          # A4
    assert round(rich.page["ml"], 1) == 86.4 and rich.page["font"]


def test_headings_runs_and_alignment(rich):
    ps = paras(rich)
    assert [(p.kind, p.level) for p in ps[:3]] == [("h", 1), ("p", 1), ("h", 2)]
    mixed = ps[1]
    assert mixed.align == "center"
    by = {r.text.strip(): r for r in mixed.runs}
    red = by["bold red 16pt"]
    assert red.b and red.size == 16 and red.color == "#c80000"
    ital = by["italic underline"]
    assert ital.i and ital.u and not ital.b
    assert by["Courier"].font == "Courier New"


def test_indents_and_spacing(rich):
    p = paras(rich)[3]
    assert p.align == "justify"
    assert p.fmt["left"] == 72 and round(p.fmt["first"], 1) == 21.6 and p.fmt["after"] == 18


def test_lists_tables_and_pictures(rich):
    li = [p for p in paras(rich) if p.kind == "li"]
    assert [(p.text, p.ordered) for p in li] == [("alpha", False), ("beta", False), ("one", True), ("two", True)]
    t = [b for b in rich.blocks if isinstance(b, Table)][0]
    assert [[c.text for c in r] for r in t.rows] == [["c00", "c01", "c02"], ["c10", "c11", "c12"]]
    assert len(t.widths) == 3 and abs(sum(t.widths) - 423) < 6
    im = [b for b in rich.blocks if isinstance(b, Image)]
    assert len(im) == 1 and im[0].width == 192
    assert any("ሰላም" in p.text for p in paras(rich))


def test_footnotes_and_links():
    d = docread.read_document(DATA / "notes.doc")
    runs = [r for p in paras(d) for r in p.runs]
    assert [(r.text, r.foot) for r in runs if r.foot] == [("1", "The first note text."), ("2", "Second note.")]
    assert [r.link for r in runs if r.link] == ["https://example.org/x"]


def test_it_is_drawn_as_pages_with_its_look(rich, tmp_path):
    out = tmp_path / "r.pdf"
    render_model(rich, out)
    d = pymupdf.open(str(out))
    try:
        assert d.page_count == 1 and round(d[0].rect.width) == 595
        assert [t[1] for t in d.get_toc()] == ["Main Title", "Second"]
        spans = [s for b in d[0].get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"]]
        red = [s for s in spans if "bold red" in s["text"]][0]
        assert red["color"] == 0xC80000 and round(red["size"]) == 16
        assert d[0].get_images() or d[0].get_drawings()                       # the picture is on the page
    finally:
        d.close()


def test_footnote_sits_on_its_page(tmp_path):
    d = docread.read_document(DATA / "notes.doc")
    out = tmp_path / "n.pdf"
    render_model(d, out)
    t = pymupdf.open(str(out))[0].get_text()
    assert "The first note text." in t and "Second note." in t


def test_reader_opens_doc_as_pages(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDGRAB_STATE_DIR", str(tmp_path / "st"))
    from vidgrab.reader_doc import BookDoc
    bd = BookDoc(str(DATA / "rich.doc"))
    assert not bd.reflowable and "Main Title" in bd.page_text(0)


def test_old_word6_and_damaged_files_still_open_or_fail_clearly(tmp_path):
    d = docread.read_document(DATA / "word6.doc")                   # Word 6: plain text reader
    assert d.has_text() and not d.page
    bad = tmp_path / "bad.doc"
    bad.write_bytes(b"not a word file at all" * 50)
    with pytest.raises(Exception):
        docread.read_document(bad)
