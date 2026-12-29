"""What the Review tab does: spelling, word count, comments, tracked changes, restricting editing."""
import hashlib

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QAction, QCursor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox,
                               QToolTip, QVBoxLayout)

from . import editor_bridge as eb
from . import editor_review as rv

LANG_NAMES = {"en": "English", "es": "Spanish", "fr": "French", "de": "German", "it": "Italian", "pt": "Portuguese", "ru": "Russian",
              "nl": "Dutch", "ar": "Arabic", "fa": "Persian", "eu": "Basque", "lv": "Latvian"}


class ReviewActions:
    def _init_review(self):
        self.track = ""                  # the author's name while changes are tracked, "" when they are not
        self.author = ""
        self.read_only = False
        self._lock = None                # sha256 of the password that unlocks a restricted document (kept in memory only)
        self.spell_on = True
        self.spell_code = "en"
        self._hl = None
        try:
            self._hl = rv.SpellHighlighter(self.doc, lambda: self.spell_code if self.spell_on else None)
        except Exception:                # the word list is missing: no underlining, the rest works
            self._hl = None

    # ---- shims, so the older review windows (spell checker, goto_change) work with this page
    def textCursor(self):
        return QTextCursor(self.cur)

    def setTextCursor(self, c):
        self.cur = QTextCursor(c)
        self._moved()

    def document(self):
        return self.doc

    def ensureCursorVisible(self):
        self.ensure_visible()

    def _author(self):
        if not self.author:
            self.author = (self.meta.get("author") or "").strip()
        if not self.author:
            import getpass
            try:
                self.author = getpass.getuser() or "Author"
            except Exception:
                self.author = "Author"
        return self.author

    def _personal_path(self):
        files = getattr(self.window(), "files", None) or getattr(self.parent(), "files", None)
        page = self._page()
        if page is not None and page.files.persist():
            return str(page.files._dir("") / "dictionary.txt")
        return None

    def _page(self):
        w = self.parent()
        while w is not None and not hasattr(w, "files"):
            w = w.parent()
        return w

    def refresh_review_state(self):
        revs = bool(rv.revisions(self.doc))
        notes = bool(eb.comment_ranges(self.doc))
        self.review_state.emit(notes, revs)

    # ---------------------------------------------------------------- proofing
    def cmd_spelling(self, _v=None):
        from .editor_review_gui import SpellDialog
        code = self.spell_code or "en"
        try:
            rv.checker(code)
        except Exception:                # noqa: BLE001
            self.page_notice("The dictionary for this language isn't installed.")
            return
        if self._personal_path():
            rv.load_personal(self._personal_path())
        d = SpellDialog(self, code, self._personal_path(), self.window())
        d.exec()
        if self._hl:
            self._hl.rehighlight()

    def cmd_word_count(self, _v=None):
        text = self.doc.toPlainText()
        words = len(text.split())
        chars = len(text.replace("\u2029", "").replace("\n", ""))
        nospace = len("".join(text.split()))
        paras = sum(1 for b in self._all_blocks() if b.text().strip())
        lines = sum(max(1, b.layout().lineCount()) for b in self._all_blocks() if b.layout() is not None)
        if self.cur.hasSelection():
            sel = self.cur.selectedText()
            head = f"Selected: {len(sel.split())} words, {len(sel)} characters\n\n"
        else:
            head = ""
        QMessageBox.information(self.window(), "Word Count", head + f"Pages: {self.pages}\nWords: {words}\nCharacters (no spaces): {nospace}\n"
                                f"Characters (with spaces): {chars}\nParagraphs: {paras}\nLines: {lines}")

    def _all_blocks(self):
        b = self.doc.begin()
        while b.isValid():
            yield b
            b = b.next()

    def cmd_accessibility(self, what):
        if what != "check":
            self.unhandled.emit("accessibility", {"alt_text": "Alt Text", "navigation": "Navigation Pane", "focus": "Focus",
                                                  "options": "Accessibility Options"}.get(what, what))
            return
        m = self.to_model()
        stats, _c = rv.inspect_model(m)
        issues = []
        for b in m.blocks:
            if type(b).__name__ == "Image" and not b.alt:
                issues.append("A picture has no alternative text.")
        if not m.title:
            issues.append("The document has no title (File → Info).")
        if stats["headings"] == 0 and stats["words"] > 400:
            issues.append("A long document without headings is hard to navigate.")
        QMessageBox.information(self.window(), "Check Accessibility",
                                ("Found:\n\n• " + "\n• ".join(issues)) if issues else "No accessibility problems found.")

    def cmd_language(self, what):
        if what != "proofing":
            self.unhandled.emit("language", "Language preferences")
            return
        d = QDialog(self.window())
        d.setWindowTitle("Language")
        form = QFormLayout(d)
        combo = QComboBox()
        for code, name in LANG_NAMES.items():
            combo.addItem(name, code)
        combo.addItem("Do not check spelling", "")
        i = combo.findData(self.spell_code or "")
        combo.setCurrentIndex(max(0, i))
        form.addRow("Proofing language", combo)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(d.accept)
        box.rejected.connect(d.reject)
        form.addRow(box)
        if d.exec():
            self.spell_code = combo.currentData()
            self.meta["lang"] = self.spell_code or ""
            if self._hl:
                self._hl.rehighlight()

    def cmd_geez_layout(self, system=""):
        """Type with an old Ethiopic keyboard layout (Power Ge'ez ...): keys make Unicode Amharic letters."""
        from . import legacy_geez as lg
        self.geez_table = lg.keyboard_table(system) if system else ""
        self._geez_prev = None
        self.page_notice(f"Typing with the {system} layout. Use a Unicode Ethiopic font such as Nyala." if system else "Typing with the normal keyboard.")

    def geez_key(self, e):
        from . import legacy_geez as lg
        t = e.text()
        if not self.geez_table or self.read_only or len(t) != 1 or not t.isprintable() or e.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            self._geez_prev = None
            return False
        c = self.cur
        prev = self._geez_prev if (self._geez_prev and not c.hasSelection() and c.position() == self._geez_prev[0]) else None
        rep, out = lg.type_key(prev[1] if prev else "", t, self.geez_table)
        if out == t and not rep:
            self._geez_prev = None
            return False
        c.beginEditBlock()
        if rep:
            c.deletePreviousChar()
        self.type_text(out)
        c.endEditBlock()
        self._geez_prev = None if rep else (c.position(), t)
        return True

    # ---------------------------------------------------------------- comments
    def cmd_comment_new(self, _v=None):
        note, ok = QInputDialog.getMultiLineText(self.window(), "New Comment", "Comment:")
        if ok and note.strip():
            self._chars(lambda cf: eb.mark_comment(cf, note.strip()))

    def _comment_at(self, pos):
        return next(((a, e, n) for a, e, n in eb.comment_ranges(self.doc) if a <= pos <= e), None)

    def cmd_comment_go(self, which):
        rs = eb.comment_ranges(self.doc)
        if not rs:
            return
        pos = self.cur.selectionEnd() if which == "next" else self.cur.selectionStart()
        if which == "next":
            pick = next((r for r in rs if r[0] >= pos and not (r[0] == self.cur.selectionStart() and self.cur.hasSelection())), rs[0])
        else:
            pick = next((r for r in reversed(rs) if r[1] <= pos and r[0] < pos), rs[-1])
        self.cur.setPosition(pick[0])
        self.cur.setPosition(pick[1], QTextCursor.KeepAnchor)

    def cmd_comment_delete(self, which):
        if which == "one":
            hit = self._comment_at(self.cur.position())
            if hit is None:
                return
            ranges = [hit]
        else:
            ranges = eb.comment_ranges(self.doc)
        for a, e, _n in sorted(ranges, reverse=True):
            for s, en, f in sorted(rv._frags(self.doc, a, e), key=lambda w: w[0], reverse=True):
                if f.hasProperty(eb.COMMENT):
                    f2 = QTextCharFormat(f)
                    f2.clearProperty(eb.COMMENT)
                    f2.setToolTip("")
                    f2.setUnderlineStyle(QTextCharFormat.NoUnderline)
                    rv._set(self.doc, s, en, f2)

    def cmd_show_comments(self, how):
        self.pane_requested.emit("comments")

    def cmd_review_pane(self, how):
        self.pane_requested.emit("changes")

    # ---------------------------------------------------------------- tracked changes
    def cmd_track_changes(self, on):
        self.track = self._author() if on else ""

    def _track_delete(self, a, b, cursor_after):
        end = rv.mark_range(self.doc, a, b, "del", self.track)
        self.cur.setPosition(end if cursor_after else a)

    def tracked_insert(self, text):
        c = self.cur
        c.beginEditBlock()
        if c.hasSelection():
            a, b = c.selectionStart(), c.selectionEnd()
            self._track_delete(a, b, True)
        f = QTextCharFormat(self.cur.charFormat())
        if f.hasProperty(eb.REV):
            eb.unmark_revision(f)
        eb.mark_revision(f, rv.new_rev("ins", self.track))
        self.cur.insertText(text, f)
        c.endEditBlock()

    def tracked_remove(self, step):
        """Backspace/Delete while tracking: the text is marked as deleted, not removed."""
        c = self.cur
        if not c.hasSelection():
            c.movePosition(step, QTextCursor.KeepAnchor)
        if not c.hasSelection():
            return
        a, b = c.selectionStart(), c.selectionEnd()
        back = step in (QTextCursor.PreviousWord, QTextCursor.PreviousCharacter)
        self._track_delete(a, b, not back)

    def _change_range(self):
        c = self.cur
        if c.hasSelection():
            return c.selectionStart(), c.selectionEnd()
        p = c.position()
        for s, e, *_x in rv.revisions(self.doc):
            if s <= p <= e:
                return s, e
        return None

    def cmd_change(self, v):
        what, _x, where = v.partition(":")
        accept = what == "accept"
        if where in ("shown", "all", "stop"):
            rv.resolve(self.doc, 0, self.doc.characterCount(), accept)
            if where == "stop":
                self.track = ""
                self.tracking_off.emit()
        else:
            r = self._change_range()
            if r is None:
                rv.goto_change(self, True)
            else:
                rv.resolve(self.doc, r[0], r[1], accept)
                if where == "next":
                    self.cur.setPosition(min(r[0], self.doc.characterCount() - 1))
                    rv.goto_change(self, True)

    def cmd_change_go(self, which):
        if rv.goto_change(self, which == "next") is None:
            self.page_notice("There are no tracked changes.")

    # ---------------------------------------------------------------- protect
    def cmd_restrict_editing(self, _v=None):
        if self.read_only:
            if self._lock:
                pw, ok = QInputDialog.getText(self.window(), "Stop Protection", "Password:", QLineEdit.Password)
                if not ok or hashlib.sha256(pw.encode()).hexdigest() != self._lock:
                    self.page_notice("That password is not right." if ok else "")
                    return
            self.read_only, self._lock = False, None
            self.page_notice("Editing is allowed again.")
            return
        d = QDialog(self.window())
        d.setWindowTitle("Restrict Editing")
        v = QVBoxLayout(d)
        v.addWidget(QLabel("No changes (read only). Add a password if only you should be able to turn this off.\n"
                           "The password is only kept while this document is open."))
        pw = QLineEdit()
        pw.setEchoMode(QLineEdit.Password)
        pw.setPlaceholderText("Password (optional)")
        v.addWidget(pw)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(d.accept)
        box.rejected.connect(d.reject)
        v.addWidget(box)
        if d.exec():
            self.read_only = True
            self._lock = hashlib.sha256(pw.text().encode()).hexdigest() if pw.text() else None
            self.page_notice("This document is now read only.")

    # ---------------------------------------------------------------- right-click menu and tooltips
    def contextMenuEvent(self, e):
        pos = self.pos_at(e.pos())
        if pos >= 0 and not self.cur.hasSelection():
            self.cur.setPosition(pos)
            self._moved()
        m = QMenu(self)
        code = self.spell_code if self.spell_on else None
        if code and pos >= 0:
            blk = self.doc.findBlock(pos)
            for mt in rv.WORD.finditer(blk.text()):
                a = blk.position() + mt.start()
                if a <= pos <= a + len(mt.group()) and rv.is_misspelled(mt.group(), code):
                    word = mt.group()
                    for s in rv.suggestions(word, code, 5) or []:
                        act = m.addAction(s)
                        act.triggered.connect(lambda _=False, s=s, a=a, n=len(word): self._replace_range(a, n, s))
                    m.addAction("Ignore all").triggered.connect(lambda _=False, w=word: (rv.ignored.add(w.lower()), self._hl and self._hl.rehighlight()))
                    m.addAction("Add to dictionary").triggered.connect(
                        lambda _=False, w=word: (rv.add_personal(w, self._personal_path()), self._hl and self._hl.rehighlight()))
                    m.addSeparator()
                    break
        for name, cmd in (("Cut", "cut"), ("Copy", "copy"), ("Paste", "paste")):
            a = m.addAction(name)
            a.triggered.connect(lambda _=False, c=cmd: self.do(c, "keep" if c == "paste" else None))
            a.setEnabled(not self.read_only or c == "copy")
        m.addSeparator()
        m.addAction("Select All").triggered.connect(lambda: self.do("select_all"))
        if self._comment_at(self.cur.position()):
            m.addSeparator()
            m.addAction("Delete Comment").triggered.connect(lambda: self.do("comment_delete", "one"))
        r = self._change_range()
        if r is not None:
            m.addSeparator()
            m.addAction("Accept Change").triggered.connect(lambda: self.do("change", "accept:this"))
            m.addAction("Reject Change").triggered.connect(lambda: self.do("change", "reject:this"))
        m.exec(e.globalPos())

    def _replace_range(self, a, n, text):
        c = QTextCursor(self.doc)
        c.setPosition(a)
        c.setPosition(a + n, QTextCursor.KeepAnchor)
        c.insertText(text)
        self._moved()

    def event(self, e):
        if e.type() == QEvent.ToolTip:
            pos = self.pos_at(e.pos())
            tip = ""
            if pos >= 0:
                c = QTextCursor(self.doc)
                c.setPosition(min(pos + 1, self.doc.characterCount() - 1))
                cf = c.charFormat()
                tip = cf.toolTip() or (cf.anchorHref() if cf.isAnchor() else "")
            if tip:
                QToolTip.showText(e.globalPos(), tip, self)
            else:
                QToolTip.hideText()
            return True
        return super().event(e)
