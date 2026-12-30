"""The PDF tab acting on the new Editor's document: Create PDF with the Preferences, one PDF per person for a mail merge, and bringing
the comments of a reviewed PDF in. The passwords of the Preferences are used for the file being made and never stored or logged."""
import os
import tempfile
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QTextCursor
from PySide6.QtWidgets import QFileDialog, QMessageBox

from . import editor_bridge as eb
from .docmodel import Para


class PdfActions:
    def _pdf_prefs(self, v):
        from .word_pdf import DEFAULTS
        p = self._page()
        base = getattr(getattr(p, "pdf_tab", None), "prefs", DEFAULTS)
        return {**DEFAULTS, **(v if isinstance(v, dict) else base)}

    def cmd_pdf_preferences(self, _v=None):
        pass                                           # the tab already stored the new settings

    def make_pdf(self, model, prefs, dest):
        """Write `model` as a PDF to `dest` with the Preferences; -> list of notes about things that could not be done."""
        from . import docwrite
        notes = []
        fd, tmp = tempfile.mkstemp(suffix=".pdf")
        os.close(fd)
        try:
            docwrite.WRITERS["pdf"](model, tmp, page="A4")
            data = Path(tmp).read_bytes()
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
        import pymupdf
        d = pymupdf.open(stream=data, filetype="pdf")
        try:
            if prefs.get("bookmarks", True):
                toc, last = [], 0
                for b in model.blocks:
                    if isinstance(b, Para) and b.kind == "h" and b.text.strip() and (prefs.get("bookmark_levels") or [1, 2, 3]).count(min(3, b.level)):
                        title = b.text.strip()
                        for pn in range(last, d.page_count):
                            if d[pn].search_for(title[:40]):
                                last = pn
                                toc.append([min(len(toc) and toc[-1][0] + 1 or 1, b.level), title[:120], pn + 1])
                                break
                if toc:
                    toc[0][0] = 1
                    d.set_toc(toc)
            opts = dict(garbage=4, deflate=True) if prefs.get("preset") == "Smallest File Size" else dict(garbage=3, deflate=True)
            if prefs.get("pdfa"):
                notes.append("PDF/A is not supported, so this is a normal PDF.")
            data = d.tobytes(**opts)
        finally:
            d.close()
        if prefs.get("open_password") or prefs.get("restrict"):
            from . import pdfprotect
            allow = {"print": prefs.get("allow_printing", True), "copy": prefs.get("allow_copying", True),
                     "edit": prefs.get("allow_editing", True), "annotate": prefs.get("allow_editing", True)} if prefs.get("restrict") else {}
            data = pdfprotect.process(data, options={"user_pw": prefs.get("open_password", ""),
                                                      "owner_pw": prefs.get("permissions_password", ""), "allow": allow})
        Path(dest).write_bytes(data)
        return notes

    def _pdf_name(self):
        files = getattr(self._page(), "files", None)
        path = getattr(files, "path", "") or ""
        return (Path(path).with_suffix(".pdf") if path else Path(self.meta.get("title") or "Document").with_suffix(".pdf")).as_posix()

    def cmd_create_pdf(self, v=None):
        prefs = self._pdf_prefs(v)
        dest, _ = QFileDialog.getSaveFileName(self.window(), "Create PDF", self._pdf_name(), "PDF (*.pdf)")
        if not dest:
            return
        if not dest.lower().endswith(".pdf"):
            dest += ".pdf"
        try:
            model = self.to_model(Path(dest).stem)
            notes = self.make_pdf(model, prefs, dest)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self.window(), "Create PDF", f"The PDF could not be made: {e}")
            return
        self.notice.emit(f"✓ Created {Path(dest).name}" + (" — " + " ".join(notes) if notes else ""))
        if prefs.get("view_result", True):
            QDesktopServices.openUrl(QUrl.fromLocalFile(dest))

    def cmd_merge_to_pdf(self, v=None):
        prefs = self._pdf_prefs(v)
        if not self._records():
            QMessageBox.information(self.window(), "Mail Merge", "Connect a recipient list first (Mailings → Select Recipients).")
            return
        folder = QFileDialog.getExistingDirectory(self.window(), "Folder for the PDFs")
        if not folder:
            return
        n = 0
        for i in range(len(self._records())):
            rec = self._records()[i]
            name = "".join(ch for ch in (rec[0] if rec else "") if ch.isalnum() or ch in " _-").strip() or "Person"
            try:
                self.make_pdf(self.merged_model(only=i), {**prefs, "view_result": False}, str(Path(folder) / f"{i + 1:03d} {name}.pdf"))
                n += 1
            except Exception as e:  # noqa: BLE001
                QMessageBox.warning(self.window(), "Mail Merge", f"Stopped at person {i + 1}: {e}")
                break
        self.notice.emit(f"✓ Made {n} PDF files in {Path(folder).name}")

    def cmd_import_pdf_comments(self, _v=None):
        f, _ = QFileDialog.getOpenFileName(self.window(), "Import comments from a PDF", "", "PDF (*.pdf)")
        if not f:
            return
        import pymupdf
        try:
            d = pymupdf.open(f)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self.window(), "Comments", f"This PDF can't be opened: {e}")
            return
        added = 0
        try:
            for page in d:
                for a in page.annots() or []:
                    note = (a.info.get("content") or "").strip()
                    if not note:
                        continue
                    who = a.info.get("title") or ""
                    text = ""
                    if a.type[1] in ("Highlight", "Underline", "StrikeOut", "Squiggly"):
                        r = a.rect
                        words = [w for w in page.get_text("words", clip=r + (-2, -2, 2, 2))
                                 if r.x0 - 1 <= (w[0] + w[2]) / 2 <= r.x1 + 1 and r.y0 - 1 <= (w[1] + w[3]) / 2 <= r.y1 + 1]
                        text = " ".join(w[4] for w in words)
                    hit = self.doc.find(text.split("\n")[0][:60]) if text else QTextCursor()
                    c = QTextCursor(self.doc)
                    if hit.isNull() or not hit.hasSelection():
                        c.setPosition(0)
                        c.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
                    else:
                        c = hit
                    self.cur.setPosition(c.selectionStart())
                    self.cur.setPosition(c.selectionEnd(), QTextCursor.KeepAnchor)
                    self._chars(lambda cf, n=(f"{who}: " if who else "") + note: eb.mark_comment(cf, n))
                    added += 1
        finally:
            d.close()
        self.cur.clearSelection()
        self.refresh_review_state()
        self.notice.emit(f"{added} comments brought in." if added else "That PDF has no comments to bring in.")
