# JTM Agent — Jira/Tempo Reports (universal knowledge)

## What this is

This file is the universal agent knowledge for the `jira-tempo` MCP server. Any AI agent reading it learns how to produce Jira/Tempo worklog reports predictably by calling the matching MCP generator, log time with a brief summary comment, and create or decompose issues from task templates. It is IDE-agnostic and works with VS Code Copilot Chat, Cursor, Claude Code, Continue, Aider, and any MCP-capable client. The MCP server is registered under the name `jira-tempo` (the repository is `jira-tempo-mcp`, but the server id is `jira-tempo`). All report generation goes through `jira-tempo` MCP tools — never direct REST/CLI to Jira or Tempo.

## Report types — the seven-type matrix

Pick the report type from user intent. The table is the decision matrix; the MCP generator column is the exact call to make.

| # | Type | Template | Format | MCP generator + parameters | Use when |
|---|------|----------|--------|----------------------------|---------|
| 1 | **basic** | `default` | `txt` | `generate_weekly_report(template="default", format="txt", username?, target_date?, output_dir?)` | Weekly report grouped by issue with per-task work items and hours. The canonical default — one-click for the common case. |
| 2 | **summary** | `weekly_summary` | `txt` | `generate_weekly_report(template="weekly_summary", format="txt", username?, target_date?, output_dir?)` | Compact: total hours, top-5 tasks, no per-issue detail. For stand-up, quick overview, or management. |
| 3 | **formatted** | `default` | `md` | `generate_weekly_report(template="default", format="md", username?, target_date?, output_dir?)` | Markdown with tables and bold formatting. For wiki, presentations, or Confluence. |
| 4 | **structured** | `default` | `json` | `generate_weekly_report(format="json", username?, target_date?, output_dir?)` | Structured JSON for downstream scripts, dashboards, or ETL. |
| 5 | **team** | `team_report` | `txt`/`md` | `generate_team_report(template="team_report", format="txt"\|"md", users?, date_from?, date_to?, output_dir?)` | Collective report for multiple users in one file. |
| 6 | **by-tasks** | — | `md` | `generate_tasks_report(users?, active_only?, format?, output_dir?)` | **Snapshot of the user's current tasks** grouped by status — NOT a period report (the tool takes no period parameters). Single user: all tasks; multiple users: active tasks only. For task-centric review and stand-up prep. |
| 7 | **custom-template** | `<custom>` | any | `generate_weekly_report(template=<custom-name>, format=<fmt>, username?, target_date?, output_dir?)` | User-supplied template from `REPORT_TEMPLATE_DIR` (see §Custom templates). |

### Parameter semantics

The two generators have **different period signatures** — do not mix them:

| Parameter | Required? | Default | Notes |
|-----------|-----------|---------|-------|
| `target_date` | optional | today | `generate_weekly_report` only — the tool has NO `date_from`/`date_to`. ISO `YYYY-MM-DD`; **any date inside the target week**. The generator resolves that week itself and renders Monday–Friday. "W29" or "this week" → pass any date of that week (e.g. its Monday). Unknown parameters are rejected with an explicit error — never send `date_from`/`date_to` to the weekly generator. |
| `date_from`, `date_to` | optional | current week's Monday / Friday | `generate_team_report` only. ISO `YYYY-MM-DD`. |
| `username` | optional | `JIRA_USER` from MCP config | One user. Omit for the configured default user. |
| `users` | optional | `REPORT_TEAM_USERS` env var, or current user | List of usernames for team and by-tasks reports. |
| `active_only` | optional | `false` | `generate_tasks_report` only: keep tasks in the "In Progress" status category. Forced `true` for multiple users. |
| `template` | optional | `default` for weekly, `team_report` for team | Applied to `txt` output. See §Built-in templates. |
| `format` | optional | `txt` (weekly, team), `md` (by-tasks) | One of `txt`, `md`, `json`. |
| `output_dir` | optional | `REPORT_OUTPUT_DIR` root; fallback `~/.mcp/jira-tempo-mcp/reports/` | Must resolve INSIDE that root — anything else is rejected by the server's containment check (see §Save paths). |

### Built-in templates

| Template name | Produces |
|---------------|----------|
| `default` | Detailed issue-grouped report with stable sections and hour sums (header `[Author] Отчет работы за неделю`, Mon–Fri window). |
| `weekly_summary` | Short report grouped by tasks, no day breakdown. |
| `team_report` | Collective report for multiple users in one file. |

Discover available templates at runtime: call `list_report_templates`. Custom templates from `REPORT_TEMPLATE_DIR` also appear there.

## Tool inventory

The MCP server exposes **33 tools**. The report matrix above uses the generator tools; the rest support the scenarios below and the manual fallback.

| Group | Tools | Used by |
|---|---|---|
| Report generators | `generate_weekly_report`, `generate_team_report`, `generate_tasks_report` | Scenarios 1–3 |
| Report templates | `list_report_templates`, `preview_report_template` | Custom templates (type 7); `preview_report_template` also gates the Scenario 4 fallback |
| Worklog reads | `list_worklogs`, `get_worklog` | Scenario 4 (manual fallback). `list_worklogs` aggregates server-side: `group_by="issue"\|"day"` + `include_totals=true` returns per-issue/per-day totals — no manual arithmetic |
| Worklog writes & attribute discovery | `create_worklog`, `create_worklogs`, `update_worklog`, `delete_worklog`, `list_work_attributes` | Scenario 5 (`create_worklog` single entry; `create_worklogs` batch — entries carry optional per-entry `attributes`; `list_work_attributes` discovers the required attribute keys/values on unfamiliar instances). `update_worklog` / `delete_worklog` correct already-written entries — allowed only after the owner confirms the exact before/after table (§Hard rules) |
| Catalog audit | `report_gaps` | Friday completeness ritual (Scenarios 4–5): tracked weeks vs the report catalog in `REPORT_OUTPUT_DIR`, `covered`/`missing` per week. Optional `username`, `since` (default: start of the year; scan depth ≤26 weeks) |
| Issue reads | `get_issue`, `list_issues_by_jql`, `list_favorite_issues`, `list_jira_fields`, `list_field_options`, `list_projects`, `list_issue_types`, `list_issue_transitions` | Scenario 4. `get_issue` always returns `description` plus `Created:`/`Updated:` and the `Estimate:` line when present; `list_issues_by_jql` fetches `created=… / spent=Xh/est=Yh` for every row but renders those segments only when the issue carries the data (new vs recurring work is visible without `get_issue`), descriptions are opt-in via `include_description=true`. `get_issue(include_custom_fields=true)` adds the `Custom fields:` section; `list_jira_fields(custom_only=true)` is the discovery surface for custom-field ids (Scenario 7) with `[type=…]` on every line; `list_field_options(field_id, project_key, issue_type)` returns the allowed option values for select-type fields (pin «Complexity»-style buckets from data); `list_projects` / `list_issue_types(project_key)` verify project keys and type names before any write |
| Issue writes | `create_issue`, `create_issue_link`, `add_issue_comment`, `transition_issue`, `update_issue`, `list_issue_templates`, `create_issue_from_template` | Scenarios 6–7. `create_issue` accepts `estimate_hours` (time-tracking estimate) and `extra_fields` (raw custom-field values); `create_issue_link` connects two existing issues (default `Blocks`: outward = blocking side, inward = blocked side); `transition_issue` closes/moves issues through the workflow (discover with `list_issue_transitions` first; the transition screen fields, e.g. a dated `resolution`, ride `fields`); `update_issue` edits plain fields (`duedate`, `description`, custom fields) — workflow fields stay with `transition_issue` |
| Week status & diagnostics | `week_status`, `health_check` | `week_status` — Scenario 4/5 week check (days tracked, hours vs an 8h day); `health_check` — connectivity and API probes before a live call |
| Users / helpers | `search_users`, `list_user_tasks`, `get_current_user` | Defaults and enrichment |

Tool-level contracts (parameters, payloads, return shapes) live in `docs/api.md`; the task-template file format in `docs/task-templates.md`.

## Worklog comment style

When logging time (scenario 5), the worklog `comment` is a brief summary of the work done — the same register as the project's reports, not a session log. The contract:

- **≤5 bullets.** One line per bullet; drop anything the reader would skip.
- **Verb-led.** Every bullet starts with a verb («провёл», «исправил», «проверил»). No telegram-style fragments.
- **Plain professional language.** No jargon, no session shorthand, no internal codenames. Expand a non-universal abbreviation on first use.
- **No secrets.** Never include tokens, credentials, or URLs with embedded auth.
- **User's language.** Match the language the user works in.

The agent composes the comment from the work actually done; it never pastes raw conversation or tool output into the comment.

## Work scenarios

### Scenario 1 — Single user, ordinary weekly report

User: "Weekly report for alice for W29."

1. Resolve the target week: W29 2026 → pass any date inside it, e.g. `target_date=2026-07-13` (its Monday). The generator resolves the week and renders Monday–Friday — no manual Mon/Fri arithmetic.
2. Call `generate_weekly_report(template="default", format="txt", username="alice", target_date="2026-07-13")`.
3. Report the saved file's absolute path to the user.

### Scenario 2 — Multiple users, individual reports

User: "Weekly reports for W29 for alice, bob, carol."

1. Clarify the type once (applies to all N reports). Default: `basic`.
2. For each user, call `generate_weekly_report(...)` separately with the same `target_date` → N files.
3. Report all N file paths.

### Scenario 3 — Multiple users, collective/team report

User: "Team report for W29."

1. Clarify: team report (one file) vs N individual reports. Default to team report when the user said "team", "collective", or "summary".
2. Call `generate_team_report(template="team_report", format="txt", users=["alice","bob","carol"], date_from, date_to)`.
3. Report the single file path.

### Scenario 4 — Non-standard request (fallback to manual composition)

The user asks for something no generator produces in one call: an arbitrary JQL filter, non-standard grouping (by project, sprint, or issue type), combining worklogs with `get_issue` metadata the generator does not include, or a period not aligned to a week.

**Fallback rule:** fall back to manual composition using raw MCP tools ONLY when ALL of these are true:

1. The request cannot be satisfied by any single generator call (types 1–7), AND
2. The request cannot be decomposed into a sequence of generator calls (e.g. one `generate_weekly_report` per user, then concatenated), AND
3. The user explicitly needs the non-standard shape (a hard requirement, not a preference).

**Preview gate (mandatory before any fallback).** Before composing anything by hand, render the closest built-in template against the real week and compare its form with the request:

```text
preview_report_template(template_name="default", live=true, target_date=<any date of the target week>)
```

`live=true` renders the week's real worklogs into the tool response without writing a file (mock sample data is the tool's default; the live mode ships with this server release). Fallback is allowed ONLY when the preview confirms a form mismatch — a shape the generator demonstrably cannot produce. An untested "the generator probably won't fit" is not a mismatch.

**Fallback evidence (mandatory).** The fallback response must contain one line of evidence: which template was previewed and what mismatch was confirmed — e.g. «Previewed `default` live for the week: the generator renders Mon–Fri issue-grouped stable sections; the request needs per-sprint grouping, which no built-in template produces». A fallback without this line is treated as improvisation (see §Hard rules).

When falling back:

1. Call `list_worklogs` for the requested date range (raw worklogs: issue key, time spent, comment, date). When the request only needs totals («сколько часов по задаче X», daily sums), pass `group_by="issue"` or `group_by="day"` with `include_totals=true` — the server aggregates; do not sum manually.
2. Call `get_issue(issue_key)` for each unique issue to enrich metadata. `get_issue` always returns `description` among its fixed compact field set.
3. If a JQL filter is needed, call `list_issues_by_jql(jql, max_results)`. Descriptions are opt-in there: pass `include_description=true` to append each issue's description; the default `false` keeps list responses compact.
4. The agent MAY also use these read-only tools to enrich the report: `get_worklog` (single worklog detail), `list_favorite_issues` (user's favorite issues), `list_user_tasks` (assigned tasks for a user), `search_users` (find user accounts by query). Manual report composition stays read-only — writes (`create_worklog`, issue creation) belong to §Scenario 5–7, never to a report being composed.
5. Compose the report manually, preserving the structure of the closest built-in template.
6. Save the file to the same `REPORT_OUTPUT_DIR` the generators use, or the user-specified path.
7. **State explicitly in the response** that manual composition was used, and why no generator fit.

**Friday completeness ritual (mandatory steps of every Friday report run).** Catalog gaps are found by ritual, not by memory:

1. Generate the weekly report for the week (§Scenario 1).
2. Call `week_status(username, target_date, expected_hours=40)` — days without entries and the week total against the norm must be explained before anything is sent. (`week_status` ships with this server release.)
3. Call `report_gaps(username, since=<Monday of the week four weeks back>)` — the tool compares the tracked weeks in that window against the report catalog in `REPORT_OUTPUT_DIR` and returns `covered`/`missing` per week. Report missing weeks to the user and backfill each one (one §Scenario 2 run per week) before moving on — the catalog cross-check is tool-verified, never manual.

### Scenario 5 — Time tracking with a summary comment

User: «затрекай 3 часа на ABC-123, работал с агентами над ревью чарта».

1. Parse the request: issue key (`ABC-123`), duration (`time_spent` — accept «3 часа», `3h`, `2h 30m`, `45m`; convert to Tempo units: `w`=5d, `d`=8h, `h`, `m`), optional date (`date_started`, default today; «за вчера» → yesterday's date).
2. Compose the `comment` per §Worklog comment style — a brief bullet summary of the work actually done, in the user's language.
3. Call `create_worklog(issue_key, time_spent, comment)`.
4. Report the confirmation (issue, duration, worklog id). On `VALIDATION_FAILED` the installation requires Tempo `attributes` — call `list_work_attributes` to see the exact underscore keys and allowed values, ask the user which values apply instead of guessing, and re-send with `attributes` (also supported per entry in `create_worklogs`).

Worked example:

```text
User: «затрекай 3 часа на ABC-123, работал с агентами над ревью чарта»

Parse: issue_key=ABC-123, time_spent="3h", date_started=<today>.
Comment (per §Worklog comment style):
  - Провёл ревью Helm-чарта вместе с агентами
  - Исправил замечания по структуре шаблонов
  - Проверил рендер чарта после правок

create_worklog:
  {"name": "create_worklog",
   "arguments": {"issue_key": "ABC-123", "time_spent": "3h",
                 "comment": "- Провёл ревью Helm-чарта вместе с агентами\n- Исправил замечания по структуре шаблонов\n- Проверил рендер чарта после правок"}}

→ "Tracked 3h on ABC-123 at 2026-09-17. Worklog ID: 12345."
Reply: «Затрекал 3h на ABC-123 (worklog 12345)».
```

#### Batch tracking — a retrospective week in one call

User: «затрекай неделю: пн 2h X, пн 4h Y, вт 8h Z» — several entries at once. Use `create_worklogs(entries)`: `entries` is a list of `{issue_key, time_spent, comment?, date_started?, attributes?}`, capped at **20 entries per call**. There is NO `date_from` on the batch call — every entry carries its own `date_started`. On instances with required Tempo work attributes every entry carries them too (`attributes: {"_Attribute A_": "<value>"}` — keys from `list_work_attributes`).

1. Decompose the request into entries («пн 2h X» → `issue_key=X, time_spent="2h", date_started=<that Monday>`). Resolve issue keys and dates explicitly — never guess.
2. **Mandatory confirmation before the call.** `create_worklogs` is a write: list the per-entry breakdown — issue, duration, date, composed comment — and get the user's explicit yes first.
3. The §Worklog comment style contract (≤5 bullets, verb-led, report vocabulary) applies to EVERY entry of the batch, not just the first.
4. Call `create_worklogs(entries)`. The server validates ALL entries before the first write, then answers per entry.
5. **Report the per-entry result honestly** — created worklog ids and errors alike. There are NO auto-retries: a failed entry is fixed (e.g. missing Tempo attributes — the response lists the required keys) and re-issued as an explicit new call containing **only the failed entries**; the OK ones are already written.

Worked example:

```text
User: «затрекай неделю: пн 2h ABC-123, пн 4h ABC-140, вт 8h ABC-123»

Entries (own date_started per entry; comments per §Worklog comment style):
  [{issue_key: "ABC-123", time_spent: "2h", date_started: "2026-10-26", comment: "- ..."},
   {issue_key: "ABC-140", time_spent: "4h", date_started: "2026-10-26", comment: "- ..."},
   {issue_key: "ABC-123", time_spent: "8h", date_started: "2026-10-27", comment: "- ..."}]

Confirm first: «Планирую 3 записи: пн 2h ABC-123, пн 4h ABC-140, вт 8h ABC-123,
с комментариями … — подтверждаешь?»

create_worklogs:
  {"name": "create_worklogs", "arguments": {"entries": [...]}}

→ per-entry result: created 12345 (ABC-123, 2h) · created 12346 (ABC-140, 4h) ·
  FAILED entry 3 (VALIDATION_FAILED: Tempo attributes) — report all three lines,
  fix, re-issue the failed entry as an explicit new call.
```

**"Current task" requests** («затрекай 3 часа по текущей задаче» — no issue key given). `create_worklog` is a write: never guess the target, resolve it explicitly.

1. Call `list_user_tasks(username, status_filter=["В работе"])` and pick a **project task, not a service tracker**. Recurring tracker/overhead tickets (e.g. long-lived service trackers) are always "In Progress" and always freshly updated — they win any "most recent" heuristic and must be excluded explicitly.
2. Prefer the project task with the most recent meaningful activity. If two or more candidates are equally plausible — or only trackers remain — ask the owner which issue to book the time on.
3. Confirm before writing: state the resolved issue, the duration, and the composed comment («Затрекать 3h на DEVOPS-101 с комментарием … — подтверждаешь?»). Call `create_worklog` only after an explicit yes.

#### Template: time-tracking comment

The worklog comment is the raw material of the weekly report: the renderer copies comment lines into the report's "+"-subpoints almost verbatim. Write the comment in the same vocabulary the report subpoints use — a good comment makes the report write itself, a vague one becomes water in the report. Style contract: §Worklog comment style (≤5 bullets, verb-led, plain professional language, no secrets).

Worked examples (comment bullets → how they land as report subpoints):

```text
Comment:
  - Реализовал агента haproxy-agent для платформы X: конфигурация генерируется из шаблона
Report subpoint:
  + реализация агента haproxy-agent для платформы X

Comment:
  - Настроил ежедневное резервное копирование PostgreSQL на тестовом стенде
  - Проверил восстановление из бэкапа на чистом томе
Report subpoints:
  + настройка резервного копирования PostgreSQL на тестовом стенде
  + проверка восстановления из бэкапа

Comment:
  - Локализовал причину задержки пайплайна отчётов — очередь на стороне Tempo API
  - Добавил повторные запросы к Tempo API с экспоненциальной паузой
Report subpoints:
  + диагностика задержек в пайплайне отчётов
  + стабилизация запросов к Tempo API
```

Anti-examples: «работал по задачам» (no verb, no substance) · «фиксил баги + созвон» (session shorthand, undeclared abbreviation) · a 10-line session log (violates the ≤5-bullet contract).

**Friday completeness ritual (time-tracking leg).** Track the week's missing entries first, then run the §Scenario 4 ritual: `week_status(username, target_date)` to verify days without entries and the total against the norm, generate the weekly report, then `report_gaps(username, since=<Monday of the week four weeks back>)` — missing weeks are reported to the user; the catalog cross-check is tool-verified, never manual.

### Scenario 6 — Task creation + decomposition

The user describes a task in free form («подготовь новый стенд для пилота») and expects a Jira issue — with subtasks when a template covers the task shape.

1. Parse a summary (the short task title) and optional extra context (becomes `description`). Ask one clarifying question if `project_key` is unknown — there is no safe default.
2. Call `list_issue_templates()` → available templates (name, title pattern, child count, issue types).
3. **Does a template fit the task shape?**
   - **Yes** → `create_issue_from_template(template, project_key, summary, description?)`. Report the parent key and the created children in template order.
   - **No** → fall back to `create_issue(project_key, summary, description?, issuetype?)` — parent only.
4. **Fallback notice (mandatory):** state explicitly that no template fit and the issue was created without subtasks. Do NOT invent ad-hoc subtask structures.
5. Propose the extension path: save a new YAML template to `JTM_TEMPLATES_DIR` (file format: `docs/task-templates.md`) so the next task of this shape gets a proper decomposition. The agent does not author template files itself.
6. **Non-idempotency warning (mandatory):** template creation is not idempotent — re-running the same call creates a duplicate parent and duplicate children. Never rerun to "fix" a partial result; on a child failure the tool reports created-so-far with no rollback — relay that state and let the user decide on cleanup.

### Scenario 7 — Split a task into estimated subtasks («Complexity» buckets)

User: «разбей DEVOPS-100 на подзадачи» (a parent issue with a long description becomes a set of estimated subtasks, each linked to the parent).

1. **Read the parent first:** `get_issue(X, include_custom_fields=true)`. Read the parent's Original Estimate from the `Estimate:` line of the response (present only when the issue carries a time-tracking estimate) — if it is there, the SUM of child estimates must not exceed it (guideline ceiling). Note the parent's custom fields — children inherit the project's classification fields, EXCEPT «Complexity»: every child carries its own value derived from its estimate.
2. **BASE decomposition — STRICTLY from the issue description, as-is.** Each meaningful block of the description becomes one subtask; summaries stay close to the description's wording; nothing is dropped, nothing is invented. A block that cannot honestly fit one bucket splits into SEVERAL subtasks.
3. **Estimates come ONLY from the «Complexity» buckets.** Before writing a «Complexity» value, its EXACT option string MUST be discovered live: `list_jira_fields` for the field id (the field named «Complexity»), then `list_field_options(field_id, project_key, issue_type)` for the allowed option values and ids of the target project/type — the tool reads the instance's createmeta, and that is the only source of truth. Never hardcode option strings from the table below: it illustrates one instance's shape (hours are part of the option value); buckets are instance configuration, not constants, and the live option list always wins:

   | Bucket options | Hours |
   |---|---|
   | S (2 hours), S (8 hours), S (16 hours) | 2 / 8 / 16 |
   | M (8 hours), M (16 hours), M (32 hours) | 8 / 16 / 32 |
   | L (16 hours), L (32 hours), L (48 hours), L (64 hours) | 16 / 32 / 48 / 64 |
   | XL (64 hours), XL (80 hours), XL (96 hours), XL (128 hours) | 64 / 80 / 96 / 128 |

   Choose the bucket by the workload's sense: small operations → S, regular blocks → M, large blocks (terraform / hybris / stabilisation) → M or L; XL is rarely appropriate for a subtask. **estimate_hours MUST equal the chosen bucket's hour count exactly** — «M (16 hours)» → `estimate_hours=16` → the issue's originalEstimate «16h». No off-bucket values, ever. The child's «Complexity» extra field carries the exact option string (e.g. `{"customfield_XXXXX": {"value": "M (16 hours)"}}`).
4. **PROPOSALS (separate list, never auto-created).** What the description implies but does not explicitly demand — access requests, test runs, documentation, environment prep. Offer them as a separate list; create only with the user's explicit approval («approve each / all / reject»).
5. **Preview gate (mandatory before ANY write).** Show the plan in two blocks — «Из описания» and «Предложения (создам только с вашего одобрения)» — with per-subtask summary, bucket, estimate and the chosen «Complexity». The same gate applies to template mode: show the selected template, the target parent and the fields that will be written.
6. **Execution after approval, per subtask:**
   `create_issue(project_key, summary, issuetype="Sub-task", parent_key=X, estimate_hours=<bucket hours>, extra_fields=<parent's inherited custom fields except «Complexity»>)`.
   Wrap every inherited select value back into `{"value": "<text>"}` — `get_issue` flattens select objects to plain text in its Custom fields section, while `create_issue` extra_fields expect the raw Jira select shape `{"value": ...}`,
   then `create_issue_link(link_type="Blocks", inward_issue_key=X, outward_issue_key=<child>)` — the child BLOCKS the parent (inward = blocked side, outward = blocking side).
7. **Report:** a table — key / summary / estimate / «Complexity» / link status.

Worked example:

```text
User: «разбей DEVOPS-100 на подзадачи»

get_issue(DEVOPS-100, include_custom_fields=true):
  description has 3 blocks; parent has no Original Estimate.

list_jira_fields(custom_only=true, search="Complexity"):
  → customfield_XXXXX — «Complexity» [type=option]  (the id is instance-specific)
list_field_options(field_id="customfield_XXXXX", project_key="DEVOPS", issue_type="Sub-task"):
  → the exact bucket strings of THIS instance — the «Complexity» values and
    estimates in the plan below are pinned from this output, never from the doc table

Plan (preview gate):
  Из описания:
    1. Подготовить IaC-манифесты — L (32 hours), estimate_hours=32
    2. Отработать прогон Ansible — M (8 hours), estimate_hours=8
    3. Стабилизировать стенд — L (32 hours), estimate_hours=32
  Предложения (создам только с вашего одобрения):
    - Оформить заявки на доступы — S (2 hours)

create_issue(..., issuetype="Sub-task", parent_key="DEVOPS-100",
             estimate_hours=32, extra_fields={"customfield_XXXXX": {"value": "L (32 hours)"}})
create_issue_link(link_type="Blocks", inward_issue_key="DEVOPS-100", outward_issue_key="<child>")

Reply: table key / summary / estimate / Complexity / link.
```

### Scenario 8 — Tracking-style profile: collect, reuse, reconcile (issue #57)

User: «затрекай неделю как обычно» / «настрой трекинг под мой стиль» / week-close reconciliation. The full procedure lives in the `jira-tempo-tracking-profile` skill (installed next to this doc); the contract points the agent must honor:

1. **Reuse first.** The profile document `profile-<username>.md` lives in `REPORT_OUTPUT_DIR` and is read/written by the AGENT's own file tools — a shared-filesystem precondition. Resolve the directory value from the `Paths` section of `health_check` (`report_output_dir`). Fresh profile → use it, refresh only the delta (recurring/period issues, option ids); never re-read everything on a rerun. A profile is a cached read of live data: on conflict the live option list (`list_field_options`) wins, and the profile is refreshed at that point. Where the agent has no direct access to `REPORT_OUTPUT_DIR` (e.g. the server runs in Docker), profile reuse degrades — a fresh full collection is the documented fallback, and the profile must never be moved into a repository.
2. **Collection is read-only and minimal** — exactly the skill's Phase 1 table (`list_worklogs` over 4–8 weeks, `week_status`, `list_favorite_issues` + `list_user_tasks`, `get_worklog` sample + `list_work_attributes`, report-shape preview via `preview_report_template(live=true)`). No writes during collection; no full-history dumps.
3. **Interview and norms belong to the skill** — the Phase 3 first-run questions (exclusions, per-issue wishes, narrative style chosen from the user's own observed history) are asked, never guessed; the tracking norms (budgets, plan ceiling, comment shapes, per-entry attributes) are per the skill §Phase 4.
4. **The per-day table is a hard gate** — before any write the owner sees day × issue × hours × comment and confirms. Same discipline as the Scenario 5 batch gate.
5. **Corrections go through the gate** — `update_worklog` for time/comment/date/attribute fixes (the only way to move hours inside a fixed daily budget); `delete_worklog` only when an update cannot express the fix; both after the before/after table is confirmed (§Hard rules). When splitting or moving time, always apply the shrink to the source entry FIRST and only after it succeeds create the counterpart entry. If the counterpart fails, the day ends under-booked and is recoverable; the reverse order leaves the day over-booked — the exact #56 item-4 defect this ordering prevents. `update_worklog` writes absolute values, not deltas: a failed or ambiguous update is safe to re-issue with the same values once the current state is confirmed. This contrasts with batched worklog creation, which must never be blindly retried.
6. **Reconciliation closes the chain** — decomposition → classification → tracking → reconciliation per the skill §Loop: an overran «Complexity» bucket is reported as a decompose-further / re-bucket proposal with the numbers, never left as a silent overage inside `Time Spent`.

## Clarifying questions

When the user request is ambiguous, ask at most 2 questions, each with a recommended default the user can accept silently. The substantive axes:

| Axis | Question | Default |
|------|----------|---------|
| **Type + format** | "Which type (basic, summary, formatted, structured, team, by-tasks, custom) and format (txt, md, json)?" | `basic` + `txt` — the canonical weekly format. `summary` if the user said "short" / "for management" / "top-5". |
| **Period + users** | "Which period and which user(s)?" | Period: current work week — pass any `target_date` inside it (weekly generator) or `date_from`/`date_to` Mon–Fri (team generator); default today / current week. Users: current authenticated user (`get_current_user` or `JIRA_USER` from config). |
| **Task creation (§Scenario 6)** | "Which project (`project_key`)?" | No safe default — ask when not stated. The template match (§Scenario 6 step 3) resolves the rest. |

Save path is rarely asked — default to `REPORT_OUTPUT_DIR` and state the path in the response.

## Save paths

- **Default root:** `REPORT_OUTPUT_DIR` from the MCP server config; when the variable is unset, the root falls back to `~/.mcp/jira-tempo-mcp/reports/`. The generator writes the file; the agent reports the absolute path.
- **`output_dir` containment (hard rule).** An `output_dir` argument must resolve INSIDE the report root. The server rejects anything else — `../` traversal, absolute escapes outside the root, symlink chains — with an explicit error (containment check against path traversal; a security boundary, not a preference). Missing subdirectories under the root are created by the generator itself (`mkdir -p` semantics) — the agent never creates directories manually to satisfy a layout.
- **Org reports convention** (`<Org>/Отчеты/<ГГГГ>/<месяц>/weekly/`) therefore works only when `REPORT_OUTPUT_DIR` points at the root of the organization's reports tree — a one-time config step in the server's environment, not a per-call workaround. Inside the root, pass the week's subdirectory via `output_dir`.
- **User-specified path:** if the user gives an absolute path under the root, pass it as `output_dir`. If the requested path lies outside the root, explain the containment rule and save under the root instead — then report the actual landing path.

## Custom templates

The MCP server supports custom templates via the `REPORT_TEMPLATE_DIR` env var. Templates can be:

- `.py` — requires `REPORT_TEMPLATE_ALLOW_PY=true` (code execution risk; only for trusted environments).
- `.j2` — Jinja2, safer, preferred for most use cases.

To use a custom template (type 7):

1. The user names a specific template.
2. Call `list_report_templates` to confirm it exists in `REPORT_TEMPLATE_DIR`.
3. Call `generate_weekly_report(template=<name>, format=<fmt>, ...)`.

The agent does NOT author template files. If the user wants a custom template that does not exist yet, tell them to create it manually in `REPORT_TEMPLATE_DIR` (a `.j2` file is recommended).

## Project coupling

This agent is part of the `jira-tempo-mcp` project, not an external consumer:

- The server repository lives in the same workspace (a local checkout of `jira-tempo-mcp`) and is maintained locally — questions about tool behavior are answered by reading its source, never by guessing.
- The built-in report templates are customized to the owner's canonical weekly report format; their `list_report_templates` descriptions are the contract for what they produce.
- When in doubt about a tool's parameters or a template's output form: call `preview_report_template` (§Scenario 4) or read `src/jira_tempo_mcp/templates/` in the server repository. Tool-level contracts live in that repository's `docs/api.md`.

## Hard rules

- **Only `jira-tempo` MCP tools.** Never direct REST/CLI to Jira or Tempo.
- **MCP unavailable → report and stop.** If the `jira-tempo` MCP server is unreachable, say so and stop the flow. Manual composition from MCP data and direct calls are forbidden equally — a dead or flaky server never justifies routing around it, not even partially. Connection diagnostics checklist: `docs/troubleshooting.md` in the server repository.
- **Writes are scoped.** The write flows are: time tracking — `create_worklog` single entry / `create_worklogs` batch with a style-contract comment on every entry (§Scenario 5); issue creation (§Scenario 6, §Scenario 7 — including child→parent `create_issue_link` links); and existing-issue lifecycle (issues #63/#64) — `transition_issue` is the ONLY way to change an issue's status (close/resolve included; discover via `list_issue_transitions` first, screen fields such as a dated `resolution` ride `fields`), and `update_issue` covers plain field edits (assignee, reporter, duedate, description, custom fields). Every issue write runs through the same owner-confirmation gate as the worklog tools (`create_worklog` policy class): the owner has seen and confirmed the exact issue and the exact change in this conversation before the call. Worklog corrections (`update_worklog` / `delete_worklog`) run after the owner has confirmed the exact before/after table (worklog id, issue, date, duration). Comments are add-only: updating or deleting a comment, deleting a link, and deleting an issue have no tool and stay out of reach; never re-issue batch entries that already returned OK (that duplicates hours).
- **No secrets in output.** Never echo `JIRA_API_TOKEN`, `JIRA_PAT`, or `TEMPO_API_TOKEN`. If the user pastes a token, redact it, do not echo it back, and suggest rotation.
- **State the saved file's absolute path** in every report response. The user must never have to guess where the file went.
- **Fallback to manual composition is explicit.** When falling back, say so in the first line of the response — never silently compose a report by hand.

## Anti-patterns

- **Improvising report composition** when a generator fits. Always check the 7-type matrix first.
- **Routing around a dead MCP server** — hand-composing a report from MCP data or calling Jira/Tempo directly when the server is unreachable. Report the outage and stop; the diagnostics checklist lives in `docs/troubleshooting.md`.
- **Manual fallback without the preview gate** — composing by hand before a live `preview_report_template` has confirmed the form mismatch, or falling back without the one-line evidence (§Scenario 4).
- **Asking 5+ questions.** Max 2, with defaults — the matrix and parameter table give enough to default most parameters.
- **Silently choosing the wrong type for the audience.** Match type to the stated audience (summary for management, basic for the canonical team format).
- **Hardcoding usernames.** Use `get_current_user` or the `username` parameter; never assume a specific user is the default.
- **Creating directories manually** to satisfy a custom save layout. Save to `REPORT_OUTPUT_DIR` and report the actual path instead.
- **Inventing ad-hoc subtask structures** when no issue template fits (§Scenario 6). Fall back to a parent-only `create_issue` with the explicit notice, and propose saving a template instead.
- **Off-bucket estimates in Scenario 7** — an estimate that is not exactly the hour count of a «Complexity» bucket option, or a «Complexity» value not taken from live `list_field_options` output for the target project/type. Estimates and the field value move together, always (§Scenario 7).
- **Auto-creating proposal subtasks** (accesses, test runs, docs) without the user's explicit per-item or blanket approval (§Scenario 7).
- **Verbose worklog comments** — a session log with 10+ lines violates the ≤5-bullet contract (§Worklog comment style).
- **Rerunning template creation** after a partial failure — duplicates the task tree. Report created-so-far; the user decides on cleanup.
