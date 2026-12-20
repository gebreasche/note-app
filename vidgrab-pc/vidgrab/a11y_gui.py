"""Accessibility check: a dialog for the editor and a Tools page for any file."""
from pathlib import Path

from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QInputDialog, QPushButton, QTextBrowser, QVBoxLayout, QWidget)

from . import a11y
from .books import BOOK_FILTER
from .tools_gui import close_button, label
from .widgets import ElidedLabel, run_bg

STYLE = "QTextBrowser { background: #ffffff; color: #1b1f1d; border: 1px solid #25382e; border-radius: 6px; }"


class AccessDialog(QDialog):
    def __init__(self, doc, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Accessibility check")
        self.resize(620, 480)
        v = QVBoxLayout(self)
        view = QTextBrowser()
        view.setStyleSheet(STYLE)
        self.issues = a11y.check_doc(doc)
        view.setHtml(a11y.to_html(self.issues, doc.title or "This document"))
        v.addWidget(view, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        b = QPushButton("Close")
        b.clicked.connect(self.accept)
        row.addWidget(b)
        v.addLayout(row)


class AccessPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.path = ""
        self.data = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)
        v.addWidget(label("Check a document for things that make it hard to read with a screen reader or with low vision: missing picture "
                          "descriptions, table headers, heading order, low contrast, scanned pages and more. It tells you how to fix each "
                          "one. For PDFs you can also set the title and language here.", "sub", True))
        row = QHBoxLayout()
        self.name = ElidedLabel("No file chosen")
        row.addWidget(self.name, 1)
        b = QPushButton("Choose file…")
        b.clicked.connect(self.choose)
        self.close_btn = close_button(self)
        row.addWidget(b)
        row.addWidget(self.close_btn)
        v.addLayout(row)
        self.view = QTextBrowser()
        self.view.setStyleSheet(STYLE)
        v.addWidget(self.view, 1)
        row = QHBoxLayout()
        self.info = ElidedLabel("")
        self.info.setObjectName("sub")
        row.addWidget(self.info, 1)
        self.fix_btn = QPushButton("Set PDF title / language…")
        self.fix_btn.clicked.connect(self.fix)
        self.fix_btn.setEnabled(False)
        row.addWidget(self.fix_btn)
        v.addLayout(row)

    def choose(self):
        f, _ = QFileDialog.getOpenFileName(self, "Choose a file to check", "", BOOK_FILTER)
        if f:
            self.add_files([f])

    def close_file(self):
        """Remove the file and its report from this page (the original is never touched)."""
        self.path, self.data = "", None
        self.name.setText("No file chosen")
        self.info.setText("")
        self.view.setHtml("")
        self.fix_btn.setEnabled(False)
        self.close_btn.setEnabled(False)

    def add_files(self, paths):
        if not paths:
            return
        self.path = paths[0]
        self.close_btn.setEnabled(True)
        self.name.setText(Path(self.path).name)
        self.info.setText("Checking…")
        self.fix_btn.setEnabled(False)
        p = self.path

        def work():
            if p.lower().endswith(".pdf"):
                from .pdfprotect import read_file
                data = read_file(p)[0]
                return data, a11y.check_pdf(data)
            from . import docread
            return None, a11y.check_doc(docread.read_any(p))

        def ok(res):
            if self.path != p:                          # the file was closed or replaced while it was being checked
                return
            self.data, issues = res
            self.view.setHtml(a11y.to_html(issues, Path(p).name))
            self.info.setText(a11y.summary(issues))
            self.fix_btn.setEnabled(self.data is not None)

        run_bg(work, ok, lambda m: (self.info.setText("Could not check this file: " + str(m)), self.view.setHtml("")))

    def fix(self):
        if self.data is None:
            return
        title, ok = QInputDialog.getText(self, "PDF title", "Title (leave empty to keep as is):")
        if not ok:
            return
        lang, ok = QInputDialog.getText(self, "PDF language", "Language code, e.g. en, am, fr (leave empty to keep as is):")
        if not ok:
            return
        src = Path(self.path)
        dest = str(src.with_name(src.stem + " accessible.pdf"))
        data = self.data

        def work():
            a11y.fix_pdf(data, dest, title, lang)
            return dest

        def done(d):
            self.info.setText("Saved a copy: " + Path(d).name)
            self.add_files([d])

        run_bg(work, done, lambda m: self.info.setText("Could not save: " + str(m)))
