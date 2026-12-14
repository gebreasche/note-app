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

KINDS = ("highlight", "underline", "strike", "sticky")
KIND_WORDS = {"highlight": "", "underline": "underlined", "strike": "struck through", "sticky": "sticky note"}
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
    bm_start: int = 0         # (old versions) bookmark of the page start; no longer written
    bm_end: int = 0
    gfrac: float = -1.0       # where in the book (0..1), to know where to look after the text re-flows
    kind: str = "highlight"   # highlight | underline | strike | sticky (a pinned note; text is the word it sits next to)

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
    bm: int = 0               # (old versions) no longer written
    tokens: list = field(default_factory=list)    # first words of the page, to find it again after a re-flow
    gfrac: float = -1.0


def bookmark_page(doc, b):
    """The page a bookmark points to in the current layout."""
    n = doc.page_count
    if doc.reflowable and b.layout != doc.layout_signature():
        if b.gfrac >= 0:
            return locate_page(doc, b.tokens, b.gfrac)
        if b.bm:
            p = doc.page_of_bookmark(b.bm)
            if p is not None:
                return max(0, min(n - 1, p))
    return max(0, min(n - 1, b.page))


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
MAX_SCAN_PAGES = 160


def book_position(doc, page, y_fraction=0.0):
    """Where in the book a point is, 0..1 — stays about right when the page count changes."""
    return (page + max(0.0, min(1.0, y_fraction))) / max(1, doc.page_count)


def estimated_page(doc, gfrac):
    return max(0, min(doc.page_count - 1, int(gfrac * doc.page_count)))


def page_tokens(doc, page, k=8):
    return [w[4] for w in doc.page_words(page)[:k]]


def find_sequence(doc, tokens, gfrac, before=(), after=(), max_pages=MAX_SCAN_PAGES):
    """Find a run of words, looking outward from where it should be (gfrac). `before`/`after` are neighbouring words
    that tell repeated phrases apart. -> (page, first word index, last page, last word index) or None."""
    n = doc.page_count
    tokens = list(tokens)
    if not tokens or n == 0:
        return None
    est = estimated_page(doc, gfrac)
    order = sorted(range(n), key=lambda p: (abs(p - est), p))[:max_pages]
    perfect = min(len(before), CONTEXT) + min(len(after), CONTEXT)
    best, best_key = None, None
    for dist_rank, p in enumerate(order):
        flat = [(p, k, w[4]) for k, w in enumerate(doc.page_words(p))]
        nxt = p + 1
        if nxt < n:
            flat += [(nxt, k, w[4]) for k, w in enumerate(doc.page_words(nxt))]
        texts = [f[2] for f in flat]
        own = sum(1 for f in flat if f[0] == p)
        m = len(tokens)
        for k in range(0, min(own, len(texts) - m + 1)):
            if texts[k:k + m] != tokens:
                continue
            pre = texts[max(0, k - len(before)):k]
            post = texts[k + m:k + m + len(after)]
            score = sum(a == b for a, b in zip(reversed(pre), reversed(list(before)))) + sum(
                a == b for a, b in zip(post, after))
            key = (score, -abs(p - est))
            if best_key is None or key > best_key:
                end = flat[k + m - 1]
                best, best_key = (p, k, end[0], end[1]), key
            if score >= perfect:
                return best
    return best


def locate_page(doc, tokens, gfrac):
    """The page that starts with these words (or, failing that, the page at the same place in the book)."""
    if tokens:
        hit = find_sequence(doc, tokens, gfrac)
        if hit:
            return hit[0]
    return estimated_page(doc, gfrac) if gfrac >= 0 else 0


def resolve(doc, ann):
    """Where does this highlight sit in the book as it is laid out right now?
    -> {page: [rects]} (may be empty if the words can't be found any more)."""
    if not doc.reflowable or ann.layout == doc.layout_signature():
        return {ann.page: [list(r) for r in ann.rects]}
    if ann.gfrac < 0:
        return _resolve_legacy(doc, ann)
    hit = find_sequence(doc, ann.tokens, ann.gfrac, ann.before, ann.after)
    if not hit:
        return {}
    p0, k0, p1, k1 = hit
    out = {}
    for page in range(p0, p1 + 1):
        words = doc.page_words(page)
        i = k0 if page == p0 else 0
        j = k1 if page == p1 else len(words) - 1
        if i <= j and words:
            out[page] = line_rects(words, i, j)
    return out


def _resolve_legacy(doc, ann):
    """Highlights saved by the first version used page bookmarks (valid only while the same book object stays open)."""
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
    k = matches[0]
    out = {}
    for page in {f[0] for f in flat[k:k + len(tokens)]}:
        idx = [f[1] for f in flat[k:k + len(tokens)] if f[0] == page]
        out[page] = line_rects(doc.page_words(page), min(idx), max(idx))
    return out


def _find_matches(tokens, flat):
    n = len(tokens)
    if not n:
        return []
    texts = [f[2] for f in flat]
    return [k for k in range(len(texts) - n + 1) if texts[k:k + n] == tokens]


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
    def add(self, page, text, rects, before, after, color, doc, kind="highlight"):
        a = Annotation(uuid.uuid4().hex[:12], page, text, rects, color, "", time.strftime("%Y-%m-%d %H:%M"),
                       before, after, doc.layout_signature(), 0, 0,
                       book_position(doc, page, rects[0][1] / doc.page_sizes()[page][1] if rects else 0.0))
        a.kind = kind if kind in KINDS else "highlight"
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
                     0, page_tokens(doc, page), book_position(doc, page))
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
    def ordered(self):
        """Highlights in reading order (by page, then top-to-bottom)."""
        def key(a):
            y = a.rects[0][1] if a.rects and len(a.rects[0]) > 1 else 0
            return (a.page, y)
        return sorted(self.items, key=key)

    def export_docx(self, path):
        """A Word file: title, bookmarks, then every highlight as a coloured quote with its page and note."""
        from xml.sax.saxutils import escape
        W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'

        def run(text, bold=False, italic=False, color=None, size=None, fill=None, under=None, strike=False):
            pr = ("<w:b/>" if bold else "") + ("<w:i/>" if italic else "") + ("<w:strike/>" if strike else "")
            if color:
                pr += f'<w:color w:val="{color}"/>'
            if size:
                pr += f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
            if fill:
                pr += f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>'
            if under:
                pr += f'<w:u w:val="single" w:color="{under}"/>'
            return f'<w:r><w:rPr>{pr}</w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'

        def para(runs, after=120, indent=0, border=None, keep=False):
            ppr = f'<w:spacing w:after="{after}"/>' + (f'<w:ind w:left="{indent}"/>' if indent else "")
            if border:
                ppr = f'<w:pBdr><w:left w:val="single" w:sz="24" w:space="8" w:color="{border}"/></w:pBdr>' + ppr
            if keep:
                ppr = "<w:keepNext/>" + ppr
            return f"<w:p><w:pPr>{ppr}</w:pPr>{''.join(runs)}</w:p>"

        body = [para([run(f"Highlights and notes — {self.title}", bold=True, size=36)], after=240)]
        if self.bookmarks:
            body.append(para([run("Bookmarks", bold=True, size=28)], keep=True))
            for b in sorted(self.bookmarks, key=lambda b: b.page):
                body.append(para([run(f"Page {b.page + 1}: ", bold=True), run(b.label or "")], after=40, indent=360))
            body.append(para([run("")]))
        if self.items:
            body.append(para([run("Highlights", bold=True, size=28)], keep=True))
        for a in self.ordered():
            hex_ = COLORS.get(a.color, COLORS[DEFAULT_COLOR]).lstrip("#")
            if a.kind == "underline":
                quote = run(a.text, under=hex_)
            elif a.kind == "strike":
                quote = run(a.text, strike=True, color="606060")
            elif a.kind == "sticky":
                quote = run(a.text and f"Sticky note next to “{a.text}”" or "Sticky note", italic=True, color="606060")
            else:
                quote = run(a.text, fill=hex_)
            body.append(para([quote], after=40, indent=360, border=hex_, keep=bool(a.note)))
            meta = f"page {a.page + 1}" + (f" · {a.color.lower()}" if a.color else "")
            body.append(para([run(meta, color="808080", size=18)], after=60 if a.note else 200, indent=360))
            if a.note:
                body.append(para([run("Note: ", bold=True), run(a.note, italic=True)], after=200, indent=360))
        sect = '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134"/></w:sectPr>'
        doc = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {W}><w:body>{"".join(body)}{sect}</w:body></w:document>'
        import zipfile
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml",
                       '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/'
                       'content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
                       'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName='
                       '"/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.'
                       'document.main+xml"/></Types>')
            z.writestr("_rels/.rels",
                       '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/'
                       'package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/'
                       'officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
            z.writestr("word/document.xml", doc)

    def export_markdown(self):
        out = [f"# Highlights and notes — {self.title}", ""]
        if self.bookmarks:
            out += ["## Bookmarks", ""] + [f"- page {b.page + 1}: {b.label}" for b in self.bookmarks] + [""]
        for a in self.ordered():
            out.append(f"> {a.text or '(sticky note)'}")
            out.append(f"> — page {a.page + 1}" + (f" · {a.color.lower()}" if a.color else "")
                       + (f" · {KIND_WORDS[a.kind]}" if KIND_WORDS.get(a.kind) else ""))
            if a.note:
                out += ["", a.note]
            out.append("")
        return "\n".join(out)

    def export_text(self):
        out = [f"Highlights and notes - {self.title}", ""]
        for a in self.ordered():
            out.append(f"[page {a.page + 1}] " + (f"({KIND_WORDS[a.kind]}) " if KIND_WORDS.get(a.kind) else "") + (a.text or ""))
            if a.note:
                out.append(f"    Note: {a.note}")
            out.append("")
        return "\n".join(out)
