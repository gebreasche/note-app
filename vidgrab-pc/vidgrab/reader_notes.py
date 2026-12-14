"""Highlights and notes: selection maths, saving to a plain JSON file, and re-finding highlights after the text of an
e-book re-flows (so a highlight stays on its words when you change the text size)."""
import hashlib
import json
import os
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

COLORS = {"Yellow": "#FFEB3B", "Green": "#9CCC65", "Blue": "#4FC3F7", "Pink": "#F48FB1", "Orange": "#FFB74D"}
DEFAULT_COLOR = "Yellow"
CONTEXT = 4       # words kept before/after a highlight to tell repeated phrases apart


@dataclass
class Annotation:
    id: str
    page: int                 # page where it starts (0-based) in the layout it was made in
    text: str
    rects: list               # [[x0, y0, x1, y1]] on that page
    color: str = DEFAULT_COLOR
    note: str = ""
    created: str = ""
    before: list = field(default_factory=list)
    after: list = field(default_factory=list)
    layout: str = ""          # text size it was made at (reflowable books); "" for fixed-layout
    bm_start: int = 0         # bookmark of the page start / next page start (reflowable books)
    bm_end: int = 0

    @property
    def tokens(self):
        return self.text.split()


@dataclass
class Bookmark:
    id: str
    page: int
    label: str
    created: str = ""
    layout: str = ""
    bm: int = 0               # bookmark of the page start (reflowable books)


def bookmark_page(doc, b):
    """The page a bookmark points to in the current layout."""
    if doc.reflowable and b.bm and b.layout != doc.layout_signature():
        p = doc.page_of_bookmark(b.bm)
        if p is not None:
            return max(0, min(doc.page_count - 1, p))
    return max(0, min(doc.page_count - 1, b.page))


# ------------------------------------------------------------------ selecting words on a page
def nearest_word(words, x, y):
    """Index of the word closest to a point (points are in page coordinates). None if the page has no words."""
    best, bi = None, None
    for i, (x0, y0, x1, y1, _t, _l) in enumerate(words):
        dx = max(x0 - x, 0, x - x1)
        dy = max(y0 - y, 0, y - y1)
        d = dx * dx + dy * dy * 4          # a line above/below costs more than a word beside
        if best is None or d < best:
            best, bi = d, i
    return bi


def word_at(words, x, y, slack=1.5):
    """Index of the word whose box contains the point (with a little slack), else None."""
    for i, (x0, y0, x1, y1, _t, _l) in enumerate(words):
        if x0 - slack <= x <= x1 + slack and y0 - slack <= y <= y1 + slack:
            return i
    return None


def line_rects(words, i, j):
    """One merged rectangle per text line for words i..j (inclusive)."""
    out, cur, key = [], None, None
    for w in words[i:j + 1]:
        if w[5] != key:
            if cur:
                out.append(cur)
            cur, key = [w[0], w[1], w[2], w[3]], w[5]
        else:
            cur = [min(cur[0], w[0]), min(cur[1], w[1]), max(cur[2], w[2]), max(cur[3], w[3])]
    if cur:
        out.append(cur)
    return out


def make_selection(words, a, b):
    """-> (text, rects, before, after) for the words between indexes a and b (either order)."""
    i, j = (a, b) if a <= b else (b, a)
    text = " ".join(w[4] for w in words[i:j + 1])
    before = [w[4] for w in words[max(0, i - CONTEXT):i]]
    after = [w[4] for w in words[j + 1:j + 1 + CONTEXT]]
    return text, line_rects(words, i, j), before, after


# ------------------------------------------------------------------ re-anchoring after the text re-flows
def _find_matches(tokens, flat):
    """All start positions in flat [(page, widx, text)] where the token sequence occurs."""
    n = len(tokens)
    if not n:
        return []
    texts = [f[2] for f in flat]
    return [k for k in range(len(texts) - n + 1) if texts[k:k + n] == tokens]


def resolve(doc, ann):
    """Where does this highlight sit in the book as it is laid out right now?
    -> {page: [rects]} (may be empty if the words can't be found any more)."""
    if not doc.reflowable or ann.layout == doc.layout_signature():
        return {ann.page: [list(r) for r in ann.rects]}
    n = doc.page_count
    start = doc.page_of_bookmark(ann.bm_start) if ann.bm_start else None
    end = doc.page_of_bookmark(ann.bm_end) if ann.bm_end else None
    if start is None:
        return {}
    if end is None or end < start:
        end = start + 2
    lo, hi = max(0, start - 1), min(n - 1, end + 1)
    flat = []
    for p in range(lo, hi + 1):
        flat += [(p, k, w[4]) for k, w in enumerate(doc.page_words(p))]
    tokens = ann.tokens
    matches = _find_matches(tokens, flat)
    if not matches:
        return {}

    def score(k):
        pre = [f[2] for f in flat[max(0, k - len(ann.before)):k]]
        post = [f[2] for f in flat[k + len(tokens):k + len(tokens) + len(ann.after)]]
        return sum(a == b for a, b in zip(reversed(pre), reversed(ann.before))) + sum(
            a == b for a, b in zip(post, ann.after))

    k = max(matches, key=lambda m: (score(m), -m))
    out = {}
    for page in {f[0] for f in flat[k:k + len(tokens)]}:
        idx = [f[1] for f in flat[k:k + len(tokens)] if f[0] == page]
        out[page] = line_rects(doc.page_words(page), min(idx), max(idx))
    return out


# ------------------------------------------------------------------ files
def fingerprint(path):
    """Identifies the same book even if it is renamed or moved: size + hash of the start and end of the file."""
    p = Path(path)
    size = p.stat().st_size
    h = hashlib.sha256(str(size).encode())
    with open(p, "rb") as f:
        h.update(f.read(1 << 20))
        if size > (2 << 20):
            f.seek(-(1 << 20), os.SEEK_END)
            h.update(f.read(1 << 20))
    return h.hexdigest()


def notes_dir():
    """Documents\\VidGrab Notes (the VIDGRAB_NOTES_DIR variable overrides it; the tests use that)."""
    if os.environ.get("VIDGRAB_NOTES_DIR"):
        return Path(os.environ["VIDGRAB_NOTES_DIR"])
    return Path(os.path.expanduser("~")) / "Documents" / "VidGrab Notes"


def _safe(name):
    return re.sub(r"[^\w .-]+", "", name, flags=re.UNICODE).strip(" .")[:60] or "book"


class NoteStore:
    """All highlights of one book, kept in a readable JSON file in Documents\\VidGrab Notes.
    With `persist=False` (Incognito) nothing is ever written; highlights live only until the book is closed."""

    def __init__(self, book_path, title, folder=None, persist=True):
        self.book_path, self.title = str(book_path), title
        self.fp = fingerprint(book_path)
        self.folder = Path(folder) if folder else notes_dir()
        self.persist = persist
        self.path = self.folder / f"{_safe(title)} [{self.fp[:8]}].json"
        self.items = []
        self.bookmarks = []
        self.volatile = set()        # made while Incognito was on: never written to disk
        self.warning = ""
        self._load()

    def _load(self):
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.items = [Annotation(**a) for a in data.get("annotations", [])]
            self.bookmarks = [Bookmark(**b) for b in data.get("bookmarks", [])]
        except Exception:  # noqa: BLE001
            self.items, self.bookmarks = [], []
            self.warning = "The saved notes for this book were damaged; a copy was kept next to them."
            try:
                self.path.replace(self.path.with_suffix(".damaged.json"))
            except OSError:
                pass

    def save(self):
        if not self.persist:
            return True
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            data = {"book": Path(self.book_path).name, "title": self.title, "fingerprint": self.fp,
                    "annotations": [asdict(a) for a in self.items if a.id not in self.volatile],
                    "bookmarks": [asdict(b) for b in self.bookmarks if b.id not in self.volatile]}
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self.path)
            return True
        except OSError as e:
            self.warning = f"Could not save notes: {e}"
            return False

    # --- editing
    def add(self, page, text, rects, before, after, color, doc):
        a = Annotation(uuid.uuid4().hex[:12], page, text, rects, color, "", time.strftime("%Y-%m-%d %H:%M"),
                       before, after, doc.layout_signature(), 0, 0)
        if doc.reflowable:
            a.bm_start = doc.bookmark_of_page(page) or 0
            a.bm_end = doc.bookmark_of_page(page + 1) if page + 1 < doc.page_count else 0
            a.bm_end = a.bm_end or 0
        if not self.persist:
            self.volatile.add(a.id)
        self.items.append(a)
        self.items.sort(key=lambda x: (x.page, x.rects[0][1] if x.rects else 0, x.rects[0][0] if x.rects else 0))
        self.save()
        return a

    def get(self, ann_id):
        return next((a for a in self.items if a.id == ann_id), None)

    def update(self, ann_id, **kw):
        a = self.get(ann_id)
        if a:
            for k, v in kw.items():
                setattr(a, k, v)
            self.save()
        return a

    def delete(self, ann_id):
        self.items = [a for a in self.items if a.id != ann_id]
        self.save()

    # --- bookmarks
    def bookmark_on(self, page, doc):
        """The bookmark on this page (in the current layout), if any."""
        return next((b for b in self.bookmarks if bookmark_page(doc, b) == page), None)

    def add_bookmark(self, page, label, doc):
        b = Bookmark(uuid.uuid4().hex[:12], page, label, time.strftime("%Y-%m-%d %H:%M"), doc.layout_signature(),
                     doc.bookmark_of_page(page) or 0)
        if not self.persist:
            self.volatile.add(b.id)
        self.bookmarks.append(b)
        self.save()
        return b

    def rename_bookmark(self, bid, label):
        for b in self.bookmarks:
            if b.id == bid:
                b.label = label
        self.save()

    def delete_bookmark(self, bid):
        self.bookmarks = [b for b in self.bookmarks if b.id != bid]
        self.save()

    # --- export
    def export_markdown(self):
        out = [f"# Highlights and notes — {self.title}", ""]
        if self.bookmarks:
            out += ["## Bookmarks", ""] + [f"- page {b.page + 1}: {b.label}" for b in self.bookmarks] + [""]
        for a in self.items:
            out.append(f"> {a.text}")
            out.append(f"> — page {a.page + 1}" + (f" · {a.color.lower()}" if a.color else ""))
            if a.note:
                out += ["", a.note]
            out.append("")
        return "\n".join(out)

    def export_text(self):
        out = [f"Highlights and notes - {self.title}", ""]
        for a in self.items:
            out.append(f"[page {a.page + 1}] {a.text}")
            if a.note:
                out.append(f"    Note: {a.note}")
            out.append("")
        return "\n".join(out)
