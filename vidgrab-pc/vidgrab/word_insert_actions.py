"""What the Insert tab does to the document: breaks, tables, pictures, links, bookmarks, headers and footers, page numbers, symbols."""
import copy
import json
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QColor, QImage, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument, QTextFormat, QTextLength
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QMessageBox, QSpinBox, QVBoxLayout, QComboBox)

from .docmodel import Doc, Para, Run, make_image
from .editor_bridge import (FIELD, LINK_COLOR, REFFMT, _To, insert_image, insert_page_break, insert_rule, ref_fmt_of, table_format)

SYMBOLS = {
    "Common": "© ® ™ § ¶ † ‡ • … ° ± × ÷ ¼ ½ ¾ € £ ¥ ¢ ‰ « » ‹ › “ ” ‘ ’ – — µ ¿ ¡".split(),
    "Arrows": "← ↑ → ↓ ↔ ↕ ⇐ ⇑ ⇒ ⇓ ⇔ ↖ ↗ ↘ ↙ ↩ ↪ ➜ ➤".split(),
    "Math": "∑ ∏ √ ∞ ∫ ∂ ∆ ∇ ≈ ≠ ≡ ≤ ≥ ∈ ∉ ∪ ∩ ⊂ ⊃ ∧ ∨ ¬ ∀ ∃ ∅ π θ λ μ σ Ω".split(),
    "Greek": list("αβγδεζηθικλμνξοπρστυφχψωΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ"),
    "Ethiopic": list("ሀሁሂሃሄህሆለሉሊላሌልሎሐሑሒሓሔሕሖመሙሚማሜምሞሰሱሲሳሴስሶረሩሪራሬርሮሸሹሺሻሼሽሾቀቁቂቃቄቅቆበቡቢባቤብቦ።፣፤፥፦፧፨፠"),
    "Shapes": list("■□▲△▼▽◆◇○●★☆♠♣♥♦♪♫☀☁☂✓✔✗✘☎✉"),
}
DATE_FORMATS = ["%A, %B %d, %Y", "%d %B %Y", "%B %d, %Y", "%m/%d/%Y", "%d/%m/%Y", "%Y-%m-%d", "%d-%b-%y", "%H:%M", "%I:%M %p",
                "%Y-%m-%d %H:%M", "%d %B %Y %H:%M"]
PAGE_TOKENS = (("{pages}", "NUMPAGES"), ("{page}", "PAGE"))


# ------------------------------------------------------------------ header / footer content as model paragraphs
def hf_para(left="", center="", right="", width_pt=451.0):
    """One paragraph with three parts: left text, centred text and right text (page numbers are {page} and {pages})."""
    runs = []
    for k, part in enumerate((left, center, right)):
        if k:
            runs.append(Run("\t"))
        runs.extend(_runs_from_tokens(part))
    return Para(runs, "p", 1, False, "", {"tabs": [(round(width_pt / 2, 1), "center", ""), (round(width_pt, 1), "right", "")],
                                          "after": 0.0, "before": 0.0})


def _runs_from_tokens(text):
    out, rest = [], text
    while rest:
        hits = [(rest.find(t), t, f) for t, f in PAGE_TOKENS if t in rest]
        if not hits:
            out.append(Run(rest))
            break
        pos, tok, fld = min(hits)
        if pos:
            out.append(Run(rest[:pos]))
        out.append(Run("1", field=fld))
        rest = rest[pos + len(tok):]
    return out


def hf_parts(blocks):
    """-> (left, center, right) when the blocks are a single simple paragraph made by hf_para or by hand, else None."""
    if len(blocks) != 1 or not isinstance(blocks[0], Para):
        return None
    parts, cur = [], ""
    for r in blocks[0].runs:
        if r.field in ("PAGE", "NUMPAGES"):
            cur += "{page}" if r.field == "PAGE" else "{pages}"
        elif r.text == "\t":
            parts.append(cur)
            cur = ""
        elif r.field or r.link or r.foot:
            return None
        else:
            cur += r.text
    parts.append(cur)
    if len(parts) == 1:                                   # no tabs: the whole text belongs to the alignment of the paragraph
        al = blocks[0].align
        return ("", "", parts[0]) if al == "right" else ("", parts[0], "") if al == "center" else (parts[0], "", "")
    parts += [""] * (3 - len(parts))
    return tuple(parts[:3]) if len(parts) <= 3 else None


class HeaderDialog(QDialog):
    def __init__(self, parent, kind, blocks):
        super().__init__(parent)
        self.setWindowTitle("Edit " + kind)
        self.setMinimumWidth(480)
        v = QVBoxLayout(self)
        parts = hf_parts(blocks) if blocks else ("", "", "")
        form = QFormLayout()
        self.edits = [QLineEdit() for _ in range(3)]
        for e, name in zip(self.edits, ("Left", "Centre", "Right")):
            form.addRow(name, e)
        v.addLayout(form)
        note = QLabel("Type {page} for the page number and {pages} for the number of pages.")
        note.setWordWrap(True)
        v.addWidget(note)
        self.complex = parts is None
        if self.complex:
            v.addWidget(QLabel("This " + kind.lower() + " has pictures, tables or other content this window cannot show. "
                               "Saving here replaces it with the text above."))
        else:
            for e, t in zip(self.edits, parts):
                e.setText(t)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        v.addWidget(box)

    def values(self):
        return [e.text() for e in self.edits]


class InsertActions:
    # ---------------------------------------------------------------- pages
    def cmd_pagebreak(self, _v=None):
        self.cmd_page_break()

    def cmd_blankpage(self, _v=None):
        self._leave_table()
        insert_page_break(self.doc, self.cur)
        insert_page_break(self.doc, self.cur)

    def cmd_cover_page(self, style):
        if not style:
            return
        from .word_canvas import normal_block
        c = QTextCursor(self.doc)
        c.beginEditBlock()
        c.insertBlock(normal_block())
        c.setPosition(0)
        title = {"classic": 36, "banded": 40, "simple": 30, "sideline": 34}.get(style, 34)
        bf = normal_block()
        bf.setTopMargin(150)
        bf.setBottomMargin(16)
        bf.setAlignment(Qt.AlignHCenter if style != "sideline" else Qt.AlignLeft)
        cf = QTextCharFormat()
        cf.setFontPointSize(title)
        cf.setFontWeight(75)
        c.setBlockFormat(bf)
        c.insertText("Document title", cf)
        bf2 = normal_block()
        bf2.setAlignment(bf.alignment())
        cf2 = QTextCharFormat()
        cf2.setFontPointSize(16)
        cf2.setForeground(QColor("#555555"))
        c.insertBlock(bf2, cf2)
        c.insertText("Subtitle")
        c.insertBlock(bf2, cf2)
        c.insertText((self.meta.get("author") or "Author") + "   " + datetime.now().strftime("%d %B %Y"))
        c.insertBlock(QTextBlockFormat(), QTextCharFormat())
        insert_page_break(self.doc, c)
        c.endEditBlock()
        self.cur.setPosition(0)
        self.cur.select(QTextCursor.BlockUnderCursor)
        self.cur.setPosition(0)
        self.cur.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)

    # ---------------------------------------------------------------- tables
    def cmd_insert_table(self, rc):
        rows, cols = int(rc[0]), int(rc[1])
        fmt = table_format()
        fmt.setColumnWidthConstraints([QTextLength(QTextLength.PercentageLength, 100.0 / cols)] * cols)
        c = self.cur
        if c.block().text() and not c.atBlockStart():
            c.insertBlock()
        t = c.insertTable(rows, cols, fmt)
        c.setPosition(t.cellAt(0, 0).firstCursorPosition().position())

    def cmd_insert_table_dialog(self, _v=None):
        d = QDialog(self.window())
        d.setWindowTitle("Insert Table")
        form = QFormLayout(d)
        cols, rows = QSpinBox(), QSpinBox()
        for s, v in ((cols, 5), (rows, 2)):
            s.setRange(1, 63 if s is cols else 500)
            s.setValue(v)
        form.addRow("Number of columns", cols)
        form.addRow("Number of rows", rows)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(d.accept)
        box.rejected.connect(d.reject)
        form.addRow(box)
        if d.exec():
            self.cmd_insert_table((rows.value(), cols.value()))

    def cmd_convert_to_table(self, _v=None):
        if not self.cur.hasSelection():
            return
        a, b = self.cur.selectionStart(), self.cur.selectionEnd()
        lines = [l for l in self.cur.selection().toPlainText().replace("\u2029", "\n").split("\n")]
        sep = "\t" if any("\t" in l for l in lines) else ("," if any("," in l for l in lines) else None)
        rows = [l.split(sep) if sep else [l] for l in lines if l != ""]
        if not rows:
            return
        n = max(len(r) for r in rows)
        c = QTextCursor(self.doc)
        c.setPosition(a)
        c.setPosition(b, QTextCursor.KeepAnchor)
        c.removeSelectedText()
        self.cur.setPosition(a)
        from .docmodel import Cell, Table
        tbl = Table(rows=[[Cell([Para([Run(r[j] if j < len(r) else "")])]) for j in range(n)] for r in rows])
        to = _To(self.doc)
        to.table(self.cur, tbl, not self.cur.block().text())

    # ---------------------------------------------------------------- pictures, links, bookmarks
    def cmd_picture(self, where):
        if where != "device":
            self.page_notice("Online pictures need a web connection this app doesn't use; choose This Device.")
            return
        f, _ = QFileDialog.getOpenFileName(self.window(), "Insert Picture", "", "Pictures (*.png *.jpg *.jpeg *.gif *.bmp *.webp)")
        if not f:
            return
        data = Path(f).read_bytes()
        im = make_image(data, Path(f).stem)
        if im is None:
            q = QImage.fromData(data)
            if q.isNull():
                self.page_notice("That file is not a picture this app can read.")
                return
            from PySide6.QtCore import QBuffer, QIODevice
            buf = QBuffer()
            buf.open(QIODevice.WriteOnly)
            q.save(buf, "PNG")
            im = make_image(bytes(buf.data()), Path(f).stem)
        insert_image(self.doc, self.images, self.cur, im, self.text_width())
        self.images = self.images

    def cmd_link(self, _v=None):
        c = self.cur
        d = QDialog(self.window())
        d.setWindowTitle("Insert Link")
        form = QFormLayout(d)
        text, addr = QLineEdit(c.selectedText() if c.hasSelection() else ""), QLineEdit("https://")
        form.addRow("Text to display", text)
        form.addRow("Address", addr)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(d.accept)
        box.rejected.connect(d.reject)
        form.addRow(box)
        if not d.exec() or not addr.text().strip():
            return
        cf = QTextCharFormat()
        cf.setAnchor(True)
        cf.setAnchorHref(addr.text().strip())
        cf.setForeground(QColor(LINK_COLOR))
        cf.setFontUnderline(True)
        c.insertText(text.text() or addr.text().strip(), cf)

    def cmd_bookmark(self, _v=None):
        name, ok = QInputDialog.getText(self.window(), "Bookmark", "Bookmark name:")
        name = name.strip().replace(" ", "_")
        if ok and name:
            self._refs(lambda d: d.__setitem__("bm", name))

    # ---------------------------------------------------------------- headers, footers, page numbers
    def _hf_set(self, kind, blocks):
        self.meta["header" if kind == "Header" else "footer"] = blocks
        self._hf_cache = {}
        self.doc.setModified(True)
        self.update()

    def _hf_width_pt(self):
        return self.text_width() * 72 / 96

    def cmd_header(self, how):
        self._hf("Header", how)

    def cmd_footer(self, how):
        self._hf("Footer", how)

    def _hf(self, kind, how):
        key = "header" if kind == "Header" else "footer"
        if how is None:
            self._hf_set(kind, [])
        elif how == "blank":
            self._hf_set(kind, [hf_para("", "", "", self._hf_width_pt())])
        elif how == "three":
            self._hf_set(kind, [hf_para("Left", "Centre", "Right", self._hf_width_pt())])
        elif how == "edit":
            d = HeaderDialog(self.window(), kind, self.meta.get(key) or [])
            if d.exec():
                l, c, r = d.values()
                self._hf_set(kind, [hf_para(l, c, r, self._hf_width_pt())] if (l or c or r) else [])

    def cmd_page_number(self, where):
        if where is None:                                   # remove page numbers from the header and footer
            for key in ("header", "footer"):
                out = []
                for p in self.meta.get(key) or []:
                    if isinstance(p, Para):
                        p = copy.deepcopy(p)
                        p.runs = [r for r in p.runs if r.field not in ("PAGE", "NUMPAGES")]
                    out.append(p)
                self.meta[key] = out
            self._hf_cache = {}
            self.update()
            return
        if where == "here":
            cf = QTextCharFormat(self.cur.charFormat())
            cf.setProperty(FIELD, "PAGE")
            self.cur.insertText("1", cf)
            return
        kind = "Header" if where == "top" else "Footer"
        key = kind.lower()
        old = hf_parts(self.meta.get(key) or []) or ("", "", "")
        left, center, right = old
        right = (right + " " if right and "{page}" not in right else "") + ("{page}" if "{page}" not in right else "")
        self._hf_set(kind, [hf_para(left, center, right, self._hf_width_pt())])

    # ---------------------------------------------------------------- text, symbols, date
    def cmd_symbol(self, ch):
        self.cur.insertText(ch)

    def cmd_symbol_dialog(self, _v=None):
        d = QDialog(self.window())
        d.setWindowTitle("Symbol")
        v = QVBoxLayout(d)
        combo = QComboBox()
        combo.addItems(list(SYMBOLS))
        lst = QListWidget()
        lst.setViewMode(QListWidget.IconMode)
        lst.setResizeMode(QListWidget.Adjust)
        lst.setMovement(QListWidget.Static)
        lst.setGridSize(__import__("PySide6.QtCore", fromlist=["QSize"]).QSize(40, 40))
        lst.setStyleSheet("font-size:20px;")
        lst.setMinimumSize(520, 260)

        def fill():
            lst.clear()
            lst.addItems(SYMBOLS[combo.currentText()])
        combo.currentIndexChanged.connect(fill)
        fill()
        v.addWidget(combo)
        v.addWidget(lst)
        lst.itemActivated.connect(lambda it: (self.cur.insertText(it.text()), self._moved()))
        box = QDialogButtonBox(QDialogButtonBox.Close)
        box.rejected.connect(d.reject)
        box.clicked.connect(lambda _b: d.accept())
        v.addWidget(box)
        d.exec()

    def cmd_date_time(self, _v=None):
        now = datetime.now()
        d = QDialog(self.window())
        d.setWindowTitle("Date and Time")
        v = QVBoxLayout(d)
        lst = QListWidget()
        lst.addItems([now.strftime(f) for f in DATE_FORMATS])
        lst.setCurrentRow(0)
        lst.itemActivated.connect(lambda _i: d.accept())
        v.addWidget(lst)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(d.accept)
        box.rejected.connect(d.reject)
        v.addWidget(box)
        if d.exec() and lst.currentItem():
            self.cur.insertText(lst.currentItem().text())

    def cmd_text_from_file(self, _v=None):
        from .books import BOOK_FILTER
        f, _ = QFileDialog.getOpenFileName(self.window(), "Insert Text from File", "", BOOK_FILTER)
        if not f:
            return
        from . import docread
        try:
            doc = docread.read_any(f)
        except Exception as e:  # noqa: BLE001
            self.page_notice("Can't read that file: " + str(e))
            return
        to = _To(self.doc)
        to.images = self.images
        to.n = len(self.images)
        to.blocks(self.cur, doc.blocks, False)

    def cmd_signature_line(self, _v=None):
        c = self.cur
        c.beginEditBlock()
        if c.block().text():
            c.insertBlock()
        c.insertText("X" + "_" * 40)
        c.insertBlock()
        cf = QTextCharFormat()
        cf.setFontPointSize(9)
        c.insertText("Signature", cf)
        c.insertBlock(QTextBlockFormat(), QTextCharFormat())
        c.endEditBlock()

    def cmd_quick_part(self, what):
        text = {"author": self.meta.get("author", ""), "title": self.meta.get("title", ""), "company": ""}.get(what, "")
        self.cur.insertText(text or f"[{what}]")

    def cmd_horizontal_line(self, _v=None):
        insert_rule(self.cur)

    # ---------------------------------------------------------------- header / footer drawing
    def hf_document(self, kind, page_no):
        """A small document with the header or footer text of page `page_no` (cached)."""
        blocks = self.meta.get(kind) or []
        if not blocks:
            return None
        cache = getattr(self, "_hf_cache", None)
        if cache is None:
            cache = self._hf_cache = {}
        key = (kind, page_no, self.pages, self.text_width())
        d = cache.get(key)
        if d is None:
            from .editor_bridge import doc_to_qt
            from .word_canvas import new_document
            bl = copy.deepcopy(blocks)
            for b in bl:
                for r in getattr(b, "runs", []):
                    if r.field == "PAGE":
                        r.text = str(page_no)
                    elif r.field == "NUMPAGES":
                        r.text = str(self.pages)
            d = new_document()
            doc_to_qt(Doc(blocks=bl), d)
            d.documentLayout().setPaintDevice(self.doc._device)
            f = d.defaultFont()
            f.setPointSizeF(10.0)
            f.setFamily(self.doc.defaultFont().family())
            d.setDefaultFont(f)
            d.setDocumentMargin(0)
            from PySide6.QtCore import QSizeF
            d.setPageSize(QSizeF(self.text_width(), -1))
            if len(cache) > 200:
                cache.clear()
            cache[key] = d
        return d
