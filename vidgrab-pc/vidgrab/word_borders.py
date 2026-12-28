"""Borders and Shading window (Home tab, Paragraph group)."""
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QPushButton,
                               QVBoxLayout)

WIDTHS = [0.25, 0.5, 0.75, 1.0, 1.5, 2.25, 3.0, 4.5, 6.0]


class BordersDialog(QDialog):
    def __init__(self, parent, refs):
        super().__init__(parent)
        self.setWindowTitle("Borders and Shading")
        bd = (refs or {}).get("bdr") or {}
        self.sides = {}
        v = QVBoxLayout(self)
        form = QFormLayout()
        for k, name in (("t", "Top"), ("b", "Bottom"), ("l", "Left"), ("r", "Right")):
            c = QCheckBox(name)
            c.setChecked(k in bd)
            self.sides[k] = c
            form.addRow(c)
        first = next(iter(bd.values()), (0.5, "#000000", 1.0))
        self.width = QComboBox()
        for w in WIDTHS:
            self.width.addItem(f"{w:g} pt", w)
        self.width.setCurrentIndex(min(range(len(WIDTHS)), key=lambda i: abs(WIDTHS[i] - first[0])))
        self.color = QColor(first[1])
        self.cbtn = QPushButton("Line colour…")
        self.cbtn.clicked.connect(lambda: self._pick("color"))
        self.shade = QColor((refs or {}).get("shade") or "#ffffff")
        self.has_shade = bool((refs or {}).get("shade"))
        self.sbtn = QPushButton("Shading colour…")
        self.sbtn.clicked.connect(lambda: self._pick("shade"))
        self.noshade = QCheckBox("No shading")
        self.noshade.setChecked(not self.has_shade)
        form.addRow("Width", self.width)
        form.addRow(self.cbtn)
        form.addRow(self.sbtn)
        form.addRow(self.noshade)
        v.addLayout(form)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        v.addWidget(box)

    def _pick(self, which):
        c = QColorDialog.getColor(getattr(self, which), self)
        if c.isValid():
            setattr(self, which, c)
            if which == "shade":
                self.noshade.setChecked(False)

    def result_values(self):
        line = (self.width.currentData(), self.color.name(), 1.0)
        bd = {k: line for k, c in self.sides.items() if c.isChecked()}
        return bd, ("" if self.noshade.isChecked() else self.shade.name())
