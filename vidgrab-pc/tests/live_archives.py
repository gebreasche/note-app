"""CI-only: unpack real RAR / 7z / tar comics with the tar.exe that Windows ships with, and read them."""
import io
import os
import struct
import sys
import tarfile
import tempfile
import zlib
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
tmp = Path(tempfile.mkdtemp())
os.environ["VIDGRAB_STATE_DIR"] = str(tmp / "state")
import pymupdf  # noqa: E402

from vidgrab import reader_convert as rc  # noqa: E402
from vidgrab.reader_doc import BookDoc  # noqa: E402


def page_png(n):
    d = pymupdf.open()
    pg = d.new_page(width=300, height=420)
    pg.insert_text((30, 60), f"Comic page {n}", fontsize=24)
    return pg.get_pixmap(dpi=72).tobytes("png")


def make_rar4(path, files):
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


def main():
    bad = []
    print("tool:", rc.archive_tool())
    make_rar4(tmp / "c.cbr", [("p10.png", page_png(10)), ("p2.png", page_png(2)), ("p1.png", page_png(1))])
    import py7zr
    src = tmp / "src"
    src.mkdir()
    for n in (3, 1, 2):
        (src / f"{n:03d}.png").write_bytes(page_png(n))
    with py7zr.SevenZipFile(tmp / "c.cb7", "w") as z:
        z.writeall(src, "")
    with tarfile.open(tmp / "c.cbt", "w") as t:
        for n in (2, 1):
            data = page_png(n)
            ti = tarfile.TarInfo(f"{n}.png")
            ti.size = len(data)
            t.addfile(ti, io.BytesIO(data))
    for name, pages in (("c.cbr", 3), ("c.cb7", 3), ("c.cbt", 2)):
        try:
            d = BookDoc(tmp / name)
            ok = d.page_count == pages
            print("OK " if ok else "BAD", name, "pages:", d.page_count)
            bad += [] if ok else [name]
        except Exception as e:  # noqa: BLE001
            print("FAIL", name, type(e).__name__, e)
            bad.append(name)
    print("PASSED" if not bad else f"PROBLEMS: {bad}")
    sys.exit(1 if bad else 0)


main()
