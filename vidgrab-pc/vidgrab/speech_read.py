"""Read aloud: speaks a book sentence by sentence with the voices installed on this computer (Windows speech),
highlights the sentence being read and turns the pages. Nothing is sent over the internet."""
import re

from PySide6.QtCore import QLocale, QObject, QTimer, Signal

from .docmodel import ETHIOPIC
from . import reader_notes as rn

END = re.compile(r"[.?!…።፧፨]+[\"'”’)\]]*$")
ABBREV = {"mr.", "mrs.", "ms.", "dr.", "prof.", "st.", "vs.", "etc.", "e.g.", "i.e.", "no.", "fig.", "jr.", "sr.", "cf.", "vol.", "p.", "pp."}
MAX_WORDS = 40

# Silence (milliseconds, at "Normal") the way a narrator breathes: little at a comma, more at a full stop, more still between
# paragraphs, and the most around a title.
PAUSE_MS = {"comma": 150, "clause": 240, "sentence": 340, "paragraph": 800, "before_title": 900, "after_title": 1100}
PAUSE_LEVELS = (0.5, 1.0, 1.8)             # Short, Normal, Long
LABEL_LEVELS = ("Short", "Normal", "Long")
CLAUSE = re.compile(r"(?<=[,;:፣፤،])\s+")


def sentences(words, max_words=MAX_WORDS):
    """[(first word index, last word index, text)] for a page's words (see BookDoc.page_words)."""
    out, start = [], 0
    n = len(words)
    left = min((w[0] for w in words), default=0)
    for k, w in enumerate(words):
        t = w[4]
        last = k == n - 1
        end = False
        if not last and len(w) > 5 and len(words[k + 1]) > 5 and w[5][0] != words[k + 1][5][0] and k - start + 1 <= 14:
            nx = words[k + 1]
            h = max(1.0, nx[3] - nx[1])
            if (nx[1] - w[3] > 0.3 * h or nx[0] - left > 0.8 * h) and not END.search(t) and t[-1:] not in ",;:":
                end = True                       # a title or list line with no full stop ends where its block ends
        if end:
            pass
        elif END.search(t) and t.lower() not in ABBREV:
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


def phrases(text, min_words=3):
    """[(phrase, pause after it in ms at Normal)]: the sentence cut at commas, semicolons and colons so the voice can
    breathe there. Tiny pieces ("Yes,") stay with their neighbour, and "1,000" is not cut."""
    parts = CLAUSE.split(text.strip())
    out = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if out and (len(part.split()) < min_words or len(out[-1][0].split()) < min_words):
            prev, gap = out.pop()
            part = prev + " " + part
        out.append((part, 0))
    res = []
    for k, (t, _) in enumerate(out):
        last = k == len(out) - 1
        end = t[-1:]
        res.append((t, 0 if last else PAUSE_MS["clause"] if end in ";:፤" else PAUSE_MS["comma"]))
    return res


def paragraph_marks(words, sents):
    """For each sentence: (starts a new paragraph, is a title on its own). Looks at the text blocks, the vertical gap,
    the indent and whether the line before ended short."""
    if not words:
        return [(False, False)] * len(sents)
    left = min(w[0] for w in words)
    right = max(w[2] for w in words)
    starts = []
    for k, (a, b, text) in enumerate(sents):
        if k == 0:
            starts.append(True)
            continue
        w, pw = words[a], words[sents[k - 1][1]]
        h = max(1.0, w[3] - w[1])
        if w[5][0] == pw[5][0]:
            starts.append(False)
        else:
            gap = w[1] - pw[3]
            starts.append(gap > 0.3 * h or (w[0] - left) > 0.8 * h or pw[2] < left + 0.8 * (right - left))
    out = []
    for k, (a, b, text) in enumerate(sents):
        alone = starts[k] and (k == len(sents) - 1 or starts[k + 1])
        head = (alone and len(text.split()) <= 14 and not END.search(text) and text[-1:] not in ",;:"
                and any(c.isalnum() for c in text))
        out.append((starts[k], head))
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
        self.pause_factor = 1.0       # 1 = normal narrator pauses, 0 = none
        self._gen = 0                 # bumped whenever a waiting pause must be dropped
        self._phr = []                # phrases of the current sentence still to say
        self._gap = 0                 # pause after the phrase just said
        self._marks_cache = {}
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

    def set_pause_level(self, i):
        self.pause_factor = PAUSE_LEVELS[max(0, min(len(PAUSE_LEVELS) - 1, int(i)))]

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
        self._marks_cache = {}

    def _marks(self, page):
        if page not in self._marks_cache:
            self._marks_cache[page] = paragraph_marks(self.view.doc.page_words(page), self._sents(page))
        return self._marks_cache[page]

    def _boundary(self, prev, new):
        """Pause (ms at Normal) between sentence `prev` and `new`, each (page, index)."""
        pm, nm = self._marks(prev[0])[prev[1]], self._marks(new[0])[new[1]]
        if pm[1]:
            return PAUSE_MS["after_title"]
        if nm[1]:
            return PAUSE_MS["before_title"]
        if nm[0] or prev[0] != new[0]:
            return PAUSE_MS["paragraph"]
        return PAUSE_MS["sentence"]

    def _later(self, ms, fn):
        ms = int(ms * self.pause_factor)
        if ms <= 0:
            fn()
            return
        gen = self._gen

        def go():
            if self._gen == gen and self.state == "speaking":
                fn()
        QTimer.singleShot(ms, go)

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
        self._gen += 1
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
            self._gen += 1
            self._set_state("paused")
            was_talking, self._said = self._said, False
            if was_talking:                              # in a silence there is nothing to pause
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
        self._gen += 1
        self._said = False
        if self.available and self.state != "stopped":
            self.tts.stop()
        self._set_state("stopped")
        self.view.set_speaking(None, [])

    def skip(self, d):
        """d = +1 next sentence, -1 previous."""
        if self.state == "stopped":
            return
        self._gen += 1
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
        self._phr = phrases(text)
        self._say_phrase()

    def _say_phrase(self):
        text, self._gap = self._phr.pop(0)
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
        if self._phr:                                   # a comma or colon inside the sentence: a breath, then on
            self._later(self._gap, self._say_phrase)
            return
        prev = (self.page, self.idx)
        if self._move(1):
            self._later(self._boundary(prev, (self.page, self.idx)), self._speak_current)
        else:
            self.stop()
            self.message.emit("Finished reading.")
