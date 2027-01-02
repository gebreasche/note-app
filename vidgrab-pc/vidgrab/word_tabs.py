"""Several documents in the Editor: a thin tab bar above separate editors, one per document. Files dropped on the Editor open here."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QMessageBox, QStackedWidget, QTabBar, QToolButton, QVBoxLayout, QWidget

BAR_CSS = """
QWidget#wt_bar { background:#0f1f19; }
QTabBar::tab { background:#17302a; color:#cfe8dc; padding:5px 12px; margin:3px 2px 0 2px; border-top-left-radius:6px; border-top-right-radius:6px; max-width:240px; }
QTabBar::tab:selected { background:#2a5d49; color:#ffffff; }
QTabBar::tab:hover { background:#1f4a3b; }
QToolButton { color:#cfe8dc; background:transparent; border:none; font-size:16px; padding:2px 10px; }
QToolButton:hover { background:#1f4a3b; border-radius:6px; }
"""


class WordEditorHost(QWidget):
    """What the side menu's Editor entry shows. Every tab is a complete, separate WordEditorPage."""

    def __init__(self, win=None):
        super().__init__()
        self.win = win
        self.setAcceptDrops(True)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.bar_box = QWidget()
        self.bar_box.setObjectName("wt_bar")
        self.bar_box.setStyleSheet(BAR_CSS)
        h = QHBoxLayout(self.bar_box)
        h.setContentsMargins(6, 0, 6, 0)
        h.setSpacing(0)
        self.bar = QTabBar()
        self.bar.setTabsClosable(True)
        self.bar.setMovable(True)
        self.bar.setExpanding(False)
        self.bar.setDocumentMode(True)
        self.bar.currentChanged.connect(self._switch)
        self.bar.tabCloseRequested.connect(self.close_tab)
        self.bar.tabMoved.connect(self._moved)
        h.addWidget(self.bar)
        plus = QToolButton()
        plus.setText("＋")
        plus.setToolTip("New document in a new tab")
        plus.clicked.connect(lambda: self.new_tab())
        h.addWidget(plus)
        h.addStretch(1)
        v.addWidget(self.bar_box)
        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)
        self.pages = []
        self.new_tab(first=True)

    # ------------------------------------------------------------------ pages
    def _make_page(self, first=False):
        from .word_frame import WordEditorPage
        p = WordEditorPage(self.win)
        p.host = self
        if not first:
            p._recovery_asked = True              # the crashed-session offer is made once, by the first tab
        p.name_changed.connect(lambda name, p=p: self._rename(p, name))
        return p

    def new_tab(self, first=False):
        p = self._make_page(first)
        self.pages.append(p)
        self.stack.addWidget(p)
        self.bar.addTab(p.doc_name)
        self.bar.setCurrentIndex(len(self.pages) - 1)
        self._bar_visible()
        return p

    def current(self):
        i = self.stack.currentIndex()
        return self.pages[i] if 0 <= i < len(self.pages) else None

    def _switch(self, i):
        if 0 <= i < len(self.pages):
            self.stack.setCurrentWidget(self.pages[i])

    def _moved(self, a, b):
        self.pages[a], self.pages[b] = self.pages[b], self.pages[a]

    def _rename(self, page, name):
        if page in self.pages:
            i = self.pages.index(page)
            self.bar.setTabText(i, name)
            self.bar.setTabToolTip(i, getattr(page.files, "path", "") or name)

    def _bar_visible(self):
        self.bar_box.setVisible(len(self.pages) > 1)

    def close_tab(self, i):
        if not 0 <= i < len(self.pages):
            return
        p = self.pages[i]
        if not p.files.ask_discard():
            return
        if len(self.pages) == 1:                  # the last tab stays, as a fresh empty document
            p.files.new(force=True)
            return
        self.pages.pop(i)
        self.bar.removeTab(i)
        self.stack.removeWidget(p)
        p.files.timer.stop()
        p.deleteLater()
        self._bar_visible()

    def unsaved(self):
        return [p for p in self.pages if p.files.has_unsaved()]

    # ------------------------------------------------------------------ opening
    @staticmethod
    def _pristine(p):
        return not p.files.opening and not p.files.path and not p.files.has_unsaved() and not p.canvas.doc.toPlainText().strip()

    def open_paths(self, paths):
        """Each file gets its own tab; an untouched empty document is used for the first one."""
        paths = [str(x) for x in paths if x]
        for n, path in enumerate(paths):
            p = self.current()
            if p is None or not self._pristine(p):
                existing = next((q for q in self.pages if q.files.path and Path(q.files.path) == Path(path)), None)
                if existing is not None:
                    self.bar.setCurrentIndex(self.pages.index(existing))
                    continue
                p = self.new_tab()
            p.files.open_path_here(path)
        if paths:
            self.bar.setCurrentIndex(self.stack.currentIndex())

    def open_dialog(self):
        from .word_file import BOOK_FILTER
        files, _ = QFileDialog.getOpenFileNames(self, "Open documents", "", BOOK_FILTER)
        if files:
            self.open_paths(files)

    def add_files(self, paths):
        self.open_paths(paths)

    # ------------------------------------------------------------------ drag and drop
    def dragEnterEvent(self, e):  # noqa: N802
        if e.mimeData().hasUrls() and any(u.isLocalFile() for u in e.mimeData().urls()):
            e.acceptProposedAction()

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, e):  # noqa: N802
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile() and Path(u.toLocalFile()).is_file()]
        if files:
            e.acceptProposedAction()
            self.open_paths(files)
