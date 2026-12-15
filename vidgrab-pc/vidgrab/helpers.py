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


def install_djvulibre(job: Job, method=None):
    """Download the DjVuLibre installer and unpack it into the app's own folder (method: 'unzip' uses 7-Zip when it
    is on the PC; 'setup' runs the installer silently into our folder; None tries unzip, then setup)."""
    if not IS_WINDOWS:
        raise MediaError("Install DjVuLibre (djvulibre-bin) with your package manager, then try again.")
    import hashlib
    base = helpers_dir() / "djvulibre"
    stage = Path(tempfile.mkdtemp(prefix="vg-dj-"))
    try:
        def prog(done, total, speed, eta):
            job.report(0.02 + 0.8 * (done / total if total else 0.0), f"Downloading DjVuLibre… {_mb(done)} of {_mb(total)}")

        job.report(0.01, "Downloading DjVuLibre…")
        exe = filedl.download(DJVULIBRE_URL, stage, "djvulibre-setup.exe", 0.0, lambda: job.cancelled, prog)
        if hashlib.sha256(Path(exe).read_bytes()).hexdigest().upper() != DJVULIBRE_SHA256:
            raise MediaError("The DjVuLibre download did not match its expected checksum, so it was not used.")
        job.report(0.85, "Unpacking DjVuLibre…")
        tries = [method] if method else ["unzip", "setup"]
        for how in tries:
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
            if _find_in(base, "ddjvu.exe"):
                break
        else:
            shutil.rmtree(base, ignore_errors=True)
            raise MediaError("Could not unpack DjVuLibre on this PC.")
        if not _find_in(base, "ddjvu.exe"):
            shutil.rmtree(base, ignore_errors=True)
            raise MediaError("Could not unpack DjVuLibre on this PC.")
    except filedl.Stopped:
        raise Cancelled()
    except filedl.DownloadError as e:
        raise MediaError(str(e))
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    job.report(1.0, "DjVuLibre is ready")
    return _find_in(base, "ddjvu.exe")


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
