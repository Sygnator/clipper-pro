"""Turns a Session into the exact FFmpeg command for one cut (REBUILD_PLAN §5.2). Pure."""

from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from clipper.core.queue import is_usable_file_name
from clipper.core.session import CutMode, Problem, Session, is_same_file, temp_path_for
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
    final = session.output
    assert session.source is not None and final is not None  # guaranteed by problems()
    return _job(session, session.start, session.end, final, ffmpeg, options)


def _job(
    session: Session,
    start: float,
    end: float,
    final: Path,
    ffmpeg: Path,
    options: CutOptions | None,
) -> CutJob:
    """The job that cuts ``start``..``end`` of the Source into ``final``."""
    source = session.source
    assert source is not None
    temp = temp_path_for(final)
    duration = end - start
    clip_duration = duration
    if session.mode is CutMode.FAST_COPY:
        codec = ["-c", "copy", "-avoid_negative_ts", "make_zero"]
        # The copy starts at the keyframe before start, so the clip runs that much longer.
        clip_duration = duration + session.keyframe_lead_at(start)
    else:
        codec = _accurate_codec_args(final.suffix.lower(), options or CutOptions())
    argv = (
        str(ffmpeg), "-hide_banner", "-nostdin", "-y",
        "-ss", ffmpeg_seconds(start), "-i", str(source),
        "-t", ffmpeg_seconds(duration),
        *codec,
        "-progress", "pipe:1", "-nostats",
        str(temp),
    )  # fmt: skip
    return CutJob(argv, source, final, temp, clip_duration, session.mode)


class QueueProblem(Enum):
    """Why Cut all can't start. ``QueueIssue.number`` names the entry, or None for the queue."""

    NOTHING_TO_CUT = "nothing_to_cut"
    BAD_SUBFOLDER_NAME = "bad_subfolder_name"
    FOLDER_IS_FILE = "folder_is_file"
    DUPLICATE_NAME = "duplicate_name"
    OUTPUT_IS_SOURCE = "output_is_source"


@dataclass(frozen=True)
class QueueIssue:
    problem: QueueProblem
    number: int | None = None


@dataclass(frozen=True)
class QueuePlan:
    folder: Path
    jobs: tuple[tuple[int, CutJob], ...]  # (queued cut number, job), in start order


def plan_queue(
    session: Session,
    ffmpeg: Path,
    subfolder: str | None = None,
    options: CutOptions | None = None,
) -> QueuePlan | list[QueueIssue]:
    """Return the jobs for every pending Queued cut, or the issues that prevent them.

    Reads the disk only to ask whether paths exist or are the Source (ADR 0012).
    """
    source = session.source
    pending = session.queue.pending()
    folder = session.queue_folder
    if source is None or folder is None or not pending:
        return [QueueIssue(QueueProblem.NOTHING_TO_CUT)]
    if subfolder is not None:
        if not is_usable_file_name(subfolder):
            return [QueueIssue(QueueProblem.BAD_SUBFOLDER_NAME)]
        folder = folder / subfolder
    if folder.exists() and not folder.is_dir():
        return [QueueIssue(QueueProblem.FOLDER_IS_FILE)]

    groups: dict[str, int] = {}
    for cut in session.queue.cuts:
        key = os.path.normcase(cut.name).lower()
        groups[key] = groups.get(key, 0) + 1
    issues: list[QueueIssue] = []
    for cut in pending:
        if groups[os.path.normcase(cut.name).lower()] > 1:
            issues.append(QueueIssue(QueueProblem.DUPLICATE_NAME, cut.number))
        path = folder / cut.name
        if is_same_file(path, source) or is_same_file(temp_path_for(path), source):
            issues.append(QueueIssue(QueueProblem.OUTPUT_IS_SOURCE, cut.number))
    if issues:
        return issues
    return QueuePlan(
        folder,
        tuple(
            (c.number, _job(session, c.start, c.end, folder / c.name, ffmpeg, options))
            for c in pending
        ),
    )
