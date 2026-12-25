"""Tests for Renovate's automatic ESPHome release-version update."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("package", ["fastmcp-slim", "home-assistant/core"])
def test_manifest_changing_update_runs_allowed_version_bump(package: str) -> None:
    """Both updates regenerate the manifest, so both must produce a releaseable PR."""
    renovate = json.loads((ROOT / "renovate.json").read_text())
    workflow = (ROOT / ".github" / "workflows" / "renovate.yml").read_text()
    rule = next(rule for rule in renovate["packageRules"] if package in rule["matchPackageNames"])

    commands = rule["postUpgradeTasks"]["commands"]
    assert commands == [
        "uv run --no-project --with packaging python scripts/vendor_fastmcp.py",
        "python scripts/bump_component_version.py origin/master",
    ]
    assert rule["postUpgradeTasks"]["fileFilters"] == [
        "custom_components/esphome_mcp/**",
        "pyproject.toml",
    ]

    allowed_match = re.search(
        r"RENOVATE_ALLOWED_COMMANDS:\s*>-\s*\n\s*(\[[^\n]+\])",
        workflow,
    )
    assert allowed_match is not None
    allowed_patterns = json.loads(allowed_match.group(1))
    assert all(
        any(re.fullmatch(pattern, command) for pattern in allowed_patterns) for command in commands
    )
