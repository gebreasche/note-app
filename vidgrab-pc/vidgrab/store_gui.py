"""Books & Apps page: search free, legal catalogs and download straight into the queue."""
import webbrowser

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QScrollArea,
                               QStackedWidget, QVBoxLayout, QWidget)

from . import store
from .widgets import ElidedLabel, load_thumb, run_bg


class ResultCard(QFrame):
    def __init__(self, view, result):
        super().__init__()
        self.view, self.r = view, result
        self.setObjectName("card")
        lay = QHBoxLayout(self)
        self.thumb = QLabel()
        load_thumb(self.thumb, result.thumb, (60, 84) if result.category == "Book" else (64, 64),
                   "📖" if result.category == "Book" else "📱")
        lay.addWidget(self.thumb)
        mid = QVBoxLayout()
        t = ElidedLabel(result.title)
        t.setObjectName("title")
        t.setText(result.title)
        s = ElidedLabel(result.subtitle)
        s.setObjectName("sub")
        s.setText(result.subtitle)
        self.note = ElidedLabel("From " + result.source)
        self.note.setObjectName("sub")
        self.note.setText("From " + result.source)
        for w in (t, s, self.note):
            mid.addWidget(w)
        lay.addLayout(mid, 1)
        if result.page_url:
            pg = QPushButton("Open page")
            pg.clicked.connect(lambda: webbrowser.open(result.page_url))
            lay.addWidget(pg)
        self.btn = QPushButton("⬇ Download ▾")
        self.btn.setObjectName("primary")
        self.btn.clicked.connect(self._clicked)
        lay.addWidget(self.btn)

    def _clicked(self):
        if self.r.options is not None:
            self._menu(self.r.options)
            return
        self.btn.setText("Loading…")
        self.btn.setEnabled(False)
        run_bg(self.r.fetch, self._loaded, self._load_failed)

    def _loaded(self, opts):
        self.r.options = opts
        self._reset()
        self._menu(opts)

    def _load_failed(self, msg):
        self._reset()
        self.note.setText("⚠ " + msg)

    def _reset(self):
        self.btn.setEnabled(True)
        self.btn.setText("⬇ Download ▾")

    def _menu(self, opts):
        m = QMenu(self)
        for o in opts:
            m.addAction(o.label, lambda o=o: self.pick(o))
        m.exec(self.btn.mapToGlobal(QPoint(0, self.btn.height())))

    def pick(self, opt):
        self.view.win.queue_option(self.r, opt)
        self.note.setText("✓ Added to Downloads — " + opt.label.split(" ·")[0])


class CatalogView(QWidget):
    placeholder = ""

    def __init__(self, win):
        super().__init__()
        self.win = win
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)
        row = QHBoxLayout()
        self.q = QLineEdit()
        self.q.setPlaceholderText(self.placeholder)
        self.q.returnPressed.connect(self.run)
        go = QPushButton("Search")
        go.setObjectName("primary")
        go.clicked.connect(self.run)
        row.addWidget(self.q, 1)
        self.controls = QHBoxLayout()
        row.addLayout(self.controls)
        row.addWidget(go)
        v.addLayout(row)
        self.notice = QLabel("")
        self.notice.setObjectName("sub")
        self.notice.setWordWrap(True)
        v.addWidget(self.notice)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        host = QWidget()
        self.lay = QVBoxLayout(host)
        self.lay.setContentsMargins(0, 4, 6, 4)
        self.lay.setSpacing(8)
        self.hint = QLabel(self.hint_text)
        self.hint.setObjectName("empty")
        self.hint.setAlignment(Qt.AlignCenter)
        self.lay.addWidget(self.hint)
        self.lay.addStretch(1)
        self.area.setWidget(host)
        v.addWidget(self.area, 1)

    def combo(self, items, tip=""):
        c = QComboBox()
        c.addItems(items)
        c.setToolTip(tip)
        self.controls.addWidget(c)
        return c

    def run(self):
        q = self.q.text().strip()
        if not q:
            return
        self.clear()
        self.hint.setText("Searching…")
        self.hint.show()
        run_bg(lambda: self.do_search(q), self.show_results,
               lambda msg: (self.hint.setText("⚠ " + msg), self.hint.show()))

    def clear(self):
        for i in reversed(range(self.lay.count())):
            w = self.lay.itemAt(i).widget()
            if isinstance(w, ResultCard):
                w.setParent(None)
                w.deleteLater()

    def show_results(self, results):
        self.clear()
        if not results:
            self.hint.setText("Nothing found. Try different words.")
            self.hint.show()
            return
        self.hint.hide()
        for i, r in enumerate(results):
            self.lay.insertWidget(i, ResultCard(self, r))


class BooksView(CatalogView):
    placeholder = "Search books by title or author…"
    hint_text = ("📚\n\nSearch millions of free books.\nProject Gutenberg and the Internet Archive — "
                 "public-domain and openly shared books\nin EPUB, PDF, Kindle and more.")

    def __init__(self, win):
        super().__init__(win)
        self.source = self.combo(["All free sources", "Project Gutenberg", "Internet Archive"])
        self.lang = self.combo(list(store.LANGS))
        self.notice.setText("These sources only list books that are free to download legally. "
                            "For a book from elsewhere, paste its direct link in the box at the top.")

    def do_search(self, q):
        return store.search_books(q, self.source.currentText(), self.lang.currentText())


class AppsView(CatalogView):
    placeholder = "Search apps and programs…"
    hint_text = ("📱\n\nFind Android apps (APK) and Windows programs.\nOpen-source apps from F-Droid, and "
                 "releases published\nby the developers on GitHub.")

    def __init__(self, win):
        super().__init__(win)
        self.platform = self.combo(["Android (APK)", "Windows (EXE / MSI / ZIP)", "Any"])
        self.source = self.combo(["F-Droid (open source)", "GitHub releases"])
        self.platform.currentTextChanged.connect(self._plat)
        self.notice.setText("⚠ Only install apps from sources you trust. After downloading a program, use "
                            "Library → Verify to check its fingerprint on VirusTotal.")

    def _plat(self, t):
        self.source.clear()
        self.source.addItems(["F-Droid (open source)", "GitHub releases"] if t.startswith("Android")
                             else ["GitHub releases"])

    def do_search(self, q):
        return store.search_apps(q, self.platform.currentText(), self.source.currentText())


class StorePage(QWidget):
    def __init__(self, win):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        title = QLabel("Books & Apps")
        title.setObjectName("h1")
        head.addWidget(title)
        head.addSpacing(16)
        self.stack = QStackedWidget()
        self.views = {"books": BooksView(win), "apps": AppsView(win)}
        self.btns = {}
        for key, text in (("books", "📚  Books"), ("apps", "📱  Apps && software")):
            b = QPushButton(text)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.show_view(k))
            head.addWidget(b)
            self.btns[key] = b
            self.stack.addWidget(self.views[key])
        head.addStretch(1)
        v.addLayout(head)
        v.addWidget(self.stack, 1)
        self.show_view("books")

    def show_view(self, key):
        self.stack.setCurrentWidget(self.views[key])
        for k, b in self.btns.items():
            b.setChecked(k == key)
