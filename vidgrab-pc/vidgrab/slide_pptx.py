"""PowerPoint (.pptx/.pptm/.potx) read into slidemodel: shapes placed in points, with the layout, master and theme
inheritance of fills, lines, fonts, sizes, colours, bullets and spacing worked out."""
import colorsys
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET

from .media import MediaError
from .slidemodel import Cell, Deck, Fill, Line, Para, Run, Shape, Slide, Table, TextBody

NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main", "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
      "rel": "http://schemas.openxmlformats.org/package/2006/relationships"}
EMU = 12700.0


def q(name):
    p, n = name.split(":")
    return "{" + NS[p] + "}" + n


def find(el, path):
    return el.find(path, NS) if el is not None else None


def findall(el, path):
    return el.findall(path, NS) if el is not None else []


PRST_COLORS = {"black": "000000", "white": "FFFFFF", "red": "FF0000", "green": "008000", "blue": "0000FF", "yellow": "FFFF00",
               "gray": "808080", "grey": "808080", "orange": "FFA500", "purple": "800080", "cyan": "00FFFF", "magenta": "FF00FF",
               "dkGray": "A9A9A9", "ltGray": "D3D3D3", "brown": "A52A2A", "pink": "FFC0CB"}
DASH = {"dash": "dash", "sysDash": "dash", "lgDash": "dash", "dashDot": "dashdot", "lgDashDot": "dashdot", "sysDashDot": "dashdot",
        "dot": "dot", "sysDot": "dot", "lgDashDotDot": "dashdot", "sysDashDotDot": "dashdot"}


class Pkg:
    def __init__(self, path):
        try:
            self.z = zipfile.ZipFile(str(path))
        except zipfile.BadZipFile:
            raise MediaError("This presentation can't be read. It may be damaged.")
        self.cache = {}

    def xml(self, name):
        if name not in self.cache:
            try:
                self.cache[name] = ET.fromstring(self.z.read(name))
            except (KeyError, ET.ParseError):
                self.cache[name] = None
        return self.cache[name]

    def rels(self, part):
        d, f = posixpath.split(part)
        root = self.xml(posixpath.join(d, "_rels", f + ".rels"))
        out = {}
        for r in findall(root, "rel:Relationship") if root is not None else []:
            pass
        if root is not None:
            for r in root:
                tgt = r.get("Target", "")
                if r.get("TargetMode") == "External":
                    out[r.get("Id")] = ("ext", tgt, r.get("Type", ""))
                else:
                    out[r.get("Id")] = ("int", posixpath.normpath(posixpath.join(d, tgt)) if not tgt.startswith("/") else tgt.lstrip("/"),
                                        r.get("Type", ""))
        return out

    def blob(self, name):
        try:
            return self.z.read(name)
        except KeyError:
            return b""


class Theme:
    def __init__(self, root):
        self.colors, self.major, self.minor = {}, "", ""
        self.fills, self.lines, self.bgfills = [], [], []
        if root is None:
            return
        cs = find(root, ".//a:clrScheme")
        for ch in cs if cs is not None else []:
            tag = ch.tag.split("}")[1]
            c = ch[0] if len(ch) else None
            if c is not None:
                self.colors[tag] = c.get("val") if c.tag == q("a:srgbClr") else c.get("lastClr") or "000000"
        fs = find(root, ".//a:fontScheme")
        if fs is not None:
            self.major = (find(fs, "a:majorFont/a:latin").get("typeface", "") if find(fs, "a:majorFont/a:latin") is not None else "")
            self.minor = (find(fs, "a:minorFont/a:latin").get("typeface", "") if find(fs, "a:minorFont/a:latin") is not None else "")
        fst = find(root, ".//a:fmtScheme")
        if fst is not None:
            self.fills = list(find(fst, "a:fillStyleLst") if find(fst, "a:fillStyleLst") is not None else [])
            self.lines = list(find(fst, "a:lnStyleLst") if find(fst, "a:lnStyleLst") is not None else [])
            self.bgfills = list(find(fst, "a:bgFillStyleLst") if find(fst, "a:bgFillStyleLst") is not None else [])


def _hsl(rgb):
    r, g, b = (int(rgb[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return colorsys.rgb_to_hls(r, g, b)


def _rgb(h, l, s):
    r, g, b = colorsys.hls_to_rgb(h % 1.0, max(0, min(1, l)), max(0, min(1, s)))
    return "%02X%02X%02X" % (round(r * 255), round(g * 255), round(b * 255))


class Ctx:
    """Colour mapping and fonts of the master/theme a slide sits on."""
    def __init__(self, theme, clrmap):
        self.theme, self.map = theme, clrmap or {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}

    def scheme(self, name, ph=None):
        if name == "phClr" and ph:
            return ph
        name = self.map.get(name, name)
        return "#" + (self.theme.colors.get(name) or {"dk1": "000000", "lt1": "FFFFFF"}.get(name, "000000"))

    def color(self, el, ph=None):
        """a:solidFill-like parent or a colour element itself -> ("#rrggbb", alpha) or None."""
        if el is None:
            return None
        if el.tag.split("}")[1] not in ("srgbClr", "schemeClr", "sysClr", "prstClr", "hslClr", "scrgbClr"):
            el = next((c for c in el if c.tag.split("}")[1] in ("srgbClr", "schemeClr", "sysClr", "prstClr", "hslClr", "scrgbClr")), None)
            if el is None:
                return None
        t = el.tag.split("}")[1]
        if t == "srgbClr":
            base = "#" + el.get("val", "000000")
        elif t == "schemeClr":
            base = self.scheme(el.get("val", "tx1"), ph)
        elif t == "sysClr":
            base = "#" + (el.get("lastClr") or {"windowText": "000000", "window": "FFFFFF"}.get(el.get("val"), "000000"))
        elif t == "prstClr":
            base = "#" + PRST_COLORS.get(el.get("val", "black"), "000000")
        else:
            base = "#000000"
        alpha = 1.0
        hexv = base[1:]
        for m in el:
            tag, val = m.tag.split("}")[1], m.get("val")
            if val is None:
                continue
            v = int(val) / 100000
            if tag in ("lumMod", "lumOff", "satMod", "satOff", "hueOff"):
                h, l, s = _hsl(hexv)
                if tag == "lumMod":
                    l *= v
                elif tag == "lumOff":
                    l += v
                elif tag == "satMod":
                    s *= v
                elif tag == "satOff":
                    s += v
                elif tag == "hueOff":
                    h += int(val) / 21600000
                hexv = _rgb(h, l, s)
            elif tag == "tint":
                hexv = "".join("%02X" % round(255 - (255 - int(hexv[i:i + 2], 16)) * v) for i in (0, 2, 4))
            elif tag == "shade":
                hexv = "".join("%02X" % round(int(hexv[i:i + 2], 16) * v) for i in (0, 2, 4))
            elif tag == "alpha":
                alpha = v
        return "#" + hexv.lower(), alpha

    def fill(self, sp, ph=None, pkg=None, rels=None, part=None):
        """The fill that an spPr / bgPr / tcPr element states: Fill, "none", or None when it says nothing."""
        for ch in sp if sp is not None else []:
            t = ch.tag.split("}")[1]
            if t == "noFill":
                return "none"
            if t == "solidFill":
                c = self.color(ch, ph)
                if c:
                    return Fill("solid", c[0], c[1])
            if t == "gradFill":
                stops = []
                for gs in findall(ch, "a:gsLst/a:gs"):
                    c = self.color(gs, ph)
                    if c:
                        stops.append((int(gs.get("pos", "0")) / 100000, c[0]))
                lin = find(ch, "a:lin")
                ang = int(lin.get("ang", "5400000")) / 60000 if lin is not None else 90.0
                if stops:
                    return Fill("grad", stops[0][1], 1.0, stops, ang)
            if t == "pattFill":
                c = self.color(find(ch, "a:fgClr"), ph)
                if c:
                    return Fill("solid", c[0], 0.6)
            if t == "blipFill" and pkg is not None and rels is not None:
                b = find(ch, "a:blip")
                rid = b.get(q("r:embed")) if b is not None else None
                if rid in rels:
                    return Fill("image", image=pkg.blob(rels[rid][1]))
        return None

    def line(self, ln, ph=None):
        if ln is None:
            return None
        if find(ln, "a:noFill") is not None:
            return "none"
        out = Line(width=int(ln.get("w", "9525")) / EMU)
        sf = find(ln, "a:solidFill")
        if sf is not None:
            c = self.color(sf, ph)
            if c:
                out.color, out.alpha = c
        else:
            g = find(ln, "a:gradFill")
            if g is not None:
                c = self.color(find(g, "a:gsLst/a:gs"), ph)
                if c:
                    out.color = c[0]
        pd = find(ln, "a:prstDash")
        if pd is not None:
            out.dash = DASH.get(pd.get("val"), "")
        he, te = find(ln, "a:headEnd"), find(ln, "a:tailEnd")
        out.head = "" if he is None or he.get("type") in (None, "none") else he.get("type")
        out.tail = "" if te is None or te.get("type") in (None, "none") else te.get("type")
        return out


# ------------------------------------------------------------------ text styles
def lvl_el(lst, n):
    return find(lst, f"a:lvl{n + 1}pPr") if lst is not None else None


class TextCtx:
    """Chain of list-style elements (most specific first) to look sizes, bullets and spacing up in."""
    def __init__(self, chain, ctx, font_color=None, ph_color=None):
        self.chain, self.ctx, self.font_color, self.ph = chain, ctx, font_color, ph_color

    def lvls(self, n):
        return [e for e in (lvl_el(c, n) for c in self.chain) if e is not None]

    def attr(self, own, n, name):
        for e in ([own] if own is not None else []) + self.lvls(n):
            if e.get(name) is not None:
                return e.get(name)
        return None

    def child(self, own, n, tag):
        for e in ([own] if own is not None else []) + self.lvls(n):
            c = find(e, tag)
            if c is not None:
                return c
        return None

    def rattr(self, rpr, n, name):
        if rpr is not None and rpr.get(name) is not None:
            return rpr.get(name)
        for e in self.lvls(n):
            d = find(e, "a:defRPr")
            if d is not None and d.get(name) is not None:
                return d.get(name)
        return None

    def rcolor(self, rpr, n):
        """Run colour: the run itself, the shape's own list style, then the shape style's font colour, then inherited styles."""
        sf = find(rpr, "a:solidFill") if rpr is not None else None
        if sf is not None:
            return self.ctx.color(sf, self.ph)
        if self.chain:
            e = lvl_el(self.chain[0], n)
            d = find(e, "a:defRPr") if e is not None else None
            sf = find(d, "a:solidFill") if d is not None else None
            if sf is not None:
                return self.ctx.color(sf, self.ph)
        if self.font_color:
            return (self.font_color, 1.0)
        for c in self.chain[1:]:
            e = lvl_el(c, n)
            d = find(e, "a:defRPr") if e is not None else None
            sf = find(d, "a:solidFill") if d is not None else None
            if sf is not None:
                return self.ctx.color(sf, self.ph)
        return None

    def rchild(self, rpr, n, tag):
        if rpr is not None:
            c = find(rpr, tag)
            if c is not None:
                return c
        for e in self.lvls(n):
            d = find(e, "a:defRPr")
            c = find(d, tag) if d is not None else None
            if c is not None:
                return c
        return None


def parse_text(txbody, tc, theme, default_color="#000000", bodypr_extra=None):
    """a:txBody -> TextBody (or None when it has no text at all)."""
    if txbody is None:
        return None
    ctx = tc.ctx
    bp = find(txbody, "a:bodyPr")
    tb = TextBody()
    if bp is not None:
        tb.inset = tuple(int(bp.get(k, d)) / EMU for k, d in (("lIns", "91440"), ("tIns", "45720"), ("rIns", "91440"), ("bIns", "45720")))
        tb.anchor = {"ctr": "ctr", "b": "b"}.get(bp.get("anchor"), "t")
        tb.wrap = bp.get("wrap") != "none"
        tb.vert = bp.get("vert", "") if bp.get("vert", "").startswith("vert") else ""
        na = find(bp, "a:normAutofit")
        if na is not None:
            tb.scale = int(na.get("fontScale", "100000")) / 100000
            tb.line_reduce = int(na.get("lnSpcReduction", "0")) / 100000
    anyt = False
    for p in findall(txbody, "a:p"):
        ppr = find(p, "a:pPr")
        n = int(ppr.get("lvl", "0")) if ppr is not None else 0
        para = Para(level=n)
        para.algn = {"ctr": "c", "r": "r", "just": "j", "justLow": "j", "dist": "j"}.get(tc.attr(ppr, n, "algn"), "l")
        para.marl = int(tc.attr(ppr, n, "marL") or 0) / EMU
        para.indent = int(tc.attr(ppr, n, "indent") or 0) / EMU
        ls = tc.child(ppr, n, "a:lnSpc")
        if ls is not None:
            pct, pts = find(ls, "a:spcPct"), find(ls, "a:spcPts")
            if pct is not None:
                para.line = int(pct.get("val", "100000")) / 100000
            elif pts is not None:
                para.line = -int(pts.get("val", "1200")) / 100
        for tag, key in (("a:spcBef", "before"), ("a:spcAft", "after")):
            sp = tc.child(ppr, n, tag)
            if sp is not None:
                pts, pct = find(sp, "a:spcPts"), find(sp, "a:spcPct")
                if pts is not None:
                    setattr(para, key, int(pts.get("val", "0")) / 100)
                elif pct is not None:
                    setattr(para, key, -int(pct.get("val", "0")) / 100000)       # negative: a share of the font size
        # bullets
        bn = tc.child(ppr, n, "a:buNone")
        bc = tc.child(ppr, n, "a:buChar")
        ba = tc.child(ppr, n, "a:buAutoNum")
        # the nearest of the three that is present wins
        order = []
        for e in ([ppr] if ppr is not None else []) + tc.lvls(n):
            for tag, el in (("none", find(e, "a:buNone")), ("char", find(e, "a:buChar")), ("num", find(e, "a:buAutoNum"))):
                if el is not None:
                    order.append((tag, el))
            if order:
                break
        if order and order[0][0] == "char":
            ch = order[0][1].get("char", "•")
            bf = tc.child(ppr, n, "a:buFont")
            if bf is not None and bf.get("typeface", "").lower() in ("wingdings", "wingdings 2", "wingdings 3", "symbol", "webdings"):
                ch = "•"
            para.bullet = ("char", ch)
        elif order and order[0][0] == "num":
            para.bullet = ("num", order[0][1].get("type", "arabicPeriod"), int(order[0][1].get("startAt", "1")))
        bclr = tc.child(ppr, n, "a:buClr")
        if bclr is not None:
            c = ctx.color(bclr, tc.ph)
            if c:
                para.bullet_color = c[0]
        # runs
        first_size = None
        for el in p:
            t = el.tag.split("}")[1]
            if t not in ("r", "br", "fld"):
                continue
            if t == "br":
                para.runs.append(Run("\n", size=first_size or 18.0))
                continue
            rpr = find(el, "a:rPr")
            text = (find(el, "a:t").text or "") if find(el, "a:t") is not None else ""
            sz = tc.rattr(rpr, n, "sz")
            size = (int(sz) / 100 if sz else 18.0) * tb.scale
            first_size = first_size or size
            run = Run(text, size)
            run.b = tc.rattr(rpr, n, "b") in ("1", "true")
            run.i = tc.rattr(rpr, n, "i") in ("1", "true")
            u = tc.rattr(rpr, n, "u")
            run.u = bool(u) and u != "none"
            run.s = tc.rattr(rpr, n, "strike") in ("sngStrike", "dblStrike")
            run.caps = tc.rattr(rpr, n, "cap") == "all"
            bl = tc.rattr(rpr, n, "baseline")
            run.base = int(bl) // 1000 if bl else 0
            col = tc.rcolor(rpr, n)
            run.color = col[0] if col else (tc.font_color or default_color)
            lat = tc.rchild(rpr, n, "a:latin")
            face = lat.get("typeface", "") if lat is not None else ""
            if face == "+mj-lt":
                face = theme.major
            elif face in ("+mn-lt", ""):
                face = theme.minor if face else (theme.minor or "")
            run.font = face
            hl = find(rpr, "a:hlinkClick") if rpr is not None else None
            if hl is not None:
                run.link = hl.get(q("r:id"), "")
            if text:
                anyt = True
            para.runs.append(run)
        epr = find(p, "a:endParaRPr")
        sz = tc.rattr(epr, n, "sz")
        para.end_size = (int(sz) / 100 if sz else (first_size or 18.0)) * tb.scale if sz or not first_size else first_size
        tb.paras.append(para)
    if not tb.paras:
        return None
    return tb if anyt else None


# ------------------------------------------------------------------ the reader
def ph_of(sp):
    ph = find(sp, "p:nvSpPr/p:nvPr/p:ph")
    if ph is None:
        return None
    return {"type": ph.get("type", "body" if ph.get("idx") else "body"), "idx": ph.get("idx")}


def ph_match(tree, ph):
    """The placeholder shape of a layout/master tree that a slide placeholder inherits from."""
    if tree is None or ph is None:
        return None
    sps = list(tree.iter(q("p:sp")))
    norm = {"ctrTitle": "title", "subTitle": "body", "obj": "body", "tbl": "body", "chart": "body", "pic": "body"}
    want_t = norm.get(ph["type"], ph["type"])
    if ph["idx"] is not None:
        for sp in sps:
            p2 = find(sp, "p:nvSpPr/p:nvPr/p:ph")
            if p2 is not None and p2.get("idx") == ph["idx"]:
                return sp
    for sp in sps:
        p2 = find(sp, "p:nvSpPr/p:nvPr/p:ph")
        if p2 is not None and norm.get(p2.get("type", "body"), p2.get("type", "body")) == want_t:
            return sp
    return None


def xfrm_of(sp):
    x = find(sp, "p:spPr/a:xfrm")
    if x is None:
        x = find(sp, "p:grpSpPr/a:xfrm")
    if x is None:
        x = find(sp, "p:xfrm")
    return x


class Reader:
    def __init__(self, path):
        self.pkg = Pkg(path)
        pres = self.pkg.xml("ppt/presentation.xml")
        if pres is None:
            raise MediaError("This is not a PowerPoint presentation.")
        self.pres = pres
        sz = find(pres, "p:sldSz")
        self.w = int(sz.get("cx", "9144000")) / EMU if sz is not None else 720.0
        self.h = int(sz.get("cy", "6858000")) / EMU if sz is not None else 540.0
        self.default_style = find(pres, "p:defaultTextStyle")
        self.rels = self.pkg.rels("ppt/presentation.xml")
        self.table_styles = {}
        ts = self.pkg.xml("ppt/tableStyles.xml")
        for st in ts if ts is not None else []:
            self.table_styles[st.get("styleId")] = st
        self._theme_cache = {}
        if "{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}" not in self.table_styles:
            self.table_styles["{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}"] = ET.fromstring(MEDIUM2_ACCENT1)

    def theme_for(self, master_part):
        if master_part not in self._theme_cache:
            rels = self.pkg.rels(master_part)
            th = next((v[1] for v in rels.values() if v[2].endswith("/theme")), None)
            self._theme_cache[master_part] = Theme(self.pkg.xml(th) if th else None)
        return self._theme_cache[master_part]

    def deck(self, progress=None):
        deck = Deck()
        ids = findall(self.pres, "p:sldIdLst/p:sldId")
        for k, sid in enumerate(ids):
            rid = sid.get(q("r:id"))
            if rid not in self.rels:
                continue
            if progress:
                progress(k / max(1, len(ids)))
            try:
                deck.slides.append(self.slide(self.rels[rid][1]))
            except Exception:  # noqa: BLE001 - one odd slide must not hide the rest
                s = Slide(self.w, self.h)
                deck.slides.append(s)
        if not deck.slides:
            raise MediaError("This presentation has no slides.")
        return deck

    # ---------------------------------------------------------------- one slide
    def slide(self, part):
        root = self.pkg.xml(part)
        rels = self.pkg.rels(part)
        layout_part = next((v[1] for v in rels.values() if v[2].endswith("/slideLayout")), None)
        layout = self.pkg.xml(layout_part) if layout_part else None
        lrels = self.pkg.rels(layout_part) if layout_part else {}
        master_part = next((v[1] for v in lrels.values() if v[2].endswith("/slideMaster")), None)
        master = self.pkg.xml(master_part) if master_part else None
        mrels = self.pkg.rels(master_part) if master_part else {}
        theme = self.theme_for(master_part) if master_part else Theme(None)
        cm = find(master, "p:clrMap")
        ctx = Ctx(theme, dict(cm.attrib) if cm is not None else None)
        sl = Slide(self.w, self.h)
        # background: slide, else layout, else master
        for rt, rl, pt in ((root, rels, part), (layout, lrels, layout_part), (master, mrels, master_part)):
            bg = find(rt, "p:cSld/p:bg") if rt is not None else None
            if bg is None:
                continue
            f = ctx.fill(find(bg, "p:bgPr"), pkg=self.pkg, rels=rl, part=pt)
            if f is None:
                ref = find(bg, "p:bgRef")
                if ref is not None:
                    idx = int(ref.get("idx", "1001"))
                    c = ctx.color(ref)
                    k = idx - 1001 if idx >= 1001 else idx - 1
                    lst = theme.bgfills if idx >= 1001 else theme.fills
                    st = lst[k] if 0 <= k < len(lst) else None
                    f = ctx.fill(_wrap(st), ph=c[0] if c else None) if st is not None else None
                    if f is None and c:
                        f = Fill("solid", c[0], 1.0)
            if f == "none":
                f = None
            if f is not None:
                sl.bg = f
                break
        # master and layout decoration (shapes that are not placeholders), then the slide itself
        show_master = (root.get("showMasterSp", "1") != "0") if root is not None else True
        lshow = (layout.get("showMasterSp", "1") != "0") if layout is not None else True
        if master is not None and show_master and lshow:
            self.walk(find(master, "p:cSld/p:spTree"), sl, ctx, None, master, mrels, master_part, theme, deco=True, layout=None, mtree=master)
        if layout is not None and show_master:
            self.walk(find(layout, "p:cSld/p:spTree"), sl, ctx, None, master, lrels, layout_part, theme, deco=True, layout=None, mtree=master)
        self.walk(find(root, "p:cSld/p:spTree"), sl, ctx, None, master, rels, part, theme, deco=False, layout=layout, mtree=master)
        for sh in sl.shapes:
            if sh.text and not sl.title and sh.is_title:
                sl.title = " ".join("".join(r.text for r in p.runs) for p in sh.text.paras).strip()
        return sl

    def walk(self, tree, sl, ctx, xf, master, rels, part, theme, deco, layout, mtree):
        """Shapes of a spTree into sl.shapes; xf maps this tree's EMU coordinates to the slide (groups)."""
        if tree is None:
            return
        for el in tree:
            t = el.tag.split("}")[1]
            if t == "AlternateContent":
                fb = find(el, "mc:Fallback")
                ch = find(el, "mc:Choice")
                src = fb if fb is not None and len(fb) else ch
                tmp = ET.Element(q("p:spTree"))
                if src is not None:
                    tmp.extend(list(src))
                self.walk(tmp, sl, ctx, xf, master, rels, part, theme, deco, layout, mtree)
                continue
            if t not in ("sp", "pic", "graphicFrame", "grpSp", "cxnSp"):
                continue
            if t == "sp" and deco and find(el, "p:nvSpPr/p:nvPr/p:ph") is not None:
                continue                                   # placeholders of masters/layouts are only models
            if el.get("hidden") == "1" or find(el, "p:nvSpPr/p:cNvPr") is not None and find(el, "p:nvSpPr/p:cNvPr").get("hidden") == "1":
                continue
            if t == "grpSp":
                gx = find(el, "p:grpSpPr/a:xfrm")
                sub = xf
                if gx is not None:
                    off, ext = find(gx, "a:off"), find(gx, "a:ext")
                    co, ce = find(gx, "a:chOff"), find(gx, "a:chExt")
                    if off is not None and ext is not None and co is not None and ce is not None:
                        ox, oy, ex, ey = (int(off.get("x")), int(off.get("y")), int(ext.get("cx")), int(ext.get("cy")))
                        cx0, cy0, cex, cey = (int(co.get("x")), int(co.get("y")), int(ce.get("cx")) or 1, int(ce.get("cy")) or 1)
                        sx, sy = ex / cex, ey / cey
                        base = xf or (1.0, 1.0, 0.0, 0.0)
                        # point in child space -> group space -> slide space
                        sub = (base[0] * sx, base[1] * sy, base[2] + base[0] * (ox - cx0 * sx), base[3] + base[1] * (oy - cy0 * sy))
                self.walk(el, sl, ctx, sub, master, rels, part, theme, deco, layout, mtree)
                continue
            sh = self.shape(el, t, sl, ctx, xf, master, rels, part, theme, layout, mtree)
            if sh is not None:
                sl.shapes.append(sh)

    def geometry(self, el, xf, layout, mtree):
        x = xfrm_of(el)
        if x is None and el.tag == q("p:sp"):
            ph = ph_of(el)
            for tree in (layout, mtree):
                m = ph_match(tree, ph)
                if m is not None and xfrm_of(m) is not None:
                    x = xfrm_of(m)
                    break
        if x is None:
            return None
        off, ext = find(x, "a:off"), find(x, "a:ext")
        if off is None or ext is None:
            return None
        ox, oy, cx, cy = int(off.get("x")), int(off.get("y")), int(ext.get("cx")), int(ext.get("cy"))
        sx, sy, tx, ty = xf or (1.0, 1.0, 0.0, 0.0)
        return ((tx + ox * sx) / EMU, (ty + oy * sy) / EMU, cx * sx / EMU, cy * sy / EMU,
                int(x.get("rot", "0")) / 60000, x.get("flipH") == "1", x.get("flipV") == "1")

    def shape(self, el, t, sl, ctx, xf, master, rels, part, theme, layout, mtree):
        g = self.geometry(el, xf, layout, mtree)
        if g is None:
            return None
        sh = Shape(x=g[0], y=g[1], w=g[2], h=g[3], rot=g[4], flip_h=g[5], flip_v=g[6])
        style = find(el, "p:style")
        if t == "pic":
            blip = find(el, "p:blipFill/a:blip")
            rid = blip.get(q("r:embed")) if blip is not None else None
            sh.kind = "pic"
            sh.pic = self.pkg.blob(rels[rid][1]) if rid in rels else b""
            sr = find(el, "p:blipFill/a:srcRect")
            if sr is not None:
                sh.crop = tuple(int(sr.get(k, "0")) / 100000 for k in ("l", "t", "r", "b"))
            sh.line = self.line_of(el, style, ctx, theme)
            return sh
        if t == "graphicFrame":
            gd = find(el, "a:graphic/a:graphicData")
            uri = gd.get("uri", "") if gd is not None else ""
            tbl = find(gd, "a:tbl") if gd is not None else None
            if tbl is not None:
                sh.kind = "table"
                sh.table = self.table(tbl, ctx, theme, g, rels, part)
                return sh
            sh.kind = "rect"
            sh.note = "chart" if "chart" in uri else "diagram" if "diagram" in uri else "object"
            return sh
        # sp / cxnSp
        sp = find(el, "p:spPr")
        geom = find(sp, "a:prstGeom")
        cust = find(sp, "a:custGeom")
        sh.kind = geom.get("prst", "rect") if geom is not None else ("path" if cust is not None else "rect")
        if t == "cxnSp" and geom is None and cust is None:
            sh.kind = "line"
        av = find(geom, "a:avLst/a:gd") if geom is not None else None
        if av is not None and av.get("fmla", "").startswith("val "):
            try:
                sh.adj = int(av.get("fmla").split()[1]) / 100000
            except ValueError:
                pass
        if cust is not None:
            sh.path = self.cust_path(cust)
        ph = None
        if style is not None:
            fr = find(style, "a:fillRef")
            if fr is not None:
                c = ctx.color(fr)
                ph = c[0] if c else None
        # fill: own spPr, else style
        f = ctx.fill(sp, ph, self.pkg, rels, part)
        if f is None and style is not None:
            fr = find(style, "a:fillRef")
            idx = int(fr.get("idx", "0")) if fr is not None else 0
            if idx == 0:
                f = None
            else:
                st = theme.fills[idx - 1] if 0 < idx <= len(theme.fills) else None
                if st is not None and ph is not None:
                    f = ctx.fill(_wrap(st), ph)
                if f is None and ph:
                    f = Fill("solid", ph, 1.0)
        sh.fill = None if f == "none" else f
        sh.line = self.line_of(el, style, ctx, theme)
        tx = find(el, "p:txBody")
        if tx is not None:
            phi = ph_of(el)
            chain = [find(tx, "a:lstStyle")]
            for tree in (layout, mtree):
                m = ph_match(tree, phi)
                if m is not None:
                    chain.append(find(m, "p:txBody/a:lstStyle"))
            ts = find(master, "p:txStyles")
            kind = "otherStyle"
            if phi is not None:
                kind = "titleStyle" if phi["type"] in ("title", "ctrTitle") else "bodyStyle" if phi["type"] in ("body", "subTitle", "obj") else "otherStyle"
            chain.append(find(ts, f"p:{kind}"))
            chain.append(self.default_style)
            fc = None
            if style is not None:
                fr = find(style, "a:fontRef")
                c = ctx.color(fr) if fr is not None else None
                fc = c[0] if c else None
            tc = TextCtx([c for c in chain if c is not None], ctx, fc, ph)
            tcolor = "#000000"
            tcolor = ctx.scheme("tx1")
            sh.text = parse_text(tx, tc, theme, tcolor)
            if sh.text is not None and phi is not None and phi["type"] in ("title", "ctrTitle"):
                sh.is_title = True
            # body properties inherited from the layout/master placeholder (anchor, insets)
            bp = find(tx, "a:bodyPr")
            if sh.text is not None and phi is not None:
                for tree in (layout, mtree):
                    m = ph_match(tree, phi)
                    mb = find(m, "p:txBody/a:bodyPr") if m is not None else None
                    if mb is not None:
                        if bp is None or bp.get("anchor") is None:
                            sh.text.anchor = {"ctr": "ctr", "b": "b"}.get(mb.get("anchor"), "t")
                        if bp is None or all(bp.get(k) is None for k in ("lIns", "tIns", "rIns", "bIns")):
                            sh.text.inset = tuple(int(mb.get(k, d)) / EMU for k, d in (("lIns", "91440"), ("tIns", "45720"), ("rIns", "91440"), ("bIns", "45720")))
                        break
        return sh

    def line_of(self, el, style, ctx, theme):
        sp = find(el, "p:spPr")
        ln = find(sp, "a:ln")
        ph = None
        ref = find(style, "a:lnRef") if style is not None else None
        if ref is not None:
            c = ctx.color(ref)
            ph = c[0] if c else None
        own = ctx.line(ln, ph)
        if own == "none":
            return None
        if own is not None and (find(ln, "a:solidFill") is not None or find(ln, "a:gradFill") is not None):
            return own
        if ref is not None and int(ref.get("idx", "0")) > 0:
            idx = int(ref.get("idx"))
            st = theme.lines[idx - 1] if 0 < idx <= len(theme.lines) else None
            base = ctx.line(st, ph) if st is not None else Line()
            if base == "none" or base is None:
                base = Line()
            if ph and not (st is not None and find(st, "a:solidFill") is not None and find(st, "a:solidFill")[0].get("val") != "phClr"):
                base.color = ph
            if own is not None:
                base.width = own.width if ln.get("w") else base.width
                base.dash, base.head, base.tail = own.dash or base.dash, own.head, own.tail
            return base
        return own if own is not None and ln is not None and ln.get("w") and find(ln, "a:solidFill") is not None else None

    def cust_path(self, cust):
        out = []
        for path in findall(cust, "a:pathLst/a:path"):
            w, h = int(path.get("w", "0")) or 1, int(path.get("h", "0")) or 1
            cmds = []
            cur = (0, 0)
            for c in path:
                t = c.tag.split("}")[1]
                pts = [(int(pt.get("x")), int(pt.get("y"))) for pt in findall(c, "a:pt")]
                if t == "moveTo" and pts:
                    cmds.append(("M",) + pts[0])
                    cur = pts[0]
                elif t == "lnTo" and pts:
                    cmds.append(("L",) + pts[0])
                    cur = pts[0]
                elif t == "cubicBezTo" and len(pts) == 3:
                    cmds.append(("C", pts[0][0], pts[0][1], pts[1][0], pts[1][1], pts[2][0], pts[2][1]))
                    cur = pts[2]
                elif t == "quadBezTo" and len(pts) == 2:
                    (x0, y0), (x1, y1), (x2, y2) = cur, pts[0], pts[1]
                    cmds.append(("C", x0 + 2 * (x1 - x0) / 3, y0 + 2 * (y1 - y0) / 3, x2 + 2 * (x1 - x2) / 3, y2 + 2 * (y1 - y2) / 3, x2, y2))
                    cur = pts[1]
                elif t == "arcTo":
                    import math
                    wr, hr = int(c.get("wR", "0")), int(c.get("hR", "0"))
                    st, sw = int(c.get("stAng", "0")) / 60000, int(c.get("swAng", "0")) / 60000
                    if wr and hr:
                        cx = cur[0] - wr * math.cos(math.radians(st))
                        cy = cur[1] - hr * math.sin(math.radians(st))
                        n = max(2, int(abs(sw) / 15))
                        for k in range(1, n + 1):
                            a = math.radians(st + sw * k / n)
                            cmds.append(("L", cx + wr * math.cos(a), cy + hr * math.sin(a)))
                        cur = (cmds[-1][1], cmds[-1][2])
                elif t == "close":
                    cmds.append(("Z",))
            if path.get("fill") == "none":
                cmds.append(("N",))
            out.append((w, h, cmds))
        return out

    def table(self, tbl, ctx, theme, g, rels, part):
        t = Table()
        t.cols = [int(c.get("w", "0")) / EMU for c in findall(tbl, "a:tblGrid/a:gridCol")]
        pr = find(tbl, "a:tblPr")
        flags = {k: (pr.get(k) == "1") if pr is not None else False for k in ("firstRow", "lastRow", "firstCol", "lastCol", "bandRow", "bandCol")}
        sid = find(pr, "a:tableStyleId")
        style = self.table_styles.get(sid.text if sid is not None else None)
        rows = findall(tbl, "a:tr")
        nrows = len(rows)
        for ri, tr in enumerate(rows):
            cells = []
            for ci, tc in enumerate(findall(tr, "a:tc")):
                cell = Cell()
                cell.span = int(tc.get("gridSpan", "1"))
                cell.rowspan = int(tc.get("rowSpan", "1"))
                cell.merged = tc.get("hMerge") == "1" or tc.get("vMerge") == "1"
                tcpr = find(tc, "a:tcPr")
                part_names = ["wholeTbl"]
                if flags["bandRow"]:
                    part_names.append("band1H" if (ri - (1 if flags["firstRow"] else 0)) % 2 == 0 else "band2H")
                if flags["bandCol"]:
                    part_names.append("band1V" if ci % 2 == 0 else "band2V")
                if flags["firstCol"] and ci == 0:
                    part_names.append("firstCol")
                if flags["lastCol"] and ci == len(t.cols) - 1:
                    part_names.append("lastCol")
                if flags["firstRow"] and ri == 0:
                    part_names.append("firstRow")
                if flags["lastRow"] and ri == nrows - 1:
                    part_names.append("lastRow")
                fill, color, bold = None, None, False
                borders = [None, None, None, None]
                for pn in part_names:
                    ps = find(style, f"a:{pn}") if style is not None else None
                    if ps is None:
                        continue
                    f = ctx.fill(find(ps, "a:tcStyle/a:fill"))
                    if f is not None:
                        fill = None if f == "none" else f
                    ts = find(ps, "a:tcTxStyle")
                    if ts is not None:
                        c = ctx.color(ts)
                        if c:
                            color = c[0]
                        if ts.get("b") == "on":
                            bold = True
                    bd = find(ps, "a:tcStyle/a:tcBdr")
                    if bd is not None:
                        for k, side in enumerate(("left", "top", "right", "bottom")):
                            ln = find(bd, f"a:{side}/a:ln")
                            if ln is None:
                                inside = "insideV" if side in ("left", "right") else "insideH"
                                edge = (ci == 0 and side == "left") or (ri == 0 and side == "top") or (ci == len(t.cols) - 1 and side == "right") or (ri == nrows - 1 and side == "bottom")
                                if not edge:
                                    ln = find(bd, f"a:{inside}/a:ln")
                            if ln is not None:
                                lo = ctx.line(ln)
                                borders[k] = None if lo == "none" else lo
                if tcpr is not None:
                    f = ctx.fill(tcpr, None, self.pkg, rels, part)
                    if f is not None:
                        fill = None if f == "none" else f
                    for k, tag in enumerate(("lnL", "lnT", "lnR", "lnB")):
                        ln = find(tcpr, f"a:{tag}")
                        if ln is not None:
                            lo = ctx.line(ln)
                            borders[k] = None if lo == "none" else lo
                cell.fill = fill
                cell.borders = tuple(borders)
                tx = find(tc, "a:txBody")
                tcx = TextCtx([c for c in (find(tx, "a:lstStyle") if tx is not None else None, self.default_style) if c is not None], ctx, color)
                body = parse_text(tx, tcx, theme, color or ctx.scheme("tx1"))
                if body is not None:
                    if bold:
                        for p in body.paras:
                            for r in p.runs:
                                r.b = r.b or bold
                    m = tuple(int(tcpr.get(k, d)) / EMU if tcpr is not None else int(d) / EMU
                              for k, d in (("marL", "91440"), ("marT", "45720"), ("marR", "91440"), ("marB", "45720")))
                    body.inset = m
                    body.anchor = {"ctr": "ctr", "b": "b"}.get(tcpr.get("anchor") if tcpr is not None else None, "t")
                cell.text = body
                if body is None and tx is not None:
                    pass
                cells.append(cell)
            t.rows.append((int(tr.get("h", "0")) / EMU, cells))
        return t


MEDIUM2_ACCENT1 = """<a:tblStyle xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" styleId="{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}">
<a:wholeTbl><a:tcTxStyle><a:schemeClr val="dk1"/></a:tcTxStyle><a:tcStyle><a:tcBdr>
<a:left><a:ln w="12700"><a:solidFill><a:schemeClr val="lt1"/></a:solidFill></a:ln></a:left><a:right><a:ln w="12700"><a:solidFill><a:schemeClr val="lt1"/></a:solidFill></a:ln></a:right>
<a:top><a:ln w="12700"><a:solidFill><a:schemeClr val="lt1"/></a:solidFill></a:ln></a:top><a:bottom><a:ln w="12700"><a:solidFill><a:schemeClr val="lt1"/></a:solidFill></a:ln></a:bottom>
<a:insideH><a:ln w="12700"><a:solidFill><a:schemeClr val="lt1"/></a:solidFill></a:ln></a:insideH><a:insideV><a:ln w="12700"><a:solidFill><a:schemeClr val="lt1"/></a:solidFill></a:ln></a:insideV>
</a:tcBdr><a:fill><a:solidFill><a:schemeClr val="accent1"><a:tint val="20000"/></a:schemeClr></a:solidFill></a:fill></a:tcStyle></a:wholeTbl>
<a:band1H><a:tcStyle><a:tcBdr/><a:fill><a:solidFill><a:schemeClr val="accent1"><a:tint val="40000"/></a:schemeClr></a:solidFill></a:fill></a:tcStyle></a:band1H>
<a:band2H><a:tcStyle><a:tcBdr/></a:tcStyle></a:band2H>
<a:firstRow><a:tcTxStyle b="on"><a:schemeClr val="lt1"/></a:tcTxStyle><a:tcStyle><a:tcBdr><a:bottom><a:ln w="38100"><a:solidFill><a:schemeClr val="lt1"/></a:solidFill></a:ln></a:bottom></a:tcBdr><a:fill><a:solidFill><a:schemeClr val="accent1"/></a:solidFill></a:fill></a:tcStyle></a:firstRow>
<a:firstCol><a:tcTxStyle b="on"><a:schemeClr val="lt1"/></a:tcTxStyle><a:tcStyle><a:tcBdr/><a:fill><a:solidFill><a:schemeClr val="accent1"/></a:solidFill></a:fill></a:tcStyle></a:firstCol>
</a:tblStyle>"""


def _wrap(st):
    root = ET.Element(q("a:fillStyle"))
    root.append(st)
    return root


def read_pptx_slides(path, progress=None):
    return Reader(path).deck(progress)
