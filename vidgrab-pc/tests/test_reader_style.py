import os
import time
import zipfile
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from test_reader import make_epub, make_pdf
from vidgrab import reader_notes as rn
from vidgrab.reader_appearance import AppearancePopup
from vidgrab.reader_doc import BookDoc
from vidgrab.reader_gui import ReaderPage
from vidgrab.reader_search import SearchJob
from vidgrab.reader_state import ReaderState
from vidgrab.reader_style import CUSTOM, ReaderStyle, luminance
from vidgrab.reader_view import PageView, colorize


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDGRAB_NOTES_DIR", str(tmp_path / "Notes"))
    monkeypatch.setenv("VIDGRAB_STATE_DIR", str(tmp_path / "State"))


def spin(app, ms=150):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.005)


def reader(app, incognito=False):
    win = SimpleNamespace(settings=SimpleNamespace(incognito=incognito))
    rp = ReaderPage(win)
    rp.resize(1200, 800)
    rp.show()
    spin(app, 50)
    rp.set_incognito(incognito)
    return rp


def make_amharic_epub(path):
    body = "".join(f"<p>አማርኛ ቋንቋ ነው። ሰላም ዓለም {i}። ይህ የሙከራ አንቀጽ ነው።</p>" for i in range(200))
    base = make_epub(path, 1)
    with zipfile.ZipFile(base) as z:
        files = {n: z.read(n) for n in z.namelist()}
    files["c.xhtml"] = (f'<html xmlns="http://www.w3.org/1999/xhtml"><head><title>c</title></head><body><h1>ምዕራፍ አንድ</h1>'
                        f"{body}</body></html>").encode("utf-8")
    with zipfile.ZipFile(path, "w") as z:
        for n, d in files.items():
            z.writestr(n, d, zipfile.ZIP_STORED if n == "mimetype" else zipfile.ZIP_DEFLATED)
    return path


# ------------------------------------------------------------------ the style object
def test_style_css_only_for_changed_options():
    assert ReaderStyle().css() == ""
    st = ReaderStyle(font="Serif", spacing="Loose (1.8)", margin="Wide", justify=True)
    css = st.css()
    assert "font-family:serif" in css and "line-height:1.8" in css and "margin-left:3.5em" in css
    assert "text-align:justify" in css
    assert "line-height" not in ReaderStyle(font="Sans-serif").css()
    assert "margin-left:0.0em" in ReaderStyle(margin="None").css()


def test_style_from_dict_is_forgiving():
    st = ReaderStyle.from_dict({"theme": "Nope", "font": "Comic", "spacing": 5, "junk": 1, "justify": True})
    assert st.theme == "Paper" and st.font == "Book's own" and st.spacing == "Book's own" and st.justify
    assert ReaderStyle.from_dict(None) == ReaderStyle()
    assert ReaderStyle(theme="Sepia").colors() == ("#F4ECD8", "#433422")
    assert ReaderStyle().colors() is None
    assert ReaderStyle(theme=CUSTOM, custom_bg="#112233", custom_fg="#ffeedd").colors() == ("#112233", "#ffeedd")
    assert luminance("#000000") == 0 and luminance("#ffffff") == pytest.approx(1)


def test_colorize_maps_black_white_and_grey(app):
    im = QImage(3, 1, QImage.Format_RGB888)
    for x, c in enumerate(["#000000", "#ffffff", "#808080"]):
        im.setPixelColor(x, 0, QColor(c))
    out = colorize(im, "#F4ECD8", "#433422")
    assert out.pixelColor(0, 0).name() == "#433422" and out.pixelColor(1, 0).name() == "#f4ecd8"
    mid = out.pixelColor(2, 0)
    assert 0x43 < mid.red() < 0xF4


# ------------------------------------------------------------------ painting with a theme
def pixel(view, page, x_pt, y_pt):
    r = view.page_rect(page)
    return view.viewport().grab().toImage().pixelColor(int(r.x() + x_pt * view.zoom), int(r.y() + y_pt * view.zoom))


def test_page_takes_the_theme_colours(app, tmp_path):
    v = PageView()
    v.resize(900, 700)
    v.show()
    v.set_doc(BookDoc(make_pdf(tmp_path / "a.pdf", 2)))
    spin(app, 250)
    assert pixel(v, 0, 500, 300).name() == "#ffffff"
    v.set_theme(("#1A1C1E", "#D2D2D2"))
    spin(app, 300)
    assert pixel(v, 0, 500, 300).name() == "#1a1c1e"
    assert v.dark
    v.set_theme(("#F4ECD8", "#433422"))
    spin(app, 300)
    assert pixel(v, 0, 500, 300).name() == "#f4ecd8" and not v.dark
    v.set_theme(None)
    spin(app, 300)
    assert pixel(v, 0, 500, 300).name() == "#ffffff"


def test_highlights_stay_visible_on_a_dark_page(app, tmp_path):
    p = tmp_path / "h.pdf"
    d = pymupdf.open()
    d.new_page().insert_text((72, 100), "Knowledge is power", fontsize=20)
    d.save(p)
    doc = BookDoc(p)
    v = PageView()
    v.resize(900, 700)
    v.show()
    v.set_doc(doc)
    w = doc.page_words(0)[0]
    v.set_annotations({0: [(w[0], w[1], w[2], w[3], "#FFEB3B", "x")]})
    for theme in (None, ("#000000", "#B8B8B8"), ("#1A1C1E", "#D2D2D2")):
        v.set_theme(theme)
        spin(app, 300)
        c = pixel(v, 0, w[0] + 0.5, w[1] + 0.5)           # top corner of the box: no letter ink there
        plain = pixel(v, 0, 500, 300)
        assert c != plain, (theme, c.name())
        assert c.red() > c.blue() + 25                          # yellowish, not just grey
    v.set_theme(("#000000", "#B8B8B8"))
    spin(app, 200)
    assert v.bg.name() == "#000000"


# ------------------------------------------------------------------ the page: saving the choice
def test_theme_is_saved_and_applied_next_time(app, tmp_path):
    rp = reader(app)
    rp.style.theme = "Sepia"
    rp._style_changed(False)
    rp2 = reader(app)
    rp2.open_path(str(make_pdf(tmp_path / "a.pdf", 2)))
    assert rp2.style.theme == "Sepia" and rp2.view.theme == ("#F4ECD8", "#433422")
    assert ReaderState().prefs["theme"] == "Sepia"


def test_theme_is_kept_in_incognito_but_reading_is_not(app, tmp_path):
    rp = reader(app, incognito=True)
    rp.style.theme = "Night"
    rp._style_changed(False)
    assert ReaderState().prefs["theme"] == "Night"             # the look is not reading history
    rp.open_path(str(make_pdf(tmp_path / "a.pdf", 3)))
    rp.flush()
    assert ReaderState().books == {}


# ------------------------------------------------------------------ e-book text style
def test_line_spacing_relays_the_book_and_keeps_the_place(app, tmp_path):
    rp = reader(app)
    assert rp.open_path(str(make_epub(tmp_path / "b.epub", 500)))
    spin(app, 200)
    n0 = rp.doc.page_count
    rp.view.goto_page(n0 // 2)
    spin(app, 150)
    page, frac = rp.view.current_anchor()
    first_words = [w[4] for w in rp.doc.page_words(page)[:6]]
    prog = rp.view.progress()
    rp.style.spacing = "Very loose (2.0)"
    rp._style_changed(True)
    spin(app, 300)
    assert rp.doc.page_count > n0 and rp.doc.css and "line-height:2.0" in rp.doc.css
    assert abs(rp.view.progress() - prog) < 0.05
    now = [w[4] for w in rp.doc.page_words(rp.view.current_page())]
    assert any(t in now for t in first_words[3:6]) or rp.view.current_page() > 0
    assert rp.page_total.text() == f"/ {rp.doc.page_count}"
    rp.style.spacing = "Book's own"
    rp._style_changed(True)
    assert rp.doc.page_count == n0


def test_highlight_and_bookmark_survive_a_style_change(app, tmp_path):
    rp = reader(app)
    assert rp.open_path(str(make_epub(tmp_path / "b.epub", 500)))
    spin(app, 200)
    rp.view.goto_page(9)
    spin(app, 150)
    w = rp.doc.page_words(9)
    t, rects, bef, aft = rn.make_selection(w, 10, 14)
    rp.notes.store.add(9, t, rects, bef, aft, "Green", rp.doc)
    rp.marks.store.add_bookmark(9, "here", rp.doc)
    for change in ({"font": "Sans-serif"}, {"margin": "Wide", "justify": True}, {"spacing": "Loose (1.8)"}):
        for k, v in change.items():
            setattr(rp.style, k, v)
        rp._style_changed(True)
        spin(app, 300)
        ann = rp.notes.store.items[0]
        res = rp.notes._resolved[ann.id]
        assert res, f"highlight lost after {change}"
        got = []
        for pg, rcs in sorted(res.items()):
            ws = rp.doc.page_words(pg)
            for rc in rcs:
                got += [x[4] for x in ws if abs(x[1] - rc[1]) < 2 and x[0] >= rc[0] - 1 and x[2] <= rc[2] + 1]
        assert " ".join(got) == t, (change, got)
        bpage = rn.bookmark_page(rp.doc, rp.marks.store.bookmarks[0])
        assert [x[4] for x in rp.doc.page_words(bpage)[:3]] == [x[4] for x in w[:3]] or bpage in range(
            max(0, 9 - 3), rp.doc.page_count)


def test_style_change_is_ignored_for_a_pdf_and_theme_only_changes_do_not_reload(app, tmp_path):
    rp = reader(app)
    assert rp.open_path(str(make_pdf(tmp_path / "a.pdf", 4)))
    doc = rp.doc
    rp.style.spacing = "Loose (1.8)"
    rp._style_changed(True)
    assert rp.doc is doc
    book = make_epub(tmp_path / "b.epub", 50)
    rp.open_path(str(book))
    doc = rp.doc
    rp.style.theme = "Forest"
    rp._style_changed(False)
    assert rp.doc is doc and rp.view.theme == ("#0F1A14", "#CDE5D6")


def test_style_is_used_when_opening_another_book(app, tmp_path):
    rp = reader(app)
    rp.style.font, rp.style.justify = "Monospace", True
    rp._style_changed(False)
    rp.open_path(str(make_epub(tmp_path / "b.epub", 30)))
    assert "monospace" in rp.doc.css and "justify" in rp.doc.css


def test_position_is_found_again_if_the_style_changed_between_sessions(app, tmp_path):
    book = make_epub(tmp_path / "b.epub", 500)
    rp = reader(app)
    rp.open_path(str(book))
    spin(app, 200)
    rp.view.goto_page(rp.doc.page_count * 6 // 10)
    spin(app, 150)
    prog = rp.view.progress()
    rp.flush()
    rp2 = reader(app)
    rp2.style.spacing = "Very loose (2.0)"            # the look changed since last time
    rp2.open_path(str(book))
    spin(app, 300)
    assert abs(rp2.view.progress() - prog) < 0.06


# ------------------------------------------------------------------ the pop-up
def test_popup_buttons_and_disabled_text_options_for_pdf(app):
    st = ReaderStyle()
    pop = AppearancePopup(None, st)
    pop.sync(reflowable=False)
    assert not pop.font_box.isEnabled() and "PDF" in pop.text_note.text()
    pop.sync(reflowable=True)
    assert pop.font_box.isEnabled()
    got = []
    pop.changed.connect(got.append)
    pop.theme_btns["Sepia"].click()
    assert st.theme == "Sepia" and got == [False]
    pop.spacing_box.setCurrentText("Relaxed (1.6)")
    pop._text_changed()
    assert st.spacing == "Relaxed (1.6)" and got[-1] is True
    assert not pop.bg_btn.isEnabled()
    pop.theme_btns[CUSTOM].click()
    assert pop.bg_btn.isEnabled()
    pop._reset()
    assert st.theme == "Paper" and st.spacing == "Book's own"


# ------------------------------------------------------------------ Amharic e-books
def test_amharic_ebook_text_search_and_highlight(app, tmp_path):
    book = make_amharic_epub(tmp_path / "am.epub")
    doc = BookDoc(book)
    words = [w[4] for w in doc.page_words(0)]
    assert "አማርኛ" in words and "ሰላም" in words
    job = SearchJob()
    hits, done = [], []
    job.hits_found.connect(hits.extend)
    job.finished.connect(lambda n, c: done.append(n))
    job.start(doc, "ቋንቋ ነው")
    end = time.time() + 20
    while not done and time.time() < end:
        app.processEvents()
        time.sleep(0.005)
    assert done and done[0] >= 5 and "ቋንቋ" in hits[0].snippet
    store = rn.NoteStore(book, "am", folder=tmp_path / "N", persist=False)
    t, r, b, a = rn.make_selection(doc.page_words(0), 2, 4)
    ann = store.add(0, t, r, b, a, "Pink", doc)
    doc.set_font_size(doc.font_size + 3)
    res = rn.resolve(doc, ann)
    assert res
    pg = min(res)
    assert "አማርኛ" in " ".join(w[4] for w in doc.page_words(pg))
