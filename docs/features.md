# ✨ Features — what jira-tempo-mcp can do

`jira-tempo-mcp` is one package with three faces: an **MCP server** exposing
33 tools over self-hosted Jira (Server / Data Center) + Tempo Timesheets 4, a
**CLI** (`jira-tempo-mcp`) for install / update / specialist management, and a
**standalone AI specialist agent** that drives the server's report generators
from Copilot Chat and other harnesses.

This page is the capability map. The full per-tool reference with parameters
and examples lives in [api.md](api.md).

---

## 🗺️ At a glance

| Capability group | Tools | Deep dive |
| --- | --- | --- |
| 🔍 [Read Jira & Tempo](#-read-jira--tempo) | 8 | [api.md](api.md) |
| ⏱️ [Time tracking](#-time-tracking) | 3 | [api.md](api.md) |
| 🧩 [Issue creation & template decomposition](#-issue-creation--template-decomposition) | 6 | [task-templates.md](task-templates.md) |
| 📊 [Reports](#-reports) | 7 | [reports.md](reports.md), [templates.md](templates.md) |
| 🩺 [Diagnostics](#-diagnostics) | 1 | [api.md](api.md) |
| 🖥️ [CLI & operations](#-cli--operations) | 6 commands | [cli.md](cli.md) |
| 🤖 [AI specialist agent](#-ai-specialist-agent) | — | [README §JTM Agent](../README.md#-jtm-agent-standalone-copilot-chat-agent) |

---

## 🔍 Read Jira & Tempo

Read-only lookups against Jira and Tempo — the foundation every report
builds on.

| Tool | What it does |
| --- | --- |
| [`get_issue`](api.md#-get_issue) | Issue metadata: summary, status, project |
| [`list_issues_by_jql`](api.md#-list_issues_by_jql) | Search issues by JQL (read-only, max 100 results) |
| [`list_worklogs`](api.md#-list_worklogs) | Tempo worklogs for a date range or a single day |
| [`get_worklog`](api.md#-get_worklog) | A single worklog by Tempo ID |
| [`list_favorite_issues`](api.md#-list_favorite_issues) | Favorite issues of the current user |
| [`list_user_tasks`](api.md#-list_user_tasks) | Tasks assigned to a user, with status, priority, comments |
| [`search_users`](api.md#-search_users) | Find Jira users by name, surname, or username |
| [`get_current_user`](api.md#-get_current_user) | Info about the authenticated user (the PAT owner) |

---

## ⏱️ Time tracking

| Tool | What it does |
| --- | --- |
| [`create_worklog`](api.md#-create_worklog) | Track time on a Jira issue, with a comment |
| [`create_worklogs`](api.md#-create_worklogs) | Track time in batch — up to 20 worklogs per call, per-entry attributes and results (write, not idempotent) |
| [`update_worklog`](api.md#-update_worklog) | Correct a worklog's time/comment/date/attributes without deleting (owner-confirmed) |
| [`delete_worklog`](api.md#-delete_worklog) | Delete a worklog (undo mis-tracked time; owner-confirmed) |
| [`list_work_attributes`](api.md#-list_work_attributes) | Discover Tempo work attribute keys, types, required flags and allowed values |

---

## 🧩 Issue creation & template decomposition

| Tool | What it does |
| --- | --- |
| [`create_issue`](api.md#-create_issue) | Create a Jira issue — optionally a subtask via a parent key, with a time estimate (`estimate_hours`) and raw custom fields (`extra_fields`) |
| [`create_issue_link`](api.md#-create_issue_link) | Link two existing issues with a typed link (default `Blocks`: outward blocks inward) |
| [`list_jira_fields`](api.md#-list_jira_fields) | Discover Jira field definitions incl. schema type — the `extra_fields` key discovery surface |
| [`list_field_options`](api.md#-list_field_options) | List a select-type field's allowed values per project/issue-type (create-meta) |
| [`list_projects`](api.md#-list_projects) | List visible Jira projects — verify a key before creating |
| [`list_issue_types`](api.md#-list_issue_types) | List the issue types a project offers |
| [`add_issue_comment`](api.md#-add_issue_comment) | Add a comment to an existing issue |
| [`list_issue_transitions`](api.md#-list_issue_transitions) | List the workflow transitions an issue currently offers — the `transition_issue` discovery surface |
| [`transition_issue`](api.md#-transition_issue) | Move an issue to another status by `transition_id` or `status_name`, with screen fields and an optional chained comment (dated closes are expressible) |
| [`update_issue`](api.md#-update_issue) | Edit an existing issue's fields (`duedate`, `description`, custom fields) — same validation as `create_issue` extra_fields |
| [`list_issue_templates`](api.md#-list_issue_templates) | List available task templates (built-in + user overrides) |
| [`create_issue_from_template`](api.md#-create_issue_from_template) | Create one parent issue plus ordered child subtasks from a YAML template — or attach the children to an existing parent via `parent_key` |

A **task template** expands into a parent issue and an ordered list of child
subtasks — a repeatable checklist in one call. The package ships a built-in
`stand-preparation` template (15 child tasks with «Complexity»-bucket
estimates; the shipped YAML is anonymized — real custom-field values deploy
via an operator override); your own YAML files override built-ins or add
new ones via the `JTM_TEMPLATES_DIR` environment variable. Template text
fields render through a sandboxed Jinja2 context (`summary`,
`user_description`, `project_key`, `today`); template `fields` blocks
(custom-field values) and `estimate_hours` pass through raw, and children
link to the parent only when the template sets a non-empty
`child_link_type` (the shipped template uses `Blocks`; the schema default
is empty — no links).

Full format, validation rules, and an example: [task-templates.md](task-templates.md).

---

## 📊 Reports

Three generators, each producing `txt`, `md`, or `json`:

| Tool | What it does |
| --- | --- |
| [`generate_weekly_report`](api.md#-generate_weekly_report) | Weekly report from Tempo worklogs |
| [`generate_team_report`](api.md#-generate_team_report) | Team report for several Jira users |
| [`generate_tasks_report`](api.md#-generate_tasks_report) | Tasks report grouped by status — per-user (individual mode) or multi-user (group mode, active tasks only, detected via the language-independent `statusCategory`) |
| [`week_status`](api.md#-week_status) | Week status: hours by day, empty days, norm check (read-only) |
| [`report_gaps`](api.md#-report_gaps) | Report coverage detector: weeks with worklogs vs report files on disk (read-only) |

Templates and tooling around them:

| Tool | What it does |
| --- | --- |
| [`list_report_templates`](api.md#-list_report_templates) | List available report templates (built-in + custom) |
| [`preview_report_template`](api.md#-preview_report_template) | Render a template on sample data — no Jira call, no file written |

**Custom report templates**: drop a `.j2` or `.py` file into the template
directory and it becomes selectable by name. Jinja2 runs in a sandbox;
Python templates are opt-in (`REPORT_TEMPLATE_ALLOW_PY=1`).

Report formats and section mapping: [reports.md](reports.md).
Template authoring reference: [templates.md](templates.md).

---

## 🩺 Diagnostics

| Tool | What it does |
| --- | --- |
| [`health_check`](api.md#-health_check) | Server/config/connectivity status — presence-only, no secrets |

---

## 🖥️ CLI & operations

The `jira-tempo-mcp` console script dispatches six subcommands (plus
`--version` / `--help`):

| Command | What it does |
| --- | --- |
| `serve` | Start the MCP server over stdio (default) |
| `doctor` | Local environment diagnostics — read-only, no network, no writes |
| `install` | Interactive installer (venv + `.env` + VS Code) |
| `uninstall` | Reverse the installation |
| `update` | Self-update; detects the install mode (wheel / editable); auto-refreshes the installed specialist |
| `install-specialist` | Install the AI specialist into AI harnesses |

`install-specialist` knows a harness registry: `copilot`, `zcode`, `claude`,
`pi`, `hermes`, and `opencode` are supported, `codex` is skipped (no
agent-file convention). Skills-only harnesses (`claude`, `pi`, `hermes`,
`opencode`) install no agents file — VS Code cross-scans the claude agents
dir, so a JTM agent file there would show a duplicate picker entry. Every
install records the harness names in a state file; `update` re-installs the
specialist from the new package data after a successful upgrade.

Commands reference: [cli.md](cli.md). Installation paths: [installation.md](installation.md).

---

## 🤖 AI specialist agent

A standalone agent — **JTM: Jira Tempo Reports** — that produces Jira/Tempo
reports predictably by calling the server's generators. Works in Copilot Chat
(graphical picker, one-click weekly report), ZCode, Claude Code, pi, Hermes,
OpenCode, and other MCP-capable harnesses. Ships inside the wheel:
`(re)install` it any time with `install-specialist`, no git clone needed.

Two domain skills ship with the agent: `jira-tempo-reports` (the interactive
picker flow) and, since issue #57, `jira-tempo-tracking-profile` — a
read-only **tracking-style profile** the agent builds once per user, persists
as `profile-<username>.md` in the reports root, and reuses to write
worklogs in the user's own comment style, enforce the 8h/40h + per-issue-plan
norms, gate every write behind a confirmed per-day table, and reconcile
tracked time against the Scenario 7 complexity buckets.

Details: [README §JTM Agent](../README.md#-jtm-agent-standalone-copilot-chat-agent),
harness table in [cli.md](cli.md#-install-specialist).

---

## ⚠️ Limitations

- **E2E against real Jira is read-only by policy.** The write tools
  (`create_worklog`, `create_worklogs`, `update_worklog`, `delete_worklog`,
  `create_issue`, `create_issue_link`, `add_issue_comment`, `transition_issue`,
  `update_issue`, `create_issue_from_template`) exist and are unit-tested on a mock
  transport; live write validation against a real instance is deliberately
  not performed outside an owner-confirmed correction session.
- **JQL search is capped at 100 results** per `list_issues_by_jql` call.

---

## ➡️ Next steps

- 🌐 [api.md](api.md) — the full per-tool reference; this page is the map,
  not the reference
- 📦 [installation.md](installation.md) — install modes and walkthrough
- ⚙️ [configuration.md](configuration.md) — environment variables

---

> 🧭 [⬅ Documentation index](README.md) · [⭐ Examples](examples/README.md) · [API](api.md) · [Configuration](configuration.md) · [Troubleshooting](troubleshooting.md) · [Русская версия](features.ru.md)
