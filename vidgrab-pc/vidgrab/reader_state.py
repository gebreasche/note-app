"""Where you stopped in each book, and the list of recent books. Kept in the app's own data folder, never written
while Incognito is on."""
import json
import os
import time
from pathlib import Path

MAX_BOOKS = 200
MAX_RECENT = 20


def state_file():
    if os.environ.get("VIDGRAB_STATE_DIR"):
        d = Path(os.environ["VIDGRAB_STATE_DIR"])
        d.mkdir(parents=True, exist_ok=True)
        return d / "reader-state.json"
    from .paths import data_dir
    return data_dir() / "reader-state.json"


class ReaderState:
    def __init__(self, path=None):
        self.path = Path(path) if path else state_file()
        self.prefs_time = 0.0        # when the look/voice settings last changed (for syncing)
        self.prefs = {}              # reader look (theme, e-book font…): kept even in Incognito, it is not reading history
        self.books = {}              # fingerprint -> {path, title, page, frac, progress, bm, layout, opened}
        self._load()

    def _load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data.get("prefs"), dict):
                self.prefs = data["prefs"]
            self.prefs_time = float(data.get("prefs_time", 0) or 0)
            books = data.get("books", {})
            if isinstance(books, dict):
                self.books = {k: v for k, v in books.items() if isinstance(v, dict)}
        except (OSError, ValueError):
            self.books = {}

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if len(self.books) > MAX_BOOKS:
                keep = sorted(self.books.items(), key=lambda kv: kv[1].get("opened", 0), reverse=True)[:MAX_BOOKS]
                self.books = dict(keep)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"books": self.books, "prefs": self.prefs, "prefs_time": self.prefs_time}, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
            return True
        except OSError:
            return False

    # --- positions
    def get(self, fp):
        return self.books.get(fp)

    def remember(self, fp, path, title, page, frac, progress, bm, layout, font=0.0, persist=True, gfrac=-1.0,
                 tokens=None):
        """Record the reading position. Does nothing at all when persist is False (Incognito)."""
        if not persist:
            return False
        self.books[fp] = {"path": str(path), "title": title, "page": int(page), "frac": round(float(frac), 4),
                          "progress": round(float(progress), 4), "bm": bm or 0, "layout": layout, "font": font,
                          "gfrac": round(float(gfrac), 5), "tokens": list(tokens or []),
                          "opened": self._now()}
        return self.save()

    def forget(self, fp):
        if self.books.pop(fp, None) is not None:
            self.save()

    def _now(self):
        """Time of opening, always later than any earlier one (a coarse Windows clock can repeat itself)."""
        last = max((v.get("opened", 0) for v in self.books.values()), default=0)
        return max(time.time(), last + 0.001)

    def set_pref(self, key, value):
        self.prefs[key] = value
        self.prefs_time = time.time()
        return self.save()

    def set_prefs(self, prefs):
        self.prefs = dict(prefs)
        self.prefs_time = time.time()
        return self.save()

    # --- recent books
    def recent(self, limit=MAX_RECENT):
        rows = sorted(self.books.items(), key=lambda kv: kv[1].get("opened", 0), reverse=True)
        return [dict(v, fp=k) for k, v in rows[:limit]]
