"""Tools pages: cut a book by page range, and merge files into one."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLineEdit, QPushButton, QScrollArea,
                               QSpinBox, QVBoxLayout, QWidget)

from . import books, pdftools
from .cutpreview import PagePreview
from .tools_gui import close_button, FolderField, ProgressBlock, Worker, card, label
from .widgets import ElidedLabel, FlowLayout, fmt_size, reveal, run_bg

ALL_EXTS = books.BOOK_EXTS | pdftools.IMAGE_EXTS | {".fb2", ".xps"}
FILTER = "Books, documents and pictures (" + " ".join("*" + e for e in sorted(ALL_EXTS)) + ");;All files (*)"


def usable(paths):
    return [str(p) for p in paths if Path(p).suffix.lower() in ALL_EXTS and Path(p).is_file()]


class BookCutPage(QWidget):
    """Pick one book, say which pages, get a new file (or several). The original is never changed."""

    def __init__(self, win):
        super().__init__()
        self.win, self.path, self.worker, self.pages = win, "", None, None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)
        top = QHBoxLayout()
        top.addWidget(label("Choose a PDF (or any book or document). Drag one onto the window too.", "sub", True), 1)
        b = QPushButton("Choose a book…")
        b.clicked.connect(self.choose)
        self.close_btn = close_button(self)
        top.addWidget(b)
        top.addWidget(self.close_btn)
        v.addLayout(top)

        self.box = card()
        bl = QVBoxLayout(self.box)
        bl.setContentsMargins(14, 12, 14, 12)
        self.title = ElidedLabel("No book chosen yet")
        self.title.setObjectName("title")
        self.info = ElidedLabel("")
        self.info.setObjectName("sub")
        bl.addWidget(self.title)
        bl.addWidget(self.info)
        v.addWidget(self.box)

        self.preview = PagePreview()
        self.preview.setMinimumHeight(250)
        v.addWidget(self.preview, 1)
        self.preview.selection_changed.connect(self._from_preview)

        opt = card()
        g = QVBoxLayout(opt)
        g.setContentsMargins(14, 12, 14, 12)
        row = FlowLayout()
        self.mode = QComboBox()
        self.mode.addItems(pdftools.CUT_MODES)
        self.ranges = QLineEdit()
        self.ranges.setPlaceholderText("for example  1-5, 8, 12-20   (7- means page 7 to the end)")
        self.every = QSpinBox()
        self.every.setRange(1, 5000)
        self.every.setValue(50)
        self.every.setSuffix(" pages")
        self.page_size = QComboBox()
        self.page_size.addItems(books.PAGE_SIZES)
        self.out = FolderField("Same folder as the book")
        self.cols = {}
        for key, text, w, stretch in (("mode", "What to do", self.mode, 0), ("ranges", "Pages", self.ranges, 1),
                                      ("every", "Every", self.every, 0), ("page", "Page size (non-PDF books)", self.page_size, 0)):
            col = QVBoxLayout()
            col.addWidget(label(text))
            col.addWidget(w)
            row.addLayout(col, stretch)
            self.cols[key] = w
        g.addLayout(row)
        row2 = QHBoxLayout()
        col = QVBoxLayout()
        col.addWidget(label("Save in"))
        col.addWidget(self.out)
        row2.addLayout(col, 1)
        self.go = QPushButton("Cut")
        self.go.setObjectName("primary")
        self.go.setStyleSheet("padding: 12px 26px; font-size: 14px;")
        self.go.clicked.connect(self.start)
        row2.addWidget(self.go, 0, Qt.AlignBottom)
        g.addLayout(row2)
        self.hint = label("", "sub", True)
        g.addWidget(self.hint)
        v.addWidget(opt)
        self.prog = ProgressBlock(self.cancel_run)
        v.addWidget(self.prog)
        self.result = QFrame()
        rl = QHBoxLayout(self.result)
        rl.setContentsMargins(0, 0, 0, 0)
        self.result_text = ElidedLabel("")
        self.result_text.setObjectName("sub")
        self.show_btn = QPushButton("Show in folder")
        self.show_btn.clicked.connect(lambda: reveal(self._last) if self._last else None)
        rl.addWidget(self.result_text, 1)
        rl.addWidget(self.show_btn)
        self.result.hide()
        self._last = ""
        v.addWidget(self.result)
        self.mode.currentTextChanged.connect(self._refresh)
        self.ranges.textChanged.connect(self.preview.select_from_text)
        self._refresh()

    def _refresh(self, *_):
        m = self.mode.currentText()
        self.cols["ranges"].setEnabled(m in pdftools.CUT_MODES[:3])
        self.cols["every"].setEnabled(m == pdftools.CUT_MODES[3])
        texts = {
            pdftools.CUT_MODES[0]: "Makes one new file holding only the pages you list. Bookmarks that point at them are kept.",
            pdftools.CUT_MODES[1]: "Makes a copy without the pages you list (cover pages, blank pages, ads…).",
            pdftools.CUT_MODES[2]: "Every range you type becomes its own file, e.g. 1-10, 11-25 makes two files.",
            pdftools.CUT_MODES[3]: "Cuts the whole book into equal parts, e.g. every 50 pages.",
            pdftools.CUT_MODES[4]: "Makes one file per chapter, using the book's own top-level bookmarks. Not every book has them.",
        }
        self.hint.setText(texts[m] + " Your original is never changed. Results are PDF files; for EPUB, Word and other "
                                     "books the pages are counted as laid out after conversion.")

    def _from_preview(self, text):
        self.ranges.blockSignals(True)
        self.ranges.setText(text)
        self.ranges.blockSignals(False)

    # --- file
    def choose(self):
        f, _ = QFileDialog.getOpenFileName(self, "Choose a book", "", FILTER)
        if f:
            self.add_files([f])

    def add_files(self, paths):
        paths = usable(paths)
        if not paths:
            return
        self.path = paths[0]
        self.pages = None
        self.close_btn.setEnabled(True)
        p = Path(self.path)
        self.title.setText(p.name)
        self.info.setText(f"{p.suffix.upper().lstrip('.')} · {fmt_size(p.stat().st_size)} · counting pages…")
        self.result.hide()
        self.ranges.blockSignals(True)
        self.ranges.clear()
        self.ranges.blockSignals(False)
        self.preview.load(self.path)
        run_bg(lambda: pdftools.page_count(self.path), self._counted, lambda e: self.info.setText("⚠ " + e))

    def close_file(self):
        """Remove the book, its preview and the page list (the original is never touched)."""
        if self.worker:
            self.prog.idle("Wait for the cut to finish, or press Cancel, before closing the book.")
            return
        self.path, self.pages = "", None
        self.title.setText("No book chosen yet")
        self.info.setText("")
        self.preview.clear()
        self.ranges.blockSignals(True)
        self.ranges.clear()
        self.ranges.blockSignals(False)
        self.result.hide()
        self.prog.idle("")
        self.close_btn.setEnabled(False)

    def _counted(self, n):
        p = Path(self.path)
        self.pages = n
        base = f"{p.suffix.upper().lstrip('.')} · {fmt_size(p.stat().st_size)}"
        self.info.setText(base + (f" · {n} page{'s' if n != 1 else ''}" if n else " · pages unknown (it will be checked when you cut)"))

    # --- run
    def start(self):
        if not self.path:
            self.prog.idle("Choose a book first.")
            return
        mode = self.mode.currentText()
        if mode in pdftools.CUT_MODES[:3]:
            try:
                n = self.pages or 10 ** 6
                pdftools.parse_ranges(self.ranges.text(), n)
            except Exception as e:  # noqa: BLE001
                self.prog.idle("⚠ " + str(e))
                return
        folder = self.out.path() or str(Path(self.path).parent)
        args = (self.path, folder, mode, self.ranges.text(), self.every.value(), self.page_size.currentText())
        self.worker = w = Worker()
        w.progress.connect(lambda f, t: self.prog.update_to(f, t))
        w.finished.connect(self._done)
        w.failed.connect(self._failed)
        self.go.setEnabled(False)
        self.result.hide()
        self.prog.running()
        w.start(lambda job: pdftools.run_cut(*args, job))

    def _done(self, files):
        self.worker = None
        self.go.setEnabled(True)
        self.prog.idle("")
        self._last = files[0] if files else ""
        names = ", ".join(Path(f).name for f in files[:3]) + (f" and {len(files) - 3} more" if len(files) > 3 else "")
        self.result_text.setText(f"✓ Made {len(files)} file{'s' if len(files) != 1 else ''}: {names}")
        self.result.show()

    def _failed(self, msg):
        self.worker = None
        self.go.setEnabled(True)
        self.prog.idle("Cancelled." if msg == "Cancelled" else "⚠ " + msg)

    def cancel_run(self):
        if self.worker:
            self.prog.cancel.setEnabled(False)
            self.worker.cancel()


class MergeRow(QFrame):
    def __init__(self, page, path):
        super().__init__()
        self.page, self.path = page, path
        self.setObjectName("card")
        lay = QHBoxLayout(self)
        mid = QVBoxLayout()
        self.title = ElidedLabel(Path(path).name)
        self.title.setObjectName("title")
        self.title.setText(Path(path).name)
        self.info = ElidedLabel("")
        self.info.setObjectName("sub")
        try:
            self.info.setText(f"{Path(path).suffix.upper().lstrip('.')} · {fmt_size(Path(path).stat().st_size)}")
        except OSError as e:
            self.info.setText("⚠ " + str(e))
        mid.addWidget(self.title)
        mid.addWidget(self.info)
        lay.addLayout(mid, 1)
        for text, fn in (("▲", lambda: page.move(self, -1)), ("▼", lambda: page.move(self, 1)), ("✕", lambda: page.remove_row(self))):
            b = QPushButton(text)
            b.setFixedWidth(40)
            b.clicked.connect(fn)
            lay.addWidget(b)


class MergePage(QWidget):
    """Join PDFs, pictures and any other readable files into one PDF, EPUB, Word or text file, in the order shown."""

    def __init__(self, win):
        super().__init__()
        self.win, self.rows, self.worker, self._last = win, [], None, ""
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)
        top = QHBoxLayout()
        top.addWidget(label("Add the files to join (PDF, pictures, EPUB, Word, text…). Use ▲ ▼ to set the order.", "sub", True), 1)
        for text, fn in (("Add files…", self.add_dialog), ("Clear", self.clear)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            top.addWidget(b)
        v.addLayout(top)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        host = QWidget()
        self.rows_lay = QVBoxLayout(host)
        self.rows_lay.setContentsMargins(0, 4, 6, 4)
        self.rows_lay.setSpacing(8)
        self.empty = label("🧩\n\nNo files yet.\nAdd two or more files to join them into one.", "empty")
        self.empty.setAlignment(Qt.AlignCenter)
        self.rows_lay.addWidget(self.empty)
        self.rows_lay.addStretch(1)
        self.scroll.setWidget(host)
        v.addWidget(self.scroll, 1)

        opt = card()
        g = QVBoxLayout(opt)
        g.setContentsMargins(14, 12, 14, 12)
        row = FlowLayout()
        self.target = QComboBox()
        self.target.addItems(list(pdftools.MERGE_TARGETS))
        self.page_size = QComboBox()
        self.page_size.addItems(books.PAGE_SIZES)
        self.marks = QCheckBox("Add each file's name as a bookmark / heading")
        self.marks.setChecked(True)
        self.name = QLineEdit("Merged")
        self.out = FolderField("Same folder as the first file")
        for text, w in (("Join into", self.target), ("PDF page size (non-PDF files)", self.page_size), ("File name", self.name)):
            col = QVBoxLayout()
            col.addWidget(label(text))
            col.addWidget(w)
            row.addLayout(col)
        col = QVBoxLayout()
        col.addWidget(label("Save in"))
        col.addWidget(self.out)
        row.addLayout(col, 1)
        self.go = QPushButton("Merge")
        self.go.setObjectName("primary")
        self.go.setStyleSheet("padding: 12px 26px; font-size: 14px;")
        self.go.clicked.connect(self.start)
        row.addWidget(self.go, 0, Qt.AlignBottom)
        g.addLayout(row)
        g.addWidget(self.marks)
        g.addWidget(label("PDFs are joined page for page (their own bookmarks are kept); pictures become pages; other files are "
                          "converted first. Your originals are never changed.", "sub", True))
        v.addWidget(opt)
        self.prog = ProgressBlock(self.cancel_run)
        v.addWidget(self.prog)
        self.result = QFrame()
        rl = QHBoxLayout(self.result)
        rl.setContentsMargins(0, 0, 0, 0)
        self.result_text = ElidedLabel("")
        self.result_text.setObjectName("sub")
        sb = QPushButton("Show")
        sb.clicked.connect(lambda: reveal(self._last) if self._last else None)
        rl.addWidget(self.result_text, 1)
        rl.addWidget(sb)
        self.result.hide()
        v.addWidget(self.result)

    # --- list
    def add_files(self, paths):
        have = {r.path for r in self.rows}
        for p in usable(paths):
            if p in have:
                continue
            r = MergeRow(self, p)
            self.rows.append(r)
            self.rows_lay.insertWidget(self.rows_lay.count() - 1, r)
        self.empty.setVisible(not self.rows)

    def add_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Choose files to join", "", FILTER)
        self.add_files(files)

    def remove_row(self, row):
        if self.worker:
            return
        self.rows.remove(row)
        row.setParent(None)
        row.deleteLater()
        self.empty.setVisible(not self.rows)

    def move(self, row, d):
        if self.worker:
            return
        i = self.rows.index(row)
        j = i + d
        if not 0 <= j < len(self.rows):
            return
        self.rows[i], self.rows[j] = self.rows[j], self.rows[i]
        self.rows_lay.removeWidget(row)
        self.rows_lay.insertWidget(j, row)

    def clear(self):
        if self.worker:
            return
        for r in list(self.rows):
            self.remove_row(r)

    # --- run
    def start(self):
        if len(self.rows) < 2:
            self.prog.idle("Add at least two files first.")
            return
        kind = pdftools.MERGE_TARGETS[self.target.currentText()]
        files = [r.path for r in self.rows]
        folder = Path(self.out.path() or Path(files[0]).parent)
        from .media import safe_name
        name = safe_name(self.name.text().strip() or "Merged")
        dest = folder / f"{name}.{kind}"
        page, marks = self.page_size.currentText(), self.marks.isChecked()
        self.worker = w = Worker()
        w.progress.connect(lambda f, t: self.prog.update_to(f, t))
        w.finished.connect(self._done)
        w.failed.connect(self._failed)
        self.go.setEnabled(False)
        self.result.hide()
        self.prog.running()
        folder.mkdir(parents=True, exist_ok=True)
        w.start(lambda job: pdftools.run_merge(files, dest, kind, page, marks, job))

    def _done(self, out):
        self.worker = None
        self.go.setEnabled(True)
        self.prog.idle("")
        self._last = out
        self.result_text.setText("✓ Saved as " + Path(out).name)
        self.result.show()

    def _failed(self, msg):
        self.worker = None
        self.go.setEnabled(True)
        self.prog.idle("Cancelled." if msg == "Cancelled" else "⚠ " + msg)

    def cancel_run(self):
        if self.worker:
            self.prog.cancel.setEnabled(False)
            self.worker.cancel()
