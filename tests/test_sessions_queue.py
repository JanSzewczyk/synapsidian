"""`sessions status` and `sessions compact` (D175): an observable, bounded session queue."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

UTC = {"TZ": "UTC"}
LATER = "2026-12-31T00:00:00+00:00"  # a mark after every record: the day is logged


def worked(ts: str) -> dict:
    return {"type": "user", "timestamp": ts, "origin": {"kind": "human"}, "cwd": "/w", "message": {"content": "go"}}


def transcript(projects: Path, sid: str, *stamps: str) -> str:
    path = projects / "p" / f"{sid}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(worked(ts)) + "\n" for ts in stamps), encoding="utf-8")
    return str(path)


def days(start: str, end: str) -> list[str]:
    first, last = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    return [(first + dt.timedelta(days=n)).isoformat() for n in range((last - first).days + 1)]


@pytest.fixture
def state(vault: Path) -> Path:
    path = vault / ".git" / "synapsidian"
    path.mkdir(parents=True, exist_ok=True)
    return path


@pytest.fixture
def projects(tmp_path: Path) -> Path:
    return tmp_path / "projects"


def write(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def queued(sid: str, day: str, path: str | None = None) -> dict:
    return {"ts": f"{day}T18:00:00Z", "session_id": sid, "date": day, "transcript_path": path}


def marked(sid: str, day: str, at: str = LATER) -> dict:
    return {"session_id": sid, "date": day, "marked_at": at, "note": None}


def test_status_lists_missed_days_and_missing_transcripts(run, vault, state, projects, tmp_path):
    path = transcript(projects, "sess-a", "2026-10-12T09:00:00Z", "2026-10-13T09:00:00Z")
    write(
        state / "session-queue.jsonl",
        [
            queued("sess-a", "2026-10-12", path),
            queued("sess-a", "2026-10-13", path),
            queued("sess-gone", "2026-10-13", str(tmp_path / "gone.jsonl")),
        ],
    )
    write(state / "session-marks.jsonl", [marked("sess-x", "2026-10-11", "2026-10-11T20:00:00+00:00")])
    (state / "activity-mark").write_text("2026-10-11\n", encoding="utf-8")

    _, out = run("sessions", "status", "--today", "2026-10-14", vault=vault, env=UTC)
    assert out["pending"] == {"2026-10-12": 1, "2026-10-13": 2}
    assert out["oldest_pending"] == "2026-10-12"
    assert out["missed"] == ["2026-10-12"]  # yesterday's pending day is not missed yet
    assert out["missing_transcripts"] == [{"date": "2026-10-13", "session_id": "sess-gone"}]
    assert out["last_evening_day"] == "2026-10-11"
    assert out["last_mark"].startswith("2026-10-11T")
    assert (out["queue_rows"], out["mark_rows"], out["floor"]) == (3, 1, "2026-10-12")

    _, caught_up = run("sessions", "status", "--today", "2026-10-13", vault=vault, env=UTC)
    assert caught_up["missed"] == []


def test_compact_drops_old_logged_rows_and_never_a_pending_day(run, vault, state, projects):
    old = transcript(projects, "s-old", "2026-10-01T09:00:00Z")
    queue = state / "session-queue.jsonl"
    marks = state / "session-marks.jsonl"
    write(
        queue,
        [queued("s-old", "2026-10-01", old), queued("s-other-machine", "2026-10-05"), queued("s-new", "2026-11-05")],
    )
    write(
        marks,
        [
            marked("s-old", "2026-10-01", "2026-10-01T20:00:00+00:00"),
            marked("s-old", "2026-10-01"),
            marked("s-new", "2026-11-05", "2026-11-05T20:00:00+00:00"),
            marked("s-new", "2026-11-05"),
        ],
    )
    today = ("--today", "2026-11-10")

    _, dry = run("sessions", "compact", "--dry-run", *today, vault=vault, env=UTC)
    assert dry["cutoff"] == "2026-10-05"  # the other machine's queued, unmarked session holds it back
    assert (dry["queue"], dry["marks"]) == ({"before": 3, "after": 3}, {"before": 4, "after": 1})
    assert len(rows(queue)) == 3 and len(rows(marks)) == 4  # a dry run changes nothing

    _, first = run("sessions", "compact", *today, vault=vault, env=UTC)
    assert first["ok"] and first["floor"] == "2026-10-05"
    assert rows(queue) == [
        {"date": "2026-10-05", "floor": True},
        queued("s-other-machine", "2026-10-05"),
        queued("s-new", "2026-11-05"),
    ]
    assert rows(marks) == [marked("s-new", "2026-11-05")]  # only the latest mark of a (session, day) counts
    _, pending = run("sessions", "pending", vault=vault, env=UTC)
    assert pending["days"] == {"2026-10-05": ["s-other-machine"]}

    run("sessions", "mark", "--date", "2026-10-05", "s-other-machine", vault=vault, env=UTC)
    _, second = run("sessions", "compact", *today, vault=vault, env=UTC)
    assert second["cutoff"] == "2026-10-27"
    assert rows(queue) == [{"date": "2026-10-27", "floor": True}, queued("s-new", "2026-11-05")]
    assert [r["session_id"] for r in rows(marks)] == ["s-new"]

    _, again = run("sessions", "compact", *today, vault=vault, env=UTC)
    assert again["ok"] and again["written"] == []  # nothing left to drop: the files stay as they are


def test_a_long_session_does_not_bring_back_days_whose_marks_were_dropped(run, vault, state, projects):
    path = transcript(projects, "s-long", "2026-10-01T09:00:00Z", "2026-10-30T09:00:00Z", "2026-11-09T09:00:00Z")
    write(state / "session-queue.jsonl", [queued("s-long", "2026-10-01", path), queued("s-other", "2026-11-05")])
    logged = [marked("s-long", day) for day in days("2026-10-01", "2026-11-09") if day != "2026-10-30"]
    write(state / "session-marks.jsonl", [*logged, marked("s-other", "2026-11-05")])

    _, before = run("sessions", "pending", vault=vault, env=UTC)
    assert before["days"] == {"2026-10-30": ["s-long"]}

    _, out = run("sessions", "compact", "--today", "2026-11-10", vault=vault, env=UTC)
    assert out["cutoff"] == out["floor"] == "2026-10-27"
    _, after = run("sessions", "pending", vault=vault, env=UTC)
    # Days before the cutoff lost their marks but stay logged; 10-30 sits before the first remaining
    # queue row (11-05), and the floor row keeps it in view.
    assert after["days"] == {"2026-10-30": ["s-long"]}


def test_an_emptied_queue_still_finds_open_sessions(run, vault, state, projects):
    old = transcript(projects, "s-old", "2026-10-01T09:00:00Z")
    transcript(projects, "s-open", "2026-11-09T09:00:00Z")  # never ended, so never queued
    write(state / "session-queue.jsonl", [queued("s-old", "2026-10-01", old)])
    write(state / "session-marks.jsonl", [marked("s-old", "2026-10-01")])

    _, out = run("sessions", "compact", "--today", "2026-11-10", vault=vault, env=UTC)
    assert out["queue"] == {"before": 1, "after": 1}
    assert rows(state / "session-queue.jsonl") == [{"date": "2026-10-27", "floor": True}]
    _, pending = run("sessions", "pending", vault=vault, env=UTC)
    assert pending["days"] == {"2026-11-09": ["s-open"]}


def test_compact_on_an_empty_state_changes_nothing(run, vault, state):
    _, out = run("sessions", "compact", "--today", "2026-11-10", vault=vault, env=UTC)
    assert out["ok"] and out["written"] == [] and out["floor"] is None
    assert not (state / "session-queue.jsonl").exists()


def test_rows_appended_while_compacting_are_kept(tmp_path, monkeypatch):
    import sessions  # the SessionEnd hook appends without a lock

    queue = tmp_path / "session-queue.jsonl"
    write(queue, [queued("s-old", "2026-10-01"), queued("s-new", "2026-11-05")])
    read = sessions.complete_lines(queue)
    late = queued("s-late", "2026-11-10")
    original_stat = Path.stat
    seen = []

    def stat_then_append(self, *args, **kwargs):  # the hook appends just before the size check

        if self == queue and not seen:
            seen.append(1)
            with queue.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(late) + "\n")
        return original_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", stat_then_append)
    assert sessions.rewrite(queue, read, [json.dumps(queued("s-new", "2026-11-05"))])
    assert rows(queue) == [queued("s-new", "2026-11-05"), late]
    assert not (tmp_path / "session-queue.jsonl.compact").exists()
