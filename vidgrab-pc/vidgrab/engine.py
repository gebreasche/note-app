"""Thin wrapper around the yt-dlp command line program.

yt-dlp is run as a separate process (not imported) so that it can be updated on its own
with `yt-dlp -U` when websites change, without rebuilding the app.
"""
import json
import re
import subprocess
from pathlib import Path

from .paths import CREATE_NO_WINDOW, IS_WINDOWS, ffmpeg_location, ytdlp_command

QUALITIES = ["Best", "2160p", "1440p", "1080p", "720p", "480p", "360p", "240p"]
KINDS = ["Video (MP4)", "Audio (MP3)", "Audio (M4A)"]
BROWSERS = ["none", "chrome", "edge", "firefox", "brave", "opera"]

URL_RE = re.compile(r"https?://[^\s<>\"']+", re.I)


class EngineError(Exception):
    pass


def extract_urls(text: str):
    seen, out = set(), []
    for m in URL_RE.findall(text or ""):
        m = m.rstrip(".,);]")
        if m not in seen:
            seen.add(m)
            out.append(m)
    return out


def _base():
    cmd = ytdlp_command()
    if not cmd:
        raise EngineError("yt-dlp was not found. Re-download the app, it should include bin/yt-dlp.exe.")
    return cmd


def _common(cookies_browser="none"):
    args = ["--ignore-config", "--no-colors", "--no-warnings", "--no-cache-dir"]
    if cookies_browser and cookies_browser != "none":
        args += ["--cookies-from-browser", cookies_browser]
    return args


def _run(args, timeout=120):
    try:
        p = subprocess.run(
            _base() + args, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, creationflags=CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        raise EngineError("The site took too long to respond.")
    if p.returncode != 0:
        raise EngineError(last_error(p.stderr) or "yt-dlp failed.")
    return p.stdout


def last_error(text: str) -> str:
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    errs = [l for l in lines if l.startswith("ERROR")]
    msg = (errs or lines or [""])[-1]
    return re.sub(r"^ERROR:\s*(\[[^\]]+\]\s*)?", "", msg)


def _thumb(e):
    if e.get("thumbnail"):
        return e["thumbnail"]
    th = e.get("thumbnails") or []
    if th:
        mid = sorted(th, key=lambda t: abs((t.get("width") or 0) - 320))[0]
        return mid.get("url")
    if e.get("id") and "youtube" in (e.get("ie_key") or e.get("extractor_key") or "").lower():
        return f"https://i.ytimg.com/vi/{e['id']}/mqdefault.jpg"
    return None


def _entry(e, fallback_url=None):
    url = e.get("webpage_url") or e.get("url") or fallback_url
    if url and not url.startswith("http") and e.get("id") and "youtube" in (e.get("ie_key") or "").lower():
        url = f"https://www.youtube.com/watch?v={e['id']}"
    return {
        "url": url,
        "title": e.get("title") or url,
        "duration": e.get("duration"),
        "channel": e.get("channel") or e.get("uploader") or "",
        "thumb": _thumb(e),
    }


def analyze(url: str, cookies_browser="none"):
    """Returns {'kind': 'video'|'playlist', 'title', 'entries': [...]}."""
    args = _common(cookies_browser) + ["-J", "--flat-playlist"]
    if re.search(r"[?&]v=", url):  # a single video that happens to carry a list= parameter
        args.append("--no-playlist")
    data = json.loads(_run(args + [url]))
    if data.get("_type") == "playlist":
        entries = [_entry(e) for e in (data.get("entries") or []) if e]
        return {"kind": "playlist", "title": data.get("title") or "Playlist", "entries": entries}
    return {"kind": "video", "title": data.get("title") or url, "entries": [_entry(data, url)]}


def search(query: str, count=20, cookies_browser="none"):
    data = json.loads(_run(_common(cookies_browser) + ["-J", "--flat-playlist", f"ytsearch{count}:{query}"]))
    return [_entry(e) for e in (data.get("entries") or []) if e]


def version() -> str:
    try:
        return _run(["--version"], timeout=20).strip()
    except Exception:
        return "unknown"


def update() -> str:
    """Self-update the yt-dlp binary. Returns yt-dlp's own message."""
    try:
        p = subprocess.run(
            _base() + ["-U"], capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=180, creationflags=CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        raise EngineError("Update timed out.")
    out = (p.stdout + p.stderr).strip()
    if p.returncode != 0:
        raise EngineError(last_error(out) or "Update failed.")
    return out.splitlines()[-1] if out else "Done."


def build_download_args(item, settings, stage: Path):
    """Command line arguments for downloading one item.

    Everything is staged in `stage/done` (finished) and `stage/tmp` (partial files), so that
    simultaneous downloads of the same link never touch each other. The manager moves the
    finished files into the real download folder afterwards."""
    a = _common(settings.cookies_browser) + [
        "--newline", "--progress", "--no-playlist", "--windows-filenames", "--no-mtime", "--continue",
        "--progress-template",
        "download:VGP|%(progress.downloaded_bytes)s|%(progress.total_bytes)s|"
        "%(progress.total_bytes_estimate)s|%(progress.speed)s|%(progress.eta)s|%(info.vcodec)s",
        "--progress-template", "postprocess:VGPP|%(progress.postprocessor)s",
        "--print", "before_dl:VGT|%(title)s",
        "--print", "after_move:VGF|%(filepath)s",
        "-P", str(stage / "done"), "-P", f"temp:{stage / 'tmp'}",
        "-o", "%(title).150B [%(id)s].%(ext)s",
    ]
    loc = ffmpeg_location()
    if loc:
        a += ["--ffmpeg-location", loc]
    if settings.limit_rate.strip():
        a += ["--limit-rate", settings.limit_rate.strip()]

    if item.kind.startswith("Audio"):
        fmt = "mp3" if "MP3" in item.kind else "m4a"
        a += ["-f", "ba/b", "-x", "--audio-format", fmt, "--audio-quality", "0",
              "--embed-metadata", "--embed-thumbnail", "--convert-thumbnails", "jpg"]
    else:
        sort = "ext:mp4:m4a"
        m = re.match(r"(\d+)p", item.quality or "")
        if m:
            sort = f"res:{m.group(1)},ext:mp4:m4a"
        a += ["-f", "bv*+ba/b", "-S", sort, "--merge-output-format", "mp4"]
    if settings.subtitles:
        a += ["--write-subs", "--write-auto-subs", "--sub-langs", "en.*,en", "--convert-subs", "srt"]
    return a


def start_process(args, url):
    return subprocess.Popen(
        _base() + args + [url],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
        bufsize=1, creationflags=CREATE_NO_WINDOW,
    )


def kill_tree(proc):
    """Stop yt-dlp and any ffmpeg it started."""
    if proc.poll() is not None:
        return
    if IS_WINDOWS:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                       creationflags=CREATE_NO_WINDOW)
    else:
        proc.terminate()
