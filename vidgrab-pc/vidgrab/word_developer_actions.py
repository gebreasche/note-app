"""The Developer tab acting on the new Editor's document: content controls (form fields) — check box, drop-down list, combo box,
date picker, plain and rich text — that can be filled in by clicking them, and their Properties. Saved in DOCX as content controls."""
import json

from PySide6.QtCore import QDate, QPoint, QRectF
from PySide6.QtGui import QColor, QCursor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (QCalendarWidget, QDialog, QDialogButtonBox, QFormLayout, QInputDialog, QLineEdit, QMenu, QPlainTextEdit,
                               QWidgetAction)

from . import editor_bridge as eb
from . import editor_refs as er

PLACEHOLDER = {"plain": "Click or tap here to enter text.", "rich": "Click or tap here to enter text.", "check": "\u2610",
               "dropdown": "Choose an item.", "combo": "Choose an item.", "date": "Click or tap to enter a date."}
UNBUILT = {"picture": "Picture content control", "blocks": "Building block gallery control", "repeat": "Repeating section control"}


class DeveloperActions:
    def cc_ranges(self):
        out = []
        for pos, n, f in er._fragments(self.doc):
            if f.hasProperty(eb.CC):
                d = self._cc_data(f.property(eb.CC))
                if d:
                    if out and out[-1][1] == pos and out[-1][2] == f.property(eb.CC):
                        out[-1][1] = pos + n
                    else:
                        out.append([pos, pos + n, f.property(eb.CC), d])
        return out

    @staticmethod
    def _cc_data(raw):
        try:
            d = json.loads(raw)
            return d if isinstance(d, dict) and d.get("kind") else None
        except (TypeError, ValueError):
            return None

    def cc_at(self, pos):
        return next((r for r in self.cc_ranges() if r[0] <= pos <= r[1] and (r[0] < pos or pos == r[0] == r[1] or pos <= r[1])), None) \
            if pos >= 0 else None

    def _write_control(self, a, b, text, data, ph=None):
        """Replace a..b by `text` marked as a control with `data`."""
        c = QTextCursor(self.doc)
        c.beginEditBlock()
        c.setPosition(a)
        c.setPosition(b, QTextCursor.KeepAnchor)
        f = QTextCharFormat(c.charFormat()) if c.hasSelection() else QTextCharFormat(self.cur.charFormat())
        d = dict(data)
        if ph is not None:
            d["ph"] = ph
        f.setProperty(eb.CC, json.dumps(d, ensure_ascii=False))
        if d.get("ph"):
            f.setForeground(QColor("#7a8580"))
        else:
            f.clearForeground() if f.foreground().color().name() == "#7a8580" else None
        c.insertText(text, f)
        c.endEditBlock()
        self._after_text()
        return c.position()

    def cmd_content_control(self, kind):
        if kind in UNBUILT:
            self.notice.emit(f"{UNBUILT[kind]} is not available yet.")
            return
        data = {"kind": kind, "title": ""}
        if kind in ("dropdown", "combo"):
            text, ok = QInputDialog.getMultiLineText(self.window(), "Choices", "One choice on each line:", "Choice 1\nChoice 2\nChoice 3")
            if not ok or not text.strip():
                return
            data["items"] = [x.strip() for x in text.splitlines() if x.strip()]
        if kind == "check":
            data["checked"] = False
        a = self.cur.selectionStart() if self.cur.hasSelection() else self.cur.position()
        b = self.cur.selectionEnd() if self.cur.hasSelection() else a
        text = self.cur.selectedText() if (self.cur.hasSelection() and kind in ("plain", "rich")) else PLACEHOLDER[kind]
        end = self._write_control(a, b, text, data, ph=not (self.cur.hasSelection() and kind in ("plain", "rich")) and kind != "check")
        self.cur.setPosition(end)
        self.cur.setCharFormat(QTextCharFormat())

    def cmd_design_mode(self, on=True):
        self.design_mode = bool(on)
        self.update()

    def cmd_control_properties(self, _v=None):
        r = self.cc_at(self.cur.position())
        if not r:
            self.notice.emit("Click inside a content control first.")
            return
        d = dict(r[3])
        dlg = QDialog(self.window())
        dlg.setWindowTitle("Content Control Properties")
        f = QFormLayout(dlg)
        title = QLineEdit(d.get("title", ""))
        f.addRow("Title", title)
        items = QPlainTextEdit("\n".join(d.get("items", [])))
        if d["kind"] in ("dropdown", "combo"):
            f.addRow("Choices", items)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(dlg.accept)
        box.rejected.connect(dlg.reject)
        f.addRow(box)
        if dlg.exec():
            d["title"] = title.text().strip()
            if d["kind"] in ("dropdown", "combo"):
                d["items"] = [x.strip() for x in items.toPlainText().splitlines() if x.strip()]
            text = self.doc.toPlainText()[r[0]:r[1]]
            self._write_control(r[0], r[1], text, d, ph=d.get("ph", False))

    # ---- using a control
    def click_control(self, pos, global_pos=None):
        """A click inside a control: toggles a check box, opens a list or the calendar, selects a placeholder. -> True when handled."""
        r = self.cc_at(pos)
        if not r:
            return False
        a, b, _raw, d = r
        kind = d["kind"]
        gp = global_pos or QCursor.pos()
        if kind == "check":
            on = not d.get("checked", False)
            d["checked"] = on
            self._write_control(a, b, "\u2612" if on else "\u2610", d, ph=False)
            return True
        if kind in ("dropdown", "combo"):
            m = QMenu(self)
            for it in d.get("items", []):
                m.addAction(it, lambda it=it: self._write_control(a, b, it, d, ph=False))
            if kind == "combo":
                m.addSeparator()
                m.addAction("Type your own…", lambda: self._type_into(a, b, d))
            m.exec(gp)
            return True
        if kind == "date":
            m = QMenu(self)
            cal = QCalendarWidget()
            wa = QWidgetAction(m)
            wa.setDefaultWidget(cal)
            m.addAction(wa)
            cal.clicked.connect(lambda q: (self._write_control(a, b, q.toString("d MMMM yyyy"), d, ph=False), m.close()))
            m.exec(gp)
            return True
        if d.get("ph"):                                   # a placeholder: the next thing typed replaces all of it
            self.cur.setPosition(a)
            self.cur.setPosition(b, QTextCursor.KeepAnchor)
            return True
        return False

    def _type_into(self, a, b, d):
        text, ok = QInputDialog.getText(self.window(), "Combo box", "Text:")
        if ok and text.strip():
            self._write_control(a, b, text.strip(), d, ph=False)

    def cc_boxes(self, lo, hi):
        """Rectangles (in the text column) behind the controls that sit between lo and hi — drawn as a soft box."""
        out = []
        for a, b, _raw, d in self.cc_ranges():
            if b <= a:
                continue
            r1, r2 = self.cursor_rect(self._cur_at(a)), self.cursor_rect(self._cur_at(b))
            if lo <= r1.top() < hi and abs(r1.top() - r2.top()) < 2:
                out.append(QRectF(r1.left(), r1.top(), max(6.0, r2.left() - r1.left()), r1.height()))
        return out

    def _cur_at(self, pos):
        c = QTextCursor(self.doc)
        c.setPosition(pos)
        return c
