"""Writes a Doc as an OpenDocument text file (.odt), by hand: paragraphs, headings, lists, tables, pictures, links, and
the run styles (bold, italic, underline, strike, super/subscript, colour, size, font, highlight)."""
import json
import re
import zipfile
from xml.sax.saxutils import escape, quoteattr

from .docmodel import ETHIOPIC, Image, Para, Rule, Run, Table, merge_runs

_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")
NS = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
      'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
      'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
      'xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" '
      'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0"')
LEVELS = 6


def _x(t):
    return escape(_BAD.sub("", t))


class _Builder:
    def __init__(self):
        self.styles = {}            # run-style key -> name
        self.style_xml = []
        self.pstyles = {}           # paragraph-style key -> name
        self.pstyle_xml = []
        self.media = []             # (name, bytes, mime)
        self.ordered_lists = 0
        self.changes = []           # tracked-change regions, written ahead of the text
        self.tstyles = {}           # table / column / row / cell automatic styles already written
        self.list_names = []        # one numbered-list style per separate ordered list (so numbering restarts)
        self.ncomments = 0
        self.author = ""

    # ---------------------------------------------------------- run styles
    def run_style(self, r):
        key = (r.b, r.i, r.u, r.s, r.sup, r.sub, r.color, r.size, r.font, r.hl, r.caps)
        if not any(key):
            return None
        if key in self.styles:
            return self.styles[key]
        name = f"T{len(self.styles) + 1}"
        self.styles[key] = name
        p = []
        if r.b:
            p.append('fo:font-weight="bold" style:font-weight-asian="bold" style:font-weight-complex="bold"')
        if r.i:
            p.append('fo:font-style="italic" style:font-style-asian="italic" style:font-style-complex="italic"')
        if r.u:
            p.append('style:text-underline-style="solid" style:text-underline-width="auto" style:text-underline-color="font-color"')
        if r.s:
            p.append('style:text-line-through-style="solid"')
        if r.sup:
            p.append('style:text-position="super 58%"')
        elif r.sub:
            p.append('style:text-position="sub 58%"')
        if r.caps:
            p.append('fo:font-variant="small-caps"' if r.caps == "small" else 'fo:text-transform="uppercase"')
        if r.color:
            p.append(f'fo:color="{r.color[:7]}"')
        if r.hl:
            p.append(f'fo:background-color="{r.hl[:7]}"')
        if r.size:
            p.append(f'fo:font-size="{r.size:g}pt" style:font-size-asian="{r.size:g}pt" style:font-size-complex="{r.size:g}pt"')
        if r.font:
            f = quoteattr(r.font)
            p.append(f'style:font-name={f} style:font-name-asian={f} style:font-name-complex={f}')
        self.style_xml.append(f'<style:style style:name="{name}" style:family="text"><style:text-properties {" ".join(p)}/></style:style>')
        return name

    def pstyle(self, base, align="", page_break=False, fmt=None):
        fkey = tuple(sorted(fmt.items())) if fmt else ()
        fkey = tuple((k, v) for k, v in fkey if k in ("before", "after", "left", "right", "first", "line", "exact"))
        deco = json.dumps({k: fmt[k] for k in ("bdr", "shade") if fmt and fmt.get(k)}, sort_keys=True) if fmt else ""
        deco = "" if deco == "{}" else deco
        key = (base, align, page_break, fkey, deco)
        if key == ("Standard", "", False, (), ""):
            return "Standard"
        if key in self.pstyles:
            return self.pstyles[key]
        name = f"P{len(self.pstyles) + 1}"
        self.pstyles[key] = name
        props = ""
        if align in ("center", "right", "justify", "left"):
            props += f' fo:text-align="{"end" if align == "right" else ("start" if align == "left" else align)}"'
        f = dict(fkey)
        if f:
            props += (f' fo:margin-top="{f.get("before", 0):g}pt" fo:margin-bottom="{f.get("after", 0):g}pt" '
                      f'fo:margin-left="{f.get("left", 0):g}pt" fo:margin-right="{f.get("right", 0):g}pt" fo:text-indent="{f.get("first", 0):g}pt"')
            if f.get("exact"):
                props += f' fo:line-height="{f["exact"]:g}pt"'
            elif f.get("line"):
                props += f' fo:line-height="{round(f["line"] * 100)}%"'
        if page_break:
            props += ' fo:break-before="page"'
        if deco:
            d = json.loads(deco)
            for k, nm in (("t", "top"), ("l", "left"), ("b", "bottom"), ("r", "right")):
                if k in d.get("bdr", {}):
                    w, col, gap = d["bdr"][k]
                    props += f' fo:border-{nm}="{w:g}pt solid {col}" fo:padding-{nm}="{gap:g}pt"'
            if d.get("shade"):
                props += f' fo:background-color="{d["shade"]}"'
        parent = f' style:parent-style-name="{base}"' if base != "Standard" else ""
        self.pstyle_xml.append(f'<style:style style:name="{name}" style:family="paragraph"{parent}>'
                               f'<style:paragraph-properties{props}/></style:style>')
        return name

    def _change(self, rev, body, text):
        """Mark a run as a tracked insertion, or replace it with a marker for a tracked deletion."""
        kind, _s, rest = rev.partition("|")
        author, _s, date = rest.partition("|")
        cid = f"ct{len(self.changes) + 1}"
        info = (f"<office:change-info><dc:creator>{escape(author or 'Author')}</dc:creator>"
                f"<dc:date>{escape((date or '2000-01-01T00:00:00Z').rstrip('Z'))}</dc:date></office:change-info>")
        if kind == "del":
            paras = "".join(f"<text:p>{escape(x)}</text:p>" for x in text.split("\n"))
            self.changes.append(f'<text:changed-region text:id="{cid}"><text:deletion>{info}{paras}</text:deletion></text:changed-region>')
            return f'<text:change text:change-id="{cid}"/>'
        self.changes.append(f'<text:changed-region text:id="{cid}"><text:insertion>{info}</text:insertion></text:changed-region>')
        return f'<text:change-start text:change-id="{cid}"/>{body}<text:change-end text:change-id="{cid}"/>'

    # ---------------------------------------------------------- inline
    def runs(self, runs):
        out = []
        open_note = None
        after_marker = False
        for r in merge_runs(runs):
            t = _BAD.sub("", r.text)
            if not t:
                continue
            if open_note is not None and r.note != open_note[0]:
                out.append(f'<office:annotation-end office:name="c{open_note[1]}"/>')
                open_note = None
            if r.note and open_note is None:
                self.ncomments += 1
                open_note = (r.note, self.ncomments)
                paras = "".join(f"<text:p>{escape(_BAD.sub('', x))}</text:p>" for x in r.note.split("\n"))
                out.append(f'<office:annotation office:name="c{self.ncomments}"><dc:creator>{escape(self.author or "Author")}</dc:creator>{paras}</office:annotation>')
            if r.foot:
                self.nnote = getattr(self, "nnote", 0) + 1
                cls = "endnote" if r.fend else "footnote"
                out.append(f'<text:note text:id="n{self.nnote}" text:note-class="{cls}"><text:note-citation>{escape(t)}</text:note-citation>'
                           f'<text:note-body><text:p text:style-name="Standard">{escape(_BAD.sub("", r.foot))}</text:p></text:note-body></text:note>')
                continue
            parts = re.split(r"(\n|\t| {2,})", t)
            body = ""
            for p in parts:
                if p == "\n":
                    body += "<text:line-break/>"
                elif p == "\t":
                    body += "<text:tab/>"
                elif p and p.strip(" ") == "" and len(p) >= 2:
                    body += f'<text:s text:c="{len(p)}"/>'
                elif p:
                    body += escape(p)
            if ETHIOPIC.search(t) and not r.font:
                r = Run(r.text, r.b, r.i, r.u, r.s, r.sup, r.sub, r.link, r.color, r.size, "Nyala", r.hl, r.note, caps=r.caps, rev=r.rev)
            st = self.run_style(r)
            if st:
                body = f'<text:span text:style-name="{st}">{body}</text:span>'
            if r.link and re.match(r"(https?:|mailto:|#)", r.link):
                body = f'<text:a xlink:type="simple" xlink:href={quoteattr(r.link)}>{body}</text:a>'
            if after_marker and body.startswith(" "):     # a space right after a change marker would be dropped by the reader
                body = "<text:s/>" + body[1:]
            after_marker = False
            if r.rev:
                body = self._change(r.rev, body, t)
                after_marker = True
            out.append(body)
        if open_note is not None:
            out.append(f'<office:annotation-end office:name="c{open_note[1]}"/>')
        return "".join(out)

    # ---------------------------------------------------------- blocks
    def blocks(self, bl, out, in_cell=False):
        stack = []          # open lists, deepest last: (ordered, depth, list_style)
        pending_break = False

        def close_to(depth):
            while stack and stack[-1][1] > depth:
                out.append("</text:list-item></text:list>")
                stack.pop()

        for b in bl:
            if isinstance(b, Para) and b.kind == "li":
                d = max(0, min(b.level, LEVELS - 1))
                close_to(d)
                if stack and stack[-1][1] == d and stack[-1][0] != b.ordered:
                    close_to(d - 1)
                if stack and stack[-1][1] == d:
                    out.append("</text:list-item>")
                else:
                    if not stack:
                        if b.ordered:
                            self.ordered_lists += 1
                            ls = f"LN{self.ordered_lists}"
                            self.list_names.append(ls)
                        else:
                            ls = "LB"
                        out.append(f'<text:list text:style-name="{ls}">')
                    else:
                        ls = stack[-1][2]
                        out.append(f"<text:list>")
                    stack.append((b.ordered, d, ls))
                    # a sublist sits inside the previous item, so the item stays open until it closes
                out.append(f'<text:list-item><text:p text:style-name="{self.pstyle("Standard", b.align)}">{self.runs(b.runs)}</text:p>')
                continue
            close_to(-1)
            if isinstance(b, Para):
                body = self.runs(b.runs)
                if b.kind == "h":
                    lv = max(1, min(6, b.level))
                    out.append(f'<text:h text:style-name="{self.pstyle(f"Heading_20_{lv}", b.align, pending_break, b.fmt)}" '
                               f'text:outline-level="{lv}">{body}</text:h>')
                elif b.kind == "quote":
                    out.append(f'<text:p text:style-name="{self.pstyle("Quotations", b.align, pending_break, b.fmt)}">{body}</text:p>')
                elif b.kind == "code":
                    lines = "<text:line-break/>".join(escape(_BAD.sub("", l)) or "" for l in b.text.split("\n"))
                    out.append(f'<text:p text:style-name="{self.pstyle("Preformatted_20_Text", "", pending_break)}">{lines}</text:p>')
                else:
                    out.append(f'<text:p text:style-name="{self.pstyle("Standard", b.align, pending_break, b.fmt)}">{body}</text:p>')
                pending_break = False
            elif isinstance(b, Table):
                self.table(b, out)
            elif isinstance(b, Image):
                self.image(b, out)
            elif isinstance(b, Rule):
                if b.page:
                    pending_break = True
                else:
                    out.append(f'<text:p text:style-name="Horizontal_20_Line"/>')
        close_to(-1)
        if pending_break and not in_cell:
            out.append(f'<text:p text:style-name="{self.pstyle("Standard", "", True)}"/>')

    def image(self, im, out, inline=False):
        n = len(self.media) + 1
        name = f"Pictures/img{n}.{im.ext}"
        mime = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif"}.get(im.ext, "image/png")
        self.media.append((name, im.data, mime))
        w = max(1, im.width or 300) / 96 * 2.54
        h = max(1, im.height or 200) / 96 * 2.54
        if w > 16:                       # keep inside the page
            h, w = h * 16 / w, 16
        out.append(f'<text:p text:style-name="Standard"><draw:frame draw:name="Image{n}" text:anchor-type="as-char" '
                   f'svg:width="{w:.2f}cm" svg:height="{h:.2f}cm"><draw:image xlink:href="{name}" xlink:type="simple" '
                   f'xlink:show="embed" xlink:actuate="onLoad"/><svg:desc>{escape(im.alt or "")}</svg:desc></draw:frame></text:p>')

    def _tstyle(self, xml_family, props, key):
        k = (xml_family, key)
        if k not in self.tstyles:
            name = f"Tb{len(self.tstyles) + 1}"
            self.tstyles[k] = name
            self.style_xml.append(f'<style:style style:name="{name}" style:family="{xml_family}">{props}</style:style>')
        return self.tstyles[k]

    def _cell_style(self, c, t, have_w):
        """Automatic style of a table cell: shading, lines, padding, vertical alignment (the plain look when the file gives none)."""
        if not (c.fill or c.borders is not None or c.pad or c.valign or t.borders is not None) and not (have_w and c.header):
            return "TblHead" if c.header else "TblCell"
        p = []
        default_line = {None: "0.5pt solid #808080", True: "0.5pt solid #000000", False: "none"}[t.borders if t.borders in (None, True, False) else None]
        if c.borders is None:
            p.append(f'fo:border="{default_line}"')
        else:
            for k, nm in (("t", "top"), ("l", "left"), ("b", "bottom"), ("r", "right")):
                spec = c.borders.get(k, "?")
                p.append(f'fo:border-{nm}="{"none" if not spec or spec == "?" else f"{spec[0]:g}pt solid {spec[1]}"}"')
        pad = c.pad or (2.8, 2.8, 2.8, 2.8)
        for v, nm in zip(pad, ("top", "left", "bottom", "right")):
            p.append(f'fo:padding-{nm}="{(2.8 if v is None else v):g}pt"')
        fill = c.fill or ("#eeeeee" if c.header and not have_w else "")
        if fill:
            p.append(f'fo:background-color="{fill}"')
        if c.valign:
            p.append(f'style:vertical-align="{"middle" if c.valign == "center" else c.valign}"')
        props = f'<style:table-cell-properties {" ".join(p)}/>'
        return self._tstyle("table-cell", props, props)

    def table(self, t, out):
        ncols = max((sum(c.colspan for c in r) for r in t.rows), default=1) or 1
        have_w = bool(t.widths) and len(t.widths) == ncols
        if have_w:
            tw = sum(t.widths)
            ts = self._tstyle("table", f'<style:table-properties style:width="{tw:g}pt" table:align="left" fo:margin-left="{t.left:g}pt"/>', ("w", tw, t.left))
            cols = "".join(f'<table:table-column table:style-name="{self._tstyle("table-column", f"<style:table-column-properties style:column-width=\"{w:g}pt\"/>", ("c", w))}"/>'
                           for w in t.widths)
        else:
            ts = "Tbl"
            cols = f'<table:table-column table:style-name="TblCol" table:number-columns-repeated="{ncols}"/>'
        out.append(f'<table:table table:style-name="{ts}">{cols}')
        nh = min(getattr(t, "head", 0), len(t.rows) - 1)
        if nh > 0:
            out.append("<table:table-header-rows>")
        for ri, r in enumerate(t.rows):
            h = t.heights[ri] if ri < len(t.heights) else 0
            keep = ' fo:keep-together="always"' if have_w else ""               # (a row is not split across pages, as in Word)
            rs = self._tstyle("table-row", f'<style:table-row-properties{f" style:min-row-height=\"{h:g}pt\"" if h else ""}{keep}/>', ("h", h, keep)) if (h or keep) else ""
            out.append(f"<table:table-row{f' table:style-name=\"{rs}\"' if rs else ''}>")
            used = 0
            for c in r:
                span = max(1, c.colspan)
                if c.vmerge:
                    out.append("<table:covered-table-cell/>" * span)
                    used += span
                    continue
                attrs = (f' table:number-columns-spanned="{span}"' if span > 1 else "") + (f' table:number-rows-spanned="{c.rowspan}"' if c.rowspan > 1 else "")
                out.append(f'<table:table-cell table:style-name="{self._cell_style(c, t, have_w)}" office:value-type="string"{attrs}>')
                inner = []
                self.blocks(c.blocks, inner, in_cell=True)
                out.append("".join(inner) or '<text:p text:style-name="Standard"/>')
                out.append("</table:table-cell>")
                out.extend("<table:covered-table-cell/>" for _ in range(span - 1))
                used += span
            out.extend('<table:table-cell office:value-type="string"><text:p text:style-name="Standard"/></table:table-cell>'
                       for _ in range(ncols - used))
            out.append("</table:table-row>")
            if nh > 0 and ri == nh - 1:
                out.append("</table:table-header-rows>")
        out.append("</table:table>")


def _list_styles(names):
    bullets = ""
    for k in range(1, LEVELS + 1):
        bullets += (f'<text:list-level-style-bullet text:level="{k}" text:bullet-char="{"•◦▪"[(k - 1) % 3]}">'
                    f'<style:list-level-properties text:list-level-position-and-space-mode="label-alignment">'
                    f'<style:list-level-label-alignment text:label-followed-by="listtab" text:list-tab-stop-position="{k * 0.63 + 0.0:.2f}cm" '
                    f'fo:text-indent="-0.63cm" fo:margin-left="{k * 0.63:.2f}cm"/></style:list-level-properties></text:list-level-style-bullet>')
    out = f'<text:list-style style:name="LB">{bullets}</text:list-style>'
    for n in names:
        lv = ""
        for k in range(1, LEVELS + 1):
            lv += (f'<text:list-level-style-number text:level="{k}" style:num-suffix="." style:num-format="{"1ai"[(k - 1) % 3]}">'
                   f'<style:list-level-properties text:list-level-position-and-space-mode="label-alignment">'
                   f'<style:list-level-label-alignment text:label-followed-by="listtab" text:list-tab-stop-position="{k * 0.8:.2f}cm" '
                   f'fo:text-indent="-0.8cm" fo:margin-left="{k * 0.8:.2f}cm"/></style:list-level-properties></text:list-level-style-number>')
        out += f'<text:list-style style:name="{n}">{lv}</text:list-style>'
    return out


STYLES = ('<?xml version="1.0" encoding="UTF-8"?>\n<office:document-styles ' + NS + ' office:version="1.2">'
          '<office:font-face-decls><style:font-face style:name="Liberation Serif" svg:font-family="\'Liberation Serif\'" style:font-family-generic="roman"/>'
          '<style:font-face style:name="Nyala" svg:font-family="Nyala"/></office:font-face-decls>'
          '<office:styles>'
          '<style:default-style style:family="paragraph"><style:paragraph-properties fo:orphans="2" fo:widows="2"/>'
          '<style:text-properties style:font-name="Liberation Serif" fo:font-size="12pt" fo:language="en" fo:country="US" '
          'style:font-name-complex="Nyala" style:font-size-complex="12pt"/></style:default-style>'
          '<style:style style:name="Standard" style:family="paragraph" style:class="text">'
          '<style:paragraph-properties fo:margin-top="0cm" fo:margin-bottom="0.21cm"/></style:style>'
          + "".join(f'<style:style style:name="Heading_20_{k}" style:display-name="Heading {k}" style:family="paragraph" '
                    f'style:parent-style-name="Standard" style:next-style-name="Standard" style:default-outline-level="{k}" style:class="text">'
                    f'<style:paragraph-properties fo:margin-top="{0.5 - k * 0.04:.2f}cm" fo:margin-bottom="0.2cm" fo:keep-with-next="always"/>'
                    f'<style:text-properties fo:font-size="{[22, 18, 15, 13, 12, 11][k - 1]}pt" fo:font-weight="bold" '
                    f'style:font-size-asian="{[22, 18, 15, 13, 12, 11][k - 1]}pt" style:font-size-complex="{[22, 18, 15, 13, 12, 11][k - 1]}pt" '
                    f'style:font-weight-asian="bold" style:font-weight-complex="bold"/></style:style>' for k in range(1, 7)) +
          '<style:style style:name="Quotations" style:display-name="Quotations" style:family="paragraph" style:parent-style-name="Standard">'
          '<style:paragraph-properties fo:margin-left="1cm" fo:margin-right="0.5cm"/><style:text-properties fo:font-style="italic"/></style:style>'
          '<style:style style:name="Preformatted_20_Text" style:display-name="Preformatted Text" style:family="paragraph" style:parent-style-name="Standard">'
          '<style:text-properties style:font-name="Courier New" fo:font-size="10pt"/></style:style>'
          '<style:style style:name="Horizontal_20_Line" style:display-name="Horizontal Line" style:family="paragraph" style:parent-style-name="Standard">'
          '<style:paragraph-properties fo:border-bottom="0.5pt solid #808080" fo:padding="0cm"/></style:style>'
          '</office:styles>'
          '<office:automatic-styles><style:page-layout style:name="pm1"><style:page-layout-properties fo:page-width="21cm" '
          'fo:page-height="29.7cm" fo:margin-top="2cm" fo:margin-bottom="2cm" fo:margin-left="2.2cm" fo:margin-right="2.2cm"/>'
          '</style:page-layout></office:automatic-styles>'
          '<office:master-styles><style:master-page style:name="Standard" style:page-layout-name="pm1"/></office:master-styles>'
          '</office:document-styles>')


def _hf_xml(paras, tag, reg=None):
    reg = {} if reg is None else reg
    out = ""
    for p in paras:
        body = ""
        for r in p.runs:
            if r.field == "PAGE":
                t = '<text:page-number text:select-page="current">1</text:page-number>'
            elif r.field == "NUMPAGES":
                t = '<text:page-count>1</text:page-count>'
            else:
                t = _x(r.text)
            key = (r.b, r.i, r.color, r.size, r.font)
            if any(key):
                if key not in reg:
                    props = (' fo:font-weight="bold"' if r.b else "") + (' fo:font-style="italic"' if r.i else "") \
                        + (f' fo:color="{r.color}"' if r.color else "") + (f' fo:font-size="{r.size:g}pt"' if r.size else "") \
                        + (f' style:font-name="{_x(r.font)}"' if r.font else "")
                    reg[key] = (f"HFt{len(reg) + 1}", props)
                t = f'<text:span text:style-name="{reg[key][0]}">{t}</text:span>'
            body += t
        al = {"center": "HFc", "right": "HFr"}.get(p.align, "HFl")
        out += f'<text:p text:style-name="{al}">{body}</text:p>'
    return f"<style:{tag}>{out}</style:{tag}>" if out else ""


def _page_parts(doc):
    """(automatic styles, master styles) for the page size, margins, header and footer."""
    pg = doc.page or {}
    w, h = pg.get("w", 595.3), pg.get("h", 841.9)
    mt, mb = pg.get("mt", 56.7), pg.get("mb", 56.7)
    ml, mr = pg.get("ml", 62.4), pg.get("mr", 62.4)
    hdr, ftr = pg.get("hdr", 28.0), pg.get("ftr", 28.0)
    has_h, has_f = bool(doc.header), bool(doc.footer)
    top = min(mt, hdr) if has_h else mt
    bottom = min(mb, ftr) if has_f else mb
    layout = (f'<style:page-layout style:name="pm1"><style:page-layout-properties fo:page-width="{w:g}pt" fo:page-height="{h:g}pt" '
              f'fo:margin-top="{top:g}pt" fo:margin-bottom="{bottom:g}pt" fo:margin-left="{ml:g}pt" fo:margin-right="{mr:g}pt"/>'
              + (f'<style:header-style><style:header-footer-properties fo:min-height="{max(0.0, mt - top):g}pt" fo:margin-bottom="0pt"/></style:header-style>' if has_h else "")
              + (f'<style:footer-style><style:header-footer-properties fo:min-height="{max(0.0, mb - bottom):g}pt" fo:margin-top="0pt"/></style:footer-style>' if has_f else "")
              + "</style:page-layout>")
    pstyles = "".join(f'<style:style style:name="{n}" style:family="paragraph"><style:paragraph-properties fo:text-align="{a}"/>'
                      f'<style:text-properties fo:font-size="9pt" fo:color="#444444"/></style:style>'
                      for n, a in (("HFl", "start"), ("HFc", "center"), ("HFr", "end")))
    pstyles += "".join(f'<style:style style:name="HFs{k}" style:family="text"><style:text-properties'
                       + (' fo:font-weight="bold"' if k & 1 else "") + (' fo:font-style="italic"' if k & 2 else "") + "/></style:style>"
                       for k in (1, 2, 3))
    reg = {}
    master = ('<style:master-page style:name="Standard" style:page-layout-name="pm1">'
              + _hf_xml(doc.header, "header", reg) + _hf_xml(doc.footer, "footer", reg) + "</style:master-page>")
    pstyles += "".join(f'<style:style style:name="{n}" style:family="text"><style:text-properties{props}/></style:style>' for n, props in reg.values())
    return layout + pstyles, master


def write_odt(doc, out, progress=None):
    b = _Builder()
    b.author = doc.author or ""
    body = []
    b.blocks(doc.blocks, body)
    if progress:
        progress(0.8, "Packing…")
    auto = ("".join(b.style_xml) + "".join(b.pstyle_xml) +
            '<style:style style:name="Tbl" style:family="table"><style:table-properties style:width="17.5cm" table:align="margins"/></style:style>'
            '<style:style style:name="TblCol" style:family="table-column"/>'
            '<style:style style:name="TblCell" style:family="table-cell"><style:table-cell-properties fo:padding="0.1cm" '
            'fo:border="0.5pt solid #808080"/></style:style>'
            '<style:style style:name="TblHead" style:family="table-cell"><style:table-cell-properties fo:padding="0.1cm" '
            'fo:border="0.5pt solid #808080" fo:background-color="#eeeeee"/></style:style>')
    content = ('<?xml version="1.0" encoding="UTF-8"?>\n<office:document-content ' + NS + ' office:version="1.2">'
               '<office:font-face-decls><style:font-face style:name="Nyala" svg:font-family="Nyala"/></office:font-face-decls>'
               f'<office:automatic-styles>{auto}</office:automatic-styles><office:body><office:text>'
               + ('<text:tracked-changes text:track-changes="true">' + "".join(b.changes) + "</text:tracked-changes>" if b.changes else "")
               + "".join(body) + "</office:text></office:body></office:document-content>")
    # list styles live in the styles file so every list can refer to them
    styles = STYLES.replace("</office:styles>", _list_styles(b.list_names) + "</office:styles>")
    page_auto, page_master = _page_parts(doc)
    a, z = styles.index('<style:page-layout style:name="pm1">'), styles.index("</style:page-layout>") + len("</style:page-layout>")
    styles = styles[:a] + page_auto + styles[z:]
    a, z = styles.index('<style:master-page style:name="Standard"'), styles.index("</office:master-styles>")
    styles = styles[:a] + page_master + styles[z:]
    meta = ('<?xml version="1.0" encoding="UTF-8"?>\n<office:document-meta ' + NS + ' office:version="1.2"><office:meta>'
            f'<dc:title>{escape(doc.title or "")}</dc:title><meta:initial-creator>{escape(doc.author or "")}</meta:initial-creator>'
            f'<dc:creator>{escape(doc.author or "")}</dc:creator>'
            f'{"<dc:language>" + escape(doc.lang) + "</dc:language>" if doc.lang else ""}</office:meta></office:document-meta>')
    manifest = ('<?xml version="1.0" encoding="UTF-8"?>\n<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" '
                'manifest:version="1.2"><manifest:file-entry manifest:full-path="/" manifest:version="1.2" '
                'manifest:media-type="application/vnd.oasis.opendocument.text"/>'
                '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
                '<manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>'
                '<manifest:file-entry manifest:full-path="meta.xml" manifest:media-type="text/xml"/>'
                + "".join(f'<manifest:file-entry manifest:full-path="{n}" manifest:media-type="{m}"/>' for n, _d, m in b.media) +
                "</manifest:manifest>")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/vnd.oasis.opendocument.text")     # first and stored, as the format requires
        z.writestr("META-INF/manifest.xml", manifest)
        z.writestr("content.xml", content)
        z.writestr("styles.xml", styles)
        z.writestr("meta.xml", meta)
        for n, data, _m in b.media:
            z.writestr(n, data)
    return str(out)
