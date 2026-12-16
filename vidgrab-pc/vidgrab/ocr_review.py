"""Check and correct recognised text: the page picture with the doubtful words marked, the word as printed next to its
reading, and one key to accept and move on."""
import html as _html
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea, QSpinBox,
                               QSplitter, QTextBrowser, QVBoxLayout, QWidget)

from . import ocr
from .media import MediaError

RENDER_DPI = 110


class PageCanvas(QWidget):
    """The page picture with word boxes. Orange = the reader was unsure; blue = the word being edited."""
    picked = Signal(int)

    def __init__(self):
        super().__init__()
        self.pix = QPixmap()
        self.scale = RENDER_DPI / 72.0
        self.words, self.flag, self.sel = [], set(), -1

    def set_page(self, pix, words, scale):
        self.pix, self.words, self.scale = pix, words, scale
        self.setFixedSize(pix.size())
        self.update()

    def box(self, i):
        w = self.words[i]
        return QRectF(w.x0 * self.scale, w.y0 * self.scale, (w.x1 - w.x0) * self.scale, (w.y1 - w.y0) * self.scale)

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.drawPixmap(0, 0, self.pix)
        for i in range(len(self.words)):
            r = self.box(i)
            if i == self.sel:
                p.setPen(QPen(QColor("#2f7bff"), 2))
                p.setBrush(QColor(47, 123, 255, 50))
                p.drawRect(r)
            elif i in self.flag:
                p.setPen(QPen(QColor("#e8a020"), 1.5))
                p.setBrush(QColor(232, 160, 32, 60))
                p.drawRect(r)

    def mousePressEvent(self, ev):  # noqa: N802
        pt = QPointF(ev.position())
        hits = [i for i in range(len(self.words)) if self.box(i).adjusted(-2, -2, 2, 2).contains(pt)]
        if hits:
            self.picked.emit(min(hits, key=lambda i: self.box(i).width() * self.box(i).height()))


class ReviewDialog(QDialog):
    def __init__(self, parent, path):
        super().__init__(parent)
        import pymupdf
        self.path = str(path)
        self.doc = pymupdf.open(self.path)
        self.layers = ocr.read_layer_full(self.doc)
        if not self.layers:
            self.doc.close()
            raise MediaError("This PDF has no recognised-text data from this app, so there is nothing to review. "
                             "Use “Recognise text” first.")
        self.pages = sorted(self.layers)
        self.cur = self.pages[0]
        self.sel = -1
        self.dirty = False
        self.text_changed = set()
        self.saved_to = None
        self.setWindowTitle("Review recognised text")
        self.resize(1250, 800)

        root = QVBoxLayout(self)
        top = QHBoxLayout()
        self.prev_page = QPushButton("◀ Page")
        self.next_page = QPushButton("Page ▶")
        self.page_spin = QSpinBox()
        self.page_spin.setRange(1, len(self.doc))
        self.page_spin.setKeyboardTracking(False)
        self.page_label = QLabel(f"of {len(self.doc)}")
        self.thr = QSpinBox()
        self.thr.setRange(30, 100)
        self.thr.setValue(80)
        self.thr.setSuffix("%")
        self.thr.setToolTip("Words the reader was less sure of than this are marked orange")
        self.count = QLabel("")
        top.addWidget(self.prev_page)
        top.addWidget(self.page_spin)
        top.addWidget(self.page_label)
        top.addWidget(self.next_page)
        top.addSpacing(20)
        top.addWidget(QLabel("Mark words below"))
        top.addWidget(self.thr)
        top.addSpacing(20)
        top.addWidget(self.count, 1)
        root.addLayout(top)

        split = QSplitter()
        self.canvas = PageCanvas()
        self.scroll = QScrollArea()
        self.scroll.setWidget(self.canvas)
        self.scroll.setAlignment(Qt.AlignCenter)
        split.addWidget(self.scroll)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.addWidget(QLabel("As printed:"))
        self.crop = QLabel()
        self.crop.setMinimumHeight(90)
        self.crop.setAlignment(Qt.AlignCenter)
        self.crop.setStyleSheet("background:#fff;border:1px solid #888;")
        rv.addWidget(self.crop)
        rv.addWidget(QLabel("Reads as (edit if wrong):"))
        self.edit = QLineEdit()
        f = QFont(self.edit.font())
        f.setPointSize(f.pointSize() + 6)
        self.edit.setFont(f)
        self.edit.returnPressed.connect(self.accept_word)
        rv.addWidget(self.edit)
        row = QHBoxLayout()
        self.ok_btn = QPushButton("✔ Accept, next (Enter)")
        self.ok_btn.setObjectName("primary")
        self.ok_btn.clicked.connect(self.accept_word)
        self.back_btn = QPushButton("◀ Previous doubt")
        self.back_btn.clicked.connect(lambda: self.goto_issue(False))
        self.fwd_btn = QPushButton("Next doubt ▶")
        self.fwd_btn.clicked.connect(lambda: self.goto_issue(True))
        row.addWidget(self.ok_btn)
        row.addWidget(self.back_btn)
        row.addWidget(self.fwd_btn)
        rv.addLayout(row)
        row2 = QHBoxLayout()
        self.del_btn = QPushButton("Delete word")
        self.del_btn.clicked.connect(self.delete_word)
        self.join_btn = QPushButton("Join with next word")
        self.join_btn.clicked.connect(self.join_next)
        row2.addWidget(self.del_btn)
        row2.addWidget(self.join_btn)
        row2.addStretch(1)
        rv.addLayout(row2)
        rv.addWidget(QLabel("Text of this page:"))
        self.preview = QTextBrowser()
        rv.addWidget(self.preview, 1)
        brow = QHBoxLayout()
        brow.addStretch(1)
        self.save_btn = QPushButton("Save corrections")
        self.save_btn.setObjectName("primary")
        self.save_btn.clicked.connect(self.save)
        self.export_btn = QPushButton("Export text…")
        self.export_btn.setToolTip("Save the text of this book as a Word or text file (with your corrections)")
        self.export_btn.clicked.connect(self.export_text)
        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.close)
        brow.addWidget(self.export_btn)
        brow.addWidget(self.save_btn)
        brow.addWidget(self.close_btn)
        rv.addLayout(brow)
        split.addWidget(right)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setChildrenCollapsible(False)
        self.scroll.setMinimumWidth(420)
        right.setMinimumWidth(380)
        split.setSizes([700, 520])
        root.addWidget(split, 1)

        self.canvas.picked.connect(self.select)
        self.prev_page.clicked.connect(lambda: self.goto_page(self.cur - 1))
        self.next_page.clicked.connect(lambda: self.goto_page(self.cur + 1))
        self.page_spin.valueChanged.connect(lambda n: self.goto_page(n - 1))
        self.thr.valueChanged.connect(lambda _v: self.refresh_flags())
        for key, fn in (("Ctrl+Right", lambda: self.goto_issue(True)), ("Ctrl+Left", lambda: self.goto_issue(False))):
            QShortcut(QKeySequence(key), self, activated=fn)
        self.goto_page(self.cur)
        self.goto_issue(True, include_current=True)

    # --- data
    def words(self, pno=None):
        return self.layers[self.cur if pno is None else pno][2]

    def flagged(self, pno=None):
        return ocr.flagged(self.words(pno), self.thr.value())

    def total_flagged(self):
        return sum(len(self.flagged(p)) for p in self.pages)

    # --- pages
    def goto_page(self, pno):
        if pno not in self.layers:
            # pages without recognised words (they already had text) are skipped
            step = 1 if pno > self.cur else -1
            nxt = [p for p in self.pages if (p > self.cur if step > 0 else p < self.cur)]
            if not nxt:
                self.page_spin.blockSignals(True)
                self.page_spin.setValue(self.cur + 1)
                self.page_spin.blockSignals(False)
                return
            pno = nxt[0] if step > 0 else nxt[-1]
        self.cur, self.sel = pno, -1
        self.page_spin.blockSignals(True)
        self.page_spin.setValue(pno + 1)
        self.page_spin.blockSignals(False)
        self._render()
        self.refresh_flags()
        self.edit.clear()
        self.crop.clear()

    def _render(self):
        """Draw the page as wide as the picture area (so it needs no sideways scrolling)."""
        import pymupdf
        pg = self.doc[self.cur]
        avail = max(420, self.scroll.viewport().width() - 6)
        k = avail / pg.rect.width                                  # pixels per point
        k = max(0.8, min(k, 3.0))
        pix = pg.get_pixmap(matrix=pymupdf.Matrix(k, k), alpha=False)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
        self._pix = QPixmap.fromImage(img)
        self._k = k
        self.canvas.sel = self.sel
        self.canvas.set_page(self._pix, self.words(), k)

    def showEvent(self, ev):  # noqa: N802
        super().showEvent(ev)
        if getattr(self, "_pix", None) is not None:
            self._render()                                         # now that the window has its real size
            if self.sel >= 0:
                self.select(self.sel)

    def refresh_flags(self):
        self.canvas.flag = set(self.flagged())
        self.canvas.update()
        self.count.setText(f"{len(self.canvas.flag)} doubtful word(s) on this page · {self.total_flagged()} in the book")
        self._preview()

    def _preview(self):
        lines, order = {}, []
        fl = set(self.flagged())
        for i, w in enumerate(self.words()):
            k = (w.block, w.par, w.line)
            if k not in lines:
                lines[k] = []
                order.append(k)
            t = _html.escape(w.text)
            if i == self.sel:
                t = f"<b><u>{t}</u></b>"
            elif i in fl:
                t = f"<span style='background:#e8a020;color:#000'>{t}</span>"
            lines[k].append(t)
        self.preview.setHtml("<br>".join(" ".join(lines[k]) for k in order))

    # --- one word
    def select(self, i):
        ws = self.words()
        if not 0 <= i < len(ws):
            return
        self.sel = i
        self.canvas.sel = i
        self.edit.setText(ws[i].text)
        self.edit.selectAll()
        self.edit.setFocus()
        r = self.canvas.box(i)
        crop = self._pix.copy(r.adjusted(-6, -6, 6, 6).toRect())
        if not crop.isNull():
            big = crop.scaledToHeight(70, Qt.SmoothTransformation) if crop.height() else crop
            self.crop.setPixmap(big.scaledToWidth(420, Qt.SmoothTransformation) if big.width() > 420 else big)
        self.scroll.ensureVisible(int(r.center().x()), int(r.center().y()), 80, 120)
        self.canvas.update()
        self._preview()

    def accept_word(self):
        if self.sel < 0:
            self.goto_issue(True)
            return
        w = self.words()[self.sel]
        text = self.edit.text().strip()
        if not text:
            self.delete_word()
            return
        if text != w.text:
            w.text = text
            self.text_changed.add(self.cur)
        if w.conf < 100:
            w.conf = 100.0                # confirmed by a person
            self.dirty = True
        self.dirty = True
        self.refresh_flags()
        self.goto_issue(True, after=self.sel)

    def delete_word(self):
        if self.sel < 0:
            return
        del self.words()[self.sel]
        self.text_changed.add(self.cur)
        self.dirty = True
        i = self.sel
        self.sel = -1
        self.canvas.words = self.words()
        self.canvas.sel = -1
        self.refresh_flags()
        self.goto_issue(True, after=i - 1)

    def join_next(self):
        ws = self.words()
        if self.sel < 0 or self.sel + 1 >= len(ws):
            return
        a, b = ws[self.sel], ws[self.sel + 1]
        a.text = self.edit.text().strip() + b.text
        a.x0, a.y0, a.x1, a.y1 = min(a.x0, b.x0), min(a.y0, b.y0), max(a.x1, b.x1), max(a.y1, b.y1)
        a.conf = 100.0
        del ws[self.sel + 1]
        self.text_changed.add(self.cur)
        self.dirty = True
        self.canvas.words = ws
        self.refresh_flags()
        self.select(self.sel)

    def goto_issue(self, forward=True, include_current=False, after=None):
        """Select the next (or previous) doubtful word, moving across pages."""
        base = self.sel if after is None else after
        fl = self.flagged()
        if forward:
            nxt = [i for i in fl if (i >= base if include_current else i > base)]
        else:
            nxt = [i for i in fl if i < base]
        if nxt:
            self.select(nxt[0] if forward else nxt[-1])
            return
        pages = [p for p in self.pages if (p > self.cur if forward else p < self.cur) and self.flagged(p)]
        if pages:
            self.goto_page(pages[0] if forward else pages[-1])
            fl = self.flagged()
            self.select(fl[0] if forward else fl[-1])
        else:
            self.edit.setPlaceholderText("No more doubtful words" if not self.flagged() else "")

    # --- saving
    def save(self, dest=None):
        """Write the corrected PDF. -> the path written. (Reader: to a side file, then swapped in.)"""
        if dest is None:
            dest = self.path + ".reviewed.pdf"
        self.doc.close()
        try:
            ocr.rewrite_layers(self.path, dest, self.layers, self.text_changed)
        finally:
            import pymupdf
            self.doc = pymupdf.open(self.path)
        self.saved_to = str(dest)
        self.dirty = False                # (text_changed is kept: every save is rebuilt from the original file)
        return self.saved_to

    def export_text(self):
        """Word/text file of the book including corrections made so far (they need not be saved into the PDF first)."""
        from PySide6.QtWidgets import QFileDialog
        f, flt = QFileDialog.getSaveFileName(self, "Export text", str(Path(self.path).with_suffix("")),
                                             "Word document (*.docx);;Text file (*.txt)")
        if not f:
            return
        if not Path(f).suffix:
            f += ".docx" if "docx" in flt else ".txt"
        self.export_to(f)

    def export_to(self, dest):
        import os
        tmp = self.path + ".export.pdf"
        self.doc.close()
        try:
            ocr.rewrite_layers(self.path, tmp, self.layers, set(self.layers))      # a throw-away copy with every correction
            ocr.export_text(tmp, dest, Path(self.path).stem)
        finally:
            import pymupdf
            try:
                os.remove(tmp)
            except OSError:
                pass
            self.doc = pymupdf.open(self.path)
        return str(dest)

    def done_with_changes(self):
        return self.saved_to is not None

    def closeEvent(self, ev):  # noqa: N802
        if self.dirty:
            r = QMessageBox.question(self, "Review recognised text", "Save your corrections before closing?",
                                     QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if r == QMessageBox.Cancel:
                ev.ignore()
                return
            if r == QMessageBox.Save:
                self.save()
        try:
            self.doc.close()
        except Exception:  # noqa: BLE001
            pass
        super().closeEvent(ev)
