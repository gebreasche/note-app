"""The Draw tab acting on the new Editor's pages: ink with pens, pencils and highlighters (mouse or pen), erasers, selecting and moving
strokes, Ink to Shape, Ink Replay and lined / grid paper. Strokes belong to a page and are saved with the DOCX (as a small extra
part, so other programs ignore them) and printed; they are not in the PDF made by Create PDF."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QPainter, QPainterPath, QPen, QPolygonF

from .word_icons import EFFECTS

TOOLS_INK = ("lasso", "eraser_stroke", "eraser_point", "select")
ERASER = {"s": 6.0, "m": 12.0, "l": 24.0}
LINES = {"narrow": 20, "college": 26, "wide": 34, "xlarge": 46, "xwide": 46}
GRIDS = {"small": 19, "medium": 29, "large": 38, "xlarge": 58}


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _seg_dist(p, a, b):
    ax, ay, bx, by = a[0], a[1], b[0], b[1]
    dx, dy = bx - ax, by - ay
    if dx == dy == 0:
        return _dist(p, a)
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / (dx * dx + dy * dy)))
    return _dist(p, (ax + t * dx, ay + t * dy))


def stroke_near(s, pt, r):
    pts = s["pts"]
    if len(pts) == 1:
        return _dist(pts[0], pt) <= r + s["size"]
    return any(_seg_dist(pt, pts[i], pts[i + 1]) <= r + s["size"] * 96 / 72 / 2 for i in range(len(pts) - 1))


def to_shape(pts):
    """A hand-drawn line, rectangle or ellipse -> clean points; None when it looks like none of these."""
    if len(pts) < 6:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    w, h = x1 - x0, y1 - y0
    length = sum(_dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
    if max(w, h) < 12:
        return None
    if _dist(pts[0], pts[-1]) > 0.35 * length:                       # open: a straight line?
        dev = max(_seg_dist(p, pts[0], pts[-1]) for p in pts)
        return [pts[0], pts[-1]] if dev < 0.08 * _dist(pts[0], pts[-1]) else None
    cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, max(w / 2, 1), max(h / 2, 1)
    ell = sum(abs(math.hypot((p[0] - cx) / rx, (p[1] - cy) / ry) - 1) for p in pts) / len(pts)
    rect = sum(min(abs(p[0] - x0), abs(p[0] - x1), abs(p[1] - y0), abs(p[1] - y1)) / max(w, h) for p in pts) / len(pts)
    if min(ell, rect) > 0.16:
        return None
    if ell <= rect:
        return [(cx + rx * math.cos(a * math.pi / 30), cy + ry * math.sin(a * math.pi / 30)) for a in range(61)]
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]


def color_at(s, t):
    fx = s.get("fx")
    if fx and fx in EFFECTS:
        cols = EFFECTS[fx]
        f = (t % 1.0) * (len(cols) - 1)
        i = int(f)
        a, b = QColor(cols[i]), QColor(cols[min(i + 1, len(cols) - 1)])
        k = f - i
        return QColor(int(a.red() + (b.red() - a.red()) * k), int(a.green() + (b.green() - a.green()) * k), int(a.blue() + (b.blue() - a.blue()) * k))
    return QColor(s["color"])


class InkActions:
    def _ink_init(self):
        self.tool, self.pen = "select", None
        self.eraser_r = ERASER["m"]
        self.ink_sel = set()
        self._ink_cur = None          # the stroke being drawn
        self._ink_drag = None         # ("move", last point) | ("lasso", [points]) | ("erase",)
        self.shape_mode = False
        self.replay_n = None
        self._replay_timer = QTimer(self)
        self._replay_timer.timeout.connect(self._replay_step)

    def strokes(self):
        return self.meta.setdefault("page_extra", {}).setdefault("ink", [])

    # ---- commands
    def cmd_tool(self, tool):
        self.tool = tool
        if not tool.startswith("pen") and tool not in ("action",):
            pass
        self.ink_sel.clear()
        self.setCursor(Qt.CrossCursor if self.ink_drawing() or tool in TOOLS_INK[:3] else Qt.IBeamCursor)
        if tool == "action":
            self.notice.emit("The Action Pen's hand gestures are not available yet.")
        self.update()

    def cmd_pen(self, info):
        self.pen = info
        self.tool = info["id"]
        self.setCursor(Qt.CrossCursor)

    def cmd_eraser_size(self, s):
        self.eraser_r = ERASER.get(s, 12.0)

    def cmd_ink_to_shape(self, on=True):
        self.shape_mode = bool(on)

    def cmd_ink_replay(self, _v=None):
        if not self.strokes():
            self.notice.emit("There is no ink to play back.")
            return
        self.replay_n = 0
        self._replay_timer.start(350)

    def _replay_step(self):
        self.replay_n += 1
        if self.replay_n >= len(self.strokes()):
            self._replay_timer.stop()
            self.replay_n = None
        self.update()

    def cmd_page_lines(self, k):
        self._bg("lines", k)

    def cmd_page_grid(self, k):
        self._bg("grid", k)

    def _bg(self, key, k):
        e = self.meta.setdefault("page_extra", {})
        e.pop("lines" if key == "grid" else "grid", None)
        if k:
            e[key] = k
        else:
            e.pop(key, None)
        self.update()

    def cmd_ink_to_math(self, _v=None):
        self.notice.emit("Ink to Math is not available yet.")

    def cmd_drawing_canvas(self, _v=None):
        self.notice.emit("Drawing Canvas is not available yet.")

    def cmd_fill_effects(self, _v=None):
        self.notice.emit("Fill Effects are not available yet.")

    def cmd_ruler(self, _on=None):
        self.notice.emit("The drawing ruler is not available yet.")

    # ---- mouse
    def ink_drawing(self):
        return bool(self.pen) and self.tool == self.pen["id"]

    def _ink_point(self, e):
        """(page number, x, y in the page's own pixels) under the mouse, or None between pages."""
        z = self.zoom
        pt = e.position()
        n = self.npages()
        pg = max((i for i in range(n) if pt.y() >= self.page_top(i) - 1), default=0)
        w, h = self.page_px_at(1.0)
        x, y = (pt.x() - self.page_left()) / z, (pt.y() - self.page_top(pg)) / z
        if not (-4 <= x <= w + 4 and -4 <= y <= h + 4):
            return None
        return pg, x, y

    def ink_press(self, e):
        """-> True when the mouse press belongs to the ink tools."""
        if e.button() != Qt.LeftButton:
            return False
        p = self._ink_point(e)
        if self.ink_drawing():
            if p:
                pen = self.pen
                self._ink_cur = {"page": p[0], "kind": pen["kind"], "color": pen["color"], "size": float(pen["size"]),
                                 "fx": pen.get("effect") or "", "pts": [(round(p[1], 1), round(p[2], 1))]}
                self.strokes().append(self._ink_cur)
                self.update()
            return True
        if self.tool in ("eraser_stroke", "eraser_point"):
            self._ink_drag = ("erase",)
            if p:
                self._erase(p)
            return True
        if self.tool == "lasso":
            self.ink_sel.clear()
            self._ink_drag = ("lasso", [p[1:] if p else (0, 0)], p[0] if p else 0)
            return True
        if self.tool == "select" and p:
            hit = self._hit(p)
            if hit is not None:
                if not (e.modifiers() & Qt.ShiftModifier) and hit not in self.ink_sel:
                    self.ink_sel = set()
                self.ink_sel.add(hit)
                self._ink_drag = ("move", (p[1], p[2]))
                self.update()
                return True
            if self.ink_sel:
                self.ink_sel.clear()
                self.update()
        return False

    def _hit(self, p):
        for i in range(len(self.strokes()) - 1, -1, -1):
            s = self.strokes()[i]
            if s["page"] == p[0] and stroke_near(s, p[1:], 5.0):
                return i
        return None

    def ink_move(self, e):
        p = self._ink_point(e)
        if self._ink_cur is not None and p and p[0] == self._ink_cur["page"]:
            pts = self._ink_cur["pts"]
            q = (round(p[1], 1), round(p[2], 1))
            if _dist(pts[-1], q) >= 1.5:
                pts.append(q)
                self.update()
            return True
        d = self._ink_drag
        if not d or not p:
            return d is not None
        if d[0] == "erase":
            self._erase(p)
        elif d[0] == "lasso":
            d[1].append(p[1:])
            self.update()
        elif d[0] == "move":
            dx, dy = p[1] - d[1][0], p[2] - d[1][1]
            for i in self.ink_sel:
                self.strokes()[i]["pts"] = [(x + dx, y + dy) for x, y in self.strokes()[i]["pts"]]
            self._ink_drag = ("move", (p[1], p[2]))
            self.update()
        return True

    def ink_release(self, e):
        d, cur = self._ink_drag, self._ink_cur
        self._ink_drag = self._ink_cur = None
        if cur is not None:
            if self.shape_mode and cur["kind"] != "highlighter":
                shp = to_shape(cur["pts"])
                if shp:
                    cur["pts"] = [(round(x, 1), round(y, 1)) for x, y in shp]
            self.doc.setModified(True)
            self.update()
            return True
        if d and d[0] == "lasso" and len(d[1]) > 3:
            poly = QPolygonF([QPointF(*q) for q in d[1]])
            self.ink_sel = {i for i, s in enumerate(self.strokes()) if s["page"] == d[2] and
                            all(poly.containsPoint(QPointF(*q), Qt.OddEvenFill) for q in s["pts"][::max(1, len(s["pts"]) // 6)])}
            self.update()
            return True
        if d:
            self.doc.setModified(True)
            self.update()
        return d is not None

    def _erase(self, p):
        s_list = self.strokes()
        if self.tool == "eraser_stroke":
            keep = [s for s in s_list if not (s["page"] == p[0] and stroke_near(s, p[1:], self.eraser_r / 2))]
        else:                                                   # point eraser: cut the stroke where the eraser passes
            keep = []
            for s in s_list:
                if s["page"] != p[0] or not stroke_near(s, p[1:], self.eraser_r / 2):
                    keep.append(s)
                    continue
                piece = []
                dense = []
                for a, b in zip(s["pts"], s["pts"][1:] or s["pts"]):
                    n = max(1, int(_dist(a, b) // 2))
                    dense += [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(n)]
                dense.append(s["pts"][-1])
                for q in dense:
                    if _dist(q, p[1:]) <= self.eraser_r / 2:
                        if len(piece) > 1:
                            keep.append({**s, "pts": piece})
                        piece = []
                    else:
                        piece.append(q)
                if len(piece) > 1:
                    keep.append({**s, "pts": piece})
        if len(keep) != len(s_list):
            s_list[:] = keep
            self.ink_sel.clear()
            self.doc.setModified(True)
            self.update()

    def delete_selected_ink(self):
        if not self.ink_sel:
            return False
        s = self.strokes()
        s[:] = [x for i, x in enumerate(s) if i not in self.ink_sel]
        self.ink_sel.clear()
        self.doc.setModified(True)
        self.update()
        return True

    # ---- drawing (called from draw_text, and the paper from draw_page_art)
    def draw_ink(self, p, i, x, y, z):
        strokes = self.strokes() if hasattr(self, "meta") else []
        if not strokes:
            return
        limit = self.replay_n
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        for k, s in enumerate(strokes):
            if s["page"] != i or (limit is not None and k > limit) or len(s["pts"]) < 1:
                continue
            w = max(1.0, s["size"] * 96 / 72 * z)
            hl = s["kind"] == "highlighter"
            p.setCompositionMode(QPainter.CompositionMode_Multiply if hl else QPainter.CompositionMode_SourceOver)
            pts = [QPointF(x + a * z, y + b * z) for a, b in s["pts"]]
            alpha = 150 if s["kind"] == "pencil" else 255
            if len(pts) == 1:
                c = color_at(s, 0)
                c.setAlpha(alpha)
                p.setPen(Qt.NoPen)
                p.setBrush(c)
                p.drawEllipse(pts[0], w / 2, w / 2)
                continue
            if not s.get("fx"):
                c = QColor(s["color"])
                c.setAlpha(alpha)
                pen = QPen(c, w, Qt.SolidLine, Qt.FlatCap if hl else Qt.RoundCap, Qt.RoundJoin)
                p.setPen(pen)
                path = QPainterPath(pts[0])
                for q in pts[1:]:
                    path.lineTo(q)
                p.setBrush(Qt.NoBrush)
                p.drawPath(path)
            else:
                total = sum(_dist(s["pts"][j], s["pts"][j + 1]) for j in range(len(pts) - 1)) or 1.0
                run = 0.0
                for j in range(len(pts) - 1):
                    run += _dist(s["pts"][j], s["pts"][j + 1])
                    p.setPen(QPen(color_at(s, run / total), w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                    p.drawLine(pts[j], pts[j + 1])
            if k in self.ink_sel:
                p.setCompositionMode(QPainter.CompositionMode_SourceOver)
                xs, ys = [q.x() for q in pts], [q.y() for q in pts]
                p.setPen(QPen(QColor("#2bc4ff"), 1, Qt.DashLine))
                p.setBrush(Qt.NoBrush)
                p.drawRect(QRectF(min(xs) - 4, min(ys) - 4, max(xs) - min(xs) + 8, max(ys) - min(ys) + 8))
        d = self._ink_drag
        if d and d[0] == "lasso" and len(d[1]) > 1 and d[2] == i:
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            p.setPen(QPen(QColor("#2bc4ff"), 1, Qt.DashLine))
            p.drawPolyline(QPolygonF([QPointF(x + a * z, y + b * z) for a, b in d[1]]))
        p.restore()

    def draw_paper(self, p, w, h, x, y, z):
        e = self.meta.get("page_extra", {})
        step = LINES.get(e.get("lines")) or GRIDS.get(e.get("grid"))
        if not step:
            return
        p.save()
        p.setPen(QPen(QColor(110, 150, 180, 110), 1))
        k = 1
        while k * step * z < h - 20 * z:
            yy = y + (16 + k * step) * z
            p.drawLine(QPointF(x + 12 * z, yy), QPointF(x + w - 12 * z, yy))
            k += 1
        if e.get("grid"):
            k = 1
            while k * step * z < w - 10 * z:
                p.drawLine(QPointF(x + k * step * z, y + 16 * z), QPointF(x + k * step * z, y + h - 12 * z))
                k += 1
        p.restore()
