"""Transcribe tool page: speech to text (English, Amharic, mixed, other languages), fully offline."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QMessageBox, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from . import media, transcribe as tr
from .tools_gui import ConvRow, FolderField, ProgressBlock, Worker, card, label, local_media, media_files_in


class TrRow(ConvRow):
    """A file row with its own language mode."""

    def __init__(self, page, path):
        super().__init__(page, path)
        self.mode = QComboBox()
        self.mode.addItems(tr.MODES)
        self.lang = QComboBox()
        self.lang.addItems(list(tr.LANGS))
        self.lang.setVisible(False)
        self.mode.currentTextChanged.connect(lambda t: self.lang.setVisible(t == tr.MODE_OTHER))
        lay = self.layout()
        lay.insertWidget(1, self.mode)
        lay.insertWidget(2, self.lang)

    def lang_code(self):
        return tr.LANGS[self.lang.currentText()]


class TranscribePage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.rows, self.worker, self._todo, self._cur = win, [], None, [], 0
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)
        top = QHBoxLayout()
        top.addWidget(label("Add audio or video files (any length). Pick the language of each file.", "sub"), 1)
        for text, fn in (("Add files…", self.add_dialog), ("Add folder…", self.add_folder), ("Clear", self.clear)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            top.addWidget(b)
        v.addLayout(top)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        host = QWidget()
        self.rows_lay = QVBoxLayout(host)
        self.rows_lay.setContentsMargins(0, 4, 6, 4)
        self.rows_lay.setSpacing(8)
        self.empty = label("🎙\n\nNo files yet.\nAdd audio or video to turn the speech into text.", "empty")
        self.empty.setAlignment(Qt.AlignCenter)
        self.rows_lay.addWidget(self.empty)
        self.rows_lay.addStretch(1)
        self.scroll.setWidget(host)
        v.addWidget(self.scroll, 1)

        opt = card()
        g = QVBoxLayout(opt)
        g.setContentsMargins(14, 12, 14, 12)
        r1 = QHBoxLayout()
        self.setall = QComboBox()
        self.setall.addItem("Set every file to…")
        self.setall.addItems(tr.MODES)
        self.setall.currentIndexChanged.connect(self._set_all)
        self.model = QComboBox()
        self.model.addItems(list(tr.MODELS))
        self.model.currentTextChanged.connect(self._refresh)
        self.task = QComboBox()
        self.task.addItems(["Write what is said (original language)", "Translate into English (Whisper)"])
        for text, w in (("Language mode", self.setall), ("Accuracy / speed", self.model), ("Result", self.task)):
            col = QVBoxLayout()
            col.addWidget(label(text))
            col.addWidget(w)
            r1.addLayout(col)
        r1.addStretch(1)
        g.addLayout(r1)

        r2 = QHBoxLayout()
        col = QVBoxLayout()
        col.addWidget(label("Save as"))
        boxes = QHBoxLayout()
        self.fmt_boxes = {}
        for name in tr.OUTPUTS:
            cb = QCheckBox(name)
            cb.setChecked(name in ("TXT", "SRT"))
            cb.setToolTip({"TXT": "Plain text", "SRT": "Subtitles with timestamps (works in most video players)",
                           "VTT": "Web subtitles", "DOCX": "Word document"}[name])
            boxes.addWidget(cb)
            self.fmt_boxes[name] = cb
        col.addLayout(boxes)
        r2.addLayout(col)
        col = QVBoxLayout()
        col.addWidget(label("Save in"))
        self.out = FolderField("Same folder as each original file")
        col.addWidget(self.out)
        r2.addLayout(col, 1)
        self.go = QPushButton("Transcribe")
        self.go.setObjectName("primary")
        self.go.setStyleSheet("padding: 12px 26px; font-size: 14px;")
        self.go.clicked.connect(self.start)
        r2.addWidget(self.go, 0, Qt.AlignBottom)
        g.addLayout(r2)
        self.hint = label("", "sub", True)
        g.addWidget(self.hint)
        v.addWidget(opt)
        self.prog = ProgressBlock(self.cancel_run)
        v.addWidget(self.prog)
        self._refresh()

    # --- options
    def _refresh(self, *_):
        label_ = self.model.currentText()
        ready = tr.model_path(label_) is not None
        engine = tr.whisper_exe() is not None
        if not engine:
            self.hint.setText("⚠ The speech engine is missing from this install.")
        elif ready:
            self.hint.setText("✓ Speech model is on this PC. Everything runs offline. Long files take a while — "
                              "the large model can take about as long as the recording itself or more.")
        else:
            self.hint.setText(f"The speech model ({tr.MODELS[label_][1]}) is downloaded once, the first time you "
                              "transcribe. After that it works offline. Amharic is much less accurate than English "
                              "— treat the text as a draft to proofread.")

    def _set_all(self, i):
        if i <= 0:
            return
        mode = self.setall.itemText(i)
        for r in self.rows:
            r.mode.setCurrentText(mode)
        self.setall.blockSignals(True)
        self.setall.setCurrentIndex(0)
        self.setall.blockSignals(False)

    # --- files
    def add_files(self, paths):
        have = {r.path for r in self.rows}
        for p in local_media(paths):
            if p in have:
                continue
            r = TrRow(self, p)
            self.rows.append(r)
            self.rows_lay.insertWidget(self.rows_lay.count() - 1, r)
        self.empty.setVisible(not self.rows)

    def add_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Choose files to transcribe", "", media.MEDIA_FILTER)
        self.add_files(files)

    def add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Choose a folder")
        if d:
            self.add_files(media_files_in(d))

    def remove_row(self, row):
        if self.worker and row in self._todo:
            return
        self.rows.remove(row)
        row.setParent(None)
        row.deleteLater()
        self.empty.setVisible(not self.rows)

    def clear(self):
        if self.worker:
            return
        for r in list(self.rows):
            self.remove_row(r)

    # --- run
    def start(self):
        todo = [r for r in self.rows if r.state != "done"]
        if not todo:
            self.prog.idle("Add some files first.")
            return
        formats = [n for n, cb in self.fmt_boxes.items() if cb.isChecked()]
        if not formats:
            self.prog.idle("Choose at least one format to save as (TXT, SRT…).")
            return
        if not tr.whisper_exe():
            self.prog.idle("The speech engine is missing from this install.")
            return
        label_ = self.model.currentText()
        if not tr.model_path(label_):
            ask = QMessageBox.question(
                self, "One-time download",
                f"The speech model needs a one-time download of {tr.MODELS[label_][1]}.\n\nDownload it now? It is "
                "kept on this PC, and after that transcribing works offline.")
            if ask != QMessageBox.Yes:
                return
        self._run(todo, formats, label_)

    def _run(self, todo, formats, model_label):
        task = "translate" if self.task.currentIndex() == 1 else "transcribe"
        outdir = self.out.path()
        self._todo, self._cur = todo, 0
        for r in todo:
            r.state, r.bar.hide(), r.show_btn.hide()
            r.info.setText("Waiting…")
        plan = [(r.path, r.mode.currentText(), r.lang_code()) for r in todo]
        self.worker = w = Worker()
        w.progress.connect(self._on_progress)
        w.event.connect(self._on_event)
        w.finished.connect(self._on_finished)
        w.failed.connect(self._on_failed)
        self.go.setEnabled(False)
        self.prog.running()

        def work(job):
            if not tr.model_path(model_label):
                w.event.emit(("model", -1))
                tr.download_model(model_label, job)
            for i, (path, mode, code) in enumerate(plan):
                job.check()
                w.event.emit(("start", i))
                try:
                    paths, _ = tr.transcribe_file(path, outdir or str(Path(path).parent), mode, code, model_label,
                                                  task, formats, job)
                    w.event.emit(("done", i, paths))
                except media.Cancelled:
                    raise
                except Exception as e:  # noqa: BLE001
                    w.event.emit(("fail", i, str(e)))
            return len(plan)

        w.start(work)

    def _on_event(self, ev):
        kind, i = ev[0], ev[1]
        if kind == "model":
            self.prog.update_to(0, "Downloading the speech model…")
            return
        row = self._todo[i]
        if kind == "start":
            self._cur = i
            row.info.setText("Listening…")
            row.set_progress(0)
        elif kind == "done":
            row.set_done(ev[2][0])
            row.info.setText("✓ Saved " + ", ".join(Path(p).suffix.upper().lstrip(".") for p in ev[2])
                             + " next to " + Path(ev[2][0]).name)
        else:
            row.set_failed(ev[2])

    def _on_progress(self, f, text):
        if not self._todo:
            return
        n = max(1, len(self._todo))
        if self._cur < len(self._todo) and self._todo[self._cur].state not in ("done", "failed"):
            self._todo[self._cur].set_progress(f)
            self.prog.update_to((self._cur + f) / n, f"File {self._cur + 1} of {n} · {text}")
        else:
            self.prog.update_to(f, text)

    def _on_finished(self, n):
        ok = sum(1 for r in self._todo if r.state == "done")
        self.prog.idle(f"Finished: {ok} of {n} transcribed." + ("" if ok == n else " Some files had problems."))
        self._end()

    def _on_failed(self, msg):
        for r in self._todo:
            if r.state not in ("done", "failed"):
                r.state = "ready"
                r.bar.hide()
                r.info.setText("Stopped")
        self.prog.idle("Cancelled." if msg == "Cancelled" else "Problem: " + msg)
        self._end()

    def _end(self):
        self.worker, self._todo = None, []
        self.go.setEnabled(True)
        self._refresh()

    def cancel_run(self):
        if self.worker:
            self.prog.cancel.setEnabled(False)
            self.worker.cancel()
