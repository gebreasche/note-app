import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from vidgrab import compare as cp
from vidgrab import docread, docwrite
from vidgrab.docmodel import Cell, Doc, Para, Run, Table, para

DATA = Path(__file__).parent / "data"


def mk(*texts, table=None):
    d = Doc()
    for t in texts:
        d.add(para(t[2:], "h", 1) if t.startswith("# ") else para(t))
    if table:
        d.add(Table([[Cell([para(c)]) for c in r] for r in table]))
    return d


def test_identical_and_ignore_options():
    r = cp.compare(mk("One two", "Three"), mk("One two", "Three"))
    assert r["stats"]["identical"] and cp.summary(r["stats"]).startswith("The two files have the same text")
    r = cp.compare(mk("Hello  World"), mk("hello world"), ignore_case=True, ignore_space=True)
    assert r["stats"]["identical"]
    r = cp.compare(mk("Hello  World"), mk("hello world"), ignore_case=False)
    assert not r["stats"]["identical"]


def test_added_removed_changed_and_words():
    filler = [f"Filler paragraph number {i} stays the same." for i in range(8)]
    a = mk("Intro paragraph here.", *filler, "The price is 100 dollars today.", "Removed line entirely different.", "Closing words.")
    b = mk("Intro paragraph here.", *filler, "The price is 250 dollars today.", "Closing words.", "A brand new last paragraph about something else.")
    r = cp.compare(a, b)
    st = r["stats"]
    assert (st["replace"], st["insert"], st["delete"]) == (1, 1, 1)
    chg = [c for c in r["changes"] if c["op"] == "replace"][0]
    assert ("delete", "100") in chg["words"] and ("insert", "250") in chg["words"]
    html = cp.to_html(r, "old.docx", "new.docx")
    assert "<span class=\"del\">100</span>" in html and "<span class=\"ins\">250</span>" in html and "old.docx" in html
    assert "unchanged paragraph" in html                       # the quiet stretches are folded away


def test_tables_headings_and_format_changes():
    a = mk("# Title", "Body text", table=[["a", "b"], ["c", "d"]])
    b = mk("Title", "Body text", table=[["a", "b"], ["c", "CHANGED"]])
    r = cp.compare(a, b)
    ops = [c["op"] for c in r["changes"]]
    assert "format" in ops and "replace" in ops
    assert "Heading 1" in cp.to_html(r)


def test_real_files_and_html_escaping(tmp_path):
    d1 = docread.read_any(str(DATA / "sample.docx"))
    out = tmp_path / "x.odt"
    docwrite.WRITERS["odt"](d1, out)
    d2 = docread.read_any(str(out))
    assert cp.compare(d1, d2)["stats"]["same_pct"] > 90
    r = cp.compare(mk("a <script>alert(1)</script> b"), mk("a b"))
    assert "<script>" not in cp.to_html(r)


def test_compare_page(tmp_path):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from vidgrab.compare_gui import ComparePage
    a = tmp_path / "a.docx"
    b = tmp_path / "b.docx"
    docwrite.WRITERS["docx"](mk("Same line", "The cost is 10 euros"), a)
    docwrite.WRITERS["docx"](mk("Same line", "The cost is 12 euros", "New ending"), b)
    pg = ComparePage(None)
    pg.add_files([str(a), str(b)])
    import time
    t = time.time()
    while pg.result is None and time.time() - t < 20:
        app.processEvents()
        time.sleep(0.02)
    assert pg.result and "changed" in pg.info.text() and "added" in pg.info.text()
    assert "12" in pg.view.toPlainText()
    out = tmp_path / "r.html"
    from PySide6.QtWidgets import QFileDialog
    QFileDialog.getSaveFileName = staticmethod(lambda *x, **k: (str(out), ""))
    pg.save_report()
    assert "ins" in out.read_text(encoding="utf-8")
    pg.swap()
