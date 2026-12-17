"""Run on the Windows build machine: the built-in readers/converters on real files, with the output looked at."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pymupdf

from vidgrab import books, docread, docmodel as M, pdftools
from vidgrab.media import Job

DATA = Path(__file__).parent / "data"
ok = True


def check(label, cond):
    global ok
    print(("PASS " if cond else "FAIL ") + label)
    ok = ok and bool(cond)


if __name__ == "__main__":
    for ext in ("docx", "doc", "rtf", "odt", "xlsx", "xls", "ods", "pptx", "ppt", "odp"):
        try:
            t = M.to_text(docread.read_document(DATA / f"sample.{ext}"))
            check(f"read .{ext}", any(w in t for w in ("Quarterly", "Month", "Welcome")))
        except Exception as e:  # noqa: BLE001
            check(f"read .{ext} ({type(e).__name__}: {e})", False)
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        for target in ("EPUB", "PDF", "Word (DOCX)", "Markdown (MD)", "Plain text (TXT)"):
            try:
                out = books.convert_book(DATA / "sample.doc", td, target, Job())
                check(f"doc -> {target} ({out.stat().st_size} bytes)", out.stat().st_size > 200)
            except Exception as e:  # noqa: BLE001
                check(f"doc -> {target} ({type(e).__name__}: {e})", False)
        pdf = books.convert_book(DATA / "sample.docx", td, "PDF", Job())
        d = pymupdf.open(str(pdf))
        check("docx -> pdf text", "Quarterly Report" in d[0].get_text() and "ሰላም" in d[0].get_text())
        d[0].get_pixmap(dpi=60).save(str(td / "p.png"))
        cut = pdftools.run_cut(pdf, td / "cut", pdftools.CUT_MODES[0], "1", 1, "A5 (book)", Job())
        check("cut page 1", pymupdf.open(cut[0]).page_count == 1)
        merged = pdftools.run_merge([pdf, DATA / "sample.pptx"], td / "m.pdf", "pdf", "A5 (book)", True, Job())
        check("merge pdf + pptx", pymupdf.open(merged).page_count >= 2)
    print("DOCS OK" if ok else "DOCS FAILED")
    sys.exit(0 if ok else 1)
