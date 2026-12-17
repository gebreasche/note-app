"""Cut books by page range and merge files into one — built in, originals never changed.

Page lists are typed the way people write them: "1-5, 8, 12-20", "7-" (page 7 to the end), "-3" (the first three pages).
Work runs in a separate process (see books.run_child) so the window never freezes and Cancel is instant."""
import re
import tempfile
from pathlib import Path

from .media import MediaError, safe_name, unique_path

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp"}
MERGE_TARGETS = {"PDF": "pdf", "EPUB": "epub", "Word (DOCX)": "docx", "Plain text (TXT)": "txt"}
CUT_MODES = ["Keep these pages", "Remove these pages", "Split into one file per range", "Split every N pages",
             "Split at each chapter (bookmarks)"]


def parse_ranges(text, n):
    """'1-5, 8, 12-' -> [(0, 4), (7, 7), (11, n-1)]  (0-based, inclusive).  Raises MediaError with a plain message."""
    text = (text or "").strip()
    if not text:
        raise MediaError("Type the pages you want, for example 1-5, 8, 12-20.")
    text = re.sub(r"\s*([-\u2013\u2014])\s*", r"\1", text)             # "3 - 5" means 3-5
    out = []
    for part in re.split(r"[,;\s]+", text):
        if not part:
            continue
        m = re.fullmatch(r"(\d*)\s*[-\u2013\u2014]\s*(\d*)", part)
        if m and (m.group(1) or m.group(2)):
            a = int(m.group(1)) if m.group(1) else 1
            b = int(m.group(2)) if m.group(2) else n
        elif part.isdigit():
            a = b = int(part)
        else:
            raise MediaError(f"“{part}” is not a page number or a range like 3-7.")
        if a < 1 or b < 1:
            raise MediaError("Page numbers start at 1.")
        if a > n:
            raise MediaError(f"This book has only {n} page{'s' if n != 1 else ''}; “{part}” is past the end.")
        if b < a:
            raise MediaError(f"“{part}” goes backwards: write it as {b}-{a}.")
        out.append((a - 1, min(b, n) - 1))
    if not out:
        raise MediaError("Type the pages you want, for example 1-5, 8, 12-20.")
    return out


def pages_of(ranges):
    seen, pages = set(), []
    for a, b in ranges:
        for p in range(a, b + 1):
            if p not in seen:
                seen.add(p)
                pages.append(p)
    return pages


def _progress(q, frac, text=""):
    if q is not None:
        q.put(("p", frac, text))


def _pdf_of(src, tmpdir, q, page_name="A5 (book)"):
    """The file as a PDF: PDFs as they are, pictures and other formats turned into PDF first."""
    import pymupdf
    p = Path(src)
    ext = p.suffix.lower()
    if ext == ".pdf":
        return str(p)
    dest = Path(tmpdir) / (safe_name(p.stem) + ".pdf")
    if ext in IMAGE_EXTS:
        d = pymupdf.open()
        img = pymupdf.open(str(p))
        d.insert_pdf(pymupdf.open("pdf", img.convert_to_pdf()))
        d.save(str(dest))
        return str(dest)
    if ext in (".epub", ".mobi", ".fb2", ".cbz", ".xps", ".txt", ".html", ".htm"):
        from .books import _open_doc
        doc = _open_doc(str(p), page_name)
        data = doc.convert_to_pdf()
        Path(dest).write_bytes(data)
        return str(dest)
    from . import docread, docwrite
    doc = docread.read_any(str(p))
    docwrite.write_pdf(doc, str(dest), page=page_name)
    return str(dest)


def _toc_for(src_doc, mapping):
    """Bookmarks of `src_doc` that point at kept pages, renumbered for the new file (mapping: old page -> new page)."""
    toc = []
    for lvl, title, page, *rest in src_doc.get_toc(simple=False):
        if page - 1 in mapping:
            entry = [lvl, title, mapping[page - 1] + 1]
            toc.append(entry)
    # a level can't jump by more than one
    fixed, last = [], 0
    for lvl, title, page in toc:
        lvl = min(lvl, last + 1) if fixed else 1
        fixed.append([lvl, title, page])
        last = lvl
    return fixed


def _write_pages(src_doc, pages, dest, title=None):
    import pymupdf
    out = pymupdf.open()
    mapping = {}
    for new, old in enumerate(pages):
        out.insert_pdf(src_doc, from_page=old, to_page=old, links=True, annots=True)
        mapping[old] = new
    toc = _toc_for(src_doc, mapping)
    try:
        if toc:
            out.set_toc(toc)
        md = dict(src_doc.metadata or {})
        if title:
            md["title"] = title
        out.set_metadata({k: v for k, v in md.items() if k in ("title", "author", "subject", "keywords")})
    except Exception:  # noqa: BLE001
        pass
    out.save(str(dest), garbage=3, deflate=True)
    out.close()


def _range_name(a, b):
    return f"pages {a + 1}-{b + 1}" if a != b else f"page {a + 1}"


def cut_book(src, out_dir, mode, ranges_text, every, page_name, q):
    """-> list of the files made."""
    import pymupdf
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = safe_name(Path(src).stem)
    _progress(q, 0.02, "Opening…")
    td_obj = tempfile.TemporaryDirectory(prefix="vg-cut-", ignore_cleanup_errors=True)
    with td_obj as td:
        doc = None
        pdf = _pdf_of(src, td, q, page_name)
        try:
            doc = pymupdf.open(pdf)
        except Exception:
            raise MediaError("This file can't be opened. It may be damaged or protected.")
        if doc.needs_pass:
            raise MediaError("This file is password-protected.")
        n = doc.page_count
        if n == 0:
            raise MediaError("This file has no pages.")
        made = []
        if mode == CUT_MODES[0]:
            ranges = parse_ranges(ranges_text, n)
            pages = pages_of(ranges)
            dest = unique_path(out_dir / f"{stem} (pages {_summary(ranges)}).pdf")
            _progress(q, 0.3, f"Copying {len(pages)} page{'s' if len(pages) != 1 else ''}…")
            _write_pages(doc, pages, dest)
            made.append(str(dest))
        elif mode == CUT_MODES[1]:
            ranges = parse_ranges(ranges_text, n)
            gone = set(pages_of(ranges))
            pages = [p for p in range(n) if p not in gone]
            if not pages:
                raise MediaError("That would remove every page.")
            dest = unique_path(out_dir / f"{stem} (without {_summary(ranges)}).pdf")
            _progress(q, 0.3, f"Keeping {len(pages)} page{'s' if len(pages) != 1 else ''}…")
            _write_pages(doc, pages, dest)
            made.append(str(dest))
        elif mode == CUT_MODES[2]:
            ranges = parse_ranges(ranges_text, n)
            for k, (a, b) in enumerate(ranges):
                dest = unique_path(out_dir / f"{stem} ({_range_name(a, b)}).pdf")
                _write_pages(doc, list(range(a, b + 1)), dest)
                made.append(str(dest))
                _progress(q, 0.1 + 0.85 * (k + 1) / len(ranges), f"File {k + 1} of {len(ranges)}")
        elif mode == CUT_MODES[3]:
            every = max(1, int(every))
            starts = list(range(0, n, every))
            for k, a in enumerate(starts):
                b = min(a + every, n) - 1
                dest = unique_path(out_dir / f"{stem} (part {k + 1}, {_range_name(a, b)}).pdf")
                _write_pages(doc, list(range(a, b + 1)), dest)
                made.append(str(dest))
                _progress(q, 0.1 + 0.85 * (k + 1) / len(starts), f"File {k + 1} of {len(starts)}")
        else:
            toc = [t for t in doc.get_toc() if t[0] == 1 and 1 <= t[2] <= n]
            if len(toc) < 2:
                raise MediaError("This book has no chapter bookmarks to split at. Use a page range instead.")
            starts = sorted({t[2] - 1 for t in toc})
            if starts[0] != 0:
                starts.insert(0, 0)
            titles = {}
            for t in toc:
                titles.setdefault(t[2] - 1, t[1])
            for k, a in enumerate(starts):
                b = (starts[k + 1] if k + 1 < len(starts) else n) - 1
                name = safe_name(titles.get(a, f"part {k + 1}"))[:60] or f"part {k + 1}"
                dest = unique_path(out_dir / f"{stem} - {k + 1:02d} {name}.pdf")
                _write_pages(doc, list(range(a, b + 1)), dest)
                made.append(str(dest))
                _progress(q, 0.1 + 0.85 * (k + 1) / len(starts), f"Chapter {k + 1} of {len(starts)}")
        doc.close()                                       # Windows can't delete the temp folder while it is open
    _progress(q, 1.0, "Done")
    return made


def _summary(ranges):
    s = ", ".join(f"{a + 1}-{b + 1}" if a != b else str(a + 1) for a, b in ranges)
    return s if len(s) <= 40 else s[:37] + "…"


def merge_files(files, dest, kind, page_name, bookmarks, q):
    """Join `files` (in the order given) into one file of `kind` (pdf | epub | docx | txt).  -> path."""
    import pymupdf
    if len(files) < 2:
        raise MediaError("Add at least two files to merge.")
    dest = Path(dest)
    if kind == "pdf":
        out = pymupdf.open()
        toc = []
        with tempfile.TemporaryDirectory(prefix="vg-merge-", ignore_cleanup_errors=True) as td:
            for k, f in enumerate(files):
                _progress(q, 0.9 * k / len(files), f"{k + 1} of {len(files)}: {Path(f).name}")
                pdf = _pdf_of(f, td, q, page_name)
                try:
                    d = pymupdf.open(pdf)
                except Exception:
                    raise MediaError(f"“{Path(f).name}” can't be opened. It may be damaged or protected.")
                if d.needs_pass:
                    raise MediaError(f"“{Path(f).name}” is password-protected.")
                if d.page_count == 0:
                    continue
                start = out.page_count
                out.insert_pdf(d, links=True, annots=True)
                if bookmarks:
                    toc.append([1, Path(f).stem, start + 1])
                for lvl, title, page, *rest in d.get_toc(simple=False):       # each file keeps its own bookmarks
                    toc.append([min(lvl + (1 if bookmarks else 0), 6), title, start + max(1, page)])
                d.close()
            if out.page_count == 0:
                raise MediaError("There is nothing to merge: the files have no pages.")
            if toc:
                fixed, last = [], 0
                for lvl, title, page in toc:
                    lvl = min(lvl, last + 1) if fixed else 1
                    fixed.append([lvl, title, min(page, out.page_count)])
                    last = lvl
                try:
                    out.set_toc(fixed)
                except Exception:  # noqa: BLE001
                    pass
            _progress(q, 0.95, "Saving…")
            out.save(str(dest), garbage=3, deflate=True)
            out.close()
        return str(dest)
    # the other targets: read every file into the document model and join them
    from . import docread, docwrite
    from .docmodel import Doc, Para, Rule, Run
    merged = Doc(title=dest.stem)
    for k, f in enumerate(files):
        _progress(q, 0.85 * k / len(files), f"{k + 1} of {len(files)}: {Path(f).name}")
        p = Path(f)
        if p.suffix.lower() in IMAGE_EXTS:
            from .docmodel import make_image
            im = make_image(p.read_bytes())
            if not im:
                raise MediaError(f"“{p.name}” is a picture that can't be read.")
            sub = Doc(blocks=[im])
        else:
            sub = docread.read_any(str(p))
        if k:
            merged.blocks.append(Rule(True))
        if bookmarks:
            merged.blocks.append(Para([Run(p.stem)], "h", 1))
            for b in sub.blocks:
                if isinstance(b, Para) and b.kind == "h":
                    b.level = min(b.level + 1, 6)
        merged.blocks.extend(sub.blocks)
    _progress(q, 0.9, "Writing…")
    docwrite.WRITERS[kind](merged, str(dest))
    return str(dest)


# ------------------------------------------------------------------ the calls the window makes
def run_cut(src, out_dir, mode, ranges_text, every, page_name, job):
    from .books import run_child
    return run_child("pdftools.cut_book", (str(src), str(out_dir), mode, ranges_text, every, page_name), job)


def run_merge(files, dest, kind, page_name, bookmarks, job):
    from .books import run_child
    dest = unique_path(Path(dest))
    try:
        return run_child("pdftools.merge_files", ([str(f) for f in files], str(dest), kind, page_name, bookmarks), job)
    except BaseException:
        Path(dest).unlink(missing_ok=True)
        Path(str(dest) + ".part").unlink(missing_ok=True)
        raise


def page_count(path):
    """Pages of a file for display (PDFs and other formats MuPDF opens), or None when unknown."""
    import pymupdf
    try:
        d = pymupdf.open(str(path))
        if d.needs_pass:
            return None
        if d.is_reflowable:
            d.layout(rect=pymupdf.paper_rect("a5"), fontsize=12)
        return d.page_count
    except Exception:  # noqa: BLE001
        return None
