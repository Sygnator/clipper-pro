"""Phase gating: the suite grows with the delivery phases in REBUILD_PLAN.md.

Every test belongs to a phase. Tests for the configured phase and earlier ones must
pass; tests for later phases are skipped with a reason that names the phase. A module
whose code under test does not exist yet uses ``require()`` instead of a top-level
import, so it is skipped (not errored) until its phase starts, and errors loudly once
the phase is active and the module is still missing.
"""

from __future__ import annotations

import importlib
import os
from types import ModuleType

import pytest

ALL_PHASES = 99
_current: int | None = None


def parse_phase(value: str) -> int:
    value = value.strip().lower()
    if value == "all":
        return ALL_PHASES
    phase = int(value)
    if phase < 0:
        raise ValueError(f"phase must be >= 0, got {phase}")
    return phase


def configure(config: pytest.Config) -> None:
    global _current
    raw = (
        config.getoption("--phase")
        or os.environ.get("CLIPPER_PHASE")
        or config.getini("clipper_phase")
    )
    _current = parse_phase(str(raw or "0"))


def current() -> int:
    if _current is None:
        raise RuntimeError("phase gating used before pytest_configure ran")
    return _current


def describe(phase: int) -> str:
    return "all phases" if phase == ALL_PHASES else f"phase {phase}"


def require(module: str, phase: int) -> ModuleType:
    """Import ``module`` for a test module that belongs to ``phase``.

    Skips the whole test module while ``phase`` is in the future.
    """
    if phase > current():
        pytest.skip(
            f"needs {module} (phase {phase}); suite is at {describe(current())}",
            allow_module_level=True,
        )
    return importlib.import_module(module)
