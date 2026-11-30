from __future__ import annotations

DAY = "2026-10-13"
DEVLOG = f"Devlog/{DAY} devlog.md"
DAILY = f"Daily/{DAY}.md"


def test_add_creates_the_devlog_and_daily_notes_and_embeds_once(run, vault):
    code, first = run("devlog", "add", "--date", DAY, vault=vault, stdin="Fixed the import\n")
    assert code == 0 and first["rel"] == DEVLOG and first["rels"] == [DEVLOG, DAILY] and first["bullets"] == 1
    _, second = run("devlog", "add", "--date", DAY, vault=vault, stdin="- Wrote the guide\n")
    assert second["rels"] == [DEVLOG] and second["bullets"] == 2

    devlog = (vault / DEVLOG).read_text()
    assert devlog.startswith(f"---\ntype: devlog\ncreated: {DAY}\ndate: {DAY}\n---\n")
    assert "<!-- @generated:devlog -->\n- Fixed the import\n- Wrote the guide\n<!-- @end -->" in devlog
    daily = (vault / DAILY).read_text()
    assert daily.count(f"![[{DAY} devlog]]") == 1
    assert daily.index("## Devlog") < daily.index(f"![[{DAY} devlog]]") < daily.index("## Written overnight")


def test_add_skips_a_bullet_the_day_has(run, vault):
    run("devlog", "add", "--date", DAY, vault=vault, stdin="- Fixed the import\n")
    _, again = run("devlog", "add", "--date", DAY, vault=vault, stdin="- Fixed the import\n")
    assert again["changed"] is False and again["rels"] == [] and again["bullets"] == 1


def test_set_replaces_the_day_and_empty_set_creates_nothing(run, vault):
    run("devlog", "add", "--date", DAY, vault=vault, stdin="- old\n")
    _, out = run("devlog", "set", "--date", DAY, vault=vault, stdin="- one\n- two\n")
    assert out["bullets"] == 2
    assert run("devlog", "get", "--date", DAY, vault=vault)[1] == "- one\n- two"
    _, empty = run("devlog", "set", "--date", "2026-10-12", vault=vault, stdin="")
    assert empty == {"ok": True, "rel": "Devlog/2026-10-12 devlog.md", "rels": [], "changed": False, "bullets": 0}
    assert not (vault / "Devlog/2026-10-12 devlog.md").exists() and not (vault / "Daily/2026-10-12.md").exists()


def test_get_reads_a_day_or_a_range(run, vault):
    assert run("devlog", "get", "--date", DAY, vault=vault) == (0, None)  # no note: nothing
    run("devlog", "set", "--date", "2026-10-11", vault=vault, stdin="- a\n")
    run("devlog", "set", "--date", DAY, vault=vault, stdin="- b\n")
    code, out = run("devlog", "get", "--since", "2026-10-10", "--until", DAY, vault=vault)
    assert code == 0 and out == "## 2026-10-11\n- a\n\n## 2026-10-13\n- b"
    assert run("devlog", "get", "--date", DAY, "--since", DAY, vault=vault)[0] == 2
    assert run("devlog", "get", "--since", DAY, "--until", "2026-10-01", vault=vault)[0] == 2


def test_the_daily_notes_old_block_is_left_alone(run, vault):
    (vault / "Daily").mkdir()
    head = f"---\ntype: daily\ncreated: {DAY}\ndate: {DAY}\n---\n"
    old = head + "## Devlog\n<!-- @generated:devlog -->\n- earlier\n<!-- @end -->\n"
    (vault / DAILY).write_text(old)
    _, out = run("devlog", "add", "--date", DAY, vault=vault, stdin="- later\n")
    assert out["rels"] == [DEVLOG, DAILY]
    daily = (vault / DAILY).read_text()
    assert daily.startswith(old.rstrip("\n")) and daily.endswith(f"![[{DAY} devlog]]\n")
    assert run("devlog", "get", "--date", DAY, vault=vault)[1] == "- later"


def test_a_daily_note_that_links_the_devlog_gets_no_embed(run, vault):
    (vault / "Daily").mkdir()
    linked = f"---\ntype: daily\ncreated: {DAY}\ndate: {DAY}\n---\nSee [[{DAY} devlog|the log]].\n"
    (vault / DAILY).write_text(linked)
    run("devlog", "add", "--date", DAY, vault=vault, stdin="- x\n")
    assert (vault / DAILY).read_text() == linked


def test_refuses_a_credential_and_a_broken_block(run, vault):
    token = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
    code, out = run("devlog", "add", "--date", DAY, vault=vault, stdin=f"- used {token}\n")
    assert code == 2 and out["problems"] and not (vault / DEVLOG).exists()
    run("devlog", "add", "--date", DAY, vault=vault, stdin="- x\n")
    note = vault / DEVLOG
    note.write_text(note.read_text().replace("<!-- @end -->\n", ""))
    assert run("devlog", "add", "--date", DAY, vault=vault, stdin="- y\n")[0] == 5
    assert run("devlog", "get", "--date", DAY, vault=vault)[0] == 5


def test_a_block_deleted_by_hand_comes_back(run, vault):
    run("devlog", "add", "--date", DAY, vault=vault, stdin="- x\n")
    note = vault / DEVLOG
    note.write_text(f"---\ntype: devlog\ncreated: {DAY}\ndate: {DAY}\n---\nmy own words\n")
    run("devlog", "add", "--date", DAY, vault=vault, stdin="- y\n")
    assert note.read_text().endswith("my own words\n\n<!-- @generated:devlog -->\n- y\n<!-- @end -->\n")


HEAD = f"---\ntype: daily\ncreated: {DAY}\ndate: {DAY}\n---\n"


def old_daily(vault, day=DAY, block="- earlier\n- shared\n", tail=""):
    (vault / "Daily").mkdir(exist_ok=True)
    head = HEAD.replace(DAY, day)
    devlog = f"## Devlog\n<!-- @generated:devlog -->\n{block}<!-- @end -->\n{tail}"
    text = f"{head}## Notes\nmine\n\n{devlog}\n## Written overnight\n"
    (vault / f"Daily/{day}.md").write_text(text)
    return text


def test_migrate_merges_into_the_devlog_note_and_embeds_in_place(run, vault):
    run("devlog", "add", "--date", DAY, vault=vault, stdin="- shared\n- later\n")
    old_daily(vault)
    code, out = run("devlog", "migrate", vault=vault)
    assert code == 0 and out["rels"] == [DEVLOG, DAILY] and out["skipped"] == []
    assert out["days"] == [{"date": DAY, "daily": DAILY, "devlog": DEVLOG, "moved": 2, "kept": 1, "bullets": 3}]
    assert run("devlog", "get", "--date", DAY, vault=vault)[1] == "- earlier\n- shared\n- later"
    daily = (vault / DAILY).read_text()
    assert "@generated:devlog" not in daily
    assert daily == f"{HEAD}## Notes\nmine\n\n## Devlog\n![[{DAY} devlog]]\n\n## Written overnight\n"


def test_migrate_removes_the_block_when_the_daily_note_embeds_the_devlog(run, vault):
    old_daily(vault, tail=f"![[{DAY} devlog]]\n")
    _, out = run("devlog", "migrate", vault=vault)
    assert out["days"][0]["moved"] == 2
    daily = (vault / DAILY).read_text()
    assert daily.count(f"[[{DAY} devlog]]") == 1 and "@generated:devlog" not in daily
    assert "## Devlog\n![[" in daily


def test_migrate_leaves_an_empty_block_alone(run, vault):
    text = old_daily(vault, block="")
    _, out = run("devlog", "migrate", vault=vault)
    assert out == {"ok": True, "dry_run": False, "rels": [], "days": [], "skipped": []}
    assert (vault / DAILY).read_text() == text and not (vault / "Devlog").exists()


def test_migrate_twice_changes_nothing_and_dry_run_writes_nothing(run, vault):
    text = old_daily(vault)
    _, dry = run("devlog", "migrate", "--dry-run", vault=vault)
    assert dry["dry_run"] is True and dry["rels"] == [DEVLOG, DAILY] and dry["days"][0]["moved"] == 2
    assert (vault / DAILY).read_text() == text and not (vault / DEVLOG).exists()
    _, first = run("devlog", "migrate", vault=vault)
    assert first["rels"] == dry["rels"] and first["days"] == dry["days"]
    before = {p: p.read_text() for p in (vault / DAILY, vault / DEVLOG)}
    _, second = run("devlog", "migrate", vault=vault)
    assert second["rels"] == [] and second["days"] == []
    assert {p: p.read_text() for p in before} == before


def test_migrate_skips_a_broken_block_and_moves_the_other_days(run, vault):
    old_daily(vault)
    broken = HEAD + "## Devlog\n<!-- @generated:devlog -->\n- lost end\n\n## Written overnight\n"
    (vault / "Daily/2026-10-12.md").write_text(broken)
    code, out = run("devlog", "migrate", vault=vault)
    assert code == 0 and out["rels"] == [DEVLOG, DAILY]
    assert [s["rel"] for s in out["skipped"]] == ["Daily/2026-10-12.md"]
    assert (vault / "Daily/2026-10-12.md").read_text() == broken
    assert not (vault / "Devlog/2026-10-12 devlog.md").exists()


def test_migrate_skips_a_day_whose_devlog_note_is_broken(run, vault):
    run("devlog", "add", "--date", DAY, vault=vault, stdin="- x\n")
    note = vault / DEVLOG
    note.write_text(note.read_text().replace("<!-- @end -->\n", ""))
    text = old_daily(vault)
    _, out = run("devlog", "migrate", vault=vault)
    assert out["rels"] == [] and out["skipped"][0]["rel"] == DEVLOG
    assert (vault / DAILY).read_text() == text


def test_migrate_takes_no_date(run, vault):
    assert run("devlog", "migrate", "--date", DAY, vault=vault)[0] == 2
    assert run("devlog", "get", "--dry-run", vault=vault)[0] == 2
