"""`synapsidian-projects repo-log`: the day's commits and merged pull requests in the active projects (D174)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from conftest import PROJECTS

SCRIPT = PROJECTS / "scripts" / "repolog.py"
DAY = "2026-03-10"
ME = "me@example.com"


def git(repo: Path, *args: str, day: str = DAY, author: str = ME) -> None:
    stamp = f"{day}T12:00:00"
    env = {**os.environ, "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp, "GIT_AUTHOR_EMAIL": author,
           "GIT_AUTHOR_NAME": "Someone"}  # fmt: skip
    subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=True, env=env)


def commit(repo: Path, subject: str, file: str = "a.txt", **kw: str) -> None:
    path = repo / file
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        handle.write(f"{subject}\n")
    git(repo, "add", file)
    git(repo, "commit", "-q", "-m", subject, **kw)


def clone(tmp_path: Path, origin: str | None = None) -> Path:
    repo = tmp_path / "clone"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    git(repo, "config", "user.email", ME)
    git(repo, "config", "user.name", "Me")
    if origin:
        git(repo, "remote", "add", "origin", origin)
    return repo


def hub(title: str, repo: str | Path, status: str = "active", path: str | None = None) -> dict:
    note = {"type": "project", "title": title, "status": status, "repo": str(repo), "rel": f"Projects/{title}.md"}
    return note | {"path": path or f"/vault/Projects/{title}.md"}


def run(notes: list[dict], tmp_path: Path, *args: str, gh: dict | None = None) -> dict:
    fixture = tmp_path / "gh.json"
    fixture.write_text(json.dumps(gh or {"gh": "missing"}))
    cmd = [sys.executable, str(SCRIPT), "--date", DAY, "--from-json", str(fixture), *args]
    proc = subprocess.run(cmd, input=json.dumps({"notes": notes}), capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads(proc.stdout)


def subjects(out: dict) -> list[str]:
    return [c["subject"] for r in out["repos"] for c in r["commits"]]


def test_only_the_users_commits_of_the_day_on_any_branch(tmp_path):
    repo = clone(tmp_path)
    commit(repo, "yesterday", day="2026-03-09")
    commit(repo, "mine")
    commit(repo, "someone else's", author="other@example.com")
    git(repo, "checkout", "-q", "-b", "feature")
    commit(repo, "on a branch")

    out = run([hub("Web", repo), hub("Paused", repo, status="paused")], tmp_path)
    assert sorted(subjects(out)) == ["mine", "on a branch"]
    assert out["repos"][0]["project"] == "Web" and out["skipped"] == [] and out["gh"] == "unused"


def test_the_hub_path_narrows_a_monorepo_and_off_record_folders_are_not_read(tmp_path):
    repo = clone(tmp_path)
    commit(repo, "app work", file="apps/web/a.txt")
    commit(repo, "elsewhere", file="apps/api/a.txt")

    assert subjects(run([hub("Web", repo, path="apps/web")], tmp_path)) == ["app work"]
    assert run([hub("Web", repo)], tmp_path, "--exclude", str(tmp_path))["repos"] == []
    assert run([hub("Web", repo)], tmp_path, "--exclude", f"{tmp_path}/cl*")["repos"] == []


def test_merged_pull_requests_replace_the_commits_that_repeat_them(tmp_path):
    repo = clone(tmp_path, "git@github.com:acme/web.git")
    commit(repo, "feat: add export (#7)")
    commit(repo, "Feature: Faster search")
    commit(repo, "docs: a note")
    merged = [
        {"number": 7, "title": "Feature: Export", "url": "u7", "mergedAt": f"{DAY}T10:00:00Z"},
        {"number": 8, "title": "Feature: Faster search", "url": "u8", "mergedAt": f"{DAY}T11:00:00Z"},
        {"number": 6, "title": "Older", "url": "u6", "mergedAt": "2026-03-08T11:00:00Z"},
    ]

    out = run([hub("Web", repo)], tmp_path, gh={"repos": {"acme/web": {"merged_on": merged}}})
    assert subjects(out) == ["docs: a note"]
    assert [p["number"] for p in out["repos"][0]["merged"]] == [7, 8]


def test_without_a_clone_the_default_branch_is_read_through_gh(tmp_path):
    commits = [
        {"sha": "abcdef012345", "commit": {"message": "fix: typo\n\nbody"}, "parents": [{}]},
        {"sha": "123456789abc", "commit": {"message": "Merge branch x"}, "parents": [{}, {}]},
    ]
    notes = [hub("Web", "https://github.com/acme/web"), hub("Other", "https://gitlab.com/acme/other")]

    out = run(notes, tmp_path, gh={"repos": {"acme/web": {"my_commits": commits}}})
    assert out["repos"] == [{"project": "Web", "repo": "acme/web", "merged": [], "more": 0,
                             "commits": [{"sha": "abcdef0", "subject": "fix: typo"}]}]  # fmt: skip
    assert out["skipped"] == [{"project": "Other", "reason": "no clone of the repository on this device"}]


def test_a_mapped_url_is_read_from_its_clone_and_no_gh_is_not_an_error(tmp_path):
    repo = clone(tmp_path, "git@github.com:acme/web.git")
    commit(repo, "local only")
    state = tmp_path / "state"
    mapping = {"repos": {"github.com/acme/web": {"path": str(repo)}}}
    (state / "synapsidian-projects").mkdir(parents=True)
    (state / "synapsidian-projects" / "repos.json").write_text(json.dumps(mapping))

    out = run([hub("Web", "https://github.com/acme/web")], tmp_path, "--state", str(state))
    assert subjects(out) == ["local only"]
    assert out["gh"] == "missing" and out["skipped"][0]["reason"] == "gh missing: no pull requests"


def test_the_evening_skill_may_run_each_command_its_hook_names():
    """D174: the evening run is unattended, so every synapsidian-projects command must be pre-approved."""
    proc = subprocess.run([str(PROJECTS / "bin" / "synapsidian-projects"), "hook", "evening"],
                          capture_output=True, text=True)  # fmt: skip
    assert proc.returncode == 0, proc.stderr
    skill = (PROJECTS.parent / "synapsidian" / "skills" / "evening" / "SKILL.md").read_text()
    allowed = next(line for line in skill.splitlines() if line.startswith("allowed-tools:"))
    for rule in ("command -v synapsidian-projects", "synapsidian-projects hook *", "synapsidian-projects repo-log *"):
        assert f"Bash({rule})" in allowed
    assert set(re.findall(r"synapsidian-projects (repo-log|repo-brief|progress|repo )", proc.stdout)) == {"repo-log"}
