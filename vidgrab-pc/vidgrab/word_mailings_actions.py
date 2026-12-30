"""The Mailings tab acting on the new Editor's document: a recipient list (typed, or from CSV / Excel), merge fields, address block and
greeting line, preview of each record, Finish & Merge into one document, envelopes and sheets of labels."""
import copy
import csv
import dataclasses
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QInputDialog,
                               QLabel, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout)

from . import editor_bridge as eb
from .docmodel import Doc, Para, Rule, Run, Table, Cell, text_of
from . import editor_refs as er

MF = "MERGEFIELD "
ENVELOPES = [("Size 10 (4 1/8 x 9 1/2 in)", 9.5 * 72, 4.125 * 72), ("DL (11 x 22 cm)", 22 / 2.54 * 72, 11 / 2.54 * 72),
             ("C5 (16.2 x 22.9 cm)", 22.9 / 2.54 * 72, 16.2 / 2.54 * 72), ("Monarch (3 7/8 x 7 1/2 in)", 7.5 * 72, 3.875 * 72)]
# name, page w, h (pt), columns, rows, label w, h (pt), left margin, top margin
LABEL_SHEETS = [("Address labels, Letter (3 x 10)", 612, 792, 3, 10, 189, 72, 13.5, 36),
                ("Address labels, A4 (3 x 7)", 595, 842, 3, 7, 190, 108, 10, 36),
                ("Shipping labels, Letter (2 x 5)", 612, 792, 2, 5, 288, 144, 18, 36)]
GUESS = {"first": ("first", "given", "fname", "forename"), "last": ("last", "surname", "family", "lname"), "title": ("title", "salutation"),
         "company": ("company", "organi", "business"), "address": ("address", "street", "line1"), "city": ("city", "town"),
         "state": ("state", "province", "region", "county"), "zip": ("zip", "postal", "post code", "postcode"), "country": ("country",)}


def _guess(fields, key):
    for f in fields:
        low = f.lower().replace("_", " ")
        if any(w in low for w in GUESS[key]):
            return f
    return ""


class MailingsActions:
    def _mm(self):
        if not hasattr(self, "mm"):
            self.mm = {"type": "letters", "fields": [], "rows": [], "use": [], "preview": False, "rec": 0, "hl": False}
        return self.mm

    def _mailings(self):
        return getattr(self._page(), "mailings", None)

    def _sync_tab(self):
        m, tab = self._mm(), self._mailings()
        if tab is None:
            return
        tab.set_fields(m["fields"])
        tab.set_recipients_connected(bool(m["fields"]), labels=m["type"] == "labels")
        tab.set_record(m["rec"] + 1, max(1, len(self._records())))
        pdf = getattr(self._page(), "pdf_tab", None)
        if pdf is not None:
            pdf.set_merge_ready(bool(m["fields"]))

    def _records(self):
        m = self._mm()
        return [r for r, ok in zip(m["rows"], m["use"]) if ok]

    # ---------------------------------------------------------------- start
    def cmd_merge_type(self, v):
        self._mm()["type"] = v
        if v == "envelopes":
            self.cmd_envelopes()
        elif v == "labels":
            self.cmd_labels()
        self._sync_tab()

    def cmd_merge_wizard(self, _v=None):
        QMessageBox.information(self.window(), "Mail merge", "1. Start Mail Merge: choose Letters, Labels or Envelopes.\n"
                                "2. Select Recipients: type a list or use a CSV / Excel file.\n3. Write the letter and add fields "
                                "(Address Block, Greeting Line, Insert Merge Field).\n4. Preview Results to check each person.\n"
                                "5. Finish & Merge: Edit Individual Documents.")

    def cmd_recipients(self, how="existing"):
        if how == "new":
            self._type_list()
        else:
            f, _ = QFileDialog.getOpenFileName(self.window(), "Select recipient list", "",
                                               "Lists (*.csv *.txt *.xlsx *.xlsm *.xls *.ods);;All files (*)")
            if f:
                self.load_recipients(f)

    def load_recipients(self, path):
        ext = Path(path).suffix.lower()
        try:
            if ext in (".csv", ".txt", ".tsv"):
                raw = Path(path).read_bytes()
                text = raw.decode("utf-8-sig", "replace") if raw[:3] != b"\xff\xfe" else raw.decode("utf-16", "replace")
                dialect = csv.Sniffer().sniff(text[:4000], delimiters=",;\t|") if text.strip() else csv.excel
                rows = [r for r in csv.reader(text.splitlines(), dialect)]
            else:
                from . import docread
                d = docread.read_any(path)
                tb = next((b for b in d.blocks if isinstance(b, Table)), None)
                rows = [[c.text for c in r] for r in tb.rows] if tb else []
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self.window(), "Recipients", f"This list can't be read: {e}")
            return
        rows = [r for r in rows if any(x.strip() for x in r)]
        if len(rows) < 2:
            QMessageBox.warning(self.window(), "Recipients", "The list needs a first row with column names and at least one person.")
            return
        self.set_recipients([x.strip().replace(" ", "_") or f"Column{i + 1}" for i, x in enumerate(rows[0])], [list(map(str.strip, r)) for r in rows[1:]])
        self.notice.emit(f"{len(rows) - 1} recipients connected.")

    def set_recipients(self, fields, rows):
        m = self._mm()
        n = len(fields)
        m["fields"] = list(fields)
        m["rows"] = [(r + [""] * n)[:n] for r in rows]
        m["use"] = [True] * len(rows)
        m["rec"] = 0
        self._sync_tab()
        if m["preview"]:
            self._apply_preview()

    def _table_dialog(self, title, fields, rows, use, editable_cols):
        d = QDialog(self.window())
        d.setWindowTitle(title)
        d.resize(720, 420)
        v = QVBoxLayout(d)
        t = QTableWidget(len(rows), len(fields))
        t.setHorizontalHeaderLabels(fields)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        for i, r in enumerate(rows):
            for j, x in enumerate(r):
                it = QTableWidgetItem(x)
                if j == 0 and use is not None:
                    it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                    it.setCheckState(Qt.Checked if use[i] else Qt.Unchecked)
                t.setItem(i, j, it)
        v.addWidget(t, 1)
        bar = QHBoxLayout()
        for text, fn in (("Add person", lambda: t.insertRow(t.rowCount())), ("Remove person", lambda: t.removeRow(t.currentRow()) if t.currentRow() >= 0 else None)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, f=fn: f())
            b.setEnabled(editable_cols)
            bar.addWidget(b)
        bar.addStretch(1)
        v.addLayout(bar)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(d.accept)
        box.rejected.connect(d.reject)
        v.addWidget(box)
        if not d.exec():
            return None
        out, flags = [], []
        for i in range(t.rowCount()):
            row = [(t.item(i, j).text() if t.item(i, j) else "") for j in range(len(fields))]
            if not any(row):
                continue
            out.append(row)
            it = t.item(i, 0)
            flags.append(it is None or it.checkState() != Qt.Unchecked if use is not None else True)
        return out, flags

    def _type_list(self):
        text, ok = QInputDialog.getText(self.window(), "New recipient list", "Column names, separated by commas:",
                                        text="First_Name, Last_Name, Address, City, State, Zip")
        if not ok:
            return
        fields = [x.strip().replace(" ", "_") for x in text.split(",") if x.strip()]
        if not fields:
            return
        res = self._table_dialog("Type the recipients", fields, [[""] * len(fields) for _ in range(3)], None, True)
        if res and res[0]:
            self.set_recipients(fields, res[0])

    def cmd_edit_recipients(self, _v=None):
        m = self._mm()
        if not m["fields"]:
            return
        res = self._table_dialog("Mail Merge Recipients (tick the people to include)", m["fields"], m["rows"], m["use"], True)
        if res:
            m["rows"], m["use"] = res
            m["rec"] = 0
            self._sync_tab()
            if m["preview"]:
                self._apply_preview()

    # ---------------------------------------------------------------- fields
    def _field_fmt(self, name):
        f = QTextCharFormat(self.cur.charFormat())
        f.setProperty(eb.FIELD, MF + name)
        return f

    def insert_field(self, name):
        m = self._mm()
        value = self._value(name) if m["preview"] else None
        shown = value if value is not None else f"\u00ab{name}\u00bb"
        base = QTextCharFormat(self.cur.charFormat())
        f = self._field_fmt(name)
        if m["hl"]:
            f.setBackground(QColor("#d4d9d6"))
        self.cur.insertText(shown, f)
        self.cur.setCharFormat(base)          # what is typed next is not part of the field

    def cmd_merge_field(self, name):
        self._edited(lambda: self.insert_field(name))
        self._after_text()

    def _after_text(self):
        self._dirty = True
        self.update()
        self.text_changed.emit()

    def _value(self, name):
        m = self._mm()
        recs = self._records()
        if not recs or name not in m["fields"]:
            return None
        return recs[min(m["rec"], len(recs) - 1)][m["fields"].index(name)]

    def cmd_address_block(self, _v=None):
        m = self._mm()
        g = lambda k: _guess(m["fields"], k)  # noqa: E731
        lines = [[g("title"), g("first"), g("last")], [g("company")], [g("address")], [g("city"), g("state"), g("zip")], [g("country")]]

        def go():
            first = True
            for line in lines:
                line = [x for x in line if x]
                if not line:
                    continue
                if not first:
                    self.cur.insertBlock()
                first = False
                for k, x in enumerate(line):
                    if k:
                        self.cur.insertText(" ")
                    self.insert_field(x)
        self._edited(go)
        self._after_text()

    def cmd_greeting_line(self, _v=None):
        first = _guess(self._mm()["fields"], "first")

        def go():
            self.cur.insertText("Dear ")
            if first:
                self.insert_field(first)
            else:
                self.cur.insertText("Sir or Madam")
            self.cur.insertText(",")
        self._edited(go)
        self._after_text()

    def cmd_highlight_fields(self, on=True):
        self._mm()["hl"] = bool(on)
        self._paint_fields(bool(on))

    def _paint_fields(self, on):
        def fn(blk, head, c, f):
            if f.hasProperty(eb.FIELD) and str(f.property(eb.FIELD)).startswith(MF):
                nf = QTextCharFormat()
                nf.setBackground(QColor("#d4d9d6") if on else QColor(Qt.transparent))
                c.mergeCharFormat(nf)
        self._walk(fn)
        self.update()

    def cmd_rule(self, _v=None):
        self.notice.emit("Rules (Ask, If…Then…Else and the others) are not available yet.")

    def cmd_match_fields(self, _v=None):
        f = self._mm()["fields"]
        lines = [f"{lab}: {_guess(f, k) or '(not found)'}" for lab, k in (("First name", "first"), ("Last name", "last"), ("Company", "company"),
                                                                           ("Address", "address"), ("City", "city"), ("State", "state"),
                                                                           ("ZIP / postal code", "zip"), ("Country", "country"))]
        QMessageBox.information(self.window(), "Match Fields", "The columns are matched to the address fields by their names:\n\n" + "\n".join(lines)
                                + "\n\nRename a column in your list if one is wrong.")

    def cmd_update_labels(self, _v=None):
        QMessageBox.information(self.window(), "Update Labels", "The label is copied to every place on the sheet when you Finish & Merge.")

    # ---------------------------------------------------------------- preview
    def cmd_preview(self, on=True):
        m = self._mm()
        m["preview"] = bool(on)
        self._apply_preview()
        if self._mailings():
            self._mailings().set_preview(bool(on))

    def _apply_preview(self):
        m = self._mm()
        self.cur.beginEditBlock()

        def fn(blk, head, c, f):
            if f.hasProperty(eb.FIELD) and str(f.property(eb.FIELD)).startswith(MF):
                name = str(f.property(eb.FIELD))[len(MF):]
                v = self._value(name) if m["preview"] else None
                shown = v if v is not None else f"\u00ab{name}\u00bb"
                if c.selectedText() != shown:
                    c.insertText(shown, f)
        self._walk(fn)
        self.cur.endEditBlock()
        self._after_text()

    def cmd_record(self, which):
        m = self._mm()
        n = len(self._records())
        if not n:
            return
        cur = m["rec"]
        m["rec"] = {"first": 0, "prev": cur - 1, "next": cur + 1, "last": n - 1}.get(which, which - 1 if isinstance(which, int) else cur)
        m["rec"] = max(0, min(n - 1, m["rec"]))
        if self._mailings():
            self._mailings().set_record(m["rec"] + 1, n)
        if m["preview"]:
            self._apply_preview()

    def cmd_find_recipient(self, _v=None):
        text, ok = QInputDialog.getText(self.window(), "Find Recipient", "Find in all columns:")
        if not ok or not text.strip():
            return
        recs = self._records()
        for i, r in enumerate(recs):
            if any(text.lower() in x.lower() for x in r):
                self.cmd_record(i + 1)
                return
        QMessageBox.information(self.window(), "Find Recipient", "Nobody in the list matches.")

    def cmd_check_errors(self, _v=None):
        m = self._mm()
        used = self._used_fields()
        missing = [f for f in used if f not in m["fields"]]
        if missing:
            msg = "These merge fields are not in the recipient list: " + ", ".join(sorted(set(missing)))
        elif not used:
            msg = "The document has no merge fields yet."
        else:
            empty = sum(1 for r in self._records() for f in used if not r[m["fields"].index(f)].strip())
            msg = "No errors found." + (f" {empty} field values are empty." if empty else "")
        QMessageBox.information(self.window(), "Check for Errors", msg)

    def _used_fields(self):
        out = []

        def fn(blk, head, c, f):
            if f.hasProperty(eb.FIELD) and str(f.property(eb.FIELD)).startswith(MF):
                out.append(str(f.property(eb.FIELD))[len(MF):])
        self._walk(fn)
        return out

    # ---------------------------------------------------------------- finish
    def merged_model(self, only=None):
        """The whole merge as one Doc: one copy of the document (or one label) per recipient."""
        m = self._mm()
        model = self.to_model(self.meta.get("title", ""))
        recs = self._records() if only is None else [self._records()[only]]

        def fill(blocks, rec):
            out = []
            for b in blocks:
                if isinstance(b, Para):
                    runs = []
                    for r in b.runs:
                        if r.field.startswith(MF):
                            name = r.field[len(MF):]
                            v = rec[m["fields"].index(name)] if name in m["fields"] else ""
                            runs.append(dataclasses.replace(r, text=v, field="", hl=""))
                        else:
                            runs.append(r)
                    out.append(dataclasses.replace(b, runs=runs))
                elif isinstance(b, Table):
                    t = copy.deepcopy(b)
                    for row in t.rows:
                        for c in row:
                            c.blocks = fill(c.blocks, rec)
                    out.append(t)
                else:
                    out.append(b)
            return out

        merged = Doc(model.title, model.author, model.lang, [], [], dict(model.page), list(model.header), list(model.footer), list(model.sources))
        if m["type"] == "labels":
            tb = next((b for b in model.blocks if isinstance(b, Table)), None)
            tpl = tb.rows[0][0].blocks if tb and tb.rows and tb.rows[0] else model.blocks
            cols = len(tb.rows[0]) if tb and tb.rows else 3
            w = tb.widths[0] if tb and tb.widths else 189
            cells = [Cell(fill(tpl, r)) for r in recs]
            while len(cells) % cols:
                cells.append(Cell([Para([Run("")])]))
            rows = [cells[i:i + cols] for i in range(0, len(cells), cols)]
            merged.blocks = [Table(rows, widths=[w] * cols, borders=False)]
        else:
            for k, rec in enumerate(recs):
                if k:
                    merged.blocks.append(Rule(True))
                merged.blocks.extend(fill(model.blocks, rec))
        return merged

    def cmd_finish(self, how="edit"):
        m = self._mm()
        if not self._records():
            QMessageBox.information(self.window(), "Finish & Merge", "There are no recipients ticked in the list.")
            return
        if how == "email":
            QMessageBox.information(self.window(), "Finish & Merge", "Sending e-mail is not available here. Choose Edit Individual Documents, "
                                    "save the result as PDF, and send it with your mail program.")
            return
        files = getattr(self._page(), "files", None)
        merged = self.merged_model()
        if files is not None and not files.ask_discard():
            return
        self.set_model(merged)
        self.doc.setModified(True)
        if files is not None:
            files._reset("")
        self.mm = {"type": "normal", "fields": [], "rows": [], "use": [], "preview": False, "rec": 0, "hl": False}
        self._sync_tab()
        self.notice.emit(f"Merged document ready: {len([x for x in merged.blocks if not isinstance(x, Rule)])} parts. " +
                         ("Press Ctrl+P to print." if how == "print" else "Save it with Ctrl+S."))

    # ---------------------------------------------------------------- envelopes and labels
    def _fresh(self, model):
        files = getattr(self._page(), "files", None)
        if files is not None and not files.ask_discard():
            return
        self.set_model(model)
        if files is not None:
            files._reset("")
        self.doc.setModified(True)

    def cmd_envelopes(self, _v=None):
        d = QDialog(self.window())
        d.setWindowTitle("Envelopes")
        f = QFormLayout(d)
        to, frm = QPlainTextEdit(), QPlainTextEdit()
        to.setFixedHeight(90)
        frm.setFixedHeight(70)
        size = QComboBox()
        size.addItems([e[0] for e in ENVELOPES])
        f.addRow("Delivery address", to)
        f.addRow("Return address", frm)
        f.addRow("Envelope size", size)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(d.accept)
        box.rejected.connect(d.reject)
        f.addRow(box)
        if not d.exec():
            return
        _n, w, h = ENVELOPES[size.currentIndex()]
        blocks = [Para([Run(x, size=9)], "p", 1, False, "", {"after": 0}) for x in frm.toPlainText().splitlines()]
        gap = h * 0.22
        lines = to.toPlainText().splitlines() or [""]
        for k, x in enumerate(lines):
            blocks.append(Para([Run(x, size=12)], "p", 1, False, "", {"left": w * 0.38, "before": gap if k == 0 else 0, "after": 0}))
        self._fresh(Doc("Envelope", "", "", blocks, [], {"w": w, "h": h, "ml": 36, "mr": 36, "mt": 30, "mb": 30}))

    def cmd_labels(self, _v=None):
        d = QDialog(self.window())
        d.setWindowTitle("Labels")
        f = QFormLayout(d)
        addr = QPlainTextEdit()
        addr.setFixedHeight(90)
        sheet = QComboBox()
        sheet.addItems([s[0] for s in LABEL_SHEETS])
        full = QComboBox()
        full.addItems(["Full page of the same label", "A single label"])
        f.addRow("Address (leave empty to merge fields later)", addr)
        f.addRow("Label sheet", sheet)
        f.addRow("Print", full)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(d.accept)
        box.rejected.connect(d.reject)
        f.addRow(box)
        if not d.exec():
            return
        _n, pw, ph, cols, rows, lw, lh, ml, mt = LABEL_SHEETS[sheet.currentIndex()]
        lines = addr.toPlainText().splitlines() or [""]

        def label():
            return Cell([Para([Run(x, size=11)], "p", 1, False, "", {"after": 0}) for x in lines], pad=(6, 10, 6, 10))
        n = 1 if full.currentIndex() == 1 else rows
        cells = [[label() if (full.currentIndex() == 0 or (r == 0 and c == 0)) else Cell([Para([Run("")])]) for c in range(cols)] for r in range(n)]
        tb = Table(cells, widths=[lw] * cols, heights=[lh] * n, borders=False)
        self._mm()["type"] = "labels"
        self._fresh(Doc("Labels", "", "", [tb], [], {"w": pw, "h": ph, "ml": ml, "mr": ml, "mt": mt, "mb": 18}))
        self._sync_tab()
