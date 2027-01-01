"""`synapsidian-projects task-prs`: merged pull requests logged in open tasks (D177)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from conftest import PROJECTS

SCRIPT = PROJECTS / "scripts" / "taskprs.py"
DAY = "2027-01-01"
ONE = "https://github.com/acme/web/pull/1"
TWO = "https://github.com/acme/web/pull/2"
MERGED = {"state": "MERGED", "mergedAt": "2026-12-27T11:28:00Z"}
OPEN = {"state": "OPEN", "mergedAt": None}
CLOSED = {"state": "CLOSED", "mergedAt": None}


def task(tmp_path: Path, log: str, context: str = "", number: int = 1) -> dict:
    path = tmp_path / f"T{number}.md"
    path.write_text(f"## Context\n\n{context}\n\n## Log\n{log}\n")
    return {"id": f"T{number}", "title": f"T{number} Ship it", "rel": path.name, "path": str(path)}


def run(tmp_path: Path, notes: list[dict], fixture: dict) -> dict:
    answers = tmp_path / "gh.json"
    answers.write_text(json.dumps(fixture))
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--date", DAY, "--from-json", str(answers)],
        input=json.dumps({"notes": notes}),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_a_merged_pull_request_is_marked_and_the_task_looks_done(tmp_path):
    out = run(tmp_path, [task(tmp_path, f"- 2026-12-26: [PR #1]({ONE}) (not merged)")], {"prs": {ONE: MERGED}})
    assert out["gh"] == "ok"
    [found] = out["tasks"]
    assert found["looks_done"] is True
    assert found["lines"] == [
        f"- {DAY}: merged: {ONE} (on 2026-12-27)",
        f"- {DAY}: looks done: no pull request in its log is still open (not closed)",
    ]


def test_the_lines_it_returned_stop_the_next_run(tmp_path):
    note = task(tmp_path, f"- 2026-12-26: PR {ONE}")
    first = run(tmp_path, [note], {"prs": {ONE: MERGED}})
    with Path(note["path"]).open("a") as handle:
        handle.write("\n".join(first["tasks"][0]["lines"]) + "\n")
    again = run(tmp_path, [note], {"prs": {ONE: MERGED}})
    assert again["tasks"] == [] and again["gh"] == "unused"


def test_an_open_or_unreadable_pull_request_keeps_the_task_from_looking_done(tmp_path):
    log = f"- 2026-12-26: PR {ONE}\n- 2026-12-26: PR {TWO}"
    for other in (OPEN, None):
        out = run(tmp_path, [task(tmp_path, log)], {"prs": {ONE: MERGED, TWO: other}})
        [found] = out["tasks"]
        assert found["looks_done"] is False
        assert found["lines"] == [f"- {DAY}: merged: {ONE} (on 2026-12-27)"]
    assert out["skipped"] == [{"url": TWO, "reason": "not readable with gh"}]


def test_a_pull_request_closed_unmerged_does_not_hold_the_task_open(tmp_path):
    log = f"- 2026-12-26: PR {ONE}\n- 2026-12-27: PR {TWO}"
    out = run(tmp_path, [task(tmp_path, log)], {"prs": {ONE: CLOSED, TWO: MERGED}})
    assert out["tasks"][0]["looks_done"] is True


def test_looks_done_is_added_once_a_day_and_again_after_a_later_merge(tmp_path):
    for day, count in ((DAY, 1), ("2026-12-26", 2)):
        log = f"- {day}: looks done: shipped (not closed)\n- 2026-12-26: PR {ONE}"
        out = run(tmp_path, [task(tmp_path, log)], {"prs": {ONE: MERGED}})
        assert len(out["tasks"][0]["lines"]) == count


def test_only_the_log_is_read_and_without_it_gh_is_never_asked(tmp_path):
    out = run(tmp_path, [task(tmp_path, "- 2026-12-26: started", context=f"Do it like {ONE}")], {"gh": "missing"})
    assert out == {"ok": True, "gh": "unused", "tasks": [], "skipped": []}


def test_no_gh_sign_in_is_a_status_not_an_error(tmp_path):
    out = run(tmp_path, [task(tmp_path, f"- 2026-12-26: PR {ONE}")], {"gh": "not signed in"})
    assert out["ok"] is True and out["gh"] == "not signed in" and out["tasks"] == []


def test_the_evening_run_may_call_it(tmp_path):
    skill = (PROJECTS.parent / "synapsidian" / "skills" / "evening" / "SKILL.md").read_text()
    assert "Bash(synapsidian-projects task-prs *)" in skill
    hook = (PROJECTS / "references" / "hook-evening.md").read_text()
    assert "synapsidian-projects task-prs --date" in hook
