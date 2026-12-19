"""Continuous-scroll page view. Only the pages on screen (plus one either side) are ever rendered."""
from bisect import bisect_right
from collections import OrderedDict

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QKeySequence, QPainter, QPen, QPixmap

from . import reader_notes as rn
from .reader_style import luminance
from PySide6.QtWidgets import QAbstractScrollArea

GAP = 14          # between pages (px)
MARGIN = 18       # around the whole document (px)
ZOOM_MIN, ZOOM_MAX = 0.2, 6.0
FIT_MAX = 1.5     # "Fit width" never enlarges a page beyond this, so wide windows stay comfortable
CACHE_PAGES = 32


class PageView(QAbstractScrollArea):
    page_changed = Signal(int)       # 0-based page nearest the top of the window
    zoom_changed = Signal(float, bool)   # zoom factor, is "fit width"
    selection_made = Signal(int, int, int, QRect)     # page, first word, last word, where to show the colour bar
    selection_cleared = Signal()
    annotation_clicked = Signal(str, QRect)           # highlight id, its place on screen
    context_requested = Signal(int, float, float, object)   # page, x, y (points), global position: right-click

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc = None
        self.sizes = []
        self.zoom, self.fit_width = 1.0, True
        self.offsets, self.total_h, self.max_w = [], 0, 1.0
        self.cache = OrderedDict()
        self.bg = QColor("#0e1713")
        self.paper = QColor("#ffffff")
        self.theme = None        # None = pages as the book has them, else (background hex, text hex)
        self.dark = False
        self._cur = -1
        self.marks = {}          # page -> [(x0, y0, x1, y1)] search matches, in points
        self.active = None       # (page, index into marks[page]) of the current match
        self.ann_marks = {}      # page -> [(x0, y0, x1, y1, "#rrggbb", annotation id)] the user's highlights
        self.speaking = None     # (page, [(x0, y0, x1, y1)]): the sentence being read aloud
        self.sel = None          # (page, first word, last word): the selection, or its first page when it spans pages
        self._multi = None       # (first page, first word, last page, last word) when the selection spans pages
        self._drag_pos = None    # last mouse position while dragging (for auto-scroll)
        self._auto = QTimer(self)
        self._auto.setInterval(30)
        self._auto.timeout.connect(self._autoscroll)
        self._press = None       # (page, anchor word, mouse position) while the button is down
        self.viewport().setMouseTracking(True)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._render_next)
        self.verticalScrollBar().setSingleStep(70)
        self.horizontalScrollBar().setSingleStep(70)
        self.setFocusPolicy(Qt.StrongFocus)
        self.viewport().setAttribute(Qt.WA_OpaquePaintEvent, True)

    # ------------------------------------------------------------ document
    def set_doc(self, doc):
        self.doc = doc
        self.cache.clear()
        self.marks, self.active = {}, None
        self.ann_marks, self.sel, self._press, self._multi = {}, None, None, None
        self._cur = -1
        self.sizes = doc.page_sizes() if doc else []
        self.max_w = max((w for w, _ in self.sizes), default=1.0)
        self._layout()
        self.verticalScrollBar().setValue(0)
        self.horizontalScrollBar().setValue(0)
        self._after_scroll()
        self.viewport().update()

    def relayout_keep_position(self, progress=None):
        """Call after the page count changed (e.g. new text size). progress: 0..1 of the book to stay at."""
        if progress is None:
            progress = self.progress()
        self.cache.clear()
        self.sizes = self.doc.page_sizes()
        self.max_w = max((w for w, _ in self.sizes), default=1.0)
        self._layout()
        self.goto_page(int(progress * max(0, len(self.sizes) - 1) + 0.5))
        self.viewport().update()

    def progress(self):
        n = len(self.sizes)
        return self._cur / (n - 1) if n > 1 and self._cur >= 0 else 0.0

    # ------------------------------------------------------------ layout
    def _ref(self):
        return self.viewport().height() // 3

    def _anchor(self):
        """(page, fraction down that page) at the reading line, to restore after zooming."""
        if not self.offsets:
            return 0, 0.0
        y = self.verticalScrollBar().value() + self._ref()
        p = max(0, bisect_right(self.offsets, y) - 1)
        h = self.sizes[p][1] * self.zoom
        return p, (y - self.offsets[p]) / h if h else 0.0

    def _restore(self, anchor):
        p, frac = anchor
        if self.offsets:
            y = self.offsets[p] + frac * self.sizes[p][1] * self.zoom - self._ref()
            self.verticalScrollBar().setValue(int(max(0, y)))

    def _layout(self):
        vw, vh = self.viewport().width(), self.viewport().height()
        if self.fit_width and self.sizes:
            self.zoom = max(ZOOM_MIN, min(FIT_MAX, (vw - 2 * MARGIN) / self.max_w))
        y, self.offsets = MARGIN, []
        for _w, h in self.sizes:
            self.offsets.append(y)
            y += int(round(h * self.zoom)) + GAP
        self.total_h = y - GAP + MARGIN if self.sizes else 0
        content_w = int(self.max_w * self.zoom) + 2 * MARGIN
        vb, hb = self.verticalScrollBar(), self.horizontalScrollBar()
        vb.setRange(0, max(0, self.total_h - vh))
        vb.setPageStep(max(50, int(vh * 0.9)))
        hb.setRange(0, max(0, content_w - vw))
        hb.setPageStep(max(50, int(vw * 0.9)))
        self.zoom_changed.emit(self.zoom, self.fit_width)

    def set_zoom(self, zoom, fit=False):
        if not self.sizes:
            return
        anchor = self._anchor()
        self.fit_width = fit
        self.zoom = max(ZOOM_MIN, min(ZOOM_MAX, zoom))
        self.cache.clear()
        self._layout()
        self._restore(anchor)
        self.viewport().update()
        self._after_scroll()

    def zoom_by(self, factor):
        self.set_zoom(self.zoom * factor)

    def set_fit_width(self):
        self.set_zoom(self.zoom, fit=True)

    def resizeEvent(self, e):  # noqa: N802
        anchor = self._anchor()
        old = self.zoom
        self._layout()
        if self.fit_width and abs(old - self.zoom) > 1e-6:
            self.cache.clear()
        self._restore(anchor)
        super().resizeEvent(e)

    # ------------------------------------------------------------ navigation
    def goto_page(self, index):
        if not self.offsets:
            return
        index = max(0, min(len(self.offsets) - 1, index))
        self.verticalScrollBar().setValue(max(0, self.offsets[index] - MARGIN))
        self._after_scroll()

    def current_anchor(self):
        """(page, fraction down that page) at the reading line — what to save as 'where I stopped'."""
        return self._anchor()

    def goto_anchor(self, page, frac):
        if not self.offsets:
            return
        page = max(0, min(len(self.offsets) - 1, page))
        self._restore((page, max(0.0, min(1.0, frac))))
        self._after_scroll()
        self.viewport().update()

    def current_page(self):
        return max(0, self._cur)

    def _after_scroll(self):
        if not self.offsets:
            return
        y = self.verticalScrollBar().value() + self._ref()
        p = max(0, min(len(self.offsets) - 1, bisect_right(self.offsets, y) - 1))
        if p != self._cur:
            self._cur = p
            self.page_changed.emit(p)

    def scrollContentsBy(self, dx, dy):  # noqa: N802
        self.viewport().update()
        self._after_scroll()

    def visible_range(self):
        if not self.offsets:
            return 0, -1
        top = self.verticalScrollBar().value()
        bottom = top + self.viewport().height()
        first = max(0, bisect_right(self.offsets, top) - 1)
        if self.offsets[first] + self.sizes[first][1] * self.zoom < top:
            first += 1
        last = first
        while last + 1 < len(self.offsets) and self.offsets[last + 1] <= bottom:
            last += 1
        return first, min(last, len(self.offsets) - 1)

    # ------------------------------------------------------------ colours
    def set_theme(self, colors):
        """colors: None (the book's own colours) or (page background, text colour) as '#rrggbb'."""
        colors = tuple(colors) if colors else None
        if colors == self.theme:
            return
        self.theme = colors
        self.dark = bool(colors) and luminance(colors[0]) < 0.45
        self.bg = QColor(colors[0]).darker(140) if self.dark else QColor("#0e1713")
        self.cache.clear()
        self.viewport().update()

    # ------------------------------------------------------------ painting / rendering
    def _key(self, i):
        return (i, round(self.zoom * self.devicePixelRatioF(), 3), self.theme)

    def page_rect(self, i):
        vw = self.viewport().width()
        content_w = max(int(self.max_w * self.zoom) + 2 * MARGIN, vw)
        w, h = self.sizes[i][0] * self.zoom, self.sizes[i][1] * self.zoom
        x = (content_w - w) / 2 - self.horizontalScrollBar().value()
        y = self.offsets[i] - self.verticalScrollBar().value()
        return QRectF(x, y, w, h)

    def paintEvent(self, e):  # noqa: N802
        p = QPainter(self.viewport())
        p.fillRect(e.rect(), self.bg)
        if not self.doc:
            return
        first, last = self.visible_range()
        missing = False
        for i in range(first, last + 1):
            r = self.page_rect(i)
            pm = self.cache.get(self._key(i))
            if pm is None:
                p.fillRect(r, QColor(self.theme[0]) if self.theme else self.paper)
                missing = True
            else:
                self.cache.move_to_end(self._key(i))
                p.drawPixmap(r, pm, QRectF(pm.rect()))
            self._paint_user_marks(p, i, r)
            self._paint_marks(p, i, r)
            self._paint_speaking(p, i, r)
            p.setPen(QPen(QColor(0, 0, 0, 90), 1))
            p.drawRect(r.adjusted(-0.5, -0.5, 0.5, 0.5))
        p.end()
        if missing:
            self._timer.start()

    def set_speaking(self, page, rects):
        self.speaking = (page, rects) if page is not None and rects else None
        self.viewport().update()

    def _paint_speaking(self, p, i, page_rect):
        if not self.speaking or self.speaking[0] != i:
            return
        z = self.zoom
        p.save()
        for x0, y0, x1, y1 in self.speaking[1]:
            r = QRectF(page_rect.x() + x0 * z, page_rect.y() + y0 * z, (x1 - x0) * z, (y1 - y0) * z)
            p.fillRect(r, QColor(64, 156, 255, 90))
            p.setPen(QPen(QColor(30, 110, 220), 2))
            p.drawLine(r.bottomLeft(), r.bottomRight())
        p.restore()

    def _paint_marks(self, p, i, page_rect):
        rects = self.marks.get(i)
        if not rects:
            return
        p.save()
        if not self.dark:
            p.setCompositionMode(QPainter.CompositionMode_Multiply)   # like a real highlighter: text stays readable
        z = self.zoom
        for k, (x0, y0, x1, y1) in enumerate(rects):
            r = QRectF(page_rect.x() + x0 * z, page_rect.y() + y0 * z, (x1 - x0) * z, (y1 - y0) * z)
            now = self.active == (i, k)
            if self.dark:       # on a dark page a multiplied colour would vanish, so tint instead
                p.fillRect(r, QColor(255, 140, 0, 150) if now else QColor(255, 235, 59, 105))
            else:
                p.fillRect(r, QColor(255, 140, 0) if now else QColor(255, 235, 59))
        p.restore()
        if self.active and self.active[0] == i:
            x0, y0, x1, y1 = rects[self.active[1]]
            p.setPen(QPen(QColor(230, 90, 0), 2))
            p.drawRect(QRectF(page_rect.x() + x0 * z, page_rect.y() + y0 * z, (x1 - x0) * z, (y1 - y0) * z))

    def _paint_user_marks(self, p, i, page_rect):
        z = self.zoom
        rects = self.ann_marks.get(i, [])
        sel = any(sp[0] == i for sp in self.spans())
        if not rects and not sel:
            return
        p.save()
        if not self.dark:
            p.setCompositionMode(QPainter.CompositionMode_Multiply)
        lines = []
        for m in rects:
            x0, y0, x1, y1, color, _id = m[:6]
            kind = m[6] if len(m) > 6 else "highlight"
            c = QColor(color)
            box = QRectF(page_rect.x() + x0 * z, page_rect.y() + y0 * z, (x1 - x0) * z, (y1 - y0) * z)
            if kind == "highlight":
                if self.dark:
                    c.setAlpha(110)
                p.fillRect(box, c)
            else:
                lines.append((kind, c, box))
        p.restore()
        for kind, c, box in lines:
            if kind == "sticky":
                self._paint_sticky(p, c, box)
                continue
            ink = c if self.dark else c.darker(135)
            p.setPen(QPen(ink, max(1.6, 1.3 * z), Qt.SolidLine, Qt.FlatCap))
            y = box.bottom() - 0.5 * z if kind == "underline" else box.top() + box.height() * 0.58
            p.drawLine(QPointF(box.left(), y), QPointF(box.right(), y))
        if sel:
            for x0, y0, x1, y1 in self.selection_rects(i):
                p.fillRect(QRectF(page_rect.x() + x0 * z, page_rect.y() + y0 * z, (x1 - x0) * z, (y1 - y0) * z),
                           QColor(40, 110, 255, 85))

    def _paint_sticky(self, p, c, box):
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(c.darker(160), 1.2))
        p.setBrush(c)
        p.drawRoundedRect(box, 2.5, 2.5)
        p.setPen(QPen(c.darker(200), 1.1))
        for k in (0.30, 0.50, 0.70):
            y = box.top() + box.height() * k
            p.drawLine(QPointF(box.left() + box.width() * 0.2, y), QPointF(box.right() - box.width() * 0.2, y))
        p.restore()

    def contextMenuEvent(self, e):  # noqa: N802
        if not (self.doc and self.offsets):
            return super().contextMenuEvent(e)
        pos = e.pos()
        page = self._page_at(pos.y())
        x, y = self._to_page(page, pos)
        self.context_requested.emit(page, x, y, e.globalPos())
        e.accept()

    def set_annotations(self, ann_marks):
        self.ann_marks = ann_marks
        self.viewport().update()

    def set_marks(self, marks, active=None):
        self.marks, self.active = marks, active
        self.viewport().update()

    def goto_rect(self, page, rect):
        """Scroll so the rectangle (page coordinates, points) is comfortably in view."""
        if not self.offsets or not (0 <= page < len(self.offsets)):
            return
        x0, y0, x1, y1 = rect
        z = self.zoom
        vb, hb = self.verticalScrollBar(), self.horizontalScrollBar()
        top = self.offsets[page] + y0 * z
        bottom = self.offsets[page] + y1 * z
        if top < vb.value() + 20 or bottom > vb.value() + self.viewport().height() - 20:
            vb.setValue(int(max(0, top - self.viewport().height() / 3)))
        r = self.page_rect(page)
        left, right = r.x() + x0 * z, r.x() + x1 * z
        if left < 20 or right > self.viewport().width() - 20:
            hb.setValue(int(hb.value() + left - self.viewport().width() / 3))
        self.viewport().update()
        self._after_scroll()

    def _wanted(self):
        first, last = self.visible_range()
        order = list(range(first, last + 1))
        for extra in (last + 1, first - 1):
            if 0 <= extra < len(self.sizes):
                order.append(extra)
        return order

    def _render_next(self):
        if not self.doc:
            return
        order = self._wanted()
        for i in order:
            if self._key(i) in self.cache:
                continue
            self.cache[self._key(i)] = self._render(i)
            keep = {self._key(j) for j in order}
            while len(self.cache) > CACHE_PAGES:
                for k in list(self.cache):
                    if k not in keep:
                        del self.cache[k]
                        break
                else:
                    break
            self.viewport().update()
            self._timer.start()      # one page per tick so scrolling stays smooth
            return

    def _render(self, i):
        dpr = self.devicePixelRatioF()
        data, w, h, stride = self.doc.render(i, self.zoom * dpr)
        img = QImage(data, w, h, stride, QImage.Format_RGB888).copy()
        if self.theme:
            img = colorize(img, self.theme[0], self.theme[1])
        pm = QPixmap.fromImage(img)
        pm.setDevicePixelRatio(1.0)
        return pm

    # ------------------------------------------------------------ selecting text
    def _page_at(self, y_view):
        y = self.verticalScrollBar().value() + y_view
        return max(0, min(len(self.offsets) - 1, bisect_right(self.offsets, y) - 1))

    def _to_page(self, page, pos):
        r = self.page_rect(page)
        return (pos.x() - r.x()) / self.zoom, (pos.y() - r.y()) / self.zoom

    def from_page(self, page, rect):
        """A rectangle in page points -> the same place in viewport pixels."""
        r, z = self.page_rect(page), self.zoom
        return QRect(int(r.x() + rect[0] * z), int(r.y() + rect[1] * z), int((rect[2] - rect[0]) * z),
                     int((rect[3] - rect[1]) * z))

    def spans(self):
        """The selection as [(page, first word, last word)], one entry per page it touches."""
        if not self.sel:
            return []
        if not self._multi:
            return [self.sel]
        p0, i0, p1, j1 = self._multi
        out = []
        for pg in range(p0, p1 + 1):
            n = len(self.doc.page_words(pg))
            if not n:
                continue
            a = i0 if pg == p0 else 0
            b = j1 if pg == p1 else n - 1
            if a <= b:
                out.append((pg, a, b))
        return out

    def selection_rects(self, page=None):
        """Highlight rectangles of the selection on `page` (default: its last page), in page points."""
        sp = self.spans()
        if not sp:
            return []
        if page is None:
            page = sp[-1][0]
        for pg, i, j in sp:
            if pg == page:
                return rn.line_rects(self.doc.page_words(pg), i, j)
        return []

    def selected_text(self):
        return " ".join(" ".join(w[4] for w in self.doc.page_words(pg)[i:j + 1]) for pg, i, j in self.spans())

    def _set_selection(self, page, anchor, pos):
        """Selection from the pressed word to the word nearest the mouse, which may be on another page."""
        pg = self._page_at(pos.y())
        x, y = self._to_page(pg, pos)
        words = self.doc.page_words(pg)
        if pg == page:
            cur = rn.nearest_word(words, x, y)
            if cur is None:
                return
            self.sel, self._multi = (page, min(anchor, cur), max(anchor, cur)), None
        else:
            cur = rn.nearest_word(words, x, y) if words else None
            if cur is None:
                cur = 0 if pg > page else -1
                if not words:
                    return
            if pg > page:
                a, b = (page, anchor), (pg, cur)
            else:
                a, b = (pg, cur), (page, anchor)
            self._multi = (a[0], a[1], b[0], b[1])
            first = self.spans()
            self.sel = first[0] if first else None
            if not self.sel:
                self._multi = None
        self.viewport().update()

    def _autoscroll(self):
        if not (self._press and self._drag_pos is not None):
            self._auto.stop()
            return
        h = self.viewport().height()
        y = self._drag_pos.y()
        dy = y if y < 0 else (y - h if y > h else 0)
        if not dy:
            return
        vb = self.verticalScrollBar()
        vb.setValue(vb.value() + int(max(-120, min(120, dy * 0.6 + (8 if dy > 0 else -8)))))
        page, anchor, _start = self._press
        self._set_selection(page, anchor, self._drag_pos)

    def clear_selection(self):
        if self.sel or self._press:
            self.sel, self._press, self._multi = None, None, None
            self._auto.stop()
            self.viewport().update()
            self.selection_cleared.emit()

    def _hit_annotation(self, page, x, y):
        for m in self.ann_marks.get(page, []):
            x0, y0, x1, y1, aid = m[0], m[1], m[2], m[3], m[5]
            if x0 <= x <= x1 and y0 <= y <= y1:
                return aid, (x0, y0, x1, y1)
        return None

    def _anchor_rect(self, page):
        """Where the colour bar goes: under the last line of the selection (viewport pixels)."""
        rects = self.selection_rects()
        return self.from_page(page, rects[-1]) if rects else QRect()

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() != Qt.LeftButton or not self.doc or not self.offsets:
            return super().mousePressEvent(e)
        self.setFocus()
        pos = e.position().toPoint()
        page = self._page_at(pos.y())
        x, y = self._to_page(page, pos)
        hit = self._hit_annotation(page, x, y)
        if hit:
            self.clear_selection()
            self.annotation_clicked.emit(hit[0], self.from_page(page, hit[1]))
            return
        words = self.doc.page_words(page)
        had = self.sel is not None
        self.sel = None
        self._multi = None
        self._press = None
        if words:
            idx = rn.word_at(words, x, y)
            if idx is None:
                idx = rn.nearest_word(words, x, y)
            self._press = (page, idx, pos)
        if had:
            self.selection_cleared.emit()
        self.viewport().update()

    def mouseMoveEvent(self, e):  # noqa: N802
        pos = e.position().toPoint()
        if self._press and e.buttons() & Qt.LeftButton:
            page, anchor, start = self._press
            if (pos - start).manhattanLength() >= 4 or self.sel:
                self._drag_pos = pos
                self._set_selection(page, anchor, pos)
                if not self.viewport().rect().contains(pos) and not self._auto.isActive():
                    self._auto.start()
            return
        if self.doc and self.offsets:
            page = self._page_at(pos.y())
            x, y = self._to_page(page, pos)
            if self._hit_annotation(page, x, y):
                self.viewport().setCursor(Qt.PointingHandCursor)
            elif rn.word_at(self.doc.page_words(page), x, y) is not None:
                self.viewport().setCursor(Qt.IBeamCursor)
            else:
                self.viewport().unsetCursor()
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):  # noqa: N802
        if self._press and e.button() == Qt.LeftButton:
            self._press = None
            self._auto.stop()
            if self.sel:
                last = self.spans()[-1][0]
                self.selection_made.emit(self.sel[0], self.sel[1], self.sel[2], self._anchor_rect(last))
            self.viewport().update()
            return
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):  # noqa: N802
        if e.button() != Qt.LeftButton or not self.doc or not self.offsets:
            return super().mouseDoubleClickEvent(e)
        pos = e.position().toPoint()
        page = self._page_at(pos.y())
        x, y = self._to_page(page, pos)
        idx = rn.word_at(self.doc.page_words(page), x, y)
        if idx is None or self._hit_annotation(page, x, y):
            return
        self._press = None
        self._multi = None
        self.sel = (page, idx, idx)
        self.viewport().update()
        self.selection_made.emit(page, idx, idx, self._anchor_rect(page))

    # ------------------------------------------------------------ input
    def wheelEvent(self, e):  # noqa: N802
        if e.modifiers() & Qt.ControlModifier:
            steps = e.angleDelta().y() / 120.0
            if steps:
                self.zoom_by(1.1 ** steps)
            e.accept()
            return
        super().wheelEvent(e)

    def keyPressEvent(self, e):  # noqa: N802
        vb, hb = self.verticalScrollBar(), self.horizontalScrollBar()
        k, ctrl = e.key(), bool(e.modifiers() & Qt.ControlModifier)
        if e.matches(QKeySequence.Copy) and self.sel:
            QGuiApplication.clipboard().setText(self.selected_text())
            return
        if k == Qt.Key_Escape and self.sel:
            self.clear_selection()
            return
        if ctrl and k in (Qt.Key_Plus, Qt.Key_Equal):
            self.zoom_by(1.15)
        elif ctrl and k == Qt.Key_Minus:
            self.zoom_by(1 / 1.15)
        elif ctrl and k == Qt.Key_0:
            self.set_fit_width()
        elif k in (Qt.Key_PageDown, Qt.Key_Space):
            vb.setValue(vb.value() + vb.pageStep() * (-1 if e.modifiers() & Qt.ShiftModifier else 1))
        elif k == Qt.Key_PageUp:
            vb.setValue(vb.value() - vb.pageStep())
        elif k == Qt.Key_Home:
            vb.setValue(0)
        elif k == Qt.Key_End:
            vb.setValue(vb.maximum())
        elif k == Qt.Key_Down:
            vb.setValue(vb.value() + vb.singleStep())
        elif k == Qt.Key_Up:
            vb.setValue(vb.value() - vb.singleStep())
        elif k == Qt.Key_Right:
            hb.setValue(hb.value() + hb.singleStep())
        elif k == Qt.Key_Left:
            hb.setValue(hb.value() - hb.singleStep())
        else:
            super().keyPressEvent(e)


def colorize(img, bg_hex, fg_hex):
    """Recolour a page: white becomes the background colour, black becomes the text colour, greys in between."""
    bg, fg = QColor(bg_hex), QColor(fg_hex)
    table = []
    for v in range(256):
        t = v / 255.0
        table.append(QColor(round(fg.red() + (bg.red() - fg.red()) * t), round(fg.green() + (bg.green() - fg.green()) * t),
                            round(fg.blue() + (bg.blue() - fg.blue()) * t)).rgb())
    g = img.convertToFormat(QImage.Format_Grayscale8)
    out = QImage(bytes(g.constBits()), g.width(), g.height(), g.bytesPerLine(), QImage.Format_Indexed8)
    out.setColorTable(table)
    return out.copy()
