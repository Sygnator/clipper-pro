"""``python -m clipper --self-test``: a headless end-to-end check of the FFmpeg pipeline.

It locates FFmpeg and checks that it runs and is 6.0 or newer, generates a 2-second clip
in a temp folder, probes it, cuts it in both modes and checks the results. It also checks
that Qt Multimedia's FFmpeg libraries and the bundled ones never load into the same process
(REBUILD_PLAN §8.5), and checks that HTTPS works (a Qt TLS backend loads). CI and the
release workflow run it on the built app.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEventLoop

from clipper.core.ffmpeg import jobs, probe, readiness
from clipper.core.ffmpeg.locate import MIN_MAJOR_VERSION, FfmpegTools, Located
from clipper.core.ffmpeg.process import run_sync
from clipper.core.ffmpeg.readiness import DoesNotRun, NotFound, Readiness, Ready, Unsupported
from clipper.core.ffmpeg.runner import CutResult, CutRunner, CutStatus
from clipper.core.session import CutMode, Session

Report = Callable[[str], None]
Check = Callable[[Located], Readiness]


class SelfTestFailure(Exception):
    pass


def run(located: Located, report: Report = print, *, check: Check = readiness.check) -> int:
    """Return 0 when every step passed, 1 otherwise."""
    _app = QCoreApplication.instance() or QCoreApplication([])
    ffmpeg = check(located)  # after the app exists: it runs ffmpeg through QProcess
    if not isinstance(ffmpeg, Ready):
        for line in _refusal(ffmpeg):
            report(line)
        return 1
    tools = ffmpeg.tools
    report(f"ffmpeg:  {tools.ffmpeg}")
    report(f"ffprobe: {tools.ffprobe}")
    work = Path(tempfile.mkdtemp(prefix="clipper-selftest-"))
    try:
        _check(tools, work, report)
        _check_tls(report)
        _check_library_isolation(tools, report)
    except SelfTestFailure as exc:
        report(f"FAIL: {exc}")
        return 1
    finally:
        shutil.rmtree(work, ignore_errors=True)
    report("self-test OK")
    return 0


def _check_tls(report: Report) -> None:
    """The update check (ADR 0010) needs HTTPS, so the TLS backend the app uses must load."""
    from PySide6.QtNetwork import QSslSocket

    from clipper.platform.release_feed import use_system_tls

    use_system_tls()
    if not QSslSocket.supportsSsl():
        raise SelfTestFailure("no TLS backend: Qt can't make HTTPS requests")
    report(f"TLS: OK ({QSslSocket.activeBackend()})")


def _refusal(ffmpeg: NotFound | DoesNotRun | Unsupported) -> list[str]:
    match ffmpeg:
        case Unsupported(ffmpeg=path) as unsupported:
            needed = f"{MIN_MAJOR_VERSION}.0 or newer is needed"
            return [f"FAIL: {path} is FFmpeg {unsupported.version_text}; {needed}"]
        case DoesNotRun(ffmpeg=path):
            return [f"FAIL: {path} does not run"]
        case NotFound(searched=searched):
            return ["FAIL: ffmpeg/ffprobe not found. Searched:", *(f"  {p}" for p in searched)]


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


def _check_library_isolation(tools: FfmpegTools, report: Report) -> None:
    """Load Qt's media backend, then make sure no library came from our FFmpeg folder."""
    from PySide6.QtMultimedia import QMediaFormat

    QMediaFormat().supportedFileFormats(QMediaFormat.ConversionMode.Decode)
    libraries = loaded_libraries()
    if libraries is None:
        report("library isolation: skipped (can't list loaded libraries here)")
        return
    folder = tools.ffmpeg.resolve().parent
    if folder.name.lower() == "bin":  # shared builds keep their libraries in ../lib on Linux
        folder = folder.parent
    root = os.path.normcase(str(folder)) + os.sep
    clash = [p for p in libraries if os.path.normcase(p).startswith(root)]
    if clash:
        raise SelfTestFailure("libraries from the bundled FFmpeg were loaded: " + ", ".join(clash))
    report(f"library isolation: OK, nothing loaded from {folder}")


def loaded_libraries() -> list[str] | None:
    """Paths of the shared libraries loaded into this process, or None if unknown."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        psapi, kernel32 = ctypes.WinDLL("psapi"), ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
        psapi.EnumProcessModules.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(wintypes.HMODULE),
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ]
        modules = (wintypes.HMODULE * 4096)()
        needed = wintypes.DWORD()
        process = kernel32.GetCurrentProcess()
        if not psapi.EnumProcessModules(
            process, modules, ctypes.sizeof(modules), ctypes.byref(needed)
        ):
            return None
        count = min(len(modules), needed.value // ctypes.sizeof(wintypes.HMODULE))
        name = ctypes.create_unicode_buffer(32768)
        paths: list[str] = []
        for module in modules[:count]:
            if kernel32.GetModuleFileNameW(module, name, len(name)):
                paths.append(name.value)
        return paths
    try:
        with open("/proc/self/maps", encoding="utf-8", errors="replace") as maps:
            return sorted({line.split(None, 5)[5].strip() for line in maps if "/" in line})
    except (OSError, IndexError):
        return None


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
