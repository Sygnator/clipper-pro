"""Builders for the app's value types, shared by the unit and UI tests."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from clipper.core.session import MediaInfo


def media_info(
    duration: float = 100.0, keyframes: tuple[float, ...] | None = None, audio: bool = False
) -> MediaInfo:
    """A 320x240 H.264 MP4 of ``duration`` seconds, as ffprobe would describe it."""
    from clipper.core import session  # late: the module may not exist before its phase

    return session.MediaInfo(
        duration=duration,
        container="mov,mp4,m4a,3gp,3g2,mj2",
        streams=(
            session.StreamInfo(
                kind="video", codec="h264", width=320, height=240, fps=25.0, duration=duration
            ),
            *((session.StreamInfo(kind="audio", codec="aac", duration=duration),) if audio else ()),
        ),
        keyframes=keyframes,
    )
