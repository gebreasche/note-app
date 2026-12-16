"""Search window for the whole library: type a word or phrase, see where it appears in every book."""
from html import escape
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QVBoxLayout, QWidget)

from .library_index import MARK_A, MARK_B, IndexJob, LibraryIndex, query_terms

PREF_KEY = "library_folders"


def _label(text):
    lb = QLabel(text)
    lb.setWordWrap(True)
    lb.setTextFormat(Qt.RichText)
    lb.setAttribute(Qt.WA_TransparentForMouseEvents)
    return lb


def snippet_html(s):
    return escape(s).replace(escape(MARK_A), "<b style='color:#22d37e'>").replace(escape(MARK_B), "</b>")


class LibrarySearch(QDialog):
    open_result = Signal(str, int, int, str)       # path, page (0-based), pages in the index, in-book term

    def __init__(self, reader):
        super().__init__(reader)
        self.reader = reader
        self.setWindowTitle("Search the whole library")
        self.resize(760, 640)
        self.index = LibraryIndex()
        self.job = IndexJob(self.index, self)
        self.job.progress.connect(self._progress)
        self.job.finished.connect(self._finished)
        self.results = []
        v = QVBoxLayout(self)
        row = QHBoxLayout()
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Word or phrase  (use “quotes” for an exact phrase)")
        self.edit.returnPressed.connect(self.run)
        self.go = QPushButton("Search")
        self.go.setObjectName("primary")
        self.go.clicked.connect(self.run)
        row.addWidget(self.edit, 1)
        row.addWidget(self.go)
        v.addLayout(row)
        self.status = _label("")
        v.addWidget(self.status)
        self.list = QListWidget()
        self.list.setSpacing(2)
        self.list.itemActivated.connect(self._activate)
        self.list.itemClicked.connect(self._activate)
        v.addWidget(self.list, 1)

        fr = QHBoxLayout()
        self.folders_label = _label("")
        self.add_btn = QPushButton("Add folder…")
        self.add_btn.clicked.connect(self.add_folder)
        self.rem_btn = QPushButton("Remove folders…")
        self.rem_btn.clicked.connect(self.remove_folders)
        self.ocr_btn = QPushButton("🔠 Recognise text in scans…")
        self.ocr_btn.setToolTip("Make the scanned books in these folders searchable")
        self.ocr_btn.clicked.connect(self.recognise_scans)
        self.upd_btn = QPushButton("Update now")
        self.upd_btn.clicked.connect(self.update_index)
        fr.addWidget(self.folders_label, 1)
        for b in (self.add_btn, self.rem_btn, self.ocr_btn, self.upd_btn):
            fr.addWidget(b)
        v.addLayout(fr)
        self.index_label = _label("")
        v.addWidget(self.index_label)
        self._show_folders()
        self._show_stats()

    # ------------------------------------------------------------ folders
    def folders(self):
        saved = self.reader.state.prefs.get(PREF_KEY)
        if isinstance(saved, list):
            return [f for f in saved if isinstance(f, str)]
        win = getattr(self.reader, "win", None)
        base = getattr(getattr(win, "settings", None), "folder", "") if win else ""
        return [base] if base and Path(base).is_dir() else []

    def set_folders(self, folders):
        self.reader.state.set_pref(PREF_KEY, list(folders))
        self._show_folders()

    def _show_folders(self):
        fs = self.folders()
        if not fs:
            self.folders_label.setText("No folders chosen yet. Add the folder(s) where your books are.")
        else:
            self.folders_label.setText("Searching: " + " · ".join(f"<b>{escape(Path(f).name or f)}</b>" for f in fs[:4]) +
                                       (f" and {len(fs) - 4} more" if len(fs) > 4 else "") + " (with sub-folders)")

    def add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Add a folder of books")
        if d and d not in self.folders():
            self.set_folders(self.folders() + [d])
            self.update_index()

    def remove_folders(self):
        fs = self.folders()
        if not fs:
            return
        from PySide6.QtWidgets import QInputDialog
        pick, ok = QInputDialog.getItem(self, "Remove a folder", "Stop searching this folder:", fs, 0, False)
        if ok and pick:
            self.set_folders([f for f in fs if f != pick])
            self.update_index()

    def recognise_scans(self):
        from .ocr import IMAGE_EXTS
        from .ocr_gui import BatchOcrDialog
        files = [p for p in self.index.textless() if Path(p).suffix.lower() in (".pdf", *IMAGE_EXTS) and Path(p).is_file()]
        if not files:
            QMessageBox.information(self, "Recognise text", "No scanned PDFs or pictures without text were found in the "
                                    "searched folders (they are listed after “Update now”).")
            return
        BatchOcrDialog(self, files).exec()
        self.update_index()

    # ------------------------------------------------------------ indexing
    def showEvent(self, ev):  # noqa: N802
        super().showEvent(ev)
        if not self.job.running:
            self.update_index()
        self.edit.setFocus()

    def update_index(self):
        self.job.start(self.folders())
        self._show_stats()

    def _progress(self, done, total, name):
        self.index_label.setText(f"Reading books so they can be searched: {done}/{total} — {escape(name)}")

    def _finished(self, read, failed):
        self._show_stats()
        if self._pending and self.edit.text().strip():
            self.run()

    _pending = False

    def _show_stats(self):
        ok, scans, bad = self.index.stats()
        parts = [f"{ok} book{'s' if ok != 1 else ''} searchable"]
        if scans:
            parts.append(f"{scans} scanned book{'s' if scans != 1 else ''} without text (they need OCR first)")
        if bad:
            parts.append(f"{bad} could not be read (damaged, locked or copy-protected)")
        busy = "  ·  still reading more…" if self.job.running else ""
        self.index_label.setText(" · ".join(parts) + busy)

    # ------------------------------------------------------------ searching
    def run(self):
        text = self.edit.text().strip()
        self.list.clear()
        self.results = []
        if not text:
            self.status.setText("")
            return
        if not self.folders():
            self.status.setText("Add a folder of books first (button below).")
            return
        self._pending = self.job.running
        self.results = self.index.search(text)
        if not self.results:
            self.status.setText(f"No results for “{escape(text)}”" + (" yet — still reading books…" if self.job.running else "."))
            return
        books = len({r.path for r in self.results})
        self.status.setText(f"{len(self.results)} result{'s' if len(self.results) != 1 else ''} in {books} "
                            f"book{'s' if books != 1 else ''}" + (" — more books are still being read…" if self.job.running else "")
                            + ". Click one to open it at that place.")
        last = None
        for r in self.results:
            if r.path != last:
                head = QListWidgetItem()
                head.setFlags(Qt.NoItemFlags)
                lb = _label(f"<b>{escape(r.title)}</b> <span style='color:#84a595'>· {escape(Path(r.path).name)}</span>")
                head.setSizeHint(QSize(100, max(28, lb.sizeHint().height() + 6)))
                self.list.addItem(head)
                self.list.setItemWidget(head, lb)
                last = r.path
            it = QListWidgetItem()
            it.setData(Qt.UserRole, r)
            lb = _label(f"<span style='color:#84a595'>p. {r.page + 1}</span> &nbsp;{snippet_html(r.snippet)}")
            self.list.addItem(it)
            self.list.setItemWidget(it, lb)
            it.setSizeHint(QSize(100, max(38, lb.sizeHint().height() + 12)))

    def _activate(self, item):
        r = item.data(Qt.UserRole)
        if r is None:
            return
        _q, term = query_terms(self.edit.text())
        if not Path(r.path).is_file():
            self.status.setText("⚠ That book is no longer in its folder.")
            return
        self.open_result.emit(r.path, r.page, r.pages, term)

    def shutdown(self):
        self.job.cancel()
        self.index.close()
