"""Editor dialogs for paragraph spacing/indents, page setup and headers/footers (the data lives in the document model:
`Para.fmt`, `Doc.page`, `Doc.header`, `Doc.footer`)."""
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QLabel, QLineEdit,
                               QVBoxLayout)

from .docmodel import Para, Run

PAPER = {"A4": (595.0, 842.0), "A5": (420.0, 595.0), "A3": (842.0, 1191.0), "Letter": (612.0, 792.0), "Legal": (612.0, 1008.0)}
CM = 28.3465                                  # points per centimetre
LINE_CHOICES = [("Single", 1.0), ("1.15", 1.15), ("1.5", 1.5), ("Double", 2.0), ("Exactly…", 0.0)]


def _spin(lo, hi, step=1.0, suffix=" pt"):
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setSingleStep(step)
    s.setDecimals(1)
    s.setSuffix(suffix)
    return s


# ------------------------------------------------------------------ paragraph
class ParagraphDialog(QDialog):
    """Line spacing, space before/after and indents of the selected paragraphs. `fmt` = the current values (or {})."""
    def __init__(self, fmt, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Paragraph")
        fl = QFormLayout(self)
        self.line = QComboBox()
        for text, _v in LINE_CHOICES:
            self.line.addItem(text)
        self.exact = _spin(1, 400)
        self.exact.setValue(fmt.get("exact") or 14.0)
        self.before = _spin(0, 400)
        self.after = _spin(0, 400)
        self.left = _spin(0, 600)
        self.right = _spin(0, 600)
        self.first = _spin(-300, 600)
        if fmt.get("exact"):
            self.line.setCurrentIndex(len(LINE_CHOICES) - 1)
        else:
            ln = fmt.get("line", 1.0) or 1.0
            self.line.setCurrentIndex(min(range(len(LINE_CHOICES) - 1), key=lambda i: abs(LINE_CHOICES[i][1] - ln)))
        self.before.setValue(fmt.get("before", 0.0))
        self.after.setValue(fmt.get("after", 6.0))
        self.left.setValue(fmt.get("left", 0.0))
        self.right.setValue(fmt.get("right", 0.0))
        self.first.setValue(fmt.get("first", 0.0))
        self.line.currentIndexChanged.connect(self._toggle)
        fl.addRow("Line spacing", self.line)
        fl.addRow("  Exactly", self.exact)
        fl.addRow("Space before", self.before)
        fl.addRow("Space after", self.after)
        fl.addRow("Indent from left", self.left)
        fl.addRow("Indent from right", self.right)
        fl.addRow("First line (negative = hanging)", self.first)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        fl.addRow(bb)
        self._toggle()

    def _toggle(self):
        self.exact.setEnabled(self.line.currentIndex() == len(LINE_CHOICES) - 1)

    def result_fmt(self):
        f = {"before": self.before.value(), "after": self.after.value(), "left": self.left.value(), "right": self.right.value(),
             "first": self.first.value()}
        if self.line.currentIndex() == len(LINE_CHOICES) - 1:
            f["exact"] = self.exact.value()
        else:
            f["line"] = LINE_CHOICES[self.line.currentIndex()][1]
        return f


# ------------------------------------------------------------------ page setup
class PageSetupDialog(QDialog):
    def __init__(self, page, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Page setup")
        fl = QFormLayout(self)
        w, h = page.get("w", 595.0), page.get("h", 842.0)
        self.paper = QComboBox()
        self.paper.addItems(list(PAPER) + ["Custom"])
        self.orient = QComboBox()
        self.orient.addItems(["Portrait", "Landscape"])
        short, long_ = min(w, h), max(w, h)
        name = next((n for n, (pw, ph) in PAPER.items() if abs(pw - short) < 3 and abs(ph - long_) < 3), "Custom")
        self.paper.setCurrentText(name)
        self.orient.setCurrentIndex(1 if w > h else 0)
        self.cw = _spin(100, 3000, 1.0, " pt")
        self.ch = _spin(100, 3000, 1.0, " pt")
        self.cw.setValue(short)
        self.ch.setValue(long_)
        self.margins = {}
        for key, label in (("mt", "Top margin"), ("mb", "Bottom margin"), ("ml", "Left margin"), ("mr", "Right margin")):
            s = _spin(0, 20, 0.1, " cm")
            s.setValue(round(page.get(key, 72.0) / CM, 2))
            self.margins[key] = s
        fl.addRow("Paper", self.paper)
        fl.addRow("Orientation", self.orient)
        fl.addRow("  Custom width", self.cw)
        fl.addRow("  Custom height", self.ch)
        for key in ("mt", "mb", "ml", "mr"):
            fl.addRow({"mt": "Top margin", "mb": "Bottom margin", "ml": "Left margin", "mr": "Right margin"}[key], self.margins[key])
        self.paper.currentIndexChanged.connect(self._toggle)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        fl.addRow(bb)
        self._toggle()

    def _toggle(self):
        custom = self.paper.currentText() == "Custom"
        self.cw.setEnabled(custom)
        self.ch.setEnabled(custom)

    def result_page(self, old):
        name = self.paper.currentText()
        short, long_ = (self.cw.value(), self.ch.value()) if name == "Custom" else PAPER[name]
        if short > long_:
            short, long_ = long_, short
        w, h = (long_, short) if self.orient.currentIndex() == 1 else (short, long_)
        page = dict(old)
        page.update({"w": w, "h": h})
        for key, s in self.margins.items():
            page[key] = round(s.value() * CM, 1)
        return page


# ------------------------------------------------------------------ header and footer
NUMBER_FORMATS = ["1", "Page 1", "Page 1 of N"]
POSITIONS = ["None", "Top left", "Top centre", "Top right", "Bottom left", "Bottom centre", "Bottom right"]
ALIGNS = [("Left", ""), ("Centre", "center"), ("Right", "right")]


def _number_runs(fmt_idx):
    if fmt_idx == 0:
        return [Run("1", field="PAGE")]
    if fmt_idx == 1:
        return [Run("Page "), Run("1", field="PAGE")]
    return [Run("Page "), Run("1", field="PAGE"), Run(" of "), Run("1", field="NUMPAGES")]


def build_header_footer(header_text, header_align, footer_text, footer_align, number_pos, number_fmt):
    """-> (header paragraphs, footer paragraphs)."""
    header, footer = [], []
    if header_text.strip():
        header.append(Para([Run(header_text.strip())], "p", 1, False, header_align, fmt={"before": 0.0, "after": 0.0}))
    if footer_text.strip():
        footer.append(Para([Run(footer_text.strip())], "p", 1, False, footer_align, fmt={"before": 0.0, "after": 0.0}))
    if number_pos > 0:
        zone = header if number_pos <= 3 else footer
        align = ["", "center", "right"][(number_pos - 1) % 3]
        zone.append(Para(_number_runs(number_fmt), "p", 1, False, align, fmt={"before": 0.0, "after": 0.0}))
    return header, footer


def parse_header_footer(header, footer):
    """Best-effort reverse of `build_header_footer` for the dialog: (htext, halign, ftext, falign, pos, fmt)."""
    htext, halign, ftext, falign, pos, nfmt = "", "", "", "", 0, 1
    for zone, paras in (("h", header), ("f", footer)):
        for p in paras:
            has_field = any(r.field for r in p.runs)
            text = "".join(r.text for r in p.runs).strip()
            if has_field and pos == 0:
                pos = (0 if zone == "h" else 3) + {"": 1, "center": 2, "right": 3}.get(p.align, 1)
                nfmt = 2 if any(r.field == "NUMPAGES" for r in p.runs) else (1 if text.lower().startswith("page") else 0)
            elif not has_field and text:
                if zone == "h" and not htext:
                    htext, halign = text, p.align
                elif zone == "f" and not ftext:
                    ftext, falign = text, p.align
    return htext, halign, ftext, falign, pos, nfmt


class HeaderFooterDialog(QDialog):
    def __init__(self, header, footer, first_blank, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Header, footer and page numbers")
        v = QVBoxLayout(self)
        fl = QFormLayout()
        v.addLayout(fl)
        htext, halign, ftext, falign, pos, nfmt = parse_header_footer(header, footer)
        self.htext, self.ftext = QLineEdit(htext), QLineEdit(ftext)
        self.halign, self.falign = QComboBox(), QComboBox()
        for box, cur in ((self.halign, halign), (self.falign, falign)):
            for text, _v in ALIGNS:
                box.addItem(text)
            box.setCurrentIndex(next(i for i, (_t, val) in enumerate(ALIGNS) if val == cur) if cur in [a for _t, a in ALIGNS] else 0)
        self.pos = QComboBox()
        self.pos.addItems(POSITIONS)
        self.pos.setCurrentIndex(pos)
        self.nfmt = QComboBox()
        self.nfmt.addItems(NUMBER_FORMATS)
        self.nfmt.setCurrentIndex(nfmt)
        self.first = QCheckBox("No header or footer on the first page")
        self.first.setChecked(bool(first_blank))
        fl.addRow("Header text", self.htext)
        fl.addRow("  aligned", self.halign)
        fl.addRow("Footer text", self.ftext)
        fl.addRow("  aligned", self.falign)
        fl.addRow("Page numbers", self.pos)
        fl.addRow("  look", self.nfmt)
        v.addWidget(self.first)
        note = QLabel("Headers, footers and page numbers appear on every page of the saved Word, OpenDocument, RTF or PDF file "
                      "(\"no header on the first page\" works in Word, RTF and PDF). The editing window does not show them.")
        note.setWordWrap(True)
        note.setObjectName("sub")
        v.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def result(self):
        h, f = build_header_footer(self.htext.text(), ALIGNS[self.halign.currentIndex()][1], self.ftext.text(),
                                   ALIGNS[self.falign.currentIndex()][1], self.pos.currentIndex(), self.nfmt.currentIndex())
        return h, f, self.first.isChecked()
