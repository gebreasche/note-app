"""The Editor's writing surface as separate pages.

`PageEdit` is a QTextEdit whose document is laid out in page-sized pieces (Qt's own pagination) and whose viewport is painted by
hand: a grey desk, white sheets with their edges, the margins, and the header and footer with live page numbers on every sheet.
The text itself is still one QTextDocument, so typing, selecting, undo, find and the saved files work as before. Mouse positions are
converted from the sheets back to the continuous document, and the scroll bar counts the sheets (not the document).
"""
import copy
import math

from PySide6.QtCore import QPoint, QPointF, QRectF, QSizeF, Qt, QTimer
from PySide6.QtGui import QAbstractTextDocumentLayout, QColor, QMouseEvent, QPainter, QPalette, QTextCharFormat, QTextDocument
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

    def sheet_top(self, i):
        return GAP + i * (self.H + GAP)

    def total(self, pages):
        return GAP + pages * (self.H + GAP)

    def doc_to_vis(self, x, y):
        i = max(0, int(y // self.th))
        return self.ml + x, self.sheet_top(i) + self.mt + (y - i * self.th)

    def vis_to_doc(self, vx, vy, pages):
        i = int((vy - GAP) // (self.H + GAP))
        i = max(0, min(pages - 1, i))
        rel = vy - self.sheet_top(i)
        dy = 0.0 if rel < self.mt else (self.th - 1 if rel >= self.mt + self.th else rel - self.mt)
        dx = max(0.0, min(self.tw - 1, vx - self.ml))
        return dx, i * self.th + dy


class PageEdit(QTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.geo = PageGeometry()
        self.header, self.footer = [], []
        self.zoom = 1.0
        self._caret_on = True
        self._pages = 1
        self._hf_cache = {}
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
        doc.setPageSize(QSizeF(self.geo.tw, self.geo.th))
        doc.setModified(was)
        if self._doc is not doc:
            self._doc = doc
            lay.documentSizeChanged.connect(lambda *_: self._layout_changed())
            lay.pageCountChanged.connect(lambda *_: self._layout_changed())
        self._layout_changed()

    def _ensure_page_size(self):
        """QTextEdit resets the page size to its own window width whenever it re-lays out; put ours back."""
        want = QSizeF(self.geo.tw, self.geo.th)
        doc = self.document()
        if doc.pageSize() != want:
            was = doc.isModified()
            doc.setPageSize(want)
            doc.setModified(was)
            return True
        return False

    def page_count(self):
        self._ensure_page_size()
        lay = self.document().documentLayout()
        lay.documentSize()                                # finishes any lazy layout first
        return max(1, lay.pageCount())

    def _layout_changed(self):
        self._pages = self.page_count()
        self._update_bar()
        self.viewport().update()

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
        return self.geo.vis_to_doc(vx, vy, self._pages)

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
            self._layout_changed()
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
            p.setClipRect(QRectF(g.ml, top + g.mt, g.tw, g.th))
            p.translate(g.ml, top + g.mt - i * g.th)
            ctx.clip = QRectF(0, i * g.th, g.tw, g.th)
            lay.draw(p, ctx)
            p.restore()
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

    # ------------------------------------------------------------------ mouse
    def _forward(self, e, base):
        pos = self._as_base(e.position().toPoint())
        ev = QMouseEvent(e.type(), pos, e.globalPosition(), e.button(), e.buttons(), e.modifiers())
        base(ev)

    def mousePressEvent(self, e):                         # noqa: N802
        self._caret_on = True
        self._forward(e, super().mousePressEvent)

    def mouseDoubleClickEvent(self, e):                   # noqa: N802
        self._forward(e, super().mouseDoubleClickEvent)

    def mouseReleaseEvent(self, e):                       # noqa: N802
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
    def keyPressEvent(self, e):                           # noqa: N802
        self._caret_on = True
        super().keyPressEvent(e)

    def _cursor_moved(self):
        self._caret_on = True
        QTimer.singleShot(0, self.ensureCursorVisible)
        self.viewport().update()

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
        return max(0, int(dy // self.geo.th)) + 1
