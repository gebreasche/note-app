"""Version history for the editor: keeps earlier copies of a document so you can go back or compare.

Copies live in the VidGrab data folder (one small folder per document). With Incognito on, copies are kept in memory only
and vanish when VidGrab closes.
"""
import hashlib
import json
import os
import tempfile
import time
import uuid
from pathlib import Path

MAX_BYTES = 40 * 1024 * 1024


class VersionStore:
    def __init__(self, folder, persist_fn=lambda: True, keep=30):
        self.folder = Path(folder)
        self.persist_fn = persist_fn
        self.keep = keep
        self.mem = {}                    # path key -> [meta + data]
        self._tmp = None

    @staticmethod
    def key(path):
        return hashlib.sha1(str(Path(path).resolve()).lower().encode("utf-8")).hexdigest()[:16]

    # ---------------------------------------------------------------- listing
    def _dir(self, path):
        return self.folder / self.key(path)

    def _index(self, path):
        f = self._dir(path) / "index.json"
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def _write_index(self, path, items):
        d = self._dir(path)
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.json").write_text(json.dumps(items), encoding="utf-8")

    def list(self, path):
        """-> [{id, time, label, size, ext}] newest first (disk copies and this session's in-memory copies)."""
        items = [dict(i) for i in self._index(path) if (self._dir(path) / i["file"]).is_file()]
        items += [{k: v for k, v in m.items() if k != "data"} for m in self.mem.get(self.key(path), [])]
        return sorted(items, key=lambda i: (i["time"], i["id"]), reverse=True)

    # ---------------------------------------------------------------- adding
    def add(self, path, data, ext, label="", force=False):
        """Stores a copy; -> its id, or None when it is too large or identical to the newest copy."""
        if not data or len(data) > MAX_BYTES:
            return None
        digest = hashlib.sha1(data).hexdigest()
        existing = self.list(path)
        if existing and existing[0].get("sha") == digest and not force:
            return None
        now = time.time()
        if existing:
            now = max(now, existing[0]["time"] + 0.001)              # strictly newer, even where the clock ticks coarsely (Windows)
        vid = f"{int(now * 1000)}{uuid.uuid4().hex[:4]}"
        meta = {"id": vid, "time": now, "label": label, "size": len(data), "ext": ext, "sha": digest, "file": f"{vid}.{ext}"}
        if self.persist_fn():
            d = self._dir(path)
            d.mkdir(parents=True, exist_ok=True)
            (d / meta["file"]).write_bytes(data)
            items = self._index(path) + [meta]
            items.sort(key=lambda i: i["time"])
            while len(items) > self.keep:
                old = items.pop(0)
                try:
                    (d / old["file"]).unlink()
                except OSError:
                    pass
            self._write_index(path, items)
        else:
            lst = self.mem.setdefault(self.key(path), [])
            lst.append(dict(meta, data=data))
            del lst[:-self.keep]
        return vid

    # ---------------------------------------------------------------- reading
    def read(self, path, vid):
        for m in self.mem.get(self.key(path), []):
            if m["id"] == vid:
                return m["data"]
        for i in self._index(path):
            if i["id"] == vid:
                return (self._dir(path) / i["file"]).read_bytes()
        raise KeyError(vid)

    def file_for(self, path, vid):
        """A real file holding that version (a temporary one for in-memory copies)."""
        for i in self._index(path):
            if i["id"] == vid and (self._dir(path) / i["file"]).is_file():
                return self._dir(path) / i["file"]
        for m in self.mem.get(self.key(path), []):
            if m["id"] == vid:
                if self._tmp is None:
                    self._tmp = tempfile.mkdtemp(prefix="vg-ver-")
                f = Path(self._tmp) / m["file"]
                f.write_bytes(m["data"])
                return f
        raise KeyError(vid)

    def delete(self, path, vid):
        d = self._dir(path)
        items = self._index(path)
        keep = []
        for i in items:
            if i["id"] == vid:
                try:
                    (d / i["file"]).unlink()
                except OSError:
                    pass
            else:
                keep.append(i)
        if len(keep) != len(items):
            self._write_index(path, keep)
        key = self.key(path)
        if key in self.mem:
            self.mem[key] = [m for m in self.mem[key] if m["id"] != vid]

    def forget_memory(self):
        self.mem.clear()
        if self._tmp:
            import shutil
            shutil.rmtree(self._tmp, ignore_errors=True)
            self._tmp = None
