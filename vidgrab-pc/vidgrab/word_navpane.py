"""The Navigation pane (View → Navigation Pane): headings, pages and search results of the open document."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout

from .word_actions import STYLE
from .word_frame import C
from .word_design_actions import HEADING_STYLES


class NavPane(QFrame):
    def __init__(self, canvas):
        super().__init__()
        self.canvas = canvas
        self.mode = "headings"
        self.setFixedWidth(250)
        self.setStyleSheet(f"""QFrame{{background:{C['ribbon']};}}
            QLabel{{background:transparent;color:{C['text']};font-weight:700;}}
            QLineEdit{{background:{C['page'] if 'page' in C else '#ffffff'};color:#111;border:1px solid {C['line']};padding:3px;}}
            QListWidget{{background:{C['ribbon']};color:{C['text']};border:none;}}
            QListWidget::item{{padding:4px;}}
            QListWidget::item:selected,QListWidget::item:hover{{background:{C['group']};}}
            QPushButton{{background:transparent;color:{C['sub']};border:none;padding:4px 6px;}}
            QPushButton:checked{{color:{C['hot']};border-bottom:2px solid {C['hot']};}}""")
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 8, 8, 8)
        v.addWidget(QLabel("Navigation"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search document")
        self.search.textChanged.connect(self._search_changed)
        v.addWidget(self.search)
        row = QHBoxLayout()
        self.btns = {}
        for key, text in (("headings", "Headings"), ("pages", "Pages"), ("results", "Results")):
            b = QPushButton(text)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self.show_mode(k))
            row.addWidget(b)
            self.btns[key] = b
        v.addLayout(row)
        self.list = QListWidget()
        self.list.itemClicked.connect(self._go)
        v.addWidget(self.list, 1)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self.refresh)
        canvas.text_changed.connect(lambda: self.isVisible() and self._timer.start())
        self.show_mode("headings")

    def show_mode(self, mode):
        self.mode = mode
        for k, b in self.btns.items():
            b.setChecked(k == mode)
        self.refresh()

    def showEvent(self, e):
        super().showEvent(e)
        self.refresh()

    def _search_changed(self, text):
        self.show_mode("results" if text.strip() else "headings")

    def refresh(self):
        self.list.clear()
        {"headings": self._headings, "pages": self._pages, "results": self._results}[self.mode]()
        if not self.list.count():
            it = QListWidgetItem({"headings": "No headings. Give text a Heading style to see it here.", "pages": "",
                                  "results": "No results." if self.search.text().strip() else "Type a word to search."}[self.mode])
            it.setFlags(Qt.NoItemFlags)
            self.list.addItem(it)

    def _add(self, text, pos, indent=0):
        it = QListWidgetItem("    " * indent + text)
        it.setData(Qt.UserRole, pos)
        self.list.addItem(it)

    def _headings(self):
        blk = self.canvas.doc.begin()
        while blk.isValid():
            lvl = blk.blockFormat().headingLevel()
            st = blk.blockFormat().property(STYLE) if blk.blockFormat().hasProperty(STYLE) else ""
            if blk.text().strip() and (lvl or st in HEADING_STYLES):
                self._add(blk.text().strip(), blk.position(), max(0, (lvl or {"h2": 2, "h3": 3}.get(st, 1)) - 1))
            blk = blk.next()

    def _pages(self):
        c = self.canvas
        lay = c.doc.documentLayout()
        for i, top in enumerate(c.starts()[::c.ncols()]):
            pos = lay.hitTest(__import__("PySide6.QtCore", fromlist=["QPointF"]).QPointF(2, top + 1), Qt.FuzzyHit)
            blk = c.doc.findBlock(max(0, pos))
            self._add(f"Page {i + 1}   {blk.text().strip()[:28]}", max(0, pos))

    def _results(self):
        q = self.search.text().strip().lower()
        if not q:
            return
        text = self.canvas.doc.toPlainText()
        low, i, n = text.lower(), 0, 0
        while n < 200:
            i = low.find(q, i)
            if i < 0:
                break
            s = text[max(0, i - 20):i + len(q) + 30].replace("\n", " ").replace("\u2029", " ")
            self._add("…" + s + "…", i)
            self.list.item(self.list.count() - 1).setData(Qt.UserRole + 1, len(q))
            i += max(1, len(q))
            n += 1

    def _go(self, item):
        pos = item.data(Qt.UserRole)
        if pos is None:
            return
        c = self.canvas
        n = item.data(Qt.UserRole + 1) or 0
        c.cur.setPosition(pos)
        if n:
            c.cur.setPosition(pos + n, QTextCursor.KeepAnchor)
        c.setFocus()
        c.ensure_visible()
        c.update()
