"""Tools page "Sync": keep reading data the same on every computer (folder or WebDAV)."""
import json
import os
import time
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLineEdit, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

from . import reader_notes as rn
from . import secret, sync
from .reader_state import ReaderState
from .tools_gui import card, label
from .widgets import ElidedLabel, run_bg


def config_file():
    if os.environ.get("VIDGRAB_STATE_DIR"):
        d = Path(os.environ["VIDGRAB_STATE_DIR"])
        d.mkdir(parents=True, exist_ok=True)
        return d / "sync-config.json"
    from .paths import data_dir
    return data_dir() / "sync-config.json"


def load_config():
    try:
        c = json.loads(config_file().read_text(encoding="utf-8"))
        return c if isinstance(c, dict) else {}
    except (OSError, ValueError):
        return {}


def save_config(c):
    try:
        config_file().write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
        return True
    except OSError:
        return False


def make_backend(c):
    if c.get("kind") == "webdav":
        return sync.WebDavBackend(c.get("url", ""), c.get("user", ""), secret.unseal(c.get("pw", "")))
    return sync.FolderBackend(c.get("path", ""))


class SyncPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.busy = False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)
        v.addWidget(label("Keep your reading data the same on all your computers: where you stopped in each book, bookmarks, "
                          "highlights, notes and reader settings. Pick a folder that your cloud app keeps in sync (Dropbox, "
                          "OneDrive, Google Drive, a USB or network drive), or a WebDAV server (Nextcloud, ownCloud…). The "
                          "books themselves are not copied: put the same book on each computer and VidGrab finds it again.", "sub", True))
        box = card()
        form = QFormLayout(box)
        form.setContentsMargins(12, 10, 12, 10)
        self.kind = QComboBox()
        self.kind.addItems(["A folder (Dropbox, OneDrive, Google Drive, USB…)", "A WebDAV server"])
        form.addRow("Sync through", self.kind)
        self.stack = QStackedWidget()
        fw = QWidget()
        fh = QHBoxLayout(fw)
        fh.setContentsMargins(0, 0, 0, 0)
        self.path = QLineEdit()
        self.path.setPlaceholderText("Choose a folder…")
        pick = QPushButton("Choose…")
        pick.clicked.connect(self._pick)
        fh.addWidget(self.path, 1)
        fh.addWidget(pick)
        dw = QWidget()
        df = QFormLayout(dw)
        df.setContentsMargins(0, 0, 0, 0)
        self.url = QLineEdit()
        self.url.setPlaceholderText("https://example.com/remote.php/dav/files/you/")
        self.user = QLineEdit()
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.Password)
        df.addRow("Address", self.url)
        df.addRow("User name", self.user)
        df.addRow("Password", self.pw)
        self.stack.addWidget(fw)
        self.stack.addWidget(dw)
        self.kind.currentIndexChanged.connect(self.stack.setCurrentIndex)
        form.addRow(self.stack)
        self.auto = QCheckBox("Sync automatically when VidGrab starts")
        form.addRow(self.auto)
        v.addWidget(box)
        row = QHBoxLayout()
        self.info = ElidedLabel("")
        self.info.setObjectName("sub")
        row.addWidget(self.info, 1)
        self.go = QPushButton("Save and sync now")
        self.go.setObjectName("primary")
        self.go.clicked.connect(self.sync_now)
        row.addWidget(self.go)
        v.addLayout(row)
        self.note = label("Sync is off while Incognito is on (nothing is read or written then). A highlight changed on two "
                          "computers at once keeps the version from the computer that syncs last. WebDAV passwords are stored "
                          "protected for this Windows user.", "sub", True)
        v.addWidget(self.note)
        v.addStretch(1)
        self._load()

    # --- settings
    def _load(self):
        c = load_config()
        self.kind.setCurrentIndex(1 if c.get("kind") == "webdav" else 0)
        self.stack.setCurrentIndex(self.kind.currentIndex())
        self.path.setText(c.get("path", ""))
        self.url.setText(c.get("url", ""))
        self.user.setText(c.get("user", ""))
        self.pw.setText(secret.unseal(c.get("pw", "")))
        self.auto.setChecked(bool(c.get("auto")))
        if c.get("last"):
            self.info.setText("Last synced " + time.strftime("%Y-%m-%d %H:%M", time.localtime(c["last"])))

    def config(self):
        c = load_config()
        c.update({"kind": "webdav" if self.kind.currentIndex() == 1 else "folder", "path": self.path.text().strip(),
                  "url": self.url.text().strip(), "user": self.user.text().strip(), "pw": secret.seal(self.pw.text()),
                  "auto": self.auto.isChecked()})
        return c

    def _pick(self):
        d = QFileDialog.getExistingDirectory(self, "Choose the sync folder", self.path.text())
        if d:
            self.path.setText(d)

    def configured(self, c=None):
        c = c or load_config()
        return bool(c.get("path") if c.get("kind", "folder") == "folder" else c.get("url"))

    # --- running
    def auto_start(self):
        c = load_config()
        if c.get("auto") and self.configured(c):
            self.run(c, quiet=True)

    def sync_now(self):
        c = self.config()
        if not self.configured(c):
            self.info.setText("Choose a folder or enter the server address first.")
            return
        save_config(c)
        self.run(c)

    def run(self, c, quiet=False):
        if self.busy:
            return
        if getattr(self.win, "settings", None) is not None and self.win.settings.incognito:
            if not quiet:
                self.info.setText("Turn Incognito off first: sync would leave a trace of your reading.")
            return
        self.busy = True
        self.go.setEnabled(False)
        self.info.setText("Syncing…")
        reader = getattr(self.win, "reader", None)
        if reader is not None:
            reader.flush()
        state = reader.state if reader is not None else ReaderState()
        spath = state.path

        def work():
            tmp = ReaderState(spath)
            log = sync.sync(make_backend(c), tmp, rn.notes_dir(), config_file().with_name("sync-base.json"))
            return tmp, log

        def ok(res):
            tmp, log = res
            self.busy = False
            self.go.setEnabled(True)
            state.books = sync.merge_positions(state.books, tmp.books)
            if tmp.prefs_time > state.prefs_time:
                state.prefs, state.prefs_time = dict(tmp.prefs), tmp.prefs_time
            state.save()
            if reader is not None:
                for t in reader.book_tabs():
                    t.reload_notes()
                reader.refresh_recent()
            cc = load_config()
            cc["last"] = time.time()
            save_config(cc)
            n = len(log["notes_changed"])
            self.info.setText(f"Synced. {log['books']} book(s) known, {log['pulled']} notes file(s) updated here, "
                              f"{log['pushed']} sent" + (f". Updated notes of {n} book(s)." if n else "."))

        def err(msg):
            self.busy = False
            self.go.setEnabled(True)
            if not quiet:
                self.info.setText("Sync failed: " + msg)

        run_bg(work, ok, err)
