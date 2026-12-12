"""Locating the helper programs (yt-dlp, ffmpeg) and the user data folder."""
import os
import shutil
import sys
from pathlib import Path

IS_WINDOWS = os.name == "nt"
FROZEN = getattr(sys, "frozen", False)
# Hide the black console window that would flash for every helper process on Windows.
CREATE_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0


def app_dir() -> Path:
    if FROZEN:
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    base = os.environ.get("APPDATA") if IS_WINDOWS else None
    root = Path(base) if base else Path.home() / ".config"
    d = root / "VidGrab"
    d.mkdir(parents=True, exist_ok=True)
    return d


def find_tool(name: str):
    exe = name + (".exe" if IS_WINDOWS else "")
    for d in (app_dir() / "bin", app_dir()):
        p = d / exe
        if p.exists():
            return str(p)
    return shutil.which(name)


def ytdlp_command():
    """Command prefix used to run yt-dlp, or None if it cannot be found."""
    p = find_tool("yt-dlp")
    if p:
        return [p]
    if not FROZEN:
        return [sys.executable, "-m", "yt_dlp"]
    return None


def ffmpeg_location():
    p = find_tool("ffmpeg")
    if p:
        return str(Path(p).parent)
    try:  # development fallback
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None
