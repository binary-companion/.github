"""The real GitHub layer: GraphQL through the `gh` CLI (GH_TOKEN must be an App installation token)."""

from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime, timedelta, timezone

from logic import run_is_red
from model import Issue, Item, Project

_ITEMS = """projectItems(first: 20) { nodes { id project { id }
  fieldValueByName(name: "Status") { ... on ProjectV2ItemFieldSingleSelectValue { name } } } }"""
_ISSUE_FIELDS = f"""id number closed stateReason repository {{ nameWithOwner }}
  parent {{ number repository {{ nameWithOwner }} }} {_ITEMS}"""
_STATUS_FIELD = 'field(name:"Status"){... on ProjectV2SingleSelectField{id options{id name}}}'


def _gql(query: str, **variables) -> dict:
    cmd = ["gh", "api", "graphql", "-H", "GraphQL-Features: sub_issues", "-f", f"query={query}"]
    for k, v in variables.items():
        cmd += ["-F" if isinstance(v, int) else "-f", f"{k}={v}"]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    data = json.loads(out)
    if data.get("errors"):
        raise RuntimeError(data["errors"])
    return data["data"]


def _issue(node: dict) -> Issue:
    parent = node.get("parent")
    return Issue(
        id=node["id"], repo=node["repository"]["nameWithOwner"], number=node["number"], closed=node["closed"],
        parent=(parent["repository"]["nameWithOwner"], parent["number"]) if parent else None,
        items=[Item(n["id"], n["project"]["id"], (n["fieldValueByName"] or {}).get("name"))
               for n in node["projectItems"]["nodes"]],
        state_reason=node["stateReason"],
    )


class GH:
    def __init__(self, org: str | None = None) -> None:
        self.org = org or os.environ.get("GITHUB_REPOSITORY_OWNER", "binary-companion")
        self._projects: dict[str, Project] = {}
        self._status: dict[str, tuple[str, dict[str, str]]] = {}

    def issue(self, repo: str, number: int) -> Issue:
        o, r = repo.split("/")
        q = f"query($o:String!,$r:String!,$n:Int!){{repository(owner:$o,name:$r){{issue(number:$n){{{_ISSUE_FIELDS}}}}}}}"
        return _issue(_gql(q, o=o, r=r, n=number)["repository"]["issue"])

    def sub_issues(self, repo: str, number: int) -> list[Issue]:
        o, r = repo.split("/")
        q = (f"query($o:String!,$r:String!,$n:Int!){{repository(owner:$o,name:$r){{issue(number:$n){{"
             f"subIssues(first:100){{nodes{{{_ISSUE_FIELDS}}}}}}}}}}}")
        return [_issue(n) for n in _gql(q, o=o, r=r, n=number)["repository"]["issue"]["subIssues"]["nodes"]]

    def resolve_project(self, ref: str) -> Project:
        if ref not in self._projects:
            org, title = ref.split("/", 1)
            q = ("query($o:String!){organization(login:$o){projectsV2(first:50){nodes{id title "
                 + _STATUS_FIELD + "}}}}")
            for n in _gql(q, o=org)["organization"]["projectsV2"]["nodes"]:
                p = Project(n["id"], f"{org}/{n['title']}")
                self._projects[p.ref] = p
                self._projects[f"{org}/{n['title'].lower()}"] = p
                if n["field"]:  # Missing or not a single-select field; project discovery can still succeed.
                    self._cache_status(p.id, n["field"])
            if ref not in self._projects and ref.lower() in self._projects:
                self._projects[ref] = self._projects[ref.lower()]
            if ref not in self._projects:
                raise KeyError(f"no project {ref}")
        return self._projects[ref]

    def _cache_status(self, project_id: str, field: dict) -> None:
        self._status[project_id] = (field["id"], {o["name"]: o["id"] for o in field["options"]})

    def add_to_project(self, project: Project, issue: Issue) -> Item:
        q = """mutation($p:ID!,$c:ID!){addProjectV2ItemById(input:{projectId:$p,contentId:$c}){item{id}}}"""
        item = Item(_gql(q, p=project.id, c=issue.id)["addProjectV2ItemById"]["item"]["id"], project.id, None)
        issue.items.append(item)
        return item

    def set_status(self, item: Item, status: str) -> None:
        if item.project_id not in self._status:
            q = "query($p:ID!){node(id:$p){... on ProjectV2{" + _STATUS_FIELD + "}}}"
            node = _gql(q, p=item.project_id)["node"]
            if not node or not node.get("field"):
                raise ValueError(f"project {item.project_id} has no accessible single-select Status field")
            self._cache_status(item.project_id, node["field"])
        field_id, options = self._status[item.project_id]
        if status not in options:
            raise ValueError(f"project {item.project_id} has no Status option {status!r}")
        q = """mutation($p:ID!,$i:ID!,$f:ID!,$o:String!){updateProjectV2ItemFieldValue(input:{projectId:$p,
          itemId:$i,fieldId:$f,value:{singleSelectOptionId:$o}}){projectV2Item{id}}}"""
        _gql(q, p=item.project_id, i=item.item_id, f=field_id, o=options[status])
        item.status = status

    def closing_issues(self, repo: str, pr: int) -> list[tuple[str, int]]:
        o, r = repo.split("/")
        q = """query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){pullRequest(number:$n){
          closingIssuesReferences(first:20){nodes{number repository{nameWithOwner}}}}}}"""
        nodes = _gql(q, o=o, r=r, n=pr)["repository"]["pullRequest"]["closingIssuesReferences"]["nodes"]
        return [(n["repository"]["nameWithOwner"], n["number"]) for n in nodes]

    def tracking_text(self, repo: str) -> str:
        """Text of the repository's .github/tracking.yml, or "" when it has none."""
        done = subprocess.run(["gh", "api", f"repos/{repo}/contents/.github/tracking.yml",
                               "-H", "Accept: application/vnd.github.raw+json"],
                              check=False, capture_output=True, text=True)
        return done.stdout if done.returncode == 0 else ""

    def tracked_repos(self) -> dict[str, str]:
        """{owner/name: text of .github/tracking.yml ("" when absent)} for every active org repository."""
        q = """query($o:String!,$after:String){organization(login:$o){repositories(first:100,isArchived:false,after:$after){
          pageInfo{hasNextPage endCursor} nodes{nameWithOwner object(expression:"HEAD:.github/tracking.yml"){... on Blob{text}}}}}}"""
        out: dict[str, str] = {}
        after = ""
        while True:
            vars_ = {"o": self.org, **({"after": after} if after else {})}
            page = _gql(q, **vars_)["organization"]["repositories"]
            for n in page["nodes"]:
                out[n["nameWithOwner"]] = (n["object"] or {}).get("text", "")
            if not page["pageInfo"]["hasNextPage"]:
                return out
            after = page["pageInfo"]["endCursor"]

    def scan(self, repo: str) -> list[tuple[int, bool, bool, bool]]:
        """Recently updated issues of a repository: (number, closed, has a parent, completed within the last 7
        days). The last flag marks closed issues a sweep may still have to put on the board as Done."""
        o, r = repo.split("/")
        q = """query($o:String!,$r:String!){repository(owner:$o,name:$r){issues(first:50,
          orderBy:{field:UPDATED_AT,direction:DESC}){nodes{number closed closedAt stateReason parent{number}}}}}"""
        nodes = _gql(q, o=o, r=r)["repository"]["issues"]["nodes"]
        cutoff = datetime.now(timezone.utc) - timedelta(days=7)
        return [(n["number"], n["closed"], n["parent"] is not None,
                 bool(n["closed"] and n["stateReason"] == "COMPLETED" and n["closedAt"]
                      and datetime.fromisoformat(n["closedAt"].replace("Z", "+00:00")) >= cutoff))
                for n in nodes]

    def close_issue(self, issue: Issue) -> None:
        subprocess.run(["gh", "api", "-X", "PATCH", f"repos/{issue.repo}/issues/{issue.number}",
                        "-f", "state=closed", "-f", "state_reason=completed"], check=True, capture_output=True)
        issue.closed = True

    def reopen_issue(self, issue: Issue) -> None:
        subprocess.run(["gh", "api", "-X", "PATCH", f"repos/{issue.repo}/issues/{issue.number}",
                        "-f", "state=open"], check=True, capture_output=True)
        issue.closed = False

    def set_issue_field(self, repo: str, number: int, field: str, value: str) -> None:
        """Set an organization issue field (single select) by its name and option name."""
        if not hasattr(self, "_issue_fields"):
            raw = subprocess.run(["gh", "api", f"orgs/{self.org}/issue-fields"],
                                 check=True, capture_output=True, text=True).stdout
            self._issue_fields = {f["name"]: f["id"] for f in json.loads(raw)}
        payload = json.dumps({"issue_field_values": [{"field_id": self._issue_fields[field], "value": value}]})
        subprocess.run(["gh", "api", "-X", "POST", f"repos/{repo}/issues/{number}/issue-field-values",
                        "--input", "-"], input=payload, check=True, capture_output=True, text=True)

    def latest_failure(self, repo: str) -> tuple[str, str, int | None] | None:
        """When the latest completed CI run on the default branch failed: (first failing commit of the red
        streak, URL of the latest failing run, pull request of the first failing commit). None when it is green."""
        branch = subprocess.run(["gh", "api", f"repos/{repo}", "--jq", ".default_branch"],
                                check=True, capture_output=True, text=True).stdout.strip()
        done = subprocess.run(
            ["gh", "api", f"repos/{repo}/actions/runs?branch={branch}&event=push&status=completed&per_page=30"],
            check=False, capture_output=True, text=True)
        if done.returncode != 0:
            # The App cannot read this repository's Actions (private repository without the Actions permission,
            # or Actions disabled): there is no CI history to check.
            print(f"::notice::{repo}: CI runs not readable, skipping the CI check")
            return None
        runs = json.loads(done.stdout)["workflow_runs"]
        ci = [r for r in runs if r["name"] == "CI"]
        streak = []
        for r in ci:
            if r["conclusion"] == "cancelled" or (r["conclusion"] == "failure" and not self._run_red(repo, r["id"])):
                continue  # a cancelled run (or one whose jobs only never started) is neither red nor green
            if r["conclusion"] != "failure":
                break
            streak.append(r)
        if not streak:
            return None
        first = streak[-1]
        pulls = subprocess.run(["gh", "api", f"repos/{repo}/commits/{first['head_sha']}/pulls", "--jq", ".[0].number // empty"],
                               check=False, capture_output=True, text=True).stdout.strip()
        return first["head_sha"], streak[0]["html_url"], int(pulls) if pulls else None

    def _run_red(self, repo: str, run_id: int) -> bool:
        # --paginate --slurp yield one JSON array of the response pages: a failure can sit on any page, so every
        # job page must be read before the run is called green. --slurp cannot be combined with --jq.
        raw = subprocess.run(["gh", "api", "--paginate", "--slurp",
                              f"repos/{repo}/actions/runs/{run_id}/jobs?per_page=100"],
                             check=True, capture_output=True, text=True).stdout
        return run_is_red([j["conclusion"] for page in json.loads(raw) for j in page["jobs"]])

    def bug_exists(self, repo: str, sha: str) -> bool:
        """Any issue (open or closed) in the repository already mentions the commit."""
        q = f"repo:{repo} {sha[:7]} in:title,body type:issue"
        out = subprocess.run(["gh", "api", "-X", "GET", "search/issues", "-f", f"q={q}", "--jq", ".total_count"],
                             check=True, capture_output=True, text=True).stdout.strip()
        return int(out or 0) > 0

    def create_bug(self, repo: str, title: str, body: str) -> int:
        url = subprocess.run(["gh", "issue", "create", "--repo", repo, "--title", title, "--body", body,
                              "--label", "bug"], check=True, capture_output=True, text=True).stdout.strip()
        number = int(url.rsplit("/", 1)[1])
        subprocess.run(["gh", "api", "-X", "PATCH", f"repos/{repo}/issues/{number}", "-f", "type=Bug"],
                       check=False, capture_output=True)
        return number
