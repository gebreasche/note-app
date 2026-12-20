"""The page view used by "Mark up PDF": shows the pages, lets you draw marks on them with the mouse.

Marks are plain dicts (see pdfmarkup.py) in the page's *shown* point units, so what you draw is what gets saved.
"""
import copy
import math
from bisect import bisect_right
from collections import OrderedDict

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF)
from PySide6.QtWidgets import QAbstractScrollArea, QInputDialog

from . import reader_notes as rn
from .pdfmarkup import TEXT_MARKS

GAP, MARGIN = 12, 14
ZOOM_MIN, ZOOM_MAX, FIT_MAX = 0.25, 5.0, 1.6
TOOLS = ("select", "highlight", "underline", "strike", "note", "text", "pen", "rect", "ellipse", "line", "arrow", "stamp", "image")
RECT_MARKS = TEXT_MARKS + ("redact",)        # marks made of line rectangles
REDACT_TOOLS = ("redact", "redactbox")
SHAPE_TOOLS = ("rect", "ellipse", "text", "stamp", "image")
MIN_DRAG = 4.0       # points; a smaller drag counts as a click


def bbox(m):
    """Bounding box (x0, y0, x1, y1) of a mark, in points."""
    t = m["t"]
    if t in RECT_MARKS:
        r = m["rects"]
        return (min(a[0] for a in r), min(a[1] for a in r), max(a[2] for a in r), max(a[3] for a in r))
    if t in ("line", "arrow"):
        (a, b), (c, d) = m["p1"], m["p2"]
        return (min(a, c), min(b, d), max(a, c), max(b, d))
    if t == "ink":
        pts = [p for s in m["strokes"] for p in s]
        return (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))
    if t == "note":
        x, y = m["pos"]
        return (x, y, x + 18, y + 18)
    return tuple(m["rect"])


def translate(m, dx, dy):
    t = m["t"]
    if t in RECT_MARKS:
        m["rects"] = [[r[0] + dx, r[1] + dy, r[2] + dx, r[3] + dy] for r in m["rects"]]
    elif t in ("line", "arrow"):
        m["p1"] = [m["p1"][0] + dx, m["p1"][1] + dy]
        m["p2"] = [m["p2"][0] + dx, m["p2"][1] + dy]
    elif t == "ink":
        m["strokes"] = [[[p[0] + dx, p[1] + dy] for p in s] for s in m["strokes"]]
    elif t == "note":
        m["pos"] = [m["pos"][0] + dx, m["pos"][1] + dy]
    else:
        r = m["rect"]
        m["rect"] = [r[0] + dx, r[1] + dy, r[2] + dx, r[3] + dy]


class MarkupView(QAbstractScrollArea):
    marks_changed = Signal()
    status = Signal(str)
    page_changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc = None
        self.sizes, self.offsets = [], []
        self.zoom, self.fit_width = 1.0, True
        self.cache = OrderedDict()
        self.images = {}
        self.words = {}
        self.marks = []
        self.tool = "select"
        self.color, self.width, self.fill = "#E53935", 2.0, ""
        self.font_size = 14
        self.stamp_text = "APPROVED"
        self.image_png = None
        self.selected = None          # a mark (dict) chosen with the Select tool
        self._drag = None             # state while the mouse button is down
        self._cur = 0
        self._todo = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._render_next)
        self.viewport().setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.viewport().setAttribute(Qt.WA_OpaquePaintEvent, True)
        self.verticalScrollBar().setSingleStep(60)
        self.setStyleSheet("QAbstractScrollArea { background: #0e1713; border: 1px solid #25382e; border-radius: 6px; }")

    # ------------------------------------------------------------ document
    def set_pdf(self, data, keep_position=False):
        import pymupdf
        pos = self.verticalScrollBar().value() if keep_position else 0
        if self.doc:
            self.doc.close()
        self.doc = pymupdf.open("pdf", data)
        self.cache.clear()
        self.words = {}
        self.sizes = [(p.rect.width, p.rect.height) for p in self.doc]
        if not keep_position:
            self.marks, self.selected = [], None
        self._layout()
        self.verticalScrollBar().setValue(pos)
        self.viewport().update()

    def clear(self):
        """Show no document (the page is closed)."""
        if self.doc:
            self.doc.close()
        self.doc = None
        self.cache.clear()
        self.words, self.sizes, self.offsets = {}, [], []
        self.marks, self.selected = [], None
        self._layout()
        self.verticalScrollBar().setValue(0)
        self.viewport().update()

    def _layout(self):
        vw, vh = self.viewport().width(), self.viewport().height()
        mw = max((w for w, _ in self.sizes), default=1.0)
        if self.fit_width and self.sizes:
            self.zoom = max(ZOOM_MIN, min(FIT_MAX, (vw - 2 * MARGIN) / mw))
        y, self.offsets = MARGIN, []
        for _w, h in self.sizes:
            self.offsets.append(y)
            y += int(round(h * self.zoom)) + GAP
        total = y - GAP + MARGIN if self.sizes else 0
        self.verticalScrollBar().setRange(0, max(0, total - vh))
        self.verticalScrollBar().setPageStep(max(50, int(vh * 0.9)))
        self.horizontalScrollBar().setRange(0, max(0, int(mw * self.zoom) + 2 * MARGIN - vw))

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        self._layout()

    def set_zoom(self, z, fit=False):
        anchor = self.verticalScrollBar().value() / max(1, self.verticalScrollBar().maximum() or 1)
        self.fit_width = fit
        self.zoom = max(ZOOM_MIN, min(ZOOM_MAX, z))
        self.cache.clear()
        self._layout()
        self.verticalScrollBar().setValue(int(anchor * self.verticalScrollBar().maximum()))
        self.viewport().update()

    def zoom_by(self, f):
        self.set_zoom(self.zoom * f)

    def goto_page(self, i):
        if self.offsets:
            self.verticalScrollBar().setValue(max(0, self.offsets[max(0, min(i, len(self.offsets) - 1))] - MARGIN))

    def current_page(self):
        if not self.offsets:
            return 0
        y = self.verticalScrollBar().value() + self.viewport().height() // 3
        return max(0, bisect_right(self.offsets, y) - 1)

    def scrollContentsBy(self, dx, dy):  # noqa: N802
        self.viewport().scroll(dx, dy)
        self.viewport().update()
        c = self.current_page()
        if c != self._cur:
            self._cur = c
            self.page_changed.emit(c)

    # ------------------------------------------------------------ geometry
    def _left(self, i):
        w = self.sizes[i][0] * self.zoom
        return max(MARGIN, (self.viewport().width() - w) / 2) - self.horizontalScrollBar().value()

    def page_rect(self, i):
        w, h = self.sizes[i]
        return QRectF(self._left(i), self.offsets[i] - self.verticalScrollBar().value(), w * self.zoom, h * self.zoom)

    def to_screen(self, i, x, y):
        r = self.page_rect(i)
        return QPointF(r.x() + x * self.zoom, r.y() + y * self.zoom)

    def _at(self, pos, page=None):
        """(page, x, y in points) under a viewport position; the nearest page when `page` is given."""
        if not self.offsets:
            return None
        y = pos.y() + self.verticalScrollBar().value()
        i = page if page is not None else max(0, bisect_right(self.offsets, y) - 1)
        if page is None and y > self.offsets[i] + self.sizes[i][1] * self.zoom + GAP:
            return None
        r = self.page_rect(i)
        x = (pos.x() - r.x()) / self.zoom
        yy = (pos.y() - r.y()) / self.zoom
        if page is None and not (-2 <= x <= self.sizes[i][0] + 2):
            return None
        return i, max(0.0, min(self.sizes[i][0], x)), max(0.0, min(self.sizes[i][1], yy))

    def page_words(self, i):
        """Words of a page in the shown orientation: (x0, y0, x1, y1, text, line key)."""
        if i not in self.words:
            import pymupdf
            pg = self.doc[i]
            out = []
            for w in pg.get_text("words"):
                r = pymupdf.Rect(w[:4]) * pg.rotation_matrix
                out.append((r.x0, r.y0, r.x1, r.y1, w[4], (w[5], w[6])))
            self.words[i] = out
        return self.words[i]

    # ------------------------------------------------------------ drawing
    def _render_next(self):
        while self._todo:
            i, z = self._todo.pop(0)
            if (i, z) in self.cache or abs(z - self.zoom) > 1e-6:
                continue
            self._render(i, z)
            self.viewport().update()
            break
        if self._todo:
            self._timer.start(1)

    def _render(self, i, z):
        import pymupdf
        dpr = self.devicePixelRatioF()
        pix = self.doc[i].get_pixmap(matrix=pymupdf.Matrix(z * dpr, z * dpr), alpha=False)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
        img.setDevicePixelRatio(dpr)
        self.cache[(i, z)] = img
        while len(self.cache) > 24:
            self.cache.popitem(last=False)

    def _image(self, i):
        key = (i, self.zoom)
        img = self.cache.get(key)
        if img is None and (i, self.zoom) not in self._todo:
            self._todo.append((i, self.zoom))
            if not self._timer.isActive():
                self._timer.start(0)
        return img

    def paintEvent(self, e):  # noqa: N802
        p = QPainter(self.viewport())
        p.fillRect(self.viewport().rect(), QColor("#0e1713"))
        if not self.doc:
            return
        p.setRenderHint(QPainter.Antialiasing)
        vh = self.viewport().height()
        for i in range(len(self.sizes)):
            r = self.page_rect(i)
            if r.bottom() < 0 or r.top() > vh:
                continue
            img = self._image(i)
            if img is not None:
                p.drawImage(r, img)
            else:
                p.fillRect(r, Qt.white)
            for m in self.marks:
                if m["page"] == i:
                    self._paint_mark(p, i, m, m is self.selected)
            d = self._drag
            if d and d.get("preview") and d["page"] == i:
                self._paint_mark(p, i, d["preview"], False, preview=True)
        p.end()

    def _col(self, hexcolor, alpha=255):
        c = QColor(hexcolor or "#000000")
        c.setAlpha(alpha)
        return c

    def _paint_mark(self, p, i, m, selected, preview=False):
        z, t = self.zoom, m["t"]
        S = lambda x, y: self.to_screen(i, x, y)  # noqa: E731
        p.save()
        pen_w = max(1.0, float(m.get("width", 2)) * z)
        if t in RECT_MARKS:
            for r in m["rects"]:
                a, b = S(r[0], r[1]), S(r[2], r[3])
                box = QRectF(a, b)
                if t == "redact":
                    p.setPen(QPen(QColor("#e53935"), 1.5))
                    p.setBrush(QColor(0, 0, 0, 245))
                    p.drawRect(box)
                elif t == "highlight":
                    p.setCompositionMode(QPainter.CompositionMode_Multiply)
                    p.fillRect(box, self._col(m["color"], 255))
                    p.setCompositionMode(QPainter.CompositionMode_SourceOver)
                elif t == "underline":
                    p.setPen(QPen(self._col(m["color"]), max(1.2, 1.2 * z)))
                    p.drawLine(QPointF(box.left(), box.bottom() - 1), QPointF(box.right(), box.bottom() - 1))
                else:
                    p.setPen(QPen(self._col(m["color"]), max(1.2, 1.2 * z)))
                    y = box.center().y()
                    p.drawLine(QPointF(box.left(), y), QPointF(box.right(), y))
        elif t in ("rect", "ellipse"):
            box = QRectF(S(m["rect"][0], m["rect"][1]), S(m["rect"][2], m["rect"][3]))
            p.setPen(QPen(self._col(m["color"]), pen_w))
            p.setBrush(QBrush(self._col(m["fill"], 120)) if m.get("fill") else Qt.NoBrush)
            (p.drawRect if t == "rect" else p.drawEllipse)(box)
        elif t in ("line", "arrow"):
            a, b = S(*m["p1"]), S(*m["p2"])
            p.setPen(QPen(self._col(m["color"]), pen_w, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(a, b)
            if t == "arrow":
                ang = math.atan2(b.y() - a.y(), b.x() - a.x())
                n = max(8.0, 4.5 * pen_w)
                pts = [b - QPointF(n * math.cos(ang - 0.45), n * math.sin(ang - 0.45)), b,
                       b - QPointF(n * math.cos(ang + 0.45), n * math.sin(ang + 0.45))]
                p.drawPolyline(QPolygonF(pts))
        elif t == "ink":
            p.setPen(QPen(self._col(m["color"]), pen_w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            for s in m["strokes"]:
                path = QPainterPath(S(*s[0]))
                for q in s[1:]:
                    path.lineTo(S(*q))
                p.drawPath(path)
        elif t in ("text", "stamp"):
            box = QRectF(S(m["rect"][0], m["rect"][1]), S(m["rect"][2], m["rect"][3]))
            f = QFont()
            f.setPixelSize(max(6, int(float(m.get("size", 12)) * z)))
            f.setBold(t == "stamp")
            p.setFont(f)
            if m.get("fill"):
                p.fillRect(box, self._col(m["fill"]))
            if t == "stamp":
                p.setPen(QPen(self._col(m["color"]), max(1.5, 2 * z)))
                p.setBrush(Qt.NoBrush)
                p.drawRect(box)
            p.setPen(self._col(m["color"]))
            p.drawText(box.adjusted(3, 2, -3, -2), (Qt.AlignCenter if t == "stamp" else Qt.AlignLeft | Qt.AlignTop) | Qt.TextWordWrap,
                       m.get("text", ""))
        elif t == "note":
            box = QRectF(S(*m["pos"]), S(m["pos"][0] + 18, m["pos"][1] + 18))
            p.setPen(QPen(QColor("#8a7a00"), 1))
            p.setBrush(self._col(m.get("color", "#FFEB3B")))
            p.drawRect(box)
            p.setPen(QColor("#4a4000"))
            p.drawText(box, Qt.AlignCenter, "✎")
        elif t == "image":
            box = QRectF(S(m["rect"][0], m["rect"][1]), S(m["rect"][2], m["rect"][3]))
            key = hash(m["png"])
            img = self.images.get(key)
            if img is None:
                img = QImage.fromData(m["png"])
                self.images[key] = img
            if not img.isNull():
                sc = min(box.width() / img.width(), box.height() / img.height())
                w, h = img.width() * sc, img.height() * sc
                p.drawImage(QRectF(box.x() + (box.width() - w) / 2, box.y() + (box.height() - h) / 2, w, h), img)
        if selected or preview and t in SHAPE_TOOLS:
            x0, y0, x1, y1 = bbox(m)
            box = QRectF(S(x0, y0), S(x1, y1)).adjusted(-3, -3, 3, 3)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor("#4fc3f7"), 1.2, Qt.DashLine))
            p.drawRect(box)
        p.restore()

    # ------------------------------------------------------------ mouse
    def _hit_mark(self, page, x, y):
        pad = 4 / self.zoom
        for m in reversed(self.marks):
            if m["page"] != page:
                continue
            x0, y0, x1, y1 = bbox(m)
            if x0 - pad <= x <= x1 + pad and y0 - pad <= y <= y1 + pad:
                return m
        return None

    def _rect_type(self):
        return "redact" if self.tool in REDACT_TOOLS else self.tool

    def _new_mark(self, **kw):
        base = {"color": self.color, "width": self.width}
        base.update(kw)
        return base

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() != Qt.LeftButton or not self.doc:
            return super().mousePressEvent(e)
        self.setFocus()
        hit = self._at(e.position().toPoint())
        if not hit:
            self.selected = None
            self.viewport().update()
            return
        i, x, y = hit
        tool = self.tool
        if tool == "select":
            self.selected = self._hit_mark(i, x, y)
            if self.selected:
                self._drag = {"kind": "move", "page": i, "last": (x, y), "moved": False, "before": copy.deepcopy(self.marks)}
            self.viewport().update()
        elif tool in TEXT_MARKS or tool == "redact":
            words = self.page_words(i)
            if words:
                self._drag = {"kind": "words", "page": i, "a": rn.nearest_word(words, x, y), "b": None, "words": words}
            else:                                     # a scanned page: drag a box instead
                self._drag = {"kind": "box", "page": i, "start": (x, y), "preview": None}
        elif tool == "redactbox":
            self._drag = {"kind": "box", "page": i, "start": (x, y), "preview": None}
        elif tool == "note":
            text, ok = QInputDialog.getMultiLineText(self, "Sticky note", "Note:")
            if ok and text.strip():
                self.add_mark(self._new_mark(t="note", page=i, pos=[x, y], text=text.strip(), color="#FFEB3B"))
        elif tool == "pen":
            self._drag = {"kind": "pen", "page": i, "pts": [[x, y]], "preview": self._new_mark(t="ink", page=i, strokes=[[[x, y]]])}
        elif tool in ("line", "arrow") or tool in SHAPE_TOOLS:
            if tool == "image" and not self.image_png:
                self.status.emit("Choose a signature or picture first (✍ Signature…).")
                return
            self._drag = {"kind": "shape", "page": i, "start": (x, y), "preview": None}

    def mouseMoveEvent(self, e):  # noqa: N802
        d = self._drag
        if not d:
            hit = self._at(e.position().toPoint()) if self.doc else None
            self.viewport().setCursor(Qt.ArrowCursor if self.tool == "select" or not hit else
                                      (Qt.IBeamCursor if self.tool in TEXT_MARKS else Qt.CrossCursor))
            return
        hit = self._at(e.position().toPoint(), d["page"])
        if not hit:
            return
        _, x, y = hit
        k = d["kind"]
        if k == "move":
            dx, dy = x - d["last"][0], y - d["last"][1]
            translate(self.selected, dx, dy)
            d["last"], d["moved"] = (x, y), True
        elif k == "words":
            b = rn.nearest_word(d["words"], x, y)
            if b != d["b"]:
                d["b"] = b
                if d["a"] is not None and b is not None:
                    _t, rects, _b, _a = rn.make_selection(d["words"], d["a"], b)
                    d["preview"] = self._new_mark(t=self._rect_type(), page=d["page"], rects=rects, color=self.color)
        elif k == "box":
            x0, y0 = d["start"]
            d["preview"] = self._new_mark(t=self._rect_type(), page=d["page"],
                                          rects=[[min(x0, x), min(y0, y), max(x0, x), max(y0, y)]], color=self.color)
        elif k == "pen":
            d["pts"].append([x, y])
            d["preview"]["strokes"] = [d["pts"]]
        elif k == "shape":
            d["preview"] = self._shape(d["page"], d["start"], (x, y))
        self.viewport().update()

    def _shape(self, page, a, b):
        t = self.tool
        x0, y0, x1, y1 = min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])
        if t in ("line", "arrow"):
            return self._new_mark(t=t, page=page, p1=list(a), p2=list(b))
        if t in ("rect", "ellipse"):
            return self._new_mark(t=t, page=page, rect=[x0, y0, x1, y1], fill=self.fill)
        if t == "text":
            return self._new_mark(t="text", page=page, rect=[x0, y0, x1, y1], text="", size=self.font_size, fill="")
        if t == "stamp":
            return self._new_mark(t="stamp", page=page, rect=[x0, y0, x1, y1], text=self.stamp_text,
                                  size=max(8, min(40, (y1 - y0) * 0.55)))
        return {"t": "image", "page": page, "rect": [x0, y0, x1, y1], "png": self.image_png}

    def mouseReleaseEvent(self, e):  # noqa: N802
        d, self._drag = self._drag, None
        if not d or e.button() != Qt.LeftButton:
            return
        k, t = d["kind"], self.tool
        if k == "move":
            if d["moved"]:
                self.marks_changed.emit()
        elif k in ("words", "box"):
            pv = d.get("preview")
            if pv:
                self.add_mark(pv)
            elif k == "words" and d["a"] is not None and d["b"] is None:   # a plain click selects the word
                _t, rects, _b, _a = rn.make_selection(d["words"], d["a"], d["a"])
                self.add_mark(self._new_mark(t=self._rect_type(), page=d["page"], rects=rects, color=self.color))
        elif k == "pen":
            if len(d["pts"]) > 1:
                self.add_mark(self._new_mark(t="ink", page=d["page"], strokes=[d["pts"]]))
        elif k == "shape":
            pv = d.get("preview")
            small = (not pv) or (max(bbox(pv)[2] - bbox(pv)[0], bbox(pv)[3] - bbox(pv)[1]) < MIN_DRAG)
            if t in ("line", "arrow", "rect", "ellipse") and small:
                self.viewport().update()
                return
            if small:                                   # a click places a default-sized box
                x, y = d["start"]
                w, h = {"text": (180, 50), "stamp": (170, 46), "image": (150, 60)}[t]
                if t == "image":
                    img = QImage.fromData(self.image_png)
                    if not img.isNull():
                        h = w * img.height() / img.width()
                pv = self._shape(d["page"], (x, y), (x + w, y + h))
            if t == "text":
                text, ok = QInputDialog.getMultiLineText(self, "Text", "Type your text:")
                if not ok or not text.strip():
                    self.viewport().update()
                    return
                pv["text"] = text
            self.add_mark(pv)
        self.viewport().update()

    def mouseDoubleClickEvent(self, e):  # noqa: N802
        hit = self._at(e.position().toPoint()) if self.doc else None
        if self.tool == "select" and hit:
            m = self._hit_mark(hit[0], hit[1], hit[2])
            key = "text" if m and m["t"] in ("text", "stamp", "note") else None
            if key:
                text, ok = QInputDialog.getMultiLineText(self, "Edit text", "Text:", m["text"])
                if ok and text.strip():
                    m["text"] = text.strip()
                    self.marks_changed.emit()
                    self.viewport().update()
                return
        super().mouseDoubleClickEvent(e)

    def wheelEvent(self, e):  # noqa: N802
        if e.modifiers() & Qt.ControlModifier:
            self.zoom_by(1.12 if e.angleDelta().y() > 0 else 1 / 1.12)
            e.accept()
        else:
            super().wheelEvent(e)

    def keyPressEvent(self, e):  # noqa: N802
        if e.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self.selected in self.marks:
            self.delete_selected()
        else:
            super().keyPressEvent(e)

    # ------------------------------------------------------------ marks
    def add_mark(self, m):
        m = dict(m)
        m.pop("preview", None)
        self.marks.append(m)
        self.selected = None
        self.marks_changed.emit()
        self.viewport().update()

    def delete_selected(self):
        if self.selected in self.marks:
            self.marks.remove(self.selected)
            self.selected = None
            self.marks_changed.emit()
            self.viewport().update()

    def set_marks(self, marks):
        self.marks = marks
        self.selected = None
        self.viewport().update()
