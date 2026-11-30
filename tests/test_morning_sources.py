"""The morning run's sources (D162, D167): automatic sources with the `morning_skip` opt-out, `email`
as a core task source, the `sources` reference and the add-ons' hand-offs."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from conftest import CORE, PROJECTS, ROOT, WORK, install_projects_extension, install_work_extension
from synapsidianlib import config, schema

EMAIL_TASK = {
    "type": "task",
    "created": "2026-11-26",
    "summary": "Alex asked for the report",
    "id": "T1",
    "status": "todo",
    "priority": "medium",
    "source": "email",
    "source_link": "https://mail.example.com/thread/1",
}


@pytest.fixture
def no_saved_options(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Never read the developer's real settings.json."""
    monkeypatch.setenv("SYNAPSIDIAN_SETTINGS_FILE", str(tmp_path / "no-settings.json"))
    monkeypatch.delenv("CLAUDE_PLUGIN_OPTION_MORNING_SKIP", raising=False)


def test_the_option_is_declared_as_an_optional_list():
    manifest = json.loads((CORE / ".claude-plugin" / "plugin.json").read_text())
    option = manifest["userConfig"]["morning_skip"]
    assert option["type"] == "string" and option["multiple"] is True
    assert option["required"] is False and "default" not in option
    assert "morning_sources" not in manifest["userConfig"]


@pytest.mark.parametrize("raw", ['["mail"]', "mail", "mail,\n", " mail "])
def test_morning_skip_reads_every_spelling(raw, no_saved_options, monkeypatch):
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_MORNING_SKIP", raw)
    assert config.option_list("morning_skip") == ["mail"]


@pytest.mark.parametrize("raw", ["", "  ", "${user_config.morning_skip}", "[]"])
def test_an_empty_or_unsubstituted_option_skips_nothing(raw, no_saved_options, monkeypatch):
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_MORNING_SKIP", raw)
    assert config.option_list("morning_skip") == []


def test_the_option_falls_back_to_settings_json(tmp_path, monkeypatch, no_saved_options):
    settings = tmp_path / "settings.json"
    options = {"options": {"morning_skip": ["mail"]}}
    settings.write_text(json.dumps({"pluginConfigs": {"synapsidian@synapsidian": options}}))
    monkeypatch.setenv("SYNAPSIDIAN_SETTINGS_FILE", str(settings))
    assert config.option_list("morning_skip") == ["mail"]


def test_email_is_a_core_task_source_with_or_without_the_work_extension(vault):
    core = schema.load(vault)
    assert "email" in core.fields_for("task")["source"].enum
    assert not [i for i in schema.validate(EMAIL_TASK, "Tasks/T1 Send the report.md", core) if "`source`" in i]

    work = schema.load(install_work_extension(vault))
    values = work.fields_for("task")["source"].enum
    assert values.count("email") == 1 and {"slack", "jira", "github"} <= set(values)
    assert not [i for i in schema.validate(EMAIL_TASK, "Tasks/T1 Send the report.md", work) if "`source`" in i]


def test_ref_sources_prints_the_contract_and_the_design_copy_is_gone():
    proc = subprocess.run([str(CORE / "bin" / "synapsidian"), "ref", "sources"], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert "## Source: `mail`" in proc.stdout and "## Filing asks as tasks" in proc.stdout
    assert "## Source: `calendar`" in proc.stdout and "## The `sources:` line" in proc.stdout
    assert "No auto-detection" not in proc.stdout and "morning_skip" in proc.stdout
    assert "per source" in proc.stdout and "Implementation" not in proc.stdout
    assert not (ROOT / "references" / "morning-sources.md").exists()


def test_work_hands_mail_to_the_core_when_it_is_on():
    proc = subprocess.run([str(WORK / "bin" / "synapsidian-work"), "hook", "morning"], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert "sources on:" in proc.stdout and "`core-mail`" in proc.stdout
    brief = (WORK / "skills" / "work-brief" / "SKILL.md").read_text()
    assert "core-mail" in brief and "synapsidian ref sources" in (WORK / "references" / "commitments.md").read_text()
    morning = (CORE / "skills" / "morning" / "SKILL.md").read_text()
    assert "${user_config.morning_skip}" in morning and "sources on: calendar, mail" in morning
    assert "sources skip:" in morning and "synapsidian-projects hook morning" in morning


def test_work_leaves_pull_requests_to_projects():
    proc = subprocess.run([str(WORK / "bin" / "synapsidian-work"), "hook", "morning"], capture_output=True, text=True)
    assert "projects-github" in proc.stdout
    brief = (WORK / "skills" / "work-brief" / "SKILL.md").read_text()
    assert "projects-github" in brief
    hook = subprocess.run(
        [str(PROJECTS / "bin" / "synapsidian-projects"), "hook", "morning"], capture_output=True, text=True
    )
    assert "sources skip:" in hook.stdout and "projects-github" in hook.stdout


def test_github_is_a_task_source_with_the_projects_extension_alone(vault):
    projects = schema.load(install_projects_extension(vault))
    assert "github" in projects.fields_for("task")["source"].enum
    both = schema.load(install_work_extension(vault))
    assert both.fields_for("task")["source"].enum.count("github") == 1
