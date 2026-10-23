"""Incremental parsers for FFmpeg's stdout (``-progress pipe:1``) and stderr. Pure.

Both take raw bytes in whatever chunks the pipe delivers. Lines may be split anywhere,
use CRLF, or contain invalid UTF-8; none of that may raise (A7).
"""

from __future__ import annotations

import codecs
from collections import deque


class _Lines:
    """Bytes in, complete lines out; keeps the unterminated remainder."""

    def __init__(self) -> None:
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self._pending = ""

    def feed(self, chunk: bytes) -> list[str]:
        self._pending += self._decoder.decode(chunk)
        *lines, self._pending = self._pending.split("\n")
        return [line.rstrip("\r") for line in lines]

    @property
    def pending(self) -> str:
        return self._pending.rstrip("\r")


class ProgressParser:
    """Turns ``key=value`` progress blocks into fractions of the clip (0.0 to 1.0)."""

    def __init__(self, clip_duration: float) -> None:
        if clip_duration <= 0:
            raise ValueError("clip_duration must be positive")
        self._duration = clip_duration
        self._lines = _Lines()
        self._block: dict[str, str] = {}

    def feed(self, chunk: bytes) -> list[float]:
        """Return one fraction per block completed by ``chunk``."""
        fractions: list[float] = []
        for line in self._lines.feed(chunk):
            key, sep, value = line.partition("=")
            if not sep:
                continue
            key, value = key.strip(), value.strip()
            if key != "progress":
                self._block[key] = value
                continue
            if value == "end":
                fractions.append(1.0)
            elif (seconds := self._block_time()) is not None:
                fractions.append(min(1.0, max(0.0, seconds / self._duration)))
            self._block = {}
        return fractions

    def _block_time(self) -> float | None:
        # out_time_ms is misnamed by FFmpeg: like out_time_us it carries microseconds.
        for key in ("out_time_us", "out_time_ms"):
            try:
                return int(self._block.get(key, "")) / 1_000_000
            except ValueError:
                pass
        try:
            hours, minutes, seconds = self._block.get("out_time", "").split(":")
            return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
        except ValueError:
            return None


class StderrTail:
    """The last ``max_lines`` lines of stderr, for error details (F12)."""

    def __init__(self, max_lines: int = 20) -> None:
        self._max_lines = max_lines
        self._lines = _Lines()
        self._tail: deque[str] = deque(maxlen=max_lines)

    def feed(self, chunk: bytes) -> None:
        self._tail.extend(self._lines.feed(chunk))

    def text(self) -> str:
        lines = list(self._tail)
        if self._lines.pending:
            lines.append(self._lines.pending)
        return "\n".join(lines[-self._max_lines :])
