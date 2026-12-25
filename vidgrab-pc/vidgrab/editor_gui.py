"""Tools page "Write & edit": a word processor for the everyday things. Opens any document VidGrab can read and saves
DOCX, ODT, RTF, EPUB, PDF, Markdown, HTML, FB2 or plain text."""
from pathlib import Path

from PySide6.QtCore import QRegularExpression, Qt, QTimer
from PySide6.QtGui import (QAction, QActionGroup, QColor, QFont, QFontDatabase, QIcon, QKeySequence, QPainter, QPixmap, QTextBlockFormat,
                           QTextCharFormat, QTextCursor, QTextDocument, QTextFormat, QTextListFormat, QTextOption)
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFontComboBox, QFormLayout, QFrame,
                               QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton, QSpinBox, QSplitter, QTextEdit,
                               QToolButton, QVBoxLayout, QWidget)

from . import editor_bridge as eb
from . import editor_page_gui as pg
from . import editor_refs as er
from . import editor_refs_gui as rg
from . import editor_review as rv
from . import editor_review_gui as rvg
from . import editor_objects as eo
from . import legacy_geez as lg
from . import editor_objects_gui as eog
from .editor_pages import PageEdit, PageGeometry
from .books import BOOK_FILTER
from .docmodel import Doc, Para, Run, make_image
from .media import MediaError
from .tools_gui import card, label
from .versions import VersionStore
from .widgets import ElidedLabel, FlowLayout, reveal, run_bg

SAVE_TYPES = {
    "Word document (*.docx)": "docx", "OpenDocument text (*.odt)": "odt", "Rich text (*.rtf)": "rtf", "EPUB book (*.epub)": "epub",
    "PDF (*.pdf)": "pdf", "Markdown (*.md)": "md", "Web page (*.html)": "html", "FictionBook (*.fb2)": "fb2", "Plain text (*.txt)": "txt",
}
DIRECT = {"docx", "odt", "rtf", "epub", "md", "html", "txt", "fb2"}       # formats a plain "Save" may write back to
LOSSY = {"md": "Markdown and plain text keep the words, headings, lists, links and tables, but not colours, fonts or sizes.",
         "txt": "Plain text keeps the words only.",
         "fb2": "FB2 keeps the words, headings, lists and pictures, but not colours or fonts.",
         "epub": "EPUB keeps the words, headings, lists, tables, pictures, colours and fonts."}
STYLES = ["Normal", "Heading 1", "Heading 2", "Heading 3", "Heading 4", "Quote", "Code"]
TEXT_COLOURS = {"Black": "#000000", "Dark red": "#b71c1c", "Red": "#e53935", "Orange": "#ef6c00", "Green": "#2e7d32",
                "Blue": "#1565c0", "Purple": "#7b1fa2", "Grey": "#616161"}
HIGHLIGHTS = {"Yellow": "#fff176", "Green": "#a5d6a7", "Blue": "#81d4fa", "Pink": "#f8bbd0", "Orange": "#ffcc80"}
SIZES = [8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 32, 36, 48, 72]


def swatch(hexcolor):
    pm = QPixmap(14, 14)
    pm.fill(QColor(hexcolor))
    return QIcon(pm)


class TableDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Insert table")
        f = QFormLayout(self)
        self.rows, self.cols = QSpinBox(), QSpinBox()
        for s, v in ((self.rows, 3), (self.cols, 3)):
            s.setRange(1, 50)
            s.setValue(v)
        self.header = QCheckBox("First row is a heading")
        self.header.setChecked(True)
        f.addRow("Rows", self.rows)
        f.addRow("Columns", self.cols)
        f.addRow(self.header)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)


class EditorPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.path, self.images = "", {}
        self.title, self.author, self.lang = "", "", ""
        self.page, self.header, self.footer = {}, [], []
        self._choice = None            # "overwrite" | "new" once decided for the opened file
        self._last = ""
        self._busy = False
        self.versions = VersionStore(self._versions_dir(), lambda: self._persist_versions())
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)
        v.setSpacing(6)

        # ---- toolbar row 1: file / edit
        bar = card()
        bv = QVBoxLayout(bar)
        bv.setContentsMargins(10, 8, 10, 8)
        bv.setSpacing(6)
        r1 = FlowLayout()
        self.buttons = {}
        for key, text, tip, fn in (("new", "＋ New", "Start a new empty document", self.new_doc),
                                   ("open", "📂 Open…", "Open a document (DOCX, DOC, ODT, RTF, EPUB, PDF, Markdown, text…)", self.open_dialog),
                                   ("save", "💾 Save", "Save (Ctrl+S)", self.save),
                                   ("saveas", "Save as…", "Save as DOCX, ODT, RTF, EPUB, PDF, Markdown, HTML, FB2 or text", self.save_as),
                                   ("undo", "↶", "Undo (Ctrl+Z)", lambda: self.edit.undo()),
                                   ("redo", "↷", "Redo (Ctrl+Y)", lambda: self.edit.redo()),
                                   ("find", "🔎 Find / replace", "Find and replace (Ctrl+F)", self.toggle_find),
                                   ("versions", "🕘 Versions", "Earlier saved copies of this document", self.show_versions)):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, f=fn: f())
            r1.addWidget(b)
            self.buttons[key] = b
            if key == "saveas":
                r1.addSpacing(14)
            if key == "redo":
                r1.addSpacing(14)
        r1.addStretch(1)
        bv.addLayout(r1)

        # ---- row 2: text formatting
        r2 = FlowLayout()
        self.style_box = QComboBox()
        self.style_box.addItems(STYLES)
        self.style_box.setToolTip("Paragraph style")
        self.style_box.activated.connect(self.apply_style)
        self.font_box = QFontComboBox()
        self.font_box.setMaximumWidth(170)
        self.font_box.setToolTip("Font")
        self.font_box.activated.connect(lambda _=0: self.set_font(self.font_box.currentFont().family()))
        self.size_box = QComboBox()
        self.size_box.setEditable(True)
        self.size_box.addItems([str(s) for s in SIZES])
        self.size_box.setFixedWidth(64)
        self.size_box.setToolTip("Font size")
        self.size_box.activated.connect(lambda _=0: self.set_size(self.size_box.currentText()))
        self.size_box.lineEdit().editingFinished.connect(lambda: self.set_size(self.size_box.currentText()))
        for w in (self.style_box, self.font_box, self.size_box):
            r2.addWidget(w)
        r2.addSpacing(8)
        self.fmt_btns = {}
        for key, text, tip, fn in (("b", "B", "Bold (Ctrl+B)", lambda on: self.set_fmt(weight=QFont.Bold if on else QFont.Normal)),
                                   ("i", "I", "Italic (Ctrl+I)", lambda on: self.set_fmt(italic=on)),
                                   ("u", "U", "Underline (Ctrl+U)", lambda on: self.set_fmt(underline=on)),
                                   ("s", "S", "Strike through", lambda on: self.set_fmt(strike=on)),
                                   ("sup", "x²", "Superscript", lambda on: self.set_fmt(valign="sup" if on else "")),
                                   ("sub", "x₂", "Subscript", lambda on: self.set_fmt(valign="sub" if on else ""))):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setToolTip(tip)
            b.setFixedWidth(34)
            f = b.font()
            f.setBold(key == "b")
            f.setItalic(key == "i")
            f.setUnderline(key == "u")
            f.setStrikeOut(key == "s")
            b.setFont(f)
            b.clicked.connect(lambda on, fn=fn: fn(on))
            self.fmt_btns[key] = b
            r2.addWidget(b)
        r2.addSpacing(8)
        self.colour_btn = self._menu_button("A▾", "Text colour", TEXT_COLOURS, self.set_colour, "Automatic")
        self.hl_btn = self._menu_button("🖍▾", "Highlight", HIGHLIGHTS, self.set_highlight, "No highlight")
        r2.addWidget(self.colour_btn)
        r2.addWidget(self.hl_btn)
        self.caps_btn = QPushButton("Aa▾")
        self.caps_btn.setToolTip("Small capitals or all capitals")
        cm = QMenu(self)
        for text, mode in (("Normal", ""), ("Small capitals", "small"), ("ALL CAPITALS", "all")):
            cm.addAction(text, lambda m=mode: self.set_caps(m))
        self.caps_btn.setMenu(cm)
        r2.addWidget(self.caps_btn)
        para_btn = QPushButton("¶ Paragraph…")
        para_btn.setToolTip("Line spacing, space before and after, indents")
        para_btn.clicked.connect(self.paragraph_dialog)
        r2.addWidget(para_btn)
        r2.addSpacing(8)
        for key, text, tip, fn in (("left", "⯇", "Align left", lambda: self.align(Qt.AlignLeft)),
                                   ("center", "☰", "Centre", lambda: self.align(Qt.AlignHCenter)),
                                   ("right", "⯈", "Align right", lambda: self.align(Qt.AlignRight)),
                                   ("just", "≣", "Justify", lambda: self.align(Qt.AlignJustify)),
                                   ("bullets", "•≡", "Bulleted list", lambda: self.toggle_list(False)),
                                   ("numbers", "1.≡", "Numbered list", lambda: self.toggle_list(True)),
                                   ("outdent", "⇤", "Move list item out", lambda: self.indent(-1)),
                                   ("indent", "⇥", "Move list item in", lambda: self.indent(1))):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.setFixedWidth(40)
            b.clicked.connect(lambda _=False, f=fn: f())
            self.fmt_btns[key] = b
            r2.addWidget(b)
        r2.addStretch(1)
        bv.addLayout(r2)

        # ---- row 3: insert
        r3 = FlowLayout()
        for text, tip, fn in (("🔗 Link", "Make the selected text a link (empty address removes it)", self.make_link),
                              ("🖼 Picture", "Insert a picture", self.add_picture),
                              ("▦ Table…", "Insert a table", self.add_table),
                              ("⎘ Page break", "Start a new page here", lambda: eb.insert_page_break(self.edit.document(), self.edit.textCursor())),
                              ("― Line", "Horizontal line", lambda: eb.insert_rule(self.edit.textCursor())),
                              ("💬 Comment", "Add a comment to the selected text, or edit the one under the cursor", self.comment_here),
                              ("💬 All comments", "List, jump to or delete the comments", self.show_comments),
                              ("♿ Accessibility", "Check the document for problems for screen-reader users", self.check_access),
                              ("⌫ Clear formatting", "Remove fonts, colours and sizes from the selection", self.clear_format)):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, f=fn: f())
            r3.addWidget(b)
        for text, tip, fn in (("📄 Page setup…", "Paper size, orientation and margins", self.page_setup),
                              ("Header & footer…", "Header, footer and page numbers", self.header_footer)):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, f=fn: f())
            r3.addWidget(b)
        self.review_btn = QPushButton("Review ▾")
        self.review_btn.setToolTip("Tracked changes, spelling, bookmarks, symbols, format painter, inspector")
        mm = QMenu(self)
        self.track_act = mm.addAction("Track changes")
        self.track_act.setCheckable(True)
        self.track_act.toggled.connect(self.set_tracking)
        for text, fn in (("Next change", lambda: self.go_change(True)), ("Previous change", lambda: self.go_change(False)),
                         ("Accept change", lambda: self.resolve_here(True)), ("Reject change", lambda: self.resolve_here(False)),
                         ("Accept all changes", lambda: self.resolve_all(True)), ("Reject all changes", lambda: self.resolve_all(False)),
                         (None, None), ("Spelling…", self.run_spelling), (None, None), ("Bookmarks…", self.bookmarks),
                         ("Symbols…", self.symbols), ("Format painter", self.format_painter), (None, None),
                         ("Document inspector…", self.inspector)):
            if text is None:
                mm.addSeparator()
            else:
                mm.addAction(text, fn)
        self.review_btn.setMenu(mm)
        r3.addWidget(self.review_btn)
        self.view_btn = QPushButton("View ▾")
        vm = QMenu(self)
        self.marks_act = vm.addAction("Show marks (¶ and spaces)")
        self.marks_act.setCheckable(True)
        self.marks_act.toggled.connect(self.show_marks)
        self.nav_act = vm.addAction("Navigation pane")
        self.nav_act.setCheckable(True)
        self.nav_act.toggled.connect(self.show_nav)
        self.split_act = vm.addAction("Split view (two views of this document)")
        self.split_act.setCheckable(True)
        self.split_act.toggled.connect(self.set_split)
        self.spell_act = vm.addAction("Check spelling as I type")
        self.spell_act.setCheckable(True)
        self.spell_act.setChecked(self.win is not None)
        self.spell_act.toggled.connect(self.set_spell)
        self.view_btn.setMenu(vm)
        r3.addWidget(self.view_btn)
        self.am_btn = QPushButton("Amharic ▾")
        self.am_btn.setToolTip("Ethiopic fonts, old-font text conversion and old keyboard layouts")
        am = QMenu(self)
        have = set(QFontDatabase.families())
        for name in lg.UNICODE_FONTS + ["Times New Roman", "Arial", "Calibri", "Cambria", "Georgia", "Garamond", "Courier New", "Verdana"]:
            if name in have:
                am.addAction("Font: " + name, lambda n=name: self.set_font(n))
        am.addSeparator()
        am.addAction("Convert old Ethiopic font text…", self.convert_old_fonts)
        kb = am.addMenu("Type with an old keyboard layout")
        self.kb_group = QActionGroup(self)
        self.kb_group.setExclusive(True)
        off = kb.addAction("Off (normal keyboard)")
        off.setCheckable(True)
        off.setChecked(True)
        self.kb_group.addAction(off)
        off.triggered.connect(lambda: self.set_layout(""))
        for sysname in lg.SYSTEMS:
            a = kb.addAction(sysname)
            a.setCheckable(True)
            self.kb_group.addAction(a)
            a.triggered.connect(lambda _=False, s=sysname: self.set_layout(s))
        self.am_btn.setMenu(am)
        r3.addWidget(self.am_btn)
        self.obj_btn = QPushButton("Equation / Shape / Chart ▾")
        om = QMenu(self)
        for text, kind in (("Equation…", "equation"), ("Shape…", "shape"), ("Chart…", "chart")):
            om.addAction(text, lambda k=kind: self.insert_object(k))
        om.addSeparator()
        om.addAction("Edit selected equation, shape or chart…", self.edit_object)
        self.obj_btn.setMenu(om)
        r3.addWidget(self.obj_btn)
        self.refs_btn = QPushButton("References ▾")
        self.refs_btn.setToolTip("Footnotes, contents, captions, cross-references and citations")
        rm = QMenu(self)
        for text, fn in (("Insert footnote", lambda: self.add_note(False)), ("Insert endnote", lambda: self.add_note(True)),
                         ("Edit note here…", self.edit_note_here), (None, None),
                         ("Table of contents…", self.insert_toc), ("Insert caption…", self.insert_caption),
                         ("Cross-reference…", self.insert_xref), ("Table of figures…", self.insert_tof), (None, None),
                         ("Sources…", self.manage_sources), ("Insert citation…", self.insert_citation),
                         ("Bibliography", self.insert_bibliography), (None, None),
                         ("Update fields", self.update_fields)):
            if text is None:
                rm.addSeparator()
            else:
                rm.addAction(text, fn)
        self.refs_btn.setMenu(rm)
        r3.addWidget(self.refs_btn)
        self.table_btn = QPushButton("Table tools ▾")
        m = QMenu(self)
        for text, fn in (("Insert row above", lambda: self.table_op("row_above")), ("Insert row below", lambda: self.table_op("row_below")),
                         ("Insert column left", lambda: self.table_op("col_left")), ("Insert column right", lambda: self.table_op("col_right")),
                         ("Delete this row", lambda: self.table_op("del_row")), ("Delete this column", lambda: self.table_op("del_col")),
                         ("Merge selected cells", lambda: self.table_op("merge")), ("Split cell", lambda: self.table_op("split")),
                         ("Repeat header row on every page (on/off)", lambda: self.table_op("header")),
                         ("Repeat header rows: use rows down to this one", lambda: self.table_op("header_to"))):
            m.addAction(text, fn)
        self.table_btn.setMenu(m)
        r3.addWidget(self.table_btn)
        r3.addStretch(1)
        bv.addLayout(r3)
        v.addWidget(bar)

        # ---- find bar
        self.findbar = card()
        fl = FlowLayout(self.findbar)
        fl.setContentsMargins(10, 6, 10, 6)
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("Find")
        self.repl_edit = QLineEdit()
        self.repl_edit.setPlaceholderText("Replace with")
        self.case_box = QCheckBox("Match case")
        self.mode_box = QComboBox()
        self.mode_box.addItems(["Plain text", "Wildcards (? * < > [!a-z] (..) \\1)", "Regular expression"])
        self.mode_box.setToolTip("Wildcards work like Word's: ? is any letter, * any text, < > word edges, \\1 the first (group) in Replace with")
        self.find_msg = QLabel("")
        fl.addWidget(self.find_edit, 2)
        fl.addWidget(self.repl_edit, 2)
        for text, fn in (("Previous", lambda: self.find_next(True)), ("Next", lambda: self.find_next(False)),
                         ("Replace", self.replace_one), ("Replace all", self.replace_all)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, f=fn: f())
            fl.addWidget(b)
        fl.addWidget(self.case_box)
        fl.addWidget(self.mode_box)
        fl.addWidget(self.find_msg)
        close = QPushButton("✕")
        close.setFixedWidth(30)
        close.clicked.connect(lambda: (self.findbar.hide(), self.edit.setFocus()))
        fl.addWidget(close)
        self.find_edit.returnPressed.connect(lambda: self.find_next(False))
        self.findbar.hide()
        v.addWidget(self.findbar)

        # ---- the page
        self.edit = PageEdit()
        self.edit.setAcceptRichText(True)
        self.edit.setTabStopDistance(40)
        self.edit.setStyleSheet("QTextEdit { background: #3a443f; color: #111111; border: 1px solid #25382e; border-radius: 6px; "
                                "selection-background-color: #9ccfa8; selection-color: #000000; }")
        body = QHBoxLayout()
        self.navpane = card()
        nl = QVBoxLayout(self.navpane)
        nl.setContentsMargins(8, 8, 8, 8)
        nl.addWidget(label("Navigation"))
        self.nav_filter = QLineEdit()
        self.nav_filter.setPlaceholderText("Search headings")
        self.nav_list = QListWidget()
        nl.addWidget(self.nav_filter)
        nl.addWidget(self.nav_list, 1)
        self.navpane.setFixedWidth(230)
        self.navpane.hide()
        body.addWidget(self.navpane)
        self.split = QSplitter(Qt.Vertical)
        self.split.setChildrenCollapsible(False)
        self.split.addWidget(self.edit)
        self.edit2 = None
        body.addWidget(self.split, 1)
        v.addLayout(body, 1)
        self.nav_filter.textChanged.connect(lambda _t: self._refresh_nav())
        self.nav_list.itemClicked.connect(self._nav_go)
        self._nav_timer = QTimer(self)
        self._nav_timer.setSingleShot(True)
        self._nav_timer.setInterval(500)
        self._nav_timer.timeout.connect(self._refresh_nav)
        self.edit.context_hook = self._context_extras
        self.edit.double_hook = self._double_clicked
        self.edit.cursorPositionChanged.connect(self._sync_toolbar)
        self.edit.cursorPositionChanged.connect(lambda: self._page_label())
        self.edit.pagesChanged.connect(self._page_label)
        self.edit.currentCharFormatChanged.connect(lambda *_: self._sync_toolbar())
        self.edit.undoAvailable.connect(self.buttons["undo"].setEnabled)
        self.edit.redoAvailable.connect(self.buttons["redo"].setEnabled)

        row = QHBoxLayout()
        self.info = ElidedLabel("New document")
        self.info.setObjectName("sub")
        self.count = QLabel("")
        self.count.setObjectName("sub")
        row.addWidget(self.info, 1)
        row.addWidget(self.count)
        v.addLayout(row)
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

        import uuid
        self._sid = uuid.uuid4().hex
        self._auto_rev = -1
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setInterval(90000)
        self._autosave_timer.timeout.connect(self._autosave)
        self._autosave_timer.start()
        if self.win is not None:
            QTimer.singleShot(1500, self._offer_recovery)
        self._count_timer = QTimer(self)
        self._count_timer.setSingleShot(True)
        self._count_timer.setInterval(300)
        self._count_timer.timeout.connect(self._update_count)
        for seq, fn in (("Ctrl+S", self.save), ("Ctrl+F", self.toggle_find)):
            a = QAction(self)
            a.setShortcut(QKeySequence(seq))
            a.setShortcutContext(Qt.WidgetWithChildrenShortcut)
            a.triggered.connect(fn)
            self.addAction(a)
        self.new_doc(force=True)

    # ------------------------------------------------------------------ versions
    @staticmethod
    def _versions_dir():
        from .paths import data_dir
        return data_dir() / "versions"

    def _persist_versions(self):
        if self.win is None:                       # no window: tests and scripts keep nothing on disk
            return False
        return not getattr(getattr(self.win, "settings", None), "incognito", False)

    def snapshot(self, label, force=True):
        """Stores the text as it is now as a version of this file (needs a saved file)."""
        if not self.path:
            return None
        import tempfile
        from . import docwrite
        with tempfile.TemporaryDirectory(prefix="vg-snap-", ignore_cleanup_errors=True) as td:
            f = Path(td) / "v.docx"
            docwrite.WRITERS["docx"](self.current_doc(), f)
            return self.versions.add(self.path, f.read_bytes(), "docx", label, force=force)

    def show_versions(self):
        if not self.path:
            self.info.setText("Save the document first: versions are kept for each saved file.")
            return
        from .versions_gui import VersionsDialog
        VersionsDialog(self).exec()

    def replace_content(self, doc):
        self._load(doc, self.path)
        self.edit.document().setModified(True)
        self.info.setText("Restored an earlier version. Save to keep it.")

    # ------------------------------------------------------------------ helpers
    def _menu_button(self, text, tip, colours, fn, none_label):
        b = QToolButton()
        b.setText(text)
        b.setToolTip(tip)
        b.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(b)
        for name, hx in colours.items():
            a = m.addAction(swatch(hx), name)
            a.triggered.connect(lambda _=False, h=hx: fn(h))
        m.addSeparator()
        m.addAction("More colours…", lambda: self._pick(fn))
        m.addAction(none_label, lambda: fn(""))
        b.setMenu(m)
        b.setStyleSheet("QToolButton { padding: 6px 10px; } QToolButton::menu-indicator { image: none; }")
        return b

    def _pick(self, fn):
        from PySide6.QtWidgets import QColorDialog
        c = QColorDialog.getColor(QColor("#000000"), self, "Choose a colour")
        if c.isValid():
            fn(c.name())

    # ------------------------------------------------------------------ character formatting
    def _merge(self, fmt):
        self.edit.mergeCurrentCharFormat(fmt)        # the selection, or what you type next

    def set_fmt(self, weight=None, italic=None, underline=None, strike=None, valign=None):
        f = QTextCharFormat()
        if weight is not None:
            f.setFontWeight(weight)
        if italic is not None:
            f.setFontItalic(italic)
        if underline is not None:
            f.setFontUnderline(underline)
        if strike is not None:
            f.setFontStrikeOut(strike)
        if valign is not None:
            f.setVerticalAlignment({"sup": QTextCharFormat.AlignSuperScript, "sub": QTextCharFormat.AlignSubScript}.get(
                valign, QTextCharFormat.AlignNormal))
            if valign:
                other = "sub" if valign == "sup" else "sup"
                self.fmt_btns[other].setChecked(False)
        self._merge(f)
        self.edit.setFocus()

    def set_caps(self, mode):
        f = QTextCharFormat()
        f.setFontCapitalization({"small": QFont.SmallCaps, "all": QFont.AllUppercase}.get(mode, QFont.MixedCase))
        self._merge(f)
        self.edit.setFocus()

    def paragraph_dialog(self):
        blocks = [b for b in self._blocks_in_selection() if b.textList() is None]
        if not blocks:
            self.info.setText("Spacing and indents apply to ordinary paragraphs, not list items.")
            return
        cur = eb.spacing_of(blocks[0].blockFormat())
        if not cur:                                          # what the paragraph looks like now, in points
            bf = blocks[0].blockFormat()
            cur = {"before": round(bf.topMargin() / eb.PX, 1), "after": round(bf.bottomMargin() / eb.PX, 1)}
        dlg = pg.ParagraphDialog(cur, self)
        if not dlg.exec():
            return
        f = dlg.result_fmt()
        c = self.edit.textCursor()
        c.beginEditBlock()
        for blk in blocks:
            bc = QTextCursor(blk)
            bf = bc.blockFormat()
            eb.apply_spacing(bf, f)
            bc.setBlockFormat(bf)
        c.endEditBlock()
        self.edit.setFocus()

    def page_setup(self):
        dlg = pg.PageSetupDialog(self.page, self)
        if dlg.exec():
            self.page = dlg.result_page(self.page)
            self.edit.set_page(self.page, self.header, self.footer)
            self._sync_second()
            self.edit.document().setModified(True)
            self._page_info()

    def _sync_second(self):
        """Keep the lower view of a split in step with the main one (page, header/footer, tools set on the main view)."""
        e2 = self.edit2
        if e2 is None:
            return
        e2.set_page(self.page, self.header, self.footer)
        for name in ("track", "painter", "geez_table", "sources", "window_images"):
            if hasattr(self.edit, name):
                setattr(e2, name, getattr(self.edit, name))
        e2._geez_prev = None

    def header_footer(self):
        dlg = pg.HeaderFooterDialog(self.header, self.footer, self.page.get("first_blank"), self)
        if dlg.exec():
            self.header, self.footer, first = dlg.result()
            self.page = {**self.page, "first_blank": first} if first else {k: v for k, v in self.page.items() if k != "first_blank"}
            self.edit.set_page(self.page, self.header, self.footer)
            self._sync_second()
            self.edit.document().setModified(True)
            self._page_info()

    # ------------------------------------------------------------------ review
    def _author(self):
        if not self.author:
            name, ok = QInputDialog.getText(self, "Track changes", "Your name (kept with each change):")
            self.author = name.strip() if ok and name.strip() else "Author"
        return self.author

    def set_tracking(self, on):
        self.edit.track = self._author() if on else ""
        if self.edit2 is not None:
            self.edit2.track = self.edit.track
        self.info.setText("Tracking changes: what you type or delete is marked." if on else "Tracking is off.")

    def go_change(self, fwd):
        if rv.goto_change(self.edit, fwd) is None:
            self.info.setText("There are no tracked changes.")

    def _change_range(self):
        c = self.edit.textCursor()
        if c.hasSelection():
            return c.selectionStart(), c.selectionEnd()
        p = c.position()
        for s, e, *_x in rv.revisions(self.edit.document()):
            if s <= p <= e:
                return s, e
        return None

    def resolve_here(self, accept):
        r = self._change_range()
        if r is None or not rv.resolve(self.edit.document(), r[0], r[1], accept):
            self.info.setText("Put the cursor in a tracked change (or select text) first.")

    def resolve_all(self, accept):
        n = rv.resolve(self.edit.document(), 0, self.edit.document().characterCount(), accept)
        self.info.setText(f"{'Accepted' if accept else 'Rejected'} {n} change(s)." if n else "There are no tracked changes.")

    def _spell_code(self):
        return rv.lang_code(self.lang) if self.spell_act.isChecked() else None

    def _personal_path(self):
        return str(self._versions_dir().parent / "dictionary.txt") if self._persist_versions() else None

    def _attach_spell(self, qdoc):
        self._spell_hl = None
        if self.spell_act.isChecked() and rv.lang_code(self.lang):
            try:
                if self._personal_path():
                    rv.load_personal(self._personal_path())
                self._spell_hl = rv.SpellHighlighter(qdoc, self._spell_code)
            except Exception:                         # the word list is missing: no underlining, the rest works
                self._spell_hl = None

    def set_spell(self, on):
        if on:
            self._attach_spell(self.edit.document())
        elif getattr(self, "_spell_hl", None) is not None:
            self._spell_hl.setDocument(None)
            self._spell_hl = None

    def run_spelling(self):
        code = rv.lang_code(self.lang)
        if not code:
            QMessageBox.information(self, "Spelling", "There is no spelling dictionary for this document's language "
                                    "(English and several European languages are included; Amharic is not).")
            return
        try:
            if self._personal_path():
                rv.load_personal(self._personal_path())
            rvg.SpellDialog(self.edit, code, self._personal_path(), self).exec()
        except ImportError:
            QMessageBox.information(self, "Spelling", "The spelling word list is not installed.")
            return
        if getattr(self, "_spell_hl", None) is not None:
            self._spell_hl.rehighlight()

    def _context_extras(self, menu, pos):
        doc = self.edit.document()
        first = menu.actions()[0] if menu.actions() else None
        code = self._spell_code()
        if code:
            blk = doc.findBlock(pos)
            for m in rv.WORD.finditer(blk.text()):
                a = blk.position() + m.start()
                if a <= pos <= a + len(m.group()) and rv.is_misspelled(m.group(), code):
                    word, start = m.group(), a
                    for s in rv.suggestions(word, code, 5) or []:
                        act = QAction(s, menu)
                        act.triggered.connect(lambda _=False, s=s, a=start, n=len(word): self._replace_word(a, n, s))
                        menu.insertAction(first, act)
                    act = QAction("Ignore all", menu)
                    act.triggered.connect(lambda _=False, w=word: (rv.ignored.add(w.lower()), self._spell_hl and self._spell_hl.rehighlight()))
                    menu.insertAction(first, act)
                    act = QAction("Add to dictionary", menu)
                    act.triggered.connect(lambda _=False, w=word: (rv.add_personal(w, self._personal_path()),
                                                                    self._spell_hl and self._spell_hl.rehighlight()))
                    menu.insertAction(first, act)
                    menu.insertSeparator(first)
                    break
        hit = self.object_at(pos)
        if hit is not None:
            act = QAction({"equation": "Edit equation…", "shape": "Edit shape…", "chart": "Edit chart…"}[hit[1]], menu)
            act.triggered.connect(lambda _=False, h=hit: self.insert_object(h[1], h[2], replace=h[0]))
            menu.insertAction(first, act)
            menu.insertSeparator(first)
        for s, e, *_x in rv.revisions(doc):
            if s <= pos <= e:
                for text, acc in (("Accept change", True), ("Reject change", False)):
                    act = QAction(text, menu)
                    act.triggered.connect(lambda _=False, a=s, b=e, acc=acc: rv.resolve(doc, a, b, acc))
                    menu.insertAction(first, act)
                menu.insertSeparator(first)
                break

    def _replace_word(self, start, n, text):
        c = self.edit.textCursor()
        c.setPosition(start)
        c.setPosition(start + n, QTextCursor.KeepAnchor)
        c.insertText(text)

    def bookmarks(self):
        d = rvg.BookmarksDialog(self.edit.document(), self.edit.textCursor().block(), self)
        d.exec()
        if d.goto_block is not None:
            self.edit.setTextCursor(QTextCursor(d.goto_block))
            self.edit.ensureCursorVisible()

    def symbols(self):
        def ins(ch):
            self.edit.textCursor().insertText(ch)
            self.edit.setFocus()
        self._sym = rvg.SymbolsDialog(ins, self)
        self._sym.show()

    def format_painter(self):
        saved = rv.capture_format(self.edit)
        self.info.setText("Format painter: now select the text to give this format to.")

        def apply():
            rv.apply_format(self.edit, saved)
            self.info.setText("Format applied.")
        self.edit.painter = apply
        self._sync_second()

    def show_marks(self, on):
        doc = self.edit.document()
        opt = doc.defaultTextOption()
        fl = opt.flags()
        flag = QTextOption.ShowTabsAndSpaces | QTextOption.ShowLineAndParagraphSeparators
        opt.setFlags(fl | flag if on else fl & ~flag)
        doc.setDefaultTextOption(opt)
        self.edit.viewport().update()

    def set_split(self, on):
        """A second view of the same document below the first (read one part while writing another)."""
        if on and self.edit2 is None:
            e2 = PageEdit()
            e2.setStyleSheet(self.edit.styleSheet())
            e2.setAcceptRichText(True)
            e2.setTabStopDistance(40)
            e2.setDocument(self.edit.document())
            e2.context_hook = self._context_extras
            e2.double_hook = self._double_clicked
            self.edit2 = e2
            self._sync_second()
            self.split.addWidget(e2)
            self.split.setSizes([1, 1])
        elif not on and self.edit2 is not None:
            e2, self.edit2 = self.edit2, None
            e2.setParent(None)
            e2.deleteLater()
        if self.split_act.isChecked() != (self.edit2 is not None):
            self.split_act.blockSignals(True)
            self.split_act.setChecked(self.edit2 is not None)
            self.split_act.blockSignals(False)

    def show_nav(self, on):
        self.navpane.setVisible(on)
        if on:
            self._refresh_nav()

    def _refresh_nav(self):
        if self.navpane.isHidden():
            return
        want = self.nav_filter.text().strip().lower()
        self.nav_list.clear()
        for b in er.heading_blocks(self.edit.document(), 9):
            t = b.text().strip()
            if want and want not in t.lower():
                continue
            it = QListWidgetItem("    " * (b.blockFormat().headingLevel() - 1) + t)
            it.setData(Qt.UserRole, b.position())
            self.nav_list.addItem(it)

    def _nav_go(self, item):
        c = QTextCursor(self.edit.document())
        c.setPosition(item.data(Qt.UserRole))
        self.edit.setTextCursor(c)
        self.edit.ensureCursorVisible()
        self.edit.setFocus()

    def inspector(self):
        d = self.current_doc()
        stats, comments = rv.inspect_model(d, self.author, self.title)
        dlg = rvg.InspectorDialog(stats, comments, self.author, self.title, self)
        dlg.exec()
        doc = self.edit.document()
        if "comments" in dlg.actions:
            rv.strip_comments(doc)
        if "changes" in dlg.actions:
            rv.resolve(doc, 0, doc.characterCount(), True)
        if "author" in dlg.actions:
            self.author, self.title = "", ""
            if self.track_act.isChecked():
                self.track_act.setChecked(False)
        if dlg.actions:
            doc.setModified(True)

    # ------------------------------------------------------------------ old Ethiopic fonts and layouts
    def convert_old_fonts(self):
        c = self.edit.textCursor()
        sel = c.hasSelection()
        have = set(QFontDatabase.families())
        fonts = [f for f in lg.UNICODE_FONTS if f in have] or ["Nyala"]
        d = rvg.LegacyConvertDialog(list(lg.SYSTEMS), fonts, sel, self)
        if not d.exec():
            return
        system, out, only_sel = d.result_values()
        doc = self.edit.document()
        a, b = (c.selectionStart(), c.selectionEnd()) if only_sel else (0, doc.characterCount() - 1)
        n = rv.convert_old_fonts(doc, a, b, system, out)
        if n:
            doc.setModified(True)
        self.info.setText(f"Converted {n} characters to Unicode Amharic ({out})." if n else
                          "No text in an old Ethiopic font was found. If you know which system the text is from, choose it in the list.")

    def set_layout(self, system):
        self.edit.geez_table = lg.keyboard_table(system) if system else ""
        self.edit._geez_prev = None
        self._sync_second()
        if self.edit2 is not None:
            self.edit2.geez_table = self.edit.geez_table
        if system:
            self.info.setText(f"Typing with the {system} layout: keys make Amharic letters as on that keyboard. Choose a Unicode Ethiopic font (Amharic ▾).")
        else:
            self.info.setText("Normal keyboard.")

    # ------------------------------------------------------------------ equations, shapes, charts
    _DIALOGS = {"equation": eog.EquationDialog, "shape": eog.ShapeDialog, "chart": eog.ChartDialog}

    def insert_object(self, kind, spec=None, replace=None):
        d = self._DIALOGS[kind](spec, self)
        if not d.exec() or not d.ok_ready:
            return
        try:
            im = eo.make_object(kind, d.spec())
        except Exception as e:
            QMessageBox.warning(self, "Cannot draw this", str(e).splitlines()[0] if str(e) else "Cannot draw this.")
            return
        doc = self.edit.document()
        cur = self.edit.textCursor() if replace is None else replace
        cur.beginEditBlock()
        if replace is not None:
            cur.removeSelectedText()
        eb.insert_image(doc, self.images, cur, im)
        cur.endEditBlock()
        self.edit.setFocus()

    def object_at(self, pos):
        """(cursor selecting the picture, kind, spec) of an equation, shape or chart at or next to a position, or None."""
        doc = self.edit.document()
        for p in (pos, pos - 1):
            if p < 0:
                continue
            c = QTextCursor(doc)
            c.setPosition(p)
            c.movePosition(QTextCursor.NextCharacter, QTextCursor.KeepAnchor)
            f = c.charFormat()
            if f.isImageFormat():
                got = eo.unpack(f.toImageFormat().property(QTextFormat.ImageAltText) or "")
                if got:
                    return c, got[0], got[1]
        return None

    def _double_clicked(self, pos):
        hit = self.object_at(pos)
        if hit is None:
            return False
        self.insert_object(hit[1], hit[2], replace=hit[0])
        return True

    def edit_object(self):
        c = self.edit.textCursor()
        hit = self.object_at(c.selectionStart() if c.hasSelection() else c.position())
        if hit is None:
            self.info.setText("Click next to (or select) an equation, shape or chart first.")
            return
        self.insert_object(hit[1], hit[2], replace=hit[0])

    # ------------------------------------------------------------------ autosave (never while Incognito is on)
    def _autosave_dir(self):
        d = self._versions_dir().parent / "autosave"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _autosave_ok(self):
        return self._persist_versions()

    def _remove_autosave(self):
        try:
            for ext in ("docx", "json"):
                p = self._autosave_dir() / f"{self._sid}.{ext}"
                if p.exists():
                    p.unlink()
        except OSError:
            pass
        self._auto_rev = -1

    def _autosave(self):
        if not self._autosave_ok():
            if self.win is not None:
                self._remove_autosave()               # Incognito leaves nothing behind
            return
        doc = self.edit.document()
        if not doc.isModified() or doc.revision() == self._auto_rev or self._busy:
            return
        import json
        from . import docwrite
        d = self.current_doc()
        base = self._autosave_dir() / self._sid
        self._auto_rev = doc.revision()

        def work():
            docwrite.WRITERS["docx"](d, str(base) + ".part")
            import os
            os.replace(str(base) + ".part", str(base) + ".docx")
            Path(str(base) + ".json").write_text(json.dumps({"path": self.path, "name": Path(self.path).name if self.path else ""}),
                                                 encoding="utf-8")

        run_bg(work, lambda _r: None, lambda _e: None)

    def _offer_recovery(self):
        if not self._autosave_ok():
            return
        import json
        files = [p for p in self._autosave_dir().glob("*.docx") if p.stem != self._sid]
        if not files:
            return
        newest = max(files, key=lambda p: p.stat().st_mtime)
        try:
            meta = json.loads(newest.with_suffix(".json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        name = meta.get("name") or "an unsaved document"
        r = QMessageBox.question(self, "Recover work", f"VidGrab closed before {name} was saved. Open the recovered copy?",
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if r == QMessageBox.Yes:
            self._open_recovered(newest, meta.get("path", ""))
        for p in files:
            if r != QMessageBox.Yes or p != newest:
                self._discard_files(p)

    def _discard_files(self, p):
        for q in (p, p.with_suffix(".json")):
            try:
                q.unlink()
            except OSError:
                pass

    def _open_recovered(self, p, orig):
        from . import docread, docread_ooxml
        docread_ooxml.KEEP_REVISIONS = True
        try:
            doc = docread.read_any(str(p))
        finally:
            docread_ooxml.KEEP_REVISIONS = False
        self._load(doc, orig if orig and Path(orig).suffix.lower().lstrip(".") in DIRECT else "")
        self.edit.document().setModified(True)
        self.info.setText("Recovered copy: save it to keep it.")
        self._discard_files(p)

    # ------------------------------------------------------------------ references
    def _refs_done(self, msg=""):
        self.edit.document().setModified(True)
        self._update_count()
        if msg:
            self.info.setText(msg)

    def add_note(self, end):
        text, ok = QInputDialog.getMultiLineText(self, "Endnote" if end else "Footnote", "Note text:")
        if ok and text.strip():
            er.insert_note(self.edit, text.strip(), end)
            self._refs_done("Endnotes are listed at the end of a saved DOCX/ODT; footnotes are shown at the foot of the page here."
                            if end else "")

    def edit_note_here(self):
        hit = er.note_at(self.edit.document(), self.edit.textCursor().position())
        if hit is None:
            QMessageBox.information(self, "Edit note", "Put the cursor next to a footnote or endnote number first.")
            return
        text, ok = QInputDialog.getMultiLineText(self, "Edit note", "Note text:", hit[2])
        if ok and er.edit_note(self.edit.document(), hit[0], text.strip()):
            self.edit.repaginate()
            self._refs_done()

    def insert_toc(self):
        d = rg.TocDialog(er._toc_levels(self.edit.document()), self)
        if d.exec():
            n = er.build_toc(self.edit, d.levels.value())
            er.update_fields(self.edit, self.sources)
            self._refs_done(f"Table of contents: {n} entries." if n else "No headings found: give the headings a Heading style first.")

    def insert_caption(self):
        d = rg.CaptionDialog(er.caption_labels(self.edit.document()), self)
        if d.exec():
            label, text, below = d.result_values()
            er.insert_caption(self.edit, label, text, below)
            self._refs_done()

    def insert_xref(self):
        targets = er.ref_targets(self.edit.document())
        if not targets:
            QMessageBox.information(self, "Cross-reference", "There are no headings or captions to refer to yet.")
            return
        d = rg.CrossRefDialog(targets, self)
        if d.exec():
            block, page = d.result_values()
            if block is not None:
                er.insert_xref(self.edit, block, page)
                self._refs_done()

    def insert_tof(self):
        d = rg.CaptionDialog(er.caption_labels(self.edit.document()), self)
        d.setWindowTitle("Table of figures")
        d.text.setEnabled(False)
        d.below.setEnabled(False)
        d.label.lineEdit().setPlaceholderText("Label of the captions to list")
        if d.exec():
            n = er.build_tof(self.edit, d.label.currentText().strip() or "Figure")
            er.update_fields(self.edit, self.sources)
            self._refs_done(f"Table of figures: {n} entries.")

    def manage_sources(self):
        d = rg.SourcesDialog(self.sources, self)
        if d.exec():
            self.sources[:] = d.result_sources()
            er.update_fields(self.edit, self.sources)
            self._refs_done()

    def insert_citation(self):
        real = er.real_sources(self.sources)
        if not real:
            self.manage_sources()
            real = er.real_sources(self.sources)
            if not real:
                return
        names = [f"{s.get('author', '')} ({s.get('year', '')}) — {s.get('title', '')}" for s in real]
        pick, ok = QInputDialog.getItem(self, "Insert citation", "Source:", names, 0, False)
        if ok:
            er.insert_citation(self.edit, real[names.index(pick)]["id"], self.sources)
            self._refs_done()

    def insert_bibliography(self):
        if not er.real_sources(self.sources):
            self.manage_sources()
        if er.real_sources(self.sources):
            er.insert_bibliography(self.edit, self.sources)
            self._refs_done()

    def update_fields(self):
        er.update_fields(self.edit, self.sources)
        self._refs_done("Fields updated: notes, captions, cross-references, contents, citations and the bibliography.")

    def _page_info(self):
        w, h = self.page.get("w", 595.3), self.page.get("h", 841.9)
        name = next((n for n, (pw, ph) in pg.PAPER.items() if {round(pw), round(ph)} == {round(w), round(h)}), f"{w / 72:.1f} × {h / 72:.1f} in")
        bits = [f"Page: {name}{' landscape' if w > h else ''}"]
        if self.header or self.footer:
            bits.append("header/footer on")
        self.info.setText(" · ".join(bits))

    def set_font(self, family):
        f = QTextCharFormat()
        f.setFontFamilies([family])
        self._merge(f)
        self.edit.setFocus()

    def set_size(self, text):
        try:
            pt = float(text)
        except ValueError:
            return
        if 4 <= pt <= 400:
            f = QTextCharFormat()
            f.setFontPointSize(pt)
            self._merge(f)
            self.edit.setFocus()

    def set_colour(self, hx):
        f = QTextCharFormat()
        if hx:
            f.setForeground(QColor(hx))
        else:
            f.setForeground(QColor("#000000"))
        self._merge(f)
        self.edit.setFocus()

    def set_highlight(self, hx):
        f = QTextCharFormat()
        f.setBackground(QColor(hx) if hx else QColor(Qt.transparent))
        if not hx:
            f.clearBackground()
        if hx:
            self._merge(f)
        else:                                          # remove the shading property entirely
            self._clear_property(QTextFormat.BackgroundBrush)
        self.edit.setFocus()

    def _clear_property(self, prop):
        cur = self.edit.textCursor()
        if not cur.hasSelection():
            return
        start, end = cur.selectionStart(), cur.selectionEnd()
        doc = self.edit.document()
        cur.beginEditBlock()
        blk = doc.findBlock(start)
        while blk.isValid() and blk.position() < end:
            it = blk.begin()
            while not it.atEnd():
                fr = it.fragment()
                a, b = max(start, fr.position()), min(end, fr.position() + fr.length())
                if a < b:
                    c2 = QTextCursor(doc)
                    c2.setPosition(a)
                    c2.setPosition(b, QTextCursor.KeepAnchor)
                    cf = fr.charFormat()
                    cf.clearProperty(prop)
                    c2.setCharFormat(cf)
                it += 1
            blk = blk.next()
        cur.endEditBlock()

    def clear_format(self):
        cur = self.edit.textCursor()
        if not cur.hasSelection():
            return
        for prop in (QTextFormat.ForegroundBrush, QTextFormat.BackgroundBrush, QTextFormat.FontPointSize, QTextFormat.FontFamilies,
                     QTextFormat.FontFamily):
            self._clear_property(prop)
        f = QTextCharFormat()
        f.setFontWeight(QFont.Normal)
        f.setFontItalic(False)
        f.setFontUnderline(False)
        f.setFontStrikeOut(False)
        f.setVerticalAlignment(QTextCharFormat.AlignNormal)
        cur.mergeCharFormat(f)
        self.edit.setFocus()

    # ------------------------------------------------------------------ paragraph formatting
    def _blocks_in_selection(self):
        cur = self.edit.textCursor()
        doc = self.edit.document()
        a, b = cur.selectionStart(), cur.selectionEnd()
        blk = doc.findBlock(a)
        out = []
        while blk.isValid() and (blk.position() <= b):
            out.append(blk)
            if blk.position() + blk.length() > b:
                break
            blk = blk.next()
        return out

    def apply_style(self, idx):
        name = STYLES[idx]
        doc = self.edit.document()
        cur = self.edit.textCursor()
        cur.beginEditBlock()
        for blk in self._blocks_in_selection():
            c = QTextCursor(blk)
            bf = c.blockFormat()
            bf.setHeadingLevel(0)
            bf.clearProperty(eb.KIND)
            bf.setLeftMargin(0)
            bf.clearBackground()
            level = int(name[-1]) if name.startswith("Heading") else 0
            if level:
                bf.setHeadingLevel(level)
                bf.setTopMargin(10)
            elif name == "Quote":
                bf.setProperty(eb.KIND, "quote")
                bf.setLeftMargin(32)
            elif name == "Code":
                bf.setProperty(eb.KIND, "code")
                bf.setBackground(QColor("#f0f0f0"))
            c.setBlockFormat(bf)
            it = blk.begin()
            frags = []
            while not it.atEnd():
                frags.append(it.fragment())
                it += 1
            for fr in frags:
                cf = fr.charFormat()
                c2 = QTextCursor(doc)
                c2.setPosition(fr.position())
                c2.setPosition(fr.position() + fr.length(), QTextCursor.KeepAnchor)
                if level:
                    cf.setFontWeight(QFont.Bold)
                    cf.setFontPointSize(eb.HEADING_PT[level])
                elif name == "Code":
                    cf.setFontFamilies([eb.CODE_FONT])
                    cf.setFontPointSize(10.5)
                else:
                    cf.setFontWeight(QFont.Normal)
                    cf.clearProperty(QTextFormat.FontPointSize)
                    if cf.fontFamilies() and cf.fontFamilies()[0] == eb.CODE_FONT:
                        cf.clearProperty(QTextFormat.FontFamilies)
                c2.setCharFormat(cf)
        cur.endEditBlock()
        self.edit.setFocus()
        self._sync_toolbar()

    def align(self, flag):
        self.edit.setAlignment(flag)
        self.edit.setFocus()

    def toggle_list(self, ordered):
        cur = self.edit.textCursor()
        lst = cur.currentList()
        want = QTextListFormat.ListDecimal if ordered else QTextListFormat.ListDisc
        cur.beginEditBlock()
        if lst is not None and (lst.format().style() == want or (not ordered and lst.format().style() in (
                QTextListFormat.ListDisc, QTextListFormat.ListCircle, QTextListFormat.ListSquare))):
            for blk in self._blocks_in_selection():
                if blk.textList():
                    blk.textList().remove(blk)
                    c = QTextCursor(blk)
                    bf = c.blockFormat()
                    bf.setIndent(0)
                    c.setBlockFormat(bf)
        else:
            fmt = QTextListFormat()
            fmt.setStyle(want)
            fmt.setIndent(lst.format().indent() if lst is not None else 1)
            cur.createList(fmt)
        cur.endEditBlock()
        self.edit.setFocus()

    def indent(self, step):
        cur = self.edit.textCursor()
        lst = cur.currentList()
        if lst is None:
            self.info.setText("Indenting works on list items. Start a list first.")
            return
        f = lst.format()
        level = max(1, min(6, f.indent() + step))
        if level == f.indent():
            return
        nf = QTextListFormat()
        ordered = f.style() in (QTextListFormat.ListDecimal, QTextListFormat.ListLowerAlpha, QTextListFormat.ListUpperAlpha)
        nf.setStyle(QTextListFormat.ListDecimal if ordered else
                    (QTextListFormat.ListDisc, QTextListFormat.ListCircle, QTextListFormat.ListSquare)[(level - 1) % 3])
        nf.setIndent(level)
        cur.createList(nf)

    # ------------------------------------------------------------------ inserting
    # ------------------------------------------------------------------ comments
    def _comment_at(self, pos):
        for a, e, note in eb.comment_ranges(self.edit.document()):
            if a <= pos < e or (pos == e and pos > a):
                return a, e, note
        return None

    def _set_comment(self, a, e, note):
        doc = self.edit.document()
        cur = QTextCursor(doc)
        cur.beginEditBlock()
        blk = doc.findBlock(a)
        while blk.isValid() and blk.position() < e:
            it = blk.begin()
            while not it.atEnd():
                fr = it.fragment()
                x, y = max(a, fr.position()), min(e, fr.position() + fr.length())
                if x < y:
                    c2 = QTextCursor(doc)
                    c2.setPosition(x)
                    c2.setPosition(y, QTextCursor.KeepAnchor)
                    cf = fr.charFormat()
                    if note:
                        eb.mark_comment(cf, note)
                    else:
                        for prop in (eb.COMMENT, QTextFormat.TextToolTip, QTextFormat.TextUnderlineStyle,
                                     QTextFormat.TextUnderlineColor):
                            cf.clearProperty(prop)
                    c2.setCharFormat(cf)
                it += 1
            blk = blk.next()
        cur.endEditBlock()
        doc.setModified(True)

    def comment_here(self):
        cur = self.edit.textCursor()
        if cur.hasSelection():
            a, e = cur.selectionStart(), cur.selectionEnd()
            hit = self._comment_at(a)
            old = hit[2] if hit and hit[0] <= a and hit[1] >= e else ""
        else:
            hit = self._comment_at(cur.position())
            if not hit:
                self.info.setText("Select some text first, then press Comment.")
                return
            a, e, old = hit
        text, ok = QInputDialog.getMultiLineText(self, "Comment", "Comment (leave empty to delete it):", old)
        if not ok:
            return
        self._set_comment(a, e, text.strip())
        self.info.setText("Comment saved." if text.strip() else "Comment deleted.")

    def show_comments(self):
        from .editor_comments_gui import CommentsDialog
        CommentsDialog(self).exec()

    def check_access(self):
        from .a11y_gui import AccessDialog
        AccessDialog(self.current_doc(), self).exec()

    def make_link(self):
        cur = self.edit.textCursor()
        old = ""
        cf = cur.charFormat()
        if cf.isAnchor():
            old = cf.anchorHref()
        url, ok = QInputDialog.getText(self, "Link", "Web address (leave empty to remove the link):", text=old or "https://")
        if not ok:
            return
        url = url.strip()
        if url in ("https://", "http://"):
            url = ""
        if cur.hasSelection():
            f = QTextCharFormat()
            if url:
                f.setAnchor(True)
                f.setAnchorHref(url)
                f.setForeground(QColor(eb.LINK_COLOR))
                f.setFontUnderline(True)
                cur.mergeCharFormat(f)
            else:
                self._clear_property(QTextFormat.AnchorHref)
                self._clear_property(QTextFormat.IsAnchor)
                self._clear_property(QTextFormat.ForegroundBrush)
                f.setFontUnderline(False)
                cur.mergeCharFormat(f)
        elif url:
            f = QTextCharFormat()
            f.setAnchor(True)
            f.setAnchorHref(url)
            f.setForeground(QColor(eb.LINK_COLOR))
            f.setFontUnderline(True)
            cur.insertText(url, f)
            cur.insertText(" ", QTextCharFormat())
        self.edit.setFocus()

    def add_picture(self):
        f, _ = QFileDialog.getOpenFileName(self, "Insert a picture", "", "Pictures (*.png *.jpg *.jpeg *.gif *.bmp *.webp *.tif *.tiff)")
        if not f:
            return
        try:
            im = make_image(Path(f).read_bytes())
        except Exception:  # noqa: BLE001
            im = None
        if not im:
            self.info.setText("⚠ That picture can't be opened.")
            return
        doc = self.edit.document()
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QImage
        n = len(self.images) + 1
        before = set(self.images)
        eb.insert_image(doc, self.images, self.edit.textCursor(), im)
        for name in set(self.images) - before:
            doc.addResource(QTextDocument.ImageResource, QUrl(name), QImage.fromData(im.data))
        self.edit.setFocus()

    def add_table(self):
        d = TableDialog(self)
        if not d.exec():
            return
        cur = self.edit.textCursor()
        cur.beginEditBlock()
        t = cur.insertTable(d.rows.value(), d.cols.value(), eb.table_format())
        if d.header.isChecked():
            for c in range(t.columns()):
                cf = eb.QTextTableCellFormat()
                cf.setBackground(QColor(eb.HEADER_BG))
                t.cellAt(0, c).setFormat(cf)
                tc = t.cellAt(0, c).firstCursorPosition()
                tc.insertText("", QTextCharFormat())
        cur.endEditBlock()
        self.edit.setFocus()

    def table_op(self, op):
        cur = self.edit.textCursor()
        t = cur.currentTable()
        if t is None:
            self.info.setText("Click inside a table first.")
            return
        cell = t.cellAt(cur)
        r, c = cell.row(), cell.column()
        if op == "row_above":
            t.insertRows(r, 1)
        elif op == "row_below":
            t.insertRows(r + cell.rowSpan(), 1)
        elif op == "col_left":
            t.insertColumns(c, 1)
        elif op == "col_right":
            t.insertColumns(c + cell.columnSpan(), 1)
        elif op == "del_row":
            if t.rows() > 1:
                t.removeRows(r, 1)
            else:
                self._delete_table(t)
        elif op == "del_col":
            if t.columns() > 1:
                t.removeColumns(c, 1)
            else:
                self._delete_table(t)
        elif op == "merge":
            if cur.hasSelection():
                t.mergeCells(cur)
        elif op == "split":
            if cell.columnSpan() > 1 or cell.rowSpan() > 1:
                t.splitCell(r, c, 1, 1)
        elif op == "header":                       # the first row repeats at the top of each page, or stops repeating
            self._set_head_rows(t, 0 if t.format().headerRowCount() else min(1, max(0, t.rows() - 1)))
        elif op == "header_to":                    # the rows from the top down to the row holding the cursor repeat
            self._set_head_rows(t, min(r + cell.rowSpan(), max(0, t.rows() - 1)))

    def _set_head_rows(self, t, n):
        f = t.format()
        f.setHeaderRowCount(n)
        t.setFormat(f)
        self.edit.repaginate()

    def _delete_table(self, t):
        c = QTextCursor(self.edit.document())
        c.setPosition(t.firstPosition() - 1)
        c.setPosition(t.lastPosition() + 1, QTextCursor.KeepAnchor)
        c.removeSelectedText()

    # ------------------------------------------------------------------ toolbar state
    def _sync_toolbar(self):
        cf = self.edit.currentCharFormat()
        self.fmt_btns["b"].setChecked(cf.fontWeight() >= QFont.Bold)
        self.fmt_btns["i"].setChecked(cf.fontItalic())
        self.fmt_btns["u"].setChecked(cf.fontUnderline())
        self.fmt_btns["s"].setChecked(cf.fontStrikeOut())
        va = cf.verticalAlignment()
        self.fmt_btns["sup"].setChecked(va == QTextCharFormat.AlignSuperScript)
        self.fmt_btns["sub"].setChecked(va == QTextCharFormat.AlignSubScript)
        for w, fn in ((self.font_box, lambda: self.font_box.setCurrentFont(QFont(cf.fontFamilies()[0] if cf.fontFamilies() else
                                                                                self.edit.document().defaultFont().family()))),):
            w.blockSignals(True)
            fn()
            w.blockSignals(False)
        pt = cf.fontPointSize() or self.edit.document().defaultFont().pointSizeF()
        self.size_box.blockSignals(True)
        self.size_box.setCurrentText(f"{pt:g}")
        self.size_box.blockSignals(False)
        bf = self.edit.textCursor().blockFormat()
        kind = bf.property(eb.KIND) if bf.hasProperty(eb.KIND) else ""
        h = bf.headingLevel()
        idx = 0
        if 1 <= h <= 4:
            idx = h
        elif kind == "quote":
            idx = 5
        elif kind == "code":
            idx = 6
        self.style_box.blockSignals(True)
        self.style_box.setCurrentIndex(idx)
        self.style_box.blockSignals(False)

    def _update_count(self):
        text = self.edit.toPlainText()
        words = len(text.split())
        self._count_tail = f"{words:,} word{'s' if words != 1 else ''} · {len(text):,} characters"
        self._page_label()

    def _page_label(self):
        self.count.setText(f"Page {self.edit.current_page()} of {self.edit.page_count()} · {getattr(self, '_count_tail', '')}")

    # ------------------------------------------------------------------ find / replace
    def toggle_find(self):
        if self.findbar.isVisible():
            self.findbar.hide()
        else:
            self.findbar.show()
            sel = self.edit.textCursor().selectedText()
            if sel and "\u2029" not in sel:
                self.find_edit.setText(sel)
            self.find_edit.setFocus()
            self.find_edit.selectAll()

    def _mode(self):
        return ("plain", "wildcard", "regex")[self.mode_box.currentIndex()]

    def _search(self):
        """(text to find, compiled search or None for a plain search); False when the pattern is invalid."""
        t = self.find_edit.text()
        if self._mode() == "plain":
            return t, None
        s = rv.compile_search(t, self._mode(), self.case_box.isChecked())
        if s is None:
            self.find_msg.setText("Invalid pattern")
            return False
        return t, s

    def _flags(self, back=False):
        fl = QTextDocument.FindFlag(0)
        if self.case_box.isChecked():
            fl |= QTextDocument.FindCaseSensitively
        if back:
            fl |= QTextDocument.FindBackward
        return fl

    def find_next(self, back=False):
        t = self.find_edit.text()
        if not t:
            return False
        s = self._search()
        if s is False:
            return False
        target = s[1][0] if s[1] else t
        if self.edit.find(target, self._flags(back)):
            self.find_msg.setText("")
            return True
        cur = self.edit.textCursor()
        cur.movePosition(QTextCursor.End if back else QTextCursor.Start)
        self.edit.setTextCursor(cur)
        ok = self.edit.find(target, self._flags(back))
        self.find_msg.setText("" if ok else "Not found")
        return ok

    def replace_one(self):
        t = self.find_edit.text()
        cur = self.edit.textCursor()
        sel = cur.selectedText()
        s = self._search()
        if s is False:
            return
        if s[1]:
            if sel and s[1][1].fullmatch(sel):
                cur.insertText(rv.expand(s[1][1], sel, self.repl_edit.text(), self._mode()))
        elif t and (sel == t or (not self.case_box.isChecked() and sel.lower() == t.lower())):
            cur.insertText(self.repl_edit.text())
        self.find_next(False)

    def replace_all(self):
        t = self.find_edit.text()
        if not t:
            return
        s = self._search()
        if s is False:
            return
        doc = self.edit.document()
        cur = QTextCursor(doc)
        cur.beginEditBlock()
        n = 0
        pos = QTextCursor(doc)
        while True:
            found = doc.find(s[1][0], pos, self._flags()) if s[1] else doc.find(t, pos, self._flags())
            if found.isNull() or (s[1] and not found.hasSelection()):
                break
            found.insertText(rv.expand(s[1][1], found.selectedText(), self.repl_edit.text(), self._mode()) if s[1] else self.repl_edit.text())
            pos = found
            n += 1
            if n > 200000:
                break
        cur.endEditBlock()
        self.find_msg.setText(f"Replaced {n}" if n else "Not found")

    # ------------------------------------------------------------------ files
    def has_unsaved(self):
        return self.edit.document().isModified()

    def _ask_discard(self):
        if not self.has_unsaved():
            return True
        name = Path(self.path).name if self.path else "this document"
        r = QMessageBox.question(self, "Unsaved changes", f"Save the changes to {name} first?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if r == QMessageBox.Cancel:
            return False
        if r == QMessageBox.Save:
            self.save()
            return not self.has_unsaved()
        self._remove_autosave()
        return True

    def new_doc(self, force=False):
        if not force and not self._ask_discard():
            return
        self._load(Doc(), "")
        self.info.setText("New document")

    def open_dialog(self):
        f, _ = QFileDialog.getOpenFileName(self, "Open a document", "", BOOK_FILTER)
        if f:
            self.add_files([f])

    def add_files(self, paths):
        if not paths or not self._ask_discard():
            return
        path = paths[0]
        self.info.setText("Opening…")
        self.result.hide()

        def read():
            from . import docread, docread_ooxml
            docread_ooxml.KEEP_REVISIONS = True          # the Editor shows tracked changes; other tools see the final text
            try:
                return docread.read_any(path)
            finally:
                docread_ooxml.KEEP_REVISIONS = False

        run_bg(read, lambda d: self._loaded(path, d), lambda e: self.info.setText("⚠ " + e))

    def _loaded(self, path, doc):
        self._load(doc, path)
        note = f" · {doc.notes[0]}" if doc.notes else ""
        ext = Path(path).suffix.lower().lstrip(".")
        extra = "" if ext in DIRECT else " · Save as a new file in DOCX, ODT, PDF or another format"
        self.info.setText(f"{Path(path).name}{note}{extra}")

    def _load(self, doc, path):
        qdoc, self.images = eb.doc_to_qt(doc)
        self.edit.geo = PageGeometry(doc.page)               # the sheets are sized before the text is laid out
        self.edit.header, self.edit.footer = list(doc.header or []), list(doc.footer or [])
        self.edit.setDocument(qdoc)
        qdoc.modificationChanged.connect(lambda _=False: self._title_changed())
        qdoc.contentsChanged.connect(self._count_timer.start)
        self.path = path
        self._choice = None
        self.title, self.author, self.lang = doc.title, doc.author, doc.lang
        self.page, self.header, self.footer = dict(doc.page or {}), list(doc.header or []), list(doc.footer or [])
        self.sources = [dict(s) for s in (doc.sources or [])]
        self.edit.sources = self.sources
        self.edit.window_images = self.images
        self.edit.track = self.author or "Author" if self.track_act.isChecked() else ""
        self._attach_spell(qdoc)
        self._remove_autosave()
        qdoc.contentsChanged.connect(self._nav_timer.start)
        self._refresh_nav()
        if self.marks_act.isChecked():
            self.show_marks(True)
        if self.edit2 is not None:                    # the lower view follows the newly opened document
            self.set_split(False)
            self.set_split(True)
        self._update_count()
        self._sync_toolbar()
        self.edit.moveCursor(QTextCursor.Start)
        self.buttons["undo"].setEnabled(False)
        self.buttons["redo"].setEnabled(False)

    def _title_changed(self):
        pass

    def current_doc(self):
        d = eb.qt_to_doc(self.edit.document(), self.images, self.title or (Path(self.path).stem if self.path else ""),
                         self.author, self.lang)
        d.page, d.header, d.footer = dict(self.page), list(self.header), list(self.footer)
        d.sources = [dict(s) for s in self.sources]
        return d

    def save(self):
        ext = Path(self.path).suffix.lower().lstrip(".") if self.path else ""
        if not self.path or ext not in DIRECT:
            return self.save_as()
        if self._choice is None:
            box = QMessageBox(self)
            box.setWindowTitle("Save")
            box.setText(f"Saving rewrites {Path(self.path).name} with the formatting VidGrab supports (text, headings, lists, tables, "
                        "pictures, links, fonts, colours). Things it does not know, such as comments or headers and footers, are not kept.")
            new = box.addButton("Save as a new file…", QMessageBox.AcceptRole)
            over = box.addButton("Replace the original", QMessageBox.DestructiveRole)
            box.addButton(QMessageBox.Cancel)
            box.setDefaultButton(new)
            box.exec()
            if box.clickedButton() is new:
                return self.save_as()
            if box.clickedButton() is not over:
                return
            self._choice = "overwrite"
        self.save_to(self.path)

    def save_as(self):
        start = self.path or str(Path.home() / "Untitled.docx")
        if self.path:
            p = Path(self.path)
            ext = p.suffix.lower().lstrip(".")
            start = str(p.with_name(p.stem + (" (edited)" if ext in DIRECT else "")).with_suffix("." + (ext if ext in DIRECT else "docx")))
        sel = next((k for k, v in SAVE_TYPES.items() if start.lower().endswith("." + v)), "Word document (*.docx)")
        dest, chosen = QFileDialog.getSaveFileName(self, "Save as", start, ";;".join(SAVE_TYPES), sel)
        if not dest:
            return
        ext = SAVE_TYPES.get(chosen, "docx")
        if Path(dest).suffix.lower().lstrip(".") not in SAVE_TYPES.values():
            dest += "." + ext
        self.save_to(dest)

    def save_to(self, dest):
        ext = Path(dest).suffix.lower().lstrip(".")
        from . import docwrite
        if ext not in docwrite.WRITERS:
            self.info.setText(f"⚠ Can't save as .{ext}")
            return
        doc = self.current_doc()
        if ext != "docx" and rv.model_has_revisions(doc):
            rv.resolve_model(doc)                     # only DOCX can hold tracked changes: this copy has them accepted
            self.info.setText("Saving… (tracked changes are accepted in this copy; use DOCX to keep them)")
        if not doc.title:
            doc.title = Path(dest).stem
        try:
            if Path(dest).is_file():                  # keep what is about to be replaced
                self.versions.add(dest, Path(dest).read_bytes(), ext, "Before saving")
        except OSError:
            pass
        self._busy = True
        self.info.setText("Saving…")

        def work():
            tmp = Path(dest).with_name(Path(dest).name + ".part")
            kw = {"page": "A4"} if ext == "pdf" else {}
            docwrite.WRITERS[ext](doc, tmp, **kw) if kw else docwrite.WRITERS[ext](doc, tmp)
            import os
            os.replace(tmp, dest)
            return dest

        run_bg(work, lambda p: self._saved(p, ext), self._save_failed)

    def _saved(self, path, ext):
        self._busy = False
        self.path = path
        self.edit.document().setModified(False)
        try:
            self.versions.add(path, Path(path).read_bytes(), ext, "Saved")
        except OSError:
            pass
        self._last = path
        self._remove_autosave()
        self.result_text.setText(f"✓ Saved {Path(path).name}" + (" — " + LOSSY[ext] if ext in LOSSY else ""))
        self.result.show()
        self.info.setText(Path(path).name)

    def _save_failed(self, msg):
        self._busy = False
        self.info.setText("⚠ " + msg)
