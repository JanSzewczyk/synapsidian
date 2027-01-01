# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

The sections before synapsidian-dock 0.6.0 were reconstructed from git history on 2026-11-17, from the
commits that changed each plugin's version; some versions in between had no release commit of their
own and are folded into the next one.

## [0.41.2 synapsidian] — 2027-01-01

### Changed

- `/synapsidian:evening` may run `synapsidian-projects task-prs` without asking.

## [0.19.0 synapsidian-projects] — 2027-01-01

### Added

- The evening run marks, in the Log of open tasks, pull requests merged since, and adds `looks done` when none in that Log is still open. It closes nothing (D177).
- `synapsidian-projects task-prs`.

## [0.41.1 synapsidian] — 2026-12-29

### Fixed

- `synapsidian source`, and with it source copies in `/synapsidian:ingest` and `/synapsidian:research`, no longer fails on a fresh install or after an update when Python 3.15 is installed. The script now runs on Python 3.12 to 3.14, because `onnxruntime`, which it needs through `markitdown`, has no build for 3.15 yet.

## [0.41.0 synapsidian] — 2026-12-17

### Added

- `synapsidian sessions status`: pending days, days the evening run missed, its last run, missing transcripts and the queue size (D175).
- `synapsidian sessions compact`: drops session-queue and mark rows older than the 14-day scan window, never a day still pending; the evening run ends with it (D175).
- The morning brief says when the evening run is behind (`evening run behind: …` under Needs attention).

### Changed

- Session-queue rows name the machine that ended the session (`host`, or `SYNAPSIDIAN_HOST`). On a vault synced between machines, another machine's session whose transcript isn't here is left for that machine's evening run for up to 14 days instead of being marked as missing (D176). Schedule the evening run on each machine.

## [0.18.1 synapsidian-projects] — 2026-12-17

### Changed

- Requires synapsidian ~0.41.0.

## [0.9.4 synapsidian-work] — 2026-12-17

### Changed

- Requires synapsidian ~0.41.0.

## [0.9.6 synapsidian-dock] — 2026-12-17

### Changed

- Requires synapsidian ~0.41.0.

## [0.40.0 synapsidian] — 2026-12-13

### Added

- `synapsidian activity`: the day's work outside Claude Code sessions (tasks closed, meeting notes written in, captures, notes changed outside synapsidian), plus `days` and `mark`.

### Changed

- The evening devlog also holds that work, one bullet per piece of work, and days without a session are processed too (D174).

## [0.18.0 synapsidian-projects] — 2026-12-13

### Added

- The evening devlog gets your commits and merged pull requests in every active project's `repo`, read only (`repo-log`, `hook evening`; needs synapsidian 0.40.0).

### Changed

- Requires synapsidian ~0.40.0.

## [0.9.3 synapsidian-work] — 2026-12-13

### Changed

- Requires synapsidian ~0.40.0.

## [0.9.5 synapsidian-dock] — 2026-12-13

### Changed

- Requires synapsidian ~0.40.0.

## [0.39.0 synapsidian] — 2026-12-13

### Added

- `/synapsidian:task refine <Tn>` makes a task ready to implement: it researches the task in the vault, the code (read only) and the web for the gaps, asks the open questions, and writes Goal, Current state, Scope, Done when, Approach and Open questions into the task, each requirement with its source. A second run replaces the sections (D173).
- A task field `refined`: the day the task was found ready to implement.

### Changed

- `task add` checks whether a new task is ready as it stands: a ready one gets `refined` set to today, the rest end with a pointer to `task refine`. Asked to research the new task, it refines it at once.

## [0.17.0 synapsidian-projects] — 2026-12-13

### Added

- `synapsidian-projects hook refine`: `task refine` on a project's task finds the hub's repository on this device and reads its code, read only (needs synapsidian 0.39.0).

### Changed

- Requires synapsidian ~0.39.0.

## [0.9.2 synapsidian-work] — 2026-12-13

### Changed

- Requires synapsidian ~0.39.0.

## [0.9.4 synapsidian-dock] — 2026-12-13

### Changed

- Requires synapsidian ~0.39.0.

## [0.16.0 synapsidian-projects] — 2026-12-12

### Added

- The morning brief says what is new on GitHub and since when: entries end with `new`, `since <date>`, `for <n> days` or `was: <yesterday's text>`, counted by `repo-brief` from a history kept in the add-on's state folder, never in the vault (D172).
- A pull request ready to merge, an issue, a discussion or a review still listed after 7 days moves to **Needs attention**.
- `repo-brief --state DIR [--record]` and `repo-history --state DIR --since DATE --until DATE`.
- The periodic review lists the GitHub items seen on 3 or more mornings of the period (needs synapsidian 0.38.1).

### Changed

- `project status` shows the same ages, read-only.

## [0.38.1 synapsidian] — 2026-12-12

### Changed

- The review may run `synapsidian-projects repo-history`, so it can list the GitHub items that kept coming back.

## [0.15.0 synapsidian-projects] — 2026-12-05

### Changed

- The morning brief's **Projects** section names only the projects with something worth a look, and lists those things; stats, releases and `quiet` lines are gone (D171).
- A critical or high security alert, or a leaked secret, shows the whole breakdown in **Needs attention** instead of `N critical/high alerts`.
- `repo-brief` returns `look` entries beside `attention`, repositories busiest first.

### Added

- Alerts that can't be read (Dependabot or code scanning off) are shown as something to look at.
- Code quality findings are counted where GitHub's API serves them.

### Fixed

- Alert counts are no longer cut off at 100.

## [0.38.0 synapsidian] — 2026-12-05

### Added

- Tasks follow your sessions: after each turn a `Stop` hook moves a task the session works on to `doing` and logs the session and its pull requests. A session names its task by a title or branch with `Tn`, a `[[Tn …]]` link, or a first `/command Tn` (D170).
- The daily note gets a **Tasks** block: done, looks done, started, in progress (with their sessions) and added. `synapsidian sessions tasks` prints it.
- The evening run writes each worked task's Log through a Haiku subagent, closes a task only on clear evidence and marks other delivered work `looks done`.
- Session digests name their tasks on a `tasks:` line.

### Changed

- `setup selftest` also checks the task-tracking hook; start a new session after updating so the hook loads.

## [0.9.1 synapsidian-work] — 2026-12-05

### Changed

- Requires synapsidian ~0.38.0.

## [0.14.1 synapsidian-projects] — 2026-12-05

### Changed

- Requires synapsidian ~0.38.0.

## [0.9.3 synapsidian-dock] — 2026-12-05

### Changed

- Requires synapsidian ~0.38.0.

## [0.37.1 synapsidian] — 2026-11-30

### Fixed

- The morning brief's `sources:` line lists only the core sources and the sources of installed add-ons; a vault without synapsidian-work no longer shows `jira – no add-on · slack – no add-on`, nor one without synapsidian-projects `github – no add-on` (D169).

## [0.37.0 synapsidian] — 2026-11-30

### Added

- `morning_skip` option: sources the morning run must not read (`calendar`, `mail`, or an add-on's `github`, `jira`, `slack`) (D167).
- Every morning brief and report ends with a `sources:` line: each source and how it went (`✓`, `off`, `– no connector`, `– no add-on`, or an add-on's reason).
- The morning run calls `synapsidian-projects hook morning` when synapsidian-projects is installed, for the projects' GitHub repositories (D168).
- `/synapsidian:schedule check` reads the `sources:` line of the latest scheduled brief and names each source that run could not reach.

### Changed

- The morning run reads mail whenever a mail connector is in the session, like the calendar; no opt-in. `sources.md` gets a row for the calendar.

### Removed

- The `morning_sources` option. To keep mail out of the brief, list `mail` in `morning_skip`.

## [0.9.0 synapsidian-work] — 2026-11-30

### Added

- `work-brief` takes `projects-github` (synapsidian-projects reads the pull requests, so it skips them), `skip-jira` and `skip-slack` (from the core's `morning_skip`).

### Changed

- With synapsidian-projects installed, the morning run reads pull requests once, there; without it, `github_repos` works as before.
- Requires synapsidian ~0.37.0.

## [0.14.0 synapsidian-projects] — 2026-11-30

### Added

- `synapsidian-projects repo-brief`: reads, through `gh` and only reading, the GitHub repository of every project not `done` or `dropped` (archived repositories skipped): pull requests, issues (assigned, new, flagged, stale, unanswered mentions), CI on the default branch, releases, Dependabot, code scanning and secret scanning alerts, discussions and milestones (D168).
- `synapsidian-projects hook morning`: a **Projects** section in the morning brief, failing CI, critical alerts, escalated PRs and unanswered mentions under Needs attention, merged PRs under Done, and issues assigned to you filed as tasks (`source: github`). Pull requests are never filed.
- `project status` adds the repository's GitHub facts since the last status.
- `github` is a `task.source` value of the extension; run `/synapsidian-projects:setup` after updating.

### Changed

- Requires synapsidian ~0.37.0.

## [0.9.2 synapsidian-dock] — 2026-11-30

### Changed

- Requires synapsidian ~0.37.0.

## [0.36.1 synapsidian] — 2026-11-30

### Fixed

- `sessions digest` reads each session's subagent transcripts: their edited files and notable commands count as the session's work, and a `subagents:` line names each one (D166).
- Temp, scratchpad, plan and auto-memory files are no longer listed as work and no longer make a session count as having work.
- The digest heading uses the title you gave a session (`custom-title`), then Claude Code's own, then the app's agent name, instead of falling back to the session id.

## [0.36.0 synapsidian] — 2026-11-30

### Added

- `synapsidian devlog get|set|add`: the one way to read and write the devlog; `get --since/--until` reads a range (D164).
- Note type `devlog`: one note per day, `Devlog/<date> devlog.md`; `setup` creates `Devlog/`.
- `synapsidian devlog migrate [--dry-run]` moves an older daily note's devlog block into that day's devlog note, its bullets before any the note already had, and leaves `![[<date> devlog]]` in its place. A broken block skips its day. `setup` runs it in a commit of its own (D165).

### Changed

- The devlog moves out of the daily note into the day's devlog note. `set`/`add` embed `![[<date> devlog]]` under the daily note's `## Devlog` once; the daily template no longer holds a devlog block.
- `evening`, `save`, `ingest`, `research`, `think` and the Gemini meeting import write through `devlog set`/`add`; `recap`, `review` and `think` read through `devlog get`.
- A devlog note is a log like a daily note: a link from it doesn't make a note reachable, and `find` ranks it lower.
- An older daily note's devlog block is no longer read. Re-run `/synapsidian:setup` after updating: it moves those blocks into devlog notes and refreshes `Templates/Daily.md`.

## [0.8.1 synapsidian-work] — 2026-11-30

### Changed

- `standup` reads the devlog through `synapsidian devlog get`.
- Requires synapsidian ~0.36.0.

## [0.13.4 synapsidian-projects] — 2026-11-30

### Changed

- `architect` adds its devlog bullet through `synapsidian devlog add`.
- Requires synapsidian ~0.36.0.

## [0.9.1 synapsidian-dock] — 2026-11-30

### Changed

- Requires synapsidian ~0.36.0.

## [0.9.0 synapsidian-dock] — 2026-11-29

### Added

- A decide row in the band for the most urgent overdue task: Done, Tomorrow, This week, Drop or Open, each on one key.
- A “● Now” chip in the band for the task in progress.
- ✕ folds the band to one line; Show (or `/synapsidian`) brings it back.
- Quick add in the Tasks pane: one line with the title, a due date (`tomorrow`, a weekday, an ISO date), `!priority` and `#project`, with a preview before it is written.
- Undo in the pane footer (`u`) writes back the last change as one more commit.
- Tomorrow in a task's details moves its due date one day on.
- In the terminal, the focused row's status moves sit on the pane's last line.

### Changed

- Project headings in the pane count tasks by state, and empty tabs say what they will hold.

## [0.8.0 synapsidian-dock] — 2026-11-26

### Changed

- The band shows as soon as a session starts, with no command. `show_dock_band` now defaults to on; turned off, the band waits for `/synapsidian` as before. If your settings already store `show_dock_band: false`, turn it on to get the band at start.

## [0.35.0 synapsidian] — 2026-11-26

### Added

- Option `morning_sources`: external sources the morning run reads, read-only, through a connector in the session. Empty reads none; a connector being there is never enough (D162).
- Source `mail`: `/synapsidian:morning` reads inbox threads not from you since the previous morning run (at most 3 days, 20 threads opened) and files unanswered asks as tasks, at most 5 a run, deduplicated by thread link, by meaning against open tasks and against tasks closed in the last 7 days. Each task it filed, and each ask it saw but did not file, gets a line in Needs attention. An unknown value, or `mail` with no mail connector, is one line in the run's report.
- `email` is a core `task.source` value.
- `synapsidian ref sources` prints the sources contract and the rules for filing asks as tasks, for add-ons.

## [0.8.0 synapsidian-work] — 2026-11-26

### Changed

- With `mail` in the core's `morning_sources`, the morning run calls `work-brief` with `morning core-mail` and it skips email, so mail is read once. With `mail` off, it reads email as before.
- Asks are filed by the core's rules (`synapsidian ref sources`), at most 5 tasks per source per run: email and Slack can now file 5 each, where the total was 5.
- Requires synapsidian ~0.35.0.

## [0.13.3 synapsidian-projects] — 2026-11-26

### Changed

- Requires synapsidian ~0.35.0.

## [0.7.4 synapsidian-dock] — 2026-11-26

### Changed

- Requires synapsidian ~0.35.0.

## [0.34.2 synapsidian] — 2026-11-25

### Added

- An extension's `extension.yaml` can name the oldest core it needs: `requires: synapsidian >= X.Y.Z`. An older core refuses to load the schema with a message that says to update synapsidian, and `setup extension` refuses to install such an extension (D161).

### Fixed

- A vault schema that won't load (a broken extension, or one for a newer core) no longer ends in a Python traceback. `note`, `health` and `source` answer `{"ok": false, "error": …}` with exit 2. The `>>` capture says why it failed. The session brief adds one line about it and keeps the rest.

## [0.7.2 synapsidian-work] — 2026-11-25

### Changed

- The extension requires synapsidian 0.34.0 or later (`requires` in `extension.yaml`). `/synapsidian-work:setup` tells you to update synapsidian when the core is older.

## [0.13.2 synapsidian-projects] — 2026-11-25

### Changed

- The extension requires synapsidian 0.34.0 or later (`requires` in `extension.yaml`). `/synapsidian-projects:setup` tells you to update synapsidian when the core is older.

## [0.7.3 synapsidian-dock] — 2026-11-25

### Fixed

- When synapsidian fails without a JSON answer, the toast shows the error itself (the last line of its output) instead of the first lines of a Python traceback.

## [0.34.1 synapsidian] — 2026-11-25

### Changed

- README: developed and tested on macOS; setup also finds Obsidian on Windows and Linux, and the hooks need a POSIX shell (`/bin/sh`).

## [0.7.1 synapsidian-work] — 2026-11-25

### Fixed

- The setup skill's description and the README name `working_hours` and the `## Work` sections among the About fields setup fills.

## [0.13.1 synapsidian-projects] — 2026-11-25

### Fixed

- `/synapsidian-projects:architect` no longer advertises a `[module]` argument it never read; it takes `<project> [app]`.

## [0.7.2 synapsidian-dock] — 2026-11-25

### Fixed

- The README requires synapsidian 0.34.x, as the manifest's `~0.34.0` does, instead of "0.32.0 or later".

## [0.34.0 synapsidian] — 2026-11-24

### Added

- About.md declares its body sections in the schema; an add-on adds its own with `extend: about: sections:` (a section, or a `###` subsection of one).
- `setup about [--owner P]` lists the questions still empty; setup interviews you about them, each with a Skip, and asks again the next time it runs.
- `note fill` takes the declared sections of About.md (`--subsection`), never Rules.
- About fields `language` and `interests`.

### Changed

- The brief labels each About part (1,200 characters instead of 700).
- `working_hours` moved to synapsidian-work; elsewhere `setup apply` turns it into a line under How I work.

## [0.7.0 synapsidian-work] — 2026-11-24

### Added

- `working_hours` field and a `## Work` section (with `### Work` under Current focus) in About.md; setup interviews you about them.

### Changed

- Requires synapsidian ~0.34.0.

## [0.13.0 synapsidian-projects] — 2026-11-24

### Added

- A `## Projects` section in About.md; setup asks about it.

### Changed

- Requires synapsidian ~0.34.0.

## [0.7.1 synapsidian-dock] — 2026-11-24

### Changed

- Requires synapsidian ~0.34.0.

## [0.7.0 synapsidian-dock] — 2026-11-17

### Added

- On the desktop, badges: each row shows its state (`● In progress`, `○ To do`, `◑ Waiting`, `⊘ Blocked`), `High` for high priority and when it is due, red when late and amber for today. Section counts, the open task's facts and the band's facts are badges too.

### Changed

- On the desktop, a row opens on a press of its title (the `›` toggle is gone). The open task is a card with its title in bold, closed by a press on its id.
- Hovering a row tints it with rounded corners and shows its two likeliest status moves before the badges, without moving or resizing the row.
- Tabs are equal buttons with their counts. The desktop no longer shows hotkey badges, which read as counts.
- The band's close button is a ✕.

### Fixed

- The open task's card and a hovered row are tinted again on the desktop, which drew nothing for the theme's `userMessageBackground`.

## [0.6.0 synapsidian-dock] — 2026-11-17

### Changed

- Needs Claude Code 2.1.299 or later (was 2.1.287): the dock's spacing and type sizes need it, and older builds draw no dock.
- A new look in the Claude theme's own colours, so the dock follows a light, dark or custom theme.
- The band opens with a synapsidian mark (`✻` in the terminal); only the overdue task is in the alert colour, and the close button is the app's own.
- The pane opens on the date, today's meetings and the Inbox count; tabs show their counts, and Refresh says how old the lists are.
- A row reads state mark, id, title and when it is due (`9d late`, `today`, `tomorrow`, a weekday, a date). On the desktop, a row opens from the `›` at its end.
- The Claude dropdown is now two buttons, Ask Claude (`a`) and Hand to Claude (`c`); both still only put a draft in the prompt box.

### Added

- On the desktop, hovering a row shows its two likeliest status moves (for a task in progress, Done and Waiting).
- The details offer those two moves as buttons that change the task with one key while the pane has focus: `s` Start, `d` Done, `w` Waiting, `t` back to to-do.

## [0.33.1 synapsidian] — 2026-11-17

### Fixed

- `block set` and `note set` refuse text that looks like a credential, as `note new` and `note fill` already did; the session digest and memory reader print `[redacted]` in its place.
- A date in a file name is the note's own date (else `created`), and `note new` refuses a title that repeats the file name's date.
- `synapsidian commit` reports the broken links a commit added (and commits anyway), so ingest, research, think and architect no longer run a health pass for it.
- `health` lists a note as an orphan unless a note other than a daily, review or capture note links to it.
- `daily` leaves a brief the morning run filled alone.

## [0.12.5 synapsidian-projects] — 2026-11-17

### Fixed

- Text fixes in project and architect after the core's commit now reports broken links (D158).

## [0.6.3 synapsidian-work] — 2026-11-17

### Fixed

- Follows the core's D158 changes; the extension version moves with the plugin.

## [0.5.0 synapsidian-dock] — 2026-11-13

### Changed

- The band no longer shows when a session starts; `/synapsidian` shows it. The `show_dock_band` option now defaults to off and, turned on, brings the band back at every start.

## [0.4.1 synapsidian-dock] — 2026-11-05

### Changed

- Back to the Status, Due and Claude dropdowns with an Open in Obsidian button: 0.4.0's Actions menu looked much worse in the desktop app.

## [0.4.0 synapsidian-dock] — 2026-11-05

### Added

- An Actions button that opens a column of the task actions with no value (ask Claude about it, ask Claude to do it, open in Obsidian).

## [0.3.0 synapsidian-dock] — 2026-11-05

### Changed

- One control per kind of task action: a Status dropdown showing the current status, a Due dropdown (today, this Sunday, the month's or year's end, or no date), Open in Obsidian, and a Claude dropdown whose drafts wait in the prompt box.

## [0.2.0 synapsidian-dock] — 2026-11-05

### Added

- Rows show a state badge (to do, in progress, waiting, blocked) and a priority chip, and go by priority, then due date.
- A press on a row opens the task's summary, its facts and its actions; `/synapsidian tasks` opens the pane.

## [0.1.3 synapsidian-dock] — 2026-11-05

### Fixed

- In the desktop app `/synapsidian` shows the band instead of printing the lists, and the band keeps a step of space so its buttons don't overlap the band above.

## [0.1.2 synapsidian-dock] — 2026-11-05

### Changed

- The band is the way in: its Tasks button opens the pane, ✕ hides the band for the session and `/synapsidian` shows it again; `claude -p` still gets the lists as text.

## [0.1.1 synapsidian-dock] — 2026-11-05

### Fixed

- The dock finds `synapsidian` in the desktop app, which leaves plugins' `bin/` folders off a mod's PATH: it runs the newest installed synapsidian's `bin/synapsidian` instead.
- A timeout is no longer reported as a missing command, and button labels no longer repeat their hotkey.

## [0.1.0 synapsidian-dock] — 2026-11-05

### Added

- First release: the dock moves out of the core into its own add-on, a Claude Code mod with a band above the prompt (overdue, due today, in progress, Inbox) and a `/synapsidian` pane (Today, Projects, Writes) whose keys close, start, move or drop a task, open it in Obsidian or draft a prompt about it. It reaches the core only through `synapsidian brief --json`, `note set` and `commit`.

## [0.32.3 synapsidian] — 2026-11-05

### Added

- `brief --json` carries each task's one-line summary, for the dock's details.

## [0.32.2 synapsidian] — 2026-11-05

### Fixed

- Setup finds Obsidian on Linux and Windows too (Flatpak included): its folder, install locations, process check, how to quit it and the command that opens a vault, per system. It asks you to confirm Obsidian is closed where it can't check, and URL-encodes the vault name.

## [0.32.1 synapsidian] — 2026-11-05

### Removed

- The dock mod leaves the core for the new synapsidian-dock add-on; the core keeps `brief --json` for it.

## [0.32.0 synapsidian] — 2026-11-05

### Added

- `brief --json`: the session brief's agenda as JSON, from the same function as the brief.
- The first synapsidian dock mod, a band and a `/synapsidian` task pane (moved to synapsidian-dock in 0.32.1).

## [0.31.5 synapsidian] — 2026-11-04

### Changed

- Each plugin has its own README (what it is, requirements, install, options, every skill); the root README links to them.

## [0.31.4 synapsidian] — 2026-11-04

### Added

- Every setup ends with a ready / added / still needed report; still needed names each missing Obsidian plugin, what needs it and how to add it.

## [0.12.4 synapsidian-projects] — 2026-11-04

### Changed

- A README of its own, with every skill and how it meets the core.

## [0.12.3 synapsidian-projects] — 2026-11-04

### Added

- Setup ends with the ready / added / still needed report.

### Changed

- Requires the Excalidraw Extras Obsidian plugin.

## [0.6.2 synapsidian-work] — 2026-11-04

### Changed

- A README of its own, with every skill and how it meets the core.

## [0.6.1 synapsidian-work] — 2026-11-04

### Added

- Setup ends with the ready / added / still needed report.

## [0.31.3 synapsidian] — 2026-11-03

### Fixed

- A space after the comma in a list of links no longer cuts the next wikilink at its first comma: `[[A]], [[B, with commas]]` is read whole.

## [0.31.2 synapsidian] — 2026-11-03

### Fixed

- A recurring task's next occurrence no longer copies `blocked_by`.

## [0.31.1 synapsidian] — 2026-11-03

### Added

- The weekly review gets a Projects section from synapsidian-projects when that add-on is installed.

## [0.31.0 synapsidian] — 2026-11-03

### Added

- Tasks can wait on other tasks (`blocked_by`): the briefs say blocked by while a blocker is open, and closing a task names the tasks it frees.

## [0.12.2 synapsidian-projects] — 2026-11-03

### Fixed

- Text on doing and waiting nodes stays readable in Obsidian's dark theme.

## [0.12.1 synapsidian-projects] — 2026-11-03

### Fixed

- A blocker counts wherever it is filed; the status window starts the day after the last status line; done and one-day milestones show in the gantt; a map rename needs the old title gone; a flow refuses another project's milestone or change.

## [0.12.0 synapsidian-projects] — 2026-11-03

### Added

- Project status: what closed since the hub's last Log line, what is in progress or blocked, and each open milestone's progress and days to target, written only on your yes.
- Project close: asks per open task, milestone and change whether to close, drop or move it, writes a Retro and closes the project in one commit.
- A Projects section in the weekly review, one progress line per active project.

## [0.11.0 synapsidian-projects] — 2026-11-03

### Added

- Hubs get a Risks section, and projects link their owner, stakeholders and goals.
- Flow diagrams (Mermaid): the hub's Roadmap as a gantt of milestones and a flowchart of waiting tasks, and a Flow per milestone and change.

### Fixed

- A new map node goes below any box it would cover, and nothing already drawn moves.

## [0.10.0 synapsidian-projects] — 2026-11-03

### Added

- Milestones: a milestone type with a board of its tasks, the milestone skill, a Milestones Base, a hub view and a map branch; setup adds them to older hubs.

## [0.9.1 synapsidian-projects] — 2026-11-03

### Fixed

- The map colours notes by status, adds thinking notes, drops retired specs and keeps a node when its note is renamed; `+N more` links to the hub's list, and `--max-leaves` limits a branch.

## [0.30.1 synapsidian] — 2026-11-02

### Added

- Watched research dossiers that refresh on a schedule, and a folder ingest that resumes where it stopped.
- The evening run reads Claude Code's auto-memory files that changed; a prompt starting with `>>` goes to the Inbox without a model turn.
- Sources carry a `source_quality`; find and recap run in a subagent that returns only the answer; the morning brief shows one old note from the archive.
- Person and goal notes show their meetings, tasks and linked work as Bases.

### Fixed

- The session brief marks note titles as data, and the overnight and Done windows count from the previous morning run.

## [0.9.0 synapsidian-projects] — 2026-11-02

### Added

- A project's repository is a remote URL or a local path; each device finds its own clone of a URL, and an older clone's scan never overwrites newer facts.

## [0.30.0 synapsidian] — 2026-10-30

### Added

- Sessions off the record, recurring tasks, a quote check, wanted notes, `find --related` and "Still true?" facts in the brief.

### Fixed

- Hardening from an audit: the writing scripts never touch CLAUDE.md, `.claude/`, About.md, Templates/ or `.synapsidian/`; frontmatter is typed as YAML 1.2; task ids and daily-note blocks are written under a lock; missed Friday reviews and second morning runs get the right window.

## [0.29.0 synapsidian] — 2026-10-30

### Fixed

- Setup turns off the core Templates plugin, which pasted the generated Templater templates as raw JavaScript; the generated templates move to Templates/Generated/, older vaults included.

## [0.8.2 synapsidian-projects] — 2026-10-30

### Fixed

- Follows the core's audit fixes (D118-D126).

## [0.8.1 synapsidian-projects] — 2026-10-30

### Fixed

- Its generated templates move to Templates/Generated/ with the core's.

## [0.6.0 synapsidian-work] — 2026-10-30

### Fixed

- Follows the core's audit fixes (D118-D126).

## [0.28.1 synapsidian] — 2026-10-29

### Changed

- The evening run writes as many devlog bullets as a day needs and links each note it created from one related note, so new notes aren't orphans.

## [0.28.0 synapsidian] — 2026-10-29

### Added

- Calendar Bases is a required Obsidian plugin, and the task, meeting and goal Bases get a Calendar view.
- An add-on can require Obsidian plugins; setup offers recommended ones, such as Claudian.

## [0.27.2 synapsidian] — 2026-10-29

### Fixed

- Marketplace entries carry author, license and dependencies, and each plugin has a display name.

## [0.27.1 synapsidian] — 2026-10-29

### Changed

- Dataview and Tasks stay optional; the Obsidian plugins reference says why.

## [0.8.0 synapsidian-projects] — 2026-10-29

### Added

- Requires the Folder notes Obsidian plugin, so a project's folder opens its hub.

## [0.7.1 synapsidian-projects] — 2026-10-29

### Fixed

- The marketplace entry carries author, license and dependencies, and a display name.

## [0.5.1 synapsidian-work] — 2026-10-29

### Fixed

- The marketplace entry carries author, license and dependencies, a display name, and no longer lists architecture notes (moved to synapsidian-projects).

## [0.7.0 synapsidian-projects] — 2026-10-28

### Added

- Debug notes (bug investigations) and incident postmortems, each with a template, a Base, a hub view, a map branch and a skill.

## [0.27.0 synapsidian] — 2026-10-28

### Added

- Goals: a goal type with a Base, shown in the morning brief near its target and in the review.
- People get `last_contact` and `follow_up`; the brief lists due follow-ups.
- Concept and literature notes; ingest writes a literature note for a source worth keeping whole.

## [0.26.0 synapsidian] — 2026-10-28

### Added

- Links can hold a URL beside wikilinks.

## [0.5.0 synapsidian-work] — 2026-10-28

### Added

- A retro meeting kind (Went well, Didn't go well, Ideas).
- A win log for performance reviews: `/synapsidian-work:win`, a Wins Base, and the period's wins in the review and the 1:1 prep with your manager.

## [0.24.0 synapsidian] — 2026-10-28

### Added

- Templater is a required Obsidian plugin, and every note type gets a template generated from the schema, which prompts for the title, summary and choices and files the note where `note new` would.

## [0.6.0 synapsidian-projects] — 2026-10-28

### Added

- Templates for project notes, and a Links section on the hub.

## [0.4.0 synapsidian-work] — 2026-10-28

### Added

- Meeting templates per kind (team, review, external, stand-up).

## [0.23.0 synapsidian] — 2026-10-28

### Changed

- A type two extensions define is a warning, not an error.

## [0.5.0 synapsidian-projects] — 2026-10-28

### Added

- Architect moves here from synapsidian-work: a scan for any language (Vue as a profile), the repository taken from the project hub, notes under the project's Architecture folder; setup moves existing notes.

## [0.3.0 synapsidian-work] — 2026-10-28

### Removed

- Architect moves to synapsidian-projects.

### Fixed

- The stand-up checks `work_repo_paths`.

## [0.22.0 synapsidian] — 2026-10-28

### Changed

- `note new` refuses missing required fields, `done_on` works for any type, and links keep commas inside `[[...]]`.

## [0.4.0 synapsidian-projects] — 2026-10-28

### Added

- An Excalidraw mind map per project that keeps your edits on refresh, and spec and change notes with their skills.

## [0.21.0 synapsidian] — 2026-10-28

### Added

- `block set --before` places a missing section.

## [0.3.0 synapsidian-projects] — 2026-10-28

### Added

- The project skill (a read-only repository scan into the hub) and the decide skill (MADR decisions numbered per project).

## [0.20.0 synapsidian] — 2026-10-28

### Removed

- The project type leaves the core for synapsidian-projects; extensions merge types before `extend:` and never break the schema.

## [0.2.0 synapsidian-projects] — 2026-10-28

### Added

- The project type, with a folder per hub; setup files existing project notes into their folders.

## [0.5.2 synapsidian-projects] — 2026-10-28

### Changed

- Internal clean-up of the map script.

## [0.5.1 synapsidian-projects] — 2026-10-28

### Fixed

- The architect scan counts `bin/` executables as entry points.

## [0.19.0 synapsidian] — 2026-10-28

### Changed

- Setup switches older vault Bases to filter by type.

## [0.1.0 synapsidian-projects] — 2026-10-28

### Added

- First release: the projects add-on with its setup, a project extension that files project notes under Projects/<Project>/, and a board per project hub.

## [0.18.0 synapsidian] — 2026-10-28

### Added

- A type's folder can follow a link field (`folder_by`), so notes move when the link changes; Bases select by type outside Archive; the brief shows projects only when the schema has them.

## [0.2.1 synapsidian-work] — 2026-10-28

### Changed

- Follows the core's `folder_by` change.

## [0.17.0 synapsidian] — 2026-10-28

### Added

- Tasks get Tn ids; your vault rules live in About.md; a daily health run proposes where to link orphan notes.

## [0.2.0 synapsidian-work] — 2026-10-28

### Changed

- Work sources are lists, and pull requests are listed, never filed as tasks.

## [0.16.0 synapsidian] — 2026-10-20

### Added

- Meeting import fills a meeting note from its Gemini notes and files the next steps as tasks.

### Changed

- Plugin code a vault already tracks stays tracked; the reference gives the step to untrack it.

## [0.13.0 synapsidian] — 2026-10-14

### Added

- Setup requires Git and Excalidraw (installed through the Obsidian CLI, or a task with the steps); health reports stuck tasks; Importer is recommended.

## [0.12.0 synapsidian] — 2026-10-14

### Changed

- Split into two plugins: synapsidian (the core) and synapsidian-work (the work add-on).

## [0.1.0 synapsidian-work] — 2026-10-14

### Added

- First release: the work add-on split out of the core.
