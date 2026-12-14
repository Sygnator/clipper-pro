"""The Session: the single source of truth for the video being trimmed.

Views never keep their own copy of the range or output. They change the Session through
its setters and re-read it when notified (see ``subscribe``).
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path

from clipper.core.queue import CutQueue, QueuedCutState

VIDEO_EXTENSIONS = (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v")
MIN_CLIP_SECONDS = 0.001
MIN_LEAD_SECONDS = 0.001  # a shorter keyframe lead isn't worth showing
_EPSILON = 1e-9


class CutMode(Enum):
    FAST_COPY = "fast"
    ACCURATE = "accurate"


class Problem(Enum):
    """Why the Session can't be cut right now. The UI turns these into messages."""

    NO_SOURCE = "no_source"
    EMPTY_RANGE = "empty_range"
    NO_OUTPUT = "no_output"
    OUTPUT_IS_FOLDER = "output_is_folder"
    OUTPUT_HAS_NO_EXTENSION = "output_has_no_extension"
    OUTPUT_IS_SOURCE = "output_is_source"


@dataclass(frozen=True)
class StreamInfo:
    kind: str
    codec: str
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    duration: float | None = None


@dataclass(frozen=True)
class MediaInfo:
    duration: float
    container: str
    streams: tuple[StreamInfo, ...] = ()
    keyframes: tuple[float, ...] | None = None

    @property
    def video(self) -> StreamInfo | None:
        return next((s for s in self.streams if s.kind == "video"), None)

    @property
    def audio(self) -> StreamInfo | None:
        return next((s for s in self.streams if s.kind == "audio"), None)


def default_output_path(source: Path) -> Path:
    return source.with_name(f"clip_{source.name}")


def temp_path_for(final: Path) -> Path:
    """Where FFmpeg writes before the result is committed (ADR 0005).

    The real extension stays last so FFmpeg still picks the right muxer.
    """
    return final.with_name(f"{final.stem}.clipper-part{final.suffix}")


def is_same_file(a: Path, b: Path) -> bool:
    """True when both paths name one file, however they are spelled.

    Existing files are compared with ``samefile`` so hard links and case variants
    match; otherwise the resolved, case-normalised paths are compared.
    """
    try:
        if a.exists() and b.exists():
            return os.path.samefile(a, b)
    except OSError:
        pass
    return os.path.normcase(a.resolve()) == os.path.normcase(b.resolve())


Listener = Callable[[], None]


class Session:
    def __init__(self) -> None:
        self._source: Path | None = None
        self._media: MediaInfo | None = None
        self._start = 0.0
        self._end = 0.0
        self._output: Path | None = None
        self._mode = CutMode.FAST_COPY
        self._queue = CutQueue()
        self._listeners: list[Listener] = []

    # ------------------------------------------------------------------ state
    @property
    def source(self) -> Path | None:
        return self._source

    @property
    def media(self) -> MediaInfo | None:
        return self._media

    @property
    def duration(self) -> float:
        return self._media.duration if self._media else 0.0

    @property
    def start(self) -> float:
        return self._start

    @property
    def end(self) -> float:
        return self._end

    @property
    def output(self) -> Path | None:
        return self._output

    @property
    def mode(self) -> CutMode:
        return self._mode

    @property
    def effective_start(self) -> float | None:
        """Where a Fast cut really begins: the last keyframe at or before start.

        None in Accurate mode (the cut begins at start) or while keyframes are unknown.
        """
        return self.effective_start_at(self._start)

    def effective_start_at(self, start: float) -> float | None:
        """``effective_start`` for any start, so a Queued cut can ask about its own."""
        keyframes = self._media.keyframes if self._media else None
        if self._mode is not CutMode.FAST_COPY or not keyframes:
            return None
        return max((k for k in keyframes if k <= start + 1e-6), default=0.0)

    @property
    def keyframe_lead(self) -> float:
        """How much earlier than start a Fast cut begins; 0.0 if it doesn't or isn't known."""
        return self.keyframe_lead_at(self._start)

    def keyframe_lead_at(self, start: float) -> float:
        effective = self.effective_start_at(start)
        if effective is None or start - effective < MIN_LEAD_SECONDS:
            return 0.0
        return start - effective

    @property
    def queue(self) -> CutQueue:
        return self._queue

    @property
    def queue_folder(self) -> Path | None:
        """Where queued cuts go: the queue's own folder, or the Output field's folder (ADR 0012)."""
        if self._queue.folder is not None:
            return self._queue.folder
        if self._output is not None:
            return self._output.parent
        if self._source is not None:
            return self._source.parent
        return None

    def problems(self) -> list[Problem]:
        if self._source is None:
            return [Problem.NO_SOURCE]
        found: list[Problem] = []
        if self._end - self._start < MIN_CLIP_SECONDS - _EPSILON:
            found.append(Problem.EMPTY_RANGE)
        if self._output is None or not str(self._output).strip():
            found.append(Problem.NO_OUTPUT)
        elif self._output.is_dir():
            found.append(Problem.OUTPUT_IS_FOLDER)
        elif not self._output.suffix:
            found.append(Problem.OUTPUT_HAS_NO_EXTENSION)
        elif is_same_file(self._output, self._source) or is_same_file(
            temp_path_for(self._output), self._source
        ):
            found.append(Problem.OUTPUT_IS_SOURCE)
        return found

    # ------------------------------------------------------------------ changes
    def subscribe(self, listener: Listener) -> Callable[[], None]:
        """Call ``listener()`` after every change; returns an idempotent unsubscribe."""
        self._listeners.append(listener)

        def unsubscribe() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return unsubscribe

    def load(self, source: Path, media: MediaInfo) -> None:
        """Start editing ``source``: full range, default output. The cut mode is kept."""
        if media.duration <= 0:
            raise ValueError("media duration must be positive")
        self._update(
            source=source,
            media=media,
            start=0.0,
            end=float(media.duration),
            output=default_output_path(source),
            queue=CutQueue(),
        )

    def clear(self) -> None:
        """Back to no Source (File → Close). The cut mode is kept."""
        self._update(source=None, media=None, start=0.0, end=0.0, output=None, queue=CutQueue())

    def set_keyframes(self, source: Path, keyframes: tuple[float, ...]) -> None:
        """Attach keyframes found in the background. Ignored if ``source`` is no longer loaded."""
        if self._media is None or source != self._source:
            return
        self._update(media=replace(self._media, keyframes=tuple(keyframes)))

    def set_start(self, seconds: float) -> None:
        self._update(start=self._clamp(seconds))

    def set_end(self, seconds: float) -> None:
        self._update(end=self._clamp(seconds))

    def set_range(self, start: float, end: float) -> None:
        """Set both bounds with a single notification. Neither is clamped to the other."""
        self._update(start=self._clamp(start), end=self._clamp(end))

    def set_output(self, path: Path | None) -> None:
        self._update(output=path)

    def set_mode(self, mode: CutMode) -> None:
        self._update(mode=mode)

    def add_queued_cut(self) -> int:
        """Snapshot the current Range as a Queued cut; returns its number."""
        if self._source is None:
            raise ValueError("no source")
        if self._end - self._start < MIN_CLIP_SECONDS - _EPSILON:
            raise ValueError("empty range")
        number = self._queue.next_number
        self._update(queue=self._queue.added(self._start, self._end, self._source))
        return number

    def remove_queued_cut(self, number: int) -> None:
        self._update(queue=self._queue.removed(number))

    def rename_queued_cut(self, number: int, stem: str) -> None:
        """Rename the file of a Queued cut; the extension stays the Source's."""
        if self._source is None:
            raise ValueError("no source")
        self._update(queue=self._queue.renamed(number, stem, self._source.suffix))

    def set_queued_cut_range(self, number: int, start: float, end: float) -> None:
        start, end = self._clamp(start), self._clamp(end)
        if end - start < MIN_CLIP_SECONDS - _EPSILON:
            raise ValueError("empty range")
        self._update(queue=self._queue.reranged(number, start, end))

    def mark_queued_cut(
        self,
        number: int,
        state: QueuedCutState,
        saved: Path | None = None,
        error: str = "",
    ) -> None:
        self._update(queue=self._queue.marked(number, state, saved, error))

    def set_queue_folder(self, folder: Path | None) -> None:
        self._update(queue=self._queue.with_folder(folder))

    def _clamp(self, seconds: float) -> float:
        return min(max(float(seconds), 0.0), self.duration)

    def _update(self, **fields: object) -> None:
        """Assign the given private fields, then notify once if anything changed."""
        before = self._snapshot()
        for name, value in fields.items():
            setattr(self, f"_{name}", value)
        if self._snapshot() != before:
            for listener in list(self._listeners):
                listener()

    def _snapshot(self) -> tuple[object, ...]:
        return (
            self._source,
            self._media,
            self._start,
            self._end,
            self._output,
            self._mode,
            self._queue,
        )
