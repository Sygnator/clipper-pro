"""scripts/check_tag.py: the release workflow's check that the tag matches pyproject.toml."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("check_tag", ROOT / "scripts" / "check_tag.py")
assert _spec is not None and _spec.loader is not None
check_tag = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_tag)


def test_a_matching_release_tag_is_not_a_prerelease() -> None:
    assert check_tag.check("v1.3.0", Version("1.3.0")) is False


def test_a_beta_tag_matches_its_pep_440_spelling() -> None:
    assert check_tag.check("v1.1.0-beta.1", Version("1.1.0b1")) is True


@pytest.mark.parametrize("tag", ["v1.3.1", "v1.3.0-rc.1", "latest"])
def test_another_version_or_no_version_is_refused(tag: str) -> None:
    with pytest.raises(ValueError):
        check_tag.check(tag, Version("1.3.0"))


def test_main_prints_the_output_line_for_the_projects_own_version(capsys) -> None:
    tag = f"v{check_tag.project_version()}"
    assert check_tag.main([tag]) == 0
    assert capsys.readouterr().out.strip() in ("prerelease=true", "prerelease=false")


def test_main_fails_on_a_mismatch(capsys) -> None:
    assert check_tag.main(["v0.0.1"]) == 1
    assert "does not match" in capsys.readouterr().err
