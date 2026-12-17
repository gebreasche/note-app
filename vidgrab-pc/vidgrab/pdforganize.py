"""Page organiser engine: rotate, delete, reorder, duplicate and insert pages, then save a new PDF.

A working plan is a list of *items*, one per page shown on screen:
    {"src": 0, "page": 4, "rot": 90}            page 5 of the first source, turned 90° more
    {"src": -1, "page": 0, "rot": 0}            a blank page (src -1)
Sources are held in memory as bytes, so no file stays open and Windows can replace or delete the originals.
"""
import os
import tempfile
from pathlib import Path

from .media import MediaError
from .pdftools import IMAGE_EXTS, _pdf_of, safe_name, unique_path

BLANK = -1


def load_pdf_bytes(path, page_name="A5 (book)"):
    """The file as PDF bytes: PDFs as they are, pictures and other formats converted first."""
    import pymupdf
    p = Path(path)
    if not p.is_file():
        raise MediaError("That file can't be found.")
    try:
        if p.suffix.lower() == ".pdf":
            data = p.read_bytes()
        else:
            with tempfile.TemporaryDirectory(prefix="vg-org-", ignore_cleanup_errors=True) as td:
                data = Path(_pdf_of(str(p), td, None, page_name)).read_bytes()
        d = pymupdf.open("pdf", data)
    except MediaError:
        raise
    except Exception:  # noqa: BLE001
        raise MediaError(f"“{p.name}” can't be opened. It may be damaged or not a supported file.")
    try:
        if d.needs_pass:
            raise MediaError(f"“{p.name}” is password-protected. Open it in 🔒 Protect & redact first and save a copy without the password.")
        if d.page_count == 0:
            raise MediaError(f"“{p.name}” has no pages.")
    finally:
        d.close()
    return data


def page_sizes(data):
    """-> [(width, height, rotation)] of every page of the PDF bytes."""
    import pymupdf
    d = pymupdf.open("pdf", data)
    try:
        return [(pg.rect.width, pg.rect.height, pg.rotation) for pg in d]
    finally:
        d.close()


def render_thumb(data, page, width=140):
    """PNG bytes of one page, `width` pixels wide (already includes the page's own rotation)."""
    import pymupdf
    d = pymupdf.open("pdf", data)
    try:
        pg = d[page]
        zoom = width / max(1.0, pg.rect.width)
        pix = pg.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        return pix.tobytes("png")
    finally:
        d.close()


def build(sources, items, dest, keep_bookmarks=True, progress=None):
    """Write the planned pages to `dest` (a new PDF).  -> dest.

    `sources` are PDF byte strings.  Bookmarks and metadata of the first source are kept for the pages that survive.
    """
    import pymupdf
    if not items:
        raise MediaError("There are no pages left to save.")
    docs = [pymupdf.open("pdf", s) for s in sources]
    out = pymupdf.open()
    try:
        mapping = {}                                  # old page of source 0 -> first new page showing it
        last = (595.0, 842.0)                         # blank pages copy the size of the page before them
        for new, it in enumerate(items):
            if progress and new % 10 == 0:
                progress(0.9 * new / len(items), f"Page {new + 1} of {len(items)}")
            if it["src"] == BLANK:
                out.new_page(-1, width=last[0], height=last[1])
                continue
            if not 0 <= it["src"] < len(docs) or not 0 <= it["page"] < docs[it["src"]].page_count:
                raise MediaError("A page in the plan no longer exists.")
            src = docs[it["src"]]
            out.insert_pdf(src, from_page=it["page"], to_page=it["page"], links=True, annots=True)
            pg = out[new]
            pg.set_rotation((pg.rotation + int(it.get("rot", 0))) % 360)
            last = (pg.rect.width, pg.rect.height)
            if it["src"] == 0:
                mapping.setdefault(it["page"], new)
        try:
            if keep_bookmarks and docs:
                toc = []
                for lvl, title, page, *rest in docs[0].get_toc(simple=False):
                    if page - 1 in mapping:
                        toc.append([lvl, title, mapping[page - 1] + 1])
                fixed, prev = [], 0
                for lvl, title, page in toc:              # levels may only grow by one
                    lvl = min(lvl, prev + 1) if fixed else 1
                    fixed.append([lvl, title, page])
                    prev = lvl
                if fixed:
                    out.set_toc(fixed)
            md = {k: v for k, v in (docs[0].metadata or {}).items() if k in ("title", "author", "subject", "keywords")}
            out.set_metadata(md)
        except Exception:  # noqa: BLE001
            pass
        if progress:
            progress(0.95, "Saving…")
        dest = Path(dest)
        tmp = dest.with_name(dest.name + ".part")
        out.save(str(tmp), garbage=3, deflate=True)
    finally:
        out.close()
        for d in docs:
            d.close()
    os.replace(tmp, dest)
    return str(dest)


def default_name(path, suffix="edited"):
    p = Path(path)
    return f"{safe_name(p.stem)} ({suffix}).pdf"


__all__ = ["BLANK", "IMAGE_EXTS", "build", "default_name", "load_pdf_bytes", "page_sizes", "render_thumb", "unique_path"]
