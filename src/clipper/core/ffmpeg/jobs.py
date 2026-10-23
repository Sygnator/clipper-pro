"""Turns a Session into the exact FFmpeg command for one cut (REBUILD_PLAN §5.2). Pure."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from clipper.core.session import CutMode, Problem, Session, temp_path_for
from clipper.core.timecode import ffmpeg_seconds


@dataclass(frozen=True)
class CutOptions:
    """Encoder settings for Accurate mode."""

    x264_crf: int = 18
    x264_preset: str = "medium"


@dataclass(frozen=True)
class CutJob:
    argv: tuple[str, ...]
    source: Path
    final_output: Path
    temp_output: Path
    clip_duration: float
    mode: CutMode


# yuv420p needs even dimensions; trims at most one pixel column/row, never rescales.
EVEN_SIZE_FILTER = "crop=trunc(iw/2)*2:trunc(ih/2)*2"


def _accurate_codec_args(extension: str, options: CutOptions) -> list[str]:
    if extension == ".webm":
        return [
            "-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-row-mt", "1",
            "-c:a", "libopus", "-b:a", "160k",
        ]  # fmt: skip
    video = [
        "-c:v", "libx264", "-preset", options.x264_preset, "-crf", str(options.x264_crf),
        "-pix_fmt", "yuv420p", "-vf", EVEN_SIZE_FILTER,
    ]  # fmt: skip
    if extension == ".avi":
        return [*video, "-c:a", "libmp3lame", "-b:a", "192k"]
    args = [*video, "-c:a", "aac", "-b:a", "192k"]
    if extension in (".mp4", ".mov", ".m4v"):
        args += ["-movflags", "+faststart"]
    return args


def plan_cut(
    session: Session, ffmpeg: Path, options: CutOptions | None = None
) -> CutJob | list[Problem]:
    """Return the job for the current Session, or the problems that prevent it.

    Uses input seeking (``-ss`` before ``-i``): exact in Accurate mode, keyframe-aligned
    in Fast mode. Never touches the disk.
    """
    problems = session.problems()
    if problems:
        return problems
    source, final = session.source, session.output
    assert source is not None and final is not None  # guaranteed by problems()

    temp = temp_path_for(final)
    duration = session.end - session.start
    clip_duration = duration
    if session.mode is CutMode.FAST_COPY:
        codec = ["-c", "copy", "-avoid_negative_ts", "make_zero"]
        # The copy starts at the keyframe before start, so the clip runs that much longer.
        clip_duration = session.end - session.effective_start
    else:
        codec = _accurate_codec_args(final.suffix.lower(), options or CutOptions())
    argv = (
        str(ffmpeg), "-hide_banner", "-nostdin", "-y",
        "-ss", ffmpeg_seconds(session.start), "-i", str(source),
        "-t", ffmpeg_seconds(duration),
        *codec,
        "-progress", "pipe:1", "-nostats",
        str(temp),
    )  # fmt: skip
    return CutJob(argv, source, final, temp, clip_duration, session.mode)
