"""Tracking commands: the organization sweep (add to projects, parent roll-up, failed-CI bug) and the PR issue check.

The run_* functions take the GitHub layer as `api` so tests can fake it. main() wires the real one.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from logic import DONE, IN_PROGRESS, IN_REVIEW, READY, parse_tracking, projects_to_add, rollup_status  # noqa: E402

BOT_AUTHORS = {"timetug-bot"}
# "#12" or "owner/repo#12", not glued to a word or a URL fragment.
ISSUE_REF = re.compile(r"(?<![\w/#&-])(?:[\w.-]+/[\w.-]+)?#\d+\b")


def run_add(api, repo: str, number: int, tracking_text: str, done: bool = False):
    """Put the issue on every project its repository lists. `done` (a recently completed issue the sweep
    never saw open) sets Done on the items it creates. Returns the issue, or None when the repo is untracked."""
    refs = parse_tracking(tracking_text)
    if not refs:
        return None
    issue = api.issue(repo, number)
    _add_to_projects(api, issue, refs, done)
    return issue


def _add_to_projects(api, issue, refs: list[str], done: bool = False) -> None:
    joined = {i.project_id for i in issue.items}
    already = {r for r in refs if api.resolve_project(r).id in joined}
    for ref in projects_to_add(refs, already):
        item = api.add_to_project(api.resolve_project(ref), issue)
        if done:
            api.set_status(item, DONE)


def run_pr_check(api, repo: str, pr_number: int, body: str, author: str) -> tuple[bool, str]:
    """A pull request that is part of a story must be linked to it. One that mentions no issue is fine.

    GitHub links a pull request to an issue only through a closing keyword (Fixes, Closes, Resolves);
    "Part of #N" is just a mention and does not show the pull request on the issue.
    """
    if author.endswith("[bot]") or author in BOT_AUTHORS:
        return True, ""
    if api.closing_issues(repo, pr_number) or not ISSUE_REF.search(body or ""):
        return True, ""
    return False, (
        "This pull request mentions an issue but is not linked to it, so it will not show on the issue. "
        "GitHub links only with a closing keyword: use `Fixes #N` (another repository: `Fixes owner/repo#N`). "
        "If the issue is bigger than this pull request, file a sub-issue for this pull request in this "
        "repository and use `Fixes` on that one."
    )


def run_rollup(api, repo: str, number: int) -> None:
    """Set each ancestor's status from its children, walking up, and close or reopen it to match.
    Parent status is derived, never hand-set."""
    updated: dict[tuple[str, int, str], str] = {}
    closed_now: dict[tuple[str, int], bool] = {}
    cur = api.issue(repo, number)
    while cur.parent:
        parent = api.issue(*cur.parent)
        kids = api.sub_issues(parent.repo, parent.number)
        kid_closed = [closed_now.get((k.repo, k.number), k.closed) for k in kids]
        for item in parent.items:
            statuses = []
            for kid in kids:
                mine = kid.item_in(item.project_id) or next((i for i in kid.items if i.status), None)
                statuses.append(updated.get((kid.repo, kid.number, item.project_id)) or (mine.status if mine else None))
            new = rollup_status(statuses, kid_closed)
            if new is None and item.status in (DONE, IN_REVIEW):
                new = IN_PROGRESS  # a child is open and not in review: the parent cannot be Done or In review
            if new and new != item.status:
                api.set_status(item, new)
                updated[(parent.repo, parent.number, item.project_id)] = new
        all_closed = bool(kids) and all(kid_closed)
        if all_closed and not parent.closed:
            api.close_issue(parent)
            closed_now[(parent.repo, parent.number)] = True
        elif not all_closed and parent.closed:
            api.reopen_issue(parent)
            closed_now[(parent.repo, parent.number)] = False
        cur = parent


def run_issue_event(api, repo: str, number: int, action: str, reason: str) -> None:
    """React to one issue event at once: put the issue on its repository's projects (a completed one as Done),
    keep its own status right, and bring every ancestor up to date. The sweep repeats this for anything missed."""
    # Keep accepting the webhook arguments, but use live state: events can arrive out of order.
    refs = parse_tracking(api.tracking_text(repo))
    if refs:
        _reconcile_issue(api, repo, number, refs, add_completed=True)


def _reconcile_issue(api, repo: str, number: int, refs: list[str], *, add_completed: bool,
                     configured_only: bool = False) -> None:
    issue = api.issue(repo, number)
    if not issue.closed or (add_completed and issue.state_reason == "COMPLETED"):
        _add_to_projects(api, issue, refs)
    project_ids = {api.resolve_project(ref).id for ref in refs} if configured_only and issue.items else None
    for item in issue.items:
        if project_ids is not None and item.project_id not in project_ids:
            continue
        if issue.closed and item.status != DONE:
            api.set_status(item, DONE)
        elif not issue.closed and item.status == DONE:
            api.set_status(item, IN_PROGRESS)
    if issue.parent:
        run_rollup(api, repo, number)


def run_sweep_all(api) -> list[tuple[str, Exception]]:
    """Every tracked repository: add issues to its projects (a recently completed one as Done), roll parents
    up, file a CI bug.

    An issue failure does not stop other issues or the CI check. Failures are returned for the caller to report.
    """
    failures: list[tuple[str, Exception]] = []
    for repo, tracking_text in api.tracked_repos().items():
        refs = parse_tracking(tracking_text)
        if not refs:
            continue
        try:
            for number, _, _, recent_done in api.scan(repo):
                try:
                    _reconcile_issue(api, repo, number, refs, add_completed=recent_done, configured_only=True)
                except Exception as error:  # noqa: BLE001 - isolate each issue
                    failures.append((repo, RuntimeError(f"issue #{number}: {error}")))
            failure = api.latest_failure(repo)
            if failure:
                sha, run_url, pr_number = failure
                if not api.bug_exists(repo, sha):
                    run_ci_bug(api, repo, sha, run_url, pr_number, tracking_text)
        except Exception as error:  # noqa: BLE001 - isolate each repository
            failures.append((repo, error))
    return failures


def run_ci_bug(api, repo: str, sha: str, run_url: str, pr_number: int | None, tracking_text: str = "") -> int:
    """File the bug for a red default branch: on the board, Ready, Priority Urgent."""
    ref = f" (merged in #{pr_number})" if pr_number else ""
    title = f"CI failed on master after {sha[:7]}"
    body = (
        f"CI failed on the default branch after commit {sha}{ref}.\n\n"
        f"- Run: {run_url}\n\n"
        "## Success criteria\n- [ ] The cause is found and fixed\n- [ ] CI is green on the default branch\n\n"
        "Filed automatically. The issue that caused it stays Done; track the fix here."
    )
    number = api.create_bug(repo, title, body)
    api.set_issue_field(repo, number, "Priority", "Urgent")
    issue = run_add(api, repo, number, tracking_text)
    for item in (issue.items if issue else []):
        api.set_status(item, READY)
    return number


def main(argv: list[str] | None = None) -> int:
    from gh_api import GH

    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sweep-all")
    e = sub.add_parser("issue-event")
    e.add_argument("--repo", required=True)
    e.add_argument("--number", type=int, required=True)
    e.add_argument("--action", required=True)
    e.add_argument("--reason", default="")
    s = sub.add_parser("pr-check")
    s.add_argument("--repo", required=True)
    s.add_argument("--pr", type=int, required=True)
    s.add_argument("--body", default="")
    s.add_argument("--author", required=True)
    a = p.parse_args(argv)
    api = GH()
    if a.cmd == "issue-event":
        run_issue_event(api, a.repo, a.number, a.action, a.reason)
    elif a.cmd == "pr-check":
        ok, message = run_pr_check(api, a.repo, a.pr, a.body, a.author)
        if not ok:
            print(f"::error::{message}")
            return 1
    else:
        failures = run_sweep_all(api)
        for repo, error in failures:
            print(f"::error::{repo}: {error}")
        return 1 if failures else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
