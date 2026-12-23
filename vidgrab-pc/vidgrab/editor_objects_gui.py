"""Dialogs for equations, shapes and charts (each shows a live preview)."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

from . import editor_objects as eo


class ObjectDialog(QDialog):
    kind = ""

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.lay = QVBoxLayout(self)
        self.preview = QLabel("")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(120)
        self.preview.setStyleSheet("background: white; border: 1px solid #888;")
        self.err = QLabel("")
        self.err.setStyleSheet("color: #c62828;")
        self.err.setWordWrap(True)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(350)
        self._timer.timeout.connect(self.refresh)
        self.ok_ready = False
        self.bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.bb.accepted.connect(self.accept)
        self.bb.rejected.connect(self.reject)

    def finish_layout(self):
        sc = QScrollArea()
        sc.setWidget(self.preview)
        sc.setWidgetResizable(True)
        sc.setMinimumHeight(150)
        self.lay.addWidget(sc, 1)
        self.lay.addWidget(self.err)
        self.lay.addWidget(self.bb)
        self.refresh()

    def changed(self, *_):
        self._timer.start()

    def spec(self):
        return {}

    def refresh(self):
        try:
            data, _w, _h = eo.render(self.kind, self.spec())
        except Exception as e:                           # bad formula or data: say so, keep the dialog open
            self.err.setText(str(e).splitlines()[0][:200] if str(e) else "Cannot draw this.")
            self.ok_ready = False
            self.bb.button(QDialogButtonBox.Ok).setEnabled(False)
            return
        pm = QPixmap()
        pm.loadFromData(data)
        if pm.width() > 640:
            pm = pm.scaledToWidth(640, Qt.SmoothTransformation)
        elif pm.width() > 0:
            pm = pm.scaledToWidth(min(pm.width(), 640) if self.kind != "equation" else pm.width(), Qt.SmoothTransformation)
        self.preview.setPixmap(pm)
        self.err.setText("")
        self.ok_ready = True
        self.bb.button(QDialogButtonBox.Ok).setEnabled(True)


class EquationDialog(ObjectDialog):
    kind = "equation"

    def __init__(self, spec=None, parent=None):
        super().__init__("Equation", parent)
        spec = spec or {}
        self.tex = QPlainTextEdit(spec.get("tex", r"x = \frac{-b \pm \sqrt{b^2 - 4ac}}{2a}"))
        self.tex.setMaximumHeight(70)
        self.tex.textChanged.connect(self.changed)
        self.lay.addWidget(QLabel("Formula (TeX style). Click a button to add a piece:"))
        grid = QGridLayout()
        for k, (label, snip) in enumerate(eo.EQ_SNIPPETS):
            b = QPushButton(label)
            b.setFixedWidth(46)
            b.setToolTip(snip)
            b.clicked.connect(lambda _=False, s=snip: self.tex.insertPlainText(s))
            grid.addWidget(b, k // 10, k % 10)
        self.lay.addLayout(grid)
        self.lay.addWidget(self.tex)
        row = QHBoxLayout()
        row.addWidget(QLabel("Size"))
        self.size = QSpinBox()
        self.size.setRange(8, 60)
        self.size.setValue(int(spec.get("size", 16)))
        self.size.valueChanged.connect(self.changed)
        row.addWidget(self.size)
        row.addStretch(1)
        self.lay.addLayout(row)
        self.finish_layout()

    def spec(self):
        return {"tex": self.tex.toPlainText().strip(), "size": self.size.value()}


class ColourButton(QPushButton):
    def __init__(self, colour, allow_none=False, parent=None):
        super().__init__(parent)
        self.colour = colour
        self.allow_none = allow_none
        self.clicked.connect(self.pick)
        self.on_change = lambda: None
        self._paint()

    def _paint(self):
        self.setText(self.colour or "none")
        self.setStyleSheet(f"background: {self.colour}; color: {'#000' if not self.colour or QColor(self.colour).lightness() > 128 else '#fff'};"
                           if self.colour else "")

    def pick(self):
        c = QColorDialog.getColor(QColor(self.colour or "#ffffff"), self)
        if c.isValid():
            self.colour = c.name()
            self._paint()
            self.on_change()


class ShapeDialog(ObjectDialog):
    kind = "shape"

    def __init__(self, spec=None, parent=None):
        super().__init__("Shape", parent)
        s = spec or {}
        f = QFormLayout()
        self.shape = QComboBox()
        self.shape.addItems(eo.SHAPES)
        self.shape.setCurrentText(s.get("shape", "Rounded rectangle"))
        self.w = QSpinBox()
        self.w.setRange(8, 560)
        self.w.setValue(int(s.get("w", 200)))
        self.h = QSpinBox()
        self.h.setRange(8, 800)
        self.h.setValue(int(s.get("h", 110)))
        self.fill = ColourButton(s.get("fill", "#c8e6c9"))
        self.fill.on_change = self.changed
        self.outline = ColourButton(s.get("outline", "#1b5e20"))
        self.outline.on_change = self.changed
        self.line = QDoubleSpinBox()
        self.line.setRange(0, 20)
        self.line.setValue(float(s.get("line", 2)))
        self.text = QLineEdit(s.get("text", ""))
        self.tsize = QSpinBox()
        self.tsize.setRange(6, 72)
        self.tsize.setValue(int(s.get("tsize", 14)))
        self.tcolor = ColourButton(s.get("tcolor", "#000000"))
        self.tcolor.on_change = self.changed
        nofill = QCheckBox("No fill")
        nofill.setChecked(not s.get("fill", "#c8e6c9"))
        self.nofill = nofill
        for w in (self.shape,):
            w.currentTextChanged.connect(self.changed)
        for w in (self.w, self.h, self.tsize):
            w.valueChanged.connect(self.changed)
        self.line.valueChanged.connect(self.changed)
        self.text.textChanged.connect(self.changed)
        nofill.toggled.connect(self.changed)
        for label, w in (("Shape", self.shape), ("Width (px)", self.w), ("Height (px)", self.h), ("Fill", self.fill), ("", nofill),
                         ("Outline", self.outline), ("Outline width", self.line), ("Text inside", self.text),
                         ("Text size", self.tsize), ("Text colour", self.tcolor)):
            f.addRow(label, w)
        self.lay.addLayout(f)
        self.finish_layout()

    def spec(self):
        return {"shape": self.shape.currentText(), "w": self.w.value(), "h": self.h.value(),
                "fill": "" if self.nofill.isChecked() else self.fill.colour, "outline": self.outline.colour, "line": self.line.value(),
                "text": self.text.text(), "tsize": self.tsize.value(), "tcolor": self.tcolor.colour}


class ChartDialog(ObjectDialog):
    kind = "chart"

    def __init__(self, spec=None, parent=None):
        super().__init__("Chart", parent)
        s = spec or {"type": "Column", "title": "", "cats": ["A", "B", "C"], "series": [{"name": "Series 1", "values": [3, 5, 2]}]}
        f = QFormLayout()
        self.type = QComboBox()
        self.type.addItems(eo.CHARTS)
        self.type.setCurrentText(s.get("type", "Column"))
        self.type.currentTextChanged.connect(self.changed)
        self.title = QLineEdit(s.get("title", ""))
        self.xl = QLineEdit(s.get("xlabel", ""))
        self.yl = QLineEdit(s.get("ylabel", ""))
        for w in (self.title, self.xl, self.yl):
            w.textChanged.connect(self.changed)
        self.labels = QCheckBox("Show percentages on a pie chart")
        self.labels.setChecked(bool(s.get("labels")))
        self.labels.toggled.connect(self.changed)
        f.addRow("Type", self.type)
        f.addRow("Title", self.title)
        f.addRow("Horizontal axis title", self.xl)
        f.addRow("Vertical axis title", self.yl)
        f.addRow("", self.labels)
        self.lay.addLayout(f)
        self.lay.addWidget(QLabel("Data: the first column holds the names of the rows, the other columns are the series (type a name in the header)."))
        cats, series = s.get("cats", []), s.get("series", [])
        self.table = QTableWidget(max(1, len(cats)), 1 + max(1, len(series)))
        self.table.setHorizontalHeaderItem(0, QTableWidgetItem("Row name"))
        for j in range(max(1, len(series))):
            name = series[j].get("name", f"Series {j + 1}") if j < len(series) else f"Series {j + 1}"
            self.table.setHorizontalHeaderItem(j + 1, QTableWidgetItem(name))
        for i, c in enumerate(cats):
            self.table.setItem(i, 0, QTableWidgetItem(str(c)))
            for j, sr in enumerate(series):
                vals = sr.get("values", [])
                self.table.setItem(i, j + 1, QTableWidgetItem(str(vals[i]) if i < len(vals) else ""))
        self.table.itemChanged.connect(self.changed)
        self.table.horizontalHeader().sectionDoubleClicked.connect(self._rename)
        self.lay.addWidget(self.table)
        row = QHBoxLayout()
        for text, fn in (("Add row", self._add_row), ("Remove row", self._del_row), ("Add series", self._add_col), ("Remove series", self._del_col)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, f=fn: f())
            row.addWidget(b)
        self.lay.addLayout(row)
        self.finish_layout()

    def _rename(self, j):
        if j == 0:
            return
        from PySide6.QtWidgets import QInputDialog
        old = self.table.horizontalHeaderItem(j).text()
        name, ok = QInputDialog.getText(self, "Series name", "Name:", text=old)
        if ok and name.strip():
            self.table.setHorizontalHeaderItem(j, QTableWidgetItem(name.strip()))
            self.changed()

    def _add_row(self):
        self.table.insertRow(self.table.rowCount())
        self.changed()

    def _del_row(self):
        if self.table.rowCount() > 1:
            self.table.removeRow(self.table.currentRow() if self.table.currentRow() >= 0 else self.table.rowCount() - 1)
            self.changed()

    def _add_col(self):
        n = self.table.columnCount()
        self.table.insertColumn(n)
        self.table.setHorizontalHeaderItem(n, QTableWidgetItem(f"Series {n}"))
        self.changed()

    def _del_col(self):
        if self.table.columnCount() > 2:
            c = self.table.currentColumn()
            self.table.removeColumn(c if c >= 1 else self.table.columnCount() - 1)
            self.changed()

    def spec(self):
        cats, series = [], []
        rows, cols = self.table.rowCount(), self.table.columnCount()
        for i in range(rows):
            it = self.table.item(i, 0)
            cats.append(it.text() if it else "")
        for j in range(1, cols):
            vals = []
            for i in range(rows):
                it = self.table.item(i, j)
                t = (it.text() if it else "").strip().replace(",", "")
                try:
                    vals.append(float(t) if t else 0.0)
                except ValueError:
                    raise ValueError(f"“{t}” is not a number (row {i + 1}, column {j + 1}).")
            series.append({"name": self.table.horizontalHeaderItem(j).text(), "values": vals})
        return {"type": self.type.currentText(), "title": self.title.text(), "xlabel": self.xl.text(), "ylabel": self.yl.text(),
                "labels": self.labels.isChecked(), "cats": cats, "series": series}
