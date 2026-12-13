"""Whole-book text search, done in small time slices on the GUI thread so the window never freezes."""
import re
import time
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal

MAX_HITS = 3000
SLICE_SECONDS = 0.025


@dataclass
class Hit:
    page: int            # 0-based
    rect: tuple          # x0, y0, x1, y1 in points
    snippet: str


def _norm(text):
    return re.sub(r"\s+", " ", text or "")


def snippets_for(text, needle, count, before=45, after=70):
    """One context snippet per match. Matches are paired by order; if the page text and the match list disagree
    in number, the last known snippet is reused rather than guessing."""
    t, n = _norm(text), _norm(needle).strip()
    low, nl = t.lower(), n.lower()
    spots, i = [], low.find(nl) if nl else -1
    while i != -1:
        spots.append(i)
        i = low.find(nl, i + max(1, len(nl)))
    out = []
    for k in range(count):
        if not spots:
            out.append(n)
            continue
        at = spots[min(k, len(spots) - 1)]
        a, b = max(0, at - before), min(len(t), at + len(nl) + after)
        out.append(("…" if a else "") + t[a:b].strip() + ("…" if b < len(t) else ""))
    return out


class SearchJob(QObject):
    hits_found = Signal(list)          # list[Hit], in page order
    progress = Signal(int, int, int)   # pages done, pages total, hits so far
    finished = Signal(int, bool)       # hit count, stopped early because of the cap

    def __init__(self, parent=None):
        super().__init__(parent)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._tick)
        self.doc, self.needle, self.page, self.count, self.running = None, "", 0, 0, False

    def start(self, doc, needle):
        self.cancel()
        self.doc, self.needle = doc, needle.strip()
        self.page, self.count = 0, 0
        if not self.needle or not doc:
            self.finished.emit(0, False)
            return
        self.running = True
        self._timer.start()

    def cancel(self):
        self.running = False
        self._timer.stop()

    def _tick(self):
        if not self.running:
            return
        n = self.doc.page_count
        found, t0 = [], time.perf_counter()
        capped = False
        while self.page < n and time.perf_counter() - t0 < SLICE_SECONDS:
            rects = self.doc.search_page(self.page, self.needle)
            if rects:
                snips = snippets_for(self.doc.page_text(self.page), self.needle, len(rects))
                for r, s in zip(rects, snips):
                    found.append(Hit(self.page, r, s))
                    self.count += 1
                    if self.count >= MAX_HITS:
                        capped = True
                        break
            self.page += 1
            if capped:
                break
        if found:
            self.hits_found.emit(found)
        self.progress.emit(min(self.page, n), n, self.count)
        if capped or self.page >= n:
            self.running = False
            self.finished.emit(self.count, capped)
        else:
            self._timer.start()
