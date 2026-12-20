"""The Read aloud control strip of a book tab."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QSlider

from .speech_read import LABEL_LEVELS, ReadAloud


class SpeakBar(QFrame):
    def __init__(self, tab):
        super().__init__()
        self.tab = tab
        self.setObjectName("card")
        self.reader = ReadAloud(tab.view)
        self.reader.state_changed.connect(self._state)
        self.reader.message.connect(tab.message.emit)
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 8, 12, 8)
        self.prev = QPushButton("⏮")
        self.play = QPushButton("⏸ Pause")
        self.next = QPushButton("⏭")
        self.stopb = QPushButton("⏹ Stop")
        self.prev.setToolTip("Previous sentence")
        self.next.setToolTip("Next sentence")
        self.prev.clicked.connect(lambda: self.reader.skip(-1))
        self.next.clicked.connect(lambda: self.reader.skip(+1))
        self.play.clicked.connect(self._play)
        self.stopb.clicked.connect(self.reader.stop)
        for b in (self.prev, self.play, self.next, self.stopb):
            h.addWidget(b)
        h.addSpacing(12)
        h.addWidget(QLabel("Speed"))
        self.speed = QSlider(Qt.Horizontal)
        self.speed.setRange(-10, 10)
        self.speed.setFixedWidth(120)
        self.speed.valueChanged.connect(self._speed)
        h.addWidget(self.speed)
        h.addWidget(QLabel("Pauses"))
        self.pauses = QComboBox()
        self.pauses.addItems(list(LABEL_LEVELS))
        self.pauses.setToolTip("How long the voice rests at commas, full stops, paragraphs and titles")
        self.pauses.activated.connect(self._pauses)
        h.addWidget(self.pauses)
        h.addWidget(QLabel("Voice"))
        self.voice = QComboBox()
        self.voice.setMinimumWidth(170)
        self.voice.addItems(self.reader.voice_labels())
        self.voice.activated.connect(self._voice)
        h.addWidget(self.voice, 1)
        close = QPushButton("✕")
        close.setFixedWidth(34)
        close.clicked.connect(self.close_bar)
        h.addWidget(close)
        self._load_prefs()
        self.hide()

    # --- preferences (look/voice only: not reading history, so kept in Incognito too)
    def _load_prefs(self):
        pr = (self.tab.host.state.prefs.get("speech") or {})
        self.speed.blockSignals(True)
        self.speed.setValue(int(pr.get("speed", 0)))
        self.speed.blockSignals(False)
        self.reader.set_rate(self.speed.value() / 10)
        lv = max(0, min(len(LABEL_LEVELS) - 1, int(pr.get("pauses", 1))))
        self.pauses.setCurrentIndex(lv)
        self.reader.set_pause_level(lv)
        name = pr.get("voice", "")
        for i, v in enumerate(self.reader.voices()):
            if v.name() == name:
                self.voice.setCurrentIndex(i)
                self.reader.set_voice_index(i)

    def _save_prefs(self):
        self.tab.host.state.set_pref("speech", {"speed": self.speed.value(), "voice": self.reader.voice_name,
                                           "pauses": self.pauses.currentIndex()})

    def _speed(self, v):
        self.reader.set_rate(v / 10)
        self._save_prefs()

    def _pauses(self, i):
        self.reader.set_pause_level(i)
        self._save_prefs()

    def _voice(self, i):
        self.reader.set_voice_index(i)
        self._save_prefs()
        if self.reader.state == "speaking":
            self.reader.skip(0)                    # say the current sentence again in the new voice

    def _play(self):
        self.reader.toggle()

    def _state(self, s):
        self.play.setText("▶ Resume" if s == "paused" else "⏸ Pause")
        if s == "stopped":
            self.hide()

    # --- public
    def begin(self):
        """Start from the selected text, or the top of the page in view."""
        view = self.tab.view
        page, word = None, 0
        sp = view.spans()
        if sp:
            page, word = sp[0][0], sp[0][1]
        self.show()
        if not self.reader.start(page, word):
            self.hide()

    def close_bar(self):
        self.reader.stop()
        self.hide()
