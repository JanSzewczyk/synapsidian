"""Tasks kept up to date from sessions: `sessions track`, `sessions tasks`, the digest's `tasks:` (D170)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from test_sessions import said, tool, user, write_transcript

UTC = {"TZ": "UTC"}
DAY = "2026-10-12"
BLOCK_NOTE = f"Daily/{DAY}.md"


def at(clock: str) -> str:
    return f"{DAY}T{clock}:00Z"


def title(text: str) -> dict:
    return {"type": "custom-title", "customTitle": text}


@pytest.fixture
def env(run, vault: Path, tmp_path: Path):
    """A committed vault with one `todo` task (T1), and helpers to run the Stop hook."""
    _, made = run(
        "note", "new", "--type", "task", "--title", "Fix export", "--field", "summary=Fix it.",
        "--field", "created=2026-10-01", vault=vault,
    )  # fmt: skip
    git(vault, "add", "-A")
    git(vault, "commit", "-qm", "setup")
    transcript = tmp_path / "projects" / "p" / "sess-t.jsonl"

    def track(rows: list[dict], *, sid: str = "sess-t") -> None:
        path = transcript.with_name(f"{sid}.jsonl")
        before = path.read_text(encoding="utf-8") if path.exists() else ""
        write_transcript(path, rows)
        path.write_text(before + path.read_text(encoding="utf-8"), encoding="utf-8")
        payload = json.dumps({"session_id": sid, "transcript_path": str(path), "cwd": "/work/repo"})
        code, out = run("sessions", "track", vault=vault, stdin=payload, env=UTC)
        assert code == 0 and out is None, out  # a Stop hook must stay silent
        assert not (vault / ".git/synapsidian/task-track.log").exists(), (
            vault / ".git/synapsidian/task-track.log"
        ).read_text()

    def text(rel: str = made["rel"]) -> str:
        return (vault / rel).read_text(encoding="utf-8")

    return {"track": track, "text": text, "rel": made["rel"], "transcript": transcript, "vault": vault}


def git(vault: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(vault), *args], capture_output=True, text=True, check=True).stdout


def commits(vault: Path) -> list[str]:
    return git(vault, "log", "--format=%s").splitlines()


def test_a_session_named_after_a_task_starts_it_once(env):
    env["track"]([title("T1 export fix"), user(at("09:00"), "go")])
    note = env["text"]()
    assert "status: doing" in note and f'- {DAY}: started in session "T1 export fix"' in note
    block = env["text"](BLOCK_NOTE)
    assert '**Started**\n- [[T1 Fix export]] — "T1 export fix" (open)' in block
    assert block.index("## Tasks") < block.index("## Notes")
    assert commits(env["vault"])[0] == "synapsidian(session): T1 started"
    assert git(env["vault"], "status", "--porcelain") == ""

    env["track"]([user(at("09:10"), "and more")])
    assert env["text"]() == note and len(commits(env["vault"])) == 2


@pytest.mark.parametrize(
    "rows",
    [
        [user(at("09:00"), "Work on the task [[T1 Fix export]] (Tasks/T1 Fix export.md): read the note")],
        [user(at("09:00"), "go", gitBranch="jan/export-t1-d917c9")],
        [user(at("09:00"), "<command-name>/git-workflow:ship-task</command-name><command-args>T1</command-args>")],
    ],
    ids=["linked", "branch", "command"],
)
def test_the_other_strong_signals(env, rows):
    env["track"](rows)
    assert "status: doing" in env["text"]()


@pytest.mark.parametrize(
    "rows",
    [
        [user(at("09:00"), "is T1 still open?"), said(at("09:01"), "[[T1 Fix export]] is open, T1 todo")],
        [user(at("09:00"), "Tell me about the task [[T1 Fix export]] (Tasks/T1 Fix export.md): what it is")],
        [user(at("09:00"), "go", gitBranch="feat/t1x-d917t1c")],
        [title("T1 export"), user(at("09:00"), "#off-the-record go")],
        [title("T1 export"), user(at("09:00"), '<scheduled-task name="synapsidian-evening">run</scheduled-task>')],
        [user(at("09:00"), "<command-name>/synapsidian:task</command-name><command-args>T1 due friday</command-args>")],
        [user(at("09:00"), "hi"), user(at("09:01"), "<command-name>/x</command-name><command-args>T1</command-args>")],
    ],
    ids=["mention", "about", "branch-lookalike", "off-the-record", "scheduled", "task-command", "later-command"],
)
def test_weak_signals_and_private_sessions_change_nothing(env, rows):
    before = env["text"]()
    env["track"](rows)
    assert env["text"]() == before and len(commits(env["vault"])) == 1
    assert not (env["vault"] / BLOCK_NOTE).exists()


def test_a_rename_after_the_first_turn_and_each_pr_once(env):
    env["track"]([user(at("09:00"), "go")])
    assert "status: todo" in env["text"]()
    url = "https://example.com/o/r/pull/7"
    env["track"]([title("T1 export"), tool(at("09:05"), "Bash", command="ls"), {"type": "pr-link", "url": url}])
    env["track"]([{"type": "pr-link", "url": url}, user(at("09:20"), "ok")])
    note = env["text"]()
    assert "status: doing" in note and note.count(f"- {DAY}: PR {url}") == 1
    assert env["text"](BLOCK_NOTE).count(url) == 1


def test_a_parked_task_stays_waiting_and_a_closed_one_is_left_alone(env, run):
    vault = env["vault"]
    env["track"]([title("T1 export"), user(at("09:00"), "go")])
    run("note", "set", "--file", env["rel"], "--field", "status=waiting", vault=vault)
    env["track"]([user(at("10:00"), "go on")])
    assert "status: waiting" in env["text"]()

    run("note", "set", "--file", env["rel"], "--field", "status=done", vault=vault)
    note = env["text"]()
    env["track"]([user(at("09:00"), "go")], sid="sess-late")
    assert env["text"]() == note


def test_the_day_summary_puts_each_task_once_in_its_furthest_state(env, run):
    vault = env["vault"]
    for name in ("Added today", "Closed by hand", "Looks finished"):
        run(
            "note", "new", "--type", "task", "--title", name, "--field", "summary=S.",
            "--field", f"created={DAY if name == 'Added today' else '2026-10-01'}", vault=vault,
        )  # fmt: skip
    closed = vault / "Tasks/T3 Closed by hand.md"
    closed.write_text(closed.read_text().replace("status: todo", f"status: done\ndone_on: {DAY}"))
    looks = vault / "Tasks/T4 Looks finished.md"
    looks.write_text(looks.read_text() + f"\n## Log\n- {DAY}: looks done: shipped with T1 (not closed)\n")
    env["track"]([title("T1 export"), user(at("09:00"), "go")])
    (vault / ".git/synapsidian/session-queue.jsonl").write_text(
        json.dumps({"session_id": "sess-t", "date": DAY, "ts": at("09:30")}) + "\n"
    )

    _, out = run("sessions", "tasks", "--date", DAY, vault=vault, env=UTC)
    assert out == (
        "**Done**\n- [[T3 Closed by hand]]\n"
        "**Looks done**\n- [[T4 Looks finished]] — shipped with T1\n"
        '**Started**\n- [[T1 Fix export]] — "T1 export" (ended 09:30)\n'
        "**Added**\n- [[T2 Added today]]"
    )

    _, written = run("sessions", "tasks", "--date", DAY, "--write", vault=vault, env=UTC)
    assert written["changed"] and written["rels"] == [BLOCK_NOTE]
    _, again = run("sessions", "tasks", "--date", DAY, "--write", vault=vault, env=UTC)
    assert not again["changed"]


def test_a_day_without_task_changes_creates_nothing(env, run):
    _, out = run("sessions", "tasks", "--date", "2026-10-30", "--write", vault=env["vault"], env=UTC)
    assert out["rels"] == [] and not (env["vault"] / "Daily").exists()


def test_a_digest_names_the_sessions_tasks(env, run):
    write_transcript(env["transcript"], [title("T1 export"), user(at("09:00"), "go", gitBranch="x/t9")])
    _, out = run("sessions", "digest", "--since", f"{DAY} 00:00", "--scan", vault=env["vault"], env=UTC)
    assert "tasks: T9, T1" in out
