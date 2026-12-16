# ⏱️ Time tracking

Logging time on Jira issues via Tempo — single entries, whole-day batches,
corrections, and the read-only checks that keep a week honest.

Conventions used below: `DEVOPS-100`-style sample keys, `jdoe` as the sample
user, `2026-06-15 … 2026-06-19` as the sample week. Full parameter
reference: [api.md](../api.md#-create_worklog).

---

## Cases

### 1. Log time on one issue

💬 **Request:**

> "Log 1h 30m on DEVOPS-101 for yesterday — refactored the Helm values and
> added tests."

🔧 **Tool call:**

```json
{
  "name": "create_worklog",
  "arguments": {
    "issue_key": "DEVOPS-101",
    "time_spent": "1h 30m",
    "comment": "- Refactored Helm release values\n- Added tests for the new chart schema",
    "date_started": "2026-06-17"
  }
}
```

⚙️ **How it works:**

- One write call to the Tempo Timesheets 4 API (`POST /rest/api/2/worklogs`).
- The worklog is attributed to the token owner unless `author_account_id` is
  passed; duration units are `w` (5d), `d` (8h), `h`, `m`.
- The comment is the raw material of the weekly report — the renderer copies
  comment lines into report subpoints almost verbatim, so keep them verb-led
  and brief.
- On some installations Tempo rejects the call with `VALIDATION_FAILED`
  until an `attributes` object is provided — see
  [api.md](../api.md#-create_worklog).

✅ **Result:**

```text
Tracked 1h 30m on DEVOPS-101 at 2026-06-17. Worklog ID: 12345.
```

### 2. Log a whole day in one batch

💬 **Request:**

> "Track my Tuesday for me: 3 hours on DEVOPS-101 in the morning, then 2
> hours on DEVOPS-102, and 45 minutes of code review back on DEVOPS-101."

🔧 **Tool call:**

The agent first shows the per-entry breakdown (issue, duration, date,
comment) and asks for an explicit yes — the batch is a write:

```json
{
  "name": "create_worklogs",
  "arguments": {
    "entries": [
      { "issue_key": "DEVOPS-101", "time_spent": "3h",
        "comment": "Refactor Helm release workflow", "date_started": "2026-06-16" },
      { "issue_key": "DEVOPS-102", "time_spent": "2h",
        "comment": "Migrate Valkey chart", "date_started": "2026-06-16" },
      { "issue_key": "DEVOPS-101", "time_spent": "45m",
        "comment": "Code review", "date_started": "2026-06-16" }
    ]
  }
}
```

⚙️ **How it works:**

- Up to 20 entries per call; every entry carries its own `date_started` —
  there is no range parameter on the batch tool.
- **Validate-then-write:** all entries are validated (key format, duration,
  count) before the first write — a malformed batch writes nothing.
- Not idempotent: re-running the same call duplicates the hours. This is why
  the confirm-first step exists.
- A per-entry API failure does not stop the rest; the summary line reports
  how many landed, and a failed entry is re-issued as a new explicit call.

✅ **Result:**

```text
Batch worklogs: 3 entries.
- DEVOPS-101 2026-06-16: ok (id=12350)
- DEVOPS-102 2026-06-16: ok (id=12351)
- DEVOPS-101 2026-06-16: ok (id=12352)
Created 3 of 3 worklogs.
```

### 3. Find and delete a mis-tracked entry

💬 **Request:**

> "I booked 2h on DEVOPS-102 yesterday but it should have gone to DEVOPS-101.
> Find that entry and remove it."

🔧 **Tool call:**

Three steps — list, verify, delete:

```json
{
  "name": "list_worklogs",
  "arguments": { "date_from": "2026-06-16", "date_to": "2026-06-16", "group_by": "issue", "include_totals": true }
}
```

```json
{ "name": "get_worklog", "arguments": { "worklog_id": "12351" } }
```

```json
{ "name": "delete_worklog", "arguments": { "worklog_id": "12351" } }
```

⚙️ **How it works:**

- `list_worklogs` is a read against the Tempo API; `group_by="issue"` with
  `include_totals=true` shows per-issue sums so the wrong entry is visible at
  a glance. Each line carries the Tempo worklog id (`id=12351`).
- `get_worklog` confirms the entry's details before the delete — a good agent
  verifies before an irreversible write.
- `delete_worklog` is a hard delete in Tempo: there is no undo, which is why
  the flow is list → get → delete, never a blind delete.

✅ **Result:**

```text
Deleted worklog 12351.
```

### 4. Mid-week check — am I on track?

💬 **Request:**

> "It's Wednesday — is my week fully tracked so far, and how far from the
> norm am I?"

🔧 **Tool call:**

```json
{ "name": "week_status", "arguments": { "target_date": "2026-06-17" } }
```

⚙️ **How it works:**

- Read-only: hours per day from the Tempo API, aggregated server-side — no
  file is written and no write API is called.
- The data window is Mon–Sun; entries on Sat/Sun count in the totals but are
  flagged as outside the Mon–Fri render window.
- The norm is a parameter (`expected_hours`, default `40`); a working day
  over 8h is flagged as overtime; days without entries are listed.

✅ **Result:**

```text
Week status for jdoe (2026-06-15 .. 2026-06-21):
- Mon 2026-06-15: 8h
- Tue 2026-06-16: 6h 45m
- Wed 2026-06-17: 7h
- Thu 2026-06-18: 0h
- Fri 2026-06-19: 0h
- Sat 2026-06-20: 0h
- Sun 2026-06-21: 0h
Total tracked: 21h 45m of 40h expected (short by 18h 15m)
Days without entries (Mon-Fri): Thu 2026-06-18, Fri 2026-06-19
```

### 5. Which weeks are missing reports?

💬 **Request:**

> "Check which weeks since the start of September have tracked time but no
> saved weekly report."

🔧 **Tool call:**

```json
{ "name": "report_gaps", "arguments": { "since": "2026-09-01" } }
```

⚙️ **How it works:**

- Read-only coverage detector: for every week with worklogs since `since`,
  it looks for a report file matching `*_<monday>_<friday>.*` in the root of
  `REPORT_OUTPUT_DIR` (fallback `~/.mcp/jira-tempo-mcp/reports/`), scanning
  the tree recursively.
- Weeks without worklogs are not gaps — only weeks that actually have
  tracked time are listed. The look-back is capped at 26 weeks.
- This is the tool behind the "close the gap" flow shown in
  [Weekly reports](weekly-reports.md#6-close-the-gap--re-generate-missing-weeks).

✅ **Result:**

```text
Report coverage for jdoe since 2026-09-01 (weeks with worklogs):
- 2026-09-07 .. 2026-09-11: 32h — missing (no report file)
- 2026-09-14 .. 2026-09-18: 40h — covered (jdoe_2026-09-14_2026-09-18.md)
Coverage: 1 covered, 1 missing of 2 weeks with worklogs.
```

### 6. Timezone and the cross-midnight nuance

💬 **Request:**

> "Thursday night's deploy ran from 23:20 past midnight — log 40 minutes for
> it on DEVOPS-101."

🔧 **Tool call:**

```json
{
  "name": "create_worklog",
  "arguments": {
    "issue_key": "DEVOPS-101",
    "time_spent": "40m",
    "comment": "Supervised the production deploy rollout",
    "date_started": "2026-06-18T23:20:00"
  }
}
```

⚙️ **How it works:**

- `date_started` accepts a full ISO datetime and the server normalizes it to
  its **date part** — the whole 40 minutes land on `2026-06-18`. Tempo
  worklogs are date-based in this server: there is no time-of-day and no
  splitting across midnight.
- The default date ("today") is computed in the server's configured
  `timezone` (an IANA name, default `Europe/Moscow` in `config.py`) — pass an
  explicit date when "today" on the server could differ from your local
  midnight.
- A late-evening Friday entry therefore belongs to Friday, and a Saturday
  catch-up entry counts in `week_status` totals but is flagged as outside
  the Mon–Fri report window.

✅ **Result:**

```text
Tracked 40m on DEVOPS-101 at 2026-06-18. Worklog ID: 12360.
```

---

> 🧭 [⭐ Examples index](README.md) · [Features](../features.md) · [API](../api.md) · [Task templates](../task-templates.md) · [Русская версия](time-tracking.ru.md)
>
> ➡ Next: [Weekly reports](weekly-reports.md)
