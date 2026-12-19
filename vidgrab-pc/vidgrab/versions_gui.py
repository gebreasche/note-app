"""The "Versions" window of the editor: restore an earlier copy, compare it with the current text, or save a named version."""
import time
from pathlib import Path

from PySide6.QtWidgets import (QDialog, QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QTextBrowser, QVBoxLayout)

from . import compare as cp


def fmt_time(t):
    return time.strftime("%d %b %Y, %H:%M", time.localtime(t))


class VersionsDialog(QDialog):
    def __init__(self, page, parent=None):
        super().__init__(parent or page)
        self.page = page
        self.setWindowTitle("Versions of " + Path(page.path).name)
        self.resize(760, 520)
        v = QVBoxLayout(self)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        v.addWidget(self.note)
        row = QHBoxLayout()
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._enable)
        row.addWidget(self.list, 1)
        col = QVBoxLayout()
        self.btns = {}
        for key, text, fn in (("restore", "Restore into the editor", self.restore), ("compare", "Compare with the current text", self.compare),
                              ("delete", "Delete this version", self.delete)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, f=fn: f())
            col.addWidget(b)
            self.btns[key] = b
        col.addStretch(1)
        b = QPushButton("Save a version now…")
        b.clicked.connect(self.save_now)
        col.addWidget(b)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        col.addWidget(close)
        row.addLayout(col)
        v.addLayout(row, 1)
        self.view = QTextBrowser()
        self.view.setStyleSheet("QTextBrowser { background: #ffffff; color: #1b1f1d; }")
        self.view.hide()
        v.addWidget(self.view, 2)
        self.refresh()

    def refresh(self):
        self.items = self.page.versions.list(self.page.path)
        self.list.clear()
        for i in self.items:
            self.list.addItem(QListWidgetItem(f"{fmt_time(i['time'])}  ·  {i['label'] or 'Saved'}  ·  {i['size'] / 1024:.0f} KB  ·  .{i['ext']}"))
        incog = not self.page.versions.persist_fn()
        self.note.setText(("Incognito is on: versions are kept only until you close VidGrab. " if incog else
                           "Versions are kept on this computer (the latest 30). ") +
                          "A version is stored each time you save, and the original is kept the first time you replace it."
                          if self.items else "No versions yet. One is stored each time you save, or use “Save a version now”.")
        if self.items:
            self.list.setCurrentRow(0)
        self._enable()

    def _current(self):
        r = self.list.currentRow()
        return self.items[r] if 0 <= r < len(self.items) else None

    def _enable(self, *_):
        for b in self.btns.values():
            b.setEnabled(self._current() is not None)

    def _doc_of(self, item):
        from . import docread
        return docread.read_any(str(self.page.versions.file_for(self.page.path, item["id"])))

    def restore(self):
        it = self._current()
        if not it:
            return
        if QMessageBox.question(self, "Restore", "Put this version into the editor? Your current text is kept as a version first.") != QMessageBox.Yes:
            return
        try:
            doc = self._doc_of(it)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Restore", str(e))
            return
        self.page.snapshot("Before restoring")
        self.page.replace_content(doc)
        self.accept()

    def compare(self):
        it = self._current()
        if not it:
            return
        try:
            old = self._doc_of(it)
            res = cp.compare(old, self.page.current_doc())
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Compare", str(e))
            return
        self.view.setHtml(cp.to_html(res, fmt_time(it["time"]), "Current text", full=False))
        self.view.show()

    def delete(self):
        it = self._current()
        if it:
            self.page.versions.delete(self.page.path, it["id"])
            self.refresh()

    def save_now(self):
        label, ok = QInputDialog.getText(self, "Save a version", "Name for this version (optional):")
        if ok:
            self.page.snapshot(label.strip() or "Saved by you")
            self.refresh()
