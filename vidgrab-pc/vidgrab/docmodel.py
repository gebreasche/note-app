"""A small, format-neutral picture of a document: headings, paragraphs with bold/italic runs, lists, tables and pictures.

Every reader (DOCX, ODT, RTF, DOC, XLS, PPT, PDF, EPUB…) produces one of these, and every writer (HTML for the reader,
TXT, Markdown, EPUB, DOCX, PDF, FB2, RTF) consumes it — so any format can be turned into any other without an outside
program.
"""
import base64
import html as _html
import re
from dataclasses import dataclass, field
from typing import Optional

CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")
ETHIOPIC = re.compile(r"[ሀ-᎟ⶀ-⷟꬀-꬯]")


def clean(s):
    return CTRL.sub("", s or "")


@dataclass
class Run:
    text: str
    b: bool = False
    i: bool = False
    u: bool = False
    s: bool = False
    sup: bool = False
    sub: bool = False
    link: str = ""
    color: str = ""            # text colour "#rrggbb"
    size: float = 0.0          # points; 0 = the document's own size
    font: str = ""             # font family; "" = the document's own
    hl: str = ""               # background / highlight colour "#rrggbb"
    note: str = ""             # a comment attached to this text
    foot: str = ""             # a footnote: this run is its number, `foot` its text
    caps: str = ""             # "small" (small capitals) or "all" (all capitals)
    field: str = ""            # a field Word keeps up to date, as its instruction ("PAGE", "NUMPAGES", "SEQ Figure", "REF name \\h",
    #                            "PAGEREF name \\h"); `text` is the result shown meanwhile
    fend: bool = False         # a footnote marker that is an endnote (its text goes at the end of the document)
    cite: str = ""             # this text is a citation of the source with this id
    rev: str = ""              # a tracked change: "ins|author|date" (inserted text) or "del|author|date" (deleted text)
    fx: str = ""               # text effects, comma separated: "outline", "shadow"
    cc: str = ""               # a content control (form field): JSON {"kind", "title", "items", "ph"}
    xe: str = ""               # an index / table-of-authorities mark on this text: "main|sub|idx" or "long|short|toa:Category"

    def same_style(self, o):
        return ((self.b, self.i, self.u, self.s, self.sup, self.sub, self.link, self.color, self.size, self.font, self.hl, self.note, self.foot, self.field, self.caps, self.fend, self.cite, self.rev, self.fx, self.xe, self.cc) ==
                (o.b, o.i, o.u, o.s, o.sup, o.sub, o.link, o.color, o.size, o.font, o.hl, o.note, o.foot, o.field, o.caps, o.fend, o.cite, o.rev, o.fx, o.xe, o.cc))


@dataclass
class Para:
    runs: list
    kind: str = "p"                # p | h | li | quote | code
    level: int = 1                 # heading level 1-6, or list depth 0-5
    ordered: bool = False
    align: str = ""
    fmt: dict = field(default_factory=dict)   # exact spacing from the file: left, first, right, before, after (pt), line (multiple),
    #                                           exact (line height, pt), tabs [(pos pt, "left|right|center", leader)], keep_next, pagebreak

    @property
    def text(self):
        return "".join(r.text for r in self.runs)


@dataclass
class Cell:
    blocks: list
    colspan: int = 1
    header: bool = False
    fill: str = ""                 # background "#rrggbb"
    rowspan: int = 1               # the cell below(s) are `vmerge` placeholders
    vmerge: bool = False           # continues the cell above
    valign: str = ""               # "" | "center" | "bottom"
    borders: Optional[dict] = None  # None = the table's lines; else {"t"|"l"|"b"|"r": (width pt, "#rrggbb") or None for no line}
    pad: Optional[tuple] = None     # (top, left, bottom, right) padding in points; None = the usual

    @property
    def text(self):
        return " ".join(t for t in (text_of(b) for b in self.blocks) if t).strip()


@dataclass
class Table:
    rows: list                     # list[list[Cell]]
    widths: list = field(default_factory=list)   # column widths in points, when the file gives them (page view only)
    heights: list = field(default_factory=list)  # minimum row heights in points
    borders: Optional[bool] = None               # None = the usual thin grey lines, False = none, True = black lines
    left: float = 0.0                            # indent of the table from the text margin (pt)
    head: int = 0                                # leading rows repeated at the top of every page the table runs onto


@dataclass
class Image:
    data: bytes
    ext: str = "png"               # png | jpg | gif
    width: int = 0                 # pixels
    height: int = 0
    alt: str = ""
    wpt: float = 0.0               # size on the page in points (0 = from the pixels)
    hpt: float = 0.0
    anchor: Optional[dict] = None  # floating picture: {"x", "y" (pt from the page corner), "wrap": "square"|"none"|"top"}
    align: str = ""                # when inline: "center" | "right"
    before: float = 0.0            # space above the picture (pt) when inline
    left: float = 0.0              # indent from the text margin (pt) when inline


@dataclass
class Rule:
    """A page / slide / chapter divider."""
    page: bool = True
    sect: str = ""                      # a section break: "next" | "even" | "odd" | "continuous" (a plain page break when empty)


@dataclass
class Section:
    """A new section begins here: its own page size and margins (`page`), and `cols` = column widths in points ([] = one
    column) with `gap` between them.  `new_page` False = continues on the same page (a change of columns)."""
    page: dict = field(default_factory=dict)
    cols: list = field(default_factory=list)
    gap: float = 36.0
    new_page: bool = True


@dataclass
class ColBreak:
    """The next text goes to the next column of the section."""


@dataclass
class Doc:
    title: str = ""
    author: str = ""
    lang: str = ""
    blocks: list = field(default_factory=list)
    notes: list = field(default_factory=list)          # things the reader could not carry over ("pictures were skipped")
    page: dict = field(default_factory=dict)           # the file's own page: w, h, ml, mt, mr, mb (pt), font, size
    header: list = field(default_factory=list)         # blocks repeated at the top of every page
    footer: list = field(default_factory=list)
    sources: list = field(default_factory=list)        # bibliography sources: dicts with id, kind, author, title, year, publisher, url, ...

    def add(self, b):
        if b is not None:
            self.blocks.append(b)

    def has_text(self):
        return any(text_of(b).strip() for b in self.blocks)


def text_of(b):
    if isinstance(b, Para):
        return b.text
    if isinstance(b, Table):
        return " ".join(c.text for r in b.rows for c in r)
    return ""


def para(text, kind="p", level=1, **kw):
    return Para([Run(clean(text))], kind, level, **kw)


def merge_runs(runs):
    out = []
    for r in runs:
        if not r.text:
            continue
        if out and out[-1].same_style(r):
            out[-1].text += r.text
        else:
            out.append(Run(r.text, r.b, r.i, r.u, r.s, r.sup, r.sub, r.link, r.color, r.size, r.font, r.hl, r.note, r.foot, field=r.field, caps=r.caps, fend=r.fend, cite=r.cite, rev=r.rev, fx=r.fx, xe=r.xe, cc=r.cc))
    return out


def sniff_image(data):
    """-> (ext, w, h) for PNG/JPEG/GIF bytes, or None when it is not a picture a browser/Word can show."""
    try:
        from PIL import Image as PI
        import io
        im = PI.open(io.BytesIO(data))
        fmt = (im.format or "").upper()
        ext = {"PNG": "png", "JPEG": "jpg", "GIF": "gif"}.get(fmt)
        if ext:
            return ext, im.width, im.height
        # BMP/TIFF/WEBP/… -> PNG
        buf = io.BytesIO()
        im.convert("RGBA" if "A" in im.getbands() else "RGB").save(buf, "PNG")
        return "png", im.width, im.height, buf.getvalue()
    except Exception:  # noqa: BLE001
        return None


def make_image(data, alt=""):
    r = sniff_image(data)
    if not r:
        return None
    if len(r) == 4:
        return Image(r[3], "png", r[1], r[2], alt)
    return Image(data, r[0], r[1], r[2], alt)


# ------------------------------------------------------------------ HTML (also the form the reader opens)
MIME = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif"}
CSS = ("body{font-family:serif;line-height:1.35;} h1,h2,h3,h4,h5,h6{line-height:1.2;} table{border-collapse:collapse;margin:0.6em 0;} "
       "td,th{border:1px solid #999999;padding:2px 5px;vertical-align:top;} tr{page-break-inside:avoid;} th{background-color:#eeeeee;} "
       "img{max-width:100%;} pre{font-family:monospace;white-space:pre-wrap;} blockquote{margin-left:1.5em;} "
       ".slide{page-break-before:always;}")


def esc(s):
    return _html.escape(s, quote=False)


def _caps_text(text, mode):
    """Capitals drawn by hand (the PDF engine ignores the CSS ones): all capitals, or small capitals as smaller capitals."""
    if mode == "all":
        return esc(text.upper())
    out, small = [], False
    for ch in text:
        low = ch.islower()
        if low != small:
            out.append('</span>' if small else '<span style="font-size:82%">')
            small = low
        out.append(esc(ch.upper() if low else ch))
    if small:
        out.append("</span>")
    return "".join(out)


def run_html(r, fmt=False):
    t = (_caps_text(r.text, r.caps) if (fmt and r.caps) else esc(r.text)).replace("\n", "<br/>").replace("\t", "&#160;&#160;&#160;&#160;")
    t = re.sub(r"  +", lambda m: " " + "&#160;" * (len(m.group(0)) - 1), t)
    if r.b:
        t = f"<b>{t}</b>"
    if r.i:
        t = f"<i>{t}</i>"
    if r.u:
        t = f"<u>{t}</u>"
    if r.s:
        t = f"<s>{t}</s>"
    if r.foot:
        t = f'<sup id="fn{_html.escape(r.text)}">{t}</sup>'
    elif r.sup:
        t = f"<sup>{t}</sup>"
    if r.sub:
        t = f"<sub>{t}</sub>"
    css = []
    if fmt and r.color:
        css.append(f"color:{r.color}")
    if fmt and r.hl:
        css.append(f"background-color:{r.hl}")
    if fmt and r.size:
        css.append(f"font-size:{r.size:g}pt")
    if r.caps and not fmt:
        css.append("font-variant:small-caps" if r.caps == "small" else "text-transform:uppercase")
    if fmt and r.font:
        css.append("font-family:'" + _html.escape(r.font.replace("'", ""), quote=True) + "'")
    if css:
        t = f'<span style="{";".join(css)}">{t}</span>'
    if r.link and re.match(r"(https?:|mailto:|#)", r.link):
        t = f'<a href="{_html.escape(r.link, quote=True)}">{t}</a>'
    return t


def runs_html(runs, fmt=False):
    return "".join(run_html(r, fmt) for r in merge_runs(runs))


def _para_style(b, fmt):
    css = []
    if b.align in ("center", "right", "justify"):
        css.append(f"text-align:{b.align}")
    f = b.fmt if fmt else {}
    if f and any(k in f for k in ("before", "after", "left", "right")):
        css.append("margin:%.1fpt %.1fpt %.1fpt %.1fpt" % (f.get("before", 0), f.get("right", 0), f.get("after", 0), f.get("left", 0)))
    if f:
        for k, nm in (("t", "top"), ("l", "left"), ("b", "bottom"), ("r", "right")):
            if k in (f.get("bdr") or {}):
                w, col, gap = f["bdr"][k]
                css.append(f"border-{nm}:{w:g}pt solid {col};padding-{nm}:{gap:g}pt")
        if f.get("shade"):
            css.append(f"background-color:{f['shade']}")
        if f.get("first"):
            css.append("text-indent:%.1fpt" % f["first"])
        if f.get("exact"):
            css.append("line-height:%.1fpt" % f["exact"])
        elif f.get("line") and abs(f["line"] - 1) > 0.03:
            css.append("line-height:%.2f" % (f["line"] * 1.2))
    return f' style="{";".join(css)}"' if css else ""


def to_html(doc, image_src=None, full=True, css=True, title=None, fmt=False):
    """-> XHTML text.  image_src(index, Image) -> the src to use (default: the picture inline as a data: address).
    fmt=True also writes text colours, sizes, fonts and highlights (the reader leaves those to its own theme)."""
    out = []
    state = {"img": 0}

    def src_of(im):
        k = state["img"]
        state["img"] += 1
        if image_src:
            return image_src(k, im)
        return f"data:{MIME.get(im.ext, 'image/png')};base64,{base64.b64encode(im.data).decode()}"

    def blocks(bl, inlist=None):
        stack = []                                        # open lists: (tag, depth)

        def close_to(depth):
            while stack and stack[-1][1] > depth:
                out.append(f"</li></{stack.pop()[0]}>")

        def close_all():
            close_to(-1)

        for b in bl:
            if isinstance(b, Para) and b.kind == "li":
                tag = "ol" if b.ordered else "ul"
                d = max(0, min(b.level, 6))
                close_to(d)
                if stack and stack[-1][1] == d:
                    if stack[-1][0] != tag:
                        out.append(f"</li></{stack.pop()[0]}>")
                        out.append(f"<{tag}>")
                        stack.append((tag, d))
                    else:
                        out.append("</li>")
                else:
                    out.append(f"<{tag}>")
                    stack.append((tag, d))
                out.append("<li>" + runs_html(b.runs, fmt) or " ")
                continue
            close_all()
            if isinstance(b, Para):
                body = runs_html(b.runs, fmt)
                al = _para_style(b, fmt)
                if b.kind == "h":
                    lv = max(1, min(6, b.level))
                    out.append(f"<h{lv}{al}>{body}</h{lv}>")
                elif b.kind == "quote":
                    out.append(f"<blockquote><p>{body}</p></blockquote>")
                elif b.kind == "code":
                    out.append(f"<pre>{esc(b.text)}</pre>")
                elif body.strip():
                    out.append(f"<p{al}>{body}</p>")
                else:
                    out.append("<p>&#160;</p>")
            elif isinstance(b, Table):
                wd = b.widths if fmt and b.widths and all(sum(c.colspan for c in r) == len(b.widths) for r in b.rows) else []
                ts = (f"width:{sum(wd):.1f}pt;max-width:100%;" if wd else "") + (f"margin-left:{b.left:g}pt;" if fmt and b.left else "") \
                    + ("border-style:none;" if fmt and b.borders is False else "")
                out.append(f'<table style="{ts}">' if ts else "<table>")
                if wd:
                    out.append("<colgroup>" + "".join(f'<col style="width:{w:.1f}pt"/>' for w in wd) + "</colgroup>")
                for r in b.rows:
                    out.append("<tr>")
                    for k, c in enumerate(r):
                        tag = "th" if c.header else "td"
                        span = f' colspan="{c.colspan}"' if c.colspan > 1 else ""
                        if c.vmerge and fmt:
                            continue
                        if c.rowspan > 1:
                            span += f' rowspan="{c.rowspan}"'
                        st = ""
                        if wd:
                            st += f"width:{max(8.0, wd[k] - 7):.1f}pt;"                    # (the cell's padding is added to it)
                        if fmt:
                            st += _cell_css(c, b)
                        out.append(f"<{tag}{span}" + (f' style="{st}"' if st else "") + ">")
                        blocks(c.blocks) if c.blocks else out.append("&#160;")
                        out.append(f"</{tag}>")
                    out.append("</tr>")
                out.append("</table>")
            elif isinstance(b, Image):
                out.append(f'<p><img src="{src_of(b)}" alt="{_html.escape(b.alt, quote=True)}"'
                           + (f' width="{b.width}" height="{b.height}"' if b.width and b.height else "") + "/></p>")
            elif isinstance(b, Rule):
                out.append('<hr class="slide"/>' if b.page else "<hr/>")
        close_all()

    blocks(doc.blocks)
    if not fmt:                         # reflowing view: footnotes listed at the end (the page view puts them on the page)
        feet = footnotes_of(doc)
        if feet:
            out.append("<hr/>")
            out.extend(f"<p><sup>{note_label(n)}</sup> {_html.escape(t)}</p>" for n, t in sorted(feet.items()))
    body = "\n".join(out)
    if not full:
        return body
    t = esc(title or doc.title or "")
    return ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n<html xmlns="http://www.w3.org/1999/xhtml"><head>'
            f'<meta charset="utf-8"/><title>{t}</title>' + (f"<style>{CSS}</style>" if css else "") +
            f"</head><body>\n{body}\n</body></html>")


def _cell_css(c, t):
    """Shading, lines, padding and vertical alignment of a cell as inline CSS (only what the file itself gave)."""
    st = ""
    if c.fill:
        st += f"background-color:{c.fill};"
    if c.borders is not None:
        for k, nm in (("t", "top"), ("l", "left"), ("b", "bottom"), ("r", "right")):
            spec = c.borders.get(k)
            st += f"border-{nm}:{spec[0]:g}pt solid {spec[1]};" if spec else f"border-{nm}:none;"
    elif t.borders is False:
        st += "border:none;"
    if c.pad:
        st += "padding:" + " ".join(f"{(2.0 if v is None else v):g}pt" for v in c.pad) + ";"
    if c.valign:
        st += f"vertical-align:{'middle' if c.valign == 'center' else c.valign};"
    return st


# ------------------------------------------------------------------ plain text / Markdown
def _cell_text(c):
    return re.sub(r"\s+", " ", c.text)


def to_text(doc):
    lines = []
    num = {}
    for b in doc.blocks:
        if isinstance(b, Para) and b.kind == "li":
            if b.ordered:
                num[b.level] = num.get(b.level, 0) + 1
                for k in [k for k in num if k > b.level]:
                    del num[k]
                lines.append("  " * b.level + f"{num[b.level]}. " + b.text)
            else:
                lines.append("  " * b.level + "\u2022 " + b.text)
            continue
        num = {}
        if isinstance(b, Para):
            if b.kind == "h":
                lines += ["", b.text, ""]
            else:
                lines += [b.text, ""]
        elif isinstance(b, Table):
            for r in b.rows:
                lines.append("\t".join(_cell_text(c) for c in r))
            lines.append("")
        elif isinstance(b, Rule):
            lines.append("")
    txt = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", txt).strip() + "\n"


def to_markdown(doc):
    out = []
    num = {}
    for b in doc.blocks:
        if isinstance(b, Para):
            body = ""
            for r in merge_runs(b.runs):
                t = r.text.replace("\\", "\\\\")
                core = t.strip()
                if not core:
                    body += t
                    continue
                lead, trail = t[:len(t) - len(t.lstrip())], t[len(t.rstrip()):]
                if r.b and r.i:
                    core = f"***{core}***"
                elif r.b:
                    core = f"**{core}**"
                elif r.i:
                    core = f"*{core}*"
                if r.s:
                    core = f"~~{core}~~"
                if r.link and re.match(r"https?:", r.link):
                    core = f"[{core}]({r.link})"
                body += lead + core + trail
            body = body.replace("\n", "  \n")
            if b.kind == "h":
                out.append("")
                out.append("#" * max(1, min(6, b.level)) + " " + re.sub(r"[*_~]", "", body).strip())
                out.append("")
            elif b.kind == "li":
                if b.ordered:
                    num[b.level] = num.get(b.level, 0) + 1
                    out.append("   " * b.level + f"{num[b.level]}. " + body)
                else:
                    out.append("  " * b.level + "- " + body)
                continue
            elif b.kind == "quote":
                out += ["", "> " + body, ""]
            elif b.kind == "code":
                out += ["", "```", b.text, "```", ""]
            else:
                out += ["", body.strip(), ""] if body.strip() else [""]
            num = {}
        elif isinstance(b, Table) and b.rows:
            width = max(sum(c.colspan for c in r) for r in b.rows)
            rows = []
            for r in b.rows:
                cells = []
                for c in r:
                    cells += [_cell_text(c).replace("|", "\\|")] + [""] * (c.colspan - 1)
                rows.append(cells + [""] * (width - len(cells)))
            out.append("")
            out.append("| " + " | ".join(rows[0]) + " |")
            out.append("|" + "|".join([" --- "] * width) + "|")
            for r in rows[1:]:
                out.append("| " + " | ".join(r) + " |")
            out.append("")
        elif isinstance(b, Rule):
            out += ["", "---", ""]
    txt = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", txt).strip() + "\n"


def headings(doc):
    return [(b.level, b.text.strip()) for b in doc.blocks if isinstance(b, Para) and b.kind == "h" and b.text.strip()]


def roman(n):
    out = ""
    for v, s in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while n >= v:
            out += s
            n -= v
    return out


ENDNOTE_BASE = 100000


def note_label(n):
    """The mark shown for a key of footnotes_of: a number for footnotes, lower-case roman for endnotes."""
    return roman(n - ENDNOTE_BASE) if n >= ENDNOTE_BASE else str(n)


def footnotes_of(doc):
    """{key: text} for every footnote run in the document (tables included); endnotes have keys from ENDNOTE_BASE up, in order."""
    out = {}
    ends = [0]

    def walk(blocks):
        for b in blocks:
            if isinstance(b, Table):
                for row in b.rows:
                    for c in row:
                        walk(c.blocks)
            elif isinstance(b, Para):
                for r in b.runs:
                    if r.foot and r.fend:
                        ends[0] += 1
                        out[ENDNOTE_BASE + ends[0]] = r.foot
                    elif r.foot and r.text.strip().isdigit():
                        out[int(r.text)] = r.foot
    walk(doc.blocks)
    return out


def simplify(doc):
    """A copy for formats that have no sections, columns, headers, merged-cell placeholders or page fields: the same text in
    reading order, tables with their cells, pictures inline."""
    out = Doc(doc.title, doc.author, doc.lang, [], list(doc.notes), dict(doc.page))
    for b in doc.blocks:
        if isinstance(b, (Section, ColBreak)):
            continue
        if isinstance(b, Table):
            rows = [[c for c in r if not c.vmerge] for r in b.rows]
            b = Table([r for r in rows if r], list(b.widths), borders=b.borders)
        elif isinstance(b, Image) and b.anchor:
            b = Image(b.data, b.ext, b.width, b.height, b.alt)
        out.blocks.append(b)
    return out
