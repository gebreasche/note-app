import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).parent))

import pymupdf
import pytest
from PySide6.QtCore import QLocale, QObject, Signal
from PySide6.QtWidgets import QApplication

from test_reader import make_pdf
from vidgrab import speech_read as sr


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def spin(app, ms=100):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.005)


def W(*texts):
    return [(i * 10, 0, i * 10 + 8, 10, t, (0, 0)) for i, t in enumerate(texts)]


def test_sentence_splitting():
    ws = W("Hello", "world.", "Dr.", "Smith", "came", "here!", "approx.", "five", "ሰላም።", "እሺ")
    got = [t for _, _, t in sr.sentences(ws)]
    assert got == ["Hello world.", "Dr. Smith came here!", "approx. five ሰላም።", "እሺ"]
    long = W(*["w"] * 100)
    assert [b - a + 1 for a, b, _ in sr.sentences(long, 40)] == [40, 40, 20]
    assert sr.sentences([]) == []


def test_language_and_speakable():
    assert sr.is_ethiopic("ሰላም ዓለም") and not sr.is_ethiopic("Hello ሰላም world again")
    assert not sr.speakable("— 12 —".replace("12", "")) and sr.speakable("Page 3")


class FakeVoice:
    def __init__(self, name, lang):
        self._n, self._l = name, lang

    def name(self):
        return self._n

    def locale(self):
        return QLocale(self._l)


class State:
    def __init__(self, name):
        self.name = name


class FakeTTS(QObject):
    stateChanged = Signal(object)

    def __init__(self, voices=None):
        super().__init__()
        self.said, self._st, self.rate = [], "Ready", 0
        self._voices = voices if voices is not None else [FakeVoice("Anna", QLocale.English)]
        self.voice = None

    def availableVoices(self):
        return self._voices

    def setVoice(self, v):
        self.voice = v

    def setRate(self, r):
        self.rate = r

    def setVolume(self, v):
        pass

    def state(self):
        return State(self._st)

    def _set(self, s):
        self._st = s
        self.stateChanged.emit(State(s))

    def say(self, t):
        self.said.append(t)
        self._set("Speaking")

    def stop(self):
        self._set("Ready")

    def pause(self):
        self._set("Paused")

    def resume(self):
        self._set("Speaking")

    def finish(self):
        self._set("Ready")


def _quick(ra):
    ra.pause_factor = 0              # no waiting: the tests step the voice by hand
    return ra


def view_for(tmp_path, pages=2, text=("One sentence here. Second sentence follows.", "Next page text.")):
    from vidgrab.reader_doc import BookDoc
    from vidgrab.reader_view import PageView
    d = pymupdf.open()
    for i in range(pages):
        pg = d.new_page()
        pg.insert_text((72, 100), text[i % len(text)], fontsize=14)
    p = tmp_path / "t.pdf"
    d.save(str(p))
    d.close()
    v = PageView()
    v.resize(600, 700)
    v.set_doc(BookDoc(str(p)))
    return v


def test_reads_through_pages_and_stops(app, tmp_path):
    v = view_for(tmp_path)
    t = FakeTTS()
    ra = _quick(sr.ReadAloud(v, tts=t))
    msgs = []
    ra.message.connect(msgs.append)
    assert ra.start()
    assert t.said == ["One sentence here."] and ra.state == "speaking" and v.speaking and v.speaking[0] == 0
    t.finish()
    assert t.said[-1] == "Second sentence follows."
    t.finish()
    assert t.said[-1] == "Next page text." and v.speaking[0] == 1
    ra.skip(-1)
    assert t.said[-1] == "Second sentence follows." and v.speaking[0] == 0
    ra.pause()
    assert ra.state == "paused"
    ra.resume()
    assert ra.state == "speaking"
    ra.skip(+1)                             # the last sentence
    assert t.said[-1] == "Next page text."
    t.finish()                              # last sentence done
    assert ra.state == "stopped" and v.speaking is None and "Finished" in " ".join(msgs)


def test_rate_and_stop(app, tmp_path):
    v = view_for(tmp_path)
    t = FakeTTS()
    ra = _quick(sr.ReadAloud(v, tts=t))
    ra.set_rate(5)
    assert ra.rate == 1.0
    ra.start()
    assert t.rate == 1.0
    ra.stop()
    assert ra.state == "stopped"
    t.finish()                              # a late "ready" after stopping must not start anything
    assert len(t.said) == 1


def test_start_from_a_word_and_skip_empty_pages(app, tmp_path):
    v = view_for(tmp_path, pages=3, text=("First one. Second one.", "", "Third page."))
    t = FakeTTS()
    ra = _quick(sr.ReadAloud(v, tts=t))
    ra.start(0, 3)                          # word index 3 is "one." of the second sentence
    assert t.said == ["Second one."]
    t.finish()
    assert t.said[-1] == "Third page." and v.speaking[0] == 2


def test_amharic_without_a_voice_is_skipped(app, tmp_path):
    v = view_for(tmp_path, pages=1)
    v.doc.page_words = lambda i: W("ሰላም", "ነው።")      # the test PDF font has no Ethiopic letters
    ra = sr.ReadAloud(v, tts=FakeTTS())
    msgs = []
    ra.message.connect(msgs.append)
    assert not ra.start() or ra.state == "stopped"
    assert any("Amharic" in m for m in msgs)


def test_no_voice_engine(app, tmp_path):
    v = view_for(tmp_path)
    ra = sr.ReadAloud(v)
    ra.available = False
    msgs = []
    ra.message.connect(msgs.append)
    assert ra.start() is False and msgs


def test_real_engine_smoke(app, tmp_path):
    v = view_for(tmp_path)
    ra = sr.ReadAloud(v)                    # whatever engine exists here; may be none
    if ra.available:
        ra.set_rate(0.2)
        ra.voice_labels()
        ra.stop()


def test_reader_button_and_bar(app, tmp_path):
    from vidgrab.reader_gui import ReaderPage
    pdf = make_pdf(tmp_path / "a.pdf", 3)
    rp = ReaderPage(SimpleNamespace(settings=SimpleNamespace(incognito=False)))
    rp.resize(1200, 800)
    rp.show()
    spin(app, 50)
    assert rp.open_path(str(pdf))
    spin(app, 150)
    t = rp.current()
    assert t.speak_bar is None and t.speak_btn.isEnabled()
    t.speak_bar = None
    from vidgrab.speech_read_gui import SpeakBar
    t.speak_bar = SpeakBar(t)
    t.layout().insertWidget(2, t.speak_bar)
    fake = FakeTTS()
    t.speak_bar.reader.tts, t.speak_bar.reader.available = fake, True
    t.speak_bar.reader.tts.stateChanged.connect(t.speak_bar.reader._tts_state)
    t.toggle_speak()
    assert t.speak_bar.reader.state == "speaking" and fake.said
    t.speak_bar.speed.setValue(4)
    assert rp.state.prefs["speech"]["speed"] == 4
    t.toggle_speak()
    assert t.speak_bar.reader.state == "stopped" and not t.speak_bar.isVisible()
    t.toggle_speak()
    rp.close_tab(0)                          # closing the book stops the voice
    assert fake._st == "Ready"


def test_phrases_breathe_at_commas_but_not_in_numbers():
    ph = sr.phrases("When the rain stopped, we walked home; it was late: nobody said a word.")
    assert [t for t, _ in ph] == ["When the rain stopped,", "we walked home;", "it was late:", "nobody said a word."]
    assert [g for _, g in ph] == [sr.PAUSE_MS["comma"], sr.PAUSE_MS["clause"], sr.PAUSE_MS["clause"], 0]
    assert len(sr.phrases("It cost 1,000 birr in total.")) == 1          # a number is not cut
    assert [t for t, _ in sr.phrases("Yes, that is what we need to do today.")] == ["Yes, that is what we need to do today."]


def _words(lines):
    """lines: [(block, y, x0, text)] -> word tuples with a line id."""
    out = []
    for blk, y, x0, text in lines:
        x = x0
        for w in text.split():
            out.append((x, y, x + 40, y + 10, w, (blk, int(y))))
            x += 45
    return out


def test_titles_and_paragraphs_are_found():
    words = _words([(0, 50, 72, "Chapter One"),
                    (1, 90, 72, "It was a long day. The sun was high and the road was dry."),
                    (1, 102, 72, "Nobody came."),
                    (2, 130, 72, "A new paragraph begins here.")])
    sents = sr.sentences(words)
    marks = sr.paragraph_marks(words, sents)
    texts = [s[2] for s in sents]
    assert texts[0] == "Chapter One" and marks[0] == (True, True)            # a title on its own
    assert marks[1] == (True, False)                                          # first sentence of a paragraph
    assert marks[2] == (False, False)                                         # same paragraph
    assert marks[-1][0] is True and marks[-1][1] is False                     # a new paragraph, not a title


def test_pauses_get_longer_at_paragraphs_and_titles(app, tmp_path):
    v = view_for(tmp_path, pages=1, text=("Title Words\nbody", ))
    ra = sr.ReadAloud(v, tts=FakeTTS())
    ra._marks_cache[0] = [(True, True), (True, False), (False, False), (True, False)]
    ra._sent_cache[0] = [(0, 1, "a"), (2, 3, "b"), (4, 5, "c"), (6, 7, "d")]
    g = lambda a, b: ra._boundary((0, a), (0, b))                             # noqa: E731
    assert g(0, 1) == sr.PAUSE_MS["after_title"]                               # after a title
    assert g(1, 2) == sr.PAUSE_MS["sentence"]                                  # inside a paragraph
    assert g(2, 3) == sr.PAUSE_MS["paragraph"]
    ra._marks_cache[0][3] = (True, True)
    assert g(2, 3) == sr.PAUSE_MS["before_title"]
    assert sr.PAUSE_MS["comma"] < sr.PAUSE_MS["sentence"] < sr.PAUSE_MS["paragraph"] < sr.PAUSE_MS["after_title"]


def test_the_voice_really_waits_between_sentences_and_a_pause_cancels_it(app, tmp_path):
    v = view_for(tmp_path)
    t = FakeTTS()
    ra = sr.ReadAloud(v, tts=t)
    ra.pause_factor = 0.4
    ra.start()
    assert t.said == ["One sentence here."]
    t.finish()
    assert len(t.said) == 1                                    # waiting, not talking yet
    spin(app, 60)
    assert len(t.said) == 1                                    # (0.4 x 340 ms = 136 ms)
    spin(app, 200)
    assert t.said[-1] == "Second sentence follows."
    t.finish()
    ra.pause()                                                 # paused in the silence
    spin(app, 700)
    assert len(t.said) == 2                                    # nothing was spoken meanwhile
    ra.resume()
    assert t.said[-1] == "Next page text."
    ra.stop()
    t.finish()
    spin(app, 50)
    assert len(t.said) == 3


def test_commas_inside_a_sentence_are_said_as_phrases(app, tmp_path):
    v = view_for(tmp_path, pages=1, text=("When the rain stopped, we all walked home.",))
    t = FakeTTS()
    ra = sr.ReadAloud(v, tts=t)
    ra.pause_factor = 0.2
    ra.start()
    assert t.said == ["When the rain stopped,"]
    t.finish()
    spin(app, 120)
    assert t.said == ["When the rain stopped,", "we all walked home."]
    assert v.speaking and v.speaking[0] == 0                   # the whole sentence stays highlighted


def test_pause_setting_is_remembered(app, tmp_path):
    ra = sr.ReadAloud(view_for(tmp_path), tts=FakeTTS())
    ra.set_pause_level(2)
    assert ra.pause_factor > 1.0
    ra.set_pause_level(0)
    assert ra.pause_factor < 1.0
