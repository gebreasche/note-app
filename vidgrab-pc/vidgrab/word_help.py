"""The Help tab of the new Editor and its Help pane (F1): offline how-to topics, Training, and What's New.

Commands: help, contact_support, feedback, show_training, whats_new. Contact Support and Feedback are greyed out: this app is
not connected to a support service.
"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QTextBrowser, QToolButton,
                               QVBoxLayout)

from .word_frame import C
from .word_home import Builder

# (section, title, html)
TOPICS = [
    ("Help", "Getting started",
     "<p>The Editor looks and works like Word. The tabs along the top hold the commands; <b>File</b> opens the full-screen menu "
     "(New, Open, Save, Save As, Print, Export, Close).</p><p>Press <b>Ctrl+F1</b> to hide or show the ribbon, or use the small arrow at "
     "its right end. Press <b>Esc</b> to leave Read Mode or Focus.</p>"),
    ("Help", "Find a command",
     "<p>Type in the <b>Search</b> box in the title bar to find a command by name. Every button has a tooltip with its name and "
     "shortcut: hold the pointer over it.</p><p>Greyed-out buttons need something first (a selected picture, a connected recipient "
     "list, a tracked change) or are not available in this app; the tooltip says which.</p>"),
    ("Help", "Narrow windows",
     "<p>When the window is too narrow for a tab, its right-most groups shrink into one button each. Click the button to open the "
     "group in a small popup. Make the window wider and the groups open out again.</p>"),
    ("Help", "Views, rulers and zoom",
     "<p>On the <b>View</b> tab, <b>Read Mode</b>, <b>Print Layout</b> and <b>Web Layout</b> change how the pages are shown, "
     "<b>Focus</b> hides everything except the page, and <b>Ruler</b> and <b>Navigation Pane</b> show or hide those panels.</p>"
     "<p><b>Zoom</b> sets any size; <b>One Page</b>, <b>Multiple Pages</b> and <b>Page Width</b> fit the pages to the window. The "
     "slider in the status bar does the same.</p>"),
    ("Help", "Thesaurus",
     "<p>Select a word and press <b>Shift+F7</b> (or <b>Review &gt; Thesaurus</b>). The pane on the right lists meanings, words that "
     "mean the same, and opposites. Click a word for <i>Insert</i>, <i>Copy</i> or <i>Look Up</i>. It works offline, in English.</p>"),
    ("Help", "Keyboard shortcuts",
     "<table cellpadding=3><tr><td><b>Ctrl+B / I / U</b></td><td>Bold, italic, underline</td></tr>"
     "<tr><td><b>Ctrl+L / E / R / J</b></td><td>Align left, center, right, justify</td></tr>"
     "<tr><td><b>Ctrl+F / H</b></td><td>Find, replace</td></tr>"
     "<tr><td><b>Ctrl+Enter</b></td><td>Page break</td></tr>"
     "<tr><td><b>Alt+Ctrl+F / D</b></td><td>Insert footnote, endnote</td></tr>"
     "<tr><td><b>Ctrl+Shift+E</b></td><td>Track changes</td></tr>"
     "<tr><td><b>F7 / Shift+F7</b></td><td>Spelling, thesaurus</td></tr>"
     "<tr><td><b>F1</b></td><td>This Help pane</td></tr></table>"),
    ("Training", "Lesson 1: set up a page",
     "<ol><li>Open <b>Layout</b> &gt; <b>Size</b> and pick the paper (A4 is the default).</li>"
     "<li>Choose <b>Orientation</b> and <b>Margins</b>.</li><li>Use <b>Columns</b> if you want newspaper-style text.</li>"
     "<li>Add page numbers with <b>Insert &gt; Page Number</b>.</li></ol>"),
    ("Training", "Lesson 2: headings and a table of contents",
     "<ol><li>Give your chapter titles the <b>Heading 1</b> style on the <b>Home</b> tab (and <b>Heading 2</b> for sub-sections).</li>"
     "<li>Place the cursor where the contents should go.</li><li>Open <b>References &gt; Table of Contents</b> and pick a style.</li>"
     "<li>After editing, use <b>Update Table</b>.</li></ol>"),
    ("Training", "Lesson 3: review with others",
     "<ol><li>Turn on <b>Review &gt; Track Changes</b> before you edit.</li><li>Add remarks with <b>New Comment</b>.</li>"
     "<li>Use <b>Accept</b> and <b>Reject</b> to go through the changes one by one.</li>"
     "<li>Use <b>Compare</b> to see what changed between two versions.</li></ol>"),
    ("Training", "Lesson 4: a form letter to many people",
     "<ol><li><b>Mailings &gt; Start Mail Merge &gt; Letters</b>.</li><li><b>Select Recipients</b> and pick your list.</li>"
     "<li>Insert <b>Address Block</b>, <b>Greeting Line</b> and merge fields.</li><li><b>Preview Results</b>, then "
     "<b>Finish &amp; Merge</b>.</li></ol>"),
    ("What's New", "The new Editor",
     "<p>The Editor was rebuilt with the same layout as Word, in dark green: File, Home, Insert, Draw, Design, Layout, References, "
     "Mailings, Review, View, Developer, Help and PDF tabs, with a status bar, rulers and zoom.</p>"),
    ("What's New", "Offline thesaurus",
     "<p>Review &gt; Thesaurus now works without internet, using the Princeton WordNet word list.</p>"),
    ("What's New", "Ribbon fits any window",
     "<p>On a narrow window the groups shrink into popup buttons, as in Word, so nothing is cut off.</p>"),
    ("What's New", "Working view controls",
     "<p>Read Mode, Print Layout, Web Layout, Focus, the rulers, the Navigation Pane and all the zoom buttons act on the page.</p>"),
]
SECTIONS = ["Help", "Training", "What's New"]


class HelpPane(QFrame):
    closed = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("wf_help")
        self.setFixedWidth(320)
        self.setStyleSheet(f"""QFrame#wf_help{{background:{C['ribbon']};}}
            QLabel{{background:transparent;color:{C['text']};}}
            QLineEdit{{background:{C['tabs']};color:{C['text']};border:1px solid {C['line']};border-radius:2px;padding:3px;}}
            QListWidget{{background:{C['ribbon']};color:{C['text']};border:none;}}
            QListWidget::item{{padding:4px;}} QListWidget::item:selected{{background:{C['line']};}}
            QTextBrowser{{background:{C['work']};color:{C['text']};border:1px solid {C['line']};}}
            QToolButton{{background:transparent;color:{C['text']};border:none;padding:3px 8px;}}
            QToolButton:hover{{background:{C['group']};}} QToolButton:checked{{border-bottom:2px solid {C['hot']};}}""")
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 8, 8, 8)
        top = QHBoxLayout()
        title = QLabel("Help")
        title.setStyleSheet(f"font-weight:700;color:{C['text']};")
        top.addWidget(title, 1)
        x = QToolButton()
        x.setText("\u2715")
        x.setToolTip("Close")
        x.clicked.connect(lambda: (self.setVisible(False), self.closed.emit()))
        top.addWidget(x)
        v.addLayout(top)
        self.box = QLineEdit()
        self.box.setPlaceholderText("Search for help")
        self.box.textChanged.connect(lambda _t: self._fill())
        v.addWidget(self.box)
        tabs = QHBoxLayout()
        self.tab_btns = {}
        for sec in SECTIONS:
            b = QToolButton()
            b.setText(sec)
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.clicked.connect(lambda _=False, s=sec: self.open_section(s))
            tabs.addWidget(b)
            self.tab_btns[sec] = b
        tabs.addStretch(1)
        v.addLayout(tabs)
        self.list = QListWidget()
        self.list.setMaximumHeight(150)
        self.list.currentRowChanged.connect(self._show)
        v.addWidget(self.list)
        self.text = QTextBrowser()
        v.addWidget(self.text, 1)
        self.section = "Help"
        self.setVisible(False)
        self.open_section("Help")

    def _topics(self):
        q = self.box.text().strip().lower()
        out = []
        for sec, title, html in TOPICS:
            if q:
                if q in title.lower() or q in html.lower():
                    out.append((sec, title, html))
            elif sec == self.section:
                out.append((sec, title, html))
        return out

    def _fill(self):
        self.current = self._topics()
        self.list.blockSignals(True)
        self.list.clear()
        for sec, title, _ in self.current:
            QListWidgetItem((f"{title}  \u2014  {sec}" if self.box.text().strip() else title), self.list)
        self.list.blockSignals(False)
        if self.current:
            self.list.setCurrentRow(0)
            self._show(0)
        else:
            self.text.setHtml("<p>No help topics match your search.</p>")

    def _show(self, row):
        if 0 <= row < len(self.current):
            self.text.setHtml(f"<h3>{self.current[row][1]}</h3>{self.current[row][2]}")

    def open_section(self, section):
        self.section = section
        self.box.blockSignals(True)
        self.box.clear()
        self.box.blockSignals(False)
        self.tab_btns[section].setChecked(True)
        self._fill()


class Help(Builder):
    def __init__(self, page):
        super().__init__(page)
        g = page.ribbon.group("Help", "Help")
        for key, tip, ic, text, width, on in (
                ("help", "Help (F1) — how-to topics and shortcuts", "help", "Help", 52, True),
                ("contact_support", "Contact Support — this app is not connected to a support service", "support", "Contact\nSupport", 62, False),
                ("feedback", "Feedback — this app is not connected to a feedback service", "feedback", "Feedback", 62, False),
                ("show_training", "Show Training — short lessons in the Help pane", "training", "Show\nTraining", 62, True),
                ("whats_new", "What's New — the latest features of the Editor", "whatsnew", "What's\nNew", 62, True)):
            b = self.btn(key, tip, ic, big=True, label=text, size=(width, 66))
            b.setEnabled(on)
            b.clicked.connect(lambda _=False, k=key: self.cmd(k))
            g.body.addWidget(b)
