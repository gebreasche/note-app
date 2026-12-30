"""The Font and Paragraph dialogs of the new Editor (the corner launchers of the Home groups)."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFontComboBox, QFormLayout,
                               QGridLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout)

STYLES = ["Regular", "Italic", "Bold", "Bold Italic"]
EFFECTS = [("strike", "Strikethrough"), ("superscript", "Superscript"), ("subscript", "Subscript"), ("smallcaps", "Small caps"),
           ("allcaps", "All caps"), ("outline", "Outline"), ("shadow", "Shadow")]
LINE_MODES = [("Single", 1.0), ("1.5 lines", 1.5), ("Double", 2.0), ("Multiple", None)]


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
        hit = next((i for i, m in enumerate(LINE_MODES) if m[1] and abs(m[1] - ratio) < 0.02), 3)
        self.line.setCurrentIndex(hit)
        self.at.setValue(ratio)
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
        f.addRow("Multiple", self.at)
        b = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        b.accepted.connect(self.accept)
        b.rejected.connect(self.reject)
        f.addRow(b)

    def _mode(self):
        v = LINE_MODES[self.line.currentIndex()][1]
        self.at.setEnabled(v is None)
        if v:
            self.at.setValue(v)

    def values(self):
        by = self.by.value() * (0, 1, -1)[self.special.currentIndex()]
        return {"align": ["left", "center", "right", "justify"][self.align.currentIndex()], "left": self.left.value(),
                "right": self.right.value(), "first": by, "before": self.before.value(), "after": self.after.value(), "line": self.at.value()}
