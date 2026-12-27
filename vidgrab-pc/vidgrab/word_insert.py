"""The Insert tab of the new Editor: Pages, Tables, Illustrations, Media, Links, Comments, Header & Footer, Text, Symbols.

Like the Home tab, every button only announces `page.command(name, value)`; the document engine does the work.
Things that need an online library or a store (stock images, online pictures, cloud icons, add-ins, Copilot) are not part
of this offline app, so they are not offered.
"""
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QLabel, QMenu, QToolButton, QVBoxLayout, QWidget, QWidgetAction

from .word_frame import C
from .word_home import Builder
from .word_icons import icon

GRID_ROWS, GRID_COLS, CELL = 8, 10, 20


class TableGrid(QWidget):
    """The little 10 x 8 grid: slide over it to pick the size, click to insert."""
    chosen = Signal(int, int)
    hovered = Signal(int, int)

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.rows = self.cols = 0
        self.setFixedSize(GRID_COLS * CELL + 12, GRID_ROWS * CELL + 12)

    def _at(self, pos):
        c = int((pos.x() - 6) // CELL) + 1
        r = int((pos.y() - 6) // CELL) + 1
        return (max(0, min(GRID_ROWS, r)), max(0, min(GRID_COLS, c))) if c >= 1 and r >= 1 else (0, 0)

    def mouseMoveEvent(self, e):
        self.rows, self.cols = self._at(e.position())
        self.hovered.emit(self.rows, self.cols)
        self.update()

    def leaveEvent(self, _e):
        self.rows = self.cols = 0
        self.hovered.emit(0, 0)
        self.update()

    def mouseReleaseEvent(self, e):
        r, c = self._at(e.position())
        if r and c:
            self.chosen.emit(r, c)

    def paintEvent(self, _e):
        p = QPainter(self)
        for r in range(GRID_ROWS):
            for c in range(GRID_COLS):
                on = r < self.rows and c < self.cols
                p.setPen(QPen(QColor(C["hot"] if on else C["line"]), 1.4 if on else 1))
                p.setBrush(QColor(C["line"]) if on else QColor(C["ribbon"]))
                p.drawRect(QRectF(6 + c * CELL + 1, 6 + r * CELL + 1, CELL - 3, CELL - 3))


SHAPES = [
    ("Recently Used Shapes", [("Rectangle", "rect", None)]),
    ("Lines", [("Line", "line", None), ("Arrow", "line_arrow", None), ("Double Arrow", "line_double", None),
               ("Curve", "curve", None), ("Freeform", "freeform", None)]),
    ("Rectangles", [("Rectangle", "rect", None), ("Rounded Rectangle", "rounded", None)]),
    ("Basic Shapes", [("Oval", "oval", None), ("Triangle", "triangle", None), ("Diamond", "diamond", None),
                      ("Pentagon", "pentagon", None), ("Hexagon", "hexagon", None), ("Heart", "heart", None)]),
    ("Block Arrows", [("Right Arrow", "arrow_right", None), ("Left Arrow", "arrow_left", None), ("Up Arrow", "arrow_up", None),
                      ("Down Arrow", "arrow_down", None)]),
    ("Flowchart", [("Process", "fc_process", None), ("Decision", "fc_decision", None), ("Terminator", "fc_terminator", None)]),
    ("Stars and Banners", [("5-Point Star", "star5", None), ("Banner", "banner", None)]),
    ("Callouts", [("Speech Bubble", "callout", None), ("Rectangular Callout", "callout_rect", None)]),
]

SMARTART = ["List", "Process", "Cycle", "Hierarchy", "Relationship", "Matrix", "Pyramid", "Picture"]
CHARTS = ["Column", "Line", "Pie", "Bar", "Area", "X Y (Scatter)", "Stock", "Radar"]
QUICK_TABLES = ["Calendar 1", "Calendar 2", "Double Table", "Matrix", "Tabular List", "With Subheads"]
EQUATIONS = [("Area of Circle", "area_circle"), ("Binomial Theorem", "binomial"), ("Expansion of a Sum", "sum"),
             ("Fourier Series", "fourier"), ("Pythagorean Theorem", "pythagoras"), ("Quadratic Formula", "quadratic")]
SYMBOLS = ["\u00a9", "\u00ae", "\u2122", "\u00b0", "\u00b1", "\u00d7", "\u00f7", "\u2260", "\u2264", "\u2265", "\u221e",
           "\u00b5", "\u03b1", "\u03b2", "\u03c0", "\u03a9"]
WORDART = ["Fill: green", "Outline: white", "Shadow: dark", "Gradient: mint", "Plain: bold", "Reflection"]


class Insert(Builder):
    def __init__(self, page):
        super().__init__(page)
        r = page.ribbon
        self._pages(r.group("Insert", "Pages"))
        self._tables(r.group("Insert", "Tables"))
        self._illustrations(r.group("Insert", "Illustrations"))
        self._media(r.group("Insert", "Media"))
        self._links(r.group("Insert", "Links"))
        self._comments(r.group("Insert", "Comments"))
        self._hf(r.group("Insert", "Header & Footer"))
        self._text(r.group("Insert", "Text"))
        self._symbols(r.group("Insert", "Symbols"))

    # ---- button makers
    def small(self, key, tip, icon_name, text, width, menu=None, command=None):
        label = " " + text + (" \u25be" if menu is not None else "")
        width = max(width, QFontMetrics(self.page.font()).horizontalAdvance(label) + 44)
        b = self.btn(key, tip, icon_name, text=label.replace("&", "&&"), size=(width, 22), menu=menu)
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        if menu is None:
            b.clicked.connect(lambda: self.cmd(command or key))
        return b

    def bigb(self, key, tip, icon_name, text, width=62, menu=None, command=None):
        label = text + (" \u25be" if menu is not None else "")
        width = max(width, QFontMetrics(self.page.font()).horizontalAdvance(label) + 24)
        b = self.btn(key, tip, icon_name, big=True, label=label.replace("&", "&&"), size=(width, 66), menu=menu)
        if menu is None:
            b.clicked.connect(lambda: self.cmd(command or key))
        return b

    # ---- Pages
    def _pages(self, g):
        cover = self.menu([("Classic", "cover_page", "classic"), ("Banded", "cover_page", "banded"), ("Simple", "cover_page", "simple"),
                           ("Sideline", "cover_page", "sideline"), None, ("Remove Current Cover Page", "cover_page", None)])
        self.stack(g, [self.small("cover", "Cover Page — add a styled title page", "cover", "Cover Page", 112, cover)],
                   [self.small("blankpage", "Blank Page — insert a new empty page at the cursor", "blankpage", "Blank Page", 112)],
                   [self.small("pagebreak", "Page Break (Ctrl+Enter) — start the following text on the next page", "pagebreak", "Page Break", 112)])

    # ---- Tables
    def _tables(self, g):
        m = QMenu(self.page)
        host = QWidget()
        v = QVBoxLayout(host)
        v.setContentsMargins(4, 4, 4, 0)
        v.setSpacing(0)
        self.grid_label = QLabel("Insert Table")
        self.grid_label.setStyleSheet(f"font-weight:bold;color:{C['text']};padding:2px 4px;")
        v.addWidget(self.grid_label)
        self.grid = TableGrid()
        self.grid.hovered.connect(lambda r_, c_: self.grid_label.setText(f"{c_} x {r_} Table" if r_ and c_ else "Insert Table"))
        self.grid.chosen.connect(lambda r_, c_: (m.close(), self.cmd("insert_table", (r_, c_))))
        v.addWidget(self.grid)
        wa = QWidgetAction(m)
        wa.setDefaultWidget(host)
        m.addAction(wa)
        m.addSeparator()
        m.addAction(icon("table", 18), "Insert Table…", lambda: self.cmd("insert_table_dialog"))
        m.addAction(icon("drawtable", 18), "Draw Table", lambda: self.cmd("draw_table"))
        conv = m.addAction(icon("converttable", 18), "Convert Text to Table…", lambda: self.cmd("convert_to_table"))
        conv.setEnabled(False)                       # needs selected text; the engine turns it on with set_text_selected
        self.convert_action = conv
        m.addAction(icon("excel", 18), "Excel Spreadsheet", lambda: self.cmd("excel_table"))
        m.addMenu(self.menu([(n, "quick_table", n) for n in QUICK_TABLES], m)).setText("Quick Tables")
        self.bigb("table", "Table — insert or draw a table", "table", "Table", 54, m)
        g.body.addWidget(self.w["table"])

    def set_text_selected(self, on):
        self.convert_action.setEnabled(bool(on))

    # ---- Illustrations
    def _illustrations(self, g):
        pics = self.menu([("This Device…", "picture", "device"), ("Online Pictures…", "picture", "online")])
        shapes = QMenu(self.page)
        for title, items in SHAPES:
            sub = self.menu([(n, "shape", k) for n, k, _ in items], shapes)
            sub.setTitle(title)
            shapes.addMenu(sub)
        shapes.addSeparator()
        shapes.addAction("New Drawing Canvas", lambda: self.cmd("shape", "canvas"))
        col = QVBoxLayout()
        col.setSpacing(0)
        col.setContentsMargins(0, 0, 0, 0)
        g.body.addWidget(self.bigb("pictures", "Pictures — insert pictures from this device", "pictures", "Pictures", 62, pics))
        g.body.addWidget(self.bigb("shapes", "Shapes — lines, arrows, basic shapes and callouts", "shapes", "Shapes", 56, shapes))
        models = self.menu([("This Device…", "model3d", "device")])
        sm = self.menu([(n, "smartart", n) for n in SMARTART])
        ch = self.menu([(n, "chart", n) for n in CHARTS])
        shot = self.menu([("Screen Clipping", "screenshot", "clip"), ("Full Screen", "screenshot", "full")])
        self.stack(g, [self.small("icons", "Icons — insert scalable icons", "icons", "Icons", 100, command="icons")],
                   [self.small("models3d", "3D Models", "models3d", "3D Models", 100, models)],
                   [self.small("smartart", "SmartArt — lists, processes, cycles, hierarchies", "smartart", "SmartArt", 100, sm)])
        self.stack(g, [self.small("chart", "Chart — column, line, pie, bar and more", "chart", "Chart", 100, ch)],
                   [self.small("screenshot", "Screenshot — add a screen clipping", "screenshot", "Screenshot", 100, shot)])

    # ---- Media
    def _media(self, g):
        g.body.addWidget(self.bigb("video", "Online Videos — add a link to a video", "video", "Online Videos", 82, command="online_video"))

    # ---- Links
    def _links(self, g):
        link = self.menu([("Insert Link…", "link", None)])
        self.stack(g, [self.small("link", "Link (Ctrl+K) — web page, file or place in this document", "link", "Link", 118, link)],
                   [self.small("bookmark", "Bookmark — name a place in the document", "bookmark", "Bookmark", 118)],
                   [self.small("crossref", "Cross-reference — link to a heading, number or figure", "crossref", "Cross-reference", 118)])

    # ---- Comments
    def _comments(self, g):
        g.body.addWidget(self.bigb("comment", "New Comment — comment on the selected text", "comment", "Comment", 66))

    # ---- Header & Footer
    def _hf(self, g):
        header = self.menu([("Blank", "header", "blank"), ("Blank (Three Columns)", "header", "three"), ("Edit Header", "header", "edit"),
                            ("Remove Header", "header", None)])
        footer = self.menu([("Blank", "footer", "blank"), ("Blank (Three Columns)", "footer", "three"), ("Edit Footer", "footer", "edit"),
                            ("Remove Footer", "footer", None)])
        num = self.menu([("Top of Page", "page_number", "top"), ("Bottom of Page", "page_number", "bottom"),
                         ("Page Margins", "page_number", "margin"), ("Current Position", "page_number", "here"), None,
                         ("Format Page Numbers…", "page_number_format", None), ("Remove Page Numbers", "page_number", None)])
        self.stack(g, [self.small("header", "Header", "header", "Header", 100, header)],
                   [self.small("footer", "Footer", "footer", "Footer", 100, footer)],
                   [self.small("pagenum", "Page Number", "pagenum", "Page Number", 100, num)])

    # ---- Text
    def _text(self, g):
        tb = self.menu([("Simple Text Box", "text_box", "simple"), ("Draw Text Box", "text_box", "draw")])
        g.body.addWidget(self.bigb("textbox", "Text Box — a box of text you can place anywhere", "textbox", "Text Box", 62, tb))
        qp = self.menu([("Document Property", [("Author", "quick_part", "author"), ("Title", "quick_part", "title"),
                                                ("Company", "quick_part", "company")]),
                        ("Field…", "field_dialog", None), None, ("Building Blocks Organizer…", "dialog", "Building Blocks")])
        wa = QMenu(self.page)
        for i, n in enumerate(WORDART):
            wa.addAction(n, lambda n=n: self.cmd("wordart", n))
        dc = self.menu([("None", "drop_cap", None), ("Dropped", "drop_cap", "dropped"), ("In margin", "drop_cap", "margin"), None,
                        ("Drop Cap Options…", "dialog", "Drop Cap")])
        self.stack(g, [self.small("quickparts", "Quick Parts — reusable pieces of content and fields", "quickparts", "Quick Parts", 108, qp)],
                   [self.small("wordart", "WordArt — decorative text", "wordart", "WordArt", 108, wa)],
                   [self.small("dropcap", "Drop Cap — a large first letter", "dropcap", "Drop Cap", 108, dc)])
        obj = self.menu([("Object…", "object", None), ("Text from File…", "text_from_file", None)])
        self.stack(g, [self.small("signature", "Signature Line — a line for someone to sign", "signature", "Signature Line", 118, command="signature_line")],
                   [self.small("datetime", "Date & Time", "datetime", "Date & Time", 118, command="date_time")],
                   [self.small("object", "Object", "object", "Object", 118, obj)])

    # ---- Symbols
    def _symbols(self, g):
        eq = QMenu(self.page)
        eq.addAction("Ink Equation", lambda: self.cmd("equation", "ink"))
        eq.addAction("Insert New Equation", lambda: self.cmd("equation", "new"))
        eq.addSeparator()
        for n, k in EQUATIONS:
            eq.addAction(n, lambda k=k: self.cmd("equation", k))
        host = QMenu(self.page)
        for ch in SYMBOLS:
            host.addAction(ch, lambda ch=ch: self.cmd("symbol", ch))
        host.addSeparator()
        host.addAction("More Symbols…", lambda: self.cmd("symbol_dialog"))
        self.stack(g, [self.small("equation", "Equation (Alt+=) — math structures", "equation", "Equation", 100, eq)],
                   [self.small("symbol", "Symbol — special characters", "symbol", "Symbol", 100, host)])
