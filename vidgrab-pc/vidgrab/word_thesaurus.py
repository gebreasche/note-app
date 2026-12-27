"""The Thesaurus pane of the new Editor: type or select a word, see its meanings and the words that mean the same."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QToolButton, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout)

from . import thesaurus
from .word_frame import C


class ThesaurusPane(QFrame):
    insert = Signal(str)                               # the user chose a word to put in the document
    closed = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("wf_thes")
        self.setFixedWidth(300)
        self.setStyleSheet(f"""QFrame#wf_thes{{background:{C['ribbon']};}}
            QLabel{{background:transparent;color:{C['text']};}}
            QLineEdit{{background:{C['tabs']};color:{C['text']};border:1px solid {C['line']};border-radius:2px;padding:3px;}}
            QTreeWidget{{background:{C['ribbon']};color:{C['text']};border:none;}}
            QTreeWidget::item{{padding:2px;}} QTreeWidget::item:hover{{background:{C['group']};}}
            QToolButton{{background:transparent;color:{C['text']};border:none;padding:2px 6px;}}
            QToolButton:hover{{background:{C['group']};}}""")
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 8, 8, 8)
        top = QHBoxLayout()
        title = QLabel("Thesaurus")
        title.setStyleSheet(f"font-weight:700;color:{C['text']};")
        top.addWidget(title, 1)
        x = QToolButton()
        x.setText("\u2715")
        x.setToolTip("Close")
        x.clicked.connect(lambda: (self.setVisible(False), self.closed.emit()))
        top.addWidget(x)
        v.addLayout(top)
        self.box = QLineEdit()
        self.box.setPlaceholderText("Search for a word")
        self.box.returnPressed.connect(lambda: self.look_up(self.box.text()))
        v.addWidget(self.box)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        v.addWidget(self.note)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setWordWrap(True)
        self.tree.itemClicked.connect(self._clicked)
        v.addWidget(self.tree, 1)
        self.setVisible(False)

    def look_up(self, word):
        word = (word or "").strip()
        self.box.setText(word)
        self.tree.clear()
        if not thesaurus.available():
            self.note.setText("The thesaurus data file is missing from this copy of the app.")
            return []
        if not word:
            self.note.setText("Select a word in the document, or type one above.")
            return []
        meanings = thesaurus.lookup(word)
        if not meanings:
            self.note.setText(f"No results for \u201c{word}\u201d.")
            return []
        self.note.setText("")
        head = QFont(self.font())
        head.setBold(True)
        last = None
        for m in meanings:
            if m["label"] != last:
                last = m["label"]
                pos = QTreeWidgetItem(self.tree, [f"{m['word']} ({last})"])
                pos.setFont(0, head)
                pos.setFlags(Qt.ItemIsEnabled)
                self.tree.addTopLevelItem(pos)
            node = QTreeWidgetItem(pos, [m["gloss"]])
            node.setFlags(Qt.ItemIsEnabled)
            node.setForeground(0, self.palette().mid())
            for w in m["words"]:
                it = QTreeWidgetItem(node, [w])
                it.setData(0, Qt.UserRole, w)
            for w in m["antonyms"]:
                it = QTreeWidgetItem(node, [f"{w} (Antonym)"])
                it.setData(0, Qt.UserRole, w)
            node.setExpanded(True)
        self.tree.expandAll()
        return meanings

    def _clicked(self, item, _col):
        w = item.data(0, Qt.UserRole)
        if not w:
            return
        m = QMenu(self)
        m.addAction("Insert", lambda: self.insert.emit(w))
        m.addAction("Copy", lambda: QGuiApplication.clipboard().setText(w))
        m.addAction("Look Up", lambda: self.look_up(w))
        m.popup(self.tree.viewport().mapToGlobal(self.tree.visualItemRect(item).bottomLeft()))
