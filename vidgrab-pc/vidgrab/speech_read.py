"""Read aloud: speaks a book sentence by sentence with the voices installed on this computer (Windows speech),
highlights the sentence being read and turns the pages. Nothing is sent over the internet."""
import re

from PySide6.QtCore import QLocale, QObject, Signal

from .docmodel import ETHIOPIC
from . import reader_notes as rn

END = re.compile(r"[.?!…።፧፨]+[\"'”’)\]]*$")
ABBREV = {"mr.", "mrs.", "ms.", "dr.", "prof.", "st.", "vs.", "etc.", "e.g.", "i.e.", "no.", "fig.", "jr.", "sr.", "cf.", "vol.", "p.", "pp."}
MAX_WORDS = 40


def sentences(words, max_words=MAX_WORDS):
    """[(first word index, last word index, text)] for a page's words (see BookDoc.page_words)."""
    out, start = [], 0
    n = len(words)
    for k, w in enumerate(words):
        t = w[4]
        last = k == n - 1
        end = False
        if END.search(t) and t.lower() not in ABBREV:
            nxt = words[k + 1][4] if not last else ""
            if t.endswith(".") and nxt and nxt[:1].islower():
                end = False                      # "approx. five" is not a sentence end
            else:
                end = True
        if end or last or k - start + 1 >= max_words:
            text = " ".join(x[4] for x in words[start:k + 1]).strip()
            if text:
                out.append((start, k, text))
            start = k + 1
    return out


def is_ethiopic(text):
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(1 for c in letters if ETHIOPIC.match(c)) * 2 > len(letters)


def speakable(text):
    """Sentences with no letters or digits at all (page numbers, rules, ornaments) are not worth speaking."""
    return any(c.isalnum() for c in text)


class ReadAloud(QObject):
    state_changed = Signal(str)       # "speaking" | "paused" | "stopped"
    message = Signal(str)

    def __init__(self, view, tts=None, parent=None):
        super().__init__(parent)
        self.view = view
        self.tts = tts
        if tts is None:
            try:
                from PySide6.QtTextToSpeech import QTextToSpeech
                engines = QTextToSpeech.availableEngines()
                self.tts = QTextToSpeech() if engines else None
            except Exception:  # noqa: BLE001
                self.tts = None
        self.available = self.tts is not None
        self.page, self.idx = 0, 0
        self.state = "stopped"
        self._sent_cache = {}
        self._said = False            # a sentence of ours is being spoken
        self._warned_am = False
        self._warned_old = False
        self._voice_for = None
        self.rate = 0.0
        self.voice_name = ""
        if self.available:
            self.tts.stateChanged.connect(self._tts_state)

    # ------------------------------------------------------------ voices and speed
    def voices(self):
        if not self.available:
            return []
        try:
            return list(self.tts.availableVoices())
        except Exception:  # noqa: BLE001
            return []

    def voice_labels(self):
        return [f"{v.name()} ({QLocale.languageToString(v.locale().language())})" for v in self.voices()]

    def set_voice_index(self, i):
        vs = self.voices()
        if 0 <= i < len(vs) and self.available:
            self.voice_name = vs[i].name()
            self._voice_for = None

    def amharic_voice(self):
        for v in self.voices():
            if v.locale().language() == QLocale.Amharic:
                return v
        return None

    def set_rate(self, r):
        self.rate = max(-1.0, min(1.0, float(r)))
        if self.available:
            self.tts.setRate(self.rate)

    def set_volume(self, v):
        if self.available:
            self.tts.setVolume(max(0.0, min(1.0, float(v))))

    # ------------------------------------------------------------ text
    def _sents(self, page):
        if page not in self._sent_cache:
            self._sent_cache[page] = sentences(self.view.doc.page_words(page))
        return self._sent_cache[page]

    def reset(self):
        self._sent_cache = {}

    # ------------------------------------------------------------ control
    def start(self, page=None, word=0):
        if not self.available:
            self.message.emit("No speech voice was found on this computer. On Windows, voices are in Settings → Time & language → Speech.")
            return False
        if not self.view.doc:
            return False
        if page is None:
            page = self.view.current_page()
        self.stop(quiet=True)
        self._warned_am = False
        self._warned_old = False
        n = self.view.doc.page_count
        while page < n:
            sents = self._sents(page)
            idx = next((k for k, s in enumerate(sents) if s[1] >= word), None) if sents else None
            if idx is not None:
                self.page, self.idx = page, idx
                break
            page, word = page + 1, 0
        else:
            self.message.emit("Nothing to read from here: no text found. If this is a scanned book, recognise its text first.")
            return False
        self._set_state("speaking")
        self._speak_current()
        return True

    def pause(self):
        if self.state == "speaking":
            self._set_state("paused")
            self._said = False
            try:
                self.tts.pause()
            except Exception:  # noqa: BLE001
                self.tts.stop()

    def resume(self):
        if self.state == "paused":
            self._set_state("speaking")
            if self.tts.state().name == "Paused":
                self.tts.resume()
                self._said = True
            else:
                self._speak_current()

    def toggle(self):
        if self.state == "speaking":
            self.pause()
        elif self.state == "paused":
            self.resume()

    def stop(self, quiet=False):
        self._said = False
        if self.available and self.state != "stopped":
            self.tts.stop()
        self._set_state("stopped")
        self.view.set_speaking(None, [])

    def skip(self, d):
        """d = +1 next sentence, -1 previous."""
        if self.state == "stopped":
            return
        if not self._move(d):
            self.stop()
            return
        if self.state == "paused":
            self._set_state("speaking")
        self._speak_current()

    # ------------------------------------------------------------ internals
    def _set_state(self, s):
        if s != self.state:
            self.state = s
            self.state_changed.emit(s)

    def _move(self, d):
        n = self.view.doc.page_count
        page, idx = self.page, self.idx + d
        while True:
            sents = self._sents(page)
            if 0 <= idx < len(sents):
                self.page, self.idx = page, idx
                return True
            if d > 0:
                page += 1
                idx = 0
                if page >= n:
                    return False
            else:
                page -= 1
                if page < 0:
                    return False
                idx = len(self._sents(page)) - 1

    def _speak_current(self):
        while True:
            sents = self._sents(self.page)
            a, b, text = sents[self.idx]
            if not speakable(text):
                if not self._move(1):
                    self.stop()
                    return
                continue
            from .legacytext import sentence_garbled
            if sentence_garbled(text):
                if not self._warned_old:
                    self._warned_old = True
                    self.message.emit("Some text is in an old Amharic font and would be read as marks, so it is skipped. "
                                      "Use Recognise text to turn it into real Amharic first.")
                if not self._move(1):
                    self.stop()
                    return
                continue
            eth = is_ethiopic(text)
            if eth and self.amharic_voice() is None:
                if not self._warned_am:
                    self._warned_am = True
                    self.message.emit("This computer has no Amharic voice, so Amharic text is skipped. English and other installed languages are read.")
                if not self._move(1):
                    self.stop()
                    return
                continue
            break
        self._show(a, b)
        voice = self.amharic_voice() if eth else self._chosen_voice()
        if voice is not None and self._voice_for != voice.name():
            self.tts.setVoice(voice)
            self._voice_for = voice.name()
        self.tts.setRate(self.rate)
        self._said = True
        self.tts.say(text)

    def _chosen_voice(self):
        if not self.voice_name:
            return None
        for v in self.voices():
            if v.name() == self.voice_name:
                return v
        return None

    def _show(self, a, b):
        words = self.view.doc.page_words(self.page)
        rects = rn.line_rects(words, a, b)
        self.view.set_speaking(self.page, rects)
        if rects:
            self.view.goto_rect(self.page, rects[0])

    def _tts_state(self, st):
        if st.name != "Ready" or not self._said or self.state != "speaking":
            return
        if self.tts.state().name != "Ready":
            return                                  # a new sentence is already being spoken
        self._said = False
        if self._move(1):
            self._speak_current()
        else:
            self.stop()
            self.message.emit("Finished reading.")
