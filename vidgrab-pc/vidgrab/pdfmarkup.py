"""PDF markup engine: turns a list of marks into real PDF annotations, and fills in form fields.

A mark is a plain dict whose coordinates are in the page's own point units, as the page is *shown* (already rotated):
    {"t": "highlight"|"underline"|"strike"|"squiggly", "page": 0, "rects": [[x0, y0, x1, y1], ...], "color": "#FFEB3B", "note": ""}
    {"t": "rect"|"ellipse", "page": 0, "rect": [...], "color": "#E53935", "fill": "", "width": 2}
    {"t": "line"|"arrow", "page": 0, "p1": [x, y], "p2": [x, y], "color": ..., "width": 2}
    {"t": "ink", "page": 0, "strokes": [[[x, y], ...], ...], "color": ..., "width": 2}
    {"t": "text", "page": 0, "rect": [...], "text": "…", "color": ..., "size": 12, "fill": ""}
    {"t": "stamp", "page": 0, "rect": [...], "text": "APPROVED", "color": ...}
    {"t": "note", "page": 0, "pos": [x, y], "text": "…"}
    {"t": "image", "page": 0, "rect": [...], "png": b"…"}          (a signature or picture, placed on the page)
"""
import os
import re
from pathlib import Path

from .media import MediaError

TEXT_MARKS = ("highlight", "underline", "strike", "squiggly")
STAMPS = ["APPROVED", "NOT APPROVED", "DRAFT", "FINAL", "CONFIDENTIAL", "FOR COMMENT", "SOLD", "EXPIRED", "COPY", "VOID"]
_PLAIN = re.compile(r"^[\x20-\x7e\u00a0-\u024f\u2010-\u2022\u20ac]*$")     # text the standard PDF fonts can draw


def rgb(hexcolor, default=(0.9, 0.2, 0.2)):
    """'#RRGGBB' -> (r, g, b) in 0..1; '' -> None."""
    if not hexcolor:
        return None
    h = hexcolor.lstrip("#")
    try:
        return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except (ValueError, IndexError):
        return default


def open_pdf(data):
    import pymupdf
    try:
        d = pymupdf.open("pdf", data)
    except Exception:  # noqa: BLE001
        raise MediaError("This file can't be opened. It may be damaged or not a PDF.")
    if d.needs_pass:
        d.close()
        raise MediaError("This file is password-protected.")
    if d.page_count == 0:
        d.close()
        raise MediaError("This file has no pages.")
    return d


def _derot(page, pts):
    """Points as shown (rotated page) -> the page's own coordinate system used when writing annotations."""
    return [tuple(pt * page.derotation_matrix) for pt in pts]


def _html_escape(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>")


def _draw_text_box(page, rect, text, size, color, fill, border=None, bold=False, center=False):
    """Text the standard fonts can't draw (Amharic, Arabic…) goes in as page content, so it still shows everywhere."""
    import pymupdf
    r = pymupdf.Rect(*rect)
    if fill:
        page.draw_rect(r, color=None, fill=fill)
    if border:
        page.draw_rect(r, color=border, width=2)
    css = (f"* {{font-size:{size}pt; color:#{''.join(f'{int(c * 255):02x}' for c in (color or (0, 0, 0)))};"
           f"{'font-weight:bold;' if bold else ''}{'text-align:center;' if center else ''}}}")
    page.insert_htmlbox(r + (3, 2, -3, -2), _html_escape(text), css=css)


def apply_marks(data, marks, dest=None, flatten=False, progress=None):
    """Return the PDF bytes with `marks` added as real annotations (and written to `dest` when given)."""
    import pymupdf
    d = open_pdf(data)
    try:
        n = len(marks)
        for k, m in enumerate(marks):
            if progress and k % 5 == 0:
                progress(0.9 * k / max(1, n), f"Adding mark {k + 1} of {n}")
            if not 0 <= m.get("page", -1) < d.page_count:
                raise MediaError("A mark points at a page that no longer exists.")
            _add(d[m["page"]], m)
        if flatten:
            try:
                d.bake(annots=True, widgets=False)
            except Exception:  # noqa: BLE001
                pass
        if progress:
            progress(0.95, "Saving…")
        out = d.tobytes(garbage=3, deflate=True)
    finally:
        d.close()
    if dest:
        _save(dest, out)
    return out


def _save(dest, data):
    dest = Path(dest)
    tmp = dest.with_name(dest.name + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, dest)


def _add(page, m):
    import pymupdf
    t = m["t"]
    color = rgb(m.get("color", "#E53935"))
    width = float(m.get("width", 2))
    if t in TEXT_MARKS:
        quads = [(pymupdf.Rect(*r) * page.derotation_matrix).quad for r in m["rects"]]
        if not quads:
            return
        a = {"highlight": page.add_highlight_annot, "underline": page.add_underline_annot,
             "strike": page.add_strikeout_annot, "squiggly": page.add_squiggly_annot}[t](quads=quads)
        a.set_colors(stroke=color)
        if m.get("note"):
            a.set_info(content=m["note"])
        a.update()
    elif t in ("rect", "ellipse"):
        r = pymupdf.Rect(*m["rect"]) * page.derotation_matrix
        a = page.add_rect_annot(r) if t == "rect" else page.add_circle_annot(r)
        fill = rgb(m.get("fill", ""))
        a.set_colors(stroke=color, fill=fill)
        a.set_border(width=width)
        a.update()
    elif t in ("line", "arrow"):
        p1, p2 = _derot(page, [pymupdf.Point(*m["p1"]), pymupdf.Point(*m["p2"])])
        a = page.add_line_annot(p1, p2)
        a.set_colors(stroke=color)
        a.set_border(width=width)
        if t == "arrow":
            a.set_line_ends(pymupdf.PDF_ANNOT_LE_NONE, pymupdf.PDF_ANNOT_LE_OPEN_ARROW)
        a.update()
    elif t == "ink":
        strokes = [[tuple(p) for p in _derot(page, [pymupdf.Point(*q) for q in s])] for s in m["strokes"] if len(s) > 1]
        if not strokes:
            return
        a = page.add_ink_annot(strokes)
        a.set_colors(stroke=color)
        a.set_border(width=width)
        a.update()
    elif t in ("text", "stamp"):
        text = m.get("text", "")
        if not text.strip():
            return
        r = pymupdf.Rect(*m["rect"]) * page.derotation_matrix
        stamp = t == "stamp"
        size = float(m.get("size", 16 if stamp else 12))
        if _PLAIN.match(text) and not page.rotation:
            if stamp:                                         # a coloured frame, with the words inside it
                f = page.add_rect_annot(r)
                f.set_colors(stroke=color)
                f.set_border(width=2)
                f.update()
            page.add_freetext_annot(r + ((4, 2, -4, -2) if stamp else (0, 0, 0, 0)), text, fontsize=size,
                                    fontname="hebo" if stamp else "helv",
                                    text_color=color if stamp else rgb(m.get("color", "#000000")),
                                    fill_color=rgb(m.get("fill", "")), align=1 if stamp else 0)
        else:
            col = color if stamp else rgb(m.get("color", "#000000"))
            _draw_text_box(page, pymupdf.Rect(*m["rect"]), text, size, col, rgb(m.get("fill", "")),
                           border=color if stamp else None, bold=stamp, center=stamp)
    elif t == "note":
        pt = _derot(page, [pymupdf.Point(*m["pos"])])[0]
        a = page.add_text_annot(pt, m.get("text", ""))
        a.set_colors(stroke=rgb(m.get("color", "#FFEB3B")))
        a.update()
    elif t == "image":
        r = pymupdf.Rect(*m["rect"]) * page.derotation_matrix
        page.insert_image(r, stream=m["png"], keep_proportion=True, overlay=True, rotate=page.rotation)
    else:
        raise MediaError(f"Unknown mark type “{t}”.")


# ------------------------------------------------------------------ form fields
FIELD_TYPES = {"text": "text", "checkbox": "checkbox", "combobox": "choice", "listbox": "choice", "radiobutton": "radio",
               "button": "button", "signature": "signature"}


def list_fields(data):
    """-> [{id, page, name, kind: text|checkbox|choice|radio|button|signature, value, choices, readonly}] for the form fields."""
    d = open_pdf(data)
    out = []
    try:
        for pno, page in enumerate(d):
            for w in page.widgets() or []:
                kind = FIELD_TYPES.get((w.field_type_string or "").lower(), "text")
                if kind in ("button", "signature"):
                    continue
                value = w.field_value
                if kind == "checkbox":
                    value = bool(value) and str(value).lower() not in ("off", "false", "0", "no")
                out.append({"id": f"{pno}:{w.xref}", "page": pno, "name": w.field_name or "(unnamed)", "kind": kind,
                            "value": value if value is not None else "", "choices": [str(c) for c in (w.choice_values or [])],
                            "readonly": bool(w.field_flags & 1), "rect": list(w.rect),
                            "on_state": (w.on_state() if kind in ("checkbox", "radio") else None)})
    finally:
        d.close()
    return out


def has_fields(data):
    return bool(list_fields(data))


def fill_fields(data, values, dest=None, flatten=False):
    """`values` is {field id: value} from list_fields(); True/False for check boxes. -> PDF bytes."""
    d = open_pdf(data)
    try:
        for pno, page in enumerate(d):
            for w in page.widgets() or []:
                key = f"{pno}:{w.xref}"
                if key not in values:
                    continue
                v = values[key]
                kind = FIELD_TYPES.get((w.field_type_string or "").lower(), "text")
                if kind in ("checkbox", "radio"):
                    on = w.on_state()
                    w.field_value = bool(v)
                else:
                    w.field_value = "" if v is None else str(v)
                w.update()
        if flatten:
            d.bake(annots=False, widgets=True)
        out = d.tobytes(garbage=3, deflate=True)
    finally:
        d.close()
    if dest:
        _save(dest, out)
    return out


# ------------------------------------------------------------------ the reader's highlights, written into the PDF
def embed_notes(data, notes, dest=None):
    """`notes` are reader_notes.Annotation objects (page, rects, kind, color, note); their rectangles are in the page's own
    (unrotated) coordinates, as the Reader stores them. Real PDF annotations are made."""
    import pymupdf
    from .reader_notes import COLORS
    d = open_pdf(data)
    try:
        rot = {i: d[i].rotation_matrix for i in range(d.page_count)}
    finally:
        d.close()

    def shown(page, rects):
        mat = rot.get(page, pymupdf.Identity)
        return [list(pymupdf.Rect(*r) * mat) for r in rects]

    marks = []
    for a in notes:
        if not 0 <= a.page < len(rot):
            continue
        col = COLORS.get(a.color, a.color if str(a.color).startswith("#") else "#FFEB3B")
        rects = shown(a.page, a.rects)
        if a.kind == "sticky":
            r = rects[0] if rects else [20, 20, 30, 30]
            marks.append({"t": "note", "page": a.page, "pos": [r[0], r[1]], "text": a.note or a.text, "color": col})
        else:
            marks.append({"t": {"highlight": "highlight", "underline": "underline", "strike": "strike"}.get(a.kind, "highlight"),
                          "page": a.page, "rects": rects, "color": col, "note": a.note})
    return apply_marks(data, marks, dest)


def count_annotations(data):
    d = open_pdf(data)
    try:
        return sum(len(list(p.annots() or [])) for p in d)
    finally:
        d.close()
