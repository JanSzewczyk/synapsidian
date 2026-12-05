"""Tasks kept up to date from sessions (D170); run through `sessions track` and `sessions tasks`.

`hook` is the Stop hook: it reads what the session's transcript gained since the last turn and,
on a strong signal (see `sessions.py`), moves a `todo` or `waiting` task to `doing`, logs the
session and each pull request in it, and refreshes today's Tasks block. No model, no output, and
it never fails the session: an error goes to `<state>/task-track.log`.

`day_summary` is that block, built from the activity the hook recorded, the tasks closed or
created that day (by anyone) and the `looks done` / `closed automatically` Log lines.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import traceback
from pathlib import Path, PurePosixPath
from typing import Any

import sessions
from approve import protected_in
from block import add_section, read_block, replace_block
from devlog import daily_rel, ensure_note
from synapsidianlib import config, frontmatter, gitops, schema, vault
from synapsidianlib.about import is_protected
from synapsidianlib.credentials import redact, secret_problems
from synapsidianlib.sections import append_to_section

BLOCK, SECTION, SECTION_BEFORE = "tasks", "Tasks", "Notes"
OPEN_TASK = {"todo", "doing", "waiting"}
TITLE_CHARS = 80
KEEP_ERRORS = 20_000
LOG_LINE = r"^- {day}: {what}: (.+?){tail}$"


def hook(vault_arg: str | None, stdin: str) -> None:
    vault_root = None
    try:
        payload = json.loads(stdin)
        vault_root = config.write_vault(vault_arg)
        if vault_root is None or not (vault_root / ".git").is_dir():
            return
        track(vault_root, str(payload["session_id"]), Path(str(payload["transcript_path"])), payload.get("cwd"))
    except BaseException:  # SystemExit too: exit 2 from a Stop hook would send Claude back to work
        if vault_root is not None:
            log_error(vault_root)


def log_error(vault_root: Path) -> None:
    try:
        path = config.state_dir(vault_root) / "task-track.log"
        before = path.read_text(encoding="utf-8")[-KEEP_ERRORS:] if path.exists() else ""
        path.write_text(f"{before}{dt.datetime.now():%F %T}\n{traceback.format_exc()}", encoding="utf-8")
    except OSError:
        pass


# --- tracking ----------------------------------------------------------------------------


def read_new(path: Path, offset: int) -> tuple[list[dict[str, Any]], int]:
    """The complete records after `offset`, and where they end. A shorter file starts over."""
    with path.open("rb") as handle:
        if offset > path.stat().st_size:
            offset = 0
        handle.seek(offset)
        data = handle.read()
    end = data.rfind(b"\n") + 1
    rows = []
    for line in data[:end].decode("utf-8", errors="replace").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows, offset + end


def scan_records(info: dict[str, Any], rows: list[dict[str, Any]]) -> tuple[list[str], dict[str, str]]:
    """Fold new records into the session's `info`; returns (task ids they signal, {day: last time})."""
    found: list[str] = []
    active: dict[str, str] = {}
    for rec in rows:
        kind = rec.get("type")
        if kind in sessions.TITLE_RECORDS:
            if title := str(rec.get(sessions.TITLE_RECORDS[kind]) or "").strip():
                info.setdefault("titles", {})[kind] = title
            continue
        if kind == "pr-link":
            url = str(rec.get("url") or rec.get("prUrl") or "")
            if re.fullmatch(r"https?://\S+", url):
                sessions.add_new(info.setdefault("prs", []), [url])
            continue
        if kind not in sessions.WORK_RECORDS or rec.get("isSidechain"):
            continue
        when = sessions.local_time(rec.get("timestamp"))
        if when is None:
            continue
        active[when.date().isoformat()] = when.isoformat(timespec="seconds")
        if sessions.is_excluded(rec.get("cwd")):
            info["private"] = True
        sessions.add_new(found, sessions.branch_tasks(rec.get("gitBranch")))
        if kind != "user" or (rec.get("origin") or {}).get("kind") != "human":
            continue
        raw = sessions.text_of((rec.get("message") or {}).get("content", ""))
        if sessions.OFF_THE_RECORD in raw.casefold():
            info["private"] = True
        prompt = sessions.clean_prompt(sessions.PRIVATE.sub(" ", raw))
        if not prompt:
            continue
        first = not info.get("prompted")
        info["prompted"] = True
        if first and prompt.startswith("[scheduled run:"):
            info["scheduled"] = True
        sessions.add_new(found, sessions.prompt_tasks(prompt, first=first))
    sessions.add_new(found, sessions.title_tasks(info.get("titles", {}).get("custom-title", "")))
    return found, active


def display_title(info: dict[str, Any], sid: str) -> str:
    titles = info.get("titles", {})
    title = next((titles[k] for k in sessions.TITLE_RECORDS if k in titles), sid[:8])
    return re.sub(r'[\[\]"\s]+', " ", redact(title)).strip()[:TITLE_CHARS] or sid[:8]


def task_notes(vault_root: Path) -> dict[str, vault.Note]:
    return {str(n.get("id")): n for n in vault.iter_notes(vault_root) if n.type == "task" and n.get("id")}


def may_change(vault_root: Path, rel: str) -> bool:
    return vault.is_editable_note(vault_root, vault_root / rel) and not is_protected(
        PurePosixPath(rel), protected_in(vault_root)
    )


def update_task(path: Path, *, start: bool, lines: list[str]) -> bool:
    """`doing` when `start`ing a `todo` or `waiting` task, and the Log lines (caller holds notes.lock).
    Returns whether the status changed."""
    parsed = frontmatter.parse(path.read_text(encoding="utf-8"))
    if parsed.meta is None:
        return False
    meta, body = dict(parsed.meta), parsed.body
    started = start and meta.get("status") in ("todo", "waiting")
    if started:
        meta["status"] = "doing"
    for line in lines:
        body = append_to_section(body, "Log", line)
    if started or body != parsed.body:
        path.write_text(frontmatter.dump(meta, body), encoding="utf-8")
    return started


def track(vault_root: Path, sid: str, transcript: Path, cwd: object) -> None:
    state = sessions.State(vault_root)
    # Two sessions ending a turn at once would each write back the tracking file as they read it.
    with gitops.vault_lock(state.dir, name="tasks.lock"):
        try:
            known: dict[str, Any] = json.loads(state.tracking.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            known = {}
        info = known.setdefault(sid, {})
        rows, info["offset"] = read_new(transcript, info.get("offset", 0))
        signals, active = scan_records(info, rows)
        if sessions.is_excluded(str(cwd or "")):
            info["private"] = True
        events: list[dict[str, Any]] = []
        changed: list[str] = []
        subjects: list[str] = []
        if not (info.get("private") or info.get("scheduled")):
            events, changed, subjects = apply(vault_root, sid, info, signals, active)
        for day, when in active.items():
            info.setdefault("last", {})[day] = when
        if events:
            sessions.append_jsonl(state.activity, events)
        state.tracking.write_text(json.dumps(known, ensure_ascii=False), encoding="utf-8")
        if not events:
            return
        for day in sorted({e["date"] for e in events}):
            changed += write_day(vault_root, state, dt.date.fromisoformat(day))["rels"]
    if gitops.is_repo(vault_root) and changed:
        message = f"synapsidian(session): {', '.join(subjects) or 'tasks'}"
        with gitops.vault_lock(state.dir):
            gitops.commit(vault_root, list(dict.fromkeys(changed)), message)


def apply(
    vault_root: Path, sid: str, info: dict[str, Any], signals: list[str], active: dict[str, str]
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """Link new tasks, log them and their pull requests; (events, changed notes, commit subjects)."""
    linked: dict[str, dict[str, Any]] = info.setdefault("tasks", {})
    fresh = [t for t in signals if t not in linked]
    prs: list[str] = info.get("prs", [])
    unlogged = any(url not in seen.get("prs", []) for seen in linked.values() for url in prs)
    new_day = any(day not in seen.get("days", []) for seen in linked.values() for day in active)
    if not (fresh or unlogged or new_day):
        return [], [], []  # the usual turn: nothing to read the vault for
    notes = task_notes(vault_root)
    today = max(active, default=dt.date.today().isoformat())
    title = display_title(info, sid)
    events: list[dict[str, Any]] = []
    changed: list[str] = []
    subjects: list[str] = []

    def event(task: str, kind: str, day: str, **extra: str) -> None:
        events.append({"date": day, "session_id": sid, "title": title, "task": task, "event": kind, **extra})

    for task in [*linked, *fresh]:
        note = notes.get(task)
        if note is None or note.get("status") not in OPEN_TASK or not may_change(vault_root, note.rel):
            continue
        first = task not in linked
        seen = linked.setdefault(task, {"days": [], "prs": []})
        urls = [url for url in prs if url not in seen["prs"]]
        with gitops.vault_lock(config.state_dir(vault_root), name="notes.lock"):
            lines = [f"- {today}: PR {url}" for url in urls if url not in note.body]
            if first and note.get("status") != "doing":
                lines.insert(0, f'- {today}: started in session "{title}"')
            before = note.path.read_text(encoding="utf-8")
            started = update_task(note.path, start=first, lines=lines)
            if note.path.read_text(encoding="utf-8") != before:
                changed.append(note.rel)
        if started:
            event(task, "started", today)
            subjects.append(f"{task} started")
        for day in sorted(active):
            if day not in seen["days"]:
                seen["days"].append(day)
                event(task, "linked", day)
        for url in urls:
            seen["prs"].append(url)
            event(task, "pr", today, url=url)
            sessions.add_new(subjects, [f"{task} PR"])
    return events, changed, subjects


# --- the day's Tasks block ----------------------------------------------------------------


def ended_at(state: sessions.State, sid: str, day: str, last: str | None) -> str | None:
    """`HH:MM` when the session ended on `day` after its last record there; None while it is open."""
    after = sessions.local_time(last)
    for row in sessions.read_jsonl(state.queue):
        when = sessions.local_time(row.get("ts"))
        if row.get("session_id") == sid and row.get("date") == day and when and (after is None or when >= after):
            return when.strftime("%H:%M")
    return None


def log_lines(note: vault.Note, day: str, what: str, tail: str = "") -> list[str]:
    return re.findall(LOG_LINE.format(day=day, what=what, tail=tail), note.body, re.M)


def day_summary(vault_root: Path, state: sessions.State, day: dt.date) -> str:
    """What happened to tasks on `day`, each task once, in the furthest state; empty when nothing did."""
    key = day.isoformat()
    try:
        known: dict[str, Any] = json.loads(state.tracking.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    events: dict[str, list[dict[str, Any]]] = {}
    for row in sessions.read_jsonl(state.activity):
        if row.get("date") == key and not known.get(row.get("session_id"), {}).get("private"):
            events.setdefault(str(row.get("task")), []).append(row)

    def worked(task: str) -> str:
        parts = []
        for sid in dict.fromkeys(e["session_id"] for e in events.get(task, [])):
            title = [e["title"] for e in events[task] if e["session_id"] == sid][-1]
            ended = ended_at(state, sid, key, known.get(sid, {}).get("last", {}).get(key))
            parts.append(f'"{title}" ({f"ended {ended}" if ended else "open"})')
        parts += list(dict.fromkeys(e["url"] for e in events.get(task, []) if e.get("url")))
        return " · ".join(parts)

    groups: dict[str, list[str]] = {g: [] for g in ("Done", "Looks done", "Started", "In progress", "Added")}
    protected = protected_in(vault_root)
    for task, note in sorted(task_notes(vault_root).items(), key=lambda item: item[1].title):
        if is_protected(PurePosixPath(note.rel), protected) or note.get("status") == "dropped":
            continue
        line = f"- [[{note.title}]]"
        sessions_part = f" — {worked(task)}" if task in events else ""
        if schema.as_date(note.get("done_on")) == day and note.get("status") == "done":
            reason = log_lines(note, key, "closed automatically")
            auto = f" — closed automatically: {reason[-1]}" if reason else ""
            groups["Done"].append(f"{line}{auto or sessions_part}")
        elif note.get("status") != "done" and (reason := log_lines(note, key, "looks done", r"(?: \(not closed\))?")):
            groups["Looks done"].append(f"{line} — {reason[-1]}")
        elif task in events:
            started = any(e["event"] == "started" for e in events[task])
            waiting = " (waiting)" if note.get("status") == "waiting" else ""
            groups["Started" if started else "In progress"].append(f"{line}{waiting}{sessions_part}")
        elif schema.as_date(note.get("created")) == day and note.get("status") != "done":
            groups["Added"].append(line)
    return "".join(f"**{name}**\n" + "\n".join(lines) + "\n" for name, lines in groups.items() if lines)


def write_day(vault_root: Path, state: sessions.State, day: dt.date) -> dict[str, Any]:
    """Put the day's summary in the daily note's Tasks block; a day with nothing creates nothing."""
    s = schema.load(vault_root)
    rel = daily_rel(s, day)
    content = day_summary(vault_root, state, day)
    result: dict[str, Any] = {"ok": True, "rel": rel, "rels": [], "changed": False}
    if is_protected(PurePosixPath(rel), protected_in(vault_root)) or secret_problems(content):
        return result
    with gitops.vault_lock(state.dir, name="notes.lock"):
        if not content and not (vault_root / rel).exists():
            return result
        target, created = ensure_note(vault_root, s, "daily", day, rel)
        text = target.read_text(encoding="utf-8")
        try:
            read_block(text, BLOCK)
            updated = replace_block(text, BLOCK, content)
        except KeyError:
            updated = add_section(text, SECTION, BLOCK, content, before=SECTION_BEFORE) if content else text
        if updated != text:
            target.write_text(updated, encoding="utf-8")
        if updated != text or created:
            result |= {"rels": [rel], "changed": True}
    return result
