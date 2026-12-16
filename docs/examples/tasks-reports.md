# 📊 Tasks reports

Snapshot reports of the tasks currently assigned to a user or a team,
grouped by status — the "what is on the board right now" view, plus the
lighter `list_user_tasks` lookup.

A tasks report is a **snapshot, not a period report**: the tool takes no
date range.

---

## Cases

### 1. Tasks grouped by status

💬 **Request:**

> "Show me all my tasks grouped by status — everything, not just the active
> ones."

🔧 **Tool call:**

```json
{
  "name": "generate_tasks_report",
  "arguments": { "users": ["jdoe"], "format": "md" }
}
```

⚙️ **How it works:**

- Single-user mode: **all** tasks of the user with full details — summary,
  status, due date, priority, last comments.
- Grouping is by status; the tool takes no period parameters — it reflects
  the board at the moment of the call.
- Reads go through the Jira search API; no Tempo request is involved.

📄 **Template/source:** no template system — the `md` renderer is fixed.

✅ **Result:** `~/.mcp/jira-tempo-mcp/reports/tasks_jdoe_2026-06-19.md` and
the confirmation line `Tasks report generated: … (6 tasks, fmt=md)`.

### 2. Active tasks only

💬 **Request:**

> "Just what's actively being worked on for jdoe — filter out the backlog."

🔧 **Tool call:**

```json
{
  "name": "generate_tasks_report",
  "arguments": { "users": ["jdoe"], "active_only": true, "format": "md" }
}
```

⚙️ **How it works:**

- `active_only=true` keeps tasks in the "In Progress" status **category** —
  detected via the language-independent `statusCategory`, so localized
  status names filter correctly.
- For several users the flag is **forced on**: multi-user mode always shows
  active tasks only, grouped by user then status.
- The filename reflects the mode: `tasks_active_<date>.<fmt>` when several
  users are listed.

📄 **Template/source:** fixed renderers, as in the previous case.

✅ **Result:** `tasks_jdoe_2026-06-19.md` (single user) or
`tasks_active_2026-06-19.md` (multi-user).

### 3. `list_user_tasks` for planning

💬 **Request:**

> "What does bob have on his plate right now, with priorities and the last
> comments?"

🔧 **Tool call:**

```json
{
  "name": "list_user_tasks",
  "arguments": { "username": "bob", "status_filter": ["In Progress", "Open"], "max_results": 20 }
}
```

⚙️ **How it works:**

- A read-only Jira lookup: up to 100 tasks ordered by last update, each with
  status, due date, priority, issue type, project, and the last 2 comments.
- `status_filter` takes exact Jira status **names** — on a localized
  instance pass the localized names (e.g. `"В работе"`).
- Use this when you want the raw list in the conversation; use
  `generate_tasks_report` when you want a saved file.

✅ **Result:** stdout list, e.g.:

```text
Tasks for bob (2):
- [DEVOPS-102] Migrate Valkey chart | In Progress | priority=High | due=2026-06-20 | comments=1
    💬 tech-lead: Please add the rollback runbook.
- [DEVOPS-105] Rotate expiring certificates | Open | priority=Medium | due=— | comments=0
```

### 4. "What's on my plate?"

💬 **Request:**

> "What am I supposed to be working on this week?"

🔧 **Tool call:**

```json
{ "name": "get_current_user", "arguments": {} }
```

```json
{
  "name": "list_user_tasks",
  "arguments": { "username": "jdoe", "status_filter": ["In Progress", "Open"] }
}
```

⚙️ **How it works:**

- The agent resolves the authenticated user first (`get_current_user`) —
  never hardcodes a username — then lists that user's open and in-progress
  tasks.
- Both calls are read-only; the answer lands in the conversation, no file.
- For a shareable artifact, promote the same question to
  `generate_tasks_report(users=["<me>"], active_only=true)` — see the
  [first case](#1-tasks-grouped-by-status).

✅ **Result:** a prioritized stdout list (`priority=…`, `due=…`, comments)
the agent reads out as the plan for the week.

### 5. Output formats

💬 **Request:**

> "Save my tasks report three ways: Markdown for me, plain text for the
> log, JSON for the tracker script."

🔧 **Tool call:**

```json
{ "name": "generate_tasks_report", "arguments": { "users": ["jdoe"], "format": "md" } }
```

```json
{ "name": "generate_tasks_report", "arguments": { "users": ["jdoe"], "format": "txt" } }
```

```json
{ "name": "generate_tasks_report", "arguments": { "users": ["jdoe"], "format": "json" } }
```

⚙️ **How it works:**

- `format` selects `md` (default), `txt`, or `json`; the file extension
  matches.
- All three calls hit the same Jira snapshot — the content matches, only the
  rendering differs.
- The tasks report has no template parameter: unlike the weekly/team
  generators there is nothing to customize here.

📄 **Template/source:** fixed renderers only.

✅ **Result:** `tasks_jdoe_2026-06-19.md`, `tasks_jdoe_2026-06-19.txt`,
`tasks_jdoe_2026-06-19.json` in the reports directory.

---

> 🧭 [⭐ Examples index](README.md) · [Features](../features.md) · [API](../api.md) · [Task templates](../task-templates.md) · [Русская версия](tasks-reports.ru.md)
>
> ⬅ Prev: [Team reports](team-reports.md) · ➡ Next: [Issue creation](issue-creation.md)
