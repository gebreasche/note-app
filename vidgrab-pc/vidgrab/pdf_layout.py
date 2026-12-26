"""PDF -> an editable document that keeps the look of the pages.

Where `docread_books.read_pdf` gives plain text in reading order, this reader keeps what a PDF shows: the page size and margins,
columns, paragraph spacing and indents, justified / centred / right text, tab stops and dot leaders, fonts, sizes, colours,
underline / highlight, links, real lists, tables with their column widths, shading and merged cells, pictures where they sit
(floating beside the text when text wraps around them), vector figures as pictures, and the repeated header and footer with a
live page number.  Everything is worked out from where the PDF puts each line, so it needs no outside program.
"""
import re
from collections import Counter

from .docmodel import Cell, ColBreak, Doc, Image, Para, Run, Section, Table, merge_runs
from .media import MediaError

BULLET_CHARS = "•◦▪▫■□●○◘◙‣⁃·∙➢➤►▶◆◇✓✔✗✘–—-*"
BULLET_RE = re.compile(r"^\s*([%s\u2022\uf0b7\uf0a7\uf0d8\uf076\uf0fc])\s+(?=\S)" % re.escape(BULLET_CHARS))
NUM_RE = re.compile(r"^\s*((?:\d{1,3}|[a-zA-Z]|[ivxlcdmIVXLCDM]{1,6})[.)])\s+(?=\S)")
END_PUNCT = ".!?።:;”\"')]»"

FONT_MAP = {
    "helvetica": "Arial", "arial": "Arial", "arialmt": "Arial", "arialnarrow": "Arial Narrow", "arialblack": "Arial Black",
    "times": "Times New Roman", "timesroman": "Times New Roman", "timesnewroman": "Times New Roman", "timesnewromanps": "Times New Roman",
    "timesnewromanpsmt": "Times New Roman", "courier": "Courier New", "couriernew": "Courier New", "couriernewps": "Courier New",
    "symbol": "Symbol", "zapfdingbats": "Wingdings", "calibri": "Calibri", "cambria": "Cambria", "verdana": "Verdana", "tahoma": "Tahoma",
    "georgia": "Georgia", "garamond": "Garamond", "palatino": "Palatino Linotype", "palatinolinotype": "Palatino Linotype",
    "bookantiqua": "Book Antiqua", "centurygothic": "Century Gothic", "segoeui": "Segoe UI", "consolas": "Consolas",
    "comicsansms": "Comic Sans MS", "trebuchetms": "Trebuchet MS", "lucidaconsole": "Lucida Console", "candara": "Candara",
    "constantia": "Constantia", "corbel": "Corbel", "franklingothic": "Franklin Gothic Book", "impact": "Impact", "nyala": "Nyala",
    "ebrima": "Ebrima", "nirmalaui": "Nirmala UI", "liberationserif": "Times New Roman", "liberationsans": "Arial",
    "liberationmono": "Courier New", "dejavusans": "Verdana", "dejavuserif": "Georgia", "cmr10": "Cambria", "cmr12": "Cambria",
}
STYLE_WORDS = re.compile(r"(bold|italic|oblique|regular|roman|medium|semibold|demibold|light|black|heavy|narrow|condensed|mt|ps|psmt|std|pro|lt|book)+$", re.I)


def font_family(name):
    n = re.sub(r"^[A-Z]{6}\+", "", name or "")
    n = re.split(r"[-,]", n)[0] if re.search(r"[-,](bold|italic|oblique|regular|roman|medium|semibold|light|black|mt|ps)", n, re.I) else n
    key = re.sub(r"[\s_-]", "", n).lower()
    for k in (key, STYLE_WORDS.sub("", key)):
        if k in FONT_MAP:
            return FONT_MAP[k]
    n = n.replace("MT", "").strip()
    if " " not in n and not n.islower() and not n.isupper():
        n = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", n)
    return re.sub(r"\s+(Reg\w*|Bold|Italic|Roman|Book)$", "", n).strip()


class Ln:
    """One visual line of text: its box, the spans (font, size, colour) and its baseline."""
    __slots__ = ("x0", "y0", "x1", "y1", "base", "size", "spans", "text", "page", "tabs", "region", "beside")

    def __init__(self, spans, page):
        self.spans = spans
        self.page = page
        self.x0 = min(s["x0"] for s in spans)
        self.x1 = max(s["x1"] for s in spans)
        self.y0 = min(s["y0"] for s in spans)
        self.y1 = max(s["y1"] for s in spans)
        big = max(spans, key=lambda s: (s["size"] if s["text"].strip() else 0, len(s["text"])))
        self.size = big["size"]
        self.base = big["base"]
        self.text = "".join(s["text"] for s in spans)
        self.tabs = []
        self.region = None
        self.beside = None

    @property
    def cx(self):
        return (self.x0 + self.x1) / 2


LABEL_RE = re.compile(r"^\s*(?:[%s\u2022\uf0b7\uf0a7\uf0d8\uf076\uf0fc]|(?:\d{1,3}|[a-zA-Z]|[ivxlcdmIVXLCDM]{1,6})[.)])\s*$" % re.escape(BULLET_CHARS))


def join_labels(lines):
    """A bullet or a number is often a separate piece of text from the item beside it: join them into one line."""
    out, skip = [], set()
    for i, a in enumerate(lines):
        if i in skip:
            continue
        if LABEL_RE.match(a.text):
            best = None
            for j, b in enumerate(lines):
                if j == i or j in skip or LABEL_RE.match(b.text):
                    continue
                gap = b.x0 - a.x1
                if abs(b.base - a.base) < 0.35 * max(a.size, b.size) + 0.8 and -1 < gap < 3.6 * max(a.size, b.size):
                    if best is None or gap < best[0]:
                        best = (gap, j, b)
            if best:
                gap, j, b = best
                gapsp = {**a.spans[-1], "text": " ", "x0": a.x1, "x1": b.x0, "u": False, "s": False, "hl": "", "link": ""}
                out.append(Ln(a.spans + [gapsp] + b.spans, a.page))
                skip.add(j)
                continue
        out.append(a)
    return out


# ---------------------------------------------------------------------------------------------------- page reading
def collect_lines(pg, pno):
    """The page's text as Ln objects; fragments on one baseline are kept apart so gaps can become tabs or columns later."""
    import pymupdf
    d = pg.get_text("dict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP)
    out = []
    for blk in d.get("blocks", []):
        if blk.get("type") != 0:
            continue
        for ln in blk.get("lines", []):
            dx, dy = ln.get("dir", (1, 0))
            if abs(dy) > 0.3 or dx < 0.7:                                   # rotated (watermarks, side labels)
                continue
            spans = []
            for sp in ln.get("spans", []):
                t = sp.get("text", "")
                if not t.strip() and not t:
                    continue
                bb = sp["bbox"]
                spans.append({"text": t, "x0": bb[0], "y0": bb[1], "x1": bb[2], "y1": bb[3], "size": sp["size"], "font": sp["font"],
                              "flags": sp["flags"], "color": sp.get("color", 0), "base": sp["origin"][1],
                              "u": False, "s": False, "hl": "", "link": ""})
            if spans and any(s["text"].strip() for s in spans):
                out.append(Ln(spans, pno))
    return join_labels(out)


def page_marks(pg):
    """Underlines, strike-through lines, highlight boxes and the lines/rects that are not text decoration, from the vector drawing."""
    thin, fills = [], []
    try:
        drawings = pg.get_drawings()
    except Exception:  # noqa: BLE001
        drawings = []
    for d in drawings:
        r = d["rect"]
        w, h = r.width, r.height
        col = d.get("fill") or d.get("color")
        if h <= 1.6 and w >= 3:
            thin.append((r.x0, r.x1, (r.y0 + r.y1) / 2, col))
        elif d.get("fill") and d.get("type") in ("f", "fs") and 3 <= h <= 60 and w >= 6:
            f = d["fill"]
            if f and not all(c > 0.93 for c in f):
                fills.append((r.x0, r.y0, r.x1, r.y1, "#%02x%02x%02x" % tuple(int(round(c * 255)) for c in f[:3])))
    return thin, fills


def mark_spans(lines, thin, fills):
    for ln in lines:
        for sp in ln["spans"] if isinstance(ln, dict) else ln.spans:
            if not sp["text"].strip():
                continue
            w = sp["x1"] - sp["x0"]
            for x0, x1, y, col in thin:
                if x1 < sp["x0"] + 1 or x0 > sp["x1"] - 1:
                    continue
                if x1 - x0 > w * 1.25 + 6:                          # a rule or a table border, not an underline
                    continue
                ov = min(x1, sp["x1"]) - max(x0, sp["x0"])
                if ov < 0.6 * w:
                    continue
                if sp["base"] + 0.4 <= y <= sp["base"] + sp["size"] * 0.28:
                    sp["u"] = True
                elif sp["base"] - sp["size"] * 0.42 <= y <= sp["base"] - sp["size"] * 0.18:
                    sp["s"] = True
            for fx0, fy0, fx1, fy1, c in fills:
                if fy1 - fy0 > sp["size"] * 2.6:
                    continue
                ov_x = min(fx1, sp["x1"]) - max(fx0, sp["x0"])
                ov_y = min(fy1, sp["y1"]) - max(fy0, sp["y0"])
                if ov_x >= 0.7 * w and ov_y >= 0.6 * (sp["y1"] - sp["y0"]):
                    sp["hl"] = c
                    break


def mark_links(lines, links):
    for ln in lines:
        for sp in ln.spans:
            cx, cy = (sp["x0"] + sp["x1"]) / 2, (sp["y0"] + sp["y1"]) / 2
            for r, uri in links:
                if r[0] <= cx <= r[2] and r[1] <= cy <= r[3]:
                    sp["link"] = uri
                    break


def page_links(pg):
    out = []
    try:
        for lk in pg.get_links():
            uri = lk.get("uri")
            if uri and lk.get("kind") == 2:
                r = lk["from"]
                out.append(((r.x0, r.y0, r.x1, r.y1), uri))
    except Exception:  # noqa: BLE001
        pass
    return out


# ---------------------------------------------------------------------------------------------------- reading order
def _gaps(intervals, lo, hi, min_gap):
    """Gaps (a, b) of at least `min_gap` inside [lo, hi] that no interval covers."""
    iv = sorted(intervals)
    cur = lo
    out = []
    for a, b in iv:
        if a - cur >= min_gap:
            out.append((cur, a))
        cur = max(cur, b)
    if hi - cur >= min_gap:
        out.append((cur, hi))
    return [g for g in out if g[0] > lo + 0.01 and g[1] < hi - 0.01]


def xy_cut(items, body, depth=0):
    """Split items (anything with x0,y0,x1,y1) into reading order: ("leaf", items) / ("seq", [nodes]) / ("cols", [nodes], gutters)."""
    if len(items) <= 1 or depth > 8:
        return ("leaf", items)
    x0 = min(i.x0 for i in items)
    x1 = max(i.x1 for i in items)
    y0 = min(i.y0 for i in items)
    y1 = max(i.y1 for i in items)
    # a vertical gutter first: two or more columns side by side
    hs = [i for i in items if isinstance(i, Ln)]
    typical = sorted(i.size for i in hs)[len(hs) // 2] if hs else 10.0
    gut = _gaps([(i.x0, i.x1) for i in items], x0, x1, max(9.0, typical * 0.95))
    if gut:
        # keep gutters that really separate columns: each side has at least 2 items, and they share vertical extent
        cuts = []
        for a, b in gut:
            left = [i for i in items if i.x1 <= (a + b) / 2]
            right = [i for i in items if i.x0 >= (a + b) / 2]
            lw = max(i.x1 for i in left) - min(i.x0 for i in left)
            rw = max(i.x1 for i in right) - min(i.x0 for i in right)
            if len(left) >= 2 and len(right) >= 2 and len(left) + len(right) == len(items) and min(lw, rw) >= 0.15 * (x1 - x0):
                ly = (min(i.y0 for i in left), max(i.y1 for i in left))
                ry = (min(i.y0 for i in right), max(i.y1 for i in right))
                overlap = min(ly[1], ry[1]) - max(ly[0], ry[0])
                if overlap >= 0.5 * min(ly[1] - ly[0], ry[1] - ry[0]):
                    cuts.append((a, b))
        if cuts:
            edges = [x0 - 1] + [(a + b) / 2 for a, b in cuts] + [x1 + 1]
            cols = []
            for k in range(len(edges) - 1):
                cols.append([i for i in items if edges[k] <= (i.x0 + i.x1) / 2 < edges[k + 1]])
            cols = [c for c in cols if c]
            if len(cols) > 1:
                return ("cols", [xy_cut(c, body, depth + 1) for c in cols], cuts)
    # then horizontal cuts: bands stacked top to bottom
    hg = _gaps([(i.y0, i.y1) for i in items], y0, y1, max(2.0, typical * 0.35))
    if hg:
        edges = [y0 - 1] + [(a + b) / 2 for a, b in hg] + [y1 + 1]
        bands = []
        for k in range(len(edges) - 1):
            bands.append([i for i in items if edges[k] <= (i.y0 + i.y1) / 2 < edges[k + 1]])
        bands = [b for b in bands if b]
        if len(bands) > 1:
            return ("seq", [xy_cut(b, body, depth + 1) for b in bands])
    return ("leaf", items)


def flatten(node):
    """Leaves in reading order, ignoring column structure."""
    if node[0] == "leaf":
        return [node[1]] if node[1] else []
    out = []
    for ch in node[1]:
        out += flatten(ch)
    return out


def _has_cols(node):
    return node[0] == "cols" or (node[0] == "seq" and any(_has_cols(c) for c in node[1]))


# ---------------------------------------------------------------------------------------------------- composite lines
def compose_lines(lines):
    """Lines on the same baseline (fragments split by gaps) -> one Ln each, with tab stops where the gaps are wide."""
    lines = sorted(lines, key=lambda l: (round(l.base / 2.0), l.x0))
    groups = []
    for ln in lines:
        if groups and abs(groups[-1][-1].base - ln.base) < max(1.2, 0.28 * min(ln.size, groups[-1][-1].size)) and \
                abs(groups[-1][0].base - ln.base) < max(1.5, 0.35 * ln.size):
            groups[-1].append(ln)
        else:
            groups.append([ln])
    out = []
    for g in groups:
        g.sort(key=lambda l: l.x0)
        if len(g) == 1:
            out.append(g[0])
            continue
        spans, tabs = [], []
        for k, ln in enumerate(g):
            if k:
                prev = g[k - 1]
                gap = ln.x0 - prev.x1
                size = max(ln.size, prev.size)
                if gap >= 1.6 * size:
                    spans.append({**ln.spans[0], "text": "\t", "x0": prev.x1, "x1": ln.x0, "tab": True, "u": False, "s": False, "hl": "", "link": ""})
                    tabs.append(k)
                elif gap > 0.12 * size and not prev.text.endswith(" ") and not ln.text.startswith(" "):
                    spans.append({**ln.spans[0], "text": " ", "x0": prev.x1, "x1": ln.x0, "u": False, "s": False, "hl": "", "link": ""})
            spans += ln.spans
        merged = Ln(spans, g[0].page)
        merged.tabs = tabs
        merged.region = g
        out.append(merged)
    return out


# ---------------------------------------------------------------------------------------------------- paragraphs
def _is_bold(sp):
    n = sp["font"].lower()
    return bool(sp["flags"] & 16) or "bold" in n or "black" in n or "heavy" in n or "semibold" in n


def _is_italic(sp):
    n = sp["font"].lower()
    return bool(sp["flags"] & 2) or "italic" in n or "oblique" in n


class Ctx:
    """What the paragraph builder needs to know about the page and the document."""

    def __init__(self, body_size, body_font):
        self.body_size = body_size
        self.body_font = body_font
        self.headings = {}                 # (page, normalised text) -> outline level
        self.sizes_rank = []               # heading font sizes, biggest first


def runs_of(ln, ctx, drop=0):
    """Runs for a line (dropping `drop` leading characters, a bullet or a number)."""
    out = []
    for sp in ln.spans:
        t = sp["text"]
        if drop > 0:
            k = min(drop, len(t))
            t, drop = t[k:], drop - k
            if not t:
                continue
        if not t:
            continue
        if sp.get("tab"):
            out.append(Run("\t"))
            continue
        fam = font_family(sp["font"])
        r = Run(t, b=_is_bold(sp), i=_is_italic(sp), u=sp["u"], s=sp["s"], sup=bool(sp["flags"] & 1) and sp["size"] < ctx.body_size * 0.9)
        if fam and fam != ctx.body_font and "symbol" not in fam.lower():
            r.font = fam
        if abs(sp["size"] - ctx.body_size) >= 0.4 and not r.sup:
            r.size = round(sp["size"] * 2) / 2
        if sp["color"]:
            r.color = "#%06x" % sp["color"]
        if sp["hl"]:
            r.hl = sp["hl"]
        if sp["link"]:
            r.link = sp["link"]
        out.append(r)
    return out


def _norm(t):
    return re.sub(r"\s+", " ", re.sub(r"\d+", "#", t or "")).strip().lower()


def _plain(t):
    return re.sub(r"\s+", " ", t or "").strip().lower()


def build_paragraphs(lines, ref_l, ref_r, ctx, page, prev=None, beside_images=()):
    """Group the lines of one column (or one page) into paragraphs with their spacing, indents and alignment.
    `prev` = (baseline, line height) of what is just above.  -> (list of Para, (last baseline, last line height))."""
    if not lines:
        return [], prev
    lines = compose_lines(lines)
    lines.sort(key=lambda l: (l.base, l.x0))
    width = max(40.0, ref_r - ref_l)
    # the usual distance between baselines of body text in this column
    diffs = [b.base - a.base for a, b in zip(lines, lines[1:]) if 0 < b.base - a.base < 2.4 * max(a.size, b.size) and abs(a.size - b.size) < 0.6]
    lead = sorted(diffs)[len(diffs) // 2] if diffs else None
    paras, cur = [], []

    def starts_item(l):
        return bool(BULLET_RE.match(l.text) or NUM_RE.match(l.text))

    def breaks_before(a, b):
        gap = b.base - a.base
        unit = lead or max(a.size, b.size) * 1.2
        if gap > unit * 1.42 or gap > max(a.size, b.size) * 2.1:
            return True
        if gap < 0.3 * unit:
            return False
        if abs(a.size - b.size) > 0.18 * max(a.size, b.size):
            return True
        if starts_item(b):
            return True
        a_bold = all(_is_bold(s) for s in a.spans if s["text"].strip())
        b_bold = all(_is_bold(s) for s in b.spans if s["text"].strip())
        if a_bold and not b_bold and (a.x1 - ref_l) < 0.85 * width:
            return True
        bx0, ax0 = _left(b, ref_l, beside_images), _left(a, ref_l, beside_images)
        if bx0 - ax0 > 5 and (a.x1 < ref_r - 0.12 * width or True) and not starts_item(a):
            # b is indented relative to a: a new paragraph, unless a itself was the indented first line
            first_of_cur = cur[0]
            if _left(first_of_cur, ref_l, beside_images) - ax0 > 5 and len(cur) == 1:
                return False
            return True
        short = (ref_r - _right(a, ref_r, beside_images)) > 0.30 * width
        if short and a.text.rstrip()[-1:] in END_PUNCT:
            return True
        if (ref_r - _right(a, ref_r, beside_images)) > 0.45 * width:
            return True
        return False

    for ln in lines:
        if cur and breaks_before(cur[-1], ln):
            paras.append(cur)
            cur = []
        cur.append(ln)
    if cur:
        paras.append(cur)

    out = []
    last = prev
    for g in paras:
        p = make_para(g, ref_l, ref_r, ctx, page, last, lead, beside_images)
        out.append(p)
        last = (g[-1].base, p.fmt["exact"])
    return out, last


def _left(ln, ref_l, beside):
    for (ix0, iy0, ix1, iy1) in beside:                                     # text beside a floating picture: ignore the push
        if ln.y1 > iy0 and ln.y0 < iy1 and ln.x0 >= ix1 - 1 and ln.x0 - ix1 < 30:
            return ref_l
    return ln.x0


def _right(ln, ref_r, beside):
    for (ix0, iy0, ix1, iy1) in beside:
        if ln.y1 > iy0 and ln.y0 < iy1 and ln.x1 <= ix0 + 1 and ix0 - ln.x1 < 30:
            return ref_r
    return ln.x1


def make_para(g, ref_l, ref_r, ctx, page, prev, lead, beside):
    first = g[0]
    text0 = first.text
    kind, ordered, cut = "p", False, 0
    m = BULLET_RE.match(text0)
    m2 = None if m else NUM_RE.match(text0)
    literal = None
    if m and m.group(1) in "•●▪◦‣○\uf0b7\uf0a7\u2022":
        kind, cut = "li", m.end()                            # a plain bullet becomes a real bulleted list
    elif m or m2:
        literal = m or m2                                    # other bullets and all numbers stay as written, with a hanging indent
    width = max(40.0, ref_r - ref_l)
    lefts = [_left(l, ref_l, beside) for l in g]
    rights = [_right(l, ref_r, beside) for l in g]
    # alignment
    align = ""
    n = len(g)
    if n >= 2:
        body_r = rights[:-1]
        if max(body_r) - min(body_r) <= 3.0 and max(body_r) > ref_r - 0.12 * width and all(abs(lefts[i] - lefts[1]) <= 3.0 for i in range(1, n - 1)) and n >= 3:
            align = "justify"
        elif n == 2 and abs(rights[0] - ref_r) <= 3.0 and rights[1] < rights[0] - 3 and abs(lefts[0] - lefts[1]) <= 12:
            align = "justify" if rights[0] >= ref_r - 3 and (rights[0] - lefts[0]) > 0.8 * width else ""
        if not align and all(abs(l.cx - (ref_l + ref_r) / 2) <= 6 for l in g) and max(rights) - min(lefts) < 0.95 * width and min(lefts) - ref_l > 8:
            align = "center"
        elif not align and all(abs(r - ref_r) <= 3 for r in rights) and min(lefts) - ref_l > 0.3 * width:
            align = "right"
    else:
        l = g[0]
        if abs(l.cx - (ref_l + ref_r) / 2) <= 6 and (l.x1 - l.x0) < 0.9 * width and l.x0 - ref_l > 10:
            align = "center"
        elif abs(ref_r - l.x1) <= 3 and l.x0 - ref_l > 0.4 * width:
            align = "right"
    fmt = {}
    if kind == "li":
        runs_first = runs_of(first, ctx, cut)
        text_x = _first_text_x(first, cut) if cut else first.x0
        fmt["left"] = round(text_x - ref_l, 1)
        fmt["first"] = round(first.x0 - text_x, 1)
        left_ref = text_x
    else:
        runs_first = runs_of(first, ctx)
        if literal is not None:
            label_end = literal.end(1)
            _to_tab(runs_first, label_end)
        rest = lefts[1:]
        left = min(rest) if rest else lefts[0]
        if align in ("center", "right"):
            left = ref_l
            fmt["left"] = 0.0
            fmt["first"] = 0.0
        else:
            fmt["left"] = round(left - ref_l, 1) if n > 1 else round(lefts[0] - ref_l, 1)
            fmt["first"] = round(lefts[0] - left, 1) if n > 1 else 0.0
            if abs(fmt["first"]) < 2.0:
                fmt["first"] = 0.0
            if n == 1:
                fmt["left"] = round(lefts[0] - ref_l, 1)
        left_ref = left
    if literal is not None and kind == "p":
        tx = _text_start_x(first, literal.end())
        fmt["left"] = round(tx - ref_l, 1)
        fmt["first"] = round(first.x0 - tx, 1)
        fmt["tabs"] = [(round(tx - ref_l, 1), "left", "")]
    if abs(fmt.get("left", 0)) < 0.8:
        fmt["left"] = 0.0
    # right indent for narrow blocks (quotes, captions)
    if n >= 3 and align != "center":
        r = max(rights[:-1])
        if ref_r - r > 14 and align in ("justify", ""):
            fmt["right"] = round(ref_r - r, 1)
    # line height from the baselines
    gaps = [b.base - a.base for a, b in zip(g, g[1:])]
    size = max(l.size for l in g)
    exact = sorted(gaps)[len(gaps) // 2] if gaps else size * 1.2
    exact = max(size * 0.9, min(exact, size * 3.0))
    fmt["exact"] = round(exact, 1)
    fmt["after"] = 0.0
    # distance between baselines = 0.2 of the line above + 0.8 of this line + the space between them
    pb, pe = prev if prev else (first.base, exact)
    fmt["before"] = round(max(0.0, first.base - pb - 0.2 * pe - 0.8 * exact), 1)
    # tab stops
    tabs = []
    for l in g:
        if l.tabs:
            for k, frag_index in enumerate(l.tabs):
                frag = l.region[frag_index]
                is_last = frag_index == len(l.region) - 1
                lead_chars = "." if l.region[frag_index - 1].text.rstrip().endswith("...") else ""
                if is_last and abs(frag.x1 - ref_r) <= 5 and frag.x1 - frag.x0 < 0.35 * width:
                    tabs.append((round(ref_r - ref_l - fmt["left"] if False else ref_r - ref_l, 1), "right", "dot" if lead_chars else ""))
                else:
                    tabs.append((round(frag.x0 - ref_l, 1), "left", "dot" if lead_chars else ""))
    if tabs:
        fmt["tabs"] = sorted(set(tabs))[:8]
    # runs of every line, joined
    runs = list(runs_first)
    for ln in g[1:]:
        rs = runs_of(ln, ctx)
        runs = _join(runs, rs)
    runs = merge_runs([r for r in runs if r.text])
    if runs and runs[0].text and not runs[0].text.strip() == "":
        runs[0].text = runs[0].text.lstrip(" ")
    if runs:
        runs[-1].text = runs[-1].text.rstrip(" ")
    return Para(runs or [Run("")], kind, 0, ordered, align, fmt=fmt)


def _text_start_x(ln, cut):
    return _first_text_x(ln, cut)


def _to_tab(runs, pos):
    """Replace the spaces after the first `pos` characters (a number like "1.") with a tab."""
    n = 0
    for r in runs:
        if n + len(r.text) <= pos:
            n += len(r.text)
            continue
        k = pos - n
        head, tail = r.text[:k], r.text[k:]
        r.text = head + "\t" + tail.lstrip(" ")
        return
    return


def _first_text_x(ln, cut):
    k = cut
    for sp in ln.spans:
        t = sp["text"]
        if k >= len(t):
            k -= len(t)
            continue
        if k == 0:
            return sp["x0"]
        w = sp["x1"] - sp["x0"]
        lead = t[:k]
        rest = t[k:]
        return sp["x0"] + w * (len(lead) / max(1, len(t))) + (len(rest) - len(rest.lstrip())) * 0
    return ln.x0


def _join(runs, nxt):
    """Join a wrapped line to the paragraph: remove a hyphen at the line end (a word broken over two lines) or add a space."""
    if not runs or not nxt:
        return runs + nxt
    last = runs[-1]
    first_next = next((r for r in nxt if r.text), None)
    if first_next is None:
        return runs
    if last.text.endswith("\t") or first_next.text.startswith("\t"):
        return runs + nxt
    if re.search(r"[A-Za-z\u1200-\u137f]-$", last.text) and first_next.text[:1].islower():
        last.text = last.text[:-1]
        return runs + nxt
    if not last.text.endswith(" ") and not first_next.text.startswith(" "):
        last.text += " "
    return runs + nxt


# ---------------------------------------------------------------------------------------------------- page objects
class Box:
    """A non-text thing on a page (table, picture, figure) taking part in the reading order."""
    def __init__(self, kind, bbox, obj):
        self.kind, self.obj = kind, obj
        self.x0, self.y0, self.x1, self.y1 = bbox
        self.size = 10.0


class PageData:
    def __init__(self, no, w, h):
        self.no, self.w, self.h = no, w, h
        self.lines, self.boxes, self.float_imgs = [], [], []
        self.hf_top, self.hf_bottom = [], []
        self.deco = ([], [], [], [])


def _lum(rgb):
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def _cluster(vals, tol=2.0):
    vals = sorted(vals)
    out = []
    for v in vals:
        if out and v - out[-1][-1] <= tol:
            out[-1].append(v)
        else:
            out.append([v])
    return [sum(c) / len(c) for c in out]


def _nearest(edges, v):
    return min(range(len(edges)), key=lambda i: abs(edges[i] - v))


def page_tables(pg, lines):
    """Tables of this page as dicts with the grid (cell boxes, spans), fill colours and whether they have drawn lines."""
    found = []
    try:
        has_lines = len(pg.get_drawings()) >= 4
    except Exception:  # noqa: BLE001
        has_lines = False
    seen = []
    cand = []
    if has_lines:
        try:
            for tb in pg.find_tables().tables:
                cand.append((tb, True))
        except Exception:  # noqa: BLE001
            pass
    try:
        rows_y = {}
        for l in lines:
            rows_y.setdefault(round(l.base / 3), []).append(l)
        gappy = sum(1 for ls in rows_y.values() if len(ls) >= 2 and any(b.x0 - a.x1 > 1.6 * max(a.size, b.size) for a, b in zip(sorted(ls, key=lambda l: l.x0), sorted(ls, key=lambda l: l.x0)[1:])))
        if gappy >= 3:
            for tb in pg.find_tables(strategy="text", min_words_horizontal=2, min_words_vertical=2).tables:
                cand.append((tb, False))
    except Exception:  # noqa: BLE001
        pass
    for tb, ruled in cand:
        bb = tuple(tb.bbox)
        if any(abs(bb[1] - o[1]) < 4 and abs(bb[3] - o[3]) < 4 and abs(bb[0] - o[0]) < 8 for o in seen):
            continue
        if any(bb[0] >= o[0] - 2 and bb[2] <= o[2] + 2 and bb[1] >= o[1] - 2 and bb[3] <= o[3] + 2 for o in seen):
            continue
        cells = [c for c in tb.cells if c]
        if len(cells) < 4:
            continue
        inside = [l for l in lines if bb[0] - 1 <= l.cx <= bb[2] + 1 and bb[1] - 1 <= (l.y0 + l.y1) / 2 <= bb[3] + 1]
        if not ruled:
            ncol = len({round(c[0] / 4) for c in cells})
            filled = sum(1 for c in cells if any(c[0] - 1 <= l.cx <= c[2] + 1 and c[1] - 1 <= (l.y0 + l.y1) / 2 <= c[3] + 1 for l in inside))
            words = [len(l.text.split()) for l in inside]
            if not (2 <= ncol <= 10) or filled < 0.7 * len(cells) or (words and max(words) > 9) or len(tb.rows) < 3:
                continue
        elif len(tb.rows) < 2 or max(len(r.cells) for r in tb.rows) < 2 or len(inside) < 2:
            continue
        seen.append(bb)
        found.append({"bbox": bb, "cells": cells, "ruled": ruled})
    return found


def build_table(tinfo, lines, fills, ctx, pageno, images_in):
    """-> (Table, lines used).  The grid comes from the cell boxes; each cell's text is rebuilt as paragraphs."""
    cells = tinfo["cells"]
    xs = _cluster([c[0] for c in cells] + [c[2] for c in cells], 2.0)
    ys = _cluster([c[1] for c in cells] + [c[3] for c in cells], 2.0)
    ncol, nrow = len(xs) - 1, len(ys) - 1
    if ncol < 1 or nrow < 1:
        return None, []
    grid = {}
    used = []
    for c in cells:
        c0, c1 = _nearest(xs, c[0]), _nearest(xs, c[2])
        r0, r1 = _nearest(ys, c[1]), _nearest(ys, c[3])
        if c1 <= c0 or r1 <= r0:
            continue
        grid[(r0, c0)] = (c0, c1, r0, r1, c)
    covered = set()
    for (r0, c0), (_c0, c1, _r0, r1, c) in grid.items():
        for r in range(r0, r1):
            for cc in range(c0, c1):
                if (r, cc) != (r0, c0):
                    covered.add((r, cc))
    rows = []
    for r in range(nrow):
        row = []
        c = 0
        while c < ncol:
            g = grid.get((r, c))
            if g:
                c0, c1, r0, r1, box = g
                mine = [l for l in lines if l not in used and box[0] - 1.5 <= l.cx <= box[2] + 1.5 and box[1] - 1.5 <= (l.y0 + l.y1) / 2 <= box[3] + 1.5]
                used += mine
                blocks, _ = build_paragraphs(mine, box[0] + 5.4, box[2] - 5.4, ctx, pageno) if mine else ([], None)
                for im in images_in:
                    if box[0] <= (im.x0 + im.x1) / 2 <= box[2] and box[1] <= (im.y0 + im.y1) / 2 <= box[3]:
                        blocks.append(im.obj)
                fill = ""
                best = None
                area = (box[2] - box[0]) * (box[3] - box[1])
                for (fx0, fy0, fx1, fy1, col) in fills:
                    ov = max(0.0, min(fx1, box[2]) - max(fx0, box[0])) * max(0.0, min(fy1, box[3]) - max(fy0, box[1]))
                    if ov > 0.8 * area:
                        best = col
                if best and best.lower() not in ("#ffffff",):
                    fill = best
                cell = Cell(blocks, c1 - c0, False, fill, r1 - r0)
                row.append(cell)
                c = c1
            elif (r, c) in covered:
                # the cell above runs down through here
                span = 1
                src = next(((r0, c0, c1) for (r0, c0), (_a, c1, _b, rr1, _c) in grid.items() if r0 < r < rr1 and c0 == c), None)
                if src:
                    span = src[2] - src[1]
                row.append(Cell([], span, False, "", 1, True))
                c += span
            else:
                row.append(Cell([]))
                c += 1
        rows.append(row)
    widths = [xs[i + 1] - xs[i] for i in range(ncol)]
    heights = [ys[i + 1] - ys[i] for i in range(nrow)]
    t = Table(rows, widths, heights, True if tinfo["ruled"] else False)
    return t, used


def table_fills(pg):
    out = []
    try:
        for d in pg.get_drawings():
            f = d.get("fill")
            r = d["rect"]
            if f and d.get("type") in ("f", "fs") and r.width > 4 and r.height > 4 and r.width * r.height < 0.8 * pg.rect.width * pg.rect.height:
                out.append((r.x0, r.y0, r.x1, r.y1, "#%02x%02x%02x" % tuple(int(round(c * 255)) for c in f[:3])))
    except Exception:  # noqa: BLE001
        pass
    return out


def page_deco(pg):
    """Filled boxes (banners, callouts) and straight lines drawn on the page: -> (boxes, hlines, vlines), each (x0, y0, x1, y1, colour, width)."""
    boxes, hl, vl = [], [], []
    hexc = lambda c: "#%02x%02x%02x" % tuple(int(round(v * 255)) for v in c[:3])
    try:
        area = pg.rect.width * pg.rect.height
        for d in pg.get_drawings():
            r = d["rect"]
            f, col = d.get("fill"), d.get("color")
            if f and d.get("type") in ("f", "fs") and r.width > 20 and r.height > 8 and r.width * r.height < 0.8 * area:
                boxes.append((r.x0, r.y0, r.x1, r.y1, hexc(f), 0.0))
                if col and d.get("type") == "fs":                    # a frame drawn with the fill: four edges
                    w = d.get("width") or 0.5
                    hl.append((r.x0, r.y0, r.x1, r.y0, hexc(col), w))
                    hl.append((r.x0, r.y1, r.x1, r.y1, hexc(col), w))
                    vl.append((r.x0, r.y0, r.x0, r.y1, hexc(col), w))
                    vl.append((r.x1, r.y0, r.x1, r.y1, hexc(col), w))
            elif f and d.get("type") in ("f", "fs") and r.width >= 40 and r.height <= 2.5:
                hl.append((r.x0, r.y0, r.x1, r.y1, hexc(f), max(0.25, r.height)))
            elif col and d.get("type") == "s" and len(d["items"]) == 1 and d["items"][0][0] == "l":
                w = d.get("width") or 0.5
                if r.height <= 1.0 and r.width >= 40:
                    hl.append((r.x0, r.y0, r.x1, r.y1, hexc(col), w))
                elif r.width <= 1.0 and r.height >= 8:
                    vl.append((r.x0, r.y0, r.x1, r.y1, hexc(col), w))
    except Exception:  # noqa: BLE001
        pass
    seen, out = set(), []
    for b in boxes:
        k = tuple(round(v, 1) if not isinstance(v, str) else v for v in b)
        if k not in seen:
            seen.add(k)
            out.append(b)
    return out, hl, vl


def page_images(pdf, pg, pageno):
    """Pictures on the page as Box('img') items: PNG/JPEG data with their size on the page."""
    import pymupdf
    out = []
    try:
        infos = pg.get_image_info(xrefs=True)
    except Exception:  # noqa: BLE001
        return out
    for info in infos:
        bb = info["bbox"]
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        if w < 6 or h < 6:
            continue
        data, ext, pw, ph = None, "png", 0, 0
        xref = info.get("xref") or 0
        try:
            if xref:
                ex = pdf.extract_image(xref)
                if ex and ex.get("ext") in ("png", "jpeg", "jpg") and not ex.get("smask") and ex.get("colorspace", 3) in (1, 3):
                    data, ext, pw, ph = ex["image"], "jpg" if ex["ext"] in ("jpeg", "jpg") else "png", ex["width"], ex["height"]
                else:
                    pix = pymupdf.Pixmap(pdf, xref)
                    if ex and ex.get("smask"):
                        pix = pymupdf.Pixmap(pix, pymupdf.Pixmap(pdf, ex["smask"]))
                    elif pix.n - pix.alpha > 3:
                        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                    data, ext, pw, ph = pix.tobytes("png"), "png", pix.width, pix.height
            if data is None:
                raise ValueError
        except Exception:  # noqa: BLE001
            try:
                pix = pg.get_pixmap(clip=pymupdf.Rect(bb), dpi=150)
                data, ext, pw, ph = pix.tobytes("png"), "png", pix.width, pix.height
            except Exception:  # noqa: BLE001
                continue
        im = Image(data, ext, pw, ph, wpt=round(w, 1), hpt=round(h, 1))
        out.append(Box("img", bb, im))
    return out


def page_figures(pg, tables, lines, pw, ph):
    """Vector drawings (charts, diagrams, logos) as pictures: regions with many drawing items and little text."""
    import pymupdf
    out = []
    try:
        drs = pg.get_drawings()
        if len(drs) < 3:
            return out
        rects = pg.cluster_drawings(drawings=drs)
    except Exception:  # noqa: BLE001
        return out
    for r in rects:
        w, h = r.width, r.height
        if w < 40 or h < 30 or w * h > 0.6 * pw * ph:
            continue
        if any(min(r.x1, t["bbox"][2]) - max(r.x0, t["bbox"][0]) > 0.5 * w and min(r.y1, t["bbox"][3]) - max(r.y0, t["bbox"][1]) > 0.5 * h for t in tables):
            continue
        n = sum(1 for d in drs if d["rect"].intersects(r))
        curved = any(it[0] == "c" for d in drs if d["rect"].intersects(r) for it in d["items"])
        if n < 6 and not curved:
            continue
        inside = [l for l in lines if r.x0 - 1 <= l.cx <= r.x1 + 1 and r.y0 - 1 <= (l.y0 + l.y1) / 2 <= r.y1 + 1]
        if len(inside) > 14 or sum(len(l.text) for l in inside) > 240:
            continue
        try:
            r2 = r + (-2, -2, 2, 2)
            pix = pg.get_pixmap(clip=r2 & pg.rect, dpi=160)
        except Exception:  # noqa: BLE001
            continue
        im = Image(pix.tobytes("png"), "png", pix.width, pix.height, wpt=round(r2.width, 1), hpt=round(r2.height, 1))
        out.append(Box("fig", (r2.x0, r2.y0, r2.x1, r2.y1), im))
    return out


# ---------------------------------------------------------------------------------------------------- the whole document
def _percentile(vals, q):
    vals = sorted(vals)
    return vals[min(len(vals) - 1, max(0, int(q * (len(vals) - 1))))] if vals else 0.0


def _find_header_footer(pages):
    """Rows of text repeated at the top / bottom of most pages -> ({key: info}, page numbers flags)."""
    n = len(pages)
    if n < 2:
        return {"top": {}, "bottom": {}}, None
    counts = {"top": Counter(), "bottom": Counter()}
    rows = {"top": {}, "bottom": {}}
    for pd in pages:
        zones = {"top": [l for l in pd.lines if l.y1 < 0.13 * pd.h], "bottom": [l for l in pd.lines if l.y0 > 0.87 * pd.h]}
        for zone, ls in zones.items():
            comp = compose_lines(ls) if ls else []
            seen = set()
            for c in comp:
                key = re.sub(r"\d+", "#", _norm(c.text))      # (page numbers differ from page to page)
                if not key or key in seen:
                    continue
                seen.add(key)
                counts[zone][key] += 1
                rows[zone].setdefault(key, {})[pd.no] = c
    need = max(2, int(round(0.5 * n + 0.01)))
    hf = {"top": {}, "bottom": {}}
    dropped = {"top": {}, "bottom": {}}                    # rows to leave out of the body without making them a header/footer row
    for zone in ("top", "bottom"):                         # the same footer wrapped onto two lines on some pages counts for the full row
        pages_of = {k: set(v) for k, v in rows[zone].items()}
        for k in sorted(rows[zone], key=len, reverse=True):
            longer = [o for o in rows[zone] if o != k and len(o) > len(k) and k in o]
            if longer and len(k) > 12:
                o = max(longer, key=lambda x: len(pages_of[x]))
                pages_of[o] |= set(rows[zone][k])
                dropped[zone][k] = rows[zone][k]
        for o in rows[zone]:
            counts[zone][o] = len(pages_of[o])
    for zone in ("top", "bottom"):
        for key, cnt in counts[zone].items():
            if cnt >= need:
                hf[zone][key] = rows[zone][key]
        bands = {}                                         # one row per height: the same footer can be cut differently on some pages
        for key in list(hf[zone]):
            byp = hf[zone][key]
            band = round(min(c.base for c in byp.values()) / 4)
            if band in bands and len(byp) <= len(hf[zone][bands[band]]):
                dropped[zone][key] = hf[zone].pop(key)
            else:
                if band in bands:
                    dropped[zone][bands[band]] = hf[zone].pop(bands[band])
                bands[band] = key
        for key in list(hf[zone]):                         # a row that is only a piece of a longer one is the same text wrapped onto two lines
            if any(key != o and key in o for o in hf[zone]):
                dropped[zone][key] = hf[zone].pop(key)
    return hf, dropped


def _page_number_run(text, pageno):
    """Split a header/footer row's text so the page number becomes a live field -> list of (text, is_field)."""
    nums = list(re.finditer(r"\d+", text))
    pick = None
    for m in nums:
        if int(m.group()) == pageno + 1:
            pick = m
            break
    if pick is None and nums:
        pick = nums[-1]
    if pick is None:
        return [(text, False)]
    return [(text[:pick.start()], False), (pick.group(), True), (text[pick.end():], False)]


def read_pdf_layout(path, progress=None, password=None, ocr=None, scan_pages=()):
    import pymupdf
    try:
        pdf = pymupdf.open(str(path))
    except Exception:  # noqa: BLE001
        raise MediaError("This PDF can't be read. It may be damaged.")
    if pdf.needs_pass and not pdf.authenticate(password or ""):
        raise MediaError("This PDF needs a password.")
    npages = pdf.page_count
    pages = []
    all_spans = Counter()
    all_fonts = Counter()
    # ---- pass 1: what is on each page
    for no in range(npages):
        if progress:
            progress(0.45 * no / max(1, npages), f"Reading page {no + 1} of {npages}")
        pg = pdf[no]
        pd = PageData(no, pg.rect.width, pg.rect.height)
        lines = collect_lines(pg, no)
        thin, fills = page_marks(pg)
        mark_spans(lines, thin, fills)
        mark_links(lines, page_links(pg))
        pd.tables_info = page_tables(pg, lines) if lines else []
        pd.fills = table_fills(pg) if pd.tables_info else []
        bx, hl, vl = page_deco(pg)
        tb = [t["bbox"] for t in pd.tables_info]
        rules = [h for h in hl if 0.08 * pg.rect.height < h[1] < 0.9 * pg.rect.height                 # (not a header or footer separator)
              and not any(t[0] - 3 <= h[0] and h[2] <= t[2] + 3 and t[1] - 3 <= h[1] <= t[3] + 3 for t in tb)
              and not any(b[0] - 4 <= h[0] <= b[2] and (abs(h[1] - b[1]) < 3 or abs(h[1] - b[3]) < 3) for b in bx)]
        pd.deco = (bx, hl, vl, rules)
        pd.imgs = page_images(pdf, pg, no)
        if no in scan_pages:                                   # the page picture of a recognised scan is not content
            pd.imgs = [i for i in pd.imgs if (i.x1 - i.x0) * (i.y1 - i.y0) < 0.8 * pd.w * pd.h]
        pd.figs = page_figures(pg, pd.tables_info, lines, pd.w, pd.h)
        pd.lines = lines
        pd.pg_no_text = not lines
        pages.append(pd)
        for ln in lines:
            for sp in ln.spans:
                if sp["text"].strip():
                    all_spans[round(sp["size"] * 2) / 2] += len(sp["text"].strip())
                    all_fonts[font_family(sp["font"])] += len(sp["text"].strip())
    body_size = all_spans.most_common(1)[0][0] if all_spans else 11.0
    body_font = all_fonts.most_common(1)[0][0] if all_fonts else ""
    ctx = Ctx(body_size, body_font)
    # headings from the PDF's own outline
    try:
        for lvl, title, pno in pdf.get_toc():
            ctx.headings[(pno - 1, _plain(title))] = max(1, min(6, lvl))
    except Exception:  # noqa: BLE001
        pass
    # ---- header and footer rows
    hf, hf_dropped = _find_header_footer(pages)
    hf_lines = {}                              # (page, id(line)) -> True: lines that belong to a header or footer row
    for zone in ("top", "bottom"):
        for key, byp in list(hf[zone].items()) + list((hf_dropped or {}).get(zone, {}).items()):
            for pno, comp in byp.items():
                for frag in (comp.region or [comp]):
                    hf_lines[(pno, id(frag))] = zone
    for pd in pages:
        body = []
        for l in pd.lines:
            if (pd.no, id(l)) in hf_lines:
                continue
            body.append(l)
        pd.lines = body
    # ---- page geometry from what is left
    ext = {}
    for pd in pages:
        items = list(pd.lines) + [Box("t", t["bbox"], None) for t in pd.tables_info] + pd.imgs
        if not items:
            continue
        xs0 = [i.x0 for i in pd.lines] or [i.x0 for i in items]
        xs1 = [i.x1 for i in pd.lines] or [i.x1 for i in items]
        ext[pd.no] = (_percentile(xs0, 0.05), min(i.y0 for i in items), pd.w - _percentile(xs1, 0.97), pd.h - max(i.y1 for i in items))
    sizes = Counter((round(p.w), round(p.h)) for p in pages)
    (W0, H0), _n = sizes.most_common(1)[0]
    med = lambda i, default: (sorted(e[i] for e in ext.values())[len(ext) // 2] if ext else default)       # noqa: E731
    page = {"w": float(W0), "h": float(H0), "ml": max(14.0, min(med(0, 72.0), 200.0)), "mt": max(14.0, min(min((e[1] for e in ext.values()), default=72.0), 200.0)),
            "mr": max(14.0, min(med(2, 72.0), 200.0)), "mb": max(14.0, min(min((e[3] for e in ext.values()), default=72.0), 200.0)),
            "font": body_font, "size": float(body_size)}
    page["mb"] = max(14.0, page["mb"] - 3.0)
    if page["w"] - page["ml"] - page["mr"] < 0.75 * (page["w"] - 2 * page["ml"]):
        page["mr"] = page["ml"]                          # a sparse page (title, short lines): assume the usual even margins
    doc = Doc(page=page)
    meta = pdf.metadata or {}
    doc.title, doc.author = meta.get("title") or "", meta.get("author") or ""
    # header / footer paragraphs, taken from the page where each row first appears
    hdr_blocks, ftr_blocks = [], []
    first_has = {"top": False, "bottom": False}
    for zone, target in (("top", hdr_blocks), ("bottom", ftr_blocks)):
        rows = []
        for key, byp in hf[zone].items():
            rep_no = min(byp)
            rows.append((byp[rep_no].base, byp[rep_no], rep_no, key, byp))
            if 0 in byp:
                first_has[zone] = True
        rows.sort(key=lambda r: r[0])
        for _b, comp, rep_no, key, byp in rows:
            digs = {re.sub(r"\D", "", c.text) for c in byp.values()}
            varying = len(digs) > 1 and bool(digs - {""})
            ps, _lb = build_paragraphs([comp] if not comp.region else list(comp.region), page["ml"], page["w"] - page["mr"], ctx, rep_no)
            for p in ps:
                p.fmt["before"] = 0.0
                if varying:
                    new = []
                    made_field = False                      # only one number is the page number ("Page 3 of 44": the 44 stays text)
                    for r in p.runs:
                        for text, is_field in _page_number_run(r.text, rep_no):
                            if not text:
                                continue
                            nr = Run(text, b=r.b, i=r.i, u=r.u, s=r.s, sup=r.sup, color=r.color, size=r.size, font=r.font)
                            if is_field and not made_field:
                                nr.field = "PAGE"
                                made_field = True
                            new.append(nr)
                    p.runs = new or p.runs
                target.append(p)
        if rows:
            ys = [r[1] for r in rows]
            if zone == "top":
                page["hdr"] = max(10.0, min(y.y0 for y in ys))
            else:
                page["ftr"] = max(10.0, pages[0].h - max(y.y1 for y in ys))
    doc.header, doc.footer = hdr_blocks, ftr_blocks
    if len(pages) >= 3 and ((hdr_blocks and not first_has["top"]) or (ftr_blocks and not first_has["bottom"])):
        page["first_blank"] = True
    # ---- pass 2: reading order, paragraphs, sections
    state = {"cols": False, "sig": None, "last_full": True}
    prev_last_para, prev_page_full = None, False
    for pd in pages:
        if progress:
            progress(0.45 + 0.5 * pd.no / max(1, npages), f"Building page {pd.no + 1} of {npages}")
        _build_page(doc, pd, ctx, page, state)
    if progress:
        progress(0.97, "Finishing")
    # no readable text at all: a scan.  Say so (the caller can run text recognition and try again).
    if not any(isinstance(b, Para) and b.text.strip() for b in doc.blocks) and not any(isinstance(b, Table) for b in doc.blocks):
        doc.blocks.insert(0, Para([Run("This PDF has no text layer (it is a scan). Run Recognise text first to make it editable.", i=True)], fmt={}))
    _account_for_borders(doc)
    return doc


def _by_box(lines, boxes, avoid):
    """Split consecutive lines by the filled box they sit in (None = no box) -> [(lines, box)]."""
    out = []
    for l in sorted(lines, key=lambda l: (l.base, l.x0)):
        cy = (l.y0 + l.y1) / 2
        hit = None
        for b in boxes:
            if b[0] - 2 <= l.x0 and l.x1 <= b[2] + 2 and b[1] - 1 <= cy <= b[3] + 1 and not any(a[0] <= b[0] + 1 and b[2] - 1 <= a[2] and a[1] <= b[1] + 1 and b[3] - 1 <= a[3] for a in avoid):
                if hit is None or (b[2] - b[0]) * (b[3] - b[1]) < (hit[2] - hit[0]) * (hit[3] - hit[1]):
                    hit = b
        if out and out[-1][1] is hit:
            out[-1][0].append(l)
        else:
            out.append(([l], hit))
    return out


def _decorate(paras, lines, box, deco):
    """Shading of the box behind these lines, the box's frame, and a rule drawn just above or below the text."""
    if not paras or not lines:
        return
    boxes, hl, vl, rules = deco
    top, bot = min(l.y0 for l in lines), max(l.y1 for l in lines)
    first, last = paras[0], paras[-1]
    if box is not None:
        if box[4].lower() != "#ffffff":
            for p in paras:
                p.fmt["shade"] = box[4]
        bdr = {}
        for side, ln in (("t", [h for h in hl if abs(h[1] - box[1]) < 3 and h[0] <= box[2] and h[2] >= box[0]]),
                         ("b", [h for h in hl if abs(h[1] - box[3]) < 3 and h[0] <= box[2] and h[2] >= box[0]])):
            if ln:
                bdr[side] = (round(ln[0][5], 2), ln[0][4], 2.0)
        for side, x in (("l", box[0]), ("r", box[2])):
            v = [h for h in vl if abs(h[0] - x) < 3 and h[1] <= box[3] and h[3] >= box[1]]
            if v:
                bdr[side] = (round(v[0][5], 2), v[0][4], 2.0)
        for i, p in enumerate(paras):                       # top line on the first paragraph, bottom line on the last, sides on all
            mine = {k: v for k, v in bdr.items() if k in ("l", "r") or (k == "t" and i == 0) or (k == "b" and i == len(paras) - 1)}
            if mine:
                p.fmt["bdr"] = {**p.fmt.get("bdr", {}), **mine}
        return
    for h in rules:                                        # a rule under a heading: close below the last line
        if bot - 2 <= h[1] <= bot + 16 and h[0] <= min(l.x0 for l in lines) + 6 and h[2] >= min(l.x1 for l in lines) - 1 and h[5] >= 0.5:
            last.fmt["bdr"] = {**last.fmt.get("bdr", {}), "b": (round(h[5], 2), h[4], round(max(0.0, h[1] - bot), 1))}
            break


def _account_for_borders(doc):
    """A drawn line takes room of its own in a word processor; take it out of the gap that was measured, so the page keeps its length."""
    bl = doc.blocks
    for i, b in enumerate(bl):
        if not isinstance(b, Para) or not b.fmt.get("bdr"):
            continue
        t = b.fmt["bdr"].get("t")
        if t:
            b.fmt["before"] = max(0.0, b.fmt.get("before", 0.0) - (t[0] + t[2]))
        d = b.fmt["bdr"].get("b")
        if d and i + 1 < len(bl) and isinstance(bl[i + 1], Para) and not bl[i + 1].fmt.get("pagebreak"):
            nxt = bl[i + 1]
            nxt.fmt["before"] = max(0.0, nxt.fmt.get("before", 0.0) - (d[0] + d[2]))


def _heading_level(p, pd, ctx):
    t = _plain(p.text)
    lv = ctx.headings.get((pd.no, t))
    if lv:
        return lv
    if len(t) > 2 and not p.fmt.get("tabs"):
        sizes = [r.size or ctx.body_size for r in p.runs if r.text.strip()]
        if sizes and min(sizes) >= ctx.body_size * 1.3 and len(t) < 160 and not ctx.headings:
            rank = [s for s in sorted({(r.size or ctx.body_size) for pp in [] for r in pp.runs}, reverse=True)]
            big = max(sizes)
            return 1 if big >= ctx.body_size * 1.7 else 2 if big >= ctx.body_size * 1.4 else 3
    return 0


def _build_page(doc, pd, ctx, page, state):
    W, H = pd.w, pd.h
    ml, mr, mt, mb = page["ml"], page["mr"], page["mt"], page["mb"]
    cur = state.setdefault("size", (page["w"], page["h"]))          # the page size of the section being written
    if abs(W - cur[0]) > 2 or abs(H - cur[1]) > 2:
        sec_page = {"w": W, "h": H, "ml": ml, "mr": mr, "mt": mt, "mb": mb}
        if page.get("ftr"):
            sec_page["ftr"] = page["ftr"]
        if page.get("hdr"):
            sec_page["hdr"] = page["hdr"]
        state["size"] = (W, H)
    else:
        sec_page = None
    ref_l, ref_r = ml, W - mr
    # items: lines, tables, pictures, figures
    lines = list(pd.lines)
    boxes = []
    tbl_boxes = [(ti['bbox'][0], ti['bbox'][1], ti['bbox'][2], ti['bbox'][3]) for ti in pd.tables_info]
    # tables first: they take their lines
    used_ids = set()
    for ti in pd.tables_info:
        imgs_in = [b for b in pd.imgs if ti["bbox"][0] <= (b.x0 + b.x1) / 2 <= ti["bbox"][2] and ti["bbox"][1] <= (b.y0 + b.y1) / 2 <= ti["bbox"][3]]
        tbl, used = build_table(ti, lines, pd.fills, ctx, pd.no, imgs_in)
        if tbl is None:
            continue
        for u in used:
            used_ids.add(id(u))
        for im in imgs_in:
            used_ids.add(id(im))
        tbl.left = max(0.0, ti["bbox"][0] - ml)
        boxes.append(Box("tbl", ti["bbox"], tbl))
    lines = [l for l in lines if id(l) not in used_ids]
    imgs = [b for b in pd.imgs if id(b) not in used_ids]
    # figures take the lines and pictures inside them
    for fg in pd.figs:
        lines = [l for l in lines if not (fg.x0 - 1 <= l.cx <= fg.x1 + 1 and fg.y0 - 1 <= (l.y0 + l.y1) / 2 <= fg.y1 + 1)]
        imgs = [b for b in imgs if not (b.x0 >= fg.x0 - 2 and b.x1 <= fg.x1 + 2 and b.y0 >= fg.y0 - 2 and b.y1 <= fg.y1 + 2)]
    # pictures: floating when text runs beside them, behind the text when text sits on them
    inline, floats, beside = [], [], []
    area_page = W * H
    for b in imgs + list(pd.figs):
        w, h = b.x1 - b.x0, b.y1 - b.y0
        text_on = [l for l in lines if b.x0 <= l.cx <= b.x1 and b.y0 <= (l.y0 + l.y1) / 2 <= b.y1]
        if w * h > 0.88 * area_page:
            if len(text_on) >= 3 or (lines and len(lines) > 12):
                continue                                      # the scan of a page whose text is already there
            inline.append(b)
            continue
        if len(text_on) >= 2 and w * h > 0.05 * area_page:
            b.obj.anchor = {"x": round(b.x0, 1), "y": round(b.y0, 1), "wrap": "none", "behind": True}
            floats.append(b)
            continue
        near = [l for l in lines if min(l.y1, b.y1) - max(l.y0, b.y0) > 0.4 * (l.y1 - l.y0) and (l.x1 <= b.x0 + 2 or l.x0 >= b.x1 - 2)
                and min(abs(l.x1 - b.x0), abs(l.x0 - b.x1)) < 60]
        if near and w < 0.72 * (ref_r - ref_l):
            b.obj.anchor = {"x": round(b.x0, 1), "y": round(b.y0, 1), "wrap": "square"}
            floats.append(b)
            beside.append((b.x0, b.y0, b.x1, b.y1))
        else:
            inline.append(b)
    items = lines + boxes + inline
    out = []
    if not items and not floats:
        if pd.no > 0:
            out.append(Para([Run("")], fmt={"pagebreak": True, "before": 0.0, "after": 0.0, "exact": 1.0}))
        doc.blocks += out
        return
    tree = xy_cut(items, (ref_l, ref_r))
    # section bookkeeping for this page
    starts_cols = _has_cols(tree) and (tree[0] == "cols" or (tree[0] == "seq" and tree[1][0][0] == "cols"))
    new_sig = None
    if starts_cols:
        cw, _g = _cols_of(tree, page, W)
        new_sig = tuple(round(c) for c in cw)
    continuing = bool(starts_cols and state["cols"] and sec_page is None and state["sig"] and len(state["sig"]) == len(new_sig)
                      and all(abs(a - b) <= 10 for a, b in zip(state["sig"], new_sig)))
    Hb = H - mb
    e_body = ctx.body_size * 1.2

    def begin_page_marker():
        """Page break, or a section that starts on a new page, before the first block of this page."""
        if pd.no == 0 and not doc.blocks:
            if sec_page is not None or starts_cols:
                return "sec"
            return None
        if continuing:
            return None if state["last_full"] else "pb"
        return "sec" if (sec_page is not None or starts_cols != state["cols"]) else "pb"

    marker = begin_page_marker()
    emitted = {"first": True}
    prev_bottom = {"v": None}

    def start_blocks():
        if marker == "sec":
            cols = []
            gap = 36.0
            if starts_cols:
                cols, gap = _cols_of(tree, page, W)
            state["cols"] = bool(cols)
            state["sig"] = tuple(round(c) for c in cols) if cols else None
            out.append(Section(page=sec_page or {}, cols=cols, gap=gap, new_page=True))

    start_blocks()
    # floating pictures are anchored at the top of the page's text
    for b in floats:
        out.append(b.obj)

    def first_flag(p):
        if emitted["first"]:
            emitted["first"] = False
            if marker == "pb":
                p.fmt["pagebreak"] = True

    def emit_leaf(items_, rl, rr, first_in_flow):
        txt = [i for i in items_ if isinstance(i, Ln)]
        rest = sorted([i for i in items_ if not isinstance(i, Ln)], key=lambda b: b.y0)
        seq = sorted(txt + rest, key=lambda i: (i.y0, i.x0))
        run, prev_item_bottom = [], prev_bottom["v"]
        blocks_local = []

        def flush():
            nonlocal run
            if not run:
                return
            ps, last = [], None
            for grp, box in _by_box(run, pd.deco[0], tbl_boxes):
                sub, last = build_paragraphs(grp, rl, rr, ctx, pd.no, prev_bottom["v"] if prev_bottom["v"] is not None else (mt, 0.0), beside)
                _decorate(sub, grp, box, pd.deco)
                ps.extend(sub)
            for p in ps:
                lv = _heading_level(p, pd, ctx)
                if lv:
                    p.kind, p.level = "h", lv
                    p.fmt["plain"] = True
                first_flag(p)
            blocks_local.extend(ps)
            prev_bottom["v"] = last
            run = []

        for it in seq:
            if isinstance(it, Ln):
                run.append(it)
            else:
                flush()
                obj = it.obj
                pv = prev_bottom["v"] if prev_bottom["v"] is not None else (mt, 0.0)
                gap = max(0.0, it.y0 - (pv[0] + 0.2 * pv[1]))
                if isinstance(obj, Image):
                    obj.before = round(gap, 1)
                    cx = (it.x0 + it.x1) / 2
                    if abs(cx - (rl + rr) / 2) < 8 and it.x0 - rl > 6:
                        obj.align = "center"
                    else:
                        obj.left = round(max(0.0, it.x0 - rl), 1)
                    first_flag_obj = emitted["first"] and marker == "pb"
                    if first_flag_obj:
                        blocks_local.append(Para([Run("")], fmt={"pagebreak": True, "before": 0.0, "after": 0.0, "exact": 1.0}))
                    emitted["first"] = False
                elif isinstance(obj, Table):
                    if blocks_local and isinstance(blocks_local[-1], Para):
                        blocks_local[-1].fmt["after"] = round(gap, 1)
                    elif emitted["first"] and marker == "pb":
                        blocks_local.append(Para([Run("")], fmt={"pagebreak": True, "before": 0.0, "after": 0.0, "exact": round(max(1.0, gap), 1)}))
                    elif gap > 1.5:
                        blocks_local.append(Para([Run("")], fmt={"before": 0.0, "after": 0.0, "exact": round(gap, 1)}))
                    emitted["first"] = False
                blocks_local.append(obj)
                prev_bottom["v"] = (it.y1, 0.0)
        flush()
        return blocks_local

    def emit_node(node, top):
        if node[0] == "leaf":
            if state["cols"] and not top_cols_open["v"]:
                state["cols"], state["sig"] = False, None
            return emit_leaf(node[1], ref_l, ref_r, top)
        if node[0] == "seq":
            res = []
            for k, ch in enumerate(node[1]):
                if ch[0] == "cols":
                    res += emit_cols(ch, k == len(node[1]) - 1)
                else:
                    if state["cols"] and not (starts_cols and k == 0) and ch is not node[1][0]:
                        pass
                    res += emit_node(ch, top)
            return res
        if node[0] == "cols":
            return emit_cols(node, True)
        return []

    top_cols_open = {"v": False}

    def emit_cols(node, last_on_page):
        res = []
        cols, gap = _cols_of(node, page, W)
        first_node = node is tree or (tree[0] == "seq" and tree[1][0] is node)
        if not (first_node and (starts_cols and (marker == "sec" or continuing))):
            res.append(Section(page=sec_page or {}, cols=cols, gap=gap, new_page=False))
        state["cols"], state["sig"] = True, tuple(round(c) for c in cols)
        top_cols_open["v"] = True
        for k, ch in enumerate(node[1]):
            leaves = flatten(ch)
            allit = [i for lf in leaves for i in lf]
            cl = min((i.x0 for i in allit), default=ref_l)
            cr = max((i.x1 for i in allit), default=ref_r)
            if k:
                prev_bottom["v"] = None
            for lf in leaves:
                res += emit_leaf(lf, cl, cr, False)
            bottom = max((i.y1 for i in allit), default=0.0)
            full = bottom >= Hb - 2.2 * e_body
            if k < len(node[1]) - 1:
                if not full:
                    res.append(ColBreak())
            else:
                state["last_full"] = full
        if not last_on_page:
            res.append(Section(page=sec_page or {}, cols=[], gap=36.0, new_page=False))
            state["cols"], state["sig"] = False, None
        top_cols_open["v"] = False
        return res

    out += emit_node(tree, True)
    # keep the columns state tidy at the end of the page: if a page ends inside a column section the next page's marker fixes it
    doc.blocks += out


def _cols_of(node, page, W):
    """Column widths and gap for a ("cols", ...) node (or the first one inside a "seq")."""
    if node[0] == "seq":
        node = next(c for c in node[1] if c[0] == "cols")
    kids = node[1]
    ext = []
    for ch in kids:
        its = [i for lf in flatten(ch) for i in lf]
        ext.append((min(i.x0 for i in its), max(i.x1 for i in its)))
    gaps = [max(6.0, ext[k + 1][0] - ext[k][1]) for k in range(len(ext) - 1)]
    gap = sum(gaps) / len(gaps) if gaps else 36.0
    total = W - page["ml"] - page["mr"]
    widths = [e[1] - e[0] for e in ext]
    scale = (total - gap * (len(widths) - 1)) / max(1.0, sum(widths))
    return [round(w * scale, 1) for w in widths], round(gap, 1)


def read_for_conversion(path, progress=None, password=None, langs=("eng", "amh")):
    """The reader used when a PDF becomes DOCX/ODT/RTF: page-true layout. A scanned PDF is recognised first (bundled Tesseract),
    and then converted like any other. Raises when the layout reader cannot cope, so the caller can fall back."""
    import pymupdf
    import tempfile
    from pathlib import Path as _P
    scan = set()
    src = str(path)
    tmp = None
    try:
        pdf = pymupdf.open(src)
        if pdf.needs_pass:
            pdf.authenticate(password or "")
        if pdf.page_count:
            from . import ocr as _ocr
            from .legacytext import page_garbled
            # a short page (a heading and a table) still has its text; only a page with none, or old-font marks, is a scan
            scan = {i for i in range(pdf.page_count) if not pdf[i].get_text("text").strip() or page_garbled(pdf[i])}
        pdf.close()
    except Exception:  # noqa: BLE001
        scan = set()
    if scan:
        try:
            from . import ocr as _ocr
            tmp = tempfile.mkdtemp(prefix="vgocr")
            dest = str(_P(tmp) / "scan.pdf")
            for use in ([l for l in langs if l], ["eng"]):      # the full set, then English alone if a language file is missing
                try:
                    _ocr.ocr_document(src, dest, use, "auto", True)
                    src = dest
                    break
                except Exception:  # noqa: BLE001
                    continue
            else:
                scan = set()
        except Exception:  # noqa: BLE001
            scan = set()                                   # no recogniser here: the note about the missing text layer stays
    try:
        return read_pdf_layout(src, progress=progress, password=password, scan_pages=scan)
    finally:
        if tmp:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)
