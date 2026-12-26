"""Readers for books and web pages: HTML, EPUB, FB2, plain text, Markdown, and PDF (recovering headings and paragraphs)."""
import html as _html
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

from .docmodel import Cell, Doc, Image, Para, Rule, Run, Table, clean, make_image, merge_runs
from .media import MediaError

BLOCK_TAGS = {"p", "div", "section", "article", "header", "footer", "aside", "main", "nav", "figure", "figcaption", "dd", "dt",
              "dl", "address", "details", "summary", "center", "form", "fieldset", "caption"}
SKIP_TAGS = {"script", "style", "head", "title", "noscript", "svg", "template", "audio", "video", "iframe", "object", "button",
             "select", "textarea"}
VOID = {"br", "hr", "img", "meta", "link", "input", "col", "wbr", "source", "area", "base"}


_NAMED = {"white": "#ffffff", "black": "#000000", "red": "#ff0000", "blue": "#0000ff", "green": "#008000", "gray": "#808080",
          "grey": "#808080", "orange": "#ffa500", "navy": "#000080", "yellow": "#ffff00"}


def _css(style):
    out = {}
    for part in (style or "").split(";"):
        k, _, v = part.partition(":")
        if v.strip():
            out[k.strip().lower()] = v.strip()
    return out


def _css_color(v):
    v = (v or "").strip().lower()
    m = re.fullmatch(r"#([0-9a-f]{3})", v)
    if m:
        return "#" + "".join(ch * 2 for ch in m.group(1))
    if re.fullmatch(r"#[0-9a-f]{6}", v):
        return v
    m = re.fullmatch(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", v)
    if m:
        return "#%02x%02x%02x" % tuple(min(255, int(x)) for x in m.groups())
    return _NAMED.get(v, "")


def _css_pt(v):
    m = re.fullmatch(r"\s*(-?[\d.]+)\s*(pt|px|cm|mm|in)?\s*", v or "")
    if not m:
        return None
    return float(m.group(1)) * {"pt": 1.0, "px": 0.75, "cm": 72 / 2.54, "mm": 72 / 25.4, "in": 72.0, None: 0.75}[m.group(2)]


def _css_line(v):
    """'1.5pt solid #c55a11' -> (1.5, '#c55a11'); 'none' -> None."""
    if not v or "none" in v.split() or v.strip() == "0":
        return None
    parts = v.split()
    w = next((_css_pt(x) for x in parts if _css_pt(x) is not None), 0.75)
    col = next((c for c in (_css_color(x) for x in parts) if c), "#000000")
    return (max(0.25, w), col)


def _box(css, prop):
    """The four sides of a CSS shorthand ('padding') or per-side ('border') property: {'t','l','b','r'} -> raw value."""
    out = {}
    base = css.get(prop)
    for k, nm in (("t", "top"), ("l", "left"), ("b", "bottom"), ("r", "right")):
        v = css.get(f"{prop}-{nm}")
        if v is not None:
            out[k] = v
    if base is not None:
        vals = base.split() if prop != "border" else [base]
        if prop != "border":
            seq = {1: [0, 0, 0, 0], 2: [0, 1, 0, 1], 3: [0, 1, 2, 1], 4: [0, 1, 2, 3]}.get(len(vals))
            if seq:
                for k, i in zip("trbl", seq):
                    out.setdefault(k, vals[i])
        else:
            for k in "tlbr":
                out.setdefault(k, base)
    return out


class _Html(HTMLParser):
    def __init__(self, resolver=None):
        super().__init__(convert_charrefs=True)
        self.resolver = resolver
        self.doc = Doc()
        self.out = self.doc.blocks              # where finished blocks go (swaps inside table cells)
        self.runs = []
        self.fmt = Counter()
        self.links = []
        self.lists = []                          # [ordered, depth]
        self.skip = 0
        self.pre = 0
        self.kind = None                         # (kind, level, ordered) of the paragraph being built
        self.tables = []
        self.in_title = False
        self.title = ""
        self.quote = 0
        self.styles = []                         # open <span>/<font> run styles: (tag, changes)
        self.pfmt = None                         # paragraph look (lines, shading, spacing) from the block tag being built

    # --- paragraph handling
    def flush(self, force_kind=None):
        rs = merge_runs(self.runs)
        self.runs = []
        text = "".join(r.text for r in rs)
        kind, level, ordered = self.kind or ("p", 1, False)
        self.kind = None
        if not text.strip():
            return
        if kind == "p" and self.quote:
            kind = "quote"
        if kind == "h":
            for r in rs:
                r.b = False
        if kind == "pre":
            self.out.append(Para([Run(text.strip("\n"))], "code"))
            return
        if kind != "pre":
            first = rs[0]
            first.text = first.text.lstrip()
            rs[-1].text = rs[-1].text.rstrip()
            rs = [r for r in rs if r.text]
        fm, self.pfmt = self.pfmt or {}, None
        self.out.append(Para(rs, kind, level, ordered, fmt=fm))

    def add_text(self, t):
        if not t or self.skip:
            return
        if self.in_title:
            self.title += t
            return
        if not self.pre:
            t = re.sub(r"[ \t\r\n\f]+", " ", t)
            if not self.runs and t.strip() == "":
                return
            if self.runs and self.runs[-1].text.endswith(" ") and t.startswith(" "):
                t = t[1:]
        f = self.fmt
        st = {}
        for _tag, ch in self.styles:
            st.update(ch)
        self.runs.append(Run(clean(t), f["b"] > 0 or bool(st.get("b")), f["i"] > 0 or bool(st.get("i")), f["u"] > 0 or bool(st.get("u")),
                             f["s"] > 0, f["sup"] > 0, f["sub"] > 0, self.links[-1] if self.links else "",
                             color=st.get("color", ""), size=st.get("size", 0.0), font=st.get("font", "")))

    def handle_data(self, data):
        self.add_text(data)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self.in_title = True
            return
        if tag in SKIP_TAGS:
            if tag not in VOID:
                self.skip += 1
            return
        if self.skip:
            return
        if tag in ("span", "font"):
            css = _css(a.get("style"))
            ch = {}
            col = _css_color(css.get("color") or a.get("color"))
            if col:
                ch["color"] = col
            fs = _css_pt(css.get("font-size", "")) if "font-size" in css and not css["font-size"].endswith(("%", "em")) else None
            if fs:
                ch["size"] = round(fs, 1)
            ff = (css.get("font-family") or a.get("face") or "").split(",")[0].strip(" '\"")
            if ff and ff.lower() not in ("serif", "sans-serif", "monospace", "inherit"):
                ch["font"] = ff
            if css.get("font-weight", "") in ("bold", "700", "800", "900"):
                ch["b"] = True
            if css.get("font-style") == "italic":
                ch["i"] = True
            if "underline" in css.get("text-decoration", ""):
                ch["u"] = True
            self.styles.append((tag, ch))
        elif tag in ("b", "strong"):
            self.fmt["b"] += 1
        elif tag in ("i", "em", "cite", "dfn", "var"):
            self.fmt["i"] += 1
        elif tag in ("u", "ins"):
            self.fmt["u"] += 1
        elif tag in ("s", "strike", "del"):
            self.fmt["s"] += 1
        elif tag == "sup":
            self.fmt["sup"] += 1
        elif tag == "sub":
            self.fmt["sub"] += 1
        elif tag == "a":
            self.links.append(a.get("href") or "")
        elif tag == "br":
            self.add_text("\n") if not self.pre else self.add_text("\n")
        elif tag == "hr":
            self.flush()
            self.out.append(Rule(False))
        elif re.fullmatch(r"h[1-6]", tag):
            self.flush()
            self.kind = ("h", int(tag[1]), False)
            self.pfmt = self._para_look(a)
        elif tag in ("ul", "ol"):
            self.flush()
            self.lists.append(tag == "ol")
        elif tag == "li":
            self.flush()
            self.kind = ("li", max(0, len(self.lists) - 1), bool(self.lists and self.lists[-1]))
        elif tag == "pre":
            self.flush()
            self.pre += 1
            self.kind = ("pre", 1, False)
        elif tag == "blockquote":
            self.flush()
            self.quote += 1
        elif tag == "table":
            self.flush()
            self.tables.append({"rows": [], "row": None, "cell": None, "saved": self.out, "header": False, "css": _css(a.get("style")),
                                "cols": [], "border_attr": a.get("border")})
        elif tag == "tr" and self.tables:
            self._end_cell()
            t = self.tables[-1]
            if t["row"]:
                t["rows"].append(t["row"])
            t["row"] = []
        elif tag == "col" and self.tables:
            w = _css_pt(_css(a.get("style")).get("width", ""))
            self.tables[-1]["cols"].append(w or 0.0)
        elif tag in ("td", "th") and self.tables:
            self.flush()
            self._end_cell()
            t = self.tables[-1]
            if t["row"] is None:
                t["row"] = []
            span = a.get("colspan", "1")
            t["cell"] = Cell([], int(span) if span.isdigit() and 0 < int(span) < 50 else 1, tag == "th")
            css = _css(a.get("style"))
            c = t["cell"]
            bg = _css_color(css.get("background-color") or css.get("background") or a.get("bgcolor"))
            c.fill = bg
            if a.get("rowspan", "").isdigit() and 1 < int(a["rowspan"]) < 200:
                c.rowspan = int(a["rowspan"])
            sides = {k: v for k, v in _box(css, "border").items()}
            if sides:
                c.borders = {k: _css_line(sides.get(k)) if k in sides else None for k in "tlbr"}
            pads = _box(css, "padding")
            if pads:
                c.pad = tuple(_css_pt(pads.get(k, "")) or 0.0 for k in "tlbr")
            va = css.get("vertical-align", "")
            c.valign = {"middle": "center", "bottom": "bottom"}.get(va, "")
            if c.fill and c.header:
                c.header = False                         # shaded by the file itself
            self.out = t["cell"].blocks
        elif tag == "img":
            self.flush()
            src = a.get("src") or ""
            data = None
            if self.resolver:
                try:
                    data = self.resolver(src)
                except Exception:  # noqa: BLE001
                    data = None
            if data:
                im = make_image(data, a.get("alt") or "")
                if im:
                    self.out.append(im)
        elif tag in BLOCK_TAGS:
            self.flush()
            if tag == "p":
                self.pfmt = self._para_look(a)

    @staticmethod
    def _para_look(a):
        """Lines, shading and spacing a paragraph's own style attribute asks for."""
        css = _css(a.get("style"))
        f = {}
        for key, prop in (("before", "margin-top"), ("after", "margin-bottom"), ("left", "margin-left"), ("right", "margin-right")):
            v = _css_pt(css.get(prop, ""))
            if v is not None:
                f[key] = v
        if "margin" in css:
            for k, key in (("t", "before"), ("b", "after"), ("l", "left"), ("r", "right")):
                v = _css_pt(_box(css, "margin").get(k, ""))
                if v is not None:
                    f.setdefault(key, v)
        bd = {}
        pads = _box(css, "padding")
        for k, v in _box(css, "border").items():
            ln = _css_line(v)
            if ln:
                bd[k] = ln + (_css_pt(pads.get(k, "")) or 0.0,)
        if bd:
            f["bdr"] = bd
        sh = _css_color(css.get("background-color") or css.get("background"))
        if sh:
            f["shade"] = sh
        return f

    @staticmethod
    def _finish_table(rows, t):
        # rows below a tall cell have no cell of their own in HTML: put placeholders where it covers them
        active = {}
        for r in rows:
            new, col, i = [], 0, 0
            cells = list(r)
            while cells or col in active:
                if col in active:
                    span, left = active[col]
                    ph = Cell([Para([Run("")])], span)
                    ph.vmerge = True
                    new.append(ph)
                    active[col][1] -= 1
                    if active[col][1] <= 0:
                        del active[col]
                    col += span
                    continue
                c = cells.pop(0)
                new.append(c)
                if c.rowspan > 1:
                    active[col] = [c.colspan, c.rowspan - 1]
                col += c.colspan
            r[:] = new
        tb = Table(rows)
        css = t.get("css") or {}
        ncols = max((sum(c.colspan for c in r) for r in rows), default=0)
        if len(t["cols"]) == ncols and all(t["cols"]):
            tb.widths = list(t["cols"])
        tb.left = _css_pt(css.get("margin-left", "")) or 0.0
        if css.get("border-style") == "none" or css.get("border") == "none":
            tb.borders = False
        return tb

    def _end_cell(self):
        if not self.tables:
            return
        t = self.tables[-1]
        if t["cell"] is not None:
            self.flush()
            c = t["cell"]
            if not c.blocks:
                c.blocks.append(Para([Run("")]))
            t["row"].append(c)
            t["cell"] = None
            self.out = t["saved"]

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
            return
        if tag in SKIP_TAGS:
            if self.skip and tag not in VOID:
                self.skip -= 1
            return
        if self.skip:
            return
        if tag in ("span", "font"):
            for i in range(len(self.styles) - 1, -1, -1):
                if self.styles[i][0] == tag:
                    del self.styles[i]
                    break
        elif tag in ("b", "strong"):
            self.fmt["b"] = max(0, self.fmt["b"] - 1)
        elif tag in ("i", "em", "cite", "dfn", "var"):
            self.fmt["i"] = max(0, self.fmt["i"] - 1)
        elif tag in ("u", "ins"):
            self.fmt["u"] = max(0, self.fmt["u"] - 1)
        elif tag in ("s", "strike", "del"):
            self.fmt["s"] = max(0, self.fmt["s"] - 1)
        elif tag == "sup":
            self.fmt["sup"] = max(0, self.fmt["sup"] - 1)
        elif tag == "sub":
            self.fmt["sub"] = max(0, self.fmt["sub"] - 1)
        elif tag == "a":
            if self.links:
                self.links.pop()
        elif re.fullmatch(r"h[1-6]", tag) or tag in ("li", "pre", "p") or tag in BLOCK_TAGS:
            self.flush()
            if tag == "pre":
                self.pre = max(0, self.pre - 1)
        elif tag in ("ul", "ol"):
            self.flush()
            if self.lists:
                self.lists.pop()
        elif tag == "blockquote":
            self.flush()
            self.quote = max(0, self.quote - 1)
        elif tag in ("td", "th"):
            self._end_cell()
        elif tag == "tr":
            self._end_cell()
            if self.tables and self.tables[-1]["row"] is not None:
                self.tables[-1]["rows"].append(self.tables[-1]["row"])
                self.tables[-1]["row"] = None
        elif tag == "table" and self.tables:
            self._end_cell()
            t = self.tables.pop()
            if t["row"]:
                t["rows"].append(t["row"])
            self.out = t["saved"]
            rows = [r for r in t["rows"] if r]
            if rows:
                if not any(c.header for c in rows[0]) and len(rows) > 1 and all(c.text for c in rows[0]) \
                        and all(not isinstance(b, Image) for c in rows[0] for b in c.blocks):
                    pass                                  # keep it as the page wrote it
                self.out.append(self._finish_table(rows, t))

    def finish(self):
        while self.tables:
            self.handle_endtag("table")
        self.flush()
        return self.doc


def html_to_doc(text, resolver=None):
    p = _Html(resolver)
    try:
        p.feed(text)
        p.close()
    except Exception:  # noqa: BLE001
        pass
    d = p.finish()
    d.title = p.title.strip()
    return d


def _decode(raw):
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", "replace")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", "replace")
    m = re.search(rb'charset=["\']?([A-Za-z0-9_-]+)', raw[:3000]) or re.search(rb'encoding=["\']([A-Za-z0-9_-]+)', raw[:200])
    for enc in ([m.group(1).decode("ascii")] if m else []) + ["utf-8", "cp1252"]:
        try:
            return raw.decode(enc)
        except (UnicodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


def read_html(path):
    p = Path(path)
    raw = p.read_bytes()
    base = p.parent

    def resolve(src):
        if src.startswith("data:"):
            import base64
            m = re.match(r"data:[^;,]*(;base64)?,(.*)", src, re.S)
            if m:
                return base64.b64decode(m.group(2)) if m.group(1) else unquote(m.group(2)).encode("latin-1")
            return None
        if re.match(r"[a-z]+:", src):
            return None
        f = (base / unquote(src.split("#")[0].split("?")[0])).resolve()
        return f.read_bytes() if f.is_file() and f.stat().st_size < 15_000_000 else None

    d = html_to_doc(_decode(raw), resolve)
    return d


# ------------------------------------------------------------------ EPUB
def read_epub(path):
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise MediaError("This e-book is damaged.")
    names = z.namelist()
    if "META-INF/encryption.xml" in names:
        enc = z.read("META-INF/encryption.xml")
        if b"EncryptedData" in enc and (b"adobe" in enc.lower() or b"ns.adobe.com" in enc or b"idpf.org/2008/embedding" not in enc):
            # font obfuscation is fine; real content encryption (DRM) is not
            if b"http://www.idpf.org/2008/embedding" not in enc and b"fontobfuscation" not in enc:
                raise MediaError("This book is copy-protected (DRM). Copy protection is not removed, so it can't be opened here.")
    try:
        cont = ET.fromstring(z.read("META-INF/container.xml"))
        rootfile = next(e for e in cont.iter() if e.tag.endswith("rootfile")).get("full-path")
        opf = ET.fromstring(z.read(rootfile))
    except (KeyError, StopIteration, ET.ParseError):
        raise MediaError("This does not look like a valid e-book.")
    base = posixpath.dirname(rootfile)
    manifest = {}
    for it in opf.iter():
        if it.tag.endswith("}item"):
            manifest[it.get("id")] = (posixpath.normpath(posixpath.join(base, unquote(it.get("href", "")))), it.get("media-type", ""))
    spine = [manifest[r.get("idref")] for r in opf.iter() if r.tag.endswith("}itemref") and r.get("idref") in manifest]
    doc = Doc()
    for e in opf.iter():
        if e.tag.endswith("}title") and e.text and not doc.title:
            doc.title = e.text.strip()
        elif e.tag.endswith("}creator") and e.text and not doc.author:
            doc.author = e.text.strip()
        elif e.tag.endswith("}language") and e.text and not doc.lang:
            doc.lang = e.text.strip()
    first = True
    total = 0
    for part, mt in spine:
        if "html" not in mt and not part.lower().endswith((".xhtml", ".html", ".htm")):
            continue
        try:
            text = _decode(z.read(part))
        except KeyError:
            continue
        pdir = posixpath.dirname(part)

        def resolve(src, pdir=pdir):
            if src.startswith("data:") or re.match(r"[a-z]+:", src):
                return None
            f = posixpath.normpath(posixpath.join(pdir, unquote(src.split("#")[0])))
            try:
                if z.getinfo(f).file_size > 15_000_000:
                    return None
                return z.read(f)
            except KeyError:
                return None

        sub = html_to_doc(text, resolve)
        if not sub.blocks:
            continue
        if not first:
            doc.blocks.append(Rule(True))
        doc.blocks.extend(sub.blocks)
        first = False
        total += len(sub.blocks)
    if not doc.blocks:
        raise MediaError("There is no readable text in this e-book.")
    return doc


# ------------------------------------------------------------------ FB2
def read_fb2(path):
    p = Path(path)
    raw = p.read_bytes()
    if p.suffix.lower() == ".fbz" or raw[:2] == b"PK":
        z = zipfile.ZipFile(path)
        raw = z.read(next(n for n in z.namelist() if n.lower().endswith(".fb2")))
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        raise MediaError("This FictionBook file is damaged.")

    def loc(e):
        return e.tag.split("}")[-1]

    bins = {}
    for b in root:
        if loc(b) == "binary":
            import base64
            try:
                bins[b.get("id")] = base64.b64decode(b.text or "")
            except Exception:  # noqa: BLE001
                pass
    doc = Doc()
    desc = next((e for e in root if loc(e) == "description"), None)
    if desc is not None:
        for e in desc.iter():
            if loc(e) == "book-title" and e.text:
                doc.title = e.text.strip()
            elif loc(e) == "author":
                nm = " ".join((x.text or "").strip() for x in e if loc(x) in ("first-name", "last-name") and x.text)
                doc.author = doc.author or nm
            elif loc(e) == "lang" and e.text:
                doc.lang = e.text.strip()

    def runs_of(e, st=None, out=None):
        st = st or {}
        out = [] if out is None else out
        if e.text:
            out.append(Run(clean(e.text), **st))
        for c in e:
            n = loc(c)
            s2 = dict(st)
            if n in ("strong",):
                s2["b"] = True
            elif n in ("emphasis", "cite"):
                s2["i"] = True
            elif n == "strikethrough":
                s2["s"] = True
            elif n == "sup":
                s2["sup"] = True
            elif n == "sub":
                s2["sub"] = True
            if n == "a":
                s2["link"] = c.get("{http://www.w3.org/1999/xlink}href") or c.get("href") or ""
                if not s2["link"].startswith("http"):
                    s2["link"] = ""
            if n != "image":
                runs_of(c, s2, out)
            if c.tail:
                out.append(Run(clean(c.tail), **st))
        return out

    def section(sec, depth):
        for c in sec:
            n = loc(c)
            if n == "title":
                txt = " ".join(" ".join(("".join(x.itertext())).split()) for x in c if loc(x) == "p").strip() or " ".join("".join(c.itertext()).split())
                if txt:
                    doc.add(Para([Run(txt)], "h", min(depth, 6)))
            elif n == "section":
                section(c, depth + 1)
            elif n in ("p", "subtitle", "text-author"):
                rs = merge_runs(runs_of(c))
                if "".join(r.text for r in rs).strip():
                    if n == "subtitle":
                        for r in rs:
                            r.b = True
                    doc.add(Para(rs, "p"))
            elif n == "empty-line":
                pass
            elif n in ("poem", "cite", "stanza"):
                section(c, depth)
            elif n == "v":
                rs = merge_runs(runs_of(c))
                doc.add(Para(rs, "p"))
            elif n == "epigraph":
                section(c, depth)
            elif n == "image":
                href = c.get("{http://www.w3.org/1999/xlink}href") or c.get("href") or ""
                data = bins.get(href.lstrip("#"))
                if data:
                    im = make_image(data)
                    if im:
                        doc.add(im)
            elif n == "table":
                rows = []
                for tr in c:
                    cells = [Cell([Para(merge_runs(runs_of(td)))], 1, loc(td) == "th") for td in tr]
                    if cells:
                        rows.append(cells)
                if rows:
                    doc.add(Table(rows))

    for body in root:
        if loc(body) == "body" and body.get("name") != "notes":
            section(body, 1)
    if not doc.blocks:
        raise MediaError("There is no readable text in this FictionBook file.")
    return doc


# ------------------------------------------------------------------ plain text and Markdown
def _inline_md(text):
    runs = []
    pos = 0
    pat = re.compile(r"(\*\*\*(.+?)\*\*\*)|(\*\*(.+?)\*\*)|(__(.+?)__)|(\*(?!\s)(.+?)(?<!\s)\*)|(_(?!\s)(.+?)(?<!\s)_)|(~~(.+?)~~)|"
                     r"(`([^`]+)`)|(\[([^\]]+)\]\(([^)\s]+)[^)]*\))")
    for m in pat.finditer(text):
        if m.start() > pos:
            runs.append(Run(text[pos:m.start()]))
        if m.group(2):
            runs.append(Run(m.group(2), b=True, i=True))
        elif m.group(4) or m.group(6):
            runs.append(Run(m.group(4) or m.group(6), b=True))
        elif m.group(8) or m.group(10):
            runs.append(Run(m.group(8) or m.group(10), i=True))
        elif m.group(12):
            runs.append(Run(m.group(12), s=True))
        elif m.group(14):
            runs.append(Run(m.group(14)))
        elif m.group(16):
            runs.append(Run(m.group(16), link=m.group(17)))
        pos = m.end()
    if pos < len(text):
        runs.append(Run(text[pos:]))
    return merge_runs(runs) or [Run(text)]


def read_markdown(path):
    text = _decode(Path(path).read_bytes()).replace("\r\n", "\n").replace("\r", "\n")
    doc = Doc()
    lines = text.split("\n")
    i = 0
    para_buf = []

    def flush():
        if para_buf:
            doc.add(Para(_inline_md(" ".join(s.strip() for s in para_buf))))
            para_buf.clear()

    while i < len(lines):
        ln = lines[i]
        if ln.strip().startswith("```"):
            flush()
            i += 1
            code = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            doc.add(Para([Run("\n".join(code))], "code"))
            i += 1
            continue
        m = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", ln)
        if m:
            flush()
            doc.add(Para(_inline_md(m.group(2)), "h", len(m.group(1))))
        elif i + 1 < len(lines) and ln.strip() and re.match(r"^=+\s*$", lines[i + 1]):
            flush()
            doc.add(Para(_inline_md(ln.strip()), "h", 1))
            i += 1
        elif i + 1 < len(lines) and ln.strip() and re.match(r"^-{2,}\s*$", lines[i + 1]) and not para_buf:
            flush()
            doc.add(Para(_inline_md(ln.strip()), "h", 2))
            i += 1
        elif re.match(r"^\s*([-*+])\s+", ln) or re.match(r"^\s*\d+[.)]\s+", ln):
            flush()
            ind = len(ln) - len(ln.lstrip())
            ordered = bool(re.match(r"^\s*\d+[.)]", ln))
            body = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", ln)
            doc.add(Para(_inline_md(body), "li", min(ind // 2, 5), ordered))
        elif re.match(r"^\s*(-{3,}|\*{3,}|_{3,})\s*$", ln):
            flush()
            doc.add(Rule(False))
        elif ln.strip().startswith(">"):
            flush()
            doc.add(Para(_inline_md(ln.strip().lstrip(">").strip()), "quote"))
        elif "|" in ln and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$", lines[i + 1]):
            flush()
            rows = []
            hdr = [c.strip() for c in ln.strip().strip("|").split("|")]
            rows.append([Cell([Para(_inline_md(c))], 1, True) for c in hdr])
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append([Cell([Para(_inline_md(c.strip()))]) for c in lines[i].strip().strip("|").split("|")])
                i += 1
            doc.add(Table(rows))
            continue
        elif not ln.strip():
            flush()
        else:
            para_buf.append(ln)
        i += 1
    flush()
    if not doc.blocks:
        raise MediaError("This file has no text in it.")
    return doc


def read_text(path):
    raw = Path(path).read_bytes()
    text = _decode(raw).replace("\r\n", "\n").replace("\r", "\n")
    doc = Doc()
    blocks = [b for b in re.split(r"\n\s*\n", text) if b.strip()]
    for b in blocks:
        lines = [ln.rstrip() for ln in b.split("\n")]
        avg = sum(len(l) for l in lines) / max(1, len(lines))
        # hard-wrapped lines (about the same length, no list marks) are joined; short lines (poems, lists) are kept
        if len(lines) > 1 and avg > 45 and not any(re.match(r"\s*([-*\u2022]|\d+[.)])\s", l) for l in lines):
            doc.add(Para([Run(clean(" ".join(l.strip() for l in lines)))]))
        elif len(lines) > 1:
            doc.add(Para([Run(clean("\n".join(lines)))]))
        else:
            doc.add(Para([Run(clean(lines[0].strip()))]))
    if not doc.blocks:
        raise MediaError("This file has no text in it.")
    return doc


# ------------------------------------------------------------------ PDF (and anything MuPDF can open page by page)
def _norm_hf(t):
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", t.strip().lower()))


def _pdf_font(name):
    """'ABCDEF+Calibri-BoldItalic' -> 'Calibri'."""
    n = re.sub(r"^[A-Z]{6}\+", "", name or "")
    n = re.sub(r"[-,](Bold|Italic|Oblique|BoldItalic|BoldOblique|Regular|Roman|Medium|Semibold|Light|MT|PS|PSMT)+.*$", "", n)
    n = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", n) if " " not in n and not n.islower() else n
    n = re.sub(r"\s+(Reg\w*|Bold|Italic|Roman|Book)$", "", n.replace("MT", "").strip())
    return n.strip()


def _line_align(ln, page):
    """'center' or 'right' when a line sits that way on the page, else ''."""
    pw = ln.get("pw") or page.get("w") or 0
    if not pw:
        return ""
    x0, x1 = ln["bbox"][0], ln["bbox"][2]
    ml, mr = (page.get("ml") or 0), (page.get("mr") or 0)
    width = x1 - x0
    avail = pw - ml - mr
    if avail <= 0 or width > 0.85 * avail:
        return ""
    if abs((x0 + x1) / 2 - pw / 2) < 8 and x0 - ml > 12:
        return "center"
    if abs((pw - mr) - x1) < 4 and x0 - ml > 0.35 * avail:
        return "right"
    return ""


def _group_align(lines, page):
    al = {_line_align(l, page) for l in lines}
    return al.pop() if len(al) == 1 else ""


def _pdf_tables(pg):
    """Tables on a PDF page as [(bbox, rows)] (rows = lists of cell text, "" where empty, None where the cell continues the one on
    its left).  Ruled tables are found from their lines; tables without lines are found from text that sits in aligned columns,
    and only when it clearly looks like a table (3+ rows, short cells, most of them filled)."""
    found = []

    def clean_rows(tb):
        rows = []
        for r in tb.extract():
            row, prev_text = [], False
            for c in r:
                if c is None:
                    row.append(None if prev_text else "")
                else:
                    row.append(re.sub(r"\s+", " ", c.replace("\n", " ")).strip())
                    prev_text = True
            rows.append(row)
        rows = [r for r in rows if any(c for c in r)]
        return rows

    try:
        has_lines = len(pg.get_drawings()) >= 4
    except Exception:  # noqa: BLE001
        has_lines = False
    seen = []
    if has_lines:
        try:
            for tb in pg.find_tables().tables:
                rows = clean_rows(tb)
                if len(rows) >= 2 and max(len(r) for r in rows) >= 2:
                    found.append((tuple(tb.bbox), rows))
                    seen.append(tuple(tb.bbox))
        except Exception:  # noqa: BLE001
            pass
    # no ruling lines: look for aligned columns of short text
    try:
        words = pg.get_text("words")
        rows_y = {}
        for w in words:
            rows_y.setdefault(round(w[3] / 3), []).append(w)
        gappy = 0
        for ws in rows_y.values():
            ws.sort(key=lambda w: w[0])
            size = max(w[3] - w[1] for w in ws)
            if any(b[0] - a[2] > size * 1.6 for a, b in zip(ws, ws[1:])):
                gappy += 1
        if gappy >= 3:
            for tb in pg.find_tables(strategy="text", min_words_horizontal=2, min_words_vertical=2).tables:
                bb = tuple(tb.bbox)
                if any(abs(bb[1] - o[1]) < 4 and abs(bb[3] - o[3]) < 4 for o in seen):
                    continue
                if any(bb[0] >= o[0] - 2 and bb[2] <= o[2] + 2 and bb[1] >= o[1] - 2 and bb[3] <= o[3] + 2 for o in seen):
                    continue
                rows = clean_rows(tb)
                if len(rows) < 3:
                    continue
                ncol = max(len(r) for r in rows)
                cells = [c for r in rows for c in r]
                filled = [c for c in cells if c]
                if not (2 <= ncol <= 10) or len(filled) < 0.7 * len(cells):
                    continue
                if max((len(c.split()) for c in filled), default=0) > 9 or sum(len(c.split()) for c in filled) / max(1, len(filled)) > 4:
                    continue
                if any(len(r) != ncol for r in rows):
                    continue
                found.append((bb, rows))
    except Exception:  # noqa: BLE001
        pass
    return found


def _table_block(rows):
    ncol = max(len(r) for r in rows)
    out = []
    for r in rows:
        r = list(r) + [""] * (ncol - len(r))
        cells = []
        for c in r:
            if c is None and cells:
                cells[-1].colspan += 1
            else:
                cells.append(Cell([Para([Run(c or "")])], 1, False))
        out.append(cells)
    if len(out) > 1 and all(c.text for c in out[0]):
        for c in out[0]:
            c.header = True
    return Table(out)


def read_pdf(path, progress=None, max_pages=None, pages=None, password=None, layout=None, find_tables=True):
    """Rebuild paragraphs and headings from a PDF (or MOBI/XPS/CBZ laid out as pages).  Best effort: a PDF stores where
    letters sit, not paragraphs, so complicated layouts come out simpler."""
    import pymupdf
    try:
        src = pymupdf.open(str(path))
    except Exception:
        raise MediaError("This file can't be opened. It may be damaged, or protected by DRM (copy protection), which is not removed.")
    if src.needs_pass and not (password and src.authenticate(password)):
        raise MediaError("This file is password-protected.")
    if src.is_reflowable:
        src.layout(rect=pymupdf.paper_rect("a5"), fontsize=11)
    n = src.page_count
    rng = list(range(n)) if pages is None else [p for p in pages if 0 <= p < n]
    if max_pages:
        rng = rng[:max_pages]
    doc = Doc()
    md = src.metadata or {}
    doc.title = (md.get("title") or "").strip()
    doc.author = (md.get("author") or "").strip()
    # pass 1: collect lines with sizes
    pages_lines, sizes, hf_count = [], Counter(), Counter()
    fonts_used, page_dims, extents = Counter(), Counter(), []
    toc = src.get_toc() if src.is_pdf or True else []
    toc_titles = {re.sub(r"\s+", " ", t[1]).strip().lower(): min(t[0], 6) for t in toc if t[1].strip()}
    for k, pn in enumerate(rng):
        pg = src.load_page(pn)
        d = pg.get_text("dict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_PRESERVE_IMAGES)
        H = pg.rect.height
        blocks = []
        for b in d["blocks"]:
            if b["type"] == 0:
                lines = []
                for ln in b["lines"]:
                    spans = [s for s in ln["spans"] if s["text"].strip() or s["text"]]
                    txt = "".join(s["text"] for s in spans)
                    if not txt.strip():
                        continue
                    big = max(spans, key=lambda s: len(s["text"]))
                    lines.append({"spans": spans, "text": txt, "size": round(big["size"], 1), "bbox": ln["bbox"],
                                  "bold": bool(big["flags"] & 16) or "bold" in big["font"].lower()})
                    for s in spans:
                        sizes[round(s["size"], 1)] += len(s["text"].strip())
                        fonts_used[_pdf_font(s["font"])] += len(s["text"].strip())
                if lines:
                    blocks.append(("t", b["bbox"], lines))
            elif b["type"] == 1 and b.get("image"):
                blocks.append(("i", b["bbox"], b))
        page_dims[(round(pg.rect.width), round(pg.rect.height))] += 1
        for bk in blocks:
            if bk[0] == "t":
                for l in bk[2]:
                    l["pw"] = pg.rect.width
        tx = [l["bbox"] for bk in blocks if bk[0] == "t" for l in bk[2]]
        if tx:
            extents.append((min(b[0] for b in tx), min(b[1] for b in tx), pg.rect.width - max(b[2] for b in tx), pg.rect.height - max(b[3] for b in tx)))
        tbls = _pdf_tables(pg) if find_tables else []
        if tbls:
            def inside(bb):
                cx, cy = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2
                return any(t[0][0] - 2 <= cx <= t[0][2] + 2 and t[0][1] - 2 <= cy <= t[0][3] + 2 for t in tbls)
            kept = []
            for bk in blocks:
                if bk[0] == "t":
                    ls = [l for l in bk[2] if not inside(l["bbox"])]
                    if ls:
                        kept.append(("t", bk[1], ls))
                elif not inside(bk[1]):
                    kept.append(bk)
            blocks = kept
            for tb_bbox, tb_rows in tbls:
                pos = next((i for i, bk in enumerate(blocks) if bk[1][1] >= tb_bbox[1]), len(blocks))
                blocks.insert(pos, ("tbl", tb_bbox, tb_rows))
        seen_x = set()
        for info in pg.get_image_info(xrefs=True):
            xr = info.get("xref") or 0
            bb = info["bbox"]
            if xr <= 0 or (xr, round(bb[1])) in seen_x:
                continue
            seen_x.add((xr, round(bb[1])))
            try:
                data = src.extract_image(xr)["image"]
            except Exception:  # noqa: BLE001
                continue
            pos = next((i for i, bk in enumerate(blocks) if bk[1][1] >= bb[1]), len(blocks))
            blocks.insert(pos, ("i", bb, {"image": data}))
        for kind, bbox, payload in blocks:
            if kind == "t" and (bbox[3] < H * 0.07 or bbox[1] > H * 0.93):
                hf_count[_norm_hf(" ".join(l["text"] for l in payload))] += 1
        pages_lines.append((pg, blocks, pg.rect))
        if progress and k % 5 == 0:
            progress(0.45 * (k + 1) / len(rng), f"Reading page {k + 1} of {len(rng)}")
    body_size = sizes.most_common(1)[0][0] if sizes else 11.0
    body_font = fonts_used.most_common(1)[0][0] if fonts_used else ""
    if page_dims and len(page_dims) == 1 and extents:
        (pw0, ph0), = page_dims
        med = lambda i: sorted(e[i] for e in extents)[len(extents) // 2]            # noqa: E731
        doc.page = {"w": float(pw0), "h": float(ph0), "ml": max(18.0, min(med(0), 144.0)), "mt": max(18.0, min(med(1), 144.0)),
                    "mr": max(18.0, min(med(2), 144.0)), "mb": max(18.0, min(med(3), 144.0)), "font": body_font, "size": float(body_size)}
    heading_sizes = sorted({s for s, c in sizes.items() if s >= body_size * 1.22 and c > 3}, reverse=True)[:4]
    hf_min = max(3, int(len(rng) * 0.4))
    prev_open = None
    emit = []
    for k, (pg, blocks, rect) in enumerate(pages_lines):
        H = rect.height
        text_words = sum(len(l["text"].split()) for kd, bb, pl in blocks if kd == "t" for l in pl)
        for kind, bbox, payload in blocks:
            if kind == "tbl":
                emit.append(("table", payload, bbox[1] / H, bbox[3] / H))
                continue
            if kind == "i":
                w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
                if w < 40 or h < 40:
                    continue
                if text_words > 12 and w * h > 0.7 * rect.width * rect.height:
                    continue                                    # the page picture under an invisible OCR text layer
                im = make_image(payload["image"])
                if im:
                    emit.append(("img", im))
                continue
            txt_all = " ".join(l["text"] for l in payload).strip()
            near_edge = bbox[3] < H * 0.07 or bbox[1] > H * 0.93
            if near_edge and (hf_count[_norm_hf(txt_all)] >= hf_min or re.fullmatch(r"[\s\-–—]*\d{1,4}[\s\-–—]*|page\s+\d+(\s+of\s+\d+)?", txt_all.lower())):
                continue
            # lines of this block -> paragraphs
            cur = []
            for ln in payload:
                head = 0
                tl = re.sub(r"\s+", " ", ln["text"]).strip().lower()
                if tl in toc_titles:
                    head = toc_titles[tl]
                elif heading_sizes and ln["size"] in heading_sizes and len(ln["text"]) < 160:
                    head = heading_sizes.index(ln["size"]) + 1
                li = re.match(r"^\s*([\u2022\u25cf\u25aa\u25e6\u2023\-\u2013*]|\d{1,3}[.)])\s+", ln["text"])
                if head:
                    if cur:
                        emit.append(("p", cur))
                        cur = []
                    if emit and emit[-1][0] == "h" and emit[-1][1] == head and ln["size"] == emit[-1][3]:
                        emit[-1] = ("h", head, emit[-1][2] + " " + re.sub(r"\s+", " ", ln["text"]).strip(), ln["size"], emit[-1][4])
                    else:
                        emit.append(("h", head, re.sub(r"\s+", " ", ln["text"]).strip(), ln["size"], _line_align(ln, doc.page)))
                elif li:
                    if cur:
                        emit.append(("p", cur))
                        cur = []
                    ordered = bool(re.match(r"^\s*\d", ln["text"]))
                    emit.append(("li", ln, ordered, li.end()))
                else:
                    cur.append(ln)
            if cur:
                emit.append(("p", cur))
        emit.append(("pagebreak",))
        if progress:
            progress(0.45 + 0.5 * (k + 1) / len(pages_lines), f"Building the text… page {k + 1}")
    # pass 2: turn emitted pieces into model blocks, joining paragraphs that continue across blocks/pages
    pending = None                                              # last paragraph runs, may continue on the next block
    out = doc.blocks

    def spans_runs(lines):
        runs = []
        for j, ln in enumerate(lines):
            for sp in ln["spans"]:
                bold = bool(sp["flags"] & 16) or "bold" in sp["font"].lower()
                ital = bool(sp["flags"] & 2) or "italic" in sp["font"].lower() or "oblique" in sp["font"].lower()
                fnt = _pdf_font(sp["font"])
                col = "#%06x" % sp.get("color", 0) if sp.get("color", 0) not in (0, None) else ""
                runs.append(Run(sp["text"], b=bold and ln["size"] <= body_size * 1.15, i=ital,
                                sup=bool(sp["flags"] & 1) and sp["size"] < body_size * 0.85,
                                font=fnt if fnt and fnt != body_font and "mono" not in fnt.lower() else "",
                                size=round(sp["size"], 1) if abs(sp["size"] - body_size) > 0.6 and ln["size"] <= body_size * 1.15 and not (sp["flags"] & 1) else 0.0,
                                color=col))
            nxt = lines[j + 1]["text"].lstrip() if j + 1 < len(lines) else ""
            last = runs[-1] if runs else None
            if last is not None and re.search(r"[A-Za-z\u00c0-\u024f]-\s*$", last.text) and nxt[:1].islower():
                last.text = re.sub(r"-\s*$", "", last.text)          # a word broken across two lines
            else:
                runs.append(Run(" "))
        return merge_runs(runs)

    def dehyphen(runs):
        return runs

    def end_para(runs, align=""):
        if not runs:
            return
        text = "".join(r.text for r in runs)
        if not text.strip():
            return
        runs[0].text = runs[0].text.lstrip()
        runs[-1].text = runs[-1].text.rstrip()
        out.append(Para([r for r in runs if r.text], align=align))

    para_runs = None
    para_align = ""
    li_base = None
    last_line_end = False
    prev_table, page_turned = None, False
    for item in emit:
        kind = item[0]
        if kind not in ("pagebreak", "table"):
            page_turned = False
        if kind == "p":
            lines = item[1]
            # split a block into paragraphs where a line is clearly indented or the previous line was short
            groups, cur = [], []
            for j, ln in enumerate(lines):
                if cur:
                    prev = cur[-1]
                    gap = ln["bbox"][1] - prev["bbox"][3]
                    indent = ln["bbox"][0] - prev["bbox"][0]
                    short_prev = (prev["bbox"][2] - prev["bbox"][0]) < 0.6 * max(l["bbox"][2] - l["bbox"][0] for l in lines) and prev["text"].rstrip()[-1:] in ".!?:;\"\u201d"
                    if gap > ln["size"] * 0.6 or (indent > ln["size"] * 0.8 and prev["text"].rstrip()[-1:] in ".!?:\"\u201d") or short_prev:
                        groups.append(cur)
                        cur = []
                cur.append(ln)
            if cur:
                groups.append(cur)
            for gi, g in enumerate(groups):
                runs = spans_runs(g)
                first = g[0]
                continues = False
                if para_runs is not None and gi == 0:
                    ptxt = "".join(r.text for r in para_runs).rstrip()
                    ftxt = first["text"].lstrip()
                    continues = bool(ptxt) and ptxt[-1] not in ".!?:;\"\u201d\u2019)" and ftxt[:1].islower() and first["size"] <= body_size * 1.1
                if continues:
                    para_runs.extend(runs)
                else:
                    if para_runs is not None:
                        end_para(dehyphen(merge_runs(para_runs)), para_align)
                    para_runs = runs
                    para_align = _group_align(g, doc.page)
        else:
            if para_runs is not None and kind in ("h", "li", "img", "table"):
                end_para(dehyphen(merge_runs(para_runs)), para_align)
                para_runs = None
            if kind != "li" and kind != "pagebreak":
                li_base = None
            if kind == "h":
                out.append(Para([Run(item[2])], "h", item[1], align=item[4]))
            elif kind == "li":
                ln, ordered, cut = item[1], item[2], item[3]
                rs = spans_runs([ln])
                drop = cut
                for r in rs:                                                  # remove the bullet or number
                    if drop <= 0:
                        break
                    k = min(drop, len(r.text))
                    r.text, drop = r.text[k:], drop - k
                rs = [r for r in rs if r.text]
                if rs:
                    rs[0].text = rs[0].text.lstrip()
                    rs[-1].text = rs[-1].text.rstrip()
                x0 = ln["bbox"][0]
                li_base = x0 if li_base is None else min(li_base, x0)
                out.append(Para(merge_runs(rs) or [Run("")], "li", max(0, min(5, int(round((x0 - li_base) / 18.0)))), ordered))
            elif kind == "img":
                out.append(item[1])
            elif kind == "table":
                rows = item[1]
                last = out[-1] if out else None
                if (prev_table is not None and last is prev_table[0] and prev_table[1] > 0.8 and item[2] < 0.2
                        and len(last.rows[0]) == len(rows[0]) and page_turned):
                    for r in _table_block(rows).rows:                          # a table that goes on over the page
                        if [c.text for c in r] != [c.text for c in last.rows[0]]:
                            last.rows.append(r)
                else:
                    tbl = _table_block(rows)
                    out.append(tbl)
                    last = tbl
                prev_table = (last, item[3])
            elif kind == "pagebreak":
                page_turned = True
            # "pagebreak": paragraphs may continue across it, nothing to do
    if para_runs is not None:
        end_para(dehyphen(merge_runs(para_runs)), para_align)
    if progress:
        progress(1.0, "Done")
    if not doc.blocks:
        raise MediaError("There is no text in this file. If it is a scan, run 🔠 Recognise text first.")
    doc.notes.append("PDF to editable text is a best effort: complicated layouts (columns, complex tables) come out simpler.")
    return doc
