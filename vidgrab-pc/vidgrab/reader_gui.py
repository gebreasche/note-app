"""Reader tab: several books open side by side in tabs. `BookTab` is one open book; `ReaderPage` holds the tabs,
the look settings, the recent-books list and the Reader's own Private (Incognito) switch."""
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QMenu, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QSpinBox, QStackedWidget, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                               QWidget)

from .media import MediaError
from .helpers import HelperNeeded
from .ocr import IMAGE_EXTS, has_layer as ocr_has_layer
from .reader_convert import CONVERT_EXTS
from .reader_doc import READER_FILTER, BookDoc
from . import reader_notes as rn
from .reader_notes_gui import BookmarksPanel, NotesController
from .reader_appearance import AppearancePopup
from .reader_state import ReaderState
from .reader_style import ReaderStyle
from .reader_search import SearchJob
from .reader_thumbs import ThumbsPanel
from .reader_view import PageView
from .widgets import ElidedLabel

ZOOMS = [("Fit width", None), ("50%", 0.5), ("75%", 0.75), ("100%", 1.0), ("125%", 1.25), ("150%", 1.5),
         ("200%", 2.0), ("300%", 3.0)]


def _label(text, name="sub"):
    l = QLabel(text)
    l.setObjectName(name)
    return l


class BookTab(QWidget):
    """One open book: its own view, contents, search, notes and bookmarks."""
    message = Signal(str)            # text for the Reader's message line
    review_requested = Signal()
    ocr_requested = Signal(str)       # the PDF/picture to recognise text in
    helper_needed = Signal(str, str)  # helper key, file: this file can be opened once the helper is downloaded
    titled = Signal(object)          # the tab's label may need updating

    def __init__(self, host):
        super().__init__()
        self.host, self.doc = host, None
        self.path = ""
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        bar = QHBoxLayout()
        self.panel_btn = QPushButton("☰")
        self.panel_btn.setCheckable(True)
        self.panel_btn.setFixedWidth(44)
        self.panel_btn.setToolTip("Contents and search (Ctrl+F)")
        self.review_btn = QPushButton("✏ Review text")
        self.review_btn.setToolTip("Check the words the text recognition was unsure about, and correct them")
        self.review_btn.setVisible(False)
        self.review_btn.clicked.connect(self.review_requested.emit)
        self.speak_btn = QPushButton("🔊")
        self.speak_btn.setFixedWidth(44)
        self.speak_btn.setToolTip("Read aloud from the selected text or the page in view (uses the voices installed on this computer)")
        self.speak_btn.clicked.connect(self.toggle_speak)
        self.mark_btn = QPushButton("🔖")
        self.mark_btn.setCheckable(True)
        self.mark_btn.setFixedWidth(44)
        self.mark_btn.setToolTip("Bookmark this page (Ctrl+D)")
        self.mark_btn.clicked.connect(self.toggle_bookmark)
        self.title = ElidedLabel("")
        self.title.setObjectName("title")
        self.page_spin = QSpinBox()
        self.page_spin.setMinimum(1)
        self.page_spin.setKeyboardTracking(False)
        self.page_spin.setFixedWidth(70)
        self.page_spin.setButtonSymbols(QSpinBox.NoButtons)
        self.page_spin.setAlignment(Qt.AlignCenter)
        self.page_total = _label("/ 0")
        self.zoom_box = QComboBox()
        for text, _ in ZOOMS:
            self.zoom_box.addItem(text)
        self.zoom_box.setFixedWidth(110)
        self.smaller_text = QPushButton("A−")
        self.bigger_text = QPushButton("A+")
        for b in (self.smaller_text, self.bigger_text):
            b.setFixedWidth(44)
            b.setToolTip("Text size (for e-books that reflow)")
        bar.addWidget(self.panel_btn)
        bar.addSpacing(10)
        bar.addWidget(self.title, 1)
        bar.addWidget(self.review_btn)
        bar.addWidget(self.speak_btn)
        bar.addWidget(self.mark_btn)
        bar.addWidget(_label("Page"))
        bar.addWidget(self.page_spin)
        bar.addWidget(self.page_total)
        bar.addSpacing(10)
        bar.addWidget(self.zoom_box)
        bar.addWidget(self.smaller_text)
        bar.addWidget(self.bigger_text)
        v.addLayout(bar)

        self.scan_bar = QFrame()
        self.scan_bar.setObjectName("card")
        sb = QHBoxLayout(self.scan_bar)
        sb.setContentsMargins(12, 8, 12, 8)
        self.scan_text = QLabel("This book looks scanned: it is only pictures, so you can't search, select or highlight "
                                "its text yet.")
        self.scan_text.setWordWrap(True)
        self.scan_btn = QPushButton("🔠 Recognise text…")
        self.scan_btn.setObjectName("primary")
        self.scan_btn.clicked.connect(self.request_ocr)
        self.scan_x = QPushButton("Not now")
        self.scan_x.clicked.connect(lambda: self.scan_bar.setVisible(False))
        sb.addWidget(self.scan_text, 1)
        sb.addWidget(self.scan_btn)
        sb.addWidget(self.scan_x)
        self.scan_bar.setVisible(False)
        v.addWidget(self.scan_bar)

        self.speak_bar = None                      # made the first time Read aloud is used
        self.view = PageView()
        body = QHBoxLayout()
        body.setSpacing(8)
        self.panel = self._build_panel()
        self.panel.setVisible(False)
        body.addWidget(self.panel)
        body.addWidget(self.view, 1)
        v.addLayout(body, 1)

        self.view.page_changed.connect(self._page_changed)
        self.view.zoom_changed.connect(self._zoom_changed)
        self.page_spin.valueChanged.connect(lambda n: self.view.goto_page(n - 1))
        self.zoom_box.activated.connect(self._zoom_picked)
        self.smaller_text.clicked.connect(lambda: self._text_size(-0.5))
        self.bigger_text.clicked.connect(lambda: self._text_size(+0.5))
        self.panel_btn.toggled.connect(self.panel.setVisible)
        self.notes = NotesController(self.view, self)
        self.panel_stack.addWidget(self.notes.widget)
        self.tab_notes.clicked.connect(lambda: self.show_panel(2))
        self.marks = BookmarksPanel(self.view, self)
        self.panel_stack.addWidget(self.marks.widget)
        self.tab_marks.clicked.connect(lambda: self.show_panel(3))
        self.thumbs = ThumbsPanel(self.view)
        self.panel_stack.addWidget(self.thumbs.widget)          # index 4
        self.tab_pages.clicked.connect(lambda: self.show_panel(4))
        self.marks.changed.connect(self._marks_changed)
        self.state, self.style = host.state, host.style
        self.view.set_theme(self.style.colors())
        self._pos_timer = QTimer(self)
        self._pos_timer.setSingleShot(True)
        self._pos_timer.setInterval(800)
        self._pos_timer.timeout.connect(self._save_position)
        self.view.verticalScrollBar().valueChanged.connect(lambda _v: self._pos_timer.start())
        mk = QShortcut(QKeySequence("Ctrl+D"), self)
        mk.setContext(Qt.WidgetWithChildrenShortcut)
        mk.activated.connect(self.toggle_bookmark)
        self.notes.changed.connect(self._notes_changed)
        self.search = SearchJob(self)
        self.search.hits_found.connect(self._hits_found)
        self.search.progress.connect(self._search_progress)
        self.search.finished.connect(self._search_finished)
        self.hits, self.cur_hit, self._marks, self._start_page = [], -1, {}, 0
        self.notes.set_incognito(host.private)
        self.marks.set_incognito(host.private)
        sc = QShortcut(QKeySequence.Find, self)
        sc.setContext(Qt.WidgetWithChildrenShortcut)
        sc.activated.connect(self.focus_search)
        self._set_controls(False)

    def reload_notes(self):
        """Pick up highlights and bookmarks that a sync changed on disk."""
        for st in {id(x): x for x in (self.notes.store, self.marks.store) if x}.values():
            st.items, st.bookmarks, st.warning = [], [], ""
            st._load()
        if self.doc:
            self.notes.refresh()
            self.marks.refresh()
            self._notes_changed()

    # --- read aloud
    def toggle_speak(self):
        if not self.doc:
            return
        if self.speak_bar is None:
            from .speech_read_gui import SpeakBar
            self.speak_bar = SpeakBar(self)
            self.layout().insertWidget(2, self.speak_bar)
        if self.speak_bar.isVisible() and self.speak_bar.reader.state != "stopped":
            self.speak_bar.close_bar()
        else:
            self.speak_bar.begin()

    def stop_speaking(self):
        if self.speak_bar is not None:
            self.speak_bar.close_bar()

    # --- side panel
    def _build_panel(self):
        panel = QWidget()
        panel.setFixedWidth(380)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        seg = QHBoxLayout()
        self.tab_toc = QPushButton("Contents")
        self.tab_pages = QPushButton("Pages")
        self.tab_find = QPushButton("Search")
        self.tab_notes = QPushButton("Notes")
        self.tab_marks = QPushButton("Marks")
        for b in (self.tab_toc, self.tab_pages, self.tab_find, self.tab_notes, self.tab_marks):
            b.setStyleSheet("padding: 7px 4px; font-size: 12px;")
            b.setObjectName("seg")
            b.setCheckable(True)
            seg.addWidget(b)
        lay.addLayout(seg)
        self.panel_stack = QStackedWidget()
        # contents
        self.toc = QTreeWidget()
        self.toc.setHeaderHidden(True)
        self.toc.setIndentation(16)
        self.toc.setStyleSheet("QTreeWidget::item{padding:4px 2px;} "
                               "QTreeWidget::item:selected{background:rgba(34,209,124,0.28);color:#ffffff;}")
        self.toc.itemClicked.connect(lambda it, _c: self.view.goto_page(it.data(0, Qt.UserRole)))
        self.toc_empty = _label("This book has no contents list.", "sub")
        self.toc_empty.setAlignment(Qt.AlignCenter)
        self.toc_make = QPushButton("Make a contents list from the page layout")
        self.toc_make.setToolTip("Looks for chapter titles by their size and wording. It is a guess, so check it.")
        self.toc_make.clicked.connect(self.make_toc)
        toc_page = QWidget()
        tl = QVBoxLayout(toc_page)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.addWidget(self.toc)
        tl.addWidget(self.toc_empty)
        tl.addWidget(self.toc_make)
        # search
        find_page = QWidget()
        fl = QVBoxLayout(find_page)
        fl.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("Search this book…")
        self.find_edit.setClearButtonEnabled(True)
        self.find_edit.returnPressed.connect(self.run_search)
        self.find_edit.textChanged.connect(lambda t: self.clear_search() if not t else None)
        self.prev_btn = QPushButton("↑")
        self.next_btn = QPushButton("↓")
        for b in (self.prev_btn, self.next_btn):
            b.setFixedWidth(36)
        self.prev_btn.setToolTip("Previous match (Shift+F3)")
        self.next_btn.setToolTip("Next match (F3)")
        self.prev_btn.clicked.connect(lambda: self.step_hit(-1))
        self.next_btn.clicked.connect(lambda: self.step_hit(+1))
        row.addWidget(self.find_edit, 1)
        row.addWidget(self.prev_btn)
        row.addWidget(self.next_btn)
        fl.addLayout(row)
        self.find_status = _label("Type a word or phrase and press Enter.")
        self.find_status.setWordWrap(True)
        fl.addWidget(self.find_status)
        self.hit_list = QListWidget()
        self.hit_list.setWordWrap(True)
        self.hit_list.setUniformItemSizes(False)
        self.hit_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.hit_list.setStyleSheet("QListWidget::item{padding:5px 4px;} "
                                    "QListWidget::item:selected{background:rgba(34,209,124,0.28);color:#ffffff;}")
        self.hit_list.currentRowChanged.connect(self._hit_row_changed)
        fl.addWidget(self.hit_list, 1)
        self.panel_stack.addWidget(toc_page)
        self.panel_stack.addWidget(find_page)
        lay.addWidget(self.panel_stack, 1)
        self.tab_toc.clicked.connect(lambda: self.show_panel(0))
        self.tab_find.clicked.connect(lambda: self.show_panel(1))
        self.show_panel(0)
        for key, step in ((Qt.Key_F3, 1),):
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(lambda s=step: self.step_hit(s))
        sc2 = QShortcut(QKeySequence("Shift+F3"), self)
        sc2.setContext(Qt.WidgetWithChildrenShortcut)
        sc2.activated.connect(lambda: self.step_hit(-1))
        return panel

    def show_panel(self, i):
        self.panel_stack.setCurrentIndex(i)
        self.tab_toc.setChecked(i == 0)
        self.tab_find.setChecked(i == 1)
        self.tab_notes.setChecked(i == 2)
        self.tab_marks.setChecked(i == 3)
        self.tab_pages.setChecked(i == 4)
        if i == 4:
            self.thumbs.showEvent()
            self.thumbs.show_page(self.view.current_page())

    def focus_search(self):
        if not self.doc:
            return
        self.panel_btn.setChecked(True)
        self.show_panel(1)
        self.find_edit.setFocus()
        self.find_edit.selectAll()

    SCAN_TEXT = ("This book looks scanned: it is only pictures, so you can't search, select or highlight its text yet.")
    OLDFONT_TEXT = ("The text of this file is in an old (non-Unicode) Amharic font, so copying, searching and reading aloud "
                    "give marks instead of Amharic. Recognise the text to replace it with real Amharic; the pages keep their look.")

    def _offer_ocr(self, doc):
        """Show the notice that offers text recognition: for scanned books and for old-font Amharic text."""
        try:
            if doc.looks_scanned():
                self.scan_text.setText(self.SCAN_TEXT)
                return True
            if doc.has_old_font_text():
                fonts = doc.old_font_info()["fonts"]
                extra = (f" The file does not include the font ({', '.join(fonts[:2])}), so it may also show wrongly here."
                         if fonts else "")
                self.scan_text.setText(self.OLDFONT_TEXT + extra)
                return True
        except Exception:  # noqa: BLE001
            pass
        return False

    def request_ocr(self):
        """The PDF or picture to read for text: the file itself, or the PDF copy a DjVu etc. is read from."""
        if not self.doc:
            return
        src = self.doc.source if Path(self.doc.source).suffix.lower() in (".pdf", *IMAGE_EXTS) else self.path
        self.ocr_requested.emit(src)

    def make_toc(self):
        if not self.doc:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            guess = self.doc.guess_outline()
        finally:
            QApplication.restoreOverrideCursor()
        if not guess:
            self.toc_empty.setText("No chapter titles could be found. This book may have no headings.")
            return
        self._guessed = guess
        self.fill_toc()
        self.message.emit(f"Made a contents list with {len(guess)} entries (a guess from the page layout).")

    def fill_toc(self):
        self.toc.clear()
        outline = self.doc.outline() if self.doc else []
        if not outline and getattr(self, "_guessed", None):
            outline = self._guessed
        stack = []     # (level, item)
        for o in outline:
            item = QTreeWidgetItem([o.title])
            item.setData(0, Qt.UserRole, o.page)
            item.setToolTip(0, f"{o.title} — page {o.page + 1}")
            while stack and stack[-1][0] >= o.level:
                stack.pop()
            (stack[-1][1].addChild(item) if stack else self.toc.addTopLevelItem(item))
            stack.append((o.level, item))
        self.toc.expandToDepth(0)
        self.toc_empty.setVisible(not outline)
        self.toc_make.setVisible(not outline and bool(self.doc))
        self.toc.setVisible(bool(outline))

    # --- search
    def run_search(self, start_page=None):
        text = self.find_edit.text().strip()
        if not (self.doc and text):
            return
        self.clear_search(keep_text=True)
        self._start_page = self.view.current_page() if start_page is None else start_page
        self.find_status.setText("Searching…")
        self.search.start(self.doc, text)

    def search_and_go(self, term, page, pages):
        """Opened from a library search result: search the book for `term` and land on the match nearest that page
        (e-books are laid out differently from when they were indexed, so the place is found by proportion)."""
        if not (self.doc and term):
            return
        hint = page if not self.doc.reflowable or not pages else int(round(page / pages * self.doc.page_count))
        hint = max(0, min(self.doc.page_count - 1, hint))
        self.view.goto_page(hint)
        self.panel_btn.setChecked(True)
        self.show_panel(1)
        self.find_edit.setText(term)
        self.run_search(start_page=hint)

    def clear_search(self, keep_text=False):
        self.search.cancel()
        self.hits, self.cur_hit = [], -1
        self.hit_list.blockSignals(True)
        self.hit_list.clear()
        self.hit_list.blockSignals(False)
        self.view.set_marks({}, None)
        if not keep_text:
            self.find_status.setText("Type a word or phrase and press Enter.")

    def _hits_found(self, hits):
        base = len(self.hits)
        self.hit_list.blockSignals(True)
        for h in hits:
            item = QListWidgetItem(f"p. {h.page + 1} · {h.snippet}")
            item.setToolTip(h.snippet)
            self.hit_list.addItem(item)
        self.hit_list.blockSignals(False)
        self.hits += hits
        marks = {}
        for h in self.hits:
            marks.setdefault(h.page, []).append(h.rect)
        self._marks = marks
        self.view.set_marks(marks, self._active_key())
        if self.cur_hit < 0:          # jump to the first match at or after the page being read
            for k in range(base, len(self.hits)):
                if self.hits[k].page >= self._start_page:
                    self.select_hit(k)
                    break

    def _active_key(self):
        if self.cur_hit < 0:
            return None
        h = self.hits[self.cur_hit]
        return (h.page, sum(1 for x in self.hits[:self.cur_hit] if x.page == h.page))

    def _search_progress(self, done, total, count):
        if self.search.running:
            self.find_status.setText(f"Searching… page {done} of {total} · {count} found")

    def _search_finished(self, count, capped):
        if count and self.cur_hit < 0:
            self.select_hit(0)
        if not count:
            self.find_status.setText(f"No results for “{self.find_edit.text().strip()}”.")
        else:
            self.find_status.setText((f"{count}+ results (showing the first {count})" if capped else
                                      f"{count} result" + ("s" if count != 1 else "")) + " · F3 next, Shift+F3 previous")

    def select_hit(self, i):
        if not self.hits:
            return
        i = i % len(self.hits)
        self.cur_hit = i
        self.hit_list.blockSignals(True)
        self.hit_list.setCurrentRow(i)
        self.hit_list.blockSignals(False)
        h = self.hits[i]
        self.view.set_marks(self._marks, self._active_key())
        self.view.goto_rect(h.page, h.rect)

    def _hit_row_changed(self, row):
        if row >= 0 and row != self.cur_hit:
            self.select_hit(row)

    def step_hit(self, d):
        if self.hits:
            self.select_hit(max(self.cur_hit, 0) + d if self.cur_hit >= 0 else 0)

    # --- opening
    def open_path(self, path):
        slow = Path(path).suffix.lower() in CONVERT_EXTS
        if slow:                                  # a document that has to be converted first takes a few seconds
            self.message.emit("Preparing the document for reading (first time only)…")
            QApplication.setOverrideCursor(Qt.WaitCursor)
            QApplication.processEvents()
        try:
            try:
                doc = BookDoc(path, css=self.style.css())
                if doc.page_count == 0:
                    raise MediaError("This file has no pages.")
            finally:
                if slow:
                    QApplication.restoreOverrideCursor()
        except HelperNeeded as e:
            self.message.emit("⚠ " + str(e))
            self.helper_needed.emit(e.key, str(path))
            return False
        except MediaError as e:
            self.message.emit("⚠ " + str(e))
            return False
        except Exception as e:  # noqa: BLE001
            self.message.emit(f"⚠ Could not open this file ({type(e).__name__}).")
            return False
        self.flush()
        old, self.doc = self.doc, doc
        self.path = str(path)
        self.message.emit("")
        self.clear_search()
        self.find_edit.clear()
        self.view.set_doc(doc)
        self._guessed = None
        self.scan_bar.setVisible(self._offer_ocr(doc))
        self.review_btn.setVisible(bool(doc.is_pdf and ocr_has_layer(doc.doc)))
        self.fill_toc()
        self.thumbs.rebind(doc)
        self.notes.open_book(doc, path, persist=not self._incognito())
        self.marks.open_book(doc, self.notes.store, persist=not self._incognito())
        if old:
            old.close()
        self.title.setText(doc.title if doc.title != Path(path).stem else Path(path).name)
        self.page_spin.blockSignals(True)
        self.page_spin.setMaximum(doc.page_count)
        self.page_spin.setValue(1)
        self.page_spin.blockSignals(False)
        self.page_total.setText(f"/ {doc.page_count}")
        self._set_controls(True)
        self._restore_position(doc, path)
        self._marks_changed()
        self.view.setFocus()
        self.titled.emit(self)
        self.host.refresh_recent()
        return True

    # --- appearance (the choice itself is made in the Reader's popup and shared by every tab)
    def apply_style(self, text_changed):
        before = self.view.theme
        self.view.set_theme(self.style.colors())
        if self.view.theme != before:
            self.thumbs.reset_pictures()
        if text_changed:
            self.reload_style()

    def reload_style(self):
        """Re-open the current e-book with the new font / spacing / margins and keep the reader at the same words."""
        if not (self.doc and self.doc.reflowable):
            return
        old = self.doc
        if old.css == self.style.css():
            return
        self.stop_speaking()
        page, frac = self.view.current_anchor()
        gfrac, tokens = rn.book_position(old, page, frac), rn.page_tokens(old, page)
        try:
            new = BookDoc(old.path, font_size=old.font_size, css=self.style.css())
        except MediaError as e:
            self.message.emit("⚠ " + str(e))
            return
        self.clear_search()
        self.doc = new
        self.view.set_doc(new)
        self.notes.rebind(new)
        self.marks.rebind(new)
        self._guessed = None
        self.fill_toc()
        self.thumbs.rebind(new)
        self.page_spin.blockSignals(True)
        self.page_spin.setMaximum(new.page_count)
        self.page_spin.blockSignals(False)
        self.page_total.setText(f"/ {new.page_count}")
        self._marks_changed()
        self.view.goto_anchor(rn.locate_page(new, tokens, gfrac), frac)
        self._page_changed(self.view.current_page())
        old.close()

    # --- bookmarks, position, recent books
    def toggle_bookmark(self):
        if not self.doc:
            self.mark_btn.setChecked(False)
            return
        self.marks.toggle(self.view.current_page())
        self._sync_mark_button()

    def _sync_mark_button(self):
        self.mark_btn.blockSignals(True)
        self.mark_btn.setChecked(bool(self.doc) and self.marks.is_marked(self.view.current_page()))
        self.mark_btn.blockSignals(False)

    def _marks_changed(self):
        n = len(self.marks.store.bookmarks) if self.marks.store else 0
        self.tab_marks.setText(f"Marks ({n})" if n else "Marks")
        self._sync_mark_button()
        if self.marks.store and self.doc:
            self.thumbs.set_marked({rn.bookmark_page(self.doc, b) for b in self.marks.store.bookmarks})
        else:
            self.thumbs.set_marked(())

    def _book_key(self):
        return self.notes.store.fp if (self.notes.store and self.doc) else None

    def _save_position(self):
        fp = self._book_key()
        if not fp:
            return
        page, frac = self.view.current_anchor()
        self.state.remember(fp, self.doc.path, self.doc.title, page, frac, self.view.progress(),
                            0, self.doc.layout_signature(),
                            font=self.doc.font_size if self.doc.reflowable else 0.0,
                            persist=not self._incognito(), gfrac=rn.book_position(self.doc, page, frac),
                            tokens=rn.page_tokens(self.doc, page))

    def flush(self):
        """Save where you are right now (called when switching books and when the app closes)."""
        self._pos_timer.stop()
        if self.doc:
            self._save_position()

    def _restore_position(self, doc, path):
        fp = self._book_key()
        st = self.state.get(fp) if fp else None
        if not st:
            return
        if doc.reflowable and st.get("font") and abs(st["font"] - doc.font_size) > 0.01:
            doc.set_font_size(float(st["font"]))
            self.view.relayout_keep_position(0.0)
            self.page_spin.blockSignals(True)
            self.page_spin.setMaximum(doc.page_count)
            self.page_spin.blockSignals(False)
            self.page_total.setText(f"/ {doc.page_count}")
            self.fill_toc()
            self.notes.refresh()
            self.marks.refresh()
        page = int(st.get("page", 0))
        if doc.reflowable and st.get("layout") != doc.layout_signature() and st.get("gfrac", -1) >= 0:
            page = rn.locate_page(doc, st.get("tokens", []), st["gfrac"])
        self.view.goto_anchor(page, float(st.get("frac", 0.0)))
        self._page_changed(self.view.current_page())

    def _incognito(self):
        return self.host.private

    def set_incognito(self, on):
        self.notes.set_incognito(on)
        self.marks.set_incognito(on)

    def _notes_changed(self):
        n = len(self.notes.store.items) if self.notes.store else 0
        self.tab_notes.setText(f"Notes ({n})" if n else "Notes")

    def _set_controls(self, on):
        for w in (self.page_spin, self.zoom_box, self.mark_btn, self.speak_btn):
            w.setEnabled(on)
        reflow = bool(on and self.doc and self.doc.reflowable)
        self.smaller_text.setVisible(reflow)
        self.bigger_text.setVisible(reflow)

    # --- reacting to the view
    def _page_changed(self, p):
        self._sync_mark_button()
        self.thumbs.show_page(p)
        self.page_spin.blockSignals(True)
        self.page_spin.setValue(p + 1)
        self.page_spin.blockSignals(False)

    def _zoom_changed(self, zoom, fit):
        self.zoom_box.blockSignals(True)
        if fit:
            self.zoom_box.setCurrentIndex(0)
        else:
            self.zoom_box.setCurrentText(f"{round(zoom * 100)}%")
        self.zoom_box.blockSignals(False)

    def _zoom_picked(self, i):
        value = ZOOMS[i][1]
        if value is None:
            self.view.set_fit_width()
        else:
            self.view.set_zoom(value)

    def _text_size(self, delta):
        if not (self.doc and self.doc.reflowable):
            return
        size = max(7.0, min(24.0, self.doc.font_size + delta))
        if size == self.doc.font_size:
            return
        progress = self.view.progress()
        again = self.find_edit.text().strip() if self.hits else ""
        self.clear_search()
        self.stop_speaking()
        self.doc.set_font_size(size)
        self._guessed = None
        self.fill_toc()
        self.thumbs.rebind(self.doc)
        self.view.relayout_keep_position(progress)
        self.notes.refresh()
        self.marks.refresh()
        self._marks_changed()
        self.page_spin.blockSignals(True)
        self.page_spin.setMaximum(self.doc.page_count)
        self.page_spin.blockSignals(False)
        self.page_total.setText(f"/ {self.doc.page_count}")
        self._page_changed(self.view.current_page())
        if again:
            self.find_edit.setText(again)
            self.run_search()


class _MiddleClose(QObject):
    """Middle-click on a tab closes it."""

    def __init__(self, bar, on_close):
        super().__init__(bar)
        self.bar, self.on_close = bar, on_close
        bar.installEventFilter(self)

    def eventFilter(self, obj, ev):  # noqa: N802
        if ev.type() == QEvent.MouseButtonRelease and ev.button() == Qt.MiddleButton:
            i = self.bar.tabAt(ev.position().toPoint())
            if i >= 0:
                self.on_close(i)
                return True
        return False


class ReaderPage(QWidget):
    """The Reader tab: several books in tabs, one shared look, one Private (Incognito) switch of its own."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.private = False         # the Reader's own Incognito: off at every start, independent of the app-wide one
        self._last_msg = ""
        self.state = ReaderState()
        self.style = ReaderStyle.from_dict(self.state.prefs)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        bar = QHBoxLayout()
        self.open_btn = QPushButton("📖  Open book…")
        self.open_btn.setObjectName("primary")
        self.open_btn.clicked.connect(self.open_dialog)
        self.recent_btn = QPushButton("🕘")
        self.recent_btn.setFixedWidth(44)
        self.recent_btn.setToolTip("Recent books")
        self.recent_btn.clicked.connect(self._show_recent_menu)
        self.ocr_btn = QPushButton("🔠 Recognise text")
        self.ocr_btn.setToolTip("Make a scanned book or a photo of a page searchable (English, Amharic and more)")
        self.ocr_btn.clicked.connect(lambda: self.recognise())
        self.lib_btn = QPushButton("🔎 Library")
        self.lib_btn.setToolTip("Search for a word in all your books (Ctrl+Shift+F)")
        self.lib_btn.clicked.connect(self.show_library_search)
        self._lib = None
        self.private_btn = QPushButton("🕶 Private: OFF")
        self.private_btn.setCheckable(True)
        self.private_btn.setToolTip("Reader Incognito. ON: nothing about your reading is saved (position, recent books, "
                                    "highlights, notes, bookmarks).\nIt is separate from the app-wide Incognito.")
        self.private_btn.toggled.connect(self.set_incognito)
        self.style_btn = QPushButton("Aa")
        self.style_btn.setFixedWidth(52)
        self.style_btn.setToolTip("Page colours and e-book text style (applies to every open book)")
        self.style_btn.clicked.connect(self._show_appearance)
        self.style_btn.setEnabled(False)
        bar.addWidget(self.open_btn)
        bar.addWidget(self.recent_btn)
        bar.addWidget(self.lib_btn)
        bar.addWidget(self.ocr_btn)
        bar.addStretch(1)
        bar.addWidget(self.private_btn)
        bar.addWidget(self.style_btn)
        v.addLayout(bar)

        self.stack = QStackedWidget()
        self.empty = _label("📖\n\nOpen a book to start reading.\nPDF · EPUB · MOBI · FB2 · CBZ · TXT · HTML\n\n"
                            "You can also drag a book onto this window.\nEach book opens in its own tab.", "empty")
        self.empty.setAlignment(Qt.AlignCenter)
        home = QWidget()
        hl = QVBoxLayout(home)
        hl.addStretch(1)
        hl.addWidget(self.empty)
        self.recent_title = _label("Continue reading", "title")
        self.recent_title.setAlignment(Qt.AlignCenter)
        self.recent_list = QListWidget()
        self.recent_list.setMaximumWidth(620)
        self.recent_list.setMaximumHeight(260)
        self.recent_list.itemClicked.connect(lambda it: self.open_recent(it.data(Qt.UserRole)))
        hl.addWidget(self.recent_title)
        hl.addWidget(self.recent_list, 0, Qt.AlignHCenter)
        hl.addStretch(2)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._tab_changed)
        _MiddleClose(self.tabs.tabBar(), self.close_tab)
        self.stack.addWidget(home)
        self.stack.addWidget(self.tabs)
        v.addWidget(self.stack, 1)
        self.msg = _label("")
        self.msg.setWordWrap(True)
        v.addWidget(self.msg)

        for keys, fn in (("Ctrl+W", lambda: self.close_tab(self.tabs.currentIndex())),
                         ("Ctrl+Tab", lambda: self._step_tab(+1)), ("Ctrl+Shift+Tab", lambda: self._step_tab(-1)),
                         ("Ctrl+O", self.open_dialog), ("Ctrl+Shift+F", self.show_library_search)):
            sc = QShortcut(QKeySequence(keys), self)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)
        self.refresh_recent()

    # --- the tab you are looking at; unknown attributes (view, doc, notes, …) are answered by it
    def current(self):
        return self.tabs.currentWidget()

    def book_tabs(self):
        return [self.tabs.widget(i) for i in range(self.tabs.count())]

    def __getattr__(self, name):
        if name.startswith("__") or "tabs" not in self.__dict__:
            raise AttributeError(name)
        tab = self.tabs.currentWidget()
        if tab is None:
            raise AttributeError(f"no book is open ({name})")
        return getattr(tab, name)

    # --- opening and closing
    def open_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open a book", "", READER_FILTER)
        if path:
            self.open_path(path)

    def _find_open(self, path):
        try:
            want = str(Path(path).resolve())
        except OSError:
            want = str(path)
        for t in self.book_tabs():
            try:
                have = str(Path(t.path).resolve())
            except OSError:
                have = t.path
            if t.doc and have == want:
                return t
        return None

    def open_path(self, path):
        """Open a book in its own tab (or jump to its tab when it is already open)."""
        self.msg.setText("")
        existing = self._find_open(path)
        if existing:
            self.tabs.setCurrentWidget(existing)
            existing.view.setFocus()
            return True
        cur = self.current()
        tab = cur if (cur and not cur.doc) else self._new_tab()
        is_new = tab is not cur
        self.tabs.setCurrentWidget(tab)               # show it first, so the page view has its real size
        self.stack.setCurrentWidget(self.tabs)
        self._last_msg = ""
        if not tab.open_path(path):
            if is_new:
                self._drop_tab(tab)
            if self.tabs.count() == 0:
                self.stack.setCurrentIndex(0)
            self.msg.setText(self._last_msg)           # removing the tab cleared the line; put the reason back
            return False
        self.style_btn.setEnabled(True)
        return True

    def _new_tab(self):
        tab = BookTab(self)
        tab.message.connect(self._tab_message)
        tab.titled.connect(self._retitle)
        tab.helper_needed.connect(self._helper_needed)
        tab.ocr_requested.connect(self.recognise)
        tab.review_requested.connect(self.review_text)
        self.tabs.addTab(tab, "…")
        return tab

    def recognise(self, source=None):
        """Open the Recognise text window for a PDF or picture (default: the book in the current tab)."""
        from .ocr_gui import OcrDialog
        tab = self.tabs.currentWidget() if self.tabs.count() else None
        original = None
        if not source:
            if tab is not None and getattr(tab, "doc", None):
                source, original = tab.doc.source, tab.path
            else:
                source, _ = QFileDialog.getOpenFileName(self, "Choose a scan or photo", "",
                                                        "Scans and photos (*.pdf *.jpg *.jpeg *.png *.tif *.tiff *.bmp *.webp);;All files (*)")
                if not source:
                    return
        elif tab is not None and getattr(tab, "doc", None):
            original = tab.path
        if Path(source).suffix.lower() not in (".pdf", *IMAGE_EXTS):
            self.msg.setText("⚠ Text recognition works on PDF files and pictures, not on this kind of file.")
            return
        dlg = OcrDialog(self, source, original)
        if dlg.exec() == QDialog.Accepted and dlg.result_path:
            self.open_path(dlg.result_path)
            self.msg.setText("Done. Words the reader was unsure of can be checked with ✏ Review text.")

    def review_text(self):
        """Check and correct the recognised words of the current book; saved corrections replace the file."""
        import os
        from .ocr_review import ReviewDialog
        tab = self.tabs.currentWidget()
        if tab is None or not getattr(tab, "doc", None):
            return
        path, page = tab.path, tab.view.current_page()
        try:
            dlg = ReviewDialog(self, path)
        except MediaError as e:
            self.msg.setText("⚠ " + str(e))
            return
        dlg.goto_page(dlg.pages[min(range(len(dlg.pages)), key=lambda k: abs(dlg.pages[k] - page))])
        dlg.exec()
        if not dlg.saved_to:
            return
        idx = self.tabs.indexOf(tab)
        self.close_tab(idx)                       # the file must be closed before it can be replaced
        try:
            os.replace(dlg.saved_to, path)
        except OSError as e:
            self.msg.setText(f"⚠ Could not replace the file ({e}). Your corrected copy is {dlg.saved_to}")
            self.open_path(dlg.saved_to)
            return
        self.open_path(path)
        t = self.tabs.currentWidget()
        if t is not None and getattr(t, "doc", None):
            t.view.goto_page(page)
        self.msg.setText("✔ Corrections saved.")

    def _helper_needed(self, key, path):
        # asked after the failed open has finished (the empty tab is removed first)
        QTimer.singleShot(0, lambda: self._offer_helper(key, path))

    def _offer_helper(self, key, path):
        from .helpers_gui import ask_and_install
        if ask_and_install(self, key, f"“{Path(path).name}” needs a helper to be opened."):
            self.msg.setText("")
            self.open_path(path)

    def _tab_message(self, text):
        self._last_msg = text
        self.msg.setText(text)

    def _drop_tab(self, tab):
        i = self.tabs.indexOf(tab)
        if i >= 0:
            self.tabs.removeTab(i)
        tab.deleteLater()

    def _retitle(self, tab):
        i = self.tabs.indexOf(tab)
        if i < 0:
            return
        name = tab.doc.title if tab.doc else "…"
        if tab.doc and tab.doc.title == Path(tab.path).stem:
            name = Path(tab.path).name
        self.tabs.setTabText(i, name if len(name) <= 24 else name[:23] + "…")
        self.tabs.setTabToolTip(i, tab.path)

    def close_tab(self, index):
        tab = self.tabs.widget(index)
        if tab is None:
            return
        tab.flush()
        tab.stop_speaking()
        tab.search.cancel()
        doc = tab.doc
        self._drop_tab(tab)
        if doc:
            doc.close()
        if self.tabs.count() == 0:
            self.stack.setCurrentIndex(0)
            self.style_btn.setEnabled(False)
        self.refresh_recent()

    def _step_tab(self, d):
        n = self.tabs.count()
        if n > 1:
            self.tabs.setCurrentIndex((self.tabs.currentIndex() + d) % n)

    def _tab_changed(self, _i):
        self.msg.setText("")
        t = self.current()
        if t:
            t.view.setFocus()

    def flush(self):
        """Save where you are in every open book (called when the app closes)."""
        for t in self.book_tabs():
            t.flush()

    # --- searching the whole library
    def show_library_search(self):
        if self._lib is None:
            from .library_gui import LibrarySearch
            self._lib = LibrarySearch(self)
            self._lib.open_result.connect(self.open_result)
        self._lib.show()
        self._lib.raise_()
        self._lib.activateWindow()

    def open_result(self, path, page, pages, term):
        if self.open_path(path):
            self.current().search_and_go(term, page, pages)

    def shutdown(self):
        if self._lib is not None:
            self._lib.shutdown()

    # --- appearance (one look for every tab)
    def _show_appearance(self):
        t = self.current()
        pop = AppearancePopup(self, self.style)
        pop.sync(reflowable=bool(t and t.doc and t.doc.reflowable))
        pop.changed.connect(self._style_changed)
        self._popup = pop
        pos = self.style_btn.mapToGlobal(self.style_btn.rect().bottomRight())
        pop.adjustSize()
        pop.move(pos.x() - pop.width(), pos.y() + 6)
        pop.show()

    def _style_changed(self, text_changed):
        self.state.set_prefs({**self.state.prefs, **self.style.to_dict()})
        cur = self.current()
        for t in self.book_tabs():
            t.apply_style(text_changed)
        if cur:
            self.tabs.setCurrentWidget(cur)

    # --- Private (Incognito) for the Reader
    def set_incognito(self, on):
        on = bool(on)
        self.private = on
        self.private_btn.blockSignals(True)
        self.private_btn.setChecked(on)
        self.private_btn.blockSignals(False)
        self.private_btn.setText("🕶 Private: ON" if on else "🕶 Private: OFF")
        self.private_btn.setStyleSheet("QPushButton{background:#1f6f4a;color:white;font-weight:bold}" if on else "")
        for t in self.book_tabs():
            t.set_incognito(on)

    # --- recent books
    def _recent_rows(self):
        return [r for r in self.state.recent() if Path(r.get("path", "")).is_file()]

    def refresh_recent(self):
        rows = self._recent_rows()[:8]
        self.recent_list.clear()
        for r in rows:
            pct = int(round(100 * r.get("progress", 0)))
            it = QListWidgetItem(f"{r.get('title') or Path(r['path']).stem}\n{pct}% read · {Path(r['path']).name}")
            it.setData(Qt.UserRole, r["path"])
            self.recent_list.addItem(it)
        self.recent_list.setVisible(bool(rows))
        self.recent_title.setVisible(bool(rows))

    _refresh_recent = refresh_recent

    def _show_recent_menu(self):
        rows = self._recent_rows()
        menu = QMenu(self)
        if not rows:
            menu.addAction("No recent books").setEnabled(False)
        for r in rows[:12]:
            act = menu.addAction(f"{r.get('title') or Path(r['path']).stem}  ·  {int(round(100 * r.get('progress', 0)))}%")
            act.triggered.connect(lambda _=False, p=r["path"]: self.open_recent(p))
        menu.exec(self.recent_btn.mapToGlobal(self.recent_btn.rect().bottomLeft()))

    def open_recent(self, path):
        if not Path(path).is_file():
            self.msg.setText("⚠ That book is no longer in its folder.")
            self.refresh_recent()
            return
        self.open_path(path)
