"""Reader tab: open a book and read it (stage 1.1: open, scroll, zoom, jump to page, text size)."""
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QMenu, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QSpinBox, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                               QWidget)

from .media import MediaError
from .reader_doc import READER_FILTER, BookDoc
from . import reader_notes as rn
from .reader_notes_gui import BookmarksPanel, NotesController
from .reader_appearance import AppearancePopup
from .reader_state import ReaderState
from .reader_style import ReaderStyle
from .reader_search import SearchJob
from .reader_view import PageView
from .widgets import ElidedLabel

ZOOMS = [("Fit width", None), ("50%", 0.5), ("75%", 0.75), ("100%", 1.0), ("125%", 1.25), ("150%", 1.5),
         ("200%", 2.0), ("300%", 3.0)]


def _label(text, name="sub"):
    l = QLabel(text)
    l.setObjectName(name)
    return l


class ReaderPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.doc = win, None
        self.private = False         # the Reader's own Incognito: off at every start, independent of the app-wide one
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        bar = QHBoxLayout()
        self.open_btn = QPushButton("📖  Open book…")
        self.open_btn.setObjectName("primary")
        self.open_btn.clicked.connect(self.open_dialog)
        self.panel_btn = QPushButton("☰")
        self.panel_btn.setCheckable(True)
        self.panel_btn.setFixedWidth(44)
        self.panel_btn.setToolTip("Contents and search (Ctrl+F)")
        self.recent_btn = QPushButton("🕘")
        self.recent_btn.setFixedWidth(44)
        self.recent_btn.setToolTip("Recent books")
        self.recent_btn.clicked.connect(self._show_recent_menu)
        self.private_btn = QPushButton("🕶 Private: OFF")
        self.private_btn.setCheckable(True)
        self.private_btn.setToolTip("Reader Incognito. ON: nothing about your reading is saved (position, recent books, "
                                    "highlights, notes, bookmarks).\nIt is separate from the app-wide Incognito.")
        self.private_btn.toggled.connect(self.set_incognito)
        self.style_btn = QPushButton("Aa")
        self.style_btn.setFixedWidth(52)
        self.style_btn.setToolTip("Page colours and e-book text style")
        self.style_btn.clicked.connect(self._show_appearance)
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
        bar.addWidget(self.open_btn)
        bar.addWidget(self.panel_btn)
        bar.addWidget(self.recent_btn)
        bar.addSpacing(10)
        bar.addWidget(self.title, 1)
        bar.addWidget(self.private_btn)
        bar.addWidget(self.mark_btn)
        bar.addWidget(self.style_btn)
        bar.addWidget(_label("Page"))
        bar.addWidget(self.page_spin)
        bar.addWidget(self.page_total)
        bar.addSpacing(10)
        bar.addWidget(self.zoom_box)
        bar.addWidget(self.smaller_text)
        bar.addWidget(self.bigger_text)
        v.addLayout(bar)

        self.stack = QStackedWidget()
        self.empty = _label("📖\n\nOpen a book to start reading.\nPDF · EPUB · MOBI · FB2 · CBZ · TXT · HTML\n\n"
                            "You can also drag a book onto this window.", "empty")
        self.empty.setAlignment(Qt.AlignCenter)
        self.view = PageView()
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
        self.stack.addWidget(home)
        self.stack.addWidget(self.view)
        body = QHBoxLayout()
        body.setSpacing(8)
        self.panel = self._build_panel()
        self.panel.setVisible(False)
        body.addWidget(self.panel)
        body.addWidget(self.stack, 1)
        v.addLayout(body, 1)
        self.msg = _label("")
        self.msg.setWordWrap(True)
        v.addWidget(self.msg)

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
        self.marks.changed.connect(self._marks_changed)
        self.state = ReaderState()
        self.style = ReaderStyle.from_dict(self.state.prefs)
        self.view.set_theme(self.style.colors())
        self._pos_timer = QTimer(self)
        self._pos_timer.setSingleShot(True)
        self._pos_timer.setInterval(800)
        self._pos_timer.timeout.connect(self._save_position)
        self.view.verticalScrollBar().valueChanged.connect(lambda _v: self._pos_timer.start())
        mk = QShortcut(QKeySequence("Ctrl+D"), self)
        mk.setContext(Qt.WidgetWithChildrenShortcut)
        mk.activated.connect(self.toggle_bookmark)
        self._refresh_recent()
        self.notes.changed.connect(self._notes_changed)
        self.search = SearchJob(self)
        self.search.hits_found.connect(self._hits_found)
        self.search.progress.connect(self._search_progress)
        self.search.finished.connect(self._search_finished)
        self.hits, self.cur_hit, self._marks, self._start_page = [], -1, {}, 0
        sc = QShortcut(QKeySequence.Find, self)
        sc.setContext(Qt.WidgetWithChildrenShortcut)
        sc.activated.connect(self.focus_search)
        self._set_controls(False)

    # --- side panel
    def _build_panel(self):
        panel = QWidget()
        panel.setFixedWidth(340)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        seg = QHBoxLayout()
        self.tab_toc = QPushButton("Contents")
        self.tab_find = QPushButton("Search")
        self.tab_notes = QPushButton("Notes")
        self.tab_marks = QPushButton("Marks")
        for b in (self.tab_toc, self.tab_find, self.tab_notes, self.tab_marks):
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
        toc_page = QWidget()
        tl = QVBoxLayout(toc_page)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.addWidget(self.toc)
        tl.addWidget(self.toc_empty)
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

    def focus_search(self):
        if not self.doc:
            return
        self.panel_btn.setChecked(True)
        self.show_panel(1)
        self.find_edit.setFocus()
        self.find_edit.selectAll()

    def fill_toc(self):
        self.toc.clear()
        outline = self.doc.outline() if self.doc else []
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
        self.toc.setVisible(bool(outline))

    # --- search
    def run_search(self):
        text = self.find_edit.text().strip()
        if not (self.doc and text):
            return
        self.clear_search(keep_text=True)
        self._start_page = self.view.current_page()
        self.find_status.setText("Searching…")
        self.search.start(self.doc, text)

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
    def open_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open a book", "", READER_FILTER)
        if path:
            self.open_path(path)

    def open_path(self, path):
        try:
            doc = BookDoc(path, css=self.style.css())
            if doc.page_count == 0:
                raise MediaError("This file has no pages.")
        except MediaError as e:
            self.msg.setText("⚠ " + str(e))
            return False
        except Exception as e:  # noqa: BLE001
            self.msg.setText(f"⚠ Could not open this file ({type(e).__name__}).")
            return False
        self.flush()
        old, self.doc = self.doc, doc
        self.msg.setText("")
        self.clear_search()
        self.find_edit.clear()
        self.view.set_doc(doc)
        self.fill_toc()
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
        self.stack.setCurrentWidget(self.view)
        self._set_controls(True)
        self._restore_position(doc, path)
        self.view.setFocus()
        self._refresh_recent()
        return True

    # --- appearance
    def _show_appearance(self):
        pop = AppearancePopup(self, self.style)
        pop.sync(reflowable=bool(self.doc and self.doc.reflowable))
        pop.changed.connect(self._style_changed)
        self._popup = pop
        pos = self.style_btn.mapToGlobal(self.style_btn.rect().bottomRight())
        pop.adjustSize()
        pop.move(pos.x() - pop.width(), pos.y() + 6)
        pop.show()

    def _style_changed(self, text_changed):
        self.state.set_prefs(self.style.to_dict())
        self.view.set_theme(self.style.colors())
        if text_changed:
            self.reload_style()

    def reload_style(self):
        """Re-open the current e-book with the new font / spacing / margins and keep the reader at the same words."""
        if not (self.doc and self.doc.reflowable):
            return
        old = self.doc
        if old.css == self.style.css():
            return
        page, frac = self.view.current_anchor()
        gfrac, tokens = rn.book_position(old, page, frac), rn.page_tokens(old, page)
        try:
            new = BookDoc(old.path, font_size=old.font_size, css=self.style.css())
        except MediaError as e:
            self.msg.setText("⚠ " + str(e))
            return
        self.clear_search()
        self.doc = new
        self.view.set_doc(new)
        self.notes.rebind(new)
        self.marks.rebind(new)
        self.fill_toc()
        self.page_spin.blockSignals(True)
        self.page_spin.setMaximum(new.page_count)
        self.page_spin.blockSignals(False)
        self.page_total.setText(f"/ {new.page_count}")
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

    def _recent_rows(self):
        rows = []
        for r in self.state.recent():
            if Path(r.get("path", "")).is_file():
                rows.append(r)
        return rows

    def _refresh_recent(self):
        rows = self._recent_rows()[:8]
        self.recent_list.clear()
        for r in rows:
            pct = int(round(100 * r.get("progress", 0)))
            it = QListWidgetItem(f"{r.get('title') or Path(r['path']).stem}\n{pct}% read · {Path(r['path']).name}")
            it.setData(Qt.UserRole, r["path"])
            self.recent_list.addItem(it)
        self.recent_list.setVisible(bool(rows))
        self.recent_title.setVisible(bool(rows))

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
            self._refresh_recent()
            return
        self.open_path(path)

    def _incognito(self):
        return self.private

    def set_incognito(self, on):
        on = bool(on)
        self.private = on
        self.private_btn.blockSignals(True)
        self.private_btn.setChecked(on)
        self.private_btn.blockSignals(False)
        self.private_btn.setText("🕶 Private: ON" if on else "🕶 Private: OFF")
        self.private_btn.setStyleSheet("QPushButton{background:#1f6f4a;color:white;font-weight:bold}" if on else "")
        self.notes.set_incognito(on)
        self.marks.set_incognito(on)

    def _notes_changed(self):
        n = len(self.notes.store.items) if self.notes.store else 0
        self.tab_notes.setText(f"Notes ({n})" if n else "Notes")

    def _set_controls(self, on):
        for w in (self.page_spin, self.zoom_box, self.mark_btn, self.style_btn):
            w.setEnabled(on)
        reflow = bool(on and self.doc and self.doc.reflowable)
        self.smaller_text.setVisible(reflow)
        self.bigger_text.setVisible(reflow)

    # --- reacting to the view
    def _page_changed(self, p):
        self._sync_mark_button()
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
        self.doc.set_font_size(size)
        self.fill_toc()
        self.view.relayout_keep_position(progress)
        self.notes.refresh()
        self.marks.refresh()
        self.page_spin.blockSignals(True)
        self.page_spin.setMaximum(self.doc.page_count)
        self.page_spin.blockSignals(False)
        self.page_total.setText(f"/ {self.doc.page_count}")
        self._page_changed(self.view.current_page())
        if again:
            self.find_edit.setText(again)
            self.run_search()
