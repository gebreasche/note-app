"""Plain file downloads — books, programs, APKs, archives, anything — with resume and speed limit."""
import http.client
import json
import mimetypes
import re
import shutil
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .media import safe_name

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
BOOK_EXTS = {".pdf", ".epub", ".mobi", ".azw", ".azw3", ".fb2", ".djvu", ".djv", ".cbz", ".cbr", ".txt", ".rtf",
             ".doc", ".docx", ".odt", ".chm", ".lit", ".ppt", ".pptx", ".xls", ".xlsx", ".csv"}
SOFTWARE_EXTS = {".exe", ".msi", ".msix", ".apk", ".xapk", ".apks", ".aab", ".dmg", ".pkg", ".deb", ".rpm",
                 ".appimage", ".iso", ".img", ".jar"}
ARCHIVE_EXTS = {".zip", ".rar", ".7z", ".tar", ".gz", ".tgz", ".bz2", ".xz"}
FILE_EXTS = BOOK_EXTS | SOFTWARE_EXTS | ARCHIVE_EXTS


class Stopped(Exception):
    pass


class DownloadError(Exception):
    pass


def url_ext(url):
    return Path(urllib.parse.unquote(urllib.parse.urlparse(url).path)).suffix.lower()


def looks_like_file(url):
    return url_ext(url) in FILE_EXTS


def category_for(name):
    e = Path(name).suffix.lower()
    if e in BOOK_EXTS:
        return "Book"
    if e in SOFTWARE_EXTS:
        return "App"
    return "File"


def parse_rate(text):
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([kmg]?)b?\s*", (text or "").lower())
    if not m:
        return 0
    return float(m.group(1)) * {"": 1, "k": 1024, "m": 1024 ** 2, "g": 1024 ** 3}[m.group(2)]


PLAIN_UA_HOSTS = ("sourceforge.net",)          # these refuse browser-looking requests but serve plain ones


def _ua_for(url):
    host = urllib.parse.urlparse(url).hostname or ""
    return "curl/8.4.0" if host.endswith(PLAIN_UA_HOSTS) else UA


def _open(url, start=0, timeout=30, method="GET"):
    headers = {"User-Agent": _ua_for(url), "Accept": "*/*"}
    if start:
        headers["Range"] = f"bytes={start}-"
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers, method=method), timeout=timeout)


def _name_from(resp, hint):
    if hint:
        return safe_name(hint, "download")
    cd = resp.headers.get("Content-Disposition", "") or ""
    name = ""
    m = re.search(r"filename\*\s*=\s*[\w-]*'[^']*'([^;]+)", cd, re.I)
    if m:
        name = urllib.parse.unquote(m.group(1).strip().strip('"'))
    else:
        m = re.search(r'filename\s*=\s*"?([^";]+)"?', cd, re.I)
        if m:
            name = m.group(1).strip()
    if not name:
        name = urllib.parse.unquote(Path(urllib.parse.urlparse(resp.geturl()).path).name)
    name = safe_name(name, "download")
    if not Path(name).suffix:
        ext = mimetypes.guess_extension((resp.headers.get_content_type() or "").split(";")[0]) or ""
        name += ext if ext not in (".html", ".htm", ".bin") else ""
    return name


KNOWN_VIDEO_HOSTS = ("youtube.com", "youtu.be", "facebook.com", "fb.watch", "instagram.com", "tiktok.com",
                     "twitter.com", "x.com", "vimeo.com", "dailymotion.com", "twitch.tv", "soundcloud.com",
                     "reddit.com", "bilibili.com", "ok.ru", "vk.com", "bandcamp.com", "mixcloud.com")


def is_known_video_host(url):
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in KNOWN_VIDEO_HOSTS)


def _is_html(resp):
    return (resp.headers.get_content_type() or "") in ("text/html", "application/xhtml+xml")


def probe(url, timeout=15):
    """Is this link a downloadable file (not a web page)? -> dict(ok, is_file, name, size)"""
    last = None
    for method in ("HEAD", "GET"):
        try:
            resp = _open(url, 0, timeout, method)
            disp = "attachment" in (resp.headers.get("Content-Disposition", "") or "").lower()
            name = _name_from(resp, "")
            is_file = disp or not _is_html(resp) or looks_like_file(resp.geturl())
            size = int(resp.headers.get("Content-Length") or 0)
            ctype = (resp.headers.get_content_type() or "")
            streaming = ctype.startswith(("video/", "audio/")) or "mpegurl" in ctype or "dash" in ctype
            resp.close()
            return {"ok": True, "is_file": is_file, "name": name, "size": size, "media": streaming and not disp}
        except Exception as e:  # noqa: BLE001
            last = e
    return {"ok": False, "is_file": False, "name": "", "size": 0, "error": str(last)}


def _friendly(e):
    if isinstance(e, urllib.error.HTTPError):
        return {403: "The site refused the download (403). It may need you to sign in.",
                404: "File not found (404). The link may be old.",
                429: "Too many requests (429). Try again in a few minutes."}.get(e.code, f"The site answered {e.code}.")
    return "Connection problem: " + str(getattr(e, "reason", None) or e)


def download(url, stage: Path, hint="", limit=0.0, should_stop=lambda: False, on_progress=None, retries=6):
    """Download to stage/done/<name>, resuming a previous partial download. Returns the final path."""
    tmp, done = stage / "tmp", stage / "done"
    tmp.mkdir(parents=True, exist_ok=True)
    done.mkdir(parents=True, exist_ok=True)
    part, name_file = tmp / "data.part", tmp / "name.txt"
    attempt = 0
    while True:
        if should_stop():
            raise Stopped()
        start = part.stat().st_size if part.exists() else 0
        try:
            resp = _open(url, start)
            code = getattr(resp, "status", 200)
            if start and code != 206:
                start = 0            # server ignored the range: start over
            if _is_html(resp) and not (hint and Path(hint).suffix.lower() in (".html", ".htm")):
                resp.close()
                raise DownloadError("That link opens a web page, not a file. Open it in your browser and copy the "
                                    "real download link.")
            if name_file.exists() and start:
                name = name_file.read_text(encoding="utf-8")
            else:
                name = _name_from(resp, hint)
                name_file.write_text(name, encoding="utf-8")
            cr = resp.headers.get("Content-Range", "")
            m = re.search(r"/(\d+)$", cr)
            total = int(m.group(1)) if m else (int(resp.headers.get("Content-Length") or 0) + start or 0)
            t0, last_report, got = time.time(), 0.0, start
            with open(part, "ab" if start else "wb") as f:
                while True:
                    if should_stop():
                        resp.close()
                        raise Stopped()
                    chunk = resp.read(64 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    el = max(time.time() - t0, 1e-6)
                    speed = (got - start) / el
                    if limit and speed > limit:
                        time.sleep(min(1.0, ((got - start) / limit) - el))
                    now = time.time()
                    if on_progress and now - last_report > 0.25:
                        last_report = now
                        eta = (total - got) / speed if total and speed else 0
                        on_progress(got, total, speed, eta)
            if total and got < total:
                raise http.client.IncompleteRead(b"")
            if on_progress:
                on_progress(got, total or got, 0, 0)
            final = done / name
            shutil.move(str(part), str(final))
            return str(final)
        except Stopped:
            raise
        except DownloadError:
            raise
        except urllib.error.HTTPError as e:
            if e.code == 416 and part.exists():     # nothing left to fetch or bad range: restart cleanly
                part.unlink()
                attempt += 1
                if attempt > 2:
                    raise DownloadError(_friendly(e))
                continue
            raise DownloadError(_friendly(e))
        except (urllib.error.URLError, socket.timeout, ConnectionError, http.client.HTTPException, OSError) as e:
            attempt += 1
            if attempt > retries:
                raise DownloadError(_friendly(e))
            for _ in range(int(min(2 ** attempt, 10) * 5)):   # wait, but stay responsive to pause/cancel
                if should_stop():
                    raise Stopped()
                time.sleep(0.2)
