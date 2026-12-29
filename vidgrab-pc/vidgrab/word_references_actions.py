"""The References tab acting on the new Editor's document: contents, footnotes and endnotes, captions, cross-references,
sources, citations and the bibliography. The work itself is done by editor_refs.py (shared with the old Editor)."""
import bisect

from PySide6.QtGui import QTextCursor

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
        return max(0, bisect.bisect_right(self.c.starts(), y) - 1)


class ReferencesActions:
    # ---- shims for editor_refs
    @property
    def geo(self):
        return _Geo(self)

    @property
    def sources(self):
        return self.meta.setdefault("sources", [])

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
