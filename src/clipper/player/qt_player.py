"""Player adapter on Qt Multimedia: QMediaPlayer + QVideoWidget + QAudioOutput."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaMetaData, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QWidget

DEFAULT_FPS = 25.0


class QtPlayer(QObject):
    position_changed = Signal(float)
    duration_changed = Signal(float)
    playing_changed = Signal(bool)
    error = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._video = QVideoWidget()
        self._video.setMinimumSize(320, 180)
        self._audio = QAudioOutput(self)
        self._player = QMediaPlayer(self)
        self._player.setAudioOutput(self._audio)
        self._player.setVideoOutput(self._video)
        self._position = 0.0
        self._fps = DEFAULT_FPS

        self._player.positionChanged.connect(self._on_position)
        self._player.durationChanged.connect(lambda ms: self.duration_changed.emit(ms / 1000))
        self._player.playbackStateChanged.connect(self._on_state)
        self._player.mediaStatusChanged.connect(self._on_media_status)
        self._player.errorOccurred.connect(lambda _error, text: self.error.emit(text))

    # ------------------------------------------------------------------ Player
    @property
    def position(self) -> float:
        return self._position

    @property
    def playing(self) -> bool:
        return self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    @property
    def fps(self) -> float:
        return self._fps

    def widget(self) -> QWidget:
        return self._video

    def unload(self) -> None:
        self._player.stop()
        self._player.setSource(QUrl())
        self._fps = DEFAULT_FPS
        self._position = 0.0
        self.position_changed.emit(0.0)

    def load(self, path: Path) -> None:
        self._fps = DEFAULT_FPS
        self._position = 0.0
        self._player.setSource(QUrl.fromLocalFile(str(path)))
        self.position_changed.emit(0.0)

    def play(self) -> None:
        if self._player.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia:
            self._player.setPosition(0)
        self._player.play()

    def pause(self) -> None:
        self._player.pause()

    def seek(self, seconds: float) -> None:
        self._position = max(0.0, seconds)
        self._player.setPosition(round(self._position * 1000))
        self.position_changed.emit(self._position)

    def step_frame(self, frames: int) -> None:
        self.pause()
        self.seek(self._position + frames / self._fps)

    # ------------------------------------------------------------------ Qt
    def _on_position(self, ms: int) -> None:
        self._position = ms / 1000
        self.position_changed.emit(self._position)

    def _on_state(self, state: QMediaPlayer.PlaybackState) -> None:
        self.playing_changed.emit(state == QMediaPlayer.PlaybackState.PlayingState)

    def _on_media_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.LoadedMedia:
            rate = self._player.metaData().value(QMediaMetaData.Key.VideoFrameRate)
            if isinstance(rate, (int, float)) and rate > 0:
                self._fps = float(rate)
            # Pausing a freshly loaded file renders its first frame instead of black.
            self._player.pause()
