"""Book conversion and compression — all built in, nothing to download.

Any readable file (PDF, EPUB, MOBI, FB2, DOCX, ODT, RTF, DOC, TXT, Markdown, HTML, XLSX, PPTX…) can be turned into EPUB, PDF,
DOCX, TXT, Markdown, HTML, FB2, RTF or CBZ.  PDF/EPUB/etc. -> PDF/TXT/HTML/CBZ use MuPDF directly; everything else goes
through VidGrab's own document model (docread / docwrite).
Heavy work runs in a separate process so the window stays responsive and Cancel works instantly.
"""
import io
import multiprocessing as mp
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from .media import Cancelled, Job, MediaError, fmt_hms, safe_name, unique_path
from .paths import CREATE_NO_WINDOW, IS_WINDOWS, data_dir

BOOK_EXTS = {".epub", ".mobi", ".fb2", ".fbz", ".pdf", ".txt", ".md", ".rtf", ".doc", ".docx", ".odt", ".htm", ".html", ".cbz", ".djvu",
             ".xps", ".xls", ".xlsx", ".ods", ".ppt", ".pptx", ".odp", ".wpd"}
BOOK_FILTER = "Books and documents (" + " ".join("*" + e for e in sorted(BOOK_EXTS)) + ");;All files (*)"

TARGETS = {  # label -> file extension
    "EPUB": "epub", "PDF": "pdf", "Word (DOCX)": "docx", "OpenDocument (ODT)": "odt", "Plain text (TXT)": "txt", "Markdown (MD)": "md",
    "Web page (HTML)": "html", "FictionBook (FB2)": "fb2", "Rich text (RTF)": "rtf", "Comic (CBZ)": "cbz",
}
BUILTIN_READ = {".pdf", ".epub", ".mobi", ".fb2", ".cbz", ".xps", ".txt", ".html", ".htm", ".xhtml"}
BUILTIN_WRITE = {"pdf", "txt", "html", "cbz"}
PAGE_SIZES = ["A5 (book)", "A4", "Letter", "A6 (small)"]
LEVELS = ["Light — best quality", "Balanced", "Small — smallest file"]
# (image max size px, JPEG quality, PDF dpi, PDF image dpi threshold)
LEVEL_SETTINGS = [(2000, 85, 220, 270), (1400, 70, 150, 190), (900, 52, 100, 130)]

def fmt_size(n):
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024


def plan(src_ext, target_ext):
    """-> 'builtin' (MuPDF does it directly) | 'doc' (through the document model) | None"""
    src_ext = src_ext.lower()
    if src_ext == ".djvu":
        return "doc"
    if target_ext in BUILTIN_WRITE and src_ext in BUILTIN_READ and not (src_ext == ".pdf" and target_ext == "pdf"):
        return "builtin"
    if target_ext in ("epub", "docx", "odt", "pdf", "txt", "md", "html", "fb2", "rtf"):
        return "doc"
    return None


# ------------------------------------------------------------ child process
def _child(name, args, q):
    try:
        if "." in name:                                   # "module.function" in another VidGrab module
            import importlib
            mod, fn = name.split(".", 1)
            res = getattr(importlib.import_module("vidgrab." + mod), fn)(*args, q)
        else:
            res = globals()[name](*args, q)
        q.put(("ok", res))
    except MediaError as e:
        q.put(("err", str(e)))
    except Exception as e:  # noqa: BLE001
        q.put(("err", f"{type(e).__name__}: {e}"))


def run_child(name, args, job: Job, base=0.0, span=1.0):
    """Run a module-level function in a separate process, relaying progress; honours job.cancel()."""
    ctx = mp.get_context("spawn")
    q = ctx.Queue()
    p = ctx.Process(target=_child, args=(name, args, q), daemon=True)
    p.start()
    result = None
    try:
        while True:
            if job.cancelled:
                raise Cancelled()
            try:
                kind, *rest = q.get(timeout=0.2)
            except queue.Empty:
                if not p.is_alive():
                    raise MediaError("The converter stopped unexpectedly (the file may be damaged or too large).")
                continue
            if kind == "p":
                job.report(base + span * rest[0], rest[1])
            elif kind == "err":
                raise MediaError(rest[0])
            elif kind == "ok":
                result = rest[0]
                break
    finally:
        if p.is_alive():
            p.terminate()
        p.join(3)
    return result


def _progress(q, frac, text=""):
    q.put(("p", frac, text))


# ------------------------------------------------------ built-in conversions
def _open_doc(path, page_name="A5 (book)"):
    import pymupdf
    try:
        doc = pymupdf.open(path)
    except Exception:
        raise MediaError("This book can't be opened. It may be damaged, or protected by DRM (copy protection), "
                         "which this app does not remove.")
    if doc.needs_pass:
        raise MediaError("This file is password-protected.")
    if doc.is_reflowable:
        size = {"A5": "a5", "A4": "a4", "LETTER": "letter", "A6": "a6"}[page_name.split()[0].upper()]
        doc.layout(rect=pymupdf.paper_rect(size), fontsize=12)
    return doc


def _convert_builtin(src, out, target, page_name, q):
    import pymupdf
    _progress(q, 0.02, "Opening…")
    doc = _open_doc(src, page_name)
    n = doc.page_count
    if target == "pdf":
        from .geez import NUMERALS
        if any(NUMERALS.search(pg.get_text("text")) for pg in doc):
            # the engine's own Ethiopic font lacks the Ge'ez numerals; the document route draws them with a font that has them
            doc.close()
            return _convert_doc(src, out, target, page_name, q)
        _progress(q, 0.3, "Building PDF…")
        data = doc.convert_to_pdf() if not doc.is_pdf else None
        if data is None:
            raise MediaError("This file is already a PDF.")
        Path(out).write_bytes(data)
    elif target == "txt":
        with open(out, "w", encoding="utf-8") as f:
            for i, pg in enumerate(doc):
                f.write(pg.get_text("text").rstrip() + "\n\n")
                if i % 5 == 0:
                    _progress(q, 0.05 + 0.93 * i / n, f"Page {i + 1} of {n}")
    elif target == "html":
        with open(out, "w", encoding="utf-8") as f:
            f.write('<!DOCTYPE html><html><head><meta charset="utf-8"><title>'
                    + safe_name(Path(src).stem) + "</title></head><body>\n")
            for i, pg in enumerate(doc):
                f.write(f'<div class="page" id="page{i + 1}">{pg.get_text("xhtml")}</div>\n')
                if i % 5 == 0:
                    _progress(q, 0.05 + 0.93 * i / n, f"Page {i + 1} of {n}")
            f.write("</body></html>")
    elif target == "cbz":
        with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
            for i, pg in enumerate(doc):
                pix = pg.get_pixmap(dpi=120)
                z.writestr(f"{i + 1:04d}.jpg", pix.tobytes("jpg", jpg_quality=80))
                _progress(q, 0.05 + 0.93 * (i + 1) / n, f"Page {i + 1} of {n}")
    else:
        raise MediaError(f"Cannot make {target.upper()} with the built-in converter.")
    return str(out)


# ------------------------------------------------------------ compression
def _shrink_image(data, maxdim, quality, quantize):
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(data))
        fmt = im.format
        if fmt not in ("JPEG", "PNG"):
            return data
        w, h = im.size
        scale = min(1.0, maxdim / max(w, h))
        if scale < 1:
            im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.LANCZOS)
        buf = io.BytesIO()
        if fmt == "JPEG":
            im.convert("RGB").save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
        else:
            if quantize and im.mode in ("RGB", "RGBA", "L"):
                im = im.convert("RGBA" if im.mode == "RGBA" else "RGB").quantize(256)
            im.save(buf, "PNG", optimize=True)
        out = buf.getvalue()
        return out if len(out) < len(data) else data
    except Exception:  # noqa: BLE001
        return data


def _compress_zip_images(src, out, level, q):
    """EPUB / CBZ: recompress the pictures inside, keep everything else untouched."""
    maxdim, quality, _, _ = LEVEL_SETTINGS[level]
    quant = level == 2
    with zipfile.ZipFile(src) as zin:
        infos = zin.infolist()
        # EPUB rule: "mimetype" must be the first entry and stored uncompressed
        infos.sort(key=lambda i: i.filename != "mimetype")
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zout:
            for n, info in enumerate(infos):
                data = zin.read(info.filename)
                if info.filename.lower().endswith((".jpg", ".jpeg", ".png")):
                    data = _shrink_image(data, maxdim, quality, quant)
                ctype = zipfile.ZIP_STORED if info.filename == "mimetype" else zipfile.ZIP_DEFLATED
                zout.writestr(zipfile.ZipInfo(info.filename, info.date_time), data, ctype)
                if n % 3 == 0:
                    _progress(q, (n + 1) / len(infos), f"{n + 1} of {len(infos)} files")
    return str(out)


def _compress_pdf(src, out, level, gray, q):
    import pymupdf
    _, quality, dpi, thr = LEVEL_SETTINGS[level]
    _progress(q, 0.05, "Opening…")
    doc = pymupdf.open(src)
    if doc.needs_pass:
        raise MediaError("This PDF is password-protected.")
    _progress(q, 0.15, "Shrinking pictures…")
    if hasattr(doc, "rewrite_images"):
        doc.rewrite_images(dpi_threshold=thr, dpi_target=dpi, quality=quality, set_to_gray=bool(gray))
    _progress(q, 0.7, "Optimizing…")
    try:
        doc.subset_fonts()
    except Exception:  # noqa: BLE001
        pass
    doc.save(out, garbage=4, deflate=True, deflate_images=True, deflate_fonts=True, clean=True, use_objstms=True)
    return str(out)


def _zip_file(src, out, q):
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.write(src, Path(src).name)
    return str(out)


def compress_book(src, out_dir, level, gray, job: Job):
    """-> (output path or None if it could not be made smaller, size before, size after)"""
    src = Path(src)
    ext = src.suffix.lower()
    before = src.stat().st_size
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if ext == ".pdf":
        out, fn, args = unique_path(out_dir / f"{src.stem} (smaller).pdf"), "_compress_pdf", (str(src),)
    elif ext in (".epub", ".cbz"):
        out, fn, args = unique_path(out_dir / f"{src.stem} (smaller){ext}"), "_compress_zip_images", (str(src),)
    else:
        out = unique_path(out_dir / f"{src.stem}.zip")
        try:
            run_child("_zip_file", (str(src), str(out)), job)
        except BaseException:
            _remove(out)
            raise
        return str(out), before, out.stat().st_size
    try:
        if fn == "_compress_pdf":
            run_child(fn, (*args, str(out), level, gray), job)
        else:
            run_child(fn, (*args, str(out), level), job)
    except BaseException:
        _remove(out)
        raise
    after = out.stat().st_size
    if after >= before:
        _remove(out)
        return None, before, before
    return str(out), before, after


def _remove(p):
    try:
        Path(p).unlink()
    except OSError:
        pass


# ------------------------------------------------------------------ own document engine
def _convert_doc(src, out, target, page_name, q):
    from . import docread, docwrite
    if target == "pdf":
        # Word, OpenDocument, RTF, DOC, spreadsheets and slides become a PDF that looks like the original pages
        try:
            from .reader_convert import faithful_pdf
            _progress(q, 0.1, "Drawing the pages…")
            faithful_pdf(src, out)
            return str(out)
        except Exception:  # noqa: BLE001
            _remove(out)
    _progress(q, 0.02, "Reading…")
    doc = None
    if Path(src).suffix.lower() == ".pdf" and target in ("docx", "odt", "rtf"):
        # a PDF keeps its pages: sizes, margins, columns, tables, fonts, headers and footers, page numbers
        try:
            from . import pdf_layout
            doc = pdf_layout.read_for_conversion(src, progress=lambda f, t: _progress(q, 0.02 + 0.6 * f, t))
            if target != "docx":
                from .docmodel import simplify
                doc = simplify(doc)
        except Exception:  # noqa: BLE001
            doc = None
    if doc is None:
        doc = docread.read_any(src, progress=lambda f, t: _progress(q, 0.02 + 0.6 * f, t))
    _progress(q, 0.65, "Writing…")
    fn = docwrite.WRITERS[target]
    if target == "pdf":
        fn(doc, out, page=page_name)
    else:
        fn(doc, out)
    return str(out)


# ------------------------------------------------------------------ convert
def convert_book(src, out_dir, target_label, job: Job, page_name="A5 (book)"):
    src = Path(src)
    target = TARGETS[target_label]
    if src.suffix.lower() == "." + target:
        raise MediaError(f"This file is already {target.upper()}.")
    how = plan(src.suffix, target)
    if how is None:
        raise MediaError(f"Cannot make {target_label} from {src.suffix.upper()} files.")
    if not src.is_file():
        raise MediaError("This file was not found.")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = unique_path(out_dir / f"{src.stem}.{target}")
    try:
        if how == "builtin":
            run_child("_convert_builtin", (str(src), str(out), target, page_name), job)
        else:
            run_child("_convert_doc", (str(src), str(out), target, page_name), job)
    except BaseException:
        _remove(out)
        raise
    return out
