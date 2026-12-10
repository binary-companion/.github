import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from logic import parse_tracking, projects_to_add, rollup_status, run_is_red  # noqa: E402

TT = "binary-companion/timetug"
LIB = "binary-companion/libraries"


def test_parse_tracking_reads_projects():
    assert parse_tracking(f"projects: [{LIB}]") == [LIB]


def test_parse_tracking_several_projects():
    assert parse_tracking(f"projects: [{TT}, {LIB}]") == [TT, LIB]


def test_parse_tracking_empty_missing_key_or_malformed_means_untracked():
    assert parse_tracking("") == []
    assert parse_tracking("other: 1") == []
    assert parse_tracking("::: not yaml [") == []
    assert parse_tracking("projects: not-a-list") == []
    assert parse_tracking("projects: [1, null]") == []


def test_projects_to_add_adds_those_not_joined():
    assert projects_to_add([TT, LIB], {TT}) == [LIB]


def test_projects_to_add_nothing_when_already_in_all():
    assert projects_to_add([TT], {TT, LIB}) == []


def test_projects_to_add_empty_list_means_untracked():
    assert projects_to_add([], set()) == []


def test_rollup_no_children_is_no_change():
    assert rollup_status([]) is None


def test_rollup_any_in_progress_is_in_progress():
    assert rollup_status(["In progress", "Backlog"]) == "In progress"


def test_rollup_done_and_in_review_is_in_review():
    assert rollup_status(["In review", "Done"]) == "In review"


def test_rollup_all_in_review_is_in_review():
    assert rollup_status(["In review", "In review"]) == "In review"


def test_rollup_in_review_with_unstarted_child_is_in_progress():
    assert rollup_status(["In review", "Backlog"]) == "In progress"
    assert rollup_status(["In review", "Ready"]) == "In progress"


def test_rollup_all_done_is_done():
    assert rollup_status(["Done", "Done"]) == "Done"


def test_rollup_done_with_in_progress_is_in_progress():
    assert rollup_status(["Done", "In progress"]) == "In progress"


def test_rollup_done_with_unstarted_child_is_in_progress():
    assert rollup_status(["Done", "Backlog"]) == "In progress"
    assert rollup_status(["Done", "Ready"]) == "In progress"


def test_rollup_no_started_child_is_no_change():
    assert rollup_status(["Backlog", "Ready"]) is None
    assert rollup_status([None, None], closed=[False, False]) is None
    assert rollup_status([None, "Backlog"], closed=[False, False]) is None


def test_rollup_untracked_child_counts_by_issue_state():
    assert rollup_status([None, "Done"], closed=[True, False]) == "Done"
    assert rollup_status([None, "Done"], closed=[False, False]) == "In progress"


def test_rollup_untracked_closed_child_among_started_children_still_rolls_up():
    """An untracked child that is closed counts as Done; one still open keeps the parent started."""
    assert rollup_status([None, "In review"], closed=[True, False]) == "In review"
    assert rollup_status([None, "In progress"], closed=[False, False]) == "In progress"


def test_rollup_224_mixed_started_and_unstarted_children_is_in_progress():
    """The observed bug: one Done, one In review, the rest Ready left the parent Ready."""
    assert rollup_status(["Done", "In review", "Ready", "Backlog"]) == "In progress"
    assert rollup_status(["Done", "Ready"]) == "In progress"


def test_rollup_archived_child_still_counts_as_done():
    assert rollup_status(["Done", "Done"]) == "Done"


def test_a_run_with_a_failed_job_is_red():
    assert run_is_red(["success", "failure", "cancelled"]) is True
    assert run_is_red(["timed_out"]) is True


def test_a_run_whose_jobs_only_passed_or_were_cancelled_or_skipped_is_not_red():
    assert run_is_red(["success", "cancelled"]) is False
    assert run_is_red(["cancelled", "skipped", None]) is False


def test_a_run_with_no_jobs_is_not_red():
    assert run_is_red([]) is False
