"""Small vector icons for the Editor's ribbon, drawn in code (no image files), in the app's light-on-green colours."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

INK = "#e8f5ee"
GREEN = "#22d37e"
YELLOW = "#ffe14d"
ORANGE = "#ff9d3d"
RED = "#ff5a52"
BLUE = "#6cb6ff"


def _pen(p, color=INK, w=1.5):
    pen = QPen(QColor(color), w)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)


def _text(p, rect, txt, size=9, bold=False, color=INK, italic=False):
    f = QFont("Segoe UI")
    f.setPixelSize(size)
    f.setBold(bold)
    f.setItalic(italic)
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(rect, Qt.AlignCenter, txt)


def _lines(p, x0, x1, ys, color=INK, w=1.5):
    _pen(p, color, w)
    for y in ys:
        p.drawLine(QPointF(x0, y), QPointF(x1, y))


def _paste(p):
    _pen(p)
    p.drawRoundedRect(QRectF(5, 5, 14, 17), 2, 2)
    p.setBrush(QColor(INK))
    p.drawRoundedRect(QRectF(8.5, 2.5, 7, 5), 1.5, 1.5)
    p.setBrush(Qt.NoBrush)
    _lines(p, 8, 16, (12, 15.5, 19), INK, 1.2)


def _cut(p):
    _pen(p)
    p.drawEllipse(QRectF(4, 14, 6, 6))
    p.drawEllipse(QRectF(14, 14, 6, 6))
    p.drawLine(QPointF(7, 14), QPointF(15, 3))
    p.drawLine(QPointF(17, 14), QPointF(9, 3))


def _copy(p):
    _pen(p)
    p.drawRoundedRect(QRectF(8, 3, 11, 14), 1.5, 1.5)
    p.drawRoundedRect(QRectF(4, 7, 11, 14), 1.5, 1.5)


def _painter(p):
    _pen(p)
    p.drawRoundedRect(QRectF(4, 3, 14, 6), 1.5, 1.5)
    p.drawLine(QPointF(11, 9), QPointF(11, 13))
    p.drawRect(QRectF(9, 13, 4, 8))
    p.drawLine(QPointF(18, 6), QPointF(20, 6))


def _bullets(p):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(BLUE))
    for y in (6, 12, 18):
        p.drawEllipse(QRectF(3, y - 1.8, 3.6, 3.6))
    _lines(p, 9, 21, (6, 12, 18))


def _numbering(p):
    for i, y in enumerate((6, 12, 18)):
        _text(p, QRectF(1, y - 4.5, 7, 9), str(i + 1), 8, True, BLUE)
    _lines(p, 9, 21, (6, 12, 18))


def _multilevel(p):
    _text(p, QRectF(1, 1.5, 6, 9), "1", 8, True, BLUE)
    _text(p, QRectF(5, 8, 6, 9), "a", 8, True, BLUE)
    _text(p, QRectF(9, 14.5, 6, 9), "i", 8, True, BLUE)
    _lines(p, 9, 21, (5.5,))
    _lines(p, 13, 21, (12,))
    _lines(p, 17, 21, (18.5,))


def _indent(p, out):
    _lines(p, 9, 21, (4.5, 10, 14.5, 20))
    _pen(p, BLUE, 1.6)
    if out:                                   # decrease: arrow pointing left
        p.drawLine(QPointF(2, 12), QPointF(8, 12))
        p.drawLine(QPointF(4.5, 9.5), QPointF(2, 12))
        p.drawLine(QPointF(4.5, 14.5), QPointF(2, 12))
    else:
        p.drawLine(QPointF(2, 12), QPointF(8, 12))
        p.drawLine(QPointF(5.5, 9.5), QPointF(8, 12))
        p.drawLine(QPointF(5.5, 14.5), QPointF(8, 12))


def _sort(p):
    _text(p, QRectF(1, 1, 10, 11), "A", 10, True)
    _text(p, QRectF(1, 11, 10, 11), "Z", 10, True)
    _pen(p, BLUE, 1.7)
    p.drawLine(QPointF(16, 3), QPointF(16, 20))
    p.drawLine(QPointF(13, 17), QPointF(16, 20.5))
    p.drawLine(QPointF(19, 17), QPointF(16, 20.5))


def _pilcrow(p):
    _text(p, QRectF(0, 0, 24, 24), "¶", 19, True)


def _align(p, kind):
    ys = (5, 9.5, 14, 18.5)
    full = (3, 21)
    spans = {"left": [(3, 21), (3, 15), (3, 21), (3, 12)], "center": [(3, 21), (6, 18), (3, 21), (7, 17)],
             "right": [(3, 21), (9, 21), (3, 21), (12, 21)], "justify": [(3, 21)] * 4}[kind]
    _pen(p, INK, 1.7)
    for y, (a, b) in zip(ys, spans):
        p.drawLine(QPointF(a, y), QPointF(b, y))
    del full


def _spacing(p):
    _lines(p, 11, 21, (6, 12, 18))
    _pen(p, BLUE, 1.6)
    p.drawLine(QPointF(5, 4), QPointF(5, 20))
    p.drawLine(QPointF(2.5, 7), QPointF(5, 4))
    p.drawLine(QPointF(7.5, 7), QPointF(5, 4))
    p.drawLine(QPointF(2.5, 17), QPointF(5, 20))
    p.drawLine(QPointF(7.5, 17), QPointF(5, 20))


def _bar(p, color):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawRect(QRectF(3, 20, 18, 3.2))


def _shading(p, color=None):
    _pen(p)
    path = QPainterPath()
    path.moveTo(11, 3)
    path.lineTo(18.5, 10.5)
    path.lineTo(11, 17.5)
    path.lineTo(3.5, 10.5)
    path.closeSubpath()
    p.drawPath(path)
    p.drawLine(QPointF(6, 8), QPointF(16, 8))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(INK))
    p.drawEllipse(QRectF(18.5, 12, 3, 4))
    _bar(p, color or YELLOW)


def _borders(p):
    _pen(p, INK, 1.6)
    p.drawRect(QRectF(4, 4, 16, 16))
    pen = QPen(QColor(INK), 1.2, Qt.DotLine)
    p.setPen(pen)
    p.drawLine(QPointF(12, 4), QPointF(12, 20))
    p.drawLine(QPointF(4, 12), QPointF(20, 12))


def _find(p):
    _pen(p, INK, 1.8)
    p.drawEllipse(QRectF(3, 3, 11, 11))
    p.drawLine(QPointF(12.5, 12.5), QPointF(20, 20))


def _replace(p):
    _text(p, QRectF(0, 1, 12, 9), "ab", 8, True)
    _text(p, QRectF(12, 13, 12, 9), "ac", 8, True, GREEN)
    _pen(p, BLUE, 1.4)
    p.drawLine(QPointF(8, 14), QPointF(15, 14))
    p.drawLine(QPointF(12.5, 11.5), QPointF(15, 14))
    p.drawLine(QPointF(12.5, 16.5), QPointF(15, 14))


def _select(p):
    _pen(p, INK, 1.4)
    p.setBrush(QColor(INK))
    p.drawPolygon(QPolygonF([QPointF(6, 3), QPointF(6, 18), QPointF(10, 14), QPointF(13, 21), QPointF(15.5, 20), QPointF(12.5, 13), QPointF(18, 13)]))


def _eraser(p):
    _text(p, QRectF(1, 1, 14, 18), "A", 15, True)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#ff9ac1"))
    p.save()
    p.translate(15, 15)
    p.rotate(-35)
    p.drawRoundedRect(QRectF(-5, -3.5, 10, 7), 1.5, 1.5)
    p.restore()


def _effects(p):
    f = QFont("Segoe UI")
    f.setPixelSize(20)
    f.setBold(True)
    path = QPainterPath()
    path.addText(5, 18, f, "A")
    _pen(p, BLUE, 1.5)
    p.drawPath(path)


def _highlight(p, color=None):
    _pen(p, INK, 1.5)
    p.drawLine(QPointF(14, 3), QPointF(19, 8))
    p.drawLine(QPointF(8.5, 8.5), QPointF(14, 3))
    p.drawLine(QPointF(8.5, 8.5), QPointF(6, 15))
    p.drawLine(QPointF(19, 8), QPointF(13, 14))
    p.drawLine(QPointF(6, 15), QPointF(13, 14))
    _bar(p, color or YELLOW)


def _fontcolor(p, color=None):
    _text(p, QRectF(2, 0, 20, 19), "A", 17, True)
    _bar(p, color or RED)


def _mic(p):
    _pen(p, INK, 1.7)
    p.drawRoundedRect(QRectF(8, 2, 8, 12), 4, 4)
    p.drawArc(QRectF(5, 7, 14, 11), 180 * 16, 180 * 16)
    p.drawLine(QPointF(12, 18), QPointF(12, 22))
    p.drawLine(QPointF(8, 22), QPointF(16, 22))


def _shield(p):
    _pen(p, INK, 1.6)
    path = QPainterPath()
    path.moveTo(12, 2.5)
    path.lineTo(20, 5.5)
    path.lineTo(20, 12)
    path.cubicTo(20, 17, 16, 20, 12, 22)
    path.cubicTo(8, 20, 4, 17, 4, 12)
    path.lineTo(4, 5.5)
    path.closeSubpath()
    p.drawPath(path)
    _pen(p, GREEN, 1.8)
    p.drawLine(QPointF(8.5, 12), QPointF(11, 14.5))
    p.drawLine(QPointF(11, 14.5), QPointF(16, 9))


def _editor(p):
    _lines(p, 3, 14, (6, 11, 16))
    _pen(p, GREEN, 1.8)
    p.drawLine(QPointF(10, 20), QPointF(20, 8))
    p.drawLine(QPointF(17, 5), QPointF(22, 10))
    p.drawLine(QPointF(10, 20), QPointF(8, 22))


def _quick(p, kind):
    _pen(p, INK, 1.6)
    if kind == "save":
        p.drawRoundedRect(QRectF(4, 4, 16, 16), 2, 2)
        p.drawRect(QRectF(8, 4, 8, 6))
        p.drawRect(QRectF(7, 13, 10, 7))


# ---- Insert tab
def _page(p, x=5, y=3, w=14, h=18, fold=True):
    _pen(p)
    p.drawRoundedRect(QRectF(x, y, w, h), 1.5, 1.5)


def _cover(p):
    _page(p)
    p.setBrush(QColor(GREEN))
    p.setPen(Qt.NoPen)
    p.drawRect(QRectF(5, 3, 14, 6))
    _lines(p, 8, 16, (13, 16.5), INK, 1.2)


def _blankpage(p):
    _page(p)
    _pen(p, GREEN, 1.6)
    p.drawLine(QPointF(12, 9), QPointF(12, 15))
    p.drawLine(QPointF(9, 12), QPointF(15, 12))


def _pagebreak(p):
    _pen(p)
    p.drawRoundedRect(QRectF(6, 2, 12, 7), 1.5, 1.5)
    p.drawRoundedRect(QRectF(6, 15, 12, 7), 1.5, 1.5)
    pen = QPen(QColor(GREEN), 1.6, Qt.DashLine)
    p.setPen(pen)
    p.drawLine(QPointF(3, 12), QPointF(21, 12))


def _table(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 4, 18, 16), 1.5, 1.5)
    p.setBrush(QColor(GREEN))
    p.drawRect(QRectF(3, 4, 18, 4))
    p.setBrush(Qt.NoBrush)
    _pen(p, INK, 1.2)
    p.drawLine(QPointF(3, 12), QPointF(21, 12))
    p.drawLine(QPointF(3, 16), QPointF(21, 16))
    p.drawLine(QPointF(9, 4), QPointF(9, 20))
    p.drawLine(QPointF(15, 4), QPointF(15, 20))


def _drawtable(p):
    _table(p)
    _pen(p, YELLOW, 1.8)
    p.drawLine(QPointF(14, 22), QPointF(22, 14))


def _converttable(p):
    _lines(p, 3, 11, (6, 10, 14, 18), INK, 1.4)
    _pen(p, GREEN, 1.6)
    p.drawLine(QPointF(12, 12), QPointF(15, 12))
    p.drawLine(QPointF(13.5, 10), QPointF(15, 12))
    p.drawLine(QPointF(13.5, 14), QPointF(15, 12))
    _pen(p)
    p.drawRect(QRectF(16, 6, 6, 12))
    p.drawLine(QPointF(16, 12), QPointF(22, 12))


def _excel(p):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#1d9b5a"))
    p.drawRoundedRect(QRectF(3, 3, 18, 18), 2, 2)
    _text(p, QRectF(3, 3, 18, 18), "X", 13, True, "#ffffff")


def _pictures(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 4, 18, 16), 2, 2)
    p.setBrush(QColor(YELLOW))
    p.setPen(Qt.NoPen)
    p.drawEllipse(QRectF(6, 7, 3.5, 3.5))
    p.setBrush(QColor(GREEN))
    path = QPainterPath()
    path.moveTo(4, 19)
    path.lineTo(10, 12)
    path.lineTo(14, 16)
    path.lineTo(16.5, 13.5)
    path.lineTo(20, 19)
    path.closeSubpath()
    p.drawPath(path)


def _shapes(p):
    _pen(p, BLUE, 1.6)
    p.drawEllipse(QRectF(11, 3, 10, 10))
    _pen(p, GREEN, 1.6)
    p.drawRect(QRectF(3, 11, 9, 9))
    _pen(p, YELLOW, 1.6)
    p.drawPolygon(QPolygonF([QPointF(15, 21), QPointF(21, 21), QPointF(18, 15)]))


def _icons(p):
    _pen(p, YELLOW, 1.5)
    path = QPainterPath()
    cx, cy = 12, 12
    import math
    for i in range(10):
        r = 9 if i % 2 == 0 else 4
        a = -math.pi / 2 + i * math.pi / 5
        pt = QPointF(cx + r * math.cos(a), cy + r * math.sin(a))
        path.moveTo(pt) if i == 0 else path.lineTo(pt)
    path.closeSubpath()
    p.drawPath(path)


def _models3d(p):
    _pen(p, BLUE, 1.5)
    p.drawPolygon(QPolygonF([QPointF(12, 3), QPointF(20, 7.5), QPointF(20, 16.5), QPointF(12, 21), QPointF(4, 16.5),
                             QPointF(4, 7.5)]))
    p.drawLine(QPointF(4, 7.5), QPointF(12, 12))
    p.drawLine(QPointF(20, 7.5), QPointF(12, 12))
    p.drawLine(QPointF(12, 12), QPointF(12, 21))


def _smartart(p):
    _pen(p, GREEN, 1.4)
    p.drawRoundedRect(QRectF(8, 2.5, 8, 6), 1.5, 1.5)
    p.drawRoundedRect(QRectF(2.5, 15.5, 8, 6), 1.5, 1.5)
    p.drawRoundedRect(QRectF(13.5, 15.5, 8, 6), 1.5, 1.5)
    _pen(p, INK, 1.2)
    p.drawLine(QPointF(12, 8.5), QPointF(12, 12))
    p.drawLine(QPointF(6.5, 12), QPointF(17.5, 12))
    p.drawLine(QPointF(6.5, 12), QPointF(6.5, 15.5))
    p.drawLine(QPointF(17.5, 12), QPointF(17.5, 15.5))


def _chart(p):
    p.setPen(Qt.NoPen)
    for x, h, c in ((4, 8, BLUE), (9.5, 14, GREEN), (15, 10, YELLOW)):
        p.setBrush(QColor(c))
        p.drawRect(QRectF(x, 21 - h, 4.5, h))
    _pen(p, INK, 1.3)
    p.drawLine(QPointF(3, 3), QPointF(3, 21))
    p.drawLine(QPointF(3, 21), QPointF(21, 21))


def _screenshot(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 5, 18, 14), 2, 2)
    _pen(p, GREEN, 1.6)
    p.drawLine(QPointF(8, 9), QPointF(8, 8))
    p.drawLine(QPointF(8, 8), QPointF(9.5, 8))
    p.drawLine(QPointF(16, 15), QPointF(16, 16))
    p.drawLine(QPointF(16, 16), QPointF(14.5, 16))


def _video(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 5, 18, 14), 2.5, 2.5)
    p.setBrush(QColor(RED))
    p.setPen(Qt.NoPen)
    p.drawPolygon(QPolygonF([QPointF(10, 9), QPointF(10, 15), QPointF(15.5, 12)]))


def _link(p):
    _pen(p, BLUE, 1.9)
    p.drawRoundedRect(QRectF(3, 9, 11, 6), 3, 3)
    p.drawRoundedRect(QRectF(10, 9, 11, 6), 3, 3)


def _bookmark(p):
    _pen(p)
    p.drawPolygon(QPolygonF([QPointF(6, 3), QPointF(18, 3), QPointF(18, 21), QPointF(12, 16), QPointF(6, 21)]))
    _pen(p, GREEN, 1.4)
    p.drawLine(QPointF(9, 8), QPointF(15, 8))


def _crossref(p):
    _lines(p, 3, 13, (6, 10), INK, 1.4)
    _pen(p, GREEN, 1.6)
    p.drawLine(QPointF(14, 16), QPointF(20, 16))
    p.drawLine(QPointF(17.5, 13.5), QPointF(20, 16))
    p.drawLine(QPointF(17.5, 18.5), QPointF(20, 16))
    _lines(p, 4, 12, (16, 20), INK, 1.4)


def _comment(p):
    _pen(p)
    path = QPainterPath()
    path.addRoundedRect(QRectF(3, 4, 18, 13), 2.5, 2.5)
    p.drawPath(path)
    p.drawLine(QPointF(8, 17), QPointF(8, 21))
    p.drawLine(QPointF(8, 21), QPointF(12, 17))
    _pen(p, GREEN, 1.8)
    p.drawLine(QPointF(12, 7.5), QPointF(12, 13.5))
    p.drawLine(QPointF(9, 10.5), QPointF(15, 10.5))


def _hf(p, where):
    _page(p)
    p.setBrush(QColor(GREEN))
    p.setPen(Qt.NoPen)
    if where == "header":
        p.drawRect(QRectF(5, 3, 14, 5))
    elif where == "footer":
        p.drawRect(QRectF(5, 16, 14, 5))
    else:
        _text(p, QRectF(5, 12, 14, 9), "#", 11, True, GREEN)
        _lines(p, 8, 16, (8,), INK, 1.2)


def _textbox(p):
    _pen(p)
    p.drawRect(QRectF(3, 4, 18, 16))
    _text(p, QRectF(3, 4, 18, 16), "A", 12, True, INK)


def _quickparts(p):
    _pen(p)
    p.drawRoundedRect(QRectF(4, 3, 16, 18), 2, 2)
    _pen(p, YELLOW, 1.5)
    p.drawRect(QRectF(8, 8, 8, 8))
    _lines(p, 8, 16, (19,), INK, 1.2)


def _wordart(p):
    _text(p, QRectF(2, 2, 20, 20), "A", 20, True, BLUE)
    _pen(p, GREEN, 1.2)
    p.drawLine(QPointF(5, 20), QPointF(19, 20))


def _dropcap(p):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(GREEN))
    p.drawRoundedRect(QRectF(3, 4, 9, 11), 1.5, 1.5)
    _text(p, QRectF(3, 4, 9, 11), "A", 11, True, "#04130b")
    _lines(p, 14, 21, (6, 10, 14), INK, 1.3)
    _lines(p, 3, 21, (19,), INK, 1.3)


def _signature(p):
    _pen(p, GREEN, 1.6)
    path = QPainterPath()
    path.moveTo(4, 15)
    path.cubicTo(7, 4, 9, 4, 9, 11)
    path.cubicTo(9, 16, 12, 9, 14, 12)
    path.lineTo(19, 12)
    p.drawPath(path)
    _lines(p, 3, 21, (19,), INK, 1.4)
    _pen(p, INK, 1.4)
    p.drawLine(QPointF(4, 6), QPointF(6.5, 8.5))
    p.drawLine(QPointF(6.5, 6), QPointF(4, 8.5))


def _datetime(p):
    _pen(p)
    p.drawEllipse(QRectF(3, 3, 18, 18))
    _pen(p, GREEN, 1.6)
    p.drawLine(QPointF(12, 7), QPointF(12, 12))
    p.drawLine(QPointF(12, 12), QPointF(16, 14))


def _object(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 6, 18, 14), 2, 2)
    _pen(p, YELLOW, 1.5)
    p.drawRect(QRectF(8, 10, 8, 6))
    p.drawLine(QPointF(12, 2), QPointF(12, 6))


def _equation(p):
    _text(p, QRectF(2, 1, 20, 22), "\u03c0", 20, True, BLUE)


def _symbol(p):
    _text(p, QRectF(2, 1, 20, 22), "\u03a9", 18, True, GREEN)


# ---- Draw tab
def _select_tool(p):
    _pen(p, INK, 1.4)
    p.setBrush(QColor(INK))
    p.drawPolygon(QPolygonF([QPointF(6, 3), QPointF(6, 19), QPointF(10, 15), QPointF(13, 21), QPointF(15.5, 20), QPointF(12.5, 14),
                             QPointF(18, 14)]))


def _lasso(p):
    pen = QPen(QColor(INK), 1.4, Qt.DashLine)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QRectF(3, 3, 17, 14))
    _pen(p, INK, 1.4)
    p.drawLine(QPointF(8, 16), QPointF(6, 21))
    p.drawLine(QPointF(6, 21), QPointF(9, 21))


def _eraser_tool(p):
    p.save()
    p.translate(12, 12)
    p.rotate(-40)
    p.translate(-12, -12)
    p.setPen(QPen(QColor(INK), 1.2))
    p.setBrush(QColor("#f4a6c0"))
    p.drawRoundedRect(QRectF(4, 8, 8, 8), 1.5, 1.5)
    p.setBrush(QColor("#e8f5ee"))
    p.drawRoundedRect(QRectF(12, 8, 8, 8), 1.5, 1.5)
    p.restore()
    _lines(p, 3, 21, (21,), INK, 1.2)


def _ruler(p):
    p.save()
    p.translate(12, 12)
    p.rotate(-45)
    p.translate(-12, -12)
    _pen(p, INK, 1.3)
    p.drawRoundedRect(QRectF(1, 8, 22, 8), 1.5, 1.5)
    for i in range(5):
        x = 4 + i * 4
        p.drawLine(QPointF(x, 8), QPointF(x, 11 if i % 2 else 13))
    p.restore()


def _bgformat(p):
    _page(p, 4, 3, 16, 18)
    _lines(p, 7, 17, (8, 12, 16), BLUE, 1.2)
    _pen(p, INK, 1.2)
    p.drawLine(QPointF(9, 3), QPointF(9, 21))


def _inkshape(p):
    _pen(p, INK, 1.3)
    p.setPen(QPen(QColor(INK), 1.3, Qt.DashLine))
    p.drawEllipse(QRectF(3, 4, 9, 9))
    _pen(p, GREEN, 1.8)
    p.drawRect(QRectF(11, 11, 9, 9))
    _pen(p, GREEN, 1.6)
    p.drawLine(QPointF(8, 18), QPointF(11, 18))


def _inkmath(p):
    _text(p, QRectF(1, 2, 14, 16), "\u03c0", 15, True, BLUE)
    _text(p, QRectF(10, 8, 14, 16), "\u2211", 15, True, GREEN)


def _canvas(p):
    _pen(p, INK, 1.3)
    p.setPen(QPen(QColor(INK), 1.3, Qt.DashLine))
    p.drawRect(QRectF(3, 4, 18, 16))
    _pen(p, GREEN, 1.8)
    path = QPainterPath()
    path.moveTo(6, 15)
    path.cubicTo(8, 6, 11, 6, 12, 12)
    path.cubicTo(13, 17, 16, 9, 18, 11)
    p.drawPath(path)


def _replay(p):
    _pen(p, INK, 1.5)
    p.drawArc(QRectF(3, 3, 18, 18), 40 * 16, 290 * 16)
    p.drawLine(QPointF(3, 4), QPointF(5, 8))
    p.drawLine(QPointF(3, 4), QPointF(8, 4))
    p.setBrush(QColor(GREEN))
    p.setPen(Qt.NoPen)
    p.drawPolygon(QPolygonF([QPointF(10, 8), QPointF(10, 16), QPointF(16, 12)]))


def _addpen(p):
    _pen(p, GREEN, 2.2)
    p.drawLine(QPointF(12, 5), QPointF(12, 19))
    p.drawLine(QPointF(5, 12), QPointF(19, 12))


def _actionpen(p):
    _pen(p, INK, 1.2)
    p.setBrush(QColor(BLUE))
    p.drawPolygon(QPolygonF([QPointF(8, 2), QPointF(16, 2), QPointF(16, 13), QPointF(12, 20), QPointF(8, 13)]))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(YELLOW))
    for cx, cy, r in ((19, 17, 2.4), (15, 21, 1.4), (21, 21, 1.1)):
        p.drawEllipse(QPointF(cx, cy), r, r)


EFFECTS = {"Rainbow": ["#ff4d4d", "#ffd93d", "#3ddc84", "#3d9bff", "#a84dff"],
           "Galaxy": ["#2b1b6b", "#7a3fbf", "#e06fb0", "#3d6fe0"],
           "Lava": ["#5a0a0a", "#d62d0a", "#ff9a1a", "#ffe14d"],
           "Ocean": ["#0a2f6b", "#1a7fd1", "#4fd6e0", "#c8f3ff"],
           "Bronze": ["#6b3f1a", "#c98a4b", "#f0c391", "#8a5226"],
           "Silver": ["#6e7478", "#d5dadd", "#ffffff", "#9aa1a5"],
           "Gold": ["#8a6a0a", "#f0c419", "#fff3a8", "#b8860b"],
           "Rose Gold": ["#8a4a4a", "#e8a39a", "#ffe0d6", "#b76e6e"]}


def effect_css(name):
    st = EFFECTS[name]
    stops = ", ".join(f"stop:{i / (len(st) - 1):.2f} {c}" for i, c in enumerate(st))
    return f"qlineargradient(x1:0, y1:0, x2:1, y2:1, {stops})"


def _inkfill(color, effect):
    from PySide6.QtGui import QLinearGradient
    if effect in EFFECTS:
        g = QLinearGradient(0, 0, 24, 24)
        st = EFFECTS[effect]
        for i, c in enumerate(st):
            g.setColorAt(i / (len(st) - 1), QColor(c))
        return g
    return QColor(color)


def _draw_pen(p, kind, color, effect):
    fill = _inkfill(color, effect)
    p.setPen(QPen(QColor(INK), 1.0))
    if kind == "highlighter":
        p.setBrush(QColor("#3a4a42"))
        p.drawRoundedRect(QRectF(6, 2, 12, 6), 1.5, 1.5)
        p.setBrush(QColor(INK))
        p.drawPolygon(QPolygonF([QPointF(6, 8), QPointF(18, 8), QPointF(18, 13), QPointF(14, 19), QPointF(10, 19), QPointF(6, 13)]))
        p.setPen(Qt.NoPen)
        p.setBrush(fill)
        p.drawPolygon(QPolygonF([QPointF(10, 15), QPointF(14, 15), QPointF(14, 19), QPointF(10, 19)]))
    else:
        body = "#9aa5a0" if kind == "pencil" else None
        p.setBrush(QColor(body) if body else fill)
        p.drawPolygon(QPolygonF([QPointF(9, 2), QPointF(15, 2), QPointF(15, 14), QPointF(12, 20), QPointF(9, 14)]))
        p.setBrush(QColor("#e6c28a") if kind == "pencil" else QColor(INK))
        p.drawPolygon(QPolygonF([QPointF(9, 14), QPointF(15, 14), QPointF(12, 20)]))
        p.setPen(Qt.NoPen)
        p.setBrush(fill)
        p.drawPolygon(QPolygonF([QPointF(11, 18), QPointF(13, 18), QPointF(12, 20)]))
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    p.drawRoundedRect(QRectF(5, 21, 14, 2.4), 1.2, 1.2)


def pen_icon(kind, color="#000000", effect=None, size=32):
    """The icon of a pen / pencil / highlighter slot: the tool drawn in its ink colour (or effect)."""
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size * 2 / 24.0, size * 2 / 24.0)
    _draw_pen(p, kind, color, effect)
    p.end()
    pm.setDevicePixelRatio(2.0)
    return QIcon(pm)


# ---- Design tab
def _themes(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 3, 18, 18), 2, 2)
    _text(p, QRectF(3, 3, 18, 12), "Aa", 10, True, INK)
    p.setPen(Qt.NoPen)
    for i, c in enumerate((BLUE, GREEN, YELLOW, RED)):
        p.setBrush(QColor(c))
        p.drawRect(QRectF(5 + i * 3.6, 16, 3.2, 3.2))


def _colors(p):
    p.setPen(Qt.NoPen)
    for (x, y), c in zip(((3, 3), (12.5, 3), (3, 12.5), (12.5, 12.5)), ("#2f6f8f", "#d9e2dc", BLUE, GREEN)):
        p.setBrush(QColor(c))
        p.drawRoundedRect(QRectF(x, y, 8.5, 8.5), 1.5, 1.5)


def _fonts(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 3, 18, 18), 2, 2)
    _text(p, QRectF(3, 3, 18, 18), "A", 15, True, INK)


def _pspacing(p):
    _lines(p, 10, 21, (5, 9, 15, 19), INK, 1.5)
    _pen(p, GREEN, 1.6)
    p.drawLine(QPointF(5, 5), QPointF(5, 19))
    p.drawLine(QPointF(3, 7), QPointF(5, 5))
    p.drawLine(QPointF(7, 7), QPointF(5, 5))
    p.drawLine(QPointF(3, 17), QPointF(5, 19))
    p.drawLine(QPointF(7, 17), QPointF(5, 19))


def _effects_design(p):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#06140d"))
    p.drawEllipse(QRectF(6, 6, 15, 15))
    p.setBrush(QColor(BLUE))
    p.drawEllipse(QRectF(3, 3, 15, 15))


def _setdefault(p):
    _pen(p, GREEN, 1.8)
    p.drawEllipse(QRectF(3, 3, 18, 18))
    p.drawLine(QPointF(8, 12.5), QPointF(11, 15.5))
    p.drawLine(QPointF(11, 15.5), QPointF(16.5, 9))


def _watermark(p):
    _page(p)
    _text(p, QRectF(4, 5, 16, 14), "A", 16, True, RED)


def _pagecolor(p):
    _page(p)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(BLUE))
    p.drawPolygon(QPolygonF([QPointF(9, 11), QPointF(14, 6), QPointF(19, 11), QPointF(14, 16)]))
    p.setBrush(QColor(YELLOW))
    p.drawEllipse(QRectF(15, 17, 4, 4))


def _pageborders(p):
    _page(p)
    _pen(p, "#ff9d3d", 2)
    p.drawRect(QRectF(7, 6, 10, 12))


# ---- Layout tab
def _margins(p):
    _pen(p)
    p.drawRect(QRectF(4, 3, 16, 18))
    p.setPen(QPen(QColor(GREEN), 1.2, Qt.DashLine))
    p.drawRect(QRectF(7, 6, 10, 12))


def _orientation(p):
    _pen(p)
    p.drawRect(QRectF(3, 7, 11, 14))
    p.drawRect(QRectF(11, 3, 11, 9))
    _pen(p, GREEN, 1.5)
    p.drawArc(QRectF(5, 2, 8, 8), 90 * 16, -100 * 16)


def _sizeicon(p):
    _page(p, 5, 3, 14, 18)
    _pen(p, GREEN, 1.4)
    p.drawLine(QPointF(2, 5), QPointF(2, 19))
    p.drawLine(QPointF(22, 5), QPointF(22, 19))


def _columns(p):
    _pen(p)
    p.drawRect(QRectF(3, 3, 18, 18))
    p.drawLine(QPointF(12, 3), QPointF(12, 21))
    _lines(p, 5, 10, (8, 12, 16), BLUE, 1.2)
    _lines(p, 14, 19, (8, 12, 16), BLUE, 1.2)


def _breaks(p):
    _page(p, 6, 2, 12, 7)
    _page(p, 6, 15, 12, 7)
    p.setPen(QPen(QColor(GREEN), 1.6, Qt.DashLine))
    p.drawLine(QPointF(3, 12), QPointF(21, 12))


def _linenumbers(p):
    _text(p, QRectF(2, 2, 6, 20), "1\n2\n3", 6, False, GREEN)
    _lines(p, 10, 21, (6, 12, 18), INK, 1.5)


def _hyphen(p):
    _text(p, QRectF(1, 5, 22, 14), "a-bc", 12, True, INK)


def _position(p):
    _page(p)
    p.setBrush(QColor(BLUE))
    p.setPen(Qt.NoPen)
    p.drawRect(QRectF(11, 12, 6, 6))
    _lines(p, 7, 13, (7, 10), INK, 1.2)


def _wrap(p):
    _page(p)
    p.setBrush(QColor(GREEN))
    p.setPen(Qt.NoPen)
    p.drawRect(QRectF(9, 8, 6, 7))
    _lines(p, 7, 8, (6, 11, 17), INK, 1.2)
    _lines(p, 16, 17, (6, 11, 17), INK, 1.2)


def _stack(p, front):
    p.setPen(QPen(QColor(INK), 1.2))
    back, top = (BLUE, YELLOW) if front else (YELLOW, BLUE)
    p.setBrush(QColor(back))
    p.drawRect(QRectF(3, 3, 12, 12))
    p.setBrush(QColor(top))
    p.drawRect(QRectF(9, 9, 12, 12))


def _selpane(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 3, 18, 18), 2, 2)
    p.drawLine(QPointF(13, 3), QPointF(13, 21))
    _lines(p, 15, 19, (8, 12, 16), GREEN, 1.4)
    p.setBrush(QColor(BLUE))
    p.setPen(Qt.NoPen)
    p.drawRect(QRectF(5.5, 6, 5, 5))


def _align_objs(p):
    _lines(p, 4, 20, (4, 20), INK, 1.4)
    _pen(p, GREEN, 1.4)
    p.drawRect(QRectF(6, 7, 5, 4))
    p.drawRect(QRectF(13, 12, 5, 5))


def _group(p):
    p.setPen(QPen(QColor(INK), 1.2, Qt.DashLine))
    p.setBrush(Qt.NoBrush)
    p.drawRect(QRectF(2.5, 2.5, 19, 19))
    p.setPen(QPen(QColor(INK), 1.2))
    p.setBrush(QColor(BLUE))
    p.drawRect(QRectF(5, 5, 8, 8))
    p.setBrush(QColor(GREEN))
    p.drawEllipse(QRectF(11, 11, 8, 8))


def _rotate(p):
    _pen(p, INK, 1.5)
    p.drawArc(QRectF(4, 4, 16, 16), 30 * 16, 280 * 16)
    p.setBrush(QColor(GREEN))
    p.setPen(Qt.NoPen)
    p.drawPolygon(QPolygonF([QPointF(17, 2), QPointF(21, 8), QPointF(14, 8)]))


# ---- References tab
def _toc(p):
    _page(p)
    _lines(p, 8, 16, (7, 11, 15, 19), INK, 1.2)
    _lines(p, 8, 11, (7,), GREEN, 1.8)


def _addtext(p):
    _lines(p, 4, 14, (6, 11, 16), INK, 1.5)
    _pen(p, GREEN, 2)
    p.drawLine(QPointF(17, 12), QPointF(17, 20))
    p.drawLine(QPointF(13, 16), QPointF(21, 16))


def _refresh(p):
    _page(p, 4, 3, 13, 17)
    _pen(p, GREEN, 1.7)
    p.drawArc(QRectF(11, 11, 10, 10), 40 * 16, 270 * 16)
    p.setBrush(QColor(GREEN))
    p.setPen(Qt.NoPen)
    p.drawPolygon(QPolygonF([QPointF(20, 9), QPointF(22.5, 14), QPointF(17, 13.5)]))


def _footnote(p):
    _text(p, QRectF(1, 3, 14, 18), "ab", 13, True, INK)
    _text(p, QRectF(13, 1, 10, 10), "1", 9, True, RED)


def _endnote(p):
    _page(p)
    _lines(p, 8, 16, (7, 10), INK, 1.2)
    _lines(p, 8, 16, (18,), GREEN, 1.6)
    _text(p, QRectF(7, 11, 10, 6), "1", 6, True, RED)


def _nextnote(p):
    _text(p, QRectF(1, 3, 14, 18), "ab", 12, True, INK)
    _pen(p, GREEN, 1.8)
    p.drawLine(QPointF(15, 15), QPointF(21, 15))
    p.drawLine(QPointF(18.5, 12), QPointF(21, 15))
    p.drawLine(QPointF(18.5, 18), QPointF(21, 15))


def _shownotes(p):
    _page(p)
    _lines(p, 8, 16, (7, 10), INK, 1.2)
    _pen(p, YELLOW, 1.6)
    p.drawEllipse(QRectF(8, 13, 8, 6))
    p.drawEllipse(QRectF(11, 14.5, 2, 2))


def _searchtool(p):
    _pen(p, BLUE, 1.8)
    p.drawEllipse(QRectF(4, 4, 11, 11))
    p.drawLine(QPointF(13, 13), QPointF(20, 20))


def _researcher(p):
    _page(p)
    _pen(p, GREEN, 1.6)
    p.drawEllipse(QRectF(8, 8, 6, 6))
    p.drawLine(QPointF(13, 13), QPointF(17, 17))


def _citation(p):
    _page(p, 4, 3, 13, 17)
    _lines(p, 7, 14, (8, 12), INK, 1.2)
    _pen(p, GREEN, 2)
    p.drawLine(QPointF(13, 17), QPointF(16, 20))
    p.drawLine(QPointF(16, 20), QPointF(21, 12))


def _sources(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 6, 5, 15), 1, 1)
    p.drawRoundedRect(QRectF(9, 4, 5, 17), 1, 1)
    p.save()
    p.translate(17, 13)
    p.rotate(-15)
    p.drawRoundedRect(QRectF(-2.5, -8, 5, 16), 1, 1)
    p.restore()


def _bibliography(p):
    _page(p)
    _lines(p, 8, 16, (8, 12, 16), BLUE, 1.2)
    _text(p, QRectF(5, 2, 14, 7), "\u201c\u201d", 9, True, YELLOW)


def _caption(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 3, 18, 12), 2, 2)
    _pen(p, GREEN, 1.4)
    p.drawLine(QPointF(5, 12), QPointF(10, 7))
    p.drawLine(QPointF(10, 7), QPointF(14, 11))
    _lines(p, 6, 18, (19,), INK, 1.5)


def _figures(p):
    _lines(p, 3, 21, (5, 10, 15, 20), INK, 1.3)
    p.setBrush(QColor(GREEN))
    p.setPen(Qt.NoPen)
    p.drawRect(QRectF(3, 8, 5, 4))


def _markentry(p):
    _page(p)
    _lines(p, 8, 16, (8, 16), INK, 1.2)
    p.setBrush(QColor(YELLOW))
    p.setPen(Qt.NoPen)
    p.drawRect(QRectF(7, 10, 10, 4))


def _index(p):
    _page(p)
    _text(p, QRectF(5, 3, 14, 10), "A", 9, True, GREEN)
    _lines(p, 8, 16, (14, 17), INK, 1.2)


def _toa(p):
    _pen(p)
    p.drawLine(QPointF(12, 3), QPointF(12, 20))
    p.drawLine(QPointF(5, 7), QPointF(19, 7))
    p.drawLine(QPointF(7, 20), QPointF(17, 20))
    _pen(p, YELLOW, 1.5)
    p.drawLine(QPointF(5, 7), QPointF(3, 13))
    p.drawLine(QPointF(5, 7), QPointF(7, 13))
    p.drawLine(QPointF(19, 7), QPointF(17, 13))
    p.drawLine(QPointF(19, 7), QPointF(21, 13))
    p.drawArc(QRectF(3, 11, 4, 4), 180 * 16, 180 * 16)
    p.drawArc(QRectF(17, 11, 4, 4), 180 * 16, 180 * 16)


# ---- Mailings tab
def _envelope(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 6, 18, 13), 1.5, 1.5)
    p.drawLine(QPointF(3, 7), QPointF(12, 14))
    p.drawLine(QPointF(21, 7), QPointF(12, 14))


def _labels(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 4, 18, 16), 1.5, 1.5)
    for y in (7, 12.5):
        p.drawRect(QRectF(5, y, 6, 4))
        p.drawRect(QRectF(13, y, 6, 4))
    p.drawRect(QRectF(5, 18, 14, 0.1))


def _startmerge(p):
    _page(p, 4, 3, 13, 17)
    _lines(p, 7, 14, (8, 12), INK, 1.2)
    _pen(p, BLUE, 1.6)
    p.drawRoundedRect(QRectF(12, 13, 9, 7), 1, 1)
    p.drawLine(QPointF(12, 14), QPointF(16.5, 17.5))
    p.drawLine(QPointF(21, 14), QPointF(16.5, 17.5))


def _recipients(p):
    _pen(p)
    p.drawEllipse(QRectF(8, 3, 8, 8))
    p.drawArc(QRectF(4, 12, 16, 14), 0, 180 * 16)
    _pen(p, GREEN, 1.6)
    p.drawLine(QPointF(19, 5), QPointF(19, 11))
    p.drawLine(QPointF(16, 8), QPointF(22, 8))


def _editlist(p):
    _pen(p)
    p.drawRect(QRectF(3, 4, 18, 16))
    for y in (9, 14):
        p.drawLine(QPointF(3, y), QPointF(21, y))
    p.drawLine(QPointF(9, 4), QPointF(9, 20))
    _pen(p, YELLOW, 1.8)
    p.drawLine(QPointF(13, 19), QPointF(21, 11))


def _mergefields(p):
    _page(p)
    p.setBrush(QColor("#9aa5a0"))
    p.setPen(Qt.NoPen)
    p.drawRect(QRectF(7, 8, 10, 4))
    _lines(p, 8, 16, (16,), INK, 1.2)
    _text(p, QRectF(7, 8, 10, 4), "\u00ab\u00bb", 5, True, "#04130b")


def _addressblock(p):
    _page(p)
    _lines(p, 8, 16, (7, 11, 15), INK, 1.4)
    _lines(p, 8, 12, (7,), GREEN, 1.8)


def _greeting(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 4, 18, 14), 2, 2)
    _text(p, QRectF(3, 4, 18, 14), "Dear", 7, True, INK)
    p.drawLine(QPointF(8, 18), QPointF(8, 22))
    p.drawLine(QPointF(8, 22), QPointF(12, 18))


def _insertfield(p):
    _page(p)
    p.setBrush(QColor("#9aa5a0"))
    p.setPen(Qt.NoPen)
    p.drawRect(QRectF(7, 6, 10, 4))
    _pen(p, GREEN, 2)
    p.drawLine(QPointF(15, 14), QPointF(15, 20))
    p.drawLine(QPointF(12, 17), QPointF(18, 17))


def _rules(p):
    _pen(p, YELLOW, 1.6)
    p.drawPolygon(QPolygonF([QPointF(12, 3), QPointF(20, 12), QPointF(12, 21), QPointF(4, 12)]))
    _text(p, QRectF(4, 6, 16, 12), "?", 9, True, INK)


def _matchfields(p):
    _pen(p)
    p.drawRect(QRectF(3, 5, 7, 4))
    p.drawRect(QRectF(3, 15, 7, 4))
    p.drawRect(QRectF(14, 5, 7, 4))
    p.drawRect(QRectF(14, 15, 7, 4))
    _pen(p, GREEN, 1.4)
    p.drawLine(QPointF(10, 7), QPointF(14, 7))
    p.drawLine(QPointF(10, 17), QPointF(14, 17))


def _previewresults(p):
    _page(p)
    _text(p, QRectF(5, 5, 14, 8), "\u00ab\u00bb", 7, True, "#9aa5a0")
    _pen(p, GREEN, 1.6)
    p.drawEllipse(QRectF(8, 13, 8, 6))
    p.drawEllipse(QRectF(11, 14.5, 2, 2))


def _findrecipient(p):
    _pen(p)
    p.drawEllipse(QRectF(3, 3, 8, 8))
    p.drawArc(QRectF(1, 11, 12, 12), 0, 180 * 16)
    _pen(p, BLUE, 1.8)
    p.drawEllipse(QRectF(12, 11, 7, 7))
    p.drawLine(QPointF(18, 17), QPointF(22, 21))


def _checkerrors(p):
    _page(p)
    _lines(p, 8, 16, (8, 12), INK, 1.2)
    _pen(p, RED, 2)
    p.drawLine(QPointF(13, 15), QPointF(19, 21))
    p.drawLine(QPointF(19, 15), QPointF(13, 21))


def _finishmerge(p):
    _page(p, 3, 3, 12, 16)
    _lines(p, 6, 12, (8, 12), INK, 1.2)
    p.setBrush(QColor(GREEN))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(11, 12, 11, 9), 1.5, 1.5)
    _pen(p, "#04130b", 1.6)
    p.drawLine(QPointF(13.5, 16.5), QPointF(15.5, 18.5))
    p.drawLine(QPointF(15.5, 18.5), QPointF(19.5, 14.5))


# ---- Review tab
def _thesaurus(p):
    _pen(p)
    p.drawRoundedRect(QRectF(4, 3, 14, 18), 1.5, 1.5)
    _text(p, QRectF(4, 4, 14, 10), "ab", 8, True, INK)
    _pen(p, GREEN, 1.5)
    p.drawLine(QPointF(8, 16), QPointF(15, 16))
    p.drawLine(QPointF(13, 14), QPointF(15, 16))
    p.drawLine(QPointF(13, 18), QPointF(15, 16))


def _wordcount(p):
    _page(p)
    _text(p, QRectF(5, 4, 14, 8), "123", 6, True, GREEN)
    _text(p, QRectF(5, 12, 14, 8), "ABC", 6, True, INK)


def _readaloud(p):
    _text(p, QRectF(2, 4, 14, 16), "A", 16, True, INK)
    _pen(p, GREEN, 1.6)
    p.drawArc(QRectF(11, 7, 7, 10), -60 * 16, 120 * 16)
    p.drawArc(QRectF(14, 4, 7, 16), -60 * 16, 120 * 16)


def _accessibility(p):
    _pen(p, BLUE, 1.6)
    p.drawEllipse(QRectF(3, 3, 18, 18))
    p.setBrush(QColor(BLUE))
    p.drawEllipse(QRectF(10.5, 5.5, 3, 3))
    p.drawLine(QPointF(7, 10), QPointF(17, 10))
    p.drawLine(QPointF(12, 10), QPointF(12, 15))
    p.drawLine(QPointF(12, 15), QPointF(9.5, 19))
    p.drawLine(QPointF(12, 15), QPointF(14.5, 19))


def _translate(p):
    _text(p, QRectF(1, 3, 12, 14), "\u6587", 11, True, INK)
    _text(p, QRectF(11, 9, 12, 14), "A", 12, True, GREEN)


def _language(p):
    _text(p, QRectF(1, 2, 14, 14), "A", 14, True, INK)
    _pen(p, GREEN, 1.6)
    p.drawLine(QPointF(14, 18), QPointF(21, 18))
    p.drawLine(QPointF(14, 21), QPointF(21, 21))


def _delcomment(p):
    _comment(p)
    _pen(p, RED, 2)
    p.drawLine(QPointF(14, 14), QPointF(21, 21))
    p.drawLine(QPointF(21, 14), QPointF(14, 21))


def _arrow(p, left):
    _pen(p, INK, 2)
    if left:
        p.drawLine(QPointF(17, 12), QPointF(7, 12))
        p.drawLine(QPointF(11, 7), QPointF(6, 12))
        p.drawLine(QPointF(11, 17), QPointF(6, 12))
    else:
        p.drawLine(QPointF(7, 12), QPointF(17, 12))
        p.drawLine(QPointF(13, 7), QPointF(18, 12))
        p.drawLine(QPointF(13, 17), QPointF(18, 12))


def _showcomments(p):
    _comment(p)
    _lines(p, 6, 18, (9,), INK, 1.2)


def _track(p):
    _page(p, 4, 3, 13, 17)
    _lines(p, 7, 14, (8, 12), INK, 1.2)
    _pen(p, YELLOW, 1.8)
    p.drawLine(QPointF(13, 20), QPointF(21, 12))


def _markup(p):
    _page(p)
    _lines(p, 8, 16, (8, 12), INK, 1.2)
    p.setBrush(QColor(RED))
    p.setPen(Qt.NoPen)
    p.drawRect(QRectF(8, 15, 8, 2.5))


def _reviewpane(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 3, 18, 18), 2, 2)
    p.drawLine(QPointF(3, 9), QPointF(21, 9))
    _lines(p, 6, 18, (13, 17), GREEN, 1.3)


def _accept(p):
    _pen(p, GREEN, 2.2)
    p.drawLine(QPointF(5, 13), QPointF(10, 18))
    p.drawLine(QPointF(10, 18), QPointF(19, 6))


def _reject(p):
    _pen(p, RED, 2.2)
    p.drawLine(QPointF(6, 6), QPointF(18, 18))
    p.drawLine(QPointF(18, 6), QPointF(6, 18))


def _compare(p):
    _page(p, 2, 4, 11, 16)
    _page(p, 11, 4, 11, 16)
    _lines(p, 4, 10, (9, 13), INK, 1.1)
    _lines(p, 13, 19, (9, 13), GREEN, 1.1)


def _blockauthors(p):
    _pen(p)
    p.drawEllipse(QRectF(8, 3, 8, 8))
    p.drawArc(QRectF(4, 12, 16, 14), 0, 180 * 16)
    _pen(p, RED, 1.8)
    p.drawEllipse(QRectF(11, 11, 10, 10))
    p.drawLine(QPointF(13, 19), QPointF(19, 13))


def _restrict(p):
    _page(p, 4, 3, 13, 17)
    _lines(p, 7, 14, (8, 12), INK, 1.2)
    p.setBrush(QColor(YELLOW))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(12, 13, 9, 8), 1.5, 1.5)
    _pen(p, YELLOW, 1.5)
    p.setBrush(Qt.NoBrush)
    p.drawArc(QRectF(13.5, 8.5, 6, 8), 0, 180 * 16)


def _hideink(p):
    _pen(p, GREEN, 1.8)
    path = QPainterPath()
    path.moveTo(4, 15)
    path.cubicTo(7, 4, 9, 4, 10, 11)
    path.cubicTo(11, 16, 14, 9, 16, 12)
    p.drawPath(path)
    _pen(p, RED, 1.6)
    p.drawLine(QPointF(4, 21), QPointF(21, 4))


# ---- View tab
def _readmode(p):
    _pen(p)
    p.drawRoundedRect(QRectF(2, 5, 9.5, 14), 1.5, 1.5)
    p.drawRoundedRect(QRectF(12.5, 5, 9.5, 14), 1.5, 1.5)
    _lines(p, 4, 9.5, (9, 12, 15), INK, 1.1)
    _lines(p, 14.5, 20, (9, 12, 15), INK, 1.1)


def _printlayout(p):
    _page(p, 4, 3, 16, 18)
    _pen(p, GREEN, 1.2)
    p.setPen(QPen(QColor(GREEN), 1.1, Qt.DashLine))
    p.drawRect(QRectF(7, 6, 10, 12))
    _lines(p, 9, 15, (9, 12), INK, 1.1)


def _weblayout(p):
    _pen(p)
    p.drawEllipse(QRectF(3, 3, 18, 18))
    p.drawEllipse(QRectF(8, 3, 8, 18))
    p.drawLine(QPointF(3, 12), QPointF(21, 12))
    _pen(p, BLUE, 1.0)
    p.drawLine(QPointF(5, 7.5), QPointF(19, 7.5))
    p.drawLine(QPointF(5, 16.5), QPointF(19, 16.5))


def _outlineview(p):
    _lines(p, 3, 21, (5,), INK, 1.8)
    _lines(p, 7, 21, (10, 15), INK, 1.5)
    _lines(p, 11, 21, (20,), INK, 1.3)
    _pen(p, GREEN, 1.6)
    p.drawLine(QPointF(3, 10), QPointF(5, 10))
    p.drawLine(QPointF(3, 15), QPointF(5, 15))


def _draft(p):
    _lines(p, 3, 21, (5, 9, 13, 17, 21), INK, 1.4)
    _lines(p, 3, 14, (21,), INK, 1.4)


def _focus(p):
    _pen(p, GREEN, 1.8)
    for (x, y, dx, dy) in ((3, 3, 1, 1), (21, 3, -1, 1), (3, 21, 1, -1), (21, 21, -1, -1)):
        p.drawLine(QPointF(x, y), QPointF(x + 5 * dx, y))
        p.drawLine(QPointF(x, y), QPointF(x, y + 5 * dy))
    _pen(p, INK, 1.4)
    p.drawRect(QRectF(8, 8, 8, 8))


def _immersive(p):
    _page(p, 3, 4, 13, 16)
    _lines(p, 6, 13, (9, 13), INK, 1.1)
    _pen(p, GREEN, 1.6)
    p.drawArc(QRectF(14, 8, 6, 8), -60 * 16, 120 * 16)
    p.drawArc(QRectF(16, 5, 6, 14), -60 * 16, 120 * 16)


def _vertical(p):
    _pen(p, INK, 1.6)
    p.drawRect(QRectF(7, 2, 10, 8))
    p.drawRect(QRectF(7, 14, 10, 8))
    _pen(p, GREEN, 1.8)
    p.drawLine(QPointF(21, 6), QPointF(21, 18))
    p.drawLine(QPointF(19, 8), QPointF(21, 6))
    p.drawLine(QPointF(23, 8), QPointF(21, 6))
    p.drawLine(QPointF(19, 16), QPointF(21, 18))
    p.drawLine(QPointF(23, 16), QPointF(21, 18))


def _sidetoside(p):
    _pen(p, INK, 1.6)
    p.drawRect(QRectF(2, 6, 8, 12))
    p.drawRect(QRectF(14, 6, 8, 12))
    _pen(p, GREEN, 1.8)
    p.drawLine(QPointF(8, 3), QPointF(16, 3))
    p.drawLine(QPointF(14, 1), QPointF(16, 3))
    p.drawLine(QPointF(14, 5), QPointF(16, 3))


def _gridlines(p):
    _pen(p, INK, 1.2)
    p.drawRect(QRectF(3, 3, 18, 18))
    for v in (9, 15):
        p.drawLine(QPointF(v, 3), QPointF(v, 21))
        p.drawLine(QPointF(3, v), QPointF(21, v))


def _navpane(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 3, 18, 18), 2, 2)
    p.drawLine(QPointF(10, 3), QPointF(10, 21))
    _lines(p, 5, 8, (7, 11, 15), GREEN, 1.4)
    _lines(p, 12, 19, (7, 11, 15), INK, 1.2)


def _zoom(p):
    _pen(p, BLUE, 1.9)
    p.drawEllipse(QRectF(3, 3, 13, 13))
    p.drawLine(QPointF(14, 14), QPointF(21, 21))
    _pen(p, INK, 1.4)
    p.drawLine(QPointF(7, 9.5), QPointF(12, 9.5))
    p.drawLine(QPointF(9.5, 7), QPointF(9.5, 12))


def _zoom100(p):
    _page(p, 3, 3, 18, 18)
    _text(p, QRectF(3, 3, 18, 18), "100%", 6, True, GREEN)


def _onepage(p):
    _page(p, 6, 2, 12, 20)
    _pen(p, GREEN, 1.3)
    p.drawLine(QPointF(3, 6), QPointF(3, 18))
    p.drawLine(QPointF(21, 6), QPointF(21, 18))


def _multipages(p):
    _page(p, 2, 5, 9, 14)
    _page(p, 13, 5, 9, 14)


def _pagewidth(p):
    _page(p, 5, 3, 14, 18)
    _pen(p, GREEN, 1.6)
    p.drawLine(QPointF(2, 12), QPointF(22, 12))
    p.drawLine(QPointF(5, 9), QPointF(2, 12))
    p.drawLine(QPointF(5, 15), QPointF(2, 12))
    p.drawLine(QPointF(19, 9), QPointF(22, 12))
    p.drawLine(QPointF(19, 15), QPointF(22, 12))


def _newwindow(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 6, 15, 13), 1.5, 1.5)
    p.drawLine(QPointF(3, 10), QPointF(18, 10))
    _pen(p, GREEN, 1.8)
    p.drawLine(QPointF(19, 3), QPointF(19, 9))
    p.drawLine(QPointF(16, 6), QPointF(22, 6))


def _arrangeall(p):
    _pen(p)
    for x, y in ((3, 3), (13, 3), (3, 13), (13, 13)):
        p.drawRect(QRectF(x, y, 8, 8))


def _split(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 3, 18, 18), 1.5, 1.5)
    _pen(p, GREEN, 1.8)
    p.drawLine(QPointF(3, 12), QPointF(21, 12))


def _sidebyside(p):
    _pen(p)
    p.drawRect(QRectF(2, 5, 9, 14))
    p.drawRect(QRectF(13, 5, 9, 14))
    _lines(p, 4, 9, (9, 12), INK, 1.1)
    _lines(p, 15, 20, (9, 12), INK, 1.1)


def _syncscroll(p):
    _sidebyside(p)
    _pen(p, GREEN, 1.6)
    p.drawLine(QPointF(12, 3), QPointF(12, 21))


def _resetwin(p):
    _sidebyside(p)
    _pen(p, YELLOW, 1.6)
    p.drawArc(QRectF(8, 8, 8, 8), 30 * 16, 280 * 16)


def _switchwin(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 3, 12, 10), 1.5, 1.5)
    p.drawRoundedRect(QRectF(9, 11, 12, 10), 1.5, 1.5)
    _pen(p, GREEN, 1.6)
    p.drawLine(QPointF(9, 7), QPointF(12, 7))


def _macros(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 4, 18, 16), 2, 2)
    p.setBrush(QColor(RED))
    p.setPen(Qt.NoPen)
    p.drawEllipse(QRectF(8, 8, 8, 8))


def _properties(p):
    _page(p)
    _lines(p, 8, 16, (8, 12, 16), INK, 1.2)
    _pen(p, BLUE, 1.6)
    p.drawEllipse(QRectF(14, 14, 7, 7))
    p.drawLine(QPointF(17.5, 17), QPointF(17.5, 19))


# ---- Developer tab
def _vb(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 3, 18, 18), 2, 2)
    _text(p, QRectF(3, 3, 18, 18), "VB", 8, True, YELLOW)


def _recordmacro(p):
    p.setBrush(QColor(RED))
    p.setPen(Qt.NoPen)
    p.drawEllipse(QRectF(5, 5, 14, 14))


def _pausemacro(p):
    p.setBrush(QColor("#9aa5a0"))
    p.setPen(Qt.NoPen)
    p.drawRect(QRectF(6, 5, 4, 14))
    p.drawRect(QRectF(14, 5, 4, 14))


def _macrosecurity(p):
    p.setBrush(QColor(YELLOW))
    p.setPen(Qt.NoPen)
    p.drawPolygon(QPolygonF([QPointF(12, 3), QPointF(22, 20), QPointF(2, 20)]))
    _text(p, QRectF(2, 8, 20, 12), "!", 10, True, "#04130b")


def _addins(p):
    p.setBrush(QColor(BLUE))
    p.setPen(Qt.NoPen)
    p.drawPolygon(QPolygonF([QPointF(12, 3), QPointF(20, 7.5), QPointF(20, 16.5), QPointF(12, 21), QPointF(4, 16.5),
                             QPointF(4, 7.5)]))


def _gear(p, color):
    import math
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(QRectF(6, 6, 12, 12))
    for i in range(8):
        a = i * math.pi / 4
        p.drawEllipse(QPointF(12 + 8 * math.cos(a), 12 + 8 * math.sin(a)), 2, 2)
    p.setBrush(QColor("#0d2419"))
    p.drawEllipse(QRectF(9.5, 9.5, 5, 5))


def _ctl(p, kind):
    _pen(p, INK, 1.4)
    if kind == "rich":
        _text(p, QRectF(2, 3, 20, 18), "Aa", 11, True, INK)
    elif kind == "plain":
        _text(p, QRectF(2, 3, 20, 18), "Aa", 10, False, INK)
    elif kind == "picture":
        _pictures(p)
    elif kind == "blocks":
        p.drawRect(QRectF(4, 4, 7, 7))
        p.drawRect(QRectF(13, 4, 7, 7))
        p.drawRect(QRectF(4, 13, 7, 7))
        p.drawRect(QRectF(13, 13, 7, 7))
    elif kind == "check":
        p.drawRect(QRectF(4, 4, 16, 16))
        _pen(p, GREEN, 2)
        p.drawLine(QPointF(7, 12), QPointF(11, 16))
        p.drawLine(QPointF(11, 16), QPointF(18, 7))
    elif kind in ("combo", "dropdown"):
        p.drawRect(QRectF(3, 7, 18, 10))
        p.setBrush(QColor(GREEN))
        p.setPen(Qt.NoPen)
        p.drawPolygon(QPolygonF([QPointF(14, 10), QPointF(19, 10), QPointF(16.5, 14)]))
        if kind == "combo":
            _lines(p, 5, 12, (12,), INK, 1.2)
    elif kind == "date":
        p.drawRect(QRectF(3, 5, 18, 16))
        p.drawLine(QPointF(3, 10), QPointF(21, 10))
        _pen(p, GREEN, 1.6)
        p.drawLine(QPointF(8, 3), QPointF(8, 7))
        p.drawLine(QPointF(16, 3), QPointF(16, 7))
    elif kind == "repeat":
        p.drawRect(QRectF(4, 4, 16, 6))
        p.drawRect(QRectF(4, 13, 16, 6))
        _pen(p, GREEN, 1.6)
        p.drawArc(QRectF(8, 7, 8, 10), 40 * 16, 260 * 16)


def _legacy(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 4, 18, 16), 2, 2)
    _lines(p, 6, 18, (9, 13), INK, 1.2)
    p.setBrush(QColor(YELLOW))
    p.setPen(Qt.NoPen)
    p.drawRect(QRectF(6, 15, 6, 3))


def _designmode(p):
    _pen(p)
    p.drawRect(QRectF(3, 4, 14, 14))
    _pen(p, YELLOW, 1.7)
    p.drawLine(QPointF(9, 20), QPointF(21, 8))
    _pen(p, GREEN, 1.4)
    p.drawLine(QPointF(3, 21), QPointF(9, 21))


def _xmlmap(p):
    _text(p, QRectF(1, 2, 22, 10), "</>", 8, True, GREEN)
    _pen(p)
    p.drawRect(QRectF(4, 12, 7, 8))
    p.drawRect(QRectF(13, 12, 7, 8))
    p.drawLine(QPointF(11, 16), QPointF(13, 16))


def _template(p):
    _page(p, 4, 3, 16, 18)
    p.setBrush(QColor(BLUE))
    p.setPen(Qt.NoPen)
    p.drawRect(QRectF(4, 3, 16, 5))
    _lines(p, 7, 17, (12, 16), INK, 1.2)


# ---- Help tab
def _help(p):
    _pen(p, BLUE, 1.8)
    p.drawEllipse(QRectF(3, 3, 18, 18))
    _text(p, QRectF(3, 3, 18, 18), "?", 14, True, BLUE)


def _support(p):
    _pen(p, INK, 1.8)
    p.drawArc(QRectF(4, 3, 16, 16), 0, 180 * 16)
    p.setBrush(QColor(GREEN))
    p.drawRoundedRect(QRectF(2.5, 10, 4, 7), 1.5, 1.5)
    p.drawRoundedRect(QRectF(17.5, 10, 4, 7), 1.5, 1.5)
    _pen(p, INK, 1.5)
    p.drawArc(QRectF(10, 14, 10, 8), 270 * 16, 90 * 16)


def _feedback(p):
    _comment(p)
    p.setBrush(QColor(RED))
    p.setPen(Qt.NoPen)
    p.drawEllipse(QRectF(8, 7.5, 3.5, 3.5))
    p.drawEllipse(QRectF(12.5, 7.5, 3.5, 3.5))
    p.drawPolygon(QPolygonF([QPointF(8.2, 10), QPointF(16, 10), QPointF(12, 14.5)]))


def _training(p):
    _pen(p)
    p.drawRoundedRect(QRectF(3, 5, 18, 14), 2.5, 2.5)
    p.setBrush(QColor(GREEN))
    p.setPen(Qt.NoPen)
    p.drawPolygon(QPolygonF([QPointF(10, 9), QPointF(10, 15), QPointF(15.5, 12)]))


def _whatsnew(p):
    import math
    _pen(p, YELLOW, 1.5)
    path = QPainterPath()
    for i in range(10):
        r = 9 if i % 2 == 0 else 4
        a = -math.pi / 2 + i * math.pi / 5
        pt = QPointF(12 + r * math.cos(a), 12 + r * math.sin(a))
        path.moveTo(pt) if i == 0 else path.lineTo(pt)
    path.closeSubpath()
    p.setBrush(QColor(YELLOW))
    p.drawPath(path)


# ---- PDF tab
def _createpdf(p):
    _page(p, 4, 3, 14, 18)
    p.setBrush(QColor(RED))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(2, 13, 14, 8), 1.5, 1.5)
    _text(p, QRectF(2, 13, 14, 8), "PDF", 6, True, "#ffffff")


def _pdfprefs(p):
    _createpdf(p)
    _gear(p, "#9aa5a0")


def _emailpdf(p):
    _envelope(p)
    p.setBrush(QColor(RED))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(13, 13, 9, 7), 1.2, 1.2)
    _text(p, QRectF(13, 13, 9, 7), "PDF", 4, True, "#ffffff")


def _mergepdf(p):
    _startmerge(p)
    p.setBrush(QColor(RED))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(14, 3, 8, 6), 1.2, 1.2)


def _sendreview(p):
    _createpdf(p)
    _pen(p, GREEN, 1.8)
    p.drawLine(QPointF(13, 20), QPointF(22, 12))
    p.drawLine(QPointF(22, 12), QPointF(17, 12))
    p.drawLine(QPointF(22, 12), QPointF(22, 17))


def _signature_pdf(p):
    _page(p, 4, 3, 14, 18)
    _pen(p, GREEN, 1.8)
    path = QPainterPath()
    path.moveTo(7, 16)
    path.cubicTo(9, 8, 11, 8, 11, 13)
    path.cubicTo(11, 17, 14, 11, 16, 14)
    p.drawPath(path)
    _pen(p, YELLOW, 1.8)
    p.drawLine(QPointF(14, 21), QPointF(22, 13))


def _importcomments(p):
    _comment(p)
    _pen(p, GREEN, 2)
    p.drawLine(QPointF(18, 3), QPointF(18, 11))
    p.drawLine(QPointF(15, 8), QPointF(18, 11))
    p.drawLine(QPointF(21, 8), QPointF(18, 11))


DRAW = {
    "paste": _paste, "cut": _cut, "copy": _copy, "painter": _painter, "bullets": _bullets, "numbering": _numbering,
    "multilevel": _multilevel, "dec_indent": lambda p: _indent(p, True), "inc_indent": lambda p: _indent(p, False),
    "sort": _sort, "pilcrow": _pilcrow, "left": lambda p: _align(p, "left"), "center": lambda p: _align(p, "center"),
    "right": lambda p: _align(p, "right"), "justify": lambda p: _align(p, "justify"), "spacing": _spacing,
    "shading": _shading, "borders": _borders, "find": _find, "replace": _replace, "select": _select, "eraser": _eraser,
    "effects": _effects, "highlight": _highlight, "fontcolor": _fontcolor, "mic": _mic, "shield": _shield, "editor": _editor,
    "cover": _cover, "blankpage": _blankpage, "pagebreak": _pagebreak, "table": _table, "drawtable": _drawtable,
    "converttable": _converttable, "excel": _excel, "pictures": _pictures, "shapes": _shapes, "icons": _icons,
    "models3d": _models3d, "smartart": _smartart, "chart": _chart, "screenshot": _screenshot, "video": _video,
    "link": _link, "bookmark": _bookmark, "crossref": _crossref, "comment": _comment,
    "header": lambda p: _hf(p, "header"), "footer": lambda p: _hf(p, "footer"), "pagenum": lambda p: _hf(p, "num"),
    "textbox": _textbox, "quickparts": _quickparts, "wordart": _wordart, "dropcap": _dropcap, "signature": _signature,
    "datetime": _datetime, "object": _object, "equation": _equation, "symbol": _symbol,
    "select_tool": _select_tool, "lasso": _lasso, "eraser_tool": _eraser_tool, "ruler": _ruler, "bgformat": _bgformat,
    "inkshape": _inkshape, "inkmath": _inkmath, "canvas": _canvas, "replay": _replay, "addpen": _addpen,
    "actionpen": _actionpen,
    "themes": _themes, "colors": _colors, "fonts": _fonts, "pspacing": _pspacing, "effects_design": _effects_design,
    "setdefault": _setdefault, "createpdf": _createpdf, "pdfprefs": _pdfprefs, "emailpdf": _emailpdf, "mergepdf": _mergepdf,
    "sendreview": _sendreview, "signaturepdf": _signature_pdf, "importcomments": _importcomments, "help": _help, "support": _support, "feedback": _feedback, "training": _training,
    "whatsnew": _whatsnew, "visualbasic": _vb, "recordmacro": _recordmacro, "pausemacro": _pausemacro,
    "macrosecurity": _macrosecurity, "addins": _addins, "wordaddins": lambda p: _gear(p, "#9aa5a0"), "comaddins": lambda p: _gear(p, ORANGE),
    "ctl_rich": lambda p: _ctl(p, "rich"), "ctl_plain": lambda p: _ctl(p, "plain"), "ctl_picture": lambda p: _ctl(p, "picture"),
    "ctl_blocks": lambda p: _ctl(p, "blocks"), "ctl_check": lambda p: _ctl(p, "check"), "ctl_combo": lambda p: _ctl(p, "combo"),
    "ctl_dropdown": lambda p: _ctl(p, "dropdown"), "ctl_date": lambda p: _ctl(p, "date"), "ctl_repeat": lambda p: _ctl(p, "repeat"),
    "legacy": _legacy, "designmode": _designmode, "xmlmap": _xmlmap, "template": _template, "readmode": _readmode, "printlayout": _printlayout, "weblayout": _weblayout,
    "outlineview": _outlineview, "draft": _draft, "focus": _focus, "immersive": _immersive, "vertical": _vertical,
    "sidetoside": _sidetoside, "gridlines": _gridlines, "navpane": _navpane, "zoom": _zoom, "zoom100": _zoom100,
    "onepage": _onepage, "multipages": _multipages, "pagewidth": _pagewidth, "newwindow": _newwindow,
    "arrangeall": _arrangeall, "split": _split, "sidebyside": _sidebyside, "syncscroll": _syncscroll,
    "resetwin": _resetwin, "switchwin": _switchwin, "macros": _macros, "properties": _properties, "thesaurus": _thesaurus, "wordcount": _wordcount, "readaloud": _readaloud,
    "accessibility": _accessibility, "translate": _translate, "language": _language, "delcomment": _delcomment,
    "prev_arrow": lambda p: _arrow(p, True), "next_arrow": lambda p: _arrow(p, False), "showcomments": _showcomments,
    "track": _track, "markup": _markup, "reviewpane": _reviewpane, "accept": _accept, "reject": _reject, "compare": _compare,
    "blockauthors": _blockauthors, "restrict": _restrict, "hideink": _hideink, "envelope": _envelope, "labels": _labels, "startmerge": _startmerge, "recipients": _recipients,
    "editlist": _editlist, "mergefields": _mergefields, "addressblock": _addressblock, "greeting": _greeting,
    "insertfield": _insertfield, "rules": _rules, "matchfields": _matchfields, "previewresults": _previewresults,
    "findrecipient": _findrecipient, "checkerrors": _checkerrors, "finishmerge": _finishmerge, "toc": _toc, "addtext": _addtext, "refresh": _refresh, "footnote": _footnote,
    "endnote": _endnote, "nextnote": _nextnote, "shownotes": _shownotes, "searchtool": _searchtool, "researcher": _researcher,
    "citation": _citation, "sources": _sources, "bibliography": _bibliography, "caption": _caption, "figures": _figures,
    "markentry": _markentry, "index": _index, "toa": _toa, "margins": _margins, "orientation": _orientation, "pagesize": _sizeicon, "columns": _columns,
    "breaks": _breaks, "linenumbers": _linenumbers, "hyphen": _hyphen, "position": _position, "wrap": _wrap,
    "forward": lambda p: _stack(p, True), "backward": lambda p: _stack(p, False), "selpane": _selpane,
    "align_objs": _align_objs, "group": _group, "rotate": _rotate, "watermark": _watermark, "pagecolor": _pagecolor, "pageborders": _pageborders,
}


def icon(name, size=22, color=None):
    """A QIcon for `name`; `color` recolours the colour bar of the highlight / font colour / shading icons."""
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.scale(size * 2 / 24.0, size * 2 / 24.0)
    fn = DRAW[name]
    if color and name in ("highlight", "fontcolor", "shading"):
        {"highlight": _highlight, "fontcolor": _fontcolor, "shading": _shading}[name](p, color)
    else:
        fn(p)
    p.end()
    pm.setDevicePixelRatio(2.0)
    return QIcon(pm)
