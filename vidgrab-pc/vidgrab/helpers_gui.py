"""Asking for, downloading and managing helper tools (see helpers.py)."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton, QVBoxLayout,
                               QWidget)

from . import helpers
from .tools_gui import Worker
from .widgets import fmt_size


class InstallDialog(QDialog):
    """Modal progress window for one helper download."""

    def __init__(self, parent, key):
        super().__init__(parent)
        self.key = key
        self.h = helpers.HELPERS[key]
        self.ok = False
        self.setWindowTitle(f"Setting up {self.h.title}")
        self.setModal(True)
        self.setMinimumWidth(460)
        v = QVBoxLayout(self)
        self.text = QLabel(f"Downloading {self.h.title} ({self.h.size_text}). This happens only once; it stays inside "
                           "this app.")
        self.text.setWordWrap(True)
        v.addWidget(self.text)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        v.addWidget(self.bar)
        self.status = QLabel("Starting…")
        self.status.setObjectName("sub")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        row = QHBoxLayout()
        row.addStretch(1)
        self.cancel = QPushButton("Cancel")
        self.cancel.clicked.connect(self._cancel)
        row.addWidget(self.cancel)
        v.addLayout(row)
        self.worker = Worker()
        self.worker.progress.connect(self._progress)
        self.worker.finished.connect(self._done)
        self.worker.failed.connect(self._failed)

    def run(self):
        self.worker.start(lambda job: self.h.install(job))
        self.exec()
        return self.ok

    def _progress(self, frac, text):
        self.bar.setValue(int(frac * 1000))
        if text:
            self.status.setText(text)

    def _cancel(self):
        self.cancel.setEnabled(False)
        self.status.setText("Cancelling…")
        self.worker.cancel()

    def _done(self, _res):
        self.ok = True
        self.accept()

    def _failed(self, msg):
        self.ok = False
        if msg != "Cancelled":
            QMessageBox.warning(self, f"Could not set up {self.h.title}", msg)
        self.reject()

    def closeEvent(self, ev):  # noqa: N802
        if self.worker and not self.ok:
            self.worker.cancel()
        super().closeEvent(ev)


def ask_and_install(parent, key, why=""):
    """Ask once, then download. -> True when the helper is ready to use."""
    if helpers.HELPERS[key].find():
        return True
    h = helpers.HELPERS[key]
    box = QMessageBox(parent)
    box.setWindowTitle("One-time download")
    box.setIcon(QMessageBox.Question)
    box.setText((why + "\n\n" if why else "") + f"The free {h.title} helper opens: {h.purpose}.\n\n"
                f"Download it now? ({h.size_text}; only once. It stays inside this app and nothing else on your PC "
                "changes. It can be removed later in Settings.)\n\n" + helpers.where_looked())
    yes = box.addButton("Download", QMessageBox.AcceptRole)
    box.addButton("Not now", QMessageBox.RejectRole)
    box.exec()
    if box.clickedButton() is not yes:
        return False
    return InstallDialog(parent, key).run()


class HelpersCard(QWidget):
    """Settings ▸ Helpers: what is installed, with Download / Remove."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(8)
        self.rows = {}
        for key in helpers.order():
            h = helpers.HELPERS[key]
            row = QWidget()
            hl = QHBoxLayout(row)
            hl.setContentsMargins(0, 0, 0, 0)
            info = QLabel()
            info.setWordWrap(True)
            info.setTextFormat(Qt.RichText)
            btn = QPushButton()
            btn.setMinimumWidth(110)
            hl.addWidget(info, 1)
            hl.addWidget(btn)
            btn.clicked.connect(lambda _=False, k=key: self._click(k))
            self.v.addWidget(row)
            self.rows[key] = (info, btn)
        self.refresh()

    def refresh(self):
        for key, (info, btn) in self.rows.items():
            h = helpers.HELPERS[key]
            state, exe, size = helpers.status(key)
            if state == "own":
                st = f"<span style='color:#22d37e'>Installed</span> · {fmt_size(size)}"
                btn.setText("Remove")
            elif state in ("system", "bundled"):
                st = ("<span style='color:#22d37e'>Included with this app</span>" if state == "bundled" else
                      "<span style='color:#22d37e'>Found on this PC</span> (used as it is)")
                btn.setText("Installed")
                btn.setEnabled(False)
            else:
                st = f"Not downloaded ({h.size_text})"
                btn.setText("Download")
            if state not in ("system", "bundled"):
                btn.setEnabled(True)
            info.setText(f"<b>{h.title}</b> — {h.purpose}<br>{st}")

    def _click(self, key):
        state, _e, _n = helpers.status(key)
        if state == "own":
            h = helpers.HELPERS[key]
            if QMessageBox.question(self, "Remove helper", f"Remove {h.title}? You can download it again any time.") \
                    == QMessageBox.Yes:
                helpers.remove(key)
        elif state == "missing":
            InstallDialog(self.window(), key).run()
        self.refresh()
