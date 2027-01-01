"""The Draw tab of the new Editor: Drawing Tools (select, lasso, eraser, pens, Action Pen), Stencils, Edit, Convert, Insert, Replay.

Buttons announce `page.command(name, value)` like the other tabs. Tool choice: ("tool", id) where id is select | lasso |
eraser_stroke | eraser_point | action | pen1, pen2 …; each pen also announces ("pen", {id, kind, color, size, effect}).
"""
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QToolButton, QVBoxLayout, QWidget,
                               QWidgetAction)

from .word_frame import C
from .word_home import Builder
from .word_icons import EFFECTS, effect_css, icon, pen_icon

COLORS = ["#ffc000", "#ff6a00", "#ff0090", "#e81123", "#7a1fa2", "#b4009e", "#d6006f", "#00467f", "#0099da", "#2bc4ff",
          "#009639", "#6cc800", "#000000", "#333333", "#8a8f94", "#ffffff"]
THICK = {"pen": [0.25, 0.5, 1.0, 2.0, 3.5], "pencil": [0.5, 1.0, 2.0, 3.5, 5.0], "highlighter": [6.0, 10.0, 14.0, 20.0, 28.0]}
KIND_NAMES = {"pen": "Pen", "pencil": "Pencil", "highlighter": "Highlighter"}
LINES = [("None", None), ("Narrow", "narrow"), ("College", "college"), ("Wide", "wide"), ("Extra Wide", "xwide")]
GRIDS = [("Small", "small"), ("Medium", "medium"), ("Large", "large"), ("Extra Large", "xlarge")]


def swatch(color=None, effect=None, size=22, on=False):
    b = QToolButton()
    b.setFixedSize(size, size)
    b.setCursor(Qt.PointingHandCursor)
    fill = effect_css(effect) if effect else color
    b.setStyleSheet(f"QToolButton{{background:{fill};border:{'2px solid ' + C['hot'] if on else '1px solid ' + C['line']};}}"
                    f"QToolButton:hover{{border:2px solid {C['hot']};}}")
    b.setToolTip(effect or color)
    return b


class PenSlot(QToolButton):
    """One pen on the ribbon: click picks it; click it again and its colour / thickness panel opens."""

    def __init__(self, pid, kind, color, size_index=2):
        super().__init__()
        self.pid, self.kind, self.color, self.effect, self.size_index = pid, kind, color, None, size_index
        self._was = False
        self.setObjectName("wf_btn")
        self.setCheckable(True)
        self.setAutoRaise(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(34, 64)
        self.setIconSize(QSize(30, 30))
        self.refresh()

    @property
    def size(self):
        return THICK[self.kind][self.size_index]

    def info(self):
        return dict(id=self.pid, kind=self.kind, color=self.color, size=self.size, effect=self.effect)

    def refresh(self):
        self.setIcon(pen_icon(self.kind, self.color, self.effect, 30))
        self.setToolTip(f"{KIND_NAMES[self.kind]} — click again for colour and thickness")

    def mousePressEvent(self, e):
        self._was = self.isChecked()
        super().mousePressEvent(e)


class PenPanel(QWidget):
    """The drop-down of a pen: preview line, Thickness, Recent Colors, Colors, Effects."""

    def __init__(self, draw, slot):
        super().__init__()
        self.draw, self.slot = draw, slot
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 6, 8, 8)
        v.setSpacing(4)
        self.preview = QFrame()
        self.preview.setFixedHeight(26)
        self.preview.paintEvent = self._paint_preview
        v.addWidget(self.preview)
        v.addWidget(self._title("Thickness"))
        row = QHBoxLayout()
        row.setSpacing(4)
        minus = QToolButton()
        minus.setText("\u2212")
        minus.setToolTip("Thinner")
        minus.clicked.connect(lambda: self.set_thickness(self.slot.size_index - 1))
        plus = QToolButton()
        plus.setText("+")
        plus.setToolTip("Thicker")
        plus.clicked.connect(lambda: self.set_thickness(self.slot.size_index + 1))
        row.addWidget(minus)
        self.dots = []
        for i in range(5):
            d = QToolButton()
            d.setCheckable(True)
            d.setFixedSize(24, 24)
            d.setToolTip(f"{THICK[slot.kind][i]:g} pt")
            d.setText("\u25cf")
            f = d.font()
            f.setPixelSize(6 + i * 3)
            d.setFont(f)
            d.clicked.connect(lambda _=False, i=i: self.set_thickness(i))
            self.dots.append(d)
            row.addWidget(d)
        row.addWidget(plus)
        row.addStretch(1)
        v.addLayout(row)
        v.addWidget(self._title("Recent Colors"))
        v.addLayout(self._grid([(c, None) for c in draw.recent], 8))
        v.addWidget(self._title("Colors"))
        v.addLayout(self._grid([(c, None) for c in COLORS], 4))
        v.addWidget(self._title("Effects"))
        v.addLayout(self._grid([(None, n) for n in EFFECTS], 4))
        self.set_thickness(slot.size_index, announce=False)

    @staticmethod
    def _title(t):
        lab = QLabel(t)
        lab.setStyleSheet(f"font-weight:bold;color:{C['text']};padding-top:3px;")
        return lab

    def _grid(self, items, cols):
        g = QGridLayout()
        g.setSpacing(3)
        for i, (color, fx) in enumerate(items):
            if color and color.startswith("fx:"):
                color, fx = None, color[3:]
            b = swatch(color, fx, 24, on=(fx == self.slot.effect and fx) or (not fx and color == self.slot.color and not self.slot.effect))
            b.clicked.connect(lambda _=False, c=color, f=fx: self.pick(c, f))
            g.addWidget(b, i // cols, i % cols)
        return g

    def pick(self, color, effect):
        if effect:
            self.slot.effect = effect
            self.draw.remember("fx:" + effect)
        else:
            self.slot.color, self.slot.effect = color, None
            self.draw.remember(color)
        self.slot.refresh()
        self.preview.update()
        self.draw.cmd("pen", self.slot.info())

    def set_thickness(self, i, announce=True):
        i = max(0, min(4, i))
        self.slot.size_index = i
        for k, d in enumerate(self.dots):
            d.setChecked(k == i)
        self.preview.update()
        if announce:
            self.draw.cmd("pen", self.slot.info())

    def _paint_preview(self, _e):
        p = QPainter(self.preview)
        p.setRenderHint(QPainter.Antialiasing)
        w = max(1.0, min(14.0, self.slot.size * 1.6))
        pen = QPen(QColor(self.slot.color), w)
        pen.setCapStyle(Qt.RoundCap)
        if self.slot.effect:
            from PySide6.QtGui import QBrush, QLinearGradient
            g = QLinearGradient(0, 0, self.preview.width(), 0)
            st = EFFECTS[self.slot.effect]
            for i, c in enumerate(st):
                g.setColorAt(i / (len(st) - 1), QColor(c))
            pen = QPen(QBrush(g), w)
            pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        y = self.preview.height() / 2
        p.drawLine(QPointF(8, y), QPointF(self.preview.width() - 8, y))


class Draw(Builder):
    def __init__(self, page):
        super().__init__(page)
        self.recent = ["#000000", "#009639", "#2bc4ff", "fx:Galaxy"]
        self.tool = "select"
        self.pens = []
        self.tools = QButtonGroup(page)
        self.tools.setExclusive(True)
        r = page.ribbon
        self._tools(r.group("Draw", "Drawing Tools"))
        self._stencils(r.group("Draw", "Stencils"))
        self._edit(r.group("Draw", "Edit"))
        self._convert(r.group("Draw", "Convert"))
        self._insert(r.group("Draw", "Insert"))
        self._replay(r.group("Draw", "Replay"))

    def remember(self, color):
        if color in self.recent:
            self.recent.remove(color)
        self.recent.insert(0, color)
        del self.recent[8:]

    # ---- helpers
    def tool_button(self, key, tip, icon_name, tool, menu=None, size=(36, 64)):
        b = self.btn(key, tip, icon_name, checkable=True, size=size, menu=menu, split=menu is not None)
        b.setIconSize(QSize(28, 28))
        self.tools.addButton(b)
        b.clicked.connect(lambda: self.pick_tool(tool))
        return b

    def pick_tool(self, tool):
        self.tool = tool
        self.cmd("tool", tool)

    def tall(self, key, tip, icon_name, text, width, menu=None, checkable=False, command=None):
        label = text + (" \u25be" if menu is not None else "")
        width = max(width, QFontMetrics(self.page.font()).horizontalAdvance(label) + 24)
        b = self.btn(key, tip, icon_name, big=True, checkable=checkable, label=label.replace("&", "&&"), size=(width, 66), menu=menu)
        if menu is None:
            if checkable:
                b.clicked.connect(lambda on: self.cmd(command or key, on))
            else:
                b.clicked.connect(lambda: self.cmd(command or key))
        return b

    # ---- Drawing Tools
    def _tools(self, g):
        self.row = QHBoxLayout()
        self.row.setSpacing(2)
        self.row.setContentsMargins(0, 2, 0, 0)
        sel = self.tool_button("select_tool", "Select Objects — click, drag or resize ink, shapes and text", "select_tool", "select")
        lasso = self.tool_button("lasso", "Lasso Select — draw a loop around ink to move, recolour or delete it", "lasso", "lasso")
        er_menu = QMenu(self.page)
        ea = er_menu.addAction("Stroke Eraser", lambda: self._eraser("eraser_stroke"))
        sub = QMenu("Point Eraser", er_menu)
        for name, size in (("Small", "s"), ("Medium", "m"), ("Large", "l")):
            sub.addAction(name, lambda sz=size: self._eraser("eraser_point", sz))
        er_menu.addMenu(sub)
        eraser = self.tool_button("eraser", "Eraser — stroke eraser or point eraser", "eraser_tool", "eraser_stroke", er_menu)
        sel.setChecked(True)
        for b in (sel, lasso, eraser):
            self.row.addWidget(b)
        for kind, color in (("pen", "#000000"), ("pen", "#e81123"), ("pencil", "#8a8f94"), ("highlighter", "#ffe14d")):
            self.add_pen(kind, color)
        am = QMenu(self.page)
        self.track_action = am.addAction("Track Changes")
        self.track_action.setCheckable(True)
        self.track_action.toggled.connect(lambda on: self.cmd("track_changes", on))
        am.addAction("Ink Gesture Help", lambda: self.cmd("dialog", "Ink Gestures"))
        self.action_pen = self.tool_button("action_pen", "Action Pen — edit typed text with hand gestures (strike out, circle, caret…)",
                                           "actionpen", "action", am)
        self.row.addWidget(self.action_pen)
        add = QMenu(self.page)
        for kind in ("pencil", "pen", "highlighter"):
            add.addAction("Add " + KIND_NAMES[kind], lambda k=kind: self.add_pen(k, {"pen": "#2bc4ff", "pencil": "#8a8f94",
                                                                                      "highlighter": "#6cc800"}[k]))
        ab = self.btn("add_pen", "Add Pen — add a pencil, pen or highlighter slot", "addpen", text="Add Pen \u25be", size=(76, 64),
                      menu=add, big=True, label="Add Pen \u25be")
        self.row.addWidget(ab)
        self.row.addStretch(1)
        g.body.addLayout(self.row)

    def _eraser(self, tool, size=None):
        self.w["eraser"].setChecked(True)
        self.tool = tool
        self.cmd("tool", tool)
        if size:
            self.cmd("eraser_size", size)

    def add_pen(self, kind, color):
        if len(self.pens) >= 8:
            return None
        slot = PenSlot(f"pen{len(self.pens) + 1}", kind, color, 1 if kind != "highlighter" else 2)
        self.tools.addButton(slot)
        slot.clicked.connect(lambda _=False, s=slot: self._pen_clicked(s))
        self.pens.append(slot)
        # keep Action Pen and Add Pen at the right end
        idx = self.row.count() - 3 if hasattr(self, "action_pen") and self.row.indexOf(self.action_pen) >= 0 else self.row.count()
        self.row.insertWidget(idx if idx >= 0 else self.row.count(), slot)
        self.w[slot.pid] = slot
        return slot

    def _pen_clicked(self, slot):
        self.tool = slot.pid
        self.cmd("tool", slot.pid)
        self.cmd("pen", slot.info())
        if slot._was:
            self.open_panel(slot)

    def panel(self, slot):
        return PenPanel(self, slot)

    def open_panel(self, slot):
        m = QMenu(self.page)
        wa = QWidgetAction(m)
        wa.setDefaultWidget(self.panel(slot))
        m.addAction(wa)
        self._open = m
        m.popup(slot.mapToGlobal(slot.rect().bottomLeft()))

    # ---- Stencils / Edit / Convert / Insert / Replay
    def _stencils(self, g):
        g.body.addWidget(self.tall("ruler", "Ruler — a straight edge to draw straight lines and set angles", "ruler", "Ruler", 54,
                                   checkable=True))

    def _edit(self, g):
        m = QMenu(self.page)
        lines = QMenu("Rule Lines", m)
        for n, k in LINES:
            lines.addAction(n, lambda k=k: self.cmd("page_lines", k))
        grid = QMenu("Grid Lines", m)
        for n, k in GRIDS:
            grid.addAction(n, lambda k=k: self.cmd("page_grid", k))
        m.addMenu(lines)
        m.addMenu(grid)
        m.addSeparator()
        m.addAction("Page Color…", lambda: self.cmd("page_color_more"))
        m.addAction("Fill Effects…", lambda: self.cmd("fill_effects"))
        g.body.addWidget(self.tall("format_background", "Format Background — lined or grid paper and page colour", "bgformat",
                                   "Format Background", 112, m))

    def _convert(self, g):
        g.body.addWidget(self.tall("ink_to_shape", "Ink to Shape — turn hand-drawn shapes into clean ones", "inkshape", "Ink to Shape", 78,
                                   checkable=True))
        g.body.addWidget(self.tall("ink_to_math", "Ink to Math — turn handwriting into an equation", "inkmath", "Ink to Math", 74))

    def _insert(self, g):
        g.body.addWidget(self.tall("drawing_canvas", "Drawing Canvas — keep several strokes together as one object", "canvas",
                                   "Drawing Canvas", 96))

    def _replay(self, g):
        g.body.addWidget(self.tall("ink_replay", "Ink Replay — play the strokes back in order", "replay", "Ink Replay", 74))
