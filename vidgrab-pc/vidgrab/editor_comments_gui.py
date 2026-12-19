"""List of the comments in the editor: jump to one, edit it or delete it."""
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QDialog, QHBoxLayout, QInputDialog, QLabel, QListWidget, QPushButton, QVBoxLayout

from . import editor_bridge as eb


class CommentsDialog(QDialog):
    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.setWindowTitle("Comments")
        self.resize(560, 380)
        v = QVBoxLayout(self)
        self.hint = QLabel()
        v.addWidget(self.hint)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _i: self.go())
        v.addWidget(self.list, 1)
        row = QHBoxLayout()
        for text, fn in (("Go to", self.go), ("Edit…", self.edit), ("Delete", self.delete), ("Close", self.accept)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, f=fn: f())
            row.addWidget(b)
        v.addLayout(row)
        self.fill()

    def fill(self):
        self.items = eb.comment_ranges(self.page.edit.document())
        self.list.clear()
        doc = self.page.edit.document()
        for a, e, note in self.items:
            c = QTextCursor(doc)
            c.setPosition(a)
            c.setPosition(e, QTextCursor.KeepAnchor)
            quote = c.selectedText().replace("\u2029", " ")
            if len(quote) > 40:
                quote = quote[:40] + "…"
            self.list.addItem(f"“{quote}” — {note.splitlines()[0] if note else ''}")
        self.hint.setText(f"{len(self.items)} comment(s). Select text in the document and press 💬 Comment to add one." if self.items
                          else "No comments yet. Select text in the document and press 💬 Comment to add one.")

    def _cur(self):
        r = self.list.currentRow()
        return self.items[r] if 0 <= r < len(self.items) else None

    def go(self):
        it = self._cur()
        if it:
            c = QTextCursor(self.page.edit.document())
            c.setPosition(it[0])
            c.setPosition(it[1], QTextCursor.KeepAnchor)
            self.page.edit.setTextCursor(c)
            self.page.edit.setFocus()

    def edit(self):
        it = self._cur()
        if not it:
            return
        text, ok = QInputDialog.getMultiLineText(self, "Comment", "Comment (leave empty to delete it):", it[2])
        if ok:
            self.page._set_comment(it[0], it[1], text.strip())
            self.fill()

    def delete(self):
        it = self._cur()
        if it:
            self.page._set_comment(it[0], it[1], "")
            self.fill()
