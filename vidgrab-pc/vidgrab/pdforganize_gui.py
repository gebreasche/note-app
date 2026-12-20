"""Tools page "Organise pages": see every page as a thumbnail; rotate, delete, reorder, duplicate, insert; save a new PDF."""
import copy
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QTransform
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QFrame, QHBoxLayout, QListView, QListWidget, QListWidgetItem,
                               QPushButton, QVBoxLayout, QWidget)

from . import pdforganize as po
from .media import Cancelled
from .pdftools_gui import FILTER, usable
from .tools_gui import close_button, confirm_discard, ProgressBlock, Worker, card, label
from .widgets import ElidedLabel, FlowLayout, reveal, run_bg

THUMB = 130


class OrganizePage(QWidget):
    """Open a PDF (or any book / picture), arrange its pages, save a new file. The original is never changed."""

    def __init__(self, win):
        super().__init__()
        self.win, self.worker = win, None
        self.sources = []          # PDF bytes of every file that was opened
        self.names = []            # their display names
        self.cache = {}            # (src, page) -> QPixmap (unrotated)
        self.undo, self.redo = [], []
        self._state = []
        self._queue = []
        self._last = ""
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)

        top = QHBoxLayout()
        top.addWidget(label("Open a PDF, then rotate, delete, reorder or add pages. Drag pages to move them. "
                            "You can drag a file onto the window too.", "sub", True), 1)
        b = QPushButton("Open a file…")
        b.clicked.connect(self.choose)
        self.close_btn = close_button(self)
        top.addWidget(b)
        top.addWidget(self.close_btn)
        v.addLayout(top)

        bar = card()
        bl = FlowLayout(bar)
        bl.setContentsMargins(10, 8, 10, 8)
        self.buttons = {}
        for key, text, tip, fn in (
                ("left", "⟲ Left", "Turn the selected pages 90° to the left", lambda: self.rotate(-90)),
                ("right", "⟳ Right", "Turn the selected pages 90° to the right", lambda: self.rotate(90)),
                ("delete", "🗑 Delete", "Remove the selected pages (Delete key)", self.delete),
                ("dup", "⧉ Copy", "Duplicate the selected pages", self.duplicate),
                ("blank", "＋ Blank", "Insert a blank page after the selection (or at the end)", self.add_blank),
                ("insert", "＋ From file…", "Insert pages from another file after the selection (or at the end)", self.insert_file),
                ("reverse", "⇅ Reverse", "Reverse the order of the selected pages (or all pages)", self.reverse),
                ("undo", "↶ Undo", "Undo the last change", self.do_undo),
                ("redo", "↷ Redo", "Redo", self.do_redo)):
            btn = QPushButton(text)
            btn.setToolTip(tip)
            btn.clicked.connect(lambda _=False, f=fn: f())
            bl.addWidget(btn)
            self.buttons[key] = btn
        bl.addStretch(1)
        v.addWidget(bar)

        self.list = QListWidget()
        self.list.setViewMode(QListView.IconMode)
        self.list.setResizeMode(QListView.Adjust)
        self.list.setMovement(QListView.Snap)
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.setDefaultDropAction(Qt.MoveAction)
        self.list.setIconSize(QSize(THUMB, int(THUMB * 1.45)))
        self.list.setGridSize(QSize(THUMB + 26, int(THUMB * 1.45) + 40))
        self.list.setSpacing(4)
        self.list.setWordWrap(True)
        self.list.model().rowsMoved.connect(lambda *_: self._changed())
        self.list.itemSelectionChanged.connect(self._status)
        v.addWidget(self.list, 1)

        row = QHBoxLayout()
        self.info = ElidedLabel("No file opened yet")
        self.info.setObjectName("sub")
        row.addWidget(self.info, 1)
        sel = QPushButton("Select all")
        sel.clicked.connect(self.list.selectAll)
        row.addWidget(sel)
        self.save_btn = QPushButton("Save as new PDF…")
        self.save_btn.setObjectName("primary")
        self.save_btn.setStyleSheet("padding: 12px 26px; font-size: 14px;")
        self.save_btn.clicked.connect(self.save)
        row.addWidget(self.save_btn)
        v.addLayout(row)
        self.prog = ProgressBlock(self.cancel_run)
        v.addWidget(self.prog)
        self.result = QFrame()
        rl = QHBoxLayout(self.result)
        rl.setContentsMargins(0, 0, 0, 0)
        self.result_text = ElidedLabel("")
        self.result_text.setObjectName("sub")
        show = QPushButton("Show in folder")
        show.clicked.connect(lambda: reveal(self._last) if self._last else None)
        rl.addWidget(self.result_text, 1)
        rl.addWidget(show)
        self.result.hide()
        v.addWidget(self.result)

        self.timer = QTimer(self)
        self.timer.setInterval(5)
        self.timer.timeout.connect(self._render_next)
        self._buttons_enabled()

    # ---------------------------------------------------------------- opening
    def choose(self):
        f, _ = QFileDialog.getOpenFileName(self, "Open a file", "", FILTER)
        if f:
            self.add_files([f])

    def add_files(self, paths):
        """Open the first file as the document being edited (or insert the others after the selection)."""
        paths = usable(paths)
        if not paths:
            return
        if not self.sources:
            self._open(paths[0])
            paths = paths[1:]
        for p in paths:
            self._insert_path(p)

    def _open(self, path):
        self.info.setText("Opening…")
        self.result.hide()
        run_bg(lambda: po.load_pdf_bytes(path), lambda data: self._opened(path, data), lambda e: self.info.setText("⚠ " + e))

    def _opened(self, path, data):
        self.sources, self.names, self.cache = [data], [Path(path).name], {}
        self.src_path = path
        self.close_btn.setEnabled(True)
        self.list.clear()
        self.undo.clear()
        self.redo.clear()
        n = len(po.page_sizes(data))
        for i in range(n):
            self._add_item({"src": 0, "page": i, "rot": 0})
        self._state = self._snapshot()
        self._renumber()
        self._queue = list(range(self.list.count()))
        self.timer.start()
        self._buttons_enabled()

    def close_file(self):
        """Remove the document and all its pages from this page (the original is never touched)."""
        if self.worker:
            self.info.setText("Wait for saving to finish first.")
            return
        if not confirm_discard(self, bool(self.undo)):
            return
        self.timer.stop()
        self._queue = []
        self.sources, self.names, self.cache = [], [], {}
        self.src_path = ""
        self.list.clear()
        self.undo.clear()
        self.redo.clear()
        self._state = []
        self.result.hide()
        self.info.setText("No file opened yet")
        self.close_btn.setEnabled(False)
        self._buttons_enabled()

    def _insert_path(self, path):
        if not self.sources:
            return self._open(path)
        run_bg(lambda: po.load_pdf_bytes(path), lambda data: self._inserted(path, data), lambda e: self.info.setText("⚠ " + e))

    def _inserted(self, path, data):
        self.sources.append(data)
        self.names.append(Path(path).name)
        src = len(self.sources) - 1
        at = self._insert_row()
        for k in range(len(po.page_sizes(data))):
            self.list.insertItem(at + k, self._make_item({"src": src, "page": k, "rot": 0}))
        self._after_edit()

    # ---------------------------------------------------------------- items
    def _make_item(self, it):
        w = QListWidgetItem()
        w.setData(Qt.UserRole, dict(it))
        w.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
        w.setFlags(w.flags() | Qt.ItemIsDragEnabled)
        return w

    def _add_item(self, it):
        self.list.addItem(self._make_item(it))

    def _items(self):
        return [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]

    def _snapshot(self):
        return copy.deepcopy(self._items())

    def _selected_rows(self):
        return sorted(self.list.row(i) for i in self.list.selectedItems())

    def _insert_row(self):
        rows = self._selected_rows()
        return rows[-1] + 1 if rows else self.list.count()

    def _pixmap(self, it):
        if it["src"] == po.BLANK:
            pm = QPixmap(THUMB, int(THUMB * 1.41))
            pm.fill(Qt.white)
            base = pm
        else:
            key = (it["src"], it["page"])
            base = self.cache.get(key)
            if base is None:
                return None
        if it["rot"] % 360:
            base = base.transformed(QTransform().rotate(it["rot"]), Qt.SmoothTransformation)
        pm = base.scaled(THUMB, int(THUMB * 1.45), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        p = QPainter(pm)                                  # a thin edge so white pages stand out on any theme
        p.setPen(QColor(120, 130, 125))
        p.drawRect(0, 0, pm.width() - 1, pm.height() - 1)
        p.end()
        return pm

    def _refresh_item(self, i):
        w = self.list.item(i)
        it = w.data(Qt.UserRole)
        pm = self._pixmap(it)
        if pm is not None:
            w.setIcon(QIcon(pm))

    def _renumber(self):
        for i in range(self.list.count()):
            w = self.list.item(i)
            it = w.data(Qt.UserRole)
            tag = "blank" if it["src"] == po.BLANK else (f"{it['page'] + 1}" if it["src"] == 0 else f"{it['page'] + 1} · {self.names[it['src']][:14]}")
            w.setText(f"{i + 1}\n({tag})" if it["src"] != 0 or it["page"] != i else f"{i + 1}")
            self._refresh_item(i)

    def _render_next(self):
        """Draws the thumbnails one at a time so the window stays responsive on big books."""
        while self._queue:
            i = self._queue.pop(0)
            if i >= self.list.count():
                continue
            it = self.list.item(i).data(Qt.UserRole)
            key = (it["src"], it["page"])
            if it["src"] == po.BLANK or key in self.cache:
                continue
            try:
                png = po.render_thumb(self.sources[it["src"]], it["page"], THUMB * 2)
            except Exception:  # noqa: BLE001
                self.cache[key] = QPixmap(THUMB, int(THUMB * 1.41))
                self.cache[key].fill(Qt.lightGray)
            else:
                pm = QPixmap()
                pm.loadFromData(png)
                self.cache[key] = pm
            # every row showing this page gets the picture
            for r in range(self.list.count()):
                x = self.list.item(r).data(Qt.UserRole)
                if (x["src"], x["page"]) == key:
                    self._refresh_item(r)
            return
        self.timer.stop()

    def _queue_missing(self):
        self._queue = [i for i, it in enumerate(self._items()) if it["src"] != po.BLANK and (it["src"], it["page"]) not in self.cache]
        if self._queue and not self.timer.isActive():
            self.timer.start()

    # ---------------------------------------------------------------- editing
    def _changed(self):
        """Call after the list was changed: remembers the state for Undo."""
        new = self._snapshot()
        if new == self._state:
            return
        self.undo.append(self._state)
        self.redo.clear()
        self._state = new
        self._renumber()
        self._status()
        self._buttons_enabled()

    _after_edit = _changed

    def _need_pages(self):
        if not self.list.count():
            self.info.setText("Open a file first.")
            return False
        return True

    def _targets(self):
        rows = self._selected_rows()
        return rows or list(range(self.list.count()))

    def rotate(self, deg):
        rows = self._selected_rows()
        if not rows:
            self.info.setText("Select the pages to turn first (click one; Ctrl or Shift to pick more).")
            return
        for r in rows:
            it = self.list.item(r).data(Qt.UserRole)
            it["rot"] = (it["rot"] + deg) % 360
            self.list.item(r).setData(Qt.UserRole, it)
        self._changed()

    def delete(self):
        rows = self._selected_rows()
        if not rows:
            self.info.setText("Select the pages to delete first.")
            return
        if len(rows) == self.list.count():
            self.info.setText("That would remove every page.")
            return
        for r in reversed(rows):
            self.list.takeItem(r)
        self._changed()

    def duplicate(self):
        rows = self._selected_rows()
        if not rows:
            self.info.setText("Select the pages to copy first.")
            return
        at = rows[-1] + 1
        for k, r in enumerate(rows):
            self.list.insertItem(at + k, self._make_item(self.list.item(r).data(Qt.UserRole)))
        self._changed()

    def add_blank(self):
        if not self._need_pages():
            return
        self.list.insertItem(self._insert_row(), self._make_item({"src": po.BLANK, "page": 0, "rot": 0}))
        self._changed()

    def insert_file(self):
        if not self._need_pages():
            return
        f, _ = QFileDialog.getOpenFileName(self, "Insert pages from…", "", FILTER)
        if f:
            self._insert_path(f)

    def reverse(self):
        if not self._need_pages():
            return
        rows = self._selected_rows()
        rows = rows if len(rows) > 1 else list(range(self.list.count()))
        its = [self.list.item(r).data(Qt.UserRole) for r in rows]
        for r, it in zip(rows, reversed(its)):
            self.list.item(r).setData(Qt.UserRole, dict(it))
        self._changed()

    def _load(self, state):
        self.list.clear()
        for it in state:
            self._add_item(it)
        self._state = copy.deepcopy(state)
        self._renumber()
        self._queue_missing()
        self._status()
        self._buttons_enabled()

    def do_undo(self):
        if self.undo:
            self.redo.append(self._state)
            self._load(self.undo.pop())

    def do_redo(self):
        if self.redo:
            self.undo.append(self._state)
            self._load(self.redo.pop())

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Delete:
            self.delete()
        else:
            super().keyPressEvent(e)

    # ---------------------------------------------------------------- status
    def _status(self):
        n, s = self.list.count(), len(self.list.selectedItems())
        if not self.sources:
            return
        self.info.setText(f"{self.names[0]} · {n} page{'s' if n != 1 else ''}" + (f" · {s} selected" if s else ""))

    def _buttons_enabled(self):
        have = bool(self.list.count())
        for k, b in self.buttons.items():
            b.setEnabled(have and not self.worker and (k not in ("undo", "redo") or bool(self.undo if k == "undo" else self.redo)))
        self.save_btn.setEnabled(have and not self.worker)

    # ---------------------------------------------------------------- saving
    def save(self):
        if not self._need_pages():
            return
        start = str(Path(self.src_path).with_name(po.default_name(self.src_path)))
        dest, _ = QFileDialog.getSaveFileName(self, "Save the new PDF", start, "PDF (*.pdf)")
        if dest:
            self.save_to(dest)

    def save_to(self, dest):
        if not dest.lower().endswith(".pdf"):
            dest += ".pdf"
        items, sources = self._snapshot(), list(self.sources)
        self.worker = w = Worker()
        w.progress.connect(lambda f, t: self.prog.update_to(f, t))
        w.finished.connect(self._done)
        w.failed.connect(self._failed)
        self.result.hide()
        self.prog.running()
        self._buttons_enabled()

        def work(job):
            def prog(f, t):
                if job.cancelled:
                    raise Cancelled()
                job.report(f, t)
            return po.build(sources, items, dest, True, prog)

        w.start(work)

    def _done(self, path):
        self.worker = None
        self.prog.idle("")
        self._last = path
        self.result_text.setText(f"✓ Saved {Path(path).name}")
        self.result.show()
        self._buttons_enabled()

    def _failed(self, msg):
        self.worker = None
        self.prog.idle("⚠ " + msg)
        self._buttons_enabled()

    def cancel_run(self):
        if self.worker:
            self.prog.cancel.setEnabled(False)
            self.worker.cancel()
