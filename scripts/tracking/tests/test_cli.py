import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cli import run_add, run_ci_bug, run_rollup  # noqa: E402
from model import Issue, Item, Project  # noqa: E402

TT = Project("P_TT", "binary-companion/timetug")
LIB = Project("P_LIB", "binary-companion/libraries")


class FakeAPI:
    def __init__(self, issues=(), children=None, closing=None, projects=(TT, LIB)):
        self.issues = {(i.repo, i.number): i for i in issues}
        self.children = children or {}
        self.closing = closing or {}
        self.projects = {p.ref: p for p in projects}
        self.added = []
        self.status_writes = []
        self.bugs = []
        self.tracking = {}
        self.closed_issues = []
        self.reopened_issues = []
        self.fields = []
        self.open_with_parent = {}

    def resolve_project(self, ref):
        return self.projects[ref]

    def issue(self, repo, number):
        return self.issues[(repo, number)]

    def sub_issues(self, repo, number):
        return [self.issues[k] for k in self.children.get((repo, number), [])]

    def add_to_project(self, project, issue):
        self.added.append((project.id, issue.number))
        item = Item(f"I_{project.id}_{issue.number}", project.id, "Backlog")
        issue.items.append(item)
        return item

    def set_status(self, item, status):
        self.status_writes.append((item.item_id, status))
        item.status = status

    def closing_issues(self, repo, pr):
        return self.closing.get((repo, pr), [])

    def open_children(self, repo):
        return self.open_with_parent.get(repo, [])

    def create_bug(self, repo, title, body):
        self.bugs.append((repo, title, body))
        self.issues[(repo, 99)] = Issue("N99", repo, 99)
        return 99

    def tracking_text(self, repo):
        return self.tracking.get(repo, "projects: [binary-companion/timetug]")

    def close_issue(self, issue):
        self.closed_issues.append(issue.number)
        issue.closed = True

    def reopen_issue(self, issue):
        self.reopened_issues.append(issue.number)
        issue.closed = False

    def set_issue_field(self, repo, number, field, value):
        self.fields.append((repo, number, field, value))


def issue(repo, n, status=None, project=TT, closed=False, parent=None, items=None, state_reason=None):
    its = items if items is not None else ([Item(f"I_{project.id}_{n}", project.id, status)] if status else [])
    return Issue(f"N{n}", repo, n, closed=closed, parent=parent, items=its, state_reason=state_reason)


def test_add_joins_each_listed_project_it_is_not_in():
    i = issue("o/a", 1, items=[Item("x", TT.id, "Backlog")])
    api = FakeAPI([i])
    run_add(api, "o/a", 1, "projects: [binary-companion/timetug, binary-companion/libraries]")
    assert api.added == [("P_LIB", 1)]


def test_add_untracked_repo_does_nothing():
    api = FakeAPI([issue("o/web", 1)])
    run_add(api, "o/web", 1, "")
    assert api.added == []


def test_rollup_sets_parent_from_children_in_the_parents_project():
    parent = issue("o/a", 1, "Ready")
    c1 = issue("o/a", 2, "In progress", parent=("o/a", 1))
    c2 = issue("o/a", 3, "Backlog", parent=("o/a", 1))
    api = FakeAPI([parent, c1, c2], children={("o/a", 1): [("o/a", 2), ("o/a", 3)]})
    run_rollup(api, "o/a", 2)
    assert api.status_writes == [("I_P_TT_1", "In progress")]


def test_rollup_without_parent_is_a_no_op():
    api = FakeAPI([issue("o/a", 1, "Done")])
    run_rollup(api, "o/a", 1)
    assert api.status_writes == []


def test_rollup_reads_cross_repo_child_status_from_the_parents_project():
    parent = issue("o/app", 1, "Ready")
    child = issue("o/lib", 2, parent=("o/app", 1), items=[Item("c1", LIB.id, "Done"), Item("c2", TT.id, "In review")])
    api = FakeAPI([parent, child], children={("o/app", 1): [("o/lib", 2)]})
    run_rollup(api, "o/lib", 2)
    assert api.status_writes == [("I_P_TT_1", "In review")]


def test_rollup_reads_a_child_that_is_only_in_its_own_projects():
    parent = issue("o/app", 1, "Ready")
    child = issue("o/lib", 2, parent=("o/app", 1), items=[Item("c1", LIB.id, "Done")])
    api = FakeAPI([parent, child], children={("o/app", 1): [("o/lib", 2)]})
    run_rollup(api, "o/lib", 2)
    assert api.status_writes == [("I_P_TT_1", "Done")]


def test_rollup_reopened_child_pulls_parent_out_of_done():
    parent = issue("o/a", 1, "Done", closed=True)
    c1 = issue("o/a", 2, "Done", parent=("o/a", 1))
    c2 = issue("o/a", 3, "Backlog", parent=("o/a", 1))
    api = FakeAPI([parent, c1, c2], children={("o/a", 1): [("o/a", 2), ("o/a", 3)]})
    run_rollup(api, "o/a", 3)
    assert api.status_writes == [("I_P_TT_1", "In progress")]


def test_rollup_walks_up_to_the_grandparent():
    gp = issue("o/a", 1, "Ready")
    p = issue("o/a", 2, "Ready", parent=("o/a", 1))
    c = issue("o/a", 3, "In progress", parent=("o/a", 2))
    api = FakeAPI([gp, p, c], children={("o/a", 1): [("o/a", 2)], ("o/a", 2): [("o/a", 3)]})
    run_rollup(api, "o/a", 3)
    assert api.status_writes == [("I_P_TT_2", "In progress"), ("I_P_TT_1", "In progress")]


def test_rollup_does_not_rewrite_an_unchanged_status():
    parent = issue("o/a", 1, "In progress")
    c = issue("o/a", 2, "In progress", parent=("o/a", 1))
    api = FakeAPI([parent, c], children={("o/a", 1): [("o/a", 2)]})
    run_rollup(api, "o/a", 2)
    assert api.status_writes == []


def test_ci_bug_files_a_bug_that_references_the_merge():
    api = FakeAPI([])
    run_ci_bug(api, "o/a", "abc1234", "https://example/run/1", 12)
    repo, title, body = api.bugs[0]
    assert repo == "o/a" and "abc1234" in title
    assert "#12" in body and "https://example/run/1" in body


def test_pr_check_passes_when_the_pr_closes_an_issue():
    from cli import run_pr_check
    api = FakeAPI([], closing={("o/a", 7): [("o/a", 1)]})
    assert run_pr_check(api, "o/a", 7, "Fixes #1", "someone") == (True, "")


def test_pr_check_passes_when_the_pr_mentions_no_issue():
    """A pull request that is not part of a story needs no issue."""
    from cli import run_pr_check
    api = FakeAPI([])
    assert run_pr_check(api, "o/a", 7, "Fix a typo", "someone") == (True, "")


def test_pr_check_fails_when_it_mentions_an_issue_without_a_closing_link():
    from cli import run_pr_check
    api = FakeAPI([])
    for body in ("Part of #203", "Part of binary-companion/timetug#203", "Related to #5"):
        ok, message = run_pr_check(api, "o/a", 7, body, "someone")
        assert ok is False and "Fixes #" in message and "sub-issue" in message


def test_pr_check_ignores_a_pr_number_inside_a_word_or_url_fragment():
    from cli import run_pr_check
    api = FakeAPI([])
    assert run_pr_check(api, "o/a", 7, "see abc#12def and http://x/y#3", "someone")[0] is True


def test_pr_check_exempts_bots():
    from cli import run_pr_check
    api = FakeAPI([])
    assert run_pr_check(api, "o/a", 7, "Part of #5", "dependabot[bot]")[0] is True
    assert run_pr_check(api, "o/a", 7, "Part of #5", "timetug-bot")[0] is True


class SweepAPI(FakeAPI):
    """A fake with the extra discovery calls the whole-organization sweep needs."""

    def __init__(self, repos, scans=None, open_prs=None, merged_prs=None, failures=None, bugs=(), **kw):
        super().__init__(**kw)
        self.repos = repos
        self.scans = scans or {}
        self._open_prs = open_prs or {}
        self._merged_prs = merged_prs or {}
        self.failures = failures or {}
        self.bugs_seen = set(bugs)

    def tracked_repos(self):
        return self.repos

    def scan(self, repo):
        return self.scans.get(repo, [])

    def open_prs(self, repo):
        return self._open_prs.get(repo, [])

    def merged_prs(self, repo):
        return self._merged_prs.get(repo, [])

    def latest_failure(self, repo):
        return self.failures.get(repo)

    def bug_exists(self, repo, sha):
        return (repo, sha[:7]) in self.bugs_seen


def test_sweep_all_skips_repos_without_a_tracking_list():
    from cli import run_sweep_all
    api = SweepAPI({"o/web": "", "o/a": "projects: [binary-companion/timetug]"},
                   scans={"o/web": [(1, False, False, False)], "o/a": [(2, False, False, False)]},
                   issues=[issue("o/web", 1), issue("o/a", 2)])
    run_sweep_all(api)
    assert api.added == [("P_TT", 2)]


def test_sweep_all_rolls_up_parents_of_scanned_issues():
    from cli import run_sweep_all
    parent = issue("o/a", 1, "Ready")
    child = issue("o/a", 2, "In progress", parent=("o/a", 1))
    api = SweepAPI({"o/a": "projects: [binary-companion/timetug]"},
                   scans={"o/a": [(2, False, True, False)]}, children={("o/a", 1): [("o/a", 2)]},
                   issues=[parent, child])
    run_sweep_all(api)
    assert ("I_P_TT_1", "In progress") in api.status_writes


def test_sweep_all_files_one_bug_for_a_failed_default_branch_run():
    from cli import run_sweep_all
    api = SweepAPI({"o/a": "projects: [binary-companion/timetug]"},
                   failures={"o/a": ("abcdef1234567", "https://example/run/9", 12)}, issues=[])
    run_sweep_all(api)
    assert len(api.bugs) == 1 and "abcdef1" in api.bugs[0][1]


def test_sweep_all_does_not_file_a_second_bug_for_the_same_commit():
    from cli import run_sweep_all
    api = SweepAPI({"o/a": "projects: [binary-companion/timetug]"},
                   failures={"o/a": ("abcdef1234567", "https://example/run/9", None)},
                   bugs={("o/a", "abcdef1")}, issues=[])
    run_sweep_all(api)
    assert api.bugs == []


def test_sweep_all_keeps_going_when_one_repository_fails_and_reports_it():
    from cli import run_sweep_all

    class Flaky(SweepAPI):
        def scan(self, repo):
            if repo == "o/bad":
                raise RuntimeError("boom")
            return super().scan(repo)

    api = Flaky({"o/bad": "projects: [binary-companion/timetug]", "o/a": "projects: [binary-companion/timetug]"},
                scans={"o/a": [(2, False, False, False)]}, issues=[issue("o/a", 2)])
    failures = run_sweep_all(api)
    assert api.added == [("P_TT", 2)]
    assert [repo for repo, _ in failures] == ["o/bad"]


def test_sweep_all_reports_failed_issues_but_repairs_later_issues_and_checks_ci():
    from cli import run_sweep_all

    class Flaky(SweepAPI):
        def issue(self, repo, number):
            if number == 2:
                raise RuntimeError("issue unavailable")
            return super().issue(repo, number)

        def set_status(self, item, status):
            if item.item_id == "I_P_TT_1":
                raise KeyError(status)
            super().set_status(item, status)

    api = Flaky({"o/a": "projects: [binary-companion/timetug]"},
                scans={"o/a": [(1, False, False, False), (2, False, False, False), (3, False, False, False)]},
                failures={"o/a": ("abcdef1234567", "https://example/run/9", 12)},
                issues=[issue("o/a", 1, "Done"), issue("o/a", 3, "Done")])
    failures = run_sweep_all(api)
    assert [(repo, str(error)) for repo, error in failures] == [
        ("o/a", "issue #1: 'In progress'"), ("o/a", "issue #2: issue unavailable"),
    ]
    assert api.status_writes == [("I_P_TT_3", "In progress"), ("I_P_TT_99", "Ready")]
    assert len(api.bugs) == 1


def test_rollup_pulls_an_in_review_parent_back_when_a_child_is_not_in_review():
    parent = issue("o/a", 1, "In review")
    c1 = issue("o/a", 2, "In review", parent=("o/a", 1))
    c2 = issue("o/a", 3, "Backlog", parent=("o/a", 1))
    api = FakeAPI([parent, c1, c2], children={("o/a", 1): [("o/a", 2), ("o/a", 3)]})
    run_rollup(api, "o/a", 3)
    assert api.status_writes == [("I_P_TT_1", "In progress")]


def test_rollup_pulls_a_ready_parent_to_in_progress_for_a_partly_started_story():
    """Regression for binary-companion/timetug#224: one child Done, one In review, the rest Ready."""
    parent = issue("o/a", 1, "Ready")
    kids = [issue("o/a", 2, "Done", parent=("o/a", 1)),
            issue("o/a", 3, "In review", parent=("o/a", 1)),
            issue("o/a", 4, "Ready", parent=("o/a", 1)),
            issue("o/a", 5, "Backlog", parent=("o/a", 1))]
    api = FakeAPI([parent, *kids],
                  children={("o/a", 1): [(k.repo, k.number) for k in kids]})
    run_rollup(api, "o/a", 3)
    assert api.status_writes == [("I_P_TT_1", "In progress")]
    assert api.closed_issues == [] and api.reopened_issues == []


def test_rollup_keeps_a_parent_with_no_started_child_alone():
    parent = issue("o/a", 1, "Backlog")
    c1 = issue("o/a", 2, "Ready", parent=("o/a", 1))
    c2 = issue("o/a", 3, "Backlog", parent=("o/a", 1))
    api = FakeAPI([parent, c1, c2], children={("o/a", 1): [("o/a", 2), ("o/a", 3)]})
    run_rollup(api, "o/a", 2)
    assert api.status_writes == []


def test_rollup_closes_an_open_parent_when_every_child_is_closed():
    parent = issue("o/a", 1, "In progress")
    c1 = issue("o/a", 2, "Done", closed=True, parent=("o/a", 1))
    c2 = issue("o/a", 3, "Done", closed=True, parent=("o/a", 1))
    api = FakeAPI([parent, c1, c2], children={("o/a", 1): [("o/a", 2), ("o/a", 3)]})
    run_rollup(api, "o/a", 3)
    assert api.status_writes == [("I_P_TT_1", "Done")]
    assert api.closed_issues == [1]


def test_rollup_reopens_a_closed_parent_when_a_child_is_open():
    parent = issue("o/a", 1, "Done", closed=True)
    c1 = issue("o/a", 2, "Done", closed=True, parent=("o/a", 1))
    c2 = issue("o/a", 3, "Backlog", parent=("o/a", 1))
    api = FakeAPI([parent, c1, c2], children={("o/a", 1): [("o/a", 2), ("o/a", 3)]})
    run_rollup(api, "o/a", 3)
    assert api.reopened_issues == [1]


def test_rollup_leaves_a_parent_open_while_a_child_is_open():
    parent = issue("o/a", 1, "In progress")
    c1 = issue("o/a", 2, "Done", closed=True, parent=("o/a", 1))
    c2 = issue("o/a", 3, "In progress", parent=("o/a", 1))
    api = FakeAPI([parent, c1, c2], children={("o/a", 1): [("o/a", 2), ("o/a", 3)]})
    run_rollup(api, "o/a", 3)
    assert api.closed_issues == [] and api.reopened_issues == []


def test_issue_event_rolls_a_partly_started_parent_up_to_in_progress():
    """The event entry path has the same precedence as the sweep (regression for timetug#224)."""
    from cli import run_issue_event
    parent = issue("o/a", 1, "Ready")
    kids = [issue("o/a", 2, "Done", closed=True, parent=("o/a", 1)),
            issue("o/a", 3, "In review", parent=("o/a", 1)),
            issue("o/a", 4, "Ready", parent=("o/a", 1))]
    api = FakeAPI([parent, *kids],
                  children={("o/a", 1): [(k.repo, k.number) for k in kids]})
    run_issue_event(api, "o/a", 3, "reopened", "")
    assert ("I_P_TT_1", "In progress") in api.status_writes


def test_sweep_all_rolls_a_partly_started_parent_up_to_in_progress():
    """The sweep entry path has the same precedence as the event path."""
    from cli import run_sweep_all
    parent = issue("o/a", 1, "Ready")
    kids = [issue("o/a", 2, "Done", closed=True, parent=("o/a", 1)),
            issue("o/a", 3, "In review", parent=("o/a", 1)),
            issue("o/a", 4, "Ready", parent=("o/a", 1))]
    api = SweepAPI({"o/a": "projects: [binary-companion/timetug]"},
                   scans={"o/a": [(3, False, True, False)]},
                   children={("o/a", 1): [(k.repo, k.number) for k in kids]},
                   issues=[parent, *kids])
    assert run_sweep_all(api) == []
    assert ("I_P_TT_1", "In progress") in api.status_writes


def test_add_marks_a_closed_issue_done_when_it_joins_a_project():
    api = FakeAPI([issue("o/a", 1, closed=True)])
    run_add(api, "o/a", 1, "projects: [binary-companion/timetug]", done=True)
    assert api.added == [("P_TT", 1)]
    assert api.status_writes == [("I_P_TT_1", "Done")]


def test_sweep_all_adds_a_recently_completed_closed_issue_as_done_but_not_other_closed_ones():
    from cli import run_sweep_all
    api = SweepAPI({"o/a": "projects: [binary-companion/timetug]"},
                   scans={"o/a": [(1, True, False, True), (2, True, False, False)]},
                   issues=[issue("o/a", 1, closed=True, state_reason="COMPLETED"), issue("o/a", 2, closed=True)])
    run_sweep_all(api)
    assert api.added == [("P_TT", 1)]
    assert api.status_writes == [("I_P_TT_1", "Done")]


def test_sweep_all_repairs_stale_statuses_before_rollup_and_preserves_open_statuses():
    from cli import run_sweep_all
    parent = issue("o/a", 1, "Done", closed=True)
    reopened = issue("o/a", 2, "Done", parent=("o/a", 1))
    dropped = issue("o/a", 3, "Ready", closed=True, state_reason="NOT_PLANNED")
    other = [issue("o/a", n, items=[Item(f"I_P_TT_{n}", TT.id, status)])
             for n, status in enumerate(("Backlog", "Ready", "In progress", "In review", None), start=4)]
    api = SweepAPI({"o/a": "projects: [binary-companion/timetug]"},
                   scans={"o/a": [(2, False, True, False), (3, True, False, False),
                                   *((i.number, False, False, False) for i in other)]},
                   children={("o/a", 1): [("o/a", 2)]}, issues=[parent, reopened, dropped, *other])
    assert run_sweep_all(api) == []
    assert api.status_writes == [("I_P_TT_2", "In progress"), ("I_P_TT_1", "In progress"), ("I_P_TT_3", "Done")]
    assert api.reopened_issues == [1]
    assert api.added == []


def test_sweep_all_repairs_only_cards_on_configured_projects_without_restricting_rollup():
    from cli import run_sweep_all
    parent = issue("o/app", 1, "Ready", project=LIB)
    child = issue("o/a", 2, closed=True, parent=("o/app", 1), state_reason="NOT_PLANNED",
                  items=[Item("configured", TT.id, "In progress"), Item("other", "P_OTHER", "Ready")])
    reopened = issue("o/a", 3, items=[Item("configured-open", TT.id, "Done"), Item("other-open", LIB.id, "Done")])
    api = SweepAPI({"o/a": "projects: [binary-companion/timetug]"},
                   scans={"o/a": [(2, True, True, False), (3, False, False, False)]},
                   children={("o/app", 1): [("o/a", 2)]}, issues=[parent, child, reopened])
    assert run_sweep_all(api) == []
    assert api.status_writes == [("configured", "Done"), ("I_P_LIB_1", "Done"), ("configured-open", "In progress")]
    assert api.closed_issues == [1]
    assert api.added == []


def test_ci_bug_is_ready_urgent_and_on_the_board():
    api = FakeAPI([])
    number = run_ci_bug(api, "o/a", "abc1234", "https://example/run/1", 12,
                        tracking_text="projects: [binary-companion/timetug]")
    assert number == 99
    assert api.added == [("P_TT", 99)]
    assert api.status_writes == [("I_P_TT_99", "Ready")]
    assert api.fields == [("o/a", 99, "Priority", "Urgent")]


def test_sweep_all_passes_the_repo_tracking_list_to_the_bug_filing():
    from cli import run_sweep_all
    api = SweepAPI({"o/a": "projects: [binary-companion/timetug]"},
                   failures={"o/a": ("abcdef1234567", "https://example/run/9", None)}, issues=[])
    run_sweep_all(api)
    assert api.status_writes == [("I_P_TT_99", "Ready")]


def test_issue_event_opened_adds_the_issue_to_the_repo_projects():
    from cli import run_issue_event
    api = FakeAPI([issue("o/a", 1)])
    run_issue_event(api, "o/a", 1, "opened", "")
    assert api.added == [("P_TT", 1)]
    assert api.status_writes == []


def test_issue_event_closed_completed_adds_a_missing_issue_as_done_and_rolls_up():
    from cli import run_issue_event
    parent = issue("o/a", 1, "In progress")
    child = issue("o/a", 2, closed=True, parent=("o/a", 1), state_reason="COMPLETED")
    api = FakeAPI([parent, child], children={("o/a", 1): [("o/a", 2)]})
    run_issue_event(api, "o/a", 2, "closed", "completed")
    assert api.added == [("P_TT", 2)]
    assert ("I_P_TT_2", "Done") in api.status_writes
    assert api.closed_issues == [1]


def test_issue_event_closed_sets_an_existing_item_done_before_rolling_up():
    from cli import run_issue_event
    parent = issue("o/a", 1, "In progress")
    child = issue("o/a", 2, "In progress", closed=True, parent=("o/a", 1))
    api = FakeAPI([parent, child], children={("o/a", 1): [("o/a", 2)]})
    run_issue_event(api, "o/a", 2, "closed", "completed")
    assert api.status_writes[0] == ("I_P_TT_2", "Done")
    assert ("I_P_TT_1", "Done") in api.status_writes


def test_issue_event_closed_not_planned_does_not_add_a_missing_issue():
    from cli import run_issue_event
    api = FakeAPI([issue("o/a", 1, closed=True, state_reason="NOT_PLANNED")])
    run_issue_event(api, "o/a", 1, "closed", "not_planned")
    assert api.added == []
    assert api.status_writes == []


def test_issue_event_closed_not_planned_updates_existing_cards_with_a_fresh_api(monkeypatch):
    from cli import run_issue_event
    from gh_api import GH

    parent = issue("o/app", 1, "In progress", project=LIB)
    child = issue("o/a", 2, "In progress", closed=True, parent=("o/app", 1), state_reason="NOT_PLANNED")
    fake = FakeAPI([parent, child], children={("o/app", 1): [("o/a", 2)]})
    api = GH()
    for method in ("tracking_text", "issue", "sub_issues", "close_issue"):
        monkeypatch.setattr(api, method, getattr(fake, method))

    calls = []

    def gql(query, **variables):
        calls.append(variables)
        if "updateProjectV2ItemFieldValue" in query:
            return {}
        assert variables["p"] in (TT.id, LIB.id)
        return {"node": {"field": {"id": "status", "options": [{"name": "Done", "id": "done"}]}}}

    monkeypatch.setattr("gh_api._gql", gql)
    run_issue_event(api, "o/a", 2, "closed", "not_planned")
    assert calls == [
        {"p": TT.id}, {"p": TT.id, "i": "I_P_TT_2", "f": "status", "o": "done"},
        {"p": LIB.id}, {"p": LIB.id, "i": "I_P_LIB_1", "f": "status", "o": "done"},
    ]
    assert fake.closed_issues == [1]


def test_project_resolution_does_not_require_status_metadata_on_every_project(monkeypatch):
    import pytest
    from gh_api import GH

    def gql(query, **variables):
        if "projectsV2" in query:
            return {"organization": {"projectsV2": {"nodes": [
                {"id": LIB.id, "title": "libraries", "field": None},
                {"id": TT.id, "title": "timetug", "field": {"id": "status", "options": [{"name": "Done", "id": "done"}]}},
            ]}}}
        if "updateProjectV2ItemFieldValue" in query:
            assert variables == {"p": TT.id, "i": "healthy", "f": "status", "o": "done"}
            return {}
        assert variables == {"p": LIB.id}
        return {"node": {"field": None}}

    monkeypatch.setattr("gh_api._gql", gql)
    api = GH()
    assert api.resolve_project(LIB.ref) == LIB
    assert api.resolve_project(TT.ref) == TT
    with pytest.raises(ValueError, match="P_LIB.*Status"):
        api.set_status(Item("unavailable", LIB.id, "Ready"), "Done")
    healthy = Item("healthy", TT.id, "Ready")
    with pytest.raises(ValueError, match="P_TT.*In progress"):
        api.set_status(healthy, "In progress")
    api.set_status(healthy, "Done")
    assert healthy.status == "Done"


def test_issue_event_reopened_pulls_done_back_and_reopens_the_parent():
    from cli import run_issue_event
    parent = issue("o/a", 1, "Done", closed=True)
    child = issue("o/a", 2, "Done", parent=("o/a", 1))
    api = FakeAPI([parent, child], children={("o/a", 1): [("o/a", 2)]})
    run_issue_event(api, "o/a", 2, "reopened", "")
    assert ("I_P_TT_2", "In progress") in api.status_writes
    assert api.reopened_issues == [1]


def test_issue_event_late_close_keeps_a_reopened_issue_and_its_parent_in_progress():
    from cli import run_issue_event
    parent = issue("o/a", 1, "Done", closed=True)
    child = issue("o/a", 2, "Done", parent=("o/a", 1))
    api = FakeAPI([parent, child], children={("o/a", 1): [("o/a", 2)]})
    run_issue_event(api, "o/a", 2, "reopened", "")
    run_issue_event(api, "o/a", 2, "closed", "completed")
    assert api.status_writes == [("I_P_TT_2", "In progress"), ("I_P_TT_1", "In progress")]
    assert api.reopened_issues == [1]
    assert api.closed_issues == []


def test_issue_event_late_reopen_uses_current_closure_reason_to_decide_board_membership():
    from cli import run_issue_event
    api = FakeAPI([issue("o/a", 1, closed=True, state_reason="NOT_PLANNED"),
                   issue("o/a", 2, closed=True, state_reason="COMPLETED")])
    run_issue_event(api, "o/a", 1, "reopened", "")
    run_issue_event(api, "o/a", 2, "reopened", "")
    assert api.added == [("P_TT", 2)]
    assert api.status_writes == [("I_P_TT_2", "Done")]


def test_issue_event_in_an_untracked_repository_does_nothing():
    from cli import run_issue_event
    api = FakeAPI([issue("o/web", 1)])
    api.tracking["o/web"] = ""
    run_issue_event(api, "o/web", 1, "opened", "")
    assert api.added == [] and api.status_writes == []
