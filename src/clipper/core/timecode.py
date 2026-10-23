"""Parsing and formatting of the times the user types and sees.

Accepted input: ``S``, ``M:SS`` or ``H:MM:SS``, each part an ASCII integer, with an
optional fraction (``.`` or ``,``) on the last part. The leftmost part is unbounded, so
``90`` and ``125:00`` are valid; every part to its right must be below 60.
"""

from __future__ import annotations

import re

_TIME = re.compile(r"(\d+)(?::(\d+))?(?::(\d+))?(?:[.,](\d+))?", re.ASCII)


class TimecodeError(ValueError):
    """The text is not a time in one of the accepted forms."""


def parse_time(text: str) -> float:
    """Return the number of seconds ``text`` denotes, or raise TimecodeError."""
    match = _TIME.fullmatch(text.strip())
    if match is None:
        raise TimecodeError(f"invalid time: {text!r}")
    parts = [int(group) for group in match.groups()[:3] if group is not None]
    if any(part >= 60 for part in parts[1:]):
        raise TimecodeError(f"invalid time: {text!r}")
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + part
    fraction = match.group(4)
    return seconds + (float(f"0.{fraction}") if fraction else 0.0)


def format_time(seconds: float) -> str:
    """Format as ``HH:MM:SS.mmm``; negative values show as zero and hours never wrap.

    The value is rounded to whole milliseconds *before* it is split into fields, so
    59.9996 becomes ``00:01:00.000`` rather than ``00:00:60.000``.
    """
    millis = max(0, round(seconds * 1000))
    hours, millis = divmod(millis, 3_600_000)
    minutes, millis = divmod(millis, 60_000)
    secs, millis = divmod(millis, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}"


def ffmpeg_seconds(seconds: float) -> str:
    """Plain seconds with millisecond precision, as passed to ``-ss`` and ``-t``."""
    return f"{max(0.0, seconds):.3f}"
