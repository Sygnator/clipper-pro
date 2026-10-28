"""Check that the windowed build never flashes a console window (A8, TEST_PLAN.md §7).

    python scripts/check_console_flash.py [BUILD_DIR] [--gui-seconds N]

Run it by hand on the release candidate, on a real desktop (not in CI). It polls every
visible top-level window every few milliseconds and records any new console window
(class ConsoleWindowClass, or CASCADIA_HOSTING_WINDOW_CLASS when Windows Terminal is the
default console host) while each of three runs is going:

1. Control: pythonw starts the bundled ffmpeg.exe with no creation flags. Its console
   window must be caught; that proves the watcher sees flashes on this machine.
2. ClipperPro.exe --self-test: probe and both cut modes. No window may appear.
3. The GUI of a portable copy of the build (its own settings.ini, thumbnails on) opening
   a sample video, killed after --gui-seconds: probe, keyframes, -version, thumbnails.
   No window may appear. The copy keeps the user's %APPDATA% settings out of it.

The sample video and the portable copy live in a temp folder that is removed at the end.
Exit code 0 only if the control was caught and both other runs were clean.
"""

from __future__ import annotations

import argparse
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BUILD = REPO_ROOT / "dist" / "ClipperPro"
EXE_NAME = "ClipperPro.exe"
CONSOLE_CLASSES = {"ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS"}
POLL_SECONDS = 0.002
LINGER_SECONDS = 1.5  # a console host can show its window after the program has ended
CREATE_NO_WINDOW = 0x08000000  # for our own helpers (ffmpeg, taskkill), never watched ones


@dataclass(frozen=True)
class Window:
    hwnd: int
    cls: str
    title: str
    pid: int


@dataclass
class Run:
    name: str
    expect_console: bool
    exit_code: int | None = None
    seconds: float = 0.0
    polls: int = 0
    seen: list[tuple[float, Window]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # other reasons the run failed
    notes: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return bool(self.seen) == self.expect_console and not self.problems


# ---------------------------------------------------------------------- the watcher
def console_lister() -> Callable[[], list[Window]]:
    """A function that lists the visible console windows (Windows only, so built late)."""
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [enum_proc, wintypes.LPARAM]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    name = ctypes.create_unicode_buffer(256)
    title = ctypes.create_unicode_buffer(512)

    def visible_consoles() -> list[Window]:
        found: list[Window] = []

        def visit(hwnd: int, _lparam: int) -> bool:
            if user32.IsWindowVisible(hwnd):
                user32.GetClassNameW(hwnd, name, len(name))
                if name.value in CONSOLE_CLASSES:
                    user32.GetWindowTextW(hwnd, title, len(title))
                    pid = wintypes.DWORD()
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    found.append(Window(hwnd, name.value, title.value, pid.value))
            return True

        user32.EnumWindows(enum_proc(visit), 0)
        return found

    return visible_consoles


def watch(
    run: Run,
    argv: list[str],
    list_consoles: Callable[[], list[Window]],
    *,
    kill_after: float | None = None,
    **popen: object,
) -> None:
    """Start argv and record every console window that appears until it has ended.

    With kill_after, the process tree is killed after that many seconds; if the process
    ended by itself before then, that's recorded as a problem.
    """
    baseline = {w.hwnd for w in list_consoles()}
    seen: set[int] = set()
    started = time.perf_counter()
    proc = subprocess.Popen(argv, **popen)  # type: ignore[call-overload]
    ended_at: float | None = None
    while True:
        now = time.perf_counter()
        for window in list_consoles():
            if window.hwnd not in baseline and window.hwnd not in seen:
                seen.add(window.hwnd)
                run.seen.append((now - started, window))
        run.polls += 1
        if ended_at is None and proc.poll() is not None:
            ended_at = now
            if kill_after is not None:
                run.problems.append(f"it exited by itself after {now - started:.1f} s")
        if ended_at is None and kill_after is not None and now - started > kill_after:
            kill_tree(proc.pid)
            proc.wait(timeout=30)
            ended_at = time.perf_counter()
        if ended_at is not None and now - ended_at > LINGER_SECONDS:
            break
        time.sleep(POLL_SECONDS)
    run.exit_code = proc.returncode
    run.seconds = time.perf_counter() - started


def kill_tree(pid: int) -> None:
    """Kill a process and its children (the FFmpeg runs it started)."""
    subprocess.run(
        ["taskkill", "/T", "/F", "/PID", str(pid)],
        capture_output=True, creationflags=CREATE_NO_WINDOW,
    )  # fmt: skip


# ---------------------------------------------------------------------- the runs
def control_run(ffmpeg: Path, work: Path, list_consoles: Callable[[], list[Window]]) -> Run:
    """pythonw has no console, so the console program it starts gets a window of its own."""
    run = Run("control: pythonw starts ffmpeg.exe with no flags", expect_console=True)
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if not pythonw.is_file():
        run.problems.append(f"{pythonw} not found; run this script with a python.exe that has one")
        return run
    # About one second of real-time decoding, so the window has time to show.
    script = "import subprocess, sys; subprocess.run(sys.argv[1:])"
    argv = [
        str(pythonw), "-c", script, str(ffmpeg), "-hide_banner", "-nostdin", "-re",
        "-f", "lavfi", "-i", "testsrc=duration=1:size=64x64:rate=10", "-f", "null", "-",
    ]  # fmt: skip
    watch(run, argv, list_consoles, cwd=work)
    if not run.seen:
        run.notes.append(
            "the watcher saw nothing, so it can't vouch for the other runs; if Windows "
            "Terminal opens consoles as tabs in an open window, close its windows and re-run"
        )
    return run


def self_test_run(app: Path, work: Path, list_consoles: Callable[[], list[Window]]) -> Run:
    run = Run("ClipperPro.exe --self-test", expect_console=False)
    log = work / "self-test.log"
    with log.open("wb") as out:
        watch(
            run, [str(app / EXE_NAME), "--self-test"], list_consoles,
            cwd=work, env=clean_env(), stdin=subprocess.DEVNULL, stdout=out, stderr=out,
        )  # fmt: skip
    output = log.read_text("utf-8", "replace").strip()
    if run.exit_code != 0:
        run.problems.append(f"the self-test failed with exit code {run.exit_code}")
        run.notes.extend(output.splitlines()[-20:])
    elif str(app / "ffmpeg") not in output:
        run.problems.append("the self-test did not use the bundled FFmpeg")
    return run


def gui_run(
    app: Path,
    sample: Path,
    work: Path,
    seconds: float,
    list_consoles: Callable[[], list[Window]],
) -> Run:
    """The GUI from a portable copy (settings.ini next to the exe, ADR 0008)."""
    run = Run(
        f"GUI opening a video, thumbnails on, killed after {seconds:g} s", expect_console=False
    )
    portable = work / "ClipperPro portable"
    shutil.copytree(app, portable, ignore=shutil.ignore_patterns("settings.ini", "cache", "logs"))
    # QSettings keeps keys without a group under [General].
    (portable / "settings.ini").write_text("[General]\nthumbnails=true\n", encoding="utf-8")
    user_files = user_data_snapshot()
    watch(
        run, [str(portable / EXE_NAME), str(sample)], list_consoles, kill_after=seconds,
        cwd=work, env=clean_env(), stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    if run.problems:  # it didn't stay open: most likely an open window took the file
        run.problems.append("close every Clipper Pro window and run the check again")
    thumbnails = count_files(portable / "cache" / "thumbnails")
    keyframes = count_files(portable / "cache" / "keyframes")
    run.notes.append(f"cached by the copy: {thumbnails} thumbnail(s), {keyframes} keyframe list(s)")
    if thumbnails == 0:
        run.problems.append("no thumbnails were made, so their FFmpeg runs weren't covered")
    if user_data_snapshot() != user_files:
        run.problems.append("the user's %APPDATA% / %LOCALAPPDATA% ClipperPro files changed")
    return run


# ---------------------------------------------------------------------- helpers
def clean_env() -> dict[str, str]:
    """The environment without CLIPPER_FFMPEG_DIR, so the bundled FFmpeg is used."""
    return {k: v for k, v in os.environ.items() if k != "CLIPPER_FFMPEG_DIR"}


def make_sample(ffmpeg: Path, target: Path) -> None:
    """A 10-second H.264 video with a keyframe every second."""
    subprocess.run(
        [
            str(ffmpeg), "-hide_banner", "-nostdin", "-v", "error", "-y",
            "-f", "lavfi", "-i", "testsrc2=duration=10:size=640x360:rate=25",
            "-c:v", "libx264", "-g", "25", "-pix_fmt", "yuv420p", str(target),
        ],
        check=True, capture_output=True, creationflags=CREATE_NO_WINDOW,
    )  # fmt: skip


def count_files(folder: Path) -> int:
    return sum(1 for p in folder.rglob("*") if p.is_file()) if folder.is_dir() else 0


def user_data_snapshot() -> dict[str, tuple[int, int]]:
    """{path: (size, mtime)} of the installed app's settings and logs."""
    files = [Path(os.environ.get("APPDATA", "")) / "ClipperPro" / "settings.ini"]
    logs = Path(os.environ.get("LOCALAPPDATA", "")) / "ClipperPro" / "logs"
    if logs.is_dir():
        files.extend(logs.iterdir())
    return {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for p in files if p.is_file()}


def clipper_is_running() -> bool:
    out = subprocess.run(
        ["tasklist", "/FI", f"IMAGENAME eq {EXE_NAME}", "/NH"],
        capture_output=True, text=True, creationflags=CREATE_NO_WINDOW,
    ).stdout  # fmt: skip
    return EXE_NAME.lower() in out.lower()


def remove(folder: Path) -> None:
    """Delete the temp folder; killed FFmpeg runs may hold a file open for a moment."""
    for _ in range(10):
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return
        time.sleep(1)
    print(f"Could not remove {folder}; delete it by hand.", file=sys.stderr)


def report(run: Run) -> None:
    verdict = "PASS" if run.passed else "FAIL"
    expected = "a console window" if run.expect_console else "no console window"
    print(f"\n[{verdict}] {run.name}")
    print(f"   expected {expected}; saw {len(run.seen)}")
    if run.polls:
        print(
            f"   exit code {run.exit_code}, {run.seconds:.1f} s, {run.polls} polls "
            f"(every {1000 * run.seconds / run.polls:.1f} ms on average)"
        )
    for at, w in run.seen:
        print(f"   at {at:.3f} s: hwnd={w.hwnd} class={w.cls} pid={w.pid} title={w.title!r}")
    for problem in run.problems:
        print(f"   problem: {problem}")
    for note in run.notes:
        print(f"   {note}")


def main() -> int:
    if sys.platform != "win32":
        sys.exit("A8 is about Windows console windows; run this check on Windows.")
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument(
        "build", nargs="?", type=Path, default=DEFAULT_BUILD, help="the folder build to check"
    )
    parser.add_argument(
        "--gui-seconds", type=float, default=12.0, help="how long the GUI runs before the kill"
    )
    args = parser.parse_args()

    app: Path = args.build.resolve()
    ffmpeg = app / "ffmpeg" / "ffmpeg.exe"
    for needed in (app / EXE_NAME, ffmpeg):
        if not needed.is_file():
            sys.exit(f"{needed} is missing; build first with scripts/build_windows.py")
    if clipper_is_running():
        sys.exit(f"{EXE_NAME} is running; close it first, or the GUI run hands its file over")

    list_consoles = console_lister()
    work = Path(tempfile.mkdtemp(prefix="clipper-a8-"))
    try:
        sample = work / "sample.mp4"
        print(f"Making a sample video in {work}", flush=True)
        make_sample(ffmpeg, sample)
        print("Run 1 of 3: control", flush=True)
        runs = [control_run(ffmpeg, work, list_consoles)]
        print("Run 2 of 3: --self-test", flush=True)
        runs.append(self_test_run(app, work, list_consoles))
        print("Run 3 of 3: the GUI (its window opens and is killed)", flush=True)
        runs.append(gui_run(app, sample, work, args.gui_seconds, list_consoles))
    finally:
        remove(work)

    for run in runs:
        report(run)
    ok = all(run.passed for run in runs)
    print("\nA8: " + ("PASS, no console window flashed" if ok else "FAIL (see above)"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
