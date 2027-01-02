"""File menu of the new Editor: New, Open, Save, Save As, Export, Print, Close, document information, recent files, autosave.

Reading and writing use the built-in document engine (docread / docwrite). Nothing is written to disk about the document while
Incognito is on: no recent-files list, no autosave, no version history on disk.
"""
import json
import os
import uuid
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtWidgets import (QFileDialog, QFormLayout, QFrame, QGridLayout, QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton,
                               QVBoxLayout, QWidget)

from .books import BOOK_FILTER
from .docmodel import Doc
from .versions import VersionStore
from .widgets import run_bg

SAVE_TYPES = {
    "Word document (*.docx)": "docx", "OpenDocument text (*.odt)": "odt", "Rich text (*.rtf)": "rtf", "EPUB book (*.epub)": "epub",
    "PDF (*.pdf)": "pdf", "Markdown (*.md)": "md", "Web page (*.html)": "html", "FictionBook (*.fb2)": "fb2", "Plain text (*.txt)": "txt",
}
DIRECT = {"docx", "odt", "rtf", "epub", "md", "html", "txt", "fb2"}
LOSSY = {"md": "Markdown and plain text keep the words, headings, lists, links and tables, but not colours, fonts or sizes.",
         "txt": "Plain text keeps only the words."}
EXPORTS = [("PDF document", "pdf"), ("Word document", "docx"), ("OpenDocument text", "odt"), ("Rich text", "rtf"), ("EPUB book", "epub"),
           ("Web page", "html"), ("Markdown", "md"), ("Plain text", "txt")]


class FileOps(QObject):
    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.canvas = page.canvas
        self.path = ""
        self.choice = None
        self.busy = False
        self.opening = False
        self.sid = uuid.uuid4().hex[:10]
        self.recent_mem = []
        self._auto_rev = -1
        self.versions = VersionStore(self._dir("versions"), self.persist)
        self.timer = QTimer(self)
        self.timer.setInterval(90000)
        self.timer.timeout.connect(self.autosave)
        self.timer.start()
        self.info_boxes = {}

    # ------------------------------------------------------------------ where things live, and Incognito
    @staticmethod
    def _dir(name):
        from .paths import data_dir
        return data_dir() / name

    def persist(self):
        win = self.page.win
        if win is None:                       # no window (tests, scripts): keep nothing on disk
            return False
        return not getattr(getattr(win, "settings", None), "incognito", False)

    def flash(self, text):
        self.page.flash(text)

    # ------------------------------------------------------------------ recent files
    def recent(self):
        if not self.persist():
            return list(self.recent_mem)
        try:
            data = json.loads((self._dir("") / "word_recent.json").read_text(encoding="utf-8"))
            return [p for p in data if Path(p).is_file()][:12]
        except (OSError, ValueError):
            return []

    def _remember(self, path):
        items = [path] + [p for p in self.recent() if p != path]
        self.recent_mem = items[:12]
        if self.persist():
            try:
                (self._dir("") / "word_recent.json").write_text(json.dumps(items[:12]), encoding="utf-8")
            except OSError:
                pass

    # ------------------------------------------------------------------ New / Open
    def has_unsaved(self):
        return self.canvas.doc.isModified()

    def ask_discard(self):
        if not self.has_unsaved():
            return True
        name = Path(self.path).name if self.path else "this document"
        r = QMessageBox.question(self.page, "Unsaved changes", f"Save the changes to {name} first?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if r == QMessageBox.Cancel:
            return False
        if r == QMessageBox.Save:
            self.save()
            return not self.has_unsaved()
        self.remove_autosave()
        return True

    def new(self, force=False):
        host = getattr(self.page, "host", None)
        if host is not None and not force:
            host.new_tab()                      # a new document opens in its own tab
            return True
        if not force and not self.ask_discard():
            return False
        self.canvas.clear()
        self._reset("")
        self.flash("New document")
        return True

    def open_dialog(self):
        host = getattr(self.page, "host", None)
        if host is not None:
            host.open_dialog()
            return
        f, _ = QFileDialog.getOpenFileName(self.page, "Open a document", "", BOOK_FILTER)
        if f:
            self.open_path(f)

    def add_files(self, paths):
        host = getattr(self.page, "host", None)
        if host is not None:
            host.open_paths(paths)
        elif paths:
            self.open_path(paths[0])

    def open_path(self, path):
        host = getattr(self.page, "host", None)
        if host is not None:
            host.open_paths([path])
        else:
            self.open_path_here(path)

    def open_path_here(self, path):
        if not self.ask_discard():
            return
        self.flash("Opening…")
        self.opening = True

        def read():
            from . import docread, docread_ooxml
            docread_ooxml.KEEP_REVISIONS = True
            try:
                return docread.read_any(path)
            finally:
                docread_ooxml.KEEP_REVISIONS = False

        def failed(e):
            self.opening = False
            self.flash("⚠ " + e)
        run_bg(read, lambda d: self._opened(path, d), failed)

    def _opened(self, path, doc):
        self.opening = False
        self.canvas.set_model(doc)
        self._reset(path)
        if path and self.persist():
            self._remember(path)
        elif path:
            self.recent_mem = ([path] + [p for p in self.recent_mem if p != path])[:12]
        ext = Path(path).suffix.lower().lstrip(".")
        note = f" · {doc.notes[0]}" if doc.notes else ""
        extra = "" if ext in DIRECT else " · Save as a new file in DOCX, ODT, PDF or another format"
        self.flash(Path(path).name + note + extra)

    def _reset(self, path):
        self.path = path
        self.choice = None
        self.canvas.doc.setModified(False)
        self.canvas.doc.clearUndoRedoStacks()
        self.remove_autosave()
        self.page.set_document_name(Path(path).name if path else "")
        self.refresh_info()

    # ------------------------------------------------------------------ Save / Save As / Export
    def current_doc(self):
        d = self.canvas.to_model(Path(self.path).stem if self.path else "")
        return d

    def save(self):
        ext = Path(self.path).suffix.lower().lstrip(".") if self.path else ""
        if not self.path or ext not in DIRECT:
            return self.save_as()
        if self.choice is None:
            box = QMessageBox(self.page)
            box.setWindowTitle("Save")
            box.setText(f"Saving rewrites {Path(self.path).name} with the formatting VidGrab supports (text, headings, lists, tables, "
                        "pictures, links, fonts, colours). Things it does not know are not kept.")
            new = box.addButton("Save as a new file…", QMessageBox.AcceptRole)
            over = box.addButton("Replace the original", QMessageBox.DestructiveRole)
            box.addButton(QMessageBox.Cancel)
            box.setDefaultButton(new)
            box.exec()
            if box.clickedButton() is new:
                return self.save_as()
            if box.clickedButton() is not over:
                return
            self.choice = "overwrite"
        self.save_to(self.path)

    def save_as(self, only=None):
        start = self.path or str(Path.home() / "Untitled.docx")
        if self.path:
            p = Path(self.path)
            ext = p.suffix.lower().lstrip(".")
            start = str(p.with_name(p.stem + (" (edited)" if ext in DIRECT else "")).with_suffix("." + (ext if ext in DIRECT else "docx")))
        types = {k: v for k, v in SAVE_TYPES.items() if only is None or v == only}
        sel = next((k for k, v in types.items() if start.lower().endswith("." + v)), next(iter(types)))
        dest, chosen = QFileDialog.getSaveFileName(self.page, "Save as", start, ";;".join(types), sel)
        if not dest:
            return
        ext = types.get(chosen, "docx")
        if Path(dest).suffix.lower().lstrip(".") not in SAVE_TYPES.values():
            dest += "." + ext
        self.save_to(dest, export=only is not None)

    def export(self, ext):
        self.save_as(only=ext)

    def save_to(self, dest, export=False):
        ext = Path(dest).suffix.lower().lstrip(".")
        from . import docwrite
        if ext not in docwrite.WRITERS:
            self.flash(f"⚠ Can't save as .{ext}")
            return
        doc = self.current_doc()
        if ext != "docx":
            from . import editor_review as rv
            if rv.model_has_revisions(doc):
                rv.resolve_model(doc)                 # only DOCX can hold tracked changes
        if not doc.title:
            doc.title = Path(dest).stem
        try:
            if Path(dest).is_file():
                self.versions.add(dest, Path(dest).read_bytes(), ext, "Before saving")
        except OSError:
            pass
        self.busy = True
        self.flash("Saving…")

        def work():
            tmp = Path(dest).with_name(Path(dest).name + ".part")
            if ext == "pdf":
                docwrite.WRITERS[ext](doc, tmp, page="A4")
            else:
                docwrite.WRITERS[ext](doc, tmp)
            os.replace(tmp, dest)
            return dest

        run_bg(work, lambda p: self._saved(p, ext, export), self._failed)

    def _saved(self, path, ext, export):
        self.busy = False
        if not export:                                # an export is a copy: the document stays what it was
            self.path = path
            self.canvas.doc.setModified(False)
            self.remove_autosave()
            self.page.set_document_name(Path(path).name)
            self._remember(path)
        try:
            self.versions.add(path, Path(path).read_bytes(), ext, "Exported" if export else "Saved")
        except OSError:
            pass
        self.flash(f"✓ {'Exported' if export else 'Saved'} {Path(path).name}" + (" — " + LOSSY[ext] if ext in LOSSY else ""))
        self.refresh_info()

    def _failed(self, msg):
        self.busy = False
        self.flash("⚠ " + msg)

    # ------------------------------------------------------------------ Print
    def print_(self):
        from PySide6.QtGui import QPainter
        from PySide6.QtPrintSupport import QPrintDialog, QPrinter
        pr = QPrinter(QPrinter.HighResolution)
        pr.setFullPage(True)
        dlg = QPrintDialog(pr, self.page)
        dlg.setWindowTitle("Print")
        if dlg.exec() != QPrintDialog.Accepted:
            return
        p = QPainter(pr)
        c = self.canvas
        w, h = c.page_px_at(1.0)
        z = pr.width() / w
        for i in range(c.pages):
            if i:
                pr.newPage()
            c.draw_text(p, i, 0, 0, z, bare=True)
        p.end()
        self.flash("Sent to the printer")

    # ------------------------------------------------------------------ Close
    def close_document(self):
        return self.new()

    # ------------------------------------------------------------------ autosave (never while Incognito is on)
    def _autosave_dir(self):
        d = self._dir("autosave_word")
        d.mkdir(parents=True, exist_ok=True)
        return d

    def remove_autosave(self):
        if not self.persist():
            self._auto_rev = -1
            return
        try:
            for ext in ("docx", "json"):
                p = self._autosave_dir() / f"{self.sid}.{ext}"
                if p.exists():
                    p.unlink()
        except OSError:
            pass
        self._auto_rev = -1

    def autosave(self):
        if not self.persist() or self.busy:
            return
        doc = self.canvas.doc
        if not doc.isModified() or doc.revision() == self._auto_rev:
            return
        from . import docwrite
        d = self.current_doc()
        base = self._autosave_dir() / self.sid
        self._auto_rev = doc.revision()
        path = self.path

        def work():
            docwrite.WRITERS["docx"](d, str(base) + ".part")
            os.replace(str(base) + ".part", str(base) + ".docx")
            Path(str(base) + ".json").write_text(json.dumps({"path": path, "name": Path(path).name if path else ""}), encoding="utf-8")

        run_bg(work, lambda _r: None, lambda _e: None)

    def offer_recovery(self):
        if not self.persist():
            return
        files = [p for p in self._autosave_dir().glob("*.docx") if p.stem != self.sid]
        if not files:
            return
        newest = max(files, key=lambda p: p.stat().st_mtime)
        try:
            meta = json.loads(newest.with_suffix(".json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        name = meta.get("name") or "an unsaved document"
        r = QMessageBox.question(self.page, "Recover work", f"VidGrab closed before {name} was saved. Open the recovered copy?",
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if r == QMessageBox.Yes:
            from . import docread
            try:
                doc = docread.read_any(str(newest))
                self.canvas.set_model(doc)
                self._reset(meta.get("path", ""))
                self.canvas.doc.setModified(True)
            except Exception as e:  # noqa: BLE001
                self.flash("⚠ " + str(e))
        for p in files:
            if r != QMessageBox.Yes or p != newest:
                for q in (p, p.with_suffix(".json")):
                    try:
                        q.unlink()
                    except OSError:
                        pass

    # ------------------------------------------------------------------ the File screen's panes
    def pane(self, name):
        from .word_frame import C
        w = QWidget()
        w.setStyleSheet(f"QLineEdit, QListWidget {{ background:{C['ribbon']}; color:#e8f5ec; border:1px solid {C['hot']}; padding:5px; }}"
                        f"QPushButton {{ background:{C['tabs']}; color:#e8f5ec; border:1px solid {C['hot']}; padding:7px 14px; }}"
                        f"QPushButton:hover {{ background:{C['hot']}; color:white; }}")
        v = QVBoxLayout(w)
        v.setContentsMargins(28, 24, 28, 24)
        v.setSpacing(12)
        head = QLabel(name)
        head.setStyleSheet("font-size:26px;")
        v.addWidget(head)
        getattr(self, "_pane_" + name.lower().replace(" ", "_"))(v)
        v.addStretch(1)
        return w

    def _pane_info(self, v):
        self.info_name = QLabel()
        self.info_name.setStyleSheet("font-size:18px;")
        self.info_path = QLabel()
        self.info_path.setWordWrap(True)
        self.info_stats = QLabel()
        v.addWidget(self.info_name)
        v.addWidget(self.info_path)
        v.addWidget(self.info_stats)
        form = QFormLayout()
        self.title_edit, self.author_edit = QLineEdit(), QLineEdit()
        form.addRow("Title", self.title_edit)
        form.addRow("Author", self.author_edit)
        fr = QFrame()
        fr.setLayout(form)
        v.addWidget(fr)
        self.title_edit.editingFinished.connect(self._props_edited)
        self.author_edit.editingFinished.connect(self._props_edited)
        vh = QPushButton("Version history…")
        vh.clicked.connect(self.show_versions)
        v.addWidget(vh)
        self.info_stats.setText("")

    def _props_edited(self):
        self.canvas.meta["title"] = self.title_edit.text()
        self.canvas.meta["author"] = self.author_edit.text()
        self.canvas.doc.setModified(True)

    def refresh_info(self):
        if not hasattr(self, "info_name"):
            return
        c = self.canvas
        self.info_name.setText(Path(self.path).name if self.path else "Document1 (not saved yet)")
        self.info_path.setText(str(Path(self.path).parent) if self.path else "")
        c._counted()
        self.info_stats.setText(f"{c.pages} page{'s' if c.pages != 1 else ''} · {c.words} words")
        self.title_edit.setText(c.meta.get("title", ""))
        self.author_edit.setText(c.meta.get("author", ""))

    def show_versions(self):
        if not self.path:
            QMessageBox.information(self.page, "Version history", "Save the document first; versions are kept for saved files.")
            return
        items = self.versions.list(self.path) if hasattr(self.versions, "list") else []
        text = "\n".join(f"{i.get('time', '')}  {i.get('label', '')}" for i in items) or "No earlier versions yet."
        QMessageBox.information(self.page, "Version history", text)

    def _pane_open(self, v):
        b = QPushButton("Browse…")
        b.setFixedWidth(160)
        b.clicked.connect(lambda: (self.page.close_backstage(), self.open_dialog()))
        v.addWidget(b)
        v.addWidget(QLabel("Recent"))
        self.recent_list = QListWidget()
        v.addWidget(self.recent_list, 1)
        self.recent_list.itemActivated.connect(lambda it: (self.page.close_backstage(), self.open_path(it.data(Qt.UserRole))))
        self.fill_recent()

    def fill_recent(self):
        if not hasattr(self, "recent_list"):
            return
        self.recent_list.clear()
        from PySide6.QtWidgets import QListWidgetItem
        for p in self.recent():
            it = QListWidgetItem(f"{Path(p).name}\n{Path(p).parent}")
            it.setData(Qt.UserRole, p)
            self.recent_list.addItem(it)

    def _pane_print(self, v):
        v.addWidget(QLabel("Print the document on a printer, or save it as a PDF from the print window."))
        b = QPushButton("Print…")
        b.setFixedWidth(160)
        b.clicked.connect(lambda: (self.page.close_backstage(), self.print_()))
        v.addWidget(b)

    def _pane_export(self, v):
        v.addWidget(QLabel("Make a copy in another format. The document you are editing stays as it is."))
        g = QGridLayout()
        for i, (label, ext) in enumerate(EXPORTS):
            b = QPushButton(f"{label}  (.{ext})")
            b.setMinimumWidth(240)
            b.clicked.connect(lambda _=False, e=ext: (self.page.close_backstage(), self.export(e)))
            g.addWidget(b, i // 2, i % 2)
        fr = QFrame()
        fr.setLayout(g)
        v.addWidget(fr)

    def activate(self, name):
        """What the left-hand buttons do. Returns True when the File screen should close."""
        if name == "New":
            self.new()
        elif name == "Save":
            self.save()
        elif name == "Save As":
            self.save_as()
        elif name == "Close":
            self.close_document()
        else:
            if name == "Info":
                self.refresh_info()
            elif name == "Open":
                self.fill_recent()
            return False
        return True
