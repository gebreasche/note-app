import io
import os
import struct
import subprocess
import zipfile
import zlib
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest

from vidgrab import reader_convert as rc
from vidgrab.helpers import HelperNeeded
from vidgrab.media import MediaError
from vidgrab.reader_doc import READER_FILTER, BookDoc

needs_tool = pytest.mark.skipif(rc.archive_tool() is None, reason="no bsdtar/tar.exe/7z here")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDGRAB_STATE_DIR", str(tmp_path / "State"))
    monkeypatch.setenv("VIDGRAB_NOTES_DIR", str(tmp_path / "Notes"))
    monkeypatch.setenv("VIDGRAB_HELPERS_DIR", str(tmp_path / "helpers"))


def page_png(n, w=300, h=420):
    d = pymupdf.open()
    pg = d.new_page(width=w, height=h)
    pg.insert_text((30, 60), f"Comic page {n}", fontsize=24)
    return pg.get_pixmap(dpi=72).tobytes("png")


def make_rar4(path, files):
    """A minimal RAR 4 archive with stored (uncompressed) files, written by hand."""
    out = b"Rar!\x1a\x07\x00"

    def block(typ, flags, body, add=None):
        size = 7 + len(body) + (4 if add is not None else 0)
        head = struct.pack("<BHH", typ, flags | (0x8000 if add is not None else 0), size)
        if add is not None:
            head += struct.pack("<I", add)
        head += body
        return struct.pack("<H", zlib.crc32(head) & 0xFFFF) + head

    out += block(0x73, 0, b"\x00\x00\x00\x00\x00\x00")
    for name, data in files:
        nm = name.encode()
        body = struct.pack("<IBIIBBHI", len(data), 3, zlib.crc32(data) & 0xFFFFFFFF, 0x5A210000, 20, 0x30, len(nm), 0x20)
        out += block(0x74, 0, body + nm, add=len(data)) + data
    Path(path).write_bytes(out)


def test_filter_and_extensions():
    for e in (".cbr", ".cb7", ".cbt", ".azw3", ".pdb", ".lit", ".cbz"):
        assert "*" + e in READER_FILTER


def test_cbt_needs_no_tool(tmp_path, monkeypatch):
    import tarfile
    monkeypatch.setattr(rc, "archive_tool", lambda: None)
    p = tmp_path / "c.cbt"
    with tarfile.open(p, "w") as t:
        for n in (10, 2, 1):
            data = page_png(n)
            ti = tarfile.TarInfo(f"issue/{n}.png")
            ti.size = len(data)
            t.addfile(ti, io.BytesIO(data))
    d = BookDoc(p)
    assert d.page_count == 3 and not d.reflowable
    assert tuple(d.page_sizes()[0]) == (300.0, 420.0)
    assert d.path == str(p)


@needs_tool
def test_cbr_is_unpacked_in_natural_page_order(tmp_path):
    p = tmp_path / "c.cbr"
    make_rar4(p, [("page10.png", page_png(10)), ("page2.png", page_png(2)), ("page1.png", page_png(1)),
                  ("notes.txt", b"not a picture")])
    d = BookDoc(p)
    assert d.page_count == 3                                    # the text file is not a page
    assert [d.doc[i].get_images() != [] for i in range(3)] == [True, True, True]
    # order check through the pictures themselves: page 1, 2, 10 -> sizes are identical, so read the stored names
    z = zipfile.ZipFile(next(rc.cache_dir().glob("*.cbz")))
    assert z.namelist() == ["00001.png", "00002.png", "00003.png"]
    assert z.read("00001.png") == page_png(1) and z.read("00003.png") == page_png(10)
    cached = next(rc.cache_dir().glob("*.cbz"))
    t0 = cached.stat().st_mtime_ns
    BookDoc(p)
    assert cached.stat().st_mtime_ns == t0                      # converted once


@needs_tool
def test_cb7_is_unpacked(tmp_path):
    if not Path("/usr/bin/7z").exists() and not rc.shutil.which("7z"):
        pytest.skip("no 7z to build the test archive")
    src = tmp_path / "src"
    src.mkdir()
    for n in (3, 1, 2):
        (src / f"{n:03d}.png").write_bytes(page_png(n))
    p = tmp_path / "c.cb7"
    subprocess.run([rc.shutil.which("7z"), "a", str(p), str(src / "*"), "-bso0"], check=True, capture_output=True)
    d = BookDoc(p)
    assert d.page_count == 3


@needs_tool
def test_damaged_and_empty_archives_say_so(tmp_path):
    bad = tmp_path / "bad.cbr"
    bad.write_bytes(b"this is not a rar file at all")
    with pytest.raises(MediaError, match="could not be unpacked"):
        BookDoc(bad)
    empty = tmp_path / "empty.cbr"
    make_rar4(empty, [("readme.txt", b"hello")])
    with pytest.raises(MediaError, match="no pictures"):
        BookDoc(empty)
    assert not list(rc.cache_dir().glob("*.cbz"))


def test_no_tool_gives_a_clear_message(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "archive_tool", lambda: None)
    p = tmp_path / "c.cbr"
    p.write_bytes(b"Rar!")
    with pytest.raises(MediaError, match="7-Zip"):
        BookDoc(p)


def test_nothing_outside_the_work_folder_is_used(tmp_path, monkeypatch):
    """A tool that (wrongly) leaves a link pointing outside must not pull that file into the comic."""
    secret = tmp_path / "secret.png"
    secret.write_bytes(page_png(99))
    calls = {}

    def fake_run(cmd, **k):
        work = Path(cmd[cmd.index("-C") + 1])
        (work / "ok.png").write_bytes(page_png(1))
        try:
            (work / "link.png").symlink_to(secret)
        except OSError:
            pass
        calls["done"] = True
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(rc, "archive_tool", lambda: ("tar", "/fake/tar"))
    monkeypatch.setattr(rc.subprocess, "run", fake_run)
    p = tmp_path / "x.cbr"
    p.write_bytes(b"Rar!")
    cbz = Path(rc.convert_for_reading(p))
    names = zipfile.ZipFile(cbz).namelist()
    assert names == ["00001.png"]


# ------------------------------------------------------------------ e-book formats through Calibre
def test_azw3_needs_calibre_then_converts(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "_calibre", lambda: None)
    f = tmp_path / "b.azw3"
    f.write_bytes(b"BOOKMOBI")
    with pytest.raises(HelperNeeded) as e:
        BookDoc(f)
    assert e.value.key == "calibre" and "Calibre" in str(e.value)
    seen = {}

    def fake_run(cmd, **k):
        seen["cmd"] = cmd
        with zipfile.ZipFile(cmd[2], "w") as z:
            z.writestr("mimetype", "application/epub+zip")
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

    monkeypatch.setattr(rc, "_calibre", lambda: "/fake/ebook-convert")
    monkeypatch.setattr(rc.subprocess, "run", fake_run)
    out = rc.convert_for_reading(f)
    assert out.endswith(".epub") and seen["cmd"][:2] == ["/fake/ebook-convert", str(f)]


def test_drm_book_is_refused_with_the_reason(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "_calibre", lambda: "/fake/ebook-convert")
    monkeypatch.setattr(rc.subprocess, "run", lambda cmd, **k: SimpleNamespace(
        returncode=1, stdout=b"", stderr=b"calibre.ebooks.DRMError: book.azw is protected by DRM"))
    f = tmp_path / "book.azw"
    f.write_bytes(b"x")
    with pytest.raises(MediaError, match="copy-protected"):
        BookDoc(f)
    assert not list(rc.cache_dir().glob("*.epub"))


# ------------------------------------------------------------------ DjVu
import shutil as _sh

needs_djvu = pytest.mark.skipif(_sh.which("ddjvu") is None or _sh.which("cjb2") is None, reason="no DjVuLibre here")


def make_djvu(path, n=1):
    """A real DjVu file: a black-and-white page made with DjVuLibre's own encoder."""
    pbm = Path(path).with_suffix(".pbm")
    w, h = 200, 120
    rows = [bytes((0xFF if (x // 16 + y // 16) % 2 else 0) for x in range(w // 8)) for y in range(h)]
    pbm.write_bytes(b"P4\n%d %d\n" % (w, h) + b"".join(rows))
    subprocess.run(["cjb2", str(pbm), str(path)], check=True, capture_output=True)
    pbm.unlink()


def test_djvu_is_listed():
    assert ".djvu" in rc.CONVERT_EXTS and "*.djvu" in READER_FILTER


def test_djvu_without_helper_asks_for_it(tmp_path, monkeypatch):
    f = tmp_path / "a.djvu"
    f.write_bytes(b"AT&TFORM")
    monkeypatch.setattr("vidgrab.helpers.find_djvulibre", lambda: None)
    with pytest.raises(HelperNeeded) as e:
        rc.convert_for_reading(f)
    assert e.value.key == "djvulibre"


@needs_djvu
def test_djvu_opens_in_the_reader(tmp_path):
    f = tmp_path / "scan.djvu"
    make_djvu(f)
    d = BookDoc(str(f))
    try:
        assert d.page_count == 1
        assert d.path == str(f)
    finally:
        d.close()


@needs_djvu
def test_broken_djvu_gives_a_clear_message(tmp_path):
    f = tmp_path / "bad.djvu"
    f.write_bytes(b"not a djvu")
    with pytest.raises(MediaError):
        rc.convert_for_reading(f)


# ------------------------------------------------------------------ code viewer
def test_code_files_open_with_line_numbers(tmp_path):
    f = tmp_path / "a.py"
    f.write_text("import os\n\ndef hello(name):\n    print('hi ' + name)\n", encoding="utf-8")
    d = BookDoc(str(f))
    try:
        t = d.page_text(0)
        assert "def hello(name):" in t and "print('hi ' + name)" in t
        assert t.split("\n")[0].strip() == "1  import os"
        assert d.path == str(f) and ".py" in READER_FILTER
    finally:
        d.close()


def test_code_file_encodings_and_binary(tmp_path):
    f = tmp_path / "w.json"
    f.write_bytes('{"a": "ጤና ይስጥልኝ"}'.encode("utf-16"))
    d = BookDoc(str(f))
    try:
        assert "ጤና" in d.page_text(0)
    finally:
        d.close()
    b = tmp_path / "bin.py"
    b.write_bytes(b"\x00\x01\x02" * 100)
    with pytest.raises(MediaError):
        BookDoc(str(b))


def test_plain_data_logs_work_without_colouring(tmp_path):
    f = tmp_path / "x.log"
    f.write_text("2026-01-01 start\n2026-01-02 end\n", encoding="utf-8")
    d = BookDoc(str(f))
    try:
        assert "2026-01-02 end" in d.page_text(0)
    finally:
        d.close()


def test_code_ignores_the_ebook_font_and_wraps_long_lines(tmp_path):
    from vidgrab.reader_style import ReaderStyle
    f = tmp_path / "long.js"
    f.write_text("const x = '" + "word " * 60 + "';\nlet y = 2;\n", encoding="utf-8")
    st = ReaderStyle()
    st.font = [k for k in ("Serif", "Georgia") if k in __import__("vidgrab.reader_style", fromlist=["FONTS"]).FONTS][0]
    d = BookDoc(str(f), css=st.css())
    try:
        assert d.css == ""
        words = d.page_words(0)
        assert max(w[2] for w in words) < 430            # nothing runs off the page
        assert "let y = 2;" in d.page_text(0)
    finally:
        d.close()
