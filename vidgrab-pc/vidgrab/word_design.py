"""The Design tab of the new Editor: Document Formatting (Themes, Style Sets, Colors, Fonts, Paragraph Spacing, Effects,
Set as Default) and Page Background (Watermark, Page Color, Page Borders).

Buttons announce `page.command(name, value)`; the online theme / watermark downloads of Word are not offered (the app is offline).
Commands: theme, style_set, colors, fonts, paragraph_spacing, effects, set_default, watermark, watermark_custom, page_color,
page_color_more, fill_effects, page_borders.
"""
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QGridLayout, QLabel, QMenu, QToolButton, QVBoxLayout, QWidget, QWidgetAction

from .word_frame import C
from .word_home import Builder
from .word_icons import icon

PALETTES = {
    "Office": ["#4472c4", "#ed7d31", "#a5a5a5", "#ffc000"], "Office 2007-2010": ["#4f81bd", "#c0504d", "#9bbb59", "#8064a2"],
    "Grayscale": ["#dddddd", "#b2b2b2", "#969696", "#808080"], "Blue Warm": ["#4a66ac", "#629dd1", "#297fd5", "#7f8fa9"],
    "Blue": ["#0f6fc6", "#009dd9", "#0bd0d9", "#10cf9b"], "Blue II": ["#1cade4", "#2683c6", "#27ced7", "#42ba97"],
    "Blue Green": ["#3494ba", "#58b6c0", "#75bda7", "#7a8c8e"], "Green": ["#549e39", "#8ab833", "#c0cf3a", "#029676"],
    "Green Yellow": ["#99cb38", "#63a537", "#37a76f", "#44c1a3"], "Yellow": ["#ffca08", "#f8931d", "#ce8d3e", "#ec7016"],
    "Yellow Orange": ["#f09415", "#c1b56b", "#4baf73", "#5aa6c0"], "Orange": ["#e48312", "#bd582c", "#865640", "#9b8357"],
    "Orange Red": ["#d34817", "#9b2d1f", "#a28e6a", "#956251"], "Red Orange": ["#e84c22", "#ffbd47", "#b64926", "#ff8427"],
    "Red": ["#a5300f", "#d55816", "#e19825", "#b19c7d"], "Red Violet": ["#e32d91", "#c830cc", "#4ea6dc", "#4775e7"],
    "Violet": ["#ad84c6", "#8784c7", "#5d739a", "#6997af"], "Violet II": ["#92278f", "#9b57d3", "#755dd9", "#665eb8"],
    "Median": ["#94b6d2", "#dd8047", "#a5ab81", "#d8b25c"], "Paper": ["#a5b592", "#f3a447", "#e7bc29", "#d092a7"],
    "Marquee": ["#418ab3", "#a6b727", "#f69200", "#838383"], "Slipstream": ["#4e67c8", "#5eccf3", "#a7ea52", "#5dceaf"],
}
FONT_PAIRS = [("Office", "Calibri Light", "Calibri"), ("Office Classic", "Arial", "Times New Roman"), ("Arial", "Arial", "Arial"),
              ("Corbel", "Corbel", "Corbel"), ("Franklin Gothic", "Franklin Gothic Medium", "Franklin Gothic Book"),
              ("Garamond", "Garamond", "Garamond"), ("Georgia", "Georgia", "Georgia"), ("Gill Sans", "Gill Sans MT", "Gill Sans MT"),
              ("Times New Roman", "Times New Roman", "Times New Roman"), ("Trebuchet MS", "Trebuchet MS", "Trebuchet MS"),
              ("Verdana", "Verdana", "Verdana")]
THEME_NAMES = ["Office", "Facet", "Gallery", "Integral", "Ion", "Ion Boardroom", "Organic", "Retrospect", "Slice", "Wisp", "Banded",
               "Basis", "Berlin", "Circuit", "Damask", "Dividend", "Droplet", "Frame", "Main Event", "Mesh", "Metropolitan", "Parallax",
               "Parcel", "Quotable", "Savon", "Slate", "Vapor Trail", "View", "Wood Type"]
STYLE_SETS = [("Default", "Cambria", "left", "#2f6f8f"), ("Basic (Elegant)", "Garamond", "left", "#222222"),
              ("Basic (Stylish)", "Cambria", "left", "#1f4e79"), ("Casual", "Segoe Print", "left", "#c0504d"),
              ("Centered", "Georgia", "center", "#222222"), ("Lines (Distinctive)", "Arial", "left", "#2f6f8f"),
              ("Minimalist", "Calibri Light", "left", "#555555"), ("Shaded", "Arial Black", "left", "#4472c4")]
SPACINGS = ["Default", "No Paragraph Space", "Compact", "Tight", "Open", "Relaxed", "Double"]
EFFECT_SETS = ["Office", "Subtle Solids", "Banded Edge", "Smoky Glass", "Glow Edge", "Grunge Texture", "Frosted Glass", "Top Shadow",
               "Inset", "Milk Glass", "Reflection", "Riblet", "Glossy", "Extreme Shadow"]
WATERMARKS = [("CONFIDENTIAL", "Confidential"), ("DO NOT COPY", "Do Not Copy"), ("DRAFT", "Draft"), ("SAMPLE", "Sample"),
              ("ASAP", "ASAP"), ("URGENT", "Urgent")]
THEME_COLS = ["#ffffff", "#000000", "#e7e6e6", "#44546a", "#4472c4", "#ed7d31", "#a5a5a5", "#ffc000", "#5b9bd5", "#70ad47"]
STANDARD = ["#c00000", "#ff0000", "#ffc000", "#ffff00", "#92d050", "#00b050", "#00b0f0", "#0070c0", "#002060", "#7030a0"]


def colour_icon(cols, size=16):
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    h = size * 2 // len(cols)
    for i, c in enumerate(cols):
        p.fillRect(i * h, 0, h, size * 2, QColor(c))
    p.end()
    pm.setDevicePixelRatio(2.0)
    return QIcon(pm)


def theme_pixmap(name, cols, heading, w=64, h=46):
    pm = QPixmap(w, h)
    pm.fill(QColor("#ffffff"))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QColor("#222222"))
    f = QFont(heading)
    f.setPixelSize(18)
    p.setFont(f)
    p.drawText(QRectF(0, 2, w, 26), Qt.AlignCenter, "Aa")
    cw = (w - 12) / len(cols)
    for i, c in enumerate(cols):
        p.fillRect(QRectF(6 + i * cw, 32, cw - 1, 8), QColor(c))
    p.end()
    return pm


def styleset_pixmap(font, align, color, w=76, h=52):
    pm = QPixmap(w, h)
    pm.fill(QColor("#ffffff"))
    p = QPainter(pm)
    f = QFont(font)
    f.setPixelSize(13)
    p.setFont(f)
    p.setPen(QColor("#222222"))
    al = Qt.AlignHCenter if align == "center" else Qt.AlignLeft
    p.drawText(QRectF(5, 3, w - 10, 16), al | Qt.AlignVCenter, "Title")
    f2 = QFont(font)
    f2.setPixelSize(9)
    p.setFont(f2)
    p.setPen(QColor(color))
    p.drawText(QRectF(5, 19, w - 10, 12), al | Qt.AlignVCenter, "Heading 1")
    p.setPen(QPen(QColor("#9aa5a0"), 1))
    for y in (35, 40, 45):
        p.drawLine(5, y, w - (5 if y != 45 else 24), y)
    p.end()
    return pm


def watermark_pixmap(text, diagonal, w=62, h=80):
    pm = QPixmap(w, h)
    pm.fill(QColor("#ffffff"))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("#222222"), 1))
    p.drawRect(0, 0, w - 1, h - 1)
    p.translate(w / 2, h / 2)
    if diagonal:
        p.rotate(-45)
    f = QFont("Arial")
    f.setPixelSize(8 if len(text) > 8 else 10 if len(text) > 5 else 14)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor("#c8cccb"))
    p.drawText(QRectF(-w / 2, -10, w, 20), Qt.AlignCenter, text)
    p.end()
    return pm


def tint(hexcol, k):
    c = QColor(hexcol)
    return (c.lighter(100 + k) if k > 0 else c.darker(100 - k)).name()


class Design(Builder):
    def __init__(self, page):
        super().__init__(page)
        self.theme, self.palette, self.fonts_pair = "Office", "Office", FONT_PAIRS[0]
        self.style_set, self.style_first = "Default", 0
        r = page.ribbon
        self._document(r.group("Design", "Document Formatting"))
        self._background(r.group("Design", "Page Background"))

    # ---- helpers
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

    def tall(self, key, tip, icon_name, text, width, menu=None, command=None):
        label = text + (" \u25be" if menu is not None else "")
        width = max(width, QFontMetrics(self.page.font()).horizontalAdvance(label) + 24)
        b = self.btn(key, tip, icon_name, big=True, label=label, size=(width, 66), menu=menu)
        if menu is None:
            b.clicked.connect(lambda: self.cmd(command or key))
        return b

    def small(self, key, tip, icon_name, text, width, menu=None, command=None):
        label = " " + text + (" \u25be" if menu is not None else "")
        width = max(width, QFontMetrics(self.page.font()).horizontalAdvance(label) + 44)
        b = self.btn(key, tip, icon_name, text=label, size=(width, 22), menu=menu)
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        if menu is None:
            b.clicked.connect(lambda: self.cmd(command or key))
        return b

    # ---- Document Formatting
    def _document(self, g):
        # Themes
        items = []
        names = list(PALETTES)
        for i, n in enumerate(THEME_NAMES):
            cols = PALETTES[names[i % len(names)]] + ["#222222"]
            heading = FONT_PAIRS[i % len(FONT_PAIRS)][1]
            items.append((n, theme_pixmap(n, cols, heading), n))
        themes = self.gallery(items, 7, "theme", [("Reset to Theme from Template", "theme_reset", None),
                                                  ("Browse for Themes…", "theme_browse", None),
                                                  ("Save Current Theme…", "theme_save", None)])
        g.body.addWidget(self.tall("themes", "Themes — change the look of the whole document: colours, fonts and effects", "themes", "Themes", 62, themes))
        # Style set gallery
        self._style_gallery(g)
        # Colors
        cm = QMenu(self.page)
        for n, cols in PALETTES.items():
            cm.addAction(colour_icon(cols), n, lambda n=n: self._pick_colors(n))
        cm.addSeparator()
        cm.addAction("Customize Colors…", lambda: self.cmd("colors_custom"))
        g.body.addWidget(self.tall("colors", "Colors — change the colour palette of the document", "colors", "Colors", 56, cm))
        # Fonts
        fm = QMenu(self.page)
        for n, h, b in FONT_PAIRS:
            fm.addAction(f"{n}    ({h} / {b})", lambda n=n, h=h, b=b: self._pick_fonts(n, h, b))
        fm.addSeparator()
        fm.addAction("Customize Fonts…", lambda: self.cmd("fonts_custom"))
        g.body.addWidget(self.tall("fonts", "Fonts — change the heading and body fonts", "fonts", "Fonts", 52, fm))
        # Paragraph Spacing / Effects / Set as Default
        ps = QMenu(self.page)
        for n in SPACINGS:
            ps.addAction(n, lambda n=n: self.cmd("paragraph_spacing", n))
        ps.addSeparator()
        ps.addAction("Custom Paragraph Spacing…", lambda: self.cmd("paragraph_spacing_custom"))
        ef = self.menu([(n, "effects", n) for n in EFFECT_SETS])
        self.stack(g, [self.small("paragraph_spacing", "Paragraph Spacing — line and paragraph spacing for the whole document",
                                  "pspacing", "Paragraph Spacing", 150, ps)],
                   [self.small("effects", "Effects — shadows, glows and bevels of shapes", "effects_design", "Effects", 150, ef)],
                   [self.small("set_default", "Set as Default — use these settings for every new document", "setdefault",
                               "Set as Default", 150)])

    def _pick_colors(self, name):
        self.palette = name
        self.w["colors"].setIcon(icon("colors", 20))
        self.cmd("colors", name)

    def _pick_fonts(self, name, h, b):
        self.fonts_pair = (name, h, b)
        self.cmd("fonts", dict(name=name, heading=h, body=b))

    def _style_gallery(self, g):
        host = QWidget()
        host.setFixedSize(4 * 84 + 2, 64)
        self.set_boxes = []
        for i in range(4):
            b = QToolButton(host)
            b.setObjectName("wf_swatch")
            b.setCheckable(True)
            b.setGeometry(i * 84, 0, 82, 62)
            b.setIconSize(QSize(76, 52))
            b.clicked.connect(lambda _=False, i=i: self._set_clicked(i))
            self.set_boxes.append(b)
        g.body.addWidget(host)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.setContentsMargins(0, 2, 0, 0)
        mm = QMenu(self.page)
        mm.addAction("Reset to Default Style Set", lambda: (self._set_pick("Default"), self.cmd("style_set_reset")))
        mm.addAction("Save as a New Style Set…", lambda: self.cmd("style_set_save"))
        up = self.btn("set_up", "Previous style sets", text="\u25b2", size=(16, 20))
        down = self.btn("set_down", "Next style sets", text="\u25bc", size=(16, 20))
        more = self.btn("set_more", "More", text="\u25be", size=(16, 20), menu=mm)
        up.clicked.connect(lambda: self._set_scroll(-1))
        down.clicked.connect(lambda: self._set_scroll(1))
        for b in (up, down, more):
            f9 = QFont("Segoe UI")
            f9.setPixelSize(9)
            b.setFont(f9)
            col.addWidget(b)
        col.addStretch(1)
        g.body.addLayout(col)
        self._set_fill()

    def _set_fill(self):
        for k, b in enumerate(self.set_boxes):
            name, font, align, color = STYLE_SETS[(self.style_first + k) % len(STYLE_SETS)]
            b.setIcon(QIcon(styleset_pixmap(font, align, color)))
            b.setToolTip(name)
            b.setChecked(name == self.style_set)

    def _set_scroll(self, d):
        self.style_first = (self.style_first + d * 4) % len(STYLE_SETS)
        self._set_fill()

    def _set_clicked(self, i):
        self._set_pick(STYLE_SETS[(self.style_first + i) % len(STYLE_SETS)][0])

    def _set_pick(self, name):
        self.style_set = name
        self._set_fill()
        self.cmd("style_set", name)

    # ---- Page Background
    def _background(self, g):
        items = []
        for text, label in WATERMARKS:
            items.append((label + " 1", watermark_pixmap(text, True), (text, "diagonal")))
            items.append((label + " 2", watermark_pixmap(text, False), (text, "horizontal")))
        wm = self.gallery(items, 3, "watermark", [("Custom Watermark…", "watermark_custom", None),
                                                  ("Remove Watermark", "watermark", None),
                                                  ("Save Selection to Watermark Gallery…", "watermark_save", None, False)])
        g.body.addWidget(self.tall("watermark", "Watermark — faint text or a picture behind the page", "watermark", "Watermark", 70, wm))
        g.body.addWidget(self.tall("page_color", "Page Color — the background colour of every page", "pagecolor", "Page Color",
                                   60, self._page_color_menu()))
        g.body.addWidget(self.tall("page_borders", "Page Borders — a frame around the pages", "pageborders", "Page Borders", 62,
                                   command="page_borders"))

    def _page_color_menu(self):
        m = QMenu(self.page)
        host = QWidget()
        v = QVBoxLayout(host)
        v.setContentsMargins(6, 4, 6, 4)
        v.setSpacing(2)

        def title(t):
            lab = QLabel(t)
            lab.setStyleSheet(f"font-weight:bold;color:{C['text']};padding:2px;")
            return lab

        def sw(col):
            b = QToolButton()
            b.setFixedSize(20, 20)
            b.setToolTip(col)
            b.setStyleSheet(f"QToolButton{{background:{col};border:1px solid {C['line']};}}QToolButton:hover{{border:2px solid {C['hot']};}}")
            b.clicked.connect(lambda _=False, c=col: (m.close(), self.cmd("page_color", c)))
            return b

        v.addWidget(title("Theme Colors"))
        grid = QGridLayout()
        grid.setSpacing(2)
        for i, c in enumerate(THEME_COLS):
            grid.addWidget(sw(c), 0, i)
        for r_, k in enumerate((80, 60, 40, -25, -50), 1):
            for i, c in enumerate(THEME_COLS):
                if i < 2:
                    continue
                grid.addWidget(sw(tint(c, k)), r_, i)
        v.addLayout(grid)
        v.addWidget(title("Standard Colors"))
        row = QGridLayout()
        row.setSpacing(2)
        for i, c in enumerate(STANDARD):
            row.addWidget(sw(c), 0, i)
        v.addLayout(row)
        wa = QWidgetAction(m)
        wa.setDefaultWidget(host)
        m.addAction(wa)
        m.addAction("No Color", lambda: self.cmd("page_color", None))
        m.addSeparator()
        m.addAction("More Colors…", lambda: self.cmd("page_color_more"))
        m.addAction("Fill Effects…", lambda: self.cmd("fill_effects"))
        return m
