"""CI-only: installs Calibre the way the app does and converts a real book to every format."""
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vidgrab import books  # noqa: E402
from vidgrab.media import Job  # noqa: E402


def main():
    tmp = Path(tempfile.mkdtemp())
    epub = tmp / "pg1342.epub"
    urllib.request.urlretrieve("https://www.gutenberg.org/ebooks/1342.epub.images", epub)
    print("book:", epub.stat().st_size, "bytes")
    exe = books.calibre_exe() or books.install_calibre(Job(lambda f, t: None))
    print("calibre:", exe)
    bad = []
    for label in ("MOBI (Kindle)", "AZW3 (Kindle)", "Word (DOCX)", "PDF", "Plain text (TXT)", "FictionBook (FB2)",
                  "Rich text (RTF)"):
        try:
            out = books.convert_book(epub, tmp / "out", label, Job())
            ok = out.stat().st_size > 1000
            print("OK " if ok else "BAD", label, out.name, out.stat().st_size)
            bad += [] if ok else [label]
        except Exception as e:  # noqa: BLE001
            print("FAIL", label, e)
            bad.append(label)
    # Calibre output read back by the built-in engine, and a chain conversion
    docx = next((tmp / "out").glob("*.docx"))
    try:
        out = books.convert_book(docx, tmp / "out", "Web page (HTML)", Job())
        print("OK  chain DOCX->HTML", out.stat().st_size)
    except Exception as e:  # noqa: BLE001
        print("FAIL chain", e)
        bad.append("chain")
    # the reader opens the Kindle/other formats Calibre made (read back through Calibre -> EPUB)
    try:
        from vidgrab.reader_doc import BookDoc
        for f in sorted((tmp / "out").glob("*.azw3")):
            d = BookDoc(f)
            ok = d.page_count > 10 and "Elizabeth" in " ".join(d.page_text(i) for i in range(min(d.page_count, 30)))
            print("OK " if ok else "BAD", "reader opens", f.name, "pages:", d.page_count)
            bad += [] if ok else ["reader-azw3"]
    except Exception as e:  # noqa: BLE001
        print("FAIL reader azw3", type(e).__name__, e)
        bad.append("reader-azw3")
    print("PASSED" if not bad else f"PROBLEMS: {bad}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
