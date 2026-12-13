"""Reader tab: open a book and read it (stage 1.1: open, scroll, zoom, jump to page, text size)."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QLabel, QPushButton, QSpinBox, QStackedWidget,
                               QVBoxLayout, QWidget)

from .media import MediaError
from .reader_doc import READER_FILTER, BookDoc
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
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        bar = QHBoxLayout()
        self.open_btn = QPushButton("📖  Open book…")
        self.open_btn.setObjectName("primary")
        self.open_btn.clicked.connect(self.open_dialog)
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
        bar.addSpacing(10)
        bar.addWidget(self.title, 1)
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
        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.view)
        v.addWidget(self.stack, 1)
        self.msg = _label("")
        self.msg.setWordWrap(True)
        v.addWidget(self.msg)

        self.view.page_changed.connect(self._page_changed)
        self.view.zoom_changed.connect(self._zoom_changed)
        self.page_spin.valueChanged.connect(lambda n: self.view.goto_page(n - 1))
        self.zoom_box.activated.connect(self._zoom_picked)
        self.smaller_text.clicked.connect(lambda: self._text_size(-0.5))
        self.bigger_text.clicked.connect(lambda: self._text_size(+0.5))
        self._set_controls(False)

    # --- opening
    def open_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open a book", "", READER_FILTER)
        if path:
            self.open_path(path)

    def open_path(self, path):
        try:
            doc = BookDoc(path)
            if doc.page_count == 0:
                raise MediaError("This file has no pages.")
        except MediaError as e:
            self.msg.setText("⚠ " + str(e))
            return False
        except Exception as e:  # noqa: BLE001
            self.msg.setText(f"⚠ Could not open this file ({type(e).__name__}).")
            return False
        old, self.doc = self.doc, doc
        self.msg.setText("")
        self.view.set_doc(doc)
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
        self.view.setFocus()
        return True

    def _set_controls(self, on):
        for w in (self.page_spin, self.zoom_box):
            w.setEnabled(on)
        reflow = bool(on and self.doc and self.doc.reflowable)
        self.smaller_text.setVisible(reflow)
        self.bigger_text.setVisible(reflow)

    # --- reacting to the view
    def _page_changed(self, p):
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
        self.doc.set_font_size(size)
        self.view.relayout_keep_position(progress)
        self.page_spin.blockSignals(True)
        self.page_spin.setMaximum(self.doc.page_count)
        self.page_spin.blockSignals(False)
        self.page_total.setText(f"/ {self.doc.page_count}")
        self._page_changed(self.view.current_page())
