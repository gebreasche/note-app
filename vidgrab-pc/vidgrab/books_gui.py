"""Books tool page: convert books to other formats, or make them smaller."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QMessageBox, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from . import books
from .tools_gui import ConvRow, FolderField, ProgressBlock, Worker, card, label
from .widgets import fmt_size


def book_files(paths):
    return [str(p) for p in paths if Path(p).suffix.lower() in books.BOOK_EXTS and Path(p).is_file()]


class BookRow(ConvRow):
    def _start_probe(self, path):
        try:
            self.info.setText(f"{Path(path).suffix.upper().lstrip('.')} · {fmt_size(Path(path).stat().st_size)}")
        except OSError as e:
            self.info.setText("⚠ " + str(e))


class BooksPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.rows, self.worker, self._todo, self._cur = win, [], None, [], 0
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)

        top = QHBoxLayout()
        top.addWidget(label("Add books (EPUB, MOBI, AZW3, PDF, DOCX, FB2, TXT, comics…). Drag them onto the window too.",
                            "sub"), 1)
        for text, fn in (("Add books…", self.add_dialog), ("Clear", self.clear)):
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
        self.empty = label("📚\n\nNo books yet.\nAdd one or many books to convert or shrink.", "empty")
        self.empty.setAlignment(Qt.AlignCenter)
        self.rows_lay.addWidget(self.empty)
        self.rows_lay.addStretch(1)
        self.scroll.setWidget(host)
        v.addWidget(self.scroll, 1)

        opt = card()
        g = QVBoxLayout(opt)
        g.setContentsMargins(14, 12, 14, 12)
        modes = QHBoxLayout()
        self.m_conv = QPushButton("🔄  Convert to another format")
        self.m_small = QPushButton("🗜  Make smaller")
        for b in (self.m_conv, self.m_small):
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            modes.addWidget(b)
        self.m_conv.clicked.connect(lambda: self.set_mode("convert"))
        self.m_small.clicked.connect(lambda: self.set_mode("shrink"))
        modes.addStretch(1)
        g.addLayout(modes)

        row = QHBoxLayout()
        self.target = QComboBox()
        self.target.addItems(list(books.TARGETS))
        self.page_size = QComboBox()
        self.page_size.addItems(books.PAGE_SIZES)
        self.level = QComboBox()
        self.level.addItems(books.LEVELS)
        self.level.setCurrentIndex(1)
        self.gray = QCheckBox("Black && white pictures (PDF)")
        self.out = FolderField("Same folder as each original book")
        self.target.currentTextChanged.connect(self._refresh)
        self.cols = {}
        for key, text, w in (("target", "Convert to", self.target), ("page", "PDF page size", self.page_size),
                             ("level", "Compression", self.level), ("gray", " ", self.gray)):
            col = QVBoxLayout()
            col.addWidget(label(text))
            col.addWidget(w)
            row.addLayout(col)
            self.cols[key] = w
        col = QVBoxLayout()
        col.addWidget(label("Save in"))
        col.addWidget(self.out)
        row.addLayout(col, 1)
        self.go = QPushButton("Convert")
        self.go.setObjectName("primary")
        self.go.setStyleSheet("padding: 12px 26px; font-size: 14px;")
        self.go.clicked.connect(self.start)
        row.addWidget(self.go, 0, Qt.AlignBottom)
        g.addLayout(row)
        self.hint = label("", "sub", True)
        g.addWidget(self.hint)
        v.addWidget(opt)
        self.prog = ProgressBlock(self.cancel_run)
        v.addWidget(self.prog)
        self.mode = "convert"
        self.set_mode("convert")

    # --- mode / options
    def set_mode(self, mode):
        self.mode = mode
        self.m_conv.setChecked(mode == "convert")
        self.m_small.setChecked(mode == "shrink")
        conv = mode == "convert"
        self.cols["target"].setVisible(conv)
        self.cols["page"].setVisible(conv)
        self.cols["level"].setVisible(not conv)
        self.cols["gray"].setVisible(not conv)
        self.go.setText("Convert" if conv else "Make smaller")
        self._refresh()

    def _refresh(self, *_):
        self.cols["page"].setEnabled(books.TARGETS[self.target.currentText()] in ("pdf", "txt", "html", "cbz"))
        if self.mode == "shrink":
            self.hint.setText("PDF, EPUB and comic files get smaller pictures (text stays sharp). Other files are "
                              "zipped. Your original is never changed — a new “(smaller)” copy is made.")
        elif books.calibre_exe():
            self.hint.setText("Calibre is installed — every format is available. Books with DRM (copy protection) "
                              "can't be converted.")
        else:
            self.hint.setText("PDF, TXT, HTML and CBZ work right away. EPUB, MOBI, AZW3, DOCX, FB2 and RTF need the "
                              "free Calibre engine (one-time ~190 MB download, offered when needed). Books with DRM "
                              "can't be converted.")

    # --- files
    def add_files(self, paths):
        have = {r.path for r in self.rows}
        for p in book_files(paths):
            if p in have:
                continue
            r = BookRow(self, p)
            self.rows.append(r)
            self.rows_lay.insertWidget(self.rows_lay.count() - 1, r)
        self.empty.setVisible(not self.rows)

    def add_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Choose books", "", books.BOOK_FILTER)
        self.add_files(files)

    def remove_row(self, row):
        if self.worker and row in self._todo:
            return
        self.rows.remove(row)
        row.setParent(None)
        row.deleteLater()
        self.empty.setVisible(not self.rows)

    def clear(self):
        if self.worker:
            return
        for r in list(self.rows):
            self.remove_row(r)

    # --- run
    def start(self):
        todo = [r for r in self.rows if r.state != "done"]
        if not todo:
            self.prog.idle("Add some books first.")
            return
        target = self.target.currentText()
        if self.mode == "convert" and not books.calibre_exe() and any(books.needs_calibre(r.path, target)
                                                                      for r in todo):
            ask = QMessageBox.question(
                self, "One-time download",
                "This conversion needs the free Calibre engine.\n\nDownload and set it up now? (about 190 MB, "
                "only once. It stays inside this app and nothing else on your PC changes.)")
            if ask == QMessageBox.Yes:
                self._install_then(lambda: self.start())
            return
        self._run(todo)

    def _install_then(self, after):
        self.worker = w = Worker()
        w.progress.connect(lambda f, t: self.prog.update_to(f, t))
        w.finished.connect(lambda _res: self._installed(after))
        w.failed.connect(self._install_failed)
        self.go.setEnabled(False)
        self.prog.running()
        w.start(lambda job: books.install_calibre(job))

    def _installed(self, after):
        self.worker = None
        self.go.setEnabled(True)
        self.prog.idle("Calibre is ready.")
        self._refresh()
        after()

    def _install_failed(self, msg):
        self.worker = None
        self.go.setEnabled(True)
        self.prog.idle("Cancelled." if msg == "Cancelled" else "Could not set up Calibre: " + msg)

    def _run(self, todo):
        mode, target = self.mode, self.target.currentText()
        page, level, gray = self.page_size.currentText(), self.level.currentIndex(), self.gray.isChecked()
        outdir = self.out.path()
        self._todo, self._cur = todo, 0
        for r in todo:
            r.state, r.bar.hide(), r.show_btn.hide()
            r.info.setText("Waiting…")
        self.worker = w = Worker()
        w.progress.connect(self._on_progress)
        w.event.connect(self._on_event)
        w.finished.connect(self._on_finished)
        w.failed.connect(self._on_failed)
        self.go.setEnabled(False)
        self.prog.running()

        def work(job):
            for i, row in enumerate(todo):
                job.check()
                w.event.emit(("start", i))
                folder = outdir or str(Path(row.path).parent)
                try:
                    if mode == "convert":
                        out = books.convert_book(row.path, folder, target, job, page)
                        w.event.emit(("done", i, str(out), ""))
                    else:
                        out, before, after = books.compress_book(row.path, folder, level, gray, job)
                        if out is None:
                            w.event.emit(("note", i, "Already as small as it gets — nothing to save."))
                        else:
                            saved = 100 - 100 * after // max(1, before)
                            w.event.emit(("done", i, out, f"{fmt_size(before)} → {fmt_size(after)} (−{saved}%)"))
                except books.Cancelled:
                    raise
                except Exception as e:  # noqa: BLE001
                    w.event.emit(("fail", i, str(e)))
            return len(todo)

        w.start(work)

    def _on_event(self, ev):
        kind, i = ev[0], ev[1]
        row = self._todo[i]
        if kind == "start":
            self._cur = i
            row.info.setText("Working…")
            row.set_progress(0)
        elif kind == "done":
            row.set_done(ev[2])
            if ev[3]:
                row.info.setText(f"✓ {Path(ev[2]).name} · {ev[3]}")
        elif kind == "note":
            row.state = "done"
            row.bar.hide()
            row.info.setText("✓ " + ev[2])
        else:
            row.set_failed(ev[2])

    def _on_progress(self, f, text):
        n = max(1, len(self._todo))
        self._todo[self._cur].set_progress(f)
        self.prog.update_to((self._cur + f) / n, f"Book {self._cur + 1} of {n} · {text}")

    def _on_finished(self, n):
        ok = sum(1 for r in self._todo if r.state == "done")
        self.prog.idle(f"Finished: {ok} of {n} done." + ("" if ok == n else " Some books had problems."))
        self._end()

    def _on_failed(self, msg):
        for r in self._todo:
            if r.state not in ("done", "failed"):
                r.state = "ready"
                r.bar.hide()
                r.info.setText("Stopped")
        self.prog.idle("Cancelled." if msg == "Cancelled" else "Problem: " + msg)
        self._end()

    def _end(self):
        self.worker, self._todo = None, []
        self.go.setEnabled(True)

    def cancel_run(self):
        if self.worker:
            self.prog.cancel.setEnabled(False)
            self.worker.cancel()
