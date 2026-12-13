#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml>=6.0.2"]
# ///
"""What happened in the vault on one day besides Claude Code sessions (D174), for the evening devlog.

  activity.py [--date 2026-10-13]        that day's activity (default: today); writes nothing
  activity.py days [--today DATE]        the days the evening run still has to look at
  activity.py mark [--date 2026-10-13]   the day has been looked at (the evening run, after its commit)

The day's JSON holds `tasks` (closed that day, archived ones included), `meetings` (dated that day
and written in: a note the morning run or `meeting` made counts only once it was changed),
`captures` (made that day) and `notes` (created or edited outside synapsidian: commits whose subject
is not `synapsidian(...)`, as Obsidian Git's and the user's own are, plus uncommitted files when the
day is today). No run's own commit counts, nor a file Obsidian Git took from a run (D85).

Each item is `{title, rel, summary}`; `title` is the link target and `rel` the file. `in_devlog`
marks an item the day's devlog already names (its link, or a task's id). Notes also carry `type` and
`change` (`created` or `edited`), at most MAX_NOTES of them (`more` counts the rest). Daily, devlog,
review and source notes, `Archive/` edits, app folders and `About.md`'s `protected` paths are left out.
`off_record` lists the folders of the `session_exclude_paths` option: nothing about work done in
them goes to the devlog, so whoever reads more sources for the day leaves them out too.

`days` is every day from the last marked one (inclusive, so work done after that run is seen) to
today, at most MAX_DAYS; without a mark, today only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import unicodedata
from pathlib import Path, PurePosixPath
from typing import Any

from approve import protected_in
from devlog import read_day
from sessions import excluded_folders
from synapsidianlib import config, frontmatter, gitops, schema, vault
from synapsidianlib.about import is_protected

MAX_DAYS = 7
MAX_NOTES = 30
MARK_FILE = "activity-mark"
OWN_COMMIT = "synapsidian("
# A meeting note these made is a skeleton until something else is written into it.
SKELETON_SKILLS = ("morning", "meeting")
LOG_TYPES = {"daily", "devlog", "review", "source", "about"}
SKIP_TOP = vault.SKIP_DIRS | vault.COLD_DIRS
NEW_STATUS = {"??", "A ", "AM"}


def fail(code: int, message: str) -> None:
    print(json.dumps({"ok": False, "error": message}))
    sys.exit(code)


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def counts(rel: str, protected: list[PurePosixPath]) -> bool:
    """A note of the user's: markdown, outside app, log and archive folders, not protected."""
    path = PurePosixPath(rel)
    return (
        path.suffix == ".md"
        and not path.name.endswith(vault.NOT_NOTE_SUFFIXES)
        and path.name.lower() not in vault.INSTRUCTION_FILES
        and path.parts[0] not in SKIP_TOP
        and not any(part.startswith(".") for part in path.parts)
        and is_protected(path, protected) is None
    )


def written(body: str) -> bool:
    """Something is written under the headings (comments and empty list items don't count)."""
    text = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    return any(line.strip(" \t-*") not in ("", "[ ]") and not line.startswith("#") for line in text.splitlines())


# --- git -------------------------------------------------------------------------------------------


def swept_rows(vault_root: Path) -> list[dict[str, Any]]:
    """The runs whose files another commit took (D85): `synapsidian commit`'s log."""
    try:
        lines = (config.state_dir(vault_root) / gitops.SWEPT_LOG).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def swept_skill(swept: list[dict[str, Any]], sha: str, rel: str) -> str | None:
    for row in swept:
        if rel in (nfc(f) for f in row.get("files") or []) and any(
            sha.startswith(str(short)) for short in row.get("shas") or [] if short
        ):
            return str(row.get("skill"))
    return None


def name_status(out: str) -> list[tuple[str, str, str | None]]:
    """(status, path, old path) from `--name-status -z`."""
    tokens = [t for t in out.split("\0") if t]
    rows = []
    i = 0
    while i + 1 < len(tokens):
        status = tokens[i].strip()
        if status[:1] in ("R", "C"):
            rows.append((status, nfc(tokens[i + 2]), nfc(tokens[i + 1])))
            i += 3
        else:
            rows.append((status, nfc(tokens[i + 1]), None))
            i += 2
    return rows


def outside_changes(vault_root: Path, day: dt.date) -> dict[str, str]:
    """rel -> `created` | `edited` for what was written that day by something other than synapsidian."""
    swept = swept_rows(vault_root)
    changes: dict[str, str] = {}

    def add(rel: str, change: str) -> None:
        if changes.get(rel) != "created":
            changes[rel] = change

    since = f"--since={day.isoformat()} 00:00:00"
    log = gitops.git(vault_root, "log", since, "--format=%H%x1f%cI%x1f%s", check=False).stdout.splitlines()
    for line in reversed(log):  # oldest first, so a later rename carries the change along
        sha, when, subject = line.split("\x1f", 2)
        if dt.datetime.fromisoformat(when).astimezone().date() != day:
            continue
        own = subject.startswith(OWN_COMMIT)
        out = gitops.git(vault_root, "show", "--format=", "--name-status", "-z", "-M", sha).stdout
        for status, rel, old in name_status(out):
            if old is not None and status.startswith("R"):
                if old in changes:
                    add(rel, changes.pop(old))
                if status == "R100":  # a move changes no content
                    continue
            if own or status == "D" or swept_skill(swept, sha, rel) is not None:
                continue
            add(rel, "created" if status == "A" else "edited")

    if day == dt.date.today():  # Obsidian Git may not have committed it yet
        out = gitops.git(vault_root, "status", "--porcelain", "-z", "--untracked-files=all", check=False).stdout
        tokens = iter(t for t in out.split("\0") if t)
        for token in tokens:
            code, rel = token[:2], nfc(token[3:])
            if code[0] in "RC":
                next(tokens, None)  # the old path
            if "D" not in code:
                add(rel, "created" if code in NEW_STATUS else "edited")
    return changes


def filled_meeting(vault_root: Path, swept: list[dict[str, Any]], note: vault.Note) -> bool:
    """Written in: a skeleton (made by a SKELETON_SKILLS run) only once its body changed."""
    log = gitops.git(
        vault_root,
        "log",
        "--diff-filter=A",
        "--follow",
        "--format=%H%x1f%s",
        "--name-only",
        "--",
        note.rel,
        check=False,
    ).stdout.split("\n")
    rows = [line for line in log if line]
    if len(rows) >= 2:
        sha, subject = rows[-2].split("\x1f", 1)
        path = rows[-1]
        skill = subject.removeprefix(OWN_COMMIT).split(")", 1)[0] if subject.startswith(OWN_COMMIT) else None
        if (skill or swept_skill(swept, sha, nfc(path))) in SKELETON_SKILLS:
            first = gitops.git(vault_root, "show", f"{sha}:{path}", check=False).stdout
            return written(note.body) and note.body.strip() != frontmatter.parse(first).body.strip()
    return written(note.body)


# --- the day -----------------------------------------------------------------------------------------


def item(note: vault.Note, devlog: str, **extra: Any) -> dict[str, Any]:
    named = re.search(rf"\[\[{re.escape(note.title)}(?:[|#\]])", devlog, re.I) is not None
    if not named and note.type == "task" and (task_id := note.get("id")):
        named = re.search(rf"\b{re.escape(str(task_id))}\b", devlog) is not None
    return {"title": note.title, "rel": note.rel, "summary": note.get("summary"), **extra, "in_devlog": named}


def day_activity(vault_root: Path, s: schema.Schema, day: dt.date) -> dict[str, Any]:
    protected = protected_in(vault_root)
    # A broken devlog block ends the run here: read_day prints why and exits 5.
    devlog = read_day(vault_root, s, day) if "devlog" in s.types else ""
    swept = swept_rows(vault_root)
    tasks, meetings, captures = [], [], []
    by_rel: dict[str, vault.Note] = {}
    for note in vault.iter_notes(vault_root, include_cold=True):
        if is_protected(PurePosixPath(note.rel), protected) is not None:
            continue
        by_rel[note.rel] = note
        if note.type == "task" and note.get("status") == "done" and schema.as_date(note.get("done_on")) == day:
            tasks.append(item(note, devlog))
        elif note.type == "meeting" and schema.as_date(note.get("date")) == day:
            if filled_meeting(vault_root, swept, note):
                meetings.append(item(note, devlog))
        elif note.type == "capture" and schema.as_date(note.get("created")) == day:
            first = next((line.strip() for line in note.body.splitlines() if line.strip()), "")
            captures.append({**item(note, devlog), "summary": first[:200]})

    listed = {i["rel"] for i in (*tasks, *meetings, *captures)}
    notes = []
    for rel, change in sorted(outside_changes(vault_root, day).items()):
        note = by_rel.get(rel)
        if note is None or rel in listed or not counts(rel, protected):
            continue
        # A capture is reported on the day it was made; a meeting by the rule above.
        if note.type in LOG_TYPES or note.type in ("capture", "meeting"):
            continue
        notes.append(item(note, devlog, type=note.type, change=change))
    # New notes first, so the cap cuts the small edits.
    notes.sort(key=lambda n: (n["change"] != "created", n["rel"]))
    return {
        "ok": True,
        "date": day.isoformat(),
        "tasks": tasks,
        "meetings": meetings,
        "captures": captures,
        "notes": notes[:MAX_NOTES],
        "more": max(0, len(notes) - MAX_NOTES),
        "off_record": list(excluded_folders()),
    }


# --- which days --------------------------------------------------------------------------------------


def read_mark(vault_root: Path) -> dt.date | None:
    try:
        return schema.as_date((config.state_dir(vault_root) / MARK_FILE).read_text(encoding="utf-8").strip())
    except OSError:
        return None


def days(vault_root: Path, today: dt.date) -> list[str]:
    mark = read_mark(vault_root)
    start = today if mark is None else max(min(mark, today), today - dt.timedelta(days=MAX_DAYS - 1))
    return [(start + dt.timedelta(days=n)).isoformat() for n in range((today - start).days + 1)]


def set_mark(vault_root: Path, day: dt.date) -> dt.date:
    """The mark only moves forward: looking at an old day again must not reopen the days since."""
    state = config.state_dir(vault_root)
    with gitops.vault_lock(state, name="notes.lock"):
        day = max(day, read_mark(vault_root) or day)
        (state / MARK_FILE).write_text(f"{day.isoformat()}\n", encoding="utf-8")
    return day


def parse_day(value: str | None, flag: str) -> dt.date:
    if value is None:
        return dt.date.today()
    day = schema.as_date(value)
    if day is None:
        fail(2, f"{flag} {value!r} is not YYYY-MM-DD")
    return day


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cmd", nargs="?", choices=["days", "mark"])
    parser.add_argument("--vault")
    parser.add_argument("--date", help="the day (default: today)")
    parser.add_argument("--today", help="days: YYYY-MM-DD (default: today)")
    args = parser.parse_args()
    if args.cmd == "days" and args.date:
        parser.error("days takes --today, not --date")
    if args.cmd != "days" and args.today:
        parser.error("--today is for days")

    vault_root = config.write_vault(args.vault)
    if vault_root is None or not vault_root.is_dir() or not gitops.is_repo(vault_root):
        fail(2, "vault not found or not a git repository; run /synapsidian:setup")
    if args.cmd == "days":
        print(json.dumps({"ok": True, "days": days(vault_root, parse_day(args.today, "--today"))}))
        return
    day = parse_day(args.date, "--date")
    if args.cmd == "mark":
        print(json.dumps({"ok": True, "mark": set_mark(vault_root, day).isoformat()}))
        return
    try:
        s = schema.load(vault_root)
    except schema.SchemaError as exc:
        fail(2, str(exc))
    print(json.dumps(day_activity(vault_root, s, day), ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
