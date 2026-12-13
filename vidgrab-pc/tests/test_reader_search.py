import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest
from PySide6.QtWidgets import QApplication

from test_reader import make_epub
from vidgrab import reader_search as rs
from vidgrab.reader_doc import BookDoc
from vidgrab.reader_gui import ReaderPage
from vidgrab.reader_view import PageView


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def spin(app, ms=300):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.005)


def wait_for(app, cond, timeout=20):
    end = time.time() + timeout
    while time.time() < end and not cond():
        app.processEvents()
        time.sleep(0.005)
    return cond()


@pytest.fixture()
def pdf(tmp_path):
    p = tmp_path / "s.pdf"
    d = pymupdf.open()
    for i in range(30):
        pg = d.new_page()
        pg.insert_text((72, 100), f"Page {i + 1}. Nothing here.", fontsize=14)
        if i in (3, 12, 12 + 0):
            pg.insert_text((72, 200), "The Quick brown fox, the quick red fox.", fontsize=14)
        if i == 25:
            pg.insert_text((72, 300), "quick", fontsize=14)
    d.set_toc([[1, "Start", 1], [2, "Middle part", 13], [3, "Deep", 14], [1, "End", 26]])
    d.save(p)
    return p


# ------------------------------------------------------------------ snippets
def test_snippets_pair_by_order_and_are_trimmed():
    text = "alpha " * 30 + "Needle one. " + "beta " * 30 + "needle two."
    s = rs.snippets_for(text, "needle", 2)
    assert "Needle one" in s[0] and s[0].startswith("…") and "needle two" in s[1]
    assert len(s[0]) < 150
    assert rs.snippets_for("no match here", "zzz", 2) == ["zzz", "zzz"]       # never crashes


def test_snippets_ignore_case_and_whitespace():
    assert "Hello World" in rs.snippets_for("Say Hello\n  World now", "hello  world", 1)[0]


# ------------------------------------------------------------------ SearchJob
def run_job(app, doc, needle):
    job = rs.SearchJob()
    hits, done = [], []
    job.hits_found.connect(hits.extend)
    job.finished.connect(lambda n, c: done.append((n, c)))
    job.start(doc, needle)
    assert wait_for(app, lambda: done)
    return hits, done[0]


def test_search_finds_every_match_case_insensitive(app, pdf):
    hits, (n, capped) = run_job(app, BookDoc(pdf), "quick")
    assert n == 5 and not capped                     # 2 on page 4, 2 on page 13, 1 on page 26
    assert [h.page for h in hits] == [3, 3, 12, 12, 25]
    assert all("quick" in h.snippet.lower() for h in hits)
    assert all(h.rect[2] > h.rect[0] and h.rect[3] > h.rect[1] for h in hits)


def test_search_nothing_and_blank(app, pdf):
    hits, (n, _) = run_job(app, BookDoc(pdf), "zebra")
    assert n == 0 and hits == []
    hits, (n, _) = run_job(app, BookDoc(pdf), "   ")
    assert n == 0


def test_search_cap_and_cancel(app, pdf, monkeypatch):
    monkeypatch.setattr(rs, "MAX_HITS", 3)
    hits, (n, capped) = run_job(app, BookDoc(pdf), "page")
    assert capped and n == 3
    job = rs.SearchJob()
    got = []
    job.finished.connect(lambda n, c: got.append(n))
    job.start(BookDoc(pdf), "page")
    job.cancel()
    spin(app, 150)
    assert not got and not job.running


def test_search_stays_responsive_on_long_book(app, tmp_path):
    d = pymupdf.open()
    for i in range(1500):
        d.new_page().insert_text((72, 100), f"filler {i}", fontsize=12)
    d.save(tmp_path / "long.pdf")
    doc = BookDoc(tmp_path / "long.pdf")
    job = rs.SearchJob()
    done, gaps, last = [], [], [time.perf_counter()]
    job.progress.connect(lambda *_: (gaps.append(time.perf_counter() - last[0]), last.__setitem__(0, time.perf_counter())))
    job.finished.connect(lambda n, c: done.append(n))
    job.start(doc, "filler 1499")
    assert wait_for(app, lambda: done, 60)
    assert done[0] == 1 and max(gaps) < 0.5          # event loop was never blocked for long


# ------------------------------------------------------------------ highlights on the page
def test_marks_are_painted_where_the_text_is(app, pdf):
    v = PageView()
    v.resize(900, 700)
    v.show()
    doc = BookDoc(pdf)
    v.set_doc(doc)
    hits, _ = run_job(app, doc, "quick")
    h = hits[0]                                      # page 4
    v.set_marks({h.page: [h.rect]}, (h.page, 0))
    v.goto_rect(h.page, h.rect)
    spin(app, 300)
    img = v.viewport().grab().toImage()
    r = v.page_rect(h.page)
    x = int(r.x() + (h.rect[0] + h.rect[2]) / 2 * v.zoom)
    y = int(r.y() + (h.rect[1] + h.rect[3]) / 2 * v.zoom)
    px = img.pixelColor(x, y)
    assert px.red() > 200 and px.green() > 100 and px.blue() < 120, px.getRgb()   # orange = current match
    assert v.current_page() in (h.page, h.page - 1)


def test_goto_rect_scrolls_only_when_needed(app, pdf):
    v = PageView()
    v.resize(900, 700)
    v.show()
    v.set_doc(BookDoc(pdf))
    before = v.verticalScrollBar().value()
    v.goto_rect(0, (72, 90, 120, 110))               # already visible
    assert v.verticalScrollBar().value() == before
    v.goto_rect(20, (72, 90, 120, 110))
    assert v.verticalScrollBar().value() > before and v.current_page() in (19, 20)


# ------------------------------------------------------------------ the whole panel
def test_reader_page_contents_and_search(app, pdf):
    rp = ReaderPage(None)
    rp.resize(1100, 700)
    rp.show()
    assert rp.open_path(str(pdf))
    assert rp.toc.topLevelItemCount() == 2
    mid = rp.toc.topLevelItem(0).child(0)
    assert mid.text(0) == "Middle part" and mid.child(0).text(0) == "Deep"
    rp.toc.itemClicked.emit(mid, 0)
    spin(app, 100)
    assert rp.view.current_page() == 12

    rp.find_edit.setText("quick")
    rp.run_search()
    assert wait_for(app, lambda: not rp.search.running)
    assert len(rp.hits) == 5 and rp.hit_list.count() == 5
    assert "5 results" in rp.find_status.text()
    assert rp.hits[rp.cur_hit].page >= 12           # started from the page being read (13)
    start = rp.cur_hit
    rp.step_hit(+1)
    assert rp.cur_hit == start + 1
    rp.step_hit(-1)
    rp.step_hit(-1)
    assert rp.cur_hit == (start - 1) % 5
    for _ in range(10):                              # wraps around both ways
        rp.step_hit(+1)
    assert 0 <= rp.cur_hit < 5
    rp.hit_list.setCurrentRow(4)
    assert rp.cur_hit == 4 and rp.view.current_page() in (24, 25)

    rp.find_edit.clear()                             # clearing the box removes the marks
    assert rp.hits == [] and rp.view.marks == {} and rp.hit_list.count() == 0


def test_reader_page_no_results_and_no_toc(app, tmp_path):
    p = tmp_path / "plain.pdf"
    d = pymupdf.open()
    d.new_page().insert_text((72, 100), "hello", fontsize=12)
    d.save(p)
    rp = ReaderPage(None)
    rp.show()
    assert rp.open_path(str(p))
    assert rp.toc.topLevelItemCount() == 0 and not rp.toc_empty.isHidden()
    rp.find_edit.setText("xyz")
    rp.run_search()
    assert wait_for(app, lambda: not rp.search.running)
    assert "No results" in rp.find_status.text()
    rp.step_hit(+1)                                  # must not crash with no hits


def test_search_survives_text_size_change(app, tmp_path):
    rp = ReaderPage(None)
    rp.resize(1100, 700)
    rp.show()
    assert rp.open_path(str(make_epub(tmp_path / "b.epub", 200)))
    rp.find_edit.setText("Paragraph 150")
    rp.run_search()
    assert wait_for(app, lambda: not rp.search.running)
    assert len(rp.hits) >= 1
    rp.bigger_text.click()
    assert wait_for(app, lambda: not rp.search.running)
    assert len(rp.hits) >= 1 and rp.hits[0].page < rp.doc.page_count
    spin(app, 200)


def test_new_book_clears_old_search(app, pdf, tmp_path):
    rp = ReaderPage(None)
    rp.show()
    rp.open_path(str(pdf))
    rp.find_edit.setText("quick")
    rp.run_search()
    assert wait_for(app, lambda: not rp.search.running)
    rp.open_path(str(make_epub(tmp_path / "b.epub", 20)))
    assert rp.hits == [] and rp.find_edit.text() == "" and rp.view.marks == {}
