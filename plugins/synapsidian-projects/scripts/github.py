#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""What needs the user on GitHub in the projects' repositories (D168), read only, via `gh`.

  github.py [--since ISO] [--now ISO] [--project TITLE] [--state DIR [--record]] [--from-json FILE]

Reads `synapsidian query notes --type project` JSON on stdin. A project counts unless its status is
`done` or `dropped` (so `active` and `paused`); its repository is the hub's `repo`: a github.com URL,
or a local path whose `origin` is one. Repositories archived on GitHub are skipped.

Per repository, the output holds:
  prs          my pull requests by group (ready, stuck, in_review, draft), reviews waiting on me,
               escalations, my PRs merged since --since, and the dependency bots' open PRs as a count
  issues       assigned to me, opened by others since --since, mentions of me I haven't answered,
               open ones labelled as bugs or priorities, and how many open ones are stale (90 days)
  ci           the latest run of each workflow on the default branch, failing ones listed
  releases     the latest release, releases since --since, commits on the default branch since it
  security     open Dependabot alerts by severity, open code scanning alerts by severity, open
               secret scanning alerts, open code quality findings by severity; null where the
               token may not read them (403/404) or the feature is off
  discussions  discussions opened by others since --since with no answer or no comment
  milestones   open milestones due within 14 days or overdue
  attention    the items above that need the user today, one line each with exact counts
  look         the rest worth a look, one line each with exact counts (D171); a repository with no
               attention and no look has nothing to show
               Each entry is {kind, key, text, url}; `key` names the same thing from one morning to the next.
  stats        open issues and pull requests (anyone's), stars, forks, last push

`repos` come busiest first (attention, then look). Alert lists are read in full (paginated).

With --state (the `state` folder `synapsidian note where` prints), every entry also gets `since` and
`age` from what earlier mornings saw, and a single thing in `look` for ESCALATE_DAYS moves to
`attention` with `escalated: true` (D172, `seen.py`); `seen` says which morning it compared with.
--record adds this morning to that history: the only file the script writes.

`gh` missing or not signed in is not an error: `gh` says which, and `repos` is empty. Exit 2 = bad
input. Every `gh` call reads.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import seen
from projects import fail, link_title
from repos import canonical, remotes, state_dir, toplevel

MAX_REPOS = 10
CLOSED = {"done", "dropped"}
FAILED = {"FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE"}
PENDING = {"PENDING", "EXPECTED", "QUEUED", "IN_PROGRESS", "WAITING", "REQUESTED"}
RUN_FAILED = {"failure", "timed_out", "startup_failure", "action_required"}
FLAG_WORDS = ("bug", "critical", "urgent", "priority", "security", "p0", "p1", "blocker", "regression")
BOTS = {"coderabbitai", "copilot", "github-actions", "dependabot", "renovate"}
ESCALATE_AFTER = 3
NO_REVIEW_AFTER = 2
APPROVED_UNMERGED_AFTER = 2
DRAFT_DAYS = 7
STALE_DAYS = 90
MILESTONE_DAYS = 14
MENTIONS_CHECKED = 10
LOOK_PER_KIND = 5
CODE_QUALITY_API = "X-GitHub-Api-Version: 2026-03-10"
SEVERITIES = ("critical", "high", "medium", "low", "error", "warning", "note", "none", "unknown")
PR_FIELDS = (
    "number,title,url,isDraft,createdAt,updatedAt,reviewDecision,mergeable,statusCheckRollup,latestReviews,commits"
)


class Denied(Exception):
    """The token may not read this (403) or the feature is off (404)."""


# --- dates (a copy of synapsidian's dates helpers, which this plugin can't import) ----------------


def parse_moment(raw: str | None) -> dt.datetime | None:
    if not raw:
        return None
    try:
        parsed = dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (parsed if parsed.tzinfo else parsed.astimezone()).astimezone()


def workdays_between(start: dt.datetime, end: dt.datetime) -> int:
    days, cursor = 0, start.astimezone(end.tzinfo).date()
    while cursor < end.date():
        cursor += dt.timedelta(days=1)
        if cursor.weekday() < 5:
            days += 1
    return days


# --- which repositories --------------------------------------------------------------------------


def github_repo(value: object) -> str | None:
    """`owner/name` for a github.com URL, or for a local clone whose `origin` (else any remote) is one."""
    text = str(value or "").strip()
    if not text:
        return None
    url = canonical(text)
    if url is None and (top := toplevel(Path(text).expanduser())):
        found = remotes(top)
        url = next((canonical(u) for u in [found.get("origin"), *found.values()] if u and canonical(u)), None)
    if not url or not url.startswith("https://github.com/"):
        return None
    parts = url.removeprefix("https://github.com/").split("/")
    return "/".join(parts[:2]) if len(parts) >= 2 and all(parts[:2]) else None


def targets(notes: list[dict[str, Any]], project: str | None) -> tuple[list[dict[str, str]], list[str]]:
    """(one {project, repo} per repository, titles of open projects with no GitHub repository)."""
    found: dict[str, dict[str, str]] = {}
    without: list[str] = []
    for note in notes:
        if note.get("type", "project") != "project" or str(note.get("status") or "").lower() in CLOSED:
            continue
        title = link_title(note.get("title")) or Path(str(note.get("path") or "")).stem
        if project and title.casefold() != project.casefold():
            continue
        repo = github_repo(note.get("repo"))
        if repo is None:
            without.append(title)
        else:
            found.setdefault(repo.casefold(), {"project": title, "repo": repo})
    return list(found.values()), without


# --- reading GitHub ------------------------------------------------------------------------------


class Live:
    """Reads through the `gh` CLI. Every call is a read."""

    def __init__(self) -> None:
        self.user = ""

    def raw(self, *args: str) -> str:
        proc = subprocess.run(["gh", *args], capture_output=True, text=True)
        if proc.returncode != 0:
            err = proc.stderr.lower()
            if "http 403" in err or "http 404" in err or "not accessible" in err or "disabled" in err:
                raise Denied(proc.stderr.strip())
            raise RuntimeError(proc.stderr.strip() or f"gh {' '.join(args[:2])} failed")
        return proc.stdout

    def run(self, *args: str) -> Any:
        return json.loads(self.raw(*args) or "null")

    def api(self, path: str) -> Any:
        return self.run("api", path)

    def api_all(self, path: str, *extra: str) -> list[Any]:
        """Every item of a list endpoint, across all pages (one JSON value per line from `--jq`)."""
        out = self.raw("api", "--paginate", *extra, "--jq", ".[]", path)
        return [json.loads(line) for line in out.splitlines() if line.strip()]

    def status(self) -> str:
        try:
            proc = subprocess.run(["gh", "auth", "status"], capture_output=True, text=True)
        except FileNotFoundError:
            return "missing"
        if proc.returncode != 0:
            return "not signed in"
        self.user = str(self.api("user").get("login") or "")
        return "ok"

    def get(self, repo: str, what: str, **kw: Any) -> Any:
        base = ["--repo", repo]
        day = kw.get("since").date().isoformat() if kw.get("since") else None
        match what:
            case "repo":
                return self.api(f"repos/{repo}")
            case "mine":
                return self.run("pr", "list", *base, "--state", "open", "--author", "@me", "--json", PR_FIELDS,
                                "--limit", "15")  # fmt: skip
            case "requested":
                return self.run("pr", "list", *base, "--state", "open", "--search", "review-requested:@me",
                                "--json", "number,title,url,isDraft,createdAt", "--limit", "30")  # fmt: skip
            case "merged":
                return self.run("pr", "list", *base, "--state", "merged", "--author", "@me",
                                "--search", f"merged:>={day}", "--json", "number,title,url,mergedAt",
                                "--limit", "30")  # fmt: skip
            case "open_prs":
                return self.run("pr", "list", *base, "--state", "open", "--json", "number,title,url,author",
                                "--limit", "100")  # fmt: skip
            case "issues":
                return self.run("issue", "list", *base, "--state", "open", "--limit", "200", "--json",
                                "number,title,url,labels,assignees,author,createdAt,updatedAt")  # fmt: skip
            case "mentions":
                q = f"repo:{repo} mentions:{self.user} updated:>={day}"
                return (self.run("api", "-X", "GET", "search/issues", "-f", f"q={q}", "-f", "per_page=30") or {}).get(
                    "items"
                ) or []
            case "comments":
                return self.api(f"repos/{repo}/issues/{kw['number']}/comments?per_page=100")
            case "runs":
                return self.run("run", "list", *base, "--branch", kw["branch"], "--limit", "40", "--json",
                                "workflowName,conclusion,status,url,createdAt,event")  # fmt: skip
            case "releases":
                return self.run("release", "list", *base, "--limit", "10", "--json",
                                "tagName,name,publishedAt,isDraft,isPrerelease,isLatest")  # fmt: skip
            case "ahead_by":
                return (self.api(f"repos/{repo}/compare/{kw['tag']}...{kw['branch']}") or {}).get("ahead_by")
            case "dependabot" | "code_scanning" | "secret_scanning":
                return self.api_all(f"repos/{repo}/{what.replace('_', '-')}/alerts?state=open&per_page=100")
            case "code_quality":
                return self.api_all(f"repos/{repo}/code-quality/findings?state=open&per_page=100", "-H",
                                    CODE_QUALITY_API)  # fmt: skip
            case "discussions":
                owner, name = repo.split("/", 1)
                query = (
                    "query($o:String!,$n:String!){repository(owner:$o,name:$n){discussions(first:30,"
                    "orderBy:{field:CREATED_AT,direction:DESC}){nodes{number title url createdAt isAnswered "
                    "category{isAnswerable} comments{totalCount} author{login}}}}}"
                )
                data = self.run("api", "graphql", "-f", f"query={query}", "-F", f"o={owner}", "-F", f"n={name}")
                return (((data or {}).get("data") or {}).get("repository") or {}).get("discussions", {}).get("nodes")
            case "milestones":
                return self.api(f"repos/{repo}/milestones?state=open&per_page=100")
        raise ValueError(what)


class Fixture(Live):
    """Tests: answers from a JSON file shaped {gh, user, repos: {owner/name: {<what>: data | "denied"}}}."""

    def __init__(self, path: str) -> None:
        super().__init__()
        self.data = json.loads(Path(path).read_text(encoding="utf-8"))
        self.user = str(self.data.get("user") or "me")

    def status(self) -> str:
        return str(self.data.get("gh") or "ok")

    def get(self, repo: str, what: str, **kw: Any) -> Any:
        answers = (self.data.get("repos") or {}).get(repo) or {}
        value = answers.get(what)
        if what == "comments":
            value = (value or {}).get(str(kw["number"]))
        if value == "denied":
            raise Denied(what)
        if value == "error":
            raise RuntimeError(f"{what} failed")
        return value


# --- pull requests (the classification of synapsidian-work's prs.py, D96, D121) ------------------


def login_of(who: object) -> str:
    return str((who or {}).get("login") or "") if isinstance(who, dict) else ""


def is_bot(login: str) -> bool:
    login = login.lower()
    return login.endswith("[bot]") or login.endswith("bot") or login.removeprefix("app/") in BOTS


def checks(pr: dict[str, Any]) -> str:
    states = {
        str(c.get("conclusion") or c.get("state") or c.get("status") or "").upper()
        for c in pr.get("statusCheckRollup") or []
    }
    if states & FAILED:
        return "failing"
    if states & PENDING:
        return "pending"
    return "green"


def pr_item(pr: dict[str, Any], group: str, reasons: list[str], age: int, *, escalate: bool) -> dict[str, Any]:
    return {
        "number": pr.get("number"),
        "title": pr.get("title"),
        "url": pr.get("url"),
        "group": group,
        "reasons": reasons,
        "age_workdays": age,
        "escalate": escalate,
    }


def classify_mine(pr: dict[str, Any], now: dt.datetime) -> dict[str, Any]:
    created = parse_moment(pr.get("createdAt")) or now
    commits = pr.get("commits") or []
    pushed = (parse_moment(commits[-1].get("committedDate")) if commits else None) or created
    reviews = [r for r in pr.get("latestReviews") or [] if not is_bot(login_of(r.get("author")))]
    state = checks(pr)
    conflict = pr.get("mergeable") == "CONFLICTING"
    decision = pr.get("reviewDecision") or ""
    approvals = [parse_moment(r.get("submittedAt")) for r in reviews if r.get("state") == "APPROVED"]
    requests = [parse_moment(r.get("submittedAt")) for r in reviews if r.get("state") == "CHANGES_REQUESTED"]
    age = workdays_between(created, now)
    reasons: list[str] = []

    if pr.get("isDraft"):
        days = (now - created).days
        if days > DRAFT_DAYS:
            reasons.append(f"draft for {days} days")
        return pr_item(pr, "draft", reasons, age, escalate=False)

    if decision == "APPROVED" and state == "green" and not conflict:
        waited = workdays_between(max((a for a in approvals if a), default=pushed), now)
        if waited > APPROVED_UNMERGED_AFTER:
            reasons.append(f"approved and green but unmerged for {waited} working days")
        return pr_item(pr, "stuck" if reasons else "ready", reasons, age, escalate=False)

    if decision == "CHANGES_REQUESTED":
        latest = max((r for r in requests if r), default=None)
        if latest is None or pushed <= latest:
            reasons.append("changes requested, no push since")
    if state == "failing":
        reasons.append("failing checks")
    if conflict:
        reasons.append("merge conflict")
    if not reviews and age >= NO_REVIEW_AFTER:
        reasons.append(f"no review for {age} working days")
    escalate = (state == "failing" or conflict) and workdays_between(pushed, now) >= ESCALATE_AFTER
    return pr_item(pr, "stuck" if reasons else "in_review", reasons, age, escalate=escalate)


def pull_requests(src: Live, repo: str, since: dt.datetime | None, now: dt.datetime) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = {"ready": [], "stuck": [], "in_review": [], "draft": []}
    for pr in src.get(repo, "mine") or []:
        entry = classify_mine(pr, now)
        groups[entry["group"]].append(entry)
    waiting = []
    for pr in src.get(repo, "requested") or []:
        if not pr.get("isDraft"):
            age = workdays_between(parse_moment(pr.get("createdAt")) or now, now)
            waiting.append(pr_item(pr, "waiting_on_me", [], age, escalate=age >= ESCALATE_AFTER))
    merged = []
    if since:
        found = [pr for pr in src.get(repo, "merged", since=since) or [] if (at := parse_moment(pr.get("mergedAt")))
                 and at >= since]  # fmt: skip
        merged = [{k: pr.get(k) for k in ("number", "title", "url", "mergedAt")} for pr in found]
    open_prs = src.get(repo, "open_prs") or []
    bots = [pr for pr in open_prs if is_bot(login_of(pr.get("author")))]
    return {
        "waiting_on_me": sorted(waiting, key=lambda e: -e["age_workdays"]),
        **groups,
        "escalate": [e for e in [*waiting, *groups["stuck"]] if e["escalate"]],
        "merged": sorted(merged, key=lambda pr: str(pr["mergedAt"])),
        "bots": len(bots),
        "open": len(open_prs),
    }


# --- issues, mentions -----------------------------------------------------------------------------


def issue_line(issue: dict[str, Any]) -> dict[str, Any]:
    labels = [str(lb.get("name") or "") for lb in issue.get("labels") or [] if isinstance(lb, dict)]
    return {"number": issue.get("number"), "title": issue.get("title"), "url": issue.get("url"), "labels": labels}


def flagged(issue: dict[str, Any]) -> bool:
    names = [str(lb.get("name") or "").lower() for lb in issue.get("labels") or [] if isinstance(lb, dict)]
    return any(word in name for name in names for word in FLAG_WORDS)


def issues(src: Live, repo: str, since: dt.datetime | None, now: dt.datetime) -> dict[str, Any]:
    me = src.user.casefold()
    open_issues = src.get(repo, "issues") or []
    assigned = [i for i in open_issues if any(login_of(a).casefold() == me for a in i.get("assignees") or [])]
    new = [
        i
        for i in open_issues
        if since and (at := parse_moment(i.get("createdAt"))) and at >= since
        and login_of(i.get("author")).casefold() != me and not is_bot(login_of(i.get("author")))
    ]  # fmt: skip
    stale = [i for i in open_issues if (at := parse_moment(i.get("updatedAt"))) and (now - at).days >= STALE_DAYS]
    return {
        "open": len(open_issues),
        "assigned": [issue_line(i) for i in assigned],
        "new": [issue_line(i) for i in new],
        "flagged": [issue_line(i) for i in open_issues if flagged(i)],
        "stale": len(stale),
        "mentions": mentions(src, repo, since) if since and me else [],
    }


def mentions(src: Live, repo: str, since: dt.datetime) -> list[dict[str, Any]]:
    """Issues and PRs mentioning me, updated since the window, whose last word isn't mine."""
    me = src.user.casefold()
    unanswered = []
    for hit in (src.get(repo, "mentions", since=since) or [])[:MENTIONS_CHECKED]:
        comments = src.get(repo, "comments", number=hit.get("number")) or []
        last = login_of(comments[-1].get("user")) if comments else login_of(hit.get("user"))
        if last.casefold() == me or is_bot(last):
            continue
        unanswered.append(
            {
                "number": hit.get("number"),
                "title": hit.get("title"),
                "url": hit.get("html_url") or hit.get("url"),
                "pull_request": "pull_request" in hit,
                "by": last,
            }
        )
    return unanswered


# --- CI, releases, security, discussions, milestones ---------------------------------------------


def ci(src: Live, repo: str, branch: str) -> dict[str, Any]:
    latest: dict[str, dict[str, Any]] = {}
    for run in src.get(repo, "runs", branch=branch) or []:
        name = str(run.get("workflowName") or "")
        if name and name not in latest and run.get("status") == "completed":
            latest[name] = run
    failing = [
        {"workflow": name, "url": run.get("url"), "at": run.get("createdAt"), "conclusion": run.get("conclusion")}
        for name, run in latest.items()
        if str(run.get("conclusion") or "").lower() in RUN_FAILED
    ]
    return {"branch": branch, "workflows": len(latest), "failing": failing}


def releases(src: Live, repo: str, branch: str, since: dt.datetime | None) -> dict[str, Any]:
    found = [r for r in src.get(repo, "releases") or [] if not r.get("isDraft")]
    latest = next((r for r in found if r.get("isLatest")), found[0] if found else None)
    new = [r for r in found if since and (at := parse_moment(r.get("publishedAt"))) and at >= since]
    ahead = None
    if latest and latest.get("tagName"):
        try:
            ahead = src.get(repo, "ahead_by", tag=latest["tagName"], branch=branch)
        except Denied:
            ahead = None
    brief = lambda r: {"tag": r.get("tagName"), "name": r.get("name"), "published": r.get("publishedAt")}  # noqa: E731
    return {
        "latest": brief(latest) if latest else None,
        "new": [brief(r) for r in new],
        "commits_since_latest": ahead,
    }


def severity_counts(alerts: list[dict[str, Any]], *paths: tuple[str, ...]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for alert in alerts:
        level = ""
        for path in paths:
            value: Any = alert
            for key in path:
                value = value.get(key) if isinstance(value, dict) else None
            if value:
                level = str(value).lower()
                break
        counts[level or "unknown"] += 1
    return dict(counts)


def security(src: Live, repo: str) -> dict[str, Any]:
    def read(what: str) -> list[dict[str, Any]] | None:
        try:
            return src.get(repo, what) or []
        except Denied:
            return None

    dependabot, code, secrets = read("dependabot"), read("code_scanning"), read("secret_scanning")
    try:
        quality = read("code_quality")
    except RuntimeError:  # a newer API: its failure must not lose the alerts read above
        quality = None
    sev = ("security_advisory", "severity"), ("security_vulnerability", "severity")
    code_sev = ("rule", "security_severity_level"), ("rule", "severity")
    return {
        "dependabot": None if dependabot is None else severity_counts(dependabot, *sev),
        "code_scanning": None if code is None else severity_counts(code, *code_sev),
        "secret_scanning": None if secrets is None else len(secrets),
        "code_quality": None if quality is None else severity_counts(quality, ("rule", "severity")),
    }


def counts_text(counts: dict[str, int] | None) -> str:
    """`high 20 · medium 7`: every severity above 0, most severe first."""
    counts = counts or {}
    order = [k for k in SEVERITIES if k in counts] + sorted(k for k in counts if k not in SEVERITIES)
    return " · ".join(f"{k} {counts[k]}" for k in order if counts[k])


def security_text(sec: dict[str, Any]) -> str:
    """`Security: Dependabot high 20 · medium 7 · Code scanning high 3 · Secrets 1`, or "" when none is open."""
    parts = [f"{name} {text}" for name, key in (("Dependabot", "dependabot"), ("Code scanning", "code_scanning"))
             if (text := counts_text(sec.get(key)))]  # fmt: skip
    if sec.get("secret_scanning"):
        parts.append(f"Secrets {sec['secret_scanning']}")
    return f"Security: {' · '.join(parts)}" if parts else ""


def discussions(src: Live, repo: str, since: dt.datetime | None, enabled: bool) -> list[dict[str, Any]] | None:
    if not enabled:
        return None
    try:
        nodes = src.get(repo, "discussions") or []
    except Denied:
        return None
    me = src.user.casefold()
    open_ones = []
    for d in nodes:
        at = parse_moment(d.get("createdAt"))
        if not (since and at and at >= since) or login_of(d.get("author")).casefold() == me:
            continue
        answerable = bool((d.get("category") or {}).get("isAnswerable"))
        quiet = not ((d.get("comments") or {}).get("totalCount") or 0)
        if quiet or (answerable and not d.get("isAnswered")):
            open_ones.append({"number": d.get("number"), "title": d.get("title"), "url": d.get("url")})
    return open_ones


def milestones(src: Live, repo: str, now: dt.datetime) -> list[dict[str, Any]]:
    try:
        found = src.get(repo, "milestones") or []
    except Denied:
        return []
    due = []
    for m in found:
        at = parse_moment(m.get("due_on"))
        if at is None or (at - now).days > MILESTONE_DAYS:
            continue
        due.append(
            {
                "title": m.get("title"),
                "url": m.get("html_url"),
                "due": at.date().isoformat(),
                "overdue": at < now,
                "open": m.get("open_issues", 0),
                "closed": m.get("closed_issues", 0),
            }
        )
    return sorted(due, key=lambda m: m["due"])


# --- one repository ------------------------------------------------------------------------------


def attention(r: dict[str, Any]) -> list[dict[str, str]]:
    """What needs the user today, most urgent first."""
    out: list[dict[str, str]] = []
    for e in r["prs"]["escalate"]:
        why = "review waiting" if e["group"] == "waiting_on_me" else ", ".join(e["reasons"])
        out.append({"kind": "pr", "key": e["url"], "url": e["url"], "text": f"#{e['number']} {e['title']}: {why}"})
    for f in r["ci"]["failing"]:
        out.append({"kind": "ci", "key": f"ci:{f['workflow']}", "url": f["url"],
                    "text": f"{f['workflow']} failing on {r['ci']['branch']}"})  # fmt: skip
    if serious_security(r["security"]):
        out.append({"kind": "security", "key": "security", "url": f"{r['url']}/security",
                    "text": security_text(r["security"])})  # fmt: skip
    for m in r["issues"]["mentions"]:
        out.append({"kind": "mention", "key": m["url"], "url": m["url"],
                    "text": f"#{m['number']} {m['title']}: {m['by']} is waiting"})  # fmt: skip
    for m in r["milestones"]:
        if m["overdue"]:
            out.append({"kind": "milestone", "key": milestone_key(m), "url": m["url"] or "",
                        "text": f"{m['title']} overdue since {m['due']}"})  # fmt: skip
    return out


def milestone_key(m: dict[str, Any]) -> str:
    return m["url"] or f"milestone:{m['title']}"


def serious_security(sec: dict[str, Any]) -> bool:
    """Critical or high alerts, or a leaked secret: attention, with the full breakdown."""
    serious = sum((sec["dependabot"] or {}).get(k, 0) + (sec["code_scanning"] or {}).get(k, 0)
                  for k in ("critical", "high"))  # fmt: skip
    return bool(serious or sec["secret_scanning"])


def capped(kind: str, items: list[dict[str, str]], url: str, hidden: list[dict[str, str]]) -> list[dict[str, str]]:
    """The first LOOK_PER_KIND and a `+n more` line; the cut ones go to `hidden`, so the history keeps them."""
    extra = len(items) - LOOK_PER_KIND
    more = [{"kind": kind, "key": f"more:{kind}", "url": url, "text": f"+{extra} more"}] if extra > 0 else []
    hidden += items[LOOK_PER_KIND:]
    return items[:LOOK_PER_KIND] + more


def look(r: dict[str, Any]) -> list[dict[str, str]]:
    """What is worth a look but not urgent; never what `attention` lists. Empty = nothing to show.
    Entries cut by the cap go to `r["_hidden"]`."""
    out: list[dict[str, str]] = []
    hidden: list[dict[str, str]] = r.setdefault("_hidden", [])
    url, sec, prs = r["url"], r["security"], r["prs"]
    if not serious_security(sec) and (text := security_text(sec)):
        out.append({"kind": "security", "key": "security", "url": f"{url}/security", "text": text})
    failed = any(e.startswith("security:") for e in r["errors"])  # a report line, not a missing monitor
    if off := [name for name, key in (("Dependabot", "dependabot"), ("code scanning", "code_scanning"))
               if sec[key] is None and not failed]:  # fmt: skip
        out.append({"kind": "unmonitored", "key": "unmonitored", "url": f"{url}/settings/security_analysis",
                    "text": f"{' and '.join(off)} not readable: off, or the token may not read it"})  # fmt: skip
    if total := sum((sec.get("code_quality") or {}).values()):
        out.append({"kind": "code_quality", "key": "code_quality", "url": f"{url}/security",
                    "text": f"Code quality: {total} findings ({counts_text(sec['code_quality'])})"})  # fmt: skip

    def pr(e: dict[str, Any], why: str) -> dict[str, str]:
        return {"kind": "pr", "key": e["url"], "url": e["url"], "text": f"#{e['number']} {e['title']}: {why}"}

    waiting = [e for e in prs["waiting_on_me"] if not e["escalate"]]
    out += capped("review", [{**pr(e, f"review waiting {e['age_workdays']} working days"), "kind": "review"}
                             for e in waiting], f"{url}/pulls", hidden)  # fmt: skip
    mine = [pr(e, "ready to merge") for e in prs["ready"]]
    mine += [pr(e, ", ".join(e["reasons"])) for e in prs["stuck"] if not e["escalate"]]
    out += capped("pr", mine, f"{url}/pulls", hidden)
    if prs["bots"]:
        out.append({"kind": "bots", "key": "bots", "url": f"{url}/pulls",
                    "text": f"Dependency bot PRs open: {prs['bots']}"})  # fmt: skip

    assigned = {i["number"] for i in r["issues"]["assigned"]}  # filed as tasks
    listed = {a["url"] for a in r["attention"]}
    seen: set[Any] = set()
    found = []
    for why, group in (("new", r["issues"]["new"]), ("flagged", r["issues"]["flagged"])):
        for i in group:
            if i["number"] in assigned or i["number"] in seen or i["url"] in listed:
                continue
            seen.add(i["number"])
            label = f"{why}: {', '.join(i['labels'])}" if why == "flagged" and i["labels"] else why
            found.append({"kind": "issue", "key": i["url"], "url": i["url"],
                          "text": f"#{i['number']} {i['title']} ({label})"})  # fmt: skip
    out += capped("issue", found, f"{url}/issues", hidden)
    quiet = [
        {"kind": "discussion", "key": d["url"], "url": d["url"], "text": f"#{d['number']} {d['title']}: no answer"}
        for d in r["discussions"] or []
    ]
    out += capped("discussion", quiet, f"{url}/discussions", hidden)
    for m in r["milestones"]:
        if not m["overdue"]:
            done = f"{m['closed']}/{m['open'] + m['closed']} done"
            out.append({"kind": "milestone", "key": milestone_key(m), "url": m["url"] or "",
                        "text": f"{m['title']} due {m['due']}, {done}"})  # fmt: skip
    return out


def one(src: Live, target: dict[str, str], since: dt.datetime | None, now: dt.datetime) -> dict[str, Any]:
    repo = target["repo"]
    try:
        info = src.get(repo, "repo") or {}
    except (Denied, RuntimeError) as exc:
        return {**target, "skipped": f"not readable: {str(exc).splitlines()[0] if str(exc) else 'denied'}"}
    if info.get("archived"):
        return {**target, "skipped": "archived on GitHub"}
    branch = str(info.get("default_branch") or "main")
    result: dict[str, Any] = {
        **target,
        "url": info.get("html_url") or f"https://github.com/{repo}",
        "stats": {
            "stars": info.get("stargazers_count"),
            "forks": info.get("forks_count"),
            "pushed_at": info.get("pushed_at"),
        },
        "errors": [],
    }
    empty: dict[str, Any] = {
        "prs": {"waiting_on_me": [], "ready": [], "stuck": [], "in_review": [], "draft": [], "escalate": [],
                "merged": [], "bots": 0, "open": 0},
        "issues": {"open": 0, "assigned": [], "new": [], "flagged": [], "stale": 0, "mentions": []},
        "ci": {"branch": branch, "workflows": 0, "failing": []},
        "releases": {"latest": None, "new": [], "commits_since_latest": None},
        "security": {"dependabot": None, "code_scanning": None, "secret_scanning": None, "code_quality": None},
        "discussions": None,
        "milestones": [],
    }  # fmt: skip
    parts = {
        "prs": lambda: pull_requests(src, repo, since, now),
        "issues": lambda: issues(src, repo, since, now),
        "ci": lambda: ci(src, repo, branch),
        "releases": lambda: releases(src, repo, branch, since),
        "security": lambda: security(src, repo),
        "discussions": lambda: discussions(src, repo, since, bool(info.get("has_discussions"))),
        "milestones": lambda: milestones(src, repo, now),
    }
    for name, read in parts.items():
        try:
            result[name] = read()
        except (Denied, RuntimeError, json.JSONDecodeError) as exc:
            result[name] = empty[name]
            result["errors"].append(f"{name}: {str(exc).splitlines()[0] if str(exc) else 'failed'}")
    result["stats"] |= {"open_issues": result["issues"]["open"], "open_prs": result["prs"]["open"]}
    result["attention"] = attention(result)
    result["look"] = look(result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--since", help="start of the window (ISO), e.g. `synapsidian when done-window`'s start")
    parser.add_argument("--now")
    parser.add_argument("--project", help="only this project (by title)")
    parser.add_argument("--state", help="`synapsidian note where`'s `state`: compare with earlier mornings")
    parser.add_argument("--record", action="store_true", help="add this morning to the history (needs --state)")
    parser.add_argument("--from-json", help="tests: canned gh answers instead of gh")
    args = parser.parse_args()
    if args.record and not args.state:
        fail(2, "--record needs --state")
    state = state_dir(args.state) if args.state else None
    since = parse_moment(args.since) if args.since else None
    if args.since and since is None:
        fail(2, f"--since {args.since!r} is not an ISO moment")
    now = parse_moment(args.now) or dt.datetime.now().astimezone()
    try:
        notes = json.loads(sys.stdin.read() or "{}").get("notes") or []
    except (ValueError, AttributeError) as exc:
        fail(2, f"stdin is not `synapsidian query notes` JSON: {exc}")

    wanted, without = targets(notes, args.project)
    skipped = [{**t, "skipped": f"over the cap of {MAX_REPOS} repositories"} for t in wanted[MAX_REPOS:]]
    wanted = wanted[:MAX_REPOS]
    src: Live = Fixture(args.from_json) if args.from_json else Live()
    gh = src.status() if wanted else "unused"
    out: dict[str, Any] = {"ok": True, "gh": gh, "user": src.user or None, "since": args.since}
    if gh not in {"ok", "unused"}:
        print(json.dumps({**out, "repos": [], "skipped": skipped, "without_github": without}, ensure_ascii=False))
        return
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda t: one(src, t, since, now), wanted))
    if state is not None:
        out["seen"] = seen.annotate(state, results + skipped, now.date().isoformat(), args.record)
    for r in results:
        r.pop("_hidden", None)
    skipped += [r for r in results if "skipped" in r]
    repos = sorted((r for r in results if "skipped" not in r), key=lambda r: (-len(r["attention"]), -len(r["look"])))
    print(json.dumps({**out, "repos": repos, "skipped": skipped, "without_github": without}, ensure_ascii=False))


if __name__ == "__main__":
    main()
