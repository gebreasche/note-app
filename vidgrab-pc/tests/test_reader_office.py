import os
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from vidgrab import reader_convert as rc
from vidgrab.media import MediaError
from vidgrab.reader_doc import READER_FILTER, BookDoc
from vidgrab.reader_gui import ReaderPage


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDGRAB_NOTES_DIR", str(tmp_path / "Notes"))
    monkeypatch.setenv("VIDGRAB_STATE_DIR", str(tmp_path / "State"))


def spin(app, ms=100):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.005)


DATA = Path(__file__).parent / "data"


def make_docx(path, n=60):
    docx = pytest.importorskip("docx")
    d = docx.Document()
    d.add_heading("Chapter One", 1)
    for i in range(n):
        d.add_paragraph(f"Paragraph {i} hello world ሰላም ዓለም " * 4)
    d.save(path)
    return path


def test_docx_xlsx_pptx_open_in_the_reader(tmp_path):
    doc = BookDoc(make_docx(tmp_path / "a.docx"))
    assert not doc.reflowable and doc.page_count >= 1        # Word files open as real pages
    words = " ".join(w[4] for w in doc.page_words(0))
    assert "Chapter" in words and "ሰላም" in words


def test_filter_lists_every_readable_type():
    for ext in (".docx", ".xlsx", ".pptx", ".odt", ".rtf", ".doc", ".epub", ".pdf"):
        assert "*" + ext in READER_FILTER


@pytest.mark.parametrize("name", ["sample.docx", "sample.doc", "sample.rtf", "sample.odt", "sample.xlsx", "sample.xls",
                                  "sample.ods", "sample.pptx", "sample.ppt", "sample.odp"])
def test_every_office_format_opens_with_no_helper(name):
    doc = BookDoc(DATA / name)
    assert doc.reflowable == (not name.endswith((".docx", ".rtf", ".odt", ".doc", ".xlsx", ".xls", ".ods", ".pptx", ".ppt", ".odp"))) and doc.page_count >= 1
    text = " ".join(doc.page_text(i) for i in range(doc.page_count))
    assert any(w in text for w in ("Quarterly", "Month", "Welcome"))
    assert doc.path == str(DATA / name) and doc.title == "sample"


def test_word_headings_become_the_contents_list():
    doc = BookDoc(DATA / "sample.docx")
    titles = [t[1] for t in doc.doc.get_toc()]
    assert titles == ["Quarterly Report", "Details"]


def test_slides_get_one_entry_each_and_sheets_show_as_tables():
    s = BookDoc(DATA / "sample.pptx")
    assert [t[1] for t in s.doc.get_toc()] == ["Slide 1: Welcome Slide", "Slide 2: Second Slide"]
    x = BookDoc(DATA / "sample.xlsx")
    txt = " ".join(x.page_text(i) for i in range(x.page_count))
    assert "Jan" in txt and "Feb" in txt and "Remember" in txt


def test_conversion_is_cached_and_redone_when_the_file_changes(tmp_path):
    rtf = tmp_path / "letter.rtf"
    rtf.write_text(r"{\rtf1\ansi Dear reader, this is a plain RTF letter about gravity.\par Second paragraph.}")
    doc = BookDoc(rtf)
    assert "gravity" in doc.page_text(0) and doc.path == str(rtf) and doc.title == "letter"
    cached = list(rc.cache_dir().glob("*.pdf"))
    assert len(cached) == 1
    t0 = cached[0].stat().st_mtime_ns
    BookDoc(rtf)                                                        # second time: nothing is redone
    assert list(rc.cache_dir().glob("*.pdf"))[0].stat().st_mtime_ns == t0
    rtf.write_text(rtf.read_text()[:-1] + r" More text added.}")      # changed file -> read again
    os.utime(rtf, (time.time() + 5, time.time() + 5))
    assert "More text" in BookDoc(rtf).page_text(0)
    assert len(list(rc.cache_dir().glob("*.pdf"))) == 2


def test_notes_belong_to_the_original_file(app, tmp_path):
    odt = tmp_path / "x.odt"
    odt.write_bytes((DATA / "sample.odt").read_bytes())
    rp = ReaderPage(SimpleNamespace(settings=SimpleNamespace(incognito=False)))
    rp.resize(1000, 700)
    rp.show()
    assert rp.open_path(str(odt))
    spin(app, 200)
    assert rp.doc.path == str(odt) and "Quarterly" in rp.doc.page_text(0)
    rp.flush()


def test_a_broken_file_reports_and_leaves_no_cache(tmp_path):
    for name, data in (("bad.docx", b"PK\x03\x04 not really"), ("bad.doc", b"\xd0\xcf\x11\xe0 old word file"), ("bad.xlsx", b"x")):
        f = tmp_path / name
        f.write_bytes(data)
        with pytest.raises(MediaError):
            BookDoc(f)
    assert not list(rc.cache_dir().glob("*.html"))


def test_password_protected_office_file_is_named_as_such(tmp_path):
    import olefile  # noqa: F401
    f = tmp_path / "locked.docx"
    import zipfile
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("EncryptedPackage", b"x")
        z.writestr("word/document.xml", "<x/>")
    with pytest.raises(MediaError, match="password"):
        BookDoc(f)
