"""Tools page "Compare files": see what was added, removed or changed between two documents."""
from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QFileDialog, QFrame, QHBoxLayout, QPushButton, QTextBrowser, QVBoxLayout, QWidget)

from . import compare as cp
from .books import BOOK_FILTER
from .tools_gui import card, label
from .widgets import ElidedLabel, FlowLayout, reveal, run_bg


class ComparePage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.paths = ["", ""]
        self.result = None
        self._last = ""
        self._gen = 0                      # bumped whenever a file is removed, so a late result is ignored
        self.x_btns = []
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)
        v.addWidget(label("Pick two versions of a document (any format: Word, PDF, EPUB, ODT, text…). You'll see every "
                          "paragraph and word that was added, removed or changed. You can drag two files onto the window.", "sub", True))
        box = card()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(12, 10, 12, 10)
        self.names = []
        for k, title in enumerate(("Original", "Changed")):
            row = QHBoxLayout()
            row.addWidget(label(title, "sub"))
            lab = ElidedLabel("No file chosen")
            self.names.append(lab)
            row.addWidget(lab, 1)
            b = QPushButton("Choose…")
            b.clicked.connect(lambda _=False, i=k: self.choose(i))
            x = QPushButton("✕")
            x.setFixedWidth(40)
            x.setToolTip("Remove this file from the comparison. The original file is not touched.")
            x.setEnabled(False)
            x.clicked.connect(lambda _=False, i=k: self.clear_slot(i))
            self.x_btns.append(x)
            row.addWidget(b)
            row.addWidget(x)
            bl.addLayout(row)
        opts = FlowLayout()
        self.ic = QCheckBox("Ignore capital letters")
        self.isp = QCheckBox("Ignore extra spaces")
        self.isp.setChecked(True)
        self.only = QCheckBox("Show only the changes")
        self.only.setChecked(True)
        for c in (self.ic, self.isp, self.only):
            opts.addWidget(c)
            c.toggled.connect(lambda _=False: self._rerender() if c is self.only else self.run())
        opts.addStretch(1)
        swap = QPushButton("⇄ Swap")
        swap.clicked.connect(self.swap)
        self.go = QPushButton("Compare")
        self.go.setObjectName("primary")
        self.go.clicked.connect(self.run)
        opts.addWidget(swap)
        opts.addWidget(self.go)
        bl.addLayout(opts)
        v.addWidget(box)
        self.view = QTextBrowser()
        self.view.setStyleSheet("QTextBrowser { background: #ffffff; color: #1b1f1d; border: 1px solid #25382e; border-radius: 6px; }")
        v.addWidget(self.view, 1)
        row = QHBoxLayout()
        self.info = ElidedLabel("")
        self.info.setObjectName("sub")
        row.addWidget(self.info, 1)
        self.save_btn = QPushButton("Save report…")
        self.save_btn.setToolTip("Save the comparison as a web page you can open or print")
        self.save_btn.clicked.connect(self.save_report)
        self.save_btn.setEnabled(False)
        row.addWidget(self.save_btn)
        v.addLayout(row)
        self.done = QFrame()
        dl = QHBoxLayout(self.done)
        dl.setContentsMargins(0, 0, 0, 0)
        self.done_text = ElidedLabel("")
        self.done_text.setObjectName("sub")
        show = QPushButton("Show in folder")
        show.clicked.connect(lambda: reveal(self._last) if self._last else None)
        dl.addWidget(self.done_text, 1)
        dl.addWidget(show)
        self.done.hide()
        v.addWidget(self.done)

    def choose(self, i):
        f, _ = QFileDialog.getOpenFileName(self, "Choose the " + ("original" if i == 0 else "changed") + " file", "", BOOK_FILTER)
        if f:
            self.set_path(i, f)
            if all(self.paths):
                self.run()

    def set_path(self, i, f):
        self.paths[i] = f
        self.names[i].setText(Path(f).name)
        self.x_btns[i].setEnabled(True)

    def clear_slot(self, i):
        """Remove one file; the comparison shown is no longer valid, so it goes too."""
        self._gen += 1
        self.paths[i] = ""
        self.names[i].setText("No file chosen")
        self.x_btns[i].setEnabled(False)
        self.result = None
        self.view.setHtml("")
        self.save_btn.setEnabled(False)
        self.done.hide()
        self.go.setEnabled(True)
        self.info.setText("Choose both files first." if any(self.paths) else "")

    def add_files(self, paths):
        paths = [p for p in paths if p][:2]
        if len(paths) == 1:
            self.set_path(0 if not self.paths[0] or self.paths[1] else 1, paths[0])
        elif len(paths) == 2:
            self.set_path(0, paths[0])
            self.set_path(1, paths[1])
        if all(self.paths):
            self.run()

    def swap(self):
        self.paths.reverse()
        for i in (0, 1):
            self.names[i].setText(Path(self.paths[i]).name if self.paths[i] else "No file chosen")
            self.x_btns[i].setEnabled(bool(self.paths[i]))
        if all(self.paths):
            self.run()

    def run(self):
        if not all(self.paths):
            self.info.setText("Choose both files first.")
            return
        a, b = list(self.paths), (self.ic.isChecked(), self.isp.isChecked())
        self.go.setEnabled(False)
        self.info.setText("Reading and comparing…")
        self.done.hide()

        def work():
            from . import docread
            da, db = docread.read_any(a[0]), docread.read_any(a[1])
            return cp.compare(da, db, ignore_case=b[0], ignore_space=b[1])

        gen = self._gen
        run_bg(work, lambda r: self._got(r) if gen == self._gen else None,
               lambda m: self._failed(m) if gen == self._gen else None)

    def _got(self, res):
        self.go.setEnabled(True)
        self.result = res
        self.save_btn.setEnabled(True)
        self.info.setText(cp.summary(res["stats"]))
        self._rerender()

    def _failed(self, msg):
        self.go.setEnabled(True)
        self.info.setText("⚠ " + msg)

    def _rerender(self):
        if self.result:
            self.view.setHtml(cp.to_html(self.result, Path(self.paths[0]).name, Path(self.paths[1]).name,
                                         only_changes=self.only.isChecked(), full=False))

    def save_report(self):
        if not self.result:
            return
        start = str(Path(self.paths[1]).with_name(Path(self.paths[1]).stem + " (comparison).html"))
        dest, _ = QFileDialog.getSaveFileName(self, "Save the report", start, "Web page (*.html)")
        if dest:
            html = cp.to_html(self.result, Path(self.paths[0]).name, Path(self.paths[1]).name, only_changes=self.only.isChecked())
            Path(dest).write_text(html, encoding="utf-8")
            self._last = dest
            self.done_text.setText(f"✓ Saved {Path(dest).name}")
            self.done.show()
