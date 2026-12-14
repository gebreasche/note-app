"""Page thumbnails: a lazy grid of small page pictures; click one to jump there. Only the pictures that are on
screen are drawn, a few at a time, so a 5000-page book opens instantly."""
from PySide6.QtCore import QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import QListView, QListWidget, QListWidgetItem

from .reader_view import colorize

THUMB_W, THUMB_H = 128, 168
ROLE_DONE = Qt.UserRole + 1
PER_TICK = 4


class ThumbsPanel:
    def __init__(self, view):
        self.view, self.doc = view, None
        self.marked = set()
        self.list = QListWidget()
        self.list.setViewMode(QListView.IconMode)
        self.list.setResizeMode(QListView.Adjust)
        self.list.setMovement(QListView.Static)
        self.list.setWrapping(True)
        self.list.setUniformItemSizes(True)
        self.list.setIconSize(QSize(THUMB_W, THUMB_H))
        self.list.setGridSize(QSize(THUMB_W + 22, THUMB_H + 34))
        self.list.setSelectionMode(QListWidget.SingleSelection)
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.setWordWrap(False)
        self.list.currentRowChanged.connect(self._clicked)
        self.list.verticalScrollBar().valueChanged.connect(lambda _v: self._kick())
        self._timer = QTimer(self.list)
        self._timer.setSingleShot(True)
        self._timer.setInterval(15)
        self._timer.timeout.connect(self._tick)
        self.widget = self.list
        self.list.setStyleSheet("QListWidget::item:selected{background:#1f6f4a;color:white;border-radius:8px;}"
                                "QListWidget::item:hover{background:#17301f;border-radius:8px;}")
        self._quiet = False

    # ---------------------------------------------------------------- content
    def rebind(self, doc):
        """(Re)build the grid for `doc` (opening a book, changing its text size, new look)."""
        self.doc = doc
        self.list.blockSignals(True)
        self.list.clear()
        n = doc.page_count if doc else 0
        if n:
            blank = self._blank()
            for i in range(n):
                it = QListWidgetItem(QIcon(blank), self._label(i))
                it.setTextAlignment(Qt.AlignHCenter)
                it.setSizeHint(QSize(THUMB_W + 22, THUMB_H + 34))
                it.setData(ROLE_DONE, False)
                self.list.addItem(it)
        self.list.blockSignals(False)
        self._kick()

    def reset_pictures(self):
        """Same pages, different look (theme): throw the pictures away and draw again."""
        blank = QIcon(self._blank())
        for i in range(self.list.count()):
            it = self.list.item(i)
            it.setIcon(blank)
            it.setData(ROLE_DONE, False)
        self._kick()

    def set_marked(self, pages):
        self.marked = set(pages)
        for i in range(self.list.count()):
            t = self._label(i)
            if self.list.item(i).text() != t:
                self.list.item(i).setText(t)

    def _label(self, i):
        return f"{i + 1}" + (" 🔖" if i in self.marked else "")

    def _blank(self):
        pm = QPixmap(THUMB_W, THUMB_H)
        pm.fill(Qt.transparent)
        return pm

    # ---------------------------------------------------------------- showing the current page
    def show_page(self, p):
        if not 0 <= p < self.list.count():
            return
        self.list.blockSignals(True)
        self.list.setCurrentRow(p)
        self.list.blockSignals(False)
        if self.list.isVisible():
            self.list.scrollToItem(self.list.item(p), QListWidget.EnsureVisible)

    def _clicked(self, row):
        if row >= 0:
            self.view.goto_page(row)

    # ---------------------------------------------------------------- drawing the pictures that are on screen
    def _kick(self):
        if self.doc and not self._timer.isActive():
            self._timer.start()

    def _visible_rows(self):
        n = self.list.count()
        if not n:
            return []
        vp = self.list.viewport()
        first = self.list.indexAt(QPoint(self.list.gridSize().width() // 2, 8)).row()
        first = max(first, 0)
        per_row = max(1, vp.width() // self.list.gridSize().width())
        rows_on_screen = vp.height() // self.list.gridSize().height() + 2
        last = min(n, first + per_row * (rows_on_screen + 1))
        return range(max(0, first - per_row), last)

    def _tick(self):
        if not self.doc or not self.list.isVisible():
            return
        todo = [r for r in self._visible_rows() if not self.list.item(r).data(ROLE_DONE)]
        for r in todo[:PER_TICK]:
            self._draw(r)
        if len(todo) > PER_TICK:
            self._timer.start()

    def _draw(self, row):
        it = self.list.item(row)
        it.setData(ROLE_DONE, True)
        try:
            w, h = self.doc.page_sizes()[row]
            scale = min(THUMB_W / w, THUMB_H / h) * self.list.devicePixelRatioF()
            data, pw, ph, stride = self.doc.render(row, scale)
        except Exception:  # noqa: BLE001  (a damaged page just stays blank)
            return
        img = QImage(data, pw, ph, stride, QImage.Format_RGB888).copy()
        if self.view.theme:
            img = colorize(img, *self.view.theme)
        pm = QPixmap.fromImage(img)
        pm.setDevicePixelRatio(self.list.devicePixelRatioF())
        ic = QIcon()
        ic.addPixmap(pm, QIcon.Normal)
        ic.addPixmap(pm, QIcon.Selected)             # no blue tint on the page you are on
        it.setIcon(ic)

    def showEvent(self):                      # called by the tab when the Pages tab is opened
        self._kick()
