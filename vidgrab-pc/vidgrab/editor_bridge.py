"""Converts between the shared document model (docmodel.Doc) and Qt's rich-text document used by the editor.

doc_to_qt  : Doc -> QTextDocument (headings, lists, tables, pictures, links, run styles, page breaks)
qt_to_doc  : QTextDocument -> Doc (so any writer — DOCX, ODT, RTF, EPUB, PDF, Markdown… — can save it)
"""
import json

from PySide6.QtCore import QBuffer, QIODevice, QUrl, Qt
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QImage, QPen, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument,
                           QTextFormat, QTextImageFormat, QTextLength, QTextList, QTextListFormat, QTextTable, QTextTableCellFormat,
                           QTextFrameFormat, QTextTableFormat)

from .docmodel import Cell, Doc, Image, Para, Rule, Run, Table, make_image, merge_runs

KIND = QTextFormat.UserProperty + 1          # block property: "quote" | "code" | "pagebreak"
SPACED = QTextFormat.UserProperty + 4        # block property: spacing/indents were set explicitly (they are saved with the paragraph)
PX = 96 / 72                                 # the editor measures in pixels; documents in points
COMMENT = QTextFormat.UserProperty + 3       # char property: the comment text
FOOT = QTextFormat.UserProperty + 10         # char properties of a footnote/endnote mark: the note's text, ...
FEND = QTextFormat.UserProperty + 11         # ... whether it is an endnote,
FIELD = QTextFormat.UserProperty + 12        # a field ("SEQ Figure", "REF name \\h", "PAGEREF name \\h"),
CITE = QTextFormat.UserProperty + 13         # and the source a citation refers to
SECT = QTextFormat.UserProperty + 44           # block property on a page-break marker: the kind of section break
CC = QTextFormat.UserProperty + 43             # char property: a content control
XE = QTextFormat.UserProperty + 42             # char property: an index / authorities mark
FX = QTextFormat.UserProperty + 41             # char property: text effects ("outline,shadow")
REFFMT = QTextFormat.UserProperty + 14       # block property: JSON of the reference keys of Para.fmt (bm, cap, toc, tof, bib, ...)
REV = QTextFormat.UserProperty + 16         # char property: a tracked change "ins|author|date" or "del|author|date"
REVORIG = QTextFormat.UserProperty + 17      # char property: JSON of the underline/strike/colour the text had before it was marked
INS_COLOUR, DEL_COLOUR = "#1565c0", "#c62828"
TOCRAW = QTextFormat.UserProperty + 15       # block property: JSON [entry, page, shown text] of a contents entry
REF_KEYS = ("bm", "bmruns", "cap", "toc", "tof", "tocbm", "bib", "tocstart", "tocend", "tabs", "bdr", "shade", "idx", "toa")
CELLX = QTextFormat.UserProperty + 30           # table cell property: JSON of what the file gave (lines, padding) that Qt can't hold exactly
TBLX = QTextFormat.UserProperty + 31           # table property: JSON of column widths, row heights, indent, lines
HEADER = QTextFormat.UserProperty + 2        # table cell property: header cell
LINK_COLOR = "#1a5fb4"
HEADER_BG = "#eceeed"        # header cells are recognised by this shading
HEADING_PT = {1: 22, 2: 18, 3: 15, 4: 13, 5: 12, 6: 11}
CODE_FONT = "Courier New"
BODY_PT = 12
LINE_SEP = "\u2028"
OBJ = "\ufffc"
BREAK_TEXT = "──────  page break  ──────"
SECT_TEXT = {"next": "──────  section break (next page)  ──────", "even": "──────  section break (even page)  ──────",
             "odd": "──────  section break (odd page)  ──────", "column": "──────  column break  ──────", "continuous": "──────  section break (continuous)  ──────"}


def apply_spacing(bf, f):
    """Paragraph spacing and indents (points, as in the document model) onto a Qt block format."""
    bf.setTopMargin(f.get("before", 0.0) * PX)
    bf.setBottomMargin(f.get("after", 6.0) * PX)
    bf.setLeftMargin(max(0.0, f.get("left", 0.0)) * PX)
    bf.setRightMargin(max(0.0, f.get("right", 0.0)) * PX)
    bf.setTextIndent(f.get("first", 0.0) * PX)
    if f.get("exact"):
        bf.setLineHeight(f["exact"] * PX, QTextBlockFormat.FixedHeight.value)
    elif f.get("atleast"):
        bf.setLineHeight(f["atleast"] * PX, QTextBlockFormat.MinimumHeight.value)
    elif f.get("line") and abs(f["line"] - 1.0) > 0.01:
        bf.setLineHeight(f["line"] * 100, QTextBlockFormat.ProportionalHeight.value)
    else:
        bf.setLineHeight(100, QTextBlockFormat.ProportionalHeight.value)
    bf.setProperty(SPACED, True)


def spacing_of(bf):
    """The reverse: -> the fmt dict for a block whose spacing was set explicitly, else {}."""
    if not bf.hasProperty(SPACED):
        return {}
    f = {"before": round(bf.topMargin() / PX, 1), "after": round(bf.bottomMargin() / PX, 1),
         "left": round(bf.leftMargin() / PX, 1), "right": round(bf.rightMargin() / PX, 1), "first": round(bf.textIndent() / PX, 1)}
    t = bf.lineHeightType()
    if t == QTextBlockFormat.FixedHeight.value:
        f["exact"] = round(bf.lineHeight() / PX, 1)
    elif t == QTextBlockFormat.MinimumHeight.value:
        f["atleast"] = round(bf.lineHeight() / PX, 1)
    elif t == QTextBlockFormat.ProportionalHeight.value and bf.lineHeight() > 0:
        f["line"] = round(bf.lineHeight() / 100, 2)
    return f


def default_font():
    f = QFont("Georgia")
    f.setStyleHint(QFont.Serif)
    f.setPointSize(BODY_PT)
    return f


# ====================================================================== Doc -> Qt
class _To:
    def __init__(self, qdoc):
        self.doc = qdoc
        self.images = {}            # resource name -> Image (original bytes are kept for saving)
        self.n = 0
        self.text_px = 601.0        # width of the text area (px), for the dots of a contents entry

    def char_format(self, r, heading=0, code=False):
        f = QTextCharFormat()
        if r.b:
            f.setFontWeight(QFont.Bold)
        if r.i:
            f.setFontItalic(True)
        if r.u:
            f.setFontUnderline(True)
        if r.s:
            f.setFontStrikeOut(True)
        if r.sup:
            f.setVerticalAlignment(QTextCharFormat.AlignSuperScript)
        elif r.sub:
            f.setVerticalAlignment(QTextCharFormat.AlignSubScript)
        if r.color:
            f.setForeground(QColor(r.color))
        if r.hl:
            f.setBackground(QColor(r.hl))
        if r.caps:
            f.setFontCapitalization(QFont.SmallCaps if r.caps == "small" else QFont.AllUppercase)
        if r.fx:
            apply_fx(f, r.fx, r.color)
        if r.note:
            mark_comment(f, r.note)
        if r.foot:
            f.setProperty(FOOT, r.foot)
            f.setProperty(FEND, bool(r.fend))
            f.setVerticalAlignment(QTextCharFormat.AlignSuperScript)
        if r.field:
            f.setProperty(FIELD, r.field)
        if r.cite:
            f.setProperty(CITE, r.cite)
        if r.xe:
            f.setProperty(XE, r.xe)
        if r.cc:
            f.setProperty(CC, r.cc)
        if r.font and not code:
            f.setFontFamilies([r.font])
        if r.size and not heading:
            f.setFontPointSize(r.size)
        if heading:
            f.setFontWeight(QFont.Bold)
            f.setFontPointSize(HEADING_PT.get(heading, 12))
        if code:
            f.setFontFamilies([CODE_FONT])
            f.setFontPointSize(10.5)
        if r.link:
            f.setAnchor(True)
            f.setAnchorHref(r.link)
            if not r.color:
                f.setForeground(QColor(LINK_COLOR))
            f.setFontUnderline(True)
        if r.rev:
            mark_revision(f, r.rev)
        return f

    def block_format(self, b, kind=""):
        bf = QTextBlockFormat()
        al = getattr(b, "align", "")
        bf.setAlignment({"center": Qt.AlignHCenter, "right": Qt.AlignRight, "justify": Qt.AlignJustify}.get(al, Qt.AlignLeft))
        bf.setBottomMargin(8)
        if b.kind == "h":
            bf.setHeadingLevel(max(1, min(6, b.level)))
            bf.setTopMargin(10)
        elif b.kind == "quote":
            bf.setLeftMargin(32)
            bf.setProperty(KIND, "quote")
        if b.kind in ("p", "quote") and b.fmt and any(k in b.fmt for k in ("before", "after", "line", "exact", "atleast", "left", "right", "first")):
            apply_spacing(bf, b.fmt)
        refs = {k: b.fmt[k] for k in REF_KEYS if b.fmt and k in b.fmt}
        if refs:
            bf.setProperty(REFFMT, json.dumps(refs))
        if b.fmt and b.fmt.get("tabs"):
            bf.setTabPositions([tab_stop(t) for t in b.fmt["tabs"]])
        if b.fmt and (b.fmt.get("toc") or b.fmt.get("tof")):
            bf.setLeftMargin(max(0, (int(b.fmt.get("toc") or 1) - 1)) * 11 * PX if b.fmt.get("toc") else 0)
            bf.setBottomMargin(4)
        elif b.kind == "code":
            bf.setProperty(KIND, "code")
            bf.setBackground(QColor("#f0f0f0"))
            bf.setBottomMargin(0)
        return bf

    def fill_para(self, cur, p, first):
        """Writes paragraph `p` at the cursor (a new block unless `first`)."""
        bf = self.block_format(p)
        heading = p.level if p.kind == "h" else 0
        code = p.kind == "code"
        if first:
            cur.setBlockFormat(bf)
        else:
            cur.insertBlock(bf)
        cur.setBlockCharFormat(QTextCharFormat())
        runs = p.runs if p.runs else [Run("")]
        if p.fmt and (p.fmt.get("toc") or p.fmt.get("tof")) and p.kind == "p":
            runs = self.toc_runs(cur, p, runs)
        for r in merge_runs(runs):
            text = r.text.replace("\n", LINE_SEP)
            if not text:
                continue
            cur.insertText(text, self.char_format(r, heading, code))
        if heading:                                 # an empty heading still shows at heading size
            cur.setBlockCharFormat(self.char_format(Run(""), heading))

    def toc_runs(self, cur, p, runs):
        """A contents entry is shown as `entry ........ page` (dots filled to the line); the raw parts are kept for saving."""
        text = "".join(r.text for r in runs)
        entry, _t, page = text.partition("\t")
        entry, page = entry.strip(), page.strip()
        font = self.doc.defaultFont()
        fm = QFontMetricsF(font)
        indent = (max(1, int(p.fmt.get("toc") or 1)) - 1) * 11 * PX if p.fmt.get("toc") else 0
        room = max(60.0, self.text_px - indent) * 0.97
        dot, sp = fm.horizontalAdvance("."), fm.horizontalAdvance(" ")
        n = max(2, int((room - fm.horizontalAdvance(entry) - fm.horizontalAdvance(page) - 2 * sp) / max(1.0, dot)))
        shown = f"{entry} {'.' * n} {page}"
        bf = cur.blockFormat()
        bf.setProperty(TOCRAW, json.dumps([entry, page, shown]))
        cur.setBlockFormat(bf)
        return [Run(shown, field="", link="")]

    def blocks(self, cur, blocks, first_block=True):
        """Insert all blocks at `cur`; `first_block` = the cursor sits in an empty first block to reuse."""
        first = first_block
        lists = {}                   # level -> QTextList
        last_li_ordered = {}
        pending_break = False
        for b in blocks:
            if isinstance(b, Para) and b.kind == "li":
                lv = max(0, min(b.level, 5))
                for k in [k for k in lists if k > lv]:
                    del lists[k]
                lst = lists.get(lv)
                if lst is None or last_li_ordered.get(lv) != b.ordered:
                    self.fill_para(cur, b, first)
                    fmt = QTextListFormat()
                    fmt.setStyle(QTextListFormat.ListDecimal if b.ordered else
                                 (QTextListFormat.ListDisc, QTextListFormat.ListCircle, QTextListFormat.ListSquare)[lv % 3])
                    fmt.setIndent(lv + 1)
                    lst = cur.createList(fmt)
                    lists[lv] = lst
                    last_li_ordered[lv] = b.ordered
                else:
                    self.fill_para(cur, b, first)
                    lst.add(cur.block())
                first = False
                continue
            lists.clear()
            last_li_ordered.clear()
            if isinstance(b, Para):
                self.fill_para(cur, b, first)
                if pending_break:
                    bf = cur.blockFormat()
                    bf.setPageBreakPolicy(QTextFormat.PageBreak_AlwaysBefore)
                    cur.setBlockFormat(bf)
                    pending_break = False
                first = False
            elif isinstance(b, Table):
                self.table(cur, b, first)
                first = False
            elif isinstance(b, Image):
                self.image(cur, b, first)
                first = False
            elif isinstance(b, Rule):
                if b.page:
                    self.page_break(cur, first, b.sect)
                else:
                    bf = QTextBlockFormat()
                    bf.setProperty(QTextFormat.BlockTrailingHorizontalRulerWidth, QTextLength(QTextLength.PercentageLength, 100))
                    if first:
                        cur.setBlockFormat(bf)
                    else:
                        cur.insertBlock(bf, QTextCharFormat())
                    first = False

    def page_break(self, cur, first, sect=""):
        bf = QTextBlockFormat()
        bf.setAlignment(Qt.AlignHCenter)
        bf.setProperty(KIND, "pagebreak")
        if sect:
            bf.setProperty(SECT, sect)
        bf.setPageBreakPolicy(QTextFormat.PageBreak_AlwaysBefore)
        cf = QTextCharFormat()
        cf.setForeground(QColor("#9aa5a0"))
        cf.setFontPointSize(9)
        if first:
            cur.setBlockFormat(bf)
        else:
            cur.insertBlock(bf, cf)
        cur.insertText(SECT_TEXT.get(sect, BREAK_TEXT), cf)

    def image_fmt(self, im):
        self.n += 1
        name = f"vgimg{self.n}"
        while name in self.images:
            self.n += 1
            name = f"vgimg{self.n}"
        self.images[name] = im
        q = QImage.fromData(im.data)
        self.doc.addResource(QTextDocument.ImageResource, QUrl(name), q)
        fmt = QTextImageFormat()
        fmt.setName(name)
        w = im.width or q.width()
        h = im.height or q.height()
        if w > 600:
            h, w = h * 600 / w, 600
        fmt.setWidth(w)
        fmt.setHeight(h)
        if im.alt:
            fmt.setProperty(QTextFormat.ImageAltText, im.alt)
        return fmt

    def image(self, cur, im, first):
        fmt = self.image_fmt(im)
        bf = QTextBlockFormat()
        bf.setBottomMargin(8)
        if first:
            cur.setBlockFormat(bf)
        else:
            cur.insertBlock(bf, QTextCharFormat())
        cur.insertImage(fmt)

    def table(self, cur, t, first):
        rows = [r for r in t.rows if r]
        if not rows:
            return
        ncols = max(sum(max(1, c.colspan) for c in r) for r in rows)
        if not first:
            cur.insertBlock(QTextBlockFormat(), QTextCharFormat())
        fmt = QTextTableFormat()
        fmt.setBorder(1)
        fmt.setBorderBrush(QColor("#8a8f8c"))
        fmt.setCellPadding(5)
        fmt.setCellSpacing(0)
        fmt.setBorderCollapse(True)
        fmt.setWidth(QTextLength(QTextLength.PercentageLength, 100))
        have_w = bool(t.widths) and len(t.widths) == ncols and all(w > 0 for w in t.widths)
        if have_w:                                   # the file's column widths, as shares of the table; the table as wide as it was
            tot = sum(t.widths)
            fmt.setColumnWidthConstraints([QTextLength(QTextLength.PercentageLength, w * 100.0 / tot) for w in t.widths])
            fmt.setWidth(QTextLength(QTextLength.PercentageLength, min(100.0, tot * PX * 100.0 / max(1.0, self.text_px))))
        if t.borders is False:
            fmt.setBorder(0)
        if have_w or t.heights or t.left or t.borders is not None:
            fmt.setProperty(TBLX, json.dumps({"w": list(t.widths) if have_w else [], "h": list(t.heights), "left": t.left,
                                              "borders": t.borders}))
        if getattr(t, "head", 0) and len(rows) > 1:
            fmt.setHeaderRowCount(min(t.head, len(rows) - 1))
        qt = cur.insertTable(len(rows), ncols, fmt)
        merges = []                                  # merged last: setting a cell's format would wipe its span
        rmerges = []
        for ri, row in enumerate(rows):
            ci = 0
            for c in row:
                span = max(1, c.colspan)
                if ci >= ncols:
                    break
                span = min(span, ncols - ci)
                if span > 1:
                    merges.append((ri, ci, span))
                cell = qt.cellAt(ri, ci)
                cc = cell.firstCursorPosition()
                self.blocks(cc, c.blocks or [Para([Run("")])], True)
                cf = QTextTableCellFormat()           # the shading is applied after the content, or it gets lost
                if c.fill:
                    cf.setBackground(QColor(c.fill))
                elif c.header and not have_w:
                    cf.setBackground(QColor(HEADER_BG))
                if c.borders is not None:
                    for k, nm in (("t", "Top"), ("l", "Left"), ("b", "Bottom"), ("r", "Right")):
                        spec = c.borders.get(k)
                        getattr(cf, f"set{nm}BorderStyle")(QTextFrameFormat.BorderStyle_Solid if spec else QTextFrameFormat.BorderStyle_None)
                        getattr(cf, f"set{nm}Border")(spec[0] * PX if spec else 0.0)
                        if spec:
                            getattr(cf, f"set{nm}BorderBrush")(QColor(spec[1]))
                if c.pad:
                    for v, nm in zip(c.pad, ("Top", "Left", "Bottom", "Right")):
                        if v is not None:
                            getattr(cf, f"set{nm}Padding")(v * PX)
                if c.valign:
                    cf.setVerticalAlignment(QTextCharFormat.AlignMiddle if c.valign == "center" else QTextCharFormat.AlignBottom)
                if c.borders is not None or c.pad:
                    cf.setProperty(CELLX, json.dumps({"b": c.borders, "p": c.pad}))
                cell.setFormat(cf)
                if c.rowspan > 1 and not c.vmerge:
                    rmerges.append((ri, ci, c.rowspan, span))
                ci += span
        for ri, ci, span in merges:
            qt.mergeCells(ri, ci, 1, span)
        for ri, ci, rs, span in rmerges:
            if ri + rs <= qt.rows():
                qt.mergeCells(ri, ci, rs, span)
        # leave the cursor after the table
        cur.setPosition(qt.lastPosition() + 1) if qt.lastPosition() + 1 <= self.doc.characterCount() - 1 else cur.movePosition(QTextCursor.End)


def insert_image(qdoc, images, cur, im, max_width=600):
    """Puts a picture at the cursor (inline); remembers its original bytes in `images`."""
    to = _To(qdoc)
    to.images = images
    to.n = len(images)
    cur.insertImage(to.image_fmt(im))


def insert_page_break(qdoc, cur, sect=""):
    to = _To(qdoc)
    cur.beginEditBlock()
    if cur.block().text():
        cur.insertBlock(QTextBlockFormat(), QTextCharFormat())
    to.page_break(cur, True, sect)
    cur.insertBlock(QTextBlockFormat(), QTextCharFormat())
    cur.endEditBlock()


def insert_rule(cur):
    cur.beginEditBlock()
    if cur.block().text():
        cur.insertBlock(QTextBlockFormat(), QTextCharFormat())
    bf = QTextBlockFormat()
    bf.setProperty(QTextFormat.BlockTrailingHorizontalRulerWidth, QTextLength(QTextLength.PercentageLength, 100))
    cur.setBlockFormat(bf)
    cur.insertBlock(QTextBlockFormat(), QTextCharFormat())
    cur.endEditBlock()


def table_format():
    fmt = QTextTableFormat()
    fmt.setBorder(1)
    fmt.setBorderBrush(QColor("#8a8f8c"))
    fmt.setCellPadding(5)
    fmt.setCellSpacing(0)
    fmt.setBorderCollapse(True)
    fmt.setWidth(QTextLength(QTextLength.PercentageLength, 100))
    return fmt


def doc_to_qt(doc, qdoc=None):
    """Fills (or makes) a QTextDocument from `doc`. -> (QTextDocument, images dict)."""
    qdoc = qdoc or QTextDocument()
    qdoc.clear()
    qdoc.setDefaultFont(default_font())
    qdoc.setDocumentMargin(28)
    qdoc.setUndoRedoEnabled(False)
    cur = QTextCursor(qdoc)
    to = _To(qdoc)
    pg = doc.page or {}
    to.text_px = max(120.0, ((pg.get("w") or 595.3) - (pg.get("ml") or 72.0) - (pg.get("mr") or 72.0)) * PX)
    to.blocks(cur, doc.blocks or [Para([Run("")])], True)
    qdoc.setUndoRedoEnabled(True)
    qdoc.setModified(False)
    return qdoc, to.images


# ====================================================================== Qt -> Doc
def _runs_of(block, images, out, heading, kind):
    """Appends Para / Image blocks for this block's content to `out`; returns nothing."""
    runs = []
    pending = []

    def flush_para():
        if runs:
            pending.append(list(runs))
            runs.clear()

    order = []                                   # ("runs", [Run]) / ("image", Image)
    it = block.begin()
    while not it.atEnd():
        frag = it.fragment()
        if frag.isValid():
            cf = frag.charFormat()
            text = frag.text()
            if cf.isImageFormat():
                if runs:
                    order.append(("runs", list(runs)))
                    runs.clear()
                im = _image_of(cf.toImageFormat(), block.document(), images)
                if im:
                    order.append(("image", im))
            elif text:
                for piece in _split_pieces(text):
                    if piece == LINE_SEP:
                        runs.append(_run(cf, "\n", heading, kind))
                    elif piece:
                        runs.append(_run(cf, piece, heading, kind))
        it += 1
    order.append(("runs", list(runs)))
    if any(w == "image" for w, _ in order):            # a picture on its own line is just the picture
        order = [(w, v) for w, v in order if w == "image" or "".join(r.text for r in v).strip()]
    return order


def _split_pieces(text):
    out, cur = [], ""
    for ch in text:
        if ch == LINE_SEP:
            if cur:
                out.append(cur)
            out.append(LINE_SEP)
            cur = ""
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out


def mark_comment(f, note):
    f.setProperty(COMMENT, note)
    f.setToolTip("💬 " + note)
    f.setUnderlineStyle(QTextCharFormat.DashUnderline)
    f.setUnderlineColor(QColor("#e08a00"))


def comment_ranges(qdoc):
    """[(start, end, note)] for every commented stretch, adjacent equal comments joined."""
    out = []
    b = qdoc.begin()
    while b.isValid():
        it = b.begin()
        while not it.atEnd():
            fr = it.fragment()
            cf = fr.charFormat()
            if fr.isValid() and cf.hasProperty(COMMENT):
                note = cf.property(COMMENT)
                a, e = fr.position(), fr.position() + fr.length()
                if out and out[-1][1] == a and out[-1][2] == note:
                    out[-1] = (out[-1][0], e, note)
                else:
                    out.append((a, e, note))
            it += 1
        b = b.next()
    return out


def tab_stop(t):
    """A tab stop of the model (position pt, "left|center|right|decimal", leader) as a Qt tab."""
    from PySide6.QtGui import QTextOption
    tab = QTextOption.Tab()
    tab.position = float(t[0]) * PX
    tab.type = {"center": QTextOption.CenterTab, "right": QTextOption.RightTab, "decimal": QTextOption.DelimiterTab}.get(t[1], QTextOption.LeftTab)
    return tab


def apply_fx(f, fx, color=""):
    """Outline = hollow letters drawn with a thin line in the text colour; shadow is drawn behind the text by the page."""
    f.setProperty(FX, fx)
    if "outline" in fx:
        pen = QPen(QColor(color or "#000000"))
        pen.setWidthF(0.8)
        f.setTextOutline(pen)
        f.setForeground(QColor("#ffffff"))


def clear_fx(f, color=""):
    if f.hasProperty(FX):
        f.clearProperty(FX)
    if f.textOutline().style() != Qt.NoPen:
        f.setTextOutline(QPen(Qt.NoPen))
        f.clearForeground() if not color else f.setForeground(QColor(color))


def _run(cf, text, heading, kind):
    anchor = cf.isAnchor()
    fam = cf.fontFamilies()
    font = fam[0] if fam else ""
    color = cf.foreground().color().name() if cf.foreground().style() != Qt.NoBrush else ""
    fx = cf.property(FX) if cf.hasProperty(FX) else ""
    if "outline" in (fx or ""):                       # hollow letters: the text colour is the outline's
        color = cf.textOutline().color().name()
    if color.lower() in ("#000000", LINK_COLOR) or (anchor and color.lower() == LINK_COLOR):
        color = ""
    hl = cf.background().color().name() if cf.background().style() != Qt.NoBrush else ""
    size = cf.fontPointSize() if cf.hasProperty(QTextFormat.FontPointSize) else 0.0
    va = cf.verticalAlignment()
    cap = {QFont.SmallCaps: "small", QFont.AllUppercase: "all"}.get(cf.fontCapitalization(), "")
    u = cf.fontUnderline() and not anchor
    r = Run(text, b=cf.fontWeight() >= QFont.Bold, i=cf.fontItalic(), u=u, s=cf.fontStrikeOut(),
            sup=va == QTextCharFormat.AlignSuperScript, sub=va == QTextCharFormat.AlignSubScript,
            link=cf.anchorHref() if anchor else "", color=color, size=round(size, 1), font=font, hl=hl,
            note=cf.property(COMMENT) if cf.hasProperty(COMMENT) else "", caps=cap,
            foot=cf.property(FOOT) if cf.hasProperty(FOOT) else "", fx=fx or "", fend=bool(cf.property(FEND)) if cf.hasProperty(FEND) else False,
            field=cf.property(FIELD) if cf.hasProperty(FIELD) else "", cite=cf.property(CITE) if cf.hasProperty(CITE) else "", xe=cf.property(XE) if cf.hasProperty(XE) else "", cc=cf.property(CC) if cf.hasProperty(CC) else "")
    if cf.hasProperty(REV) and cf.property(REV):
        r.rev = cf.property(REV)
        try:
            o = json.loads(cf.property(REVORIG))
        except (TypeError, ValueError):
            o = {}
        r.u, r.s, r.color = bool(o.get("u")), bool(o.get("s")), o.get("c", "")
    if heading:
        r.b, r.size = False, 0.0                # the heading level carries these
    if kind == "code":
        r.font, r.size = "", 0.0
    if kind == "pagebreak":
        r.color, r.size = "", 0.0
    if size and abs(size - BODY_PT) < 0.05 and not heading:
        r.size = 0.0                            # the editor's own default size is "no size set"
    if font and font.lower() == "georgia":
        r.font = ""
    return r


def _image_of(fmt, qdoc, images):
    name = fmt.name()
    src = images.get(name)
    w, h = int(round(fmt.width())), int(round(fmt.height()))
    if src is not None:
        return Image(src.data, src.ext, w or src.width, h or src.height, fmt.property(QTextFormat.ImageAltText) or src.alt)
    q = qdoc.resource(QTextDocument.ImageResource, QUrl(name))
    if isinstance(q, QImage) and not q.isNull():
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        q.save(buf, "PNG")
        return make_image(bytes(buf.data()), fmt.property(QTextFormat.ImageAltText) or "")
    return None


def mark_revision(f, rev):
    """Show a tracked change on a char format: inserted text blue and underlined, deleted text red and struck through."""
    orig = {"u": f.fontUnderline(), "s": f.fontStrikeOut(),
            "c": f.foreground().color().name() if f.foreground().style() != Qt.NoBrush else ""}
    if not f.hasProperty(REV):
        f.setProperty(REVORIG, json.dumps(orig))
    f.setProperty(REV, rev)
    if rev.startswith("del"):
        f.setFontStrikeOut(True)
        f.setForeground(QColor(DEL_COLOUR))
    else:
        f.setFontUnderline(True)
        f.setForeground(QColor(INS_COLOUR))


def unmark_revision(f):
    """Back to the formatting the text had before it was marked."""
    try:
        o = json.loads(f.property(REVORIG)) if f.hasProperty(REVORIG) else {}
    except (TypeError, ValueError):
        o = {}
    f.clearProperty(REV)
    f.clearProperty(REVORIG)
    f.setFontUnderline(bool(o.get("u")))
    f.setFontStrikeOut(bool(o.get("s")))
    if o.get("c"):
        f.setForeground(QColor(o["c"]))
    else:
        f.clearForeground()


def ref_fmt_of(bf):
    """The reference keys of Para.fmt kept on a block (bookmark, caption label, contents entry, bibliography entry)."""
    if not bf.hasProperty(REFFMT):
        return {}
    try:
        d = json.loads(bf.property(REFFMT))
    except (TypeError, ValueError):
        return {}
    if "tabs" in d:
        d["tabs"] = [tuple(t) for t in d["tabs"]]
    return d


def toc_runs_of(block, bf, refs):
    """A contents entry whose shown text is still what was generated goes back to entry + tab + page number."""
    if not bf.hasProperty(TOCRAW) or not (refs.get("toc") or refs.get("tof")):
        return None
    try:
        entry, page, shown = json.loads(bf.property(TOCRAW))
    except (TypeError, ValueError):
        return None
    if block.text() != shown:
        return None
    fld = f"PAGEREF {refs['tocbm']} \\h" if refs.get("tocbm") else ""
    return [Run(entry), Run("\t"), Run(page, field=fld)]


def _para_of(block, images, out, list_cache):
    bf = block.blockFormat()
    kind_prop = bf.property(KIND) if bf.hasProperty(KIND) else ""
    if kind_prop == "pagebreak":
        out.append(Rule(True, bf.property(SECT) if bf.hasProperty(SECT) else ""))
        return
    if bf.hasProperty(QTextFormat.BlockTrailingHorizontalRulerWidth):
        out.append(Rule(False))
        return
    heading = bf.headingLevel()
    lst = block.textList()
    kind = "p"
    level, ordered = 1, False
    if heading:
        kind, level = "h", heading
    elif lst is not None:
        f = lst.format()
        kind, level = "li", max(0, f.indent() - 1)
        ordered = f.style() in (QTextListFormat.ListDecimal, QTextListFormat.ListLowerAlpha, QTextListFormat.ListUpperAlpha,
                                QTextListFormat.ListLowerRoman, QTextListFormat.ListUpperRoman)
    elif kind_prop == "quote":
        kind = "quote"
    elif kind_prop == "code":
        kind = "code"
    al = {Qt.AlignHCenter: "center", Qt.AlignRight: "right", Qt.AlignJustify: "justify"}.get(
        bf.alignment() & (Qt.AlignHCenter | Qt.AlignRight | Qt.AlignJustify), "")
    prev_break = bf.pageBreakPolicy() & QTextFormat.PageBreak_AlwaysBefore
    refs = ref_fmt_of(bf)
    toc = toc_runs_of(block, bf, refs)
    order = [("runs", toc)] if toc else _runs_of(block, images, out, heading, kind_prop)
    first_para = True
    for what, val in order:
        if what == "image":
            out.append(val)
            continue
        runs = merge_runs(val) if val else []
        text = "".join(r.text for r in runs)
        if not runs and not first_para:
            continue
        if prev_break and first_para:
            out.append(Rule(True))
        if kind == "code":
            out.append(Para([Run(text)], "code"))
        else:
            fmt = {**(spacing_of(bf) if kind in ("p", "quote") else {}), **(refs if kind in ("p", "quote", "h") else {})}
            if toc:
                fmt.pop("before", None)
            out.append(Para(runs or [Run("")], kind, level, ordered, al, fmt=fmt))
        first_para = False
    if prev_break and first_para:
        out.append(Rule(True))


def _walk(it, images, out):
    while not it.atEnd():
        blk = it.currentBlock()
        if blk.isValid():
            _para_of(blk, images, out, None)
        else:
            fr = it.currentFrame()
            if isinstance(fr, QTextTable):
                out.append(_table_of(fr, images))
        it += 1


def _table_of(qt, images):
    rows = []
    for r in range(qt.rows()):
        row, c = [], 0
        while c < qt.columns():
            cell = qt.cellAt(r, c)
            fm = cell.format()
            if cell.row() != r:                  # covered by a cell spanning down: a placeholder the writers turn into "merged with above"
                span = max(1, cell.columnSpan())
                ph = Cell([Para([Run("")])], span)
                ph.vmerge = True
                row.append(ph)
                c += span
                continue
            blocks = []
            _walk(cell.begin(), images, blocks)
            bg = fm.background()
            col = bg.color().name() if bg.style() != Qt.NoBrush else ""
            is_head = col == HEADER_BG
            x = {}
            if fm.hasProperty(CELLX):
                try:
                    x = json.loads(fm.property(CELLX))
                except ValueError:
                    x = {}
            borders = {k: (tuple(v) if v else None) for k, v in x["b"].items()} if x.get("b") else None
            pad = tuple(x["p"]) if x.get("p") else None
            va = {QTextCharFormat.AlignMiddle: "center", QTextCharFormat.AlignBottom: "bottom"}.get(fm.verticalAlignment(), "")
            cl = Cell(blocks or [Para([Run("")])], max(1, cell.columnSpan()), is_head, fill=col if col and not is_head else "",
                      valign=va, borders=borders, pad=pad)
            cl.rowspan = max(1, cell.rowSpan())
            row.append(cl)
            c += max(1, cell.columnSpan())
        rows.append(row)
    t = Table(rows, head=min(qt.format().headerRowCount(), max(0, len(rows) - 1)))
    if qt.format().hasProperty(TBLX):
        try:
            x = json.loads(qt.format().property(TBLX))
            ncols = max((sum(c.colspan for c in r) for r in rows), default=0)
            if x.get("w") and len(x["w"]) == ncols:
                t.widths = list(x["w"])
            if x.get("h") and len(x["h"]) == len(rows):
                t.heights = list(x["h"])
            t.left = x.get("left", 0.0) or 0.0
            t.borders = x.get("borders")
        except ValueError:
            pass
    return t


def qt_to_doc(qdoc, images=None, title="", author="", lang=""):
    out = []
    _walk(qdoc.rootFrame().begin(), images or {}, out)
    while out and isinstance(out[-1], Para) and not out[-1].text.strip() and out[-1].kind == "p":
        out.pop()                                # trailing blank lines are just the cursor's resting place
    clean = []
    for k, b in enumerate(out):                  # Qt always keeps a blank line next to a table; that is not content
        blank = isinstance(b, Para) and b.kind == "p" and not b.text.strip()
        near_table = (k > 0 and isinstance(out[k - 1], Table)) or (k + 1 < len(out) and isinstance(out[k + 1], Table))
        if blank and near_table:
            continue
        clean.append(b)
    out = clean
    d = Doc(title, author, lang)
    for b in out:
        d.add(b)
    return d
