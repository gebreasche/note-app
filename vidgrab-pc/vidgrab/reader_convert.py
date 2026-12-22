"""Files the reader cannot open directly are turned into something it can read, once, and read from that copy (your
original file is never touched; the copy is a cache):
  - office files (DOCX, ODT, RTF, DOC, XLSX, XLS, PPTX, PPT, ODS, ODP, WordPerfect…) -> reflowable HTML, read by VidGrab's own
    readers (no LibreOffice needed)
  - DjVu scans (.djvu)                                  -> PDF (page pictures) by DjVuLibre's ddjvu
  - comic archives (CBR, CB7, CBT)                    -> CBZ, unpacked with the tar that Windows 10/11 ships (or 7-Zip)
  - source code and data files                         -> coloured HTML"""
import hashlib
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

from .docread import OFFICE_EXTS
from .helpers import HelperNeeded
from .media import MediaError
from .paths import CREATE_NO_WINDOW, IS_WINDOWS, data_dir

ARCHIVE_EXTS = {".cbr", ".cb7", ".cbt"}
UNSUPPORTED_BOOKS = {".azw3", ".azw4", ".lit", ".pdb", ".lrf", ".htmlz", ".txtz", ".chm", ".snb", ".rb", ".tcr", ".pml", ".pmlz",
                     ".tpz", ".updb"}
DJVU_EXTS = {".djvu", ".djv"}
CODE_EXTS = {".py", ".pyw", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".json", ".jsonc", ".xml", ".yaml", ".yml", ".toml", ".ini", ".cfg",
             ".conf", ".c", ".h", ".cpp", ".cc", ".hpp", ".cs", ".java", ".kt", ".kts", ".go", ".rs", ".rb", ".php", ".sh",
             ".bash", ".bat", ".cmd", ".ps1", ".sql", ".css", ".scss", ".lua", ".swift", ".r", ".pl", ".dart", ".gradle",
             ".vue", ".log", ".csv", ".tsv", ".tex", ".diff", ".patch", ".cmake", ".makefile", ".dockerfile", ".srt", ".vtt"}
CONVERT_EXTS = set(OFFICE_EXTS) | ARCHIVE_EXTS | UNSUPPORTED_BOOKS | DJVU_EXTS | CODE_EXTS
MAX_CODE_BYTES = 3_000_000
TIMEOUT = 300


def cache_dir():
    d = Path(os.environ["VIDGRAB_STATE_DIR"]) if os.environ.get("VIDGRAB_STATE_DIR") else data_dir()
    d = d / "converted"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _key(path):
    st = os.stat(path)
    return hashlib.sha1(f"{Path(path).resolve()}|{st.st_size}|{int(st.st_mtime)}|v7".encode("utf-8")).hexdigest()[:20]


def convert_for_reading(path):
    """-> path of a PDF/HTML/CBZ copy of `path` (made once, then reused while the file is unchanged)."""
    path = Path(path)
    ext = path.suffix.lower()
    key = _key(path)
    for suffix in (".pdf", ".epub", ".cbz", ".html"):
        hit = cache_dir() / (key + suffix)
        if hit.is_file() and hit.stat().st_size > 0:
            return str(hit)
    if ext in ARCHIVE_EXTS:
        return _archive_to_cbz(path, key)
    if ext in CODE_EXTS:
        return _code_to_html(path, key)
    if ext in DJVU_EXTS:
        from .helpers import find_djvulibre
        dj = find_djvulibre()
        if not dj:
            raise HelperNeeded("djvulibre", "To open DjVu books the app needs the small free DjVuLibre helper "
                                            "(a one-time download).")
        return _with_djvu(dj, path, key)
    if ext in UNSUPPORTED_BOOKS:
        raise MediaError(f"{ext.upper().lstrip('.')} books (an old or Kindle-style format) can't be opened here. If it is not "
                         "copy-protected, convert it to EPUB or PDF with another program first.")
    if ext in FAITHFUL_EXTS:
        try:
            return _docx_to_pdf(path, key)
        except Exception:  # noqa: BLE001 - if the page-true view fails for any reason, show the reflowable text instead
            pass
    if ext in (".odt", ".ott"):
        try:
            return _odt_to_pdf(path, key)
        except Exception:  # noqa: BLE001
            pass
    if ext in (".rtf", ".doc", ".dot"):
        try:
            return _rtf_to_pdf(path, key)
        except Exception:  # noqa: BLE001
            pass
    if ext in SHEET_EXTS:
        try:
            return _sheet_to_pdf(path, key, ext)
        except Exception:  # noqa: BLE001
            pass
    if ext in SLIDE_EXTS:
        try:
            return _slides_to_pdf(path, key, ext)
        except Exception:  # noqa: BLE001
            pass
    if ext in OFFICE_EXTS:
        return _office_to_html(path, key)
    raise MediaError("This kind of file can't be opened here.")


FAITHFUL_EXTS = {".docx", ".docm", ".dotx", ".dotm"}


def faithful_pdf(path, dest):
    """Write `dest` (a PDF) the way the Reader shows the file: real pages with the original layout.  Raises when this kind of
    file has no page-true drawing (the caller then uses the plain converter)."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext in FAITHFUL_EXTS:
        from .docx_render import render_docx
        render_docx(path, dest)
    elif ext in (".odt", ".ott"):
        from .odt_render import render_odt
        render_odt(path, dest)
    elif ext in (".rtf", ".doc", ".dot"):
        from .docmodel_render import render_model
        from .docread import read_document
        doc = read_document(path)
        if not doc.page:
            raise MediaError("No page layout in this file.")
        render_model(doc, dest)
    elif ext in SHEET_EXTS:
        from .sheet_render import render_workbook
        from .sheetmodel import read_ods_sheets, read_xls_sheets, read_xlsx_sheets
        book = (read_xls_sheets if ext == ".xls" else read_ods_sheets if ext in (".ods", ".ots") else read_xlsx_sheets)(path)
        book.title = path.stem
        render_workbook(book, dest)
    elif ext in SLIDE_EXTS:
        from .slide_render import render_deck
        if ext in (".odp", ".otp"):
            from .slide_odp import read_odp_slides as rd
        elif ext in (".ppt", ".pps", ".pot"):
            from .slide_ppt import read_ppt_slides as rd
        else:
            from .slide_pptx import read_pptx_slides as rd
        deck = rd(path)
        deck.title = path.stem
        render_deck(deck, dest)
    else:
        raise MediaError("No page-true drawing for this kind of file.")
    return dest


def _docx_to_pdf(path, key):
    """Word files open as real pages (page size, fonts, colours, tables, headers…) so they look as in Word."""
    from .docx_render import render_docx
    dest = cache_dir() / (key + ".pdf")
    part = dest.with_suffix(".part")
    render_docx(path, part)
    part.replace(dest)
    return str(dest)


def _odt_to_pdf(path, key):
    """OpenDocument text files open as real pages too (page layout, styles, fonts, lists, tables, headers, footnotes)."""
    from .odt_render import render_odt
    dest = cache_dir() / (key + ".pdf")
    part = dest.with_suffix(".part")
    render_odt(path, part)
    part.replace(dest)
    return str(dest)


SHEET_EXTS = {".xlsx", ".xlsm", ".xltx", ".xltm", ".xls", ".ods", ".ots"}


def _sheet_to_pdf(path, key, ext):
    """Spreadsheets open as printed pages: the file's own column widths, row heights, fonts, colours, fills, borders and number formats."""
    from .sheet_render import render_workbook
    from .sheetmodel import read_ods_sheets, read_xls_sheets, read_xlsx_sheets
    book = (read_xls_sheets if ext == ".xls" else read_ods_sheets if ext in (".ods", ".ots") else read_xlsx_sheets)(path)
    book.title = path.stem
    dest = cache_dir() / (key + ".pdf")
    part = dest.with_suffix(".part")
    render_workbook(book, part)
    part.replace(dest)
    return str(dest)


SLIDE_EXTS = {".pptx", ".pptm", ".potx", ".potm", ".ppsx", ".ppsm", ".odp", ".otp", ".ppt", ".pps", ".pot"}


def _slides_to_pdf(path, key, ext):
    """Presentations open as slides: one page per slide, in the slide's own size, with its shapes, pictures, tables and text."""
    from .slide_render import render_deck
    if ext in (".odp", ".otp"):
        from .slide_odp import read_odp_slides as rd
    elif ext in (".ppt", ".pps", ".pot"):
        from .slide_ppt import read_ppt_slides as rd
    else:
        from .slide_pptx import read_pptx_slides as rd
    deck = rd(path)
    deck.title = path.stem
    dest = cache_dir() / (key + ".pdf")
    part = dest.with_suffix(".part")
    render_deck(deck, part)
    part.replace(dest)
    return str(dest)


def _rtf_to_pdf(path, key):
    """RTF and DOC files open as real pages too (the file's own page size, fonts, colours, indents and spacing)."""
    from .docmodel_render import render_model
    from .docread import read_document
    doc = read_document(path)
    if not doc.page:                                        # the plain-text fallback reader: no page to draw
        raise MediaError("no page layout")
    dest = cache_dir() / (key + ".pdf")
    part = dest.with_suffix(".part")
    render_model(doc, part)
    part.replace(dest)
    return str(dest)


def _office_to_html(path, key):
    from .docmodel import to_html
    from .docread import read_document
    doc = read_document(path)
    note = ""
    if doc.notes:
        import html as _h
        note = '<p><i>' + _h.escape(" ".join(doc.notes[:2])) + '</i></p>\n'
    html = to_html(doc, title=doc.title or path.stem)
    if note:
        html = html.replace("<body>\n", "<body>\n" + note, 1)
    dest = cache_dir() / (key + ".html")
    part = dest.with_suffix(".part")
    part.write_text(html, encoding="utf-8")
    part.replace(dest)
    return str(dest)


def _code_to_html(path, key):
    """Source code and plain data files, shown in a monospace font with line numbers and syntax colours."""
    import html as _html
    raw = path.read_bytes()[:MAX_CODE_BYTES]
    cut = path.stat().st_size > MAX_CODE_BYTES
    if b"\x00" in raw[:4096] and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise MediaError("This looks like a binary file, not text, so it can't be shown as code.")
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeError:
            continue
    else:
        text = raw.decode("utf-8", "replace")
    text = text.replace("\r\n", "\n").replace("\r", "\n").expandtabs(4)
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    colored = None
    if path.suffix.lower() not in {".log", ".csv", ".tsv", ".srt", ".vtt"}:
        try:
            from pygments import lex
            from pygments.lexers import get_lexer_for_filename, guess_lexer
            from pygments.token import Token
            from pygments.styles import get_style_by_name
            try:
                lexer = get_lexer_for_filename(path.name, text)
            except Exception:  # noqa: BLE001
                lexer = guess_lexer(text)
            style = get_style_by_name("default")
            out, cur = [], []
            for tok, val in lex(text, lexer):
                st = style.style_for_token(tok)
                css = (f"color:#{st['color']};" if st["color"] else "") + ("font-weight:bold;" if st["bold"] else "") \
                    + ("font-style:italic;" if st["italic"] else "")
                parts = val.split("\n")
                for k, part in enumerate(parts):
                    if k:
                        out.append("".join(cur))
                        cur = []
                    if part:
                        e = _html.escape(part)
                        cur.append(f'<span style="{css}">{e}</span>' if css else e)
            if cur:
                out.append("".join(cur))
            colored = out
        except Exception:  # noqa: BLE001
            colored = None
    if colored is None or abs(len(colored) - len(lines)) > 1:
        colored = [_html.escape(ln) for ln in lines]
    width = len(str(len(colored)))
    body = "\n".join('<p class="l"><span style="color:#8a8a8a;">%s  </span>%s</p>'
                     % (" " * (width - len(str(i + 1))) + str(i + 1), ln or " ") for i, ln in enumerate(colored))
    note = '<p style="color:#8a8a8a;">(Only the first 3 MB of this file is shown.)</p>' if cut else ""
    doc = ("<html><head><meta charset='utf-8'><title>%s</title><style>body{font-family:monospace;font-size:85%%;} "
           "p.l{margin:0 0 0 %(h).1fem;text-indent:-%(h).1fem;padding:0;line-height:1.25;white-space:pre-wrap;}"
           "</style></head><body>%(note)s%(body)s</body></html>"
           % {"h": (width + 2) * 0.6, "note": note, "body": body}).replace("<title>%s</title>", "")
    doc = doc.replace("<head>", "<head><title>%s</title>" % _html.escape(path.name), 1)
    dest = cache_dir() / (key + ".html")
    dest.write_text(doc, encoding="utf-8")
    return str(dest)


def _with_djvu(dj, path, key):
    dest = cache_dir() / (key + ".pdf")
    tmp = dest.with_suffix(".part")
    try:
        r = subprocess.run([dj, "-format=pdf", str(path), str(tmp)], capture_output=True, timeout=TIMEOUT * 4,
                           creationflags=CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        tmp.unlink(missing_ok=True)
        raise MediaError("Converting this DjVu book took too long.")
    except OSError as e:
        raise MediaError(f"DjVuLibre could not be started ({e}).")
    if not tmp.is_file() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        raise MediaError("This DjVu file could not be read. It may be damaged.")
    tmp.replace(dest)
    return str(dest)


# ------------------------------------------------------------------ comic archives
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff"}


def archive_tool():
    """-> (kind, exe): the tar Windows 10/11 ships with (it reads RAR and 7z), bsdtar, or 7-Zip; None if none."""
    if IS_WINDOWS:
        root = os.environ.get("SystemRoot") or r"C:\Windows"
        t = Path(root) / "System32" / "tar.exe"           # not Git's GNU tar, which cannot read RAR or 7z
        if t.is_file():
            return "tar", str(t)
    for name, kind in (("bsdtar", "tar"), ("7z", "7z"), ("7za", "7z"), ("7zz", "7z")):
        w = shutil.which(name)
        if w:
            return kind, w
    return None


def _natural(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def _archive_to_cbz(path, key):
    work = Path(tempfile.mkdtemp(prefix="vg-arc-"))
    try:
        if path.suffix.lower() == ".cbt" and tarfile.is_tarfile(path):
            with tarfile.open(path) as t:
                t.extractall(work, filter="data") if hasattr(tarfile, "data_filter") else t.extractall(work)
        else:
            tool = archive_tool()
            if not tool:
                raise MediaError("This PC has no tool to unpack comic archives (CBR/CB7). Windows 10 (version 1803 or "
                                 "newer) has one; otherwise install the free 7-Zip.")
            kind, exe = tool
            cmd = [exe, "-xf", str(path), "-C", str(work)] if kind == "tar" else [exe, "x", "-y", f"-o{work}", str(path)]
            try:
                r = subprocess.run(cmd, capture_output=True, timeout=TIMEOUT, creationflags=CREATE_NO_WINDOW)
            except subprocess.TimeoutExpired:
                raise MediaError("Unpacking this comic took too long.")
            except OSError as e:
                raise MediaError(f"Could not unpack this comic ({e}).")
            if r.returncode != 0 and not any(work.rglob("*")):
                raise MediaError("This comic archive could not be unpacked. It may be damaged or password-protected.")
        root = work.resolve()
        pages = []
        for p in work.rglob("*"):
            if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES:
                try:
                    p.resolve().relative_to(root)
                except ValueError:
                    continue                                   # never anything outside the work folder
                pages.append(p)
        if not pages:
            raise MediaError("There are no pictures inside this comic archive.")
        pages.sort(key=lambda p: _natural(str(p.relative_to(work))))
        dest = cache_dir() / (key + ".cbz")
        tmp = dest.with_suffix(".part")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
            for i, p in enumerate(pages):
                z.writestr(f"{i + 1:05d}{p.suffix.lower()}", p.read_bytes())    # (not z.write: odd file dates)
        tmp.replace(dest)
        return str(dest)
    finally:
        shutil.rmtree(work, ignore_errors=True)
