# 🧪 Examples of working with MCP tools

Ready-to-copy examples of typical `jira-tempo-mcp` tool calls. Every call is
shown exactly as the MCP client sends it over JSON-RPC — in Copilot Chat you
reach the same result by asking in plain language ("log 1h 30m on DEVOPS-100
for yesterday"), and the agent issues the call below.

Prerequisites: the server is installed, registered in `mcp.json`, and shows
up in the MCP panel — see [installation.md](installation.md) and
[mcp-integration.md](mcp-integration.md).

Conventions in this document:

| Placeholder | Meaning |
| --- | --- |
| `DEVOPS`, `DEVOPS-100`… | Sample project and issue keys — replace with your own |
| `jdoe` | Sample Jira username |
| `customfield_XXXXX` | Custom-field id — discover the real ids with `list_jira_fields` |
| `2026-06-15 … 2026-06-19` | Sample week (Mon–Fri) |

Full parameter reference for every tool: [api.md](api.md).

---

## 1. Smoke test — server alive, user identified

First call after setup. Both are read-only; `probe_apis` additionally probes
Jira and Tempo connectivity.

```json
{
  "name": "get_current_user",
  "arguments": {}
}
```

**Returns:**

```text
Current user:
  Username: jdoe
  Display name: John Doe
  Email: i.jdoe@example.com
  Key: jdoe
  Active: True
```

```json
{
  "name": "health_check",
  "arguments": { "probe_apis": true }
}
```

**Returns (truncated):**

```text
Health check — jira-tempo-mcp <x.y.z>
Python: <python.version>
MCP SDK: <sdk.version>
Config: loaded (timezone=Europe/Moscow, log_level=INFO)
JIRA_BASE_URL: set
JIRA_USER: set
JIRA_PAT: set
...
```

Secrets never appear in the output — presence flags only.

---

## 2. What are my tasks?

Tasks assigned to a user, with status, priority, due date, and the last two
comments:

```json
{
  "name": "list_user_tasks",
  "arguments": {
    "username": "jdoe",
    "status_filter": ["In Progress", "Open"]
  }
}
```

**Returns:**

```text
Tasks for jdoe (2):
- [DEVOPS-101] Refactor Helm release workflow | In Progress | priority=High | due=2026-06-20 | comments=2
    💬 tech-lead: Looks good, please add tests.
- [DEVOPS-102] Migrate Valkey chart | Open | priority=Medium | due=— | comments=0
```

---

## 3. Is my week fully tracked yet?

Read-only weekly status: per-day tracked hours vs the norm. No issue keys or
comments — tracked time only:

```json
{
  "name": "week_status",
  "arguments": { "target_date": "2026-06-17" }
}
```

**Returns:**

```text
Week status for jdoe (2026-06-15 .. 2026-06-21):
- Mon 2026-06-15: 8h
- Tue 2026-06-16: 8h 30m (over 8h)
- Wed 2026-06-17: 7h
- Thu 2026-06-18: 8h
- Fri 2026-06-19: 8h
- Sat 2026-06-20: 0h
- Sun 2026-06-21: 0h
Total tracked: 39h 30m of 40h expected (short by 30m)
Days without entries (Mon-Fri): none
```

---

## 4. Track time — one entry

The basic time-tracking call:

```json
{
  "name": "create_worklog",
  "arguments": {
    "issue_key": "DEVOPS-101",
    "time_spent": "1h 30m",
    "comment": "Refactored Helm values, added tests",
    "date_started": "2026-06-17"
  }
}
```

**Returns:**

```text
Tracked 1h 30m on DEVOPS-101 at 2026-06-17. Worklog ID: 12345. Comment: Refactored Helm values, added tests
```

> 💡 **Tip:** on some Tempo installations an `attributes` object is required —
> if the call fails with `VALIDATION_FAILED`, add it as documented in
> [api.md](api.md#-create_worklog).

---

## 5. Track time — a whole day in one batch

Up to 20 entries per call, all validated **before** the first write:

```json
{
  "name": "create_worklogs",
  "arguments": {
    "entries": [
      {
        "issue_key": "DEVOPS-101",
        "time_spent": "3h",
        "comment": "Refactor Helm release workflow",
        "date_started": "2026-06-18"
      },
      {
        "issue_key": "DEVOPS-102",
        "time_spent": "2h",
        "comment": "Migrate Valkey chart",
        "date_started": "2026-06-18"
      },
      {
        "issue_key": "DEVOPS-101",
        "time_spent": "45m",
        "comment": "Code review",
        "date_started": "2026-06-18"
      }
    ]
  }
}
```

**Returns:**

```text
Batch worklogs: 3 entries.
- DEVOPS-101 2026-06-18: ok (id=12350)
- DEVOPS-102 2026-06-18: ok (id=12351)
- DEVOPS-101 2026-06-18: ok (id=12352)
Created 3 of 3 worklogs.
```

A failed entry does not stop the rest — the summary line shows how many
landed. Not idempotent: re-running the call duplicates the hours.

To undo a mis-tracked entry, find its id with `list_worklogs` and call
`delete_worklog(worklog_id="12352")` — it returns
`Deleted worklog 12352.`

---

## 6. Generate the weekly report

One call produces the report file and returns its path:

```json
{
  "name": "generate_weekly_report",
  "arguments": {
    "target_date": "2026-06-17",
    "format": "md"
  }
}
```

**Returns:**

```text
Weekly report generated: /home/user/.mcp/jira-tempo-mcp/reports/jdoe_2026-06-15_2026-06-19.md
Reports directory: /home/user/.mcp/jira-tempo-mcp/reports
```

`target_date` is any date within the target week; `format` selects `txt`
(default), `md`, or `json`. To pick a custom template, run
`list_report_templates` first, preview it on mock data with
`preview_report_template`, then pass `template="standup"` — the workflow is
described in [mcp-integration.md](mcp-integration.md#-template-tools).

---

## 7. Find weeks with worklogs but no report

Read-only coverage check against the saved report files — useful before the
weekly report review:

```json
{
  "name": "report_gaps",
  "arguments": { "since": "2026-06-01" }
}
```

**Returns:**

```text
Report coverage for jdoe since 2026-06-01 (weeks with worklogs):
- 2026-06-08 .. 2026-06-12: 32h — missing (no report file)
- 2026-06-15 .. 2026-06-19: 39h 30m — covered (jdoe_2026-06-15_2026-06-19.md)
Coverage: 1 covered, 1 missing of 2 weeks with worklogs.
```

The look-back is capped at 26 weeks; `since` defaults to January 1st of the
current year.

---

## 8. Decompose a task into subtasks from a template

Two-step: discover the available templates, then create the parent plus its
ordered children:

```json
{
  "name": "list_issue_templates",
  "arguments": {}
}
```

```json
{
  "name": "create_issue_from_template",
  "arguments": {
    "template": "stand-preparation",
    "project_key": "DEVOPS",
    "summary": "Deploy a demo stand for the client workshop",
    "description": "Needed for the Q3 demo",
    "extra_fields": { "customfield_XXXXX": { "value": "M (16 часов)" } }
  }
}
```

**Returns:**

```text
Created parent Task DEVOPS-200.
Created children (15/15):
  + DEVOPS-201 (16h, created)
  + DEVOPS-202 (16h, created)
  ...
All children created successfully.
```

Notes:

- The builtin `stand-preparation` template links each child to the parent
  with a `Blocks` link (child blocks parent).
- The bucket value (`S/M/L/XL` with hours) goes into a custom field —
  replace `customfield_XXXXX` with the id discovered via `list_jira_fields`,
  and see the bucket cheat-sheet in [task-templates.md](task-templates.md).
- With `parent_key` the children attach to an **existing** parent and no
  parent is created — handy for decomposing an issue that is already in
  Jira.

---

## 9. Find issues with JQL

Read-only search, up to 100 results:

```json
{
  "name": "list_issues_by_jql",
  "arguments": {
    "jql": "project = DEVOPS AND assignee = jdoe ORDER BY updated DESC",
    "max_results": 20
  }
}
```

**Returns:**

```text
Issues matching JQL (2):
- [DEVOPS-101] Refactor Helm release workflow | In Progress | priority=High | due=2026-06-20 | assignee=jdoe
- [DEVOPS-102] Migrate Valkey chart | Open | priority=Medium | due=— | assignee=jdoe
```

---

## 10. Link two issues

Typed link between two existing issues; for `Blocks` the OUTWARD issue is
the blocking side. Here the child subtask blocks its parent:

```json
{
  "name": "create_issue_link",
  "arguments": {
    "link_type": "Blocks",
    "outward_issue_key": "DEVOPS-201",
    "inward_issue_key": "DEVOPS-200"
  }
}
```

**Returns:**

```text
Created Blocks link: DEVOPS-201 blocks DEVOPS-200.
```

---

## ➡️ Next steps

- 🌐 [api.md](api.md) — full tool reference (all 25 tools, every parameter)
- 📝 [reports.md](reports.md) — report formats and customization
- 🧩 [task-templates.md](task-templates.md) — task templates and the bucket cheat-sheet
- 🤖 `../copilot-integration/JTM_AGENT.md` — the JTM report agent: 7-type report matrix and work scenarios

---

*Sources: tool names, parameters, and response formats are derived from
`src/jira_tempo_mcp/server.py` (`TOOLS` list) and [api.md](api.md); the task
template and bucket vocabulary from `src/jira_tempo_mcp/templates/tasks/stand-preparation.yaml`
and [task-templates.md](task-templates.md).*
