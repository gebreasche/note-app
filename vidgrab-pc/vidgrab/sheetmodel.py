"""Spreadsheets read with their look: column widths, row heights, fonts, colours, fills, borders, alignment, merged cells,
number formats and the page setup.  Readers for XLSX/XLSM (openpyxl), XLS (xlrd) and ODS (own XML reading)."""
import datetime as dt
import re
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from .media import MediaError
from .numfmt import format_value

MAX_ROWS = 6000                # rows drawn per sheet (a page view of a huge table would be thousands of pages)
MAX_COLS = 120
DEFAULT_COL = 48.0             # points (8.43 characters of the standard font)
DEFAULT_ROW = 15.0


@dataclass(frozen=True)
class Style:
    font: str = ""
    size: float = 11.0
    b: bool = False
    i: bool = False
    u: bool = False
    s: bool = False
    color: str = ""
    fill: str = ""
    h: str = ""                # left | center | right | justify | "" (by type)
    v: str = "bottom"          # top | center | bottom
    wrap: bool = False
    indent: int = 0
    borders: tuple = (None, None, None, None)        # left, top, right, bottom: (width pt, colour) or None


@dataclass
class Cell:
    text: str
    style: int = 0             # index into Sheet.styles
    kind: str = "s"            # s text | n number | b bool | e error
    color: str = ""            # colour from the number format ([Red])


@dataclass
class Sheet:
    name: str
    nrows: int = 0
    ncols: int = 0
    col_w: list = field(default_factory=list)       # points
    row_h: list = field(default_factory=list)       # points, 0 = fit the text
    styles: list = field(default_factory=list)
    cells: dict = field(default_factory=dict)       # (row, col) -> Cell
    merges: list = field(default_factory=list)      # (r0, c0, r1, c1) inclusive
    grid: bool = True
    page: dict = field(default_factory=dict)        # w, h (points), ml, mr, mt, mb, landscape, scale (percent), fit_w, fit_h
    repeat: tuple = ()                              # (first row, last row) printed on every page
    truncated: bool = False
    notes: list = field(default_factory=list)


@dataclass
class Workbook:
    sheets: list = field(default_factory=list)
    title: str = ""


PAPER = {1: (612, 792), 2: (612, 792), 3: (792, 1224), 5: (612, 1008), 7: (522, 756), 8: (841.9, 1190.6), 9: (595.3, 841.9),
         10: (595.3, 841.9), 11: (419.5, 595.3), 12: (708.7, 1000.6), 13: (516.9, 728.5), 14: (612, 936), 66: (1190.6, 1683.8)}


class StyleTable:
    def __init__(self, sheet):
        self.sheet, self.idx = sheet, {}

    def get(self, st):
        k = self.idx.get(st)
        if k is None:
            k = self.idx[st] = len(self.sheet.styles)
            self.sheet.styles.append(st)
        return k


def _hex(c):
    c = (c or "").strip()
    return c.lower() if re.fullmatch(r"#[0-9a-fA-F]{6}", c) else ""


# ------------------------------------------------------------------ XLSX
THEME_DEFAULT = ["FFFFFF", "000000", "E7E6E6", "44546A", "4472C4", "ED7D31", "A5A5A5", "FFC000", "5B9BD5", "70AD47", "0563C1", "954F72"]
BORDER_W = {"hair": 0.25, "thin": 0.5, "medium": 1.0, "dashed": 0.5, "dotted": 0.5, "thick": 1.75, "double": 1.25,
            "mediumDashed": 1.0, "dashDot": 0.5, "mediumDashDot": 1.0, "dashDotDot": 0.5, "mediumDashDotDot": 1.0, "slantDashDot": 1.0}


def _tint(rgb, tint):
    r, g, b = int(rgb[0:2], 16), int(rgb[2:4], 16), int(rgb[4:6], 16)
    import colorsys
    h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
    l = l * (1 + tint) if tint < 0 else l * (1 - tint) + tint
    r, g, b = colorsys.hls_to_rgb(h, max(0, min(1, l)), s)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def _theme_colours(wb):
    xml = getattr(wb, "loaded_theme", None)
    if not xml:
        return THEME_DEFAULT
    if isinstance(xml, bytes):
        xml = xml.decode("utf-8", "replace")
    out = []
    for tag in ("lt1", "dk1", "lt2", "dk2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6", "hlink", "folHlink"):
        m = re.search(rf"<a:{tag}>(.*?)</a:{tag}>", xml, re.S)
        v = re.search(r'(?:lastClr|val)="([0-9A-Fa-f]{6})"', m.group(1)) if m else None
        out.append(v.group(1) if v else THEME_DEFAULT[len(out)])
    return out


def _colour(c, theme):
    if c is None:
        return ""
    try:
        t = c.type
        if t == "rgb" and isinstance(c.rgb, str):
            return "#" + c.rgb[-6:].lower()
        if t == "theme":
            base = theme[c.theme] if 0 <= c.theme < len(theme) else "000000"
            return _tint(base, c.tint) if c.tint else "#" + base.lower()
        if t == "indexed":
            from openpyxl.styles.colors import COLOR_INDEX
            if 0 <= c.indexed < len(COLOR_INDEX):
                return "#" + COLOR_INDEX[c.indexed][-6:].lower()
            return "#000000" if c.indexed == 64 else ""
    except Exception:  # noqa: BLE001
        pass
    return ""


def _col_pts(width):
    return max(0.0, (width * 7 + 5) * 0.75)


def read_xlsx_sheets(path):
    try:
        import openpyxl
    except ImportError:
        raise MediaError("The spreadsheet reader is missing from this install.")
    try:
        wb = openpyxl.load_workbook(str(path), data_only=True)
    except Exception as e:  # noqa: BLE001
        raise MediaError(f"This spreadsheet can't be read ({type(e).__name__}). It may be damaged.")
    book = Workbook()
    theme = _theme_colours(wb)
    mode1904 = getattr(wb, "epoch", None) == dt.datetime(1904, 1, 1)
    try:
        for ws in wb.worksheets:
            if getattr(ws, "sheet_state", "visible") != "visible":
                continue
            sh = Sheet(ws.title)
            tab = StyleTable(sh)
            sh.grid = bool(getattr(ws.sheet_view, "showGridLines", True) is not False)
            maxr, maxc = min(ws.max_row or 0, MAX_ROWS), min(ws.max_column or 0, MAX_COLS)
            sh.truncated = (ws.max_row or 0) > MAX_ROWS
            if not maxr or not maxc:
                continue
            fmt = ws.sheet_format
            dcol = _col_pts(fmt.defaultColWidth) if fmt.defaultColWidth else (_col_pts((fmt.baseColWidth or 8) + 0.43) if fmt.baseColWidth else DEFAULT_COL)
            drow = fmt.defaultRowHeight or DEFAULT_ROW
            sh.col_w = [dcol] * maxc
            for key, cd in ws.column_dimensions.items():
                lo, hi = (cd.min or 0), (cd.max or 0)
                if not lo:
                    continue
                for c in range(lo, min(hi, maxc) + 1):
                    sh.col_w[c - 1] = 0.0 if cd.hidden else (_col_pts(cd.width) if cd.width else dcol)
            sh.row_h = [drow] * maxr
            custom = [False] * maxr
            for r, rd in ws.row_dimensions.items():
                if 1 <= r <= maxr:
                    if rd.hidden:
                        sh.row_h[r - 1] = 0.0001
                    elif rd.height:
                        sh.row_h[r - 1] = rd.height
                        custom[r - 1] = True
            sh.row_h = [(-h if not custom[k] and h > 0.001 else h) for k, h in enumerate(sh.row_h)]      # negative: grows with wrapped text
            sh.nrows, sh.ncols = maxr, maxc
            cache = {}
            for row in ws.iter_rows(min_row=1, max_row=maxr, max_col=maxc):
                for c in row:
                    v = c.value
                    sid = c.style_id
                    st = cache.get(sid)
                    if st is None:
                        f, fl, al, bd = c.font, c.fill, c.alignment, c.border
                        sides = []
                        for side in (bd.left, bd.top, bd.right, bd.bottom):
                            if side is not None and side.style:
                                sides.append((BORDER_W.get(side.style, 0.5), _colour(side.color, theme) or "#000000"))
                            else:
                                sides.append(None)
                        fill = ""
                        if fl is not None and fl.fill_type == "solid":
                            fill = _colour(fl.fgColor, theme)
                        h = {"left": "left", "center": "center", "right": "right", "justify": "justify", "centerContinuous": "center",
                             "fill": "left", "distributed": "center"}.get(al.horizontal or "", "")
                        st = cache[sid] = (Style(f.name or "", float(f.sz or 11), bool(f.b), bool(f.i), bool(f.u and f.u != "none"), bool(f.strike),
                                                 _colour(f.color, theme), fill, h, {"top": "top", "center": "center", "justify": "top"}.get(al.vertical or "", "bottom"),
                                                 bool(al.wrap_text), int(al.indent or 0), tuple(sides)), c.number_format)
                    style, nf = st
                    if v is None and not any(style.borders) and not style.fill:
                        continue
                    kind, colr = "s", ""
                    if v is None:
                        text = ""
                    elif isinstance(v, bool):
                        text, kind = ("TRUE" if v else "FALSE"), "b"
                    elif isinstance(v, (int, float, dt.date, dt.datetime, dt.time, dt.timedelta)):
                        text, colr = format_value(v, nf, mode1904)
                        kind = "n"
                    else:
                        s = str(v)
                        kind = "e" if s.startswith("#") and s.rstrip("!?").upper() in ("#DIV/0", "#N/A", "#NAME", "#NULL", "#NUM", "#REF", "#VALUE") else "s"
                        text, colr = format_value(s, nf) if "@" in (nf or "") else (s, "")
                    sh.cells[(c.row - 1, c.column - 1)] = Cell(text, tab.get(style), kind, colr)
            for mr in ws.merged_cells.ranges:
                if mr.min_row <= maxr and mr.min_col <= maxc:
                    sh.merges.append((mr.min_row - 1, mr.min_col - 1, min(mr.max_row, maxr) - 1, min(mr.max_col, maxc) - 1))
            ps, pm = ws.page_setup, ws.page_margins
            w, h = PAPER.get(ps.paperSize or 9, PAPER[9])
            fit = bool(getattr(ws.sheet_properties.pageSetUpPr, "fitToPage", False)) if ws.sheet_properties.pageSetUpPr else False
            sh.page = {"w": w, "h": h, "landscape": ps.orientation == "landscape", "scale": ps.scale or 100,
                       "ml": (pm.left if pm.left is not None else 0.7) * 72, "mr": (pm.right if pm.right is not None else 0.7) * 72,
                       "mt": (pm.top if pm.top is not None else 0.75) * 72, "mb": (pm.bottom if pm.bottom is not None else 0.75) * 72,
                       "fit_w": (ps.fitToWidth if ps.fitToWidth is not None else 1) if fit else 0,
                       "fit_h": (ps.fitToHeight if ps.fitToHeight is not None else 1) if fit else 0,
                       "explicit": ps.paperSize is not None or ps.orientation is not None}
            try:
                tr = ws.print_title_rows
                if tr:
                    a, b = re.findall(r"\d+", tr)[:2] if re.findall(r"\d+", tr) else (None, None)
                    if a:
                        sh.repeat = (int(a) - 1, int(b or a) - 1)
            except Exception:  # noqa: BLE001
                pass
            if sh.cells:
                book.sheets.append(sh)
    finally:
        wb.close()
    if not book.sheets:
        raise MediaError("This spreadsheet has no data in it.")
    return book


# ------------------------------------------------------------------ XLS
def read_xls_sheets(path):
    try:
        import xlrd
    except ImportError:
        raise MediaError("The reader for old spreadsheets is missing from this install.")
    try:
        wb = xlrd.open_workbook(str(path), formatting_info=True)
    except NotImplementedError:
        raise ValueError("this xls version has no formatting")
    except Exception as e:  # noqa: BLE001
        if "encrypt" in str(e).lower():
            raise MediaError("This spreadsheet is password-protected.")
        raise MediaError("This spreadsheet can't be read. It may be damaged or not really an Excel file.")
    book = Workbook()
    cmap = wb.colour_map

    def rgb(idx):
        c = cmap.get(idx)
        return "#%02x%02x%02x" % c if c else ""
    LINE = {0: None, 1: 0.5, 2: 1.0, 3: 0.5, 4: 0.5, 5: 1.75, 6: 1.25, 7: 0.25, 8: 1.0}
    for sh_x in wb.sheets():
        if sh_x.visibility != 0:
            continue
        nrows, ncols = min(sh_x.nrows, MAX_ROWS), min(sh_x.ncols, MAX_COLS)
        if not nrows or not ncols:
            continue
        sh = Sheet(sh_x.name)
        tab = StyleTable(sh)
        sh.truncated = sh_x.nrows > MAX_ROWS
        sh.nrows, sh.ncols = nrows, ncols
        dcol = (sh_x.defcolwidth or 8.43) * 7 * 0.75 + 3.75 if sh_x.defcolwidth else DEFAULT_COL
        sh.col_w = [dcol] * ncols
        for c, ci in sh_x.colinfo_map.items():
            if c < ncols:
                sh.col_w[c] = 0.0 if ci.hidden else ci.width / 256 * 7 * 0.75 + 3.75 * (ci.width > 0)
        drow = (sh_x.default_row_height or 300) / 20
        sh.row_h = [-drow] * nrows
        for r, ri in sh_x.rowinfo_map.items():
            if r < nrows:
                if ri.hidden:
                    sh.row_h[r] = 0.0001
                elif ri.height_mismatch or ri.has_default_height == 0:
                    sh.row_h[r] = ri.height / 20
        sh.grid = bool(getattr(sh_x, "show_grid_lines", 1))
        cache = {}
        for r in range(nrows):
            for c in range(ncols):
                ty = sh_x.cell_type(r, c)
                xi = sh_x.cell_xf_index(r, c)
                st = cache.get(xi)
                if st is None:
                    xf = wb.xf_list[xi]
                    fnt = wb.font_list[xf.font_index]
                    bd, bg, al = xf.border, xf.background, xf.alignment
                    sides = tuple((LINE.get(ls, 0.5), rgb(col) or "#000000") if LINE.get(ls) else None
                                  for ls, col in ((bd.left_line_style, bd.left_colour_index), (bd.top_line_style, bd.top_colour_index),
                                                  (bd.right_line_style, bd.right_colour_index), (bd.bottom_line_style, bd.bottom_colour_index)))
                    fill = rgb(bg.pattern_colour_index) if bg.fill_pattern == 1 else ""
                    try:
                        nf = wb.format_map[xf.format_key].format_str
                    except Exception:  # noqa: BLE001
                        nf = "General"
                    h = {1: "left", 2: "center", 3: "right", 5: "justify", 6: "center"}.get(al.hor_align, "")
                    v = {0: "top", 1: "center"}.get(al.vert_align, "bottom")
                    style = Style(fnt.name or "", fnt.height / 20 if fnt.height else 10.0, bool(fnt.bold or fnt.weight >= 600), bool(fnt.italic),
                                  bool(fnt.underline_type), bool(fnt.struck_out), rgb(fnt.colour_index) if fnt.colour_index != 32767 else "",
                                  fill, h, v, bool(al.text_wrapped), int(al.indent_level or 0), sides)
                    st = cache[xi] = (style, nf)
                style, nf = st
                if ty in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                    if any(style.borders) or style.fill:
                        sh.cells[(r, c)] = Cell("", tab.get(style))
                    continue
                v = sh_x.cell_value(r, c)
                kind, colr = "s", ""
                if ty == xlrd.XL_CELL_DATE or (ty == xlrd.XL_CELL_NUMBER):
                    try:
                        if ty == xlrd.XL_CELL_DATE:
                            v = xlrd.xldate.xldate_as_datetime(v, wb.datemode)
                        text, colr = format_value(v, nf, wb.datemode == 1)
                    except Exception:  # noqa: BLE001
                        text = str(v)
                    kind = "n"
                elif ty == xlrd.XL_CELL_BOOLEAN:
                    text, kind = ("TRUE" if v else "FALSE"), "b"
                elif ty == xlrd.XL_CELL_ERROR:
                    text, kind = xlrd.error_text_from_code.get(v, "#ERR"), "e"
                else:
                    text = str(v)
                sh.cells[(r, c)] = Cell(text, tab.get(style), kind, colr)
        for r0, r1, c0, c1 in sh_x.merged_cells:
            if r0 < nrows and c0 < ncols:
                sh.merges.append((r0, c0, min(r1, nrows) - 1, min(c1, ncols) - 1))
        sh.page = {"w": 595.3, "h": 841.9, "landscape": False, "scale": 100, "ml": 50.4, "mr": 50.4, "mt": 54, "mb": 54, "fit_w": 0, "fit_h": 0,
                   "explicit": False}
        book.sheets.append(sh)
    if not book.sheets:
        raise MediaError("This spreadsheet has no data in it.")
    return book


# ------------------------------------------------------------------ ODS
NS = {"office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0", "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
      "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0", "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
      "fo": "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0"}


def q(name):
    p, n = name.split(":")
    return "{" + NS[p] + "}" + n


def _len(v):
    m = re.fullmatch(r"\s*(-?[\d.]+)\s*(cm|mm|in|pt|px)?\s*", v or "")
    if not m:
        return None
    x = float(m.group(1))
    return x * {"cm": 28.3465, "mm": 2.83465, "in": 72, "pt": 1, "px": 0.75, None: 1}[m.group(2)]


def _border(v):
    if not v or v == "none":
        return None
    parts = v.split()
    w = _len(parts[0]) if parts and _len(parts[0]) is not None else 0.5
    col = next((p for p in parts if p.startswith("#")), "#000000")
    return (max(0.25, w), col.lower())


def read_ods_sheets(path):
    try:
        z = zipfile.ZipFile(str(path))
        content = ET.fromstring(z.read("content.xml"))
        styles = ET.fromstring(z.read("styles.xml")) if "styles.xml" in z.namelist() else None
    except Exception:  # noqa: BLE001
        raise MediaError("This spreadsheet can't be read. It may be damaged.")
    # styles by name: cell (text/background/border/alignment), column width, row height
    cell_st, col_st, row_st, pl = {}, {}, {}, {}
    sources = [content] + ([styles] if styles is not None else [])
    for root in sources:
        for st in root.iter(q("style:style")):
            name, fam = st.get(q("style:name")), st.get(q("style:family"))
            d = {"parent": st.get(q("style:parent-style-name"))}
            for ch in st:
                a = ch.attrib
                if ch.tag == q("style:table-column-properties"):
                    d["w"] = _len(a.get(q("style:column-width")))
                elif ch.tag == q("style:table-row-properties"):
                    d["h"] = _len(a.get(q("style:row-height")))
                    d["opt"] = a.get(q("style:use-optimal-row-height")) == "true"
                elif ch.tag == q("style:table-cell-properties"):
                    d["fill"] = _hex(a.get(q("fo:background-color")))
                    for k, side in (("l", "left"), ("t", "top"), ("r", "right"), ("b", "bottom")):
                        v = a.get(q(f"fo:border-{side}")) or a.get(q("fo:border"))
                        if v is not None:
                            d["b" + k] = _border(v)
                    d["v"] = {"top": "top", "middle": "center", "bottom": "bottom"}.get(a.get(q("style:vertical-align")), None)
                    d["wrap"] = a.get(q("fo:wrap-option")) == "wrap"
                elif ch.tag == q("style:text-properties"):
                    d["font"] = a.get(q("style:font-name")) or a.get(q("fo:font-family"), "").strip("'")
                    sz = _len(a.get(q("fo:font-size")))
                    d["size"] = sz
                    d["b"] = a.get(q("fo:font-weight")) in ("bold", "700")
                    d["i"] = a.get(q("fo:font-style")) == "italic"
                    d["u"] = a.get(q("style:text-underline-style")) not in (None, "none")
                    d["s"] = a.get(q("style:text-line-through-style")) not in (None, "none")
                    d["color"] = _hex(a.get(q("fo:color")))
                elif ch.tag == q("style:paragraph-properties"):
                    d["h"] = {"start": "left", "left": "left", "center": "center", "end": "right", "right": "right",
                              "justify": "justify"}.get(a.get(q("fo:text-align")), None)
            (cell_st if fam == "table-cell" else col_st if fam == "table-column" else row_st if fam == "table-row" else {})[name] = d
        for pls in root.iter(q("style:page-layout")):
            for ch in pls:
                if ch.tag == q("style:page-layout-properties"):
                    a = ch.attrib
                    pl[pls.get(q("style:name"))] = {
                        "w": _len(a.get(q("fo:page-width"))), "h": _len(a.get(q("fo:page-height"))),
                        "ml": _len(a.get(q("fo:margin-left"))), "mr": _len(a.get(q("fo:margin-right"))),
                        "mt": _len(a.get(q("fo:margin-top"))), "mb": _len(a.get(q("fo:margin-bottom"))),
                        "landscape": a.get(q("style:print-orientation")) == "landscape"}

    def resolve(name):
        out, chain, seen = {}, [], 0
        while name and name in cell_st and seen < 12:
            chain.append(cell_st[name])
            name = cell_st[name].get("parent")
            seen += 1
        for d in reversed(chain):
            for k, v in d.items():
                if k != "parent" and v is not None and v != "" and not (k in ("b", "i", "u", "s", "wrap") and v is False and k in out):
                    out[k] = v
                elif k in ("b", "i", "u", "s", "wrap") and v is False:
                    out.setdefault(k, False)
        return out
    # the first page layout
    page0 = {}
    for mp in (styles.iter(q("style:master-page")) if styles is not None else []):
        page0 = pl.get(mp.get(q("style:page-layout-name")), {})
        break
    book = Workbook()
    sheets = content.find(q("office:body")).find(q("office:spreadsheet"))
    for tb in sheets.findall(q("table:table")):
        sh = Sheet(tb.get(q("table:name")) or "Sheet")
        tab = StyleTable(sh)
        cols = []                                   # widths per column (expanded)
        for col in tb.iter(q("table:table-column")):
            n = min(int(col.get(q("table:number-columns-repeated"), "1")), MAX_COLS)
            w = (col_st.get(col.get(q("table:style-name")), {}) or {}).get("w") or DEFAULT_COL
            if col.get(q("table:visibility")) in ("collapse", "filter"):
                w = 0.0
            cols.extend([w] * n)
        rows_out = []
        spans = {}                                  # (r, c) covered by a merge started elsewhere
        merges = []
        max_c = 0
        for row in tb.iter(q("table:table-row")):
            rep = int(row.get(q("table:number-rows-repeated"), "1"))
            rs = row_st.get(row.get(q("table:style-name")), {}) or {}
            h = rs.get("h") or DEFAULT_ROW
            auto = rs.get("opt", True) if "h" in rs else True
            if row.get(q("table:visibility")) in ("collapse", "filter"):
                h, auto = 0.0001, False
            cells_here = []
            c = 0
            for ce in row:
                if ce.tag not in (q("table:table-cell"), q("table:covered-table-cell")):
                    continue
                crep = int(ce.get(q("table:number-columns-repeated"), "1"))
                text = "\n".join("".join(p.itertext()) for p in ce.findall(q("text:p")))
                vt = ce.get(q("office:value-type"))
                kind = {"float": "n", "percentage": "n", "currency": "n", "date": "n", "time": "n", "boolean": "b"}.get(vt, "s")
                sty = resolve(ce.get(q("table:style-name")) or "Default")
                if ce.tag == q("table:covered-table-cell"):
                    cells_here.append((c, min(crep, MAX_COLS), None))
                    c += crep
                    continue
                cs, rsn = int(ce.get(q("table:number-columns-spanned"), "1")), int(ce.get(q("table:number-rows-spanned"), "1"))
                if text or sty.get("fill") or any(sty.get("b" + k) for k in "ltrb"):
                    st = Style(sty.get("font", ""), sty.get("size") or 10.0, bool(sty.get("b")), bool(sty.get("i")), bool(sty.get("u")),
                               bool(sty.get("s")), sty.get("color", ""), sty.get("fill", ""), sty.get("h", ""), sty.get("v") or "bottom",
                               bool(sty.get("wrap")), 0,
                               tuple(sty.get("b" + k) for k in "ltrb"))
                    cells_here.append((c, min(crep, MAX_COLS), (Cell(text, tab.get(st), kind), cs, rsn)))
                else:
                    cells_here.append((c, min(crep, MAX_COLS), None))
                c += crep
            if not cells_here or not any(x[2] for x in cells_here):
                rows_out.append((rep if rep < 50 else 1, h, auto, []))
                continue
            rows_out.append((min(rep, 200), h, auto, cells_here))
            max_c = max(max_c, max((x[0] + x[1] for x in cells_here if x[2]), default=0))
        # lay the rows out
        r = 0
        for rep, h, auto, cells_here in rows_out:
            for _k in range(rep):
                if r >= MAX_ROWS:
                    sh.truncated = True
                    break
                sh.row_h.append(-h if auto and h > 0.001 else h)
                for c0, n, item in cells_here:
                    if item is None:
                        continue
                    cell, cs, rsn = item
                    for k in range(n):
                        if c0 + k < MAX_COLS:
                            sh.cells[(r, c0 + k)] = cell
                            if (cs > 1 or rsn > 1) and k == 0:
                                merges.append((r, c0, r + rsn - 1, c0 + cs - 1))
                r += 1
        while sh.row_h and r > 0 and not any(k[0] == r - 1 for k in sh.cells):
            r -= 1
            sh.row_h.pop()
        sh.nrows, sh.ncols = r, min(max_c, MAX_COLS)
        sh.col_w = (cols + [DEFAULT_COL] * sh.ncols)[:sh.ncols]
        sh.merges = [(a, b, min(c2, sh.nrows - 1), min(d, sh.ncols - 1)) for a, b, c2, d in merges if a < sh.nrows and b < sh.ncols]
        w, h = page0.get("w") or 595.3, page0.get("h") or 841.9
        sh.page = {"w": w, "h": h, "landscape": bool(page0.get("landscape")), "scale": 100,
                   "ml": page0.get("ml") or 56.7, "mr": page0.get("mr") or 56.7, "mt": page0.get("mt") or 56.7, "mb": page0.get("mb") or 56.7,
                   "fit_w": 0, "fit_h": 0, "explicit": bool(page0)}
        if sh.nrows and sh.ncols:
            book.sheets.append(sh)
    if not book.sheets:
        raise MediaError("This spreadsheet has no data in it.")
    return book
