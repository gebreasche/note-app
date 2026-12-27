"""The Mailings tab of the new Editor: Create, Start Mail Merge, Write & Insert Fields, Preview Results, Finish.

Commands: envelopes, labels, merge_type, merge_wizard, recipients {new|existing}, edit_recipients, highlight_fields (bool), address_block,
greeting_line, merge_field name, rule name, match_fields, update_labels, preview (bool), record (first|prev|next|last|number),
find_recipient, check_errors, finish (edit|print|email).
Like Word, the field and preview commands stay grey until a recipient list is connected (`set_recipients_connected`); the record
buttons need Preview Results (`set_preview`). Choosing from Outlook contacts is not offered (no Outlook link).
"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QActionGroup, QFontMetrics
from PySide6.QtWidgets import QHBoxLayout, QMenu, QSpinBox

from .word_frame import C
from .word_home import Builder

MERGE_TYPES = [("Letters", "letters"), ("E-mail Messages", "email"), ("Envelopes…", "envelopes"), ("Labels…", "labels"),
               ("Directory", "directory"), ("Normal Word Document", "normal")]
RULES = [("Ask…", "ask"), ("Fill-in…", "fillin"), ("If…Then…Else…", "ifthenelse"), ("Merge Record #", "record_no"),
         ("Merge Sequence #", "sequence_no"), ("Next Record", "next_record"), ("Next Record If…", "next_if"), ("Set Bookmark…", "set_bookmark"),
         ("Skip Record If…", "skip_if")]


class Mailings(Builder):
    def __init__(self, page):
        super().__init__(page)
        self.merge_type = "normal"
        self.fields = []
        r = page.ribbon
        self._create(r.group("Mailings", "Create"))
        self._start(r.group("Mailings", "Start Mail Merge"))
        self._write(r.group("Mailings", "Write & Insert Fields"))
        self._preview(r.group("Mailings", "Preview Results"))
        self._finish(r.group("Mailings", "Finish"))
        self.set_recipients_connected(False)

    def tall(self, key, tip, icon_name, text, width, menu=None, checkable=False):
        label = text + (" \u25be" if menu is not None else "")
        width = max(width, QFontMetrics(self.page.font()).horizontalAdvance(label.split("\n")[0]) + 24)
        b = self.btn(key, tip, icon_name, big=True, checkable=checkable, label=label, size=(width, 66), menu=menu)
        if menu is None:
            b.clicked.connect((lambda on: self.cmd(key, on)) if checkable else (lambda: self.cmd(key)))
        return b

    def small(self, key, tip, icon_name, text, width, menu=None):
        label = " " + text + (" \u25be" if menu is not None else "")
        width = max(width, QFontMetrics(self.page.font()).horizontalAdvance(label) + 44)
        b = self.btn(key, tip, icon_name, text=label, size=(width, 22), menu=menu)
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        if menu is None:
            b.clicked.connect(lambda: self.cmd(key))
        return b

    # ---- Create
    def _create(self, g):
        self.stack(g, [self.small("envelopes", "Envelopes — print an envelope with delivery and return addresses", "envelope", "Envelopes", 100)],
                   [self.small("labels", "Labels — print a single label or a sheet of labels", "labels", "Labels", 100)])

    # ---- Start Mail Merge
    def _start(self, g):
        m = QMenu(self.page)
        grp = QActionGroup(m)
        self.type_actions = {}
        for label, value in MERGE_TYPES:
            a = m.addAction(label, lambda v=value: self._pick_type(v))
            a.setCheckable(True)
            a.setChecked(value == self.merge_type)
            grp.addAction(a)
            self.type_actions[value] = a
        m.addSeparator()
        m.addAction("Step-by-Step Mail Merge Wizard…", lambda: self.cmd("merge_wizard"))
        g.body.addWidget(self.tall("start_merge", "Start Mail Merge — choose what kind of document to merge", "startmerge", "Start Mail\nMerge", 70, m))
        rec = QMenu(self.page)
        rec.addAction("Type a New List…", lambda: self.cmd("recipients", "new"))
        rec.addAction("Use an Existing List…", lambda: self.cmd("recipients", "existing"))
        oc = rec.addAction("Choose from Outlook Contacts…")
        oc.setEnabled(False)                           # no Outlook link in this app
        oc.setToolTip("Needs Microsoft Outlook, which this app does not connect to")
        g.body.addWidget(self.tall("select_recipients", "Select Recipients — connect the list of people to write to", "recipients",
                                   "Select\nRecipients", 90, rec))
        g.body.addWidget(self.tall("edit_recipients", "Edit Recipient List — filter, sort and tick the people to include", "editlist",
                                   "Edit\nRecipient List", 90))

    def _pick_type(self, value):
        self.merge_type = value
        self.cmd("merge_type", value)

    # ---- Write & Insert Fields
    def _write(self, g):
        g.body.addWidget(self.tall("highlight_fields", "Highlight Merge Fields — shade the fields so you can see them", "mergefields",
                                   "Highlight\nMerge Fields", 80, checkable=True))
        g.body.addWidget(self.tall("address_block", "Address Block — name and address of the recipient", "addressblock", "Address\nBlock", 62))
        g.body.addWidget(self.tall("greeting_line", "Greeting Line — a salutation such as Dear Mr. Smith,", "greeting", "Greeting\nLine", 62))
        self.field_menu = QMenu(self.page)
        self.field_menu.aboutToShow.connect(self._fill_fields)
        g.body.addWidget(self.tall("insert_field", "Insert Merge Field — add a column of the recipient list", "insertfield",
                                   "Insert Merge\nField", 84, self.field_menu))
        rules = self.menu([(n, "rule", k) for n, k in RULES])
        self.stack(g, [self.small("rules", "Rules — conditions and prompts for the merge", "rules", "Rules", 120, rules)],
                   [self.small("match_fields", "Match Fields — map your columns to the address and greeting fields", "matchfields",
                               "Match Fields", 120)],
                   [self.small("update_labels", "Update Labels — copy the first label to all the others", "insertfield",
                               "Update Labels", 120)])

    def _fill_fields(self):
        m = self.field_menu
        m.clear()
        for f in self.fields:
            m.addAction(f, lambda f=f: self.cmd("merge_field", f))
        if not self.fields:
            m.addAction("(no fields yet — select recipients first)").setEnabled(False)

    def set_fields(self, names):
        """The column names of the connected recipient list."""
        self.fields = list(names)

    # ---- Preview Results
    def _preview(self, g):
        g.body.addWidget(self.tall("preview", "Preview Results — show the real names instead of «fields»", "previewresults",
                                   "Preview\nResults", 62, checkable=True))
        nav = QHBoxLayout()
        nav.setSpacing(1)
        self.nav = []
        for key, glyph, tip in (("first", "\u23ee", "First Record"), ("prev", "\u25c0", "Previous Record")):
            b = self.btn("rec_" + key, tip, text=glyph, size=(24, 22))
            b.clicked.connect(lambda _=False, k=key: self.cmd("record", k))
            nav.addWidget(b)
            self.nav.append(b)
        self.record = QSpinBox()
        self.record.setObjectName("wf_spin")
        self.record.setRange(1, 1)
        self.record.setFixedSize(52, 22)
        self.record.setButtonSymbols(QSpinBox.NoButtons)
        self.record.setAlignment(Qt.AlignCenter)
        self.record.setToolTip("Go to Record")
        self.record.setStyleSheet(f"QSpinBox{{background:{C['tabs']};color:{C['text']};border:1px solid {C['line']};}}")
        self.record.editingFinished.connect(lambda: self.cmd("record", self.record.value()))
        nav.addWidget(self.record)
        self.nav.append(self.record)
        self.w["record"] = self.record
        for key, glyph, tip in (("next", "\u25b6", "Next Record"), ("last", "\u23ed", "Last Record")):
            b = self.btn("rec_" + key, tip, text=glyph, size=(24, 22))
            b.clicked.connect(lambda _=False, k=key: self.cmd("record", k))
            nav.addWidget(b)
            self.nav.append(b)
        nav.addStretch(1)
        col = __import__("PySide6.QtWidgets", fromlist=["QVBoxLayout"]).QVBoxLayout()
        col.setSpacing(2)
        col.setContentsMargins(0, 2, 0, 0)
        col.addLayout(nav)
        for key, tip, ic, text in (("find_recipient", "Find Recipient — look for a person in the list", "findrecipient", "Find Recipient"),
                                   ("check_errors", "Check for Errors — try the merge and report broken fields", "checkerrors",
                                    "Check for Errors")):
            b = self.small(key, tip, ic, text, 140)
            col.addWidget(b)
        col.addStretch(1)
        g.body.addLayout(col)

    def set_record(self, index, total):
        self.record.blockSignals(True)
        self.record.setRange(1, max(1, total))
        self.record.setValue(index)
        self.record.blockSignals(False)

    # ---- Finish
    def _finish(self, g):
        m = self.menu([("Edit Individual Documents…", "finish", "edit"), ("Print Documents…", "finish", "print"),
                       ("Send Email Messages…", "finish", "email")])
        g.body.addWidget(self.tall("finish_merge", "Finish & Merge — create the merged documents", "finishmerge", "Finish &&\nMerge", 70, m))

    # ---- state
    def set_recipients_connected(self, on, labels=False):
        """Word keeps most commands grey until a recipient list is connected."""
        on = bool(on)
        for k in ("edit_recipients", "highlight_fields", "address_block", "greeting_line", "insert_field", "rules", "match_fields",
                  "preview", "finish_merge"):
            self.w[k].setEnabled(on)
        self.w["update_labels"].setEnabled(on and bool(labels))
        if not on:
            self.set_preview(False)
            self.w["preview"].setChecked(False)
        self.connected = on
        self._sync_preview_widgets()

    def set_preview(self, on):
        self.previewing = bool(on)
        self.w["preview"].setChecked(bool(on))
        self._sync_preview_widgets()

    def _sync_preview_widgets(self):
        ok = getattr(self, "connected", False) and getattr(self, "previewing", False)
        for w in self.nav:
            w.setEnabled(ok)
        self.w["find_recipient"].setEnabled(ok)
        self.w["check_errors"].setEnabled(getattr(self, "connected", False))
