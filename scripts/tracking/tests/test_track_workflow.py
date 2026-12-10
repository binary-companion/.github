"""The issue-event caller this repository runs for itself.

It must stay the documented caller: issue events only, the automatic read-only token, the `tracking`
environment (default branch only) for the App key, and the track action pinned to one audited commit of
binary-companion/.github. It must never remove or archive an existing board card.
"""

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / ".github" / "workflows" / "track.yml"
TEMPLATE = ROOT / "docs" / "track-caller.yml"
PIN = "00af5758a4b89a1c08088890d2fd549e24f8516e"


def load(path: Path) -> dict:
    return yaml.safe_load(path.read_text())


def triggers(data: dict) -> dict:
    """The `on:` block. PyYAML reads the YAML 1.1 key `on` as boolean True."""
    return data["on"] if "on" in data else data[True]


def track_job() -> dict:
    jobs = load(WORKFLOW)["jobs"]
    assert list(jobs) == ["track"]
    return jobs["track"]


def test_workflow_runs_only_on_issue_events():
    t = triggers(load(WORKFLOW))
    assert list(t) == ["issues"]
    assert sorted(t["issues"]["types"]) == ["closed", "opened", "reopened"]


def test_workflow_uses_the_read_only_token_and_tracking_environment():
    data = load(WORKFLOW)
    assert data["permissions"] == {"contents": "read"}
    assert "permissions" not in track_job()
    assert track_job()["environment"] == "tracking"


def test_workflow_pins_the_audited_central_action():
    steps = track_job()["steps"]
    assert len(steps) == 1
    assert steps[0]["uses"] == f"binary-companion/.github/.github/actions/track@{PIN}"
    assert steps[0]["with"] == {
        "app-id": "${{ vars.APP_ID }}",
        "private-key": "${{ secrets.APP_PRIVATE_KEY }}",
    }


def test_workflow_keeps_every_line_of_the_documented_caller_template():
    template = TEMPLATE.read_text()
    workflow = WORKFLOW.read_text()
    for line in (
        "    types: [opened, closed, reopened]",
        "  contents: read",
        "    environment: tracking",
        "      - uses: binary-companion/.github/.github/actions/track@PIN # main",
        "          app-id: ${{ vars.APP_ID }}",
        "          private-key: ${{ secrets.APP_PRIVATE_KEY }}",
    ):
        assert line in template, f"template lost: {line}"
    for line in (
        "    types: [opened, closed, reopened]",
        "  contents: read",
        "    environment: tracking",
        "          app-id: ${{ vars.APP_ID }}",
        "          private-key: ${{ secrets.APP_PRIVATE_KEY }}",
    ):
        assert line in workflow, f"workflow missing: {line}"


def test_tracking_code_never_removes_or_archives_an_existing_card():
    code = "".join(
        (ROOT / path).read_text()
        for path in (".github/actions/track/action.yml", "scripts/tracking/gh_api.py", "scripts/tracking/cli.py")
    )
    for forbidden in ("deleteProjectV2Item", "archiveProjectV2Item", "removeProjectV2Item"):
        assert forbidden not in code
