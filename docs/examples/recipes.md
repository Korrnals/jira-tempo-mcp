# 🍳 Recipes — end-to-end scenarios

Combinations of several tools into complete work rituals. Each recipe lists
the calls in order, with the reasoning between them; single-tool details
live in the topic pages linked from each step.

---

## Recipes

### 1. Morning ritual — is my week on track?

💬 **Request:**

> "Morning check: how am I doing this week, and are there any missing
> reports piling up?"

🔧 **Tool calls:**

```json
{ "name": "week_status", "arguments": { "target_date": "2026-06-17" } }
```

```json
{ "name": "report_gaps", "arguments": { "since": "2026-06-01" } }
```

⚙️ **How it works:**

- `week_status` shows tracked hours per day against the norm — days without
  entries are listed, so you know what to log before it becomes a Friday
  problem.
- `report_gaps` compares weeks-with-worklogs against saved report files —
  `missing` lines are last week's debts.
- Both tools are read-only: the whole ritual is two reads, safe to run any
  morning.

📄 **Template/source:** none — read-only checks.

✅ **Result:** two stdout blocks: the day-by-day status plus a coverage
list (`2 covered, 1 missing of 3 weeks with worklogs.`) — the day's
to-do list falls out by itself.

### 2. Week close — generate, then prove the catalog is complete

💬 **Request:**

> "Close the week: report for W24, and make sure nothing is missing from
> the last month of reports."

🔧 **Tool calls:**

```json
{ "name": "week_status", "arguments": { "target_date": "2026-06-15" } }
```

```json
{ "name": "generate_weekly_report", "arguments": { "target_date": "2026-06-15", "format": "md" } }
```

```json
{ "name": "report_gaps", "arguments": { "since": "2026-05-18" } }
```

⚙️ **How it works:**

- `week_status` first — under-tracked days must be explained (or fixed with
  a batch entry) before the report freezes the numbers.
- The generator writes the canonical `jdoe_2026-06-15_2026-06-19.md`;
  re-running later overwrites it in place.
- The final `report_gaps` is the tool-verified seal: if it prints
  `0 missing`, the catalog for the month is complete — no memory-based
  "everything is done".

📄 **Template/source:** `default` (builtin Python template).

✅ **Result:** the report path in the tool response plus a coverage line
ending in `0 missing of N weeks with worklogs.`

### 3. Standup prep — what's on the board and what am I saying

💬 **Request:**

> "Standup in 10 minutes: my active tasks with the latest comments, and a
> one-page snapshot for the team channel."

🔧 **Tool calls:**

```json
{
  "name": "list_user_tasks",
  "arguments": { "username": "jdoe", "status_filter": ["In Progress", "Open"], "max_results": 20 }
}
```

```json
{ "name": "generate_tasks_report", "arguments": { "users": ["jdoe"], "active_only": true, "format": "md" } }
```

⚙️ **How it works:**

- `list_user_tasks` brings the last two comments of each task into the
  conversation — the raw material for your spoken update.
- `generate_tasks_report` with `active_only=true` renders the same snapshot
  grouped by status into a shareable file.
- No Tempo call is involved: a tasks report is a Jira snapshot, so it is
  instant even if Tempo is slow.

📄 **Template/source:** no template — fixed `md` renderer.

✅ **Result:** the task list in stdout plus
`~/.mcp/jira-tempo-mcp/reports/tasks_jdoe_2026-06-17.md` ready to paste
into the channel.

### 4. Plan a feature end-to-end — from JQL to the first worklog

💬 **Request:**

> "We're doing a config-service rewrite. Check nothing similar exists in
> DEVOPS, create the epic-level task, expand it with the stand-preparation
> checklist, link the follow-up issue, and log my first hour of planning."

🔧 **Tool calls:**

```json
{
  "name": "list_issues_by_jql",
  "arguments": { "jql": "project = DEVOPS AND text ~ \"config service\" ORDER BY updated DESC", "max_results": 10 }
}
```

```json
{
  "name": "create_issue",
  "arguments": { "project_key": "DEVOPS", "summary": "Config service rewrite", "description": "Replace the legacy config service." }
}
```

```json
{
  "name": "create_issue_from_template",
  "arguments": { "template": "stand-preparation", "project_key": "DEVOPS", "summary": "Config service rewrite", "parent_key": "DEVOPS-210" }
}
```

```json
{
  "name": "create_issue_link",
  "arguments": { "link_type": "Blocks", "outward_issue_key": "DEVOPS-211", "inward_issue_key": "DEVOPS-205" }
}
```

```json
{
  "name": "create_worklog",
  "arguments": { "issue_key": "DEVOPS-210", "time_spent": "1h", "comment": "Planned the config service decomposition", "date_started": "2026-06-17" }
}
```

⚙️ **How it works:**

- The JQL read prevents a duplicate before any write; the parent is created
  with a plain `create_issue`, then the template runs in **attach mode**
  (`parent_key`) so the checklist lands under it.
- The link direction follows `Blocks` semantics — the blocking side is the
  outward issue; here a decomposition child blocks the older config issue.
- The worklog closes the loop: planning time is tracked on the same parent
  the plan lives in.
- Every write in the chain is confirmed with the user before it fires —
  four writes in a row are exactly where an unsupervised agent drifts.

📄 **Template/source:** `stand-preparation` (builtin) in attach mode.

✅ **Result:** one parent (`DEVOPS-210`), 15 attached children, one
`Blocks` link, one tracked hour — and five confirmation lines in the
transcript.

### 5. Audit and fix a day

💬 **Request:**

> "Tuesday looks wrong in Tempo: something went to the wrong issue and one
> entry has a garbage comment. Fix the day."

🔧 **Tool calls:**

```json
{ "name": "list_worklogs", "arguments": { "date_from": "2026-06-16", "date_to": "2026-06-16", "group_by": "issue", "include_totals": true } }
```

```json
{ "name": "get_worklog", "arguments": { "worklog_id": "12351" } }
```

```json
{ "name": "delete_worklog", "arguments": { "worklog_id": "12351" } }
```

```json
{ "name": "delete_worklog", "arguments": { "worklog_id": "12352" } }
```

```json
{
  "name": "create_worklogs",
  "arguments": {
    "entries": [
      { "issue_key": "DEVOPS-101", "time_spent": "2h", "comment": "Migrated the Valkey chart values", "date_started": "2026-06-16" },
      { "issue_key": "DEVOPS-101", "time_spent": "45m", "comment": "Reviewed the rollback runbook", "date_started": "2026-06-16" }
    ]
  }
}
```

⚙️ **How it works:**

- `list_worklogs` for the single day with totals shows the shape of the
  mistake; `get_worklog` confirms each suspicious id before deleting.
- Deletes are hard deletes — the recipe deletes the two wrong entries and
  re-creates the corrected pair in one batch, so the day totals recover in
  one pass.
- The batch call runs validate-then-write, and the confirm-before-write
  discipline applies: the agent shows the replacement entries first.

📄 **Template/source:** none — worklog surgery.

✅ **Result:** `Deleted worklog …` twice, then `Created 2 of 2 worklogs.` —
a follow-up `week_status` shows Tuesday back at the expected total.

---

### 6. Redistribute hours within a day (no UI)

💬 **Request:**

> "I logged 2h to DEVOPS-101 on Tuesday but 1h of it belongs to DEVOPS-140 —
> keep the day at 8h."

🔧 **Call sequence:**

```json
{ "name": "list_worklogs", "arguments": { "date_from": "2026-06-16", "date_to": "2026-06-16", "group_by": "issue" } }
```

```json
{ "name": "get_worklog", "arguments": { "worklog_id": "12351" } }
```

Then, after the owner confirms the before/after table, correct the source
entry in place and add the counterpart:

```json
{ "name": "update_worklog", "arguments": { "worklog_id": "12351", "time_spent": "1h" } }
```

```json
{ "name": "create_worklog", "arguments": { "issue_key": "DEVOPS-140", "time_spent": "1h", "comment": "...", "date_started": "2026-06-16" } }
```

⚙️ **How it works:**

- `update_worklog` shrinks the mis-booked entry from 2h → 1h **without
  deleting it** (comment/date/attributes are editable the same way). Only the
  fields you pass change.
- The day stays at 8h automatically (−1h on DEVOPS-101, +1h on DEVOPS-140),
  which an additive patch cannot do — Tempo has no negative durations, so a
  bare `create_worklog` of −1h is impossible and an additive correction would
  push Tuesday to 9h.
- The worker and the issue **cannot** be moved by an update (Tempo's limit);
  re-attributing to another issue is update-to-new-duration + a
  `create_worklog` on the target, exactly the flow above.
- **Order:** when splitting or moving time, always apply the shrink to the
  source entry FIRST and only after it succeeds create the counterpart
  entry. If the counterpart fails, the day ends under-booked and is
  recoverable; the reverse order leaves the day over-booked — the exact #56
  item-4 defect this ordering prevents.
- **Retry:** `update_worklog` writes absolute values, not deltas: a failed
  or ambiguous update is safe to re-issue with the same values once the
  current state is confirmed. This contrasts with batched worklog creation,
  which must never be blindly retried.
- Confirmation is the gate: show the id/issue/date/duration before/after and
  get an explicit yes before writing.

📄 **Template/source:** none — gated correction.

✅ **Result:** `Updated worklog 12351: time → 1h` and `Tracked 1h on
DEVOPS-140 …` — `week_status` still shows Tuesday at 8h.

---

> 🧭 [⭐ Examples index](README.md) · [Features](../features.md) · [API](../api.md) · [Task templates](../task-templates.md) · [Русская версия](recipes.ru.md)
>
> ⬅ Prev: [Custom task templates](custom-task-templates.md)
