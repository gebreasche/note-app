"""The PDF tab of the new Editor: Create PDF, Create and Share, Review and Comment — and the PDF Preferences dialog.

Commands: create_pdf (settings), pdf_preferences (settings), merge_to_pdf, import_pdf_comments.
Greyed out: Create and Attach to Email (needs an email program linked), Create and Send for Review and Send for Signature (online
services of Adobe). Mail Merge waits for a connected recipient list (`set_merge_ready`).
The passwords of the Security page are kept in memory for the current session only: they are never saved or logged.
"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QLabel, QLineEdit, QMenu,
                               QTabWidget, QVBoxLayout, QWidget)

from .word_home import Builder

PRESETS = ["Standard", "High Quality Print", "Smallest File Size"]
DEFAULTS = dict(
    preset="Standard", pdfa=False, view_result=True, attach_source=False, bookmarks=True, links=True, tags=True,
    open_password="", restrict=False, permissions_password="", allow_printing=True, allow_copying=True, allow_editing=True,
    comments_as_notes=False, footnote_links=True,
    bookmark_levels=[1, 2, 3], bookmark_word_bookmarks=False)


class PdfPreferences(QDialog):
    """Four pages: Settings, Security, Word, Bookmarks."""

    def __init__(self, parent=None, values=None):
        super().__init__(parent)
        self.setWindowTitle("PDF Preferences")
        v = QVBoxLayout(self)
        self.tabs = QTabWidget()
        v.addWidget(self.tabs)
        # Settings
        w = QWidget()
        f = QFormLayout(w)
        self.preset = QComboBox()
        self.preset.addItems(PRESETS)
        f.addRow("Conversion preset:", self.preset)
        self.pdfa = QCheckBox("Create a PDF/A file (long-term archiving)")
        self.view_result = QCheckBox("View the PDF when it is created")
        self.attach_source = QCheckBox("Attach the source Word document to the PDF")
        self.bookmarks = QCheckBox("Create bookmarks")
        self.links = QCheckBox("Add links")
        self.tags = QCheckBox("Enable accessibility and reflow with tagged PDF")
        for c in (self.pdfa, self.view_result, self.attach_source, self.bookmarks, self.links, self.tags):
            f.addRow(c)
        self.tabs.addTab(w, "Settings")
        # Security
        w = QWidget()
        f = QFormLayout(w)
        self.open_password = QLineEdit()
        self.open_password.setEchoMode(QLineEdit.Password)
        f.addRow("Password to open the PDF:", self.open_password)
        self.restrict = QCheckBox("Restrict printing, copying and editing")
        f.addRow(self.restrict)
        self.permissions_password = QLineEdit()
        self.permissions_password.setEchoMode(QLineEdit.Password)
        f.addRow("Password to change the restrictions:", self.permissions_password)
        self.allow_printing = QCheckBox("Allow printing")
        self.allow_copying = QCheckBox("Allow copying text and images")
        self.allow_editing = QCheckBox("Allow editing")
        for c in (self.allow_printing, self.allow_copying, self.allow_editing):
            f.addRow(c)
        note = QLabel("Passwords are used for this session only; they are never saved.")
        note.setWordWrap(True)
        f.addRow(note)
        self.restrict.toggled.connect(self._security_enabled)
        self.tabs.addTab(w, "Security")
        # Word
        w = QWidget()
        f = QFormLayout(w)
        self.comments_as_notes = QCheckBox("Convert displayed comments to notes in the PDF")
        self.footnote_links = QCheckBox("Keep links between footnotes and endnotes and their text")
        f.addRow(self.comments_as_notes)
        f.addRow(self.footnote_links)
        self.tabs.addTab(w, "Word")
        # Bookmarks
        w = QWidget()
        f = QVBoxLayout(w)
        box = QGroupBox("Make bookmarks from these headings")
        bl = QVBoxLayout(box)
        self.levels = {}
        for n in range(1, 10):
            c = QCheckBox(f"Heading {n}")
            self.levels[n] = c
            bl.addWidget(c)
        f.addWidget(box)
        self.word_bookmarks = QCheckBox("Also use the bookmarks of the Word document")
        f.addWidget(self.word_bookmarks)
        self.tabs.addTab(w, "Bookmarks")
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.set_values(values or DEFAULTS)

    def _security_enabled(self, on):
        for c in (self.permissions_password, self.allow_printing, self.allow_copying, self.allow_editing):
            c.setEnabled(on)

    def set_values(self, d):
        d = {**DEFAULTS, **d}
        self.preset.setCurrentText(d["preset"])
        for k in ("pdfa", "view_result", "attach_source", "bookmarks", "links", "tags", "restrict", "allow_printing",
                  "allow_copying", "allow_editing", "comments_as_notes", "footnote_links"):
            getattr(self, k).setChecked(bool(d[k]))
        self.open_password.setText(d["open_password"])
        self.permissions_password.setText(d["permissions_password"])
        for n, c in self.levels.items():
            c.setChecked(n in d["bookmark_levels"])
        self.word_bookmarks.setChecked(bool(d["bookmark_word_bookmarks"]))
        self._security_enabled(self.restrict.isChecked())

    def values(self):
        d = dict(preset=self.preset.currentText(), open_password=self.open_password.text(),
                 permissions_password=self.permissions_password.text(),
                 bookmark_levels=[n for n, c in self.levels.items() if c.isChecked()],
                 bookmark_word_bookmarks=self.word_bookmarks.isChecked())
        for k in ("pdfa", "view_result", "attach_source", "bookmarks", "links", "tags", "restrict", "allow_printing",
                  "allow_copying", "allow_editing", "comments_as_notes", "footnote_links"):
            d[k] = getattr(self, k).isChecked()
        return d


class Pdf(Builder):
    def __init__(self, page):
        super().__init__(page)
        self.prefs = dict(DEFAULTS)                       # in memory only
        r = page.ribbon
        self._create(r.group("PDF", "Create PDF"))
        self._share(r.group("PDF", "Create and Share"))
        self._review(r.group("PDF", "Review and Comment"))
        self.set_merge_ready(False)

    def tall(self, key, tip, icon_name, text, width, menu=None, enabled=True, handler=None):
        label = text + (" \u25be" if menu is not None else "")
        width = max(width, QFontMetrics(self.page.font()).horizontalAdvance(label.split("\n")[0]) + 24)
        b = self.btn(key, tip, icon_name, big=True, label=label, size=(width, 66), menu=menu)
        b.setEnabled(enabled)
        if menu is None:
            b.clicked.connect(handler or (lambda: self.cmd(key)))
        return b

    # ---- Create PDF
    def _create(self, g):
        g.body.addWidget(self.tall("create_pdf", "Create PDF — turn this document into a PDF file with your settings", "createpdf",
                                   "Create\nPDF", 56, handler=lambda: self.cmd("create_pdf", dict(self.prefs))))
        g.body.addWidget(self.tall("pdf_preferences", "Preferences — conversion settings, security, notes and bookmarks", "pdfprefs",
                                   "Preferences", 74, handler=self.open_preferences))

    def open_preferences(self):
        dlg = PdfPreferences(self.page, self.prefs)
        if dlg.exec():
            self.apply_preferences(dlg.values())

    def apply_preferences(self, values):
        self.prefs = {**DEFAULTS, **values}
        self.cmd("pdf_preferences", dict(self.prefs))

    # ---- Create and Share
    def _share(self, g):
        g.body.addWidget(self.tall("email_pdf", "Create and Attach to Email — needs an email program linked to this app; create the PDF, then attach it",
                                   "emailpdf", "Create and\nAttach to Email", 100, enabled=False))
        g.body.addWidget(self.tall("merge_to_pdf", "Mail Merge — one PDF for every person in the recipient list", "mergepdf",
                                   "Mail\nMerge", 56, handler=lambda: self.cmd("merge_to_pdf", dict(self.prefs))))
        g.body.addWidget(self.tall("send_review", "Create and Send for Review — an online Adobe service, not available in this app", "sendreview",
                                   "Create and Send\nfor Review", 100, enabled=False))
        g.body.addWidget(self.tall("send_signature", "Send for Signature — an online Adobe service, not available in this app", "signaturepdf",
                                   "Send for\nSignature", 76, enabled=False))

    def set_merge_ready(self, on):
        """Like Mail Merge in Word, it needs a connected recipient list."""
        self.w["merge_to_pdf"].setEnabled(bool(on))

    # ---- Review and Comment
    def _review(self, g):
        m = QMenu(self.page)
        m.addAction("Import Comments from a PDF…", lambda: self.cmd("import_pdf_comments"))
        g.body.addWidget(self.tall("pdf_comments", "Comments — bring the comments and markup of a reviewed PDF into this document",
                                   "importcomments", "Comments", 70, m))
