"""The Cut queue: several planned cuts of one Source, each to its own file (ADR 0012).

Pure and immutable: every change returns a new CutQueue, which the Session stores
and compares to decide whether to notify.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path

_FORBIDDEN = set('<>:"/\\|?*')
_RESERVED = (
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


class QueuedCutState(Enum):
    PENDING = "pending"
    DONE = "done"
    FAILED = "failed"


@dataclass(frozen=True)
class QueuedCut:
    number: int  # given once on Add, never reused for this Source
    start: float
    end: float
    name: str  # the file name with its extension, no folder
    state: QueuedCutState = QueuedCutState.PENDING
    saved: Path | None = None  # the file written; set only when DONE
    error: str = ""  # FFmpeg's last lines; set only when FAILED


def queued_cut_name(number: int, source: Path) -> str:
    return f"clip_{number:02d}_{source.name}"


def default_subfolder(source: Path) -> str:
    return f"{source.stem}_clips"


def is_usable_file_name(text: str) -> bool:
    """True for a stem or folder name that is safe on Windows (and so everywhere)."""
    if not text or text != text.strip() or text.endswith("."):
        return False
    if any(ch in _FORBIDDEN or ch < " " for ch in text):
        return False
    return text.split(".")[0].upper() not in _RESERVED


@dataclass(frozen=True)
class CutQueue:
    cuts: tuple[QueuedCut, ...] = ()
    folder: Path | None = None  # None: follow the Output field's folder
    next_number: int = 1

    def ordered(self) -> tuple[QueuedCut, ...]:
        return tuple(sorted(self.cuts, key=lambda c: (c.start, c.number)))

    def pending(self) -> tuple[QueuedCut, ...]:
        """Cuts still to do, in start order. A failed cut is tried again."""
        return tuple(c for c in self.ordered() if c.state is not QueuedCutState.DONE)

    def get(self, number: int) -> QueuedCut:
        for cut in self.cuts:
            if cut.number == number:
                return cut
        raise KeyError(number)

    def added(self, start: float, end: float, source: Path) -> CutQueue:
        cut = QueuedCut(self.next_number, start, end, queued_cut_name(self.next_number, source))
        return replace(self, cuts=(*self.cuts, cut), next_number=self.next_number + 1)

    def removed(self, number: int) -> CutQueue:
        self.get(number)
        return replace(self, cuts=tuple(c for c in self.cuts if c.number != number))

    def renamed(self, number: int, stem: str, suffix: str) -> CutQueue:
        if not is_usable_file_name(stem):
            raise ValueError(f"unusable file name: {stem!r}")
        return self._changed(number, name=stem + suffix, **_RESET)

    def reranged(self, number: int, start: float, end: float) -> CutQueue:
        return self._changed(number, start=start, end=end, **_RESET)

    def marked(
        self,
        number: int,
        state: QueuedCutState,
        saved: Path | None = None,
        error: str = "",
    ) -> CutQueue:
        return self._changed(number, state=state, saved=saved, error=error)

    def with_folder(self, folder: Path | None) -> CutQueue:
        return replace(self, folder=folder)

    def _changed(self, number: int, **fields: object) -> CutQueue:
        self.get(number)
        return replace(
            self, cuts=tuple(replace(c, **fields) if c.number == number else c for c in self.cuts)
        )


_RESET: dict[str, object] = {"state": QueuedCutState.PENDING, "saved": None, "error": ""}
