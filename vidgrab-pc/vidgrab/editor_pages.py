"""The Editor's writing surface as separate pages.

`PageEdit` is a QTextEdit whose document is laid out in page-sized pieces (Qt's own pagination) and whose viewport is painted by
hand: a grey desk, white sheets with their edges, the margins, and the header and footer with live page numbers on every sheet.
The text itself is still one QTextDocument, so typing, selecting, undo, find and the saved files work as before. Mouse positions are
converted from the sheets back to the continuous document, and the scroll bar counts the sheets (not the document).
"""
import json
import bisect
import copy

from PySide6.QtCore import QPoint, QPointF, QRectF, QSizeF, Qt, QTimer, Signal
from PySide6.QtGui import (QAbstractTextDocumentLayout, QColor, QFont, QKeyEvent, QKeySequence, QMouseEvent, QPainter, QPalette, QPen, QTextCharFormat, QTextCursor,
                           QTextDocument, QTextFormat)
from PySide6.QtWidgets import QScrollBar, QTextEdit, QToolTip

from . import editor_bridge as eb
from .docmodel import Doc, Para, Run

PX = 96 / 72
A4 = (595.3, 841.9)
DESK = "#3a443f"
GAP = 22.0                                  # desk between sheets (px)


class PageGeometry:
    """Sizes in pixels of one sheet and its text area, from the document's page setup (points)."""
    def __init__(self, page=None):
        p = page or {}
        w, h = p.get("w") or A4[0], p.get("h") or A4[1]
        self.W, self.H = w * PX, h * PX
        self.ml, self.mr = p.get("ml", 72.0) * PX, p.get("mr", 72.0) * PX
        self.mt, self.mb = p.get("mt", 72.0) * PX, p.get("mb", 72.0) * PX
        self.hdr, self.ftr = p.get("hdr", 36.0) * PX, p.get("ftr", 36.0) * PX
        self.first_blank = bool(p.get("first_blank"))
        self.tw = max(60.0, self.W - self.ml - self.mr)
        self.th = max(60.0, self.H - self.mt - self.mb)
        self.starts = []                    # document y where each page starts; empty = pages of exactly `th`
        self.heads = []                     # per page: (height, y_from, y_to) of repeated table header rows shown at its top, or None

    def sheet_top(self, i):
        return GAP + i * (self.H + GAP)

    def total(self, pages):
        return GAP + pages * (self.H + GAP)

    def page_of(self, y):
        if self.starts:
            return max(0, bisect.bisect_right(self.starts, y + 0.01) - 1)
        return max(0, int(y // self.th))

    def start_of(self, i):
        if self.starts:
            return self.starts[min(i, len(self.starts) - 1)] if i < len(self.starts) else self.starts[-1] + (i - len(self.starts) + 1) * self.th
        return i * self.th

    def end_of(self, i, doc_h):
        """Where page i's text stops (the next page's start, or the end of the document)."""
        if self.starts and i + 1 < len(self.starts):
            return self.starts[i + 1]
        return max(self.start_of(i) + 1, min(self.start_of(i) + self.th, doc_h)) if self.starts else (i + 1) * self.th

    def head_h(self, i):
        return self.heads[i][0] if self.heads and 0 <= i < len(self.heads) and self.heads[i] else 0.0

    def doc_to_vis(self, x, y):
        i = self.page_of(y)
        return self.ml + x, self.sheet_top(i) + self.mt + self.head_h(i) + (y - self.start_of(i))

    def vis_to_doc(self, vx, vy, pages, doc_h=1e9):
        i = int((vy - GAP) // (self.H + GAP))
        i = max(0, min(pages - 1, i))
        rel = vy - self.sheet_top(i) - self.head_h(i)
        span = max(1.0, min(self.th - self.head_h(i), self.end_of(i, doc_h) - self.start_of(i)))
        dy = 0.0 if rel < self.mt else (span - 1 if rel >= self.mt + span else rel - self.mt)
        dx = max(0.0, min(self.tw - 1, vx - self.ml))
        return dx, self.start_of(i) + dy


# ------------------------------------------------------------------ pagination (Word-like page breaks)
class _Line:
    __slots__ = ("top", "bottom", "block", "k", "n", "heading", "in_table")

    def __init__(self, top, bottom, block, k, n, heading, in_table):
        self.top, self.bottom, self.block, self.k, self.n, self.heading, self.in_table = top, bottom, block, k, n, heading, in_table


def collect_lines(doc):
    """Every line box of the document (also inside table cells) in document coordinates, plus the y of each hard page break."""
    lay = doc.documentLayout()
    lines, forced = [], []
    b = doc.begin()
    n_block = 0
    while b.isValid():
        tl = b.layout()
        if tl is not None and b.isVisible() and tl.lineCount():
            r = lay.blockBoundingRect(b)
            heading = b.blockFormat().headingLevel() > 0
            in_table = QTextCursor(b).currentTable() is not None
            cnt = tl.lineCount()
            for k in range(cnt):
                ln = tl.lineAt(k)
                top = r.top() + ln.y()
                lines.append(_Line(top, top + ln.height(), n_block, k, cnt, heading, in_table))
            if b.blockFormat().pageBreakPolicy() & QTextFormat.PageBreak_AlwaysBefore:
                nxt = b.next()
                if nxt.isValid() and nxt.layout() is not None and nxt.layout().lineCount():
                    forced.append(lay.blockBoundingRect(nxt).top() + nxt.layout().lineAt(0).y())
        n_block += 1
        b = b.next()
    return lines, forced


def collect_deco(doc):
    """Paragraphs with lines or shading from their file: (top, bottom, left, right, bdr, shade) in document pixels."""
    out = []
    lay = doc.documentLayout()
    b = doc.begin()
    while b.isValid():
        f = b.blockFormat()
        if f.hasProperty(eb.REFFMT) and QTextCursor(b).currentTable() is None:
            try:
                refs = json.loads(f.property(eb.REFFMT))
            except ValueError:
                refs = {}
            if refs.get("bdr") or refs.get("shade"):
                r = lay.blockBoundingRect(b)
                out.append((r.top(), r.bottom(), f.leftMargin(), f.rightMargin(), refs.get("bdr") or {}, refs.get("shade") or ""))
        b = b.next()
    return out


def collect_tables(doc):
    """Top-level tables as (bottom, top inset of a row) so a page that begins inside one can show the row's own top edge."""
    lay = doc.documentLayout()
    root = doc.rootFrame()
    out, seen = [], set()
    b = doc.begin()
    while b.isValid():
        t = QTextCursor(b).currentTable()
        if t is not None and t.firstPosition() not in seen:
            seen.add(t.firstPosition())
            if t.parentFrame() == root:
                f = t.format()
                out.append((lay.frameBoundingRect(t).top(), lay.frameBoundingRect(t).bottom(), f.cellPadding() + f.border()))
        b = b.next()
    return out


def collect_heads(doc):
    """Tables whose first rows repeat on every page: (top, y where the repeated rows end, bottom, inset of a cell's text)."""
    lay = doc.documentLayout()
    root = doc.rootFrame()
    out, seen = [], set()
    b = doc.begin()
    while b.isValid():
        t = QTextCursor(b).currentTable()
        if t is not None and t.firstPosition() not in seen:
            seen.add(t.firstPosition())
            n = t.format().headerRowCount()
            if n > 0 and t.rows() > n and t.parentFrame() == root:
                def first_line(row):
                    blk = t.cellAt(row, 0).firstCursorPosition().block()
                    tl = blk.layout()
                    return lay.blockBoundingRect(blk).top() + (tl.lineAt(0).y() if tl is not None and tl.lineCount() else 0.0)
                fr = lay.frameBoundingRect(t)
                inset = t.format().cellPadding() + t.format().border()     # the frame's own top is not the row's top for collapsed borders
                top, end = first_line(0) - inset, first_line(n) - inset
                if end > top + 1:
                    out.append((top, end, fr.bottom(), inset))
        b = b.next()
    return out


NOTE_SEP = 14.0                             # room for the rule above the footnotes of a page (px)


END_GAP = 18.0                              # space above the endnotes list at the end of the document (px)
END_TITLE = 26.0                            # the "Endnotes" heading line


def _note_font(doc):
    font = QFont(doc.defaultFont())
    font.setPointSizeF(max(6.0, (font.pointSizeF() if font.pointSizeF() > 0 else 11.0) * 0.82))
    return font


def collect_endnotes(doc, tw):
    """Endnotes in reading order as (height, mark, text); the first one's height includes the "Endnotes" heading."""
    font = _note_font(doc)
    out = []
    b = doc.begin()
    while b.isValid():
        it = b.begin()
        while not it.atEnd():
            fr = it.fragment()
            f = fr.charFormat() if fr.isValid() else None
            if f is not None and f.hasProperty(eb.FOOT) and f.property(eb.FEND):
                d = QTextDocument()
                d.setDefaultFont(font)
                d.setDocumentMargin(0)
                d.setPlainText(f"{fr.text()} {f.property(eb.FOOT)}")
                d.setTextWidth(tw)
                out.append([d.size().height() + 2.0, fr.text(), f.property(eb.FOOT)])
            it += 1
        b = b.next()
    if out:
        out[0][0] += END_TITLE
    return [tuple(x) for x in out]


def collect_notes(doc, tw):
    """Footnotes of the document as (y of the line holding the mark, height, mark, text) in reading order."""
    lay = doc.documentLayout()
    out = []
    font = QFont(doc.defaultFont())
    font.setPointSizeF(max(6.0, (font.pointSizeF() if font.pointSizeF() > 0 else 11.0) * 0.82))
    b = doc.begin()
    while b.isValid():
        tl = b.layout()
        it = b.begin()
        while not it.atEnd():
            fr = it.fragment()
            f = fr.charFormat() if fr.isValid() else None
            if f is not None and f.hasProperty(eb.FOOT) and not f.property(eb.FEND) and tl is not None and tl.lineCount():
                ln = tl.lineForTextPosition(fr.position() - b.position())
                y = lay.blockBoundingRect(b).top() + (ln.y() if ln.isValid() else 0.0)
                mark, text = fr.text(), f.property(eb.FOOT)
                d = QTextDocument()
                d.setDefaultFont(font)
                d.setDocumentMargin(0)
                d.setPlainText(f"{mark} {text}")
                d.setTextWidth(tw)
                out.append((y, d.size().height() + 2.0, mark, text))
            it += 1
        b = b.next()
    return out


def paginate(doc, th, notes=(), heads_out=None, ends=()):
    """Page starts (document y) for pages of text height `th`, breaking only between lines and following Word's habits:
    no single line of a paragraph left alone at the foot or head of a page, a heading stays with the text after it, hard page
    breaks end the page, and a table row too tall for the page splits between its lines."""
    lines, forced = collect_lines(doc)
    doc_h = doc.size().height()
    if heads_out is not None:
        heads_out[:] = []
    if not lines:
        if heads_out is not None:
            heads_out.append(None)
        return [0.0], doc_h
    heads = collect_heads(doc)
    tables = collect_tables(doc)
    if ends:                                           # the endnotes list after the last paragraph: one pseudo line per note
        y = doc_h + END_GAP
        for k, e in enumerate(ends):
            lines.append(_Line(y, y + e[0], -1 - k, 0, 1, False, False))
            y += e[0]
        doc_h = y
    lines.sort(key=lambda l: (l.top, l.bottom))
    # a break may go at a line's top when no line box (of any table cell) straddles it
    valid, maxb, gap = {}, -1e9, {}
    by_top = {}
    for l in lines:
        by_top.setdefault(round(l.top, 2), []).append(l)
    for t in sorted(by_top):
        valid[t] = maxb <= t + 0.6 and not any(h[1] <= t <= h[1] + h[3] + 1 for h in heads)   # never leave the repeated rows alone
        gap[t] = t - maxb
        maxb = max(maxb, max(x.bottom for x in by_top[t]))
    tops = sorted(valid)
    forced = sorted(set(round(f, 2) for f in forced))
    first_of = {}                      # block -> its lines in order (outside tables, for the widow/orphan and heading rules)
    for l in lines:
        if not l.in_table:
            first_of.setdefault(l.block, []).append(l)
    blocks_in_order = sorted(first_of)
    prev_block = {blocks_in_order[i]: blocks_in_order[i - 1] for i in range(1, len(blocks_in_order))}
    top_line = {}
    for t in tops:
        for l in by_top[t]:
            if not l.in_table:
                top_line.setdefault(t, l)

    def reserve(start, limit):
        mine = [n[1] for n in notes if start - 0.5 <= n[0] < limit]
        return sum(mine) + NOTE_SEP if mine else 0.0

    def room(start):
        """Page height left for text once the footnotes of the lines on this page are set aside."""
        lim = start + th
        for _ in range(12):
            nl = start + th - reserve(start, lim)
            if nl >= lim - 0.01:
                break
            lim = max(nl, start + 24.0)
        return lim - start - head_of(start)[0]

    def head_of(start):
        """(height, y_from, y_to) of the repeated header rows shown above a page that starts inside such a table."""
        for top, end, bottom, _ in heads:
            if end + 1 < start < bottom:
                return end - top, top, end
        return 0.0, 0.0, 0.0

    starts = [0.0]
    start = 0.0
    last_c = 0.0                                       # the line the previous page broke at (a page may start a little above it)
    guard = 0
    while (doc_h - start > room(start) + 0.5 or any(f > last_c + 0.5 for f in forced)) and guard < 100000:
        guard += 1
        limit = start + room(start)
        c = None
        for f in forced:                               # a hard break inside this page ends it
            if last_c + 0.5 < f <= limit + 0.5:
                c = f
                break
        if c is None:
            i = bisect.bisect_right(tops, limit + 0.5) - 1
            while i >= 0 and (tops[i] <= last_c + 0.5 or not valid[tops[i]]):
                i -= 1
            c = tops[i] if i >= 0 else None
            for _ in range(6):                          # Word's rules; repeat until nothing moves
                if c is None:
                    break
                l = top_line.get(c)
                moved = None
                if l is not None and l.k > 0:           # the break falls inside a paragraph
                    ls = first_of[l.block]
                    before, after = l.k, l.n - l.k
                    if before == 1:
                        moved = ls[0].top
                    elif after == 1:
                        moved = ls[-2].top if before >= 3 else ls[0].top
                elif l is not None:                     # the break falls before a paragraph: a heading must not be left behind
                    pb = prev_block.get(l.block)
                    if pb is not None and first_of[pb][0].heading:
                        moved = first_of[pb][0].top
                if moved is None or moved <= last_c + 0.5 or round(moved, 2) not in valid:
                    break
                c = round(moved, 2)
            if c is None:
                c = limit                               # nothing fits (one huge picture): cut at the page edge
        # a page that begins inside a table starts at that row's own top edge, so its padding and border show
        up = next((ins for t0, t1, ins in tables if t0 < c < t1), 0.0)
        if gap.get(round(float(c), 2), 0.0) < up * 1.5:       # a break between two lines of one row has no padding to show
            up = 0.0
        last_c = float(c)
        start = last_c - up
        starts.append(start)
    if heads_out is not None:
        for st in starts:
            h = head_of(st)
            heads_out.append(h if h[0] > 0 else None)
    return starts, doc_h


class PageEdit(QTextEdit):
    pagesChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.geo = PageGeometry()
        self.header, self.footer = [], []
        self.zoom = 1.0
        self._caret_on = True
        self._pages = 1
        self._doc_h = 0.0
        self._hf_cache = {}
        self._notes = []
        self._ends = []
        self._deco = []
        self._real_h = 0.0
        self.double_hook = None          # function(text position) -> True when a double-click was handled (opens equations, charts)
        self.geez_table = ""             # an old Ethiopic keyboard layout (a legacy_geez table) to type with; "" = off
        self._geez_prev = None           # (cursor position, old-font keys) of the letter just typed, so a mark key can modify it
        self.context_hook = None         # function(menu, text position) that adds items to the right-click menu
        self.track = ""                  # author name while tracked changes are on, "" otherwise
        self.painter = None              # a function run after a mouse selection (format painter)
        self._paginate_timer = QTimer(self)
        self._paginate_timer.setSingleShot(True)
        self._paginate_timer.setInterval(60)
        self._paginate_timer.timeout.connect(self.repaginate)
        self._doc = None
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._bar = QScrollBar(Qt.Vertical, self)
        self._bar.valueChanged.connect(lambda _v: self.viewport().update())
        self.setViewportMargins(0, 0, self._bar.sizeHint().width(), 0)
        self.setAcceptDrops(False)
        self.viewport().setMouseTracking(True)
        self._blink = QTimer(self)
        self._blink.setInterval(530)
        self._blink.timeout.connect(self._toggle_caret)
        self._blink.start()
        self.cursorPositionChanged.connect(self._cursor_moved)
        self.attach()

    # ------------------------------------------------------------------ setup
    def setDocument(self, doc):                           # noqa: N802  (Qt name)
        super().setDocument(doc)
        self.attach()

    def set_page(self, page, header, footer):
        self.geo = PageGeometry(page)
        self.header, self.footer = list(header or []), list(footer or [])
        self._hf_cache.clear()
        self.attach()

    def attach(self):
        """Lay the current document out in pages of the current size."""
        doc = self.document()
        lay = doc.documentLayout()
        was = doc.isModified()                          # laying the pages out is not an edit
        doc.setDocumentMargin(0)
        doc.setPageSize(QSizeF(self.geo.tw, -1))         # one long column as wide as the text area; the pages are cut below
        doc.setModified(was)
        if self._doc is not doc:
            self._doc = doc
            lay.documentSizeChanged.connect(lambda *_: self._paginate_timer.start())
        self.geo.starts = []
        self.geo.heads = []
        self.repaginate()

    def _ensure_page_size(self):
        """QTextEdit resets the page size to its own window width whenever it re-lays out; put ours back."""
        want = QSizeF(self.geo.tw, -1)
        doc = self.document()
        if doc.pageSize() != want:
            was = doc.isModified()
            doc.setPageSize(want)
            doc.setModified(was)
            return True
        return False

    def repaginate(self):
        """Work out where each sheet starts (Word-like rules) and refresh the view."""
        self._ensure_page_size()
        doc = self.document()
        doc.documentLayout().documentSize()               # finishes any lazy layout first
        self._notes = collect_notes(doc, self.geo.tw)
        self._ends = collect_endnotes(doc, self.geo.tw)
        self._real_h = doc.size().height()
        self._deco = collect_deco(doc)
        heads = []
        starts, self._doc_h = paginate(doc, self.geo.th, self._notes, heads, self._ends)
        changed = starts != self.geo.starts or heads != self.geo.heads
        self.geo.starts = starts
        self.geo.heads = heads
        self._pages = max(1, len(starts))
        self._update_bar()
        self.viewport().update()
        if changed:
            self.pagesChanged.emit()

    def page_count(self):
        if self._paginate_timer.isActive():
            self._paginate_timer.stop()
            self.repaginate()
        return self._pages

    def _layout_changed(self):
        self.repaginate()

    def _scale(self):
        avail = max(100.0, self.viewport().width() - 2 * GAP)
        return min(1.0, avail / self.geo.W)

    def _update_bar(self):
        z = self._scale()
        total = self.geo.total(self._pages) * z
        view = self.viewport().height()
        self._bar.setRange(0, max(0, int(total - view)))
        self._bar.setPageStep(int(view * 0.9))
        self._bar.setSingleStep(40)

    def resizeEvent(self, e):                             # noqa: N802
        super().resizeEvent(e)
        self._ensure_page_size()
        w = self._bar.sizeHint().width()
        self._bar.setGeometry(self.width() - w - 1, 1, w, self.height() - 2)
        self._update_bar()

    # ------------------------------------------------------------------ coordinates
    def _origin_x(self):
        return (self.viewport().width() - self.geo.W * self._scale()) / 2

    def to_doc(self, pos):
        """viewport point -> point in the continuous document."""
        z = self._scale()
        vx = (pos.x() - self._origin_x()) / z
        vy = (pos.y() + self._bar.value()) / z
        return self.geo.vis_to_doc(vx, vy, self._pages, self._doc_h)

    def to_view(self, x, y):
        z = self._scale()
        vx, vy = self.geo.doc_to_vis(x, y)
        return QPointF(vx * z + self._origin_x(), vy * z - self._bar.value())

    def _as_base(self, pos):
        """The point a base-class handler must be given so that it finds the right place in the document."""
        dx, dy = self.to_doc(pos)
        return QPointF(dx, dy - self.verticalScrollBar().value())

    # ------------------------------------------------------------------ painting
    def _toggle_caret(self):
        self._caret_on = not self._caret_on
        if self.hasFocus():
            self.viewport().update()

    def _hf_doc(self, paras, pageno, total):
        key = (id(paras), len(paras), pageno, total, round(self.geo.tw))
        d = self._hf_cache.get(key)
        if d is not None:
            return d
        blocks = []
        for p in paras:
            q = copy.deepcopy(p)
            runs = []
            for r in q.runs:
                if r.field:
                    r.text = str(pageno if r.field == "PAGE" else total)
                    r.field = ""
                if not r.size:
                    r.size = 9.0
                if not r.color:
                    r.color = "#555555"
                runs.append(r)
            q.runs = runs
            q.fmt = {"before": 0.0, "after": 0.0}
            blocks.append(q)
        d, _images = eb.doc_to_qt(Doc(blocks=blocks))
        d.setDocumentMargin(0)
        d.setTextWidth(self.geo.tw)
        if len(self._hf_cache) > 60:
            self._hf_cache.clear()
        self._hf_cache[key] = d
        return d

    def paintEvent(self, e):                              # noqa: N802
        if self._ensure_page_size():
            self.repaginate()
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.TextAntialiasing)
        p.fillRect(self.viewport().rect(), QColor(DESK))
        g, z = self.geo, self._scale()
        off = self._bar.value()
        ox = self._origin_x()
        lay = self.document().documentLayout()
        ctx = QAbstractTextDocumentLayout.PaintContext()
        pal = self.palette()
        ctx.palette = pal
        cur = self.textCursor()
        if cur.hasSelection():
            sel = QAbstractTextDocumentLayout.Selection()
            sel.cursor = cur
            f = QTextCharFormat()
            f.setBackground(pal.brush(QPalette.Highlight))
            f.setForeground(pal.brush(QPalette.HighlightedText))
            sel.format = f
            ctx.selections = [sel]
        elif self.hasFocus() and self._caret_on and not self.isReadOnly():
            ctx.cursorPosition = cur.position()
        first = max(0, int((off / z - GAP) // (g.H + GAP)))
        last = min(self._pages - 1, int(((off + self.viewport().height()) / z - GAP) // (g.H + GAP)))
        p.save()
        p.translate(ox, -off)
        p.scale(z, z)
        for i in range(first, last + 1):
            top = g.sheet_top(i)
            sheet = QRectF(0, top, g.W, g.H)
            p.fillRect(sheet.adjusted(3, 3, 3, 3), QColor(0, 0, 0, 70))            # a soft shadow
            p.fillRect(sheet, QColor("#ffffff"))
            p.setPen(QColor("#1d2622"))
            p.drawRect(sheet)
            # body text of this page
            p.save()
            y0 = g.start_of(i)
            hh = g.head_h(i)
            span = max(1.0, min(g.th - hh, g.end_of(i, self._doc_h) - y0)) if i + 1 < self._pages else g.th - hh
            p.setClipRect(QRectF(g.ml, top + g.mt + hh, g.tw, span))
            p.translate(g.ml, top + g.mt + hh - y0)
            ctx.clip = QRectF(0, y0, g.tw, span)
            self._paint_deco(p, y0, y0 + span, True)
            lay.draw(p, ctx)
            self._paint_deco(p, y0, y0 + span, False)
            p.restore()
            if hh > 0:                                   # the table's header rows again, above the rows that continue here
                _h, y_from, y_to = g.heads[i]
                c2 = QAbstractTextDocumentLayout.PaintContext()
                c2.palette = pal
                p.save()
                p.setClipRect(QRectF(g.ml, top + g.mt, g.tw, hh))
                p.translate(g.ml, top + g.mt - y_from)
                c2.clip = QRectF(0, y_from, g.tw, hh)
                lay.draw(p, c2)
                p.restore()
            y1 = g.end_of(i, self._doc_h) if i + 1 < self._pages else 1e12
            self._paint_notes(p, i, top, y0, y1)
            self._paint_endnotes(p, top + g.mt + hh - y0, y0, y1)
            # header and footer
            if not (g.first_blank and i == 0):
                for paras, is_head in ((self.header, True), (self.footer, False)):
                    if not paras:
                        continue
                    d = self._hf_doc(paras, i + 1, self._pages)
                    h = d.size().height()
                    y = top + (g.hdr if is_head else g.H - g.ftr - h)
                    p.save()
                    p.translate(g.ml, y)
                    d.drawContents(p, QRectF(0, 0, g.tw, h + 2))
                    p.restore()
        p.restore()
        p.end()

    def _paint_deco(self, p, y0, y1, under):
        """Shading behind a paragraph (before the text is drawn) and its lines (after)."""
        for top, bot, lm, rm, bdr, shade in self._deco:
            if bot < y0 or top > y1:
                continue
            x0, x1 = lm, self.geo.tw - rm
            if under:
                if shade:
                    p.fillRect(QRectF(x0, top, x1 - x0, bot - top), QColor(shade))
                continue
            for k, ln in bdr.items():
                pen = QPen(QColor(ln[1]))
                pen.setWidthF(max(0.8, ln[0] * PX))
                p.setPen(pen)
                gap = ln[2] * PX if len(ln) > 2 else 0.0
                if k == "t":
                    p.drawLine(QPointF(x0, top - gap / 2), QPointF(x1, top - gap / 2))
                elif k == "b":
                    p.drawLine(QPointF(x0, bot - 1 + gap / 2), QPointF(x1, bot - 1 + gap / 2))
                elif k == "l":
                    p.drawLine(QPointF(x0, top), QPointF(x0, bot))
                elif k == "r":
                    p.drawLine(QPointF(x1, top), QPointF(x1, bot))

    def _paint_endnotes(self, p, shift, y0, y1):
        """The endnotes list after the end of the text (shift = sheet y of document y 0 for this page)."""
        if not self._ends:
            return
        g = self.geo
        font = _note_font(self.document())
        y = self._real_h + END_GAP
        for k, (h, mark, text) in enumerate(self._ends):
            if y0 - 0.5 <= y < y1 - 0.5:
                p.save()
                p.translate(g.ml, y + shift)
                body_y = 0.0
                if k == 0:
                    f2 = QFont(font)
                    f2.setBold(True)
                    f2.setPointSizeF(font.pointSizeF() * 1.2)
                    p.setFont(f2)
                    p.setPen(QColor("#1d2622"))
                    p.drawText(QRectF(0, 0, g.tw, END_TITLE), Qt.AlignLeft | Qt.AlignVCenter, "Endnotes")
                    body_y = END_TITLE
                d = QTextDocument()
                d.setDefaultFont(font)
                d.setDocumentMargin(0)
                d.setPlainText(f"{mark} {text}")
                d.setTextWidth(g.tw)
                p.translate(0, body_y)
                d.drawContents(p, QRectF(0, 0, g.tw, h))
                p.restore()
            y += h

    def _paint_notes(self, p, i, top, y0, y1):
        """The footnotes of page i at the foot of its text area, under a short rule."""
        mine = [n for n in self._notes if y0 - 0.5 <= n[0] < y1 - 0.5]
        if not mine:
            return
        g = self.geo
        font = QFont(self.document().defaultFont())
        font.setPointSizeF(max(6.0, (font.pointSizeF() if font.pointSizeF() > 0 else 11.0) * 0.82))
        total = sum(n[1] for n in mine)
        y = top + g.mt + g.th - total
        p.setPen(QColor("#555555"))
        p.drawLine(QPointF(g.ml, y - NOTE_SEP / 2), QPointF(g.ml + g.tw / 3, y - NOTE_SEP / 2))
        for _y, h, mark, text in mine:
            d = QTextDocument()
            d.setDefaultFont(font)
            d.setDocumentMargin(0)
            d.setPlainText(f"{mark} {text}")
            d.setTextWidth(g.tw)
            p.save()
            p.translate(g.ml, y)
            d.drawContents(p, QRectF(0, 0, g.tw, h))
            p.restore()
            y += h

    # ------------------------------------------------------------------ mouse
    def _forward(self, e, base):
        pos = self._as_base(e.position().toPoint())
        ev = QMouseEvent(e.type(), pos, e.globalPosition(), e.button(), e.buttons(), e.modifiers())
        base(ev)

    def mousePressEvent(self, e):                         # noqa: N802
        self._caret_on = True
        self._forward(e, super().mousePressEvent)

    def mouseDoubleClickEvent(self, e):                   # noqa: N802
        if self.double_hook is not None and e.button() == Qt.LeftButton:
            if self.double_hook(self.cursorForPosition(self._as_base(e.position().toPoint()).toPoint()).position()):
                return
        self._forward(e, super().mouseDoubleClickEvent)

    def mouseReleaseEvent(self, e):                       # noqa: N802
        if self.painter is not None and e.button() == Qt.LeftButton:
            self._forward(e, super().mouseReleaseEvent)
            fn, self.painter = self.painter, None
            fn()
            return
        if e.button() == Qt.LeftButton and e.modifiers() & Qt.ControlModifier:
            href = self.anchorAt(self._as_base(e.position().toPoint()).toPoint())
            if href.startswith("#"):                      # Ctrl+click on a cross-reference or contents entry jumps to it
                from . import editor_refs
                if editor_refs.goto_bookmark(self, href[1:]):
                    return
        self._forward(e, super().mouseReleaseEvent)

    def mouseMoveEvent(self, e):                          # noqa: N802
        y = e.position().y()
        if e.buttons() & Qt.LeftButton:                   # dragging past the top or bottom scrolls
            if y < 0:
                self._bar.setValue(self._bar.value() - 30)
            elif y > self.viewport().height():
                self._bar.setValue(self._bar.value() + 30)
        self._forward(e, super().mouseMoveEvent)

    def wheelEvent(self, e):                              # noqa: N802
        dy = e.angleDelta().y()
        if dy:
            self._bar.setValue(self._bar.value() - int(dy * 0.8))
        e.accept()

    def contextMenuEvent(self, e):                        # noqa: N802
        pt = self._as_base(self.viewport().mapFromGlobal(e.globalPos())).toPoint()
        menu = self.createStandardContextMenu(pt)
        if self.context_hook is not None:
            self.context_hook(menu, self.cursorForPosition(pt).position())
        menu.exec(e.globalPos())

    def viewportEvent(self, e):                           # noqa: N802
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QHelpEvent
        if e.type() == QEvent.ToolTip:
            pt = self._as_base(e.pos()).toPoint()
            anchor = self.anchorAt(pt)
            cur = self.cursorForPosition(pt)
            tip = cur.charFormat().toolTip() or anchor
            if tip:
                QToolTip.showText(e.globalPos(), tip, self)
            else:
                QToolTip.hideText()
            return True
        return super().viewportEvent(e)

    # ------------------------------------------------------------------ cursor and scrolling
    # ------------------------------------------------------------------ tracked changes
    def _track_delete(self, a, b, cursor_after):
        """Mark [a, b) as deleted instead of removing it; the cursor goes to the end (or start) of the range."""
        from . import editor_review as rv
        doc = self.document()
        c = self.textCursor()
        c.beginEditBlock()
        end = rv.mark_range(doc, a, b, "del", self.track)
        c.endEditBlock()
        c = QTextCursor(doc)
        c.setPosition(end if cursor_after else a)
        self.setTextCursor(c)

    def _clean_format(self):
        """The format new text takes: the neighbour's, without its tracked-change marks."""
        from . import editor_bridge as eb
        f = QTextCharFormat(self.textCursor().charFormat())
        if f.hasProperty(eb.REV):
            eb.unmark_revision(f)
        return f

    def _track_key(self, e):
        """Handle a key while changes are tracked; True when it was handled here."""
        from PySide6.QtCore import Qt as _Qt
        from . import editor_bridge as eb
        k, c = e.key(), self.textCursor()
        mods = e.modifiers()
        if e.matches(QKeySequence.Cut):
            if c.hasSelection():
                self.copy()
                self._track_delete(c.selectionStart(), c.selectionEnd(), True)
            return True
        if k in (_Qt.Key_Backspace, _Qt.Key_Delete):
            if not c.hasSelection():
                step = QTextCursor.PreviousWord if mods & _Qt.ControlModifier else QTextCursor.PreviousCharacter
                if k == _Qt.Key_Delete:
                    step = QTextCursor.NextWord if mods & _Qt.ControlModifier else QTextCursor.NextCharacter
                c.movePosition(step, QTextCursor.KeepAnchor)
            if not c.hasSelection():
                return True
            a, b = c.selectionStart(), c.selectionEnd()
            self._track_delete(a, b, k == _Qt.Key_Delete)
            if k == _Qt.Key_Backspace:
                cc = self.textCursor()
                cc.setPosition(min(a, self.document().characterCount() - 1))
                self.setTextCursor(cc)
            return True
        text = e.text()
        if text and text.isprintable() and not (mods & _Qt.ControlModifier):
            c.beginEditBlock()
            if c.hasSelection():
                a, b = c.selectionStart(), c.selectionEnd()
                self._track_delete(a, b, True)
                c = self.textCursor()
            f = self._clean_format()
            from . import editor_review as rv
            eb.mark_revision(f, rv.new_rev("ins", self.track))
            c.insertText(text, f)
            c.endEditBlock()
            self.setTextCursor(c)
            return True
        return False

    def insertFromMimeData(self, source):                 # noqa: N802
        if not self.track or not (source.hasText() or source.hasHtml()):
            return super().insertFromMimeData(source)
        from . import editor_bridge as eb, editor_review as rv
        c = self.textCursor()
        c.beginEditBlock()
        if c.hasSelection():
            self._track_delete(c.selectionStart(), c.selectionEnd(), True)
        start = self.textCursor().position()
        super().insertFromMimeData(source)
        end = self.textCursor().position()
        rv_doc = self.document()
        for s, en, f in rv._frags(rv_doc, start, end):
            f2 = QTextCharFormat(f)
            if f2.hasProperty(eb.REV):
                eb.unmark_revision(f2)
            eb.mark_revision(f2, rv.new_rev("ins", self.track))
            rv._set(rv_doc, s, en, f2)
        c.endEditBlock()
        return None

    def _geez_key(self, e):
        """Typing with an old layout (Power Ge'ez …): the key makes the Ethiopic letter; a mark key after a base key marks it."""
        from PySide6.QtCore import Qt as _Qt
        from . import legacy_geez as lg
        t = e.text()
        if not self.geez_table or self.isReadOnly() or len(t) != 1 or not t.isprintable() or e.modifiers() & (_Qt.ControlModifier | _Qt.AltModifier):
            self._geez_prev = None
            return False
        c = self.textCursor()
        prev = self._geez_prev if (self._geez_prev and not c.hasSelection() and c.position() == self._geez_prev[0]) else None
        rep, out = lg.type_key(prev[1] if prev else "", t, self.geez_table)
        if out == t and not rep:
            self._geez_prev = None
            return False                                   # not a letter key of this layout: type it as it is
        c.beginEditBlock()
        if rep:
            c.deletePreviousChar()
        ne = QKeyEvent(e.type(), e.key(), e.modifiers(), out)
        if not (self.track and self._track_key(ne)):
            super().keyPressEvent(ne)
        c.endEditBlock()
        self._geez_prev = None if rep else (self.textCursor().position(), t)
        return True

    def keyPressEvent(self, e):                           # noqa: N802
        self._caret_on = True
        if self.geez_table and self._geez_key(e):
            return
        if self.track and not self.isReadOnly() and self._track_key(e):
            return
        super().keyPressEvent(e)

    def _cursor_moved(self):
        self._caret_on = True
        QTimer.singleShot(0, self._after_cursor)
        self.viewport().update()

    def _after_cursor(self):
        if self._paginate_timer.isActive():
            self._paginate_timer.stop()
            self.repaginate()
        self.ensureCursorVisible()
        self.pagesChanged.emit()                           # refreshes "Page X of Y"

    def ensureCursorVisible(self):                        # noqa: N802
        r = self.cursorRect()
        dy = r.top() + self.verticalScrollBar().value()
        dx = r.left() + self.horizontalScrollBar().value()
        vx, vy = self.geo.doc_to_vis(dx, dy)
        z = self._scale()
        top, bottom = vy * z, (vy + max(r.height(), 16)) * z
        off, view = self._bar.value(), self.viewport().height()
        if top < off + 8:
            self._bar.setValue(int(top - 40))
        elif bottom > off + view - 8:
            self._bar.setValue(int(bottom - view + 40))

    def focusInEvent(self, e):                            # noqa: N802
        super().focusInEvent(e)
        self.viewport().update()

    def focusOutEvent(self, e):                           # noqa: N802
        super().focusOutEvent(e)
        self.viewport().update()

    def scroll_to_page(self, n):
        self._bar.setValue(int(self.geo.sheet_top(max(0, min(self._pages - 1, n))) * self._scale() - GAP))

    def current_page(self):
        r = self.cursorRect()
        dy = r.top() + self.verticalScrollBar().value()
        return self.geo.page_of(dy) + 1
