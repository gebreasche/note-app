"""Page preview for the book cutter: thumbnails to click (like Word's print preview) beside a large view of the page.
Clicking pages fills in the page list; typing a page list selects the pages."""
from PySide6.QtCore import QItemSelectionModel, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QLabel, QListView, QListWidget, QListWidgetItem, QPushButton,
                               QScrollArea, QSplitter, QVBoxLayout, QWidget)

THUMB = 96
MAX_BYTES = 250 << 20


def ranges_text(rows):
    """[0, 1, 2, 4] -> '1-3, 5'  (rows are 0-based page indexes)."""
    rows = sorted(set(rows))
    out, i = [], 0
    while i < len(rows):
        j = i
        while j + 1 < len(rows) and rows[j + 1] == rows[j] + 1:
            j += 1
        out.append(f"{rows[i] + 1}-{rows[j] + 1}" if j > i else str(rows[i] + 1))
        i = j + 1
    return ", ".join(out)


def open_preview(path):
    """A MuPDF document for previewing, or None when MuPDF can't show this format. Reflowing books are laid out as A5."""
    import pymupdf
    from pathlib import Path
    try:
        p = Path(path)
        ext = p.suffix.lstrip(".").lower() or "pdf"
        d = pymupdf.open(stream=p.read_bytes(), filetype=ext) if p.stat().st_size <= MAX_BYTES else pymupdf.open(str(p))
        if d.needs_pass:
            d.close()
            return None
        if d.is_reflowable:
            d.layout(rect=pymupdf.paper_rect("a5"), fontsize=12)
        return d if d.page_count else None
    except Exception:  # noqa: BLE001
        return None


class PagePreview(QWidget):
    selection_changed = Signal(str)        # the page list text for the selected pages

    def __init__(self):
        super().__init__()
        self.doc = None
        self._thumbs = set()
        self._syncing = False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.msg = QLabel("Choose a book to see its pages here.")
        self.msg.setObjectName("sub")
        self.msg.setWordWrap(True)
        v.addWidget(self.msg)
        self.split = QSplitter(Qt.Horizontal)
        self.list = QListWidget()
        self.list.setViewMode(QListView.IconMode)
        self.list.setResizeMode(QListView.Adjust)
        self.list.setMovement(QListView.Static)
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.setIconSize(QSize(THUMB, int(THUMB * 1.42)))
        self.list.setGridSize(QSize(THUMB + 22, int(THUMB * 1.42) + 34))
        self.list.setStyleSheet("QListWidget::item { border: 1px solid #b9c2bd; border-radius: 3px; }")
        self.list.setSpacing(2)
        self.list.itemSelectionChanged.connect(self._selection)
        self.list.currentRowChanged.connect(self._show_row)
        self.list.verticalScrollBar().valueChanged.connect(lambda _v: self.timer.start())
        self.split.addWidget(self.list)
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(6, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setAlignment(Qt.AlignCenter)
        self.big = QLabel()
        self.big.setAlignment(Qt.AlignCenter)
        self.scroll.setWidget(self.big)
        rv.addWidget(self.scroll, 1)
        nav = QHBoxLayout()
        self.prev = QPushButton("◀")
        self.next = QPushButton("▶")
        self.caption = QLabel("")
        self.caption.setAlignment(Qt.AlignCenter)
        self.prev.clicked.connect(lambda: self._step(-1))
        self.next.clicked.connect(lambda: self._step(+1))
        nav.addWidget(self.prev)
        nav.addWidget(self.caption, 1)
        nav.addWidget(self.next)
        rv.addLayout(nav)
        self.split.addWidget(right)
        self.split.setStretchFactor(0, 2)
        self.split.setStretchFactor(1, 3)
        v.addWidget(self.split, 1)
        row = QHBoxLayout()
        for text, tip, fn in (("Select all", "", self.list.selectAll), ("Clear", "", self.list.clearSelection),
                              ("Odd pages", "Select pages 1, 3, 5…", lambda: self._pick(lambda i: i % 2 == 0)),
                              ("Even pages", "Select pages 2, 4, 6…", lambda: self._pick(lambda i: i % 2 == 1))):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, f=fn: f())
            row.addWidget(b)
        self.sel_label = QLabel("")
        self.sel_label.setObjectName("sub")
        row.addWidget(self.sel_label, 1)
        self.tools = row
        v.addLayout(row)
        self.timer = QTimer(self)
        self.timer.setInterval(4)
        self.timer.timeout.connect(self._render_next)
        self.redraw = QTimer(self)
        self.redraw.setSingleShot(True)
        self.redraw.setInterval(120)
        self.redraw.timeout.connect(lambda: self._show_row(self.list.currentRow()))
        self._set_enabled(False)

    def _set_enabled(self, on):
        self.split.setVisible(on)
        for i in range(self.tools.count()):
            w = self.tools.itemAt(i).widget()
            if w:
                w.setVisible(on)
        self.msg.setVisible(not on)

    # ------------------------------------------------------------ loading
    def clear(self, text="Choose a book to see its pages here."):
        self.timer.stop()
        self.list.blockSignals(True)
        self.list.clear()
        self.list.blockSignals(False)
        if self.doc:
            self.doc.close()
        self.doc = None
        self._thumbs = set()
        self.big.clear()
        self.msg.setText(text)
        self._set_enabled(False)

    def load(self, path):
        """Show the pages of `path`. Returns True if a preview is possible."""
        self.clear()
        d = open_preview(path)
        if d is None:
            self.msg.setText("No page preview for this kind of file (or it is protected). You can still type the pages below.")
            return False
        self.doc = d
        self.list.blockSignals(True)
        for i in range(d.page_count):
            it = QListWidgetItem(str(i + 1))
            it.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
            self.list.addItem(it)
        self.list.blockSignals(False)
        self._set_enabled(True)
        self.list.setCurrentRow(0)
        self.list.clearSelection()
        self._selection()
        self.timer.start()
        return True

    # ------------------------------------------------------------ pictures
    def _pix(self, index, width):
        import pymupdf
        pg = self.doc.load_page(index)
        z = max(0.05, width / max(1.0, pg.rect.width))
        pix = pg.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False, colorspace=pymupdf.csRGB)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
        return QPixmap.fromImage(img)

    def _render_next(self):
        if not self.doc:
            self.timer.stop()
            return
        top = self.list.indexAt(self.list.viewport().rect().topLeft())
        start = top.row() if top.isValid() else 0
        h = self.list.viewport().height()
        for r in range(start, self.list.count()):
            it = self.list.item(r)
            rect = self.list.visualItemRect(it)
            if rect.top() > h + 200:
                break
            if r not in self._thumbs:
                self._thumbs.add(r)
                it.setIcon(QIcon(self._pix(r, THUMB * 2)))
                return
        self.timer.stop()

    def _show_row(self, row):
        if not self.doc or row < 0:
            return
        r = self.doc.load_page(row).rect
        vp = self.scroll.viewport()
        w = int(max(120, min(vp.width() - 8, (vp.height() - 8) * r.width / max(1.0, r.height))))      # the whole page fits
        ratio = self.devicePixelRatioF()
        pm = self._pix(row, w * ratio)
        pm.setDevicePixelRatio(ratio)
        self.big.setPixmap(pm)
        self.caption.setText(f"Page {row + 1} of {self.doc.page_count}")
        self.prev.setEnabled(row > 0)
        self.next.setEnabled(row < self.doc.page_count - 1)

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        if self.doc:
            self.redraw.start()

    def _step(self, d):
        r = self.list.currentRow() + d
        if 0 <= r < self.list.count():
            self.list.blockSignals(True)         # moving the preview must not change the selection
            self.list.setCurrentRow(r, QItemSelectionModel.NoUpdate)
            self.list.blockSignals(False)
            self.list.scrollToItem(self.list.item(r))
            self._show_row(r)

    # ------------------------------------------------------------ selection <-> text
    def _pick(self, pred):
        self.list.clearSelection()
        for i in range(self.list.count()):
            if pred(i):
                self.list.item(i).setSelected(True)

    def selected_rows(self):
        return sorted(self.list.row(i) for i in self.list.selectedItems())

    def _selection(self):
        if self._syncing:
            return
        rows = self.selected_rows()
        self.sel_label.setText(f"{len(rows)} page{'s' if len(rows) != 1 else ''} selected" if rows
                               else "Click pages to select them (Ctrl-click or Shift-click for several), or type the pages below.")
        self.selection_changed.emit(ranges_text(rows))

    def select_from_text(self, text):
        """Select the pages a typed list names (ignored while the text isn't a valid list)."""
        if not self.doc:
            return
        from .pdftools import pages_of, parse_ranges
        try:
            rows = set(pages_of(parse_ranges(text, self.doc.page_count)))
        except Exception:  # noqa: BLE001
            return
        self._syncing = True
        self.list.blockSignals(True)
        self.list.clearSelection()
        for r in rows:
            self.list.item(r).setSelected(True)
        self.list.blockSignals(False)
        self._syncing = False
        self.sel_label.setText(f"{len(rows)} page{'s' if len(rows) != 1 else ''} selected")
