#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""The user's commits and merged pull requests of one day in the active projects (D174), read only.

  repolog.py [--date 2026-10-13] [--state DIR] [--exclude PATH ...] [--from-json FILE]

Reads `synapsidian query notes --type project --where status=active` JSON on stdin. Each hub's
`repo` is read where this device has it: a local path, or the clone `synapsidian-projects repo`
mapped to its URL under --state (`synapsidian note where`'s `state`). The clone gives the commits
of every branch it knows, authored that day with its `user.email`, merges left out, narrowed to the
hub's `path`; nothing is fetched. A github.com repository also gives, through `gh`, the user's pull
requests merged that day, and, without a clone, the commits on its default branch. A commit that
only repeats a merged pull request (its title, or `(#n)`) is left out.

--exclude names a folder or glob kept off the record (`activity`'s `off_record`): a clone under one
is not read at all.

The output holds `repos` (only those with something: `project`, `repo`, `commits` of `{sha,
subject}`, `merged` of `{number, title, url}`, `more` commits beyond MAX_COMMITS) and `skipped`
(`{project, reason}`: what could not be read). `gh` missing is not an error. Exit 2 = bad input.
"""

from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import re
import sys
from pathlib import Path
from typing import Any

import github
from projects import fail, git, is_url, link_title
from repos import key_of, load, names, state_dir, toplevel

MAX_COMMITS = 30
NUMBERED = re.compile(r"\s*\(#(\d+)\)\s*$")


class Reads(github.Live):
    """The two reads the repository brief doesn't make."""

    def get(self, repo: str, what: str, **kw: Any) -> Any:
        match what:
            case "merged_on":
                day: dt.date = kw["day"]
                # GitHub searches dates in UTC: take a day either side and keep the local one.
                around = f"{day - dt.timedelta(days=1)}..{day + dt.timedelta(days=1)}"
                return self.run("pr", "list", "--repo", repo, "--state", "merged", "--author", "@me",
                                "--search", f"merged:{around}", "--json", "number,title,url,mergedAt",
                                "--limit", "50")  # fmt: skip
            case "my_commits":
                start, end = day_bounds(kw["day"])
                extra = ["-f", f"path={kw['path']}"] if kw.get("path") else []
                return self.run("api", "-X", "GET", f"repos/{repo}/commits", "-f", f"author={self.user}", "-f",
                                f"since={start}", "-f", f"until={end}", "-f", "per_page=100", *extra)  # fmt: skip
        return super().get(repo, what, **kw)


def day_bounds(day: dt.date) -> tuple[str, str]:
    start = dt.datetime.combine(day, dt.time.min).astimezone()
    end = dt.datetime.combine(day, dt.time.max).astimezone()
    return start.isoformat(timespec="seconds"), end.isoformat(timespec="seconds")


def excluded(folder: Path, patterns: list[str]) -> bool:
    """The core's `session_exclude_paths` match, on the folder as given."""
    path = str(folder)
    for raw in patterns:
        pattern = str(Path(raw).expanduser())
        if any(ch in pattern for ch in "*?[") and fnmatch.fnmatch(path, pattern):
            return True
        if path == pattern or path.startswith(pattern.rstrip("/") + "/"):
            return True
    return False


def hub_path(note: dict[str, Any]) -> str:
    """The hub's `path` field. `query notes` puts the note's file under the same key without one."""
    value = str(note.get("path") or "")
    return "" if value.endswith(".md") else value


def locate(repo: str, path: str, state: Path | None) -> tuple[Path | None, str]:
    """(the clone on this device or None, the folder inside it to narrow to)."""
    sub = path.strip(" /")
    sub = "" if sub == "." else sub
    if not is_url(repo):
        given = Path(repo).expanduser()
        top = toplevel(given) if given.is_absolute() else None
        if top is None:
            return None, sub
        inside = given.resolve().relative_to(top.resolve()).as_posix()
        return top, "/".join(p for p in ("" if inside == "." else inside, sub) if p)
    key = key_of(repo)
    if key is None or state is None:
        return None, sub
    mapped = (load(state)["repos"].get(key) or {}).get("path")
    top = toplevel(Path(mapped)) if mapped else None
    return (top if top is not None and names(top, key) else None), sub


def clone_commits(clone: Path, day: dt.date, sub: str) -> list[dict[str, str]] | None:
    """The clone's user's commits authored on `day`; None when it has no `user.email`."""
    email = git(clone, "config", "user.email", check=False).strip()
    if not email:
        return None
    # --since cuts by commit date, never earlier than the author date the day is matched on.
    out = git(clone, "log", "--no-merges", "--branches", "--remotes", f"--since={day.isoformat()} 00:00:00",
              "--fixed-strings", f"--author=<{email}>", "--date=format-local:%Y-%m-%d", "--format=%h%x09%ad%x09%s",
              "--", sub or ".", check=False)  # fmt: skip
    rows = (line.split("\t", 2) for line in out.splitlines() if line.count("\t") >= 2)
    return [{"sha": sha, "subject": subject} for sha, date, subject in rows if date == day.isoformat()]


def merged_on(src: github.Live, slug: str, day: dt.date) -> list[dict[str, Any]]:
    found = []
    for pr in src.get(slug, "merged_on", day=day) or []:
        when = github.parse_moment(pr.get("mergedAt"))
        if when and when.date() == day:
            found.append({"number": pr["number"], "title": pr["title"], "url": pr["url"]})
    return found


def remote_commits(src: github.Live, slug: str, day: dt.date, sub: str) -> list[dict[str, str]]:
    rows = []
    for c in src.get(slug, "my_commits", day=day, path=sub) or []:
        if len(c.get("parents") or []) > 1:
            continue
        subject = str((c.get("commit") or {}).get("message") or "").split("\n", 1)[0]
        rows.append({"sha": str(c.get("sha") or "")[:7], "subject": subject})
    return rows


def beyond(commits: list[dict[str, str]], merged: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Commits that say more than the merged pull requests, one per subject (branches repeat them)."""
    numbers = {pr["number"] for pr in merged}
    seen = {pr["title"].strip().casefold() for pr in merged}
    kept = []
    for commit in commits:
        tail = NUMBERED.search(commit["subject"])
        subject = NUMBERED.sub("", commit["subject"]).strip().casefold()
        if (tail and int(tail.group(1)) in numbers) or subject in seen:
            continue
        seen.add(subject)
        kept.append(commit)
    return kept


def day_log(
    notes: list[dict[str, Any]], day: dt.date, state: Path | None, patterns: list[str], src: github.Live
) -> dict[str, Any]:
    repos: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    gh: str | None = None
    done: set[tuple[str, str]] = set()  # (repository, folder) read
    pulled: set[str] = set()  # repositories whose pull requests are listed

    for note in notes:
        if note.get("type", "project") != "project" or str(note.get("status") or "").lower() != "active":
            continue
        title = link_title(note.get("title")) or Path(str(note.get("rel") or "")).stem
        repo = str(note.get("repo") or "").strip()
        if not repo:
            continue

        def skip(reason: str, project: str = title) -> None:
            skipped.append({"project": project, "reason": reason})

        clone, sub = locate(repo, hub_path(note), state)
        if clone is not None and excluded(clone / sub, patterns):
            continue
        slug = github.github_repo(repo if is_url(repo) else str(clone or repo))
        key = ((slug or str(clone or repo)).casefold(), sub)
        if key in done:
            continue
        done.add(key)

        merged: list[dict[str, Any]] = []
        commits: list[dict[str, str]] = []
        if slug:
            gh = gh or src.status()
            if gh != "ok":
                skip(f"gh {gh}: no pull requests")
        try:
            if clone is not None:
                mine = clone_commits(clone, day, sub)
                if mine is None:
                    skip(f"no git user.email in {clone}")
                commits = mine or []
            elif slug and gh == "ok":
                commits = remote_commits(src, slug, day, sub)
            elif not slug:
                skip("no clone of the repository on this device")
            if slug and gh == "ok":
                found = merged_on(src, slug, day)
                commits = beyond(commits, found)
                merged = [] if slug.casefold() in pulled else found
                pulled.add(slug.casefold())
            else:
                commits = beyond(commits, [])
        except (github.Denied, RuntimeError, json.JSONDecodeError) as exc:
            skip(str(exc).splitlines()[0] if str(exc) else "could not be read")
        if commits or merged:
            repos.append(
                {
                    "project": title,
                    "repo": slug or str(clone),
                    "commits": commits[:MAX_COMMITS],
                    "merged": merged,
                    "more": max(0, len(commits) - MAX_COMMITS),
                }
            )
    return {"ok": True, "date": day.isoformat(), "gh": gh or "unused", "repos": repos, "skipped": skipped}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--date", help="the day (default: today)")
    parser.add_argument("--state", help="`synapsidian note where`'s `state`: where mapped clones are kept")
    parser.add_argument("--exclude", action="append", default=[], help="a folder or glob kept off the record")
    parser.add_argument("--from-json", help="tests: canned gh answers instead of gh")
    args = parser.parse_args()
    try:
        day = dt.date.fromisoformat(args.date) if args.date else dt.date.today()
    except ValueError:
        fail(2, f"--date {args.date!r} is not YYYY-MM-DD")
    state = state_dir(args.state) if args.state else None
    try:
        notes = json.loads(sys.stdin.read() or "{}").get("notes") or []
    except (ValueError, AttributeError) as exc:
        fail(2, f"stdin is not `synapsidian query notes` JSON: {exc}")
    src = github.Fixture(args.from_json) if args.from_json else Reads()
    print(json.dumps(day_log(notes, day, state, args.exclude, src), ensure_ascii=False))


if __name__ == "__main__":
    main()
