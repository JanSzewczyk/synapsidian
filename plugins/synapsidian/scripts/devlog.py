#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml>=6.0.2"]
# ///
"""Read and write the devlog: one `Devlog/<date> devlog.md` note per day (D164).

  devlog.py get [--date 2026-10-13]                  that day's bullets (nothing when it has none)
  devlog.py get --since 2026-10-06 [--until 2026-10-13]
                                                     `## <date>` and the bullets of each day that has any
  devlog.py set [--date 2026-10-13] < bullets.md     replace the day's bullets (the evening run)
  devlog.py add [--date 2026-10-13] < bullet.md      add a bullet (save, ingest, think, research, ...)

The date defaults to today. `set` and `add` create the devlog note and the daily note when
missing, and put `![[<date> devlog]]` under the daily note's `## Devlog` once, so the day shows
its devlog. They refuse text that looks like a credential (exit 2). `add` skips a bullet the day
already has. `set` with nothing to write on a day without a devlog note creates nothing.
`set` and `add` print one JSON object: `rel` (the devlog note), `rels` (every file changed, to
commit), `changed` and `bullets` (how many the day has now). A devlog block that lost its
`<!-- @end -->` line is refused (exit 5), as `block` does.

  devlog.py migrate [--dry-run]                      move older daily notes' devlog blocks (D165)

An older daily note's own `@generated:devlog` block is not read by `get`. `migrate` moves each
non-empty one into that day's devlog note (its bullets first, then the bullets the devlog note
already had that it lacks) and puts `![[<date> devlog]]` where the block was, or only removes
the block when the daily note already links the devlog. An empty block stays. A day whose block,
in the daily or the devlog note, lost its `<!-- @end -->` line, or whose devlog name is taken by
a note elsewhere, is skipped and listed in `skipped`. `migrate` prints `rels` (every file
changed, to commit), `days` (per day: `moved`, `kept`, `bullets`) and `skipped`; `--dry-run`
writes nothing and prints the same. Running it again changes nothing. `synapsidian setup apply`
runs it too.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

from block import BrokenBlock, block_re, read_block, replace_block
from note import build_meta, write_new
from synapsidianlib import config, gitops, schema, vault
from synapsidianlib.blocks import END, broken
from synapsidianlib.credentials import secret_problems
from synapsidianlib.sections import append_to_section

NAME = "devlog"
SECTION = "Devlog"  # the daily note's section that embeds the day's devlog
SECTION_BEFORE = "Written overnight"


def fail(code: int, message: str, **extra: Any) -> None:
    print(json.dumps({"ok": False, "error": message, **extra}))
    sys.exit(code)


def parse_day(value: str | None, flag: str) -> dt.date:
    if value is None:
        return dt.date.today()
    day = schema.as_date(value)
    if day is None:
        fail(2, f"{flag} {value!r} is not YYYY-MM-DD")
    return day


def devlog_rel(s: schema.Schema, day: dt.date) -> str:
    note_type = s.types[NAME]
    meta = {"date": day}
    name = schema.filename_for(note_type, meta, "", dt.datetime.combine(day, dt.time()))
    return f"{note_type.folder_for(meta, name)}/{name}.md"


def daily_rel(s: schema.Schema, day: dt.date) -> str:
    return f"{s.types['daily'].folder}/{day.isoformat()}.md"


def bullets(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.strip()]


def read_day(vault_root: Path, s: schema.Schema, day: dt.date) -> str:
    target = vault_root / devlog_rel(s, day)
    if not target.is_file():
        return ""
    try:
        return read_block(target.read_text(encoding="utf-8"), NAME).strip("\n")
    except KeyError:
        return ""
    except BrokenBlock:
        fail(5, broken_message(devlog_rel(s, day)), rel=devlog_rel(s, day))
    return ""


def broken_message(rel: str) -> str:
    return (
        f"the @generated:{NAME} block in {rel} has lost its `{END}` line; nothing written. "
        "Put the line back where the block should end, then run this again."
    )


def cmd_get(args: argparse.Namespace, vault_root: Path, s: schema.Schema) -> None:
    if args.since is None:
        if args.until is not None:
            fail(2, "--until needs --since")
        text = read_day(vault_root, s, parse_day(args.date, "--date"))
        sys.stdout.write(f"{text}\n" if text else "")
        return
    if args.date is not None:
        fail(2, "pass --date or --since, not both")
    start, end = parse_day(args.since, "--since"), parse_day(args.until, "--until")
    if end < start:
        fail(2, "--until is before --since")
    out: list[str] = []
    day = start
    while day <= end:
        if text := read_day(vault_root, s, day):
            out.append(f"## {day.isoformat()}\n{text}\n")
        day += dt.timedelta(days=1)
    sys.stdout.write("\n".join(out))


def ensure_note(vault_root: Path, s: schema.Schema, type_name: str, day: dt.date, rel: str) -> tuple[Path, bool]:
    """The note at `rel`, written from its type's template when missing (caller holds notes.lock)."""
    target = vault_root / rel
    if target.exists():
        return target, False
    meta = build_meta(s, type_name, {"date": day.isoformat(), "created": day.isoformat()}, day)
    return write_new(vault_root, s, type_name, day.isoformat(), meta, None, dt.datetime.combine(day, dt.time())), True


def with_block(text: str, content: str) -> str:
    try:
        return replace_block(text, NAME, content)
    except KeyError:  # the block was deleted by hand: put a new one at the end
        return replace_block(f"{text.rstrip(chr(10))}\n\n<!-- @generated:{NAME} -->\n{END}\n", NAME, content)


def links(devlog_name: str, text: str) -> bool:
    return f"[[{devlog_name}]]" in text or f"[[{devlog_name}|" in text


def embed(devlog_name: str, text: str) -> str:
    """The daily note with `![[<devlog>]]` at the end of `## Devlog`, unless it links the devlog already."""
    if links(devlog_name, text):
        return text
    return append_to_section(text, SECTION, f"![[{devlog_name}]]\n", SECTION_BEFORE)


def migrate(vault_root: Path, s: schema.Schema, state: Path, *, dry_run: bool = False) -> dict[str, Any]:
    """Move every non-empty devlog block of a daily note into that day's devlog note (D165).

    Never exits: `setup apply` calls it. One `notes.lock` for the whole run, as `set` and `add` take.
    """
    folder = vault_root / s.types["daily"].folder
    rels: list[str] = []
    days: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    lock = contextlib.nullcontext() if dry_run else gitops.vault_lock(state, name="notes.lock")
    with lock:
        for daily in sorted(folder.glob("*.md")) if folder.is_dir() else []:
            day = schema.as_date(daily.stem)
            if day is None or day.isoformat() != daily.stem:
                continue
            day_rel = vault.rel_path(vault_root, daily)
            text = daily.read_text(encoding="utf-8")
            if NAME in broken(text):
                skipped.append({"rel": day_rel, "why": f"its devlog block has lost its `{END}` line"})
                continue
            match = block_re(NAME).search(text)
            if match is None or not bullets(match.group(4)):
                continue
            rel = devlog_rel(s, day)
            target = vault_root / rel
            current = ""
            if target.exists():
                note = target.read_text(encoding="utf-8")
                if NAME in broken(note):
                    skipped.append({"rel": rel, "why": f"its devlog block has lost its `{END}` line"})
                    continue
                with contextlib.suppress(KeyError):
                    current = read_block(note, NAME).strip("\n")
            elif (same := vault.find_by_stem(vault_root, target.stem)) is not None:
                skipped.append({"rel": day_rel, "why": f"{vault.rel_path(vault_root, same)} already has the name"})
                continue
            old = bullets(match.group(4))
            seen = set(old)
            kept = [line for line in bullets(current) if line not in seen]
            body = "\n".join([*old, *kept])
            devlog_changes = not target.exists() or current != body
            # The block goes, with its line break; the embed takes its place under `## Devlog`.
            end = match.end() + 1 if text[match.end() : match.end() + 1] == "\n" else match.end()
            rest = text[: match.start()] + text[end:]
            name = target.stem
            after = rest if links(name, rest) else text[: match.start()] + f"![[{name}]]\n" + text[end:]
            if not dry_run:
                target, _ = ensure_note(vault_root, s, NAME, day, rel)
                note = target.read_text(encoding="utf-8")
                updated = with_block(note, body)
                if updated != note:
                    target.write_text(updated, encoding="utf-8")
                daily.write_text(after, encoding="utf-8")
            rels += [rel, day_rel] if devlog_changes else [day_rel]
            days.append(
                {
                    "date": day.isoformat(),
                    "daily": day_rel,
                    "devlog": rel,
                    "moved": len(old),
                    "kept": len(kept),
                    "bullets": len(old) + len(kept),
                }
            )
    return {"ok": True, "dry_run": dry_run, "rels": rels, "days": days, "skipped": skipped}


def cmd_write(args: argparse.Namespace, vault_root: Path, s: schema.Schema) -> dict[str, Any]:
    day = parse_day(args.date, "--date")
    content = sys.stdin.read()
    if problems := secret_problems(content):
        fail(2, "the text looks like it holds a credential; nothing written", problems=problems)
    rel = devlog_rel(s, day)
    target = vault_root / rel
    new = content.strip("\n")
    if args.cmd == "add":
        new = new.strip()
        if not new:
            fail(2, "nothing to add: pass the bullet on stdin")
        if not new.startswith("- "):
            new = f"- {new}"
    elif not new.strip() and not target.exists():
        return {"ok": True, "rel": rel, "rels": [], "changed": False, "bullets": 0}

    changed: list[str] = []
    # Two runs writing the devlog at once (a save and the evening run) would each write back
    # the file as they read it: one bullet lost. `note daily` and `block set` take this lock too.
    with gitops.vault_lock(config.state_dir(vault_root), name="notes.lock"):
        target, created = ensure_note(vault_root, s, NAME, day, rel)
        text = target.read_text(encoding="utf-8")
        try:
            current = read_block(text, NAME).strip("\n")
        except KeyError:
            current = ""
        except BrokenBlock:
            fail(5, broken_message(rel), rel=rel)
        if args.cmd == "add":
            have = set(bullets(current))
            fresh = [line for line in bullets(new) if line not in have]
            body = "\n".join([*bullets(current), *fresh])
        else:
            body = new
        updated = with_block(text, body)
        if updated != text:
            target.write_text(updated, encoding="utf-8")
        if created or updated != text:
            changed.append(rel)

        day_rel = daily_rel(s, day)
        daily, daily_created = ensure_note(vault_root, s, "daily", day, day_rel)
        before = daily.read_text(encoding="utf-8")
        after = embed(Path(rel).stem, before)
        if after != before:
            daily.write_text(after, encoding="utf-8")
        if daily_created or after != before:
            changed.append(day_rel)
    return {"ok": True, "rel": rel, "rels": changed, "changed": bool(changed), "bullets": len(bullets(body))}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cmd", choices=["get", "set", "add", "migrate"])
    parser.add_argument("--dry-run", action="store_true", help="migrate: write nothing, print what would change")
    parser.add_argument("--vault")
    parser.add_argument("--date", help="the day (default: today)")
    parser.add_argument("--since", help="get: the first day of a range")
    parser.add_argument("--until", help="get: the last day of a range (default: today)")
    args = parser.parse_args()
    if args.cmd != "get" and (args.since or args.until):
        parser.error("--since and --until are for get")
    if args.cmd == "migrate" and args.date:
        parser.error("migrate takes no --date")
    if args.cmd != "migrate" and args.dry_run:
        parser.error("--dry-run is for migrate")

    vault_root = config.write_vault(args.vault)
    if vault_root is None or not vault_root.is_dir():
        fail(2, "vault not found; run /synapsidian:setup", vault=str(vault_root))
    try:
        s = schema.load(vault_root)
    except schema.SchemaError as exc:
        fail(2, str(exc))
    if NAME not in s.types:
        fail(2, "this vault's schema has no devlog type")

    if args.cmd == "get":
        cmd_get(args, vault_root, s)
        return
    if args.cmd == "migrate":
        print(json.dumps(migrate(vault_root, s, config.state_dir(vault_root), dry_run=args.dry_run)))
        return
    print(json.dumps(cmd_write(args, vault_root, s)))


if __name__ == "__main__":
    main()
