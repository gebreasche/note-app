"""Files the reader cannot open by itself (ODT, RTF, DOC, ODP, ODS, PPT, XLS) are converted once to a PDF (LibreOffice)
or an e-book (Calibre) and read from that copy. Your original file is never touched; the copy is a cache."""
import hashlib
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .media import MediaError
from .paths import CREATE_NO_WINDOW, IS_WINDOWS, data_dir

CONVERT_EXTS = {".odt", ".rtf", ".doc", ".odp", ".ods", ".ppt", ".xls"}
PREFER_CONVERT = {".xlsx", ".pptx"}                # PyMuPDF opens these as plain text; LibreOffice keeps the layout
CALIBRE_OK = {".odt", ".rtf"}                      # what Calibre can turn into an e-book
TIMEOUT = 300


def cache_dir():
    d = Path(os.environ["VIDGRAB_STATE_DIR"]) if os.environ.get("VIDGRAB_STATE_DIR") else data_dir()
    d = d / "converted"
    d.mkdir(parents=True, exist_ok=True)
    return d


def soffice_exe():
    """Path to LibreOffice's soffice, or None."""
    names = ["soffice.exe", "soffice.com"] if IS_WINDOWS else ["soffice", "libreoffice"]
    for n in names:
        w = shutil.which(n)
        if w:
            return w
    if IS_WINDOWS:
        for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            root = os.environ.get(env)
            if root:
                for sub in ("LibreOffice", "LibreOffice 7", "LibreOffice 24", "LibreOffice 25"):
                    c = Path(root) / sub / "program" / "soffice.exe"
                    if c.exists():
                        return str(c)
    return None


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
    for suffix in (".pdf", ".epub"):
        hit = cache_dir() / (key + suffix)
        if hit.is_file() and hit.stat().st_size > 0:
            return str(hit)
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
    want = "LibreOffice (free, libreoffice.org)" + (" or Calibre (Books ▸ Convert has an install button)" if ext in CALIBRE_OK else "")
    raise MediaError(f"To read {ext.upper().lstrip('.')} files, install {want}. Or open the file in Word and save it as "
                     "DOCX or PDF.")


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
        raise MediaError("Calibre could not convert this file. It may be damaged or protected.")
    return str(dest)
