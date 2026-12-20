"""Tools page "Protect & redact": black out sensitive text for good, set a password and permission locks, edit metadata."""
import copy
from pathlib import Path

from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QFileDialog, QFormLayout, QFrame, QGroupBox, QHBoxLayout, QInputDialog,
                               QLineEdit, QMenu, QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget)
from PySide6.QtCore import Qt

from . import pdfprotect as pp
from .media import Cancelled, MediaError
from .pdfmarkup_view import MarkupView
from .pdftools_gui import FILTER, usable
from .tools_gui import close_button, confirm_discard, ProgressBlock, Worker, card, label
from .widgets import ElidedLabel, FlowLayout, reveal, run_bg


def _load(path, password):
    """Any readable file as PDF bytes; PDFs may be password-protected."""
    if Path(path).suffix.lower() == ".pdf":
        return pp.read_file(path, password)
    from . import pdforganize as po
    return po.load_pdf_bytes(path), False


class ProtectPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.worker = win, None
        self.data, self.path, self.was_protected = None, "", False
        self.undo, self.redo, self._state = [], [], []
        self._last = ""
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)

        top = QHBoxLayout()
        top.addWidget(label("Black out sensitive text or pictures so it is really gone from the file, add a password, lock "
                            "printing or copying, and edit the file's details. The original is never changed.", "sub", True), 1)
        b = QPushButton("Open a file…")
        b.clicked.connect(self.choose)
        self.close_btn = close_button(self)
        top.addWidget(b)
        top.addWidget(self.close_btn)
        v.addLayout(top)

        body = QHBoxLayout()
        left = QVBoxLayout()
        bar = card()
        bl = FlowLayout(bar)
        bl.setContentsMargins(10, 8, 10, 8)
        self.group = QButtonGroup(self)
        self.tool_btns = {}
        for key, text, tip in (("select", "↖ Select", "Click a black box to select it; Delete removes it"),
                               ("redact", "█ Redact text", "Drag across words to black them out"),
                               ("redactbox", "▭ Redact area", "Drag a box over text, a signature or a picture")):
            btn = QPushButton(text)
            btn.setCheckable(True)
            btn.setToolTip(tip)
            btn.clicked.connect(lambda _=False, k=key: self.set_tool(k))
            self.group.addButton(btn)
            self.tool_btns[key] = btn
            bl.addWidget(btn)
        self.find_btn = QPushButton("🔎 Find and mark ▾")
        self.find_btn.setToolTip("Black out every match of some words, e-mail addresses or long numbers")
        menu = QMenu(self)
        menu.addAction("Words or a phrase…", self.find_words)
        menu.addAction("All e-mail addresses", lambda: self.find_pattern("email"))
        menu.addAction("All long numbers (7+ digits)", lambda: self.find_pattern("number"))
        self.find_btn.setMenu(menu)
        bl.addWidget(self.find_btn)
        bl.addStretch(1)
        self.undo_btn = QPushButton("↶ Undo")
        self.undo_btn.clicked.connect(self.do_undo)
        self.redo_btn = QPushButton("↷ Redo")
        self.redo_btn.clicked.connect(self.do_redo)
        for text, fn in (("－", lambda: self.view.zoom_by(1 / 1.2)), ("＋", lambda: self.view.zoom_by(1.2)),
                         ("Fit", lambda: self.view.set_zoom(1.0, True))):
            z = QPushButton(text)
            z.clicked.connect(lambda _=False, f=fn: f())
            bl.addWidget(z)
        bl.addWidget(self.undo_btn)
        bl.addWidget(self.redo_btn)
        left.addWidget(bar)
        self.view = MarkupView()
        self.view.tool = "select"
        self.view.marks_changed.connect(self._changed)
        self.view.page_changed.connect(lambda _=0: self._status())
        self.view.status.connect(lambda t: self.info.setText(t))
        left.addWidget(self.view, 1)
        body.addLayout(left, 1)

        # ---- the right-hand side: options
        side = QScrollArea()
        side.setWidgetResizable(True)
        side.setFixedWidth(310)
        side.setFrameShape(QFrame.NoFrame)
        side.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        host = QWidget()
        sv = QVBoxLayout(host)
        sv.setContentsMargins(0, 0, 6, 0)

        g = QGroupBox("Clean-up")
        gl = QVBoxLayout(g)
        self.strip = QCheckBox("Remove bookmarks, comments and details")
        self.strip.setToolTip("Also removes attachments and all file details. Recommended for confidential files: "
                              "titles, authors and comments can give things away too")
        self.strip.setStyleSheet("QCheckBox { spacing: 6px; }")
        self.strip.toggled.connect(lambda on: [w.setEnabled(not on) for w in self.md.values()])
        gl.addWidget(self.strip)
        sv.addWidget(g)

        g = QGroupBox("File details")
        f = QFormLayout(g)
        self.md = {}
        for key, name in (("title", "Title"), ("author", "Author"), ("subject", "Subject"), ("keywords", "Keywords")):
            e = QLineEdit()
            self.md[key] = e
            f.addRow(name, e)
        sv.addWidget(g)

        g = QGroupBox("Password and locks")
        pl = QVBoxLayout(g)
        pl.addWidget(label("Leave both empty to save without any password (this also removes an old one).", "sub", True))
        f = QFormLayout()
        self.user_pw = QLineEdit()
        self.user_pw.setEchoMode(QLineEdit.Password)
        self.user_pw.setPlaceholderText("needed to open the file")
        self.owner_pw = QLineEdit()
        self.owner_pw.setEchoMode(QLineEdit.Password)
        self.owner_pw.setPlaceholderText("needed to change the locks")
        f.addRow("Open password", self.user_pw)
        f.addRow("Owner password", self.owner_pw)
        pl.addLayout(f)
        self.show_pw = QCheckBox("Show passwords")
        self.show_pw.toggled.connect(lambda on: [e.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password)
                                                 for e in (self.user_pw, self.owner_pw)])
        pl.addWidget(self.show_pw)
        self.allow = {}
        for key, (text, _f) in pp.PERMISSIONS.items():
            c = QCheckBox(text)
            c.setChecked(True)
            self.allow[key] = c
            pl.addWidget(c)
        pl.addWidget(label("Locks need an owner password. Programs are free to ignore locks, so use an open password "
                           "when the content must stay private. If you forget a password, it cannot be recovered.", "sub", True))
        sv.addWidget(g)
        sv.addStretch(1)
        side.setWidget(host)
        body.addWidget(side)
        v.addLayout(body, 1)

        row = QHBoxLayout()
        self.info = ElidedLabel("No file opened yet")
        self.info.setObjectName("sub")
        row.addWidget(self.info, 1)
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
        self.tool_btns["select"].setChecked(True)
        self._enable()

    # ---------------------------------------------------------------- open
    def choose(self):
        f, _ = QFileDialog.getOpenFileName(self, "Open a file", "", FILTER)
        if f:
            self.add_files([f])

    def add_files(self, paths):
        paths = usable(paths)
        if paths:
            self.open_path(paths[0])

    def open_path(self, path, password=""):
        self.info.setText("Opening…")
        self.result.hide()

        def failed(msg):
            if "password" in msg.lower():
                pw, ok = QInputDialog.getText(self, "Password needed", msg if password else
                                              "This file is password-protected. Enter its password to open it.",
                                              QLineEdit.Password)
                if ok and pw:
                    return self.open_path(path, pw)
            self.info.setText("⚠ " + msg)

        run_bg(lambda: _load(path, password), lambda r: self._opened(path, r[0], r[1]), failed)

    def close_file(self):
        """Remove the PDF, the black boxes and every setting typed here (passwords included)."""
        if self.worker:
            self.info.setText("Wait for saving to finish first.")
            return
        if not confirm_discard(self, bool(self.view.marks)):
            return
        self.data, self.path, self.was_protected = None, "", False
        self.undo.clear()
        self.redo.clear()
        self._state = []
        self.view.clear()
        for e in self.md.values():
            e.clear()
        self.user_pw.clear()
        self.owner_pw.clear()
        for c in self.allow.values():
            c.setChecked(True)
        self.strip.setChecked(False)
        self.result.hide()
        self.info.setText("No file opened yet")
        self.close_btn.setEnabled(False)
        self._enable()

    def _opened(self, path, data, was_protected):
        self.path, self.data, self.was_protected = path, data, was_protected
        self.close_btn.setEnabled(True)
        self.view.set_pdf(data)
        self.undo.clear()
        self.redo.clear()
        self._state = []
        self.view.set_marks([])
        info = pp.describe(data)
        for k, e in self.md.items():
            e.setText(info[k])
        self.user_pw.clear()
        self.owner_pw.clear()
        for c in self.allow.values():
            c.setChecked(True)
        self.strip.setChecked(False)
        self._status()
        if was_protected:
            self.info.setText(self.info.text() + " · opened with its password; it will be saved without one unless you set a new one")
        self._enable()

    # ---------------------------------------------------------------- marking
    def set_tool(self, key):
        self.view.tool = key
        self.view.color = "#000000"
        self.tool_btns[key].setChecked(True)

    def _add_areas(self, areas, what):
        if not areas:
            self.info.setText(f"No {what} found.")
            return
        for pno, r in areas:
            self.view.marks.append({"t": "redact", "page": pno, "rects": [r], "color": "#000000", "width": 1})
        self.view.viewport().update()
        self._changed()
        self.info.setText(f"Marked {len(areas)} place{'s' if len(areas) != 1 else ''} ({what}). Check them, then save.")
        self.view.goto_page(areas[0][0])

    def find_words(self):
        if not self.data:
            return
        text, ok = QInputDialog.getText(self, "Find and mark", "Words to black out (every match on every page):")
        if ok and text.strip():
            try:
                self._add_areas(pp.find_text(self.data, text.strip()), f"“{text.strip()}”")
            except MediaError as e:
                self.info.setText("⚠ " + str(e))

    def find_pattern(self, kind):
        if self.data:
            self._add_areas(pp.find_pattern(self.data, kind), pp.PATTERNS[kind][1])

    def _changed(self):
        new = copy.deepcopy(self.view.marks)
        if new == self._state:
            return
        self.undo.append(self._state)
        self.redo.clear()
        self._state = new
        self._status()
        self._enable()

    def _restore(self, state):
        self._state = copy.deepcopy(state)
        self.view.set_marks(copy.deepcopy(state))
        self._status()
        self._enable()

    def do_undo(self):
        if self.undo:
            self.redo.append(self._state)
            self._restore(self.undo.pop())

    def do_redo(self):
        if self.redo:
            self.undo.append(self._state)
            self._restore(self.redo.pop())

    def _status(self):
        if self.data:
            k = len(self.view.marks)
            self.info.setText(f"{Path(self.path).name} · page {self.view.current_page() + 1} of {self.view.doc.page_count} · "
                              f"{k} area{'s' if k != 1 else ''} to black out")

    def _enable(self):
        have, busy = bool(self.data), bool(self.worker)
        self.save_btn.setEnabled(have and not busy)
        self.undo_btn.setEnabled(bool(self.undo) and not busy)
        self.redo_btn.setEnabled(bool(self.redo) and not busy)
        self.find_btn.setEnabled(have and not busy)

    # ---------------------------------------------------------------- save
    def options(self):
        return {"user_pw": self.user_pw.text(), "owner_pw": self.owner_pw.text(),
                "allow": {k: c.isChecked() for k, c in self.allow.items()},
                "metadata": {k: e.text() for k, e in self.md.items()}, "strip": self.strip.isChecked()}

    def save(self):
        if not self.data:
            return
        o = self.options()
        locked = any(not v for v in o["allow"].values())
        if locked and not o["owner_pw"]:
            self.info.setText("⚠ To lock printing, copying or editing, set an owner password too.")
            return
        n = len(self.view.marks)
        if n and QMessageBox.question(self, "Black out for good",
                                      f"{n} area{'s' if n != 1 else ''} will be removed from the new file permanently "
                                      "(your original stays as it is). Continue?") != QMessageBox.Yes:
            return
        start = str(Path(self.path).with_name(Path(self.path).stem + " (protected).pdf"))
        dest, _ = QFileDialog.getSaveFileName(self, "Save the new PDF", start, "PDF (*.pdf)")
        if dest:
            self.save_to(dest)

    def save_to(self, dest, options=None):
        if not dest.lower().endswith(".pdf"):
            dest += ".pdf"
        o = options or self.options()
        data = self.data
        areas = [(m["page"], r) for m in self.view.marks if m["t"] == "redact" for r in m["rects"]]
        self.worker = w = Worker()
        w.progress.connect(lambda f, t: self.prog.update_to(f, t))
        w.finished.connect(self._done)
        w.failed.connect(self._failed)
        self.result.hide()
        self.prog.running()
        self._enable()

        def work(job):
            def prog(f, t):
                if job.cancelled:
                    raise Cancelled()
                job.report(f, t)
            pp.process(data, areas, o, dest, prog)
            return dest

        w.start(work)

    def _done(self, path):
        self.worker = None
        self.prog.idle("")
        self._last = path
        self.result_text.setText(f"✓ Saved {Path(path).name}")
        self.result.show()
        self._enable()

    def _failed(self, msg):
        self.worker = None
        self.prog.idle("⚠ " + msg)
        self._enable()

    def cancel_run(self):
        if self.worker:
            self.prog.cancel.setEnabled(False)
            self.worker.cancel()
