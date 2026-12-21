"""OpenDocument presentations (.odp/.otp, and the shapes of flat ODF) read into slidemodel."""
import base64
import re
import zipfile
import xml.etree.ElementTree as ET

from .media import MediaError
from .slidemodel import Cell, Deck, Fill, Line, Para, Run, Shape, Slide, Table, TextBody

NS = {"office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0", "draw": "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0",
      "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0", "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
      "fo": "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0", "svg": "urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0",
      "xlink": "http://www.w3.org/1999/xlink", "presentation": "urn:oasis:names:tc:opendocument:xmlns:presentation:1.0",
      "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0"}


def q(name):
    p, n = name.split(":")
    return "{" + NS[p] + "}" + n


def pt(v, default=None):
    if v is None:
        return default
    m = re.fullmatch(r"\s*(-?[\d.]+)\s*(cm|mm|in|pt|px|%)?\s*", v)
    if not m:
        return default
    x = float(m.group(1))
    return x * {"cm": 28.3465, "mm": 2.83465, "in": 72, "pt": 1, "px": 0.75, None: 1, "%": 1}[m.group(2)]


def hexcol(v):
    return v.lower() if v and re.fullmatch(r"#[0-9a-fA-F]{6}", v) else ""


KINDS = {"rectangle": "rect", "round-rectangle": "roundRect", "ellipse": "ellipse", "circle": "ellipse", "isosceles-triangle": "triangle",
         "diamond": "diamond", "right-triangle": "rtTriangle", "parallelogram": "parallelogram", "trapezoid": "trapezoid",
         "pentagon": "pentagon", "hexagon": "hexagon", "octagon": "octagon", "right-arrow": "rightArrow", "left-arrow": "leftArrow",
         "up-arrow": "upArrow", "down-arrow": "downArrow", "star5": "star5", "mso-spt100": "rect", "round-rectangle-callout": "roundRect"}


class Styles:
    def __init__(self, roots):
        self.s = {}                 # (family, name) -> {"parent", "gp", "pp", "tp", "tc", "tbl"}
        self.default = {}
        self.lists = {}
        self.gradients, self.images, self.markers = {}, {}, {}
        self.pagelayout = {}
        self.pagestyle = {}
        self.masters = {}
        for root in roots:
            for st in root.iter(q("style:style")):
                d = {"parent": st.get(q("style:parent-style-name")), "gp": {}, "pp": {}, "tp": {}, "tc": {}}
                for ch in st:
                    key = {"graphic-properties": "gp", "paragraph-properties": "pp", "text-properties": "tp",
                           "table-cell-properties": "tc", "drawing-page-properties": "dp",
                           "table-column-properties": "tc", "table-row-properties": "tc"}.get(ch.tag.split("}")[-1])
                    if key:
                        d.setdefault(key, {}).update({k.split("}")[1] if "}" in k else k: v for k, v in ch.attrib.items()})
                self.s[(st.get(q("style:family")), st.get(q("style:name")))] = d
            for ds in root.iter(q("style:default-style")):
                d = {"gp": {}, "pp": {}, "tp": {}}
                for ch in ds:
                    key = {q("style:graphic-properties"): "gp", q("style:paragraph-properties"): "pp", q("style:text-properties"): "tp"}.get(ch.tag)
                    if key:
                        d[key].update({k.split("}")[1]: v for k, v in ch.attrib.items()})
                self.default[ds.get(q("style:family"))] = d
            for ls in list(root.iter(q("text:list-style"))):
                levels = {}
                for lv in ls:
                    n = int(lv.get(q("text:level"), "1"))
                    props = {k.split("}")[1]: v for k, v in lv.attrib.items()}
                    lp = lv.find(q("style:list-level-properties"))
                    if lp is not None:
                        props.update({k.split("}")[1]: v for k, v in lp.attrib.items()})
                    props["kind"] = lv.tag.split("}")[1]
                    levels[n] = props
                self.lists[ls.get(q("style:name"))] = levels
            for g in root.iter(q("draw:gradient")):
                self.gradients[g.get(q("draw:name"))] = {k.split("}")[1]: v for k, v in g.attrib.items()}
            for g in root.iter(q("draw:fill-image")):
                self.images[g.get(q("draw:name"))] = g.get(q("xlink:href"))
            for pl in root.iter(q("style:page-layout")):
                p = pl.find(q("style:page-layout-properties"))
                if p is not None:
                    self.pagelayout[pl.get(q("style:name"))] = {k.split("}")[1]: v for k, v in p.attrib.items()}
            for mp in root.iter(q("style:master-page")):
                self.masters[mp.get(q("style:name"))] = mp

    def props(self, family, name, group):
        chain, seen = [], 0
        while name and (family, name) in self.s and seen < 12:
            d = self.s[(family, name)]
            chain.append(d.get(group, {}))
            name = d.get("parent")
            seen += 1
        out = dict(self.default.get({"presentation": "graphic", "drawing-page": "graphic"}.get(family, family), {}).get(group, {}))
        for d in reversed(chain):
            out.update(d)
        return out


class Reader:
    def __init__(self, path):
        try:
            self.z = zipfile.ZipFile(str(path))
            self.content = ET.fromstring(self.z.read("content.xml"))
            self.styles_root = ET.fromstring(self.z.read("styles.xml")) if "styles.xml" in self.z.namelist() else ET.Element("x")
        except Exception:  # noqa: BLE001
            raise MediaError("This presentation can't be read. It may be damaged.")
        self.st = Styles([self.styles_root, self.content])

    def image(self, href, el=None):
        if el is not None:
            b = el.find(q("office:binary-data"))
            if b is not None and b.text:
                try:
                    return base64.b64decode(b.text)
                except Exception:  # noqa: BLE001
                    return b""
        if href and not href.startswith("http"):
            try:
                return self.z.read(href.lstrip("./"))
            except KeyError:
                return b""
        return b""

    def deck(self, progress=None):
        deck = Deck()
        pages = list(self.content.iter(q("draw:page")))
        for k, pg in enumerate(pages):
            if progress:
                progress(k / max(1, len(pages)))
            try:
                deck.slides.append(self.slide(pg))
            except Exception:  # noqa: BLE001
                deck.slides.append(Slide())
        if not deck.slides:
            raise MediaError("This presentation has no slides.")
        return deck

    def slide(self, pg):
        mname = pg.get(q("draw:master-page-name"))
        master = self.st.masters.get(mname)
        lay = self.st.pagelayout.get(master.get(q("style:page-layout-name")) if master is not None else "", {})
        sl = Slide(pt(lay.get("page-width"), 720.0), pt(lay.get("page-height"), 405.0))
        # background: the page's own style, else the master page's
        for style_name in (pg.get(q("draw:style-name")), master.get(q("draw:style-name")) if master is not None else None):
            dp = self.st.s.get(("drawing-page", style_name), {}).get("dp") if style_name else None
            if dp:
                f = self.fill_of(dp)
                if f is not None and f != "none":
                    sl.bg = f
                    break
        if master is not None:
            self.shapes(master, sl, master_layer=True)
        self.shapes(pg, sl)
        for sh in sl.shapes:
            if sh.is_title and sh.text and not sl.title:
                sl.title = " ".join("".join(r.text for r in p.runs) for p in sh.text.paras).strip()
        if not sl.title:
            sl.title = pg.get(q("draw:name"), "") if False else sl.title
        return sl

    # ------------------------------------------------------------ shapes
    def fill_of(self, gp):
        mode = gp.get("fill")
        if mode == "none":
            return "none"
        if mode == "solid":
            c = hexcol(gp.get("fill-color"))
            op = float(gp.get("opacity", "100%").rstrip("%")) / 100 if gp.get("opacity") else 1.0
            return Fill("solid", c or "#cccccc", op)
        if mode == "gradient":
            g = self.st.gradients.get(gp.get("fill-gradient-name"))
            if g:
                a, b = hexcol(g.get("start-color")) or "#ffffff", hexcol(g.get("end-color")) or "#000000"
                ang = (90 + float(g.get("angle", "0")) / 10) % 360
                stops = [(0.0, a), (1.0, b)] if g.get("style") != "axial" else [(0.0, b), (0.5, a), (1.0, b)]
                return Fill("grad", a, 1.0, stops, ang)
        if mode == "bitmap":
            href = self.st.images.get(gp.get("fill-image-name"))
            data = self.image(href)
            if data:
                return Fill("image", image=data)
        if mode == "hatch":
            return Fill("solid", hexcol(gp.get("fill-color")) or "#dddddd", 0.4)
        return None

    def line_of(self, gp):
        if gp.get("stroke") in (None, "none"):
            return None
        ln = Line(width=pt(gp.get("stroke-width"), 0.75) or 0.75, color=hexcol(gp.get("stroke-color")) or "#3465a4")
        if gp.get("stroke") == "dash":
            ln.dash = "dash"
        if gp.get("marker-start"):
            ln.head = "arrow"
        if gp.get("marker-end"):
            ln.tail = "arrow"
        return ln

    def shapes(self, parent, sl, master_layer=False, off=(0.0, 0.0)):
        for el in parent:
            tag = el.tag.split("}")[1]
            if tag == "g":
                gx = pt(el.get(q("svg:x")), 0.0) if el.get(q("svg:x")) else 0.0
                self.shapes(el, sl, master_layer, off)
                continue
            if tag not in ("frame", "custom-shape", "rect", "ellipse", "circle", "line", "connector", "polygon", "polyline", "path", "caption", "measure"):
                continue
            if el.tag.split("}")[0] != "{" + NS["draw"]:
                continue
            if master_layer and el.get(q("presentation:class")) in ("title", "outline", "subtitle", "page-number", "date-time", "footer", "header", "notes", "handout"):
                continue
            sh = self.shape(el, tag)
            if sh is not None:
                sl.shapes.append(sh)

    def shape(self, el, tag):
        x, y = pt(el.get(q("svg:x")), 0.0), pt(el.get(q("svg:y")), 0.0)
        w, h = pt(el.get(q("svg:width")), 0.0), pt(el.get(q("svg:height")), 0.0)
        sh = Shape(x=x, y=y, w=w, h=h)
        fam = "presentation" if el.get(q("presentation:style-name")) else "graphic"
        sname = el.get(q("presentation:style-name")) or el.get(q("draw:style-name"))
        gp = self.st.props(fam, sname, "gp") if sname else {}
        tr = el.get(q("draw:transform"))
        if tr:
            m = re.search(r"rotate\s*\(\s*(-?[\d.]+)", tr)
            if m:
                import math
                sh.rot = -math.degrees(float(m.group(1))) % 360
            m = re.search(r"translate\s*\(\s*(-?[\d.]+)(\w*)\s+(-?[\d.]+)(\w*)", tr)
            if m:
                sh.x, sh.y = pt(m.group(1) + m.group(2), 0.0), pt(m.group(3) + m.group(4), 0.0)
        cls = el.get(q("presentation:class"))
        if tag == "frame":
            img = el.find(q("draw:image"))
            tbl = el.find(".//" + q("table:table"))
            box = el.find(q("draw:text-box"))
            if tbl is not None:
                sh.kind, sh.table = "table", self.table(tbl, w)
                return sh
            if img is not None:
                data = self.image(img.get(q("xlink:href")), img)
                if not data:
                    return None
                sh.kind, sh.pic = "pic", data
                ln = self.line_of(gp)
                sh.line = ln
                return sh
            if el.find(q("draw:object")) is not None or el.find(q("draw:plugin")) is not None:
                sh.kind, sh.note = "rect", "chart" if el.find(q("draw:object")) is not None else "object"
                return sh
            if box is None:
                return None
            sh.kind = "rect"
            sh.fill = None
            f = self.fill_of(gp)
            sh.fill = None if f == "none" else f
            sh.line = self.line_of(gp)
            sh.text = self.text(box, gp, cls)
            sh.is_title = cls == "title"
            return sh
        if tag in ("line", "connector"):
            x1, y1 = pt(el.get(q("svg:x1")), 0.0), pt(el.get(q("svg:y1")), 0.0)
            x2, y2 = pt(el.get(q("svg:x2")), 0.0), pt(el.get(q("svg:y2")), 0.0)
            sh.kind = "line"
            sh.x, sh.y, sh.w, sh.h = min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1)
            sh.flip_h, sh.flip_v = x2 < x1, y2 < y1
            sh.line = self.line_of(gp) or Line()
            return sh
        if tag in ("polygon", "polyline", "path"):
            vb = [float(v) for v in (el.get(q("svg:viewBox")) or "0 0 1 1").split()]
            sh.kind = "path"
            cmds = []
            if tag == "path":
                cmds = self.svg_path(el.get(q("svg:d"), ""))
            else:
                pts = [tuple(map(float, p.split(","))) for p in (el.get(q("draw:points")) or "").split() if "," in p]
                for i, (px, py) in enumerate(pts):
                    cmds.append(("M" if i == 0 else "L", px, py))
                if tag == "polygon":
                    cmds.append(("Z",))
            fillmode = self.fill_of(gp)
            if tag == "polyline" or fillmode == "none":
                cmds.append(("N",))
            sh.path = [(vb[2] or 1, vb[3] or 1, cmds)]
            sh.fill = None if fillmode in (None, "none") else fillmode
            sh.line = self.line_of(gp)
            return sh
        # rect / ellipse / custom-shape / caption
        if tag == "custom-shape":
            eg = el.find(q("draw:enhanced-geometry"))
            t = (eg.get(q("draw:type")) or "rectangle") if eg is not None else "rectangle"
            sh.kind = KINDS.get(t, t[6:] if t.startswith("ooxml-") else "rect")
        else:
            sh.kind = {"ellipse": "ellipse", "circle": "ellipse"}.get(tag, "roundRect" if el.get(q("draw:corner-radius")) else "rect")
            if sh.kind == "roundRect":
                r = pt(el.get(q("draw:corner-radius")), 0.0)
                sh.adj = min(0.5, r / max(1.0, min(w, h)))
        f = self.fill_of(gp)
        sh.fill = None if f in (None, "none") else f
        sh.line = self.line_of(gp)
        sh.text = self.text(el, gp, cls)
        return sh

    def svg_path(self, d):
        cmds, cur = [], (0.0, 0.0)
        toks = re.findall(r"[MmLlCcZzHhVv]|-?[\d.]+", d)
        i, op = 0, None

        def num(n):
            nonlocal i
            vals = [float(v) for v in toks[i:i + n]]
            i += n
            return vals
        while i < len(toks):
            if re.fullmatch(r"[A-Za-z]", toks[i]):
                op = toks[i]
                i += 1
                if op in "Zz":
                    cmds.append(("Z",))
                    continue
            if op in "Mm":
                x, y = num(2)
                if op == "m":
                    x, y = cur[0] + x, cur[1] + y
                cmds.append(("M", x, y))
                cur = (x, y)
                op = "L" if op == "M" else "l"
            elif op in "Ll":
                x, y = num(2)
                if op == "l":
                    x, y = cur[0] + x, cur[1] + y
                cmds.append(("L", x, y))
                cur = (x, y)
            elif op in "Hh":
                (x,) = num(1)
                x = x if op == "H" else cur[0] + x
                cmds.append(("L", x, cur[1]))
                cur = (x, cur[1])
            elif op in "Vv":
                (y,) = num(1)
                y = y if op == "V" else cur[1] + y
                cmds.append(("L", cur[0], y))
                cur = (cur[0], y)
            elif op in "Cc":
                v = num(6)
                if op == "c":
                    v = [v[0] + cur[0], v[1] + cur[1], v[2] + cur[0], v[3] + cur[1], v[4] + cur[0], v[5] + cur[1]]
                cmds.append(("C",) + tuple(v))
                cur = (v[4], v[5])
            else:
                break
        return cmds

    # ------------------------------------------------------------ text
    def text(self, el, gp, cls=None):
        tb = TextBody()
        tb.inset = (pt(gp.get("padding-left"), 7.2), pt(gp.get("padding-top"), 3.6), pt(gp.get("padding-right"), 7.2), pt(gp.get("padding-bottom"), 3.6))
        if gp.get("padding") is not None:
            p = pt(gp.get("padding"), 3.6)
            tb.inset = (p, p, p, p)
        tb.anchor = {"middle": "ctr", "bottom": "b"}.get(gp.get("textarea-vertical-align"), "t")
        tb.wrap = gp.get("wrap-option") != "no-wrap"
        default_size = 18.0
        anyt = False
        for node, level, lstyle in self.paragraph_nodes(el, 1, None):
            tag = node.tag.split("}")[1]
            pname = node.get(q("text:style-name"))
            pp = self.st.props("paragraph", pname, "pp") if pname else {}
            tp_base = self.st.props("paragraph", pname, "tp") if pname else {}
            para = Para(level=level - 1)
            para.algn = {"center": "c", "end": "r", "right": "r", "justify": "j"}.get(pp.get("text-align"), "l")
            para.before, para.after = pt(pp.get("margin-top"), 0.0), pt(pp.get("margin-bottom"), 0.0)
            lh = pp.get("line-height")
            if lh and lh.endswith("%"):
                para.line = float(lh[:-1]) / 100
            ml = pt(pp.get("margin-left"), 0.0)
            ind = pt(pp.get("text-indent"), 0.0)
            if lstyle is not None:
                lv = self.st.lists.get(lstyle, {}).get(level) or {}
                if lv:
                    para.marl = (pt(lv.get("space-before"), 0.0) or 0.0) + (pt(lv.get("min-label-width"), 0.0) or 0.0)
                    para.indent = -(pt(lv.get("min-label-width"), 0.0) or 0.0)
                    if lv.get("kind") == "list-level-style-bullet":
                        para.bullet = ("char", lv.get("bullet-char", "•"))
                    elif lv.get("kind") == "list-level-style-number":
                        fmt = {"1": "arabicPeriod", "a": "alphaLcPeriod", "A": "alphaUcPeriod", "i": "romanLcPeriod", "I": "romanUcPeriod"}.get(lv.get("num-format"), "arabicPeriod")
                        para.bullet = ("num", fmt, int(lv.get("start-value", "1")))
                    if lv.get("list-level-position-and-space-mode") == "label-alignment" or lv.get("list-level-position-and-space-mode") is None:
                        lap = lv.get("margin-left")
                        if lap:
                            para.marl = pt(lap, 0.0)
                            para.indent = pt(lv.get("text-indent"), 0.0)
            else:
                para.marl, para.indent = ml, ind
            self.runs(node, tp_base, para, default_size)
            if any(r.text.strip() for r in para.runs):
                anyt = True
            tb.paras.append(para)
        return tb if anyt else None

    def paragraph_nodes(self, parent, level, lstyle):
        for ch in parent:
            tag = ch.tag.split("}")[1]
            if tag in ("p", "h"):
                yield ch, level, lstyle
            elif tag == "list":
                ls = ch.get(q("text:style-name")) or lstyle
                for item in ch:
                    if item.tag == q("text:list-item") or item.tag == q("text:list-header"):
                        yield from self.paragraph_nodes(item, level + (1 if parent.tag == q("text:list-item") or parent.tag == q("text:list-header") else 0), ls)
            elif tag in ("text-box", "frame"):
                continue

    def runs(self, node, base_tp, para, default_size, extra=None):
        def make(text, tp):
            r = Run(text)
            size = tp.get("font-size")
            r.size = pt(size, default_size) if size and not size.endswith("%") else (default_size * float(size[:-1]) / 100 if size else default_size)
            r.b = tp.get("font-weight") in ("bold", "700")
            r.i = tp.get("font-style") == "italic"
            r.u = tp.get("text-underline-style") not in (None, "none")
            r.s = tp.get("text-line-through-style") not in (None, "none")
            r.color = hexcol(tp.get("color")) or "#000000"
            r.font = (tp.get("font-name") or tp.get("font-family") or "").strip("'\"")
            tpos = tp.get("text-position", "")
            if tpos.startswith(("super", "sub")):
                r.base = 30 if tpos.startswith("super") else -25
            elif tpos and tpos[0] in "-0123456789":
                v = int(float(tpos.split("%")[0]))
                r.base = 30 if v > 0 else -25 if v < 0 else 0
            r.caps = tp.get("text-transform") == "uppercase"
            return r

        def walk(el, tp, link=""):
            if el.text:
                r = make(el.text, tp)
                r.link = link
                para.runs.append(r)
            for ch in el:
                tag = ch.tag.split("}")[1]
                if tag == "span":
                    sn = ch.get(q("text:style-name"))
                    t2 = dict(tp)
                    t2.update(self.st.props("text", sn, "tp") if sn else {})
                    walk(ch, t2, link)
                elif tag == "a":
                    walk(ch, tp, ch.get(q("xlink:href"), ""))
                elif tag == "s":
                    r = make(" " * int(ch.get(q("text:c"), "1")), tp)
                    para.runs.append(r)
                elif tag == "tab":
                    para.runs.append(make("    ", tp))
                elif tag == "line-break":
                    para.runs.append(Run("\n", tp and make("", tp).size or default_size))
                elif tag in ("page-number", "date", "time", "page-count", "title"):
                    para.runs.append(make(ch.text or "", tp))
                if ch.tail:
                    r = make(ch.tail, tp)
                    r.link = link
                    para.runs.append(r)
        tp0 = dict(base_tp)
        walk(node, tp0)

    # ------------------------------------------------------------ tables
    def table(self, tbl, frame_w):
        t = Table()
        for col in tbl.findall(q("table:table-column")):
            n = int(col.get(q("table:number-columns-repeated"), "1"))
            sname = col.get(q("table:style-name"))
            w = pt(self.st.s.get(("table-column", sname), {}).get("tc", {}).get("column-width"), 0.0) if sname else 0.0
            t.cols.extend([w or 60.0] * n)
        for row in tbl.iter(q("table:table-row")):
            rh = pt(self.st.s.get(("table-row", row.get(q("table:style-name"))), {}).get("tc", {}).get("row-height"), 0.0) or 18.0
            dflt = row.get(q("table:default-cell-style-name"))
            rn = int(row.get(q("table:number-rows-repeated"), "1"))
            cells = []
            for ce in row:
                if ce.tag not in (q("table:table-cell"), q("table:covered-table-cell")):
                    continue
                c = Cell()
                c.merged = ce.tag == q("table:covered-table-cell")
                c.span = int(ce.get(q("table:number-columns-spanned"), "1"))
                c.rowspan = int(ce.get(q("table:number-rows-spanned"), "1"))
                sname = ce.get(q("table:style-name")) or dflt
                tc = self.st.props("table-cell", sname, "tc") if sname else {}
                gpc = self.st.props("table-cell", sname, "gp") if sname else {}
                ppc = self.st.props("table-cell", sname, "pp") if sname else {}
                col = hexcol(tc.get("background-color"))
                if col:
                    c.fill = Fill("solid", col, 1.0)
                else:
                    f = self.fill_of(gpc)
                    c.fill = f if isinstance(f, Fill) else None
                tc = {**ppc, **tc}
                bl = []
                for side in ("left", "top", "right", "bottom"):
                    v = tc.get("border-" + side) or tc.get("border")
                    if v and v != "none":
                        parts = v.split()
                        bl.append(Line(width=pt(parts[0], 0.5) or 0.5, color=hexcol(next((p for p in parts if p.startswith("#")), "#000000")) or "#000000"))
                    else:
                        bl.append(None)
                c.borders = tuple(bl)
                tb = TextBody()
                tb.inset = (5.0, 3.0, 5.0, 3.0)
                gp = {"padding-left": "5pt"}
                body = self.text(ce, {}, None)
                if body is not None:
                    body.inset = (5.0, 3.0, 5.0, 3.0)
                c.text = body
                cells.append(c)
            for _ in range(min(rn, 100)):
                t.rows.append((rh, cells))
        return t


def read_odp_slides(path, progress=None):
    return Reader(path).deck(progress)
