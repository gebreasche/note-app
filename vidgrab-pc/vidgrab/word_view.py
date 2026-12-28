"""The View tab of the new Editor: Views, Immersive, Page Movement, Show, Zoom, Window, Macros, SharePoint.

Read Mode, Print Layout, Web Layout, Focus, Ruler, Navigation Pane and all the Zoom buttons already work on the page. The rest
announce `page.command(name, value)`: outline, draft (shown like Web Layout for now), immersive_reader, page_movement
{vertical|side}, gridlines (bool), new_window, arrange_all, split (bool), side_by_side (bool), sync_scroll (bool),
reset_window, switch_window name. Macros (VBA) and SharePoint properties are greyed out: this app has neither.
"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (QButtonGroup, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QMenu, QRadioButton, QSpinBox,
                               QVBoxLayout)

from .word_home import Builder


class ZoomDialog(QDialog):
    """Word's Zoom box: 200 %, 100 %, 75 %, page width, whole page, many pages, or any percentage."""
    CHOICES = [("200%", ("percent", 200)), ("100%", ("percent", 100)), ("75%", ("percent", 75)), ("Page width", ("fit", "page_width")),
               ("Whole page", ("fit", "one_page")), ("Many pages", ("fit", "many_pages"))]

    def __init__(self, parent=None, percent=100):
        super().__init__(parent)
        self.setWindowTitle("Zoom")
        v = QVBoxLayout(self)
        v.addWidget(QLabel("Zoom to"))
        self.group = QButtonGroup(self)
        self.radios = []
        for i, (label, value) in enumerate(self.CHOICES):
            r = QRadioButton(label)
            self.group.addButton(r, i)
            self.radios.append(r)
            v.addWidget(r)
        row = QHBoxLayout()
        self.custom = QRadioButton("Percent:")
        self.group.addButton(self.custom, len(self.CHOICES))
        self.spin = QSpinBox()
        self.spin.setRange(10, 500)
        self.spin.setSuffix(" %")
        self.spin.setValue(percent)
        self.spin.valueChanged.connect(lambda _v: self.custom.setChecked(True))
        row.addWidget(self.custom)
        row.addWidget(self.spin)
        row.addStretch(1)
        v.addLayout(row)
        match = [i for i, (_l, val) in enumerate(self.CHOICES) if val == ("percent", percent)]
        (self.radios[match[0]] if match else self.custom).setChecked(True)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def choice(self):
        i = self.group.checkedId()
        return ("percent", self.spin.value()) if i == len(self.CHOICES) else self.CHOICES[i][1]


class View(Builder):
    def __init__(self, page):
        super().__init__(page)
        self._draft = False
        self._before_focus = "print"
        r = page.ribbon
        self._views(r.group("View", "Views"))
        self._immersive(r.group("View", "Immersive"))
        self._movement(r.group("View", "Page Movement"))
        self._show(r.group("View", "Show"))
        self._zoom(r.group("View", "Zoom"))
        self._window(r.group("View", "Window"))
        self._macros(r.group("View", "Macros"))
        self._sharepoint(r.group("View", "SharePoint"))
        page.view_changed.connect(self.sync)
        self.set_window_count(1)

    # ---- makers
    def tall(self, key, tip, icon_name, text, width, menu=None, checkable=False, enabled=True):
        label = text + (" \u25be" if menu is not None else "")
        width = max(width, QFontMetrics(self.page.font()).horizontalAdvance(label.split("\n")[0]) + 24)
        b = self.btn(key, tip, icon_name, big=True, checkable=checkable, label=label, size=(width, 66), menu=menu)
        b.setEnabled(enabled)
        return b

    def small(self, key, tip, icon_name, text, width, menu=None, checkable=False, enabled=True):
        label = " " + text + (" \u25be" if menu is not None else "")
        width = max(width, QFontMetrics(self.page.font()).horizontalAdvance(label) + 44)
        b = self.btn(key, tip, icon_name, text=label, size=(width, 22), menu=menu, checkable=checkable)
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        b.setEnabled(enabled)
        return b

    def exclusive(self, buttons):
        grp = QButtonGroup(self.page)
        grp.setExclusive(True)
        for b in buttons:
            grp.addButton(b)
        return grp

    # ---- Views
    def _views(self, g):
        self.view_btns = {}
        for key, tip, ic, text in (("read", "Read Mode — a clean full-screen page for reading (Esc to leave)", "readmode", "Read\nMode"),
                                   ("print", "Print Layout — the pages as they will print", "printlayout", "Print\nLayout"),
                                   ("web", "Web Layout — the document as a web page", "weblayout", "Web\nLayout")):
            b = self.tall("view_" + key, tip, ic, text, 56, checkable=True)
            b.clicked.connect(lambda _=False, k=key: self._pick_view(k))
            self.view_btns[key] = b
            g.body.addWidget(b)
        outline = self.small("view_outline", "Outline — the headings as a collapsible outline", "outlineview", "Outline", 84, checkable=True)
        draft = self.small("view_draft", "Draft — plain text without page layout", "draft", "Draft", 84, checkable=True)
        outline.clicked.connect(lambda _=False: self._pick_view("outline"))
        draft.clicked.connect(lambda _=False: self._pick_view("draft"))
        self.view_btns["outline"], self.view_btns["draft"] = outline, draft
        self.stack(g, [outline], [draft])
        self.exclusive(list(self.view_btns.values()))
        self.view_btns["print"].setChecked(True)

    def _pick_view(self, key):
        self._draft = key == "draft"
        if key in ("read", "print", "web"):
            self.page.set_view(key)
        elif key == "draft":
            self.page.set_view("web")                 # drawn like Web Layout until the engine has a plain-text view
        self.cmd("view", key)

    def sync(self, mode):
        """The page changed its view (status bar, Esc …): show it here."""
        if mode == "focus":
            self.w["focus"].setChecked(True)
            return
        self.w["focus"].setChecked(False)
        key = "draft" if (mode == "web" and self._draft) else mode
        if key in self.view_btns:
            self.view_btns[key].setChecked(True)

    # ---- Immersive
    def _immersive(self, g):
        focus = self.small("focus", "Focus — hide everything but the page", "focus", "Focus", 120, checkable=True)
        focus.clicked.connect(self._focus)
        imm = self.small("immersive_reader", "Immersive Reader — column width, page colour, spacing and Read Aloud", "immersive",
                         "Immersive Reader", 120)
        imm.clicked.connect(lambda: self.cmd("immersive_reader"))
        self.stack(g, [focus], [imm])

    def _focus(self, on):
        if on:
            self._before_focus = self.page.mode if self.page.mode != "focus" else "print"
            self.page.set_view("focus")
        else:
            self.page.set_view(self._before_focus)
        self.cmd("focus", on)

    # ---- Page Movement
    def _movement(self, g):
        v = self.small("vertical", "Vertical — scroll the pages up and down (default)", "vertical", "Vertical", 110, checkable=True)
        s = self.small("side_to_side", "Side to Side — turn the pages like a book", "sidetoside", "Side to Side", 110, checkable=True)
        v.clicked.connect(lambda: self.cmd("page_movement", "vertical"))
        s.clicked.connect(lambda: self.cmd("page_movement", "side"))
        self.exclusive([v, s])
        v.setChecked(True)
        self.stack(g, [v], [s])

    # ---- Show
    def _show(self, g):
        ruler = self.small("show_ruler", "Ruler — the horizontal and vertical rulers", "ruler", "Ruler", 120, checkable=True)
        ruler.setChecked(True)
        ruler.clicked.connect(lambda on: (self.page.show_rulers(on), self.cmd("show_ruler", on)))
        grid = self.small("gridlines", "Gridlines — a grid to line up shapes and pictures", "gridlines", "Gridlines", 120, checkable=True)
        grid.clicked.connect(lambda on: self.cmd("gridlines", on))
        nav = self.small("navigation_pane", "Navigation Pane — headings, pages and search results", "navpane", "Navigation Pane", 120,
                         checkable=True)
        nav.clicked.connect(lambda on: (self.page.show_navigation(on), self.cmd("navigation_pane", on)))
        self.stack(g, [ruler], [grid], [nav])

    # ---- Zoom
    def _zoom(self, g):
        z = self.tall("zoom", "Zoom — set the magnification", "zoom", "Zoom", 50)
        z.clicked.connect(self.zoom_dialog)
        g.body.addWidget(z)
        h = self.tall("zoom_100", "100% — the actual size", "zoom100", "100%", 50)
        h.clicked.connect(lambda: self._fit("100"))
        g.body.addWidget(h)
        one = self.small("one_page", "One Page — fit a whole page in the window", "onepage", "One Page", 126)
        many = self.small("many_pages", "Multiple Pages — fit two pages side by side", "multipages", "Multiple Pages", 126)
        wid = self.small("page_width", "Page Width — fit the page width to the window", "pagewidth", "Page Width", 126)
        for b, k in ((one, "one_page"), (many, "many_pages"), (wid, "page_width")):
            b.clicked.connect(lambda _=False, k=k: self._fit(k))
        self.stack(g, [one], [many], [wid])

    def _fit(self, kind):
        self.page.zoom_fit(kind)
        self.cmd("zoom", kind)

    def zoom_dialog(self):
        dlg = ZoomDialog(self.page, int(round(self.page.canvas.zoom * 100)))
        if dlg.exec():
            self.apply_zoom(dlg.choice())

    def apply_zoom(self, choice):
        kind, value = choice
        if kind == "percent":
            self.page.set_zoom(value / 100.0)
            self.cmd("zoom", value)
        else:
            self._fit(value)

    # ---- Window
    def _window(self, g):
        nw = self.small("new_window", "New Window — open the same document in another window", "newwindow", "New Window", 130)
        aa = self.small("arrange_all", "Arrange All — tile the open windows", "arrangeall", "Arrange All", 130)
        sp = self.small("split", "Split — two panes of the same document", "split", "Split", 130, checkable=True)
        nw.clicked.connect(lambda: self.cmd("new_window"))
        aa.clicked.connect(lambda: self.cmd("arrange_all"))
        sp.clicked.connect(lambda on: self.cmd("split", on))
        self.stack(g, [nw], [aa], [sp])
        sbs = self.small("side_by_side", "View Side by Side — compare two open documents", "sidebyside", "View Side by Side", 150, checkable=True)
        sy = self.small("sync_scroll", "Synchronous Scrolling — scroll both documents together", "syncscroll", "Synchronous Scrolling", 150,
                        checkable=True)
        rs = self.small("reset_window", "Reset Window Position — make the two windows the same size", "resetwin", "Reset Window Position", 150)
        sbs.clicked.connect(self._side_by_side)
        sy.clicked.connect(lambda on: self.cmd("sync_scroll", on))
        rs.clicked.connect(lambda: self.cmd("reset_window"))
        self.stack(g, [sbs], [sy], [rs])
        self.switch_menu = QMenu(self.page)
        g.body.addWidget(self.tall("switch_windows", "Switch Windows — jump to another open document", "switchwin", "Switch\nWindows", 84,
                                   self.switch_menu))
        self.windows, self.current_window = [], None

    def _side_by_side(self, on):
        self.set_window_count(self.window_count, side_by_side=on)
        self.cmd("side_by_side", on)

    def set_window_count(self, n, side_by_side=False):
        """Word keeps most window commands grey until a second document is open (and the sync buttons until Side by Side is on)."""
        self.window_count = n
        self.w["arrange_all"].setEnabled(n > 1)
        self.w["side_by_side"].setEnabled(n > 1)
        self.w["side_by_side"].setChecked(side_by_side and n > 1)
        self.w["sync_scroll"].setEnabled(side_by_side and n > 1)
        self.w["reset_window"].setEnabled(side_by_side and n > 1)
        self.w["switch_windows"].setEnabled(n >= 1)

    def set_windows(self, names, current=0):
        """The open documents, for the Switch Windows list."""
        self.windows, self.current_window = list(names), current
        self.switch_menu.clear()
        for i, name in enumerate(names):
            a = self.switch_menu.addAction(f"{i + 1} {name}", lambda n=name: self.cmd("switch_window", n))
            a.setCheckable(True)
            a.setChecked(i == current)
        self.set_window_count(len(names), self.w["side_by_side"].isChecked())

    # ---- Macros / SharePoint
    def _macros(self, g):
        m = self.menu([("View Macros…", "macros", "view"), ("Record Macro…", "macros", "record"),
                       ("Pause Recording", "macros", "pause", False)])
        g.body.addWidget(self.tall("macros", "Macros — this app does not run macros (VBA)", "macros", "Macros", 54, m, enabled=False))

    def _sharepoint(self, g):
        g.body.addWidget(self.tall("properties", "Properties — only for documents stored on SharePoint, which this app does not use",
                                   "properties", "Properties", 66, enabled=False))
