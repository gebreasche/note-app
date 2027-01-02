"""The new Editor's frame, laid out like a word processor and drawn in dark green:

  title bar (quick access buttons, document name, search)  ->  tab row  ->  ribbon (groups)  ->  rulers + pages + scroll bar
  ->  status bar (page, words, proofing | view buttons, zoom)

This file is the frame only: it knows where everything sits and how the page, rulers, zoom and view modes behave.
What goes into each ribbon tab is filled in one tab at a time through `Ribbon.group(tab, name)`.
"""
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPen, QShortcut, QTextCursor
from PySide6.QtWidgets import (QAbstractButton, QApplication, QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QMenu, QPushButton, QScrollArea, QScrollBar, QSizePolicy, QSlider,
                               QStackedWidget, QToolButton, QVBoxLayout, QWidget)

C = dict(title="#0a2e1e", tabs="#0f3a27", ribbon="#154432", group="#1a5039", line="#26664a", text="#e8f5ee",
         sub="#9dc4b0", hot="#22d37e", hot_text="#04130b", work="#0d2419", ruler="#cfe6d9", ruler_out="#8fb5a1",
         ruler_ink="#1b3d2e", page="#ffffff", shadow="#06140d", status="#0a2e1e")

TABS = ["File", "Home", "Insert", "Draw", "Design", "Layout", "References", "Mailings", "Review", "View", "Developer", "Help", "PDF"]

# the group names of each tab, left to right, as a word processor lays them out
GROUPS = {
    "Home": ["Clipboard", "Font", "Paragraph", "Styles", "Editing", "Voice", "Sensitivity", "Editor"],
    "Insert": ["Pages", "Tables", "Illustrations", "Media", "Links", "Comments", "Header & Footer", "Text", "Symbols"],
    "Draw": ["Drawing Tools", "Stencils", "Edit", "Convert", "Insert", "Replay"],
    "Design": ["Document Formatting", "Page Background"],
    "Layout": ["Page Setup", "Paragraph", "Arrange"],
    "References": ["Table of Contents", "Footnotes", "Research", "Citations & Bibliography", "Captions", "Index", "Table of Authorities"],
    "Mailings": ["Create", "Start Mail Merge", "Write & Insert Fields", "Preview Results", "Finish"],
    "Review": ["Proofing", "Speech", "Accessibility", "Language", "Comments", "Tracking", "Changes", "Compare", "Protect", "Ink"],
    "View": ["Views", "Immersive", "Page Movement", "Show", "Zoom", "Window", "Macros", "SharePoint"],
    "Developer": ["Code", "Add-ins", "Controls", "Mapping", "Protect", "Templates"],
    "Help": ["Help"],
    "PDF": ["Create PDF", "Create and Share", "Review and Comment"],
}

CM_PX = 96 / 2.54                       # one centimetre at 100 %
A4 = (21.0, 29.7)                       # page size in cm
GAP = 14                                # grey space between pages, in px at 100 %


def style() -> str:
    return f"""
    QWidget#wf {{ background: {C['work']}; }}
    QFrame#wf_title {{ background: {C['title']}; }}
    QFrame#wf_title QLabel {{ background: transparent; color: {C['text']}; }}
    QFrame#wf_tabs {{ background: {C['tabs']}; }}
    QFrame#wf_ribbon {{ background: {C['ribbon']}; border-bottom: 1px solid {C['line']}; }}
    QFrame#wf_ribbon QLabel {{ background: transparent; color: {C['sub']}; font-size: 11px; }}
    QWidget#wf_rt, QWidget#wf_grp, QStackedWidget#wf_stack {{ background: transparent; }}
    QFrame#wf_status {{ background: {C['status']}; }}
    QFrame#wf_status QLabel {{ background: transparent; color: {C['sub']}; font-size: 11px; }}
    QToolButton#wf_q, QPushButton#wf_q {{ background: transparent; border: none; color: {C['text']}; padding: 3px 7px;
        font-size: 14px; border-radius: 3px; }}
    QToolButton#wf_q:hover, QPushButton#wf_q:hover {{ background: {C['group']}; }}
    QPushButton#wf_tab {{ background: transparent; border: none; color: {C['text']}; padding: 5px 11px; border-radius: 0; font-size: 12px; }}
    QPushButton#wf_tab:hover {{ background: {C['ribbon']}; }}
    QPushButton#wf_tab:checked {{ background: {C['ribbon']}; border-top: 2px solid {C['hot']}; color: {C['hot']}; font-weight: 700; }}
    QPushButton#wf_file {{ background: {C['hot']}; color: {C['hot_text']}; border: none; padding: 5px 16px; font-weight: 700; border-radius: 0; font-size: 12px; }}
    QPushButton#wf_file:hover {{ background: #43e898; }}
    QPushButton#wf_ctx {{ background: transparent; border: none; color: #f2c14e; padding: 5px 11px; font-size: 12px; border-radius: 0; }}
    QPushButton#wf_ctx:checked {{ background: {C['ribbon']}; border-top: 2px solid #f2c14e; font-weight: 700; }}
    QPushButton#wf_mode {{ background: transparent; border: none; color: {C['text']}; padding: 4px 9px; font-size: 12px; border-radius: 3px; }}
    QPushButton#wf_mode:hover {{ background: {C['ribbon']}; }}
    QToolButton#wf_launch {{ background: transparent; border: none; color: {C['sub']}; font-size: 11px; padding: 0 2px; }}
    QToolButton#wf_launch:hover {{ color: {C['hot']}; }}
    QToolButton#wf_collapse {{ background: transparent; border: 2px solid {C['hot']}; border-radius: 11px; color: {C['hot']}; font-size: 12px; font-weight: 700; padding: 0; }}
    QToolButton#wf_collapse:hover {{ border-color: {C['hot']}; color: {C['hot']}; }}
    QLineEdit#wf_search {{ background: {C['ribbon']}; border: 1px solid {C['line']}; border-radius: 3px; color: {C['text']}; padding: 3px 8px; font-size: 12px; }}
    QLineEdit#wf_search:focus {{ border-color: {C['hot']}; }}
    QPushButton#wf_view {{ background: transparent; border: none; color: {C['sub']}; padding: 2px 7px; font-size: 12px; border-radius: 2px; }}
    QPushButton#wf_view:hover {{ color: {C['text']}; }}
    QPushButton#wf_view:checked {{ background: {C['group']}; color: {C['hot']}; }}
    QToolButton#wf_zoom {{ background: transparent; border: none; color: {C['text']}; font-size: 14px; padding: 0 4px; }}
    QToolButton#wf_zoom:hover {{ color: {C['hot']}; }}
    QSlider#wf_slider::groove:horizontal {{ height: 2px; background: {C['line']}; }}
    QSlider#wf_slider::handle:horizontal {{ width: 8px; height: 14px; margin: -6px 0; background: {C['text']}; border-radius: 2px; }}
    QSlider#wf_slider::sub-page:horizontal {{ background: {C['hot']}; }}
    QScrollBar:vertical {{ background: {C['work']}; width: 14px; margin: 0; }}
    QScrollBar::handle:vertical {{ background: {C['line']}; min-height: 30px; border-radius: 4px; margin: 2px; }}
    QScrollBar::handle:vertical:hover {{ background: {C['hot']}; }}
    QScrollBar:horizontal {{ background: {C['work']}; height: 14px; }}
    QScrollBar::handle:horizontal {{ background: {C['line']}; min-width: 30px; border-radius: 4px; margin: 2px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
    QScrollArea {{ border: none; background: {C['work']}; }}
    QWidget#wf_back {{ background: {C['title']}; }}
    QWidget#wf_back QLabel {{ background: transparent; color: {C['text']}; }}
    QPushButton#wf_bk {{ background: transparent; border: none; color: {C['text']}; text-align: left; padding: 10px 22px; font-size: 14px; border-radius: 0; }}
    QPushButton#wf_bk:hover {{ background: {C['ribbon']}; }}
    QPushButton#wf_bk:checked {{ background: {C['ribbon']}; color: {C['hot']}; }}
    """


# ---------------------------------------------------------------- ribbon
GROUP_ICONS = {
    "Clipboard": "paste", "Font": "fontcolor", "Paragraph": "left", "Styles": "shading", "Editing": "find", "Voice": "mic",
    "Sensitivity": "shield", "Editor": "editor", "Pages": "cover", "Tables": "table", "Illustrations": "pictures", "Media": "video",
    "Links": "link", "Comments": "comment", "Header & Footer": "header", "Text": "textbox", "Symbols": "symbol",
    "Drawing Tools": "lasso", "Stencils": "ruler", "Edit": "bgformat", "Convert": "inkshape", "Insert": "canvas", "Replay": "replay",
    "Document Formatting": "themes", "Page Background": "pagecolor", "Page Setup": "margins", "Arrange": "position",
    "Table of Contents": "toc", "Footnotes": "footnote", "Research": "searchtool", "Citations & Bibliography": "citation",
    "Captions": "caption", "Index": "index", "Table of Authorities": "toa", "Create": "envelope", "Start Mail Merge": "startmerge",
    "Write & Insert Fields": "insertfield", "Preview Results": "previewresults", "Finish": "finishmerge", "Proofing": "editor",
    "Speech": "readaloud", "Accessibility": "accessibility", "Language": "language", "Tracking": "track", "Changes": "accept",
    "Compare": "compare", "Protect": "restrict", "Ink": "hideink",
}


class Group(QWidget):
    """One ribbon group: its buttons on top, its name below, and a launcher in the corner for the full dialog.

    When the window is too narrow the group collapses, as in Word, into one button (icon + name) that opens the group in a popup."""
    launched = Signal(str)

    def __init__(self, name):
        super().__init__()
        self.name = name
        self.collapsed = False
        self.setObjectName("wf_grp")
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.inner = QWidget()
        self.inner.setObjectName("wf_grp")
        outer.addWidget(self.inner)
        v = QVBoxLayout(self.inner)
        v.setContentsMargins(6, 4, 6, 2)
        v.setSpacing(1)
        self.body = QHBoxLayout()
        self.body.setSpacing(3)
        self.body.setContentsMargins(0, 0, 0, 0)
        v.addLayout(self.body, 1)
        foot = QHBoxLayout()
        foot.setContentsMargins(0, 0, 0, 0)
        lab = QLabel(name)
        lab.setAlignment(Qt.AlignCenter)
        foot.addWidget(lab, 1)
        self.launcher = QToolButton()
        self.launcher.setObjectName("wf_launch")
        self.launcher.setText("⌟")
        self.launcher.setCursor(Qt.PointingHandCursor)
        self.launcher.setToolTip(f"{name} settings")
        self.launcher.clicked.connect(lambda: self.launched.emit(name))
        self.launcher.setVisible(False)                   # shown once the group has a dialog to open
        foot.addWidget(self.launcher)
        v.addLayout(foot)
        self.inner.setMinimumWidth(78)
        self.button = None
        self.popup = None
        self._outer = outer

    def enable_launcher(self, on=True):
        self.launcher.setVisible(on)

    # ---- collapsing
    def _make_collapsed_parts(self):
        from .word_icons import icon
        b = QToolButton()
        b.setObjectName("wf_btn")
        b.setCursor(Qt.PointingHandCursor)
        b.setIcon(icon(GROUP_ICONS.get(self.name, "group"), 32))
        b.setIconSize(QSize(32, 32))
        b.setText(self.name + " \u25be")
        b.setToolTip(f"{self.name} — click to open the group")
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        b.setFixedHeight(Ribbon.HEIGHT - 14)
        b.setMinimumWidth(66)
        b.clicked.connect(self._open_popup)
        self.button = b
        pop = QFrame(self, Qt.Popup)
        pop.setObjectName("wf_pop")
        pop.setStyleSheet(f"QFrame#wf_pop{{background:{C['ribbon']};border:1px solid {C['line']};}}")
        QHBoxLayout(pop).setContentsMargins(2, 2, 2, 2)
        self.popup = pop

    def set_collapsed(self, on):
        if on == self.collapsed:
            return
        if self.button is None:
            self._make_collapsed_parts()
        self.collapsed = on
        if on:
            self._outer.removeWidget(self.inner)
            self.popup.layout().addWidget(self.inner)
            self.inner.show()
            self._outer.addWidget(self.button)
            self.button.show()
        else:
            self.popup.hide()
            self._outer.removeWidget(self.button)
            self.button.hide()
            self.popup.layout().removeWidget(self.inner)
            self._outer.addWidget(self.inner)
            self.inner.show()
        self._outer.invalidate()
        self._outer.activate()
        self.updateGeometry()

    def _open_popup(self):
        pop = self.popup
        pop.adjustSize()
        pop.move(self.mapToGlobal(self.rect().bottomLeft()))
        pop.show()


class RibbonTab(QWidget):
    def __init__(self, names):
        super().__init__()
        self.groups = {}
        self.setObjectName("wf_rt")
        h = QHBoxLayout(self)
        h.setContentsMargins(4, 0, 4, 0)
        h.setSpacing(0)
        self.seps = []
        for i, n in enumerate(names):
            g = Group(n)
            self.groups[n] = g
            h.addWidget(g)
            if i < len(names) - 1:
                sep = QFrame()
                sep.setFixedWidth(1)
                sep.setStyleSheet(f"background:{C['line']};")
                h.addWidget(sep)
                self.seps.append(sep)
        h.addStretch(1)
        self._fitting = False

    def fit(self, avail=None):
        """Collapse groups from the right, one at a time, until the tab fits the width (and open them again when there is room)."""
        if self._fitting:
            return
        self._fitting = True
        try:
            avail = (self.width() if avail is None else avail) - 8 - 30          # margins and the collapse arrow
            groups = list(self.groups.values())
            for g in groups:
                g.set_collapsed(False)
            need = sum(g.sizeHint().width() for g in groups) + len(self.seps)
            for g in reversed(groups):
                if need <= avail:
                    break
                before = g.sizeHint().width()
                g.set_collapsed(True)
                need -= before - g.sizeHint().width()
        finally:
            self._fitting = False

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit()

    def showEvent(self, e):
        super().showEvent(e)
        self.fit()


class Ribbon(QFrame):
    """The button bar under the tabs: one stacked page per tab, 'collapse' arrow in the corner."""
    collapse_requested = Signal()

    HEIGHT = 96

    def __init__(self):
        super().__init__()
        self.setObjectName("wf_ribbon")
        self.pages = {}
        self.stack = QStackedWidget()
        self.stack.setObjectName("wf_stack")
        v = QHBoxLayout(self)
        v.setContentsMargins(0, 0, 4, 0)
        v.addWidget(self.stack, 1)
        col = QVBoxLayout()
        col.addStretch(1)
        self.arrow = QToolButton()
        self.arrow.setObjectName("wf_collapse")
        self.arrow.setText("^")
        self.arrow.setFixedSize(22, 22)
        self.arrow.setToolTip("Collapse the Ribbon (Ctrl+F1)")
        self.arrow.setCursor(Qt.PointingHandCursor)
        self.arrow.clicked.connect(self.collapse_requested)
        col.addWidget(self.arrow)
        v.addLayout(col)
        self.setFixedHeight(self.HEIGHT)

    def add_tab(self, key, group_names):
        t = RibbonTab(group_names)
        self.pages[key] = t
        self.stack.addWidget(t)
        return t

    def show_tab(self, key):
        if key in self.pages:
            self.stack.setCurrentWidget(self.pages[key])

    def group(self, tab, name) -> Group:
        return self.pages[tab].groups[name]


# ---------------------------------------------------------------- rulers
class Ruler(QWidget):
    """Horizontal or vertical ruler in centimetres. Shows the page's width/height, the margins as darker ends, and follows
    scrolling and zoom. `pages` is a list of (start px, length px) in screen pixels along the ruler's direction."""
    margins_changed = Signal(float, float)         # new left/top and right/bottom margin in cm (set by dragging)
    indent_changed = Signal(str, float)            # "first" | "hanging" | "left" | "right", position in cm from the text edge
    indent_done = Signal()
    tabs_changed = Signal(list)                    # tab stops in cm from the left text edge

    def __init__(self, horizontal):
        super().__init__()
        self.h = horizontal
        self.pages = []
        self.zoom = 1.0
        self.margin = (2.54, 2.54)
        self.size_cm = A4[0] if horizontal else A4[1]
        self._drag = None
        self.indents = None                        # (first line, left, right) in cm for the paragraph under the cursor
        self.tabs = []
        self.setFixedHeight(22) if horizontal else self.setFixedWidth(22)
        self.setMouseTracking(True)

    def set_indents(self, indents, tabs=()):
        self.indents, self.tabs = indents, list(tabs)
        self.update()

    def set_state(self, pages, zoom, margin_cm):
        self.pages, self.zoom, self.margin = pages, zoom, margin_cm
        self.update()

    def _px(self, cm):
        return cm * CM_PX * self.zoom

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(C["ruler_out"]))
        length = self.width() if self.h else self.height()
        f = QFont(self.font())
        f.setPixelSize(9)
        p.setFont(f)
        for start, span in self.pages:
            if start + span < 0 or start > length:
                continue
            ml, mr = self._px(self.margin[0]), self._px(self.margin[1])
            r = (QRectF(start, 0, span, self.height()) if self.h else QRectF(0, start, self.width(), span))
            p.fillRect(r, QColor(C["ruler_out"]))
            inner = (QRectF(start + ml, 0, span - ml - mr, self.height()) if self.h
                     else QRectF(0, start + ml, self.width(), span - ml - mr))
            p.fillRect(inner, QColor(C["ruler"]))
            p.setPen(QPen(QColor(C["ruler_ink"]), 1))
            m0 = self.margin[0]
            for j in range(-int(m0 * 2), int((self.size_cm - m0) * 2) + 1):      # a tick every half centimetre from the margin
                rel = j / 2.0
                pos = start + self._px(m0 + rel)
                if not (0 <= pos <= length):
                    continue
                big = j % 2 == 0
                if self.h:
                    p.drawLine(QPointF(pos, 11 if big else 13), QPointF(pos, 15 if big else 14))
                else:
                    p.drawLine(QPointF(11 if big else 13, pos), QPointF(15 if big else 14, pos))
                if big and j != 0 and self._px(1) > 22:
                    t = str(abs(j) // 2)
                    if self.h:
                        p.drawText(QRectF(pos - 8, 0, 16, 11), Qt.AlignCenter, t)
                    else:
                        p.drawText(QRectF(0, pos - 8, 11, 16), Qt.AlignCenter, t)
            # margin handles
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(C["hot"]))
            for x in (start + ml, start + span - mr):
                if self.h:
                    p.drawRect(QRectF(x - 1, 2, 2, self.height() - 4))
                else:
                    p.drawRect(QRectF(2, x - 1, self.width() - 4, 2))
            if self.h and self.indents is not None:
                self._paint_indents(p, start, span, ml, mr)
        p.end()

    def _marks(self, start, span):
        """x of the first-line, hanging/left and right markers on the page starting at `start`."""
        ml, mr = self._px(self.margin[0]), self._px(self.margin[1])
        first, left, right = self.indents
        return start + ml + self._px(first), start + ml + self._px(left), start + span - mr - self._px(right)

    def _paint_indents(self, p, start, span, ml, mr):
        fx, lx, rx = self._marks(start, span)
        p.setPen(QPen(QColor(C["ruler_ink"]), 1))
        p.setBrush(QColor("#ffffff"))
        p.drawPolygon([QPointF(fx - 4, 1), QPointF(fx + 4, 1), QPointF(fx, 8)])             # first line: points down
        p.drawPolygon([QPointF(lx - 4, 15), QPointF(lx + 4, 15), QPointF(lx, 9)])           # hanging: points up
        p.drawRect(QRectF(lx - 4, 16, 8, 4))                                                # left indent box
        p.drawPolygon([QPointF(rx - 4, 15), QPointF(rx + 4, 15), QPointF(rx, 9)])           # right indent
        p.setPen(QPen(QColor(C["ruler_ink"]), 2))
        for t in self.tabs:
            x = start + ml + self._px(t)
            p.drawLine(QPointF(x, 12), QPointF(x, 19))
            p.drawLine(QPointF(x, 19), QPointF(x + 4, 19))

    def _hit(self, pos):
        v = pos.x() if self.h else pos.y()
        for i, (start, span) in enumerate(self.pages):
            ml, mr = self._px(self.margin[0]), self._px(self.margin[1])
            if abs(v - (start + ml)) <= 3:
                return i, 0, start, span
            if abs(v - (start + span - mr)) <= 3:
                return i, 1, start, span
        return None

    def _hit_indent(self, pos):
        if not self.h or self.indents is None:
            return None
        y = pos.y()
        for i, (start, span) in enumerate(self.pages):
            fx, lx, rx = self._marks(start, span)
            for name, x in (("first", fx), ("left", lx), ("hanging", lx), ("right", rx)):
                ok_y = {"first": y < 9, "hanging": 9 <= y < 16, "left": y >= 16, "right": y >= 9}[name]
                if ok_y and abs(pos.x() - x) <= 5:
                    return name, start, span
        return None

    def _hit_tab(self, pos):
        for start, span in self.pages:
            for k, t in enumerate(self.tabs):
                if abs(pos.x() - (start + self._px(self.margin[0] + t))) <= 4 and pos.y() >= 10:
                    return k
        return None

    def mousePressEvent(self, e):
        self._tab_drag = None
        hit = self._hit_indent(e.position())
        if hit is not None:
            self._drag = ("indent",) + hit
            return
        k = self._hit_tab(e.position())
        if k is not None:
            self._drag = ("tab", k)
            return
        self._drag = self._hit(e.position())
        if self._drag is None and self.h and self.indents is not None and e.position().y() >= 9:      # a click on the ruler adds a tab stop
            for start, span in self.pages:
                if start <= e.position().x() <= start + span:
                    cm = round((e.position().x() - start) / (CM_PX * self.zoom) - self.margin[0], 2)
                    if 0 < cm < self.size_cm - self.margin[0] - self.margin[1]:
                        self.tabs = sorted(set(self.tabs + [cm]))
                        self.tabs_changed.emit(list(self.tabs))
                        self.update()
                    break

    def mouseDoubleClickEvent(self, e):
        k = self._hit_tab(e.position())
        if k is not None:
            del self.tabs[k]
            self.tabs_changed.emit(list(self.tabs))
            self.update()

    def mouseMoveEvent(self, e):
        if self._drag is None:
            self.setCursor(Qt.SizeHorCursor if self.h and (self._hit(e.position()) or self._hit_indent(e.position()) or
                                                            self._hit_tab(e.position()) is not None) else
                           Qt.SizeVerCursor if (not self.h) and self._hit(e.position()) else Qt.ArrowCursor)
            return
        if self._drag[0] == "indent":
            _t, name, start, span = self._drag
            cm = (e.position().x() - start) / (CM_PX * self.zoom) - self.margin[0]
            if name == "right":
                cm = (start + span - self._px(self.margin[1]) - e.position().x()) / (CM_PX * self.zoom)
            cm = round(cm * 20) / 20.0                                    # steps of 0.05 cm
            width = self.size_cm - self.margin[0] - self.margin[1]
            cm = max(-self.margin[0] if name != "right" else 0.0, min(cm, width - 1.0))
            self.indent_changed.emit(name, cm)
            return
        if self._drag[0] == "tab":
            k = self._drag[1]
            if k < len(self.tabs):
                if not (0 <= e.position().y() <= self.height()):          # pulled off the ruler: removed
                    del self.tabs[k]
                    self._drag = None
                    self.tabs_changed.emit(list(self.tabs))
                    self.update()
            return
        _i, side, start, span = self._drag
        v = e.position().x() if self.h else e.position().y()
        cm = (v - start) / (CM_PX * self.zoom)
        lo, hi = self.margin
        if side == 0:
            lo = max(0.0, min(cm, self.size_cm - hi - 2.0))
        else:
            hi = max(0.0, min(self.size_cm - cm, self.size_cm - lo - 2.0))
        self.margin = (round(lo, 2), round(hi, 2))
        self.update()
        self.margins_changed.emit(*self.margin)

    def mouseReleaseEvent(self, _e):
        if self._drag is not None and self._drag[0] == "indent":
            self.indent_done.emit()
        self._drag = None


# ---------------------------------------------------------------- page area
class PageCanvas(QWidget):
    """The grey workspace with the white pages stacked down it. Pages are blank for now; text comes next."""
    layout_changed = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("wf_canvas")
        self.zoom = 1.0
        self.pages = 2
        self.size_cm = A4
        self.mode = "print"
        self.margins_cm = (2.54, 2.54, 2.54, 2.54)       # left, right, top, bottom
        self.setMouseTracking(True)
        self._fit()

    def page_px(self):
        return self.size_cm[0] * CM_PX * self.zoom, self.size_cm[1] * CM_PX * self.zoom

    def page_left(self):
        w, _ = self.page_px()
        return max(20.0, (self.width() - w) / 2)

    def page_top(self, i):
        _, h = self.page_px()
        gap = 0 if self.mode == "web" else GAP * max(0.6, min(self.zoom, 1.5))
        return 16 + i * (h + gap)

    def _fit(self):
        w, h = self.page_px()
        self.setMinimumSize(int(w + 40), int(self.page_top(self.pages - 1) + h + 24))
        self.update()
        self.layout_changed.emit()

    def set_zoom(self, z):
        self.zoom = max(0.1, min(5.0, z))
        self._fit()

    def set_mode(self, m):
        self.mode = m
        self._fit()

    def set_pages(self, n):
        self.pages = max(1, n)
        self._fit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.layout_changed.emit()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(ev.rect(), QColor(C["work"]))
        w, h = self.page_px()
        x = self.page_left()
        for i in range(self.pages):
            y = self.page_top(i)
            if y > ev.rect().bottom() or y + h < ev.rect().top():
                continue
            if self.mode != "web":
                p.fillRect(QRectF(x + 3, y + 3, w, h), QColor(C["shadow"]))
            p.fillRect(QRectF(x, y, w, h), QColor(C["page"]))
            self.paint_page(p, i, x, y, w, h)
        p.end()

    def paint_page(self, p, i, x, y, w, h):
        """What goes on page i (the text engine draws here)."""


    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.zoom_by(1.1 if e.angleDelta().y() > 0 else 1 / 1.1)
            e.accept()
        else:
            super().wheelEvent(e)

    zoom_wheel = Signal(float)

    def zoom_by(self, f):
        self.zoom_wheel.emit(f)


# ---------------------------------------------------------------- the page (title bar to status bar)
class WordEditorPage(QWidget):
    """The whole Editor screen. `win` is the main window (used to bring back the app's side menu)."""
    page_changed = Signal(int)
    view_changed = Signal(str)                     # print | read | web | focus (the View tab follows it)
    command = Signal(str, object)                  # (what the ribbon asked for, its value) — the text engine listens
    name_changed = Signal(str)                     # the document's name, for the tab of the Editor's document bar

    def __init__(self, win=None):
        super().__init__()
        self.win = win
        self.host = None                             # the tab bar that holds this editor, when it has one
        self.setObjectName("wf")
        self.setStyleSheet(style())
        self.doc_name = "Document1"
        self.mode = "print"
        self._rulers_on = True
        self._collapsed = False
        self._temp_open = False
        self._display = "full"                       # full | tabs | auto
        self.tab_buttons = {}
        self.ctx_buttons = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_title())
        self.tab_row = self._build_tab_row()
        root.addWidget(self.tab_row)
        self.ribbon = Ribbon()
        for t in TABS[1:]:
            self.ribbon.add_tab(t, GROUPS[t])
        self.ribbon.collapse_requested.connect(self.toggle_ribbon)
        root.addWidget(self.ribbon)
        self.work = self._build_workspace()
        root.addWidget(self.work, 1)
        self.status = self._build_status()
        root.addWidget(self.status)
        self.backstage = None
        from .word_home import Home
        self.home = Home(self)
        from .word_insert import Insert
        self.insert = Insert(self)
        from .word_draw import Draw
        self.draw = Draw(self)
        from .word_design import Design
        self.design = Design(self)
        from .word_layout import Layout
        self.layout_tab = Layout(self)
        from .word_references import References
        self.references = References(self)
        from .word_mailings import Mailings
        self.mailings = Mailings(self)
        from .word_review import Review
        self.review = Review(self)
        from .word_view import View
        self.view_tab = View(self)
        from .word_developer import Developer
        self.developer = Developer(self)
        from .word_help import Help
        self.help_tab = Help(self)
        from .word_pdf import Pdf
        self.pdf_tab = Pdf(self)
        self._select("Home")
        self._update_all()
        QShortcut(QKeySequence("Ctrl+F1"), self, activated=self.toggle_ribbon)
        self.selected_word = ""                        # the text engine keeps this up to date (the word at the cursor)
        QShortcut(QKeySequence("F1"), self, activated=lambda: self.show_help("Help"))
        QShortcut(QKeySequence("Shift+F7"), self, activated=lambda: self.show_thesaurus(self.selected_word))
        self.command.connect(self._frame_command)
        QShortcut(QKeySequence("Esc"), self, activated=self._escape)

    # ---- title bar
    def _build_title(self):
        bar = QFrame()
        bar.setObjectName("wf_title")
        bar.setFixedHeight(30)
        h = QHBoxLayout(bar)
        h.setContentsMargins(6, 0, 6, 0)
        h.setSpacing(0)
        self.menu_btn = self._qbtn("≡", "Show the VidGrab menu", self._show_app_menu)
        h.addWidget(self.menu_btn)
        for txt, tip, fn in (("💾", "Save (Ctrl+S)", lambda: self.files.save()), ("↶", "Undo (Ctrl+Z)", lambda: self.canvas.undo()), ("↷", "Redo (Ctrl+Y)", lambda: self.canvas.redo())):
            h.addWidget(self._qbtn(txt, tip, fn))
        more = self._qbtn("▾", "Customize Quick Access Toolbar", lambda: None)
        h.addWidget(more)
        h.addStretch(1)
        self.title_lbl = QLabel()
        h.addWidget(self.title_lbl)
        h.addSpacing(18)
        self.search = QLineEdit()
        self.search.setObjectName("wf_search")
        self.search.setPlaceholderText("🔍  Search")
        self.search.setFixedWidth(280)
        h.addWidget(self.search)
        h.addStretch(1)
        self.disp_btn = self._qbtn("⊡", "Ribbon Display Options", None)
        menu = QMenu(self)
        for key, label in (("auto", "Auto-hide Ribbon"), ("tabs", "Show Tabs only"), ("full", "Show Tabs and Commands")):
            menu.addAction(label, lambda k=key: self.set_display(k))
        self.disp_btn.clicked.connect(lambda: menu.exec(self.disp_btn.mapToGlobal(self.disp_btn.rect().bottomLeft())))
        h.addWidget(self.disp_btn)
        return bar

    def _qbtn(self, text, tip, fn):
        b = QToolButton()
        b.setObjectName("wf_q")
        b.setText(text)
        b.setToolTip(tip)
        b.setCursor(Qt.PointingHandCursor)
        if fn:
            b.clicked.connect(lambda _=False: fn())
        return b

    # ---- tab row
    def _build_tab_row(self):
        bar = QFrame()
        bar.setObjectName("wf_tabs")
        bar.setFixedHeight(30)
        h = QHBoxLayout(bar)
        h.setContentsMargins(0, 0, 8, 0)
        h.setSpacing(0)
        self.tab_group = QButtonGroup(self)
        self.tab_group.setExclusive(True)
        for name in TABS:
            b = QPushButton(name)
            b.setObjectName("wf_file" if name == "File" else "wf_tab")
            b.setCheckable(name != "File")
            b.setCursor(Qt.PointingHandCursor)
            if name == "File":
                b.clicked.connect(self.open_backstage)
            else:
                self.tab_group.addButton(b)
                b.clicked.connect(lambda _=False, n=name: self._tab_clicked(n))
            self.tab_buttons[name] = b
            h.addWidget(b)
        self.ctx_slot = h.count()                    # contextual tabs appear here, after Help
        h.addStretch(1)
        self.share_btn = QPushButton("⇪  Share ▾")
        self.share_btn.setObjectName("wf_mode")
        sm = QMenu(self)
        for label in ("Send as PDF…", "Send as Word document…", "Copy file location"):
            sm.addAction(label)
        self.share_btn.clicked.connect(lambda: sm.exec(self.share_btn.mapToGlobal(self.share_btn.rect().bottomLeft())))
        self.comments_btn = QPushButton("💬  Comments")
        self.comments_btn.setObjectName("wf_mode")
        self.edit_btn = QPushButton("✎  Editing ▾")
        self.edit_btn.setObjectName("wf_mode")
        m = QMenu(self)
        for label in ("Editing", "Reviewing", "Viewing"):
            m.addAction(label, lambda l=label: self.set_editing_mode(l))
        self.edit_btn.clicked.connect(lambda: m.exec(self.edit_btn.mapToGlobal(self.edit_btn.rect().bottomLeft())))
        self.edit_mode = "Editing"
        h.addWidget(self.comments_btn)
        h.addWidget(self.edit_btn)
        h.addWidget(self.share_btn)
        self._tab_layout = h
        return bar

    def set_editing_mode(self, mode):
        self.edit_mode = mode
        self.edit_btn.setText({"Editing": "✎  Editing ▾", "Reviewing": "✎  Reviewing ▾", "Viewing": "👁  Viewing ▾"}[mode])

    # ---- tabs, collapse, contextual tabs
    def _select(self, name):
        self.tab_buttons[name].setChecked(True)
        self.ribbon.show_tab(name)
        self.current_tab = name

    def _tab_clicked(self, name):
        self._select(name)
        if self._collapsed or self._display != "full":
            self._temp_open = True
            self.ribbon.setVisible(True)

    def toggle_ribbon(self):
        self._collapsed = not self._collapsed
        self._temp_open = False
        self.ribbon.setVisible(not self._collapsed and self._display == "full")
        self.ribbon.arrow.setText("v" if self._collapsed else "^")

    def set_display(self, mode):
        self._display = mode
        self.tab_row.setVisible(mode != "auto")
        self._collapsed = mode != "full"
        self._temp_open = False
        self.ribbon.setVisible(mode == "full")

    def _escape(self):
        if self.backstage is not None and self.backstage.isVisible():
            self.close_backstage()
        elif self.mode in ("read", "focus"):
            self.set_view("print")

    def _page_clicked(self):
        if self._temp_open:                          # a ribbon opened by clicking a tab folds away again
            self._temp_open = False
            self.ribbon.setVisible(False)

    def add_contextual(self, key, label):
        """A tab that exists only while a picture/table/shape is selected: appended after Help in a different colour."""
        b = QPushButton(label)
        b.setObjectName("wf_ctx")
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        self.tab_group.addButton(b)
        b.clicked.connect(lambda _=False, k=key: self._tab_clicked_ctx(k))
        b.setVisible(False)
        self._tab_layout.insertWidget(self.ctx_slot + len(self.ctx_buttons), b)
        self.ctx_buttons[key] = b
        self.tab_buttons[key] = b
        self.ribbon.add_tab(key, [label])
        return self.ribbon.pages[key]

    def _tab_clicked_ctx(self, key):
        self._select(key)
        if self._collapsed:
            self._temp_open = True
            self.ribbon.setVisible(True)

    def show_contextual(self, key, on=True):
        b = self.ctx_buttons.get(key)
        if b is None:
            return
        b.setVisible(on)
        if not on and b.isChecked():
            self._select("Home")

    # ---- workspace
    def _build_workspace(self):
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(0)
        self.nav_pane = QFrame()                      # the left "Navigation" pane, switched on from View
        self.nav_pane.setFixedWidth(250)
        self.nav_pane.setStyleSheet(f"QFrame{{background:{C['ribbon']};}} QLabel{{background:transparent;color:{C['text']};font-weight:700;}}")
        self.nav_pane.setVisible(False)
        g.addWidget(self.nav_pane, 0, 0, 3, 1)
        self.hruler = Ruler(True)
        self.vruler = Ruler(False)
        self.corner = QFrame()
        self.corner.setFixedSize(18, 18)
        self.corner.setStyleSheet(f"background:{C['ruler_out']};")
        g.addWidget(self.corner, 0, 1)
        g.addWidget(self.hruler, 0, 2)
        g.addWidget(self.vruler, 1, 1)
        from .word_canvas import DocCanvas
        self.canvas = DocCanvas()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.canvas)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setFocusPolicy(Qt.StrongFocus)
        g.addWidget(self.scroll, 1, 2, 2, 1)
        from .word_thesaurus import ThesaurusPane
        self.thesaurus_pane = ThesaurusPane()
        self.thesaurus_pane.insert.connect(lambda w: self.command.emit("replace_word", w))
        g.addWidget(self.thesaurus_pane, 0, 3, 3, 1)
        from .word_help import HelpPane
        self.help_pane = HelpPane()
        g.addWidget(self.help_pane, 0, 3, 3, 1)         # shares the right-hand column with the Thesaurus pane
        from .word_review_pane import ReviewPane
        self.review_pane = ReviewPane(self.canvas)
        g.addWidget(self.review_pane, 0, 3, 3, 1)
        from .word_navpane import NavPane
        old = self.nav_pane
        self.nav_pane = NavPane(self.canvas)
        self.nav_pane.setVisible(False)
        g.replaceWidget(old, self.nav_pane)
        old.deleteLater()
        self.canvas.pane_requested.connect(self.show_review_pane)
        self.canvas.review_state.connect(self._review_state)
        self.canvas.tracking_off.connect(lambda: self.review.set_tracking(False))
        self.canvas.text_changed.connect(lambda: self.review_pane.isVisible() and self.review_pane.refresh())
        g.setRowStretch(1, 1)
        g.setColumnStretch(2, 1)
        self.canvas.layout_changed.connect(self._update_all)
        self.canvas.zoom_wheel.connect(lambda f: self.set_zoom(self.canvas.zoom * f))
        self.scroll.verticalScrollBar().valueChanged.connect(self._update_all)
        self.scroll.horizontalScrollBar().valueChanged.connect(self._update_all)
        self.hruler.margins_changed.connect(lambda lo, hi: self._margins(lo, hi, True))
        self.vruler.margins_changed.connect(lambda lo, hi: self._margins(lo, hi, False))
        from .word_file import FileOps
        self.files = FileOps(self)
        for key, fn in (("Ctrl+N", self.files.new), ("Ctrl+O", self.files.open_dialog), ("Ctrl+S", self.files.save),
                        ("F12", self.files.save_as), ("Ctrl+P", self.files.print_)):
            QShortcut(QKeySequence(key), self, activated=fn)
        self.canvas.on_press = self._page_clicked
        self.command.connect(self.canvas.do)
        self.canvas.format_changed.connect(self._show_format)
        self.canvas.notice.connect(self.flash)
        self.canvas.page_setup_changed.connect(self._show_page_setup)
        self.canvas.unhandled.connect(self._unhandled)
        self.hruler.indent_changed.connect(self.canvas.set_indent)
        self.hruler.indent_done.connect(self.canvas.indent_done)
        self.hruler.tabs_changed.connect(self.canvas.set_tabs)
        self.canvas.text_changed.connect(self._show_counts)
        self.canvas.selection_changed.connect(self._selection)
        self.canvas.format_painter_done.connect(lambda: self.home.w["painter"].setChecked(False))
        return w

    def _margins(self, lo, hi, horizontal):
        l, r, t, b = self.canvas.margins_cm
        self.canvas.set_margins((lo, hi, t, b) if horizontal else (l, r, lo, hi))

    def _show_page_setup(self):
        from .word_layout_actions import size_name
        c = self.canvas
        w, h = c.size_cm
        self.layout_tab.set_page_setup(size_name(w, h), "landscape" if w > h else "portrait")
        self._update_all()

    def _unhandled(self, name, value):
        what = (value if name in ("dialog", "break") and isinstance(value, str) else name).replace("_", " ")
        self.flash(f"“{what}” isn't available yet.")

    def _show_format(self):
        s = self.canvas.state()
        h = self.home
        h.set_font(s["font"])
        h.set_size(s["size"])
        h.set_toggles(bold=s["bold"], italic=s["italic"], underline=s["underline"], strike=s["strike"],
                      subscript=s["subscript"], superscript=s["superscript"])
        h.set_align(s["align"])
        h.show_style(s["style"])
        self.hruler.set_indents(self.canvas.indent_state(), self.canvas.tab_state())
        self.developer.set_control_selected(self.canvas.cc_at(self.canvas.cur.position()) is not None)
        left, right, before, after = self.canvas.para_spacing_state()
        self.layout_tab.set_paragraph(left, right, before, after)

    def _show_counts(self):
        c = self.canvas
        self.words_lbl.setText("%d word%s" % (c.words, "" if c.words == 1 else "s"))
        self._update_all()

    def _selection(self, text):
        w = text.split()
        if w:
            self.selected_word = w[0] if len(w) == 1 else ""
            self.words_lbl.setText("%d of %d words" % (len(w), self.canvas.words))
        else:
            c = QTextCursor(self.canvas.cur)
            c.select(QTextCursor.WordUnderCursor)
            self.selected_word = c.selectedText()
            self._show_counts()

    def _update_all(self, *_):
        c = self.canvas
        w, h = c.page_px()
        vx = c.page_left() - self.scroll.horizontalScrollBar().value()
        vy = self.scroll.verticalScrollBar().value()
        l, r, t, b = c.margins_cm
        self.hruler.size_cm, self.vruler.size_cm = c.size_cm
        self.hruler.set_state([(vx, w)], c.zoom, (l, r))
        self.vruler.set_state([(c.page_top(i) - vy, h) for i in range(c.pages)], c.zoom, (t, b))
        self.hruler.size_cm = c.size_cm[0]
        self.vruler.size_cm = c.size_cm[1]
        # which page is in the middle of the window
        mid = vy + self.scroll.viewport().height() / 2
        cur = 1
        for i in range(c.pages):
            if mid >= c.page_top(i):
                cur = i + 1
        if hasattr(self, "page_lbl"):
            self.page_lbl.setText(f"Page {cur} of {c.pages}")
        self.page_changed.emit(cur)

    # ---- status bar
    def _build_status(self):
        bar = QFrame()
        bar.setObjectName("wf_status")
        bar.setFixedHeight(24)
        h = QHBoxLayout(bar)
        h.setContentsMargins(10, 0, 8, 0)
        h.setSpacing(14)
        self.page_lbl = QLabel("Page 1 of 1")
        self.words_lbl = QLabel("0 words")
        self.proof_lbl = QLabel("✔ English (United States)")
        self.predict_lbl = QLabel("Text Predictions: Off")
        self.access_lbl = QLabel("♿ Accessibility: Good to go")
        for w in (self.page_lbl, self.words_lbl, self.proof_lbl, self.predict_lbl, self.access_lbl):
            h.addWidget(w)
        h.addStretch(1)
        self.view_group = QButtonGroup(self)
        self.view_btns = {}
        for key, label, tip in (("focus", "Focus", "Focus"), ("read", "▤", "Read Mode"), ("print", "▭", "Print Layout"), ("web", "🌐", "Web Layout")):
            b = QPushButton(label)
            b.setObjectName("wf_view")
            b.setToolTip(tip)
            b.setCheckable(key != "focus")
            b.setCursor(Qt.PointingHandCursor)
            if key != "focus":
                self.view_group.addButton(b)
            b.clicked.connect(lambda _=False, k=key: self.set_view(k))
            self.view_btns[key] = b
            h.addWidget(b)
        self.view_btns["print"].setChecked(True)
        minus = QToolButton()
        minus.setObjectName("wf_zoom")
        minus.setText("−")
        minus.clicked.connect(lambda: self.set_zoom(self.canvas.zoom - 0.1))
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setObjectName("wf_slider")
        self.slider.setRange(10, 500)
        self.slider.setValue(100)
        self.slider.setFixedWidth(120)
        self.slider.valueChanged.connect(lambda v: self.set_zoom(v / 100.0, from_slider=True))
        plus = QToolButton()
        plus.setObjectName("wf_zoom")
        plus.setText("+")
        plus.clicked.connect(lambda: self.set_zoom(self.canvas.zoom + 0.1))
        self.zoom_lbl = QLabel("100%")
        self.zoom_lbl.setFixedWidth(40)
        self.zoom_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        for w in (minus, self.slider, plus, self.zoom_lbl):
            h.addWidget(w)
        return bar

    # ---- zoom and views
    def set_zoom(self, z, from_slider=False):
        z = max(0.1, min(5.0, round(z, 2)))
        self.canvas.set_zoom(z)
        pct = int(round(z * 100))
        if not from_slider:
            self.slider.blockSignals(True)
            self.slider.setValue(pct)
            self.slider.blockSignals(False)
        self.zoom_lbl.setText(f"{pct}%")

    def set_view(self, mode):
        """print = pages with rulers; web = one continuous sheet; read = pages only, no ribbon/rulers; focus = nothing but the page."""
        self.mode = mode
        for k, b in self.view_btns.items():
            if k != "focus":
                b.setChecked(k == mode)
        bare = mode in ("read", "focus")
        self.title_bar_visible(not bare or mode == "read")
        self.tab_row.setVisible(not bare and self._display != "auto")
        self.ribbon.setVisible(not bare and not self._collapsed and self._display == "full")
        for r in (self.hruler, self.vruler, self.corner):
            r.setVisible(mode == "print" and self._rulers_on)
        self.status.setVisible(mode != "focus")
        self.canvas.set_mode("web" if mode == "web" else "print")
        self.view_changed.emit(mode)

    def show_rulers(self, on):
        self._rulers_on = bool(on)
        for r in (self.hruler, self.vruler, self.corner):
            r.setVisible(self.mode == "print" and self._rulers_on)

    def zoom_fit(self, kind):
        """Zoom so that 'page_width', 'one_page' or 'many_pages' (two side by side) fits the window; '100' resets."""
        c = self.canvas
        vw = max(100, self.scroll.viewport().width() - 40)
        vh = max(100, self.scroll.viewport().height() - 2 * GAP)
        pw, ph = c.size_cm[0] * CM_PX, c.size_cm[1] * CM_PX
        z = {"100": 1.0, "page_width": vw / pw, "one_page": min(vw / pw, vh / ph),
             "many_pages": min(vw / (2 * pw + 20), vh / ph)}[kind]
        self.set_zoom(z)

    def title_bar_visible(self, on):
        self.layout().itemAt(0).widget().setVisible(on)

    def _frame_command(self, name, value):
        if name == "thesaurus":
            self.show_thesaurus(self.selected_word)
        elif name == "help":
            self.show_help("Help")
        elif name == "show_training":
            self.show_help("Training")
        elif name == "whats_new":
            self.show_help("What's New")

    def show_review_pane(self, kind="comments", on=True):
        """Open (or close) the Comments / Reviewing list on the right."""
        if on:
            self.thesaurus_pane.setVisible(False)
            self.help_pane.setVisible(False)
            self.review_pane.open_kind(kind)
        self.review_pane.setVisible(on)

    def _review_state(self, notes, revs):
        self.review.set_comments_present(notes)
        self.review.set_changes_present(revs)

    def show_help(self, section="Help", on=True):
        """Open (or close) the Help pane on the right, on its Help, Training or What's New page."""
        if on:
            self.thesaurus_pane.setVisible(False)
            self.review_pane.setVisible(False)
            self.help_pane.open_section(section)
        self.help_pane.setVisible(on)

    def show_thesaurus(self, word="", on=True):
        """Open (or close) the Thesaurus pane on the right and look the word up."""
        if on:
            self.help_pane.setVisible(False)
            self.review_pane.setVisible(False)
        self.thesaurus_pane.setVisible(on)
        if on:
            self.thesaurus_pane.look_up(word)

    def show_navigation(self, on=True):
        self.nav_pane.setVisible(on)

    # ---- File (backstage) view
    def open_backstage(self):
        if self.backstage is None:
            self.backstage = self._build_backstage()
        self.backstage.setGeometry(0, self.tab_row.geometry().top(), self.width(), self.height() - self.tab_row.geometry().top())
        self.backstage.show()
        self.backstage.raise_()

    def close_backstage(self):
        if self.backstage is not None:
            self.backstage.hide()

    def _build_backstage(self):
        w = QWidget(self)
        w.setObjectName("wf_back")
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        side = QFrame()
        side.setFixedWidth(230)
        side.setStyleSheet(f"background:{C['tabs']};")
        v = QVBoxLayout(side)
        v.setContentsMargins(0, 8, 0, 8)
        v.setSpacing(0)
        back = QPushButton("←")
        back.setObjectName("wf_bk")
        back.setStyleSheet("font-size:20px;")
        back.clicked.connect(self.close_backstage)
        v.addWidget(back)
        self.backstage_stack = QStackedWidget()
        self.backstage_items = {}
        grp = QButtonGroup(w)
        for name in ("Info", "New", "Open", "Save", "Save As", "Print", "Export", "Close"):
            b = QPushButton(name)
            b.setObjectName("wf_bk")
            b.setCheckable(True)
            grp.addButton(b)
            if name in ("Info", "Open", "Print", "Export"):
                page = self.files.pane(name)
                self.backstage_stack.addWidget(page)
                self.backstage_items[name] = page
            else:
                page = None
            b.clicked.connect(lambda _=False, n=name, p=page: self._backstage_pick(n, p))
            v.addWidget(b)
            if name == "Info":
                b.setChecked(True)
        v.addStretch(1)
        h.addWidget(side)
        h.addWidget(self.backstage_stack, 1)
        return w

    def _backstage_pick(self, name, page):
        if self.files.activate(name):
            self.close_backstage()
        elif page is not None:
            self.backstage_stack.setCurrentWidget(page)

    def flash(self, text):
        """A short message at the bottom of the page area."""
        lbl = getattr(self, "_flash", None)
        if lbl is None:
            lbl = self._flash = QLabel(self)
            lbl.setStyleSheet(f"background:{C['hot']};color:white;padding:6px 14px;border-radius:4px;")
            self._flash_timer = QTimer(self)
            self._flash_timer.setSingleShot(True)
            self._flash_timer.timeout.connect(lbl.hide)
        lbl.setText(text)
        lbl.adjustSize()
        lbl.move(max(8, (self.width() - lbl.width()) // 2), self.height() - lbl.height() - 44)
        lbl.show()
        lbl.raise_()
        self._flash_timer.start(5000)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.backstage is not None and self.backstage.isVisible():
            self.open_backstage()

    # ---- the app's own side menu
    def _show_app_menu(self):
        if self.win is not None and hasattr(self.win, "toggle_side"):
            self.win.toggle_side()

    # ---- document name
    def set_document_name(self, name):
        self.doc_name = name or "Document1"
        self.title_lbl.setText(f"{self.doc_name} - Editor")
        self.name_changed.emit(self.doc_name)

    def add_files(self, paths):
        self.files.add_files(paths)

    def showEvent(self, e):
        super().showEvent(e)
        if self.win is not None and not getattr(self, "_recovery_asked", False):
            self._recovery_asked = True
            QTimer.singleShot(1500, self.files.offer_recovery)
        if not self.title_lbl.text():
            self.set_document_name(self.doc_name)
