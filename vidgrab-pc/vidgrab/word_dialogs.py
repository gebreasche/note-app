"""The Font and Paragraph dialogs of the new Editor (the corner launchers of the Home groups)."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFontComboBox, QFormLayout,
                               QGridLayout, QGroupBox, QHBoxLayout, QLabel, QListWidget, QPushButton, QVBoxLayout)

STYLES = ["Regular", "Italic", "Bold", "Bold Italic"]
EFFECTS = [("strike", "Strikethrough"), ("superscript", "Superscript"), ("subscript", "Subscript"), ("smallcaps", "Small caps"),
           ("allcaps", "All caps"), ("outline", "Outline"), ("shadow", "Shadow")]
LINE_MODES = [("Single", 1.0), ("1.5 lines", 1.5), ("Double", 2.0), ("Multiple", None), ("At least", None), ("Exactly", None)]


class FontDialog(QDialog):
    def __init__(self, parent, now):
        super().__init__(parent)
        self.setWindowTitle("Font")
        self.color = now.get("color", "")
        v = QVBoxLayout(self)
        f = QFormLayout()
        self.family = QFontComboBox()
        self.family.setCurrentFont(QFont(now["font"]))
        self.style = QComboBox()
        self.style.addItems(STYLES)
        self.style.setCurrentIndex((2 if now["bold"] else 0) + (1 if now["italic"] else 0))
        self.size = QDoubleSpinBox()
        self.size.setRange(1, 400)
        self.size.setDecimals(1)
        self.size.setValue(now["size"])
        self.underline = QCheckBox("Underline")
        self.underline.setChecked(now["underline"])
        self.pick = QPushButton("Font color…")
        self.pick.clicked.connect(self._pick)
        f.addRow("Font", self.family)
        f.addRow("Font style", self.style)
        f.addRow("Size", self.size)
        f.addRow(self.underline)
        f.addRow(self.pick)
        v.addLayout(f)
        box = QGroupBox("Effects")
        g = QGridLayout(box)
        self.fx = {}
        for i, (k, label) in enumerate(EFFECTS):
            c = QCheckBox(label)
            c.setChecked(bool(now.get(k)))
            self.fx[k] = c
            g.addWidget(c, i // 2, i % 2)
        v.addWidget(box)
        self.preview = QLabel("AaBbCc  Preview")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(48)
        self.preview.setStyleSheet("background:#ffffff;color:#111111;border:1px solid #888;")
        v.addWidget(self.preview)
        for w in (self.family, self.style):
            (w.currentFontChanged if w is self.family else w.currentIndexChanged).connect(self._preview)
        self.size.valueChanged.connect(self._preview)
        self._preview()
        b = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        b.accepted.connect(self.accept)
        b.rejected.connect(self.reject)
        v.addWidget(b)

    def _pick(self):
        c = QColorDialog.getColor(QColor(self.color or "#000000"), self, "Font color")
        if c.isValid():
            self.color = c.name()
            self._preview()

    def _preview(self, *_):
        f = QFont(self.family.currentFont())
        f.setBold(self.style.currentIndex() >= 2)
        f.setItalic(self.style.currentIndex() % 2 == 1)
        f.setPointSizeF(min(24.0, self.size.value()))
        self.preview.setFont(f)
        self.preview.setStyleSheet(f"background:#ffffff;color:{self.color or '#111111'};border:1px solid #888;")

    def values(self):
        i = self.style.currentIndex()
        out = {"font": self.family.currentFont().family(), "bold": i >= 2, "italic": i % 2 == 1, "size": self.size.value(),
               "underline": self.underline.isChecked(), "color": self.color}
        out.update({k: c.isChecked() for k, c in self.fx.items()})
        return out


class ParagraphDialog(QDialog):
    def __init__(self, parent, now):
        super().__init__(parent)
        self.setWindowTitle("Paragraph")
        f = QFormLayout(self)
        self.align = QComboBox()
        self.align.addItems(["Left", "Centered", "Right", "Justified"])
        self.align.setCurrentIndex(["left", "center", "right", "justify"].index(now["align"]))
        self.left, self.right, self.by = QDoubleSpinBox(), QDoubleSpinBox(), QDoubleSpinBox()
        for s in (self.left, self.right, self.by):
            s.setRange(0, 30)
            s.setDecimals(2)
            s.setSingleStep(0.25)
            s.setSuffix(" cm")
        self.left.setValue(now["left"])
        self.right.setValue(now["right"])
        self.special = QComboBox()
        self.special.addItems(["(none)", "First line", "Hanging"])
        first = now["first"] - now["left"]
        self.special.setCurrentIndex(1 if first > 0.01 else 2 if first < -0.01 else 0)
        self.by.setValue(abs(first))
        self.before, self.after = QDoubleSpinBox(), QDoubleSpinBox()
        for s in (self.before, self.after):
            s.setRange(0, 600)
            s.setSuffix(" pt")
        self.before.setValue(now["before"])
        self.after.setValue(now["after"])
        self.line = QComboBox()
        self.line.addItems([m[0] for m in LINE_MODES])
        self.at = QDoubleSpinBox()
        self.at.setRange(0.5, 10)
        self.at.setSingleStep(0.05)
        ratio = now["line"]
        self._pt = now.get("line_pt", 12.0)
        kind = now.get("line_kind", "multiple")
        hit = next((i for i, m in enumerate(LINE_MODES) if m[1] and abs(m[1] - ratio) < 0.02), 3)
        if kind != "multiple":
            hit = 4 if kind == "atleast" else 5
        self.line.setCurrentIndex(hit)
        self.at.setValue(ratio)
        self.tabs = list(now.get("tabs", []))
        self.tabs_btn = QPushButton("Tabs…")
        self.tabs_btn.clicked.connect(self._tabs)
        self.line.currentIndexChanged.connect(self._mode)
        self._mode()
        f.addRow("Alignment", self.align)
        f.addRow("Left indent", self.left)
        f.addRow("Right indent", self.right)
        row = QHBoxLayout()
        row.addWidget(self.special)
        row.addWidget(self.by)
        f.addRow("Special", row)
        f.addRow("Spacing before", self.before)
        f.addRow("Spacing after", self.after)
        f.addRow("Line spacing", self.line)
        f.addRow("At", self.at)
        f.addRow(self.tabs_btn)
        b = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        b.accepted.connect(self.accept)
        b.rejected.connect(self.reject)
        f.addRow(b)

    def _mode(self):
        i = self.line.currentIndex()
        v = LINE_MODES[i][1]
        self.at.setEnabled(v is None)
        if i >= 4:
            self.at.setRange(1, 1000)
            self.at.setDecimals(1)
            self.at.setSingleStep(1)
            self.at.setSuffix(" pt")
            self.at.setValue(self._pt)
        else:
            self._pt = self.at.value() if self.at.suffix() == " pt" else self._pt
            self.at.setSuffix("")
            self.at.setDecimals(2)
            self.at.setSingleStep(0.05)
            self.at.setRange(0.5, 10)
            if v:
                self.at.setValue(v)

    def _tabs(self):
        d = TabsDialog(self, self.tabs)
        if d.exec():
            self.tabs = d.stops()

    def values(self):
        by = self.by.value() * (0, 1, -1)[self.special.currentIndex()]
        return {"align": ["left", "center", "right", "justify"][self.align.currentIndex()], "left": self.left.value(),
                "right": self.right.value(), "first": by, "before": self.before.value(), "after": self.after.value(),
                "line": self.at.value() if self.line.currentIndex() < 4 else 1.0,
                "line_kind": ("multiple", "multiple", "multiple", "multiple", "atleast", "exact")[self.line.currentIndex()],
                "line_pt": self.at.value(), "tabs": self.tabs}


class TabsDialog(QDialog):
    """Tab stops of a paragraph: position (cm), alignment, leader."""
    ALIGN = ["left", "center", "right", "decimal"]
    LEADER = ["", "dot", "hyphen", "underscore"]

    def __init__(self, parent, stops):
        super().__init__(parent)
        self.setWindowTitle("Tabs")
        self._stops = [(round(float(p), 1), a, l) for p, a, l in stops]
        v = QVBoxLayout(self)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._pick)
        v.addWidget(self.list)
        f = QFormLayout()
        self.pos = QDoubleSpinBox()
        self.pos.setRange(0.1, 60)
        self.pos.setDecimals(2)
        self.pos.setSingleStep(0.25)
        self.pos.setSuffix(" cm")
        self.align = QComboBox()
        self.align.addItems(["Left", "Center", "Right", "Decimal"])
        self.leader = QComboBox()
        self.leader.addItems(["None", "Dots ……", "Hyphens ----", "Underscore ____"])
        f.addRow("Tab stop position", self.pos)
        f.addRow("Alignment", self.align)
        f.addRow("Leader", self.leader)
        v.addLayout(f)
        row = QHBoxLayout()
        for text, fn in (("Set", self._set), ("Clear", self._clear), ("Clear All", self._clear_all)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        v.addWidget(box)
        self._fill()

    def _fill(self):
        self._stops.sort()
        self.list.clear()
        for p, a, l in self._stops:
            self.list.addItem(f"{p / 72 * 2.54:.2f} cm — {a}" + (f", {l} leader" if l else ""))

    def _pick(self, r):
        if 0 <= r < len(self._stops):
            p, a, l = self._stops[r]
            self.pos.setValue(p / 72 * 2.54)
            self.align.setCurrentIndex(self.ALIGN.index(a) if a in self.ALIGN else 0)
            self.leader.setCurrentIndex(self.LEADER.index(l) if l in self.LEADER else 0)

    def _set(self):
        pt = round(self.pos.value() / 2.54 * 72, 1)
        self._stops = [s for s in self._stops if abs(s[0] - pt) > 0.5]
        self._stops.append((pt, self.ALIGN[self.align.currentIndex()], self.LEADER[self.leader.currentIndex()]))
        self._fill()

    def _clear(self):
        r = self.list.currentRow()
        if 0 <= r < len(self._stops):
            del self._stops[r]
            self._fill()

    def _clear_all(self):
        self._stops = []
        self._fill()

    def stops(self):
        return list(self._stops)
