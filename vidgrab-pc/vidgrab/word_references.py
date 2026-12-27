"""The References tab of the new Editor: Table of Contents, Footnotes, Research, Citations & Bibliography, Captions, Index,
Table of Authorities.

Commands: toc {style}, toc_custom, toc_remove, toc_add_text, toc_update, footnote, endnote, note_go, show_notes, search (Smart Lookup),
researcher, citation, citation_new, citation_placeholder, manage_sources, citation_style, bibliography, insert_caption, figures_table,
figures_update, cross_reference, mark_entry, insert_index, update_index, mark_citation, insert_toa, update_toa.
Smart Lookup and Researcher were online services (retired by Microsoft); they are shown greyed out because the app is offline.
"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QComboBox, QLabel

from .word_frame import C
from .word_home import Builder

STYLES = ["APA", "Chicago", "GB7714", "GOST - Name Sort", "GOST - Title Sort", "Harvard", "IEEE", "ISO 690 - First Element and Date",
          "ISO 690 - Numerical Reference", "MLA", "SIST02", "Turabian"]


def toc_pixmap(title, w=250, h=96):
    pm = QPixmap(w, h)
    pm.fill(QColor("#ffffff"))
    p = QPainter(pm)
    f = QFont("Cambria")
    f.setPixelSize(12)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor("#1f4e79"))
    p.drawText(10, 18, title)
    f2 = QFont("Calibri")
    f2.setPixelSize(10)
    p.setFont(f2)
    p.setPen(QColor("#222222"))
    for i, (txt, indent) in enumerate((("Heading 1", 0), ("Heading 2", 14), ("Heading 3", 28))):
        y = 38 + i * 18
        p.drawText(10 + indent, y, txt)
        pen = QPen(QColor("#777777"), 1, Qt.DotLine)
        p.setPen(pen)
        tw = QFontMetrics(f2).horizontalAdvance(txt)
        p.drawLine(14 + indent + tw, y, w - 22, y)
        p.setPen(QColor("#222222"))
        p.drawText(w - 16, y, "1")
    p.end()
    return pm


def bib_pixmap(title, w=250, h=82):
    pm = QPixmap(w, h)
    pm.fill(QColor("#ffffff"))
    p = QPainter(pm)
    f = QFont("Cambria")
    f.setPixelSize(13)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor("#1f4e79"))
    p.drawText(10, 20, title)
    p.setPen(QPen(QColor("#9aa5a0"), 1))
    for i, y in enumerate((36, 46, 56, 66)):
        p.drawLine(10, y, w - 10 - (40 if i % 2 else 0), y)
    p.end()
    return pm


class References(Builder):
    def __init__(self, page):
        super().__init__(page)
        self.sources = []                         # [(label, id)] the engine fills in with set_sources
        r = page.ribbon
        self._toc(r.group("References", "Table of Contents"))
        self._notes(r.group("References", "Footnotes"))
        self._research(r.group("References", "Research"))
        self._cite(r.group("References", "Citations & Bibliography"))
        self._captions(r.group("References", "Captions"))
        self._index(r.group("References", "Index"))
        self._toa(r.group("References", "Table of Authorities"))
        g = r.group("References", "Footnotes")
        g.enable_launcher(True)
        g.launched.connect(lambda n: self.cmd("dialog", "Footnote and Endnote"))
        self.set_has_notes(False)

    # ---- makers
    def tall(self, key, tip, icon_name, text, width, menu=None, enabled=True):
        label = text + (" \u25be" if menu is not None else "")
        width = max(width, QFontMetrics(self.page.font()).horizontalAdvance(label) + 24)
        b = self.btn(key, tip, icon_name, big=True, label=label, size=(width, 66), menu=menu)
        b.setEnabled(enabled)
        if menu is None:
            b.clicked.connect(lambda: self.cmd(key))
        return b

    def small(self, key, tip, icon_name, text, width, menu=None, command=None, enabled=True):
        label = " " + text + (" \u25be" if menu is not None else "")
        width = max(width, QFontMetrics(self.page.font()).horizontalAdvance(label) + 44)
        b = self.btn(key, tip, icon_name, text=label, size=(width, 22), menu=menu)
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        b.setEnabled(enabled)
        if menu is None:
            b.clicked.connect(lambda: self.cmd(command or key))
        return b

    # ---- Table of Contents
    def _toc(self, g):
        m = self.gallery([("Automatic Table 1", toc_pixmap("Contents"), "auto1"),
                          ("Automatic Table 2", toc_pixmap("Table of Contents"), "auto2"),
                          ("Manual Table", toc_pixmap("Table of Contents"), "manual")], 1, "toc",
                         [("Custom Table of Contents…", "toc_custom", None), ("Remove Table of Contents", "toc_remove", None),
                          ("Save Selection to Table of Contents Gallery…", "toc_save", None, False)])
        g.body.addWidget(self.tall("toc", "Table of Contents — build an outline from your headings", "toc", "Table of Contents", 78, m))
        add = self.menu([("Do Not Show in Table of Contents", "toc_add_text", 0), ("Level 1", "toc_add_text", 1),
                         ("Level 2", "toc_add_text", 2), ("Level 3", "toc_add_text", 3)])
        self.stack(g, [self.small("add_text", "Add Text — put the selected text in the table of contents", "addtext", "Add Text", 112, add)],
                   [self.small("toc_update", "Update Table — refresh page numbers or the whole table", "refresh", "Update Table", 112)])

    # ---- Footnotes
    def _notes(self, g):
        b = self.tall("footnote", "Insert Footnote (Alt+Ctrl+F) — a note at the bottom of the page", "footnote", "Insert\nFootnote", 62)
        g.body.addWidget(b)
        nxt = self.menu([("Next Footnote", "note_go", "next_footnote"), ("Previous Footnote", "note_go", "prev_footnote"),
                         ("Next Endnote", "note_go", "next_endnote"), ("Previous Endnote", "note_go", "prev_endnote")])
        self.stack(g, [self.small("endnote", "Insert Endnote (Alt+Ctrl+D) — a note at the end of the document", "endnote",
                                  "Insert Endnote", 130)],
                   [self.small("next_note", "Next Footnote — jump between notes", "nextnote", "Next Footnote", 130, nxt)],
                   [self.small("show_notes", "Show Notes — go to the note at the cursor", "shownotes", "Show Notes", 130)])

    def set_has_notes(self, on):
        self.w["show_notes"].setEnabled(bool(on))

    # ---- Research
    def _research(self, g):
        g.body.addWidget(self.tall("search", "Search (Smart Lookup) — an online service Microsoft has retired; not available offline",
                                   "searchtool", "Search", 54, enabled=False))
        g.body.addWidget(self.tall("researcher", "Researcher — an online service Microsoft has retired; not available offline",
                                   "researcher", "Researcher", 88, enabled=False))

    # ---- Citations & Bibliography
    def _cite(self, g):
        cm = self.menu([])
        cm.aboutToShow.connect(lambda: self._fill_citations(cm))
        self.cite_menu = cm
        self._fill_citations(cm)
        g.body.addWidget(self.tall("citation", "Insert Citation — cite a saved source in the text", "citation", "Insert Citation", 78, cm))
        style = QComboBox()
        style.setObjectName("wf_combo")
        style.setFixedSize(150, 22)
        style.addItems(STYLES)
        style.setToolTip("Style — the citation format used for this document")
        style.activated.connect(lambda _i: self.cmd("citation_style", style.currentText()))
        self.w["style"] = style
        lab = QLabel("Style:")
        lab.setStyleSheet(f"color:{C['text']};font-size:12px;")
        bib = self.gallery([("Bibliography", bib_pixmap("Bibliography"), "Bibliography"),
                            ("References", bib_pixmap("References"), "References"),
                            ("Works Cited", bib_pixmap("Works Cited"), "Works Cited")], 1, "bibliography",
                           [("Insert Bibliography", "bibliography", "Bibliography"),
                            ("Save Selection to Bibliography Gallery…", "bibliography_save", None, False)])
        self.stack(g, [self.small("manage_sources", "Manage Sources — edit the master and current source lists", "sources",
                                  "Manage Sources", 150)],
                   [lab, style],
                   [self.small("bibliography", "Bibliography — insert the list of sources", "bibliography", "Bibliography", 150, bib)])

    def _fill_citations(self, m):
        m.clear()
        for label, sid in self.sources:
            m.addAction(label, lambda s=sid: self.cmd("citation", s))
        if self.sources:
            m.addSeparator()
        m.addAction("Add New Source…", lambda: self.cmd("citation_new"))
        m.addAction("Add New Placeholder…", lambda: self.cmd("citation_placeholder"))

    def set_sources(self, sources):
        """sources = [(label, id)] — the saved sources offered by Insert Citation."""
        self.sources = list(sources)

    # ---- Captions
    def _captions(self, g):
        g.body.addWidget(self.tall("insert_caption", "Insert Caption — number a figure, table or equation", "caption", "Insert\nCaption", 62))
        self.stack(g, [self.small("figures_table", "Insert Table of Figures — a list of captions with page numbers", "figures",
                                  "Insert Table of Figures", 160)],
                   [self.small("figures_update", "Update Table — refresh the table of figures", "refresh", "Update Table", 160)],
                   [self.small("cross_reference", "Cross-reference — a link to a heading, figure, table or note", "crossref",
                               "Cross-reference", 160)])

    # ---- Index
    def _index(self, g):
        g.body.addWidget(self.tall("mark_entry", "Mark Entry (Alt+Shift+X) — add the selected text to the index", "markentry", "Mark\nEntry", 56))
        self.stack(g, [self.small("insert_index", "Insert Index — build the alphabetical index", "index", "Insert Index", 112)],
                   [self.small("update_index", "Update Index — refresh the index page numbers", "refresh", "Update Index", 112)])

    # ---- Table of Authorities
    def _toa(self, g):
        g.body.addWidget(self.tall("mark_citation", "Mark Citation (Alt+Shift+I) — flag a legal citation", "toa", "Mark\nCitation", 62))
        self.stack(g, [self.small("insert_toa", "Insert Table of Authorities — cases, statutes and rules", "index",
                                  "Insert Table of Authorities", 190)],
                   [self.small("update_toa", "Update Table — refresh the table of authorities", "refresh", "Update Table", 190)])
