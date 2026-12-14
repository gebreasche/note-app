import os
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from test_reader import make_epub
from vidgrab.library_gui import LibrarySearch, snippet_html
from vidgrab.library_index import MARK_A, IndexJob, LibraryIndex, query_terms
from vidgrab.reader_gui import ReaderPage


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDGRAB_NOTES_DIR", str(tmp_path / "Notes"))
    monkeypatch.setenv("VIDGRAB_STATE_DIR", str(tmp_path / "State"))


def pdf_with(path, pages):
    d = pymupdf.open()
    for text in pages:
        pg = d.new_page()
        if text:
            pg.insert_textbox((50, 50, 500, 700), text, fontsize=12)
    d.save(path)
    return path


def spin(app, ms=100):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.005)


def index_all(app, idx, folders):
    job = IndexJob(idx)
    done = []
    job.finished.connect(lambda a, b: done.append((a, b)))
    job.start([str(f) for f in folders])
    end = time.time() + 60
    while job.running and time.time() < end:
        app.processEvents()
    return job


@pytest.fixture
def lib(tmp_path):
    d = tmp_path / "books"
    (d / "sub").mkdir(parents=True)
    pdf_with(d / "physics.pdf", ["Intro to motion.", "Newton described gravity and inertia.", "Energy is conserved."])
    pdf_with(d / "sub" / "cooking.pdf", ["Boil the pasta.", "Gravity is not a cooking term, but gravy is."])
    pdf_with(d / "scan.pdf", ["", ""])                        # no text layer
    (d / "bad.pdf").write_bytes(b"not a pdf")
    (d / "notes.txt").write_text("Plain text about gravity wells.\n" * 3, encoding="utf-8")
    (d / "am.txt").write_text("ሰላም ዓለም። አማርኛ ቋንቋ ነው። ይህ የሙከራ ጽሑፍ ነው።", encoding="utf-8")
    return d


def test_query_terms():
    assert query_terms("") == ("", "")
    assert query_terms("gravity") == ('"gravity"*', "gravity")
    assert query_terms('big "new york" city')[0] == '"new york" AND "big"* AND "city"*'
    assert query_terms('"new york"')[1] == "new york"
    assert query_terms("a OR b -c ( ) *")[0].count("AND") >= 3          # operators are plain words, never syntax
    assert query_terms("ቋንቋ ነው")[0] == '"ቋንቋ"* AND "ነው"*'


def test_index_and_search(app, lib, tmp_path):
    idx = LibraryIndex(tmp_path / "i.sqlite")
    index_all(app, idx, [lib])
    ok, scans, bad = idx.stats()
    assert (ok, scans, bad) == (4, 1, 1)                      # physics, cooking, notes, am | scan | bad
    r = idx.search("gravity")
    assert {Path(x.path).name for x in r} == {"physics.pdf", "cooking.pdf", "notes.txt"}
    phys = [x for x in r if x.path.endswith("physics.pdf")][0]
    assert phys.page == 1 and MARK_A in phys.snippet and phys.title
    assert idx.search("grav")                                  # prefix
    assert [Path(x.path).name for x in idx.search('"cooking term"')] == ["cooking.pdf"]
    assert idx.search("zzzzqq") == []
    assert idx.search("") == [] and idx.search('"') == [] and idx.search("AND OR NOT") is not None
    assert [Path(x.path).name for x in idx.search("ቋንቋ")] == ["am.txt"]
    assert [Path(x.path).name for x in idx.search("ቋንቋ ነው")] == ["am.txt"]
    assert [Path(x).name for x in idx.textless()] == ["scan.pdf"]


def test_only_changed_books_are_read_again(app, lib, tmp_path):
    idx = LibraryIndex(tmp_path / "i.sqlite")
    index_all(app, idx, [lib])
    todo, fresh = idx.scan([str(lib)])
    assert todo == [] and fresh == 6                           # even the unreadable one is not retried
    pdf_with(lib / "physics.pdf", ["Quantum mechanics only now."])
    os.utime(lib / "physics.pdf", (time.time() + 5, time.time() + 5))
    todo, _ = idx.scan([str(lib)])
    assert [Path(p).name for p in todo] == ["physics.pdf"]
    index_all(app, idx, [lib])
    assert idx.search("inertia") == [] and idx.search("quantum")
    (lib / "notes.txt").unlink()                               # gone books are forgotten
    idx.scan([str(lib)])
    assert not [x for x in idx.search("wells")]
    (lib / "bad.pdf").write_bytes(b"%PDF-1.4 now different")   # changed -> tried again
    assert "bad.pdf" in [Path(p).name for p in idx.scan([str(lib)])[0]]


def test_folder_removed_forgets_its_books(app, lib, tmp_path):
    idx = LibraryIndex(tmp_path / "i.sqlite")
    index_all(app, idx, [lib])
    assert idx.search("gravity")
    index_all(app, idx, [lib / "sub"])
    assert [Path(x.path).name for x in idx.search("gravity")] == ["cooking.pdf"]
    index_all(app, idx, [])
    assert idx.search("gravity") == [] and idx.stats() == (0, 0, 0)


def test_cancel_mid_book_leaves_no_half_book(app, tmp_path):
    big = tmp_path / "b"
    big.mkdir()
    pdf_with(big / "long.pdf", [f"alpha page {i}" for i in range(2500)])
    idx = LibraryIndex(tmp_path / "i.sqlite")
    job = IndexJob(idx)
    job.start([str(big)])
    job._tick()
    assert job.cur is not None and job.cur[2] > 0          # stopped in the middle of the book
    job.cancel()
    assert idx.search("alpha") == [] and idx.stats() == (0, 0, 0)
    index_all(app, idx, [big])
    assert len(idx.search("alpha", limit=5000, per_book=5000)) == 2500


def test_damaged_index_is_replaced(tmp_path):
    p = tmp_path / "i.sqlite"
    p.write_bytes(b"this is not a database" * 100)
    idx = LibraryIndex(p)
    assert idx.stats() == (0, 0, 0)
    assert (tmp_path / "i.damaged.sqlite").exists()


def test_results_are_limited_per_book(app, tmp_path):
    d = tmp_path / "b"
    d.mkdir()
    pdf_with(d / "x.pdf", [f"common word {i}" for i in range(30)])
    pdf_with(d / "y.pdf", ["common once"])
    idx = LibraryIndex(tmp_path / "i.sqlite")
    index_all(app, idx, [d])
    r = idx.search("common")
    assert len([x for x in r if x.path.endswith("x.pdf")]) == 4 and len(r) == 5
    pages = [x.page for x in r if x.path.endswith("x.pdf")]
    assert pages == sorted(pages)


def test_ebook_is_indexed(app, tmp_path):
    d = tmp_path / "b"
    d.mkdir()
    make_epub(d / "story.epub", 300)
    idx = LibraryIndex(tmp_path / "i.sqlite")
    index_all(app, idx, [d])
    r = idx.search("quick brown fox")
    assert r and r[0].reflow and r[0].pages > 3


# ------------------------------------------------------------------ the window
def reader(app, folder):
    rp = ReaderPage(SimpleNamespace(settings=SimpleNamespace(incognito=False, folder=str(folder))))
    rp.resize(1100, 700)
    rp.show()
    return rp


def wait_index(app, dlg):
    end = time.time() + 60
    while dlg.job.running and time.time() < end:
        app.processEvents()
    spin(app, 50)


def test_window_search_and_open_at_the_place(app, lib):
    rp = reader(app, lib)
    rp.show_library_search()
    dlg = rp._lib
    wait_index(app, dlg)
    assert "4 books searchable" in dlg.index_label.text() and "scanned" in dlg.index_label.text()
    dlg.edit.setText("inertia")
    dlg.run()
    rows = [dlg.list.item(i) for i in range(dlg.list.count())]
    res = [it for it in rows if it.data(Qt.UserRole)]
    assert len(res) == 1 and "1 result in 1 book" in dlg.status.text()
    dlg._activate(res[0])
    spin(app, 600)
    assert rp.doc.path.endswith("physics.pdf") and rp.view.current_page() == 1
    assert rp.find_edit.text() == "inertia" and len(rp.hits) == 1
    rp.shutdown()


def test_window_open_ebook_lands_on_a_match(app, tmp_path):
    d = tmp_path / "b"
    d.mkdir()
    body = "".join(f"<p>Paragraph {i}. The quick brown fox jumps. {'ZEBRA' if i == 350 else ''}</p>" for i in range(500))
    import zipfile
    base = make_epub(d / "story.epub", 1)
    with zipfile.ZipFile(base) as z:
        files = {n: z.read(n) for n in z.namelist()}
    files["c.xhtml"] = f'<html xmlns="http://www.w3.org/1999/xhtml"><head><title>c</title></head><body>{body}</body></html>'.encode()
    with zipfile.ZipFile(d / "story.epub", "w") as z:
        for n, b in files.items():
            z.writestr(n, b, zipfile.ZIP_STORED if n == "mimetype" else zipfile.ZIP_DEFLATED)
    rp = reader(app, d)
    rp.show_library_search()
    dlg = rp._lib
    wait_index(app, dlg)
    dlg.edit.setText("zebra")
    dlg.run()
    res = [dlg.list.item(i) for i in range(dlg.list.count()) if dlg.list.item(i).data(Qt.UserRole)]
    assert len(res) == 1
    rp.style.font = "Serif"                                    # the book now lays out differently from the index
    rp._style_changed(False)
    dlg._activate(res[0])
    spin(app, 800)
    assert rp.hits and rp.view.current_page() == rp.hits[0].page
    rp.shutdown()


def test_folders_are_remembered_and_look_settings_do_not_wipe_them(app, lib, tmp_path):
    rp = reader(app, lib)
    rp.show_library_search()
    dlg = rp._lib
    other = tmp_path / "other"
    other.mkdir()
    dlg.set_folders([str(lib), str(other)])
    rp.style.theme = "Sepia"
    rp._style_changed(False)
    assert rp.state.prefs["library_folders"] == [str(lib), str(other)] and rp.state.prefs["theme"] == "Sepia"
    from vidgrab.reader_state import ReaderState
    assert ReaderState().prefs["library_folders"] == [str(lib), str(other)]
    wait_index(app, dlg)
    rp.shutdown()


def test_no_folder_and_no_results_messages(app, tmp_path):
    rp = reader(app, tmp_path / "does-not-exist")
    rp.show_library_search()
    dlg = rp._lib
    dlg.edit.setText("anything")
    dlg.run()
    assert "Add a folder" in dlg.status.text() and dlg.list.count() == 0
    rp.shutdown()


def test_snippet_html_is_safe():
    h = snippet_html("a <script>x</script> " + MARK_A + "hit" + "\x03" + " &")
    assert "<script>" not in h and "<b " in h and "&amp;" in h
