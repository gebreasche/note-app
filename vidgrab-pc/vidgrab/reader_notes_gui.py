"""Highlighting in the reader: the colour bar that appears over a selection, the note box, and the Highlights list."""
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPixmap
from PySide6.QtWidgets import (QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

from . import reader_notes as rn


class SelectionBar(QFrame):
    """Small floating bar: pick a colour to highlight, add a note, copy (and delete, for an existing highlight)."""
    color_picked = Signal(str)
    note_clicked = Signal()
    copy_clicked = Signal()
    delete_clicked = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("selbar")
        self.setStyleSheet("#selbar{background:#13241b;border:1px solid #2f6b4a;border-radius:10px;}"
                           "#selbar QPushButton{border:none;padding:4px 8px;color:#e8f5ee;background:transparent;}"
                           "#selbar QPushButton:hover{background:#1f3a2c;border-radius:6px;}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(4)
        self.swatches = {}
        for name, hex_ in rn.COLORS.items():
            b = QPushButton()
            b.setFixedSize(26, 26)
            b.setToolTip(f"Highlight {name.lower()}")
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(f"QPushButton{{background:{hex_};border:2px solid #13241b;border-radius:13px;padding:0;}}"
                            f"QPushButton:hover{{border:2px solid #ffffff;}}")
            b.clicked.connect(lambda _=False, n=name: self.color_picked.emit(n))
            lay.addWidget(b)
            self.swatches[name] = b
        self.note_btn = QPushButton("📝 Note")
        self.copy_btn = QPushButton("Copy")
        self.del_btn = QPushButton("🗑")
        self.del_btn.setToolTip("Remove this highlight")
        for b, sig in ((self.note_btn, self.note_clicked), (self.copy_btn, self.copy_clicked),
                       (self.del_btn, self.delete_clicked)):
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(sig)
            lay.addWidget(b)
        self.hide()

    def show_at(self, anchor, edit):
        self.del_btn.setVisible(edit)
        self.adjustSize()
        vp = self.parentWidget().rect()
        x = anchor.center().x() - self.width() // 2
        y = anchor.bottom() + 8
        if y + self.height() > vp.bottom() - 4:
            y = anchor.top() - self.height() - 8
        x = max(6, min(x, vp.right() - self.width() - 6))
        y = max(6, min(y, vp.bottom() - self.height() - 6))
        self.move(x, y)
        self.show()
        self.raise_()


class NoteDialog(QDialog):
    def __init__(self, parent, quote, note):
        super().__init__(parent)
        self.setWindowTitle("Note")
        self.resize(460, 300)
        lay = QVBoxLayout(self)
        q = QLabel("“" + (quote if len(quote) < 220 else quote[:217] + "…") + "”")
        q.setWordWrap(True)
        q.setObjectName("sub")
        lay.addWidget(q)
        self.edit = QPlainTextEdit(note)
        self.edit.setPlaceholderText("Write your note here…")
        lay.addWidget(self.edit, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("Cancel")
        save = QPushButton("Save note")
        save.setObjectName("primary")
        save.setDefault(True)
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(save)
        lay.addLayout(row)
        self.edit.setFocus()

    def text(self):
        return self.edit.toPlainText().strip()


def _chip(color_hex):
    pm = QPixmap(14, 14)
    pm.fill(QColor(color_hex))
    return pm


class NotesController(QObject):
    """Owns the highlights of the open book: saving, showing them on the page, and the Highlights list."""
    changed = Signal()

    def __init__(self, view, parent_widget):
        super().__init__(parent_widget)
        self.view, self.doc, self.store = view, None, None
        self.persist = True
        self._resolved = {}
        self._edit_id = None
        self._pending = None
        self.bar = SelectionBar(view.viewport())
        self.bar.color_picked.connect(self._color)
        self.bar.note_clicked.connect(self._note)
        self.bar.copy_clicked.connect(self._copy)
        self.bar.delete_clicked.connect(self._delete)
        view.selection_made.connect(self._selection)
        view.selection_cleared.connect(self._cleared)
        view.annotation_clicked.connect(self._clicked)
        view.verticalScrollBar().valueChanged.connect(lambda _v: self._hide_bar())

        # the Highlights tab
        self.widget = QWidget()
        lay = QVBoxLayout(self.widget)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.status = QLabel("Select text in the book and pick a colour.")
        self.status.setObjectName("sub")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setStyleSheet("QListWidget::item{padding:6px 4px;} "
                                "QListWidget::item:selected{background:rgba(34,209,124,0.28);color:#ffffff;}")
        self.list.itemClicked.connect(self._list_clicked)
        self.list.itemDoubleClicked.connect(lambda it: self._note_for(it.data(Qt.UserRole)))
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.export_btn = QPushButton("Export…")
        self.export_btn.setToolTip("Save all highlights and notes as Markdown or text")
        self.export_btn.clicked.connect(self.export)
        self.remove_btn = QPushButton("Remove")
        self.remove_btn.clicked.connect(self._remove_selected)
        row.addWidget(self.export_btn)
        row.addWidget(self.remove_btn)
        lay.addLayout(row)

    # ---------------------------------------------------------------- book lifecycle
    def open_book(self, doc, path, persist):
        self._hide_bar()
        self.doc, self.persist = doc, persist
        try:
            self.store = rn.NoteStore(path, doc.title, persist=persist)
        except OSError:
            self.store = None
        self.refresh()

    def close_book(self):
        self.doc, self.store = None, None
        self._hide_bar()
        self.refresh()

    def set_incognito(self, on):
        self.persist = not on
        if self.store:
            self.store.persist = not on
        self._status()

    # ---------------------------------------------------------------- showing them
    def refresh(self):
        """Re-find every highlight in the current layout, then redraw the page and the list."""
        self._resolved = {}
        marks = {}
        self.list.clear()
        if not (self.doc and self.store):
            self.view.set_annotations({})
            self._status()
            return
        for a in self.store.items:
            res = rn.resolve(self.doc, a)
            self._resolved[a.id] = res
            color = rn.COLORS.get(a.color, rn.COLORS[rn.DEFAULT_COLOR])
            for page, rects in res.items():
                for r in rects:
                    marks.setdefault(page, []).append((r[0], r[1], r[2], r[3], color, a.id))
            page = min(res) if res else a.page
            text = a.text if len(a.text) <= 150 else a.text[:147] + "…"
            line = f"p. {page + 1} · {text}" + (f"\n📝 {a.note}" if a.note else "")
            if not res:
                line += "\n(can't find this at the current text size)"
            item = QListWidgetItem(QGuiApplication.instance() and _icon(color), line)
            item.setData(Qt.UserRole, a.id)
            item.setToolTip(a.text)
            self.list.addItem(item)
        self.view.set_annotations(marks)
        self._status()

    def _status(self):
        if not self.store:
            self.status.setText("Open a book to highlight.")
            return
        n = len(self.store.items)
        if self.store.warning:
            where = "⚠ " + self.store.warning
        elif not self.persist:
            where = "Incognito is ON — new highlights are not saved and disappear when you close the book."
        else:
            where = f"Saved in {self.store.folder}"
        self.status.setText((f"{n} highlight{'s' if n != 1 else ''}" if n else "No highlights yet. Select text and "
                             "pick a colour.") + "\n" + where)
        self.changed.emit()

    # ---------------------------------------------------------------- the colour bar
    def _hide_bar(self):
        self.bar.hide()

    def _selection(self, page, i, j, anchor):
        if not self.store:
            return
        self._pending, self._edit_id = (page, i, j), None
        self.bar.show_at(anchor, edit=False)

    def _cleared(self):
        self._pending = None
        if self._edit_id is None:
            self._hide_bar()

    def _clicked(self, ann_id, anchor):
        self._pending, self._edit_id = None, ann_id
        self.bar.show_at(anchor, edit=True)

    def _create(self, color):
        page, i, j = self._pending
        text, rects, before, after = rn.make_selection(self.doc.page_words(page), i, j)
        ann = self.store.add(page, text, rects, before, after, color, self.doc)
        self._pending = None
        self.view.clear_selection()
        self._hide_bar()
        self.refresh()
        return ann

    def _color(self, name):
        if self._pending and self.store:
            self._create(name)
        elif self._edit_id and self.store:
            self.store.update(self._edit_id, color=name)
            self._hide_bar()
            self.refresh()

    def _note(self):
        if self._pending and self.store:
            ann = self._create(rn.DEFAULT_COLOR)
            self._note_for(ann.id)
        elif self._edit_id:
            self._note_for(self._edit_id)

    def _note_for(self, ann_id):
        a = self.store.get(ann_id) if self.store else None
        if not a:
            return
        self._hide_bar()
        dlg = NoteDialog(self.view.window(), a.text, a.note)
        if dlg.exec() == QDialog.Accepted:
            self.store.update(ann_id, note=dlg.text())
            self.refresh()

    def _copy(self):
        text = ""
        if self._pending:
            text = self.view.selected_text()
        elif self._edit_id and self.store and self.store.get(self._edit_id):
            text = self.store.get(self._edit_id).text
        if text:
            QGuiApplication.clipboard().setText(text)
        self._hide_bar()

    def _delete(self):
        if self._edit_id and self.store:
            self.store.delete(self._edit_id)
            self._edit_id = None
            self._hide_bar()
            self.refresh()

    # ---------------------------------------------------------------- the list
    def _list_clicked(self, item):
        ann_id = item.data(Qt.UserRole)
        res = self._resolved.get(ann_id)
        if res:
            page = min(res)
            self.view.goto_rect(page, res[page][0])
        else:
            a = self.store.get(ann_id)
            if a:
                self.view.goto_page(a.page)

    def _remove_selected(self):
        item = self.list.currentItem()
        if not item or not self.store:
            return
        a = self.store.get(item.data(Qt.UserRole))
        if a and QMessageBox.question(self.widget, "Remove highlight",
                                      "Remove this highlight and its note?") == QMessageBox.Yes:
            self.store.delete(a.id)
            self.refresh()

    def export(self, path=None):
        if not (self.store and self.store.items):
            QMessageBox.information(self.widget, "Export", "There are no highlights to export yet.")
            return None
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self.widget, "Export highlights and notes",
                                                  f"{self.doc.title} highlights.md",
                                                  "Markdown (*.md);;Text (*.txt)")
        if not path:
            return None
        text = self.store.export_markdown() if Path(path).suffix.lower() == ".md" else self.store.export_text()
        Path(path).write_text(text, encoding="utf-8")
        return path


def _icon(color_hex):
    from PySide6.QtGui import QIcon
    return QIcon(_chip(color_hex))
