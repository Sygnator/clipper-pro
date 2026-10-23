"""``python -m clipper --self-test``: a headless end-to-end check of the FFmpeg pipeline.

It locates FFmpeg, generates a 2-second clip in a temp folder, probes it, cuts it in
both modes and checks the results. CI and the release workflow run it on the built app.
"""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEventLoop

from clipper.core.ffmpeg import jobs, probe
from clipper.core.ffmpeg.locate import FfmpegTools, Located
from clipper.core.ffmpeg.process import run_sync
from clipper.core.ffmpeg.runner import CutResult, CutRunner, CutStatus
from clipper.core.session import CutMode, Session

Report = Callable[[str], None]


class SelfTestFailure(Exception):
    pass


def run(located: Located, report: Report = print) -> int:
    """Return 0 when every step passed, 1 otherwise."""
    _app = QCoreApplication.instance() or QCoreApplication([])
    if located.tools is None:
        report("FAIL: ffmpeg/ffprobe not found. Searched:")
        for place in located.searched:
            report(f"  {place}")
        return 1
    report(f"ffmpeg:  {located.tools.ffmpeg}")
    report(f"ffprobe: {located.tools.ffprobe}")
    work = Path(tempfile.mkdtemp(prefix="clipper-selftest-"))
    try:
        _check(located.tools, work, report)
    except SelfTestFailure as exc:
        report(f"FAIL: {exc}")
        return 1
    finally:
        shutil.rmtree(work, ignore_errors=True)
    report("self-test OK")
    return 0


def _check(tools: FfmpegTools, work: Path, report: Report) -> None:
    source = work / "sample.mp4"
    sample_argv = [
        str(tools.ffmpeg), "-v", "error", "-nostdin", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=25",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
        "-t", "2", "-g", "25", "-pix_fmt", "yuv420p", str(source),
    ]  # fmt: skip
    generated = run_sync(sample_argv, timeout_s=60)
    if generated.exit_code != 0:
        stderr = generated.stderr.decode(errors="replace")
        raise SelfTestFailure(f"generating a sample failed: {stderr}")

    try:
        info = probe.probe_sync(tools.ffprobe, source)
    except probe.ProbeError as exc:
        raise SelfTestFailure(f"probe failed: {exc}\n{exc.stderr}") from None
    report(f"probe: {info.duration:.2f} s, {info.container}")

    for mode in CutMode:
        session = Session()
        session.load(source, info)
        session.set_range(0.5, 1.5)
        session.set_mode(mode)
        session.set_output(work / f"out-{mode.value}.mp4")
        job = jobs.plan_cut(session, tools.ffmpeg)
        if not isinstance(job, jobs.CutJob):
            raise SelfTestFailure(f"cannot plan a {mode.value} cut: {job}")
        result = _run_job(job)
        if result.status is not CutStatus.SUCCEEDED or result.output is None:
            raise SelfTestFailure(f"{mode.value} cut failed:\n{result.stderr_tail}")
        clip = probe.probe_sync(tools.ffprobe, result.output)
        # A Fast cut starts at the keyframe before 0.5 s (the sample has one per second).
        longest = 2.2 if mode is CutMode.FAST_COPY else 1.15
        if not 0.9 <= clip.duration <= longest:
            raise SelfTestFailure(f"{mode.value} cut lasts {clip.duration:.2f} s, expected ~1 s")
        report(f"{mode.value} cut: {clip.duration:.2f} s")


def _run_job(job: jobs.CutJob) -> CutResult:
    runner = CutRunner()
    loop = QEventLoop()
    results: list[CutResult] = []

    def done(result: CutResult) -> None:
        results.append(result)
        loop.quit()

    runner.finished.connect(done)
    runner.start(job)
    if not results:
        loop.exec()
    return results[0]
