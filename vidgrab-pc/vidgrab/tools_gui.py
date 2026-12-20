"""The Tools page: Convert, Cut, Merge and Audiobook chapters (all offline)."""
import os
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView,
    QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QPushButton,
    QScrollArea, QSlider, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import chapters as chp
from . import media, speech
from .player import PlayerDialog
from .widgets import ElidedLabel, FlowLayout, fmt_size, open_path, reveal, run_bg

SAME_SRC = "Same as source (instant, no quality loss)"
SAME_IN = "Same as inputs (instant, no quality loss)"


# ------------------------------------------------------------------ helpers
class Worker(QObject):
    """Runs fn(job) in a thread; reports back on the GUI thread through signals."""
    progress = Signal(float, str)
    event = Signal(object)
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self):
        super().__init__()
        self.job = media.Job(lambda f, t: self.progress.emit(f, t))

    def start(self, fn):
        def run():
            try:
                res = fn(self.job)
            except media.Cancelled:
                self.failed.emit("Cancelled")
                return
            except Exception as e:  # noqa: BLE001
                self.failed.emit(str(e) or e.__class__.__name__)
                return
            self.finished.emit(res)

        threading.Thread(target=run, daemon=True).start()

    def cancel(self):
        self.job.cancel()


def card():
    f = QFrame()
    f.setObjectName("card")
    return f


def label(text, name="sub", wrap=False):
    l = QLabel(text)
    l.setObjectName(name)
    l.setWordWrap(wrap)
    return l


def media_files_in(folder):
    exts = media.AUDIO_EXTS | media.VIDEO_EXTS
    return sorted((p for p in Path(folder).rglob("*") if p.suffix.lower() in exts and p.is_file()),
                  key=lambda p: media.natural_key(str(p)))


def local_media(paths):
    exts = media.AUDIO_EXTS | media.VIDEO_EXTS
    return [str(p) for p in paths if Path(p).suffix.lower() in exts]


class FolderField(QWidget):
    def __init__(self, placeholder):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        b = QPushButton("Browse…")
        b.clicked.connect(self._browse)
        lay.addWidget(self.edit, 1)
        lay.addWidget(b)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Choose a folder", self.edit.text())
        if d:
            self.edit.setText(d)

    def path(self):
        return self.edit.text().strip()


def close_button(page, tip="Remove this file from the tool. The original file is not touched."):
    """The ✕ that empties a single-file page once you are done with it (its page must have close_file())."""
    b = QPushButton("✕ Close file")
    b.setToolTip(tip)
    b.setEnabled(False)
    b.clicked.connect(lambda: page.close_file())
    return b


def confirm_discard(page, changes):
    """True when it is fine to close the page's file: nothing was changed, or the person says changes may be lost."""
    if not changes:
        return True
    return QMessageBox.question(page, "Close file", "Close this file? Changes you have not saved will be lost. "
                                "The original file is not touched.") == QMessageBox.Yes


class ProgressBlock(QWidget):
    """Progress bar + status line + cancel button."""

    def __init__(self, on_cancel):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(10)
        self.cancel = QPushButton("Cancel")
        self.cancel.setObjectName("danger")
        self.cancel.clicked.connect(on_cancel)
        row.addWidget(self.bar, 1)
        row.addWidget(self.cancel)
        self.text = ElidedLabel()
        self.text.setObjectName("sub")
        lay.addLayout(row)
        lay.addWidget(self.text)
        self.idle()

    def idle(self, text=""):
        self.bar.setValue(0)
        self.cancel.hide()
        self.bar.setVisible(False)
        self.text.setText(text)

    def running(self):
        self.bar.setVisible(True)
        self.cancel.show()
        self.cancel.setEnabled(True)

    def update_to(self, frac, text):
        self.bar.setValue(int(frac * 1000))
        self.text.setText(text)


# ------------------------------------------------------------------ convert
class ConvRow(QFrame):
    def __init__(self, page, path):
        super().__init__()
        self.page, self.path = page, path
        self.state = "ready"
        self.out = ""
        self.setObjectName("card")
        lay = QHBoxLayout(self)
        mid = QVBoxLayout()
        self.title = ElidedLabel(Path(path).name)
        self.title.setObjectName("title")
        self.title.setText(Path(path).name)
        self.info = ElidedLabel("Reading file…")
        self.info.setObjectName("sub")
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.hide()
        for w in (self.title, self.info, self.bar):
            mid.addWidget(w)
        lay.addLayout(mid, 1)
        self.show_btn = QPushButton("Show")
        self.show_btn.clicked.connect(lambda: reveal(self.out))
        self.show_btn.hide()
        self.rm = QPushButton("✕")
        self.rm.setFixedWidth(40)
        self.rm.clicked.connect(lambda: page.remove_row(self))
        lay.addWidget(self.show_btn)
        lay.addWidget(self.rm)
        self._start_probe(path)

    def _start_probe(self, path):
        run_bg(lambda: media.probe(path), self._probed, lambda e: self.info.setText("⚠ " + e))

    def _probed(self, i):
        kind = "video" if i.has_video else "audio"
        self.dur = i.duration
        self.info.setText(f"{kind} · {media.fmt_hms(i.duration)} · {i.audio_codec or i.video_codec} · "
                          f"{fmt_size(i.size)}")

    def set_progress(self, f):
        self.bar.show()
        self.bar.setValue(int(f * 1000))

    def set_done(self, out):
        self.state, self.out = "done", out
        self.bar.setValue(1000)
        self.info.setText("✓ Saved as " + Path(out).name)
        self.show_btn.show()

    def set_failed(self, msg):
        self.state = "failed"
        self.bar.hide()
        self.info.setText("⚠ " + msg)


class ConvertPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.rows, self.worker, self._todo, self._cur = win, [], None, [], 0
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)

        top = QHBoxLayout()
        top.addWidget(label("Add audio or video files. You can drag them onto this window too.", "sub", True), 1)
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
        self.empty = label("🎞\n\nNo files yet.\nAdd one or many files to convert.", "empty")
        self.empty.setAlignment(Qt.AlignCenter)
        self.rows_lay.addWidget(self.empty)
        self.rows_lay.addStretch(1)
        self.scroll.setWidget(host)
        v.addWidget(self.scroll, 1)

        opt = card()
        g = FlowLayout(opt)
        g.setContentsMargins(14, 12, 14, 12)
        self.fmt = QComboBox()
        self.fmt.addItems(media.AUDIO_FORMATS)
        self.fmt.insertSeparator(len(media.AUDIO_FORMATS))
        self.fmt.addItems(media.VIDEO_FORMATS)
        self.quality = QComboBox()
        self.res = QComboBox()
        self.res.addItems(media.RESOLUTIONS)
        self.out = FolderField("Same folder as each original file")
        self.parallel = QComboBox()
        cpu = os.cpu_count() or 4
        auto = max(1, min(4, cpu // 4))
        self.parallel.addItem(f"Automatic ({auto})", auto)
        for n in (1, 2, 3, 4, 6, 8):
            self.parallel.addItem(f"{n} at a time" if n > 1 else "1 at a time", n)
        self.parallel.setToolTip("How many files to convert at the same time")
        self.fmt.currentTextChanged.connect(self._fmt_changed)
        self._fmt_changed(self.fmt.currentText())
        for text, w in (("Convert to", self.fmt), ("Quality", self.quality), ("Video size", self.res),
                        ("Files at once", self.parallel)):
            col = QVBoxLayout()
            col.addWidget(label(text))
            col.addWidget(w)
            g.addLayout(col)
        col = QVBoxLayout()
        col.addWidget(label("Save in"))
        col.addWidget(self.out)
        g.addLayout(col, 1)
        self.go = QPushButton("Convert")
        self.go.setObjectName("primary")
        self.go.setStyleSheet("padding: 12px 26px; font-size: 14px;")
        self.go.clicked.connect(self.start)
        g.addWidget(self.go, 0, Qt.AlignBottom)
        v.addWidget(opt)
        self.prog = ProgressBlock(self.cancel_run)
        v.addWidget(self.prog)

    def _fmt_changed(self, text):
        video = text in media.VIDEO_FORMATS
        self.quality.clear()
        self.quality.addItems(media.VIDEO_QUALITY if video else media.AUDIO_QUALITY)
        self.quality.setEnabled(text not in ("FLAC", "WAV", "GIF"))
        self.res.setEnabled(video and text != "GIF")

    # --- files
    def add_files(self, paths):
        have = {r.path for r in self.rows}
        for p in local_media(paths):
            if p in have:
                continue
            row = ConvRow(self, p)
            self.rows.append(row)
            self.rows_lay.insertWidget(self.rows_lay.count() - 1, row)
        self.empty.setVisible(not self.rows)

    def add_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Choose files to convert", "", media.MEDIA_FILTER)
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
        fmt, q, res, outdir = self.fmt.currentText(), self.quality.currentText(), self.res.currentText(), self.out.path()
        self._todo, self._cur = todo, 0
        for r in todo:
            r.state, r.bar.hide(), r.show_btn.hide()
            r.info.setText("Waiting…")
        self.worker = w = Worker()
        w.progress.connect(self._on_progress)
        w.event.connect(self._on_event)
        w.finished.connect(self._on_finished)
        w.failed.connect(self._on_failed)
        self.go.setEnabled(False)
        self.prog.running()

        workers = max(1, int(self.parallel.currentData() or 1))
        self._frac = [0.0] * len(todo)
        self._running = 0

        def one(i, row, job):
            sub = job.sub(0, 0)
            sub.on_progress = lambda f, t, i=i: w.event.emit(("prog", i, f, t))
            w.event.emit(("start", i))
            try:
                out = media.convert(row.path, outdir or str(Path(row.path).parent), fmt, q, res, sub)
                w.event.emit(("done", i, str(out)))
            except media.Cancelled:
                w.event.emit(("fail", i, "Cancelled"))
            except Exception as e:  # noqa: BLE001
                w.event.emit(("fail", i, str(e)))

        def work(job):
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futs = [pool.submit(one, i, r, job) for i, r in enumerate(todo)]
                for f in futs:
                    f.result()
            job.check()
            return len(todo)

        w.start(work)

    def _on_event(self, ev):
        kind, i = ev[0], ev[1]
        row = self._todo[i]
        if kind == "start":
            self._running += 1
            row.info.setText("Converting…")
            row.set_progress(0)
        elif kind == "prog":
            self._frac[i] = ev[2]
            row.set_progress(ev[2])
            row.info.setText("Converting… " + ev[3])
            self._update_overall()
        elif kind == "done":
            self._frac[i] = 1.0
            self._running -= 1
            row.set_done(ev[2])
            self._update_overall()
        else:
            self._frac[i] = 1.0
            self._running -= 1
            row.set_failed(ev[2])
            self._update_overall()

    def _update_overall(self):
        n = max(1, len(self._todo))
        finished = sum(1 for r in self._todo if r.state in ("done", "failed"))
        self.prog.update_to(sum(self._frac) / n,
                            f"{finished} of {n} finished · {max(0, self._running)} converting now")

    def _on_progress(self, f, text):
        pass

    def _on_finished(self, n):
        ok = sum(1 for r in self._todo if r.state == "done")
        self.prog.idle(f"Finished: {ok} of {n} converted." + ("" if ok == n else " Some files had problems."))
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

    def cancel_run(self):
        if self.worker:
            self.prog.cancel.setEnabled(False)
            self.worker.cancel()


# ---------------------------------------------------------------------- cut
class CutPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.path, self.worker, self.info = win, "", None, None
        self._stop_at = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)
        top = QHBoxLayout()
        self.name = label("Open an audio or video file to cut a part out of it.", "sub", True)
        b = QPushButton("Open file…")
        b.setObjectName("primary")
        b.clicked.connect(self.open_dialog)
        self.close_btn = close_button(self)
        top.addWidget(self.name, 1)
        top.addWidget(b)
        top.addWidget(self.close_btn)
        v.addLayout(top)

        self.video = QVideoWidget()
        self.video.setMinimumHeight(200)
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        v.addWidget(self.video, 1)

        tr = QHBoxLayout()
        self.play = QPushButton("▶ Play")
        self.play.setFixedWidth(90)
        self.seek = QSlider(Qt.Horizontal)
        self.pos = QLabel("0:00:00 / 0:00:00")
        self.play.clicked.connect(self.toggle)
        self.seek.sliderMoved.connect(self.player.setPosition)
        self.player.positionChanged.connect(self._pos)
        self.player.durationChanged.connect(lambda d: self.seek.setRange(0, d))
        self.player.playbackStateChanged.connect(
            lambda s: self.play.setText("⏸ Pause" if s == QMediaPlayer.PlayingState else "▶ Play"))
        tr.addWidget(self.play)
        tr.addWidget(self.seek, 1)
        tr.addWidget(self.pos)
        v.addLayout(tr)

        sel = card()
        g = FlowLayout(sel)
        g.setContentsMargins(14, 12, 14, 12)
        self.start = QLineEdit("0:00:00.000")
        self.end = QLineEdit("0:00:00.000")
        for e in (self.start, self.end):
            e.setFixedWidth(120)
            e.editingFinished.connect(self._len)
        ms, me = QPushButton("Set start here"), QPushButton("Set end here")
        ms.clicked.connect(lambda: self._mark(self.start))
        me.clicked.connect(lambda: self._mark(self.end))
        pv = QPushButton("▶ Preview selection")
        pv.clicked.connect(self.preview)
        self.len = label("")
        for w in (label("Start"), self.start, ms, label("End"), self.end, me, pv):
            g.addWidget(w)
        g.addStretch(1)
        g.addWidget(self.len)
        v.addWidget(sel)

        out = card()
        o = FlowLayout(out)
        o.setContentsMargins(14, 12, 14, 12)
        self.mode = QComboBox()
        self.mode.addItems(["Fast — no re-encoding", "Precise — exact cut (re-encodes)"])
        self.fmt = QComboBox()
        self.fmt.addItems([SAME_SRC] + media.AUDIO_FORMATS + media.VIDEO_FORMATS)
        self.quality = QComboBox()
        self.quality.addItems(media.AUDIO_QUALITY)
        self.folder = FolderField("Same folder as the original")
        self.fmt.currentTextChanged.connect(self._opts)
        self.mode.currentIndexChanged.connect(self._opts)
        for text, w in (("Cut mode", self.mode), ("Save as", self.fmt), ("Quality", self.quality)):
            col = QVBoxLayout()
            col.addWidget(label(text))
            col.addWidget(w)
            o.addLayout(col)
        col = QVBoxLayout()
        col.addWidget(label("Save in"))
        col.addWidget(self.folder)
        o.addLayout(col, 1)
        self.save = QPushButton("✂ Save cut")
        self.save.setObjectName("primary")
        self.save.setStyleSheet("padding: 12px 24px; font-size: 14px;")
        self.save.clicked.connect(self.run)
        o.addWidget(self.save, 0, Qt.AlignBottom)
        v.addWidget(out)
        self.prog = ProgressBlock(self.cancel_run)
        v.addWidget(self.prog)
        self._opts()

    def _opts(self, *_):
        same = self.fmt.currentText() == SAME_SRC
        fast = self.mode.currentIndex() == 0
        if not same and fast:
            self.mode.setCurrentIndex(1)   # changing format needs a re-encode
        self.mode.model().item(0).setEnabled(same)
        t = self.fmt.currentText()
        video = t in media.VIDEO_FORMATS
        self.quality.clear()
        self.quality.addItems(media.VIDEO_QUALITY if video else media.AUDIO_QUALITY)
        self.quality.setEnabled(not (same and self.mode.currentIndex() == 0) and t not in ("FLAC", "WAV", "GIF"))

    def open_dialog(self):
        f, _ = QFileDialog.getOpenFileName(self, "Open a file to cut", "", media.MEDIA_FILTER)
        if f:
            self.load(f)

    def add_files(self, paths):
        p = local_media(paths)
        if p:
            self.load(p[0])

    def load(self, path):
        self.path = path
        self.close_btn.setEnabled(True)
        self.name.setText("Reading file…")
        run_bg(lambda: media.probe(path), self._loaded, lambda e: self.name.setText("⚠ " + e))

    def close_file(self):
        """Remove the file from this page (the original is never touched)."""
        if self.worker:
            self.prog.idle("Wait for the cut to finish, or press Cancel, before closing the file.")
            return
        self.player.stop()
        self.player.setSource(QUrl())
        self.path, self.info, self._stop_at = "", None, None
        self.name.setText("Open an audio or video file to cut a part out of it.")
        self.start.setText("0:00:00.000")
        self.end.setText("0:00:00.000")
        self.len.setText("")
        self.seek.setRange(0, 0)
        self.pos.setText("0:00:00 / 0:00:00")
        self.video.setVisible(True)
        self.prog.idle("")
        self.close_btn.setEnabled(False)

    def _loaded(self, info):
        self.info = info
        self.name.setText(f"{Path(self.path).name}  ·  {media.fmt_hms(info.duration)}")
        self.start.setText(media.fmt_hms(0, True))
        self.end.setText(media.fmt_hms(info.duration, True))
        self.player.setSource(QUrl.fromLocalFile(self.path))
        self.player.pause()
        self.video.setVisible(info.has_video)
        self._len()

    def toggle(self):
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _pos(self, p):
        if not self.seek.isSliderDown():
            self.seek.setValue(p)
        self.pos.setText(f"{media.fmt_hms(p / 1000)} / {media.fmt_hms(self.player.duration() / 1000)}")
        if self._stop_at is not None and p >= self._stop_at:
            self._stop_at = None
            self.player.pause()

    def _mark(self, edit):
        edit.setText(media.fmt_hms(self.player.position() / 1000, True))
        self._len()

    def _times(self):
        try:
            return media.parse_time(self.start.text()), media.parse_time(self.end.text())
        except ValueError:
            return None

    def _len(self):
        t = self._times()
        if not t:
            self.len.setText("⚠ times look wrong")
        elif t[1] <= t[0]:
            self.len.setText("⚠ end must be after start")
        else:
            self.len.setText("Length: " + media.fmt_hms(t[1] - t[0]))

    def preview(self):
        t = self._times()
        if not t or not self.path:
            return
        self.player.setPosition(int(t[0] * 1000))
        self._stop_at = int(t[1] * 1000)
        self.player.play()

    def run(self):
        t = self._times()
        if not self.path:
            self.prog.idle("Open a file first.")
            return
        if not t or t[1] <= t[0]:
            self.prog.idle("Check the start and end times.")
            return
        s, e = t
        mode = "fast" if self.mode.currentIndex() == 0 else "precise"
        fmt = self.fmt.currentText()
        fmt = "Same as source" if fmt == SAME_SRC else fmt
        q = self.quality.currentText() or "High"
        out_dir = self.folder.path() or str(Path(self.path).parent)
        path = self.path
        self.worker = w = Worker()
        w.progress.connect(lambda f, t_: None)
        w.progress.connect(self.prog_update)
        w.finished.connect(self._done)
        w.failed.connect(self._failed)
        self.save.setEnabled(False)
        self.prog.running()
        w.start(lambda job: media.cut(path, s, e, out_dir, mode, fmt, q, job))

    def prog_update(self, f, text):
        self.prog.update_to(f, text)

    def _done(self, out):
        self.prog.idle(f"✓ Saved: {Path(out).name}")
        self._last = str(out)
        self.worker = None
        self.save.setEnabled(True)
        reveal(self._last)

    def _failed(self, msg):
        self.prog.idle("Cancelled." if msg == "Cancelled" else "Problem: " + msg)
        self.worker = None
        self.save.setEnabled(True)

    def cancel_run(self):
        if self.worker:
            self.worker.cancel()

    def stop(self):
        self.player.pause()


# -------------------------------------------------------------------- merge
class MergePage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.worker = win, None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)
        top = QHBoxLayout()
        top.addWidget(label("Add the files in any order, then drag them (or use the arrows) into the order you want.",
                            "sub", True), 1)
        for text, fn in (("Add files…", self.add_dialog), ("Add folder…", self.add_folder)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            top.addWidget(b)
        v.addLayout(top)

        mid = QHBoxLayout()
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.model().rowsMoved.connect(self._total)
        mid.addWidget(self.list, 1)
        side = QVBoxLayout()
        for text, fn in (("▲ Up", lambda: self._move(-1)), ("▼ Down", lambda: self._move(1)),
                         ("Sort A → Z", self.sort), ("Remove", self.remove), ("Clear", self.clear)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            side.addWidget(b)
        side.addStretch(1)
        mid.addLayout(side)
        v.addLayout(mid, 1)
        self.total = label("")
        v.addWidget(self.total)

        opt = card()
        o = FlowLayout(opt)
        o.setContentsMargins(14, 12, 14, 12)
        self.name = QLineEdit("Merged")
        self.fmt = QComboBox()
        self.fmt.addItems([SAME_IN] + media.AUDIO_FORMATS + media.VIDEO_FORMATS)
        self.quality = QComboBox()
        self.quality.addItems(media.AUDIO_QUALITY)
        self.marks = QCheckBox("Add a chapter for each file")
        self.marks.setChecked(True)
        self.folder = FolderField("Same folder as the first file")
        self.fmt.currentTextChanged.connect(self._opts)
        for text, w in (("File name", self.name), ("Save as", self.fmt), ("Quality", self.quality)):
            col = QVBoxLayout()
            col.addWidget(label(text))
            col.addWidget(w)
            o.addLayout(col)
        col = QVBoxLayout()
        col.addWidget(label("Save in"))
        col.addWidget(self.folder)
        col.addWidget(self.marks)
        o.addLayout(col, 1)
        self.go = QPushButton("Merge")
        self.go.setObjectName("primary")
        self.go.setStyleSheet("padding: 12px 26px; font-size: 14px;")
        self.go.clicked.connect(self.run)
        o.addWidget(self.go, 0, Qt.AlignBottom)
        v.addWidget(opt)
        self.prog = ProgressBlock(self.cancel_run)
        v.addWidget(self.prog)
        self._opts()

    def _opts(self, *_):
        t = self.fmt.currentText()
        video = t in media.VIDEO_FORMATS
        self.quality.clear()
        self.quality.addItems(media.VIDEO_QUALITY if video else media.AUDIO_QUALITY)
        self.quality.setEnabled(t != SAME_IN and t not in ("FLAC", "WAV", "GIF"))

    def add_files(self, paths):
        have = {self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())}
        for p in local_media(paths):
            if p in have:
                continue
            it = QListWidgetItem(Path(p).name)
            it.setData(Qt.UserRole, p)
            it.setData(Qt.UserRole + 1, 0.0)
            it.setToolTip(p)
            self.list.addItem(it)
            run_bg(lambda p=p: media.probe(p).duration, lambda d, it=it: self._dur(it, d))
        self._total()

    def _dur(self, it, d):
        try:
            it.setData(Qt.UserRole + 1, d)
            it.setText(f"{Path(it.data(Qt.UserRole)).name}   ·   {media.fmt_hms(d)}")
            self._total()
        except RuntimeError:
            pass

    def _total(self, *_):
        n = self.list.count()
        t = sum(self.list.item(i).data(Qt.UserRole + 1) or 0 for i in range(n))
        self.total.setText(f"{n} files · total {media.fmt_hms(t)}" if n else "")

    def add_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Choose files to merge", "", media.MEDIA_FILTER)
        self.add_files(files)

    def add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Choose a folder")
        if d:
            self.add_files(media_files_in(d))

    def _move(self, d):
        rows = sorted({i.row() for i in self.list.selectedIndexes()}, reverse=d > 0)
        for r in rows:
            if 0 <= r + d < self.list.count():
                it = self.list.takeItem(r)
                self.list.insertItem(r + d, it)
                it.setSelected(True)

    def sort(self):
        items = [self.list.takeItem(0) for _ in range(self.list.count())]
        for it in sorted(items, key=lambda i: media.natural_key(Path(i.data(Qt.UserRole)).name)):
            self.list.addItem(it)

    def remove(self):
        for it in self.list.selectedItems():
            self.list.takeItem(self.list.row(it))
        self._total()

    def clear(self):
        self.list.clear()
        self._total()

    def run(self):
        files = [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]
        if len(files) < 2:
            self.prog.idle("Add at least two files.")
            return
        fmt = self.fmt.currentText()
        fmt = "Same as inputs" if fmt == SAME_IN else fmt
        q, name, marks = self.quality.currentText() or "High", self.name.text(), self.marks.isChecked()
        out_dir = self.folder.path() or str(Path(files[0]).parent)
        self.worker = w = Worker()
        w.progress.connect(self._progress)
        w.finished.connect(self._done)
        w.failed.connect(self._failed)
        self.go.setEnabled(False)
        self.prog.running()
        w.start(lambda job: media.merge(files, out_dir, name, fmt, q, marks, job))

    def _progress(self, f, t):
        self.prog.update_to(f, t)

    def _done(self, out):
        self.prog.idle(f"✓ Saved: {Path(out).name}")
        self.worker = None
        self.go.setEnabled(True)
        reveal(str(out))

    def _failed(self, msg):
        self.prog.idle("Cancelled." if msg == "Cancelled" else "Problem: " + msg)
        self.worker = None
        self.go.setEnabled(True)

    def cancel_run(self):
        if self.worker:
            self.worker.cancel()


# ----------------------------------------------------------------- chapters
COLS = ["Use", "#", "Title", "Starts at", "Length", "Found by"]
SOURCE_TEXT = {"embedded": "Stored in file", "silence": "Pause", "speech": "Heard title", "start": "Start of book",
               "manual": "Added by you"}


class ChaptersPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.worker, self.path, self.info = win, None, "", None
        self._cands, self._ms, self._building = [], 2.0, False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)

        top = QHBoxLayout()
        self.name = label("Open an audiobook (MP3, M4B, …) — any length. Works fully offline.", "sub", True)
        b = QPushButton("Open audiobook…")
        b.setObjectName("primary")
        b.clicked.connect(self.open_dialog)
        self.close_btn = close_button(self)
        top.addWidget(self.name, 1)
        top.addWidget(b)
        top.addWidget(self.close_btn)
        v.addLayout(top)

        det = card()
        d = FlowLayout(det)
        d.setContentsMargins(14, 12, 14, 12)
        self.method = QComboBox()
        self.method.addItems(["Automatic (best method)", "Only chapters stored in the file", "Only pauses in the audio"])
        self.noise = QComboBox()
        self.noise.addItems(list(chp.NOISE_LEVELS))
        self.minp = QDoubleSpinBox()
        self.minp.setRange(1.0, 15.0)
        self.minp.setSingleStep(0.1)
        self.minp.setValue(2.0)
        self.minp.setSuffix(" s")
        self.minp.setToolTip("A pause at least this long counts as a chapter break")
        self.minlen = QDoubleSpinBox()
        self.minlen.setRange(0.2, 120.0)
        self.minlen.setSingleStep(0.5)
        self.minlen.setValue(1.0)
        self.minlen.setSuffix(" min")
        self.minlen.setToolTip("Chapters shorter than this are joined to the previous one")
        self.minp.valueChanged.connect(self._reselect)
        self.minlen.valueChanged.connect(self._reselect)
        self.speech = QCheckBox("Listen for spoken titles")
        have = speech.available()
        self.speech.setChecked(have)
        self.speech.setEnabled(have)
        self.speech.setToolTip("Uses the built-in offline speech recognizer to confirm “Chapter 5” announcements"
                               if have else "The offline speech recognizer is not included in this build")
        for text, w in (("Method", self.method), ("Recording", self.noise), ("Pause counts as break", self.minp),
                        ("Shortest chapter", self.minlen)):
            col = QVBoxLayout()
            col.addWidget(label(text))
            col.addWidget(w)
            d.addLayout(col)
        d.addWidget(self.speech, 0, Qt.AlignBottom)
        d.addStretch(1)
        self.find = QPushButton("🔎 Find chapters")
        self.find.setObjectName("primary")
        self.find.setStyleSheet("padding: 12px 22px; font-size: 14px;")
        self.find.clicked.connect(self.run_find)
        d.addWidget(self.find, 0, Qt.AlignBottom)
        v.addWidget(det)
        self.prog = ProgressBlock(self.cancel_run)
        v.addWidget(self.prog)

        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        for c in (0, 1, 3, 4, 5):
            hh.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.itemChanged.connect(self._changed)
        v.addWidget(self.table, 1)

        acts = QHBoxLayout()
        for text, fn in (("▶ Play from here", self.play_from), ("＋ Add chapter at…", self.add_at),
                         ("Remove selected", self.remove_sel)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            acts.addWidget(b)
        acts.addStretch(1)
        self.summary = label("")
        acts.addWidget(self.summary)
        v.addLayout(acts)

        out = card()
        o = FlowLayout(out)
        o.setContentsMargins(14, 12, 14, 12)
        self.fmt = QComboBox()
        self.fmt.addItems([SAME_SRC] + media.AUDIO_FORMATS)
        self.quality = QComboBox()
        self.quality.addItems(media.AUDIO_QUALITY)
        self.folder = FolderField("A new folder next to the audiobook")
        self.fmt.currentTextChanged.connect(self._opts)
        for text, w in (("Save chapters as", self.fmt), ("Quality", self.quality)):
            col = QVBoxLayout()
            col.addWidget(label(text))
            col.addWidget(w)
            o.addLayout(col)
        col = QVBoxLayout()
        col.addWidget(label("Save in"))
        col.addWidget(self.folder)
        o.addLayout(col, 1)
        self.mark_btn = QPushButton("Save one file with chapter markers")
        self.mark_btn.clicked.connect(self.run_embed)
        self.split_btn = QPushButton("✂ Split into chapter files")
        self.split_btn.setObjectName("primary")
        self.split_btn.setStyleSheet("padding: 12px 22px; font-size: 14px;")
        self.split_btn.clicked.connect(self.run_split)
        o.addWidget(self.mark_btn, 0, Qt.AlignBottom)
        o.addWidget(self.split_btn, 0, Qt.AlignBottom)
        v.addWidget(out)
        self._opts()
        self._busy(False)

    def _opts(self, *_):
        t = self.fmt.currentText()
        self.quality.setEnabled(t not in (SAME_SRC, "FLAC", "WAV"))

    def _busy(self, on):
        for w in (self.find, self.split_btn, self.mark_btn):
            w.setEnabled(not on and (w is self.find or self.table.rowCount() > 0))

    # --- file
    def open_dialog(self):
        f, _ = QFileDialog.getOpenFileName(self, "Open an audiobook", "", media.MEDIA_FILTER)
        if f:
            self.load(f)

    def add_files(self, paths):
        p = local_media(paths)
        if p:
            self.load(p[0])

    def close_file(self):
        """Remove the audiobook and its chapter list from this page (the original is never touched)."""
        if self.worker:
            self.prog.idle("Wait for the current job to finish, or press Cancel, before closing the file.")
            return
        self.path, self.info, self._cands = "", None, []
        self.table.setRowCount(0)
        self.summary.setText("")
        self.name.setText("Open an audiobook (MP3, M4B, …) — any length. Works fully offline.")
        self.prog.idle("")
        self.close_btn.setEnabled(False)
        self._busy(False)

    def load(self, path):
        self.path = path
        self._cands = []
        self.close_btn.setEnabled(True)
        self.table.setRowCount(0)
        self.summary.setText("")
        self.name.setText("Reading file…")
        run_bg(lambda: media.probe(path), self._loaded, lambda e: self.name.setText("⚠ " + e))

    def _loaded(self, info):
        self.info = info
        emb = f" · {len(info.chapters)} chapters stored in the file" if len(info.chapters) >= 2 else ""
        self.name.setText(f"{Path(self.path).name}  ·  {media.fmt_hms(info.duration)}{emb}")
        self._busy(False)

    # --- finding
    def run_find(self):
        if not self.path:
            self.prog.idle("Open an audiobook first.")
            return
        mode = ["auto", "embedded", "silence"][self.method.currentIndex()]
        noise = chp.NOISE_LEVELS[self.noise.currentText()]
        use_speech = self.speech.isChecked()
        path, minlen = self.path, self.minlen.value() * 60
        self.worker = w = Worker()
        w.progress.connect(self.prog_update)
        w.finished.connect(self._found)
        w.failed.connect(self._find_failed)
        self.prog.running()
        self._busy(True)
        w.start(lambda job: chp.find_chapters(path, job, mode, noise, None, use_speech, minlen))

    def prog_update(self, f, t):
        self.prog.update_to(f, t)

    def _found(self, res):
        info, cands, ms, note = res
        self.info, self._cands, self._ms = info, cands, ms
        self.worker = None
        self.minp.blockSignals(True)
        self.minp.setValue(ms or self.minp.value())
        self.minp.blockSignals(False)
        self.prog.idle(note)
        self._fill()
        self._busy(False)

    def _find_failed(self, msg):
        self.worker = None
        self.prog.idle("Cancelled." if msg == "Cancelled" else "Problem: " + msg)
        self._busy(False)

    def cancel_run(self):
        if self.worker:
            self.prog.cancel.setEnabled(False)
            self.worker.cancel()

    def _reselect(self, *_):
        """Slider changed: re-apply thresholds to the scan results (no new scan needed)."""
        if not self._cands or any(c.source in ("embedded", "speech") for c in self._cands):
            return
        chp.select(self._cands, self.minp.value(), self.minlen.value() * 60,
                   self.info.duration if self.info else 0)
        self._fill()

    # --- table
    def _fill(self):
        self._building = True
        rows = [("start", 0.0, "", True)]
        for c in sorted(self._cands, key=lambda c: c.start):
            if c.include or c.source in ("embedded", "speech"):
                if c.start < 1.0 and c.source == "embedded":
                    rows[0] = ("embedded", 0.0, c.title, True)
                    continue
                rows.append((c.source, c.start, c.title, c.include))
        self.table.setRowCount(0)
        n = 0
        for src, start, title, inc in rows:
            n += 1 if inc else 0
            self._add_row(src, start, title or (f"Chapter {n}" if inc else ""), inc)
        self._building = False
        self._renumber()

    def _add_row(self, src, start, title, include=True, at=None):
        r = self.table.rowCount() if at is None else at
        self.table.insertRow(r)
        chk = QTableWidgetItem()
        chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
        chk.setCheckState(Qt.Checked if include else Qt.Unchecked)
        num = QTableWidgetItem("")
        num.setFlags(Qt.ItemIsEnabled)
        ttl = QTableWidgetItem(title)
        st = QTableWidgetItem(media.fmt_hms(start, True))
        ln = QTableWidgetItem("")
        ln.setFlags(Qt.ItemIsEnabled)
        sc = QTableWidgetItem(SOURCE_TEXT.get(src, src))
        sc.setFlags(Qt.ItemIsEnabled)
        sc.setData(Qt.UserRole, src)
        for col, it in enumerate((chk, num, ttl, st, ln, sc)):
            self.table.setItem(r, col, it)

    def _rows(self):
        """-> list of (row, start, title, checked)"""
        out = []
        for r in range(self.table.rowCount()):
            try:
                start = media.parse_time(self.table.item(r, 3).text())
            except ValueError:
                start = None
            out.append((r, start, self.table.item(r, 2).text().strip(),
                        self.table.item(r, 0).checkState() == Qt.Checked))
        return out

    def _changed(self, item):
        if not self._building:
            self._renumber()

    def _renumber(self):
        if self._building:
            return
        self._building = True
        rows = [x for x in self._rows() if x[3] and x[1] is not None]
        rows.sort(key=lambda x: x[1])
        total = self.info.duration if self.info else 0
        n = 0
        lengths = {}
        for i, (r, s, t, _) in enumerate(rows):
            end = rows[i + 1][1] if i + 1 < len(rows) else total
            lengths[r] = end - s
        for r in range(self.table.rowCount()):
            used = r in lengths
            self.table.item(r, 1).setText(str(sum(1 for q in range(r + 1) if q in lengths)) if used else "—")
            ttl = self.table.item(r, 2)
            ttl.setForeground(self.palette().text() if used else self.palette().placeholderText())
            self.table.item(r, 4).setText(media.fmt_hms(lengths[r]) if used else "")
        self._building = False
        self.summary.setText(f"{len(rows)} chapters" + (f" · average {media.fmt_hms(total / len(rows))}" if rows else ""))
        self._busy(self.worker is not None)

    def _chapters(self):
        rows = self._rows()
        bad = [r + 1 for r, s, t, c in rows if c and s is None]
        if bad:
            raise ValueError(f"Check the start time in row {bad[0]}.")
        used = sorted([(s, t) for r, s, t, c in rows if c], key=lambda x: x[0])
        if not used:
            raise ValueError("No chapters are selected.")
        total = self.info.duration
        out = []
        for i, (s, t) in enumerate(used):
            end = used[i + 1][0] if i + 1 < len(used) else total
            out.append(media.Chapter(0.0 if i == 0 else s, end, t or f"Chapter {i + 1}"))
        return out

    def play_from(self):
        r = self.table.currentRow()
        if r < 0 or not self.path:
            return
        try:
            s = media.parse_time(self.table.item(r, 3).text())
        except ValueError:
            return
        PlayerDialog(self.path, self, int(s * 1000)).show()

    def add_at(self):
        if not self.path:
            return
        text, ok = QInputDialog.getText(self, "Add chapter", "Start time (for example 1:23:45):")
        if not ok:
            return
        try:
            t = media.parse_time(text)
        except ValueError:
            QMessageBox.information(self, "Add chapter", "That time doesn't look right. Use H:MM:SS.")
            return
        self._building = True
        pos = self.table.rowCount()
        for r, s, _, _ in self._rows():
            if s is not None and s > t:
                pos = r
                break
        self._add_row("manual", t, f"Chapter {pos + 1}", True, at=pos)
        self._building = False
        self._renumber()

    def remove_sel(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        self._building = True
        for r in rows:
            if r > 0:
                self.table.removeRow(r)
        self._building = False
        self._renumber()

    # --- output
    def _out_dir(self):
        return self.folder.path() or str(Path(self.path).parent / (Path(self.path).stem + " - chapters"))

    def run_split(self):
        try:
            chs = self._chapters()
        except ValueError as e:
            self.prog.idle(str(e))
            return
        fmt, q, path, out = self.fmt.currentText(), self.quality.currentText() or "High", self.path, self._out_dir()
        fmt = "Same as source" if fmt == SAME_SRC else fmt
        self._start_job(lambda job: media.split_by_chapters(path, chs, out, fmt, q, job), self._split_done)

    def run_embed(self):
        try:
            chs = self._chapters()
        except ValueError as e:
            self.prog.idle(str(e))
            return
        path = self.path
        out = self.folder.path() or str(Path(path).parent)
        self._start_job(lambda job: media.embed_chapters(path, chs, out, job), self._embed_done)

    def _start_job(self, fn, on_done):
        self.worker = w = Worker()
        w.progress.connect(self.prog_update)
        w.finished.connect(on_done)
        w.failed.connect(self._find_failed)
        self.prog.running()
        self._busy(True)
        w.start(fn)

    def _split_done(self, files):
        self.worker = None
        self.prog.idle(f"✓ Created {len(files)} files in “{files[0].parent.name}”")
        self._busy(False)
        open_path(str(files[0].parent))

    def _embed_done(self, out):
        self.worker = None
        self.prog.idle(f"✓ Saved {Path(out).name} with chapter markers")
        self._busy(False)
        reveal(str(out))


# --------------------------------------------------------------------- page
class ToolsPage(QWidget):
    def __init__(self, win):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Tools")
        title.setObjectName("h1")
        v.addWidget(title)
        self.stack = QStackedWidget()
        from .books_gui import BooksPage  # late imports: these pages build on this module
        from .compare_gui import ComparePage
        from .a11y_gui import AccessPage
        from .sync_gui import SyncPage
        from .editor_gui import EditorPage
        from .pdfmarkup_gui import MarkupPage
        from .pdforganize_gui import OrganizePage
        from .pdfprotect_gui import ProtectPage
        from .pdftools_gui import BookCutPage
        from .pdftools_gui import MergePage as FileMergePage
        self.pages = {"convert": ConvertPage(win), "cut": CutPage(win), "merge": MergePage(win),
                      "chapters": ChaptersPage(win), "books": BooksPage(win), "bookcut": BookCutPage(win),
                      "filemerge": FileMergePage(win), "organize": OrganizePage(win), "markup": MarkupPage(win), "protect": ProtectPage(win), "editor": EditorPage(win), "compare": ComparePage(win), "access": AccessPage(win), "sync": SyncPage(win)}
        self.btns = {}
        # two lines: media and books on the first, documents on the second (a line wraps if the window is narrow)
        groups = (("Audio, video & books", (("convert", "🔄  Convert"), ("cut", "✂  Cut audio/video"),
                                            ("merge", "🔗  Merge audio/video"), ("chapters", "📖  Audiobook chapters"),
                                            ("books", "📚  Books"), ("bookcut", "✂  Cut pages"),
                                            ("filemerge", "🧩  Merge files"))),
                  ("Documents", (("organize", "🗂  Organise pages"), ("markup", "🖊  Mark up PDF"),
                                 ("protect", "🔒  Protect && redact"), ("editor", "✍  Write && edit"),
                                 ("compare", "🔍  Compare files"), ("access", "♿  Check accessibility"),
                                 ("sync", "☁  Sync reading data"))))
        for gname, items in groups:
            row = FlowLayout(spacing=6)
            gl = QLabel(gname)
            gl.setObjectName("sub")
            gl.setMinimumWidth(130)
            row.addWidget(gl)
            for key, text in items:
                b = QPushButton(text)
                b.setObjectName("seg")
                b.setCheckable(True)
                b.setCursor(Qt.PointingHandCursor)
                b.clicked.connect(lambda _=False, k=key: self.show_page(k))
                row.addWidget(b)
                self.btns[key] = b
            v.addLayout(row)
        for key in self.pages:
            self.stack.addWidget(self.pages[key])
        v.addWidget(self.stack, 1)
        v.addWidget(label("100% offline — your files never leave this computer, and nothing is remembered.", "sub"))
        self.show_page("convert")

    def show_page(self, key):
        self.stack.setCurrentWidget(self.pages[key])
        for k, b in self.btns.items():
            b.setChecked(k == key)
        if key != "cut":
            self.pages["cut"].stop()

    def open_files(self, key, paths):
        self.show_page(key)
        self.pages[key].add_files(paths)
