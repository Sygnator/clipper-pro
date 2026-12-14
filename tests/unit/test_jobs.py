from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.phase import require

jobs = require("clipper.core.ffmpeg.jobs", phase=1)
session_mod = require("clipper.core.session", phase=1)

Session, MediaInfo, StreamInfo = session_mod.Session, session_mod.MediaInfo, session_mod.StreamInfo
CutMode, Problem = session_mod.CutMode, session_mod.Problem
plan_cut, CutJob, CutOptions = jobs.plan_cut, jobs.CutJob, jobs.CutOptions

FFMPEG = Path("/opt/ffmpeg dir/ffmpeg")


def make_session(
    source: Path, start: float = 12.5, end: float = 17.5, mode=None, output: Path | None = None
):
    s = Session()
    s.load(
        source,
        MediaInfo(
            duration=600.0, container="mp4", streams=(StreamInfo(kind="video", codec="h264"),)
        ),
    )
    s.set_range(start, end)
    if mode is not None:
        s.set_mode(mode)
    if output is not None:
        s.set_output(output)
    return s


def contains_run(argv: tuple[str, ...] | list[str], run: list[str]) -> bool:
    n = len(run)
    return any(list(argv[i : i + n]) == run for i in range(len(argv) - n + 1))


def plan(session, options=None):
    job = plan_cut(session, FFMPEG, options) if options else plan_cut(session, FFMPEG)
    assert isinstance(job, CutJob), f"expected a CutJob, got problems {job!r}"
    return job


@pytest.fixture
def src(tmp_path: Path) -> Path:
    return tmp_path / "in put.mp4"


# ------------------------------------------------------------------- common contract


@pytest.mark.req("F9")
def test_job_fields(src: Path) -> None:
    job = plan(make_session(src))
    assert job.source == src
    assert job.final_output == src.with_name("clip_in put.mp4")
    assert job.temp_output == jobs.temp_path_for(job.final_output)
    assert job.clip_duration == pytest.approx(5.0)
    assert job.mode is CutMode.FAST_COPY
    assert isinstance(job.argv, tuple)
    assert all(isinstance(a, str) for a in job.argv)


@pytest.mark.req("A2", "A5")
@pytest.mark.parametrize(
    ("final", "temp"),
    [
        ("clip.mp4", "clip.clipper-part.mp4"),
        ("my clip.MKV", "my clip.clipper-part.MKV"),
        ("a.b.webm", "a.b.clipper-part.webm"),
    ],
)
def test_temp_output_sits_next_to_final_and_keeps_extension(
    tmp_path: Path, final: str, temp: str
) -> None:
    assert jobs.temp_path_for(tmp_path / final) == tmp_path / temp


@pytest.mark.req("A6", "F9")
def test_seek_and_duration_are_plain_seconds_with_input_seeking(src: Path) -> None:
    argv = plan(make_session(src, 59.9996, 125.0)).argv
    assert argv[0] == str(FFMPEG)
    assert contains_run(argv, ["-ss", "60.000", "-i", str(src)])
    assert contains_run(argv, ["-t", "65.000"])
    assert argv.index("-ss") < argv.index("-i") < argv.index("-t")
    assert not any(":" in argv[argv.index(flag) + 1] for flag in ("-ss", "-t"))


@pytest.mark.req("F10", "A7")
def test_progress_and_safety_flags(src: Path) -> None:
    job = plan(make_session(src))
    argv = job.argv
    for flag in ("-nostdin", "-y", "-nostats", "-hide_banner"):
        assert flag in argv
    assert contains_run(argv, ["-progress", "pipe:1"])
    assert argv[-1] == str(job.temp_output)  # ffmpeg only ever writes the temp file


@pytest.mark.req("A7", "F2")
def test_unicode_and_spaces_are_single_unquoted_arguments(tmp_path: Path) -> None:
    src = tmp_path / "folder ze spacją" / "zażółć gęślą jaźń 1.mp4"
    out = tmp_path / "wyjście" / "klip końcowy.mp4"
    job = plan(make_session(src, output=out))
    assert str(src) in job.argv
    assert job.argv[-1] == str(jobs.temp_path_for(out))
    assert not any(a.startswith('"') for a in job.argv)


# ----------------------------------------------------------------------- Fast (copy)


@pytest.mark.req("F9")
def test_fast_mode_copies_streams(src: Path) -> None:
    argv = plan(make_session(src)).argv
    assert contains_run(argv, ["-c", "copy"])
    assert contains_run(argv, ["-avoid_negative_ts", "make_zero"])
    assert not any(a.startswith("lib") for a in argv)
    assert "-map" not in argv  # default stream selection, as in the legacy app


# --------------------------------------------------------------------- Accurate mode


@pytest.mark.req("F15")
@pytest.mark.parametrize(
    ("ext", "video", "audio", "faststart"),
    [
        (".mp4", "libx264", "aac", True),
        (".MP4", "libx264", "aac", True),
        (".m4v", "libx264", "aac", True),
        (".mov", "libx264", "aac", True),
        (".mkv", "libx264", "aac", False),
        (".webm", "libvpx-vp9", "libopus", False),
        (".avi", "libx264", "libmp3lame", False),
        (".ts", "libx264", "aac", False),  # unknown containers fall back to H.264 + AAC
    ],
)
def test_accurate_mode_encoders_follow_output_container(
    tmp_path: Path, src: Path, ext: str, video: str, audio: str, faststart: bool
) -> None:
    job = plan(make_session(src, mode=CutMode.ACCURATE, output=tmp_path / f"out{ext}"))
    argv = job.argv
    assert contains_run(argv, ["-c:v", video])
    assert contains_run(argv, ["-c:a", audio])
    assert ("+faststart" in argv) is faststart
    assert "copy" not in argv
    assert argv.index("-c:v") > argv.index("-i")


@pytest.mark.req("F15")
def test_accurate_h264_defaults_and_options(src: Path) -> None:
    job = plan(make_session(src, mode=CutMode.ACCURATE))
    assert contains_run(job.argv, ["-crf", "18"])
    assert contains_run(job.argv, ["-preset", "medium"])
    assert contains_run(job.argv, ["-pix_fmt", "yuv420p"])
    custom = plan(
        make_session(src, mode=CutMode.ACCURATE), CutOptions(x264_crf=23, x264_preset="veryfast")
    )
    assert contains_run(custom.argv, ["-crf", "23"])
    assert contains_run(custom.argv, ["-preset", "veryfast"])


@pytest.mark.req("F15")
@pytest.mark.parametrize("ext", [".mp4", ".mkv", ".avi", ".mov"])
def test_accurate_h264_crops_to_even_size(tmp_path: Path, src: Path, ext: str) -> None:
    job = plan(make_session(src, mode=CutMode.ACCURATE, output=tmp_path / f"out{ext}"))
    assert contains_run(job.argv, ["-vf", jobs.EVEN_SIZE_FILTER])


@pytest.mark.req("F15", "F9")
def test_webm_and_fast_mode_have_no_crop(tmp_path: Path, src: Path) -> None:
    webm = plan(make_session(src, mode=CutMode.ACCURATE, output=tmp_path / "out.webm"))
    fast = plan(make_session(src, output=tmp_path / "out.mp4"))
    assert "-vf" not in webm.argv
    assert "-vf" not in fast.argv


# -------------------------------------------------------------------------- problems


@pytest.mark.req("A4", "A5", "F8")
@pytest.mark.parametrize(
    ("mutate", "problem"),
    [
        (lambda s, src: s.set_range(30, 20), Problem.EMPTY_RANGE),
        (lambda s, src: s.set_output(None), Problem.NO_OUTPUT),
        (lambda s, src: s.set_output(src), Problem.OUTPUT_IS_SOURCE),
    ],
)
def test_invalid_session_yields_problems_not_a_job(src: Path, mutate, problem) -> None:
    s = make_session(src)
    mutate(s, src)
    result = plan_cut(s, FFMPEG)
    assert isinstance(result, list)
    assert problem in result


@pytest.mark.req("F5")
def test_no_source_yields_problem() -> None:
    assert plan_cut(Session(), FFMPEG) == [Problem.NO_SOURCE]


@pytest.mark.req("F9")
def test_plan_cut_is_pure(src: Path) -> None:
    """Planning never touches the filesystem: no output folder, no temp file."""
    out = src.parent / "not yet" / "there.mp4"
    plan(make_session(src, output=out))
    assert not out.parent.exists()


@pytest.mark.phase(3)
@pytest.mark.req("F10", "A11")
def test_fast_progress_covers_the_preroll_from_the_keyframe(src: Path) -> None:
    """A copy starts at the keyframe before start, so progress must count from there."""
    s = make_session(src, start=12.5, end=17.5)
    s.set_keyframes(src, (0.0, 10.0, 20.0))
    assert plan(s).clip_duration == pytest.approx(7.5)
    assert "5.000" in plan(s).argv  # -t is still the requested length
    s.set_mode(CutMode.ACCURATE)
    assert plan(s).clip_duration == pytest.approx(5.0)


# ------------------------------------------------------------------- Cut queue (F33)


def queued_session(source: Path, ranges, **kwargs):
    s = make_session(source, **kwargs)
    for start, end in ranges:
        s.set_range(start, end)
        s.add_queued_cut()
    return s


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_plan_queue_jobs_follow_start_order_and_skip_done(src: Path) -> None:
    from clipper.core.queue import QueuedCutState

    s = queued_session(src, [(30.0, 40.0), (10.0, 20.0), (50.0, 51.0)])
    s.mark_queued_cut(3, QueuedCutState.DONE, saved=Path("x"))
    plan = jobs.plan_queue(s, FFMPEG)
    assert isinstance(plan, jobs.QueuePlan)
    assert [n for n, _ in plan.jobs] == [2, 1]
    (_, first), (_, second) = plan.jobs
    assert contains_run(first.argv, ["-ss", "10.000", "-i", str(src)])
    assert contains_run(first.argv, ["-t", "10.000"])
    assert contains_run(second.argv, ["-ss", "30.000", "-i", str(src)])


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_plan_queue_paths_sit_in_the_queue_folder_or_subfolder(src: Path, tmp_path: Path) -> None:
    s = queued_session(src, [(1.0, 2.0)])
    plan = jobs.plan_queue(s, FFMPEG)
    assert plan.folder == tmp_path
    assert plan.jobs[0][1].final_output == tmp_path / "clip_01_in put.mp4"
    plan = jobs.plan_queue(s, FFMPEG, subfolder="in put_clips")
    assert plan.folder == tmp_path / "in put_clips"
    assert plan.jobs[0][1].final_output == tmp_path / "in put_clips" / "clip_01_in put.mp4"
    s.set_queue_folder(tmp_path / "own")
    assert jobs.plan_queue(s, FFMPEG).folder == tmp_path / "own"


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_plan_queue_fast_mode_uses_each_entrys_own_keyframe_lead(src: Path) -> None:
    s = Session()
    s.load(src, MediaInfo(duration=600.0, container="mp4", keyframes=(0.0, 10.0, 20.0)))
    for start, end in ((13.0, 18.0), (24.0, 26.0)):
        s.set_range(start, end)
        s.add_queued_cut()
    plan = jobs.plan_queue(s, FFMPEG)
    assert [round(j.clip_duration, 3) for _, j in plan.jobs] == [8.0, 6.0]
    s.set_mode(CutMode.ACCURATE)
    plan = jobs.plan_queue(s, FFMPEG)
    assert [round(j.clip_duration, 3) for _, j in plan.jobs] == [5.0, 2.0]


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_plan_queue_nothing_to_cut(src: Path) -> None:
    from clipper.core.queue import QueuedCutState

    assert jobs.plan_queue(Session(), FFMPEG) == [jobs.QueueIssue(jobs.QueueProblem.NOTHING_TO_CUT)]
    s = queued_session(src, [(1.0, 2.0)])
    s.mark_queued_cut(1, QueuedCutState.DONE, saved=Path("x"))
    assert jobs.plan_queue(s, FFMPEG) == [jobs.QueueIssue(jobs.QueueProblem.NOTHING_TO_CUT)]


@pytest.mark.req("F33")
@pytest.mark.phase(6)
@pytest.mark.parametrize("name", ["", " x", "a/b", "CON"])
def test_plan_queue_bad_subfolder(src: Path, name: str) -> None:
    s = queued_session(src, [(1.0, 2.0)])
    assert jobs.plan_queue(s, FFMPEG, subfolder=name) == [
        jobs.QueueIssue(jobs.QueueProblem.BAD_SUBFOLDER_NAME)
    ]


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_plan_queue_folder_is_a_file(src: Path, tmp_path: Path) -> None:
    (tmp_path / "taken").write_bytes(b"")
    s = queued_session(src, [(1.0, 2.0)])
    assert jobs.plan_queue(s, FFMPEG, subfolder="taken") == [
        jobs.QueueIssue(jobs.QueueProblem.FOLDER_IS_FILE)
    ]


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_plan_queue_duplicate_names_differing_in_case(src: Path) -> None:
    s = queued_session(src, [(1.0, 2.0), (3.0, 4.0)])
    s.rename_queued_cut(1, "Same")
    s.rename_queued_cut(2, "same")
    issues = jobs.plan_queue(s, FFMPEG)
    assert issues == [
        jobs.QueueIssue(jobs.QueueProblem.DUPLICATE_NAME, 1),
        jobs.QueueIssue(jobs.QueueProblem.DUPLICATE_NAME, 2),
    ]


@pytest.mark.req("F33")
@pytest.mark.phase(6)
def test_plan_queue_entry_named_like_the_source(src: Path) -> None:
    s = queued_session(src, [(1.0, 2.0)])
    s.rename_queued_cut(1, "in put")
    assert jobs.plan_queue(s, FFMPEG) == [jobs.QueueIssue(jobs.QueueProblem.OUTPUT_IS_SOURCE, 1)]
    # In a subfolder the same name is a different file.
    assert isinstance(jobs.plan_queue(s, FFMPEG, subfolder="sub"), jobs.QueuePlan)
