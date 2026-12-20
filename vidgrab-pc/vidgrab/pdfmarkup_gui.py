"""Tools page "Mark up PDF": highlight, underline, strike, notes, text, pen, shapes, stamps, signature picture, form filling."""
import copy
import io
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPainterPath
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from . import pdfmarkup as pm
from . import pdforganize as po
from .media import Cancelled, MediaError
from .pdfmarkup_view import MarkupView
from .pdftools_gui import FILTER, usable
from .tools_gui import close_button, confirm_discard, ProgressBlock, Worker, card, label
from .widgets import ElidedLabel, FlowLayout, reveal, run_bg

COLOURS = {"Yellow": "#FFEB3B", "Green": "#9CCC65", "Blue": "#4FC3F7", "Pink": "#F48FB1", "Orange": "#FFB74D",
           "Red": "#E53935", "Black": "#000000", "Dark blue": "#1A3A8F", "Dark green": "#2E7D32", "Purple": "#7B1FA2"}
TOOL_LABELS = (("select", "↖ Select", "Click a mark to select it: drag to move, Delete to remove, double-click to edit text"),
               ("highlight", "🖍 Highlight", "Drag across text"),
               ("underline", "U̲ Underline", "Drag across text"),
               ("strike", "S̶ Strike", "Drag across text"),
               ("note", "🗒 Note", "Click to place a sticky note"),
               ("text", "T Text", "Drag a box (or click) and type"),
               ("pen", "✎ Pen", "Draw freehand"),
               ("rect", "▭ Box", "Drag a rectangle"),
               ("ellipse", "◯ Oval", "Drag an oval"),
               ("line", "╱ Line", "Drag a line"),
               ("arrow", "➚ Arrow", "Drag an arrow"),
               ("stamp", "▣ Stamp", "Click to stamp the chosen words"),
               ("image", "✍ Sign", "Click to place your signature or picture"))
DEFAULT_COLOUR = {"highlight": "Yellow", "underline": "Blue", "strike": "Red", "text": "Black", "stamp": "Dark green"}


def png_of(img):
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


class Canvas(QWidget):
    """A pad to sign on with the mouse (or finger)."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(480, 170)
        self.setCursor(Qt.CrossCursor)
        self.strokes = []

    def paintEvent(self, e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), Qt.white)
        p.setPen(QPen(QColor("#bbbbbb"), 1, Qt.DashLine))
        p.drawLine(16, self.height() - 40, self.width() - 16, self.height() - 40)
        p.setPen(QPen(QColor("#1a237e"), 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        for s in self.strokes:
            path = QPainterPath(s[0])
            for q in s[1:]:
                path.lineTo(q)
            if len(s) == 1:
                p.drawPoint(s[0])
            p.drawPath(path)

    def mousePressEvent(self, e):  # noqa: N802
        self.strokes.append([e.position()])

    def mouseMoveEvent(self, e):  # noqa: N802
        if self.strokes and e.buttons() & Qt.LeftButton:
            self.strokes[-1].append(e.position())
            self.update()

    def to_png(self):
        """Only the ink, on a transparent background, trimmed to its edges."""
        if not self.strokes:
            return None
        img = QImage(self.size() * 2, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(2, 2)
        p.setPen(QPen(QColor("#1a237e"), 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        for s in self.strokes:
            path = QPainterPath(s[0])
            for q in s[1:]:
                path.lineTo(q)
            p.drawPath(path)
            if len(s) == 1:
                p.drawPoint(s[0])
        p.end()
        xs = [pt.x() * 2 for s in self.strokes for pt in s]
        ys = [pt.y() * 2 for s in self.strokes for pt in s]
        box = QRect(int(min(xs)) - 8, int(min(ys)) - 8, int(max(xs) - min(xs)) + 16, int(max(ys) - min(ys)) + 16)
        return png_of(img.copy(box.intersected(img.rect())))


def picture_png(path):
    """A picture file as PNG, with a white or near-white background made transparent (for a scanned signature)."""
    from PIL import Image
    try:
        im = Image.open(path).convert("RGBA")
    except Exception:  # noqa: BLE001
        raise MediaError("That picture can't be opened.")
    px = im.load()
    for y in range(im.height):
        for x in range(im.width):
            r, g, b, a = px[x, y]
            if r > 225 and g > 225 and b > 225:
                px[x, y] = (r, g, b, 0)
    bbox = im.getbbox()
    if bbox:
        im = im.crop(im.split()[3].getbbox() or bbox)
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


class SignatureDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Your signature")
        self.png = None
        v = QVBoxLayout(self)
        v.addWidget(QLabel("Sign with the mouse (or finger), or use a picture of your signature."))
        self.canvas = Canvas()
        v.addWidget(self.canvas)
        row = QHBoxLayout()
        clear = QPushButton("Clear")
        clear.clicked.connect(lambda: (self.canvas.strokes.clear(), self.canvas.update()))
        pic = QPushButton("Use a picture…")
        pic.clicked.connect(self.pick)
        row.addWidget(clear)
        row.addWidget(pic)
        row.addStretch(1)
        v.addLayout(row)
        self.msg = QLabel("")
        v.addWidget(self.msg)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept_drawn)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def accept_drawn(self):
        self.png = self.canvas.to_png()
        if self.png:
            self.accept()
        else:
            self.msg.setText("Draw your signature first, or use a picture.")

    def pick(self):
        f, _ = QFileDialog.getOpenFileName(self, "Picture of your signature", "", "Pictures (*.png *.jpg *.jpeg *.bmp *.gif *.webp)")
        if f:
            try:
                self.png = picture_png(f)
            except MediaError as e:
                self.msg.setText(str(e))
                return
            self.accept()


class FormDialog(QDialog):
    """Fill in the fields of a PDF form."""

    def __init__(self, fields, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Fill in the form")
        self.resize(520, 480)
        self.fields, self.editors = fields, {}
        v = QVBoxLayout(self)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        host = QWidget()
        form = QFormLayout(host)
        for f in fields:
            if f["kind"] == "checkbox" or f["kind"] == "radio":
                w = QCheckBox()
                w.setChecked(bool(f["value"]))
            elif f["kind"] == "choice":
                w = QComboBox()
                w.setEditable(True)
                w.addItems(f["choices"])
                w.setCurrentText(str(f["value"]))
            else:
                w = QLineEdit(str(f["value"]))
            w.setEnabled(not f["readonly"])
            self.editors[f["id"]] = w
            form.addRow(f"{f['name']}  (page {f['page'] + 1})", w)
        sc.setWidget(host)
        v.addWidget(sc)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def values(self):
        out = {}
        for f in self.fields:
            w = self.editors[f["id"]]
            v = w.isChecked() if isinstance(w, QCheckBox) else (w.currentText() if isinstance(w, QComboBox) else w.text())
            if v != f["value"] and not f["readonly"]:
                out[f["id"]] = v
        return out


class MarkupPage(QWidget):
    """Open a PDF, mark it up, save a new PDF. The original is never changed."""

    def __init__(self, win):
        super().__init__()
        self.win, self.worker = win, None
        self.data, self.path = None, ""
        self.undo, self.redo, self._state = [], [], []
        self._last = ""
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)

        top = QHBoxLayout()
        top.addWidget(label("Open a PDF, pick a tool and draw on the pages. Your marks become real PDF annotations that "
                            "other programs show too.", "sub", True), 1)
        self.form_btn = QPushButton("📝 Fill form…")
        self.form_btn.setToolTip("Fill in the form fields of this PDF")
        self.form_btn.clicked.connect(self.fill_form)
        b = QPushButton("Open a file…")
        b.clicked.connect(self.choose)
        self.close_btn = close_button(self)
        top.addWidget(self.form_btn)
        top.addWidget(b)
        top.addWidget(self.close_btn)
        v.addLayout(top)

        bar = card()
        bv = QVBoxLayout(bar)
        bv.setContentsMargins(10, 8, 10, 8)
        r1 = FlowLayout()
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.tool_btns = {}
        for key, text, tip in TOOL_LABELS:
            btn = QPushButton(text)
            btn.setCheckable(True)
            btn.setToolTip(tip)
            btn.clicked.connect(lambda _=False, k=key: self.set_tool(k))
            self.group.addButton(btn)
            self.tool_btns[key] = btn
            r1.addWidget(btn)
        r1.addStretch(1)
        bv.addLayout(r1)
        r2 = FlowLayout()
        r2.addWidget(QLabel("Colour"))
        self.colour = QComboBox()
        for name, hx in COLOURS.items():
            self.colour.addItem(name, hx)
        self.colour.currentIndexChanged.connect(lambda _=0: self._apply_options())
        r2.addWidget(self.colour)
        r2.addWidget(QLabel("Thickness"))
        self.thick = QDoubleSpinBox()
        self.thick.setRange(0.5, 20)
        self.thick.setSingleStep(0.5)
        self.thick.setValue(2)
        self.thick.valueChanged.connect(lambda _=0: self._apply_options())
        r2.addWidget(self.thick)
        self.fillbox = QCheckBox("Fill shapes")
        self.fillbox.toggled.connect(lambda _=False: self._apply_options())
        r2.addWidget(self.fillbox)
        r2.addWidget(QLabel("Text size"))
        self.size = QDoubleSpinBox()
        self.size.setRange(6, 72)
        self.size.setValue(14)
        self.size.valueChanged.connect(lambda _=0: self._apply_options())
        r2.addWidget(self.size)
        r2.addWidget(QLabel("Stamp"))
        self.stamp = QComboBox()
        self.stamp.setEditable(True)
        self.stamp.addItems(pm.STAMPS)
        self.stamp.currentTextChanged.connect(lambda _=0: self._apply_options())
        r2.addWidget(self.stamp)
        sig = QPushButton("✍ Signature…")
        sig.setToolTip("Draw or choose the signature used by the ✍ Sign tool")
        sig.clicked.connect(self.make_signature)
        r2.addWidget(sig)
        r2.addStretch(1)
        for text, fn, tip in (("－", lambda: self.view.zoom_by(1 / 1.2), "Zoom out"), ("＋", lambda: self.view.zoom_by(1.2), "Zoom in"),
                              ("Fit", lambda: self.view.set_zoom(1.0, True), "Fit the page width")):
            z = QPushButton(text)
            z.setToolTip(tip)
            z.clicked.connect(lambda _=False, f=fn: f())
            r2.addWidget(z)
        self.undo_btn = QPushButton("↶ Undo")
        self.undo_btn.clicked.connect(self.do_undo)
        self.redo_btn = QPushButton("↷ Redo")
        self.redo_btn.clicked.connect(self.do_redo)
        r2.addWidget(self.undo_btn)
        r2.addWidget(self.redo_btn)
        bv.addLayout(r2)
        v.addWidget(bar)

        self.view = MarkupView()
        self.view.marks_changed.connect(self._changed)
        self.view.status.connect(lambda t: self.info.setText(t))
        self.view.page_changed.connect(lambda _=0: self._status())
        v.addWidget(self.view, 1)

        row = QHBoxLayout()
        self.info = ElidedLabel("No file opened yet")
        self.info.setObjectName("sub")
        row.addWidget(self.info, 1)
        self.perm = QCheckBox("Make marks permanent")
        self.perm.setToolTip("Burn the marks into the pages so they can't be edited or removed later")
        row.addWidget(self.perm)
        self.save_btn = QPushButton("Save as new PDF…")
        self.save_btn.setObjectName("primary")
        self.save_btn.setStyleSheet("padding: 12px 26px; font-size: 14px;")
        self.save_btn.clicked.connect(self.save)
        row.addWidget(self.save_btn)
        v.addLayout(row)
        self.prog = ProgressBlock(self.cancel_run)
        v.addWidget(self.prog)
        self.result = QFrame()
        rl = QHBoxLayout(self.result)
        rl.setContentsMargins(0, 0, 0, 0)
        self.result_text = ElidedLabel("")
        self.result_text.setObjectName("sub")
        show = QPushButton("Show in folder")
        show.clicked.connect(lambda: reveal(self._last) if self._last else None)
        rl.addWidget(self.result_text, 1)
        rl.addWidget(show)
        self.result.hide()
        v.addWidget(self.result)
        self.tool_btns["select"].setChecked(True)
        self._enable()

    # ---------------------------------------------------------------- tools
    def set_tool(self, key):
        self.view.tool = key
        self.tool_btns[key].setChecked(True)
        if key in DEFAULT_COLOUR:
            self.colour.setCurrentText(DEFAULT_COLOUR[key])
        elif key not in ("select",) and self.colour.currentText() in ("Yellow", "Black", "Dark green"):
            self.colour.setCurrentText("Red")
        self._apply_options()
        if key == "image" and not self.view.image_png:
            self.make_signature()

    def _apply_options(self):
        v = self.view
        v.color = self.colour.currentData()
        v.width = self.thick.value()
        v.fill = v.color if self.fillbox.isChecked() else ""
        v.font_size = self.size.value()
        v.stamp_text = self.stamp.currentText().strip() or "APPROVED"
        # a selected mark takes on new colour / thickness choices
        m = v.selected
        if m is not None and v.tool == "select":
            changed = False
            if m["t"] != "image" and m.get("color") != v.color:
                m["color"], changed = v.color, True
            if m["t"] in ("rect", "ellipse", "line", "arrow", "ink") and m.get("width") != v.width:
                m["width"], changed = v.width, True
            if changed:
                self._changed()
                v.viewport().update()

    def make_signature(self):
        d = SignatureDialog(self)
        if d.exec() and d.png:
            self.view.image_png = d.png
            self.info.setText("Signature ready. Click on the page to place it (drag to choose the size).")
            self.tool_btns["image"].setChecked(True)
            self.view.tool = "image"

    # ---------------------------------------------------------------- open
    def choose(self):
        f, _ = QFileDialog.getOpenFileName(self, "Open a file", "", FILTER)
        if f:
            self.add_files([f])

    def add_files(self, paths):
        paths = usable(paths)
        if paths:
            self.info.setText("Opening…")
            self.result.hide()
            p = paths[0]
            run_bg(lambda: po.load_pdf_bytes(p), lambda data: self._opened(p, data), lambda e: self.info.setText("⚠ " + e))

    def close_file(self):
        """Remove the PDF and the marks from this page (the original is never touched)."""
        if self.worker:
            self.info.setText("Wait for saving to finish first.")
            return
        if not confirm_discard(self, bool(self.view.marks)):
            return
        self.data, self.path = None, ""
        self.undo.clear()
        self.redo.clear()
        self._state = []
        self.view.clear()
        self.result.hide()
        self.info.setText("No file opened yet")
        self.close_btn.setEnabled(False)
        self._enable()

    def _opened(self, path, data):
        self.path, self.data = path, data
        self.close_btn.setEnabled(True)
        self.view.set_pdf(data)
        self.undo.clear()
        self.redo.clear()
        self._state = []
        self.view.set_marks([])
        self._status()
        self._enable()

    # ---------------------------------------------------------------- undo
    def _changed(self):
        new = copy.deepcopy(self.view.marks)
        if new == self._state:
            return
        self.undo.append(self._state)
        self.redo.clear()
        self._state = new
        self._status()
        self._enable()

    def _restore(self, state):
        self._state = copy.deepcopy(state)
        self.view.set_marks(copy.deepcopy(state))
        self._status()
        self._enable()

    def do_undo(self):
        if self.undo:
            self.redo.append(self._state)
            self._restore(self.undo.pop())

    def do_redo(self):
        if self.redo:
            self.undo.append(self._state)
            self._restore(self.redo.pop())

    def _status(self):
        if not self.data:
            return
        n = self.view.doc.page_count
        k = len(self.view.marks)
        self.info.setText(f"{Path(self.path).name} · page {self.view.current_page() + 1} of {n} · "
                          f"{k} mark{'s' if k != 1 else ''} added")

    def _enable(self):
        have = bool(self.data)
        busy = bool(self.worker)
        self.save_btn.setEnabled(have and not busy)
        self.undo_btn.setEnabled(bool(self.undo) and not busy)
        self.redo_btn.setEnabled(bool(self.redo) and not busy)
        self.form_btn.setEnabled(have and not busy)

    # ---------------------------------------------------------------- forms
    def fill_form(self):
        if not self.data:
            return
        try:
            fields = pm.list_fields(self.data)
        except MediaError as e:
            self.info.setText("⚠ " + str(e))
            return
        if not fields:
            self.info.setText("This PDF has no form fields to fill in. Use the ✍ Text tool to type on it instead.")
            return
        d = FormDialog(fields, self)
        if d.exec():
            vals = d.values()
            if vals:
                self.data = pm.fill_fields(self.data, vals)
                self.view.set_pdf(self.data, keep_position=True)
                self.info.setText("Form filled in. It is saved when you save the PDF.")

    # ---------------------------------------------------------------- save
    def save(self):
        if not self.data:
            return
        start = str(Path(self.path).with_name(po.default_name(self.path, "marked")))
        dest, _ = QFileDialog.getSaveFileName(self, "Save the new PDF", start, "PDF (*.pdf)")
        if dest:
            self.save_to(dest)

    def save_to(self, dest):
        if not dest.lower().endswith(".pdf"):
            dest += ".pdf"
        data, marks, flat = self.data, copy.deepcopy(self.view.marks), self.perm.isChecked()
        self.worker = w = Worker()
        w.progress.connect(lambda f, t: self.prog.update_to(f, t))
        w.finished.connect(self._done)
        w.failed.connect(self._failed)
        self.result.hide()
        self.prog.running()
        self._enable()

        def work(job):
            def prog(f, t):
                if job.cancelled:
                    raise Cancelled()
                job.report(f, t)
            pm.apply_marks(data, marks, dest, flatten=flat, progress=prog)
            return dest

        w.start(work)

    def _done(self, path):
        self.worker = None
        self.prog.idle("")
        self._last = path
        self.result_text.setText(f"✓ Saved {Path(path).name}")
        self.result.show()
        self._enable()

    def _failed(self, msg):
        self.worker = None
        self.prog.idle("⚠ " + msg)
        self._enable()

    def cancel_run(self):
        if self.worker:
            self.prog.cancel.setEnabled(False)
            self.worker.cancel()
