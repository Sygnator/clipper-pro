from __future__ import annotations

import os
import sys

import pytest

from tests.support import phase

# Qt must never need a display: CI runners are headless and tests must not steal focus.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addini("clipper_phase", "delivery phase the suite enforces (0-6 or 'all')", default="0")
    parser.addoption(
        "--phase",
        action="store",
        default=None,
        help="delivery phase to enforce (0-6 or 'all'); overrides CLIPPER_PHASE and the ini value",
    )


def pytest_configure(config: pytest.Config) -> None:
    phase.configure(config)


def pytest_report_header(config: pytest.Config) -> str:
    return f"clipper: enforcing {phase.describe(phase.current())}"


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    current = phase.current()
    for item in items:
        marker = item.get_closest_marker("phase")
        if marker is not None and marker.args[0] > current:
            item.add_marker(
                pytest.mark.skip(
                    reason=(
                        f"belongs to phase {marker.args[0]}; suite is at {phase.describe(current)}"
                    )
                )
            )
        if item.get_closest_marker("windows") is not None and sys.platform != "win32":
            item.add_marker(pytest.mark.skip(reason="Windows only"))
