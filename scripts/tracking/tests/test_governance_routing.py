"""This repository's own tracking config: governance issues route to the Repository Governance project.

The resolver matches a project ref by organization and title, never by project number, so a config that
named the board by number would fail at runtime. These tests pin the checked-in config to that shape.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gh_api  # noqa: E402
from gh_api import GH  # noqa: E402
from logic import parse_tracking  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
GOVERNANCE = "binary-companion/Repository Governance"

# Project 4 ("Repository Governance") alongside another organization project, in the shape the GraphQL
# projectsV2 query returns.
PROJECTS = [
    {"id": "P_GOV", "title": "Repository Governance", "field": None},
    {"id": "P_TT", "title": "Timetug", "field": None},
]


@pytest.fixture
def api(monkeypatch):
    """A GH that resolves projects from PROJECTS without touching the network."""
    monkeypatch.setattr(gh_api, "_gql", lambda query, **variables: {"organization": {"projectsV2": {"nodes": PROJECTS}}})
    return GH(org="binary-companion")


def test_repo_tracking_config_lists_only_the_governance_project():
    text = (ROOT / ".github" / "tracking.yml").read_text()
    assert parse_tracking(text) == [GOVERNANCE]


def test_configured_project_resolves_by_organization_and_title(api):
    assert api.resolve_project(GOVERNANCE).id == "P_GOV"


def test_configured_project_does_not_resolve_by_number(api):
    with pytest.raises(KeyError):
        api.resolve_project("binary-companion/4")


def test_project_title_match_ignores_case(api):
    assert api.resolve_project(GOVERNANCE.lower()).id == "P_GOV"


def test_unrelated_projects_still_resolve(api):
    assert api.resolve_project("binary-companion/timetug").id == "P_TT"
