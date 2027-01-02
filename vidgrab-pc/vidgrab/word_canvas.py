"""The text engine of the new Editor: the white pages, the cursor, typing, selecting, copying, undo.

One QTextDocument holds the text, laid out in a column as wide as the page between its margins. The pages are made here:
`page_starts` says at which height of that column each page begins, so a line never straddles a page and a table row stays
whole. Everything that turns widget coordinates into positions in the text goes through `to_view` / `to_doc`.
The ribbon commands that change the text live in `word_actions.py` (a mixin of this class).
"""
import bisect

from PySide6.QtCore import QEvent, QMimeData, QPointF, QRectF, QSizeF, Qt, QTimer, Signal
from PySide6.QtGui import (QAbstractTextDocumentLayout, QColor, QFont, QGuiApplication, QImage, QKeySequence, QPainter, QPalette, QPen,
                           QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument, QTextDocumentFragment, QTextFormat,
                           QTextOption)
from PySide6.QtWidgets import QApplication, QScrollArea

from .editor_bridge import KIND, SECT
from .word_insert_extra import InsertExtras
from .word_actions import Actions
from .word_insert_actions import InsertActions
from .word_layout_actions import LayoutActions
from .word_review_actions import ReviewActions
from .word_references_actions import ReferencesActions
from .word_mailings_actions import MailingsActions
from .word_pdf_actions import PdfActions
from .word_developer_actions import DeveloperActions
from .word_ink import InkActions
from .word_design_actions import DesignActions
from .word_frame import C, CM_PX, PageCanvas

from .editor_review import lang_code as rv_lang

DEFAULT_FONT, DEFAULT_PT = "Times New Roman", 12.0
PX_PER_PT = 96 / 72
_LAST = {"frag": None, "text": ""}              # what this program copied last (pasting it back keeps every property)


def new_document():
    """An empty document measured at 96 dpi whatever the screen is, so 12 pt is always 16 px."""
    d = QTextDocument()
    img = QImage(1, 1, QImage.Format_ARGB32)
    img.setDotsPerMeterX(3780)
    img.setDotsPerMeterY(3780)
    d._device = img                                      # keep it alive
    d.documentLayout().setPaintDevice(img)
    f = QFont(DEFAULT_FONT)
    f.setStyleHint(QFont.Serif)
    f.setPointSizeF(DEFAULT_PT)
    d.setDefaultFont(f)
    d.setDocumentMargin(0)
    d.setIndentWidth(48)
    opt = QTextOption()
    opt.setTabStopDistance(48)
    d.setDefaultTextOption(opt)
    return d


def normal_block():
    bf = QTextBlockFormat()
    bf.setBottomMargin(8)
    bf.setLineHeight(108, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
    return bf


NOTE_GAP = 14.0                                   # room for the short line above the footnotes
NOTE_PT = 10.0


def page_starts(doc, content_h, notes=None, cols=1):
    """Heights (in the text column) where page 2, 3, … begin. Lines and table rows are kept whole; a page break starts a new page."""
    layout = doc.documentLayout()
    layout.documentSize()
    notes = notes or {}                          # position of a footnote mark -> height its text takes at the foot of the page
    npos = sorted(notes)
    items, rows = [], {}
    block = doc.begin()
    while block.isValid():
        r = layout.blockBoundingRect(block)
        bf = block.blockFormat()
        is_break = bf.property(KIND) == "pagebreak"          # the marker stays at the foot of its page; what follows starts the next
        force_before = bool(bf.pageBreakPolicy() & QTextFormat.PageBreak_AlwaysBefore) and not is_break
        sect = (bf.property(SECT) if bf.hasProperty(SECT) else "") or "next"
        force_after = sect if is_break and sect != "continuous" else ""      # "next" | "even" | "odd": how the following page starts
        cur = QTextCursor(block)
        table = cur.currentTable()
        if table is not None:
            key = table.firstPosition()
            row = table.cellAt(cur).row()
            e = rows.get((key, row))
            if e is None:
                rows[(key, row)] = [r.top(), r.bottom() + 6, force_before, False, 0.0]
            else:
                e[0], e[1] = min(e[0], r.top()), max(e[1], r.bottom() + 6)
        else:
            lay = block.layout()
            for i in range(max(1, lay.lineCount())):
                if lay.lineCount():
                    ln = lay.lineAt(i)
                    top = r.top() + ln.y()
                    a = block.position() + ln.textStart()
                    nh = sum(notes[q] for q in npos if a <= q < a + max(1, ln.textLength())) if npos else 0.0
                    items.append([top, top + ln.height(), force_before and i == 0, force_after if i == lay.lineCount() - 1 else "", nh])
                else:
                    items.append([r.top(), r.bottom(), force_before, force_after, 0.0])
        block = block.next()
    for (_k, _r), e in rows.items():
        if e[1] - e[0] > content_h:             # a row taller than a page can't be kept whole
            e[1] = e[0] + content_h
        items.append(e)
    items.sort(key=lambda it: it[0])
    breaks, start, pending, reserve = [], 0.0, False, 0.0
    for top, bottom, before, after, nh in items:
        add = nh + (NOTE_GAP if nh and not reserve else 0.0)
        if top > start and (pending or before or bottom - start + reserve + add > content_h + 0.5):
            if (before or (pending and pending != "column")) and cols > 1:           # a page break leaves the other columns of this page empty
                breaks.extend([top] * ((-(len(breaks) + 1)) % cols))
            elif pending in ("even", "odd") and (len(breaks) + 2) % 2 != (0 if pending == "even" else 1):
                breaks.append(top)                          # a blank page, so the section starts on an even / odd page
            breaks.append(top)
            start, reserve = top, 0.0
            add = nh + (NOTE_GAP if nh else 0.0)
        reserve += add
        pending = after
    return breaks


class DocCanvas(InsertExtras, InkActions, DeveloperActions, PdfActions, MailingsActions, ReferencesActions, DesignActions, ReviewActions, LayoutActions, InsertActions, Actions, PageCanvas):
    """PageCanvas with real text on it."""
    format_changed = Signal()                    # the cursor moved or the formatting under it changed
    text_changed = Signal()                      # the text itself changed
    selection_changed = Signal(str)              # the selected text, "" when nothing is selected
    format_painter_done = Signal()
    page_setup_changed = Signal()
    review_state = Signal(bool, bool)            # (there are comments, there are tracked changes)
    pane_requested = Signal(str)                 # "comments" | "changes"
    tracking_off = Signal()
    notice = Signal(str)                         # a short message for the person (shown at the foot of the page)
    unhandled = Signal(str, object)              # a ribbon command nothing here does yet

    def __init__(self):
        super().__init__()
        self.doc = new_document()
        self.cur = QTextCursor(self.doc)
        self.cur.setBlockFormat(normal_block())
        self.doc.setUndoRedoEnabled(True)
        self.on_press = None
        self._starts, self._dirty = [0.0], True
        self._blink, self._drag, self._preedit = True, False, ""
        self._click_time, self._triple = 0, False
        self._goal_x = None
        self.show_marks = False
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.IBeamCursor)
        self.setAttribute(Qt.WA_InputMethodEnabled, True)
        self._timer = QTimer(self)
        self._timer.setInterval(530)
        self._timer.timeout.connect(self._tick)
        self._relayout_timer = QTimer(self)
        self._relayout_timer.setSingleShot(True)
        self._relayout_timer.setInterval(25)
        self._relayout_timer.timeout.connect(self._fit)
        self._count_timer = QTimer(self)
        self._count_timer.setSingleShot(True)
        self._count_timer.setInterval(200)
        self._count_timer.timeout.connect(self._counted)
        self.words = 0
        self._deco = None
        self.meta = {}
        self.images = {}
        self.doc.contentsChanged.connect(self._contents_changed)
        self._init_actions()
        self.geez_table, self._geez_prev = "", None
        self._ink_init()
        self._init_review()
        self.doc.setModified(False)
        self._fit()

    # ---------------------------------------------------------------- geometry
    def ncols(self):
        return max(1, int(self.meta.get("page_extra", {}).get("cols", 1))) if hasattr(self, "meta") else 1

    def col_gap(self):
        return float(self.meta.get("page_extra", {}).get("colgap", 36.0)) * PX_PER_PT if hasattr(self, "meta") else 0.0

    def full_width(self):
        l, r, _t, _b = self.margins_cm
        return max(60.0, (self.size_cm[0] - l - r) * CM_PX)

    def text_width(self):
        """The width text wraps at: the whole column of text, or one column of several."""
        n = self.ncols()
        if n == 1:
            return self.full_width()
        return max(30.0, (self.full_width() - (n - 1) * self.col_gap()) / n)

    def set_columns(self, n, gap_pt=36.0, line=False):
        e = self.meta.setdefault("page_extra", {})
        if n <= 1:
            for k in ("cols", "colgap", "colline"):
                e.pop(k, None)
        else:
            e["cols"], e["colgap"], e["colline"] = int(n), float(gap_pt), bool(line)
        self.doc.setModified(True)
        self._fit()
        self.update()

    def content_height(self):
        _l, _r, t, b = self.margins_cm
        return max(60.0, (self.size_cm[1] - t - b) * CM_PX)

    def set_margins(self, margins_cm):
        self.margins_cm = tuple(margins_cm)
        self._fit()

    def set_size_cm(self, size_cm):
        self.size_cm = tuple(size_cm)
        self._fit()

    def _fit(self):
        if not hasattr(self, "doc"):
            return super()._fit()
        if abs(self.doc.pageSize().width() - self.text_width()) > 0.01:
            self.doc.setPageSize(QSizeF(self.text_width(), -1))
        self._dirty = True
        self.pages = self.npages()
        super()._fit()

    def starts(self):
        """Where each page begins in the text column (always at least [0])."""
        if self._dirty:
            self._starts = [0.0] + page_starts(self.doc, self.content_height(), self.note_heights(), self.ncols())
            self._dirty = False
        return self._starts

    def npages(self):
        n = self.ncols()
        return max(1, -(-len(self.starts()) // n))

    def seg_range(self, k):
        """Where column k (counting every column of every page) starts and ends in the text."""
        s = self.starts()
        k = max(0, min(k, len(s) - 1))
        end = s[k + 1] if k + 1 < len(s) else max(self.doc.size().height(), s[k] + 1)
        return s[k], end

    def page_range(self, i):
        n = self.ncols()
        first = min(i * n, len(self.starts()) - 1)
        last = min(i * n + n - 1, len(self.starts()) - 1)
        return self.seg_range(first)[0], self.seg_range(last)[1]

    def to_view(self, x, y):
        """A point in the text column -> widget coordinates."""
        s = self.starts()
        k = max(0, bisect.bisect_right(s, y) - 1)
        n = self.ncols()
        l, _r, t, _b = self.margins_cm
        z = self.zoom
        off = (k % n) * (self.text_width() + self.col_gap())
        return QPointF(self.page_left() + (l * CM_PX + off + x) * z, self.page_top(k // n) + (t * CM_PX + y - s[k]) * z)

    def to_doc(self, pt):
        """Widget coordinates -> a point in the text column (clicks in the margins or between pages are pulled to the nearest line)."""
        s = self.starts()
        z = self.zoom
        _w, h = self.page_px()
        n = self.ncols()
        pg = 0
        for i in range(self.npages()):
            if pt.y() >= self.page_top(i) - 1:
                pg = i
        l, _r, t, _b = self.margins_cm
        xrel = (pt.x() - self.page_left()) / z - l * CM_PX
        col = 0 if n == 1 else max(0, min(n - 1, int(xrel // (self.text_width() + self.col_gap()))))
        k = min(pg * n + col, len(s) - 1)
        lo, hi = self.seg_range(k)
        y = (pt.y() - self.page_top(pg)) / z - t * CM_PX + s[k]
        y = max(lo, min(hi - 0.01, y))
        return QPointF(xrel - col * (self.text_width() + self.col_gap()), y)

    def pos_at(self, pt):
        p = self.to_doc(pt)
        return self.doc.documentLayout().hitTest(p, Qt.FuzzyHit)

    def cursor_rect(self, cur=None):
        """The caret as a rectangle in the text column."""
        cur = cur or self.cur
        self.doc.documentLayout().documentSize()
        blk = cur.block()
        r = self.doc.documentLayout().blockBoundingRect(blk)
        lay = blk.layout()
        if lay is None or lay.lineCount() == 0:
            return QRectF(r.left(), r.top(), 1, max(r.height(), 16))
        pos = cur.position() - blk.position()
        ln = lay.lineForTextPosition(pos)
        if not ln.isValid():
            ln = lay.lineAt(lay.lineCount() - 1)
        return QRectF(r.left() + ln.cursorToX(pos)[0], r.top() + ln.y(), 1, ln.height())

    def cursor_view_rect(self):
        r = self.cursor_rect()
        a = self.to_view(r.left(), r.top())
        return QRectF(a.x(), a.y(), max(1.0, r.width() * self.zoom), r.height() * self.zoom)

    def ensure_visible(self):
        sc = self.parent()
        while sc is not None and not isinstance(sc, QScrollArea):
            sc = sc.parent()
        if sc is not None:
            r = self.cursor_view_rect()
            sc.ensureVisible(int(r.x()), int(r.center().y()), 40, int(r.height()) + 30)

    # ---------------------------------------------------------------- changes
    def _contents_changed(self):
        self._dirty = True
        self._deco = None
        self._relayout_timer.start()
        self._count_timer.start()
        self.text_changed.emit()

    def _counted(self):
        self.words = len(self.doc.toPlainText().split())
        self.refresh_review_state()
        self.text_changed.emit()

    def _moved(self, keep_goal=False):
        if not keep_goal:
            self._goal_x = None
        self._blink = True
        self._timer.start()
        self.update()
        self.ensure_visible()
        self.format_changed.emit()
        self.selection_changed.emit(self.cur.selectedText() if self.cur.hasSelection() else "")

    def _tick(self):
        self._blink = not self._blink
        r = self.cursor_view_rect().adjusted(-3, -2, 3, 2)
        self.update(r.toAlignedRect())

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self._blink = True
        self._timer.start()
        self.update()

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self._timer.stop()
        self._blink = False
        self.update()

    # ---------------------------------------------------------------- painting
    def page_notice(self, text):
        self.notice.emit(text)

    def page_px_at(self, z):
        return self.size_cm[0] * CM_PX * z, self.size_cm[1] * CM_PX * z

    def draw_text(self, p, i, x, y, z, bare=False):
        """Draws the text of page i with the sheet's top-left corner at (x, y); `bare` leaves out the cursor and selection (printing)."""
        l, r, t, _b = self.margins_cm
        self.draw_page_art(p, x, y, z, bare)
        n = self.ncols()
        for c in range(n):
            k = i * n + c
            if k >= len(self.starts()):
                break
            self._draw_column(p, k, c, x, y, z, bare)
        if not bare:
            self.draw_paper_page(p, x, y, z)
        self.draw_ink(p, i, x, y, z)
        if n > 1 and self.meta.get("page_extra", {}).get("colline"):
            lo, hi = self.page_range(i)
            tw, gap = self.text_width(), self.col_gap()
            p.save()
            p.setPen(QPen(QColor("#777777"), max(1.0, z)))
            for c in range(1, n):
                gx = x + (l * CM_PX + c * (tw + gap) - gap / 2) * z
                p.drawLine(QPointF(gx, y + t * CM_PX * z), QPointF(gx, y + (t * CM_PX + self.content_height()) * z))
            p.restore()
        self._draw_header_footer(p, i, x, y, z)

    def _draw_column(self, p, k, col, x, y, z, bare):
        lo, hi = self.seg_range(k)
        l, r, t, _b = self.margins_cm
        off = col * (self.text_width() + self.col_gap())
        lay = self.doc.documentLayout()
        ctx = QAbstractTextDocumentLayout.PaintContext()
        pal = QPalette()
        pal.setColor(QPalette.Text, QColor("#000000"))
        pal.setColor(QPalette.Highlight, QColor("#b7e4cf"))
        pal.setColor(QPalette.HighlightedText, QColor("#000000"))
        ctx.palette = pal
        if self.ncols() == 1:
            ctx.clip = QRectF(-l * CM_PX, lo, self.text_width() + (l + r) * CM_PX, hi - lo)
        else:
            ctx.clip = QRectF(-self.col_gap() / 2, lo, self.text_width() + self.col_gap(), hi - lo)
        ctx.cursorPosition = -1
        if not bare:
            if self.cur.hasSelection():
                sel = QAbstractTextDocumentLayout.Selection()
                sel.cursor = self.cur
                sel.format.setBackground(QColor("#b7e4cf"))
                ctx.selections = [sel]
            elif self.hasFocus() and self._blink:
                ctx.cursorPosition = self.cur.position()
        p.save()
        p.translate(x + (l * CM_PX + off) * z, y + t * CM_PX * z)
        p.scale(z, z)
        p.translate(0, -lo)
        p.setClipRect(ctx.clip)
        deco = self._decorations()
        tw = self.text_width()
        for top, bot, lm, rm, bdr, shade in deco:
            if shade and bot >= lo and top <= hi:
                p.fillRect(QRectF(lm, top, tw - rm - lm, bot - top), QColor(shade))
        self._shadow_pass(p, lo, hi)
        for rc in self.cc_boxes(lo, hi):
            p.fillRect(rc.adjusted(-1, 0, 1, 0), QColor(120, 170, 150, 45 if not getattr(self, "design_mode", False) else 90))
        lay.draw(p, ctx)
        self._leader_pass(p, lo, hi)
        for top, bot, lm, rm, bdr, shade in deco:
            if not bdr or bot < lo or top > hi:
                continue
            x0, x1 = lm, tw - rm
            for k, ln in bdr.items():
                pen = QPen(QColor(ln[1]))
                pen.setWidthF(max(0.8, ln[0] * PX_PER_PT))
                p.setPen(pen)
                gap = (ln[2] if len(ln) > 2 else 0.0) * PX_PER_PT
                if k == "t":
                    p.drawLine(QPointF(x0, top - gap), QPointF(x1, top - gap))
                elif k == "b":
                    p.drawLine(QPointF(x0, bot + gap), QPointF(x1, bot + gap))
                elif k == "l":
                    p.drawLine(QPointF(x0 - gap, top), QPointF(x0 - gap, bot))
                elif k == "r":
                    p.drawLine(QPointF(x1 + gap, top), QPointF(x1 + gap, bot))
        p.restore()
        self._draw_footnotes(p, k, col, x, y, z)

    def _draw_header_footer(self, p, i, x, y, z):
        l = self.margins_cm[0] * CM_PX
        extra = self.meta.get("page_extra", {})
        _w, ph = self.page_px_at(1.0)
        for kind in ("header", "footer"):
            d = self.hf_document(kind, i + 1)
            if d is None:
                continue
            h = d.size().height()
            off = (extra.get("hdr", 36.0) * PX_PER_PT) if kind == "header" else ph - extra.get("ftr", 36.0) * PX_PER_PT - h
            ctx = QAbstractTextDocumentLayout.PaintContext()
            pal = QPalette()
            pal.setColor(QPalette.Text, QColor("#444444"))
            ctx.palette = pal
            ctx.cursorPosition = -1
            p.save()
            p.translate(x + l * z, y + off * z)
            p.scale(z, z)
            d.documentLayout().draw(p, ctx)
            p.restore()

    def _decorations(self):
        if self._deco is None:
            from .editor_pages import collect_deco
            self.doc.documentLayout().documentSize()
            self._deco = collect_deco(self.doc)
        return self._deco

    def _leader_pass(self, p, lo, hi):
        """Dots, hyphens or a line in the gap before a tab that lands on a tab stop with a leader."""
        from .editor_bridge import REFFMT, ref_fmt_of
        lay = self.doc.documentLayout()
        blk = self.doc.findBlock(max(0, lay.hitTest(QPointF(0, lo), Qt.FuzzyHit)))
        while blk.isValid():
            r = lay.blockBoundingRect(blk)
            if r.top() > hi:
                break
            bf = blk.blockFormat()
            if r.bottom() >= lo and bf.hasProperty(REFFMT) and "\t" in blk.text():
                stops = [(float(t[0]) * PX_PER_PT, t[2]) for t in ref_fmt_of(bf).get("tabs", []) if len(t) > 2]
                if any(s[1] for s in stops):
                    text = blk.text()
                    for i, ch in enumerate(text):
                        if ch != "\t":
                            continue
                        a = self.cursor_rect(self._cur_at(blk.position() + i))
                        b = self.cursor_rect(self._cur_at(blk.position() + i + 1))
                        if abs(a.top() - b.top()) > 2 or b.left() - a.left() < 10 or not (lo <= a.top() < hi):
                            continue
                        near = min(stops, key=lambda s: abs(s[0] + bf.leftMargin() - b.left()))
                        if not near[1]:
                            continue
                        y = a.top() + a.height() * 0.78
                        x0, x1 = a.left() + 3, b.left() - 3
                        p.save()
                        pen = QPen(QColor("#000000"))
                        pen.setWidthF(1.0)
                        if near[1] == "underscore":
                            p.setPen(pen)
                            p.drawLine(QPointF(x0, y + 1), QPointF(x1, y + 1))
                        elif near[1] == "hyphen":
                            p.setPen(pen)
                            xx = x0
                            while xx + 4 <= x1:
                                p.drawLine(QPointF(xx, y - 2), QPointF(xx + 4, y - 2))
                                xx += 7
                        else:
                            pen.setWidthF(1.4)
                            pen.setCapStyle(Qt.RoundCap)
                            p.setPen(pen)
                            xx = x0 + 1
                            while xx <= x1:
                                p.drawPoint(QPointF(xx, y))
                                xx += 4.5
                        p.restore()
            blk = blk.next()

    def _shadow_pass(self, p, lo, hi):
        """Text with the Shadow effect gets a grey copy drawn just behind it."""
        from .editor_bridge import FX
        lay = self.doc.documentLayout()
        pos = lay.hitTest(QPointF(0, lo), Qt.FuzzyHit)
        blk = self.doc.findBlock(max(0, pos))
        while blk.isValid():
            r = lay.blockBoundingRect(blk)
            if r.top() > hi:
                break
            tl = blk.layout()
            if r.bottom() >= lo and tl is not None and tl.lineCount() and QTextCursor(blk).currentTable() is None or (
                    r.bottom() >= lo and tl is not None and tl.lineCount()):
                it = blk.begin()
                while not it.atEnd():
                    fr = it.fragment()
                    cf = fr.charFormat()
                    if fr.isValid() and cf.hasProperty(FX) and "shadow" in (cf.property(FX) or ""):
                        self._draw_shadow(p, blk, r, fr, cf)
                    it += 1
            blk = blk.next()

    def _draw_shadow(self, p, blk, r, fr, cf):
        tl = blk.layout()
        a = fr.position() - blk.position()
        b = a + fr.length()
        f = QFont(cf.font())
        if not (cf.hasProperty(QTextFormat.FontFamily) or cf.hasProperty(QTextFormat.FontFamilies)):
            f.setFamily(self.doc.defaultFont().family())
        pt = cf.fontPointSize() or self.doc.defaultFont().pointSizeF()
        f.setPixelSize(max(4, int(round(pt * PX_PER_PT))))
        p.setFont(f)
        p.setPen(QColor(0, 0, 0, 110))
        off = max(1.0, pt * PX_PER_PT / 14)
        text = fr.text()
        for n in range(tl.lineCount()):
            ln = tl.lineAt(n)
            s0, s1 = max(a, ln.textStart()), min(b, ln.textStart() + ln.textLength())
            if s0 >= s1:
                continue
            x = r.left() + ln.cursorToX(s0)[0]
            p.drawText(QPointF(x + off, r.top() + ln.y() + ln.ascent() + off), text[s0 - a:s1 - a].rstrip("\n\u2028"))

    def paint_page(self, p, i, x, y, w, h):
        lo, hi = self.page_range(i)
        self.draw_text(p, i, x, y, self.zoom)
        if self._preedit and self.cur.block().isValid() and lo <= self.cursor_rect().top() < hi:
            cr = self.cursor_view_rect()
            f = QFont(self.doc.defaultFont())
            f.setPixelSize(max(6, int(cr.height() * 0.8)))
            p.setFont(f)
            p.setPen(QPen(QColor("#000000")))
            fm = p.fontMetrics()
            p.drawText(QPointF(cr.x(), cr.bottom() - fm.descent()), self._preedit)
            p.drawLine(QPointF(cr.x(), cr.bottom()), QPointF(cr.x() + fm.horizontalAdvance(self._preedit), cr.bottom()))

    # ---------------------------------------------------------------- mouse
    def mousePressEvent(self, e):
        if self.on_press:
            self.on_press()
        if e.button() != Qt.LeftButton:
            return super().mousePressEvent(e)
        self.setFocus()
        if self.ink_press(e):
            e.accept()
            return
        pos = self.pos_at(e.position())
        if pos < 0:
            return
        if not (e.modifiers() & Qt.ShiftModifier) and not getattr(self, "design_mode", False) and self.click_control(pos, e.globalPosition().toPoint()):
            return
        import time
        now = time.monotonic()
        if self._triple_ok(now):
            self.cur.setPosition(pos)
            self.cur.select(QTextCursor.BlockUnderCursor)
            self.cur.setPosition(self.cur.block().position())
            self.cur.setPosition(self.cur.block().position() + self.cur.block().length() - 1, QTextCursor.KeepAnchor)
        else:
            self.cur.setPosition(pos, QTextCursor.KeepAnchor if e.modifiers() & Qt.ShiftModifier else QTextCursor.MoveAnchor)
            self._drag = True
        self._click_time = 0
        self._moved()

    def _triple_ok(self, now):
        return self._click_time and now - self._click_time < QApplication.doubleClickInterval() / 1000.0

    def mouseDoubleClickEvent(self, e):
        import time
        if e.button() != Qt.LeftButton:
            return
        pos = self.pos_at(e.position())
        if pos >= 0:
            self.cur.setPosition(pos)
            self.cur.select(QTextCursor.WordUnderCursor)
            self._click_time = time.monotonic()
            self._moved()

    def mouseMoveEvent(self, e):
        if (self._ink_cur is not None or self._ink_drag) and self.ink_move(e):
            return
        if self._drag and e.buttons() & Qt.LeftButton:
            pos = self.pos_at(e.position())
            if pos >= 0:
                self.cur.setPosition(pos, QTextCursor.KeepAnchor)
                self._moved()
        else:
            super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if (self._ink_cur is not None or self._ink_drag) and self.ink_release(e):
            return
        self._drag = False
        self._after_select()
        super().mouseReleaseEvent(e)

    # ---------------------------------------------------------------- keyboard
    def focusNextPrevChild(self, _next):
        return False                                  # Tab belongs to the text, not to focus

    def keyPressEvent(self, e):
        c, key, mods = self.cur, e.key(), e.modifiers()
        if self.geez_table and self.geez_key(e):
            e.accept()
            return
        if key in (Qt.Key_Delete, Qt.Key_Backspace) and self.ink_sel and self.delete_selected_ink():
            e.accept()
            return
        ctrl, shift = bool(mods & Qt.ControlModifier), bool(mods & Qt.ShiftModifier)
        keep = QTextCursor.KeepAnchor if shift else QTextCursor.MoveAnchor
        M = QTextCursor
        if self._shortcut(e, key, ctrl, shift):
            e.accept()
            return
        moves = {Qt.Key_Left: (M.PreviousWord if ctrl else M.PreviousCharacter), Qt.Key_Right: (M.NextWord if ctrl else M.NextCharacter),
                 Qt.Key_Up: (M.PreviousBlock if ctrl else M.Up), Qt.Key_Down: (M.NextBlock if ctrl else M.Down),
                 Qt.Key_Home: (M.Start if ctrl else M.StartOfLine), Qt.Key_End: (M.End if ctrl else M.EndOfLine)}
        if key in moves:
            if key in (Qt.Key_Left, Qt.Key_Right) and c.hasSelection() and not shift and not ctrl:
                c.setPosition(c.selectionStart() if key == Qt.Key_Left else c.selectionEnd())
            else:
                if key in (Qt.Key_Up, Qt.Key_Down):
                    if self._goal_x is None:
                        self._goal_x = self.cursor_rect().left()
                c.movePosition(moves[key], keep)
                if key in (Qt.Key_Up, Qt.Key_Down):
                    self._keep_x(c, keep)
            self._moved(keep_goal=key in (Qt.Key_Up, Qt.Key_Down))
        elif key in (Qt.Key_PageUp, Qt.Key_PageDown):
            self._page_move(-1 if key == Qt.Key_PageUp else 1, keep)
        elif key == Qt.Key_Backspace:
            self.backspace(ctrl)
        elif key == Qt.Key_Delete:
            self.delete_forward(ctrl)
        elif key in (Qt.Key_Return, Qt.Key_Enter):
            if ctrl:
                self.do("page_break")
            elif shift:
                self.type_text("\u2028")
            else:
                self.enter()
        elif key == Qt.Key_Tab or key == Qt.Key_Backtab:
            self.tab(back=(key == Qt.Key_Backtab or shift))
        elif key == Qt.Key_Escape:
            e.ignore()
            return
        else:
            t = e.text()
            if t and t[0] >= " " and t[0] != "\x7f" and not (ctrl and not (mods & Qt.AltModifier)):
                self.type_text(t)
            else:
                e.ignore()
                return
        e.accept()

    def _keep_x(self, c, keep):
        """Up/Down keep the horizontal position of the caret across lines and pages."""
        r = self.cursor_rect(c)
        p = self.doc.documentLayout().hitTest(QPointF(self._goal_x if self._goal_x is not None else r.left(), r.center().y()),
                                              Qt.FuzzyHit)
        if p >= 0 and c.block().isValid() and p != c.position():
            c.setPosition(p, keep)

    def _page_move(self, d, keep):
        sc = self.parent()
        while sc is not None and not isinstance(sc, QScrollArea):
            sc = sc.parent()
        step = (sc.viewport().height() - 40) if sc is not None else 600
        r = self.cursor_view_rect()
        pos = self.pos_at(QPointF(r.x() + 1, r.center().y() + d * step))
        if sc is not None:
            sc.verticalScrollBar().setValue(sc.verticalScrollBar().value() + d * step)
        if pos >= 0:
            self.cur.setPosition(pos, keep)
        self._moved()

    def _shortcut(self, e, key, ctrl, shift):
        if e.matches(QKeySequence.Copy):
            return self.do("copy") or True
        if e.matches(QKeySequence.Cut):
            return self.do("cut") or True
        if e.matches(QKeySequence.Paste):
            return self.do("paste", "keep") or True
        if e.matches(QKeySequence.SelectAll):
            return self.do("select_all") or True
        if e.matches(QKeySequence.Undo):
            return self.undo() or True
        if e.matches(QKeySequence.Redo):
            return self.redo() or True
        if not ctrl:
            return False
        table = {Qt.Key_B: ("bold", None), Qt.Key_I: ("italic", None), Qt.Key_U: ("underline", None), Qt.Key_E: ("align", "center"),
                 Qt.Key_L: ("align", "left"), Qt.Key_R: ("align", "right"), Qt.Key_J: ("align", "justify"),
                 Qt.Key_BracketRight: ("grow", None), Qt.Key_BracketLeft: ("shrink", None), Qt.Key_Space: ("clear_char", None),
                 Qt.Key_F: ("find", None), Qt.Key_H: ("replace", None), Qt.Key_Equal: ("superscript" if shift else "subscript", None),
                 Qt.Key_Plus: ("superscript" if shift else "subscript", None), Qt.Key_8: ("show_marks", None) if shift else None,
                 Qt.Key_M: ("indent", -1 if shift else 1), Qt.Key_Greater: ("grow", None), Qt.Key_Less: ("shrink", None)}
        hit = table.get(key)
        if not hit:
            return False
        name, val = hit
        if name in ("bold", "italic", "underline", "strike", "subscript", "superscript"):
            val = not self.state().get(name, False)
        elif name == "show_marks":
            val = not self.show_marks
        self.do(name, val)
        return True

    # ---------------------------------------------------------------- typing
    def type_text(self, text):
        if self.read_only:
            return
        if self.track:
            self.tracked_insert(text)
        else:
            self.cur.insertText(text)
        self._moved()

    def enter(self):
        c = self.cur
        if self.read_only:
            return
        c.beginEditBlock()
        bf = c.blockFormat()
        lst = c.currentList()
        if lst is not None and not c.block().text() and not c.hasSelection():
            lst.remove(c.block())                         # Enter on an empty list item ends the list
            nb = c.blockFormat()
            nb.setIndent(0)
            c.setBlockFormat(nb)
        elif bf.headingLevel() and c.atBlockEnd() and not c.hasSelection():
            c.insertBlock(normal_block(), QTextCharFormat())
        else:
            c.insertBlock()
        c.endEditBlock()
        self._moved()

    def backspace(self, word=False):
        c = self.cur
        if self.read_only:
            return
        if self.track:
            self.tracked_remove(QTextCursor.PreviousWord if word else QTextCursor.PreviousCharacter)
        elif c.hasSelection():
            c.removeSelectedText()
        elif c.atBlockStart() and c.currentList() is not None:
            c.currentList().remove(c.block())
            bf = c.blockFormat()
            bf.setIndent(0)
            c.setBlockFormat(bf)
        elif word:
            c.movePosition(QTextCursor.PreviousWord, QTextCursor.KeepAnchor)
            c.removeSelectedText()
        else:
            c.deletePreviousChar()
        self._moved()

    def delete_forward(self, word=False):
        c = self.cur
        if self.read_only:
            return
        if self.track:
            self.tracked_remove(QTextCursor.NextWord if word else QTextCursor.NextCharacter)
        elif c.hasSelection():
            c.removeSelectedText()
        elif word:
            c.movePosition(QTextCursor.NextWord, QTextCursor.KeepAnchor)
            c.removeSelectedText()
        else:
            c.deleteChar()
        self._moved()

    def tab(self, back=False):
        c = self.cur
        if c.currentList() is not None and (c.atBlockStart() or back or c.hasSelection()):
            self.do("indent", -1 if back else 1)
        elif back:
            return
        else:
            c.insertText("\t")
            self._moved()

    def undo(self):
        self.doc.undo(self.cur)
        self._moved()

    def redo(self):
        self.doc.redo(self.cur)
        self._moved()

    # ---------------------------------------------------------------- input methods (Amharic, Chinese, … keyboards)
    def inputMethodEvent(self, e):
        c = self.cur
        if self.read_only:
            e.accept()
            return
        if e.replacementLength() > 0 or e.replacementStart():
            c2 = QTextCursor(c)
            c2.setPosition(c.position() + e.replacementStart())
            c2.setPosition(c.position() + e.replacementStart() + e.replacementLength(), QTextCursor.KeepAnchor)
            c2.removeSelectedText()
        if e.commitString():
            self.type_text(e.commitString())
        self._preedit = e.preeditString()
        self._moved()
        e.accept()

    def inputMethodQuery(self, q):
        from PySide6.QtCore import Qt as _Qt
        if q == _Qt.ImCursorRectangle:
            return self.cursor_view_rect().toRect()
        if q == _Qt.ImFont:
            return self.doc.defaultFont()
        if q == _Qt.ImCursorPosition:
            return self.cur.position() - self.cur.block().position()
        if q == _Qt.ImSurroundingText:
            return self.cur.block().text()
        if q == _Qt.ImCurrentSelection:
            return self.cur.selectedText()
        return super().inputMethodQuery(q)

    # ---------------------------------------------------------------- the document
    def set_model(self, model):
        """Shows a docmodel.Doc."""
        from .editor_bridge import doc_to_qt
        qdoc, self.images = doc_to_qt(model, self.doc)
        pg = model.page or {}
        self.spell_code = rv_lang(model.lang)
        self.meta = {"title": model.title, "author": model.author, "lang": model.lang, "header": list(model.header or []),
                     "footer": list(model.footer or []), "sources": [dict(s) for s in (model.sources or [])],
                     "page_extra": {k: pg[k] for k in ("hdr", "ftr", "first_blank", "font", "size", "pgbdr", "pgbdr_w", "bg", "wm", "cols", "colgap", "colline", "ink", "lines", "grid") if k in pg}}
        self._reset_doc()
        if pg.get("w") and pg.get("h"):
            self.size_cm = (pg["w"] / 72 * 2.54, pg["h"] / 72 * 2.54)
        if pg.get("ml") is not None:
            self.margins_cm = tuple((pg.get(k) or 72) / 72 * 2.54 for k in ("ml", "mr", "mt", "mb"))
        self.refresh_sources_menu()

    def to_model(self, title=""):
        from .editor_bridge import qt_to_doc
        mt = self.meta
        m = qt_to_doc(self.doc, getattr(self, "images", {}), mt.get("title") or title, mt.get("author", ""), mt.get("lang", ""))
        m.header, m.footer, m.sources = list(mt.get("header", [])), list(mt.get("footer", [])), [dict(s) for s in mt.get("sources", [])]
        m.page = {**mt.get("page_extra", {}),"w": self.size_cm[0] / 2.54 * 72, "h": self.size_cm[1] / 2.54 * 72, "ml": self.margins_cm[0] / 2.54 * 72,
                  "mr": self.margins_cm[1] / 2.54 * 72, "mt": self.margins_cm[2] / 2.54 * 72, "mb": self.margins_cm[3] / 2.54 * 72}
        return m

    def _reset_doc(self):
        d = self.doc
        d.documentLayout().setPaintDevice(d._device)
        f = QFont(DEFAULT_FONT)
        f.setPointSizeF(DEFAULT_PT)
        d.setDefaultFont(f)
        d.setDocumentMargin(0)
        d.setIndentWidth(48)
        self.cur = QTextCursor(d)
        d.setPageSize(QSizeF(self.text_width(), -1))
        self._dirty = True
        self._fit()
        self._moved()

    def clear(self):
        self.meta = {}
        self.images = {}
        self.doc.clear()
        self.cur = QTextCursor(self.doc)
        self.cur.setBlockFormat(normal_block())
        self.doc.setUndoRedoEnabled(True)
        self.doc.setModified(False)
        self._reset_doc()
