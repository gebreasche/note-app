"""Draws a spreadsheet (sheetmodel.Workbook) as pages that look like the printed sheets: the file's own column widths, row
heights, fonts, colours, fills, borders, alignment, merged cells, number formats and page setup.  Wide sheets that do not
fit are shrunk a little or continue on further pages across; each sheet starts on a new page and fills the contents list."""
import html as _html
import io
import math

from .fonts import FontBook
from .sheetmodel import Style

GRID = "#d0d0d0"
PAD = 2.0                      # horizontal padding inside a cell, points
DEFAULT_STYLE = Style()


def _text_width(pymupdf, text, size, bold):
    w = 0.0
    ascii_part = "".join(c for c in text if ord(c) < 0x300)
    if ascii_part:
        w += pymupdf.get_text_length(ascii_part, fontname="hebo" if bold else "helv", fontsize=size)
    w += sum(size * (1.0 if ord(c) >= 0x1100 else 0.55) for c in text if ord(c) >= 0x300)
    return w


def _lines_needed(pymupdf, text, width, size, bold):
    width = max(8.0, width - 2 * PAD)
    n = 0
    for para in text.split("\n"):
        w = _text_width(pymupdf, para, size, bold)
        n += max(1, math.ceil(w / width * 1.04))
    return n


def _page_geometry(sh, total_w):
    pg = sh.page
    w, h = pg["w"], pg["h"]
    land = pg["landscape"]
    mw = w - pg["ml"] - pg["mr"]
    if not pg.get("explicit") and total_w > mw * 1.02 and w < h:
        land = True                                            # no setup in the file: turn a wide sheet sideways
    if land and w < h:
        w, h = h, w
        ml, mr, mt, mb = pg["mt"], pg["mb"], pg["ml"], pg["mr"]
        ml, mr, mt, mb = pg["ml"], pg["mr"], pg["mt"], pg["mb"]
    else:
        ml, mr, mt, mb = pg["ml"], pg["mr"], pg["mt"], pg["mb"]
    if w - ml - mr < 100 or h - mt - mb < 100:
        ml = mr = mt = mb = 36.0
    return w, h, ml, mr, mt, mb


def _scale(sh, total_w, avail_w):
    pg = sh.page
    if pg.get("fit_w"):
        return max(0.2, min(1.0, avail_w / total_w)) if total_w else 1.0
    if pg.get("scale", 100) != 100:
        return max(0.1, min(4.0, pg["scale"] / 100))
    if total_w > avail_w and total_w * 0.6 <= avail_w * 1.0 and not pg.get("explicit_scale"):
        return avail_w / total_w                              # a little too wide: shrink to fit the page's width
    return 1.0


def render_workbook(book, out, progress=None):
    import pymupdf
    fb = FontBook()
    css_parts = []
    final = pymupdf.open()
    toc = []
    css_base = "body{font-family:sans-serif;} table{border-collapse:collapse;table-layout:fixed;} td{padding:0;overflow:hidden;}"
    pages_info = []                                            # (first page, last page, sheet name)
    for si, sh in enumerate(book.sheets):
        if progress:
            progress(si / len(book.sheets))
        cw = [max(0.0, w) for w in sh.col_w]
        total_w = sum(cw) or 1.0
        pw0, ph0, ml, mr, mt, mb = _page_geometry(sh, total_w)
        avail_w, avail_h = pw0 - ml - mr, ph0 - mt - mb - 14           # (a strip at the foot for the sheet name)
        sc = _scale(sh, total_w, avail_w)
        merge_at, covered = {}, set()
        for (r0, c0, r1, c1) in sh.merges:
            merge_at[(r0, c0)] = (r1, c1)
            for r in range(r0, r1 + 1):
                for c in range(c0, c1 + 1):
                    if (r, c) != (r0, c0):
                        covered.add((r, c))
        # row heights: fixed ones as given; "fit" rows grow with wrapped text and big fonts
        rh = []
        for r in range(sh.nrows):
            h = sh.row_h[r] if r < len(sh.row_h) else -15.0
            if h < 0:
                need = -h
                for c in range(sh.ncols):
                    cell = sh.cells.get((r, c))
                    if not cell or (r, c) in covered:
                        continue
                    st = sh.styles[cell.style]
                    need = max(need, st.size * 1.25 + 2)
                    if st.wrap and cell.text:
                        r1, c1 = merge_at.get((r, c), (r, c))
                        width = sum(cw[c:c1 + 1]) - st.indent * 9
                        need = max(need, _lines_needed(pymupdf, cell.text, width, st.size, st.b) * st.size * 1.2 + 3)
                h = need
            rh.append(max(0.0, h))
        # spill: unwrapped text runs over empty cells on its right (as in Excel). Text that is blocked by a neighbour would be cut
        # off (or turn to ###): so the file stays readable that column is widened to show it, up to a limit.
        real_cols = sh.ncols
        cw = cw + [cw[-1] if cw else 48.0] * 8                  # room for text that runs past the last used column
        sh.ncols = real_cols + 8
        for attempt in (0, 1):
            spill, want = {}, {}
            for (r, c), cell in sh.cells.items():
                if not cell.text or cell.kind not in ("s", "n") or (r, c) in covered or (r, c) in merge_at or c >= real_cols or cw[c] < 0.01:
                    continue
                st = sh.styles[cell.style]
                if st.wrap:
                    continue
                need = _text_width(pymupdf, cell.text.split("\n")[0], st.size, st.b) + 2 * PAD + st.indent * 9 + 1
                if cw[c] >= need:
                    continue
                if st.h in ("right", "center") or cell.kind == "n":
                    want[c] = max(want.get(c, 0), need)
                    continue
                have, k = cw[c], c
                while have < need and k + 1 < sh.ncols and (r, k + 1) not in sh.cells and (r, k + 1) not in covered:
                    k += 1
                    have += cw[k]
                if have >= need:
                    spill[(r, c)] = k
                else:
                    want[c] = max(want.get(c, 0), need)
            if attempt == 0 and want:
                for c, w in want.items():
                    cw[c] = min(max(cw[c], w), max(cw[c], 260.0))
                continue
            break
        used = max([real_cols] + [k + 1 for k in spill.values()])
        cw, sh.ncols = cw[:used], used
        # pages: columns then rows
        def groups(sizes, limit, first_extra=0.0):
            out, cur, tot = [], [], 0.0
            for k, s in enumerate(sizes):
                if s < 0.01:
                    continue                                    # a hidden column or row
                s2 = s * sc
                if cur and tot + s2 > limit + 0.5:
                    out.append(cur)
                    cur, tot = [], first_extra
                cur.append(k)
                tot += s2
            if cur:
                out.append(cur)
            return out
        col_groups = groups(cw, avail_w)
        rep = list(range(sh.repeat[0], sh.repeat[1] + 1)) if sh.repeat else []
        rep_h = sum(rh[r] for r in rep) * sc
        row_groups = groups(rh, avail_h * 0.985, rep_h)
        first_page = final.page_count
        for cg in col_groups:
            for ri, rg in enumerate(row_groups):
                rows = (rep if ri and rep else []) + [r for r in rg if r not in rep or not ri]
                html = _table_html(pymupdf, fb, sh, rows, cg, cw, rh, sc, merge_at, covered, spill)
                if not html:
                    continue
                css = css_base + "\n" + fb.stylesheet()
                buf = io.BytesIO()
                wr = pymupdf.DocumentWriter(buf)
                media = pymupdf.Rect(0, 0, pw0, ph0)
                where = pymupdf.Rect(ml, mt, pw0 - mr, ph0 - mb - 14)
                from . import geez
                _a = fb.archive({})
                html, css = geez.prep(html, css, _a)
                story = pymupdf.Story(html=html, user_css=css, archive=_a)
                more = 1
                guard = 0
                while more and guard < 20:
                    dev = wr.begin_page(media)
                    more, _f = story.place(where)
                    story.draw(dev)
                    wr.end_page()
                    guard += 1
                wr.close()
                part = pymupdf.open("pdf", buf.getvalue())
                final.insert_pdf(part)
                part.close()
                del story
        last_page = final.page_count - 1
        if last_page >= first_page:
            toc.append([1, sh.name, first_page + 1])
            pages_info.append((first_page, last_page, sh))
    # a small line at the foot of each page: which sheet this is
    for first, last, sh in pages_info:
        for pn in range(first, last + 1):
            pg = final[pn]
            label = _html.escape(sh.name) + (f" · page {pn - first + 1} of {last - first + 1}" if last > first else "")
            r = pymupdf.Rect(pg.rect.x0 + 36, pg.rect.y1 - 26, pg.rect.x1 - 36, pg.rect.y1 - 8)
            try:
                pg.insert_htmlbox(r, f'<p style="font-size:8pt;color:#8a8a8a;text-align:right;font-family:sans-serif;margin:0">{label}</p>',
                                  css=fb.stylesheet(), archive=fb.archive({}))
            except Exception:  # noqa: BLE001
                pass
    if toc:
        final.set_toc(toc)
    final.set_metadata({"title": book.title or "", "producer": "VidGrab"})
    final.subset_fonts()
    final.save(str(out), garbage=3, deflate=True)
    final.close()


def _css_for(fb, st, w, h, sc, extra=""):
    parts = [f"width:{max(1.0, w - 2 * PAD):.2f}pt", f"height:{max(1.0, h - 0.6):.2f}pt", f"padding:0 {PAD:.1f}pt"]
    parts.append(f"font-size:{max(1.0, st.size * sc):.2f}pt")
    if st.font:
        parts.append("font-family:" + fb.family_css(st.font))
    if st.b:
        parts.append("font-weight:bold")
    if st.i:
        parts.append("font-style:italic")
    deco = ("underline " if st.u else "") + ("line-through" if st.s else "")
    if deco.strip():
        parts.append("text-decoration:" + deco.strip())
    if st.color:
        parts.append("color:" + st.color)
    if st.fill:
        parts.append("background-color:" + st.fill)
    parts.append("vertical-align:" + ("middle" if st.v == "center" else st.v))
    return ";".join(parts) + extra


def _edge(a, b, grid):
    """The border shared by two neighbouring cells: the stronger explicit one, else the faint gridline (or nothing)."""
    pick = None
    for x in (a, b):
        if x and (pick is None or x[0] > pick[0]):
            pick = x
    if pick:
        return pick
    return (0.5, GRID) if grid else None


def _local_merges(sh, rows, cols):
    """Merged areas clipped to this page: {first visible (row, col): (row span, col span, source (row, col))} and the covered cells."""
    rset, cset = set(rows), set(cols)
    masters, covered = {}, set()
    for (r0, c0, r1, c1) in sh.merges:
        rr = [r for r in rows if r0 <= r <= r1]
        cc = [c for c in cols if c0 <= c <= c1]
        if not rr or not cc:
            continue
        masters[(rr[0], cc[0])] = (len(rr), len(cc), (r0, c0))
        for r in rr:
            for c in cc:
                if (r, c) != (rr[0], cc[0]):
                    covered.add((r, c))
    return masters, covered


def _table_html(pymupdf, fb, sh, rows, cols, cw, rh, sc, merge_at, covered_all, spill):
    masters, covered = _local_merges(sh, rows, cols)
    c_last = cols[-1]
    widths = [cw[c] * sc for c in cols]
    if not sum(widths):
        return ""
    out = [f'<table style="width:{sum(widths):.2f}pt">',
           "<colgroup>" + "".join(f'<col style="width:{w:.2f}pt"/>' for w in widths) + "</colgroup>"]
    spilled = set()
    for (r, c), k in spill.items():
        for j in range(c + 1, k + 1):
            spilled.add((r, j))

    def side_style(rr, cc, k):
        x = sh.cells.get((rr, cc))
        return sh.styles[x.style].borders[k] if x else None
    for r in rows:
        h = rh[r] * sc
        if h < 0.01:
            continue
        out.append("<tr>")
        for c in cols:
            if (r, c) in covered or (r, c) in spilled:
                continue
            src = (r, c)
            span_c, span_r, width, height = 1, 1, cw[c] * sc, h
            if (r, c) in masters:
                span_r, span_c, src = masters[(r, c)]
                cc = [x for x in cols if c <= x < c + 10 ** 6][:span_c]
                rr = [x for x in rows if r <= x][:span_r]
                width = sum(cw[x] for x in cc) * sc
                height = sum(rh[x] for x in rr) * sc
            elif (r, c) in spill:
                cc = [x for x in cols if c <= x <= min(spill[(r, c)], c_last)]
                span_c = len(cc)
                width = sum(cw[x] for x in cc) * sc
            cell = sh.cells.get(src)
            st = sh.styles[cell.style] if cell else DEFAULT_STYLE
            last_c = c + span_c - 1
            if span_c > 1:
                last_c = [x for x in cols if x >= c][span_c - 1]
            r_end = [x for x in rows if x >= r][span_r - 1]
            left = _edge(side_style(r, c - 1, 2) if c > 0 else None, side_style(r, c, 0), sh.grid)
            right = _edge(side_style(r, last_c, 2), side_style(r, last_c + 1, 0) if last_c + 1 < sh.ncols else None, sh.grid)
            top = _edge(side_style(r - 1, c, 3) if r > 0 else None, side_style(r, c, 1), sh.grid)
            bottom = _edge(side_style(r_end, c, 3), side_style(r_end + 1, c, 1) if r_end + 1 < sh.nrows else None, sh.grid)
            b = ""
            for name, e in (("left", left), ("top", top), ("right", right), ("bottom", bottom)):
                b += f";border-{name}:{max(0.25, e[0] * sc):.2f}pt solid {e[1]}" if e else f";border-{name}:0pt none"
            text = cell.text if cell else ""
            align = st.h or {"n": "right", "b": "center", "e": "center"}.get(cell.kind if cell else "s", "left")
            extra = b + f";text-align:{align}"
            if st.indent and align == "left":
                extra += f";padding-left:{PAD + st.indent * 9 * sc:.1f}pt"
            if cell and cell.color:
                extra += ";color:" + cell.color
            css = _css_for(fb, st, width, height, sc, extra)
            if not st.wrap:
                css += ";white-space:nowrap"
            body = _html.escape(_fit(pymupdf, text, width, st, sc, align)).replace("\n", "<br/>") if text else "&#160;"
            attrs = (f' colspan="{span_c}"' if span_c > 1 else "") + (f' rowspan="{span_r}"' if span_r > 1 else "")
            out.append(f'<td{attrs} style="{css}">{body}</td>')
        out.append("</tr>")
    out.append("</table>")
    return "".join(out)


def _fit(pymupdf, text, width, st, sc, align):
    """Unwrapped text that is wider than its (possibly spilled-over) cell is cut at the edge, as Excel does."""
    if st.wrap or not text:
        return text
    first = text.split("\n")[0]
    room = width - 2 * PAD
    if _text_width(pymupdf, first, st.size * sc, st.b) <= room + 0.5:
        return first if "\n" in text else text
    if align == "right" and text.replace(".", "").replace(",", "").replace("-", "").replace("%", "").strip().isdigit():
        return "#" * max(1, int(room // (st.size * sc * 0.55)))        # a number that does not fit shows ### in Excel
    out = ""
    for ch in first:
        if _text_width(pymupdf, out + ch, st.size * sc, st.b) > room:
            break
        out += ch
    return out
