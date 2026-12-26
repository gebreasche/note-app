"""Faithful view of a Word document: reads the DOCX's real formatting (page size and margins, fonts, colours, spacing,
indents, numbering, tables with borders and shading, picture sizes, headers and footers with page numbers) and draws it as
real pages in a PDF, so it opens looking like it does in Word. Reads the file's XML itself; no outside program."""
import html as _html
import io
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET

from .docread_ooxml import A, HIGHLIGHTS, PKG, R, W, _open_zip, _rels, _xml
from .docmodel import clean, make_image
from .fonts import FontBook
from .pagednotes import draw_paged, notes_html
from .media import MediaError

WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
EMU_PT = 12700.0
MAX_IMAGE_BYTES = 25_000_000
THEME_NAMES = {"text1": "dk1", "background1": "lt1", "text2": "dk2", "background2": "lt2", "hyperlink": "hlink",
               "followedHyperlink": "folHlink", "dark1": "dk1", "light1": "lt1", "dark2": "dk2", "light2": "lt2"}
BULLET_MAP = {"\uf0b7": "•", "\uf0a7": "▪", "\uf0d8": "➢", "\uf0fc": "✓", "\uf076": "❖", "\uf0a8": "◻", "\uf06e": "■", "o": "○"}


def _v(el, tag, attr="val"):
    e = el.find(W + tag) if el is not None else None
    return e.get(W + attr) if e is not None else None


def _on(el, tag):
    e = el.find(W + tag) if el is not None else None
    if e is None:
        return None
    return (e.get(W + "val") or "true").lower() not in ("0", "false", "off", "none")


def _num(s, default=0.0):
    try:
        return float(s)
    except (TypeError, ValueError):
        return default


def _roman(n, upper=True):
    vals = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"),
            (5, "V"), (4, "IV"), (1, "I")]
    out = ""
    for v, s in vals:
        while n >= v:
            out += s
            n -= v
    return out if upper else out.lower()


def _alpha(n, upper):
    s = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s if upper else s.lower()


def fmt_number(n, fmt):
    if fmt == "decimalZero":
        return f"{n:02d}"
    if fmt == "upperRoman":
        return _roman(n)
    if fmt == "lowerRoman":
        return _roman(n, False)
    if fmt == "upperLetter":
        return _alpha(n, True)
    if fmt == "lowerLetter":
        return _alpha(n, False)
    if fmt == "ordinal":
        return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
    return str(n)


class Theme:
    def __init__(self, z):
        self.colors, self.major, self.minor = {}, "", ""
        root = None
        for n in z.namelist():
            if n.startswith("word/theme/") and n.endswith(".xml"):
                root = _xml(z, n)
                break
        if root is None:
            return
        cs = root.find(f".//{A}clrScheme")
        if cs is not None:
            for ch in cs:
                name = ch.tag.split("}")[1]
                c = ch[0] if len(ch) else None
                if c is not None:
                    v = c.get("val") if c.tag.endswith("srgbClr") else c.get("lastClr")
                    if v and re.fullmatch(r"[0-9A-Fa-f]{6}", v):
                        self.colors[name] = v.lower()
        for tag, attr in (("majorFont", "major"), ("minorFont", "minor")):
            e = root.find(f".//{A}{tag}/{A}latin")
            if e is not None:
                setattr(self, attr, e.get("typeface") or "")

    def color(self, name, tint=None, shade=None):
        key = THEME_NAMES.get(name, name)
        v = self.colors.get(key)
        if not v:
            return ""
        rgb = [int(v[i:i + 2], 16) for i in (0, 2, 4)]
        if tint:
            t = int(tint, 16) / 255
            rgb = [round(c * t + 255 * (1 - t)) for c in rgb]
        if shade:
            t = int(shade, 16) / 255
            rgb = [round(c * t) for c in rgb]
        return "#%02x%02x%02x" % tuple(rgb)


class Styles:
    def __init__(self, z, theme):
        self.theme = theme
        self.by_id = {}
        self.default_p = None
        self.default_tbl = None
        self.doc_ppr, self.doc_rpr = {}, {}
        root = _xml(z, "word/styles.xml")
        if root is None:
            return
        dd = root.find(W + "docDefaults")
        if dd is not None:
            self.doc_rpr = self.rpr(dd.find(f"{W}rPrDefault/{W}rPr"))
            self.doc_ppr = self.ppr(dd.find(f"{W}pPrDefault/{W}pPr"))
        for s in root.findall(W + "style"):
            sid = s.get(W + "styleId")
            nm = _v(s, "name") or ""
            d = {"type": s.get(W + "type"), "name": nm, "based": _v(s, "basedOn"), "ppr": self.ppr(s.find(W + "pPr")),
                 "rpr": self.rpr(s.find(W + "rPr")), "el": s, "outline": _v(s.find(W + "pPr"), "outlineLvl")}
            self.by_id[sid] = d
            if s.get(W + "default") == "1":
                if d["type"] == "paragraph":
                    self.default_p = sid
                elif d["type"] == "table":
                    self.default_tbl = sid

    # --- property readers: only what the element sets
    def color_of(self, c):
        if c is None:
            return ""
        tc = c.get(W + "themeColor")
        if tc:
            col = self.theme.color(tc, c.get(W + "themeTint"), c.get(W + "themeShade"))
            if col:
                return col
        v = c.get(W + "val") or ""
        if not re.fullmatch(r"[0-9A-Fa-f]{6}", v):
            v = c.get(W + "fill") or ""
        return "#" + v.lower() if re.fullmatch(r"[0-9A-Fa-f]{6}", v) else ""

    def font_of(self, f):
        if f is None:
            return ""
        t = f.get(W + "asciiTheme") or f.get(W + "hAnsiTheme")
        if t:
            return self.theme.major if t.startswith("major") else self.theme.minor
        return f.get(W + "ascii") or f.get(W + "hAnsi") or ""

    def rpr(self, el):
        d = {}
        if el is None:
            return d
        for tag, key in (("b", "b"), ("i", "i"), ("strike", "strike"), ("dstrike", "strike"), ("caps", "caps"),
                         ("smallCaps", "smallcaps"), ("vanish", "vanish")):
            o = _on(el, tag)
            if o is not None:
                d[key] = o
        u = _v(el, "u")
        if u is not None:
            d["u"] = u != "none"
        col = self.color_of(el.find(W + "color"))
        if col and _v(el, "color") != "auto":
            d["color"] = col
        elif _v(el, "color") == "auto":
            d["color"] = ""
        sz = _v(el, "sz")
        if sz and sz.isdigit():
            d["sz"] = int(sz) / 2
        fn = self.font_of(el.find(W + "rFonts"))
        if fn:
            d["font"] = fn
        hl = _v(el, "highlight")
        if hl in HIGHLIGHTS:
            d["hl"] = HIGHLIGHTS[hl]
        sh = el.find(W + "shd")
        if sh is not None:
            c = self.color_of(sh)
            fill = sh.get(W + "fill")
            if fill and fill != "auto" and re.fullmatch(r"[0-9A-Fa-f]{6}", fill):
                d["hl"] = "#" + fill.lower()
        va = _v(el, "vertAlign")
        if va:
            d["vert"] = va
        return d

    def ppr(self, el):
        d = {}
        if el is None:
            return d
        jc = _v(el, "jc")
        if jc:
            d["jc"] = {"both": "justify", "distribute": "justify", "end": "right", "start": "left"}.get(jc, jc)
        sp = el.find(W + "spacing")
        if sp is not None:
            for a, k in (("before", "before"), ("after", "after"), ("line", "line")):
                if sp.get(W + a) is not None:
                    d[k] = _num(sp.get(W + a))
            if sp.get(W + "lineRule"):
                d["rule"] = sp.get(W + "lineRule")
        ind = el.find(W + "ind")
        if ind is not None:
            for names, k in ((("left", "start"), "left"), (("right", "end"), "right"), (("firstLine",), "first"), (("hanging",), "hang")):
                for n in names:
                    if ind.get(W + n) is not None:
                        d[k] = _num(ind.get(W + n)) / 20
                        break
            if "hang" in d:
                d["first"] = -d.pop("hang")
        sh = el.find(W + "shd")
        if sh is not None:
            fill = sh.get(W + "fill")
            if fill and fill != "auto" and re.fullmatch(r"[0-9A-Fa-f]{6}", fill):
                d["shd"] = "#" + fill.lower()
        bd = el.find(W + "pBdr")
        if bd is not None:
            d["bdr"] = {side: self.border(bd.find(W + side)) for side in ("top", "left", "bottom", "right") if bd.find(W + side) is not None}
        if _on(el, "pageBreakBefore"):
            d["pbb"] = True
        npr = el.find(W + "numPr")
        if npr is not None:
            d["numId"] = _v(npr, "numId")
            d["ilvl"] = _v(npr, "ilvl")
        if _on(el, "contextualSpacing"):
            d["ctx"] = True
        if _on(el, "keepNext"):
            d["keepnext"] = True
        tabs = el.find(W + "tabs")
        if tabs is not None:
            d["tabs"] = [(t.get(W + "val"), _num(t.get(W + "pos")) / 20, t.get(W + "leader")) for t in tabs.findall(W + "tab")]
        return d

    def border(self, el):
        if el is None:
            return None
        val = el.get(W + "val") or "single"
        if val in ("nil", "none"):
            return None
        sz = max(0.5, _num(el.get(W + "sz"), 4) / 8)
        raw = el.get(W + "color") or ""
        col = ("#" + raw.lower()) if re.fullmatch(r"[0-9A-Fa-f]{6}", raw) else (self.color_of(el) if el.get(W + "themeColor") else "")
        if not col or raw == "auto":
            col = "#000000"
        style = {"dotted": "dotted", "dashed": "dashed", "dashSmallGap": "dashed", "double": "double"}.get(val, "solid")
        return f"{sz:.2f}pt {style} {col}"

    # --- resolving
    def chain(self, sid):
        out, seen = [], 0
        while sid and seen < 15:
            s = self.by_id.get(sid)
            if not s:
                break
            out.append(s)
            sid = s["based"]
            seen += 1
        return out[::-1]                      # root first

    def para_props(self, sid, direct, table_ppr=None):
        d = dict(self.doc_ppr)
        if table_ppr:
            d.update(table_ppr)
        for s in self.chain(sid or self.default_p):
            d.update(s["ppr"])
        d.update(direct)
        return d

    def para_rpr(self, sid, table_rpr=None):
        d = dict(self.doc_rpr)
        if table_rpr:
            d.update(table_rpr)
        for s in self.chain(sid or self.default_p):
            d.update(s["rpr"])
        return d

    def char_rpr(self, sid):
        d = {}
        for s in self.chain(sid):
            d.update(s["rpr"])
        return d

    def heading_level(self, sid, ppr_el):
        ol = _v(ppr_el, "outlineLvl")
        if ol and ol.isdigit() and int(ol) < 9:
            return int(ol) + 1
        for s in reversed(self.chain(sid)):
            m = re.match(r"(?i)heading\s*(\d)", s["name"] or "")
            if m:
                return int(m.group(1))
            if (s["name"] or "").lower() == "title":
                return 1
            if s["outline"] and s["outline"].isdigit() and int(s["outline"]) < 9:
                return int(s["outline"]) + 1
        return 0


class Numbering:
    def __init__(self, z):
        self.abstract, self.nums = {}, {}
        self.counters = {}
        root = _xml(z, "word/numbering.xml")
        if root is None:
            return
        for a in root.findall(W + "abstractNum"):
            lv = {}
            for l in a.findall(W + "lvl"):
                ppr = l.find(W + "pPr")
                ind = ppr.find(W + "ind") if ppr is not None else None
                left = _num(ind.get(W + "left") or ind.get(W + "start")) / 20 if ind is not None else 0
                hang = _num(ind.get(W + "hanging")) / 20 if ind is not None else 0
                lv[int(l.get(W + "ilvl", "0"))] = {"fmt": _v(l, "numFmt") or "decimal", "text": _v(l, "lvlText") or "",
                                                  "start": int(_v(l, "start") or 1) if (_v(l, "start") or "1").isdigit() else 1,
                                                  "left": left, "hang": hang, "suff": _v(l, "suff") or "tab"}
            self.abstract[a.get(W + "abstractNumId")] = lv
        for n in root.findall(W + "num"):
            a = _v(n, "abstractNumId")
            over = {}
            for o in n.findall(W + "lvlOverride"):
                s = _v(o, "startOverride")
                if s and s.isdigit():
                    over[int(o.get(W + "ilvl", "0"))] = int(s)
            self.nums[n.get(W + "numId")] = (a, over)

    def marker(self, num_id, ilvl):
        """-> (marker text, left pt, hanging pt) for the next paragraph of this list, or None."""
        if num_id in (None, "0") or num_id not in self.nums:
            return None
        a, over = self.nums[num_id]
        lv = self.abstract.get(a, {})
        ilvl = int(ilvl or 0)
        info = lv.get(ilvl)
        if not info:
            return None
        key = (a, num_id if over else "")
        cnt = self.counters.setdefault(key, {})
        cnt[ilvl] = cnt.get(ilvl, over.get(ilvl, info["start"]) - 1) + 1
        for deeper in [k for k in cnt if k > ilvl]:
            del cnt[deeper]
        if info["fmt"] in ("bullet",):
            t = info["text"]
            return BULLET_MAP.get(t, t if t.isprintable() and not (0xf000 <= ord(t[:1] or " ") <= 0xf0ff) else "•"), info["left"], info["hang"]
        if info["fmt"] == "none":
            return "", info["left"], info["hang"]

        def sub(m):
            lvl = int(m.group(1)) - 1
            li = lv.get(lvl, info)
            return fmt_number(cnt.get(lvl, li["start"]), li["fmt"])
        text = re.sub(r"%(\d)", sub, info["text"] or "%1.")
        return text, info["left"], info["hang"]


class Section:
    def __init__(self, sect, rels, z):
        self.w, self.h, self.ml, self.mt, self.mr, self.mb = 595.3, 841.9, 72.0, 72.0, 72.0, 72.0
        self.hdr, self.ftr, self.hd, self.fd, self.title_pg = {}, {}, 36.0, 36.0, False
        self.cols, self.col_gap, self.kind = 1, 36.0, "nextPage"
        if sect is None:
            return
        sz = sect.find(W + "pgSz")
        if sz is not None:
            self.w = _num(sz.get(W + "w"), 11906) / 20
            self.h = _num(sz.get(W + "h"), 16838) / 20
            if sz.get(W + "orient") == "landscape" and self.w < self.h:
                self.w, self.h = self.h, self.w
        mg = sect.find(W + "pgMar")
        if mg is not None:
            g = lambda k, d: _num(mg.get(W + k), d) / 20
            self.ml, self.mr, self.mt, self.mb = g("left", 1440), g("right", 1440), abs(g("top", 1440)), abs(g("bottom", 1440))
            self.hd, self.fd = g("header", 720), g("footer", 720)
        c = sect.find(W + "cols")
        if c is not None and (c.get(W + "num") or "1").isdigit():
            self.cols = max(1, min(4, int(c.get(W + "num") or 1)))
            self.col_gap = _num(c.get(W + "space"), 720) / 20
        self.title_pg = _on(sect, "titlePg") is True
        self.kind = _v(sect, "type") or "nextPage"
        for tag, store in (("headerReference", self.hdr), ("footerReference", self.ftr)):
            for e in sect.findall(W + tag):
                rid = e.get(R + "id")
                tgt = rels.get(rid)
                if tgt and tgt[0]:
                    store[e.get(W + "type") or "default"] = tgt[0]
        self.w = max(72.0, min(self.w, 5000.0))
        self.h = max(72.0, min(self.h, 5000.0))

    @property
    def text_w(self):
        return max(36.0, self.w - self.ml - self.mr)


def _esc(t):
    t = _html.escape(t.replace("\u00a0", " "), quote=False)
    return t.replace("\t", "\x01").replace("\n", "<br/>")


def _css_runs(d, base):
    """CSS for the run properties in d that differ from base."""
    out = []
    fb = d.get("font")
    if "font" in d and d["font"] != base.get("font"):
        out.append(("font-family", d["font"]))
    if "sz" in d and d["sz"] != base.get("sz"):
        out.append(("font-size", f"{d['sz']:.1f}pt"))
    if "color" in d and d["color"] != base.get("color"):
        out.append(("color", d["color"] or "#000000"))
    if "b" in d and d["b"] != base.get("b"):
        out.append(("font-weight", "bold" if d["b"] else "normal"))
    if "i" in d and d["i"] != base.get("i"):
        out.append(("font-style", "italic" if d["i"] else "normal"))
    deco = []
    if d.get("u"):
        deco.append("underline")
    if d.get("strike"):
        deco.append("line-through")
    if deco != ([x for x, k in (("underline", "u"), ("line-through", "strike")) if base.get(k)]):
        out.append(("text-decoration", " ".join(deco) or "none"))
    if d.get("hl") and d["hl"] != base.get("hl"):
        out.append(("background-color", d["hl"]))
    if d.get("caps") and not base.get("caps"):
        out.append(("text-transform", "uppercase"))
    return out


class Renderer:
    def __init__(self, z):
        self.z = z
        self.theme = Theme(z)
        self.styles = Styles(z, self.theme)
        self.num = Numbering(z)
        self.fonts = FontBook()
        self.images = {}
        self.rels = {}
        self.skipped = 0
        self.footnotes = self._load_notes("word/footnotes.xml")
        self.fn_order = []
        self.headings = []
        self.part = "word/document.xml"
        self.field_stack = []
        self.depth = 0
        self.thead = {}                                   # table number -> the table's header rows, to repeat on later pages
        self.tcount = 0

    def _load_notes(self, name):
        root = _xml(self.z, name)
        out = {}
        if root is not None:
            for fn in root:
                if fn.get(W + "type") in ("separator", "continuationSeparator", "continuationNotice"):
                    continue
                out[fn.get(W + "id")] = " ".join("".join(t.text or "" for t in p.iter(W + "t")) for p in fn.findall(W + "p")).strip()
        return out

    # ---------------------------------------------------------- pictures
    def add_image(self, data):
        im = make_image(data)
        if not im:
            self.skipped += 1
            return None
        name = f"img{len(self.images)}.{im.ext}"
        self.images[name] = im.data
        return name

    def picture_html(self, el, ctx_width):
        out = []
        el_c = el
        if el.tag == MC + "AlternateContent":
            ch = el.find(MC + "Choice")
            el_c = ch if ch is not None else el
        anchor = el_c.find(f".//{WP}anchor")
        if anchor is not None and anchor.get("behindDoc") == "1":
            return ""
        ext = el_c.find(f".//{WP}extent")
        w = _num(ext.get("cx")) / EMU_PT if ext is not None else 0
        h = _num(ext.get("cy")) / EMU_PT if ext is not None else 0
        for blip in el_c.iter(A + "blip"):
            rid = blip.get(R + "embed")
            tgt = self.rels.get(rid)
            if not tgt or tgt[1] or not tgt[0]:
                continue
            try:
                if self.z.getinfo(tgt[0]).file_size > MAX_IMAGE_BYTES:
                    self.skipped += 1
                    continue
                data = self.z.read(tgt[0])
            except KeyError:
                continue
            src_rect = None
            pic = blip.getparent() if hasattr(blip, "getparent") else None
            data = self._crop(data, el_c, blip)
            name = self.add_image(data)
            if name:
                if w > ctx_width and w:
                    h, w = h * ctx_width / w, ctx_width
                size = f' style="width:{w:.1f}pt;height:{h:.1f}pt"' if w and h else ""
                out.append(f'<img src="{name}"{size}/>')
            break
        else:
            for im in el_c.iter("{urn:schemas-microsoft-com:vml}imagedata"):
                tgt = self.rels.get(im.get(R + "id"))
                if tgt and not tgt[1]:
                    try:
                        name = self.add_image(self.z.read(tgt[0]))
                    except KeyError:
                        name = None
                    if name:
                        out.append(f'<img src="{name}" style="width:{min(ctx_width, 300):.0f}pt"/>')
                break
        return "".join(out)

    def _crop(self, data, root, blip):
        """Apply the picture's crop (a:srcRect) so only the visible part is drawn."""
        pic = None
        for p in root.iter():
            if p.tag.endswith("}blipFill") and blip in list(p):
                pic = p
                break
        sr = pic.find(A + "srcRect") if pic is not None else None
        if sr is None:
            return data
        l, t, r, b = (_num(sr.get(k)) / 100000 for k in ("l", "t", "r", "b"))
        if not (l or t or r or b) or l + r >= 0.95 or t + b >= 0.95:
            return data
        try:
            from PIL import Image as PI
            im = PI.open(io.BytesIO(data))
            W_, H_ = im.size
            im = im.crop((int(W_ * l), int(H_ * t), int(W_ * (1 - r)), int(H_ * (1 - b))))
            buf = io.BytesIO()
            im.save(buf, "PNG" if im.mode in ("RGBA", "P", "LA") else "JPEG")
            return buf.getvalue()
        except Exception:  # noqa: BLE001
            return data

    # ---------------------------------------------------------- inline content
    def run_html(self, r, base, link, ctx):
        st = self.styles
        d = {}
        rs = _v(r.find(W + "rPr"), "rStyle")
        d.update(st.char_rpr(rs) if rs else {})
        d.update(st.rpr(r.find(W + "rPr")))
        full = dict(base)
        full.update(d)
        if full.get("vanish"):
            return ""
        parts = []
        text = []

        def flush():
            if text:
                parts.append(_esc(clean("".join(text))))
                text.clear()
        for x in r:
            t = x.tag
            if t == W + "t":
                text.append(x.text or "")
            elif t in (W + "tab", W + "ptab"):
                text.append("\t")
            elif t in (W + "br", W + "cr"):
                if x.get(W + "type") == "page":
                    flush()
                    parts.append("\x00PAGEBREAK\x00")
                else:
                    text.append("\n")
            elif t == W + "noBreakHyphen":
                text.append("\u2011")
            elif t == W + "softHyphen":
                pass
            elif t == W + "footnoteReference":
                fid = x.get(W + "id")
                if fid in self.footnotes:
                    self.fn_order.append(fid)
                    flush()
                    parts.append(f'<sup id="fn{len(self.fn_order)}">{len(self.fn_order)}</sup>')
            elif t in (W + "drawing", W + "pict", MC + "AlternateContent"):
                flush()
                parts.append("\x00IMG\x00" + self.picture_html(x, ctx["width"]) + "\x00/IMG\x00")
                for tb in x.iter(W + "txbxContent"):
                    parts.append("\x00BLOCK\x00" + self.blocks_html(tb, dict(ctx, width=max(100, ctx["width"] - 20)), box=True) + "\x00/BLOCK\x00")
                    break
        flush()
        inner = "".join(parts)
        if not inner:
            return ""
        css = _css_runs(full, base)
        if full.get("smallcaps") and not base.get("smallcaps"):
            css.append(("font-size", f"{max(4, full.get('sz', base.get('sz', 11)) * 0.8):.1f}pt"))
        if full.get("font") and full.get("font") != base.get("font"):
            css = [(k, self.fonts.family_css(v) if k == "font-family" else v) for k, v in css]
        up = full.get("smallcaps") and not base.get("smallcaps")

        def wrap(inner):
            if not inner:
                return ""
            if up:
                inner = inner.upper()
            if full.get("vert") == "superscript":
                inner = f"<sup>{inner}</sup>"
            elif full.get("vert") == "subscript":
                inner = f"<sub>{inner}</sub>"
            if link:
                inner = f'<a href="{_html.escape(link, quote=True)}">{inner}</a>'
            if css:
                inner = '<span style="%s">%s</span>' % (";".join(f"{k}:{v}" for k, v in css), inner)
            return inner
        return "\x01".join(wrap(piece) for piece in inner.split("\x01"))

    def inline_html(self, el, base, ctx, link=""):
        out = []
        for ch in el:
            t = ch.tag
            if t == W + "r":
                if ch.find(W + "fldChar") is not None or ch.find(W + "instrText") is not None:
                    for x in ch:                       # begin / instruction / separate / end can share one run
                        if x.tag == W + "fldChar":
                            n0 = len(out)
                            self._field_char(x.get(W + "fldCharType"), out)
                            for k in range(n0, len(out)):          # the page number looks like the text around it
                                if out[k] in ("{PAGE}", "{NUMPAGES}"):
                                    out[k] = self._styled_token(out[k], ch, base, ctx)
                        elif x.tag == W + "instrText" and self.field_stack:
                            self.field_stack[-1]["instr"] += x.text or ""
                    if ch.find(W + "t") is None or not self.field_stack or self.field_stack[-1]["state"] == "instr" \
                            or self.field_stack[-1]["skip"]:
                        continue
                if self.field_stack and (self.field_stack[-1]["skip"] or self.field_stack[-1]["state"] == "instr"):
                    continue
                f = self.field_stack[-1] if self.field_stack else None
                out.append(self.run_html(ch, base, (f or {}).get("link", "") or link, ctx))
            elif t == W + "hyperlink":
                rid = ch.get(R + "id")
                tgt = self.rels.get(rid)
                url = tgt[0] if tgt and tgt[1] else ""
                out.append(self.inline_html(ch, base, ctx, url))
            elif t == W + "fldSimple":
                instr = (ch.get(W + "instr") or "").strip().upper()
                first = ch.find(W + "r")
                if instr.startswith("PAGE"):
                    out.append(self._styled_token("{PAGE}", first, base, ctx))
                elif instr.startswith("NUMPAGES"):
                    out.append(self._styled_token("{NUMPAGES}", first, base, ctx))
                else:
                    out.append(self.inline_html(ch, base, ctx, link))
            elif t in (W + "ins", W + "smartTag", W + "sdt", W + "sdtContent", W + "customXml", W + "moveTo"):
                out.append(self.inline_html(ch, base, ctx, link))
            elif t == MC + "AlternateContent":
                c = ch.find(MC + "Choice")
                out.append("\x00IMG\x00" + self.picture_html(ch, ctx["width"]) + "\x00/IMG\x00")
        return "".join(out)

    def _styled_token(self, token, run, base, ctx):
        """A placeholder (page number) dressed in the formatting of the run it came from."""
        if run is None:
            return token
        r = ET.Element(W + "r")
        rpr = run.find(W + "rPr")
        if rpr is not None:
            r.append(rpr)
        t = ET.SubElement(r, W + "t")
        t.text = token
        try:
            return self.run_html(r, base, "", ctx)
        except Exception:  # noqa: BLE001
            return token

    def _field_char(self, kind, out):
        if kind == "begin":
            self.field_stack.append({"instr": "", "skip": False, "link": "", "state": "instr"})
        elif kind == "separate" and self.field_stack:
            f = self.field_stack[-1]
            f["state"] = "result"
            instr = f["instr"].strip()
            up = instr.upper()
            if up.startswith("PAGE"):
                out.append("{PAGE}")
                f["skip"] = True
            elif up.startswith("NUMPAGES"):
                out.append("{NUMPAGES}")
                f["skip"] = True
            elif up.startswith("HYPERLINK"):
                m = re.search(r'"([^"]+)"', instr)
                f["link"] = m.group(1) if m else ""
        elif kind == "end" and self.field_stack:
            f = self.field_stack.pop()
            if f["state"] == "instr":                 # a field with no stored result (e.g. made by a script)
                up = f["instr"].strip().upper()
                if up.startswith("PAGE"):
                    out.append("{PAGE}")
                elif up.startswith("NUMPAGES"):
                    out.append("{NUMPAGES}")

    # ---------------------------------------------------------- paragraphs
    def para_html(self, p, ctx):
        st = self.styles
        ppr_el = p.find(W + "pPr")
        sid = _v(ppr_el, "pStyle")
        direct = st.ppr(ppr_el)
        pp = st.para_props(sid, direct, ctx.get("tbl_ppr"))
        base = st.para_rpr(sid, ctx.get("tbl_rpr"))
        mark_rpr = st.rpr(ppr_el.find(W + "rPr")) if ppr_el is not None and ppr_el.find(W + "rPr") is not None else {}
        lvl = st.heading_level(sid, ppr_el)
        body = self.inline_html(p, base, ctx)
        # page breaks and pictures live inside the run output as markers
        pbreak = "\x00PAGEBREAK\x00" in body
        body = body.replace("\x00PAGEBREAK\x00", "")
        blocks_after = re.findall(r"\x00BLOCK\x00(.*?)\x00/BLOCK\x00", body, flags=re.S)
        body = re.sub(r"\x00BLOCK\x00.*?\x00/BLOCK\x00", "", body, flags=re.S)
        body = re.sub(r"\x00/?IMG\x00", "", body)
        plain = re.sub(r"<[^>]+>", "", body).replace("&#160;", " ").strip()
        marker = ""
        left, first = pp.get("left", 0.0), pp.get("first", 0.0)
        if pp.get("numId") not in (None, "0"):
            m = self.num.marker(pp.get("numId"), pp.get("ilvl"))
            if m is not None:
                text, nleft, nhang = m
                if "left" not in direct:
                    left = nleft
                if "first" not in direct:
                    first = -nhang
                marker = _esc(text) + "&#8195;" if text else ""
        css = []
        before, after = pp.get("before", 0) / 20, pp.get("after", 0) / 20
        if pp.get("ctx"):
            if ctx.get("prev_sid", "-") == (sid or ""):
                before = 0.0
            if ctx.get("next_sid", "+") == (sid or ""):
                after = 0.0
        css.append(f"margin:{before:.1f}pt {pp.get('right', 0):.1f}pt {after:.1f}pt {left:.1f}pt")
        if first:
            css.append(f"text-indent:{first:.1f}pt")
        if pp.get("jc") in ("center", "right", "justify"):
            css.append(f"text-align:{pp['jc']}")
        line = pp.get("line")
        if line:
            rule = pp.get("rule", "auto")
            if rule == "auto":
                if abs(line - 240) > 6:
                    css.append(f"line-height:{line / 240 * 1.15:.2f}")
            else:
                css.append(f"line-height:{line / 20:.1f}pt")
        if pp.get("shd"):
            css.append(f"background-color:{pp['shd']}")
        for side, b in (pp.get("bdr") or {}).items():
            if b:
                css.append(f"border-{side}:{b}")
        fam = base.get("font") or ""
        size = base.get("sz", 10)
        css.append(f"font-size:{size:.1f}pt")
        if fam:
            css.append("font-family:" + self.fonts.family_css(fam))
        if base.get("color"):
            css.append(f"color:{base['color']}")
        css.append("font-weight:" + ("bold" if base.get("b") else "normal"))
        css.append("font-style:" + ("italic" if base.get("i") else "normal"))
        if base.get("u") or base.get("strike"):
            css.append("text-decoration:" + " ".join(x for x, k in (("underline", "u"), ("line-through", "strike")) if base.get(k)))
        if base.get("caps"):
            css.append("text-transform:uppercase")
        if pp.get("pbb") or pbreak and not plain:
            css.append("page-break-before:always")
        has_img = "<img" in body
        out = []
        if "\x01" in body:
            tabs = [t for t in (pp.get("tabs") or []) if t[0] != "clear" and t[1] > left + 1]
            if tabs and not has_img and not lvl:
                avail = ctx["width"] - pp.get("right", 0)
                html = self.tab_table(body, sorted(tabs, key=lambda t: t[1]), left, first, avail, size, css, before, after, marker)
                if html:
                    return html + ('<hr class="slide"/>' if pbreak else "")
            body = body.replace("\x01", "&#8195;&#8195;")
        if not plain and not has_img and not marker:
            height = max(size, 4) * (line / 240 * 1.15 if line and pp.get("rule", "auto") == "auto" else 1.15)
            out.append(f'<p style="{";".join(css)}"> </p>')
        else:
            tag = "p"
            if lvl and plain:
                tag = f"h{min(lvl, 6)}"
                self.headings.append((min(lvl, 6), plain[:200]))
                css.append("page-break-after:avoid")
            align_imgs = pp.get("jc") in ("center", "right")
            out.append(f'<{tag} style="{";".join(css)}">{marker}{body}</{tag}>')
        for b in blocks_after:
            out.append(b)
        if pbreak and plain:
            out.append('<hr class="slide"/>')
        return "".join(out)

    # ---------------------------------------------------------- tab stops (tables of contents, price lists…)
    def tab_table(self, body, stops, left, first, avail, size, css, before, after, marker):
        import pymupdf
        pieces = body.split("\x01")
        n = len(pieces)

        def width_of(html):
            txt = _html.unescape(re.sub(r"<[^>]+>", "", html)).replace("\xa0", " ")
            try:
                return pymupdf.get_text_length(txt, fontname="helv", fontsize=size) * 1.08
            except Exception:  # noqa: BLE001
                return len(txt) * size * 0.5
        pos = list(stops)
        while len(pos) < n - 1:
            last = pos[-1][1] if pos else left
            pos.append(("left", (int(last // 36) + 1) * 36.0, None))
        pos = pos[:n - 1]
        b = [0.0]                                           # where each cell starts (from the text margin)
        ends = []                                           # where the text of a cell must end (right/centre stops)
        for i in range(1, n):
            kind, p, _ld = pos[i - 1]
            w = width_of(pieces[i])
            if kind in ("right", "decimal", "end"):
                start = max(b[-1] + 2, p - w - 4)
                ends.append(p)
            elif kind == "center":
                start = max(b[-1] + 2, p - w / 2 - 2)
                ends.append(p + w / 2 + 2)
            else:
                start = max(b[-1] + 2, p)
                ends.append(None)
            b.append(start)
        # the last text ends at its own stop (right/centre stops) when that is inside the line, else at the margin
        last_end = ends[-1] if ends and ends[-1] is not None else None
        b.append(max(min(last_end, avail) if last_end is not None else avail, b[-1] + 10))
        cells = []
        for i in range(n):
            width = b[i + 1] - b[i]
            align = "left"
            content = pieces[i]
            if i >= 1:
                kind = pos[i - 1][0]
                if kind in ("right", "decimal", "end"):
                    align = "right"
                elif kind == "center":
                    align = "center"
            if i < n - 1:                                    # leader dots between this text and the next stop
                leader = pos[i][2]
                if leader in ("dot", "hyphen", "underscore", "middleDot"):
                    ch = {"dot": ".", "hyphen": "-", "underscore": "_", "middleDot": "·"}[leader]
                    gap = width - width_of(pieces[i]) - (first + left if i == 0 else 0) - 6
                    cnt = int(gap / (size * (0.25 if ch in ".·" else 0.5)))
                    if cnt > 2:
                        content += (" " + ch * (cnt - 2))if ch != "_" else ch * cnt
            cells.append((width, align, content))
        pad = max(0.0, left + first)
        tdcss = ";".join(x for x in css if not x.startswith(("margin", "text-indent", "text-align", "background", "border")))
        row = []
        for i, (w, al, content) in enumerate(cells):
            padl = pad if i == 0 else 0
            # a right/centre-aligned text must end at its stop, with room left before the next text starts
            padr = max(0.0, b[i + 1] - ends[i - 1]) if i >= 1 and i < n - 1 and ends[i - 1] is not None and ends[i - 1] < b[i + 1] else 0.0
            wd = max(4.0, w - padl - padr)
            row.append(f'<td style="width:{wd:.1f}pt;padding:0 {padr:.1f}pt 0 {padl:.1f}pt;border:none;text-align:{al};vertical-align:top;{tdcss}">'
                       f'{(marker if i == 0 else "") + content or " "}</td>')
        total = sum(c[0] for c in cells)
        return (f'<table style="border-collapse:separate;border-spacing:0;margin:{before:.1f}pt 0 {after:.1f}pt 0;width:{total:.1f}pt">'
                f'<tr>{"".join(row)}</tr></table>')

    # ---------------------------------------------------------- tables
    def table_html(self, tbl, ctx):
        st = self.styles
        tpr = tbl.find(W + "tblPr")
        sid = _v(tpr, "tblStyle") or st.default_tbl
        chain = st.chain(sid)
        borders, cellmar, shade_first = {}, {"top": 0, "bottom": 0, "left": 5.4, "right": 5.4}, None
        tbl_ppr, tbl_rpr = {}, {}
        first_row = None
        for s in chain:
            el = s["el"]
            tp = el.find(W + "tblPr")
            if tp is not None:
                b = tp.find(W + "tblBorders")
                if b is not None:
                    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
                        if b.find(W + side) is not None:
                            borders[side] = st.border(b.find(W + side))
                cm = tp.find(W + "tblCellMar")
                if cm is not None:
                    for side in ("top", "left", "bottom", "right"):
                        e = cm.find(W + side) if cm.find(W + side) is not None else cm.find(W + {"left": "start", "right": "end"}.get(side, side))
                        if e is not None:
                            cellmar[side] = _num(e.get(W + "w")) / 20
            tbl_ppr.update(s["ppr"])
            tbl_rpr.update(s["rpr"])
            for sp in el.findall(W + "tblStylePr"):
                if sp.get(W + "type") == "firstRow":
                    first_row = {"rpr": st.rpr(sp.find(W + "rPr")), "shd": st.color_of(sp.find(f"{W}tcPr/{W}shd")),
                                 "ppr": st.ppr(sp.find(W + "pPr")), "borders": sp.find(f"{W}tcPr/{W}tcBorders")}
        b = tpr.find(W + "tblBorders") if tpr is not None else None
        if b is not None:
            for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
                if b.find(W + side) is not None:
                    borders[side] = st.border(b.find(W + side))
        cm = tpr.find(W + "tblCellMar") if tpr is not None else None
        if cm is not None:
            for side in ("top", "left", "bottom", "right"):
                e = cm.find(W + side) if cm.find(W + side) is not None else cm.find(W + {"left": "start", "right": "end"}.get(side, side))
                if e is not None:
                    cellmar[side] = _num(e.get(W + "w")) / 20
        look = tpr.find(W + "tblLook") if tpr is not None else None
        use_first = True
        if look is not None:
            fr = look.get(W + "firstRow")
            val = look.get(W + "val")
            use_first = fr == "1" if fr is not None else (bool(int(val, 16) & 0x20) if val else True)
        grid = [_num(g.get(W + "w")) / 20 for g in tbl.findall(f"{W}tblGrid/{W}gridCol")]
        avail = ctx["width"]
        ind = _num(_v(tpr, "tblInd", "w")) / 20 if tpr is not None else 0
        tw = tpr.find(W + "tblW") if tpr is not None else None
        total = sum(grid)
        want = total
        if tw is not None and tw.get(W + "type") == "dxa" and _num(tw.get(W + "w")) > 0:
            want = _num(tw.get(W + "w")) / 20
        elif tw is not None and tw.get(W + "type") == "pct" and _num(tw.get(W + "w")) > 0:
            want = avail * _num(tw.get(W + "w")) / 5000
        if grid and total > 0:
            scale = min(1.0, (avail - ind) / total) if want >= total - 1 else want / total
            grid = [g * scale for g in grid]
        rows_el = tbl.findall(W + "tr")
        # grid positions and vertical merges
        matrix = []
        for tr in rows_el:
            col, row = 0, []
            for tc in tr.findall(W + "tc"):
                pr = tc.find(W + "tcPr")
                span = int(_v(pr, "gridSpan") or 1) if pr is not None and (_v(pr, "gridSpan") or "1").isdigit() else 1
                row.append({"tc": tc, "col": col, "span": span, "vm": _v(pr, "vMerge") if pr is not None and pr.find(W + "vMerge") is not None else None,
                            "vm_on": pr is not None and pr.find(W + "vMerge") is not None, "rowspan": 1})
                col += span
            matrix.append(row)
        ncols = max([sum(c["span"] for c in r) for r in matrix] + [len(grid), 1])
        if len(grid) < ncols:
            fill = max(20.0, (avail - sum(grid)) / max(1, ncols - len(grid)))
            grid += [fill] * (ncols - len(grid))
        for ri, row in enumerate(matrix):
            for c in row:
                if c["vm_on"] and (c["vm"] in ("restart",)):
                    k = ri + 1
                    while k < len(matrix):
                        nxt = [x for x in matrix[k] if x["col"] == c["col"]]
                        if nxt and nxt[0]["vm_on"] and nxt[0]["vm"] != "restart":
                            nxt[0]["skip"] = True
                            c["rowspan"] += 1
                            k += 1
                        else:
                            break
        width = sum(grid)
        if width > avail - ind - 1:
            k = (avail - ind - 1) / width
            grid = [g * k for g in grid]
            width = sum(grid)
        style = ["border-collapse:separate", "border-spacing:0", f"width:{width:.1f}pt"]      # (collapsed borders make MuPDF redraw old cell fills on later pages)
        if ind:
            style.append(f"margin-left:{ind:.1f}pt")
        out = [f'<table style="{";".join(style)}">']
        nrows = len(matrix)
        nhead = 0
        for tr in rows_el:                                 # leading rows marked as header rows repeat on every page the table spans
            if tr.find(f"{W}trPr/{W}tblHeader") is not None:
                nhead += 1
            else:
                break
        if self.depth > 1 or nhead >= nrows or any(c["rowspan"] > 1 for r in matrix[:nhead] for c in r):
            nhead = 0
        self.tcount += 1
        tno = self.tcount
        for ri, row in enumerate(matrix):
            out.append(f'<tr id="{"hr" if ri < nhead else "rw"}{tno}">' if nhead else "<tr>")
            for c in row:
                if c.get("skip"):
                    continue
                tc = c["tc"]
                pr = tc.find(W + "tcPr")
                w = sum(grid[c["col"]:c["col"] + c["span"]])
                css = [f"width:{w:.1f}pt"]
                # borders: inside lines between cells, outer lines at the table edge
                tcb = pr.find(W + "tcBorders") if pr is not None else None
                edges = {"top": ri == 0, "bottom": ri + c["rowspan"] >= nrows, "left": c["col"] == 0, "right": c["col"] + c["span"] >= ncols}
                for side in ("top", "left", "bottom", "right"):
                    own = tcb.find(W + side) if tcb is not None else None
                    if own is None and tcb is not None and side in ("left", "right"):
                        own = tcb.find(W + {"left": "start", "right": "end"}[side])
                    if own is not None:
                        bd = st.border(own)
                    elif side in ("top", "left") and not edges[side]:
                        bd = None                          # an inner line is drawn once, by the cell above or to the left
                    else:
                        key = side if edges[side] else ("insideH" if side in ("top", "bottom") else "insideV")
                        bd = borders.get(key)
                    css.append(f"border-{side}:{bd or 'none'}")
                shd = ""
                if pr is not None and pr.find(W + "shd") is not None:
                    se = pr.find(W + "shd")
                    shd = st.color_of(se) if se.get(W + "themeFill") is None else self.theme.color(se.get(W + "themeFill"), se.get(W + "themeFillTint"), se.get(W + "themeFillShade"))
                    fill = se.get(W + "fill")
                    if fill and re.fullmatch(r"[0-9A-Fa-f]{6}", fill):
                        shd = "#" + fill.lower()
                    elif not se.get(W + "themeFill"):
                        shd = ""
                cctx = dict(ctx, width=max(20.0, w - cellmar["left"] - cellmar["right"]), tbl_ppr=tbl_ppr, tbl_rpr=dict(tbl_rpr))
                if ri == 0 and use_first and first_row:
                    if not shd and first_row["shd"]:
                        shd = first_row["shd"]
                    cctx["tbl_rpr"].update(first_row["rpr"])
                    cctx["tbl_ppr"] = dict(tbl_ppr, **first_row["ppr"])
                if shd:
                    css.append(f"background-color:{shd}")
                mar = {s: cellmar[s] for s in cellmar}
                mm = pr.find(W + "tcMar") if pr is not None else None
                if mm is not None:
                    for side in mar:
                        e = mm.find(W + side)
                        if e is not None:
                            mar[side] = _num(e.get(W + "w")) / 20
                css[0] = f"width:{max(4.0, w - mar['left'] - mar['right']):.1f}pt"          # the grid width includes the cell margins
                css.append(f"padding:{mar['top']:.1f}pt {mar['right']:.1f}pt {mar['bottom']:.1f}pt {mar['left']:.1f}pt")
                va = _v(pr, "vAlign") if pr is not None else None
                css.append("vertical-align:" + {"center": "middle", "bottom": "bottom"}.get(va, "top"))
                inner = self.blocks_html(tc, cctx)
                attrs = ""
                if c["span"] > 1:
                    attrs += f' colspan="{c["span"]}"'
                if c["rowspan"] > 1:
                    attrs += f' rowspan="{c["rowspan"]}"'
                out.append(f'<td{attrs} style="{";".join(css)}">{inner or " "}</td>')
            out.append("</tr>")
        if nhead:
            k = [i for i, x in enumerate(out) if x == f'<tr id="rw{tno}">'][0]
            self.thead[tno] = "".join(out[:k]).replace(' id="hr%d"' % tno, "") + "</table>"
        out.append("</table><p style=\"margin:0;font-size:2pt\"> </p>")
        return "".join(out)

    # ---------------------------------------------------------- blocks
    def blocks_html(self, el, ctx, box=False):
        self.depth += 1
        out = []
        try:
            if self.depth > 25:
                return ""
            kids = list(el)
            sids = [(_v(k.find(W + "pPr"), "pStyle") or "") if k.tag == W + "p" else None for k in kids]
            for i, ch in enumerate(kids):
                t = ch.tag
                if t == W + "p":
                    ctx = dict(ctx, prev_sid=sids[i - 1] if i and sids[i - 1] is not None else "-",
                               next_sid=sids[i + 1] if i + 1 < len(kids) and sids[i + 1] is not None else "+")
                    out.append(self.para_html(ch, ctx))
                elif t == W + "tbl":
                    out.append(self.table_html(ch, ctx))
                elif t in (W + "sdt", W + "sdtContent", W + "customXml", W + "ins"):
                    out.append(self.blocks_html(ch, ctx))
        finally:
            self.depth -= 1
        html = "".join(out)
        if box:
            html = f'<div style="border:0.5pt solid #999999;padding:3pt">{html}</div>'
        return html


def _sections(body):
    """Split the body into sections: [(children, sectPr)]; continuous breaks stay in the same section."""
    secs, cur = [], []
    for ch in body:
        if ch.tag == W + "sectPr":
            secs.append((cur, ch))
            cur = []
            continue
        cur.append(ch)
        ppr = ch.find(W + "pPr") if ch.tag == W + "p" else None
        sp = ppr.find(W + "sectPr") if ppr is not None else None
        if sp is not None:
            secs.append((cur, sp))
            cur = []
    if cur:
        secs.append((cur, secs[-1][1] if secs else None))
    merged = []
    for children, sp in secs:
        kind = _v(sp, "type") if sp is not None else None
        if merged and kind == "continuous":
            merged[-1][0].extend(children)
            merged[-1] = (merged[-1][0], sp)
        else:
            merged.append((list(children), sp))
    return merged or [([], None)]


BASE_CSS = ("body{margin:0;} p{margin:0;} h1,h2,h3,h4,h5,h6{margin:0;font-size:1em;font-weight:normal;} "
            "sup{font-size:0.7em;} sub{font-size:0.7em;} a{text-decoration:underline;} "
            "td{margin:0;} p,h1,h2,h3,h4,h5,h6,td,li{white-space:pre-wrap;} hr.slide{page-break-before:always;border:0;height:0;margin:0;}")


def render_docx(path, out, progress=None):
    """Draw the DOCX at `path` as pages in a PDF at `out`. Returns `out`. Raises MediaError if it can't."""
    import pymupdf
    z = _open_zip(path)
    if "word/document.xml" not in z.namelist():
        raise MediaError("This does not look like a Word document.")
    root = _xml(z, "word/document.xml")
    body = root.find(W + "body")
    if body is None:
        raise MediaError("This Word document has no content.")
    rd = Renderer(z)
    rd.rels = _rels(z, "word/document.xml")
    secs = _sections(body)
    final = pymupdf.open()
    toc = []
    prev = None
    sec_pages = []
    for si, (children, sp) in enumerate(secs):
        if progress:
            progress(si / len(secs), f"Drawing section {si + 1} of {len(secs)}…")
        sec = Section(sp, rd.rels, z)
        ctx = {"width": sec.text_w / sec.cols - (sec.col_gap * (sec.cols - 1) / sec.cols if sec.cols > 1 else 0)}
        wrapper = ET.Element("sec")
        wrapper.extend(children)
        n0 = len(rd.fn_order)
        html = rd.blocks_html(wrapper, ctx)
        css = BASE_CSS + "\n" + rd.fonts.stylesheet()
        arch = rd.fonts.archive(rd.images)
        mediabox = pymupdf.Rect(0, 0, sec.w, sec.h)
        content = pymupdf.Rect(sec.ml, sec.mt, sec.w - sec.mr, sec.h - sec.mb)
        if content.width < 36 or content.height < 36:
            content = mediabox + (36, 36, -36, -36)
        colw = (content.width - sec.col_gap * (sec.cols - 1)) / sec.cols
        notes = {i + 1: rd.footnotes.get(fid, "") for i, fid in enumerate(rd.fn_order)}
        buf = io.BytesIO()
        wr = pymupdf.DocumentWriter(buf)
        if sec.cols == 1:
            marks = draw_paged(pymupdf, html, css, arch, content, mediabox, wr, notes, heads=rd.thead)
        else:
            # several columns: this section's notes follow its text
            mine = range(n0 + 1, len(rd.fn_order) + 1)
            if mine:
                html += notes_html(notes, mine)
            from . import geez
            html, css = geez.prep(html, css, arch)
            story = pymupdf.Story(html=html or "<p> </p>", user_css=css, archive=arch)

            def rectfn(rect_num, filled, _m=mediabox, _c=content, _n=sec.cols, _w=colw, _g=sec.col_gap):
                k = rect_num % _n
                r = pymupdf.Rect(_c.x0 + k * (_w + _g), _c.y0, _c.x0 + k * (_w + _g) + _w, _c.y1)
                return (_m if k == 0 else pymupdf.Rect(0, 0, 0, 0)), r, None
            marks = []

            def pos(position, _marks=marks):
                if position.heading and position.open_close & 1 and position.text:
                    _marks.append((position.heading, position.text.strip(), position.page_num))
            story.write(wr, rectfn, pos)
            del story
        wr.close()
        del wr
        part = pymupdf.open("pdf", buf.getvalue())
        first_page = final.page_count
        for lvl, text, pno in marks:
            toc.append([lvl, text[:200], first_page + pno])
        final.insert_pdf(part)
        part.close()
        sec_pages.append((sec, first_page, final.page_count, prev))
        prev = sec
    # headers and footers (with page numbers) drawn on top of every page
    total = final.page_count
    inherit_h, inherit_f = {}, {}
    for sec, a, b, _ in sec_pages:
        if sec.hdr:
            inherit_h = sec.hdr
        if sec.ftr:
            inherit_f = sec.ftr
        hdr = sec.hdr or inherit_h
        ftr = sec.ftr or inherit_f
        for pno in range(a, b):
            first = (pno == a and sec.title_pg)
            for store, kind in ((hdr, "h"), (ftr, "f")):
                part = store.get("first" if first else "default")
                if first and "first" not in store:
                    part = None
                if not part:
                    continue
                h = _part_html(rd, z, part, sec)
                if not h:
                    continue
                h = h.replace("{PAGE}", str(pno + 1)).replace("{NUMPAGES}", str(total))
                pg = final[pno]
                if kind == "h":
                    r = pymupdf.Rect(sec.ml, max(0, sec.hd), sec.w - sec.mr, max(sec.mt, sec.hd + 20))
                else:
                    r = pymupdf.Rect(sec.ml, min(sec.h - sec.mb, sec.h - sec.fd - 20), sec.w - sec.mr, sec.h - max(0, sec.fd) + 6)
                try:
                    from . import geez
                    _a = rd.fonts.archive(rd.images)
                    h, _c = geez.prep(h, BASE_CSS + rd.fonts.stylesheet(), _a)
                    pg.insert_htmlbox(r, h, css=_c, archive=_a, scale_low=0.4)
                except Exception:  # noqa: BLE001
                    pass
    if toc:
        fixed, last = [], 0
        for lvl, text, pno in toc:
            lvl = max(1, min(lvl, last + 1)) if fixed else 1
            fixed.append([lvl, text, pno])
            last = lvl
        try:
            final.set_toc(fixed)
        except Exception:  # noqa: BLE001
            pass
    core = _xml(z, "docProps/core.xml")
    meta = {}
    if core is not None:
        for e in core:
            if e.tag.endswith("}title") and (e.text or "").strip():
                meta["title"] = e.text.strip()
            elif e.tag.endswith("}creator") and (e.text or "").strip():
                meta["author"] = e.text.strip()
    try:
        final.set_metadata(meta)
        final.subset_fonts()
    except Exception:  # noqa: BLE001
        pass
    if final.page_count == 0:
        raise MediaError("This Word document has no content.")
    final.save(str(out), garbage=3, deflate=True)
    final.close()
    return str(out)


def _part_html(rd, z, part, sec):
    root = _xml(z, part)
    if root is None:
        return ""
    saved = rd.rels
    rd.rels = _rels(z, part)
    try:
        h = rd.blocks_html(root, {"width": sec.text_w})
    finally:
        rd.rels = saved
    plain = re.sub(r"<[^>]+>", "", h).replace("&#160;", "").strip()
    return h if plain or "<img" in h else ""
