"""What the Layout tab does: page size, orientation, margins, paragraph indents and spacing, breaks."""
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QRadioButton,
                               QTabWidget, QVBoxLayout, QWidget)

from .word_layout import SIZES

CUSTOM = "Custom size"


def size_name(w, h):
    """The name of the paper that matches w x h cm (either way round), else "" (custom)."""
    a, b = sorted((w, h))
    for name, sw, sh in SIZES:
        if abs(a - min(sw, sh)) < 0.06 and abs(b - max(sw, sh)) < 0.06:
            return name
    return ""


class PageSetupDialog(QDialog):
    def __init__(self, parent, size_cm, margins_cm, tab=0):
        super().__init__(parent)
        self.setWindowTitle("Page Setup")
        v = QVBoxLayout(self)
        tabs = QTabWidget()
        v.addWidget(tabs)
        # margins
        mw, form = QWidget(), QFormLayout()
        mw.setLayout(form)
        self.m = {}
        l, r, t, b = margins_cm
        for key, name, val in (("top", "Top", t), ("bottom", "Bottom", b), ("left", "Left", l), ("right", "Right", r)):
            sp = QDoubleSpinBox()
            sp.setRange(0.0, 20.0)
            sp.setDecimals(2)
            sp.setSuffix(" cm")
            sp.setValue(val)
            self.m[key] = sp
            form.addRow(name, sp)
        self.portrait, self.landscape = QRadioButton("Portrait"), QRadioButton("Landscape")
        (self.portrait if size_cm[0] <= size_cm[1] else self.landscape).setChecked(True)
        row = QHBoxLayout()
        row.addWidget(self.portrait)
        row.addWidget(self.landscape)
        form.addRow("Orientation", row)
        tabs.addTab(mw, "Margins")
        # paper
        pw, pform = QWidget(), QFormLayout()
        pw.setLayout(pform)
        self.paper = QComboBox()
        self.paper.addItems([n for n, _w, _h in SIZES] + [CUSTOM])
        self.w, self.h = QDoubleSpinBox(), QDoubleSpinBox()
        for sp in (self.w, self.h):
            sp.setRange(2.0, 120.0)
            sp.setSuffix(" cm")
            sp.setDecimals(2)
        lo, hi = sorted(size_cm)
        self.w.setValue(lo)
        self.h.setValue(hi)
        name = size_name(*size_cm)
        self.paper.setCurrentText(name or CUSTOM)
        self.paper.currentTextChanged.connect(self._paper)
        pform.addRow("Paper size", self.paper)
        pform.addRow("Width", self.w)
        pform.addRow("Height", self.h)
        tabs.addTab(pw, "Paper")
        tabs.setCurrentIndex(tab)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        v.addWidget(box)

    def _paper(self, name):
        for n, w, h in SIZES:
            if n == name:
                self.w.setValue(min(w, h))
                self.h.setValue(max(w, h))

    def values(self):
        w, h = self.w.value(), self.h.value()
        size = (h, w) if self.landscape.isChecked() else (w, h)
        m = self.m
        return size, (m["left"].value(), m["right"].value(), m["top"].value(), m["bottom"].value())


class LayoutActions:
    def _page_changed(self):
        self.page_setup_changed.emit()

    def cmd_margins(self, v):
        self.set_margins((v["left"], v["right"], v["top"], v["bottom"]))
        self._page_changed()

    def cmd_paper_size(self, v):
        w, h = v["w"], v["h"]
        cw, ch = self.size_cm
        self.set_size_cm((max(w, h), min(w, h)) if cw > ch else (min(w, h), max(w, h)))
        self._page_changed()

    def cmd_orientation(self, o):
        w, h = self.size_cm
        want_land = o == "landscape"
        if (w > h) == want_land:
            return
        l, r, t, b = self.margins_cm
        # Word turns the margins with the page: the old top becomes the left
        self.margins_cm = (t, b, r, l) if want_land else (b, t, l, r)
        self.set_size_cm((h, w))
        self._page_changed()

    def _page_setup_dialog(self, tab=0):
        d = PageSetupDialog(self.window(), self.size_cm, self.margins_cm, tab)
        if d.exec():
            size, margins = d.values()
            self.margins_cm = tuple(margins)
            self.set_size_cm(size)
            self._page_changed()

    def cmd_margins_custom(self, _v=None):
        self._page_setup_dialog(0)

    def cmd_paper_more(self, _v=None):
        self._page_setup_dialog(1)

    def cmd_indent_left(self, cm):
        self.set_indent("left", float(cm))
        self.indent_done()

    def cmd_indent_right(self, cm):
        self.set_indent("right", float(cm))
        self.indent_done()

    def cmd_columns(self, v):
        n = {"one": 1, "two": 2, "three": 3}.get(v)
        if n is None:
            self.notice.emit("Columns of different widths (Left, Right) are not available yet.")
            return
        self.set_columns(n, self.meta.get("page_extra", {}).get("colgap", 36.0), self.meta.get("page_extra", {}).get("colline", False))

    def cmd_columns_more(self, _v=None):
        from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QSpinBox
        e = self.meta.get("page_extra", {})
        d = QDialog(self.window())
        d.setWindowTitle("Columns")
        f = QFormLayout(d)
        n = QSpinBox()
        n.setRange(1, 4)
        n.setValue(self.ncols())
        gap = QDoubleSpinBox()
        gap.setRange(0.2, 5.0)
        gap.setSingleStep(0.1)
        gap.setSuffix(" cm")
        gap.setValue(float(e.get("colgap", 36.0)) / 72 * 2.54)
        line = QCheckBox("Line between")
        line.setChecked(bool(e.get("colline")))
        f.addRow("Number of columns", n)
        f.addRow("Spacing", gap)
        f.addRow(line)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(d.accept)
        box.rejected.connect(d.reject)
        f.addRow(box)
        if d.exec():
            self.set_columns(n.value(), gap.value() / 2.54 * 72, line.isChecked())

    def cmd_break(self, kind):
        if kind == "page":
            self.cmd_page_break()
        elif kind in ("next", "even", "odd", "continuous"):
            from .editor_bridge import insert_page_break
            self._leave_table()
            insert_page_break(self.doc, self.cur, kind)
        else:
            self.unhandled.emit("break", {"column": "Column break", "wrap": "Text wrapping break"}.get(kind, kind))

    def para_spacing_state(self):
        """(left, right, before, after) of the paragraph at the caret: indents in cm, spacing in points."""
        from .word_frame import CM_PX
        bf = self.cur.blockFormat()
        return (bf.leftMargin() / CM_PX, bf.rightMargin() / CM_PX, bf.topMargin() * 72 / 96, bf.bottomMargin() * 72 / 96)
