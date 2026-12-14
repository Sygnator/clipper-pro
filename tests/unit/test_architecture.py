"""Dependency rules from REBUILD_PLAN.md §3.2, checked statically on src/clipper.

They hold vacuously before the code exists, and keep holding as it grows.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src" / "clipper"

PURE = {
    "clipper/core/timecode.py",
    "clipper/core/session.py",
    "clipper/core/queue.py",
    "clipper/core/queue_run.py",
    "clipper/core/opening.py",
    "clipper/core/updates.py",
    "clipper/core/ffmpeg/jobs.py",
    "clipper/core/ffmpeg/progress.py",
}
FORBIDDEN_EVERYWHERE = {"tkinter", "subprocess", "threading", "multiprocessing", "concurrent"}


def modules() -> list[tuple[str, set[str]]]:
    result = []
    for path in sorted(SRC.rglob("*.py")):
        rel = path.relative_to(SRC.parent).as_posix()
        imports: set[str] = set()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
            if isinstance(node, ast.Import):
                imports.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                imports.add(node.module)
                imports.update(f"{node.module}.{alias.name}" for alias in node.names)
        result.append((rel, imports))
    return result


def violations(rule) -> list[str]:
    return [
        f"{rel}: {name}"
        for rel, imports in modules()
        for name in sorted(imports)
        if rule(rel, name)
    ]


def top(name: str) -> str:
    return name.split(".")[0]


@pytest.mark.req("N1", "A7")
def test_no_threads_subprocess_or_tkinter() -> None:
    """All external processes go through QProcess (ADR 0004); Tk is gone."""
    assert violations(lambda rel, name: top(name) in FORBIDDEN_EVERYWHERE) == []


@pytest.mark.req("N1")
def test_pure_modules_import_no_qt() -> None:
    assert violations(lambda rel, name: rel in PURE and top(name) == "PySide6") == []


QT_ALLOWED_IN_CORE = ("PySide6", "PySide6.QtCore")
# Thumbnails are decoded images; QImage is a plain data class (no widgets, no display needed).
QT_EXCEPTIONS = {"clipper/core/ffmpeg/thumbnails.py": ("PySide6.QtGui", "PySide6.QtGui.QImage")}


@pytest.mark.req("N1")
def test_core_uses_only_qtcore_and_never_ui_or_player() -> None:
    def rule(rel: str, name: str) -> bool:
        if not rel.startswith("clipper/core/"):
            return False
        if name.startswith(("clipper.ui", "clipper.player", "clipper.platform")):
            return True
        if (
            top(name) != "PySide6"
            or name in QT_ALLOWED_IN_CORE
            or name.startswith("PySide6.QtCore.")
        ):
            return False
        return name not in QT_EXCEPTIONS.get(rel, ())

    assert violations(rule) == []


@pytest.mark.req("N1")
def test_player_does_not_reach_into_ffmpeg_or_ui() -> None:
    assert (
        violations(
            lambda rel, name: (
                rel.startswith("clipper/player/")
                and name.startswith(("clipper.core.ffmpeg", "clipper.ui"))
            )
        )
        == []
    )


@pytest.mark.req("N1")
def test_platform_does_not_import_ui() -> None:
    assert (
        violations(
            lambda rel, name: rel.startswith("clipper/platform/") and name.startswith("clipper.ui")
        )
        == []
    )
