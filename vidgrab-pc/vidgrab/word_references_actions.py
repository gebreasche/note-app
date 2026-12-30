"""The References tab acting on the new Editor's document: contents, footnotes and endnotes, captions, cross-references,
sources, citations and the bibliography. The work itself is done by editor_refs.py (shared with the old Editor)."""
import bisect

from PySide6.QtGui import QTextCharFormat, QTextCursor

from PySide6.QtWidgets import QInputDialog, QMessageBox

from . import editor_bridge as eb
from . import editor_refs as er
from . import editor_refs_gui as rg


class _Geo:
    """What editor_refs expects of a page view: the text width and which page a height falls on."""
    def __init__(self, canvas):
        self.c = canvas

    @property
    def tw(self):
        return self.c.text_width()

    def page_of(self, y):
        return max(0, bisect.bisect_right(self.c.starts(), y) - 1) // self.c.ncols()


class ReferencesActions:
    # ---- shims for editor_refs
    @property
    def geo(self):
        return _Geo(self)

    @property
    def sources(self):
        return self.meta.setdefault("sources", [])

    # ---- footnotes at the foot of the page
    def _note_doc(self, k, text):
        from PySide6.QtGui import QFont, QTextDocument
        from .word_canvas import NOTE_PT
        d = QTextDocument()
        f = QFont(self.doc.defaultFont())
        f.setPointSizeF(NOTE_PT)
        d.setDefaultFont(f)
        d.setDocumentMargin(0)
        d.setTextWidth(self.text_width())
        d.setPlainText(f"{er.note_label(k)}  {text}")
        return d

    def note_heights(self):
        """Position of each footnote mark -> height its note takes at the foot of the page."""
        out = {}
        for k, (pos, _n, text) in enumerate(er.note_marks(self.doc, False), 1):
            out[pos] = self._note_doc(k, text).size().height()
        return out

    def _draw_footnotes(self, p, k, col, x, y, z):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QPen
        from .word_canvas import NOTE_GAP
        marks = er.note_marks(self.doc, False)
        if not marks:
            return
        lo, hi = self.seg_range(k)
        lay = self.doc.documentLayout()
        mine = []
        for k, (pos, _n, text) in enumerate(marks, 1):
            blk = self.doc.findBlock(pos)
            ln = blk.layout().lineForTextPosition(pos - blk.position())
            top = lay.blockBoundingRect(blk).top() + (ln.y() if ln.isValid() else 0.0)
            if lo <= top < hi or (k == len(self.starts()) - 1 and top >= lo):
                mine.append(self._note_doc(k, text))
        if not mine:
            return
        from .word_canvas import CM_PX
        l, _r, _t, b = self.margins_cm
        _w, ph = self.page_px_at(1.0)
        total = sum(d.size().height() for d in mine)
        top = ph - b * CM_PX - total
        p.save()
        p.setPen(QPen(QColor("#555555"), max(1.0, z)))
        cx = l * CM_PX + col * (self.text_width() + self.col_gap())
        p.drawLine(int(x + cx * z), int(y + (top - NOTE_GAP / 2) * z), int(x + (cx + self.text_width() / 3) * z), int(y + (top - NOTE_GAP / 2) * z))
        p.translate(x + cx * z, y + top * z)
        p.scale(z, z)
        for d in mine:
            d.drawContents(p)
            p.translate(0, d.size().height())
        p.restore()

    def repaginate(self):
        self._dirty = True

    def _refs_done(self, msg=""):
        self.doc.setModified(True)
        self._dirty = True
        self.update()
        self.text_changed.emit()
        if msg:
            self.notice.emit(msg)
        self.refresh_sources_menu()

    def refresh_sources_menu(self):
        page = self._page() if hasattr(self, "_page") else None
        refs = getattr(page, "references", None)
        if refs is not None:
            refs.set_sources([(f"{s.get('author', '')} ({s.get('year', '')}) — {s.get('title', '')}", s["id"])
                              for s in er.real_sources(self.sources)])

    def _edited(self, fn):
        self.cur.beginEditBlock()
        try:
            return fn()
        finally:
            self.cur.endEditBlock()

    # ---- table of contents
    def cmd_toc(self, _style="auto1"):
        n = er.build_toc(self, er._toc_levels(self.doc))
        er.update_fields(self)
        self._refs_done(f"Table of contents: {n} entries." if n else "No headings found: give the headings a Heading style first.")

    def cmd_toc_custom(self, _v=None):
        d = rg.TocDialog(er._toc_levels(self.doc), self.window())
        if d.exec():
            n = er.build_toc(self, d.levels.value())
            er.update_fields(self)
            self._refs_done(f"Table of contents: {n} entries." if n else "No headings found: give the headings a Heading style first.")

    def cmd_toc_remove(self, _v=None):
        reg = er._region(self.doc, "toc")
        if not reg:
            self.notice.emit("There is no table of contents.")
            return
        c = QTextCursor(self.doc)
        c.beginEditBlock()
        c.setPosition(reg[0].position())
        end = reg[1].position() + reg[1].length()
        c.setPosition(min(end, self.doc.characterCount() - 1), QTextCursor.KeepAnchor)
        c.removeSelectedText()
        c.endEditBlock()
        self._refs_done("Table of contents removed.")

    def cmd_toc_update(self, _v=None):
        er.update_fields(self)
        self._refs_done("Fields updated: notes, captions, cross-references, contents, citations and the bibliography.")

    def cmd_toc_add_text(self, level=1):
        blk = self.cur.block()
        c = QTextCursor(blk)
        bf = c.blockFormat()
        bf.setHeadingLevel(int(level))
        c.setBlockFormat(bf)
        self._refs_done()

    # ---- notes
    def _note(self, end):
        text, ok = QInputDialog.getMultiLineText(self.window(), "Endnote" if end else "Footnote", "Note text:")
        if ok and text.strip():
            er.insert_note(self, text.strip(), end)
            self._refs_done()

    def cmd_footnote(self, _v=None):
        self._note(False)

    def cmd_endnote(self, _v=None):
        self._note(True)

    def cmd_note_go(self, which="next_footnote"):
        ends = which.endswith("endnote")
        marks = er.note_marks(self.doc, ends)
        if not marks:
            self.notice.emit("There are no endnotes." if ends else "There are no footnotes.")
            return
        pos = self.cur.position()
        if which.startswith("next"):
            hit = next((m for m in marks if m[0] >= pos), marks[0])
        else:
            hit = next((m for m in reversed(marks) if m[0] + m[1] < pos), marks[-1])
        self.cur.setPosition(hit[0] + hit[1])
        self.ensure_visible()

    def cmd_show_notes(self, _v=None):
        hit = er.note_at(self.doc, self.cur.position())
        if hit is None:
            QMessageBox.information(self.window(), "Show notes", "Put the cursor next to a footnote or endnote number first.")
            return
        text, ok = QInputDialog.getMultiLineText(self.window(), "Edit note", "Note text:", hit[2])
        if ok and er.edit_note(self.doc, hit[0], text.strip()):
            self._refs_done()

    # ---- captions and cross-references
    def cmd_insert_caption(self, _v=None):
        d = rg.CaptionDialog(er.caption_labels(self.doc), self.window())
        if d.exec():
            label, text, below = d.result_values()
            er.insert_caption(self, label, text, below)
            self._refs_done()

    def cmd_figures_table(self, _v=None):
        d = rg.CaptionDialog(er.caption_labels(self.doc), self.window())
        d.setWindowTitle("Table of figures")
        d.text.setEnabled(False)
        d.below.setEnabled(False)
        if d.exec():
            n = er.build_tof(self, d.label.currentText().strip() or "Figure")
            er.update_fields(self)
            self._refs_done(f"Table of figures: {n} entries.")

    def cmd_figures_update(self, _v=None):
        self.cmd_toc_update()

    def cmd_cross_reference(self, _v=None):
        targets = er.ref_targets(self.doc)
        if not targets:
            QMessageBox.information(self.window(), "Cross-reference", "There are no headings or captions to refer to yet.")
            return
        d = rg.CrossRefDialog(targets, self.window())
        if d.exec():
            block, page = d.result_values()
            if block is not None:
                er.insert_xref(self, block, page)
                self._refs_done()

    # ---- sources, citations, bibliography
    def cmd_manage_sources(self, _v=None):
        d = rg.SourcesDialog(self.sources, self.window())
        if d.exec():
            self.sources[:] = d.result_sources()
            er.update_fields(self)
            self._refs_done()

    def cmd_citation_style(self, style):
        er.set_style(self.sources, style)
        er.update_fields(self)
        self._refs_done()

    def _new_source(self, placeholder=False):
        d = rg.SourceDialog(None, self.window())
        if not d.exec():
            return None
        s = d.result_values()
        if placeholder:
            s["title"] = s.get("title") or "Placeholder"
        ids = {x.get("id") for x in self.sources}
        k = 1
        while f"S{k}" in ids:
            k += 1
        s["id"] = f"S{k}"
        self.sources.append(s)
        return s["id"]

    def cmd_citation_new(self, _v=None):
        sid = self._new_source()
        if sid:
            er.insert_citation(self, sid, self.sources)
            self._refs_done()

    def cmd_citation_placeholder(self, _v=None):
        sid = self._new_source(True)
        if sid:
            er.insert_citation(self, sid, self.sources)
            self._refs_done()

    def cmd_citation(self, sid):
        if not sid:
            return
        er.insert_citation(self, sid, self.sources)
        self._refs_done()

    def cmd_bibliography(self, title="Bibliography"):
        if not er.real_sources(self.sources):
            self.cmd_manage_sources()
        if er.real_sources(self.sources):
            er.insert_bibliography(self, self.sources, title if isinstance(title, str) and title else "Bibliography")
            self._refs_done()

    # ---- index and table of authorities
    TOA_CATEGORIES = ["Cases", "Statutes", "Other Authorities", "Rules", "Treatises", "Regulations", "Constitutional Provisions"]

    def page_of_pos(self, pos):
        blk = self.doc.findBlock(pos)
        ln = blk.layout().lineForTextPosition(max(0, pos - blk.position()))
        y = self.doc.documentLayout().blockBoundingRect(blk).top() + (ln.y() if ln.isValid() else 0.0)
        return (max(0, bisect.bisect_right(self.starts(), y) - 1)) // self.ncols() + 1

    def _mark(self, value):
        """Put an index / authorities mark on the selected text (or the word at the cursor)."""
        def fn(f):
            f = QTextCharFormat(f)
            f.setProperty(eb.XE, value)
            return f
        self._chars(fn)
        self.doc.setModified(True)

    def _selected_or_word(self):
        c = QTextCursor(self.cur)
        if not c.hasSelection():
            c.select(QTextCursor.WordUnderCursor)
        return c.selectedText().replace("\u2029", " ").strip()

    def cmd_mark_entry(self, _v=None):
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QLineEdit
        d = QDialog(self.window())
        d.setWindowTitle("Mark Index Entry")
        f = QFormLayout(d)
        main, sub = QLineEdit(self._selected_or_word()), QLineEdit()
        f.addRow("Main entry", main)
        f.addRow("Subentry", sub)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(d.accept)
        box.rejected.connect(d.reject)
        f.addRow(box)
        if d.exec() and main.text().strip():
            self._mark(f"{main.text().strip().replace('|', '/')}|{sub.text().strip().replace('|', '/')}|idx")
            self.notice.emit("Marked for the index. Use Insert Index to build it.")

    def cmd_mark_citation(self, _v=None):
        from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLineEdit
        d = QDialog(self.window())
        d.setWindowTitle("Mark Citation")
        f = QFormLayout(d)
        long, short, cat = QLineEdit(self._selected_or_word()), QLineEdit(), QComboBox()
        cat.addItems(self.TOA_CATEGORIES)
        f.addRow("Long citation", long)
        f.addRow("Short citation", short)
        f.addRow("Category", cat)
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.accepted.connect(d.accept)
        box.rejected.connect(d.reject)
        f.addRow(box)
        if d.exec() and long.text().strip():
            self._mark(f"{long.text().strip().replace('|', '/')}|{short.text().strip().replace('|', '/')}|toa:{cat.currentText()}")
            self.notice.emit("Citation marked. Use Insert Table of Authorities to build the table.")

    def _marks(self, kind_prefix):
        out = []
        for pos, _n, f in er._fragments(self.doc):
            if f.hasProperty(eb.XE):
                a, b, k = (str(f.property(eb.XE)).split("|") + ["", "", ""])[:3]
                if k.startswith(kind_prefix):
                    out.append((a, b, k, self.page_of_pos(pos)))
        return out

    @staticmethod
    def _pages(nums):
        nums = sorted(set(nums))
        runs, i = [], 0
        while i < len(nums):
            j = i
            while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
                j += 1
            runs.append(str(nums[i]) if i == j else (f"{nums[i]}, {nums[j]}" if j == i + 1 else f"{nums[i]}\u2013{nums[j]}"))
            i = j + 1
        return ", ".join(runs)

    def index_paras(self):
        from .docmodel import Para, Run
        tree = {}
        for main, sub, _k, pg in self._marks("idx"):
            tree.setdefault(main, {"": [], "subs": {}})
            (tree[main][""] if not sub else tree[main]["subs"].setdefault(sub, [])).append(pg)
        paras = []
        for main in sorted(tree, key=str.lower):
            pgs = self._pages(tree[main][""])
            paras.append(Para([Run(main + (", " + pgs if pgs else ""))], "p", fmt={"idx": True}))
            for sub in sorted(tree[main]["subs"], key=str.lower):
                paras.append(Para([Run(f"{sub}, {self._pages(tree[main]['subs'][sub])}")], "p", fmt={"idx": True, "left": 18.0}))
        if paras:
            paras[-1].fmt["tocend"] = True
        return paras

    def toa_paras(self, category=""):
        from .docmodel import Para, Run
        by = {}
        for long, short, k, pg in self._marks("toa:"):
            cat = k[4:]
            if category and cat != category:
                continue
            by.setdefault(cat, {}).setdefault(long, []).append(pg)
        paras, tw = [], self.text_width() / eb.PX
        for cat in self.TOA_CATEGORIES:
            if cat not in by:
                continue
            paras.append(Para([Run(cat, b=True)], "p", fmt={"toa": True}))
            for long in sorted(by[cat], key=str.lower):
                paras.append(Para([Run(long), Run("\t"), Run(self._pages(by[cat][long]))], "p", fmt={"toa": True, "tabs": [(round(tw, 1), "right", "dot")]}))
        if paras:
            paras[-1].fmt["tocend"] = True
        return paras

    def _generate(self, key, paras, empty_msg, done_msg):
        if not paras:
            self.notice.emit(empty_msg)
            return
        reg = er._region(self.doc, key)
        if reg:
            er._replace_region(self, reg[0], reg[1], paras)
        else:
            cur = self.cur
            cur.beginEditBlock()
            c = er._new_block_after(cur.block()) if cur.block().text() else cur
            er._insert_paras(self, c, paras)
            cur.endEditBlock()
        self._refs_done(done_msg)

    def cmd_insert_index(self, _v=None):
        self._generate("idx", self.index_paras(), "Nothing is marked yet: select a word and use Mark Entry.", "Index built.")

    def cmd_update_index(self, _v=None):
        if er._region(self.doc, "idx"):
            self.cmd_insert_index()
        else:
            self.notice.emit("There is no index to update.")

    def cmd_insert_toa(self, category=""):
        self._generate("toa", self.toa_paras(category if isinstance(category, str) else ""),
                       "Nothing is marked yet: select a citation and use Mark Citation.", "Table of authorities built.")

    def cmd_update_toa(self, _v=None):
        if er._region(self.doc, "toa"):
            self.cmd_insert_toa()
        else:
            self.notice.emit("There is no table of authorities to update.")
