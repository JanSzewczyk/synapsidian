"""`synapsidian-projects repo-brief`: what needs the user on GitHub in the projects' repositories (D168)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from conftest import PROJECTS

SCRIPT = PROJECTS / "scripts" / "github.py"
NOW = "2026-11-30T09:00+01:00"
SINCE = "2026-11-27T09:00+01:00"


def hub(title: str, repo: str | None, status: str = "active") -> dict:
    return {"type": "project", "title": title, "status": status, "repo": repo, "path": f"Projects/{title}/{title}.md"}


def run(notes: list[dict], fixture: dict | None, tmp_path: Path, *args: str) -> dict:
    cmd = [sys.executable, str(SCRIPT), "--now", NOW, "--since", SINCE, *args]
    if fixture is not None:
        path = tmp_path / "gh.json"
        path.write_text(json.dumps(fixture))
        cmd += ["--from-json", str(path)]
    proc = subprocess.run(cmd, input=json.dumps({"notes": notes}), capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def repo_answers(**over: object) -> dict:
    base: dict = {"repo": {"default_branch": "main", "html_url": "https://github.com/acme/web", "stargazers_count": 5}}
    return base | over


def test_only_open_projects_with_a_github_repository_are_read(tmp_path):
    notes = [
        hub("Web", "https://github.com/acme/web"),
        hub("Paused", "git@github.com:acme/paused.git", status="paused"),
        hub("Done", "https://github.com/acme/done", status="done"),
        hub("Dropped", "https://github.com/acme/dropped", status="dropped"),
        hub("Gitlab", "https://gitlab.com/acme/other"),
        hub("Garden", None),
        hub("Web again", "https://github.com/ACME/web.git"),
    ]
    fixture = {"user": "me", "repos": {"acme/web": repo_answers(), "acme/paused": repo_answers()}}
    out = run(notes, fixture, tmp_path)
    assert [(r["project"], r["repo"]) for r in out["repos"]] == [("Web", "acme/web"), ("Paused", "acme/paused")]
    assert out["without_github"] == ["Gitlab", "Garden"]
    only = run(notes, fixture, tmp_path, "--project", "paused")
    assert [r["repo"] for r in only["repos"]] == ["acme/paused"]


def test_a_local_path_hub_is_read_through_its_origin(tmp_path):
    clone = tmp_path / "clone"
    clone.mkdir()
    subprocess.run(["git", "init", "-q", str(clone)], check=True)
    subprocess.run(["git", "-C", str(clone), "remote", "add", "origin", "git@github.com:acme/local.git"], check=True)
    out = run([hub("Local", str(clone))], {"repos": {"acme/local": repo_answers()}}, tmp_path)
    assert [r["repo"] for r in out["repos"]] == ["acme/local"]


def test_no_gh_sign_in_is_a_status_not_an_error(tmp_path):
    out = run([hub("Web", "https://github.com/acme/web")], {"gh": "not signed in"}, tmp_path)
    assert out["ok"] is True and out["gh"] == "not signed in" and out["repos"] == []


def test_no_repositories_never_calls_gh(tmp_path):
    out = run([hub("Garden", None)], {"gh": "missing"}, tmp_path)
    assert out["gh"] == "unused" and out["repos"] == [] and out["without_github"] == ["Garden"]


def test_archived_and_unreadable_repositories_are_skipped(tmp_path):
    notes = [hub("Old", "https://github.com/acme/old"), hub("Gone", "https://github.com/acme/gone")]
    fixture = {"repos": {"acme/old": {"repo": {"archived": True}}, "acme/gone": {"repo": "denied"}}}
    out = run(notes, fixture, tmp_path)
    assert out["repos"] == []
    reasons = {s["repo"]: s["skipped"] for s in out["skipped"]}
    assert reasons["acme/old"] == "archived on GitHub" and reasons["acme/gone"].startswith("not readable")


def test_pull_requests_are_grouped_and_escalated_like_the_work_brief(tmp_path):
    failing = {
        "number": 7,
        "title": "Fix login",
        "url": "u7",
        "createdAt": "2026-11-20T10:00Z",
        "statusCheckRollup": [{"conclusion": "FAILURE"}],
        "commits": [{"committedDate": "2026-11-21T10:00Z"}],
    }
    ready = {
        "number": 8,
        "title": "Docs",
        "url": "u8",
        "createdAt": "2026-11-29T10:00Z",
        "reviewDecision": "APPROVED",
        "statusCheckRollup": [{"conclusion": "SUCCESS"}],
        "latestReviews": [{"author": {"login": "alex"}, "state": "APPROVED", "submittedAt": "2026-11-29T12:00Z"}],
    }
    answers = repo_answers(
        mine=[failing, ready],
        requested=[{"number": 9, "title": "Review me", "url": "u9", "createdAt": "2026-11-24T10:00Z"}],
        merged=[
            {"number": 5, "title": "Old", "url": "u5", "mergedAt": "2026-11-26T10:00Z"},
            {"number": 6, "title": "New", "url": "u6", "mergedAt": "2026-11-28T10:00Z"},
        ],
        open_prs=[{"author": {"login": "dependabot[bot]"}}, {"author": {"login": "app/renovate"}}, {"author": {}}],
    )
    prs = run([hub("Web", "https://github.com/acme/web")], {"repos": {"acme/web": answers}}, tmp_path)["repos"][0]
    prs = prs["prs"]
    assert [p["number"] for p in prs["stuck"]] == [7] and prs["stuck"][0]["escalate"] is True
    assert [p["number"] for p in prs["ready"]] == [8]
    assert [p["number"] for p in prs["waiting_on_me"]] == [9]
    assert {p["number"] for p in prs["escalate"]} == {7, 9}
    assert [p["number"] for p in prs["merged"]] == [6]
    assert prs["bots"] == 2 and prs["open"] == 3


def test_issues_assigned_new_flagged_stale_and_unanswered_mentions(tmp_path):
    issues = [
        {"number": 1, "title": "Mine", "url": "i1", "assignees": [{"login": "Me"}], "author": {"login": "me"},
         "createdAt": "2026-11-01T10:00Z", "updatedAt": "2026-11-29T10:00Z"},
        {"number": 2, "title": "Crash", "url": "i2", "labels": [{"name": "Bug"}], "author": {"login": "alex"},
         "createdAt": "2026-11-28T10:00Z", "updatedAt": "2026-11-28T10:00Z"},
        {"number": 3, "title": "Ancient", "url": "i3", "author": {"login": "alex"},
         "createdAt": "2026-01-01T10:00Z", "updatedAt": "2026-02-01T10:00Z"},
        {"number": 4, "title": "Bot", "url": "i4", "author": {"login": "renovate[bot]"},
         "createdAt": "2026-11-28T10:00Z", "updatedAt": "2026-11-28T10:00Z"},
    ]  # fmt: skip
    mentions = [
        {"number": 10, "title": "Question", "html_url": "m10", "user": {"login": "alex"}},
        {"number": 11, "title": "Answered", "html_url": "m11", "user": {"login": "alex"}},
        {"number": 12, "title": "Fresh", "html_url": "m12", "user": {"login": "sam"}, "pull_request": {}},
    ]
    comments = {"10": [{"user": {"login": "me"}}, {"user": {"login": "alex"}}], "11": [{"user": {"login": "me"}}]}
    answers = repo_answers(issues=issues, mentions=mentions, comments=comments)
    fixture = {"user": "me", "repos": {"acme/web": answers}}
    out = run([hub("Web", "https://github.com/acme/web")], fixture, tmp_path)["repos"][0]
    got = out["issues"]
    assert [i["number"] for i in got["assigned"]] == [1]
    assert [i["number"] for i in got["new"]] == [2]
    assert [i["number"] for i in got["flagged"]] == [2] and got["flagged"][0]["labels"] == ["Bug"]
    assert got["stale"] == 1 and got["open"] == 4
    assert [(m["number"], m["by"], m["pull_request"]) for m in got["mentions"]] == [
        (10, "alex", False),
        (12, "sam", True),
    ]
    assert {a["kind"] for a in out["attention"]} == {"mention"}


def test_ci_releases_security_discussions_and_milestones(tmp_path):
    answers = repo_answers(
        repo={"default_branch": "trunk", "html_url": "https://github.com/acme/web", "has_discussions": True},
        runs=[
            {"workflowName": "CI", "conclusion": "failure", "status": "completed", "url": "r1"},
            {"workflowName": "Docs", "conclusion": "success", "status": "completed", "url": "r2"},
            {"workflowName": "Docs", "conclusion": "failure", "status": "completed", "url": "r3"},
            {"workflowName": "Lint", "conclusion": None, "status": "in_progress", "url": "r4"},
        ],
        releases=[
            {"tagName": "v2", "publishedAt": "2026-11-29T10:00Z", "isLatest": True},
            {"tagName": "v1", "publishedAt": "2026-10-01T10:00Z"},
        ],
        ahead_by=4,
        dependabot=[{"security_advisory": {"severity": "critical"}}, {"security_vulnerability": {"severity": "low"}}],
        code_scanning="denied",
        secret_scanning=[{"number": 1}],
        discussions=[
            {"number": 1, "title": "Idea", "url": "d1", "createdAt": "2026-11-28T10:00Z", "author": {"login": "alex"},
             "comments": {"totalCount": 0}, "category": {"isAnswerable": False}},
            {"number": 2, "title": "Help", "url": "d2", "createdAt": "2026-11-28T10:00Z", "author": {"login": "sam"},
             "comments": {"totalCount": 2}, "category": {"isAnswerable": True}, "isAnswered": True},
        ],
        milestones=[
            {"title": "1.0", "html_url": "ms1", "due_on": "2026-11-25T08:00Z", "open_issues": 2, "closed_issues": 5},
            {"title": "2.0", "html_url": "ms2", "due_on": "2027-03-01T08:00Z"},
        ],
    )  # fmt: skip
    out = run([hub("Web", "https://github.com/acme/web")], {"user": "me", "repos": {"acme/web": answers}}, tmp_path)
    r = out["repos"][0]
    assert r["ci"] == {"branch": "trunk", "workflows": 2, "failing": [
        {"workflow": "CI", "url": "r1", "at": None, "conclusion": "failure"}]}  # fmt: skip
    assert r["releases"]["latest"]["tag"] == "v2" and [x["tag"] for x in r["releases"]["new"]] == ["v2"]
    assert r["releases"]["commits_since_latest"] == 4
    assert r["security"] == {
        "dependabot": {"critical": 1, "low": 1}, "code_scanning": None, "secret_scanning": 1, "code_quality": {},
    }  # fmt: skip
    assert [d["number"] for d in r["discussions"]] == [1]
    assert [(m["title"], m["overdue"]) for m in r["milestones"]] == [("1.0", True)]
    assert [a["kind"] for a in r["attention"]] == ["ci", "security", "milestone"]
    assert r["attention"][1]["text"] == "Security: Dependabot critical 1 · low 1 · Secrets 1"
    assert r["errors"] == []


def alerts(*levels: str) -> list[dict]:
    return [{"security_advisory": {"severity": level}} for level in levels]


def one_repo(tmp_path: Path, **answers: object) -> dict:
    fixture = {"user": "me", "repos": {"acme/web": repo_answers(**answers)}}
    return run([hub("Web", "https://github.com/acme/web")], fixture, tmp_path)["repos"][0]


def look_texts(r: dict, kind: str) -> list[str]:
    return [x["text"] for x in r["look"] if x["kind"] == kind]


def test_lesser_alerts_are_worth_a_look_with_every_count(tmp_path):
    r = one_repo(
        tmp_path,
        dependabot=alerts("low", "medium", "low"),
        code_scanning=[{"rule": {"security_severity_level": "medium"}}],
    )
    assert r["attention"] == []
    assert look_texts(r, "security") == ["Security: Dependabot medium 1 · low 2 · Code scanning medium 1"]


def test_serious_alerts_go_to_attention_with_the_whole_breakdown(tmp_path):
    r = one_repo(tmp_path, dependabot=alerts("high", "medium", "high"), secret_scanning=[{"number": 1}])
    assert [a["text"] for a in r["attention"]] == ["Security: Dependabot high 2 · medium 1 · Secrets 1"]
    assert look_texts(r, "security") == []


def test_unreadable_alerts_are_flagged_and_unreadable_code_quality_is_not(tmp_path):
    r = one_repo(tmp_path, dependabot="denied", code_scanning="denied", code_quality="denied")
    assert look_texts(r, "unmonitored") == [
        "Dependabot and code scanning not readable: off, or the token may not read it"
    ]
    assert look_texts(r, "code_quality") == [] and r["security"]["code_quality"] is None


def test_code_quality_findings_are_counted(tmp_path):
    findings = [{"rule": {"severity": "warning"}}, {"rule": {"severity": "error"}}, {"rule": {"severity": "warning"}}]
    r = one_repo(tmp_path, code_quality=findings)
    assert look_texts(r, "code_quality") == ["Code quality: 3 findings (error 1 · warning 2)"]


def test_a_failing_code_quality_read_keeps_the_alerts(tmp_path):
    r = one_repo(tmp_path, dependabot=alerts("low"), code_quality="error")
    assert r["security"]["dependabot"] == {"low": 1} and r["security"]["code_quality"] is None and r["errors"] == []


def test_a_failing_security_read_is_not_called_unmonitored(tmp_path):
    r = one_repo(tmp_path, dependabot="error")
    assert r["errors"] == ["security: dependabot failed"] and look_texts(r, "unmonitored") == []


def test_nothing_to_look_at_is_empty(tmp_path):
    r = one_repo(tmp_path, releases=[{"tagName": "v1", "publishedAt": "2026-11-29T10:00Z"}], ahead_by=7)
    assert r["attention"] == [] and r["look"] == []


def test_look_leaves_out_assigned_issues_and_caps_each_kind(tmp_path):
    def issue(number: int, **over: object) -> dict:
        at = "2026-11-29T10:00Z"
        base = {"number": number, "title": f"I{number}", "url": f"i{number}", "labels": [], "assignees": [],
                "author": {"login": "alex"}, "createdAt": at, "updatedAt": at}  # fmt: skip
        return base | over

    found = [issue(1, assignees=[{"login": "me"}]), *[issue(n) for n in range(2, 9)]]
    r = one_repo(tmp_path, issues=found)
    assert look_texts(r, "issue") == [*[f"#{n} I{n} (new)" for n in range(2, 7)], "+2 more"]


def test_the_busiest_repository_comes_first(tmp_path):
    fixture = {
        "repos": {"acme/calm": repo_answers(), "acme/busy": repo_answers(dependabot=alerts("critical"))},
    }
    notes = [hub("Calm", "https://github.com/acme/calm"), hub("Busy", "https://github.com/acme/busy")]
    assert [r["project"] for r in run(notes, fixture, tmp_path)["repos"]] == ["Busy", "Calm"]


def test_one_failing_part_does_not_lose_the_rest(tmp_path):
    answers = repo_answers(
        issues="error", runs=[{"workflowName": "CI", "conclusion": "success", "status": "completed"}]
    )
    r = run([hub("Web", "https://github.com/acme/web")], {"repos": {"acme/web": answers}}, tmp_path)["repos"][0]
    assert r["errors"] == ["issues: issues failed"] and r["issues"]["open"] == 0 and r["ci"]["workflows"] == 1


def test_the_command_is_wired_into_the_add_on():
    text = (PROJECTS / "bin" / "synapsidian-projects").read_text()
    assert 'repo-brief) exec "$root/scripts/run.sh" "$root/scripts/github.py"' in text
    hook = subprocess.run(
        [str(PROJECTS / "bin" / "synapsidian-projects"), "hook", "morning"], capture_output=True, text=True
    )
    assert hook.returncode == 0 and "repo-brief" in hook.stdout and "D96" in hook.stdout


# --- what earlier mornings saw (D172) ------------------------------------------------------------


def issue(number: int, **over: object) -> dict:
    at = "2026-11-29T10:00Z"
    base = {"number": number, "title": f"I{number}", "url": f"i{number}", "labels": [], "assignees": [],
            "author": {"login": "alex"}, "createdAt": at, "updatedAt": at}  # fmt: skip
    return base | over


def bug(number: int) -> dict:
    """An old issue labelled as a bug: listed as flagged, never as new."""
    return issue(number, labels=[{"name": "Bug"}], createdAt="2026-10-01T10:00Z")


def history(tmp_path: Path, since: str, until: str) -> dict:
    proc = subprocess.run(
        [str(PROJECTS / "bin" / "synapsidian-projects"), "repo-history", "--state", str(tmp_path / "state"),
         "--since", since, "--until", until],
        capture_output=True, text=True,
    )  # fmt: skip
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def morning(tmp_path: Path, day: str, record: bool = True, **answers: object) -> dict:
    state = tmp_path / "state"
    args = ["--now", f"{day}T09:00+01:00", "--state", str(state), *(["--record"] if record else [])]
    fixture = {"user": "me", "repos": {"acme/web": repo_answers(**answers)}}
    return run([hub("Web", "https://github.com/acme/web")], fixture, tmp_path, *args)


def ages(out: dict, part: str = "look") -> dict[str, str]:
    return {x["text"]: x.get("age") for x in out["repos"][0][part]} if out["repos"] else {}


def test_the_first_morning_marks_nothing_new_and_the_next_one_does(tmp_path):
    first = morning(tmp_path, "2026-12-01", issues=[issue(2)])
    assert first["seen"] == {"previous": None, "recorded": True}
    assert ages(first) == {"#2 I2 (new)": ""} and first["repos"][0]["look"][0]["since"] == "2026-12-01"
    second = morning(tmp_path, "2026-12-02", issues=[issue(2), bug(3), issue(4)])
    assert second["seen"]["previous"] == "2026-12-01"
    # an issue opened since the last run already says (new) in its text: no second "new"
    assert ages(second) == {"#2 I2 (new)": "", "#3 I3 (flagged: Bug)": "new", "#4 I4 (new)": ""}
    # 2026-12-03 had no morning run: the run goes on, counted in calendar days
    fourth = morning(tmp_path, "2026-12-04", issues=[issue(2), bug(3)])
    assert ages(fourth) == {"#2 I2 (new)": "since 2026-12-01", "#3 I3 (flagged: Bug)": "since 2026-12-02"}


def test_an_entry_missing_one_morning_starts_again(tmp_path):
    morning(tmp_path, "2026-12-01", issues=[bug(2)])
    morning(tmp_path, "2026-12-02", issues=[])
    again = morning(tmp_path, "2026-12-03", issues=[bug(2)])
    assert ages(again) == {"#2 I2 (flagged: Bug)": "new"} and again["repos"][0]["look"][0]["since"] == "2026-12-03"


def test_a_second_run_the_same_morning_changes_nothing(tmp_path):
    morning(tmp_path, "2026-12-01", issues=[issue(2)], dependabot=alerts("low"))
    once = morning(tmp_path, "2026-12-02", issues=[issue(2), bug(3)], dependabot=alerts("low", "low"))
    twice = morning(tmp_path, "2026-12-02", issues=[issue(2), bug(3)], dependabot=alerts("low", "low"))
    assert ages(once) == ages(twice)
    assert ages(once) == {
        "Security: Dependabot low 2": "was: Security: Dependabot low 1",
        "#2 I2 (new)": "",
        "#3 I3 (flagged: Bug)": "new",
    }


def test_a_single_thing_seen_for_a_week_moves_to_attention_and_counts_only_age(tmp_path):
    seen_all_week = {
        "issues": [issue(2)],
        "dependabot": alerts("low"),
        "open_prs": [{"author": {"login": "dependabot"}}],
    }
    morning(tmp_path, "2026-12-01", **seen_all_week)
    sixth = morning(tmp_path, "2026-12-07", **seen_all_week)
    assert [x["kind"] for x in sixth["repos"][0]["attention"]] == []
    week = morning(tmp_path, "2026-12-08", **seen_all_week)
    r = week["repos"][0]
    assert [(x["text"], x["age"], x["escalated"]) for x in r["attention"]] == [("#2 I2 (new)", "for 7 days", True)]
    assert {x["kind"]: x["age"] for x in r["look"]} == {"security": "since 2026-12-01", "bots": "since 2026-12-01"}


def test_security_moving_to_attention_keeps_its_run(tmp_path):
    morning(tmp_path, "2026-12-01", dependabot=alerts("low"))
    worse = morning(tmp_path, "2026-12-03", dependabot=alerts("low", "high"))
    assert [(x["kind"], x["since"], x["age"]) for x in worse["repos"][0]["attention"]] == [
        ("security", "2026-12-01", "since 2026-12-01, was: Security: Dependabot low 1")
    ]


def test_an_entry_cut_by_the_cap_keeps_its_run(tmp_path):
    morning(tmp_path, "2026-12-01", issues=[issue(n) for n in range(2, 9)])
    later = morning(tmp_path, "2026-12-03", issues=[issue(n) for n in range(5, 9)])
    assert ages(later)["#7 I7 (new)"] == "since 2026-12-01"
    capped_again = morning(tmp_path, "2026-12-04", issues=[issue(n) for n in range(2, 10)])
    assert ages(capped_again)["+3 more"] is None  # a count line gets no age


def test_a_repository_read_in_part_keeps_what_the_previous_morning_saw(tmp_path):
    morning(tmp_path, "2026-12-01", issues=[issue(2)])
    morning(tmp_path, "2026-12-02", issues="error")
    back = morning(tmp_path, "2026-12-03", issues=[issue(2)])
    assert ages(back) == {"#2 I2 (new)": "since 2026-12-01"}


def test_a_failing_part_keeps_only_its_own_entries(tmp_path):
    morning(tmp_path, "2026-12-01", issues=[bug(2)], mine=[], open_prs=[{"author": {"login": "dependabot"}}])
    morning(tmp_path, "2026-12-02", issues=[], mine="error")  # the issue closed, the PR read failed
    got = {i["text"]: i["mornings_seen"] for i in history(tmp_path, "2026-12-01", "2026-12-02")["projects"][0]["items"]}
    assert got == {"#2 I2 (flagged: Bug)": 1, "Dependency bot PRs open: 1": 2}


def test_a_skipped_repository_is_no_longer_watched(tmp_path):
    morning(tmp_path, "2026-12-01", issues=[bug(2)])
    for day in ("2026-12-02", "2026-12-03"):
        morning(tmp_path, day, repo={"archived": True})
    item = history(tmp_path, "2026-12-01", "2026-12-03")["projects"][0]["items"][0]
    assert (item["mornings_seen"], item["open"]) == (1, False)


def test_without_record_nothing_is_written_and_without_state_nothing_is_added(tmp_path):
    out = morning(tmp_path, "2026-12-01", record=False, issues=[issue(2)])
    assert out["seen"] == {"previous": None, "recorded": False} and not (tmp_path / "state").exists()
    plain = run([hub("Web", "https://github.com/acme/web")],
                {"repos": {"acme/web": repo_answers(issues=[issue(2)])}}, tmp_path)  # fmt: skip
    assert "seen" not in plain and set(plain["repos"][0]["look"][0]) == {"kind", "key", "text", "url"}


def test_record_needs_state(tmp_path):
    proc = subprocess.run([sys.executable, str(SCRIPT), "--record"], input="{}", capture_output=True, text=True)
    assert proc.returncode == 2 and "--state" in proc.stdout


def test_history_counts_the_mornings_each_entry_was_seen(tmp_path):
    morning(tmp_path, "2026-12-01", issues=[issue(2), issue(3)])
    morning(tmp_path, "2026-12-02", issues=[issue(2)])
    morning(tmp_path, "2026-12-04", issues=[issue(2), *[issue(n) for n in range(10, 17)]])
    morning(tmp_path, "2026-12-08", issues=[issue(3)])
    out = history(tmp_path, "2026-12-01", "2026-12-07")
    assert out["mornings"] == 3 and [p["project"] for p in out["projects"]] == ["Web"]
    items = out["projects"][0]["items"]
    got = {i["text"]: (i["mornings_seen"], i["first"], i["last"], i["open"]) for i in items}
    assert items[0]["text"] == "#2 I2 (new)" and items[-1]["text"] == "#3 I3 (new)"
    assert got["#2 I2 (new)"] == (3, "2026-12-01", "2026-12-04", True)
    assert got["#3 I3 (new)"] == (1, "2026-12-01", "2026-12-01", False)
    assert got["#16 I16 (new)"] == (1, "2026-12-04", "2026-12-04", True)  # cut by the cap, still counted
    assert "+3 more" not in got and len(items) == 9


def test_history_refuses_a_bad_date(tmp_path):
    proc = subprocess.run(
        [str(PROJECTS / "bin" / "synapsidian-projects"), "repo-history", "--state", str(tmp_path),
         "--since", "monday", "--until", "2026-12-07"],
        capture_output=True, text=True,
    )  # fmt: skip
    assert proc.returncode == 2 and "monday" in proc.stdout
