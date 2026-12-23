"""Editor dialogs for references: contents, captions, cross-references, sources and citations."""
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QPushButton, QSpinBox, QVBoxLayout)

from . import editor_refs as er


class TocDialog(QDialog):
    def __init__(self, levels=3, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Table of contents")
        f = QFormLayout(self)
        self.levels = QSpinBox()
        self.levels.setRange(1, 9)
        self.levels.setValue(levels)
        f.addRow("Heading levels to show", self.levels)
        f.addRow(QLabel("Built from the headings (Heading 1, 2, 3 …). Use References ▸ Update fields after editing."))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)


class CaptionDialog(QDialog):
    def __init__(self, labels, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Insert caption")
        f = QFormLayout(self)
        self.label = QComboBox()
        self.label.setEditable(True)
        self.label.addItems(sorted(set(labels) | {"Figure", "Table", "Equation"}))
        self.text = QLineEdit()
        self.below = QComboBox()
        self.below.addItems(["Below the selected item", "Above the selected item"])
        f.addRow("Label", self.label)
        f.addRow("Caption text", self.text)
        f.addRow("Position", self.below)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def result_values(self):
        return self.label.currentText().strip() or "Figure", self.text.text().strip(), self.below.currentIndex() == 0


class CrossRefDialog(QDialog):
    def __init__(self, targets, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Cross-reference")
        self.targets = targets
        v = QVBoxLayout(self)
        v.addWidget(QLabel("Refer to a heading or a caption:"))
        self.list = QListWidget()
        for text, kind, _b in targets:
            self.list.addItem(f"{kind}: {text}")
        if targets:
            self.list.setCurrentRow(0)
        v.addWidget(self.list)
        self.page = QComboBox()
        self.page.addItems(["Insert its text (Figure 1, heading)", "Insert its page number"])
        v.addWidget(self.page)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def result_values(self):
        r = self.list.currentRow()
        return (self.targets[r][2] if r >= 0 else None), self.page.currentIndex() == 1


class SourceDialog(QDialog):
    def __init__(self, src=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Source")
        s = src or {}
        f = QFormLayout(self)
        self.f = {}
        for key, label, tip in (("author", "Authors", "Last, First; Last, First"), ("title", "Title", ""), ("year", "Year", ""),
                                ("publisher", "Publisher or journal", ""), ("url", "Web address", "")):
            e = QLineEdit(s.get(key, ""))
            e.setPlaceholderText(tip)
            self.f[key] = e
            f.addRow(label, e)
        self.type = QComboBox()
        self.type.addItems(er.SRC_TYPES)
        self.type.setCurrentText(s.get("type", "Book"))
        f.addRow("Type", self.type)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def result_values(self):
        d = {k: e.text().strip() for k, e in self.f.items()}
        d["type"] = self.type.currentText()
        return d


class SourcesDialog(QDialog):
    """The document's list of sources and the citation style."""
    def __init__(self, sources, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Sources")
        self.sources = [dict(s) for s in sources]
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Citation style"))
        self.style = QComboBox()
        self.style.addItems(er.STYLES)
        self.style.setCurrentText(er.style_of(self.sources))
        top.addWidget(self.style)
        top.addStretch(1)
        v.addLayout(top)
        self.list = QListWidget()
        v.addWidget(self.list)
        row = QHBoxLayout()
        for text, fn in (("Add…", self.add), ("Edit…", self.edit), ("Remove", self.remove)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, f=fn: f())
            row.addWidget(b)
        v.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self._fill()

    def _real(self):
        return er.real_sources(self.sources)

    def _fill(self):
        self.list.clear()
        for s in self._real():
            self.list.addItem(f"{s.get('author', '')} ({s.get('year', '')}) — {s.get('title', '')}")

    def _new_id(self):
        n = 1
        ids = {s.get("id") for s in self.sources}
        while f"s{n}" in ids:
            n += 1
        return f"s{n}"

    def add(self):
        d = SourceDialog(None, self)
        if d.exec():
            self.sources.append({"id": self._new_id(), **d.result_values()})
            self._fill()

    def edit(self):
        r = self.list.currentRow()
        if r < 0:
            return
        s = self._real()[r]
        d = SourceDialog(s, self)
        if d.exec():
            s.update(d.result_values())
            self._fill()

    def remove(self):
        r = self.list.currentRow()
        if r >= 0:
            self.sources.remove(self._real()[r])
            self._fill()

    def result_sources(self):
        er.set_style(self.sources, self.style.currentText())
        return self.sources
