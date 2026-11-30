# synapsidian-work: morning steps (added to synapsidian's morning run)

**First:** `synapsidian note where` must list `synapsidian-work` under `extensions`. Without it the vault has no `slack` task source and no `1-1`, `standup` or `retro` meetings, so a note synapsidian-work writes would be refused. Skip every step below and say in one line of the report that `/synapsidian-work:setup` hasn't been run in this vault.

**After step 1, before gathering tasks:** invoke the skill `synapsidian-work:work-brief` and wait for its reply. The argument starts with `morning` and adds:
- `core-mail` when the morning run's `sources on:` line lists `mail` (the core reads mail this run, so work-brief skips email);
- `projects-github` when `synapsidian-projects hook morning` also printed steps this run and its `sources skip:` line doesn't list `github` (synapsidian-projects reads the pull requests, D168, so work-brief skips them).
With no `sources on:` line, use `morning`. Its `sources:` entries: `jira ✓` when `jira_projects` is set and an Atlassian connector is in the session (`jira – no connector`, or `jira off` when not set), `slack ✓` or `slack – no connector`, and `github ✓ (work)` only when work-brief read the pull requests itself. A source in `sources skip:` (`jira`, `slack`) is `off`: tell work-brief with `skip-<source>`. It reads pull requests, Jira, email (unless `core-mail`) and Slack, files new email and Slack asks as tasks (pull requests are only listed, never filed), and makes no commit. Gather tasks only after it, so the tasks it filed show up.

Its reply has four parts. Place them in the `brief` block:

- **Needs attention** lines: the add-on lines, after the tasks due today and before the core's source lines and people to follow up.
- **Done** lines (merged pull requests): after the closed tasks.
- `**Pull requests**` (absent with `projects-github`) and `**Jira**` sections: between Done and Coming up, as given.
- **Files** it touched: add them to the morning commit.

One item, one place: a task beats the email, Slack message or PR nudge about the same thing, and a message the core's mail source already listed is listed once; drop the duplicate.

If the skill isn't available or fails, carry on without it and say so in one line of the report.
