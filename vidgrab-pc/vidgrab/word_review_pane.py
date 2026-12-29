"""Right-hand pane of the new Editor listing comments or tracked changes; clicking an entry jumps to it."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QToolButton, QVBoxLayout

from . import editor_bridge as eb, editor_review as rv
from .word_frame import C


class ReviewPane(QFrame):
    closed = Signal()

    def __init__(self, canvas):
        super().__init__()
        self.canvas = canvas
        self.kind = "comments"
        self.setObjectName("wf_revp")
        self.setFixedWidth(300)
        self.setStyleSheet(f"""QFrame#wf_revp{{background:{C['ribbon']};}}
            QLabel{{background:transparent;color:{C['text']};}}
            QListWidget{{background:{C['ribbon']};color:{C['text']};border:none;}}
            QListWidget::item{{padding:5px;border-bottom:1px solid {C['line']};}}
            QListWidget::item:selected,QListWidget::item:hover{{background:{C['group']};}}
            QToolButton{{background:transparent;color:{C['text']};border:none;padding:2px 6px;}}
            QToolButton:hover{{background:{C['group']};}}""")
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 8, 8, 8)
        top = QHBoxLayout()
        self.title = QLabel("Comments")
        self.title.setStyleSheet(f"font-weight:700;color:{C['text']};")
        top.addWidget(self.title, 1)
        x = QToolButton()
        x.setText("\u2715")
        x.setToolTip("Close")
        x.clicked.connect(lambda: (self.setVisible(False), self.closed.emit()))
        top.addWidget(x)
        v.addLayout(top)
        self.list = QListWidget()
        self.list.itemClicked.connect(self._go)
        v.addWidget(self.list, 1)
        self.setVisible(False)

    def open_kind(self, kind):
        self.kind = kind
        self.title.setText("Comments" if kind == "comments" else "Reviewing")
        self.refresh()

    def refresh(self):
        self.list.clear()
        d = self.canvas.doc
        if self.kind == "comments":
            for a, e, note in eb.comment_ranges(d):
                snip = self._snip(a, e)
                it = QListWidgetItem(f"\u201c{snip}\u201d\n{note}")
                it.setData(Qt.UserRole, (a, e))
                self.list.addItem(it)
            empty = "No comments in this document."
        else:
            for s, e, kind, author, date in rv.revisions(d):
                it = QListWidgetItem(f"{'Inserted' if kind == 'ins' else 'Deleted'} \u2014 {author}\n{self._snip(s, e)}")
                it.setData(Qt.UserRole, (s, e))
                self.list.addItem(it)
            empty = "There are no tracked changes."
        if not self.list.count():
            it = QListWidgetItem(empty)
            it.setFlags(Qt.NoItemFlags)
            self.list.addItem(it)

    def _snip(self, a, e):
        t = rv._text(self.canvas.doc, a, e).replace("\n", " ").replace("\u2029", " ")
        return t if len(t) < 60 else t[:57] + "..."

    def _go(self, item):
        pos = item.data(Qt.UserRole)
        if not pos:
            return
        c = self.canvas
        c.cur.setPosition(pos[0])
        c.cur.setPosition(pos[1], QTextCursor.KeepAnchor)
        c.ensure_visible()
        c.update()
