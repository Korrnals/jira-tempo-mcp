# ⭐ Examples — working with the server, case by case

Ready-to-copy examples of typical `jira-tempo-mcp` work, organized by task.
Every case starts from a request you would say to your AI agent in plain
language, shows the exact MCP tool call, and the result you get back — the
same three beats the real conversation follows.

Prerequisites: the server is installed and registered in `mcp.json` — see
[installation.md](../installation.md) and
[mcp-integration.md](../mcp-integration.md).

---

## 📖 How to read the cases

Every case on the pages below follows the same schema:

| Marker | Meaning |
| --- | --- |
| 💬 **Request** | What you say to your AI agent, in natural language |
| 🔧 **Tool call** | The exact MCP call the agent issues (sanitized sample parameters) |
| ⚙️ **How it works** | What the server does — behavior, Jira/Tempo API leg, rate limiting |
| 📄 **Template/source** | Which template renders the output and where it comes from |
| ✅ **Result** | The output file path pattern, or the stdout shape |

Marker lines are omitted where they do not apply (e.g. a tool with no
template involvement has no 📄 line).

---

## 🗺️ Pages

| Page | Cases | What it covers |
| --- | --- | --- |
| [⏱️ Time tracking](time-tracking.md) | 6 | One worklog, whole-day batch, find & delete a mis-track, `week_status`, `report_gaps`, timezone / cross-midnight nuances |
| [📝 Weekly reports](weekly-reports.md) | 6 | Default weekly report, custom template, preview before generate, txt/md/json, re-generating an old week, closing coverage gaps |
| [👥 Team reports](team-reports.md) | 5 | Multi-user report, output directory, formats, large-team rate-limit behavior, team + weekly in one session |
| [📊 Tasks reports](tasks-reports.md) | 5 | Tasks by status, active-only mode, `list_user_tasks` for planning, "what's on my plate", output formats |
| [🆕 Issue creation](issue-creation.md) | 5 | Simple issue, subtask via parent, estimate + custom fields, comments, typed links |
| [🧩 Task decomposition](task-decomposition.md) | 6 | Discover templates, decompose a new task, attach to an existing parent, per-child estimates, failure semantics, where templates live |
| [🎨 Custom report templates](custom-report-templates.md) | 6 | Template directories, quickstart from shipped `.j2` files, preview, listing, authoring a minimal template, env vars and the Python opt-in |
| [🗂️ Custom task templates](custom-task-templates.md) | 6 | YAML shape, builtin registry, overriding builtins, a template from scratch, validation, the no-real-data guard rules |
| [🍳 Recipes](recipes.md) | 6 | End-to-end scenarios: morning ritual, week close, standup prep, planning a feature, auditing a day, redistributing hours within a day (no UI) |

---

## ✍️ Conventions in all examples

| Placeholder | Meaning |
| --- | --- |
| `DEVOPS`, `DEVOPS-100`… | Sample project and issue keys — replace with your own |
| `jdoe`, `alice`, `bob`, `carol` | Sample Jira usernames |
| `customfield_XXXXX`, `customfield_YYYYY` | Custom-field id placeholders — discover real ids with `list_jira_fields` |
| `2026-06-15 … 2026-06-19` | Sample week (Mon–Fri) |

Full parameter reference for every tool: [api.md](../api.md). Template
systems: [reports.md](../reports.md) (report side) and
[task-templates.md](../task-templates.md) (task side).

---

> 🧭 [⬅ Documentation index](../README.md) · [Features](../features.md) · [API](../api.md) · [Task templates](../task-templates.md) · [Русская версия](README.ru.md)
>
> ➡ Start with: [Time tracking](time-tracking.md)
