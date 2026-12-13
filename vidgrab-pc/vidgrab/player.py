"""Built-in media player (video and audio)."""
import os

from PySide6.QtCore import Qt, QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout)



def fmt_time(sec):
    sec = int(sec or 0)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


class PlayerDialog(QDialog):
    def __init__(self, path, parent=None, start_ms=0):
        super().__init__(parent)
        self._start_ms = start_ms
        self.setWindowTitle(os.path.basename(path))
        self.resize(900, 560)
        self.setAttribute(Qt.WA_DeleteOnClose)

        self.video = QVideoWidget()
        self.video.setMinimumHeight(300)
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.audio.setVolume(0.8)

        self.play_btn = QPushButton("Pause")
        self.play_btn.setFixedWidth(80)
        self.seek = QSlider(Qt.Horizontal)
        self.time = QLabel("0:00 / 0:00")
        self.vol = QSlider(Qt.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(80)
        self.vol.setFixedWidth(100)
        self.speed = QComboBox()
        for s in ("0.5x", "1x", "1.25x", "1.5x", "2x"):
            self.speed.addItem(s)
        self.speed.setCurrentText("1x")
        fs = QPushButton("Fullscreen")

        bar = QHBoxLayout()
        for w in (self.play_btn, self.seek, self.time, QLabel("Vol"), self.vol, self.speed, fs):
            bar.addWidget(w)
        bar.setStretch(1, 1)
        lay = QVBoxLayout(self)
        lay.addWidget(self.video, 1)
        lay.addLayout(bar)

        self.play_btn.clicked.connect(self.toggle)
        self.seek.sliderMoved.connect(self.player.setPosition)
        self.vol.valueChanged.connect(lambda v: self.audio.setVolume(v / 100))
        self.speed.currentTextChanged.connect(lambda t: self.player.setPlaybackRate(float(t[:-1])))
        fs.clicked.connect(self.toggle_fullscreen)
        self.player.positionChanged.connect(self._pos)
        self.player.durationChanged.connect(lambda d: self.seek.setRange(0, d))
        self.player.playbackStateChanged.connect(
            lambda st: self.play_btn.setText("Pause" if st == QMediaPlayer.PlayingState else "Play"))

        if start_ms:
            self.player.mediaStatusChanged.connect(self._seek_once)
        self.player.setSource(QUrl.fromLocalFile(path))
        self.player.play()

    def _seek_once(self, status):
        if status in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia) and self._start_ms:
            ms, self._start_ms = self._start_ms, 0
            self.player.setPosition(ms)

    def toggle(self):
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def toggle_fullscreen(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def _pos(self, p):
        if not self.seek.isSliderDown():
            self.seek.setValue(p)
        self.time.setText(f"{fmt_time(p // 1000)} / {fmt_time(self.player.duration() // 1000)}")

    def keyPressEvent(self, e):  # noqa: N802
        if e.key() == Qt.Key_Space:
            self.toggle()
        elif e.key() == Qt.Key_Escape and self.isFullScreen():
            self.showNormal()
        else:
            super().keyPressEvent(e)

    def done(self, r):
        self.player.stop()
        super().done(r)
