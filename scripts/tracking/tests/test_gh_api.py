import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gh_api import GH  # noqa: E402

REPO = "binary-companion/timetug"
RUN = 4242


def _page(*conclusions):
    return {"total_count": len(conclusions), "jobs": [{"conclusion": c} for c in conclusions]}


def _fake_gh(monkeypatch, pages, returncode=0, calls=None):
    """Stand-in for `gh api`: serves the jobs pages a real GitHub would, honouring --paginate and --jq."""
    def run(cmd, **kw):
        if calls is not None:
            calls.append(cmd)
        if returncode != 0:
            raise subprocess.CalledProcessError(returncode, cmd)
        paginate = "--paginate" in cmd
        slurp = "--slurp" in cmd
        jq = cmd[cmd.index("--jq") + 1] if "--jq" in cmd else None
        served = pages if paginate else pages[:1]
        if jq:
            assert not paginate, "--jq must not be combined with --paginate"
            assert jq == "[.jobs[].conclusion]"
            out = json.dumps([j["conclusion"] for j in served[0]["jobs"]])
        elif slurp:
            out = json.dumps(served)
        else:
            out = json.dumps(served[0])
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")

    monkeypatch.setattr("gh_api.subprocess.run", run)


def test_a_failure_on_a_later_job_page_makes_the_run_red(monkeypatch):
    _fake_gh(monkeypatch, [_page("success", "skipped", "cancelled"), _page("success", "failure")])
    assert GH()._run_red(REPO, RUN) is True


def test_every_job_page_is_requested(monkeypatch):
    calls = []
    _fake_gh(monkeypatch, [_page("success"), _page("success")], calls=calls)
    GH()._run_red(REPO, RUN)
    assert calls[0][:3] == ["gh", "api", "--paginate"]
    assert "--slurp" in calls[0]
    assert f"repos/{REPO}/actions/runs/{RUN}/jobs?per_page=100" in calls[0]


def test_a_run_whose_every_page_only_passed_skipped_or_cancelled_is_not_red(monkeypatch):
    _fake_gh(monkeypatch, [_page("success", "cancelled"), _page("skipped", "cancelled", None)])
    assert GH()._run_red(REPO, RUN) is False


def test_a_single_page_of_jobs_is_classified(monkeypatch):
    _fake_gh(monkeypatch, [_page("success", "timed_out")])
    assert GH()._run_red(REPO, RUN) is True


def test_a_run_with_no_jobs_on_any_page_is_not_red(monkeypatch):
    _fake_gh(monkeypatch, [_page()])
    assert GH()._run_red(REPO, RUN) is False


def test_job_read_errors_still_fail_fast(monkeypatch):
    _fake_gh(monkeypatch, [_page("success")], returncode=1)
    try:
        GH()._run_red(REPO, RUN)
    except subprocess.CalledProcessError:
        return
    raise AssertionError("a failed jobs read must not be treated as a classification")
