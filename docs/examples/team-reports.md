# 👥 Team reports

One collective report from the Tempo worklogs of several Jira users —
per-user sections plus an aggregate summary, rate-limit aware by design.

Team report internals (filename hash, rate-limit env vars): [reports.md
§Team reports](../reports.md#-team-reports).

---

## Cases

### 1. Team report for several users

💬 **Request:**

> "Collective team report for alice, bob and carol for last week, please."

🔧 **Tool call:**

```json
{
  "name": "generate_team_report",
  "arguments": {
    "users": ["alice", "bob", "carol"],
    "date_from": "2026-06-15",
    "date_to": "2026-06-19"
  }
}
```

⚙️ **How it works:**

- One Tempo request per user; per-user sections render in the listed order,
  followed by an aggregate summary (per-user totals, grand total, top-5
  issues across the team).
- `date_from` / `date_to` default to the current week's Monday and Friday —
  unlike the weekly generator, this tool takes an explicit range.
- Users without worklogs in the period are still listed, in the summary
  line `Users without worklogs: …`.

📄 **Template/source:** `team_report` — builtin Python template (default for
this tool; applies to the `txt` format).

✅ **Result:**
`~/.mcp/jira-tempo-mcp/reports/team_2026-06-15_2026-06-19_a1b2c3.txt` plus
`Grand total: 24h across 3 users.` in the tool response — the 6-char
`users_hash` keeps different user sets in distinct files.

### 2. Team report into a specific directory

💬 **Request:**

> "Put the team report into the `2026/06-June/weekly/` folder under our
> reports root."

🔧 **Tool call:**

```json
{
  "name": "generate_team_report",
  "arguments": {
    "users": ["alice", "bob", "carol"],
    "date_from": "2026-06-15",
    "date_to": "2026-06-19",
    "output_dir": "2026/06-June/weekly"
  }
}
```

⚙️ **How it works:**

- `output_dir` is relative to the reports root and must resolve **inside**
  it — `../` escapes are rejected by the server's containment check. Missing
  subdirectories are created by the generator itself.
- The team-specific default comes from `REPORT_TEAM_OUTPUT_DIR`; when unset,
  the generic `REPORT_OUTPUT_DIR` is used. The org tree layout works when
  the root points at the reports tree — a one-time config step, not a
  per-call workaround.

📄 **Template/source:** `team_report` (builtin) — unchanged.

✅ **Result:**
`<reports-root>/2026/06-June/weekly/team_2026-06-15_2026-06-19_a1b2c3.txt`

### 3. Formats: txt, md, json

💬 **Request:**

> "Same team report, but as Markdown for the wiki — and a JSON copy for the
> metrics pipeline."

🔧 **Tool call:**

```json
{
  "name": "generate_team_report",
  "arguments": { "users": ["alice", "bob", "carol"], "format": "md" }
}
```

```json
{
  "name": "generate_team_report",
  "arguments": { "users": ["alice", "bob", "carol"], "format": "json" }
}
```

⚙️ **How it works:**

- `format` selects `txt` (default), `md`, or `json`; the extension follows
  the format.
- The `template` parameter applies to `txt` only; `md` and `json` render
  with fixed logic.
- Same canonical filename per format, so re-runs overwrite — regenerating
  for the same week + users replaces the previous file.

📄 **Template/source:** `team_report` for the `txt` call; fixed renderers
otherwise.

✅ **Result:** `team_2026-06-15_2026-06-19_a1b2c3.md` and
`team_2026-06-15_2026-06-19_a1b2c3.json` next to the existing `.txt`.

### 4. A large team without tripping rate limits

💬 **Request:**

> "Team report for all 12 engineers, whole company week — go easy on the
> Tempo API."

🔧 **Tool call:**

```json
{
  "name": "generate_team_report",
  "arguments": {
    "users": ["alice", "bob", "carol", "dave", "erin", "frank", "grace", "heidi", "ivan", "judy", "ken", "laura"],
    "date_from": "2026-06-15",
    "date_to": "2026-06-19",
    "format": "md"
  }
}
```

⚙️ **How it works:**

- 12 users = 12 Tempo worklog requests; concurrency is bounded by a
  semaphore — `TEMPO_MAX_CONCURRENT_REQUESTS` (default `3`) — with a pause
  between batches (`TEMPO_REQUEST_DELAY_MS`, default `100 ms`).
- On HTTP 429 the client retries with exponential backoff (1s, 2s, 4s) up to
  `TEMPO_MAX_RETRIES` (default `3`) — no manual throttling needed.
- For a really large team, split the call into several user groups; each
  group lands in its own file named by its users hash.

📄 **Template/source:** `team_report` (builtin).

✅ **Result:**
`team_2026-06-15_2026-06-19_9f4e2d.md` with all 12 per-user sections and
the grand total; users without worklogs are named in the summary line.

### 5. Team + individual weekly reports in one session

💬 **Request:**

> "I need the collective report for the leads, plus Alice, Bob and Carol
> each get their own weekly report for the same week."

🔧 **Tool call:**

```json
{
  "name": "generate_team_report",
  "arguments": { "users": ["alice", "bob", "carol"], "date_from": "2026-06-15", "date_to": "2026-06-19" }
}
```

```json
{ "name": "generate_weekly_report", "arguments": { "username": "alice", "target_date": "2026-06-17" } }
```

```json
{ "name": "generate_weekly_report", "arguments": { "username": "bob", "target_date": "2026-06-17" } }
```

```json
{ "name": "generate_weekly_report", "arguments": { "username": "carol", "target_date": "2026-06-17" } }
```

⚙️ **How it works:**

- Two generator types in one session: the team tool takes `users` +
  `date_from`/`date_to`, the weekly tool takes one `username` + `target_date`
  — the period signatures differ and are not interchangeable.
- N individual calls produce N canonical files, one per user; the collective
  call produces one file named by the whole user set.
- All four calls are independent; only the report files depend on Tempo, and
  the team call is the one issuing concurrent requests.

📄 **Template/source:** `team_report` (builtin) for the collective file;
`default` (builtin) for each individual file.

✅ **Result:** one `team_2026-06-15_2026-06-19_a1b2c3.txt` plus three
individual `alice_…`, `bob_…`, `carol_…` weekly `.txt` files — four paths
reported back.

---

> 🧭 [⭐ Examples index](README.md) · [Features](../features.md) · [API](../api.md) · [Task templates](../task-templates.md) · [Русская версия](team-reports.ru.md)
>
> ⬅ Prev: [Weekly reports](weekly-reports.md) · ➡ Next: [Tasks reports](tasks-reports.md)
