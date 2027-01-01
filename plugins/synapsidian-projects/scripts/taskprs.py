#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Which pull requests logged in open tasks have been merged since (D177), read only, via `gh`.

  taskprs.py [--date D] [--from-json FILE]

Reads `synapsidian query notes --type task` JSON (the open tasks) on stdin and each note's `## Log`.
A pull request with no `- <date>: merged: <url>` line there is looked up with `gh pr view`.

Output: `tasks` holds only the tasks with something to add, each with `lines` to append under its
`## Log` as they are. `looks_done` is true when no logged pull request is still open or unreadable.
Nothing is written here: the evening run adds the lines and never closes a task on them.
`gh` is `ok`, `unused` (nothing to look up), `missing` or `not signed in`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

PR_URL = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")
MARKER = re.compile(r"^- \d{4}-\d{2}-\d{2}: merged: (\S+)", re.M)
GH_TIMEOUT = 30


class GhUnavailable(Exception):
    """`gh` can't answer anything: not installed or not signed in."""


def log_section(text: str) -> str:
    match = re.search(r"^## Log[ \t]*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    return match.group(1) if match else ""


def gh_view(url: str) -> dict[str, Any] | None:
    """`state` and `mergedAt` of a pull request, or None when this one can't be read."""
    if not shutil.which("gh"):
        raise GhUnavailable("missing")
    try:
        proc = subprocess.run(
            ["gh", "pr", "view", url, "--json", "state,mergedAt"],
            capture_output=True,
            text=True,
            timeout=GH_TIMEOUT,
        )
        if proc.returncode == 0:
            return json.loads(proc.stdout)
    except (subprocess.TimeoutExpired, ValueError):
        return None
    if "gh auth login" in proc.stderr:
        raise GhUnavailable("not signed in")
    return None


def fixture_view(fixture: dict[str, Any]):
    def view(url: str) -> dict[str, Any] | None:
        if "gh" in fixture:
            raise GhUnavailable(fixture["gh"])
        return fixture.get("prs", {}).get(url)

    return view


def local_day(stamp: str) -> str:
    return dt.datetime.fromisoformat(stamp).astimezone().date().isoformat()


def check(notes: list[dict[str, Any]], day: str, view) -> dict[str, Any]:
    answers: dict[str, dict[str, Any] | None] = {}
    tasks: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    status = "unused"
    for note in notes:
        try:
            log = log_section(Path(note["path"]).read_text(encoding="utf-8"))
        except (KeyError, OSError, UnicodeDecodeError):
            continue
        urls = list(dict.fromkeys(PR_URL.findall(log)))
        marked = set(MARKER.findall(log))
        lines: list[str] = []
        pending = False
        for url in urls:
            if url in marked:
                continue
            if url not in answers:
                try:
                    answers[url] = view(url)
                except GhUnavailable as error:
                    return {"ok": True, "gh": str(error), "tasks": [], "skipped": []}
                status = "ok"
                if answers[url] is None:
                    skipped.append({"url": url, "reason": "not readable with gh"})
            answer = answers[url]
            if answer and answer.get("state") == "MERGED" and answer.get("mergedAt"):
                lines.append(f"- {day}: merged: {url} (on {local_day(answer['mergedAt'])})")
            elif not answer or answer.get("state") != "CLOSED":
                pending = True
        if not lines:
            continue
        if not pending and f"- {day}: looks done:" not in log:
            lines.append(f"- {day}: looks done: no pull request in its log is still open (not closed)")
        tasks.append(
            {
                "id": note.get("id"),
                "title": note.get("title"),
                "rel": note.get("rel"),
                "path": note["path"],
                "lines": lines,
                "looks_done": not pending,
            }
        )
    return {"ok": True, "gh": status, "tasks": tasks, "skipped": skipped}


def main() -> None:
    parser = argparse.ArgumentParser(prog="synapsidian-projects task-prs", description=__doc__.split("\n")[0])
    parser.add_argument("--date", type=dt.date.fromisoformat, default=dt.date.today())
    parser.add_argument("--from-json", help="answers instead of gh, for tests")
    args = parser.parse_args()
    notes = json.load(sys.stdin).get("notes", [])
    view = gh_view
    if args.from_json:
        view = fixture_view(json.loads(Path(args.from_json).read_text(encoding="utf-8")))
    print(json.dumps(check(notes, args.date.isoformat(), view), ensure_ascii=False))


if __name__ == "__main__":
    main()
