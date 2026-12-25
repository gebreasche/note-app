"""Reader for OpenDocument files (ODT text, ODS spreadsheets, ODP slides) and the older OpenOffice 1.x versions (SXW, SXC, SXI)."""
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET

from .docmodel import Cell, Doc, Image, Para, Rule, Run, Table, clean, make_image, merge_runs, roman
from .media import MediaError

NS = {"office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0", "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
      "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0", "draw": "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0",
      "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0", "fo": "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0",
      "xlink": "http://www.w3.org/1999/xlink", "svg": "urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0",
      "presentation": "urn:oasis:names:tc:opendocument:xmlns:presentation:1.0", "dc": "http://purl.org/dc/elements/1.1/",
      "meta": "urn:oasis:names:tc:opendocument:xmlns:meta:1.0"}
# OpenOffice 1.x used other namespace names for the same things
OLD = {"office": "http://openoffice.org/2000/office", "text": "http://openoffice.org/2000/text", "table": "http://openoffice.org/2000/table",
       "draw": "http://openoffice.org/2000/drawing", "style": "http://openoffice.org/2000/style",
       "fo": "http://www.w3.org/1999/XSL/Format", "xlink": "http://www.w3.org/1999/xlink",
       "presentation": "http://openoffice.org/2000/presentation", "dc": "http://purl.org/dc/elements/1.1/",
       "meta": "http://openoffice.org/2000/meta"}
MAX_ROWS = 20000
MAX_REPEAT = 200


class _Ctx:
    def __init__(self, z, ns):
        self.z, self.ns = z, ns
        self.styles = {}              # name -> dict(b,i,u,s,sup,sub,parent,heading)
        self.list_ordered = {}        # list style name -> {level: ordered}
        self.skipped = 0
        self.end_names = set()        # names of office:annotation-end elements
        self.open_notes = {}          # name -> comment text, while its range is open
        self.point = []               # comments without an end: apply to the next text
        self.regions = {}             # tracked changes: id -> (kind, author, date, deleted text)
        self.cur_rev = {}             # changed regions that are open right now: id -> rev string
        self.tstyle = {}              # table / column / row / cell style name -> its properties

    def q(self, name):
        p, l = name.split(":")
        return "{%s}%s" % (self.ns[p], l)

    def at(self, el, name):
        return el.get(self.q(name))


def _load_page(ctx, sroot, doc):
    """Page size, margins, header and footer of the first master page."""
    q = ctx.q
    mp = next(iter(sroot.iter(q("style:master-page"))), None)
    if mp is None:
        return
    lay = ctx.at(mp, "style:page-layout-name")
    for pl in list(sroot.iter(q("style:page-layout"))):
        if ctx.at(pl, "style:name") != lay:
            continue
        pr = pl.find(q("style:page-layout-properties"))
        if pr is None:
            break
        w, h = _len_pt(ctx.at(pr, "fo:page-width")), _len_pt(ctx.at(pr, "fo:page-height"))
        if w and h:
            pg = {"w": w, "h": h}
            for key, attr in (("ml", "fo:margin-left"), ("mr", "fo:margin-right"), ("mt", "fo:margin-top"), ("mb", "fo:margin-bottom")):
                v = _len_pt(ctx.at(pr, attr))
                if v is not None:
                    pg[key] = v
            hf = pl.find(q("style:header-style") + "/" + q("style:header-footer-properties"))
            ff = pl.find(q("style:footer-style") + "/" + q("style:header-footer-properties"))
            if mp.find(q("style:header")) is not None and hf is not None:
                pg["mt"] = pg.get("mt", 56.7) + (_len_pt(ctx.at(hf, "fo:min-height")) or 0.0)
            if mp.find(q("style:footer")) is not None and ff is not None:
                pg["mb"] = pg.get("mb", 56.7) + (_len_pt(ctx.at(ff, "fo:min-height")) or 0.0)
            doc.page = pg
        break
    for tag, attr in (("style:header", "header"), ("style:footer", "footer")):
        el = mp.find(q(tag))
        paras = []
        if el is not None:
            for p in el:
                if p.tag in (q("text:p"), q("text:h")):
                    paras.append(_para_of(ctx, p))
        if any(x.text.strip() or any(r.field for r in x.runs) for x in paras):
            setattr(doc, attr, paras)


def _len_pt(v):
    """'2.5cm' / '12pt' / '0.1in' / '3mm' / '4px' -> points (None when it is not a length)."""
    m = re.fullmatch(r"\s*(-?[\d.]+)\s*(pt|cm|mm|in|px)?\s*", v or "")
    if not m:
        return None
    n = float(m.group(1))
    return n * {"pt": 1.0, "cm": 72 / 2.54, "mm": 72 / 25.4, "in": 72.0, "px": 0.75, None: 1.0}[m.group(2)]


def _line_of(v):
    """fo:border-* value 'w style #rrggbb' -> (pt, '#rrggbb') or None for no line."""
    if not v or v.strip() == "none" or "none" in v.split():
        return None
    parts = v.split()
    w = next((_len_pt(x) for x in parts if _len_pt(x) is not None), 0.75)
    col = next((x.lower() for x in parts if re.fullmatch(r"#[0-9a-fA-F]{6}", x)), "#000000")
    return (max(0.25, w), col)


def _load_styles(ctx, root):
    q = ctx.q
    for st in root.iter(q("style:style")):
        fam = ctx.at(st, "style:family")
        nm = ctx.at(st, "style:name")
        if fam == "table-cell":
            tc = st.find(q("style:table-cell-properties"))
            if tc is None:
                continue
            d = {"fill": "", "borders": None, "pad": None, "valign": ""}
            bg = ctx.at(tc, "fo:background-color") or ""
            d["fill"] = bg.lower() if re.fullmatch(r"#[0-9a-fA-F]{6}", bg) else ""
            allb = ctx.at(tc, "fo:border")
            sides = {k: ctx.at(tc, f"fo:border-{n}") for k, n in (("t", "top"), ("l", "left"), ("b", "bottom"), ("r", "right"))}
            if allb is not None or any(v is not None for v in sides.values()):
                d["borders"] = {k: _line_of(v if v is not None else allb) for k, v in sides.items()}
            pad = ctx.at(tc, "fo:padding")
            ps = [_len_pt(ctx.at(tc, f"fo:padding-{n}") or pad) for n in ("top", "left", "bottom", "right")]
            if any(x is not None for x in ps):
                d["pad"] = tuple(0.0 if x is None else x for x in ps)
            va = ctx.at(tc, "style:vertical-align") or ""
            d["valign"] = {"middle": "center", "bottom": "bottom"}.get(va, "")
            ctx.tstyle[nm] = d
        elif fam == "table-column":
            c = st.find(q("style:table-column-properties"))
            w = _len_pt(ctx.at(c, "style:column-width")) if c is not None else None
            if w:
                ctx.tstyle[nm] = {"w": w}
        elif fam == "table-row":
            c = st.find(q("style:table-row-properties"))
            h = _len_pt(ctx.at(c, "style:min-row-height") or ctx.at(c, "style:row-height")) if c is not None else None
            if h:
                ctx.tstyle[nm] = {"h": h}
        elif fam == "table":
            c = st.find(q("style:table-properties"))
            if c is not None:
                ctx.tstyle[nm] = {"left": _len_pt(ctx.at(c, "fo:margin-left")) or 0.0}
    for st in root.iter(q("style:style")):
        name = ctx.at(st, "style:name")
        if (ctx.at(st, "style:family") or "").startswith("table"):      # table styles are kept apart (ctx.tstyle): the names can repeat
            continue
        tp = st.find(q("style:text-properties"))
        d = {"parent": ctx.at(st, "style:parent-style-name"), "b": False, "i": False, "u": False, "s": False, "sup": False,
             "sub": False, "color": "", "size": 0.0, "font": "", "hl": ""}
        if tp is not None and ctx.at(st, "style:family") == "text":      # span styles only: paragraph styles set the page's look
            c = ctx.at(tp, "fo:color") or ""
            d["color"] = c.lower() if re.fullmatch(r"#[0-9a-fA-F]{6}", c) and c.lower() != "#000000" else ""
            m = re.fullmatch(r"([\d.]+)pt", ctx.at(tp, "fo:font-size") or "")
            d["size"] = float(m.group(1)) if m else 0.0
            d["font"] = ctx.at(tp, "style:font-name") or ""
            bg = ctx.at(tp, "fo:background-color") or ""
            d["hl"] = bg.lower() if re.fullmatch(r"#[0-9a-fA-F]{6}", bg) else ""
        if tp is not None:
            fw = ctx.at(tp, "fo:font-weight") or ""
            d["b"] = fw == "bold" or (fw.isdigit() and int(fw) >= 600)
            d["i"] = (ctx.at(tp, "fo:font-style") or "") in ("italic", "oblique")
            d["u"] = (ctx.at(tp, "style:text-underline-style") or "none") != "none"
            d["s"] = (ctx.at(tp, "style:text-line-through-style") or "none") != "none"
            pos = ctx.at(tp, "style:text-position") or ""
            if pos.startswith("super") or (re.match(r"^\d", pos) and not pos.startswith("0%")):
                d["sup"] = True
            elif pos.startswith("sub") or pos.startswith("-"):
                d["sub"] = True
        pp = st.find(q("style:paragraph-properties"))
        d["align"] = (ctx.at(pp, "fo:text-align") if pp is not None else "") or ""
        fm = {}
        if pp is not None:
            for key, attr in (("before", "fo:margin-top"), ("after", "fo:margin-bottom"), ("left", "fo:margin-left"),
                              ("right", "fo:margin-right"), ("first", "fo:text-indent")):
                v = _len_pt(ctx.at(pp, attr))
                if v is not None and (v or key in ("before", "after")):
                    fm[key] = v
            lh = ctx.at(pp, "fo:line-height") or ""
            if lh.endswith("%") and lh[:-1].replace(".", "").isdigit() and abs(float(lh[:-1]) - 100) > 3:
                fm["line"] = round(float(lh[:-1]) / 100, 2)
            elif _len_pt(lh) and not lh.endswith("%"):
                fm["exact"] = _len_pt(lh)
            bd = {}
            for k, n in (("t", "top"), ("l", "left"), ("b", "bottom"), ("r", "right")):
                ln = _line_of(ctx.at(pp, f"fo:border-{n}") or ctx.at(pp, "fo:border"))
                if ln:
                    bd[k] = ln + (_len_pt(ctx.at(pp, f"fo:padding-{n}") or ctx.at(pp, "fo:padding")) or 0.0,)
            if bd:
                fm["bdr"] = bd
            bg = ctx.at(pp, "fo:background-color") or ""
            if re.fullmatch(r"#[0-9a-fA-F]{6}", bg):
                fm["shade"] = bg.lower()
        d["fmt"] = fm
        ctx.styles[name] = d
    for ls in root.iter(q("text:list-style")):
        name = ctx.at(ls, "text:name") or ctx.at(ls, "style:name")
        lv = {}
        for l in ls:
            n = ctx.at(l, "text:level")
            if n and n.isdigit():
                lv[int(n) - 1] = l.tag.endswith("list-level-style-number")
        ctx.list_ordered[name] = lv


def _style(ctx, name):
    d = {"b": False, "i": False, "u": False, "s": False, "sup": False, "sub": False, "color": "", "size": 0.0, "font": "", "hl": ""}
    chain, seen = [], 0
    while name and name in ctx.styles and seen < 10:
        chain.append(ctx.styles[name])
        name = ctx.styles[name]["parent"]
        seen += 1
    for c in reversed(chain):
        for k in d:
            d[k] = c[k] or d[k] if k in ("color", "size", "font", "hl") else (d[k] or c[k])
    return d


def _heading_from_style(ctx, name):
    seen = 0
    while name and seen < 10:
        m = re.match(r"(?i)^(?:heading|überschrift|titre)[\s_]*(\d)", name.replace("_20_", " "))
        if m:
            return int(m.group(1))
        if name.lower() in ("title",):
            return 1
        if name.lower() == "subtitle":
            return 2
        name = ctx.styles.get(name, {}).get("parent")
        seen += 1
    return 0


def _keep_revisions():
    from . import docread_ooxml
    return docread_ooxml.KEEP_REVISIONS


def _load_changes(ctx, root):
    q = ctx.q
    for reg in root.iter(q("text:changed-region")):
        rid = ctx.at(reg, "text:id") or ""
        for kind, tag in (("ins", "text:insertion"), ("del", "text:deletion")):
            el = reg.find(q(tag))
            if el is None:
                continue
            info = el.find(q("office:change-info"))
            author = date = ""
            if info is not None:
                a, d = info.find(q("dc:creator")), info.find(q("dc:date"))
                author = (a.text or "") if a is not None else ""
                date = (d.text or "") if d is not None else ""
            text = "\n".join("".join(p.itertext()) for p in el.iter(q("text:p"))) if kind == "del" else ""
            ctx.regions[rid] = (kind, author, date, text)


def _inline(ctx, el, runs, base, link=""):
    q = ctx.q
    if el.text:
        runs.append(Run(clean(el.text), link=link, **base))
    for ch in el:
        t = ch.tag
        if t == q("text:span"):
            st = dict(base)
            sd = _style(ctx, ctx.at(ch, "text:style-name"))
            for k in sd:
                st[k] = (sd[k] or st[k]) if k in ("color", "size", "font", "hl") else (st[k] or sd[k])
            _inline(ctx, ch, runs, st, link)
        elif t == q("text:a"):
            _inline(ctx, ch, runs, base, ctx.at(ch, "xlink:href") or "")
        elif t == q("text:s"):
            n = ctx.at(ch, "text:c")
            runs.append(Run(" " * (int(n) if n and n.isdigit() else 1), **base))
        elif t == q("text:tab"):
            runs.append(Run("\t", **base))
        elif t == q("text:line-break"):
            runs.append(Run("\n", **base))
        elif t == q("office:annotation"):
            parts = []
            for p in ch.iter(q("text:p")):
                parts.append("".join(p.itertext()).strip())
            runs.append(Run("", note="\x00S" + (ctx.at(ch, "office:name") or "") + "\x00" + "\n".join(x for x in parts if x)))
        elif t == q("office:annotation-end"):
            runs.append(Run("", note="\x00E" + (ctx.at(ch, "office:name") or "") + "\x00"))
        elif t == q("text:note"):
            end = ctx.at(ch, "text:note-class") == "endnote"
            body = ch.find(q("text:note-body"))
            text = " ".join("".join(p.itertext()).strip() for p in body.iter(q("text:p"))).strip() if body is not None else ""
            if end:
                ctx.en_n = getattr(ctx, "en_n", 0) + 1
                mark = roman(ctx.en_n)
            else:
                ctx.fn_n = getattr(ctx, "fn_n", 0) + 1
                mark = str(ctx.fn_n)
            runs.append(Run(mark, sup=True, foot=text or "(note)", fend=end, size=base.get("size", 0.0)))
        elif t in (q("text:page-number"), q("text:page-count")):
            runs.append(Run("1", field="PAGE" if t == q("text:page-number") else "NUMPAGES", link=link, **dict(base, rev=base.get("rev", ""))))
        elif t == q("text:change-start"):
            r = ctx.regions.get(ctx.at(ch, "text:change-id") or "")
            if r and r[0] == "ins" and _keep_revisions():
                ctx.cur_rev[ctx.at(ch, "text:change-id")] = f"ins|{r[1]}|{r[2]}"
                base["rev"] = next(reversed(ctx.cur_rev.values()))
        elif t == q("text:change-end"):
            ctx.cur_rev.pop(ctx.at(ch, "text:change-id") or "", None)
            base["rev"] = next(reversed(ctx.cur_rev.values())) if ctx.cur_rev else ""
        elif t == q("text:change"):
            r = ctx.regions.get(ctx.at(ch, "text:change-id") or "")
            if r and r[0] == "del" and r[3] and _keep_revisions():
                runs.append(Run(r[3], link=link, **dict(base, rev=f"del|{r[1]}|{r[2]}")))
        elif t in (q("text:bookmark"), q("text:sequence-decls"), q("svg:desc"), q("svg:title")):
            pass
        else:
            _inline(ctx, ch, runs, base, link)
        if ch.tail:
            runs.append(Run(clean(ch.tail), link=link, **base))


def _resolve_notes(ctx, runs):
    out = []
    for r in runs:
        n = r.note
        if n.startswith("\x00"):
            kind, name, text = n[1], n[2:].split("\x00")[0], n.split("\x00", 2)[2]
            if kind == "S":
                if name and name in ctx.end_names:
                    ctx.open_notes[name] = text
                elif text:
                    ctx.point.append(text)
            else:
                ctx.open_notes.pop(name, None)
            continue
        if r.text:
            texts = list(ctx.open_notes.values()) + ctx.point
            ctx.point = []
            if texts:
                r.note = "\n".join(t for t in texts if t)
        out.append(r)
    return out


def _para_of(ctx, el, kind=None, level=1, ordered=False):
    q = ctx.q
    sname = ctx.at(el, "text:style-name")
    runs = []
    base0 = _style(ctx, sname)
    if ctx.cur_rev:                                    # a tracked insertion that began in an earlier paragraph
        base0 = dict(base0, rev=next(reversed(ctx.cur_rev.values())))
    _inline(ctx, el, runs, base0)
    runs = _resolve_notes(ctx, runs)
    runs = merge_runs(runs)
    if el.tag == q("text:h"):
        ol = ctx.at(el, "text:outline-level")
        lv = int(ol) if ol and ol.isdigit() else 1
        for r in runs:
            r.b = r.i = False
            r.size = 0.0
        return Para(runs, "h", min(max(lv, 1), 6), fmt=_para_fmt(ctx, sname, heading=True))
    lv = _heading_from_style(ctx, sname)
    text = "".join(r.text for r in runs)
    if lv and text.strip():
        for r in runs:
            r.b = r.i = False
        return Para(runs, "h", min(lv, 6))
    al = ctx.styles.get(sname, {}).get("align", "")
    al = {"center": "center", "end": "right", "right": "right", "justify": "justify"}.get(al, "")
    return Para(runs, kind or "p", level, ordered, al, fmt=_para_fmt(ctx, sname))


def _para_fmt(ctx, sname, heading=False):
    """Spacing, indents, lines and shading written in the paragraph's own style."""
    fm = dict(ctx.styles.get(sname, {}).get("fmt") or {})
    if heading:
        fm = {k: v for k, v in fm.items() if k in ("bdr", "shade", "before", "after")}
    return fm


def _images(ctx, el, out):
    q = ctx.q
    for im in el.iter(q("draw:image")):
        href = ctx.at(im, "xlink:href") or ""
        if href.startswith("#") or href.startswith("./"):
            href = href.lstrip("#").lstrip("./")
        try:
            data = ctx.z.read(href)
        except KeyError:
            ctx.skipped += 1
            continue
        m = make_image(data)
        if m:
            out.append(m)
        else:
            ctx.skipped += 1


def _list(ctx, el, out, depth=0, style=None):
    q = ctx.q
    style = ctx.at(el, "text:style-name") or style
    ordered = ctx.list_ordered.get(style, {}).get(depth, False)
    for item in el:
        if item.tag not in (q("text:list-item"), q("text:list-header")):
            continue
        for ch in item:
            if ch.tag in (q("text:p"), q("text:h")):
                p = _para_of(ctx, ch, "li", depth, ordered)
                if p.kind == "h":
                    p = Para(p.runs, "li", depth, ordered)
                if p.text.strip():
                    out.append(p)
                _images(ctx, ch, out)
            elif ch.tag == q("text:list"):
                _list(ctx, ch, out, depth + 1, style)


def _resolve_merges(rows):
    """Covered cells to the right of a wide cell are dropped; those below a tall cell become one placeholder (`vmerge`) of that width."""
    active = {}                                   # column -> [span, rows still covered]
    out = []
    for r in rows:
        new, col, hskip, i = [], 0, 0, 0
        while i < len(r):
            c = r[i]
            if getattr(c, "covered", False):
                if hskip > 0:
                    hskip -= 1
                    i += 1
                    continue
                a = active.get(col)
                span = a[0] if a else 1
                ph = Cell([Para([Run("")])], span)
                ph.vmerge = True
                new.append(ph)
                col += span
                i += span
                if a:
                    a[1] -= 1
                    if a[1] <= 0:
                        del active[col - span]
                continue
            hskip = c.colspan - 1
            if c.rowspan > 1:
                active[col] = [c.colspan, c.rowspan - 1]
            new.append(c)
            col += c.colspan
            i += 1
        out.append(new)
    return out


def _table(ctx, el, out, sheet=False):
    q = ctx.q
    rows = []
    count = 0
    head = [0]

    def walk(parent):
        nonlocal count
        for ch in parent:
            if ch.tag == q("table:table-header-rows") and not rows:
                n0 = len(rows)
                walk(ch)
                head[0] = len(rows) - n0
            elif ch.tag in (q("table:table-row-group"), q("table:table-header-rows"), q("table:table-rows")):
                walk(ch)
            elif ch.tag == q("table:table-row"):
                rep = ctx.at(ch, "table:number-rows-repeated")
                rep = min(int(rep), MAX_REPEAT) if rep and rep.isdigit() else 1
                cells = []
                for c in ch:
                    if c.tag not in (q("table:table-cell"), q("table:covered-table-cell")):
                        continue
                    crep = ctx.at(c, "table:number-columns-repeated")
                    crep = min(int(crep), MAX_REPEAT) if crep and crep.isdigit() else 1
                    if c.tag == q("table:covered-table-cell"):
                        if not sheet:                                  # covered by a merged cell: sorted out once the rows are known
                            for _ in range(crep):
                                ph = Cell([Para([Run("")])])
                                ph.covered = True
                                cells.append(ph)
                        continue
                    span = ctx.at(c, "table:number-columns-spanned")
                    span = int(span) if span and span.isdigit() else 1
                    blocks = []
                    for p in c:
                        if p.tag in (q("text:p"), q("text:h")):
                            pp = _para_of(ctx, p)
                            if pp.kind == "h":
                                pp = Para(pp.runs, "p")
                            blocks.append(pp)
                        elif p.tag == q("text:list"):
                            _list(ctx, p, blocks)
                        elif p.tag == q("table:table"):
                            _table(ctx, p, blocks)
                    if not sheet:
                        _images(ctx, c, blocks)
                    cst = ctx.tstyle.get(ctx.at(c, "table:style-name") or "", {}) if not sheet else {}
                    rsp = ctx.at(c, "table:number-rows-spanned")
                    for _ in range(crep):
                        cell = Cell(blocks or [Para([Run("")])], span, fill=cst.get("fill", ""), valign=cst.get("valign", ""),
                                    borders=cst.get("borders"), pad=cst.get("pad"))
                        if rsp and rsp.isdigit() and int(rsp) > 1:
                            cell.rowspan = int(rsp)
                        cells.append(cell)
                if sheet:
                    cells = cells[:200]
                if cells:
                    for _ in range(1 if not sheet else rep if any(c.text for c in cells) else 1):
                        rows.append(cells)
                        count += 1
                if count > MAX_ROWS:
                    return

    walk(el)
    if not sheet:
        rows = _resolve_merges(rows)
    if sheet:
        while rows and not any(c.text for c in rows[-1]):
            rows.pop()
        width = max((max((i for i, c in enumerate(r) if c.text), default=-1) + 1 for r in rows), default=0)
        rows = [r[:width] for r in rows]
        rows = [r + [Cell([Para([Run("")])])] * (width - len(r)) for r in rows]
    if rows:
        if len(rows) > 1 and all(c.text for c in rows[0]):
            for c in rows[0]:
                c.header = True
        t = Table(rows, head=min(head[0], len(rows) - 1) if not sheet else 0)
        if not sheet:
            cols = []
            for ch in el.iter(q("table:table-column")):
                w = ctx.tstyle.get(ctx.at(ch, "table:style-name") or "", {}).get("w")
                rep = ctx.at(ch, "table:number-columns-repeated")
                cols += [w or 0.0] * (min(int(rep), MAX_REPEAT) if rep and rep.isdigit() else 1)
            ncols = max((sum(c.colspan for c in r) for r in rows), default=0)
            if len(cols) == ncols and all(cols):
                t.widths = cols
            ts = ctx.tstyle.get(ctx.at(el, "table:style-name") or "", {})
            t.left = ts.get("left", 0.0) or 0.0
            hs = []
            for tr in el.iter(q("table:table-row")):
                h = ctx.tstyle.get(ctx.at(tr, "table:style-name") or "", {}).get("h", 0.0)
                rep = ctx.at(tr, "table:number-rows-repeated")
                hs += [h] * (min(int(rep), MAX_REPEAT) if rep and rep.isdigit() else 1)
            if len(hs) == len(rows) and any(hs):
                t.heights = hs
        out.append(t)
    return rows


def _body(ctx, el, out):
    q = ctx.q
    for ch in el:
        t = ch.tag
        if t in (q("text:p"), q("text:h")):
            p = _para_of(ctx, ch)
            hold = []
            _images(ctx, ch, hold)
            if p.text.strip() or not hold:
                out.append(p)
            out.extend(hold)
        elif t == q("text:list"):
            _list(ctx, ch, out)
        elif t == q("table:table"):
            _table(ctx, ch, out)
        elif t in (q("text:section"), q("text:table-of-content"), q("text:index-body"), q("text:index-title"),
                   q("text:alphabetical-index"), q("text:user-index"), q("text:illustration-index"), q("text:table-index"),
                   q("text:bibliography")):
            _body(ctx, ch, out)
        elif t == q("draw:frame") or t == q("draw:text-box") or t == q("draw:g"):
            _images(ctx, ch, out)
            _body(ctx, ch, out)


def _frame_blocks(ctx, frame, out):
    q = ctx.q
    for ch in frame.iter():
        pass
    for tb in frame.iter(q("draw:text-box")):
        _body(ctx, tb, out)
    _images(ctx, frame, out)


def read_odf(path):
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise MediaError("This file is damaged.")
    names = z.namelist()
    if "META-INF/manifest.xml" in names and b"encryption-data" in z.read("META-INF/manifest.xml"):
        raise MediaError("This file is password-protected.")
    if "content.xml" not in names:
        raise MediaError("This does not look like an OpenDocument file.")
    try:
        root = ET.fromstring(z.read("content.xml"))
    except ET.ParseError:
        raise MediaError("This file is damaged (its content can't be read).")
    ns = NS if root.tag.startswith("{" + NS["office"]) else OLD
    ctx = _Ctx(z, ns)
    for e in root.iter("{%s}annotation-end" % ns["office"]):
        ctx.end_names.add(e.get("{%s}name" % ns["office"]) or "")
    _load_styles(ctx, root)
    _load_changes(ctx, root)
    sroot = None
    if "styles.xml" in names:
        try:
            sroot = ET.fromstring(z.read("styles.xml"))
            _load_styles(ctx, sroot)
        except ET.ParseError:
            sroot = None
    q = ctx.q
    body = root.find(q("office:body"))
    doc = Doc()
    if body is None:                                   # OpenOffice 1.x: the content sits directly under the root
        body = root
        inner = root.find(q("office:body"))
        body = inner if inner is not None else root
    if sroot is not None:
        try:
            _load_page(ctx, sroot, doc)
        except Exception:                                  # a page setup we can't read must never stop the text from opening
            pass
    if "meta.xml" in names:
        try:
            m = ET.fromstring(z.read("meta.xml"))
            for e in m.iter("{%s}title" % ns["dc"]):
                if (e.text or "").strip():
                    doc.title = e.text.strip()
            for e in m.iter("{%s}creator" % ns["dc"]):
                if (e.text or "").strip():
                    doc.author = e.text.strip()
        except ET.ParseError:
            pass
    kind = None
    for child in body:
        local = child.tag.split("}")[-1]
        if local in ("text", "spreadsheet", "presentation"):
            kind, node = local, child
            break
    else:
        kind, node = "text", body
    if kind == "text":
        _body(ctx, node, doc.blocks)
    elif kind == "spreadsheet":
        for tb in node.findall(q("table:table")):
            title = ctx.at(tb, "table:name") or "Sheet"
            tmp = []
            rows = _table(ctx, tb, tmp, sheet=True)
            if rows:
                doc.add(Para([Run(title)], "h", 2))
                for t in tmp:
                    doc.add(t)
    else:
        n = 0
        for pg in node.findall(q("draw:page")):
            n += 1
            doc.add(Rule(True))
            title, rest = "", []
            for fr in pg.findall(q("draw:frame")):
                cls = ctx.at(fr, "presentation:class")
                tmp = []
                _frame_blocks(ctx, fr, tmp)
                if cls == "title" and not title and tmp and isinstance(tmp[0], Para):
                    title = tmp[0].text.strip()
                    tmp = tmp[1:]
                if cls in ("page-number", "footer", "date-time", "header"):
                    continue
                rest += tmp
            doc.add(Para([Run(f"Slide {n}" + (f": {title}" if title else ""))], "h", 2))
            for b in rest:
                doc.add(b)
            notes = pg.find(q("presentation:notes"))
            if notes is not None:
                tmp = []
                for fr in notes.findall(q("draw:frame")):
                    if ctx.at(fr, "presentation:class") == "notes":
                        _frame_blocks(ctx, fr, tmp)
                txt = " ".join(b.text for b in tmp if isinstance(b, Para)).strip()
                if txt:
                    doc.add(Para([Run("Notes: " + txt, i=True)], "quote"))
        if doc.blocks and isinstance(doc.blocks[0], Rule):
            doc.blocks.pop(0)
    if ctx.skipped:
        doc.notes.append(f"{ctx.skipped} picture(s) in a format that can't be shown were left out.")
    if not doc.blocks:
        raise MediaError("There is nothing to show in this file.")
    return doc
