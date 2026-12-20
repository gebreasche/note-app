"""The Recognise text window: pick languages and cleanup, watch progress, open the searchable copy."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QProgressBar, QPushButton, QVBoxLayout)

from . import helpers, ocr
from .helpers_gui import ask_and_install
from .tools_gui import Worker

MODES = [("Automatic (recommended)", "auto"), ("Strong: for poor scans and photos", "strong"), ("Off: clean digital pages", "none")]


def default_output(path):
    p = Path(path)
    return str(p.with_name(p.stem + " (searchable).pdf"))


class OcrDialog(QDialog):
    def __init__(self, parent, source, original=None):
        """`source`: the PDF or picture to read; `original`: what the person opened (names the output)."""
        super().__init__(parent)
        self.source = str(source)
        self.result_path = None
        self.stats = None
        self.setWindowTitle("Recognise text")
        self.setModal(True)
        self.setMinimumWidth(520)
        v = QVBoxLayout(self)
        v.setSpacing(10)
        name = Path(original or source).name
        head = QLabel(f"<b>{name}</b><br>Makes a searchable, copyable copy of this file. The pictures stay exactly as "
                      "they are; the recognised words are added invisibly on top. Your original is not changed.")
        head.setWordWrap(True)
        v.addWidget(head)

        v.addWidget(QLabel("Language of the text"))
        row = QHBoxLayout()
        self.eng = QCheckBox("English")
        self.eng.setChecked(True)
        self.amh = QCheckBox("Amharic (አማርኛ)")
        self.amh.setChecked(True)
        self.other = QComboBox()
        self.other.addItem("Another language…", "")
        for code, label in helpers.OCR_LANGS.items():
            if code not in ("eng", "amh"):
                self.other.addItem(label, code)
        row.addWidget(self.eng)
        row.addWidget(self.amh)
        row.addWidget(self.other)
        row.addStretch(1)
        v.addLayout(row)
        hint = QLabel("Both ticked reads pages that mix English and Amharic. Reading is slower with more languages.")
        hint.setObjectName("sub")
        hint.setWordWrap(True)
        v.addWidget(hint)

        v.addWidget(QLabel("Cleanup before reading"))
        self.mode = QComboBox()
        for text, key in MODES:
            self.mode.addItem(text, key)
        self.mode.setToolTip("Evens out shadows, straightens tilted pages, turns sideways pages upright. Only the copy given "
                             "to the reader is cleaned; the pictures you see are never changed.")
        v.addWidget(self.mode)

        v.addWidget(QLabel("Pages"))
        self.pages = QComboBox()
        self.pages.addItem("Only pages without usable text (recommended)", True)
        self.pages.addItem("All pages (replaces text that is already there)", False)
        v.addWidget(self.pages)

        v.addWidget(QLabel("Save the searchable copy as"))
        orow = QHBoxLayout()
        self.out = QLineEdit(default_output(original or source))
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        orow.addWidget(self.out, 1)
        orow.addWidget(browse)
        v.addLayout(orow)

        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setVisible(False)
        v.addWidget(self.bar)
        self.status = QLabel("")
        self.status.setObjectName("sub")
        self.status.setWordWrap(True)
        v.addWidget(self.status)

        brow = QHBoxLayout()
        brow.addStretch(1)
        self.start_btn = QPushButton("Start")
        self.start_btn.setObjectName("primary")
        self.start_btn.clicked.connect(self.start)
        self.cancel_btn = QPushButton("Close")
        self.cancel_btn.clicked.connect(self._cancel)
        brow.addWidget(self.start_btn)
        brow.addWidget(self.cancel_btn)
        v.addLayout(brow)
        self.worker = None

    # --- choices
    def langs(self):
        out = []
        if self.eng.isChecked():
            out.append("eng")
        if self.amh.isChecked():
            out.append("amh")
        extra = self.other.currentData()
        if extra:
            out.append(extra)
        return out

    def _browse(self):
        f, _ = QFileDialog.getSaveFileName(self, "Save searchable copy", self.out.text(), "PDF (*.pdf)")
        if f:
            self.out.setText(f if f.lower().endswith(".pdf") else f + ".pdf")

    # --- running
    def start(self):
        langs = self.langs()
        if not langs:
            QMessageBox.information(self, "Recognise text", "Tick at least one language.")
            return
        dest = self.out.text().strip()
        if not dest:
            return
        if not dest.lower().endswith(".pdf"):
            dest += ".pdf"
        if Path(dest).resolve() == Path(self.source).resolve():          # never overwrite the file being read
            dest = default_output(dest)
        if Path(dest).exists():
            r = QMessageBox.question(self, "Recognise text", f"“{Path(dest).name}” already exists. Replace it?")
            if r != QMessageBox.Yes:
                return
        if not helpers.find_ocr() and not ask_and_install(self, "tesseract", "Reading text from scans needs it."):
            return
        self.dest = dest
        self.start_btn.setEnabled(False)
        for w in (self.eng, self.amh, self.other, self.mode, self.pages, self.out):
            w.setEnabled(False)
        self.cancel_btn.setText("Cancel")
        self.bar.setVisible(True)
        self.status.setText("Starting…")
        mode, only_missing, src = self.mode.currentData(), self.pages.currentData(), self.source
        self.worker = Worker()
        self.worker.progress.connect(self._progress)
        self.worker.finished.connect(self._done)
        self.worker.failed.connect(self._failed)

        def run(job):
            missing = [l for l in langs if not helpers.tessdata_for(l)]
            if missing:
                helpers.ensure_languages(job.sub(0, 0.05), langs)
            return ocr.ocr_document(src, dest, langs, mode, only_missing, job.sub(0.05, 0.95))

        self.worker.start(run)

    def _progress(self, frac, text):
        self.bar.setValue(int(frac * 1000))
        if text:
            self.status.setText(text)

    def _done(self, stats):
        self.stats = stats
        self.result_path = self.dest
        self.bar.setValue(1000)
        mins = stats["seconds"] / 60
        self.status.setText(f"Done: read {stats['ocred']} page(s), {stats['words']} words, average confidence "
                            f"{stats['mean_conf']:.0f}% in {mins:.1f} min." +
                            ("  Low confidence usually means a poor scan: try the Strong cleanup." if stats["mean_conf"] < 70 else "") +
                            (f"  {stats['old_font_pages']} page(s) had text in an old Amharic font; it was replaced by the recognised text."
                             if stats.get("old_font_pages") else "") +
                            ("  The file does not include the font " + ", ".join(stats["unembedded_fonts"][:2]) +
                             ", so the pictures may already show wrong letters; check the result against the original."
                             if stats.get("unembedded_fonts") else ""))
        self.start_btn.setText("Open the searchable copy")
        self.start_btn.setEnabled(True)
        self.start_btn.clicked.disconnect()
        self.start_btn.clicked.connect(self.accept)
        self.cancel_btn.setText("Close")
        self.worker = None

    def _failed(self, msg):
        self.worker = None
        self.bar.setVisible(False)
        for w in (self.eng, self.amh, self.other, self.mode, self.pages, self.out):
            w.setEnabled(True)
        self.start_btn.setEnabled(True)
        self.cancel_btn.setText("Close")
        self.status.setText("Cancelled." if msg == "Cancelled" else "⚠ " + msg)

    def _cancel(self):
        if self.worker:
            self.cancel_btn.setEnabled(False)
            self.status.setText("Cancelling…")
            self.worker.cancel()
            self.cancel_btn.setEnabled(True)
            return
        self.reject()

    def closeEvent(self, ev):  # noqa: N802
        if self.worker:
            self.worker.cancel()
        super().closeEvent(ev)


class BatchOcrDialog(QDialog):
    """Recognise text in many files, one after another. Each result is saved next to its original as
    '<name> (searchable).pdf'; files that already have one are skipped."""

    def __init__(self, parent, files):
        super().__init__(parent)
        from PySide6.QtWidgets import QListWidget, QListWidgetItem
        self.files = [str(f) for f in files]
        self.items = {}
        self.outputs = {}
        self.worker = None
        self.setWindowTitle("Recognise text in several files")
        self.setModal(True)
        self.setMinimumSize(560, 520)
        v = QVBoxLayout(self)
        v.setSpacing(10)
        v.addWidget(QLabel("Each file gets a searchable copy next to it. Your originals are not changed."))
        self.list = QListWidget()
        for f in self.files:
            it = QListWidgetItem(Path(f).name)
            it.setToolTip(f)
            self.list.addItem(it)
            self.items[f] = it
        v.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.eng = QCheckBox("English")
        self.eng.setChecked(True)
        self.amh = QCheckBox("Amharic (አማርኛ)")
        self.amh.setChecked(True)
        self.mode = QComboBox()
        for text, key in MODES:
            self.mode.addItem(text, key)
        row.addWidget(self.eng)
        row.addWidget(self.amh)
        row.addWidget(self.mode, 1)
        v.addLayout(row)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setVisible(False)
        v.addWidget(self.bar)
        self.status = QLabel("")
        self.status.setObjectName("sub")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        brow = QHBoxLayout()
        brow.addStretch(1)
        self.start_btn = QPushButton("Start")
        self.start_btn.setObjectName("primary")
        self.start_btn.clicked.connect(self.start)
        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self._close)
        brow.addWidget(self.start_btn)
        brow.addWidget(self.close_btn)
        v.addLayout(brow)

    def langs(self):
        return (["eng"] if self.eng.isChecked() else []) + (["amh"] if self.amh.isChecked() else [])

    def start(self):
        langs = self.langs()
        if not langs:
            QMessageBox.information(self, "Recognise text", "Tick at least one language.")
            return
        if not helpers.find_ocr() and not ask_and_install(self, "tesseract", "Reading text from scans needs it."):
            return
        self.start_btn.setEnabled(False)
        for w in (self.eng, self.amh, self.mode):
            w.setEnabled(False)
        self.bar.setVisible(True)
        mode, files = self.mode.currentData(), list(self.files)
        self.worker = Worker()
        self.worker.progress.connect(self._progress)
        self.worker.event.connect(self._event)
        self.worker.finished.connect(self._done)
        self.worker.failed.connect(self._failed)
        w = self.worker

        def run(job):
            from .media import Cancelled, MediaError
            helpers.ensure_languages(job.sub(0, 0.02), langs)
            n = len(files)
            for k, f in enumerate(files):
                job.check()
                dest = default_output(f)
                w.event.emit((f, "reading"))
                if Path(dest).exists():
                    w.event.emit((f, "skip", "already has a searchable copy"))
                    continue
                try:
                    st = ocr.ocr_document(f, dest, langs, mode, True, job.sub(0.02 + 0.98 * k / n, 0.98 / n))
                    w.event.emit((f, "ok", f"{st['words']} words, {st['mean_conf']:.0f}% sure", dest))
                except Cancelled:
                    raise
                except MediaError as e:
                    w.event.emit((f, "skip" if "nothing to recognise" in str(e) else "fail", str(e)))
                except Exception as e:  # noqa: BLE001
                    w.event.emit((f, "fail", str(e)))
            return True

        self.worker.start(run)

    def _event(self, ev):
        f, kind = ev[0], ev[1]
        it = self.items.get(f)
        if not it:
            return
        name = Path(f).name
        if kind == "reading":
            it.setText(f"⏳ {name}")
        elif kind == "ok":
            it.setText(f"✔ {name}: {ev[2]}")
            self.outputs[f] = ev[3]
        elif kind == "skip":
            it.setText(f"– {name}: {ev[2]}")
        else:
            it.setText(f"⚠ {name}: {ev[2]}")

    def _progress(self, frac, text):
        self.bar.setValue(int(frac * 1000))
        if text:
            self.status.setText(text)

    def _done(self, _r):
        self.worker = None
        self.bar.setValue(1000)
        self.status.setText(f"Finished: {len(self.outputs)} of {len(self.files)} file(s) made searchable.")
        self.close_btn.setText("Close")

    def _failed(self, msg):
        self.worker = None
        self.status.setText("Stopped." if msg == "Cancelled" else "⚠ " + msg)

    def _close(self):
        if self.worker:
            self.status.setText("Stopping…")
            self.worker.cancel()
            return
        self.accept()

    def closeEvent(self, ev):  # noqa: N802
        if self.worker:
            self.worker.cancel()
        super().closeEvent(ev)
