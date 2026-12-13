from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
from pathlib import Path

DAY = dt.date(2026, 3, 10)


def git(repo: Path, *args: str, when: dt.date = DAY) -> str:
    stamp = f"{when.isoformat()}T12:00:00"
    env = {**os.environ, "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True, env=env
    ).stdout.strip()


def put(vault: Path, rel: str, type_name: str, body: str = "Text.\n", **meta: object) -> None:
    path = vault / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = "".join(f"{k}: {v}\n" for k, v in {"type": type_name, "summary": f"About {path.stem}", **meta}.items())
    path.write_text(f"---\n{fields}---\n{body}", encoding="utf-8")


def commit(vault: Path, subject: str, *rels: str, when: dt.date = DAY) -> str:
    git(vault, "add", "--", *rels)
    git(vault, "commit", "-q", "-m", subject, when=when)
    return git(vault, "rev-parse", "--short", "HEAD")


def activity(run, vault: Path, *args: str) -> dict:
    code, result = run("activity", "--date", DAY.isoformat(), *args, vault=vault)
    assert code == 0, result
    return result


def titles(result: dict, key: str) -> list[str]:
    return [i["title"] for i in result[key]]


def test_only_what_was_written_outside_the_runs_counts(run, vault):
    put(vault, "Notes/By hand.md", "note")
    put(vault, "Notes/Older.md", "note")
    put(vault, "Notes/By a run.md", "note")
    put(vault, "Notes/Secret/Hidden.md", "note")
    put(vault, "Daily/2026-03-10.md", "daily", date=DAY)
    put(vault, "Reviews/2026-03-10 week review.md", "review")
    put(vault, "About.md", "about", protected="[Notes/Secret]")
    commit(vault, "vault: manual edits", "Notes/Older.md", "About.md", when=DAY - dt.timedelta(days=1))
    for skill in ("evening", "morning", "health", "review", "save"):
        put(vault, f"Notes/{skill} output.md", "note")
        commit(vault, f"synapsidian({skill}): work", f"Notes/{skill} output.md")
    commit(vault, "synapsidian(save): more", "Notes/By a run.md")
    (vault / "Notes/Older.md").write_text("---\ntype: note\nsummary: s\n---\nMore.\n", encoding="utf-8")
    commit(vault, "vault: manual edits", "Notes", "Daily", "Reviews")

    result = activity(run, vault)
    assert [(n["title"], n["change"]) for n in result["notes"]] == [("By hand", "created"), ("Older", "edited")]


def test_a_file_obsidian_git_took_from_a_run_is_not_outside_work(run, vault):
    put(vault, "Notes/Swept.md", "note")
    put(vault, "Notes/Mine.md", "note")
    sha = commit(vault, "vault: manual edits", "Notes")
    (vault / ".git" / "synapsidian").mkdir()
    row = {"skill": "evening", "files": ["Notes/Swept.md"], "shas": [sha], "at": "2026-03-10T12:00:00"}
    (vault / ".git" / "synapsidian" / "swept-commits.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")

    assert titles(activity(run, vault), "notes") == ["Mine"]


def test_a_rename_keeps_the_note_and_a_move_alone_is_not_work(run, vault):
    put(vault, "Notes/Moved.md", "note", body="one\ntwo\nthree\n")
    commit(vault, "vault: manual edits", "Notes", when=DAY - dt.timedelta(days=1))
    put(vault, "Notes/Draft.md", "note", body="draft\n")
    commit(vault, "vault: manual edits", "Notes/Draft.md")
    git(vault, "mv", "Notes/Draft.md", "Notes/Final.md")
    git(vault, "mv", "Notes/Moved.md", "Notes/Elsewhere.md")
    git(vault, "commit", "-q", "-m", "vault: manual edits")

    assert [(n["title"], n["change"]) for n in activity(run, vault)["notes"]] == [("Final", "created")]


def test_tasks_captures_and_what_the_devlog_already_names(run, vault):
    put(vault, "Tasks/T1 Ship.md", "task", id="T1", status="done", done_on=DAY)
    put(vault, "Archive/Tasks/T2 Filed.md", "task", id="T2", status="done", done_on=DAY)
    put(vault, "Tasks/T3 Earlier.md", "task", id="T3", status="done", done_on=DAY - dt.timedelta(days=1))
    put(vault, "Tasks/T4 Open.md", "task", id="T4", status="todo")
    put(vault, "Inbox/2026-03-10 0900 idea.md", "capture", body="Try the thing\n", created=DAY)
    put(vault, "Devlog/2026-03-10 devlog.md", "devlog", date=DAY,
        body="<!-- @generated:devlog -->\n- Shipped the change (T1).\n<!-- @end -->\n")  # fmt: skip
    commit(vault, "synapsidian(capture): idea", "Tasks", "Archive", "Inbox", "Devlog")

    result = activity(run, vault)
    assert {t["title"]: t["in_devlog"] for t in result["tasks"]} == {"T1 Ship": True, "T2 Filed": False}
    assert [(c["summary"], c["in_devlog"]) for c in result["captures"]] == [("Try the thing", False)]
    assert result["notes"] == []


def test_a_meeting_counts_once_something_is_written_into_it(run, vault):
    skeleton = "## Agenda\nStand-up, 10:00\n\n## Notes\n\n"
    for name in ("Untouched", "Filled", "Imported"):
        put(vault, f"Meetings/{name}.md", "meeting", body=skeleton, date=DAY)
    commit(vault, "synapsidian(morning): brief", "Meetings/Untouched.md", "Meetings/Filled.md")
    commit(vault, "synapsidian(meeting): import", "Meetings/Imported.md")
    put(vault, "Meetings/Filled.md", "meeting", body=skeleton + "We decided to wait.\n", date=DAY)
    put(vault, "Meetings/Empty by hand.md", "meeting", body="## Agenda\n\n## Notes\n- [ ] \n", date=DAY)
    put(vault, "Meetings/By hand.md", "meeting", body="## Notes\nTalked it over.\n", date=DAY)
    commit(vault, "vault: manual edits", "Meetings")

    result = activity(run, vault)
    assert titles(result, "meetings") == ["By hand", "Filled"]
    assert result["notes"] == []


def test_uncommitted_edits_count_today_only(run, vault):
    put(vault, "Notes/Fresh.md", "note")
    today = dt.date.today().isoformat()
    code, result = run("activity", "--date", today, vault=vault)
    assert code == 0 and [(n["title"], n["change"]) for n in result["notes"]] == [("Fresh", "created")]
    assert activity(run, vault)["notes"] == []


def test_days_run_from_the_last_mark_and_the_mark_only_moves_forward(run, vault):
    def days(today: str) -> list[str]:
        return run("activity", "days", "--today", today, vault=vault)[1]["days"]

    assert days("2026-03-10") == ["2026-03-10"]
    run("activity", "mark", "--date", "2026-03-08", vault=vault)
    assert days("2026-03-10") == ["2026-03-08", "2026-03-09", "2026-03-10"]
    assert days("2026-03-30")[0] == "2026-03-24"
    assert run("activity", "mark", "--date", "2026-03-01", vault=vault)[1]["mark"] == "2026-03-08"
    assert run("activity", "--date", "friday", vault=vault)[0] == 2


def test_the_folders_kept_off_the_record_are_passed_on(run, vault):
    code, result = run("activity", vault=vault, env={"CLAUDE_PLUGIN_OPTION_SESSION_EXCLUDE_PATHS": "/work/secret"})
    assert code == 0 and result["off_record"] == ["/work/secret"]
