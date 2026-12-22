"""Draws a slidemodel.Deck as one page per slide, in the slide's own size: backgrounds, shapes (fills, lines, arrows,
custom outlines), pictures, tables and text with its fonts, sizes, colours, bullets, spacing and alignment."""
import html as _html
import io
import math

from .fonts import FontBook

POLY = {
    "triangle": [(0.5, 0), (1, 1), (0, 1)], "rtTriangle": [(0, 0), (1, 1), (0, 1)], "diamond": [(0.5, 0), (1, 0.5), (0.5, 1), (0, 0.5)],
    "parallelogram": [(0.25, 0), (1, 0), (0.75, 1), (0, 1)], "trapezoid": [(0.2, 0), (0.8, 0), (1, 1), (0, 1)],
    "pentagon": [(0.5, 0), (1, 0.38), (0.81, 1), (0.19, 1), (0, 0.38)], "hexagon": [(0.25, 0), (0.75, 0), (1, 0.5), (0.75, 1), (0.25, 1), (0, 0.5)],
    "octagon": [(0.29, 0), (0.71, 0), (1, 0.29), (1, 0.71), (0.71, 1), (0.29, 1), (0, 0.71), (0, 0.29)],
    "rightArrow": [(0, 0.25), (0.6, 0.25), (0.6, 0), (1, 0.5), (0.6, 1), (0.6, 0.75), (0, 0.75)],
    "leftArrow": [(1, 0.25), (0.4, 0.25), (0.4, 0), (0, 0.5), (0.4, 1), (0.4, 0.75), (1, 0.75)],
    "upArrow": [(0.25, 1), (0.25, 0.4), (0, 0.4), (0.5, 0), (1, 0.4), (0.75, 0.4), (0.75, 1)],
    "downArrow": [(0.25, 0), (0.25, 0.6), (0, 0.6), (0.5, 1), (1, 0.6), (0.75, 0.6), (0.75, 0)],
    "homePlate": [(0, 0), (0.75, 0), (1, 0.5), (0.75, 1), (0, 1)], "chevron": [(0, 0), (0.75, 0), (1, 0.5), (0.75, 1), (0, 1), (0.25, 0.5)],
    "plus": [(0.33, 0), (0.67, 0), (0.67, 0.33), (1, 0.33), (1, 0.67), (0.67, 0.67), (0.67, 1), (0.33, 1), (0.33, 0.67), (0, 0.67), (0, 0.33), (0.33, 0.33)],
    "flowChartDecision": [(0.5, 0), (1, 0.5), (0.5, 1), (0, 0.5)],
    "star5": [(0.5, 0), (0.62, 0.38), (1, 0.38), (0.69, 0.61), (0.81, 1), (0.5, 0.76), (0.19, 1), (0.31, 0.61), (0, 0.38), (0.38, 0.38)],
}
ALIAS = {"flowChartProcess": "rect", "flowChartAlternateProcess": "roundRect", "flowChartTerminator": "roundRect", "flowChartConnector": "ellipse",
         "round2SameRect": "roundRect", "round1Rect": "roundRect", "snip1Rect": "rect", "wedgeRectCallout": "rect", "wedgeRoundRectCallout": "roundRect",
         "flowChartPredefinedProcess": "rect", "flowChartDocument": "rect", "frame": "rect", "can": "rect", "cube": "rect", "bevel": "rect",
         "donut": "ellipse", "pie": "ellipse", "chord": "ellipse", "wedgeEllipseCallout": "ellipse", "cloud": "ellipse", "sun": "ellipse",
         "straightConnector1": "line", "curvedConnector2": "line", "curvedConnector3": "line", "bentConnector2": "line", "bentConnector3": "line",
         "bentConnector4": "line", "bentConnector5": "line", "line": "line", "rightBracket": "rect", "leftBracket": "rect"}
LIST_TYPES = {"arabicPeriod": "decimal", "arabicParenR": "decimal", "arabicPlain": "decimal", "alphaLcPeriod": "lower-alpha",
              "alphaLcParenR": "lower-alpha", "alphaUcPeriod": "upper-alpha", "alphaUcParenR": "upper-alpha",
              "romanLcPeriod": "lower-roman", "romanUcPeriod": "upper-roman"}


def _rgb(hexcol):
    h = (hexcol or "#000000").lstrip("#")
    try:
        return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except ValueError:
        return (0, 0, 0)


def _mix(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def _stop_color(stops, t):
    stops = sorted(stops)
    if t <= stops[0][0]:
        return _rgb(stops[0][1])
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        if t <= p1:
            return _mix(_rgb(c0), _rgb(c1), (t - p0) / max(1e-6, p1 - p0))
    return _rgb(stops[-1][1])


class Drawer:
    def __init__(self, pymupdf, doc):
        self.m, self.doc = pymupdf, doc
        self.fb = FontBook()
        self.css = "body{font-family:sans-serif;}\n" + self.fb.stylesheet()
        self.arch = self.fb.archive({})

    # ------------------------------------------------------------ fills and lines
    def fill_rect(self, page, rect, fill):
        """Backgrounds and boxes: solid, gradient strips, or a stretched picture."""
        m = self.m
        if fill is None:
            return
        if fill.kind == "image" and fill.image:
            try:
                page.insert_image(rect, stream=fill.image)
            except Exception:  # noqa: BLE001
                pass
            return
        if fill.kind == "grad" and len(fill.stops) >= 2:
            vertical = 45 <= (fill.angle % 180) <= 135
            n = 48
            for k in range(n):
                t = (k + 0.5) / n
                if vertical:
                    r = m.Rect(rect.x0, rect.y0 + rect.height * k / n, rect.x1, rect.y0 + rect.height * (k + 1) / n + 0.6)
                else:
                    r = m.Rect(rect.x0 + rect.width * k / n, rect.y0, rect.x0 + rect.width * (k + 1) / n + 0.6, rect.y1)
                page.draw_rect(r, color=None, fill=_stop_color(fill.stops, t))
            return
        page.draw_rect(rect, color=None, fill=_rgb(fill.color), fill_opacity=fill.alpha)

    # ------------------------------------------------------------ shapes
    def morph(self, sh):
        m = self.m
        if not (sh.rot or sh.flip_h or sh.flip_v):
            return None
        mat = m.Matrix(1, 0, 0, 1, 0, 0)
        if sh.flip_h or sh.flip_v:
            mat = m.Matrix(-1 if sh.flip_h else 1, 0, 0, -1 if sh.flip_v else 1, 0, 0)
        if sh.rot:
            mat = mat * m.Matrix(sh.rot)
        return (m.Point(sh.x + sh.w / 2, sh.y + sh.h / 2), mat)

    def draw_shape(self, page, sh):
        m = self.m
        if sh.kind == "pic":
            return self.draw_picture(page, sh)
        if sh.kind == "table":
            return self.draw_table(page, sh)
        rect = m.Rect(sh.x, sh.y, sh.x + sh.w, sh.y + sh.h)
        kind = ALIAS.get(sh.kind, sh.kind)
        if sh.note:
            page.draw_rect(rect, color=(0.75, 0.75, 0.75), fill=(0.96, 0.96, 0.96), width=0.8)
            self.draw_html(page, m.Rect(rect.x0 + 4, rect.y0 + rect.height / 2 - 9, rect.x1 - 4, rect.y0 + rect.height / 2 + 12),
                           f'<p style="text-align:center;font-size:11pt;color:#888888;margin:0">{_html.escape(sh.note.capitalize())} (not drawn)</p>')
            return
        fill, line = sh.fill, sh.line
        mo = self.morph(sh)
        gradient_ok = fill is not None and fill.kind in ("grad", "image") and kind in ("rect", "roundRect") and mo is None
        if gradient_ok:
            self.fill_rect(page, rect, fill)
        s = page.new_shape()
        paint = fill is not None and not gradient_ok
        fcol = None
        fop = 1.0
        if paint:
            if fill.kind == "grad" and fill.stops:
                fcol = _stop_color(fill.stops, 0.5)
            elif fill.kind == "image":
                fcol = (0.9, 0.9, 0.9)
            else:
                fcol, fop = _rgb(fill.color), fill.alpha
        lcol = _rgb(line.color) if line else None
        lw = max(0.25, line.width) if line else 0
        dashes = {"dash": "[4 3] 0", "dot": "[1.5 2] 0", "dashdot": "[4 2 1.5 2] 0"}.get(line.dash) if line else None
        drew = False
        if fcol is None and lcol is None and kind != "line":
            if sh.text:
                self.draw_text(page, sh.text, rect)
            return                                              # nothing to paint (a text-only placeholder)
        if kind == "line":
            if not line:
                return
            x0, y0, x1, y1 = rect.x0, rect.y0, rect.x1, rect.y1
            if sh.flip_v:
                y0, y1 = y1, y0
            if sh.flip_h:
                x0, x1 = x1, x0
            sh2 = type(sh)(x=sh.x, y=sh.y, w=sh.w, h=sh.h, rot=sh.rot)
            mo = self.morph(sh2) if sh.rot else None
            s.draw_line(m.Point(x0, y0), m.Point(x1, y1))
            s.finish(color=lcol, width=lw, dashes=dashes, stroke_opacity=line.alpha, morph=mo)
            s.commit()
            for end, (px, py), (qx, qy) in (("head", (x0, y0), (x1, y1)), ("tail", (x1, y1), (x0, y0))):
                if getattr(line, end):
                    self.arrow_head(page, px, py, qx, qy, lw, lcol, getattr(line, end))
            return
        if kind == "path" and sh.path:
            for (pw, ph, cmds) in sh.path:
                sx, sy = sh.w / pw, sh.h / ph
                cur = start = None
                nofill = ("N",) in cmds
                for c in cmds:
                    if c[0] == "M":
                        cur = start = m.Point(sh.x + c[1] * sx, sh.y + c[2] * sy)
                    elif c[0] == "L" and cur is not None:
                        p = m.Point(sh.x + c[1] * sx, sh.y + c[2] * sy)
                        s.draw_line(cur, p)
                        cur = p
                    elif c[0] == "C" and cur is not None:
                        p1, p2, p3 = (m.Point(sh.x + c[i] * sx, sh.y + c[i + 1] * sy) for i in (1, 3, 5))
                        s.draw_bezier(cur, p1, p2, p3)
                        cur = p3
                    elif c[0] == "Z" and cur is not None and start is not None:
                        if cur != start:
                            s.draw_line(cur, start)
                        cur = start
                s.finish(fill=None if nofill else fcol, color=lcol, width=lw, closePath=False, fill_opacity=fop, dashes=dashes,
                         stroke_opacity=line.alpha if line else 1, morph=mo)
                drew = True
        elif kind in POLY:
            pts = [m.Point(rect.x0 + x * rect.width, rect.y0 + y * rect.height) for x, y in POLY[kind]]
            s.draw_polyline(pts + [pts[0]])
            s.finish(fill=fcol, color=lcol, width=lw, closePath=True, fill_opacity=fop, dashes=dashes,
                     stroke_opacity=line.alpha if line else 1, morph=mo)
            drew = True
        elif kind == "ellipse":
            s.draw_oval(rect)
            s.finish(fill=fcol, color=lcol, width=lw, fill_opacity=fop, dashes=dashes, stroke_opacity=line.alpha if line else 1, morph=mo)
            drew = True
        else:
            radius = None
            if kind == "roundRect":
                radius = min(0.5, sh.adj or 0.16667)
            s.draw_rect(rect, radius=radius)
            s.finish(fill=fcol, color=lcol, width=lw, fill_opacity=fop, dashes=dashes, stroke_opacity=line.alpha if line else 1, morph=mo)
            drew = True
        if drew:
            s.commit()
        if sh.text:
            self.draw_text(page, sh.text, rect)

    def arrow_head(self, page, x, y, ox, oy, lw, color, kind):
        m = self.m
        ang = math.atan2(y - oy, x - ox)           # pointing away from the other end, out of this end
        ang = math.atan2(oy - y, ox - x)
        size = max(5.0, lw * 4)
        if kind in ("oval",):
            page.draw_circle(m.Point(x, y), size / 2, color=color, fill=color)
            return
        a1, a2 = ang + math.radians(150), ang - math.radians(150)
        p = [m.Point(x, y), m.Point(x + size * math.cos(a1), y + size * math.sin(a1)), m.Point(x + size * math.cos(a2), y + size * math.sin(a2))]
        page.draw_polyline(p + [p[0]], color=color, fill=color, closePath=True)

    def draw_picture(self, page, sh):
        m = self.m
        try:
            from PIL import Image
            im = Image.open(io.BytesIO(sh.pic))
            im.load()
        except Exception:  # noqa: BLE001 - metafiles and other formats the picture library can't open
            try:
                pix = m.Pixmap(sh.pic)
                im = None
            except Exception:  # noqa: BLE001
                return
        rect = m.Rect(sh.x, sh.y, sh.x + sh.w, sh.y + sh.h)
        if im is not None:
            im = im.convert("RGBA")
            l, t, r, b = sh.crop
            if any((l, t, r, b)):
                W, H = im.size
                im = im.crop((int(W * l), int(H * t), max(int(W * l) + 1, int(W * (1 - r))), max(int(H * t) + 1, int(H * (1 - b)))))
            if sh.flip_h:
                im = im.transpose(Image.FLIP_LEFT_RIGHT)
            if sh.flip_v:
                im = im.transpose(Image.FLIP_TOP_BOTTOM)
            if sh.rot:
                w0, h0 = im.size
                im = im.rotate(-sh.rot, expand=True, resample=Image.BICUBIC)
                cx, cy = rect.x0 + rect.width / 2, rect.y0 + rect.height / 2
                rect = m.Rect(cx - rect.width / 2 * im.size[0] / w0, cy - rect.height / 2 * im.size[1] / h0,
                              cx + rect.width / 2 * im.size[0] / w0, cy + rect.height / 2 * im.size[1] / h0)
            buf = io.BytesIO()
            if im.getextrema()[3][0] == 255:
                im.convert("RGB").save(buf, "JPEG", quality=90)
            else:
                im.save(buf, "PNG")
            data = buf.getvalue()
        else:
            data = sh.pic
        try:
            page.insert_image(rect, stream=data, keep_proportion=False)
        except Exception:  # noqa: BLE001
            return
        if sh.line:
            page.draw_rect(m.Rect(sh.x, sh.y, sh.x + sh.w, sh.y + sh.h), color=_rgb(sh.line.color), width=sh.line.width)

    # ------------------------------------------------------------ text
    def para_html(self, p, scale_line, counters):
        runs = []
        first = next((r for r in p.runs if r.text.strip()), p.runs[0] if p.runs else None)
        for r in p.runs:
            if r.text == "\n":
                runs.append("<br/>")
                continue
            if not r.text:
                continue
            st = [f"font-size:{max(1.0, r.size):.2f}pt", f"color:{r.color}"]
            if r.font:
                st.append("font-family:" + self.fb.family_css(r.font))
            if r.b:
                st.append("font-weight:bold")
            if r.i:
                st.append("font-style:italic")
            deco = ("underline " if r.u else "") + ("line-through" if r.s else "")
            if deco.strip():
                st.append("text-decoration:" + deco.strip())
            txt = _html.escape(r.text.upper() if r.caps else r.text)
            if r.base:
                txt = f"<{'sup' if r.base > 0 else 'sub'}>{txt}</{'sup' if r.base > 0 else 'sub'}>"
            runs.append(f'<span style="{";".join(st)}">{txt}</span>')
        size = first.size if first else p.end_size
        inner = "".join(runs) or "&#160;"
        lh = (f"{-p.line:.1f}pt" if p.line < 0 else f"{max(0.5, p.line * (1 - scale_line)) * 1.2:.3f}")
        before = p.before if p.before >= 0 else -p.before * size * 1.2
        after = p.after if p.after >= 0 else -p.after * size * 1.2
        al = {"c": "center", "r": "right", "j": "justify"}.get(p.algn, "left")
        color = first.color if first else "#000000"
        if p.bullet and (p.runs and any(r.text.strip() for r in p.runs)):
            kind, ordered = p.bullet[0], p.bullet[0] == "num"
            pad = p.marl if p.marl > 1 else max(14.0, size * 1.2)
            lst = "decimal"
            style = f"margin:{before:.1f}pt 0 {after:.1f}pt 0;padding-left:{pad:.1f}pt;"
            li = f"line-height:{lh};text-align:{al};font-size:{size:.2f}pt;color:{p.bullet_color or color}"
            if ordered:
                lst = LIST_TYPES.get(p.bullet[1], "decimal")
                key = p.level
                n = counters.get(key, p.bullet[2] - 1) + 1
                counters[key] = n
                for k in [k for k in counters if k > key]:
                    del counters[k]
                return f'<ol start="{n}" style="{style}list-style-type:{lst}"><li style="{li}">{inner}</li></ol>'
            ch = p.bullet[1]
            lst = {"o": "circle", "▪": "square", "■": "square", "§": "square", "-": "disc", "–": "disc"}.get(ch, "disc")
            counters.clear()
            return f'<ul style="{style}list-style-type:{lst}"><li style="{li}">{inner}</li></ul>'
        counters.clear()
        return (f'<p style="margin:{before:.1f}pt 0 {after:.1f}pt 0;margin-left:{max(0.0, p.marl + min(0.0, p.indent)):.1f}pt;'
                f'text-indent:{(p.indent if p.indent > 0 else 0):.1f}pt;line-height:{lh};text-align:{al}">{inner}</p>')

    def text_html(self, tb):
        counters = {}
        return "".join(self.para_html(p, tb.line_reduce, counters) for p in tb.paras)

    def geez(self, html):
        from . import geez
        return geez.prep(html, self.css, self.arch)

    def measure(self, html, width):
        m = self.m
        html, css = self.geez(html)
        st = m.Story(html=html, user_css=css, archive=self.arch)
        _, filled = st.place(m.Rect(0, 0, max(8.0, width), 20000))
        return filled[3] - filled[1]

    def draw_html(self, page, rect, html):
        try:
            html, css = self.geez(html)
            page.insert_htmlbox(rect, html, css=css, archive=self.arch, scale_low=1)
        except Exception:  # noqa: BLE001
            pass

    def draw_text(self, page, tb, rect):
        m = self.m
        l, t, r, b = tb.inset
        box = m.Rect(rect.x0 + l, rect.y0 + t, rect.x1 - r, rect.y1 - b)
        if box.width < 4:
            return
        width = box.width if tb.wrap else max(box.width, 1200)
        html = self.text_html(tb)
        if not tb.wrap:
            html = html.replace("<p style=", '<p style="white-space:nowrap;', 1) if False else html
        h = self.measure(html, width)
        if tb.anchor == "ctr":
            top = box.y0 + (box.height - h) / 2
        elif tb.anchor == "b":
            top = box.y1 - h
        else:
            top = box.y0
        self.draw_html(page, m.Rect(box.x0, top, box.x0 + width, top + h + 6), html)

    # ------------------------------------------------------------ tables
    def draw_table(self, page, sh):
        m = self.m
        tb = sh.table
        if not tb.cols or not tb.rows:
            return
        # the file's own column widths, scaled to the frame the table sits in
        total = sum(tb.cols) or 1
        scale = sh.w / total if sh.w > 0 else 1.0
        cols = [c * scale for c in tb.cols]
        xs = [sh.x]
        for c in cols:
            xs.append(xs[-1] + c)
        y = sh.y
        heights = []
        for h, cells in tb.rows:
            need = h
            for ci, c in enumerate(cells):
                if c.merged or c.text is None:
                    continue
                w = sum(cols[ci:ci + c.span]) - c.text.inset[0] - c.text.inset[2]
                need = max(need, self.measure(self.text_html(c.text), w) + c.text.inset[1] + c.text.inset[3])
            heights.append(need)
        ys = [y]
        for h in heights:
            ys.append(ys[-1] + h)
        for ri, (h, cells) in enumerate(tb.rows):
            for ci, c in enumerate(cells):
                if c.merged:
                    continue
                x0, x1 = xs[ci], xs[min(len(xs) - 1, ci + c.span)]
                y0, y1 = ys[ri], ys[min(len(ys) - 1, ri + c.rowspan)]
                r = m.Rect(x0, y0, x1, y1)
                if c.fill is not None:
                    self.fill_rect(page, r, c.fill)
        for ri, (h, cells) in enumerate(tb.rows):
            for ci, c in enumerate(cells):
                if c.merged:
                    continue
                x0, x1 = xs[ci], xs[min(len(xs) - 1, ci + c.span)]
                y0, y1 = ys[ri], ys[min(len(ys) - 1, ri + c.rowspan)]
                for k, ln in enumerate(c.borders):
                    if ln is None:
                        continue
                    pts = [((x0, y0), (x0, y1)), ((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x0, y1), (x1, y1))][k]
                    page.draw_line(m.Point(*pts[0]), m.Point(*pts[1]), color=_rgb(ln.color), width=max(0.25, ln.width))
                if c.text is not None:
                    self.draw_text(page, c.text, m.Rect(x0, y0, x1, y1))


def render_deck(deck, out, progress=None):
    import pymupdf
    doc = pymupdf.open()
    dr = Drawer(pymupdf, doc)
    toc = []
    for k, sl in enumerate(deck.slides):
        if progress:
            progress(k / max(1, len(deck.slides)))
        page = doc.new_page(width=sl.w, height=sl.h)
        full = pymupdf.Rect(0, 0, sl.w, sl.h)
        if sl.bg is not None:
            dr.fill_rect(page, full, sl.bg)
        for sh in sl.shapes:
            try:
                dr.draw_shape(page, sh)
            except Exception:  # noqa: BLE001 - one odd shape must not lose the slide
                continue
        toc.append([1, f"Slide {k + 1}" + (f": {sl.title}" if sl.title else ""), k + 1])
    if toc:
        doc.set_toc(toc)
    doc.set_metadata({"title": deck.title or "", "producer": "VidGrab"})
    doc.subset_fonts()
    doc.save(str(out), garbage=3, deflate=True)
    doc.close()
