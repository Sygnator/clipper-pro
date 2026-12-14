"""The timeline: a zoomable range bar with thumbnails, keyframe ticks, handles and a playhead.

It reads the range from the Session and the playhead from the Player, and writes back
only through them, so it can never disagree with the time fields. Thumbnails come from an
optional ThumbnailSource and are requested only for the part that is visible. An optional
WaveformSource adds an audio strip under them, requested once per file.
"""

from __future__ import annotations

import bisect
import math
from enum import Enum
from pathlib import Path
from typing import Protocol

from PySide6.QtCore import QLineF, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPolygonF,
    QWheelEvent,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from clipper.core.ffmpeg.waveform import PEAKS_PER_SECOND, Waveform
from clipper.core.session import Session
from clipper.player.base import Player, SignalAttr
from clipper.ui.theme import timeline_colors

MARGIN = 8  # px between the widget edge and the first/last visible time
GRAB = 7  # px either side of a handle that still grabs it
SNAP = 8  # px within which a dragged start handle jumps to a keyframe
DEFAULT_FPS = 25.0
DEFAULT_ASPECT = 16 / 9
TRACK_TOP = 10  # px above and below the track, where the handles stick out
ZOOM_STEP = 1.25  # per wheel notch
MIN_VISIBLE_SECONDS = 1.0  # the deepest zoom shows this much
SCROLL_STEP = 0.1  # of the visible span per wheel notch
MIN_TICK_GAP = 3  # px between drawn keyframe ticks; closer ones are skipped
MAX_TILES_KEPT = 600
BASE_HEIGHT = 76
WAVEFORM_HEIGHT = 28  # px, the audio strip under the thumbnails
MIN_LOUDEST = 32  # near-silent files stay flat instead of showing amplified noise


class ThumbnailSource(Protocol):
    """What the timeline needs from ``ThumbnailService``."""

    thumbnail_ready: SignalAttr  # (t: float, image: QImage)

    def request(self, source: Path, t: float, height: int) -> None: ...

    def cancel_pending(self) -> None: ...

    def cancel_all(self) -> None: ...


class WaveformSource(Protocol):
    """What the timeline needs from ``WaveformService``."""

    waveform_changed: SignalAttr  # (source: Path, waveform: Waveform)

    def request(self, source: Path) -> None: ...

    def cancel_all(self) -> None: ...


class _Drag(Enum):
    NONE = 0
    START = 1
    END = 2
    PLAYHEAD = 3


def _tile_key(seconds: float) -> int:
    return round(seconds * 1000)


class TimelineWidget(QWidget):
    def __init__(
        self,
        session: Session,
        player: Player,
        parent: QWidget | None = None,
        *,
        thumbnails: ThumbnailSource | None = None,
        waveform: WaveformSource | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("timeline")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._session = session
        self._player = player
        self._thumbnails = thumbnails
        self._waveform_source = waveform
        self._waveform: Waveform | None = None
        self._waveform_asked: Path | None = None
        self._source = session.source
        self._playhead = 0.0
        self._drag = _Drag.NONE
        self._zoom = 1.0
        self._view_start = 0.0
        self._snap = False
        self._tiles: dict[int, QImage] = {}
        self._wanted: tuple[int, ...] = ()
        session.subscribe(self._on_session_changed)
        player.position_changed.connect(self._on_position)
        if thumbnails is not None:
            thumbnails.thumbnail_ready.connect(self._on_thumbnail)
        if waveform is not None:
            waveform.waveform_changed.connect(self._on_waveform)
        self._request_waveform()

    def _base_height(self) -> int:
        return BASE_HEIGHT + (WAVEFORM_HEIGHT if self._waveform_source is not None else 0)

    def sizeHint(self) -> QSize:
        return QSize(600, self._base_height())

    def minimumSizeHint(self) -> QSize:
        return QSize(200, self._base_height())

    # ------------------------------------------------------------------ queries
    def range(self) -> tuple[float, float]:
        return (self._session.start, self._session.end)

    def playhead(self) -> float:
        return self._playhead

    def zoom(self) -> float:
        return self._zoom

    def visible_range(self) -> tuple[float, float]:
        return (self._view_start, self._view_start + self._span())

    def keyframes(self) -> tuple[float, ...]:
        media = self._session.media
        return (media.keyframes or ()) if media else ()

    def snap_to_keyframes(self) -> bool:
        return self._snap

    def x_for_time(self, seconds: float) -> float:
        span = self._span()
        if span <= 0:
            return float(MARGIN)
        return MARGIN + (seconds - self._view_start) / span * self._usable_width()

    def time_for_x(self, x: float) -> float:
        seconds = self._view_start + (x - MARGIN) / self._usable_width() * self._span()
        return min(max(seconds, 0.0), self._session.duration)

    def _span(self) -> float:
        return self._session.duration / self._zoom

    def _usable_width(self) -> float:
        return max(1.0, self.width() - 2 * MARGIN)

    def _fps(self) -> float:
        media = self._session.media
        return media.video.fps if media and media.video and media.video.fps else DEFAULT_FPS

    def _min_gap(self) -> float:
        """Handles stay at least one frame apart."""
        return 1.0 / self._fps()

    # ------------------------------------------------------------------ zoom and scroll
    def max_zoom(self) -> float:
        return max(1.0, self._session.duration / MIN_VISIBLE_SECONDS)

    def set_zoom(self, zoom: float, anchor: float | None = None) -> None:
        """Zoom so that ``anchor`` (default: the playhead) keeps its place on screen.

        If the anchor is off screen, the view is centred on it instead.
        """
        duration = self._session.duration
        zoom = min(max(zoom, 1.0), self.max_zoom())
        if duration <= 0:
            return
        anchor = self._playhead if anchor is None else anchor
        lo, hi = self.visible_range()
        fraction = (anchor - lo) / (hi - lo) if lo <= anchor <= hi else 0.5
        self._zoom = zoom
        self._scroll_to(anchor - fraction * self._span())

    def set_snap_to_keyframes(self, snap: bool) -> None:
        self._snap = snap

    def _scroll_to(self, view_start: float) -> None:
        self._view_start = min(max(view_start, 0.0), self._session.duration - self._span())
        self.update()

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self._session.source is None:
            event.ignore()
            return
        delta = event.angleDelta()
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.set_zoom(self._zoom * ZOOM_STEP ** (delta.y() / 120))
        elif self._zoom > 1.0:
            notches = (delta.x() or delta.y()) / 120
            self._scroll_to(self._view_start - notches * SCROLL_STEP * self._span())
        else:
            event.ignore()  # nothing to scroll; let the window have it
            return
        event.accept()

    def _keep_in_view(self, seconds: float) -> None:
        """Page the view when playback or a seek leaves it."""
        lo, hi = self.visible_range()
        if self._zoom > 1.0 and not lo <= seconds <= hi:
            self._scroll_to(seconds - SCROLL_STEP * self._span())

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
            seconds = self._snapped(seconds, x)
            self._session.set_start(min(seconds, self._session.end - self._min_gap()))
        elif self._drag is _Drag.END:
            self._session.set_end(max(seconds, self._session.start + self._min_gap()))
        else:
            self._player.seek(seconds)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag is not _Drag.NONE:
            self.mouseMoveEvent(event)
        self._drag = _Drag.NONE

    def _snapped(self, seconds: float, x: float) -> float:
        """The nearest keyframe if snapping is on and one is within SNAP px."""
        if not self._snap or self._session.effective_start is None:
            return seconds
        keyframes = self.keyframes()
        i = bisect.bisect_left(keyframes, seconds)
        nearby = keyframes[max(0, i - 1) : i + 1]
        best = min(nearby, key=lambda k: abs(k - seconds))
        return best if abs(self.x_for_time(best) - x) <= SNAP else seconds

    # ------------------------------------------------------------------ updates
    def _on_session_changed(self) -> None:
        if self._session.source != self._source:
            self._source = self._session.source
            self._zoom, self._view_start = 1.0, 0.0
            self._tiles.clear()
            self._wanted = ()
            if self._thumbnails is not None:
                self._thumbnails.cancel_all()
            self._waveform = None
            self._waveform_asked = None
            if self._waveform_source is not None:
                self._waveform_source.cancel_all()
        self._request_waveform()
        self.update()

    def _request_waveform(self) -> None:
        """Once per file with an audio stream; the later keyframe update must not ask again."""
        source, media = self._session.source, self._session.media
        if (
            self._waveform_source is not None
            and source is not None
            and media is not None
            and media.audio is not None
            and self._waveform_asked != source
        ):
            self._waveform_asked = source
            self._waveform_source.request(source)

    def _on_waveform(self, source: Path, waveform: Waveform) -> None:
        if source == self._session.source:
            self._waveform = waveform
            self.update()

    def _on_position(self, seconds: float) -> None:
        self._playhead = seconds
        if self._drag is _Drag.NONE:
            self._keep_in_view(seconds)
        self.update()

    def _on_thumbnail(self, seconds: float, image: QImage) -> None:
        if len(self._tiles) >= MAX_TILES_KEPT:
            self._tiles.clear()
        self._tiles[_tile_key(seconds)] = image
        self.update()

    # ------------------------------------------------------------------ thumbnails
    def _tile_layout(self, track: QRectF) -> tuple[float, list[float]]:
        """The tile step and the start times of the visible tiles.

        Steps are the duration halved k times, so tiles are shared between zoom levels
        and stay put while scrolling. Each tile is at most one frame-image wide.
        """
        media = self._session.media
        video = media.video if media else None
        aspect = (
            video.width / video.height if video and video.width and video.height else DEFAULT_ASPECT
        )
        tile_seconds = track.height() * aspect / self._usable_width() * self._span()
        duration = self._session.duration
        min_step = 1.0 / self._fps()
        k = max(0, math.ceil(math.log2(duration / max(tile_seconds, 1e-9))))
        step = duration / 2**k
        while step < min_step and k > 0:
            k -= 1
            step = duration / 2**k
        lo, hi = self.visible_range()
        first, last = math.floor(lo / step), min(math.ceil(hi / step), 2**k)
        return step, [i * step for i in range(first, last)]

    def _paint_thumbnails(self, painter: QPainter, track: QRectF) -> bool:
        """Draw the tiles that have arrived and ask for the rest. True if any was drawn."""
        source = self._session.source
        media = self._session.media
        if self._thumbnails is None or source is None or media is None or media.video is None:
            return False
        step, times = self._tile_layout(track)
        height = round(track.height() * self.devicePixelRatioF())
        wanted = tuple(_tile_key(t) for t in times)
        missing = [t for t in times if _tile_key(t) not in self._tiles]
        if wanted != self._wanted:
            self._wanted = wanted
            self._thumbnails.cancel_pending()  # the old view's tiles aren't needed first
            for t in missing:
                self._thumbnails.request(source, t, height)

        drawn = False
        painter.save()
        painter.setClipRect(track)
        for t in times:
            image = self._tiles.get(_tile_key(t))
            if image is None:
                continue
            x0, x1 = self.x_for_time(t), self.x_for_time(t + step)
            target = QRectF(x0, track.top(), x1 - x0, track.height())
            # Fit the height and crop the width from the centre.
            scale = image.height() / track.height()
            crop = min(image.width(), target.width() * scale)
            source_rect = QRectF((image.width() - crop) / 2, 0, crop, image.height())
            target.setWidth(crop / scale)
            painter.drawImage(target, image, source_rect)
            drawn = True
        painter.restore()
        return drawn

    # ------------------------------------------------------------------ paint
    def paintEvent(self, event: QPaintEvent) -> None:
        colors = timeline_colors(self.palette())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        height = self.height()
        track = QRectF(MARGIN, TRACK_TOP, self._usable_width(), height - 2 * TRACK_TOP)

        path = QPainterPath()
        path.addRoundedRect(track, 4, 4)
        painter.fillPath(path, colors["track"])
        if self._session.duration <= 0:
            painter.end()
            return
        audio = self._waveform_source is not None
        video_track = track.adjusted(0, 0, 0, -WAVEFORM_HEIGHT) if audio else track
        has_thumbnails = self._paint_thumbnails(painter, video_track)
        if audio:
            strip = QRectF(
                track.left(), track.bottom() - WAVEFORM_HEIGHT, track.width(), WAVEFORM_HEIGHT
            )
            self._paint_waveform(painter, strip, colors["waveform"])

        x0 = self.x_for_time(self._session.start)
        x1 = self.x_for_time(self._session.end)
        painter.save()
        painter.setClipRect(track)
        painter.fillRect(
            QRectF(track.left(), track.top(), x0 - track.left(), track.height()), colors["shade"]
        )
        painter.fillRect(
            QRectF(x1, track.top(), track.right() - x1, track.height()), colors["shade"]
        )
        if x1 > x0:
            if has_thumbnails:  # a frame, so the pictures stay readable
                for y in (track.top(), track.bottom() - 3):
                    painter.fillRect(QRectF(x0, y, x1 - x0, 3), colors["handle"])
            else:
                painter.fillRect(
                    QRectF(x0, track.top(), x1 - x0, track.height()), colors["selection"]
                )
        self._paint_keyframes(painter, video_track, colors["keyframe"])
        self._paint_effective_start(painter, track, x0, colors["handle"])
        painter.restore()

        for x in (x0, x1):
            if track.left() - GRAB <= x <= track.right() + GRAB:
                grip = QRectF(x - 3, 4, 6, height - 8)
                handle = QPainterPath()
                handle.addRoundedRect(grip, 3, 3)
                painter.fillPath(handle, colors["handle"])

        xp = self.x_for_time(self._playhead)
        if track.left() - 1 <= xp <= track.right() + 1:
            painter.setPen(QPen(colors["playhead"], 2))
            painter.drawLine(QPointF(xp, 2), QPointF(xp, height - 2))
            painter.setBrush(colors["playhead"])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPolygon(QPolygonF([QPointF(xp - 5, 0), QPointF(xp + 5, 0), QPointF(xp, 6)]))
        painter.end()

    def _paint_waveform(self, painter: QPainter, strip: QRectF, color: QColor) -> None:
        waveform = self._waveform
        if waveform is None or not waveform.peaks:
            return
        peaks = waveform.peaks
        scale = (strip.height() / 2 - 1) / max(waveform.loudest, MIN_LOUDEST)
        mid = strip.center().y()
        lines: list[QLineF] = []
        for px in range(math.floor(strip.left()), math.ceil(strip.right())):
            i0 = int(self.time_for_x(px) * PEAKS_PER_SECOND)
            if i0 >= len(peaks):
                break
            i1 = max(i0 + 1, math.ceil(self.time_for_x(px + 1) * PEAKS_PER_SECOND))
            half = max(peaks[i0:i1]) * scale
            if half >= 0.5:
                lines.append(QLineF(px + 0.5, mid - half, px + 0.5, mid + half))
        painter.save()
        painter.setClipRect(strip)
        painter.setPen(QPen(color, 1))
        painter.drawLines(lines)
        painter.restore()

    def _paint_keyframes(self, painter: QPainter, track: QRectF, color: QColor) -> None:
        keyframes = self.keyframes()
        if not keyframes:
            return
        lo, hi = self.visible_range()
        painter.setPen(QPen(color, 1))
        last_x = -math.inf
        for k in keyframes[bisect.bisect_left(keyframes, lo) : bisect.bisect_right(keyframes, hi)]:
            x = self.x_for_time(k)
            if x - last_x < MIN_TICK_GAP:
                continue
            painter.drawLine(QPointF(x, track.bottom() - 6), QPointF(x, track.bottom()))
            last_x = x

    def _paint_effective_start(
        self, painter: QPainter, track: QRectF, x_start: float, color: QColor
    ) -> None:
        """A dashed ghost line where a Fast cut really begins, if that's before the start."""
        lead = self._session.keyframe_lead
        if not lead:
            return
        x = self.x_for_time(self._session.start - lead)
        hatch = QRectF(x, track.top(), x_start - x, track.height())
        painter.fillRect(hatch, QBrush(color, Qt.BrushStyle.BDiagPattern))
        painter.setPen(QPen(color, 2, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(x, track.top()), QPointF(x, track.bottom()))
