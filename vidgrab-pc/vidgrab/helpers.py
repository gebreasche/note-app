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
