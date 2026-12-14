"""The 'Aa' pop-up: page colours (themes + custom) and e-book text style."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout)

from .reader_style import CUSTOM, FONTS, MARGINS, SPACING, THEMES, ReaderStyle


class AppearancePopup(QFrame):
    changed = Signal(bool)          # True when the e-book text rules changed (the book has to be re-laid out)

    def __init__(self, parent, style: ReaderStyle):
        super().__init__(parent, Qt.Popup)
        self.style = style
        self.setObjectName("apop")
        self.setStyleSheet("#apop{background:#13241b;border:1px solid #2f6b4a;border-radius:12px;} "
                           "#apop QLabel{color:#cfe8d8;} #apop QCheckBox{color:#cfe8d8;}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)
        lay.addWidget(self._title("Page colours"))
        grid = QGridLayout()
        grid.setSpacing(8)
        self.theme_btns = {}
        names = list(THEMES) + [CUSTOM]
        for k, name in enumerate(names):
            b = QPushButton("Aa")
            b.setFixedSize(84, 48)
            b.setToolTip(name)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, n=name: self._pick_theme(n))
            grid.addWidget(b, k // 3 * 2, k % 3)
            cap = QLabel(name)
            cap.setAlignment(Qt.AlignHCenter)
            grid.addWidget(cap, k // 3 * 2 + 1, k % 3)
            self.theme_btns[name] = b
        lay.addLayout(grid)
        row = QHBoxLayout()
        self.bg_btn = QPushButton("Page colour…")
        self.fg_btn = QPushButton("Text colour…")
        self.bg_btn.clicked.connect(lambda: self._pick_color("custom_bg", "Page colour"))
        self.fg_btn.clicked.connect(lambda: self._pick_color("custom_fg", "Text colour"))
        row.addWidget(self.bg_btn)
        row.addWidget(self.fg_btn)
        lay.addLayout(row)
        self.colour_note = QLabel("Dark themes recolour pictures too. “Paper” shows the page exactly as it is.")
        self.colour_note.setWordWrap(True)
        self.colour_note.setObjectName("sub")
        lay.addWidget(self.colour_note)

        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet("color:#2f6b4a;")
        lay.addWidget(sep)
        lay.addWidget(self._title("E-book text"))
        form = QGridLayout()
        form.setHorizontalSpacing(10)
        self.font_box, self.spacing_box, self.margin_box = QComboBox(), QComboBox(), QComboBox()
        self.font_box.addItems(list(FONTS))
        self.spacing_box.addItems(list(SPACING))
        self.margin_box.addItems(list(MARGINS))
        for r, (text, w) in enumerate((("Font", self.font_box), ("Line spacing", self.spacing_box),
                                       ("Side margins", self.margin_box))):
            form.addWidget(QLabel(text), r, 0)
            form.addWidget(w, r, 1)
        lay.addLayout(form)
        self.justify = QCheckBox("Justify text (straight right edge)")
        lay.addWidget(self.justify)
        self.text_note = QLabel("")
        self.text_note.setWordWrap(True)
        self.text_note.setObjectName("sub")
        lay.addWidget(self.text_note)
        reset = QPushButton("Reset to the book's own look")
        reset.clicked.connect(self._reset)
        lay.addWidget(reset)
        self.setFixedWidth(330)

        self.font_box.activated.connect(self._text_changed)
        self.spacing_box.activated.connect(self._text_changed)
        self.margin_box.activated.connect(self._text_changed)
        self.justify.clicked.connect(self._text_changed)
        self.sync(reflowable=True)

    @staticmethod
    def _title(text):
        l = QLabel(text)
        l.setStyleSheet("font-weight:700;color:#e8f5ee;")
        return l

    def sync(self, reflowable):
        """Show the current settings. The text options only apply to e-books."""
        st = self.style
        for name, b in self.theme_btns.items():
            colors = (st.custom_bg, st.custom_fg) if name == CUSTOM else THEMES[name]
            bg, fg = colors if colors else ("#FFFFFF", "#000000")
            on = st.theme == name
            b.setStyleSheet(f"QPushButton{{background:{bg};color:{fg};font-size:18px;font-weight:600;"
                            f"border:{'3px solid #22d17c' if on else '1px solid #555'};border-radius:10px;}}")
        custom = st.theme == CUSTOM
        self.bg_btn.setEnabled(custom)
        self.fg_btn.setEnabled(custom)
        for box, value in ((self.font_box, st.font), (self.spacing_box, st.spacing), (self.margin_box, st.margin)):
            box.setCurrentText(value)
        self.justify.setChecked(st.justify)
        for w in (self.font_box, self.spacing_box, self.margin_box, self.justify):
            w.setEnabled(reflowable)
        self.text_note.setText("" if reflowable else "These options are for e-books (EPUB, MOBI, FB2, TXT, HTML). "
                                                     "PDF pages keep their own layout.")

    def _pick_theme(self, name):
        self.style.theme = name
        self.sync(self.font_box.isEnabled())
        self.changed.emit(False)

    def _pick_color(self, attr, title):
        c = QColorDialog.getColor(QColor(getattr(self.style, attr)), self, title)
        if c.isValid():
            setattr(self.style, attr, c.name())
            self.sync(self.font_box.isEnabled())
            self.changed.emit(False)

    def _text_changed(self, *_):
        st = self.style
        st.font, st.spacing, st.margin = (self.font_box.currentText(), self.spacing_box.currentText(),
                                          self.margin_box.currentText())
        st.justify = self.justify.isChecked()
        self.changed.emit(True)

    def _reset(self):
        d = ReaderStyle()
        st = self.style
        st.theme, st.font, st.spacing, st.margin, st.justify = d.theme, d.font, d.spacing, d.margin, d.justify
        self.sync(self.font_box.isEnabled())
        self.changed.emit(True)
