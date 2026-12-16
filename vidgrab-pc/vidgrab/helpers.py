"""Helper tools the app can fetch for itself (once) so it can open more kinds of files, like a media player that
brings its own codecs. A helper lives in the app's own data folder, needs no admin rights, changes nothing else on
the PC, and is reused every time. If the same tool is already installed on the PC, that copy is used instead."""
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from . import filedl
from .media import Cancelled, Job, MediaError
from .paths import CREATE_NO_WINDOW, IS_WINDOWS, app_dir, data_dir

LIBREOFFICE_LISTING = "https://download.documentfoundation.org/libreoffice/stable/"
LIBREOFFICE_MSI = LIBREOFFICE_LISTING + "{v}/win/x86_64/LibreOffice_{v}_Win_x86-64.msi"


DJVULIBRE_URL = ("https://downloads.sourceforge.net/project/djvu/DjVuLibre_Windows/3.5.29%2B4.12/"
                 "DjVuLibre-3.5.29_DjView-4.12_Setup.exe")
DJVULIBRE_SHA256 = "92233FBF891C63F3FB7A0B5E1CE108BAA4C29A40C89A442D1313F883AAE84670"


class HelperNeeded(MediaError):
    """Opening this file needs a helper that is not installed yet (the GUI offers to download it)."""

    def __init__(self, key, message):
        super().__init__(message)
        self.key = key


def helpers_dir():
    d = Path(os.environ["VIDGRAB_HELPERS_DIR"]) if os.environ.get("VIDGRAB_HELPERS_DIR") else data_dir() / "helpers"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ------------------------------------------------------------------ LibreOffice
def _libreoffice_system():
    names = ["soffice.exe", "soffice.com"] if IS_WINDOWS else ["soffice", "libreoffice"]
    for n in names:
        w = shutil.which(n)
        if w:
            return w
    if IS_WINDOWS:
        for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            root = os.environ.get(env)
            if root and Path(root).is_dir():
                for d in sorted(Path(root).glob("LibreOffice*"), reverse=True):
                    c = d / "program" / "soffice.exe"
                    if c.exists():
                        return str(c)
    return None


def bundled_dir():
    """Helpers that ship inside the app's own folder (the 'full' build)."""
    d = Path(os.environ["VIDGRAB_BUNDLED_DIR"]) if os.environ.get("VIDGRAB_BUNDLED_DIR") else app_dir() / "helpers"
    return d


def _find_in(base, name):
    if base.is_dir():
        for c in base.rglob(name):
            if c.is_file():
                return str(c)
    return None


def _libreoffice_bundled():
    return _find_in(bundled_dir() / "libreoffice", "soffice.exe" if IS_WINDOWS else "soffice")


def _libreoffice_own():
    return _find_in(helpers_dir() / "libreoffice", "soffice.exe" if IS_WINDOWS else "soffice")


def find_libreoffice():
    return _libreoffice_bundled() or _libreoffice_own() or _libreoffice_system()


def _version_key(v):
    return tuple(int(x) for x in v.split("."))


def libreoffice_url(opener=None):
    """The newest stable Windows MSI, found by reading the download site's own listing."""
    import urllib.request
    try:
        resp = filedl._open(LIBREOFFICE_LISTING) if opener is None else opener(LIBREOFFICE_LISTING)
        html = resp.read().decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        raise MediaError(f"Could not reach the LibreOffice download site ({e}). Check your internet connection.")
    versions = sorted(set(re.findall(r'href="(\d+\.\d+\.\d+)/"', html)), key=_version_key, reverse=True)
    for v in versions[:4]:
        url = LIBREOFFICE_MSI.format(v=v)
        try:
            (filedl._open(url, method="HEAD") if opener is None else opener(url, "HEAD")).close()
            return url
        except Exception:  # noqa: BLE001
            continue
    raise MediaError("Could not find the LibreOffice download for Windows.")


def install_libreoffice(job: Job):
    if not IS_WINDOWS:
        raise MediaError("Install LibreOffice from libreoffice.org (or your package manager), then try again.")
    base = helpers_dir() / "libreoffice"
    stage = Path(tempfile.mkdtemp(prefix="vg-lo-"))
    try:
        job.report(0.01, "Finding the LibreOffice download…")
        url = libreoffice_url()

        def prog(done, total, speed, eta):
            job.report(0.02 + 0.88 * (done / total if total else 0.0),
                       f"Downloading LibreOffice… {_mb(done)} of {_mb(total)}"
                       + (f" · {int(eta // 60)} min left" if eta and eta > 60 else ""))

        msi = filedl.download(url, stage, "libreoffice.msi", 0.0, lambda: job.cancelled, prog)
        job.report(0.92, "Unpacking LibreOffice (this takes a few minutes)…")
        if base.exists():
            shutil.rmtree(base, ignore_errors=True)
        base.mkdir(parents=True, exist_ok=True)
        p = subprocess.run(["msiexec", "/a", str(msi), "/qn", f"TARGETDIR={base}"], capture_output=True,
                           creationflags=CREATE_NO_WINDOW, timeout=3600)
        if p.returncode not in (0, 3010):
            shutil.rmtree(base, ignore_errors=True)
            raise MediaError(f"Could not unpack LibreOffice (error {p.returncode}).")
    except filedl.Stopped:
        raise Cancelled()
    except filedl.DownloadError as e:
        raise MediaError(str(e))
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    exe = _libreoffice_own()
    if not exe:
        raise MediaError("LibreOffice was unpacked but its program was not found.")
    job.report(1.0, "LibreOffice is ready")
    return exe


def _mb(n):
    return f"{n / 1_048_576:.0f} MB"


# ------------------------------------------------------------------ DjVuLibre (reads .djvu scans)
def _djvu_name():
    return "ddjvu.exe" if IS_WINDOWS else "ddjvu"


def find_djvulibre():
    return (_find_in(bundled_dir() / "djvulibre", _djvu_name()) or _find_in(helpers_dir() / "djvulibre", _djvu_name())
            or shutil.which("ddjvu"))


def _seven_zip():
    for n in ("7z", "7za", "7zz"):
        w = shutil.which(n)
        if w:
            return w
    for env in ("ProgramFiles", "ProgramFiles(x86)"):
        root = os.environ.get(env)
        if root and (Path(root) / "7-Zip" / "7z.exe").is_file():
            return str(Path(root) / "7-Zip" / "7z.exe")
    return None


def _install_nsis(job, url, sha256, base, exe_name, label, method=None, span=(0.0, 1.0)):
    """Download an NSIS installer, check its checksum and unpack it into `base` without admin rights.
    method: 'unzip' (7-Zip, when the PC has it), 'setup' (run the installer silently into our folder) or None (both)."""
    import hashlib
    lo, hi = span
    stage = Path(tempfile.mkdtemp(prefix="vg-nsis-"))
    try:
        def prog(done, total, speed, eta):
            job.report(lo + (hi - lo) * 0.8 * (done / total if total else 0.0), f"Downloading {label}… {_mb(done)} of {_mb(total)}")

        job.report(lo, f"Downloading {label}…")
        exe = filedl.download(url, stage, "setup.exe", 0.0, lambda: job.cancelled, prog)
        if hashlib.sha256(Path(exe).read_bytes()).hexdigest().upper() != sha256.upper():
            raise MediaError(f"The {label} download did not match its expected checksum, so it was not used.")
        job.report(lo + (hi - lo) * 0.85, f"Unpacking {label}…")
        for how in ([method] if method else ["unzip", "setup"]):
            if base.exists():
                shutil.rmtree(base, ignore_errors=True)
            base.mkdir(parents=True, exist_ok=True)
            try:
                if how == "unzip":
                    z = _seven_zip()
                    if not z:
                        continue
                    subprocess.run([z, "x", "-y", f"-o{base}", str(exe)], capture_output=True,
                                   creationflags=CREATE_NO_WINDOW, timeout=600)
                else:
                    subprocess.run([str(exe), "/S", f"/D={base}"], capture_output=True,
                                   creationflags=CREATE_NO_WINDOW, timeout=600)
            except (OSError, subprocess.SubprocessError):
                continue
            if _find_in(base, exe_name):
                return _find_in(base, exe_name)
        shutil.rmtree(base, ignore_errors=True)
        raise MediaError(f"Could not unpack {label} on this PC.")
    except filedl.Stopped:
        raise Cancelled()
    except filedl.DownloadError as e:
        raise MediaError(str(e))
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def install_djvulibre(job: Job, method=None):
    """Download DjVuLibre and unpack it into the app's own folder."""
    if not IS_WINDOWS:
        raise MediaError("Install DjVuLibre (djvulibre-bin) with your package manager, then try again.")
    exe = _install_nsis(job, DJVULIBRE_URL, DJVULIBRE_SHA256, helpers_dir() / "djvulibre", "ddjvu.exe", "DjVuLibre", method)
    job.report(1.0, "DjVuLibre is ready")
    return exe


# ------------------------------------------------------------------ Tesseract (text recognition for scans and photos)
TESSERACT_URL = ("https://github.com/tesseract-ocr/tesseract/releases/download/5.5.3/"
                 "tesseract-ocr-w64-setup-5.5.3.20260724.exe")
TESSERACT_SHA256 = "BEE9E3434BD94FD65387D9BE28CD467A41F61B1275383B55B0F59A1331270AE4"
TESSDATA_URL = "https://github.com/tesseract-ocr/tessdata_best/raw/main/{lang}.traineddata"
OCR_LANGS = {"eng": "English", "amh": "Amharic (አማርኛ)", "tir": "Tigrinya (ትግርኛ)", "ara": "Arabic", "fra": "French",
             "deu": "German", "spa": "Spanish", "ita": "Italian", "por": "Portuguese", "rus": "Russian", "tur": "Turkish",
             "hin": "Hindi"}
BASIC_LANGS = ("eng", "amh", "osd")         # fetched together with the program (osd finds sideways pages)


def _tesseract_name():
    return "tesseract.exe" if IS_WINDOWS else "tesseract"


def find_tesseract():
    hit = _find_in(bundled_dir() / "tesseract", _tesseract_name()) or _find_in(helpers_dir() / "tesseract", _tesseract_name())
    if hit:
        return hit
    w = shutil.which("tesseract")
    if w:
        return w
    if IS_WINDOWS:
        for env in ("ProgramFiles", "ProgramFiles(x86)"):
            root = os.environ.get(env)
            if root and (Path(root) / "Tesseract-OCR" / "tesseract.exe").is_file():
                return str(Path(root) / "Tesseract-OCR" / "tesseract.exe")
    return None


def tessdata_dirs():
    """Folders that may hold language files, most specific first: bundled, the app's own, then the program's own."""
    out = [bundled_dir() / "tesseract" / "tessdata", helpers_dir() / "tesseract" / "tessdata"]
    if os.environ.get("VIDGRAB_TESSDATA"):
        out.insert(0, Path(os.environ["VIDGRAB_TESSDATA"]))
    exe = find_tesseract()
    if exe:
        out.append(Path(exe).parent / "tessdata")
    out += [Path("/usr/share/tesseract-ocr/5/tessdata"), Path("/usr/share/tessdata")]
    return out


def tessdata_for(lang):
    """The folder holding `<lang>.traineddata`, or None."""
    for d in tessdata_dirs():
        if (d / f"{lang}.traineddata").is_file():
            return d
    return None


def have_langs(langs):
    return all(tessdata_for(l) for l in langs)


def own_tessdata():
    d = helpers_dir() / "tesseract" / "tessdata"
    d.mkdir(parents=True, exist_ok=True)
    return d


def install_language(job: Job, lang, span=(0.0, 1.0)):
    """Download one language file (the most accurate 'best' model) into the app's own folder."""
    lo, hi = span
    stage = Path(tempfile.mkdtemp(prefix="vg-lang-"))
    try:
        def prog(done, total, speed, eta):
            job.report(lo + (hi - lo) * (done / total if total else 0.0), f"Downloading {OCR_LANGS.get(lang, lang)} language data… {_mb(done)} of {_mb(total)}")

        f = filedl.download(TESSDATA_URL.format(lang=lang), stage, f"{lang}.traineddata", 0.0, lambda: job.cancelled, prog)
        if Path(f).stat().st_size < 100_000:
            raise MediaError(f"The {lang} language file did not download correctly.")
        shutil.move(str(f), str(own_tessdata() / f"{lang}.traineddata"))
    except filedl.Stopped:
        raise Cancelled()
    except filedl.DownloadError as e:
        raise MediaError(str(e))
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def ensure_languages(job: Job, langs):
    missing = [l for l in langs if not tessdata_for(l)]
    for k, l in enumerate(missing):
        install_language(job, l, (k / len(missing), (k + 1) / len(missing)))


def install_tesseract(job: Job, method=None):
    """The program (Windows) plus English, Amharic and the page-direction data."""
    base = helpers_dir() / "tesseract"
    if IS_WINDOWS and not find_tesseract():
        exe = _install_nsis(job, TESSERACT_URL, TESSERACT_SHA256, base, "tesseract.exe", "Tesseract", method, span=(0.0, 0.5))
    elif not IS_WINDOWS and not find_tesseract():
        raise MediaError("Install Tesseract (tesseract-ocr) with your package manager, then try again.")
    else:
        exe = find_tesseract()
    sub = job.sub(0.5, 0.5)
    ensure_languages(sub, list(BASIC_LANGS))
    job.report(1.0, "Text recognition is ready")
    return exe


def find_ocr():
    """The program, but only when its basic language data is there too."""
    exe = find_tesseract()
    return exe if exe and have_langs(("eng",)) else None


# ------------------------------------------------------------------ Calibre (installer lives in books.py)
def find_calibre():
    from . import books
    return books.calibre_exe()


def install_calibre(job: Job):
    from . import books
    return books.install_calibre(job)


def _calibre_dir():
    return data_dir() / "calibre"


# ------------------------------------------------------------------ the registry
@dataclass
class Helper:
    key: str
    title: str
    purpose: str
    size_text: str
    find: Callable[[], Optional[str]]
    install: Callable[[Job], str]
    own_dir: Callable[[], Path]


HELPERS = {
    "libreoffice": Helper("libreoffice", "LibreOffice",
                          "Word (.doc), ODT, RTF, PowerPoint and Excel files, with their real layout",
                          "360 MB download, about 1.5 GB on disk", find_libreoffice, install_libreoffice, lambda: helpers_dir() / "libreoffice"),
    "djvulibre": Helper("djvulibre", "DjVuLibre", "Opening DjVu scanned books (.djvu)", "about 10 MB", find_djvulibre,
                        install_djvulibre, lambda: helpers_dir() / "djvulibre"),
    "tesseract": Helper("tesseract", "Text recognition (OCR)", "Reading text from scanned books and photos, English and Amharic",
                        "about 60 MB download", find_ocr, install_tesseract, lambda: helpers_dir() / "tesseract"),
    "calibre": Helper("calibre", "Calibre", "Converting e-books and opening more e-book formats (AZW3, LIT, PDB…)",
                      "about 190 MB", find_calibre, install_calibre, _calibre_dir),
}


def order():
    return list(HELPERS)


def folder_size(path):
    total = 0
    for root, _d, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def status(key):
    """-> ("own", path, bytes) when the app downloaded it, ("bundled", path, 0) when it came inside the app,
    ("system", path, 0) when it was already on the PC, ("missing", None, 0)."""
    h = HELPERS[key]
    exe = h.find()
    if not exe:
        return "missing", None, 0
    try:
        if Path(exe).resolve().is_relative_to(bundled_dir().resolve()):
            return "bundled", exe, 0
    except (OSError, ValueError):
        pass
    own = h.own_dir()
    try:
        if own.is_dir() and Path(exe).resolve().is_relative_to(own.resolve()):
            return "own", exe, folder_size(own)
    except (OSError, ValueError):
        pass
    return "system", exe, 0


def remove(key):
    """Delete the copy the app downloaded (never a copy that was already installed on the PC)."""
    h = HELPERS[key]
    state, _exe, _n = status(key)
    if state != "own":
        return False
    shutil.rmtree(h.own_dir(), ignore_errors=True)
    if key == "calibre":
        from . import books
        books._calibre_cache["exe"] = None
    return True
