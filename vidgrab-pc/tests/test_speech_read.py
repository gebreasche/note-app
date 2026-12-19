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
    ra = sr.ReadAloud(v, tts=t)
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
    ra = sr.ReadAloud(v, tts=t)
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
    ra = sr.ReadAloud(v, tts=t)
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
