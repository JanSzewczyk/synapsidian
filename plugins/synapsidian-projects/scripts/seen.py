#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""What the morning brief saw on GitHub on earlier mornings (D172).

  seen.py history --state DIR --since DATE --until DATE

`repo-brief --state DIR` reads `<state>/synapsidian-projects/github-seen.json` and gives each
`attention` and `look` entry its `since` (the first day of its current run of mornings) and `age`,
a ready phrase: `new`, `since <date>`, `for <n> days` (an entry moved to attention after
ESCALATE_DAYS) or `was: <yesterday's text>`. With `--record` it adds this morning to the file.

An entry's run of mornings goes on while it was there on the previous recorded morning, so a morning
with no run breaks nothing; its age is counted in calendar days. A repository read only
in part keeps what the previous morning saw from the parts it couldn't read; a skipped one keeps
nothing. Days and entries older than KEEP_DAYS are dropped. `+n more` lines get no `age`.
The file sits under the core's `state` folder, which git never tracks.

`history` prints, per project, the entries seen on the recorded mornings between --since and
--until: `mornings_seen` of `mornings`, `first` (the start of the run of mornings it was in, or its
first morning in the window), `last`, `open` (still there on the window's last morning), busiest first.
It reads no GitHub and no stdin. Exit 2 = bad input.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import tempfile
from pathlib import Path
from typing import Any

from projects import fail
from repos import state_dir

VERSION = 1
KEEP_DAYS = 120
ESCALATE_DAYS = 7
SINCE_DAYS = 2
ESCALATING = {"pr", "review", "issue", "discussion"}  # single things; counts and settings only age
# repo-brief's parts (its `errors` name them) and the kinds of entry each one gives
PART_KINDS = {
    "prs": {"pr", "review", "bots"},
    "issues": {"issue", "mention"},
    "ci": {"ci"},
    "security": {"security", "unmonitored", "code_quality"},
    "discussions": {"discussion"},
    "milestones": {"milestone"},
}


def seen_file(state: Path) -> Path:
    return state / "synapsidian-projects" / "github-seen.json"


def load(state: Path) -> dict[str, Any]:
    try:
        data = json.loads(seen_file(state).read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError):
        data = {}  # a broken file starts the history again rather than stopping the brief
    if not isinstance(data, dict):
        data = {}
    return {"version": VERSION, "runs": list(data.get("runs") or []), "items": dict(data.get("items") or {})}


def save(state: Path, data: dict[str, Any]) -> None:
    """Write the file whole, through a temporary file, so a crash never leaves half of it."""
    path = seen_file(state)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False, suffix=".tmp") as tmp:
        json.dump(data, tmp, ensure_ascii=False, indent=1, sort_keys=True)
        tmp.write("\n")
    Path(tmp.name).replace(path)


def item_id(repo: str, key: str) -> str:
    return f"{repo}|{key}"


def step(old: dict[str, Any] | None, entry: dict[str, Any], repo: dict[str, Any], today: str,
         prev: str | None) -> dict[str, Any]:  # fmt: skip
    """The stored item after this morning saw `entry`."""
    seen = list((old or {}).get("seen") or [])
    going_on = bool(old) and (today in seen or (prev is not None and prev in seen))
    if old and seen and seen[-1] == today:
        before = old.get("before")  # a second run this morning keeps the first one's comparison
    elif going_on:
        before = old.get("text")
    else:
        before = None
    return {
        "project": repo.get("project"),
        "repo": repo.get("repo"),
        "kind": entry.get("kind"),
        "key": entry["key"],
        "text": entry.get("text"),
        "url": entry.get("url"),
        "first": old["first"] if going_on and old else today,
        "before": before,
        "seen": sorted({*seen, today}),
    }


def age_text(item: dict[str, Any], today: str, prev: str | None, escalated: bool) -> str:
    days = (dt.date.fromisoformat(today) - dt.date.fromisoformat(item["first"])).days
    parts = []
    if escalated:
        parts.append(f"for {days} days")
    elif item["first"] == today:
        parts.append("new" if prev and "(new)" not in (item.get("text") or "") else "")  # an issue's text says it
    elif days >= SINCE_DAYS:
        parts.append(f"since {item['first']}")
    if item.get("before") and item["before"] != item.get("text"):
        parts.append(f"was: {item['before']}")
    return ", ".join(p for p in parts if p)


def annotate(state: Path, results: list[dict[str, Any]], today: str, record: bool) -> dict[str, Any]:
    """Give every shown entry `since` and `age`, move long-seen single things to attention, and with
    `record` add this morning to the file. `results` are repo-brief's repositories, skipped ones too;
    each may carry `_hidden`, the entries cut by `capped()`, which keep their run but are not shown."""
    data = load(state)
    prev = max((r for r in data["runs"] if r < today), default=None)
    items: dict[str, dict[str, Any]] = data["items"]
    stepped: dict[str, dict[str, Any]] = {}
    for repo in results:
        name = repo.get("repo")
        if not name:
            continue
        for entry in [*(repo.get("attention") or []), *(repo.get("look") or []), *repo.pop("_hidden", [])]:
            if not entry.get("key"):
                continue
            iid = item_id(name, entry["key"])
            stepped[iid] = step(items.get(iid), entry, repo, today, prev)
        if "skipped" in repo:
            continue
        for part in ("attention", "look"):
            for entry in repo[part]:
                item = stepped.get(item_id(name, entry.get("key") or ""))
                if item:
                    entry["since"] = item["first"]
        escalate = [
            e for e in repo["look"]
            if e.get("kind") in ESCALATING and not str(e.get("key", "")).startswith("more:")
            and (dt.date.fromisoformat(today) - dt.date.fromisoformat(e.get("since", today))).days >= ESCALATE_DAYS
        ]  # fmt: skip
        repo["look"] = [e for e in repo["look"] if e not in escalate]
        repo["attention"] += [{**e, "escalated": True} for e in escalate]
        for part in ("attention", "look"):
            for entry in repo[part]:
                item = stepped.get(item_id(name, entry.get("key") or ""))
                if item and not entry["key"].startswith("more:"):
                    entry["age"] = age_text(item, today, prev, bool(entry.get("escalated")))
    if not record:
        return {"previous": prev, "recorded": False}
    # A part of a repository that couldn't be read keeps what the previous morning saw of it. A skipped
    # repository (archived, over the cap, not readable) keeps nothing: it is no longer watched.
    unread: dict[str, set[str]] = {}
    for r in results:
        for error in r.get("errors") or []:
            unread.setdefault(r.get("repo") or "", set()).update(PART_KINDS.get(error.split(":", 1)[0], set()))
    for iid, item in items.items():
        if (iid not in stepped and item.get("kind") in unread.get(item.get("repo") or "", set())
                and prev in (item.get("seen") or [])):  # fmt: skip
            stepped[iid] = {**item, "seen": sorted({*item["seen"], today})}
    items.update(stepped)
    cutoff = (dt.date.fromisoformat(today) - dt.timedelta(days=KEEP_DAYS)).isoformat()
    kept = {}
    for iid, item in items.items():
        days = [d for d in item.get("seen") or [] if d >= cutoff]
        if days:
            kept[iid] = {**item, "seen": days}
    data = {"version": VERSION, "runs": sorted({*(r for r in data["runs"] if r >= cutoff), today}), "items": kept}
    try:
        save(state, data)
    except OSError as exc:
        return {"previous": prev, "recorded": False, "error": str(exc)}
    return {"previous": prev, "recorded": True}


def history(state: Path, since: str, until: str) -> dict[str, Any]:
    data = load(state)
    runs = [r for r in data["runs"] if since <= r <= until]
    last = runs[-1] if runs else None
    projects: dict[str, list[dict[str, Any]]] = {}
    for item in data["items"].values():
        if str(item.get("key", "")).startswith("more:"):
            continue
        days = [d for d in item.get("seen") or [] if since <= d <= until]
        if not days:
            continue
        projects.setdefault(item.get("project") or item.get("repo") or "", []).append(
            {
                "repo": item.get("repo"),
                "kind": item.get("kind"),
                "text": item.get("text"),
                "url": item.get("url"),
                # the start of its run of mornings, unless that run began after the window
                "first": item["first"] if item.get("first") and item["first"] <= days[-1] else days[0],
                "last": days[-1],
                "mornings_seen": len(days),
                "open": last in days,
            }
        )
    out = [
        {"project": name, "items": sorted(found, key=lambda i: (-i["mornings_seen"], not i["open"], i["text"] or ""))}
        for name, found in projects.items()
    ]
    out.sort(key=lambda p: -max(i["mornings_seen"] for i in p["items"]))
    return {"ok": True, "since": since, "until": until, "mornings": len(runs), "projects": out}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    hist = sub.add_parser("history", help="what the mornings saw between two dates")
    hist.add_argument("--state", required=True)
    hist.add_argument("--since", required=True)
    hist.add_argument("--until", required=True)
    args = parser.parse_args()
    for raw in (args.since, args.until):
        try:
            dt.date.fromisoformat(raw)
        except ValueError:
            fail(2, f"{raw!r} is not a date (YYYY-MM-DD)")
    print(json.dumps(history(state_dir(args.state), args.since, args.until), ensure_ascii=False))


if __name__ == "__main__":
    main()
