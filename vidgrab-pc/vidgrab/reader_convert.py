"""Files the reader cannot open by itself are converted once and read from that copy (your original file is never
touched; the copy is a cache):
  - office files (ODT, RTF, DOC, ODP, ODS, PPT, XLS)  -> PDF by LibreOffice (or an e-book by Calibre for RTF/ODT)
  - e-book formats MuPDF does not know (AZW3, LIT, PDB…) -> EPUB by Calibre
  - DjVu scans (.djvu)                                    -> PDF (page pictures) by DjVuLibre's ddjvu
  - comic archives (CBR, CB7, CBT)                      -> CBZ, unpacked with the tar that Windows 10/11 ships (or 7-Zip)"""
import hashlib
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

from .helpers import HelperNeeded
from .media import MediaError
from .paths import CREATE_NO_WINDOW, IS_WINDOWS, data_dir

OFFICE_EXTS = {".odt", ".rtf", ".doc", ".odp", ".ods", ".ppt", ".xls"}
ARCHIVE_EXTS = {".cbr", ".cb7", ".cbt"}
CALIBRE_ONLY = {".azw", ".azw3", ".azw4", ".lit", ".pdb", ".prc", ".lrf", ".htmlz", ".txtz", ".chm", ".snb", ".rb", ".tcr",
                ".pml", ".pmlz", ".tpz", ".updb"}
DJVU_EXTS = {".djvu", ".djv"}
CODE_EXTS = {".py", ".pyw", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".json", ".jsonc", ".xml", ".yaml", ".yml", ".toml", ".ini", ".cfg",
             ".conf", ".c", ".h", ".cpp", ".cc", ".hpp", ".cs", ".java", ".kt", ".kts", ".go", ".rs", ".rb", ".php", ".sh",
             ".bash", ".bat", ".cmd", ".ps1", ".sql", ".css", ".scss", ".lua", ".swift", ".r", ".pl", ".dart", ".gradle",
             ".vue", ".log", ".csv", ".tsv", ".tex", ".diff", ".patch", ".cmake", ".makefile", ".dockerfile", ".srt", ".vtt"}
CONVERT_EXTS = OFFICE_EXTS | ARCHIVE_EXTS | CALIBRE_ONLY | DJVU_EXTS | CODE_EXTS
MAX_CODE_BYTES = 3_000_000
PREFER_CONVERT = {".xlsx", ".pptx"}                # PyMuPDF opens these as plain text; LibreOffice keeps the layout
CALIBRE_OK = {".odt", ".rtf"}                      # what Calibre can turn into an e-book
TIMEOUT = 300


def cache_dir():
    d = Path(os.environ["VIDGRAB_STATE_DIR"]) if os.environ.get("VIDGRAB_STATE_DIR") else data_dir()
    d = d / "converted"
    d.mkdir(parents=True, exist_ok=True)
    return d


def soffice_exe():
    """Path to LibreOffice's soffice (one the app downloaded, or one already on the PC), or None."""
    from .helpers import find_libreoffice
    return find_libreoffice()


def _calibre():
    from .books import calibre_exe
    return calibre_exe()


def _key(path):
    st = os.stat(path)
    return hashlib.sha1(f"{Path(path).resolve()}|{st.st_size}|{int(st.st_mtime)}".encode("utf-8")).hexdigest()[:20]


def convert_for_reading(path):
    """-> path of a PDF/EPUB copy of `path` (made once, then reused while the file is unchanged)."""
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
    if ext in CALIBRE_ONLY:
        cal = _calibre()
        if not cal:
            raise HelperNeeded("calibre", f"To open {ext.upper().lstrip('.')} books the app needs the free Calibre helper "
                                          "(a one-time download).")
        return _with_calibre(cal, path, key)
    errors = []
    so = soffice_exe()
    if so:
        try:
            return _with_soffice(so, path, key)
        except MediaError as e:
            errors.append(str(e))
    cal = _calibre() if ext in CALIBRE_OK else None
    if cal:
        try:
            return _with_calibre(cal, path, key)
        except MediaError as e:
            errors.append(str(e))
    if errors:
        raise MediaError(errors[-1])
    raise HelperNeeded("libreoffice", f"To open {ext.upper().lstrip('.')} files the app needs the free LibreOffice helper "
                                      "(a one-time download).")


def _with_soffice(so, path, key):
    out = Path(tempfile.mkdtemp(prefix="vg-conv-"))
    profile = cache_dir() / "lo-profile"             # own profile: works even while you have LibreOffice open
    try:
        src = out / ("in" + path.suffix.lower())
        shutil.copyfile(path, src)
        cmd = [so, f"-env:UserInstallation={profile.resolve().as_uri()}", "--headless", "--norestore", "--convert-to", "pdf",
               "--outdir", str(out), str(src)]
        try:
            subprocess.run(cmd, capture_output=True, timeout=TIMEOUT, creationflags=CREATE_NO_WINDOW)
        except subprocess.TimeoutExpired:
            raise MediaError("LibreOffice took too long to open this file.")
        except OSError as e:
            raise MediaError(f"LibreOffice could not be started ({e}).")
        pdf = out / "in.pdf"
        if not pdf.is_file() or pdf.stat().st_size == 0:
            raise MediaError("LibreOffice could not read this file. It may be damaged or password-protected.")
        dest = cache_dir() / (key + ".pdf")
        shutil.move(str(pdf), dest)
        return str(dest)
    finally:
        shutil.rmtree(out, ignore_errors=True)


def _with_calibre(cal, path, key):
    dest = cache_dir() / (key + ".epub")
    try:
        r = subprocess.run([cal, str(path), str(dest)], capture_output=True, timeout=TIMEOUT,
                           creationflags=CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise MediaError("Calibre took too long to convert this file.")
    except OSError as e:
        raise MediaError(f"Calibre could not be started ({e}).")
    if r.returncode != 0 or not dest.is_file() or dest.stat().st_size == 0:
        dest.unlink(missing_ok=True)
        out = (getattr(r, "stdout", b"") or b"") + (getattr(r, "stderr", b"") or b"")
        if isinstance(out, bytes) and re.search(rb"DRM", out):
            raise MediaError("This book is copy-protected (DRM), so it can't be opened here. Copy protection is not removed.")
        raise MediaError("Calibre could not convert this file. It may be damaged or protected.")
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
