"""Sync your reading data (positions, bookmarks, highlights, notes, reader settings) between computers through a
shared folder (Dropbox, OneDrive, Google Drive, a USB or network drive) or a WebDAV server (Nextcloud, ownCloud…).
Books themselves are not copied. Highlights and bookmarks are merged item by item, so work done on two computers is kept;
a deletion on one computer is carried over to the other."""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from . import reader_notes as rn
from .media import MediaError

ROOT = "VidGrab Sync"


# ------------------------------------------------------------------ backends
class FolderBackend:
    def __init__(self, path):
        self.root = Path(path) / ROOT

    def check(self):
        if not Path(self.root.parent).is_dir():
            raise MediaError("That folder can't be found. If it is on a USB or network drive, connect it first.")
        try:
            (self.root / "notes").mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise MediaError(f"Can't write in that folder: {e}")

    def list(self, prefix):
        d = self.root / prefix
        return sorted(p.name for p in d.iterdir() if p.is_file() and not p.name.endswith(".part")) if d.is_dir() else []

    def read(self, name):
        try:
            return (self.root / name).read_bytes()
        except FileNotFoundError:
            return None

    def write(self, name, data):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".part")
        tmp.write_bytes(data)
        os.replace(tmp, p)


class WebDavBackend:
    def __init__(self, url, user="", password="", timeout=30):
        self.base = url.rstrip("/") + "/" + urllib.parse.quote(ROOT) + "/"
        self.user, self.password, self.timeout = user, password, timeout
        mgr = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        mgr.add_password(None, url, user, password)
        self.opener = urllib.request.build_opener(urllib.request.HTTPBasicAuthHandler(mgr))

    def _req(self, method, name="", data=None, headers=None, ok=(200, 201, 204, 207)):
        url = self.base + "/".join(urllib.parse.quote(x) for x in name.split("/")) if name else self.base
        req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
        if self.user:                       # send credentials at once: many servers don't answer with a challenge
            import base64
            tok = base64.b64encode(f"{self.user}:{self.password}".encode()).decode()
            req.add_header("Authorization", "Basic " + tok)
        try:
            with self.opener.open(req, timeout=self.timeout) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            if e.code in ok:
                return e.code, b""
            if e.code in (401, 403):
                raise MediaError("The server refused the user name or password.")
            if e.code == 404:
                return 404, b""
            raise MediaError(f"The server answered with an error ({e.code}).")
        except (urllib.error.URLError, OSError) as e:
            raise MediaError(f"Can't reach the server: {getattr(e, 'reason', e)}")

    def _mkcol(self, name=""):
        st, _ = self._req("MKCOL", name, ok=(200, 201, 204, 405, 301))
        return st

    def check(self):
        self._mkcol()
        self._mkcol("notes")
        st, _ = self._req("PROPFIND", "", headers={"Depth": "0"})
        if st == 404:
            raise MediaError("The address was not found on the server. Check the WebDAV address.")

    def list(self, prefix):
        st, body = self._req("PROPFIND", prefix + "/", headers={"Depth": "1", "Content-Type": "application/xml"})
        if st == 404 or not body:
            return []
        out = []
        try:
            for r in ET.fromstring(body).iter("{DAV:}response"):
                href = urllib.parse.unquote(r.findtext("{DAV:}href") or "")
                if href.endswith("/"):
                    continue
                out.append(href.rsplit("/", 1)[-1])
        except ET.ParseError:
            raise MediaError("The server's answer was not understood. Is this a WebDAV address?")
        return sorted(out)

    def read(self, name):
        st, body = self._req("GET", name)
        return None if st == 404 else body

    def write(self, name, data):
        self._req("PUT", name, data=data, headers={"Content-Type": "application/octet-stream"})


# ------------------------------------------------------------------ merging
def _dump(d):
    return json.dumps(d, ensure_ascii=False, sort_keys=True)


def merge_items(base, local, remote):
    """Three-way merge of {id: item}. `base` = what both sides agreed on at the last sync."""
    out = {}
    for k in set(local) | set(remote) | set(base):
        b, l, r = base.get(k), local.get(k), remote.get(k)
        if l is None and r is None:
            continue
        if l is None:                       # missing here
            if b is not None and _dump(r) == _dump(b):
                continue                    # deleted here, untouched there: stays deleted
            out[k] = r
        elif r is None:
            if b is not None and _dump(l) == _dump(b):
                continue                    # deleted there, untouched here
            out[k] = l
        elif _dump(l) == _dump(r):
            out[k] = l
        elif b is not None and _dump(l) == _dump(b):
            out[k] = r
        else:
            out[k] = l                      # changed on both: this computer wins
    return out


def merge_notes(base, local, remote):
    """base/local/remote: note-file dicts. -> merged note-file dict."""
    out = dict(remote or local or {})
    for key in ("annotations", "bookmarks"):
        def idx(d):
            return {x["id"]: x for x in (d or {}).get(key, []) if isinstance(x, dict) and "id" in x}
        merged = merge_items(idx(base), idx(local), idx(remote))
        if key == "annotations":
            out[key] = sorted(merged.values(), key=lambda a: (a.get("page", 0), (a.get("rects") or [[0, 0]])[0][1], a.get("id")))
        else:
            out[key] = sorted(merged.values(), key=lambda b: (b.get("page", 0), b.get("id")))
    for k in ("book", "title", "fingerprint"):
        if (local or {}).get(k):
            out[k] = local[k]
    return out


def merge_positions(local, remote):
    """{fp: entry} -> newest `opened` wins for each book."""
    out = dict(local)
    for fp, r in remote.items():
        l = out.get(fp)
        if l is None:
            out[fp] = dict(r, path="")
        elif r.get("opened", 0) > l.get("opened", 0):
            out[fp] = dict(r, path=l.get("path", ""))
    return out


# ------------------------------------------------------------------ the sync
def _load(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _safe_json(data):
    try:
        d = json.loads(data.decode("utf-8"))
        return d if isinstance(d, dict) else {}
    except (ValueError, AttributeError):
        return {}


def local_notes(folder):
    """{fp: (path, data)} for the highlight files in the notes folder."""
    out = {}
    folder = Path(folder)
    if folder.is_dir():
        for p in folder.glob("*.json"):
            if p.name.endswith(".damaged.json"):
                continue
            d = _load(p)
            if d.get("fingerprint"):
                out[d["fingerprint"]] = (p, d)
    return out


def sync(backend, state, notes_folder, base_file, progress=None):
    """Two-way sync. `state` is a ReaderState. Returns {"notes_changed": [fp…], "pulled": n, "pushed": n, ...}."""
    log = {"notes_changed": [], "pulled": 0, "pushed": 0, "books": 0}
    say = progress or (lambda *_: None)
    say("Connecting…")
    backend.check()
    base_all = _load(base_file)
    base_notes = base_all.get("notes", {})
    loc = local_notes(notes_folder)
    remote_names = {n[:-5]: n for n in backend.list("notes") if n.endswith(".json")}
    fps = sorted(set(loc) | set(remote_names))
    say("Merging highlights and bookmarks…")
    new_base = {}
    for fp in fps:
        lp, ld = loc.get(fp, (None, None))
        rd = _safe_json(backend.read("notes/" + remote_names[fp])) if fp in remote_names else None
        b = base_notes.get(fp)
        merged = merge_notes(b, ld, rd)
        text = json.dumps(merged, ensure_ascii=False, indent=1)
        if ld is None or _dump(merged) != _dump(ld):
            folder = Path(notes_folder)
            folder.mkdir(parents=True, exist_ok=True)
            path = lp or folder / f"{rn._safe(merged.get('title', 'book'))} [{fp[:8]}].json"
            tmp = path.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(path)
            log["pulled"] += 1
            log["notes_changed"].append(fp)
        if rd is None or _dump(merged) != _dump(rd):
            backend.write(f"notes/{fp}.json", text.encode("utf-8"))
            log["pushed"] += 1
        new_base[fp] = merged
    say("Merging reading positions…")
    raw = backend.read("reader-state.json")
    rs = _safe_json(raw) if raw else {}
    merged_books = merge_positions(state.books, rs.get("books", {}) if isinstance(rs.get("books"), dict) else {})
    log["books"] = len(merged_books)
    prefs = state.prefs
    if rs.get("prefs") and rs.get("prefs_time", 0) > getattr(state, "prefs_time", 0):
        prefs = rs["prefs"]
        state.prefs_time = rs["prefs_time"]
    changed_local = _dump(merged_books) != _dump(state.books) or prefs is not state.prefs
    state.books = merged_books
    state.prefs = dict(prefs)
    if changed_local:
        state.save()
    out = {"books": {k: dict(v, path="") for k, v in merged_books.items()}, "prefs": state.prefs,
           "prefs_time": getattr(state, "prefs_time", 0)}
    if raw is None or _dump(out) != _dump(rs):
        backend.write("reader-state.json", json.dumps(out, ensure_ascii=False).encode("utf-8"))
    Path(base_file).parent.mkdir(parents=True, exist_ok=True)
    Path(base_file).write_text(json.dumps({"notes": new_base, "time": time.time()}, ensure_ascii=False), encoding="utf-8")
    return log
