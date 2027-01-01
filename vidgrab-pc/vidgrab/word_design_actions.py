"""The Design tab acting on the new Editor's document: theme / fonts / colours / style sets, paragraph spacing, page colour,
watermark and page borders. (Page colour and watermark are shown and printed here; the page border is also saved in DOCX.)"""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPen, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFontComboBox, QFormLayout,
                               QCheckBox, QInputDialog, QPushButton)

from .word_design import FONT_PAIRS, PALETTES, SPACINGS, STYLE_SETS, THEME_NAMES

HEADING_STYLES = ("h1", "h2", "h3", "title", "subtitle")
# (line spacing, space before pt, space after pt) per preset
SPACING_VALUES = {"Default": (1.08, 0, 8), "No Paragraph Space": (1.0, 0, 0), "Compact": (1.0, 0, 4), "Tight": (1.15, 0, 6),
                  "Open": (1.15, 0, 10), "Relaxed": (1.5, 0, 8), "Double": (2.0, 0, 8)}


class DesignActions:
    # ---------------------------------------------------------------- helpers
    def _design(self):
        return self.meta.setdefault("design", {"body": "Times New Roman", "heading": "Times New Roman", "color": "", "align": ""})

    def _walk(self, fn):
        """fn(block, is_heading, cursor_over_fragment, fragment_format) for every fragment of the document."""
        self.doc.blockSignals(True)
        try:
            blk = self.doc.begin()
            while blk.isValid():
                head = self.style_of(blk) in HEADING_STYLES
                frags = []
                it = blk.begin()
                while not it.atEnd():
                    fr = it.fragment()
                    if fr.isValid():
                        frags.append((fr.position(), fr.position() + fr.length(), fr.charFormat()))
                    it += 1
                for a, b, f in frags:
                    c = QTextCursor(self.doc)
                    c.setPosition(a)
                    c.setPosition(b, QTextCursor.KeepAnchor)
                    fn(blk, head, c, f)
                blk = blk.next()
        finally:
            self.doc.blockSignals(False)

    def _design_done(self):
        self.doc.setModified(True)
        self._dirty = True
        self.update()

    def set_fonts(self, heading, body):
        d = self._design()
        old_body, old_head = d["body"], d["heading"]

        def fn(blk, head, c, f):
            fam = f.font().family() if f.hasProperty(QTextCharFormat.FontFamilies) or f.hasProperty(QTextCharFormat.FontFamily) else ""
            if head and (not fam or fam in (old_head, old_body)):
                nf = QTextCharFormat()
                nf.setFontFamilies([heading])
                c.mergeCharFormat(nf)
            elif not head and (not fam or fam == old_body):
                nf = QTextCharFormat()
                nf.setFontFamilies([body])
                c.mergeCharFormat(nf)
        self.cur.beginEditBlock()
        self._walk(fn)
        df = QFont(self.doc.defaultFont())
        df.setFamily(body)
        self.doc.setDefaultFont(df)
        self.cur.endEditBlock()
        d["body"], d["heading"] = body, heading
        self._design_done()

    def set_heading_look(self, colour=None, align=None, font=None):
        d = self._design()
        if colour is not None:
            d["color"] = colour
        if align is not None:
            d["align"] = align

        def fn(blk, head, c, f):
            if not head:
                return
            nf = QTextCharFormat()
            if colour is not None:
                nf.setForeground(QColor(colour or "#000000"))
            if font:
                nf.setFontFamilies([font])
            c.mergeCharFormat(nf)
        self._walk(fn)
        if align:
            blk = self.doc.begin()
            while blk.isValid():
                if self.style_of(blk) in HEADING_STYLES:
                    c = QTextCursor(blk)
                    bf = c.blockFormat()
                    bf.setAlignment(Qt.AlignHCenter if align == "center" else Qt.AlignLeft)
                    c.setBlockFormat(bf)
                blk = blk.next()
        self._design_done()

    # ---------------------------------------------------------------- Document Formatting
    def cmd_fonts(self, v):
        self.set_fonts(v["heading"], v["body"])

    def cmd_fonts_custom(self, _v=None):
        d = QDialog(self.window())
        d.setWindowTitle("Customize Fonts")
        form = QFormLayout(d)
        h, b = QFontComboBox(), QFontComboBox()
        h.setCurrentFont(QFont(self._design()["heading"]))
        b.setCurrentFont(QFont(self._design()["body"]))
        form.addRow("Heading font", h)
        form.addRow("Body font", b)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(d.accept)
        box.rejected.connect(d.reject)
        form.addRow(box)
        if d.exec():
            self.set_fonts(h.currentFont().family(), b.currentFont().family())

    def cmd_colors(self, name):
        cols = PALETTES.get(name)
        if cols:
            self.set_heading_look(colour=cols[0])

    def cmd_theme(self, name):
        i = THEME_NAMES.index(name) if name in THEME_NAMES else 0
        cols = list(PALETTES.values())[i % len(PALETTES)]
        _n, h, b = FONT_PAIRS[i % len(FONT_PAIRS)]
        self.set_fonts(h, b)
        self.set_heading_look(colour=cols[0])

    def cmd_theme_reset(self, _v=None):
        self.set_fonts("Times New Roman", "Times New Roman")
        self.set_heading_look(colour="#000000")

    def cmd_style_set(self, name):
        for n, font, align, colour in STYLE_SETS:
            if n == name:
                self.set_heading_look(colour=colour, align=align, font=font)
                return

    def cmd_style_set_reset(self, _v=None):
        self.set_heading_look(colour="#000000", align="left", font=self._design()["body"])

    def cmd_paragraph_spacing(self, name):
        if name not in SPACING_VALUES:
            return
        ls, before, after = SPACING_VALUES[name]
        blk = self.doc.begin()
        self.cur.beginEditBlock()
        while blk.isValid():
            c = QTextCursor(blk)
            bf = c.blockFormat()
            if not bf.headingLevel():
                bf.setLineHeight(ls * 100, bf.LineHeightTypes.ProportionalHeight.value)
                bf.setTopMargin(before * 96 / 72)
                bf.setBottomMargin(after * 96 / 72)
                from .word_actions import SPACED
                bf.setProperty(SPACED, True)
                c.setBlockFormat(bf)
            blk = blk.next()
        self.cur.endEditBlock()
        self._design_done()

    # ---------------------------------------------------------------- Page Background
    def _extra(self):
        return self.meta.setdefault("page_extra", {})

    def cmd_page_color(self, colour):
        e = self._extra()
        if colour:
            e["bg"] = colour
        else:
            e.pop("bg", None)
        self.update()
        self.page_notice("Page color changed." if colour else "Page color removed.")

    def cmd_page_color_more(self, _v=None):
        c = QColorDialog.getColor(QColor(self._extra().get("bg", "#ffffff")), self.window(), "Page Color")
        if c.isValid():
            self.cmd_page_color(c.name())

    def cmd_watermark(self, v=None):
        e = self._extra()
        if v:
            e["wm"] = [v[0], v[1]]
        else:
            e.pop("wm", None)
        self.update()

    def cmd_watermark_custom(self, _v=None):
        text, ok = QInputDialog.getText(self.window(), "Custom Watermark", "Watermark text:")
        if ok and text.strip():
            self.cmd_watermark((text.strip(), "diagonal"))

    def cmd_page_borders(self, _v=None):
        e = self._extra()
        d = QDialog(self.window())
        d.setWindowTitle("Page Borders")
        form = QFormLayout(d)
        on = QCheckBox("Draw a frame around every page")
        on.setChecked(bool(e.get("pgbdr")))
        w = QDoubleSpinBox()
        w.setRange(0.25, 6)
        w.setSingleStep(0.25)
        w.setSuffix(" pt")
        w.setValue(float(e.get("pgbdr_w", 1.0)))
        col = [e.get("pgbdr", "#000000")]
        pick = QPushButton("Color…")

        def choose():
            c = QColorDialog.getColor(QColor(col[0]), d, "Border color")
            if c.isValid():
                col[0] = c.name()
        pick.clicked.connect(choose)
        form.addRow(on)
        form.addRow("Width", w)
        form.addRow("Color", pick)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(d.accept)
        box.rejected.connect(d.reject)
        form.addRow(box)
        if d.exec():
            if on.isChecked():
                e["pgbdr"], e["pgbdr_w"] = col[0], w.value()
            else:
                e.pop("pgbdr", None)
                e.pop("pgbdr_w", None)
            self.doc.setModified(True)
            self.update()

    def draw_paper_page(self, p, x, y, z):
        w, h = self.page_px_at(z)
        self.draw_paper(p, w, h, x, y, z)

    def cmd_gridlines(self, on=True):
        self.show_grid = bool(on)
        self.update()

    # ---------------------------------------------------------------- drawing (called from draw_text)
    def draw_page_art(self, p, x, y, z, bare):
        e = self.meta.get("page_extra", {})
        w, h = self.page_px_at(z)
        if e.get("bg") and not bare:
            p.fillRect(QRectF(x, y, w, h), QColor(e["bg"]))
        if getattr(self, "show_grid", False) and not bare:
            p.save()
            p.setPen(QPen(QColor(150, 160, 155, 70), 1))
            step = 0.5 * 96 * z                      # a line every half inch
            k = 1
            while k * step < w:
                p.drawLine(QPointF(x + k * step, y), QPointF(x + k * step, y + h))
                k += 1
            k = 1
            while k * step < h:
                p.drawLine(QPointF(x, y + k * step), QPointF(x + w, y + k * step))
                k += 1
            p.restore()
        wm = e.get("wm")
        if wm:
            text, mode = wm
            p.save()
            f = QFont("Calibri")
            f.setBold(True)
            f.setPixelSize(max(10, int(w / max(4, len(text)) * 1.5)))
            p.setFont(f)
            p.setPen(QPen(QColor(160, 160, 160, 90)))
            p.translate(x + w / 2, y + h / 2)
            if mode == "diagonal":
                p.rotate(-45)
            p.drawText(QRectF(-w, -h / 4, 2 * w, h / 2), Qt.AlignCenter, text)
            p.restore()
        if e.get("pgbdr"):
            pen = QPen(QColor(e["pgbdr"]))
            pen.setWidthF(max(1.0, float(e.get("pgbdr_w", 1.0)) * 96 / 72 * z))
            p.save()
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            m = 24 * z
            p.drawRect(QRectF(x + m, y + m, w - 2 * m, h - 2 * m))
            p.restore()
