"""The Player seam: ``QtPlayer`` in the app, ``FakePlayer`` in the UI tests.

A libmpv adapter can be added later without touching the UI (REBUILD_PLAN §3.3).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

from PySide6.QtWidgets import QWidget

# A Qt signal attribute. PySide6's stubs type class-level signals as `Signal` and don't
# apply its descriptor when matching protocols, so protocols can't say `SignalInstance`.
SignalAttr = Any


class Player(Protocol):
    position_changed: SignalAttr  # (seconds: float)
    duration_changed: SignalAttr  # (seconds: float)
    playing_changed: SignalAttr  # (playing: bool)
    error: SignalAttr  # (message: str)

    @property
    def position(self) -> float: ...

    @property
    def playing(self) -> bool: ...

    def widget(self) -> QWidget: ...

    def load(self, path: Path) -> None: ...

    def play(self) -> None: ...

    def pause(self) -> None: ...

    def unload(self) -> None:
        """Stop and release the file, so it can be moved or deleted."""
        ...

    def seek(self, seconds: float) -> None: ...

    def step_frame(self, frames: int) -> None: ...
