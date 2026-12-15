"""CI-only: downloads LibreOffice the way the app does (helpers.install_libreoffice), then converts and reads real files."""
import os
import sys
import tempfile
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
tmp = Path(tempfile.mkdtemp())
os.environ["VIDGRAB_HELPERS_DIR"] = str(tmp / "helpers")
os.environ["VIDGRAB_STATE_DIR"] = str(tmp / "state")
from vidgrab import helpers  # noqa: E402
from vidgrab.media import Job  # noqa: E402
from vidgrab.reader_doc import BookDoc  # noqa: E402


def main():
    bad = []
    t0 = time.time()
    last = [0]

    def prog(f, t):
        if int(f * 20) != last[0]:
            last[0] = int(f * 20)
            print(f"  {f:4.0%} {t}", flush=True)

    url = helpers.libreoffice_url()
    print("url:", url, flush=True)
    exe = helpers.install_libreoffice(Job(prog))
    print("soffice:", exe, f"({time.time() - t0:.0f}s)", "size:", helpers.status("libreoffice")[2] // 1048576, "MB")
    # real files in the formats we promise
    import docx
    import openpyxl
    import pptx
    d = docx.Document()
    d.add_heading("Quarterly letter", 1)
    d.add_paragraph("The quick brown fox. ሰላም ዓለም። አማርኛ ቋንቋ ነው።")
    d.save(tmp / "a.docx")
    wb = openpyxl.Workbook()
    for i in range(30):
        wb.active.append([f"item {i}", i, i * 1.5])
    wb.save(tmp / "t.xlsx")
    p = pptx.Presentation()
    p.slides.add_slide(p.slide_layouts[0]).shapes.title.text = "Slide about gravity"
    p.save(tmp / "s.pptx")
    (tmp / "r.rtf").write_text(r"{\rtf1\ansi A plain RTF letter about gravity.\par Second paragraph.}")
    import subprocess
    for src, ext in ((tmp / "a.docx", "odt"), (tmp / "a.docx", "doc"), (tmp / "s.pptx", "odp"), (tmp / "t.xlsx", "ods")):
        subprocess.run([exe, "--headless", "--convert-to", ext, "--outdir", str(tmp / "mk"), str(src)],
                       capture_output=True, timeout=300)
    cases = [("r.rtf", "gravity", tmp), ("t.xlsx", "item 5", tmp), ("s.pptx", "gravity", tmp), ("a.docx", "Quarterly", tmp),
             ("a.odt", "Quarterly", tmp / "mk"), ("a.doc", "Quarterly", tmp / "mk"), ("s.odp", "gravity", tmp / "mk"),
             ("t.ods", "item 5", tmp / "mk")]
    for name, needle, folder in cases:
        path = folder / name
        try:
            t1 = time.time()
            doc = BookDoc(path)
            text = " ".join(doc.page_text(i) for i in range(min(doc.page_count, 4)))
            ok = needle in text
            print("OK " if ok else "BAD", name, f"pages={doc.page_count} reflow={doc.reflowable} {time.time() - t1:.1f}s")
            if not ok:
                print("   text:", repr(text[:200]))
                bad.append(name)
        except Exception as e:  # noqa: BLE001
            print("FAIL", name, type(e).__name__, e)
            bad.append(name)
    print("PASSED" if not bad else f"PROBLEMS: {bad}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
