"""Every automated requirement in TEST_PLAN.md is covered by at least one test, and
every ID a test claims exists. Phase 0: holds from day one."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ROW = re.compile(
    r"^\|\s*(?P<id>[AFN]\d+)\s*\|(?P<rest>.*)\|\s*(?P<verified>auto|manual)\b[^|]*\|\s*$"
)


def catalogue() -> dict[str, str]:
    rows = {}
    for line in (ROOT / "TEST_PLAN.md").read_text(encoding="utf-8").splitlines():
        if m := ROW.match(line):
            assert m["id"] not in rows, f"duplicate requirement {m['id']}"
            rows[m["id"]] = m["verified"]
    return rows


def referenced() -> dict[str, set[str]]:
    """{requirement ID: {test files}} from @pytest.mark.req(...) decorators."""
    found: dict[str, set[str]] = {}
    for path in (ROOT / "tests").rglob("test_*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "req"
                and isinstance(node.func.value, ast.Attribute)
                and node.func.value.attr == "mark"
            ):
                for arg in node.args:
                    assert isinstance(arg, ast.Constant) and isinstance(arg.value, str), (
                        f"{path}: req() takes string literals"
                    )
                    found.setdefault(arg.value, set()).add(path.name)
    return found


@pytest.mark.req("N1")
def test_catalogue_is_not_empty() -> None:
    rows = catalogue()
    assert len(rows) >= 30
    assert {f"A{i}" for i in range(1, 14)} <= rows.keys()  # every REBUILD_PLAN Appendix A defect


@pytest.mark.req("N1")
def test_every_automated_requirement_has_a_test() -> None:
    covered = referenced()
    missing = sorted(
        rid for rid, how in catalogue().items() if how == "auto" and rid not in covered
    )
    assert missing == []


@pytest.mark.req("N1")
def test_tests_only_cite_known_requirements() -> None:
    unknown = {rid: files for rid, files in referenced().items() if rid not in catalogue()}
    assert unknown == {}


@pytest.mark.req("N1")
def test_manual_requirements_are_not_claimed_by_tests() -> None:
    covered = referenced()
    claimed = sorted(rid for rid, how in catalogue().items() if how == "manual" and rid in covered)
    assert claimed == []
