"""Editor objects drawn from a description: equations, shapes and charts.

Each one becomes a picture in the document; the description is kept in the picture's alt text (after `[vgobj:`) so that
the object can be opened again and changed, also after saving as DOCX and reopening."""
from __future__ import annotations

import io
import json
import math
import re

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF

MARK = re.compile(r"\s*\[vgobj:(\{.*\})\]\s*$", re.S)
PALETTE = ["#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7", "#56B4E9", "#F0E442", "#555555"]
SHAPES = ["Rectangle", "Rounded rectangle", "Ellipse", "Triangle", "Diamond", "Pentagon", "Hexagon", "Star", "Right arrow",
          "Left arrow", "Up arrow", "Down arrow", "Line", "Arrow line", "Speech bubble", "Cross"]
CHARTS = ["Column", "Bar", "Line", "Pie"]
EQ_SNIPPETS = [("a/b", r"\frac{a}{b}"), ("√", r"\sqrt{x}"), ("ⁿ√", r"\sqrt[n]{x}"), ("xⁿ", "x^{n}"), ("xₙ", "x_{n}"), ("Σ", r"\sum_{i=1}^{n} x_i"),
               ("∫", r"\int_{a}^{b} f(x)\,dx"), ("lim", r"\lim_{x \to 0}"), ("∏", r"\prod_{i=1}^{n}"), ("α", r"\alpha"), ("β", r"\beta"),
               ("π", r"\pi"), ("θ", r"\theta"), ("λ", r"\lambda"), ("Δ", r"\Delta"), ("ω", r"\omega"), ("±", r"\pm"), ("≤", r"\leq"),
               ("≥", r"\geq"), ("≠", r"\neq"), ("≈", r"\approx"), ("∞", r"\infty"), ("→", r"\rightarrow"), ("×", r"\times"),
               ("÷", r"\div"), ("∂", r"\partial"), ("∈", r"\in"), ("x̄", r"\bar{x}"), ("x⃗", r"\vec{v}"), ("(a)", r"\left( \frac{a}{b} \right)")]


# ------------------------------------------------------------------ the description kept with the picture
def pack(kind, spec, text):
    return f"{text} [vgobj:{json.dumps({'kind': kind, **spec}, ensure_ascii=False)}]"


def unpack(alt):
    """(kind, spec) from a picture's alt text, or None for an ordinary picture."""
    m = MARK.search(alt or "")
    if not m:
        return None
    try:
        d = json.loads(m.group(1))
    except ValueError:
        return None
    kind = d.pop("kind", "")
    return (kind, d) if kind in ("equation", "shape", "chart") else None


def _png(img: QImage):
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


# ------------------------------------------------------------------ equations (TeX-style maths, drawn with matplotlib)
def render_equation(spec):
    """-> (png bytes, display width px, display height px). Raises ValueError when the formula cannot be read."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    tex = (spec.get("tex") or "").strip()
    if not tex:
        raise ValueError("Type a formula first.")
    size = float(spec.get("size", 16))
    fig = Figure(figsize=(0.1, 0.1), dpi=300)
    FigureCanvasAgg(fig)
    body = tex if tex.startswith("$") else f"${tex}$"
    fig.text(0, 0, body, fontsize=size, color=spec.get("color", "#000000"))
    buf = io.BytesIO()
    try:
        fig.savefig(buf, format="png", dpi=300, transparent=True, bbox_inches="tight", pad_inches=0.03)
    except Exception as e:                           # matplotlib reports bad TeX in several exception types
        lines = [ln for ln in str(e).splitlines() if ln.strip()]
        raise ValueError(lines[0][:160] if lines else "This formula cannot be drawn.") from e
    data = buf.getvalue()
    q = QImage.fromData(data)
    return data, max(1, round(q.width() * 96 / 300)), max(1, round(q.height() * 96 / 300))


# ------------------------------------------------------------------ shapes (drawn with Qt)
def _poly(pts):
    pts = list(pts)
    return QPolygonF([QPointF(x, y) for x, y in pts + pts[:1]])           # closed, so the outline goes all the way round


def shape_path(kind, r: QRectF):
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    cx, cy = x + w / 2, y + h / 2
    p = QPainterPath()
    if kind == "Rectangle":
        p.addRect(r)
    elif kind == "Rounded rectangle":
        p.addRoundedRect(r, min(w, h) * 0.18, min(w, h) * 0.18)
    elif kind == "Ellipse":
        p.addEllipse(r)
    elif kind == "Triangle":
        p.addPolygon(_poly([(cx, y), (x + w, y + h), (x, y + h)]))
    elif kind == "Diamond":
        p.addPolygon(_poly([(cx, y), (x + w, cy), (cx, y + h), (x, cy)]))
    elif kind in ("Pentagon", "Hexagon"):
        n = 5 if kind == "Pentagon" else 6
        off = -math.pi / 2 if n == 5 else 0
        p.addPolygon(_poly([(cx + w / 2 * math.cos(off + 2 * math.pi * k / n), cy + h / 2 * math.sin(off + 2 * math.pi * k / n)) for k in range(n)]))
    elif kind == "Star":
        pts = []
        for k in range(10):
            rr = 1.0 if k % 2 == 0 else 0.4
            a = -math.pi / 2 + k * math.pi / 5
            pts.append((cx + w / 2 * rr * math.cos(a), cy + h / 2 * rr * math.sin(a)))
        p.addPolygon(_poly(pts))
    elif kind in ("Right arrow", "Left arrow"):
        hw = w * 0.45
        pts = [(x, y + h * 0.3), (x + w - hw, y + h * 0.3), (x + w - hw, y), (x + w, cy), (x + w - hw, y + h), (x + w - hw, y + h * 0.7), (x, y + h * 0.7)]
        if kind == "Left arrow":
            pts = [(2 * cx - px, py) for px, py in pts]
        p.addPolygon(_poly(pts))
    elif kind in ("Up arrow", "Down arrow"):
        hh = h * 0.45
        pts = [(x + w * 0.3, y + h), (x + w * 0.3, y + hh), (x, y + hh), (cx, y), (x + w, y + hh), (x + w * 0.7, y + hh), (x + w * 0.7, y + h)]
        if kind == "Down arrow":
            pts = [(px, 2 * cy - py) for px, py in pts]
        p.addPolygon(_poly(pts))
    elif kind == "Speech bubble":
        p.addRoundedRect(QRectF(x, y, w, h * 0.78), min(w, h) * 0.15, min(w, h) * 0.15)
        p.addPolygon(_poly([(x + w * 0.2, y + h * 0.75), (x + w * 0.2, y + h), (x + w * 0.4, y + h * 0.75)]))
    elif kind == "Cross":
        t = 0.34
        p.addPolygon(_poly([(x + w * t, y), (x + w * (1 - t), y), (x + w * (1 - t), y + h * t), (x + w, y + h * t), (x + w, y + h * (1 - t)),
                            (x + w * (1 - t), y + h * (1 - t)), (x + w * (1 - t), y + h), (x + w * t, y + h), (x + w * t, y + h * (1 - t)),
                            (x, y + h * (1 - t)), (x, y + h * t), (x + w * t, y + h * t)]))
    return p


def render_shape(spec):
    kind = spec.get("shape", "Rectangle")
    w, h = max(8, int(spec.get("w", 160))), max(8, int(spec.get("h", 100)))
    sc, lw = 3, float(spec.get("line", 2))
    img = QImage(w * sc, h * sc, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(sc, sc)
    pad = lw / 2 + 1
    r = QRectF(pad, pad, w - 2 * pad, h - 2 * pad)
    line, fill = QColor(spec.get("outline", "#1b5e20")), spec.get("fill", "#c8e6c9")
    pen = QPen(line, lw)
    pen.setJoinStyle(Qt.RoundJoin)
    pen.setCapStyle(Qt.RoundCap)
    if kind in ("Line", "Arrow line"):
        p.setPen(pen)
        y = h / 2
        p.drawLine(QPointF(pad, y), QPointF(w - pad - (lw * 3 if kind == "Arrow line" else 0), y))
        if kind == "Arrow line":
            hd = max(6.0, lw * 4)
            p.setBrush(QBrush(line))
            p.drawPolygon(_poly([(w - pad, y), (w - pad - hd, y - hd / 2), (w - pad - hd, y + hd / 2)]))
    else:
        p.setPen(pen if lw > 0 else Qt.NoPen)
        p.setBrush(QBrush(QColor(fill)) if fill else Qt.NoBrush)
        p.drawPath(shape_path(kind, r))
    text = spec.get("text", "")
    if text and kind not in ("Line", "Arrow line"):
        f = QFont()
        f.setPointSizeF(float(spec.get("tsize", 12)) * 0.75)
        p.setFont(f)
        p.setPen(QColor(spec.get("tcolor", "#000000")))
        p.drawText(r.adjusted(w * 0.1, h * 0.1, -w * 0.1, -h * 0.1), Qt.AlignCenter | Qt.TextWordWrap, text)
    p.end()
    return _png(img), w, h


# ------------------------------------------------------------------ charts (matplotlib)
_FONTS = []


def chart_fonts():
    """Fonts for chart text: one that has Ethiopic letters when the computer has it, then the usual one (installed ones only)."""
    if not _FONTS:
        from matplotlib import font_manager
        have = {f.name for f in font_manager.fontManager.ttflist}
        _FONTS.extend([f for f in ("Nyala", "Abyssinica SIL", "Noto Sans Ethiopic", "Segoe UI", "DejaVu Sans") if f in have] or ["sans-serif"])
    return list(_FONTS)


def render_chart(spec):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    kind = spec.get("type", "Column")
    cats = [str(c) for c in spec.get("cats", [])]
    series = spec.get("series", [])
    if not cats or not series:
        raise ValueError("Add at least one row and one series.")
    w_in, h_in = 6.0, 3.6
    fig = Figure(figsize=(w_in, h_in), dpi=200)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    fig.patch.set_alpha(0)
    plt_font = chart_fonts()
    for t in (ax.title, ax.xaxis.label, ax.yaxis.label):
        t.set_fontfamily(plt_font)
    vals = [[float(v) if str(v).strip() not in ("", "None") else 0.0 for v in s.get("values", [])] + [0.0] * len(cats) for s in series]
    vals = [v[:len(cats)] for v in vals]
    names = [s.get("name", f"Series {i + 1}") for i, s in enumerate(series)]
    col = [PALETTE[i % len(PALETTE)] for i in range(len(series))]
    if kind == "Pie":
        ax.pie(vals[0], labels=cats, colors=[PALETTE[i % len(PALETTE)] for i in range(len(cats))], autopct="%1.0f%%" if spec.get("labels") else None,
               startangle=90, counterclock=False, wedgeprops={"edgecolor": "white"}, textprops={"fontfamily": plt_font})
        ax.axis("equal")
    elif kind in ("Column", "Bar"):
        n = len(series)
        width = 0.8 / n
        for i, v in enumerate(vals):
            pos = [k + (i - (n - 1) / 2) * width for k in range(len(cats))]
            (ax.bar if kind == "Column" else ax.barh)(pos, v, width * 0.92, label=names[i], color=col[i])
        (ax.set_xticks if kind == "Column" else ax.set_yticks)(range(len(cats)))
        (ax.set_xticklabels if kind == "Column" else ax.set_yticklabels)(cats, fontfamily=plt_font)
        if kind == "Bar":
            ax.invert_yaxis()
    else:
        for i, v in enumerate(vals):
            ax.plot(range(len(cats)), v, marker="o", linewidth=2, label=names[i], color=col[i])
        ax.set_xticks(range(len(cats)))
        ax.set_xticklabels(cats, fontfamily=plt_font)
    if kind != "Pie":
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y" if kind != "Bar" else "x", alpha=0.25)
        ax.set_axisbelow(True)
        if spec.get("xlabel"):
            ax.set_xlabel(spec["xlabel"], fontfamily=plt_font)
        if spec.get("ylabel"):
            ax.set_ylabel(spec["ylabel"], fontfamily=plt_font)
    if spec.get("title"):
        ax.set_title(spec["title"], fontfamily=plt_font, fontweight="bold")
    if spec.get("legend", True) and (len(series) > 1 and kind != "Pie"):
        ax.legend(frameon=False, prop={"family": plt_font})
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, transparent=True, bbox_inches="tight", pad_inches=0.08)
    data = buf.getvalue()
    q = QImage.fromData(data)
    return data, max(1, round(q.width() * 96 / 200)), max(1, round(q.height() * 96 / 200))


def render(kind, spec):
    return {"equation": render_equation, "shape": render_shape, "chart": render_chart}[kind](spec)


def describe(kind, spec):
    """Readable alt text for screen readers."""
    if kind == "equation":
        return "Equation: " + spec.get("tex", "")
    if kind == "shape":
        return f"{spec.get('shape', 'Shape')}" + (f" with the text “{spec['text']}”" if spec.get("text") else "")
    return f"{spec.get('type', 'Column')} chart" + (f": {spec['title']}" if spec.get("title") else "")


def make_object(kind, spec):
    """-> docmodel.Image ready to insert."""
    from .docmodel import Image
    data, w, h = render(kind, spec)
    return Image(data, "png", w, h, pack(kind, spec, describe(kind, spec)), wpt=w * 0.75, hpt=h * 0.75)
