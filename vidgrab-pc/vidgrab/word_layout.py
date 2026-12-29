"""The Layout tab of the new Editor: Page Setup, Paragraph (indent / spacing boxes) and Arrange.

Commands: margins {top,bottom,left,right,mirrored}, margins_custom, orientation, paper_size {name,w,h}, paper_more, columns,
columns_more, break, line_numbers, hyphenation, indent_left / indent_right (cm), space_before / space_after (pt),
position, wrap, bring, send, selection_pane, align, distribute, gridlines, group, rotate, flip.
The Arrange buttons are greyed until an object is selected (`set_object_selected`).
"""
from PySide6.QtGui import QActionGroup, QFontMetrics
from PySide6.QtWidgets import QDoubleSpinBox, QLabel, QMenu

from .word_frame import C
from .word_home import Builder

MARGINS = [("Normal", 2.54, 2.54, 2.54, 2.54, False), ("Narrow", 1.27, 1.27, 1.27, 1.27, False),
           ("Moderate", 2.54, 2.54, 1.91, 1.91, False), ("Wide", 2.54, 2.54, 5.08, 5.08, False),
           ("Mirrored", 2.54, 2.54, 3.18, 2.54, True)]
SIZES = [("Letter", 21.59, 27.94), ("Tabloid", 27.94, 43.18), ("Legal", 21.59, 35.56), ("Executive", 18.41, 26.67),
         ("A3", 29.7, 42.0), ("A4", 21.0, 29.7), ("A5", 14.8, 21.0), ("B4 (JIS)", 25.7, 36.4), ("B5 (JIS)", 18.2, 25.7),
         ("Envelope #10", 10.48, 24.13), ("Envelope DL", 11.0, 22.0)]

SPIN_CSS = f"""
QDoubleSpinBox#wf_spin {{ background: {C['tabs']}; color: {C['text']}; border: 1px solid {C['line']}; border-radius: 2px;
                         padding: 0 2px; font-size: 12px; }}
QDoubleSpinBox#wf_spin:hover, QDoubleSpinBox#wf_spin:focus {{ border-color: {C['hot']}; }}
QDoubleSpinBox#wf_spin::up-button, QDoubleSpinBox#wf_spin::down-button {{ width: 12px; border: none; background: {C['group']}; }}
"""


class Layout(Builder):
    def __init__(self, page):
        super().__init__(page)
        self.size_name, self.orient = "A4", "portrait"
        page.setStyleSheet(page.styleSheet() + SPIN_CSS)
        r = page.ribbon
        self._page_setup(r.group("Layout", "Page Setup"))
        self._paragraph(r.group("Layout", "Paragraph"))
        self._arrange(r.group("Layout", "Arrange"))
        for name in ("Page Setup", "Paragraph"):
            g = r.group("Layout", name)
            g.enable_launcher(True)
            g.launched.connect(lambda n: self.cmd("dialog", n))
        self.set_object_selected(False)

    # ---- makers
    def tall(self, key, tip, icon_name, text, width, menu=None, checkable=False):
        label = text + (" \u25be" if menu is not None else "")
        width = max(width, QFontMetrics(self.page.font()).horizontalAdvance(label) + 24)
        b = self.btn(key, tip, icon_name, big=True, checkable=checkable, label=label, size=(width, 66), menu=menu)
        if menu is None:
            b.clicked.connect((lambda on: self.cmd(key, on)) if checkable else (lambda: self.cmd(key)))
        return b

    def small(self, key, tip, icon_name, text, width, menu=None):
        label = " " + text + (" \u25be" if menu is not None else "")
        width = max(width, QFontMetrics(self.page.font()).horizontalAdvance(label) + 44)
        b = self.btn(key, tip, icon_name, text=label, size=(width, 22), menu=menu)
        b.setToolButtonStyle(__import__("PySide6.QtCore", fromlist=["Qt"]).Qt.ToolButtonTextBesideIcon)
        return b

    def checked_menu(self, items, current, command):
        """A menu of mutually exclusive checkable actions; items = (label, value)."""
        m = QMenu(self.page)
        grp = QActionGroup(m)
        grp.setExclusive(True)
        for label, value in items:
            a = m.addAction(label, lambda v=value: self.cmd(command, v))
            a.setCheckable(True)
            a.setChecked(value == current)
            grp.addAction(a)
        return m

    # ---- Page Setup
    def _page_setup(self, g):
        mm = QMenu(self.page)
        for name, t, b, l, r_, mir in MARGINS:
            side = ("Inside %.2f cm  Outside %.2f cm" % (l, r_)) if mir else ("Left %.2f cm  Right %.2f cm" % (l, r_))
            mm.addAction(f"{name}      Top {t:.2f} cm  Bottom {b:.2f} cm  {side}",
                         lambda v=dict(top=t, bottom=b, left=l, right=r_, mirrored=mir): self.cmd("margins", v))
        mm.addSeparator()
        mm.addAction("Custom Margins…", lambda: self.cmd("margins_custom"))
        g.body.addWidget(self.tall("margins", "Margins — the blank space around the page edges", "margins", "Margins", 62, mm))
        self.orient_menu = self.checked_menu([("Portrait", "portrait"), ("Landscape", "landscape")], self.orient, "orientation")
        g.body.addWidget(self.tall("orientation", "Orientation — portrait or landscape", "orientation", "Orientation", 76, self.orient_menu))
        sm = QMenu(self.page)
        self.size_group = QActionGroup(sm)
        self.size_actions = {}
        for name, w, h in SIZES:
            a = sm.addAction(f"{name}      {w:g} x {h:g} cm", lambda v=dict(name=name, w=w, h=h): self.cmd("paper_size", v))
            a.setCheckable(True)
            a.setChecked(name == self.size_name)
            self.size_group.addAction(a)
            self.size_actions[name] = a
        sm.addSeparator()
        sm.addAction("More Paper Sizes…", lambda: self.cmd("paper_more"))
        g.body.addWidget(self.tall("size", "Size — the paper size", "pagesize", "Size", 52, sm))
        cm = QMenu(self.page)
        for label, v in (("One", "one"), ("Two", "two"), ("Three", "three"), ("Left", "left"), ("Right", "right")):
            cm.addAction(label, lambda v=v: self.cmd("columns", v))
        cm.addSeparator()
        cm.addAction("More Columns…", lambda: self.cmd("columns_more"))
        g.body.addWidget(self.tall("columns", "Columns — split text into columns", "columns", "Columns", 62, cm))
        bm = QMenu(self.page)
        bm.addSection("Page Breaks")
        for label, v in (("Page", "page"), ("Column", "column"), ("Text Wrapping", "wrap")):
            bm.addAction(label, lambda v=v: self.cmd("break", v))
        bm.addSection("Section Breaks")
        for label, v in (("Next Page", "next"), ("Continuous", "continuous"), ("Even Page", "even"), ("Odd Page", "odd")):
            bm.addAction(label, lambda v=v: self.cmd("break", v))
        lm = self.menu([("None", "line_numbers", None), ("Continuous", "line_numbers", "continuous"),
                        ("Restart Each Page", "line_numbers", "page"), ("Restart Each Section", "line_numbers", "section"),
                        ("Suppress for Current Paragraph", "line_numbers", "suppress"), None,
                        ("Line Numbering Options…", "dialog", "Line Numbers")])
        hm = self.menu([("None", "hyphenation", None), ("Automatic", "hyphenation", "auto"), ("Manual", "hyphenation", "manual"), None,
                        ("Hyphenation Options…", "dialog", "Hyphenation")])
        self.stack(g, [self.small("breaks", "Breaks — page, column and section breaks", "breaks", "Breaks", 124, bm)],
                   [self.small("line_numbers", "Line Numbers — number each line in the margin", "linenumbers", "Line Numbers", 124, lm)],
                   [self.small("hyphenation", "Hyphenation — break long words at line ends", "hyphen", "Hyphenation", 124, hm)])

    def set_page_setup(self, size_name=None, orientation=None):
        """Show the page setup of the document (the engine calls this)."""
        if size_name in self.size_actions:
            self.size_name = size_name
            self.size_actions[size_name].setChecked(True)
        elif size_name == "":                                  # a custom size: none of the listed papers
            self.size_group.setExclusive(False)
            for a in self.size_actions.values():
                a.setChecked(False)
            self.size_group.setExclusive(True)
        if orientation:
            self.orient = orientation
            for a in self.orient_menu.actions():
                a.setChecked(a.text().lower() == orientation)

    # ---- Paragraph
    def _paragraph(self, g):
        from PySide6.QtCore import Qt
        self.spins = {}
        col = __import__("PySide6.QtWidgets", fromlist=["QGridLayout"]).QGridLayout()
        col.setHorizontalSpacing(4)
        col.setVerticalSpacing(2)
        col.setContentsMargins(0, 2, 0, 0)
        rows = [("indent_left", "Left:", " cm", 0.25, -55.0, 55.0, 2, 0), ("indent_right", "Right:", " cm", 0.25, -55.0, 55.0, 2, 1),
                ("space_before", "Before:", " pt", 6.0, 0.0, 1584.0, 0, 2), ("space_after", "After:", " pt", 6.0, 0.0, 1584.0, 0, 3)]
        titles = {0: "Indent", 2: "Spacing"}
        for key, label, suffix, step, lo, hi, dec, _ in rows:
            pass
        grid = col
        for c, title in ((0, "Indent"), (3, "Spacing")):
            t = QLabel(title)
            t.setStyleSheet(f"color:{C['text']};font-size:12px;")
            grid.addWidget(t, 0, c, 1, 3)
        for i, (key, label, suffix, step, lo, hi, dec, _) in enumerate(rows):
            r_, c = 1 + i % 2, 0 if i < 2 else 3
            lab = QLabel(label)
            lab.setStyleSheet(f"color:{C['sub']};font-size:11px;")
            sp = QDoubleSpinBox()
            sp.setObjectName("wf_spin")
            sp.setRange(lo, hi)
            sp.setSingleStep(step)
            sp.setDecimals(dec if dec else 0)
            sp.setSuffix(suffix)
            sp.setFixedSize(76, 22)
            sp.setToolTip({"indent_left": "Indent Left", "indent_right": "Indent Right", "space_before": "Spacing Before",
                           "space_after": "Spacing After"}[key])
            sp.valueChanged.connect(lambda v, k=key: self.cmd(k, v))
            self.spins[key] = sp
            self.w[key] = sp
            grid.addWidget(lab, r_, c)
            grid.addWidget(sp, r_, c + 1)
        grid.setColumnMinimumWidth(2, 10)
        grid.setRowStretch(3, 1)
        g.body.addLayout(grid)

    def set_paragraph(self, left=None, right=None, before=None, after=None):
        """Show the indent / spacing of the paragraph at the cursor without announcing a change."""
        for key, val in (("indent_left", left), ("indent_right", right), ("space_before", before), ("space_after", after)):
            if val is not None:
                sp = self.spins[key]
                sp.blockSignals(True)
                sp.setValue(val)
                sp.blockSignals(False)

    # ---- Arrange
    def _arrange(self, g):
        grid = [("TL", "Top Left"), ("TC", "Top Center"), ("TR", "Top Right"), ("ML", "Middle Left"), ("MC", "Middle Center"),
                ("MR", "Middle Right"), ("BL", "Bottom Left"), ("BC", "Bottom Center"), ("BR", "Bottom Right")]
        pos = QMenu(self.page)
        pos.addAction("In Line with Text", lambda: self.cmd("position", "inline"))
        pos.addSection("With Text Wrapping")
        for k, label in grid:
            pos.addAction(label, lambda k=k: self.cmd("position", k))
        pos.addSeparator()
        pos.addAction("More Layout Options…", lambda: self.cmd("dialog", "Layout"))
        wrap = self.menu([("In Line with Text", "wrap", "inline"), ("Square", "wrap", "square"), ("Tight", "wrap", "tight"),
                          ("Through", "wrap", "through"), ("Top and Bottom", "wrap", "topbottom"), ("Behind Text", "wrap", "behind"),
                          ("In Front of Text", "wrap", "front"), None, ("Edit Wrap Points", "wrap", "points"),
                          ("More Layout Options…", "dialog", "Layout")])
        fwd = self.menu([("Bring Forward", "bring", "forward"), ("Bring to Front", "bring", "front"),
                         ("Bring in Front of Text", "bring", "text")])
        bwd = self.menu([("Send Backward", "send", "backward"), ("Send to Back", "send", "back"), ("Send Behind Text", "send", "text")])
        self.arrange_keys = ["position", "wrap", "bring", "send", "align", "group", "rotate"]
        g.body.addWidget(self.tall("position", "Position — place the object on the page", "position", "Position", 56, pos))
        g.body.addWidget(self.tall("wrap", "Wrap Text — how text flows around the object", "wrap", "Wrap Text", 66, wrap))
        g.body.addWidget(self.tall("bring", "Bring Forward — move the object up in the stack", "forward", "Bring Forward", 84, fwd))
        g.body.addWidget(self.tall("send", "Send Backward — move the object down in the stack", "backward", "Send Backward", 90, bwd))
        g.body.addWidget(self.tall("selection_pane", "Selection Pane — list, rename, reorder or hide the objects", "selpane",
                                   "Selection Pane", 76, checkable=True))
        al = self.menu([("Align Left", "align", "left"), ("Align Center", "align", "center"), ("Align Right", "align", "right"), None,
                        ("Align Top", "align", "top"), ("Align Middle", "align", "middle"), ("Align Bottom", "align", "bottom"), None,
                        ("Distribute Horizontally", "distribute", "h"), ("Distribute Vertically", "distribute", "v"), None,
                        ("Align to Page", "align_to", "page"), ("Align to Margin", "align_to", "margin"), None,
                        ("Grid Settings…", "dialog", "Grid")])
        gm = self.menu([("Group", "group", "group"), ("Regroup", "group", "regroup"), ("Ungroup", "group", "ungroup")])
        rm = self.menu([("Rotate Right 90\u00b0", "rotate", 90), ("Rotate Left 90\u00b0", "rotate", -90), ("Flip Vertical", "flip", "v"),
                        ("Flip Horizontal", "flip", "h"), None, ("More Rotation Options…", "dialog", "Rotate")])
        grid_act = al.addAction("View Gridlines", lambda: None)
        grid_act.setCheckable(True)
        grid_act.toggled.connect(lambda on: self.cmd("gridlines", on))
        self.stack(g, [self.small("align", "Align — snap objects to the page, margins or each other", "align_objs", "Align", 84, al)],
                   [self.small("group", "Group — combine objects into one", "group", "Group", 84, gm)],
                   [self.small("rotate", "Rotate — turn or flip the object", "rotate", "Rotate", 84, rm)])

    def set_object_selected(self, on):
        """Word greys out the object commands until a picture, shape or text box is selected."""
        for k in self.arrange_keys:
            self.w[k].setEnabled(bool(on))
