import json
import shutil

import pymupdf
import pytest

from test_reader import make_epub, make_pdf
from vidgrab import reader_notes as rn
from vidgrab.reader_doc import BookDoc


@pytest.fixture()
def pdf(tmp_path):
    p = tmp_path / "a.pdf"
    d = pymupdf.open()
    pg = d.new_page()
    pg.insert_text((72, 100), "Knowledge is power and study is the path.", fontsize=14)
    pg.insert_text((72, 130), "Second line of the book goes here today.", fontsize=14)
    d.save(p)
    return p


def test_nearest_and_word_at(pdf):
    w = BookDoc(pdf).page_words(0)
    assert w[0][4] == "Knowledge"
    assert rn.word_at(w, (w[0][0] + w[0][2]) / 2, (w[0][1] + w[0][3]) / 2) == 0
    assert rn.word_at(w, 500, 500) is None
    assert rn.nearest_word(w, 500, 500) is not None
    assert rn.nearest_word([], 1, 1) is None
    i = rn.nearest_word(w, w[3][0] + 1, w[3][1] + 1)
    assert w[i][4] == w[3][4]


def test_selection_across_two_lines_gives_two_rects(pdf):
    w = BookDoc(pdf).page_words(0)
    first = 3                                     # "and"
    last = next(i for i, x in enumerate(w) if x[4] == "Second") + 1     # "line"
    text, rects, before, after = rn.make_selection(w, last, first)       # either order works
    assert text.startswith("and study") and text.endswith("Second line")
    assert len(rects) == 2 and rects[0][1] < rects[1][1]
    assert before == ["Knowledge", "is", "power"] and after[0] == "of"


# ------------------------------------------------------------------ re-anchoring
def test_fixed_layout_uses_stored_rects(pdf):
    doc = BookDoc(pdf)
    store = rn.NoteStore(pdf, "t", folder=pdf.parent / "n", persist=False)
    w = doc.page_words(0)
    t, r, b, a = rn.make_selection(w, 0, 2)
    ann = store.add(0, t, r, b, a, "Yellow", doc)
    assert rn.resolve(doc, ann) == {0: r}


def test_highlight_follows_its_words_when_text_size_changes(tmp_path):
    doc = BookDoc(make_epub(tmp_path / "b.epub", 300))
    store = rn.NoteStore(tmp_path / "b.epub", "b", folder=tmp_path / "n", persist=False)
    page = 8
    w = doc.page_words(page)
    a, b = 10, 14
    expect = " ".join(x[4] for x in w[a:b + 1])
    t, r, bef, aft = rn.make_selection(w, a, b)
    ann = store.add(page, t, r, bef, aft, "Green", doc)
    n0 = doc.page_count
    for delta in (+4, -3, +9):
        doc.set_font_size(doc.font_size + delta)
        assert doc.page_count != n0 or delta
        res = rn.resolve(doc, ann)
        assert res, f"lost the highlight at size {doc.font_size}"
        got = []
        for p, rects in sorted(res.items()):
            ws = doc.page_words(p)
            for rc in rects:
                got += [x[4] for x in ws if x[0] >= rc[0] - 1 and x[2] <= rc[2] + 1 and abs(x[1] - rc[1]) < 2]
        assert " ".join(got) == expect, (doc.font_size, got)


def test_repeated_phrase_picks_the_right_one(tmp_path):
    """Every paragraph says the same sentence, so only the context (the number before) tells them apart."""
    doc = BookDoc(make_epub(tmp_path / "b.epub", 300))
    store = rn.NoteStore(tmp_path / "b.epub", "b", folder=tmp_path / "n", persist=False)
    page = 12
    w = doc.page_words(page)
    k = next(i for i, x in enumerate(w) if x[4] == "quick")           # "...The quick brown fox..."
    t, r, bef, aft = rn.make_selection(w, k, k + 2)
    ann = store.add(page, t, r, bef, aft, "Blue", doc)
    para_before = " ".join(bef)
    doc.set_font_size(doc.font_size + 5)
    res = rn.resolve(doc, ann)
    assert len(res) >= 1
    p = sorted(res)[0]
    ws = doc.page_words(p)
    first = next(i for i, x in enumerate(ws) if abs(x[1] - res[p][0][1]) < 2 and x[0] >= res[p][0][0] - 1)
    assert [x[4] for x in ws[max(0, first - 4):first]][-2:] == bef[-2:], (para_before,)


def test_missing_words_resolve_to_nothing(tmp_path):
    doc = BookDoc(make_epub(tmp_path / "b.epub", 100))
    ann = rn.Annotation("x", 2, "words that are not in this book", [[0, 0, 1, 1]], layout="99", bm_start=1, bm_end=2)
    assert rn.resolve(doc, ann) == {}


# ------------------------------------------------------------------ files
def test_store_roundtrip_and_ordering(pdf, tmp_path):
    doc = BookDoc(pdf)
    folder = tmp_path / "Notes"
    s = rn.NoteStore(pdf, "My: Book?", folder=folder)
    w = doc.page_words(0)
    a2 = s.add(0, *rn.make_selection(w, 5, 6)[:1], rn.make_selection(w, 5, 6)[1], [], [], "Pink", doc)
    a1 = s.add(0, *rn.make_selection(w, 0, 1)[:1], rn.make_selection(w, 0, 1)[1], [], [], "Yellow", doc)
    s.update(a1.id, note="Remember this ✓ ሰላም")
    assert [x.id for x in s.items] == [a1.id, a2.id]                      # reading order
    assert s.path.exists() and s.path.parent == folder and "?" not in s.path.name and ":" not in s.path.name
    again = rn.NoteStore(pdf, "My: Book?", folder=folder)
    assert [x.id for x in again.items] == [a1.id, a2.id]
    assert again.get(a1.id).note == "Remember this ✓ ሰላም"
    again.delete(a2.id)
    assert len(rn.NoteStore(pdf, "My: Book?", folder=folder).items) == 1


def test_notes_follow_a_renamed_or_moved_book(pdf, tmp_path):
    folder = tmp_path / "N"
    s = rn.NoteStore(pdf, "Same", folder=folder)
    s.add(0, "x", [[0, 0, 1, 1]], [], [], "Yellow", BookDoc(pdf))
    moved = tmp_path / "elsewhere" / "renamed.pdf"
    moved.parent.mkdir()
    shutil.copy(pdf, moved)
    assert len(rn.NoteStore(moved, "Same", folder=folder).items) == 1
    other = make_pdf(tmp_path / "other.pdf", 3)
    assert rn.NoteStore(other, "Same", folder=folder).items == []


def test_incognito_writes_nothing(pdf, tmp_path):
    folder = tmp_path / "N"
    s = rn.NoteStore(pdf, "t", folder=folder, persist=False)
    s.add(0, "x", [[0, 0, 1, 1]], [], [], "Yellow", BookDoc(pdf))
    assert len(s.items) == 1 and not folder.exists()


def test_damaged_file_is_kept_and_replaced(pdf, tmp_path):
    folder = tmp_path / "N"
    s = rn.NoteStore(pdf, "t", folder=folder)
    s.add(0, "x", [[0, 0, 1, 1]], [], [], "Yellow", BookDoc(pdf))
    s.path.write_text("{ not json", encoding="utf-8")
    again = rn.NoteStore(pdf, "t", folder=folder)
    assert again.items == [] and again.warning
    assert list(folder.glob("*.damaged.json"))
    again.add(0, "y", [[0, 0, 1, 1]], [], [], "Yellow", BookDoc(pdf))
    assert len(rn.NoteStore(pdf, "t", folder=folder).items) == 1


def test_unwritable_folder_does_not_crash(pdf, tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    s = rn.NoteStore(pdf, "t", folder=blocker / "sub")
    s.add(0, "x", [[0, 0, 1, 1]], [], [], "Yellow", BookDoc(pdf))
    assert s.warning and len(s.items) == 1


def test_export(pdf, tmp_path):
    s = rn.NoteStore(pdf, "Guide", folder=tmp_path / "N", persist=False)
    a = s.add(0, "Knowledge is power", [[0, 0, 1, 1]], [], [], "Green", BookDoc(pdf))
    s.update(a.id, note="Key idea")
    md, txt = s.export_markdown(), s.export_text()
    assert "# Highlights and notes — Guide" in md and "> Knowledge is power" in md and "Key idea" in md
    assert "[page 1] Knowledge is power" in txt and "Note: Key idea" in txt


def test_export_docx(pdf, tmp_path):
    import xml.etree.ElementTree as ET
    import zipfile
    s = rn.NoteStore(pdf, "Guide & <Co>", folder=tmp_path / "N", persist=False)
    doc = BookDoc(pdf)
    late = s.add(0, "later quote with <b>markup</b> & ሰላም", [[0, 50, 1, 60]], [], [], "Pink", doc)
    a = s.add(0, "Knowledge is power", [[0, 0, 1, 1]], [], [], "Green", doc)
    s.update(a.id, note="Key idea\nsecond line")
    s.add_bookmark(0, "Chapter start", doc)
    out = tmp_path / "n.docx"
    s.export_docx(out)
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None
        xml = z.read("word/document.xml").decode("utf-8")
    ET.fromstring(xml)                                           # well-formed, everything escaped
    assert xml.index("Knowledge is power") < xml.index("later quote")      # reading order, not creation order
    assert "ሰላም" in xml and "Chapter start" in xml and "9CCC65" in xml and "F48FB1" in xml
    docx = pytest.importorskip("docx")
    d = docx.Document(str(out))
    text = "\n".join(p.text for p in d.paragraphs)
    assert "Guide & <Co>" in text and "Note: Key idea" in text and "page 1 · pink" in text


def test_export_docx_through_the_notes_tab(pdf, tmp_path):
    s = rn.NoteStore(pdf, "T", folder=tmp_path / "N", persist=False)
    out = tmp_path / "e.docx"
    s.export_docx(out)                                           # nothing to list: still a valid, empty-ish file
    import zipfile
    assert zipfile.ZipFile(out).testzip() is None


def test_export_into_the_pdf(pdf, tmp_path):
    from types import SimpleNamespace
    from vidgrab.reader_notes_gui import NotesController
    s = rn.NoteStore(pdf, "Guide", folder=tmp_path / "N", persist=False)
    doc = BookDoc(pdf)
    w = doc.page_words(0)
    text, rects, before, after = rn.make_selection(w, 0, 2)
    a = s.add(0, text, rects, before, after, "Green", doc)
    s.update(a.id, note="Key idea")
    s.add(0, "word", [rects[0]], [], [], "Pink", doc, kind="sticky")
    me = SimpleNamespace(widget=None, doc=doc, store=s)
    me._can_embed = lambda: NotesController._can_embed(me)
    out = tmp_path / "with.pdf"
    assert NotesController._embed(me, str(out)) == str(out)
    d = pymupdf.open(out)
    kinds = sorted(x.type[1] for x in d[0].annots())
    assert kinds == ["Highlight", "Text"]
    assert any("Key idea" in x.info["content"] for x in d[0].annots())
    # asking to overwrite the book itself writes a new name instead
    again = NotesController._embed(me, str(pdf))
    assert again != str(pdf) and again.endswith("(highlighted).pdf")
    assert pymupdf.open(pdf)[0].first_annot is None
