"""The timeline: a range bar with in/out handles and a playhead (timeline v0).

It reads the range from the Session and the playhead from the Player, and writes back
only through them, so it can never disagree with the time fields. Phase 3 adds zoom,
keyframe ticks, the effective-start marker and thumbnails.
"""

from __future__ import annotations

from enum import Enum

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QMouseEvent, QPainter, QPainterPath, QPaintEvent, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from clipper.core.session import Session
from clipper.player.base import Player
from clipper.ui.theme import timeline_colors

MARGIN = 8  # px between the widget edge and t=0 / t=duration
GRAB = 7  # px either side of a handle that still grabs it
DEFAULT_FPS = 25.0


class _Drag(Enum):
    NONE = 0
    START = 1
    END = 2
    PLAYHEAD = 3


class TimelineWidget(QWidget):
    def __init__(self, session: Session, player: Player, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("timeline")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._session = session
        self._player = player
        self._playhead = 0.0
        self._drag = _Drag.NONE
        session.subscribe(self.update)
        player.position_changed.connect(self._on_position)

    def sizeHint(self) -> QSize:
        return QSize(600, 56)

    def minimumSizeHint(self) -> QSize:
        return QSize(200, 56)

    # ------------------------------------------------------------------ queries
    def range(self) -> tuple[float, float]:
        return (self._session.start, self._session.end)

    def playhead(self) -> float:
        return self._playhead

    def x_for_time(self, seconds: float) -> float:
        duration = self._session.duration
        if duration <= 0:
            return float(MARGIN)
        return MARGIN + seconds / duration * self._usable_width()

    def time_for_x(self, x: float) -> float:
        duration = self._session.duration
        seconds = (x - MARGIN) / self._usable_width() * duration
        return min(max(seconds, 0.0), duration)

    def _usable_width(self) -> float:
        return max(1.0, self.width() - 2 * MARGIN)

    def _min_gap(self) -> float:
        """Handles stay at least one frame apart."""
        media = self._session.media
        fps = media.video.fps if media and media.video and media.video.fps else DEFAULT_FPS
        return 1.0 / fps

    # ------------------------------------------------------------------ mouse
    def _handle_at(self, x: float) -> _Drag:
        distances = {
            _Drag.START: abs(x - self.x_for_time(self._session.start)),
            _Drag.END: abs(x - self.x_for_time(self._session.end)),
        }
        nearest = min(distances, key=lambda handle: distances[handle])
        return nearest if distances[nearest] <= GRAB else _Drag.NONE

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._session.source is None or event.button() != Qt.MouseButton.LeftButton:
            return
        x = event.position().x()
        self._drag = self._handle_at(x)
        if self._drag is _Drag.NONE:
            self._drag = _Drag.PLAYHEAD
            self._player.seek(self.time_for_x(x))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        x = event.position().x()
        if self._drag is _Drag.NONE:
            over_handle = self._session.source is not None and self._handle_at(x) is not _Drag.NONE
            self.setCursor(
                Qt.CursorShape.SizeHorCursor if over_handle else Qt.CursorShape.PointingHandCursor
            )
            return
        seconds = self.time_for_x(x)
        if self._drag is _Drag.START:
            self._session.set_start(min(seconds, self._session.end - self._min_gap()))
        elif self._drag is _Drag.END:
            self._session.set_end(max(seconds, self._session.start + self._min_gap()))
        else:
            self._player.seek(seconds)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag is not _Drag.NONE:
            self.mouseMoveEvent(event)
        self._drag = _Drag.NONE

    def _on_position(self, seconds: float) -> None:
        self._playhead = seconds
        self.update()

    # ------------------------------------------------------------------ paint
    def paintEvent(self, event: QPaintEvent) -> None:
        colors = timeline_colors(self.palette())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        height = self.height()
        track = QRectF(MARGIN, 10, self._usable_width(), height - 20)

        path = QPainterPath()
        path.addRoundedRect(track, 4, 4)
        painter.fillPath(path, colors["track"])
        if self._session.duration <= 0:
            painter.end()
            return

        x0 = self.x_for_time(self._session.start)
        x1 = self.x_for_time(self._session.end)
        if x1 > x0:
            painter.fillRect(QRectF(x0, track.top(), x1 - x0, track.height()), colors["selection"])

        for x in (x0, x1):
            grip = QRectF(x - 3, 4, 6, height - 8)
            handle = QPainterPath()
            handle.addRoundedRect(grip, 3, 3)
            painter.fillPath(handle, colors["handle"])

        xp = self.x_for_time(self._playhead)
        painter.setPen(QPen(colors["playhead"], 2))
        painter.drawLine(QPointF(xp, 2), QPointF(xp, height - 2))
        painter.setBrush(colors["playhead"])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon(QPolygonF([QPointF(xp - 5, 0), QPointF(xp + 5, 0), QPointF(xp, 6)]))
        painter.end()
