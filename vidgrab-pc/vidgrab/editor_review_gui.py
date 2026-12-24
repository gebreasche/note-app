"""Editor review dialogs: symbols, bookmarks, document inspector, spelling."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QTextEdit, QVBoxLayout)

from . import editor_review as rv


class SymbolsDialog(QDialog):
    """Pick a symbol; double-click or Insert puts it at the cursor (the window stays open for several)."""
    def __init__(self, insert, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Symbols")
        self.insert = insert
        v = QVBoxLayout(self)
        self.cat = QComboBox()
        self.cat.addItems(list(rv.SYMBOLS))
        self.cat.currentTextChanged.connect(self._fill)
        v.addWidget(self.cat)
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMovement(QListWidget.Static)
        self.list.setGridSize(self.list.gridSize().expandedTo(self.size().__class__(34, 34)))
        f = self.list.font()
        f.setPointSize(15)
        self.list.setFont(f)
        self.list.itemDoubleClicked.connect(lambda it: self.insert(it.text()))
        v.addWidget(self.list, 1)
        row = QHBoxLayout()
        b = QPushButton("Insert")
        b.clicked.connect(lambda: self.list.currentItem() and self.insert(self.list.currentItem().text()))
        c = QPushButton("Close")
        c.clicked.connect(self.accept)
        row.addStretch(1)
        row.addWidget(b)
        row.addWidget(c)
        v.addLayout(row)
        self.resize(460, 360)
        self._fill(self.cat.currentText())

    def _fill(self, name):
        self.list.clear()
        for ch in rv.SYMBOLS.get(name, ""):
            it = QListWidgetItem(ch)
            it.setTextAlignment(Qt.AlignCenter)
            self.list.addItem(it)


class BookmarksDialog(QDialog):
    def __init__(self, doc, cursor_block, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Bookmarks")
        self.doc, self.block = doc, cursor_block
        self.goto_block = None
        v = QVBoxLayout(self)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Bookmark name (letters, digits, _)")
        v.addWidget(self.name)
        self.list = QListWidget()
        v.addWidget(self.list, 1)
        self.msg = QLabel("A bookmark marks the whole paragraph the cursor is in.")
        self.msg.setWordWrap(True)
        v.addWidget(self.msg)
        row = QHBoxLayout()
        for text, fn in (("Add", self.add), ("Go to", self.go), ("Delete", self.delete), ("Close", self.accept)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, f=fn: f())
            row.addWidget(b)
        v.addLayout(row)
        self._fill()

    def _fill(self):
        self.list.clear()
        for n, _b in sorted(rv.user_bookmarks(self.doc), key=lambda x: x[0].lower()):
            self.list.addItem(n)

    def add(self):
        err = rv.add_bookmark(self.doc, self.block, self.name.text().strip())
        self.msg.setText(err or "Bookmark added.")
        if not err:
            self.doc.setModified(True)
            self._fill()

    def _current(self):
        it = self.list.currentItem()
        return next((b for n, b in rv.user_bookmarks(self.doc) if it and n == it.text()), None)

    def go(self):
        b = self._current()
        if b is not None:
            self.goto_block = b
            self.accept()

    def delete(self):
        b = self._current()
        if b is not None:
            rv.delete_bookmark(b)
            self.doc.setModified(True)
            self._fill()


class InspectorDialog(QDialog):
    """What a document holds, and the personal details that can be removed before sharing it."""
    def __init__(self, stats, comments, author, title, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Document inspector")
        self.actions = set()
        v = QVBoxLayout(self)
        f = QFormLayout()
        rows = (("Words", stats["words"]), ("Paragraphs", stats["paragraphs"]), ("Headings", stats["headings"]),
                ("Tables", stats["tables"]), ("Pictures", stats["images"]), ("Footnotes and endnotes", stats["footnotes"]),
                ("Links", stats["links"]), ("Fields", stats["fields"]), ("Comments", stats["comments"]),
                ("Tracked insertions", stats["ins"]), ("Tracked deletions", stats["dele"]))
        for k, val in rows:
            f.addRow(k, QLabel(str(val)))
        f.addRow("Author in the file", QLabel(author or "(none)"))
        f.addRow("Title in the file", QLabel(title or "(none)"))
        v.addLayout(f)
        if comments:
            t = QTextEdit()
            t.setReadOnly(True)
            t.setPlainText("\n\n".join(comments))
            t.setMaximumHeight(110)
            v.addWidget(QLabel("Comments in the document:"))
            v.addWidget(t)
        v.addWidget(QLabel("Remove before sharing:"))
        row = QHBoxLayout()
        for key, text, on in (("comments", "All comments", stats["comments"]), ("changes", "Accept all tracked changes", stats["ins"] + stats["dele"]),
                              ("author", "Author name and title", bool(author or title))):
            b = QPushButton(text)
            b.setEnabled(bool(on))
            b.clicked.connect(lambda _=False, k=key, btn=b: (self.actions.add(k), btn.setEnabled(False), btn.setText("✓ " + btn.text())))
            row.addWidget(b)
        v.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.accept)
        bb.accepted.connect(self.accept)
        v.addWidget(bb)


class SpellDialog(QDialog):
    """Step through the misspelled words."""
    def __init__(self, edit, code, personal_path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Spelling")
        self.edit, self.code, self.pp = edit, code, personal_path
        self.hit = None
        v = QVBoxLayout(self)
        self.word = QLabel("")
        f = self.word.font()
        f.setBold(True)
        f.setPointSize(f.pointSize() + 2)
        self.word.setFont(f)
        v.addWidget(self.word)
        self.ctx = QLabel("")
        self.ctx.setWordWrap(True)
        v.addWidget(self.ctx)
        self.sug = QListWidget()
        self.sug.itemDoubleClicked.connect(lambda _it: self.change(False))
        v.addWidget(self.sug, 1)
        row = QHBoxLayout()
        for text, fn in (("Ignore", self.ignore), ("Ignore all", self.ignore_all), ("Add to dictionary", self.add),
                         ("Change", lambda: self.change(False)), ("Change all", lambda: self.change(True))):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, f=fn: f())
            row.addWidget(b)
        v.addLayout(row)
        self.resize(520, 330)
        self.pos = edit.textCursor().selectionStart() if edit.textCursor().hasSelection() else 0
        self.pos = 0
        self.advance()

    def advance(self):
        doc = self.edit.document()
        self.hit = rv.next_misspelling(doc, self.pos, self.code)
        if self.hit is None:
            self.word.setText("Spelling check finished.")
            self.ctx.setText("")
            self.sug.clear()
            return
        pos, n, w = self.hit
        self.word.setText(w)
        blk = doc.findBlock(pos)
        t = blk.text()
        a = pos - blk.position()
        self.ctx.setText(("…" if a > 30 else "") + t[max(0, a - 30):a] + "[" + w + "]" + t[a + n:a + n + 30])
        self.sug.clear()
        self.sug.addItems(rv.suggestions(w, self.code) or ["(no suggestions)"])
        self.sug.setCurrentRow(0)
        c = self.edit.textCursor()
        c.setPosition(pos)
        c.setPosition(pos + n, c.MoveMode.KeepAnchor)
        self.edit.setTextCursor(c)
        self.edit.ensureCursorVisible()

    def ignore(self):
        if self.hit:
            self.pos = self.hit[0] + self.hit[1]
            self.advance()

    def ignore_all(self):
        if self.hit:
            rv.ignored.add(self.hit[2].lower())
            self.pos = self.hit[0] + self.hit[1]
            self.advance()

    def add(self):
        if self.hit:
            rv.add_personal(self.hit[2], self.pp)
            self.pos = self.hit[0] + self.hit[1]
            self.advance()

    def change(self, every):
        it = self.sug.currentItem()
        if not self.hit or it is None or it.text().startswith("("):
            return
        pos, n, w = self.hit
        doc = self.edit.document()
        c = self.edit.textCursor()
        c.beginEditBlock()
        spots = [(pos, n)]
        if every:
            p, spots = pos + n, [(pos, n)]
            while True:
                nxt = rv.next_misspelling(doc, p, self.code)
                if nxt is None:
                    break
                if nxt[2] == w:
                    spots.append((nxt[0], nxt[1]))
                p = nxt[0] + nxt[1]
        for p, ln in sorted(spots, reverse=True):
            cc = self.edit.textCursor()
            cc.setPosition(p)
            cc.setPosition(p + ln, cc.MoveMode.KeepAnchor)
            cc.insertText(it.text())
        c.endEditBlock()
        self.pos = pos + len(it.text())
        self.advance()


class LegacyConvertDialog(QDialog):
    """Turn text typed in an old Ethiopic font (Power Ge'ez, Visual Ge'ez, Feedel …) into real Unicode Amharic."""
    def __init__(self, systems, fonts, has_selection, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Convert old Ethiopic font text")
        v = QVBoxLayout(self)
        v.addWidget(QLabel("Text typed with old fonts such as Ge'ez-1, VG2 Main or GeezNewA shows Latin-looking letters unless that font is\n"
                           "installed. This turns it into real Amharic letters that any Unicode font can show."))
        f = QFormLayout()
        self.how = QComboBox()
        self.how.addItem("Find the old fonts by their names (recommended)")
        for s in systems:
            self.how.addItem("Treat all of this text as " + s)
        self.systems = list(systems)
        self.out = QComboBox()
        self.out.setEditable(True)
        self.out.addItems(fonts)
        self.where = QComboBox()
        self.where.addItems(["The selected text", "The whole document"] if has_selection else ["The whole document"])
        f.addRow("Convert", self.how)
        f.addRow("Write it in", self.out)
        f.addRow("Where", self.where)
        v.addLayout(f)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.selection_only = has_selection

    def result_values(self):
        i = self.how.currentIndex()
        system = None if i == 0 else self.systems[i - 1]
        sel = self.selection_only and self.where.currentIndex() == 0
        return system, self.out.currentText().strip() or "Nyala", sel
