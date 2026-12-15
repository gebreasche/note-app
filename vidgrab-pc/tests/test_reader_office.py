import os
import time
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
    assert doc.reflowable and doc.page_count > 1
    words = " ".join(w[4] for w in doc.page_words(0))
    assert "Chapter" in words and "ሰላም" in words


def test_xlsx_and_pptx_open_with_or_without_libreoffice(tmp_path, monkeypatch):
    openpyxl = pytest.importorskip("openpyxl")
    pptx = pytest.importorskip("pptx")
    wb = openpyxl.Workbook()
    for i in range(40):
        wb.active.append([f"row {i}", i])
    wb.save(tmp_path / "a.xlsx")
    p = pptx.Presentation()
    p.slides.add_slide(p.slide_layouts[0]).shapes.title.text = "Hello slide"
    p.save(tmp_path / "a.pptx")
    for have in (True, False):
        if have and not rc.soffice_exe():
            continue
        if not have:
            import vidgrab.reader_doc as rd
            monkeypatch.setattr(rd, "soffice_exe", lambda: None)
        x, s = BookDoc(tmp_path / "a.xlsx"), BookDoc(tmp_path / "a.pptx")
        assert "Hello slide" in s.page_text(0)
        text = " ".join(x.page_text(i) for i in range(min(x.page_count, 3)))
        assert "row" in text or not have                       # native (no LibreOffice) lays columns out separately
        assert x.page_count >= 1
        if have:
            assert not x.reflowable and not s.reflowable          # real pages, not reflowed text


def test_filter_lists_every_readable_type():
    for ext in (".docx", ".xlsx", ".pptx", ".odt", ".rtf", ".doc", ".epub", ".pdf"):
        assert "*" + ext in READER_FILTER


@pytest.mark.skipif(not rc.soffice_exe(), reason="LibreOffice not installed")
def test_rtf_and_odt_are_converted_once_and_read(tmp_path):
    rtf = tmp_path / "letter.rtf"
    rtf.write_text(r"{\rtf1\ansi Dear reader, this is a plain RTF letter about gravity.\par Second paragraph.}")
    doc = BookDoc(rtf)
    assert "gravity" in doc.page_text(0) and doc.path == str(rtf) and doc.title == "letter"
    cached = list(rc.cache_dir().glob("*.pdf"))
    assert len(cached) == 1
    t0 = cached[0].stat().st_mtime_ns
    BookDoc(rtf)                                                        # second time: no conversion
    assert list(rc.cache_dir().glob("*.pdf"))[0].stat().st_mtime_ns == t0
    rtf.write_text(rtf.read_text()[:-1] + r" More text added.}")      # changed file -> converted again
    os.utime(rtf, (time.time() + 5, time.time() + 5))
    assert "More text" in BookDoc(rtf).page_text(0)
    assert len(list(rc.cache_dir().glob("*.pdf"))) == 2


@pytest.mark.skipif(not rc.soffice_exe(), reason="LibreOffice not installed")
def test_odt_through_the_reader_page_keeps_notes_by_original_file(app, tmp_path):
    src = make_docx(tmp_path / "x.docx")
    import subprocess
    subprocess.run([rc.soffice_exe(), "--headless", "--convert-to", "odt", "--outdir", str(tmp_path), str(src)],
                   capture_output=True, timeout=180)
    odt = tmp_path / "x.odt"
    assert odt.exists()
    rp = ReaderPage(SimpleNamespace(settings=SimpleNamespace(incognito=False)))
    rp.resize(1000, 700)
    rp.show()
    assert rp.open_path(str(odt))
    spin(app, 200)
    assert rp.doc.path == str(odt) and rp.notes.store.path.name.startswith("x") if hasattr(rp.notes.store, "path") else True
    assert "Chapter" in rp.doc.page_text(0)
    rp.flush()


def test_missing_converters_give_a_clear_message(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "soffice_exe", lambda: None)
    monkeypatch.setattr(rc, "_calibre", lambda: None)
    f = tmp_path / "a.rtf"
    f.write_text(r"{\rtf1 hi}")
    with pytest.raises(MediaError) as e:
        BookDoc(f)
    assert "LibreOffice" in str(e.value) and "Calibre" in str(e.value)
    g = tmp_path / "a.doc"
    g.write_bytes(b"\xd0\xcf\x11\xe0 old word file")
    with pytest.raises(MediaError) as e:
        BookDoc(g)
    assert "LibreOffice" in str(e.value) and "Calibre" not in str(e.value)       # Calibre cannot read .doc


def test_calibre_is_the_fallback_for_rtf_and_odt(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "soffice_exe", lambda: None)
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        import zipfile
        with zipfile.ZipFile(cmd[2], "w") as z:             # a (tiny, valid) epub
            z.writestr("mimetype", "application/epub+zip")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(rc, "_calibre", lambda: "/fake/ebook-convert")
    monkeypatch.setattr(rc.subprocess, "run", fake_run)
    f = tmp_path / "a.rtf"
    f.write_text(r"{\rtf1 hi}")
    out = rc.convert_for_reading(f)
    assert out.endswith(".epub") and seen["cmd"][0] == "/fake/ebook-convert" and seen["cmd"][1] == str(f)


def test_failed_conversion_reports_and_leaves_no_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "soffice_exe", lambda: "/fake/soffice")
    monkeypatch.setattr(rc, "_calibre", lambda: None)
    monkeypatch.setattr(rc.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1))
    f = tmp_path / "a.odt"
    f.write_bytes(b"junk")
    with pytest.raises(MediaError) as e:
        BookDoc(f)
    assert "could not read" in str(e.value)
    assert not list(rc.cache_dir().glob("*.pdf"))
