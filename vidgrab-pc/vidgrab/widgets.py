"""Small reusable Qt helpers and widgets."""
import os
import subprocess
import threading
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QPainter, QPixmap
from PySide6.QtWidgets import QLabel, QSizePolicy

from .paths import IS_WINDOWS


class _Dispatcher(QObject):
    call = Signal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(self._invoke, Qt.QueuedConnection)

    @Slot(object)
    def _invoke(self, fn):
        try:
            fn()
        except RuntimeError:
            pass  # widget was deleted while the background job ran


_dispatcher = None


def run_bg(work, on_ok=None, on_err=None):
    """Run work() in a thread; call on_ok(result) / on_err(message) on the GUI thread."""
    global _dispatcher
    if _dispatcher is None:
        _dispatcher = _Dispatcher()

    def target():
        try:
            res = work()
        except Exception as e:  # noqa: BLE001
            msg = str(e) or e.__class__.__name__
            if on_err:
                _dispatcher.call.emit(lambda: on_err(msg))
            return
        if on_ok:
            _dispatcher.call.emit(lambda: on_ok(res))

    threading.Thread(target=target, daemon=True).start()


_thumb_cache = {}


def load_thumb(label: QLabel, url, size=(128, 72), placeholder="▶"):
    """Fetch a thumbnail in the background and show it on the label."""
    label.setFixedSize(*size)
    label.setAlignment(Qt.AlignCenter)
    label.setObjectName("thumb")
    if not url:
        label.setText(placeholder)
        return
    if url in _thumb_cache:
        label.setPixmap(_thumb_cache[url])
        return

    def fetch():
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.read()

    def show(data):
        pm = QPixmap()
        if pm.loadFromData(data):
            pm = pm.scaled(size[0], size[1], Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            pm = pm.copy(0, 0, size[0], size[1])
            _thumb_cache[url] = pm
            label.setPixmap(pm)

    label.setText(placeholder)
    run_bg(fetch, show)


class ElidedLabel(QLabel):
    """Single-line label that shortens long text with an ellipsis."""

    def __init__(self, text=""):
        super().__init__()
        self._full = text
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setMinimumWidth(0)

    def setText(self, text):  # noqa: N802
        self._full = text
        self.setToolTip(text)
        self.update()

    def text(self):
        return self._full

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        fm = self.fontMetrics()
        p.setPen(self.palette().windowText().color())
        p.drawText(self.rect(), int(self.alignment()) | Qt.AlignVCenter,
                   fm.elidedText(self._full, Qt.ElideRight, self.width()))

    def minimumSizeHint(self):  # noqa: N802
        s = super().minimumSizeHint()
        s.setWidth(0)
        return s


def fmt_size(n):
    if not n:
        return "—"
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def fmt_time(sec):
    if not sec:
        return "—"
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def url_to_qurl(path):
    return QUrl.fromLocalFile(path)


def open_path(path: str):
    if not path or not os.path.exists(path):
        return False
    if IS_WINDOWS:
        os.startfile(path)  # noqa: S606
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))
    return True


def reveal(path: str):
    if path and os.path.exists(path) and IS_WINDOWS:
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    else:
        open_path(str(Path(path).parent) if path else "")
