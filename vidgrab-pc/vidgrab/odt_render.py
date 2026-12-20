"""Faithful view of an OpenDocument text file (ODT, OTT): reads the file's real formatting (page size, margins and columns,
paragraph and character styles with inheritance, fonts - including the separate fonts for Amharic and other complex scripts -
colours, sizes, spacing, indents, tab stops with leaders, numbered and bulleted lists, tables with borders and shading,
pictures, headers and footers with page numbers, footnotes) and draws it as real pages in a PDF, so it opens looking like it
does in LibreOffice. Reads the file's XML itself; no outside program."""
import html as _html
import io
import posixpath
import re
import xml.etree.ElementTree as ET

from .docmodel import make_image
from .docread_odf import NS
from .docread_ooxml import _open_zip, _xml
from .docx_render import BASE_CSS, BULLET_MAP, MAX_IMAGE_BYTES, Renderer as _Word, _alpha, _esc, _roman
from .fonts import FontBook
from .media import MediaError

INV = {v: k for k, v in NS.items()}
PT = {"cm": 28.3465, "mm": 2.83465, "in": 72.0, "pt": 1.0, "pc": 12.0, "px": 0.75}
COMPLEX = re.compile("[\u0590-\u08ff\u0900-\u0dff\u0e80-\u0fff\u1200-\u139f\u2d80-\u2ddf]+")
ASIAN = re.compile("[\u2e80-\u9fff\uac00-\ud7af\uff00-\uffef]+")
SKIP = {"tracked-changes", "forms", "sequence-decls", "variable-decls", "user-field-decls", "dde-connection-decls",
        "alphabetical-index-auto-mark-file", "content-validations", "named-expressions", "database-ranges",
        "calculation-settings", "change", "changed-region"}


def lname(el):
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""


def A(el, name):
    p, l = name.split(":")
    return el.get("{%s}%s" % (NS[p], l))


def attrs(el):
    out = {}
    for k, v in el.attrib.items():
        ns, _, l = k[1:].partition("}")
        out[INV.get(ns, ns) + ":" + l] = v
    return out


def pt(v, default=None):
    m = re.fullmatch(r"\s*(-?[\d.]+)\s*(cm|mm|in|pt|pc|px)?\s*", v or "")
    if not m:
        return default
    return float(m.group(1)) * PT.get(m.group(2) or "pt", 1.0)


def pct(v):
    m = re.fullmatch(r"\s*(-?[\d.]+)%\s*", v or "")
    return float(m.group(1)) if m else None


def color(v):
    v = (v or "").strip().lower()
    return v if re.fullmatch(r"#[0-9a-f]{6}", v) else ""


def border(v):
    """CSS border from an ODF border value like '0.5pt solid #000000'."""
    v = (v or "").strip()
    if not v or v == "none":
        return "none"
    parts = v.split()
    w = pt(parts[0], 0.5) if parts else 0.5
    c = color(parts[-1]) or "#000000"
    style = "solid"
    for p in parts:
        if p in ("dashed", "dotted", "double"):
            style = p
    return f"{max(0.5, w):.1f}pt {style} {c}"


def fmt_odf(n, f):
    f = f or "1"
    if f == "a":
        return _alpha(n, False)
    if f == "A":
        return _alpha(n, True)
    if f == "i":
        return _roman(n, False)
    if f == "I":
        return _roman(n, True)
    return str(n)


class Odt:
    def __init__(self, z):
        self.z = z
        self.content = _xml(z, "content.xml")
        self.stroot = _xml(z, "styles.xml")
        if self.content is None:
            raise MediaError("This does not look like an OpenDocument text file.")
        self.q = lambda n: "{%s}%s" % (NS[n.split(":")[0]], n.split(":")[1])
        self.styles, self.defaults, self.faces = {}, {}, {}
        self.lists, self.layouts, self.masters = {}, {}, {}
        for root in (self.stroot, self.content):
            if root is not None:
                self._load(root)
        self.fonts = FontBook()
        self.images = {}
        self.skipped = 0
        self.notes = []
        self.endnotes = []
        self.headings = []
        self.counters = {}
        self._after = []
        self._sp = True
        base = {"fsize": 12.0, "font": "", "b": False, "i": False, "u": False, "strike": False, "color": "", "bg": "",
                "caps": False, "pos": 0, "hidden": False, "cx": {}, "as": {}}
        self.default_n = self.norm(self.defaults.get("paragraph", {}).get("tp", {}), base)
        self.tab_dist = pt(self.defaults.get("paragraph", {}).get("pp", {}).get("style:tab-stop-distance"), 35.4)

    # ------------------------------------------------------------------ reading the styles
    def _load(self, root):
        q = self.q
        for ff in root.iter(q("style:font-face")):
            fam = (A(ff, "svg:font-family") or "").strip().strip("'\"")
            if A(ff, "style:name") and fam:
                self.faces[A(ff, "style:name")] = fam
        for ds in root.iter(q("style:default-style")):
            fam = A(ds, "style:family")
            self.defaults[fam] = self._style_parts(ds)
        for st in root.iter(q("style:style")):
            d = self._style_parts(st)
            d["parent"] = A(st, "style:parent-style-name")
            d["master"] = A(st, "style:master-page-name") or ""
            d["list"] = A(st, "style:list-style-name") or ""
            d["outline"] = A(st, "style:default-outline-level") or ""
            self.styles[(A(st, "style:family"), A(st, "style:name"))] = d
        for ls in root.iter(q("text:list-style")):
            lv = {}
            for ch in ls:
                n = lname(ch)
                if n not in ("list-level-style-number", "list-level-style-bullet", "list-level-style-image"):
                    continue
                a = attrs(ch)
                props = ch.find(q("style:list-level-properties"))
                pa = attrs(props) if props is not None else {}
                lab = props.find(q("style:list-level-label-alignment")) if props is not None else None
                la = attrs(lab) if lab is not None else {}
                tp = ch.find(q("style:text-properties"))
                level = int(a.get("text:level", "1"))
                if lab is not None:
                    left, first = pt(la.get("fo:margin-left"), 0.0), pt(la.get("fo:text-indent"), 0.0)
                else:
                    sb, mw = pt(pa.get("text:space-before"), 0.0), pt(pa.get("text:min-label-width"), 18.0)
                    left, first = sb + mw, -mw
                lv[level] = {"kind": "bullet" if n != "list-level-style-number" else "number",
                             "char": a.get("text:bullet-char", "•"), "fmt": a.get("style:num-format", "1"),
                             "prefix": a.get("style:num-prefix", ""), "suffix": a.get("style:num-suffix", ""),
                             "start": int(a.get("text:start-value", "1") or 1),
                             "display": int(a.get("text:display-levels", "1") or 1), "left": left, "first": first}
            self.lists[A(ls, "text:name") or A(ls, "style:name")] = lv
        for pl in root.iter(q("style:page-layout")):
            d = {"p": {}, "hdr": {}, "ftr": {}, "cols": 1, "gap": 0.0}
            pp = pl.find(q("style:page-layout-properties"))
            if pp is not None:
                d["p"] = attrs(pp)
                co = pp.find(q("style:columns"))
                if co is not None:
                    d["cols"] = max(1, int(A(co, "fo:column-count") or 1))
                    d["gap"] = pt(A(co, "fo:column-gap"), 0.0)
            for key, tag in (("hdr", "style:header-style"), ("ftr", "style:footer-style")):
                hs = pl.find(q(tag))
                if hs is not None:
                    hp = hs.find(q("style:header-footer-properties"))
                    d[key] = attrs(hp) if hp is not None else {}
            self.layouts[A(pl, "style:name")] = d
        for mp in root.iter(q("style:master-page")):
            self.masters[A(mp, "style:name")] = mp

    def _style_parts(self, st):
        q = self.q
        d = {"pp": {}, "tp": {}, "cell": {}, "col": {}, "row": {}, "tbl": {}, "tabs": []}
        for key, tag in (("pp", "style:paragraph-properties"), ("tp", "style:text-properties"),
                         ("cell", "style:table-cell-properties"), ("col", "style:table-column-properties"),
                         ("row", "style:table-row-properties"), ("tbl", "style:table-properties")):
            e = st.find(q(tag))
            if e is not None:
                d[key] = attrs(e)
                if key == "pp":
                    ts = e.find(q("style:tab-stops"))
                    if ts is not None:
                        d["tabs"] = [attrs(t) for t in ts.findall(q("style:tab-stop"))]
        return d

    def chain(self, fam, name):
        out, seen = [], set()
        while name and (fam, name) in self.styles and (fam, name) not in seen:
            seen.add((fam, name))
            out.append(self.styles[(fam, name)])
            name = self.styles[(fam, name)]["parent"]
        return out[::-1]

    def merged(self, fam, name, key):
        d = dict(self.defaults.get(fam, {}).get(key, {}))
        for st in self.chain(fam, name):
            d.update(st[key])
        return d

    def inherited(self, fam, name, key):
        for st in reversed(self.chain(fam, name)):
            if st.get(key):
                return st[key]
        return ""

    def tabs_of(self, name):
        tabs = []
        for st in self.chain("paragraph", name):
            if st["tabs"]:
                tabs = st["tabs"]
        return tabs

    # ------------------------------------------------------------------ character properties
    def family(self, v, face):
        if face and face in self.faces:
            return self.faces[face]
        return (v or "").strip().strip("'\"") or face or ""

    def norm(self, raw, base):
        n = dict(base)
        n["cx"], n["as"] = dict(base.get("cx", {})), dict(base.get("as", {}))
        if "fo:font-family" in raw or "style:font-name" in raw:
            n["font"] = self.family(raw.get("fo:font-family"), raw.get("style:font-name")) or n["font"]
        if "fo:font-size" in raw:
            p = pct(raw["fo:font-size"])
            n["fsize"] = round(n["fsize"] * p / 100.0, 2) if p is not None else (pt(raw["fo:font-size"]) or n["fsize"])
        if "fo:font-weight" in raw:
            w = raw["fo:font-weight"]
            n["b"] = w == "bold" or (w.isdigit() and int(w) >= 600)
        if "fo:font-style" in raw:
            n["i"] = raw["fo:font-style"] in ("italic", "oblique")
        if "style:text-underline-style" in raw:
            n["u"] = raw["style:text-underline-style"] != "none"
        if "style:text-line-through-style" in raw:
            n["strike"] = raw["style:text-line-through-style"] != "none"
        if "fo:color" in raw:
            n["color"] = color(raw["fo:color"])
        if "fo:background-color" in raw:
            n["bg"] = color(raw["fo:background-color"])
        if "fo:text-transform" in raw or "fo:font-variant" in raw:
            n["caps"] = raw.get("fo:text-transform") == "uppercase" or raw.get("fo:font-variant") == "small-caps"
        if "style:text-position" in raw:
            first = raw["style:text-position"].split()[0]
            n["pos"] = 1 if first == "super" or (pct(first) or 0) > 0 else -1 if first == "sub" or (pct(first) or 0) < 0 else 0
        if "text:display" in raw:
            n["hidden"] = raw["text:display"] == "none"
        for key, suf in (("cx", "complex"), ("as", "asian")):
            d = n[key]
            if f"style:font-name-{suf}" in raw or f"style:font-family-{suf}" in raw:
                d["font"] = self.family(raw.get(f"style:font-family-{suf}"), raw.get(f"style:font-name-{suf}")) or d.get("font", "")
            if f"style:font-size-{suf}" in raw:
                p = pct(raw[f"style:font-size-{suf}"])
                d["size"] = round(n["fsize"] * p / 100.0, 2) if p is not None else pt(raw[f"style:font-size-{suf}"])
            if f"style:font-weight-{suf}" in raw:
                w = raw[f"style:font-weight-{suf}"]
                d["b"] = w == "bold" or (w.isdigit() and int(w) >= 600)
            if f"style:font-style-{suf}" in raw:
                d["i"] = raw[f"style:font-style-{suf}"] in ("italic", "oblique")
        return n

    def para_norm(self, name):
        n = self.default_n
        for st in self.chain("paragraph", name):
            n = self.norm(st["tp"], n)
        return n

    def text_norm(self, name, base):
        n = base
        for st in self.chain("text", name):
            n = self.norm(st["tp"], n)
        return n

    def css_of(self, n, script=""):
        """CSS properties (dict) for a normalised character format; `script` picks the complex or Asian variant."""
        font, size, b, i = n["font"], n["fsize"], n["b"], n["i"]
        sub = n["cx"] if script == "cx" else n["as"] if script == "as" else {}
        font = sub.get("font") or font
        size = sub.get("size") or size
        b, i = sub.get("b", b), sub.get("i", i)
        d = {}
        if font:
            d["font-family"] = self.fonts.family_css(font)
        d["font-size"] = f"{size:.1f}pt"
        d["font-weight"] = "bold" if b else "normal"
        d["font-style"] = "italic" if i else "normal"
        deco = " ".join(x for x, k in (("underline", "u"), ("line-through", "strike")) if n[k])
        d["text-decoration"] = deco or "none"
        d["color"] = n["color"] or "#000000"
        d["background-color"] = n["bg"] or "transparent"
        d["text-transform"] = "uppercase" if n["caps"] else "none"
        return d

    # ------------------------------------------------------------------ text
    def emit_text(self, text, n, base):
        """HTML for a piece of running text: collapses spaces as OpenDocument does, and puts text in complex scripts
        (Amharic, Arabic, Hindi...) and Asian text in the fonts the file names for them."""
        if not text or n["hidden"]:
            return ""
        t = re.sub(r"[ \t\r\n]+", " ", text)
        if self._sp and t.startswith(" "):
            t = t[1:]
        if not t:
            return ""
        self._sp = t.endswith(" ")
        out, pos = [], 0
        spans = sorted([(m.start(), m.end(), "cx") for m in COMPLEX.finditer(t)] + [(m.start(), m.end(), "as") for m in ASIAN.finditer(t)])
        for a, b, kind in spans:
            if a < pos:
                continue
            if a > pos:
                out.append(_esc(t[pos:a]))
            sub, main = self.css_of(n, kind), self.css_of(n)
            diff = ";".join(f"{k}:{v}" for k, v in sub.items()
                            if k in ("font-family", "font-size", "font-weight", "font-style") and main.get(k) != v)
            out.append(f'<span style="{diff}">{_esc(t[a:b])}</span>' if diff else _esc(t[a:b]))
            pos = b
        if pos < len(t):
            out.append(_esc(t[pos:]))
        return "".join(out)

    def span_style(self, n, base):
        """Only what differs from the paragraph's own format (so a plain run carries no extra style)."""
        a, b = self.css_of(n), self.css_of(base)
        return ";".join(f"{k}:{v}" for k, v in a.items() if b.get(k) != v)

    def inline(self, el, n, base, ctx, link=False):
        out = []
        if el.text and not (lname(el) in SKIP):
            out.append(self.emit_text(el.text, n, base))
        for ch in el:
            tag = lname(ch)
            if tag == "span":
                n2 = self.text_norm(A(ch, "text:style-name"), n)
                inner = self.inline(ch, n2, base, ctx)
                css = self.span_style(n2, n)
                if n2["pos"] != n["pos"] and n2["pos"]:
                    tg = "sup" if n2["pos"] > 0 else "sub"
                    inner = f"<{tg}>{inner}</{tg}>"
                out.append(f'<span style="{css}">{inner}</span>' if css and inner else inner)
            elif tag == "a":
                inner = self.inline(ch, self.text_norm(A(ch, "text:style-name"), n), base, ctx, True)
                href = A(ch, "xlink:href") or ""
                out.append(f'<a href="{_html.escape(href, quote=True)}">{inner}</a>' if href and not href.startswith("#") and inner else inner)
            elif tag == "s":
                out.append(" " * max(1, int(A(ch, "text:c") or 1)))
                self._sp = False
            elif tag == "tab":
                out.append("\x01")
                self._sp = True
            elif tag == "line-break":
                out.append("<br/>")
                self._sp = True
            elif tag == "page-number":
                out.append("{PAGE}")
                self._sp = False
            elif tag == "page-count":
                out.append("{NUMPAGES}")
                self._sp = False
            elif tag == "note":
                out.append(self.note(ch, n, base))
            elif tag == "frame":
                out.append(self.frame(ch, ctx))
            elif tag in ("annotation", "annotation-end", "soft-page-break", "bookmark", "bookmark-start", "bookmark-end",
                         "reference-mark", "reference-mark-start", "reference-mark-end", "change-start", "change-end",
                         "change", "index-title-template", "toc-mark", "toc-mark-start", "toc-mark-end"):
                pass
            elif tag == "ruby":
                rb = ch.find(self.q("text:ruby-base"))
                out.append(self.inline(rb, n, base, ctx) if rb is not None else "")
            elif tag in ("custom-shape", "rect", "ellipse", "line", "g", "polygon", "path", "connector", "object", "object-ole",
                         "plugin", "control", "image"):
                self.skipped += 1
            else:
                out.append(self.inline(ch, n, base, ctx, link))
            if ch.tail and lname(ch) not in ("annotation",):
                out.append(self.emit_text(ch.tail, n, base))
        return "".join(out)

    def note(self, el, n, base):
        body = el.find(self.q("text:note-body"))
        text = ""
        if body is not None:
            text = " ".join("".join(p.itertext()).strip() for p in body if lname(p) in ("p", "h")).strip()
        text = re.sub(r"\s+", " ", text)
        self._sp = False
        if (A(el, "text:note-class") or "footnote") == "endnote":
            self.endnotes.append(text)
            return f"<sup>{_roman(len(self.endnotes))}</sup>"
        self.notes.append(text)
        return f'<sup id="fn{len(self.notes)}">{len(self.notes)}</sup>'

    def read(self, href):
        href = posixpath.normpath((href or "").replace("\\", "/").lstrip("./")) if href else ""
        if not href or href.startswith(("http:", "https:", "..")):
            return None
        try:
            if self.z.getinfo(href).file_size > MAX_IMAGE_BYTES:
                self.skipped += 1
                return None
            return self.z.read(href)
        except KeyError:
            return None

    def frame(self, fr, ctx):
        q = self.q
        w, h = pt(A(fr, "svg:width")), pt(A(fr, "svg:height"))
        img = fr.find(q("draw:image"))
        if img is not None:
            data = self.read(A(img, "xlink:href"))
            im = make_image(data) if data else None
            if not im:
                self.skipped += 1
                return ""
            name = f"img{len(self.images)}.{im.ext}"
            self.images[name] = im.data
            w = w or min(ctx["width"], 300.0)
            if w > ctx["width"]:
                h, w = ((h or w) * ctx["width"] / w, ctx["width"])
            size = f"width:{w:.1f}pt;" + (f"height:{h:.1f}pt" if h else "")
            return f'<img src="{name}" style="{size}"/>'
        tb = fr.find(q("draw:text-box"))
        if tb is not None:
            saved = (self._after, self._sp)
            self._after = []
            html = self.blocks(tb, dict(ctx, width=max(40.0, w or ctx["width"])))
            self._after, self._sp = saved
            self._after.append(html)
            return ""
        self.skipped += 1
        return ""

    # ------------------------------------------------------------------ paragraphs and lists
    def para(self, el, ctx, marker=None, list_left=None, tag=None):
        sname = A(el, "text:style-name") or ""
        pp = self.merged("paragraph", sname, "pp")
        n = self.para_norm(sname)
        if A(el, "text:cond-style-name") and not sname:
            n = self.para_norm(A(el, "text:cond-style-name"))
        self._sp = True
        self._after = []
        body = self.inline(el, n, n, ctx)
        after, self._after = self._after, []
        plain = re.sub(r"<[^>]+>", "", body).replace("&#160;", " ").replace("\x01", "").strip()
        lvl = 0
        if lname(el) == "h":
            lvl = int(A(el, "text:outline-level") or self.inherited("paragraph", sname, "outline") or 1)
        left = pt(pp.get("fo:margin-left"), 0.0) if "fo:margin-left" in pp else pt(pp.get("fo:margin"), 0.0) or 0.0
        right = pt(pp.get("fo:margin-right"), 0.0) if "fo:margin-right" in pp else 0.0
        first = pt(pp.get("fo:text-indent"), 0.0)
        before = pt(pp.get("fo:margin-top"), 0.0) if "fo:margin-top" in pp else 0.0
        after_sp = pt(pp.get("fo:margin-bottom"), 0.0) if "fo:margin-bottom" in pp else 0.0
        if list_left is not None:
            left, first = list_left
        css = [f"margin:{before:.1f}pt {right:.1f}pt {after_sp:.1f}pt {left:.1f}pt"]
        if first:
            css.append(f"text-indent:{first:.1f}pt")
        ta = pp.get("fo:text-align", "")
        rtl = pp.get("style:writing-mode", "").startswith("rl")
        if ta in ("center", "justify", "end", "right") or (rtl and ta in ("", "start")):
            css.append("text-align:" + {"end": "right", "right": "right", "center": "center", "justify": "justify", "start": "right", "": "right"}[ta])
        lh = pp.get("fo:line-height", "")
        if lh:
            p = pct(lh)
            if p is not None:
                if abs(p - 100) > 2:
                    css.append(f"line-height:{p / 100 * 1.15:.2f}")
            elif pt(lh):
                css.append(f"line-height:{pt(lh):.1f}pt")
        elif pp.get("style:line-height-at-least"):
            css.append(f"line-height:{pt(pp['style:line-height-at-least'], 14):.1f}pt")
        bg = color(pp.get("fo:background-color"))
        if bg:
            css.append(f"background-color:{bg}")
        for side in ("top", "right", "bottom", "left"):
            b = pp.get(f"fo:border-{side}") or pp.get("fo:border")
            if b and border(b) != "none":
                css.append(f"border-{side}:{border(b)}")
        pad = pt(pp.get("fo:padding"), 0.0)
        if pad:
            css.append(f"padding:{pad:.1f}pt")
        d = self.css_of(n)
        css += [f"{k}:{v}" for k, v in d.items() if k != "background-color"]
        if n["bg"]:
            css.append(f"background-color:{n['bg']}")
        if pp.get("fo:break-before") == "page":
            css.append("page-break-before:always")
        size = n["fsize"]
        pbreak_after = pp.get("fo:break-after") == "page"
        has_img = "<img" in body
        mk = marker or ""
        out = []
        if "\x01" in body:
            tabs = []
            for t in self.tabs_of(sname):
                pos = pt(t.get("style:position"))
                if pos is None:
                    continue
                kind = {"right": "right", "center": "center", "char": "decimal"}.get(t.get("style:type", "left"), "left")
                lt = t.get("style:leader-text", "")
                ls = t.get("style:leader-style", "none")
                leader = "dot" if lt == "." or ls == "dotted" else "hyphen" if lt == "-" or ls == "dashed" else \
                    "underscore" if lt == "_" or ls == "solid" else None
                tabs.append((kind, pos + left, leader))
            tabs = [t for t in tabs if t[1] > left + first + 1]
            if tabs and not has_img and not lvl:
                avail = ctx["width"] - right
                html = _Word.tab_table(None, body, sorted(tabs, key=lambda t: t[1]), left, first, avail, size, css,
                                       before, after_sp, mk)
                if html:
                    return html + "".join(after) + ('<hr class="slide"/>' if pbreak_after else "")
            body = body.replace("\x01", "&#8195;&#8195;")
        if not plain and not has_img and not mk:
            out.append(f'<p style="{";".join(css)}"> </p>')
        else:
            t = tag or "p"
            if lvl and plain:
                t = f"h{min(lvl, 6)}"
                self.headings.append((min(lvl, 6), plain[:200]))
                css.append("page-break-after:avoid")
            out.append(f'<{t} style="{";".join(css)}">{mk}{body}</{t}>')
        out += after
        if pbreak_after:
            out.append('<hr class="slide"/>')
        return "".join(out)

    def list_html(self, el, ctx, depth=0, lname_=None):
        sty = A(el, "text:style-name") or lname_ or ""
        levels = self.lists.get(sty, {})
        cnt = self.counters.setdefault(sty, {})
        if depth == 0 and A(el, "text:continue-numbering") != "true" and not A(el, "text:continue-list"):
            cnt.clear()
        level = depth + 1
        out = []
        for item in el:
            tag = lname(item)
            if tag not in ("list-item", "list-header"):
                continue
            lv = levels.get(level) or levels.get(max(levels, default=1)) or {"kind": "bullet", "char": "•", "left": 18.0 * level,
                                                                          "first": -18.0, "fmt": "1", "prefix": "", "suffix": "",
                                                                          "start": 1, "display": 1}
            marker_text = ""
            if tag == "list-item":
                sv = A(item, "text:start-value")
                cnt[level] = int(sv) if sv and sv.isdigit() else cnt.get(level, lv["start"] - 1) + 1
                for deeper in [k for k in cnt if k > level]:
                    del cnt[deeper]
                if lv["kind"] == "number":
                    parts = []
                    for k in range(max(1, level - lv["display"] + 1), level + 1):
                        parts.append(fmt_odf(cnt.get(k, 1), (levels.get(k) or lv)["fmt"]))
                    marker_text = lv["prefix"] + ".".join(parts) + lv["suffix"]
                else:
                    c = lv["char"]
                    marker_text = BULLET_MAP.get(c, c if c and ord(c[0]) < 0xE000 else "•")
            first_para = True
            for ch in item:
                t = lname(ch)
                if t in ("p", "h"):
                    mk = ""
                    if first_para and marker_text:
                        size = self.para_norm(A(ch, "text:style-name") or "")["fsize"]
                        hang = -lv["first"] if lv["first"] < 0 else 18.0
                        gap = hang - len(marker_text) * size * 0.5
                        mk = _esc(marker_text) + " " * max(1, int(gap / (size * 0.25)))
                    first_para = False
                    out.append(self.para(ch, ctx, mk, (lv["left"], lv["first"])))
                elif t == "list":
                    out.append(self.list_html(ch, ctx, depth + 1, sty))
                elif t == "table":
                    out.append(self.table(ch, ctx))
        return "".join(out)

    # ------------------------------------------------------------------ tables
    def table(self, el, ctx):
        q = self.q
        tname = A(el, "table:style-name") or ""
        tp = self.merged("table", tname, "tbl")
        cols = []
        direct = []
        for ch in el:                                  # this table's own columns (not those of tables inside its cells)
            if lname(ch) == "table-column":
                direct.append(ch)
            elif lname(ch) in ("table-columns", "table-header-columns"):
                direct += [c for c in ch if lname(c) == "table-column"]
        for ch in direct:
            cs = self.merged("table-column", A(ch, "table:style-name"), "col")
            rep = min(int(A(ch, "table:number-columns-repeated") or 1), 200)
            cols += [(pt(cs.get("style:column-width")), cs.get("style:rel-column-width"))] * rep
        avail = ctx["width"]
        tw = pt(tp.get("style:width"))
        rel = pct(tp.get("style:rel-width"))
        if tw is None and rel is not None:
            tw = avail * rel / 100.0
        widths = []
        if cols and all(w for w, _ in cols):
            widths = [w for w, _ in cols]
        elif cols:
            relv = [float((r or "1*").rstrip("*") or 1) for _, r in cols]
            total = tw or avail
            widths = [total * r / sum(relv) for r in relv]
        if widths and tw and abs(sum(widths) - tw) > 2 and tw < sum(widths):
            f = tw / sum(widths)
            widths = [w * f for w in widths]
        if widths and sum(widths) > avail + 1:
            f = avail / sum(widths)
            widths = [w * f for w in widths]
        total = sum(widths) or avail
        ml = pt(tp.get("fo:margin-left"), 0.0) if tp.get("table:align", "left") in ("left", "margins") else 0.0
        style = ["border-collapse:collapse", f"width:{total:.1f}pt", f"margin-top:{pt(tp.get('fo:margin-top'), 0.0):.1f}pt"]
        if ml:
            style.append(f"margin-left:{ml:.1f}pt")
        bg = color(tp.get("fo:background-color"))
        if bg:
            style.append(f"background-color:{bg}")
        if tp.get("table:align") == "center":
            style.append("margin-left:auto;margin-right:auto")
        pre = '<hr class="slide"/>' if self.merged("table", tname, "tbl").get("fo:break-before") == "page" else ""
        out = [pre + f'<table style="{";".join(style)}">']
        rows = []
        for ch in el:
            t = lname(ch)
            if t == "table-row":
                rows.append(ch)
            elif t in ("table-header-rows", "table-rows", "table-row-group"):
                rows += [r for r in ch if lname(r) == "table-row"]
        for row in rows:
            rr = min(int(A(row, "table:number-rows-repeated") or 1), 50)
            rs = self.merged("table-row", A(row, "table:style-name"), "row")
            height = pt(rs.get("style:row-height") or rs.get("style:min-row-height"))
            for _ in range(rr):
                out.append("<tr>")
                col = 0
                for cell in row:
                    t = lname(cell)
                    rep = min(int(A(cell, "table:number-columns-repeated") or 1), 100)
                    if t == "covered-table-cell":
                        col += rep
                        continue
                    if t != "table-cell":
                        continue
                    for _k in range(rep):
                        span = max(1, int(A(cell, "table:number-columns-spanned") or 1))
                        rspan = max(1, int(A(cell, "table:number-rows-spanned") or 1))
                        w = sum(widths[col:col + span]) if widths else avail / max(1, len(cols) or 1)
                        cs = self.merged("table-cell", A(cell, "table:style-name"), "cell")
                        css = []
                        for side in ("top", "left", "bottom", "right"):
                            b = cs.get(f"fo:border-{side}") or cs.get("fo:border")
                            css.append(f"border-{side}:{border(b)}")
                        cbg = color(cs.get("fo:background-color"))
                        if cbg:
                            css.append(f"background-color:{cbg}")
                        pad = pt(cs.get("fo:padding"), 2.0)
                        padd = {s: pt(cs.get(f"fo:padding-{s}"), pad) for s in ("top", "right", "bottom", "left")}
                        css.append("padding:{top:.1f}pt {right:.1f}pt {bottom:.1f}pt {left:.1f}pt".format(**padd))
                        css.insert(0, f"width:{max(4.0, w - padd['left'] - padd['right']):.1f}pt")      # the column width includes the padding
                        css.append("vertical-align:" + {"middle": "middle", "bottom": "bottom"}.get(cs.get("style:vertical-align"), "top"))
                        if height and col == 0:
                            css.append(f"height:{height:.1f}pt")
                        inner = self.blocks(cell, dict(ctx, width=max(20.0, w - padd["left"] - padd["right"])))
                        attrs_ = (f' colspan="{span}"' if span > 1 else "") + (f' rowspan="{rspan}"' if rspan > 1 else "")
                        out.append(f'<td{attrs_} style="{";".join(css)}">{inner or " "}</td>')
                        col += span
                out.append("</tr>")
        out.append('</table><p style="margin:0;font-size:2pt"> </p>')
        return "".join(out)

    # ------------------------------------------------------------------ blocks
    def blocks(self, el, ctx):
        out = []
        for ch in el:
            t = lname(ch)
            if t in SKIP:
                continue
            if t in ("p", "h"):
                out.append(self.para(ch, ctx))
            elif t == "list":
                out.append(self.list_html(ch, ctx))
            elif t == "table":
                out.append(self.table(ch, ctx))
            elif t in ("section", "index-body", "table-of-content", "alphabetical-index", "illustration-index",
                       "table-index", "object-index", "user-index", "bibliography", "index-title", "table-of-content-source"):
                if t == "table-of-content-source" or t == "alphabetical-index-source":
                    continue
                out.append(self.blocks(ch, ctx))
            elif t == "frame":
                out.append(self.frame(ch, ctx))
        return "".join(out)


# ---------------------------------------------------------------------- pages
def _roman(n):
    out = ""
    for v, r in ((10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while n >= v:
            out += r
            n -= v
    return out


NOTE_P = '<p style="margin:0 0 2pt;font-size:9pt;line-height:1.15"><sup>{n}</sup> {t}</p>'
NOTE_RULE = '<p style="width:30%;border-top:0.5pt solid #000;margin:0 0 3pt;font-size:2pt;line-height:2pt">&#160;</p>'


def _notes_html(od, nums):
    return NOTE_RULE + "".join(NOTE_P.format(n=n, t=_html.escape(od.notes[n - 1])) for n in sorted(nums))


def _draw_single(pymupdf, od, html, css, content, mediabox, wr):
    """One column: lay the section out page by page, keeping each footnote at the bottom of the page its mark is on.
    Returns the headings as (level, text, page index within this part)."""
    arch = od.fonts.archive(od.images)
    story = pymupdf.Story(html=html or "<p> </p>", user_css=css, archive=arch)
    heights = {}

    def height(nums):
        if not nums:
            return 0.0
        key = tuple(sorted(nums))
        if key not in heights:
            ns = pymupdf.Story(html=_notes_html(od, key), user_css=css, archive=arch)
            _, filled = ns.place(pymupdf.Rect(0, 0, content.width, 5000))
            heights[key] = (filled[3] - filled[1]) + 2
        return heights[key]

    marks, pno, more = [], 0, 1
    cap = content.height * 0.6
    while more:
        have, refs, heads = set(), set(), []
        for _ in range(8):
            res = min(height(have), cap)
            rect = pymupdf.Rect(content.x0, content.y0, content.x1, content.y1 - res)
            more, _f = story.place(rect)
            refs, heads = set(), []

            def cb(p):
                if p.id and p.id.startswith("fn") and p.id[2:].isdigit() and p.open_close & 1:
                    refs.add(int(p.id[2:]))
                if p.heading and p.open_close & 1 and p.text:
                    heads.append((p.heading, p.text.strip()))
            story.element_positions(cb)
            if refs <= have:
                break
            have |= refs
        dev = wr.begin_page(mediabox)
        story.draw(dev)
        if refs:
            ns = pymupdf.Story(html=_notes_html(od, refs), user_css=css, archive=arch)
            h = height(refs)
            ns.place(pymupdf.Rect(content.x0, content.y1 - h, content.x1, content.y1))
            ns.draw(dev)
        wr.end_page()
        marks.extend((lv, t, pno) for lv, t in heads)
        pno += 1
        if pno > 5000:
            break
    return marks


def _layout(od, master_name):
    mp = od.masters.get(master_name)
    if mp is None:
        mp = next(iter(od.masters.values()), None)
    lay = od.layouts.get(A(mp, "style:page-layout-name") if mp is not None else "", {"p": {}, "hdr": {}, "ftr": {}, "cols": 1, "gap": 0.0})
    p = lay["p"]
    w, h = pt(p.get("fo:page-width"), 595.3), pt(p.get("fo:page-height"), 841.9)
    mt, mb = pt(p.get("fo:margin-top"), 56.7), pt(p.get("fo:margin-bottom"), 56.7)
    ml, mr = pt(p.get("fo:margin-left"), 56.7), pt(p.get("fo:margin-right"), 56.7)
    hdr = mp.find(od.q("style:header")) if mp is not None else None
    ftr = mp.find(od.q("style:footer")) if mp is not None else None
    hh = fh = 0.0
    if hdr is not None:
        hh = (pt(lay["hdr"].get("svg:height")) or pt(lay["hdr"].get("fo:min-height"), 14.0)) + pt(lay["hdr"].get("fo:margin-bottom"), 4.0)
    if ftr is not None:
        fh = (pt(lay["ftr"].get("svg:height")) or pt(lay["ftr"].get("fo:min-height"), 14.0)) + pt(lay["ftr"].get("fo:margin-top"), 4.0)
    return {"w": w, "h": h, "ml": ml, "mr": mr, "mt": mt, "mb": mb, "cols": lay["cols"], "gap": lay["gap"], "hdr": hdr,
            "ftr": ftr, "hh": hh, "fh": fh, "master": A(mp, "style:name") if mp is not None else ""}


def _sections(od, body):
    """The document cut where a paragraph or table switches to another page style (master page)."""
    secs = []
    cur = None

    def add(item, master):
        nonlocal cur
        if cur is None:
            cur = {"master": master, "items": []}
            secs.append(cur)
        elif master and master != cur["master"]:
            if cur["items"]:
                cur = {"master": master, "items": []}
                secs.append(cur)
            else:
                cur["master"] = master
        cur["items"].append(item)

    def walk(el):
        for ch in el:
            t = lname(ch)
            if t in SKIP:
                continue
            if t == "section":
                walk(ch)
                continue
            master = ""
            if t in ("p", "h"):
                master = od.inherited("paragraph", A(ch, "text:style-name") or "", "master")
            elif t == "table":
                master = od.inherited("table", A(ch, "table:style-name") or "", "master")
            add(ch, master)
    walk(body)
    return secs


def render_odt(path, out, progress=None):
    """Draw the ODT at `path` as pages in a PDF at `out`. Returns `out`. Raises MediaError if it can't."""
    import pymupdf
    z = _open_zip(path)
    od = Odt(z)
    body = od.content.find(od.q("office:body"))
    text = body.find(od.q("office:text")) if body is not None else None
    if text is None:
        raise MediaError("This does not look like an OpenDocument text file.")
    secs = _sections(od, text)
    if not secs:
        secs = [{"master": "", "items": []}]
    final = pymupdf.open()
    toc, placed = [], []
    for si, sec in enumerate(secs):
        if progress:
            progress(si / len(secs), f"Drawing section {si + 1} of {len(secs)}…")
        lay = _layout(od, sec["master"] or next(iter(od.masters), ""))
        content = pymupdf.Rect(lay["ml"], lay["mt"] + lay["hh"], lay["w"] - lay["mr"], lay["h"] - lay["mb"] - lay["fh"])
        mediabox = pymupdf.Rect(0, 0, lay["w"], lay["h"])
        if content.width < 36 or content.height < 36:
            content = mediabox + (36, 36, -36, -36)
        cols = lay["cols"]
        colw = (content.width - lay["gap"] * (cols - 1)) / cols
        wrapper = ET.Element("sec")
        wrapper.extend(sec["items"])
        n0 = len(od.notes)
        html = od.blocks(wrapper, {"width": colw})
        css = BASE_CSS + "\n" + od.fonts.stylesheet()
        buf = io.BytesIO()
        wr = pymupdf.DocumentWriter(buf)
        if cols == 1:
            marks = _draw_single(pymupdf, od, html, css, content, mediabox, wr)
        else:
            # Several columns: the notes of this section go after its text.
            mine = range(n0 + 1, len(od.notes) + 1)
            if mine:
                html += NOTE_RULE + "".join(NOTE_P.format(n=n, t=_html.escape(od.notes[n - 1])) for n in mine)
            story = pymupdf.Story(html=html or "<p> </p>", user_css=css, archive=od.fonts.archive(od.images))

            def rectfn(rect_num, filled, _m=mediabox, _c=content, _n=cols, _w=colw, _g=lay["gap"]):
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
        first = final.page_count
        for lvl, t, pno in marks:
            toc.append([lvl, t[:200], first + pno])
        final.insert_pdf(part)
        part.close()
        placed.append((lay, first, final.page_count))
    if od.endnotes:
        ln = placed[-1][0]
        et = "".join(f'<p style="margin:2pt 0;font-size:10pt"><sup>{_roman(i + 1)}</sup> {_html.escape(t)}</p>'
                     for i, t in enumerate(od.endnotes))
        cont = pymupdf.Rect(ln["ml"], ln["mt"] + ln["hh"], ln["w"] - ln["mr"], ln["h"] - ln["mb"] - ln["fh"])
        eb = io.BytesIO()
        ew = pymupdf.DocumentWriter(eb)
        es = pymupdf.Story(html="<p style='font-weight:bold'>Notes</p>" + et, user_css=BASE_CSS + od.fonts.stylesheet(),
                           archive=od.fonts.archive(od.images))
        es.write(ew, lambda n, f: (pymupdf.Rect(0, 0, ln["w"], ln["h"]), cont, None))
        ew.close()
        ep = pymupdf.open("pdf", eb.getvalue())
        a = final.page_count
        final.insert_pdf(ep)
        ep.close()
        placed.append((ln, a, final.page_count))
    total = final.page_count
    css = BASE_CSS + od.fonts.stylesheet()
    for lay, a, b in placed:
        for pno in range(a, b):
            for el, kind in ((lay["hdr"], "h"), (lay["ftr"], "f")):
                if el is None:
                    continue
                od._sp = True
                h = od.blocks(el, {"width": lay["w"] - lay["ml"] - lay["mr"]})
                if not re.sub(r"<[^>]+>", "", h).replace("&#160;", "").strip() and "<img" not in h:
                    continue
                h = h.replace("{PAGE}", str(pno + 1)).replace("{NUMPAGES}", str(total))
                if kind == "h":
                    r = pymupdf.Rect(lay["ml"], lay["mt"], lay["w"] - lay["mr"], lay["mt"] + max(lay["hh"], 20))
                else:
                    r = pymupdf.Rect(lay["ml"], lay["h"] - lay["mb"] - max(lay["fh"], 20), lay["w"] - lay["mr"], lay["h"] - lay["mb"] + 6)
                try:
                    final[pno].insert_htmlbox(r, h, css=css, archive=od.fonts.archive(od.images), scale_low=0.4)
                except Exception:  # noqa: BLE001
                    pass
    if toc:
        fixed, last = [], 0
        for lvl, t, pno in toc:
            lvl = max(1, min(lvl, last + 1)) if fixed else 1
            fixed.append([lvl, t, pno])
            last = lvl
        try:
            final.set_toc(fixed)
        except Exception:  # noqa: BLE001
            pass
    meta = {}
    root = _xml(z, "meta.xml")
    if root is not None:
        for e in root.iter():
            ln = lname(e)
            if ln == "title" and (e.text or "").strip():
                meta["title"] = e.text.strip()
            elif ln in ("creator", "initial-creator") and (e.text or "").strip():
                meta.setdefault("author", e.text.strip())
    try:
        final.set_metadata(meta)
        final.subset_fonts()
    except Exception:  # noqa: BLE001
        pass
    if final.page_count == 0:
        raise MediaError("This document has no content.")
    final.save(str(out), garbage=3, deflate=True)
    final.close()
    return str(out)
