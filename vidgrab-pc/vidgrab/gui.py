"""Main window of VidGrab."""
import os
import subprocess
import time
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import Qt, QTime, QTimer
from PySide6.QtGui import QDesktopServices, QGuiApplication, QPixmap
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QScrollArea, QSpinBox, QStackedWidget, QTimeEdit, QVBoxLayout, QWidget,
)

import hashlib

from . import books, engine, filedl, media
from .manager import Manager, Settings
from .paths import IS_WINDOWS, app_dir, data_dir
from .player import PlayerDialog
from .theme import stylesheet
from .reader_convert import CONVERT_EXTS
from .reader_doc import NATIVE_EXTS
READER_EXTS = NATIVE_EXTS | CONVERT_EXTS
from .reader_gui import ReaderPage
from .store_gui import StorePage
from .tools_gui import ToolsPage
from .word_tabs import WordEditorHost
from .widgets import ElidedLabel, fmt_size, fmt_time, load_thumb, open_path, reveal, run_bg

SITES = [
    ("YouTube", "https://www.youtube.com"), ("Facebook", "https://www.facebook.com/watch"),
    ("Instagram", "https://www.instagram.com"), ("TikTok", "https://www.tiktok.com"),
    ("X / Twitter", "https://x.com"), ("Vimeo", "https://vimeo.com"),
    ("Dailymotion", "https://www.dailymotion.com"), ("Twitch", "https://www.twitch.tv"),
    ("SoundCloud", "https://soundcloud.com"), ("Reddit", "https://www.reddit.com"),
]
YEAR = datetime.now().year
CATEGORIES = [
    ("🔥 Trending", f"trending videos {YEAR}"), ("🎵 Music", f"top music videos {YEAR}"),
    ("🎮 Gaming", f"gaming highlights {YEAR}"), ("📰 News", "world news today"),
    ("🎬 Trailers", f"movie trailers {YEAR}"), ("😂 Comedy", "funny videos"),
    ("⚽ Sports", "sports highlights"), ("💻 Tech", f"tech reviews {YEAR}"),
]


def file_icon(item):
    return {"Book": "📖", "App": "📦"}.get(getattr(item, "category", ""), "📄") if item.kind == "File" else "▶"


class VerifyDialog(QDialog):
    """SHA-256 fingerprint of a downloaded program, with a one-click VirusTotal lookup."""

    def __init__(self, path, parent):
        super().__init__(parent)
        self.setWindowTitle("Verify download")
        self.resize(640, 260)
        self.sha = ""
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"<b>{Path(path).name}</b>"))
        self.out = QLineEdit("Calculating fingerprint…")
        self.out.setReadOnly(True)
        lay.addWidget(self.out)
        note = QLabel("The fingerprint (SHA-256) identifies this exact file. “Look up on VirusTotal” opens your "
                      "browser and only sends the fingerprint — your file is not uploaded. If VirusTotal has "
                      "never seen the file, or many scanners flag it, don't install it.")
        note.setWordWrap(True)
        note.setObjectName("sub")
        lay.addWidget(note)
        row = QHBoxLayout()
        self.cp = QPushButton("Copy")
        self.vt = QPushButton("Look up on VirusTotal")
        self.vt.setObjectName("primary")
        close = QPushButton("Close")
        for b in (self.cp, self.vt):
            b.setEnabled(False)
        self.cp.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.sha))
        self.vt.clicked.connect(lambda: webbrowser.open(f"https://www.virustotal.com/gui/file/{self.sha}"))
        close.clicked.connect(self.accept)
        row.addStretch(1)
        for b in (self.cp, self.vt, close):
            row.addWidget(b)
        lay.addLayout(row)

        def work():
            h = hashlib.sha256()
            with open(path, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            return h.hexdigest()

        run_bg(work, self._done, lambda e: self.out.setText("Could not read the file: " + e))

    def _done(self, sha):
        self.sha = sha
        self.out.setText(sha)
        self.cp.setEnabled(True)
        self.vt.setEnabled(True)


def card():
    f = QFrame()
    f.setObjectName("card")
    return f


def scroll_area():
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    host = QWidget()
    lay = QVBoxLayout(host)
    lay.setContentsMargins(0, 8, 8, 8)
    lay.setSpacing(10)
    lay.addStretch(1)
    sa.setWidget(host)
    return sa, lay


# --------------------------------------------------------------------- rows
class DownloadRow(QFrame):
    def __init__(self, win, item):
        super().__init__()
        self.win, self.id = win, item.id
        self.setObjectName("card")
        lay = QHBoxLayout(self)
        self.thumb = QLabel()
        load_thumb(self.thumb, item.thumb, (112, 63), file_icon(item))
        lay.addWidget(self.thumb)
        mid = QVBoxLayout()
        self.title = ElidedLabel()
        self.title.setObjectName("title")
        self.status = ElidedLabel()
        self.status.setObjectName("sub")
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        for w in (self.title, self.bar, self.status):
            mid.addWidget(w)
        lay.addLayout(mid, 1)
        self.b1, self.b2, self.b3 = QPushButton(), QPushButton(), QPushButton("Remove")
        self.b1.setFixedWidth(84)
        self.b2.setFixedWidth(84)
        self.b1.clicked.connect(self._b1)
        self.b2.clicked.connect(self._b2)
        self.b3.clicked.connect(lambda: win.manager.remove(self.id))
        for b in (self.b1, self.b2, self.b3):
            lay.addWidget(b)
        self._state = None

    def _b1(self):
        it = self.win.manager.get(self.id)
        if not it:
            return
        if it.status in ("downloading", "processing", "queued", "scheduled"):
            self.win.manager.pause(self.id)
        else:
            self.win.manager.resume(self.id)

    def _b2(self):
        self.win.manager.cancel(self.id)

    def update_from(self, it):
        self.title.setText(it.title or it.url)
        self.bar.setValue(int(it.progress * 1000))
        s = it.status
        if s == "downloading":
            pct = f"{it.progress * 100:.0f}%"
            txt = (f"{it.phase} {pct} · {fmt_size(it.downloaded)} of {fmt_size(it.total)} · "
                   f"{fmt_size(it.speed)}/s · ETA {fmt_time(it.eta)}") if it.total else (
                f"{it.phase} · {fmt_size(it.downloaded)} · {fmt_size(it.speed)}/s")
        elif s == "processing":
            txt = "Converting / merging…"
            self.bar.setValue(1000)
        elif s == "queued":
            txt = "Waiting in queue…"
        elif s == "scheduled":
            txt = "Scheduled for " + datetime.fromtimestamp(it.start_at).strftime("%H:%M")
        elif s == "paused":
            txt = "Paused — press Resume to continue"
        elif s == "error":
            txt = "Error: " + (it.error or "failed")
        else:
            txt = "Cancelled"
        self.status.setText(txt)
        if self._state != s:
            self._state = s
            running = s in ("downloading", "processing", "queued", "scheduled")
            self.b1.setText("Pause" if running else ("Retry" if s in ("error", "cancelled") else "Resume"))
            self.b2.setVisible(s not in ("cancelled",))
            self.b2.setText("Cancel")
            self.b2.setObjectName("danger")
            self.b2.style().unpolish(self.b2); self.b2.style().polish(self.b2)
            self.b3.setVisible(not running)


class LibraryRow(QFrame):
    def __init__(self, win, item):
        super().__init__()
        self.win, self.id = win, item.id
        self.setObjectName("card")
        lay = QHBoxLayout(self)
        self.thumb = QLabel()
        load_thumb(self.thumb, item.thumb, (112, 63), file_icon(item))
        lay.addWidget(self.thumb)
        mid = QVBoxLayout()
        t = ElidedLabel(item.title or Path(item.filepath).name)
        t.setObjectName("title")
        t.setText(item.title or Path(item.filepath).name)
        size = ""
        try:
            size = fmt_size(os.path.getsize(item.filepath))
        except OSError:
            size = "file missing"
        sub = ElidedLabel(f"{size} · {item.filepath}")
        sub.setObjectName("sub")
        sub.setText(f"{size} · {item.filepath}")
        mid.addWidget(t)
        mid.addWidget(sub)
        lay.addLayout(mid, 1)
        ext_ = Path(item.filepath).suffix.lower()
        is_media = ext_ in (media.AUDIO_EXTS | media.VIDEO_EXTS)
        buttons = []
        if is_media:
            play = QPushButton("▶ Play")
            play.setObjectName("primary")
            play.clicked.connect(lambda: win.play(self.id))
            conv = QPushButton("Convert")
            conv.setToolTip("Convert this file to another format")
            conv.clicked.connect(lambda: win.open_tool("convert", [win.manager.get(self.id).filepath]))
            buttons += [play, conv]
        else:
            op = QPushButton("Open")
            op.setObjectName("primary")
            op.setToolTip("Open with the default program (for a program or app: install / run it)")
            if ext_ in READER_EXTS and ext_ not in (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg"):
                rd = QPushButton("📖 Read")
                rd.setObjectName("primary")
                rd.clicked.connect(lambda: win.open_reader(win.manager.get(self.id).filepath))
                op.setObjectName("")
                buttons.insert(0, rd)
            if ext_ in books.BOOK_EXTS - {".txt", ".htm", ".html"}:
                bc = QPushButton("Convert")
                bc.setToolTip("Convert this book to another format")
                bc.clicked.connect(lambda: win.open_book_tool("convert", win.manager.get(self.id).filepath))
                bs = QPushButton("Make smaller")
                bs.clicked.connect(lambda: win.open_book_tool("shrink", win.manager.get(self.id).filepath))
                buttons += [bc, bs]
            op.clicked.connect(lambda: open_path(win.manager.get(self.id).filepath))
            buttons.append(op)
            if ext_ in (filedl.SOFTWARE_EXTS | filedl.ARCHIVE_EXTS):
                ver = QPushButton("Verify")
                ver.setToolTip("Check the file's fingerprint (SHA-256) and look it up on VirusTotal")
                ver.clicked.connect(lambda: VerifyDialog(win.manager.get(self.id).filepath, win).exec())
                buttons.append(ver)
        folder = QPushButton("Folder")
        folder.clicked.connect(lambda: reveal(win.manager.get(self.id).filepath))
        rm = QPushButton("Remove")
        rm.setToolTip("Remove from this list (keeps the file)")
        rm.clicked.connect(lambda: win.manager.remove(self.id))
        dele = QPushButton("Delete")
        dele.setToolTip("Delete the file from disk")
        dele.clicked.connect(lambda: win.delete_file(self.id))
        if is_media:
            ext = QPushButton("Open")
            ext.setToolTip("Open with the default Windows player")
            ext.clicked.connect(lambda: open_path(win.manager.get(self.id).filepath))
            buttons.append(ext)
        buttons += [folder, rm, dele]
        for b in buttons:
            lay.addWidget(b)


class SearchRow(QFrame):
    def __init__(self, win, entry):
        super().__init__()
        self.setObjectName("card")
        lay = QHBoxLayout(self)
        th = QLabel()
        load_thumb(th, entry.get("thumb"), (128, 72))
        lay.addWidget(th)
        mid = QVBoxLayout()
        t = ElidedLabel(entry["title"])
        t.setObjectName("title")
        t.setText(entry["title"])
        meta = " · ".join(x for x in (entry.get("channel"), fmt_time(entry.get("duration")) if entry.get("duration") else "") if x)
        s = ElidedLabel(meta)
        s.setObjectName("sub")
        s.setText(meta)
        mid.addWidget(t)
        mid.addWidget(s)
        lay.addLayout(mid, 1)
        dl = QPushButton("⬇ Download")
        dl.setObjectName("primary")
        dl.clicked.connect(lambda: (win.queue_entry(entry), dl.setText("✓ Added")))
        pv = QPushButton("Open page")
        pv.clicked.connect(lambda: webbrowser.open(entry["url"]))
        lay.addWidget(pv)
        lay.addWidget(dl)


# ------------------------------------------------------------------ dialogs
class PlaylistDialog(QDialog):
    def __init__(self, info, parent):
        super().__init__(parent)
        self.setWindowTitle("Playlist")
        self.resize(620, 480)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"<b>{info['title']}</b> — {len(info['entries'])} videos. Choose what to download:"))
        self.list = QListWidget()
        for e in info["entries"]:
            it = QListWidgetItem(e["title"])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked)
            it.setData(Qt.UserRole, e)
            self.list.addItem(it)
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        for text, state in (("Select all", Qt.Checked), ("Select none", Qt.Unchecked)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, s=state: self._all(s))
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Add to downloads")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _all(self, state):
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(state)

    def selected(self):
        return [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())
                if self.list.item(i).checkState() == Qt.Checked]


class BatchDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Add many links")
        self.resize(560, 360)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Paste links, one per line (or all mixed together):"))
        self.text = QPlainTextEdit()
        lay.addWidget(self.text, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)


class SideTabs:
    """Sidebar navigation that drives a stack of pages (same small API as a QTabWidget)."""

    def __init__(self, nav_layout):
        self.nav = nav_layout
        self.on_change = None
        self.first = nav_layout.count()   # nav buttons go here, above the stretch
        self.stack = QStackedWidget()
        self.buttons = []

    def addTab(self, widget, label):  # noqa: N802
        i = len(self.buttons)
        b = QPushButton(label)
        b.setObjectName("nav")
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda _=False, i=i: self.setCurrentIndex(i))
        self.nav.insertWidget(self.first + i, b)
        self.buttons.append(b)
        self.stack.addWidget(widget)
        if i == 0:
            b.setChecked(True)

    def setCurrentIndex(self, i):  # noqa: N802
        self.stack.setCurrentIndex(i)
        for n, b in enumerate(self.buttons):
            b.setChecked(n == i)
        if getattr(self, "on_change", None):
            self.on_change(i)

    def setTabText(self, i, text):  # noqa: N802
        self.buttons[i].setText(text)


# -------------------------------------------------------------- main window
class MainWindow(QMainWindow):
    def __init__(self, settings: Settings, manager: Manager):
        super().__init__()
        self.settings, self.manager = settings, manager
        self.setWindowTitle("VidGrab — video downloader")
        self.resize(1040, 720)
        self.setAcceptDrops(True)
        self._players = []
        self._rows = {"dl": {}, "lib": {}}
        self._seen_clip = ""
        self._clip_url = None

        root = QWidget()
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # --- sidebar
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(210)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(14, 18, 14, 14)
        sl.setSpacing(4)
        brand = QHBoxLayout()
        logo = QLabel()
        icon = app_dir() / "assets" / "icon.png"
        if icon.exists():
            logo.setPixmap(QPixmap(str(icon)).scaled(38, 38, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        names = QVBoxLayout()
        names.setSpacing(0)
        b1 = QLabel("VidGrab")
        b1.setObjectName("brand")
        b2 = QLabel("Video downloader")
        b2.setObjectName("tagline")
        names.addWidget(b1)
        names.addWidget(b2)
        brand.addWidget(logo)
        brand.addLayout(names)
        brand.addStretch(1)
        sl.addLayout(brand)
        sl.addSpacing(18)
        self.tabs = SideTabs(sl)
        sl.addStretch(1)
        self.incog = QPushButton()
        self.incog.setObjectName("incog")
        self.incog.setCheckable(True)
        self.incog.setCursor(Qt.PointingHandCursor)
        self.incog.setChecked(settings.incognito)
        self.incog.toggled.connect(self._set_incognito)
        sl.addWidget(self.incog)
        self.side = side
        outer.addWidget(side)

        # --- main column
        main = QWidget()
        v = QVBoxLayout(main)
        v.setContentsMargins(22, 20, 22, 10)
        v.setSpacing(12)
        self.main_col = v
        outer.addWidget(main, 1)

        hero = self.hero = QFrame()
        hero.setObjectName("hero")
        hv = QVBoxLayout(hero)
        hv.setContentsMargins(16, 14, 16, 14)
        hv.setSpacing(10)
        row1 = QHBoxLayout()
        self.url = QLineEdit()
        self.url.setObjectName("hero")
        self.url.setClearButtonEnabled(True)
        self.url.setPlaceholderText("Paste any link — video, playlist, book, app or file…")
        self.url.returnPressed.connect(self.on_add)
        paste = QPushButton("Paste")
        paste.setToolTip("Paste the link you copied")
        paste.clicked.connect(lambda: self.url.setText(QGuiApplication.clipboard().text().strip()))
        add = QPushButton("⬇  Download")
        add.setObjectName("primary")
        add.setProperty("class", "big")
        add.setStyleSheet("padding: 13px 26px; font-size: 15px; border-radius: 12px;")
        add.clicked.connect(self.on_add)
        row1.addWidget(self.url, 1)
        row1.addWidget(paste)
        row1.addWidget(add)
        hv.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.kind = QComboBox()
        self.kind.addItems(engine.KINDS)
        self.kind.setCurrentText(settings.default_kind)
        self.quality = QComboBox()
        self.quality.addItems(engine.QUALITIES)
        self.quality.setCurrentText(settings.default_quality)
        self.kind.currentTextChanged.connect(self._kind_changed)
        self.sched = QCheckBox("Start later at")
        self.when = QTimeEdit(QTime.currentTime().addSecs(3600))
        self.when.setDisplayFormat("HH:mm")
        self.when.setEnabled(False)
        self.sched.toggled.connect(self.when.setEnabled)
        batch = QPushButton("Add many links…")
        batch.clicked.connect(self.on_batch)
        lbl = QLabel("Save as")
        lbl.setObjectName("sub")
        row2.addWidget(lbl)
        row2.addWidget(self.kind)
        row2.addWidget(self.quality)
        row2.addSpacing(14)
        row2.addWidget(self.sched)
        row2.addWidget(self.when)
        row2.addStretch(1)
        row2.addWidget(batch)
        hv.addLayout(row2)
        v.addWidget(hero)

        # --- clipboard banner
        self.banner = QFrame()
        self.banner.setObjectName("banner")
        bl = QHBoxLayout(self.banner)
        self.banner_lbl = ElidedLabel()
        bl.addWidget(self.banner_lbl, 1)
        bdl = QPushButton("Download this link")
        bdl.setObjectName("primary")
        bdl.clicked.connect(self._banner_download)
        bx = QPushButton("Dismiss")
        bx.clicked.connect(self.banner.hide)
        bl.addWidget(bdl)
        bl.addWidget(bx)
        self.banner.hide()
        v.addWidget(self.banner)

        # --- pages
        v.addWidget(self.tabs.stack, 1)
        self._build_search_tab()
        self._build_downloads_tab()
        self._build_library_tab()
        self.store = StorePage(self)
        self.tabs.addTab(self.store, "📚   Books && Apps")
        self.tools = ToolsPage(self)
        self.tabs.addTab(self.tools, "🛠   Tools")
        self.reader = ReaderPage(self)
        self.tabs.addTab(self.reader, "📖   Reader")
        self.word = WordEditorHost(self)
        self.tabs.addTab(self.word, "✍   Editor")
        QTimer.singleShot(4000, self.tools.pages["sync"].auto_start)
        self._build_settings_tab()
        self.tabs.on_change = self._page_changed
        self._kind_changed(self.kind.currentText())
        self._update_incognito_ui()

        self.statusBar().showMessage("Ready")
        QGuiApplication.clipboard().dataChanged.connect(self._clipboard_changed)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(300)
        self.refresh()

    # ---- tabs
    def _build_search_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        row = QHBoxLayout()
        self.q = QLineEdit()
        self.q.setPlaceholderText("Search YouTube for videos or music…")
        self.q.returnPressed.connect(self.on_search)
        go = QPushButton("Search")
        go.setObjectName("primary")
        go.clicked.connect(self.on_search)
        row.addWidget(self.q, 1)
        row.addWidget(go)
        lay.addLayout(row)
        chips = QHBoxLayout()
        for label, query in CATEGORIES:
            b = QPushButton(label)
            b.setObjectName("chip")
            b.clicked.connect(lambda _=False, q=query: (self.q.setText(q), self.on_search()))
            chips.addWidget(b)
        chips.addStretch(1)
        lay.addLayout(chips)
        sites = QHBoxLayout()
        sites.addWidget(QLabel("Open a site, then copy a video link:"))
        for name, url in SITES[:5]:
            b = QPushButton(name)
            b.clicked.connect(lambda _=False, u=url: webbrowser.open(u))
            sites.addWidget(b)
        more = QPushButton("More sites ▾")
        menu = QMenu(more)
        for name, url in SITES[5:]:
            menu.addAction(name, lambda u=url: webbrowser.open(u))
        more.setMenu(menu)
        sites.addWidget(more)
        sites.addStretch(1)
        lay.addLayout(sites)
        self.search_area, self.search_lay = scroll_area()
        self.search_hint = QLabel("🔍\n\nSearch for a video or song, or pick a category.\nYou can also paste any link in the box above.")
        self.search_hint.setObjectName("empty")
        self.search_hint.setAlignment(Qt.AlignCenter)
        self.search_lay.insertWidget(0, self.search_hint)
        lay.addWidget(self.search_area, 1)
        self.tabs.addTab(w, "🔍   Discover")

    def _build_downloads_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        row = QHBoxLayout()
        self.total_lbl = QLabel("")
        self.total_lbl.setObjectName("sub")
        pa, ra, cc = QPushButton("Pause all"), QPushButton("Resume all"), QPushButton("Clear cancelled")
        wipe = QPushButton("Cancel all")
        wipe.setObjectName("danger")
        wipe.setToolTip("Stop everything and delete the unfinished files")
        wipe.clicked.connect(self._confirm_clear_all)
        pa.clicked.connect(self.manager.pause_all)
        ra.clicked.connect(self.manager.resume_all)
        cc.clicked.connect(self.manager.clear_finished)
        row.addWidget(self.total_lbl, 1)
        for b in (pa, ra, cc, wipe):
            row.addWidget(b)
        lay.addLayout(row)
        self.dl_area, self.dl_lay = scroll_area()
        self.dl_empty = QLabel("⬇\n\nNo downloads yet.\nPaste a link above and press Download.")
        self.dl_empty.setObjectName("empty")
        self.dl_empty.setAlignment(Qt.AlignCenter)
        self.dl_lay.insertWidget(0, self.dl_empty)
        lay.addWidget(self.dl_area, 1)
        self.tabs.addTab(w, "⬇   Downloads")

    def _build_library_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        row = QHBoxLayout()
        self.lib_lbl = QLabel("")
        self.lib_lbl.setObjectName("sub")
        of = QPushButton("Open download folder")
        of.clicked.connect(lambda: (Path(self.settings.folder).mkdir(parents=True, exist_ok=True),
                                    open_path(self.settings.folder)))
        cl = QPushButton("Clear list")
        cl.setToolTip("Remove these entries from the list (your files are kept)")
        cl.clicked.connect(self.manager.clear_done)
        row.addWidget(self.lib_lbl, 1)
        row.addWidget(cl)
        row.addWidget(of)
        lay.addLayout(row)
        self.lib_area, self.lib_lay = scroll_area()
        self.lib_empty = QLabel("📁\n\nFinished downloads from this session show up here.")
        self.lib_empty.setObjectName("empty")
        self.lib_empty.setAlignment(Qt.AlignCenter)
        self.lib_lay.insertWidget(0, self.lib_empty)
        lay.addWidget(self.lib_area, 1)
        self.tabs.addTab(w, "📁   Library")

    def _build_settings_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        c = card()
        form = QFormLayout(c)
        form.setContentsMargins(18, 18, 18, 18)
        form.setVerticalSpacing(12)
        s = self.settings

        self.f_folder = QLineEdit(s.folder)
        self.f_folder.editingFinished.connect(self._apply_settings)
        br = QPushButton("Browse…")
        br.clicked.connect(self._browse)
        fr = QHBoxLayout()
        fr.addWidget(self.f_folder, 1)
        fr.addWidget(br)
        form.addRow("Save downloads to", fr)

        self.f_conc = QSpinBox()
        self.f_conc.setRange(1, 8)
        self.f_conc.setValue(s.max_concurrent)
        self.f_conc.valueChanged.connect(self._apply_settings)
        form.addRow("Downloads at the same time", self.f_conc)

        self.f_limit = QLineEdit(s.limit_rate)
        self.f_limit.setPlaceholderText("unlimited   (examples: 500K, 2M)")
        self.f_limit.editingFinished.connect(self._apply_settings)
        form.addRow("Speed limit per download", self.f_limit)

        self.f_subs = QCheckBox("Also download English subtitles (.srt) when available")
        self.f_subs.setChecked(s.subtitles)
        self.f_subs.toggled.connect(self._apply_settings)
        form.addRow("Subtitles", self.f_subs)

        self.f_cookies = QComboBox()
        self.f_cookies.addItems(engine.BROWSERS)
        self.f_cookies.setCurrentText(s.cookies_browser)
        self.f_cookies.setToolTip("Use the login of this browser for private / age-restricted videos")
        self.f_cookies.currentTextChanged.connect(self._apply_settings)
        form.addRow("Use logins from browser", self.f_cookies)

        self.f_theme = QComboBox()
        self.f_theme.addItems(["dark", "light"])
        self.f_theme.setCurrentText(s.theme)
        self.f_theme.currentTextChanged.connect(self._apply_settings)
        form.addRow("Theme", self.f_theme)

        self.f_incog = QCheckBox("Incognito — keep no history (list, library and unfinished downloads are not saved)")
        self.f_incog.setChecked(s.incognito)
        self.f_incog.toggled.connect(self._set_incognito)
        form.addRow("Privacy", self.f_incog)

        self.f_clip = QCheckBox("Offer to download links I copy")
        self.f_clip.setChecked(s.watch_clipboard)
        self.f_clip.toggled.connect(self._apply_settings)
        form.addRow("Clipboard", self.f_clip)

        self.ver = QLabel("yt-dlp version: …")
        up = QPushButton("Update downloader engine")
        up.setToolTip("Sites change often. If downloads stop working, update yt-dlp.")
        up.clicked.connect(lambda: self._update_engine(up))
        ur = QHBoxLayout()
        ur.addWidget(self.ver, 1)
        ur.addWidget(up)
        form.addRow("Engine", ur)
        from .helpers_gui import HelpersCard
        self.helpers_card = HelpersCard()
        form.addRow("Helpers", self.helpers_card)
        lay.addWidget(c)
        note = QLabel("Only download videos you have the right to save. Downloading from some sites "
                      "may be against their terms of service — use this for personal use.")
        note.setObjectName("sub")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)
        self.tabs.addTab(w, "⚙   Settings")
        run_bg(engine.version, lambda t: self.ver.setText(f"yt-dlp version: {t}"))

    # ---- settings
    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Choose download folder", self.settings.folder)
        if d:
            self.f_folder.setText(d)
            self._apply_settings()

    def _apply_settings(self, *_):
        s = self.settings
        s.folder = self.f_folder.text().strip() or s.folder
        s.max_concurrent = self.f_conc.value()
        s.limit_rate = self.f_limit.text().strip()
        s.subtitles = self.f_subs.isChecked()
        s.cookies_browser = self.f_cookies.currentText()
        s.watch_clipboard = self.f_clip.isChecked()
        theme_changed = s.theme != self.f_theme.currentText()
        s.theme = self.f_theme.currentText()
        s.default_kind = self.kind.currentText()
        s.default_quality = self.quality.currentText()
        s.save(data_dir() / "settings.json")
        if theme_changed:
            apply_theme(s.theme)

    def _update_engine(self, btn):
        btn.setEnabled(False)
        self.ver.setText("Updating…")

        def ok(msg):
            btn.setEnabled(True)
            self.status(msg)
            run_bg(engine.version, lambda t: self.ver.setText(f"yt-dlp version: {t}"))

        def err(msg):
            btn.setEnabled(True)
            self.ver.setText("Update failed")
            QMessageBox.warning(self, "Update", msg)

        run_bg(engine.update, ok, err)

    def toggle_side(self):
        self.side.setVisible(not self.side.isVisible())

    def _page_changed(self, i):
        editor = self.tabs.stack.widget(i) is self.word      # the Editor fills the whole window, like a word processor
        self.side.setVisible(not editor)
        self.main_col.setContentsMargins(*((0, 0, 0, 0) if editor else (22, 20, 22, 10)))
        self.hero.setVisible(i <= 3)   # the link box belongs to Discover / Downloads / Library / Books & Apps
        if i != self.TOOLS_INDEX:
            self.tools.pages["cut"].stop()

    TOOLS_INDEX = 4
    READER_INDEX = 5
    EDITOR_INDEX = 6

    def open_reader(self, path):
        self.tabs.setCurrentIndex(self.READER_INDEX)
        self.reader.open_path(path)

    def open_book_tool(self, mode, path):
        self.open_tool("books", [path])
        self.tools.pages["books"].set_mode(mode)

    def open_tool(self, key, paths):
        self.tabs.setCurrentIndex(self.TOOLS_INDEX)
        self.tools.open_files(key, paths)

    def _set_incognito(self, on):
        self.manager.set_incognito(on)
        self.settings.incognito = on
        self.settings.save(data_dir() / "settings.json")
        self.f_incog.blockSignals(True)
        self.f_incog.setChecked(on)
        self.f_incog.blockSignals(False)
        self._update_incognito_ui()
        self.status("Incognito is ON — nothing about your downloads is remembered." if on
                    else "Incognito is OFF — your download list is saved between sessions.")

    def _update_incognito_ui(self):
        on = self.settings.incognito
        self.incog.blockSignals(True)
        self.incog.setChecked(on)
        self.incog.blockSignals(False)
        self.incog.setText("🕶  Incognito: ON" if on else "Incognito: OFF")
        self.incog.setToolTip("ON: no history. The download list and library are never saved and "
                              "unfinished downloads are deleted when you quit.\nYour finished files stay in your folder.")

    def _confirm_clear_all(self):
        n = len([i for i in self.manager.items if i.status != "done"])
        if n and QMessageBox.question(self, "Cancel all", f"Stop and delete {n} unfinished download(s)?") == QMessageBox.Yes:
            self.manager.clear_all()

    def _kind_changed(self, text):
        self.quality.setEnabled(text.startswith("Video"))
        self.settings.default_kind = text

    # ---- adding
    def status(self, msg):
        self.statusBar().showMessage(msg, 8000)

    def _start_at(self):
        if not self.sched.isChecked():
            return 0.0
        t = self.when.time()
        dt = datetime.now().replace(hour=t.hour(), minute=t.minute(), second=0, microsecond=0)
        if dt <= datetime.now():
            dt += timedelta(days=1)
        return dt.timestamp()

    def on_add(self):
        urls = engine.extract_urls(self.url.text())
        if not urls:
            self.status("Paste a link that starts with http:// or https://")
            return
        self.url.clear()
        self.add_urls(urls)

    def on_batch(self):
        d = BatchDialog(self)
        if d.exec() == QDialog.Accepted:
            urls = engine.extract_urls(d.text.toPlainText())
            if urls:
                self.add_urls(urls)

    def add_urls(self, urls):
        start_at = self._start_at()
        for url in urls:
            if filedl.looks_like_file(url):          # a direct link to a book / program / APK / archive
                self.manager.add_file(url, start_at=start_at)
                self.status("Added file download")
                self.tabs.setCurrentIndex(1)
                continue
            self.status(f"Checking link… {url[:70]}")
            run_bg(lambda u=url: self._check_link(u),
                   lambda res, u=url: self._checked(u, res, start_at),
                   lambda err, u=url: self._ask_add(u, err))

    def _check_link(self, url):
        """Runs in the background. A link that is a plain file download goes to the file downloader,
        everything else is handed to the video engine."""
        if not filedl.is_known_video_host(url):
            p = filedl.probe(url, timeout=10)
            if p.get("is_file") and not p.get("media"):
                return ("file", p)
        return ("video", engine.analyze(url, self.settings.cookies_browser))

    def _checked(self, url, res, start_at):
        if res[0] == "file":
            self.manager.add_file(url, start_at=start_at)
            self.status("Added file download")
            self.tabs.setCurrentIndex(1)
        else:
            self._analyzed(url, res[1], start_at)

    def _ask_add(self, url, err):
        self.status("Could not read that link")
        r = QMessageBox.question(
            self, "Could not read link",
            f"{err}\n\nAdd it to the queue anyway and let the downloader try?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r == QMessageBox.Yes:
            self.manager.add(url, kind=self.kind.currentText(), quality=self.quality.currentText())
            self.tabs.setCurrentIndex(1)

    def _analyzed(self, url, info, start_at):
        if info["kind"] == "playlist":
            d = PlaylistDialog(info, self)
            if d.exec() != QDialog.Accepted:
                return
            entries = [e for e in d.selected() if e.get("url")]
            for e in entries:
                self.queue_entry(e, subfolder=info["title"], start_at=start_at, switch=False)
            self.status(f"Added {len(entries)} videos from “{info['title']}”")
        else:
            self.queue_entry(info["entries"][0], start_at=start_at, switch=False)
            self.status("Added to downloads")
        self.tabs.setCurrentIndex(1)

    def queue_option(self, result, opt):
        """Called by the Books & Apps page: queue one chosen file."""
        self.manager.add_file(opt.url, title=result.title, filename=opt.filename, category=result.category,
                              source=result.source, thumb=result.thumb)
        self.status(f"Added “{result.title}” to Downloads")

    def queue_entry(self, e, subfolder="", start_at=0.0, switch=True):
        self.manager.add(e["url"], e.get("title", ""), e.get("thumb", ""), self.kind.currentText(),
                         self.quality.currentText(), subfolder, start_at)
        if switch:
            self.status("Added to downloads")

    # ---- search
    def on_search(self):
        q = self.q.text().strip()
        if not q:
            return
        self._clear_search()
        self.search_hint.setText("Searching…")
        self.search_hint.show()

        def ok(results):
            self._clear_search()
            if not results:
                self.search_hint.setText("No results.")
                self.search_hint.show()
                return
            self.search_hint.hide()
            for i, e in enumerate(results):
                if e.get("url"):
                    self.search_lay.insertWidget(i, SearchRow(self, e))

        def err(msg):
            self.search_hint.setText("Search failed: " + msg)

        run_bg(lambda: engine.search(q, 20, self.settings.cookies_browser), ok, err)

    def _clear_search(self):
        for i in reversed(range(self.search_lay.count())):
            w = self.search_lay.itemAt(i).widget()
            if isinstance(w, SearchRow):
                w.setParent(None)
                w.deleteLater()

    # ---- clipboard / drag and drop
    def _clipboard_changed(self):
        if not self.settings.watch_clipboard:
            return
        text = QGuiApplication.clipboard().text().strip()
        if text == self._seen_clip:
            return
        self._seen_clip = text
        urls = engine.extract_urls(text)
        if len(urls) == 1 and len(text) < 500 and not any(
                i.url == urls[0] for i in self.manager.items):
            self._clip_url = urls[0]
            self.banner_lbl.setText("Link copied: " + urls[0])
            self.banner.show()

    def _banner_download(self):
        self.banner.hide()
        if self._clip_url:
            self.add_urls([self._clip_url])

    def dragEnterEvent(self, e):  # noqa: N802
        if e.mimeData().hasText() or e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):  # noqa: N802
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if files and self.tabs.stack.currentWidget() is self.word:
            self.word.open_paths([f for f in files if os.path.isfile(f)])
            return
        if files:
            from .tools_gui import local_media
            if local_media(files):
                page = self.tools.stack.currentWidget()
                key = next(k for k, w in self.tools.pages.items() if w is page)
                self.open_tool(key if self.tabs.stack.currentIndex() == self.TOOLS_INDEX else "convert", files)
                return
            if self.tabs.stack.currentIndex() == self.READER_INDEX:
                self.reader.open_path(files[0])
                return
            from .books_gui import book_files
            from .pdftools_gui import usable
            if usable(files):
                page = self.tools.stack.currentWidget()
                key = next(k for k, w in self.tools.pages.items() if w is page)
                on_tools = self.tabs.stack.currentIndex() == self.TOOLS_INDEX
                self.open_tool(key if on_tools and key in ("bookcut", "filemerge", "books", "organize", "markup", "protect", "editor", "compare", "access") else "books", files)
                return
        urls = engine.extract_urls(e.mimeData().text())
        if urls:
            self.add_urls(urls)

    # ---- actions on library items
    def play(self, item_id):
        it = self.manager.get(item_id)
        if not it or not os.path.exists(it.filepath):
            QMessageBox.information(self, "Play", "The file could not be found.")
            return
        p = PlayerDialog(it.filepath, self)
        self._players.append(p)
        p.destroyed.connect(lambda _=None, p=p: self._players.remove(p) if p in self._players else None)
        p.show()

    def delete_file(self, item_id):
        it = self.manager.get(item_id)
        if not it:
            return
        r = QMessageBox.question(self, "Delete file", f"Delete this file from your computer?\n\n{it.filepath}")
        if r == QMessageBox.Yes:
            self.manager.remove(item_id, delete_file=True)

    # ---- periodic refresh
    def refresh(self):
        items = list(self.manager.items)
        dl = [i for i in items if i.status != "done"]
        lib = [i for i in reversed(items) if i.status == "done"]
        self._sync("dl", self.dl_lay, dl, DownloadRow)
        self._sync("lib", self.lib_lay, lib, LibraryRow, update=False)
        self.dl_empty.setVisible(not dl)
        self.lib_empty.setVisible(not lib)
        active = [i for i in dl if i.status in ("downloading", "processing")]
        speed = sum(i.speed for i in active)
        self.total_lbl.setText(
            f"{len(active)} active · {len(dl)} in list" + (f" · {fmt_size(speed)}/s" if speed else ""))
        self.lib_lbl.setText(f"{len(lib)} downloaded · saved in {self.settings.folder}")
        self.tabs.setTabText(1, f"⬇   Downloads ({len(dl)})" if dl else "⬇   Downloads")
        self.tabs.setTabText(2, f"📁   Library ({len(lib)})" if lib else "📁   Library")

    def _sync(self, key, layout, items, cls, update=True):
        rows = self._rows[key]
        wanted = {i.id for i in items}
        for rid in list(rows):
            if rid not in wanted:
                w = rows.pop(rid)
                w.setParent(None)
                w.deleteLater()
        for pos, it in enumerate(items):
            row = rows.get(it.id)
            if row is None:
                row = rows[it.id] = cls(self, it)
                layout.insertWidget(pos, row)
            if update:
                row.update_from(it)

    def closeEvent(self, e):  # noqa: N802
        left = self.word.unsaved()
        if left:
            self.tabs.setCurrentIndex(self.tabs.stack.indexOf(self.word))
            names = ", ".join((p.files.path and os.path.basename(p.files.path)) or p.doc_name for p in left)
            r = QMessageBox.question(self, "Unsaved documents", f"These Editor documents have unsaved changes: {names}. Quit without saving?")
            if r != QMessageBox.Yes:
                e.ignore()
                return
        ed = self.tools.pages.get("editor")
        if ed is not None and ed.has_unsaved():
            self.tabs.setCurrentIndex(self.TOOLS_INDEX)
            self.tools.open_files("editor", [])
            r = QMessageBox.question(self, "Unsaved document", "The document in Write & edit has unsaved changes. Quit without saving?")
            if r != QMessageBox.Yes:
                e.ignore()
                return
        active = [i for i in self.manager.items if i.status in ("downloading", "processing")]
        if active:
            r = QMessageBox.question(
                self, "Quit VidGrab",
                f"{len(active)} download(s) are still in progress.\n\n" + (
                    "Incognito is ON, so unfinished downloads will be deleted." if self.settings.incognito
                    else "They will be paused and can be resumed next time.") + "\n\nQuit?")
            if r != QMessageBox.Yes:
                e.ignore()
                return
        self.reader.flush()
        self.reader.shutdown()
        self._apply_settings()
        self.manager.shutdown()
        e.accept()


def apply_theme(theme: str):
    QApplication.instance().setStyleSheet(stylesheet(theme if theme in ("dark", "light") else "dark"))
