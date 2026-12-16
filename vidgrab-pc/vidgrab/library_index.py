"""Library-wide full-text search: a small SQLite (FTS5) index of the text of every book in your chosen folders.
Only the text of books is stored (a cache you can delete any time); no reading history. Indexing runs in small
time slices on the GUI thread, so the window stays responsive, and only new or changed books are read again."""
import os
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from .reader_doc import NATIVE_EXTS, BookDoc

IMAGE_EXTS = {".svg", ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp"}
INDEX_EXTS = NATIVE_EXTS - IMAGE_EXTS
MAX_PAGE_CHARS = 200_000
SLICE_SECONDS = 0.03
MARK_A, MARK_B = "\x02", "\x03"
TOKENIZER = "unicode61 remove_diacritics 2"
SCHEMA_VERSION = 1


def index_file():
    if os.environ.get("VIDGRAB_STATE_DIR"):
        d = Path(os.environ["VIDGRAB_STATE_DIR"])
        d.mkdir(parents=True, exist_ok=True)
        return d / "library-index.sqlite"
    from .paths import data_dir
    return data_dir() / "library-index.sqlite"


@dataclass
class Result:
    path: str
    title: str
    page: int            # 0-based page in the layout used for indexing
    pages: int
    reflow: bool
    snippet: str         # plain text with MARK_A / MARK_B around the matches


def query_terms(text):
    """-> (fts5 query or '', term to look for inside a book). Words are matched as prefixes ("run" finds
    "running"); text in "quotes" must match as an exact phrase."""
    text = (text or "").strip()
    if not text:
        return "", ""
    phrases = re.findall(r'"([^"]+)"', text)
    rest = re.sub(r'"[^"]*"', " ", text)
    words = re.findall(r"\w+", rest, flags=re.UNICODE)
    parts, best = [], ""
    for ph in phrases:
        toks = re.findall(r"\w+", ph, flags=re.UNICODE)
        if toks:
            parts.append('"' + " ".join(toks) + '"')
            if len(" ".join(toks)) > len(best):
                best = " ".join(toks)
    for w in words:
        parts.append('"' + w + '"*')
        if not phrases and len(w) > len(best):
            best = w
    return " AND ".join(parts), best


class LibraryIndex:
    def __init__(self, path=None):
        self.path = Path(path) if path else index_file()
        self.db = None
        try:
            self._open()
        except sqlite3.DatabaseError:
            try:
                if self.db:
                    self.db.close()
                self.path.replace(self.path.with_suffix(".damaged.sqlite"))
            except OSError:
                pass
            self._open()

    def _open(self):
        self.db = sqlite3.connect(str(self.path), isolation_level=None)
        v = self.db.execute("PRAGMA user_version").fetchone()[0]
        if v not in (0, SCHEMA_VERSION):
            for t in ("fts", "pages", "files"):
                self.db.execute(f"DROP TABLE IF EXISTS {t}")
        self.db.executescript(f"""
            CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, size INTEGER, mtime INTEGER, pages INTEGER,
                textpages INTEGER, title TEXT, reflow INTEGER, ok INTEGER);
            CREATE TABLE IF NOT EXISTS pages(id INTEGER PRIMARY KEY, path TEXT, page INTEGER, text TEXT);
            CREATE INDEX IF NOT EXISTS pages_path ON pages(path);
            CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(text, content='pages', content_rowid='id',
                tokenize='{TOKENIZER}');
            CREATE TRIGGER IF NOT EXISTS pages_ai AFTER INSERT ON pages BEGIN
                INSERT INTO fts(rowid, text) VALUES (new.id, new.text); END;
            CREATE TRIGGER IF NOT EXISTS pages_ad AFTER DELETE ON pages BEGIN
                INSERT INTO fts(fts, rowid, text) VALUES ('delete', old.id, old.text); END;
            PRAGMA user_version = {SCHEMA_VERSION};
        """)
        self.db.execute("SELECT count(*) FROM fts").fetchone()      # raises if the file is damaged

    def close(self):
        try:
            self.db.close()
        except sqlite3.Error:
            pass

    # ---------------------------------------------------------------- what needs (re)reading
    @staticmethod
    def _stat(path):
        st = os.stat(path)
        return st.st_size, int(st.st_mtime)

    def scan(self, folders):
        """-> (paths to read, number of books already up to date). Also forgets books that are gone or outside
        the chosen folders."""
        found = {}
        for f in folders:
            for root, dirs, files in os.walk(f):
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                for n in files:
                    if Path(n).suffix.lower() in INDEX_EXTS:
                        p = str(Path(root) / n)
                        found[p] = None
        known = {r[0]: r[1:] for r in self.db.execute("SELECT path, size, mtime, ok, pages FROM files")}
        for gone in [p for p in known if p not in found]:
            self.remove(gone)
        todo, fresh = [], 0
        for p in sorted(found):
            try:
                size, mtime = self._stat(p)
            except OSError:
                continue
            k = known.get(p)       # (size, mtime, ok, pages); pages -1 = could not be read, not retried until it changes
            if k and k[0] == size and k[1] == mtime and (k[2] == 1 or k[3] == -1):
                fresh += 1
            else:
                todo.append(p)
        return todo, fresh

    def remove(self, path):
        self.db.execute("DELETE FROM pages WHERE path=?", (path,))
        self.db.execute("DELETE FROM files WHERE path=?", (path,))

    # ---------------------------------------------------------------- writing one book
    def begin_file(self, path):
        size, mtime = self._stat(path)
        self.db.execute("BEGIN")
        self.db.execute("DELETE FROM pages WHERE path=?", (path,))
        self.db.execute("INSERT OR REPLACE INTO files VALUES (?,?,?,?,?,?,?,0)", (path, size, mtime, 0, 0, "", 0))

    def add_page(self, path, page, text):
        self.db.execute("INSERT INTO pages(path, page, text) VALUES (?,?,?)", (path, page, text))

    def finish_file(self, path, pages, textpages, title, reflow):
        self.db.execute("UPDATE files SET pages=?, textpages=?, title=?, reflow=?, ok=1 WHERE path=?",
                        (pages, textpages, title, int(reflow), path))
        self.db.execute("COMMIT")

    def abort_file(self):
        try:
            self.db.execute("ROLLBACK")
        except sqlite3.Error:
            pass

    def mark_unreadable(self, path):
        try:
            size, mtime = self._stat(path)
        except OSError:
            return
        self.db.execute("INSERT OR REPLACE INTO files VALUES (?,?,?,?,?,?,?,0)", (path, size, mtime, -1, 0, "", 0))

    # ---------------------------------------------------------------- reading
    def stats(self):
        """-> (books searchable, books with no text (scans), books that could not be read)"""
        r = self.db.execute("SELECT sum(ok=1 AND textpages>0), sum(ok=0 AND pages=-1) FROM files").fetchone()
        return int(r[0] or 0), len(self.textless()), int(r[1] or 0)

    def textless(self):
        """Scanned books with no text and no searchable copy next to them yet."""
        out = []
        for (path,) in self.db.execute("SELECT path FROM files WHERE ok=1 AND textpages=0 ORDER BY path"):
            p = Path(path)
            if p.name.endswith(" (searchable).pdf") or p.with_name(p.stem + " (searchable).pdf").exists():
                continue
            out.append(path)
        return out

    def search(self, text, limit=200, per_book=4):
        q, _term = query_terms(text)
        if not q:
            return []
        try:
            rows = self.db.execute(
                "SELECT p.path, p.page, snippet(fts, 0, ?, ?, '…', 16), f.title, f.pages, f.reflow "
                "FROM fts JOIN pages p ON p.id = fts.rowid JOIN files f ON f.path = p.path "
                "WHERE fts MATCH ? ORDER BY bm25(fts) LIMIT 3000", (MARK_A, MARK_B, q)).fetchall()
        except sqlite3.OperationalError:
            return []                                    # a query the engine cannot read
        groups = {}
        for path, page, snip, title, pages, reflow in rows:
            g = groups.setdefault(path, [])
            if len(g) < per_book:
                g.append(Result(path, title or Path(path).stem, page, pages, bool(reflow), " ".join(snip.split())))
        out = []
        for g in groups.values():
            out += sorted(g, key=lambda r: r.page)
            if len(out) >= limit:
                break
        return out[:limit]


class IndexJob(QObject):
    progress = Signal(int, int, str)      # books done, books to do, current file name
    finished = Signal(int, int)           # read, could not be read

    def __init__(self, index, parent=None):
        super().__init__(parent)
        self.index = index
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._tick)
        self.running = False
        self.todo, self.total, self.done, self.failed = [], 0, 0, 0
        self.cur = None            # (path, BookDoc, next page, text pages)

    def start(self, folders):
        self.cancel()
        folders = [f for f in folders if Path(f).is_dir()]
        self.todo, fresh = self.index.scan(folders)
        self.total, self.done, self.failed = len(self.todo), 0, 0
        self.fresh = fresh
        if not self.todo:
            self.running = False
            self.finished.emit(0, 0)
            return
        self.running = True
        self._timer.start()

    def cancel(self):
        self._timer.stop()
        if self.cur:
            self.index.abort_file()
            try:
                self.cur[1].close()
            except Exception:  # noqa: BLE001
                pass
            self.cur = None
        self.running = False

    def _open_next(self):
        while self.todo:
            path = self.todo.pop(0)
            try:
                doc = BookDoc(path, allow_convert=False)       # plain text is enough for searching; no slow conversions
                if doc.page_count == 0:
                    raise ValueError("empty")
                self.index.begin_file(path)
            except Exception:  # noqa: BLE001  (DRM, damaged, password, vanished…)
                self.index.mark_unreadable(path)
                self.failed += 1
                self.done += 1
                continue
            self.cur = [path, doc, 0, 0]
            self.progress.emit(self.done, self.total, Path(path).name)
            return True
        return False

    def _tick(self):
        if not self.running:
            return
        if not self.cur and not self._open_next():
            self.running = False
            self.finished.emit(self.total - self.failed, self.failed)
            return
        path, doc, nxt, textpages = self.cur
        end = time.perf_counter() + SLICE_SECONDS
        try:
            while nxt < doc.page_count and time.perf_counter() < end:
                text = (doc.page_text(nxt) or "")[:MAX_PAGE_CHARS]
                if text.strip():
                    self.index.add_page(path, nxt, text)
                    textpages += 1
                nxt += 1
            if nxt >= doc.page_count:
                self.index.finish_file(path, doc.page_count, textpages, doc.title, doc.reflowable)
                doc.close()
                self.cur = None
                self.done += 1
                self.progress.emit(self.done, self.total, Path(path).name)
            else:
                self.cur = [path, doc, nxt, textpages]
        except Exception:  # noqa: BLE001
            self.index.abort_file()
            try:
                doc.close()
            except Exception:  # noqa: BLE001
                pass
            self.cur = None
            self.index.mark_unreadable(path)
            self.failed += 1
            self.done += 1
        self._timer.start()
