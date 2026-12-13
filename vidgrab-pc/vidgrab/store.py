"""Free, legal catalogs for books and apps.

Books: Project Gutenberg (public domain) and the Internet Archive (open, freely downloadable texts).
Apps:  F-Droid (open-source Android apps, signed by F-Droid) and GitHub releases (published by the developers).
"""
import gzip
import json
import re
import xml.etree.ElementTree as ET
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Callable, Optional

from .filedl import UA
from .media import safe_name


class StoreError(Exception):
    pass


@dataclass
class Opt:
    label: str
    url: str
    filename: str = ""
    size: int = 0


@dataclass
class Result:
    title: str
    subtitle: str = ""
    thumb: str = ""
    source: str = ""
    category: str = "Book"
    page_url: str = ""
    options: Optional[list] = None            # ready-made download options, or None to load on demand
    fetch: Optional[Callable] = None          # () -> list[Opt]


LANGS = {  # shown name -> (gutendex 2-letter, archive.org 3-letter)
    "Any language": (None, None), "English": ("en", "eng"), "Amharic": ("am", "amh"), "Arabic": ("ar", "ara"),
    "French": ("fr", "fre"), "German": ("de", "ger"), "Spanish": ("es", "spa"), "Italian": ("it", "ita"),
    "Portuguese": ("pt", "por"), "Russian": ("ru", "rus"), "Chinese": ("zh", "chi"),
}


def fmt_size(n):
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024


def http_json(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json",
                                               "Accept-Encoding": "gzip"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            if r.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
    except urllib.error.HTTPError as e:
        host = urllib.parse.urlparse(url).netloc
        if e.code in (403, 429) and "github" in host:
            raise StoreError("GitHub's free search limit was reached. Wait a few minutes and try again.")
        raise StoreError(f"{host} answered with error {e.code}.")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise StoreError("Could not reach the website. Check your internet connection.")
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        raise StoreError("The website sent an answer this app doesn't understand.")


def _q(s):
    return urllib.parse.quote(s, safe="")


# ------------------------------------------------------------------ books
GUT_FORMATS = [("application/epub+zip", "EPUB", "epub"), ("application/x-mobipocket-ebook", "Kindle (MOBI)", "mobi"),
               ("application/pdf", "PDF", "pdf"), ("text/plain", "Plain text", "txt"), ("text/html", "Web page (HTML)", "html")]


def _person(name):
    if "," in (name or ""):
        last, first = name.split(",", 1)
        return f"{first.strip()} {last.strip()}"
    return name or ""


def _gutenberg_options(book_id, title):
    """Gutenberg's own stable download addresses."""
    base, name = f"https://www.gutenberg.org/ebooks/{book_id}", safe_name(title or f"book {book_id}")[:100]
    return [Opt("EPUB", f"{base}.epub3.images", f"{name}.epub"),
            Opt("Kindle (MOBI)", f"{base}.kf8.images", f"{name}.mobi"),
            Opt("Plain text", f"{base}.txt.utf-8", f"{name}.txt"),
            Opt("Web page (HTML)", f"{base}.html.images", f"{name}.html")]


def _gutenberg_opds(query):
    """Fallback: Project Gutenberg's official catalog feed (used when gutendex.com is down)."""
    url = "https://www.gutenberg.org/ebooks/search.opds/?query=" + _q(query)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            root = ET.fromstring(r.read())
    except (urllib.error.URLError, TimeoutError, OSError, ET.ParseError):
        raise StoreError("Could not reach Project Gutenberg. Check your internet connection.")
    ns = {"a": "http://www.w3.org/2005/Atom"}
    out = []
    for e in root.findall("a:entry", ns):
        href = next((l.get("href", "") for l in e.findall("a:link", ns)
                     if re.search(r"/ebooks/\d+\.opds", l.get("href", ""))), "")
        m = re.search(r"/ebooks/(\d+)\.opds", href)
        if not m:
            continue
        bid = m.group(1)
        title = (e.findtext("a:title", "", ns) or "Untitled").strip()
        author = (e.findtext("a:content", "", ns) or "").strip()
        out.append(Result(
            title=title, subtitle=author, source="Project Gutenberg", page_url=f"https://www.gutenberg.org/ebooks/{bid}",
            thumb=f"https://www.gutenberg.org/cache/epub/{bid}/pg{bid}.cover.medium.jpg",
            options=_gutenberg_options(bid, title)))
    return out[:30]


def search_gutenberg(query, lang=None):
    try:
        data = http_json(f"https://gutendex.com/books?search={_q(query)}" + (f"&languages={lang}" if lang else ""))
    except StoreError:
        return _gutenberg_opds(query)
    out = []
    for b in (data.get("results") or [])[:32]:
        fm = b.get("formats") or {}
        opts, seen = [], set()
        for mime, label, ext in GUT_FORMATS:
            u = next((v for k, v in fm.items() if k.split(";")[0] == mime), None)
            if u and label not in seen and not u.endswith(".zip"):
                seen.add(label)
                opts.append(Opt(label, u, f"{safe_name(b.get('title', 'book'))[:100]}.{ext}"))
        if not opts:
            continue
        authors = ", ".join(_person(a.get("name")) for a in (b.get("authors") or [])[:2])
        langs = "/".join(b.get("languages") or [])
        out.append(Result(
            title=b.get("title") or "Untitled", thumb=fm.get("image/jpeg", ""), source="Project Gutenberg",
            subtitle=" · ".join(x for x in (authors, langs, f"{b.get('download_count', 0):,} downloads") if x),
            page_url=f"https://www.gutenberg.org/ebooks/{b.get('id')}", options=opts))
    return out


ARCHIVE_EXTS = [("epub", "EPUB"), ("pdf", "PDF"), ("mobi", "Kindle (MOBI)"), ("azw3", "Kindle (AZW3)"),
                ("txt", "Plain text"), ("djvu", "DjVu"), ("cbz", "Comic (CBZ)")]


def archive_options(identifier, title=""):
    meta = http_json(f"https://archive.org/metadata/{_q(identifier)}")
    md = meta.get("metadata") or {}
    if str(md.get("access-restricted-item", "")).lower() == "true":
        raise StoreError("This book can only be borrowed on archive.org, not downloaded.")
    best = {}
    for f in meta.get("files") or []:
        name = f.get("name", "")
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if ext not in dict(ARCHIVE_EXTS) or "/" in name or name.endswith(("_meta.xml", "_files.xml")):
            continue
        size = int(f.get("size") or 0)
        # keep the original (not generated) file when several of the same type exist
        score = (f.get("source") == "original", size)
        if ext not in best or score > best[ext][0]:
            best[ext] = (score, name, size)
    opts = []
    for ext, label in ARCHIVE_EXTS:
        if ext in best:
            _, name, size = best[ext]
            opts.append(Opt(f"{label} · {fmt_size(size)}", f"https://archive.org/download/{_q(identifier)}/{_q(name)}",
                            f"{safe_name(title or identifier)[:100]}.{ext}", size))
    if not opts:
        raise StoreError("This item has no downloadable book files.")
    return opts


def search_archive(query, lang=None):
    q = f"({query}) AND mediatype:(texts) AND -access-restricted-item:true"
    if lang:
        q += f" AND language:({lang})"
    params = [("q", q), ("fl[]", "identifier"), ("fl[]", "title"), ("fl[]", "creator"), ("fl[]", "downloads"),
              ("sort[]", "downloads desc"), ("rows", "30"), ("page", "1"), ("output", "json")]
    data = http_json("https://archive.org/advancedsearch.php?" + urllib.parse.urlencode(params))
    out = []
    for d in (data.get("response") or {}).get("docs") or []:
        ident = d.get("identifier")
        if not ident:
            continue
        title = d.get("title") or ident
        creator = d.get("creator")
        creator = ", ".join(creator[:2]) if isinstance(creator, list) else (creator or "")
        dl = d.get("downloads")
        out.append(Result(
            title=title if isinstance(title, str) else str(title[0]),
            subtitle=" · ".join(x for x in (creator, f"{int(dl):,} downloads" if str(dl).isdigit() else "") if x),
            thumb=f"https://archive.org/services/img/{_q(ident)}", source="Internet Archive",
            page_url=f"https://archive.org/details/{_q(ident)}",
            fetch=lambda ident=ident, title=title: archive_options(ident, title if isinstance(title, str) else ident)))
    return out


def search_books(query, source="All free sources", lang_name="Any language"):
    g, a = LANGS.get(lang_name, (None, None))
    results, errors = [], []
    jobs = []
    if source in ("All free sources", "Project Gutenberg"):
        jobs.append(lambda: search_gutenberg(query, g))
    if source in ("All free sources", "Internet Archive"):
        jobs.append(lambda: search_archive(query, a))
    for j in jobs:
        try:
            results += j()
        except StoreError as e:
            errors.append(str(e))
    if not results and errors:
        raise StoreError(errors[0])
    return results


# --------------------------------------------------------------------- apps
def _pkg_from(app):
    for k in ("package", "packageName", "id"):
        if isinstance(app.get(k), str) and "." in app[k]:
            return app[k]
    m = re.search(r"/packages/([A-Za-z0-9_.]+)", app.get("url", "") or app.get("link", "") or "")
    return m.group(1) if m else ""


def fdroid_options(pkg):
    data = http_json(f"https://f-droid.org/api/v1/packages/{_q(pkg)}")
    pk = data.get("packages") or []
    sug = data.get("suggestedVersionCode")
    pk = sorted(pk, key=lambda p: p.get("versionCode", 0), reverse=True)
    opts = []
    for p in pk[:4]:
        vc = p.get("versionCode")
        if vc is None:
            continue
        tag = " (recommended)" if vc == sug else ""
        opts.append(Opt(f"Version {p.get('versionName', vc)}{tag} · APK",
                        f"https://f-droid.org/repo/{_q(pkg)}_{vc}.apk", f"{pkg}_{p.get('versionName', vc)}.apk"))
    if not opts and sug:
        opts.append(Opt("Latest · APK", f"https://f-droid.org/repo/{_q(pkg)}_{sug}.apk", f"{pkg}.apk"))
    if not opts:
        raise StoreError("No download found for this app on F-Droid.")
    opts.sort(key=lambda o: "recommended" not in o.label)
    return opts


def search_fdroid(query):
    data = http_json(f"https://search.f-droid.org/api/search_apps?q={_q(query)}&lang=en")
    apps = data.get("apps") if isinstance(data, dict) else data
    out = []
    for a in (apps or [])[:30]:
        if not isinstance(a, dict):
            continue
        pkg = _pkg_from(a)
        if not pkg:
            continue
        out.append(Result(
            title=a.get("name") or pkg, subtitle=a.get("summary") or pkg, thumb=a.get("icon") or "",
            source="F-Droid (open source)", category="App",
            page_url=a.get("url") or f"https://f-droid.org/packages/{pkg}/",
            fetch=lambda pkg=pkg: fdroid_options(pkg)))
    return out


GH_ANDROID = {".apk"}
GH_WINDOWS = {".exe", ".msi", ".msix", ".zip", ".7z"}
GH_ALL = GH_ANDROID | GH_WINDOWS | {".dmg", ".appimage", ".deb", ".rpm", ".xapk"}


def github_options(full_name, exts):
    rels = http_json(f"https://api.github.com/repos/{full_name}/releases?per_page=6")
    for rel in rels if isinstance(rels, list) else []:
        if rel.get("draft"):
            continue
        opts = []
        for a in rel.get("assets") or []:
            name = a.get("name", "")
            ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
            if ext in exts and not re.search(r"(source|src|debug|symbols)", name, re.I):
                opts.append(Opt(f"{name} · {fmt_size(a.get('size'))}", a.get("browser_download_url", ""), name,
                                int(a.get("size") or 0)))
        if opts:
            order = {".exe": 0, ".msi": 1, ".apk": 0, ".zip": 2}
            opts.sort(key=lambda o: (order.get("." + o.filename.rsplit(".", 1)[-1].lower(), 5), o.filename))
            return opts[:12]
    raise StoreError("This project has no downloadable program files in its recent releases.")


def search_github(query, exts):
    data = http_json(f"https://api.github.com/search/repositories?q={_q(query)}&sort=stars&per_page=20")
    out = []
    for r in data.get("items") or []:
        full = r.get("full_name")
        if not full or r.get("archived"):
            continue
        out.append(Result(
            title=full, subtitle=" · ".join(x for x in (f"★ {r.get('stargazers_count', 0):,}",
                                                        (r.get("description") or "")[:110]) if x),
            thumb=(r.get("owner") or {}).get("avatar_url", ""), source="GitHub releases (from the developer)",
            category="App", page_url=r.get("html_url", ""),
            fetch=lambda full=full: github_options(full, exts)))
    return out


def search_apps(query, platform="Android (APK)", source="F-Droid (open source)"):
    if platform.startswith("Android") and source.startswith("F-Droid"):
        return search_fdroid(query)
    exts = GH_ANDROID if platform.startswith("Android") else GH_WINDOWS if platform.startswith("Windows") else GH_ALL
    return search_github(query, exts)
