"""The Home tab of the new Editor: Clipboard, Font, Paragraph, Styles, Editing, Voice, Sensitivity, Editor.

Every button only *announces* what was asked through `page.command(name, value)`; the text engine listens (and calls the
`set_*` methods to show the state at the cursor). That keeps the ribbon and the page independent of each other.
"""
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPen
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QSizePolicy,
                               QToolButton, QVBoxLayout, QWidget, QWidgetAction)

from .word_frame import C
from .word_icons import icon

FONT_SIZES = ["8", "9", "10", "10.5", "11", "12", "14", "16", "18", "20", "22", "24", "26", "28", "36", "48", "72"]
DEFAULT_FONT, DEFAULT_SIZE = "Times New Roman", "12"

PALETTE = ["#000000", "#7f7f7f", "#c00000", "#ff0000", "#ffc000", "#ffff00", "#92d050", "#00b050", "#00b0f0", "#0070c0",
           "#002060", "#7030a0", "#ffffff", "#d9d9d9", "#f4b183", "#ffd966", "#c5e0b3", "#bdd7ee", "#b4a7d6", "#ead1dc"]
HIGHLIGHTS = ["#ffff00", "#00ff00", "#00ffff", "#ff00ff", "#0000ff", "#ff0000", "#000080", "#008080", "#008000", "#800080",
              "#800000", "#808000", "#808080", "#c0c0c0", "#000000"]

# (id, name, font size px in the swatch, bold, italic, colour, name shown under it)
STYLES = [("normal", "Normal", 13, False, False, "#e8f5ee"), ("nospace", "No Spacing", 13, False, False, "#e8f5ee"),
          ("h1", "Heading 1", 16, False, False, "#7fd3a8"), ("h2", "Heading 2", 14, False, False, "#7fd3a8"),
          ("title", "Title", 17, False, False, "#e8f5ee"), ("subtitle", "Subtitle", 13, False, True, "#9dc4b0"),
          ("h3", "Heading 3", 13, True, False, "#7fd3a8"), ("quote", "Quote", 13, False, True, "#cfe6d9"),
          ("intense", "Intense Quote", 13, True, True, "#22d37e"), ("emphasis", "Emphasis", 13, False, True, "#e8f5ee"),
          ("strong", "Strong", 13, True, False, "#e8f5ee"), ("list", "List Paragraph", 13, False, False, "#e8f5ee")]

BTN_CSS = f"""
QToolButton#wf_btn {{ background: transparent; border: 1px solid transparent; border-radius: 3px; color: {C['text']}; padding: 0 2px; }}
QToolButton#wf_btn:hover {{ background: {C['group']}; border-color: {C['line']}; }}
QToolButton#wf_btn:checked {{ background: {C['line']}; border-color: {C['hot']}; }}
QToolButton#wf_btn:pressed {{ background: {C['line']}; }}
QToolButton#wf_btn:disabled {{ color: #5f8573; }}
QToolButton#wf_btn::menu-indicator {{ image: none; }}
QToolButton#wf_btn::menu-button {{ border: none; width: 11px; }}
QToolButton#wf_swatch {{ background: {C['tabs']}; border: 1px solid transparent; border-radius: 2px; color: {C['text']}; text-align: center; }}
QToolButton#wf_swatch:hover {{ border-color: {C['hot']}; }}
QToolButton#wf_swatch:checked {{ border: 2px solid {C['hot']}; }}
QComboBox#wf_combo {{ background: {C['tabs']}; border: 1px solid {C['line']}; border-radius: 2px; color: {C['text']}; padding: 1px 4px; font-size: 12px; }}
QComboBox#wf_combo:hover, QComboBox#wf_combo:focus {{ border-color: {C['hot']}; }}
QComboBox#wf_combo::drop-down {{ border: none; width: 14px; }}
QComboBox#wf_combo QAbstractItemView {{ background: {C['tabs']}; color: {C['text']}; selection-background-color: {C['line']}; border: 1px solid {C['line']}; }}
QMenu {{ background: {C['tabs']}; color: {C['text']}; border: 1px solid {C['line']}; padding: 3px; }}
QMenu::item {{ padding: 5px 22px 5px 12px; }}
QMenu::item:selected {{ background: {C['line']}; }}
QMenu::separator {{ height: 1px; background: {C['line']}; margin: 3px 6px; }}
"""


def _tip(name, key=None):
    return f"{name} ({key})" if key else name


class Builder:
    """Shared ribbon-building helpers (buttons, menus, palettes, stacked rows) for every tab."""

    def __init__(self, page):
        self.page = page
        self.w = {}

    def cmd(self, name, value=None):
        self.page.command.emit(name, value)

    def btn(self, key, tip, icon_name=None, text="", checkable=False, menu=None, size=(26, 24), big=False, split=False,
            color=None, font=None, label=None):
        b = QToolButton()
        b.setObjectName("wf_btn")
        b.setToolTip(tip)
        b.setCursor(Qt.PointingHandCursor)
        b.setCheckable(checkable)
        b.setAutoRaise(True)
        if icon_name:
            b.setIcon(icon(icon_name, 32 if big else 20, color))
            b.setIconSize(QSize(32, 32) if big else QSize(18, 18))
        if text:
            b.setText(text)
        if font:
            b.setFont(font)
        if big:
            b.setText(label or text)
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        b.setFixedSize(*size)
        if menu is not None:
            b.setMenu(menu)
            b.setPopupMode(QToolButton.MenuButtonPopup if split else QToolButton.InstantPopup)
        self.w[key] = b
        return b

    def menu(self, items, parent=None):
        """Items: None = separator, (label, command, value[, enabled]) = action, (label, [items]) = submenu."""
        m = QMenu(parent or self.page)
        for it in items:
            if it is None:
                m.addSeparator()
            elif isinstance(it[1], list):
                m.addMenu(self.menu(it[1], m)).setText(it[0])
            else:
                label, name, value = it[:3]
                act = m.addAction(label, lambda n=name, v=value: self.cmd(n, v))
                if len(it) > 3:
                    act.setEnabled(bool(it[3]))
        return m

    def palette_menu(self, name, colors, auto_label=None, more=True):
        """A drop-down grid of colours; picking one announces (name, '#rrggbb')."""
        m = QMenu(self.page)
        if auto_label:
            m.addAction(auto_label, lambda: self.cmd(name, None))
        host = QWidget()
        g = QGridLayout(host)
        g.setContentsMargins(6, 6, 6, 6)
        g.setSpacing(3)
        for i, col in enumerate(colors):
            sw = QToolButton()
            sw.setFixedSize(18, 18)
            sw.setStyleSheet(f"QToolButton{{background:{col};border:1px solid {C['line']};}} QToolButton:hover{{border:2px solid {C['hot']};}}")
            sw.setToolTip(col)
            sw.clicked.connect(lambda _=False, c=col, mm=m: (mm.close(), self.cmd(name, c)))
            g.addWidget(sw, i // 10, i % 10)
        wa = QWidgetAction(m)
        wa.setDefaultWidget(host)
        m.addAction(wa)
        if more:
            m.addAction("More Colors…", lambda: self.cmd(name + "_more", None))
        return m

    @staticmethod
    def stack(group, *rows, align=Qt.AlignTop):
        """Put rows (lists of widgets) one under the other in a group."""
        col = QVBoxLayout()
        col.setSpacing(2)
        col.setContentsMargins(0, 2, 0, 0)
        for row in rows:
            h = QHBoxLayout()
            h.setSpacing(1)
            h.setContentsMargins(0, 0, 0, 0)
            for w in row:
                if w is None:
                    sep = QFrame()
                    sep.setFixedWidth(1)
                    sep.setStyleSheet(f"background:{C['line']};")
                    h.addSpacing(2)
                    h.addWidget(sep)
                    h.addSpacing(2)
                else:
                    h.addWidget(w)
            h.addStretch(1)
            col.addLayout(h)
        col.addStretch(1)
        group.body.addLayout(col)

    def gallery(self, items, cols, command, extra=()):
        """A drop-down with a grid of previews (items = (label, QPixmap, value)) followed by plain menu actions."""
        m = QMenu(self.page)
        host = QWidget()
        g = QGridLayout(host)
        g.setContentsMargins(6, 6, 6, 6)
        g.setSpacing(4)
        for i, (label, pm, value) in enumerate(items):
            b = QToolButton()
            b.setObjectName("wf_swatch")
            b.setIcon(QIcon(pm))
            b.setIconSize(pm.size())
            b.setText(label)
            b.setToolTip(label)
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setFixedWidth(max(pm.width() + 14, 92))
            b.clicked.connect(lambda _=False, v=value, mm=m: (mm.close(), self.cmd(command, v)))
            g.addWidget(b, i // cols, i % cols)
        wa = QWidgetAction(m)
        wa.setDefaultWidget(host)
        m.addAction(wa)
        m.addSeparator()
        for e in extra:
            if e is None:
                m.addSeparator()
            else:
                act = m.addAction(e[0], lambda n=e[1], v=e[2]: self.cmd(n, v))
                if len(e) > 3:
                    act.setEnabled(e[3])
        return m


class Home(Builder):
    """Builds the Home tab into `page.ribbon` and keeps references to its controls (for tests and for the text engine)."""

    def __init__(self, page):
        super().__init__(page)
        self.fcolor, self.hcolor, self.scolor = "#ff0000", "#ffff00", "#ffff00"
        page.setStyleSheet(page.styleSheet() + BTN_CSS)
        r = page.ribbon
        self._clipboard(r.group("Home", "Clipboard"))
        self._font(r.group("Home", "Font"))
        self._paragraph(r.group("Home", "Paragraph"))
        self._styles(r.group("Home", "Styles"))
        self._editing(r.group("Home", "Editing"))
        self._voice(r.group("Home", "Voice"))
        self._sens(r.group("Home", "Sensitivity"))
        self._editor(r.group("Home", "Editor"))
        for name in ("Clipboard", "Font", "Paragraph", "Styles"):
            g = r.group("Home", name)
            g.enable_launcher(True)
            g.launched.connect(lambda n: page.command.emit("dialog", n))

    # ---- Clipboard
    def _clipboard(self, g):
        paste_menu = self.menu([("Paste", "paste", "keep"), ("Keep Source Formatting", "paste", "source"),
                                ("Merge Formatting", "paste", "merge"), ("Keep Text Only", "paste", "text"), None,
                                ("Paste Special…", "paste_special", None)])
        big = self.btn("paste", _tip("Paste", "Ctrl+V"), "paste", big=True, label="Paste", split=True, menu=paste_menu, size=(48, 66))
        big.clicked.connect(lambda: self.cmd("paste", "keep"))
        g.body.addWidget(big)
        cut = self.btn("cut", _tip("Cut", "Ctrl+X"), "cut", text=" Cut", size=(124, 22))
        cut.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        cut.clicked.connect(lambda: self.cmd("cut"))
        copy = self.btn("copy", _tip("Copy", "Ctrl+C"), "copy", text=" Copy", size=(124, 22))
        copy.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        copy.clicked.connect(lambda: self.cmd("copy"))
        fp = self.btn("painter", _tip("Format Painter", "Ctrl+Shift+C / V — double-click to paint several times"), "painter",
                      text=" Format Painter", size=(124, 22), checkable=True)
        fp.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        fp.clicked.connect(lambda on: self.cmd("format_painter", on))
        self.stack(g, [cut], [copy], [fp])

    # ---- Font
    def _font(self, g):
        fam = QComboBox()
        fam.setObjectName("wf_combo")
        fam.setEditable(True)
        fam.setFixedSize(132, 24)
        fam.setToolTip("Font")
        fam.addItems(sorted(QFontDatabase.families(), key=str.lower))
        fam.setCurrentText(DEFAULT_FONT)
        fam.activated.connect(lambda _i: self.cmd("font", fam.currentText()))
        fam.lineEdit().returnPressed.connect(lambda: self.cmd("font", fam.currentText()))
        self.w["font"] = fam
        size = QComboBox()
        size.setObjectName("wf_combo")
        size.setEditable(True)
        size.setFixedSize(52, 24)
        size.setToolTip("Font Size")
        size.addItems(FONT_SIZES)
        size.setCurrentText(DEFAULT_SIZE)
        size.activated.connect(lambda _i: self.cmd("size", float(size.currentText())))
        size.lineEdit().returnPressed.connect(lambda: self._size_typed(size))
        self.w["size"] = size
        grow = self.btn("grow", _tip("Increase Font Size", "Ctrl+Shift+>"), text="A", size=(24, 24))
        grow.setText("A\u02c4")
        grow.clicked.connect(lambda: self.cmd("grow"))
        shrink = self.btn("shrink", _tip("Decrease Font Size", "Ctrl+Shift+<"), text="A\u02c5", size=(24, 24))
        shrink.clicked.connect(lambda: self.cmd("shrink"))
        for b in (grow, shrink):
            b.setFont(self._f(13, True))
        case = self.btn("case", "Change Case", text="Aa", size=(34, 24), menu=self.menu([
            ("Sentence case.", "case", "sentence"), ("lowercase", "case", "lower"), ("UPPERCASE", "case", "upper"),
            ("Capitalize Each Word", "case", "title"), ("tOGGLE cASE", "case", "toggle")]))
        case.setFont(self._f(13, False))
        clear = self.btn("clear", "Clear All Formatting", "eraser", size=(26, 24))
        clear.clicked.connect(lambda: self.cmd("clear_format"))

        bold = self.btn("bold", _tip("Bold", "Ctrl+B"), text="B", checkable=True, size=(24, 24), font=self._f(13, True))
        ital = self.btn("italic", _tip("Italic", "Ctrl+I"), text="I", checkable=True, size=(24, 24), font=self._f(13, False, True))
        und_menu = self.menu([("Single underline", "underline", "single"), ("Double underline", "underline", "double"),
                              ("Dotted underline", "underline", "dotted"), ("Dashed underline", "underline", "dashed"),
                              ("Wavy underline", "underline", "wave"), None, ("Words only", "underline", "words")])
        und = self.btn("underline", _tip("Underline", "Ctrl+U"), text="U", checkable=True, size=(36, 24), split=True, menu=und_menu,
                       font=self._f(13, False, False, True))
        strike = self.btn("strike", "Strikethrough", text="ab", checkable=True, size=(24, 24))
        f = self._f(12)
        f.setStrikeOut(True)
        strike.setFont(f)
        sub = self.btn("subscript", _tip("Subscript", "Ctrl+="), text="x\u2082", checkable=True, size=(24, 24), font=self._f(13))
        sup = self.btn("superscript", _tip("Superscript", "Ctrl+Shift+="), text="x\u00b2", checkable=True, size=(24, 24), font=self._f(13))
        eff = self.btn("effects", "Text Effects and Typography", "effects", size=(36, 24),
                       menu=self.menu([("Outline", "effect", "outline"), ("Shadow", "effect", "shadow"), ("Small caps", "effect", "smallcaps"),
                                       ("All caps", "effect", "allcaps"), ("Hidden", "effect", "hidden")]), split=True)
        hl = self.btn("highlight", "Text Highlight Color", "highlight", size=(36, 24), split=True,
                      menu=self.palette_menu("highlight", HIGHLIGHTS, "No Color"), color=self.hcolor)
        hl.clicked.connect(lambda: self.cmd("highlight", self.hcolor))
        fc = self.btn("fontcolor", "Font Color", "fontcolor", size=(36, 24), split=True,
                      menu=self.palette_menu("fontcolor", PALETTE, "Automatic"), color=self.fcolor)
        fc.clicked.connect(lambda: self.cmd("fontcolor", self.fcolor))
        for key, on_color in (("highlight", "hcolor"), ("fontcolor", "fcolor")):
            pass
        for b in (bold, ital, und, strike, sub, sup):
            name = [k for k, v in self.w.items() if v is b][0]
            b.clicked.connect(lambda on, n=name: self.cmd(n, on))
        self.stack(g, [fam, size, grow, shrink, case, clear], [bold, ital, und, strike, sub, sup, None, eff, hl, fc])
        # remember the colour after it was picked so the bar under the icon follows it
        self.page.command.connect(self._colour_followed)

    def _colour_followed(self, name, value):
        if name == "fontcolor" and value:
            self.fcolor = value
            self.w["fontcolor"].setIcon(icon("fontcolor", 20, value))
        elif name == "highlight" and value:
            self.hcolor = value
            self.w["highlight"].setIcon(icon("highlight", 20, value))
        elif name == "shading" and value:
            self.scolor = value
            self.w["shading"].setIcon(icon("shading", 20, value))

    def _size_typed(self, size):
        try:
            self.cmd("size", float(size.currentText().replace(",", ".")))
        except ValueError:
            pass

    @staticmethod
    def _f(px, bold=False, italic=False, underline=False):
        f = QFont("Segoe UI")
        f.setPixelSize(px)
        f.setBold(bold)
        f.setItalic(italic)
        f.setUnderline(underline)
        return f

    # ---- Paragraph
    def _paragraph(self, g):
        bullets = self.btn("bullets", "Bullets", "bullets", size=(38, 24), split=True, menu=self.menu([
            ("● Round bullet", "bullets", "disc"), ("○ Circle", "bullets", "circle"), ("■ Square", "bullets", "square"),
            ("➤ Arrow", "bullets", "arrow"), ("✓ Check mark", "bullets", "check"), None, ("None", "bullets", None)]))
        bullets.clicked.connect(lambda: self.cmd("bullets", "disc"))
        numbering = self.btn("numbering", "Numbering", "numbering", size=(38, 24), split=True, menu=self.menu([
            ("1.  2.  3.", "numbering", "decimal"), ("1)  2)  3)", "numbering", "decimal_paren"), ("I.  II.  III.", "numbering", "roman"),
            ("A.  B.  C.", "numbering", "alpha_upper"), ("a)  b)  c)", "numbering", "alpha_lower"), None, ("None", "numbering", None)]))
        numbering.clicked.connect(lambda: self.cmd("numbering", "decimal"))
        multi = self.btn("multilevel", "Multilevel List", "multilevel", size=(38, 24), split=True, menu=self.menu([
            ("1 / 1.1 / 1.1.1", "multilevel", "decimal"), ("1) / a) / i)", "multilevel", "mixed"),
            ("Article I / Section 1.01", "multilevel", "legal"), None, ("Define New Multilevel List…", "multilevel_define", None)]))
        multi.clicked.connect(lambda: self.cmd("multilevel", "decimal"))
        dec = self.btn("dec_indent", "Decrease Indent", "dec_indent", size=(26, 24))
        dec.clicked.connect(lambda: self.cmd("indent", -1))
        inc = self.btn("inc_indent", "Increase Indent", "inc_indent", size=(26, 24))
        inc.clicked.connect(lambda: self.cmd("indent", 1))
        sort = self.btn("sort", "Sort", "sort", size=(26, 24))
        sort.clicked.connect(lambda: self.cmd("sort"))
        pil = self.btn("pilcrow", _tip("Show/Hide ¶", "Ctrl+Shift+8"), "pilcrow", checkable=True, size=(26, 24))
        pil.clicked.connect(lambda on: self.cmd("show_marks", on))

        grp = QButtonGroup(self.page)
        grp.setExclusive(False)                       # a second click on the active one goes back to left
        aligns = []
        for key, tip, sc in (("left", "Align Left", "Ctrl+L"), ("center", "Center", "Ctrl+E"), ("right", "Align Right", "Ctrl+R"),
                             ("justify", "Justify", "Ctrl+J")):
            b = self.btn("align_" + key, _tip(tip, sc), key, checkable=True, size=(26, 24))
            b.clicked.connect(lambda _on, k=key: (self._align_set(k), self.cmd("align", k)))
            aligns.append(b)
        self.w["align_left"].setChecked(True)
        spacing = self.btn("spacing", "Line and Paragraph Spacing", "spacing", size=(38, 24), menu=self.menu([
            ("1.0", "line_spacing", 1.0), ("1.15", "line_spacing", 1.15), ("1.5", "line_spacing", 1.5), ("2.0", "line_spacing", 2.0),
            ("2.5", "line_spacing", 2.5), ("3.0", "line_spacing", 3.0), None, ("Line Spacing Options…", "dialog", "Paragraph"),
            None, ("Add Space Before Paragraph", "space_before", 12), ("Add Space After Paragraph", "space_after", 12),
            ("Remove Space Before Paragraph", "space_before", 0), ("Remove Space After Paragraph", "space_after", 0)]), split=False)
        shading = self.btn("shading", "Shading", "shading", size=(38, 24), split=True, color=self.scolor,
                           menu=self.palette_menu("shading", PALETTE, "No Color"))
        shading.clicked.connect(lambda: self.cmd("shading", self.scolor))
        borders = self.btn("borders", "Borders", "borders", size=(38, 24), menu=self.menu([
            ("Bottom Border", "border", "bottom"), ("Top Border", "border", "top"), ("Left Border", "border", "left"),
            ("Right Border", "border", "right"), None, ("No Border", "border", "none"), ("All Borders", "border", "all"),
            ("Outside Borders", "border", "outside"), ("Inside Borders", "border", "inside"), None,
            ("Borders and Shading…", "dialog", "Borders and Shading")]))
        self.stack(g, [bullets, numbering, multi, None, dec, inc, None, sort, None, pil],
                   aligns + [None, spacing, None, shading, borders])

    def _align_set(self, key):
        for k in ("left", "center", "right", "justify"):
            self.w["align_" + k].setChecked(k == key)

    # ---- Styles
    def _styles(self, g):
        host = QWidget()
        host.setFixedSize(6 * 64 + 4, 64)
        self.style_boxes = []
        self.style_first = 0
        self.style_group = QButtonGroup(self.page)
        self.style_group.setExclusive(True)
        for i in range(6):
            b = QToolButton(host)
            b.setObjectName("wf_swatch")
            b.setCheckable(True)
            b.setGeometry(i * 64, 0, 62, 62)
            self.style_group.addButton(b)
            b.clicked.connect(lambda _=False, i=i: self._style_clicked(i))
            self.style_boxes.append(b)
        g.body.addWidget(host)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.setContentsMargins(0, 2, 0, 0)
        up = self.btn("style_up", "Previous styles", text="\u25b2", size=(16, 20))
        down = self.btn("style_down", "Next styles", text="\u25bc", size=(16, 20))
        more = self.btn("style_more", "More", text="\u25be", size=(16, 20), menu=self._styles_menu())
        up.clicked.connect(lambda: self._style_scroll(-1))
        down.clicked.connect(lambda: self._style_scroll(1))
        for b in (up, down, more):
            b.setFont(self._f(9))
            col.addWidget(b)
        col.addStretch(1)
        g.body.addLayout(col)
        self._styles_fill()
        self.style_boxes[0].setChecked(True)

    def _styles_menu(self):
        m = QMenu(self.page)
        for sid, name, *_ in STYLES:
            m.addAction(name, lambda s=sid: self._style_pick(s))
        m.addSeparator()
        m.addAction("Create a Style…", lambda: self.cmd("style_create"))
        m.addAction("Clear Formatting", lambda: self.cmd("clear_format"))
        m.addAction("Apply Styles…", lambda: self.cmd("dialog", "Styles"))
        return m

    def _styles_fill(self):
        for k, b in enumerate(self.style_boxes):
            sid, name, px, bold, ital, col = STYLES[(self.style_first + k) % len(STYLES)]
            b.setProperty("style_id", sid)
            b.setToolTip(name)
            b.setText("")
            b.update()
        self._swatch_paint()

    def _swatch_paint(self):
        for k, b in enumerate(self.style_boxes):
            sid, name, px, bold, ital, col = STYLES[(self.style_first + k) % len(STYLES)]
            f = QFont(DEFAULT_FONT)
            f.setPixelSize(px)
            f.setBold(bold)
            f.setItalic(ital)
            b.setFont(f)
            b.setText("AaBbCc")
            b.setStyleSheet(f"QToolButton#wf_swatch{{color:{col};padding-bottom:12px;}}")
            b.setToolTip(name)
            self._swatch_label(b, name)

    @staticmethod
    def _swatch_label(b, name):
        lab = b.findChild(QLabel)
        if lab is None:
            lab = QLabel(b)
            lab.setAlignment(Qt.AlignCenter)
            lab.setStyleSheet(f"background:transparent;color:{C['sub']};font-size:10px;")
            lab.setAttribute(Qt.WA_TransparentForMouseEvents)
            lab.setGeometry(0, 46, 62, 14)
        lab.setText(name)

    def _style_scroll(self, d):
        self.style_first = (self.style_first + d * 6) % len(STYLES)
        self._styles_fill()

    def _style_clicked(self, i):
        sid = STYLES[(self.style_first + i) % len(STYLES)][0]
        self.cmd("style", sid)

    def _style_pick(self, sid):
        idx = [s[0] for s in STYLES].index(sid)
        if not (self.style_first <= idx < self.style_first + 6):
            self.style_first = min(idx, len(STYLES) - 6)
            self._styles_fill()
        self.cmd("style", sid)
        self.show_style(sid)

    def show_style(self, sid):
        """Highlight the style at the cursor (the engine calls this when the cursor moves)."""
        for k, b in enumerate(self.style_boxes):
            if STYLES[(self.style_first + k) % len(STYLES)][0] == sid:
                b.setChecked(True)
                return
        for b in self.style_boxes:
            b.setAutoExclusive(False)
            b.setChecked(False)
            b.setAutoExclusive(True)

    # ---- Editing
    def _editing(self, g):
        find = self.btn("find", _tip("Find", "Ctrl+F"), "find", text=" Find", size=(78, 22), menu=self.menu([
            ("Find", "find", None), ("Advanced Find…", "find_advanced", None), ("Go To…", "goto", None)]), split=True)
        replace = self.btn("replace", _tip("Replace", "Ctrl+H"), "replace", text=" Replace", size=(78, 22))
        select = self.btn("select", "Select", "select", text=" Select", size=(78, 22), menu=self.menu([
            ("Select All", "select_all", None), ("Select Objects", "select_objects", None),
            ("Select Text with Similar Formatting", "select_similar", None)]))
        for b in (find, replace, select):
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        replace.clicked.connect(lambda: self.cmd("replace"))
        find.clicked.connect(lambda: self.cmd("find"))
        self.stack(g, [find], [replace], [select])

    # ---- Voice / Sensitivity / Editor
    def _big(self, key, tip, icon_name, label, enabled=True):
        b = self.btn(key, tip, icon_name, big=True, label=label, size=(76, 66))
        b.setEnabled(enabled)
        b.clicked.connect(lambda: self.cmd(key))
        return b

    def _voice(self, g):
        g.body.addWidget(self._big("dictate", "Dictate — speech to text isn't included in this app", "mic", "Dictate", enabled=False))

    def _sens(self, g):
        g.body.addWidget(self._big("sensitivity", "Sensitivity labels aren't used in this app", "shield", "Sensitivity", enabled=False))

    def _editor(self, g):
        g.body.addWidget(self._big("editor", "Editor — check spelling and grammar", "editor", "Editor"))

    # ---- showing the state at the cursor (called by the text engine)
    def set_font(self, name):
        self.w["font"].setCurrentText(name)

    def set_size(self, pt):
        self.w["size"].setCurrentText(("%g" % pt))

    def set_toggles(self, **kw):
        for k, v in kw.items():
            if k in self.w and self.w[k].isCheckable():
                self.w[k].setChecked(bool(v))

    def set_align(self, key):
        self._align_set(key)
