"""Test adapters for the seams in TEST_PLAN.md §4: Player, cut runner, prober, keyframer,
thumbnails, dialogs, update feed, registry.

Each fake implements the same interface as the production adapter and records what
the code under test asked of it, so UI tests never launch processes or modal dialogs.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QWidget


class FakePlayer(QObject):
    position_changed = Signal(float)
    duration_changed = Signal(float)
    playing_changed = Signal(bool)
    error = Signal(str)

    def __init__(self, fps: float = 25.0) -> None:
        super().__init__()
        self.fps = fps
        self.loaded: list[Path] = []
        self.seeks: list[float] = []
        self.steps: list[int] = []
        self.unloads = 0
        self.position = 0.0
        self.playing = False
        self._widget = QWidget()

    def widget(self) -> QWidget:
        return self._widget

    def load(self, path: Path) -> None:
        self.loaded.append(Path(path))
        self.position = 0.0

    def unload(self) -> None:
        self.unloads += 1
        self.position = 0.0
        self.playing = False

    def play(self) -> None:
        self.playing = True
        self.playing_changed.emit(True)

    def pause(self) -> None:
        self.playing = False
        self.playing_changed.emit(False)

    def seek(self, seconds: float) -> None:
        self.seeks.append(seconds)
        self.move_to(seconds)

    def step_frame(self, frames: int) -> None:
        self.steps.append(frames)
        self.move_to(self.position + frames / self.fps)

    def move_to(self, seconds: float) -> None:
        """Test helper: pretend playback reached ``seconds``."""
        self.position = seconds
        self.position_changed.emit(seconds)


class FakeRunner(QObject):
    progress = Signal(float)
    finished = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.jobs: list[Any] = []
        self.cancel_calls = 0
        self._running = False

    def start(self, job: Any) -> None:
        if self._running:
            raise RuntimeError("already running")
        self.jobs.append(job)
        self._running = True

    def cancel(self) -> None:
        self.cancel_calls += 1

    def is_running(self) -> bool:
        return self._running

    def finish(self, result: Any) -> None:
        """Test helper: end the current job with ``result`` (a CutResult)."""
        self._running = False
        self.finished.emit(result)


class FakeProber:
    """Callable with the prober signature ``(path, on_success, on_failure) -> None``.

    Like the real prober it never answers inside the call. With ``auto`` set it answers
    from the event loop; otherwise the test answers later with ``succeed()`` or ``fail()``.
    """

    def __init__(self, auto: Any = None) -> None:
        self.auto = auto
        self.calls: list[Path] = []
        self._pending: list[tuple[Callable[[Any], None], Callable[[Any], None]]] = []
        self._scheduled = 0

    def __call__(
        self, path: Path, on_success: Callable[[Any], None], on_failure: Callable[[Any], None]
    ) -> None:
        self.calls.append(Path(path))
        if self.auto is None:
            self._pending.append((on_success, on_failure))
            return
        answer = self.auto
        self._scheduled += 1

        def deliver() -> None:
            self._scheduled -= 1
            on_success(answer)

        QTimer.singleShot(0, deliver)

    @property
    def answering(self) -> bool:
        """An automatic answer is scheduled and has not been delivered yet."""
        return self._scheduled > 0

    def succeed(self, media: Any) -> None:
        on_success, _ = self._pending.pop(0)
        on_success(media)

    def fail(self, error: Any) -> None:
        _, on_failure = self._pending.pop(0)
        on_failure(error)


class FakeKeyframer(FakeProber):
    """The ``keyframer(path, on_success, on_failure)`` seam. Answer with ``succeed(keyframes)``."""

    def __init__(self, auto: Any = None) -> None:
        super().__init__(auto)
        self.cancel_calls = 0

    def cancel(self) -> None:
        self.cancel_calls += 1


class FakeTrash:
    """The ``trash(path) -> bool`` seam. Answers from ``answers`` in order, then True."""

    def __init__(self) -> None:
        self.calls: list[Path] = []
        self.answers: list[bool] = []

    def __call__(self, path: Path) -> bool:
        self.calls.append(Path(path))
        return self.answers.pop(0) if self.answers else True


class FakeWaveform(QObject):
    """Records waveform requests; the test delivers peaks with ``deliver``."""

    waveform_changed = Signal(object, object)

    def __init__(self) -> None:
        super().__init__()
        self.requests: list[Path] = []
        self.cancel_all_calls = 0

    def request(self, source: Path) -> None:
        self.requests.append(Path(source))

    def cancel_all(self) -> None:
        self.cancel_all_calls += 1

    def deliver(self, source: Path, peaks: bytes, complete: bool = True) -> None:
        """Test helper: answer with these peaks (0-255, 100 per second)."""
        from clipper.core.ffmpeg.waveform import Waveform  # late: before its phase it's absent

        self.waveform_changed.emit(source, Waveform(peaks, max(peaks, default=0), complete))


class FakeThumbnails(QObject):
    """Records thumbnail requests; the test delivers images with ``deliver``."""

    thumbnail_ready = Signal(float, QImage)

    def __init__(self) -> None:
        super().__init__()
        self.requests: list[tuple[Path, float, int]] = []
        self.cancel_pending_calls = 0
        self.cancel_all_calls = 0

    def request(self, source: Path, t: float, height: int) -> None:
        self.requests.append((Path(source), t, height))

    def cancel_pending(self) -> None:
        self.cancel_pending_calls += 1

    def cancel_all(self) -> None:
        self.cancel_all_calls += 1

    def deliver(self, t: float, image: QImage | None = None) -> None:
        """Test helper: answer one request with ``image`` (a plain 4:3 tile by default)."""
        if image is None:
            image = QImage(64, 48, QImage.Format.Format_RGB32)
            image.fill(0x336699)
        self.thumbnail_ready.emit(t, image)


class FakeDialogs:
    def __init__(self) -> None:
        self.errors: list[tuple[str, str, str]] = []
        self.overwrite_prompts: list[Path] = []
        self.overwrite_answer = True
        self.quit_prompts = 0
        self.quit_answer = True
        self.next_source: Path | None = None
        self.next_output: Path | None = None
        self.output_suggestions: list[Path] = []
        self.overwrite_all_prompts: list[list[Path]] = []
        self.overwrite_all_answer = True
        self.discard_prompts: list[int] = []
        self.discard_answer = True
        self.next_folder: Path | None = None
        self.folder_suggestions: list[Path] = []

    def error(self, title: str, text: str, details: str = "") -> None:
        self.errors.append((title, text, details))

    def confirm_overwrite(self, path: Path) -> bool:
        self.overwrite_prompts.append(Path(path))
        return self.overwrite_answer

    def confirm_quit_during_cut(self) -> bool:
        self.quit_prompts += 1
        return self.quit_answer

    def choose_source(self) -> Path | None:
        return self.next_source

    def choose_output(self, suggested: Path) -> Path | None:
        self.output_suggestions.append(Path(suggested))
        return self.next_output

    def confirm_overwrite_all(self, paths: Sequence[Path]) -> bool:
        self.overwrite_all_prompts.append([Path(p) for p in paths])
        return self.overwrite_all_answer

    def confirm_discard_queue(self, count: int) -> bool:
        self.discard_prompts.append(count)
        return self.discard_answer

    def choose_folder(self, suggested: Path) -> Path | None:
        self.folder_suggestions.append(Path(suggested))
        return self.next_folder


class MemoryRegistry:
    """In-memory stand-in for HKEY_CURRENT_USER: {key: {value_name: value}}.

    Keys are case-insensitive like the real registry; ``delete_tree`` removes subkeys.
    """

    def __init__(self) -> None:
        self.keys: dict[str, dict[str, str]] = {}

    @staticmethod
    def _norm(key: str) -> str:
        return key.strip("\\").lower()

    def get_value(self, key: str, name: str) -> str | None:
        return self.keys.get(self._norm(key), {}).get(name)

    def set_value(self, key: str, name: str, value: str) -> None:
        self.keys.setdefault(self._norm(key), {})[name] = value

    def delete_tree(self, key: str) -> None:
        prefix = self._norm(key)
        for k in [k for k in self.keys if k == prefix or k.startswith(prefix + "\\")]:
            del self.keys[k]

    def keys_containing(self, fragment: str) -> Sequence[str]:
        return [k for k in self.keys if fragment.lower() in k]


class FakeReleaseFeed:
    """Records each fetch; ``answer`` delivers one result to everything waiting."""

    def __init__(self) -> None:
        self.waiting: list[Callable[[Any], None]] = []
        self.fetches = 0

    def fetch(self, on_done: Callable[[Any], None]) -> None:
        self.fetches += 1
        self.waiting.append(on_done)

    def answer(self, release: Any) -> None:
        waiting, self.waiting = self.waiting, []
        for on_done in waiting:
            on_done(release)


class FakeUpdateDialogs:
    def __init__(self, open_page: bool = False) -> None:
        self.open_page = open_page
        self.shown: list[tuple[str, ...]] = []

    def up_to_date(self, running: str) -> None:
        self.shown.append(("up_to_date", running))

    def failed(self) -> None:
        self.shown.append(("failed",))

    def available(self, version: str, running: str) -> bool:
        self.shown.append(("available", version, running))
        return self.open_page
