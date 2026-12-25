"""The automatic retry must keep covering the workflows that gate update PRs."""

from __future__ import annotations

from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[3] / ".github" / "workflows"


def _load(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text())


def test_retry_covers_every_gating_workflow() -> None:
    """GitHub matches these by name, so a renamed workflow would silently drop out."""
    # YAML 1.1 reads the ``on`` key as True.
    covered = _load("retry-failed-runs.yml")[True]["workflow_run"]["workflows"]
    gating = (
        "e2e-component.yml",
        "pr.yml",
        "release.yml",
        "release-notes.yml",
        "renovate.yml",
        "validate.yml",
    )
    assert sorted(covered) == sorted(_load(name)["name"] for name in gating)


def test_retry_stops_after_the_third_attempt() -> None:
    """Without the limit a real failure would re-run forever."""
    condition = _load("retry-failed-runs.yml")["jobs"]["retry"]["if"]
    assert "github.event.workflow_run.run_attempt < 3 &&" in condition
