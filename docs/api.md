# 🌐 API — MCP tools

The server exposes 33 tools over the Model Context Protocol. Each tool is
defined in `src/jira_tempo_mcp/server.py` and dispatched through a table
(`_TOOL_HANDLERS`).

---

## 🌐 Tool index

| Tool | Group | Purpose |
| --- | --- | --- |
| [`list_worklogs`](#-list_worklogs) | Worklogs | List worklogs for a date range or single day |
| [`get_worklog`](#-get_worklog) | Worklogs | Get a single worklog by Tempo ID |
| [`create_worklog`](#-create_worklog) | Worklogs | Track time on a Jira issue |
| [`create_worklogs`](#-create_worklogs) | Worklogs | Track time in batch — up to 20 worklogs per call, per-entry attributes (write) |
| [`delete_worklog`](#-delete_worklog) | Worklogs | Delete a worklog by ID (owner-confirmed) |
| [`update_worklog`](#-update_worklog) | Worklogs | Correct a worklog's time/comment/date/attributes (owner-confirmed) |
| [`list_work_attributes`](#-list_work_attributes) | Worklogs | Discover Tempo work attributes: keys, types, required, allowed values |
| [`get_issue`](#-get_issue) | Issues | Get Jira issue metadata (incl. created/updated + estimate; custom fields opt-in) |
| [`create_issue`](#-create_issue) | Issues | Create a new issue (optionally a subtask) with estimate + custom fields |
| [`create_issue_link`](#-create_issue_link) | Issues | Create a typed link between two issues (write; default `Blocks`) |
| [`list_jira_fields`](#-list_jira_fields) | Issues | Discover Jira field definitions incl. schema type (read-only) |
| [`list_field_options`](#-list_field_options) | Issues | List a select-type field's allowed values per project/issue-type |
| [`list_projects`](#-list_projects) | Issues | List Jira projects visible to the token owner |
| [`list_issue_types`](#-list_issue_types) | Issues | List the issue types a project offers |
| [`add_issue_comment`](#-add_issue_comment) | Issues | Add a comment to an existing issue |
| [`list_issue_transitions`](#-list_issue_transitions) | Issues | List the workflow transitions an issue currently offers (read-only) |
| [`transition_issue`](#-transition_issue) | Issues | Move an issue to another status — id or status-name, comment + screen fields (owner-confirmed) |
| [`update_issue`](#-update_issue) | Issues | Edit an existing issue's fields: duedate, description, custom fields (owner-confirmed) |
| [`list_issue_templates`](#-list_issue_templates) | Issues | List available task templates (builtin + user overrides) |
| [`create_issue_from_template`](#-create_issue_from_template) | Issues | Create a parent issue plus child subtasks from a task template (or attach children to an existing parent) |
| [`list_favorite_issues`](#-list_favorite_issues) | Issues | List favorite issues for the current user |
| [`list_issues_by_jql`](#-list_issues_by_jql) | Issues | Search issues by JQL query |
| [`get_current_user`](#-get_current_user) | Users | Get authenticated user info |
| [`search_users`](#-search_users) | Users | Search Jira users by name or email |
| [`list_user_tasks`](#-list_user_tasks) | Users | Get tasks assigned to a user |
| [`generate_weekly_report`](#-generate_weekly_report) | Reports | Generate a weekly report (`txt`/`md`/`json`) |
| [`generate_team_report`](#-generate_team_report) | Reports | Generate a team report for multiple users |
| [`generate_tasks_report`](#-generate_tasks_report) | Reports | Generate a tasks report grouped by status |
| [`week_status`](#-week_status) | Reports | Week status: hours by day, empty days, norm check (read-only) |
| [`report_gaps`](#-report_gaps) | Reports | Report coverage detector: weeks with worklogs vs report files (read-only) |
| [`list_report_templates`](#-list_report_templates) | Reports | List available report templates |
| [`preview_report_template`](#-preview_report_template) | Reports | Preview a template with sample data or real worklogs |
| [`health_check`](#-health_check) | Diagnostics | Server/config/connectivity status (presence-only, no secrets) |

---

## 📝 `list_worklogs`

List Tempo worklogs for a date range (or a single day). Only actually
tracked time is returned — planned time is excluded.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `date_from` | string | no | Start date (ISO `YYYY-MM-DD`). Defaults to today. |
| `date_to` | string | no | End date (ISO `YYYY-MM-DD`). Defaults to `date_from`. |
| `group_by` | string | no | Grouping of the output: `none` (default), `issue`, or `day`. Defaults to `none`. |
| `include_totals` | boolean | no | Append total tracked time to the output. Defaults to `false`. |

The default output (one line per worklog, no grouping, no totals) is
unchanged — the new options are strictly opt-in.

**Example call:**

```json
{
  "name": "list_worklogs",
  "arguments": {
    "date_from": "2026-06-16",
    "date_to": "2026-06-20",
    "group_by": "issue",
    "include_totals": true
  }
}
```

**Returns:** one line per worklog (default render, unchanged):

```text
Worklogs 2026-06-16 .. 2026-06-20 (5 entries):
- 2026-06-16 | PROJECT-100 | 1h 30m | id=12345 | Implemented login flow
- 2026-06-17 | PROJECT-101 | 2h | id=12346 | Code review
```

With `group_by` the lines are grouped — by issue:

```text
Worklogs 2026-06-16 .. 2026-06-20 (5 entries):
- PROJECT-100: 4h 30m (3 entries)
- PROJECT-101: 2h (2 entries)
Total: 6h 30m
```

or by day:

```text
Worklogs 2026-06-16 .. 2026-06-20 (5 entries):
- 2026-06-16: 3h (2 entries)
- 2026-06-17: 3h 30m (3 entries)
Total: 6h 30m
```

(`Total: …` appears only with `include_totals: true`.)

---

## 🔍 `get_worklog`

Get a single Tempo worklog by its Tempo internal ID.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `worklog_id` | string | yes | Tempo worklog ID |

**Example call:**

```json
{
  "name": "get_worklog",
  "arguments": { "worklog_id": "12345" }
}
```

**Returns:** a `Worklog <ID>:` header with indented label lines — time
spent, issue, comment and start date always; `Status`, `Project`, `Created`,
`Updated`, `Worker` and `Location` appear when the payload carries them.
Tempo work attributes print as `Name (_Internal_Name_): value` — the
underscore-wrapped write key sits right next to the display name (issue #56):

```text
Worklog 12345:
  Time spent: 1h 30m (5400s)
  Issue: PROJECT-100 — Implement login flow
  Comment: Implemented login flow
  Started: 2026-06-16
  Attributes:
    Attribute A (_Attribute A_): Ops
```

---

## ⏱️ `create_worklog`

Track (log) time on a Jira issue via Tempo. The worklog is attributed to
the token owner unless `author_account_id` is given.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `issue_key` | string | yes | Jira issue key (e.g. `PROJECT-100`) |
| `time_spent` | string | yes | Human duration: `1h 30m`, `2h`, `45m`, `1d 2h` |
| `comment` | string | no | Optional worklog comment |
| `date_started` | string | no | Date in `YYYY-MM-DD` format (e.g. `2026-06-19`). Full ISO datetimes are also accepted and normalized to a date. Defaults to today. |
| `author_account_id` | string | no | Optional Tempo worker key. Defaults to token owner. |
| `attributes` | object | no | Optional Tempo work attributes (e.g. `{"_Attribute A_": "Ops", "_Attribute B_": "Remote"}`). **Required on some installations** — if you get `VALIDATION_FAILED`, provide them. Keys are the internal underscore-wrapped names, NOT display names — discover keys and legal values with [`list_work_attributes`](#-list_work_attributes) (issue #56). |

> 💡 **Tip:** Duration units: `w` (week = 5d), `d` (day = 8h), `h` (hour), `m` (minute).

**Example call:**

```json
{
  "name": "create_worklog",
  "arguments": {
    "issue_key": "PROJECT-100",
    "time_spent": "1h 30m",
    "comment": "Implemented login flow",
    "date_started": "2026-06-19",
    "attributes": { "_Attribute A_": "Ops", "_Attribute B_": "Remote" }
  }
}
```

**Returns:** the confirmation line plus the full worklog details:

```text
Tracked 1h 30m on PROJECT-100 at 2026-06-19. Worklog ID: 12345. Comment: Implemented login flow
---
Worklog details:
Worklog 12345:
  Time spent: 1h 30m (5400s)
  Issue: PROJECT-100 — Implemented login flow
  Comment: Implemented login flow
  Started: 2026-06-19
  Attributes:
    Attribute A (_Attribute A_): Ops
    Attribute B (_Attribute B_): Remote
```

---

## ⏱️ `create_worklogs`

Track (log) time **in batch**: up to 20 worklogs in a single call. Each
entry is created via Tempo, same semantics as
[`create_worklog`](#-create_worklog) — entries are attributed to the token
owner.

> ⚠️ **Write operation — not idempotent.** A successful call creates real
> worklogs in Tempo. Re-running the same call creates **duplicate entries** —
> there is no upsert and no auto-retry. The decision to (re)run belongs to
> the agent/user: verify the target week first (e.g. with
> [`list_worklogs`](#-list_worklogs)) and confirm before writing.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `entries` | array<object> | yes | 1–20 entries. Each entry: `issue_key` (string, required — e.g. `PROJECT-100`), `time_spent` (string, required — e.g. `1h 30m`), `comment` (string, optional), `date_started` (string, optional — `YYYY-MM-DD`, defaults to today), `attributes` (object, optional — Tempo work attributes, see below). |

> 🔑 **Attribute keys (issue #56).** On installations with **required Tempo
> work attributes**, every entry must carry them — otherwise the API rejects
> the write. Keys are the **internal attribute names wrapped in underscores**
> (`_Specialization_`, `_FormatOfWork_`), not the display names: the accepted
> keys and their legal values come from
> [`list_work_attributes`](#-list_work_attributes), and `get_worklog` prints
> an attribute as `Name (_Internal_Name_)`.

**Semantics:**

- **Cap:** at most 20 entries per call. A larger batch is rejected outright —
  split it into several calls.
- **Validate-then-write:** *all* entries are validated (issue key format,
  duration parsing, entry count, attributes shape) **before the first
  write**. Any invalid entry fails the whole call and **nothing is written** —
  no partial batch from malformed input.
- **Per-entry results:** entries that pass validation are written one by one;
  the response reports `ok`/`error` per entry. If one entry fails at the API
  level (e.g. Tempo rejects it), the remaining entries **continue** — there
  are no auto-retries, a failed entry stays unwritten.
- **Required-attribute hint:** when failures look like missing required
  attributes, the response appends the exact keys and allowed values —
  retry **only the failed entries** (the OK ones are already written).

**Example call:**

```json
{
  "name": "create_worklogs",
  "arguments": {
    "entries": [
      {
        "issue_key": "PROJECT-100",
        "time_spent": "1h 30m",
        "comment": "Implemented login flow",
        "date_started": "2026-06-19",
        "attributes": {"_Attribute A_": "Ops", "_Attribute B_": "Remote"}
      },
      {
        "issue_key": "PROJECT-101",
        "time_spent": "45m",
        "comment": "Code review"
      }
    ]
  }
}
```

**Returns:** one line per entry plus a summary:

```text
Batch result: 2 recorded, 0 failed (of 2 entries).
- [1] OK PROJECT-100 — 1h 30m on 2026-06-19 — Worklog ID: 12345
- [2] OK PROJECT-101 — 45m on 2026-06-19 — Worklog ID: 12346
```

On a per-entry API failure (the rest continue):

```text
Batch result: 2 recorded, 1 failed (of 3 entries).
- [1] OK PROJECT-100 — 1h 30m on 2026-06-19 — Worklog ID: 12345
- [2] FAILED PROJECT-102 — 1h on 2026-06-19 — Jira/Tempo API error: ...
- [3] OK PROJECT-103 — 2h on 2026-06-19 — Worklog ID: 12347
```

---

## 🗑️ `delete_worklog`

Delete a Tempo worklog by its ID. Use for undo/correction of mis-tracked
time. **Destructive** — in the JTM agent flow it runs only after the owner
confirmed the exact entry (id, issue, date, duration) in the conversation;
prefer [`update_worklog`](#-update_worklog) when the entry only needs
correcting.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `worklog_id` | string | yes | Tempo worklog ID to delete |

**Example call:**

```json
{
  "name": "delete_worklog",
  "arguments": { "worklog_id": "12345" }
}
```

**Returns:**

```text
Deleted worklog 12345.
```

---

## ✏️ `update_worklog`

Correct an existing Tempo worklog **without deleting it** (issue #56):
change time, comment, date and/or attributes. Partial update — only the
fields you pass change. This is what makes time **redistribution within a
fixed daily budget** possible (e.g. move 1h from one issue to another for
the same day) without touching the UI.

> ⚠️ **Write operation, owner-confirmed.** Show the before/after table and
> get confirmation before calling. The **worker and the issue cannot be
> moved** — Tempo rejects that; to re-assign time to a *different* issue,
> update the existing entry to the new duration (or delete it after
> confirmation) and create the counterpart with
> [`create_worklog`](#-create_worklog). When splitting or moving time,
> always apply the shrink to the source entry FIRST and only after it
> succeeds create the counterpart entry. If the counterpart fails, the day
> ends under-booked and is recoverable; the reverse order leaves the day
> over-booked — the exact #56 item-4 defect this ordering prevents.
> `update_worklog` writes absolute values, not deltas: a failed or
> ambiguous update is safe to re-issue with the same values once the current
> state is confirmed. This contrasts with batched worklog creation, which
> must never be blindly retried.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `worklog_id` | string | yes | Tempo worklog ID to update |
| `time_spent` | string | no | New total duration (`1h 30m`, `2h`, `45m`); must be positive |
| `comment` | string | no | New comment (empty string clears it) |
| `date_started` | string | no | New date — `YYYY-MM-DD` or full ISO datetime |
| `attributes` | object | no | Replacement attributes, internal `_Name_` keys (see `list_work_attributes`) |

At least one of the optional fields must be provided — an empty change set
is rejected before any network call.

**Example call:**

```json
{
  "name": "update_worklog",
  "arguments": { "worklog_id": "12345", "time_spent": "1h" }
}
```

**Returns:**

```text
Updated worklog 12345: time → 1h
---
Worklog details:
Worklog 12345:
  Time spent: 1h (3600s)
  Issue: PROJECT-100 — Implement login flow
  Comment: Implemented login flow
  Started: 2026-06-16
  Attributes:
    Attribute A (_Attribute A_): Ops
```

---

## 🧾 `list_work_attributes`

Discover the Tempo **work attributes** of the connected instance
(read-only, issue #56): the exact keys to pass in `attributes` of
`create_worklog` / `create_worklogs` / `update_worklog`, whether each is
required, its type, and the allowed values for fixed-list attributes. Call
it **before writing worklogs on an unfamiliar instance**.

**Parameters:** none.

**Returns:** one line per attribute, capped at 200 entries with a
truncation notice (the header keeps the true total); inline allowed
values are capped at 20 per attribute with a trailing ellipsis:

```text
Tempo work attributes (2):
- _Attribute A_ — Attribute A [STATIC_LIST, required] values: [Ops, Support]
- _Attribute B_ — Attribute B [STATIC_LIST, optional] values: [Office, Remote]
Pass the listed keys verbatim in create_worklog / create_worklogs / update_worklog 'attributes' (they already carry the internal underscore form).
```

When the endpoint is unavailable or no attributes are configured, the
response says worklogs here do not need an `attributes` value.

---

## 📋 `get_issue`

Get Jira issue metadata: summary, description, status, project, priority,
assignee, due date, issue type, components, and — since issue #56 —
`Created:` / `Updated:` dates. An `Estimate:` line
(`timetracking.originalEstimate`) renders whenever the issue carries one,
in both modes. With `include_custom_fields=true` the request drops the
fields filter (Jira returns every field) and the response gains a
`Custom fields:` section with the issue's non-empty `customfield_*` values
— the discovery surface for `extra_fields` keys.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `issue_key` | string | yes | Jira issue key (e.g. `PROJECT-100`) |
| `include_custom_fields` | boolean | no | Also return custom fields (`customfield_*`). Defaults to `false` (compact fixed-field output). |

**Example call:**

```json
{
  "name": "get_issue",
  "arguments": { "issue_key": "PROJECT-100", "include_custom_fields": true }
}
```

**Returns:**

```text
PROJECT-100: Implement login flow
Status: In Progress
Project: Web Platform
Priority: High
Assignee: John Doe
Due date: 2026-06-20
Issue type: Task
Created: 2026-06-01
Updated: 2026-06-18
Components: Backend, API
Description: Login fails for LDAP users after session timeout.
Estimate: 32h
Custom fields:
  customfield_XXXXX: L (32 hours)
  customfield_YYYYY: Example Service (portal, example.com)
```

The `Created:` / `Updated:` / `Estimate:` lines render whenever Jira
returns those fields (the compact request includes them since issue #56);
empty custom-field values
(`None`, `""`, `[]`, `{}`) are omitted. Dict values unwrap to their `value`
or `name` entry (the shapes Jira uses for select-type custom fields);
anything else renders as compact JSON.

---

## 🆕 `create_issue`

Create a new Jira issue in a project. Optionally set an issue type, a
parent issue key (for subtasks or epic links), a time-tracking estimate,
and raw custom-field values. Maps to `POST /rest/api/2/issue`.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `project_key` | string | yes | Target project key (e.g. `DEVOPS`). |
| `summary` | string | yes | Issue summary (title). Non-empty. |
| `description` | string | no | Issue description. Defaults to empty. |
| `issuetype` | string | no | Issue type name (e.g. `Task`, `Sub-task`). Defaults to `Task`. |
| `parent_key` | string | no | Parent issue key (e.g. `DEVOPS-100`) for subtasks or epic links. When set, the `parent` field is included in the create payload. |
| `estimate_hours` | number | no | Positive time estimate in hours for the issue's `timetracking.originalEstimate` (`4` → `4h`, `1.5` → `90m`). Rejected client-side unless it is a real number (no bools), finite, > 0, at least one minute (`hours × 60 ≥ 1`) and at most 1,000,000 hours. |
| `extra_fields` | object | no | Raw custom-fields merged into the payload `fields` last (last-wins over the base keys). Keys are Jira field ids matching `^[a-zA-Z][a-zA-Z0-9_.]*$` (e.g. `customfield_XXXXX`); values are scalars or flat dicts of scalars (`{"value": ...}` / `{"name": ...}`). The identity keys `project` / `issuetype` / `parent` are rejected — use the dedicated parameters (content keys such as `summary` stay overridable). Discover ids with [`list_jira_fields`](#-list_jira_fields). |

**Example call:**

```json
{
  "name": "create_issue",
  "arguments": {
    "project_key": "DEVOPS",
    "summary": "Fix flaky integration test suite",
    "description": "The suite fails randomly on CI.",
    "issuetype": "Task",
    "estimate_hours": 16,
    "extra_fields": { "customfield_XXXXX": { "value": "M (16 hours)" } }
  }
}
```

**Returns:**

```text
Created Task DEVOPS-200 in DEVOPS. Estimate: 16h.
Issue ID: 10001
```

With `parent_key`:

```text
Created Sub-task DEVOPS-201 in DEVOPS (parent DEVOPS-100).
Issue ID: 10002
```

---

## 🔗 `create_issue_link`

Create a typed link between two existing issues. Maps to
`POST /rest/api/2/issueLink`. Direction matters for `Blocks` (the default
link type): the **outward** issue is the blocking side («blocks …»), the
**inward** issue is the blocked side («is blocked by …»).

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `link_type` | string | no | Link type name exactly as configured in Jira. Defaults to `Blocks`. |
| `inward_issue_key` | string | yes | INWARD side of the link. For `Blocks`: the blocked issue (e.g. the parent). |
| `outward_issue_key` | string | yes | OUTWARD side of the link. For `Blocks`: the blocking issue (e.g. the child subtask). |

Both keys are validated as Jira issue keys and uppercased (same
normalization as `parent_key`).

**Example call:**

```json
{
  "name": "create_issue_link",
  "arguments": {
    "inward_issue_key": "DEVOPS-100",
    "outward_issue_key": "DEVOPS-201"
  }
}
```

**Returns:**

```text
Created Blocks link: DEVOPS-201 blocks DEVOPS-100.
```

Jira answers 201 with an empty body, so a successful link returns no link id
in the response text. The write is NOT retried and NOT rolled back.

---

## 🧾 `list_jira_fields`

List Jira field definitions (read-only discovery). Maps to
`GET /rest/api/2/field`. Returns `<id> — <name> [type=<schema>]` lines
sorted by name — the discovery surface for `extra_fields` keys before
creating issues. Since issue #56 every line carries the field's schema
type; option-bearing fields (`type=option`, or `type=array<option>` for
multi-selects) get their allowed values from
[`list_field_options`](#-list_field_options).

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `custom_only` | boolean | no | Only custom fields (`customfield_*`). Defaults to `true`. With `false`, system fields appear too, marked `[system]`. |
| `search` | string | no | Optional case-insensitive substring filter on the field id or name (e.g. `Complexity` or `customfield_101`). Applied BEFORE the sort and the 400-line cap, so a target past the cap is still found. |

**Example call:**

```json
{
  "name": "list_jira_fields",
  "arguments": { "custom_only": true, "search": "Complexity" }
}
```

**Returns:**

```text
Jira fields (1):
- customfield_XXXXX — Complexity [type=option]
```

Without `search` the output covers every matching field and is capped at
400 lines with an explicit truncation notice.

---

## 🧾 `list_field_options`

List the **allowed values** of one field for one project/issue-type
(read-only, issue #56). Maps to
`GET /rest/api/2/issue/create-meta?projects=…&issuetypes=…` — the same
`allowedValues` `create_issue(extra_fields=…)` accepts, so classification
fields (complexity buckets, service classifiers) can be pinned **from
data** instead of UI screenshots.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `field_id` | string | yes | Jira field id (e.g. `customfield_XXXXX`). |
| `project_key` | string | yes | Project key whose create screen defines the options (case-insensitive). |
| `issue_type` | string | yes | Issue type name as listed by `list_issue_types` (e.g. `Task`). |

**Returns:** one line per allowed value, capped at 200 entries with a
truncation notice (the header keeps the true total):

```text
Options for customfield_XXXXX (PROJECT/Task) — 4 value(s):
- S (2 hours) (id=10001)
- M (8 hours) (id=10002)
- L (14 hours) (id=10003)
- XL (80 hours) (id=10004)
```

An empty option list explains the likely causes (wrong field kind — check
the `[type=…]` line in `list_jira_fields` — or the field is absent from
that create screen).

---

## 📦 `list_projects`

List the Jira projects visible to the token owner (read-only, issue #56).
Maps to `GET /rest/api/2/project`. Verify a project key **before**
`create_issue` or a project-scoped JQL — a wrong key otherwise only
surfaces as an indirect JQL `400`.

**Parameters:** none.

**Returns:** `- KEY: Name (projectTypeKey)` lines sorted by key, capped at
200 entries with a truncation notice.

---

## 🏷️ `list_issue_types`

List the issue types one project offers (read-only, issue #56). Maps to
`GET /rest/api/2/project/{key}/statuses`, deduplicated.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `project_key` | string | yes | Project key (e.g. `PROJECT`). |

**Returns:** `- Name (id=N)` lines, capped at 200 entries with a truncation
notice (the header keeps the true total); an unknown project key surfaces as
the Jira `404` error message.

---

## 💬 `add_issue_comment`

Add a comment to an existing Jira issue. Maps to
`POST /rest/api/2/issue/{key}/comment`.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `issue_key` | string | yes | Jira issue key (e.g. `DEVOPS-100`) |
| `comment` | string | yes | Comment text. Non-empty. |

**Example call:**

```json
{
  "name": "add_issue_comment",
  "arguments": {
    "issue_key": "DEVOPS-100",
    "comment": "Root cause found: stale cache in the auth layer."
  }
}
```

**Returns:**

```text
Added comment 10500 to DEVOPS-100.
```

---

## 🔄 `list_issue_transitions`

List the workflow transitions an issue **currently** offers (read-only,
issue #63). Maps to `GET /rest/api/2/issue/{key}/transitions`. This is the
discovery step for `transition_issue` — transition ids and status names are
per-workflow, never guess them.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `issue_key` | string | yes | Jira issue key (e.g. `DEVOPS-100`) |

**Returns:** `- id=N — <transition> → <status> [<category>]` lines, capped
at 200 entries with a truncation notice (the header keeps the true total),
plus a footer pointing at `transition_issue`:

```text
Transitions for DEVOPS-100 (3):
- id=11 — Start Progress → In Progress [In Progress]
- id=21 — Stop Progress → To Do [To Do]
- id=41 — Close Issue → Done [Done]
Execute one with transition_issue(issue_key, transition_id=<id> or status_name=<target>); add 'fields' when the transition carries a screen (e.g. resolution for a dated close).
```

An issue with no offered transitions (final status, or no exit visible to
this user) renders an explicit empty-state line, not an error.

---

## 🔄 `transition_issue`

Move a Jira issue to another workflow status — this is how issues get
started, resolved and **closed** (issue #63). Maps to
`POST /rest/api/2/issue/{key}/transitions`.

> ⚠️ **Write operation, owner-confirmed.** Only call after the owner has
> confirmed the exact issue and target status in this conversation (same
> policy class as `create_worklog`). Discover the options with
> [`list_issue_transitions`](#-list_issue_transitions) first — do not guess
> ids or names.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `issue_key` | string | yes | Jira issue key (e.g. `DEVOPS-100`) |
| `transition_id` | string | no | Exact transition id from `list_issue_transitions`; wins when both selectors are given |
| `status_name` | string | no | Target status or transition name, matched case-insensitively against the discovered list |
| `comment` | string | no | Comment posted on the issue **after** the transition succeeds (chained through the regular comment call — not atomic) |
| `fields` | object | no | Transition screen fields at the top level of the payload (e.g. `resolution`, `resolutiondate`) — same value shapes as `create_issue` `extra_fields` |

At least one of `transition_id` / `status_name` is required. Resolution by
`status_name` is fail-loud: an unknown name errors with the available list,
an ambiguous name errors with the matching candidates **and their ids**
(both lists capped at 20 entries with a truncation tail) — nothing is
written until exactly one transition is identified.

**Example call:**

```json
{
  "name": "transition_issue",
  "arguments": {
    "issue_key": "DEVOPS-100",
    "status_name": "Done",
    "comment": "executed",
    "fields": { "resolution": { "name": "Done" }, "resolutiondate": "2026-12-30" }
  }
}
```

The `comment` is intentionally **not** shipped in the transition body: the
Jira DC `update.comment.body` shape is unverified on the live instance, so
the server chains the proven `add_issue_comment` call after the successful
transition instead. The split is honest in the echo — a failed comment
never rewrites or rolls back the transition outcome, the response names both
facts separately.

**Returns:** the executed transition echoed with a best-effort status
read-back; when Jira rejects the write (a required screen field missing),
the response carries Jira's `errorMessages`/`errors` lines (secret-masked)
instead of an opaque retry-loop error:

```text
Transitioned DEVOPS-100: Close Issue → Done (id=41). Comment attached: executed. Screen fields: resolution, resolutiondate.
Status now: Done
```

---

## ✏️ `update_issue`

Edit fields of an existing Jira issue (issue #64): `duedate`,
`description`, custom fields — everything the issue edit accepts as a raw
mapping. Maps to `PUT /rest/api/2/issue/{key}` with
`{"fields": {...}}`.

> ⚠️ **Write operation, owner-confirmed.** Only call after the owner has
> confirmed the exact issue and field changes in this conversation (same
> policy class as `create_worklog`).

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `issue_key` | string | yes | Jira issue key (e.g. `DEVOPS-100`) |
| `fields` | object | yes | Non-empty mapping of Jira field id → new value. Keys match `^[a-zA-Z][a-zA-Z0-9_.]*$`; values are scalars or flat dicts of scalars (`{"value": ...}` for selects). Discover ids with `list_jira_fields`. |

Validation mirrors `create_issue` `extra_fields`: the identity keys
`project` / `issuetype` / `parent` are rejected (an issue's project, type
and parent are not editable), an empty mapping is rejected before any
network call. **Workflow fields are not edited here** — `status` /
`resolution` changes go through [`transition_issue`](#-transition_issue)
(the transition screen is where Jira sets them); if the payload carries
such keys, the response appends that guidance note.

**Example call:**

```json
{
  "name": "update_issue",
  "arguments": {
    "issue_key": "DEVOPS-100",
    "fields": { "duedate": "2027-01-15", "customfield_XXXXX": { "value": "M" } }
  }
}
```

**Returns:**

```text
Updated DEVOPS-100: customfield_XXXXX, duedate.
```

A Jira rejection (`400`/`422`) renders the instance's
`errorMessages`/`errors` lines (secret-masked, capped at 20 per section)
so the caller can fix the payload instead of retrying blindly.

---

## 🧩 `list_issue_templates`

List available task templates (builtin + user overrides from
`JTM_TEMPLATES_DIR`). Each entry carries the template name, the parent
title pattern, the child subtask count, and the parent/child issue types.

**Parameters:** none.

**Example call:**

```json
{
  "name": "list_issue_templates",
  "arguments": {}
}
```

**Returns:**

```text
Task templates (1):
- stand-preparation: title='{{ summary }}', children=15, parent_issuetype=Task, child_issuetype=Sub-task
```

See [task-templates.md](task-templates.md) for the template file format.

---

## 🧩 `create_issue_from_template`

Create a parent Jira issue plus its child subtasks from a task template.
The parent is created first; children are created **sequentially** in
template order, each linked to the parent when the template's
`child_link_type` is non-empty (the schema default is empty — no links; the
shipped `stand-preparation` template sets `Blocks`: child blocks parent).
On the first child failure, creation **stops** and the report lists what
was created so far — earlier children are NOT rolled back. A parent
failure aborts the whole call before any child is attempted. With
`parent_key` the children attach to an EXISTING parent and no parent issue
is created; the children are created in `project_key` (not in the parent's
project — a mismatch fails the first child with a Jira 400); parent-side
fields (template `fields` and `extra_fields`) are
then merged onto EVERY child (child fields and `extra_fields` win on
conflict) — the parent already exists and is not updated
(the report states this explicitly whenever such fields are present). A
child created without a Jira key is reported as
`+ ? «<summary>» (created, key missing (id=…) — not linked)` and is not
linked.

Template titles, descriptions, and tags are jinja2-rendered with the
call arguments (see [task-templates.md](task-templates.md)). Template
`fields` blocks (parent and children) are raw custom-field passthrough —
their values are never jinja2-rendered. Children carry the template's
`estimate_hours` as their time-tracking estimate.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `template` | string | yes | Task template name (e.g. `stand-preparation`). |
| `project_key` | string | yes | Target project key (e.g. `DEVOPS`). |
| `summary` | string | yes | The user's task description — rendered into the parent title (`{{ summary }}`) and available to child descriptions. |
| `description` | string | no | Optional extra context — available to template descriptions as `{{ user_description }}`. |
| `parent_key` | string | no | Existing parent issue key (e.g. `DEVOPS-100`). When set, children attach to it and the parent is NOT created. |
| `link_children` | boolean | no | Link each created child to the parent with the template's `child_link_type` (no-op when the template's `child_link_type` is empty — the schema default). Defaults to `true`. A failed link is reported as `! link failed` and never stops child creation. |
| `extra_fields` | object | no | Raw custom-fields merged OVER the template's own fields for the parent AND every child (last-wins). In attach mode (`parent_key` set) they are merged onto every child together with the template parent fields; in create mode the template parent fields stay on the parent — they are NOT copied onto the children. Same key/value contract as [`create_issue`](#-create_issue) `extra_fields` (identity keys rejected). |

**Example call:**

```json
{
  "name": "create_issue_from_template",
  "arguments": {
    "template": "stand-preparation",
    "project_key": "DEVOPS",
    "summary": "Новый стенд ландшафта",
    "description": "пилотный стенд"
  }
}
```

**Returns:**

```text
Created parent Task DEVOPS-200.
Created children (15/15):
  + DEVOPS-201 (32h, created)
  + DEVOPS-202 (16h, created)
  ...
All children created successfully.
```

Attaching to an existing parent (with parent-side fields present, the
attach note renders):

```text
Attaching children to existing parent DEVOPS-100.
(attach mode: parent-side fields applied to children only — the parent already exists and is not updated)
Created children (15/15):
  + DEVOPS-201 (32h, created)
  ...
All children created successfully.
```

A child created but returned without a key (defensive reporting, not linked):

```text
  + ? «Second child» (created, key missing (id=10042) — not linked)
```

On a child failure:

```text
Created parent Task DEVOPS-200.
Created children (2/15):
  + DEVOPS-201 (created)
  + DEVOPS-202 (created)
  x Run the deployment pipeline (failed: Jira/Tempo API error: API error 400 from ...)
Creation stopped at the first failure — earlier children were created and are NOT rolled back.
```

On a link failure (children keep creating):

```text
Created parent Task DEVOPS-200.
Created children (2/2):
  + DEVOPS-201 (created)
  ! link failed: Jira/Tempo API error: API error 400 ... (link type not found)
  + DEVOPS-202 (created)
  ! link failed: ...
All children created, but some links failed — see '! link failed' lines above; child creation was not stopped.
```

---

## ⭐ `list_favorite_issues`

List favorite issues for the current Jira user. Returns keys and summaries.

**Parameters:** none.

**Example call:**

```json
{
  "name": "list_favorite_issues",
  "arguments": {}
}
```

**Returns:**

```text
Favorite issues (3):
- PROJECT-100: Implement login flow
- PROJECT-101: Code review process
- PROJECT-102: Fix CI pipeline
```

---

## 📝 `generate_weekly_report`

Generate a weekly work report from Tempo worklogs and save it as a file.
Groups worklogs by issue, maps known issues to stable sections, and writes
`<prefix>_<YYYY-MM-DD>_<YYYY-MM-DD>.<fmt>` to the configured output
directory. Since v0.3.0 the `format` parameter selects output: `txt`
(default), `md` (Markdown), or `json` (structured JSON).

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `target_date` | string | no | Any date within the target week (ISO `YYYY-MM-DD`). Defaults to today. |
| `output_dir` | string | no | Output directory. Defaults to `REPORT_OUTPUT_DIR` env or `~/.mcp/jira-tempo-mcp/reports/`. Must be inside the allowed root. |
| `template` | string | no | Template name (e.g. `default`, `weekly_summary`). Defaults to `REPORT_TEMPLATE` env or `default`. Use `list_report_templates` to see available templates. Only used when `format='txt'`. |
| `format` | string | no | Output format: `txt` (plain text, default), `md` (Markdown), `json` (structured JSON). File extension matches the format. |
| `username` | string | no | Optional Jira username to generate the report for (instead of the configured `JIRA_USER`). If provided, worklogs are filtered to this user. |
| `include_dropped` | boolean | no | Include worklog lines dropped by the section-mapping engine in the tool response: `txt` appends a `Dropped lines (N)` section, `json` adds a `dropped` field, `md` renders `Dropped lines (0)` — a structural constant (drop details are only available in the `txt`/`json` channels). Logs carry the counter `Dropped %d lines` only, never the dropped content. Defaults to `false`; the default render is unchanged. |

> 🛡️ **Strict arguments.** Generator tools (`generate_weekly_report`,
> `generate_team_report`, `generate_tasks_report`) reject unknown parameters
> with an explicit `Unknown parameter(s): '<name>'. Valid parameters for
> this tool: ...` error that lists the valid parameter names — typos are no
> longer silently ignored.

**Example call:**

```json
{
  "name": "generate_weekly_report",
  "arguments": { "target_date": "2026-06-19", "format": "md" }
}
```

**Returns:**

```text
Weekly report generated: /home/user/.mcp/jira-tempo-mcp/reports/jdoe_2026-06-15_2026-06-19.md
Reports directory: /home/user/.mcp/jira-tempo-mcp/reports
```

> 💡 **Tip:** See [reports.md](reports.md) for report customization (section mapping,
> stable order, non-issue sections).

---

## 👥 `generate_team_report`

Generate a team work report from Tempo worklogs for multiple Jira users.
Fetches worklogs per user with bounded concurrency (rate-limit safe), renders
per-user sections plus an aggregate summary, and writes
`team_<YYYY-MM-DD>_<YYYY-MM-DD>_<users_hash>.<fmt>` to the configured output
directory. Since v0.3.0 the `format` parameter selects output: `txt`
(default), `md` (Markdown), or `json`.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `users` | array<string> | no | Jira usernames to include. If not provided, uses `REPORT_TEAM_USERS` env var or the current user. |
| `date_from` | string | no | Start date (ISO `YYYY-MM-DD`). Defaults to Monday of the current week. |
| `date_to` | string | no | End date (ISO `YYYY-MM-DD`). Defaults to Friday of the current week. |
| `section_map` | object | no | Optional override for `REPORT_SECTION_MAP` (issue key → section title) |
| `template` | string | no | Template name. Defaults to `team_report`. Only used when `format='txt'`. |
| `output_dir` | string | no | Output directory. Defaults to `REPORT_TEAM_OUTPUT_DIR` or `REPORT_OUTPUT_DIR`. Must be inside the allowed root. |
| `format` | string | no | Output format: `txt` (plain text, default), `md` (Markdown), `json` (structured JSON). File extension matches the format. |
| `include_dropped` | boolean | no | Same contract as in [`generate_weekly_report`](#-generate_weekly_report): `txt` — `Dropped lines (N)` section, `json` — `dropped` field, `md` — structural `Dropped lines (0)`. Defaults to `false`. |

> 🛡️ **Rate-limiting:** concurrent Tempo requests are bounded by
> `TEMPO_MAX_CONCURRENT_REQUESTS` (default 3). A configurable delay
> (`TEMPO_REQUEST_DELAY_MS`, default 100 ms) is inserted between batches.
> On HTTP 429 the client retries with exponential backoff up to
> `TEMPO_MAX_RETRIES` (default 3) times.

**Example call:**

```json
{
  "name": "generate_team_report",
  "arguments": {
    "users": ["alice", "bob", "carol"],
    "date_from": "2026-06-15",
    "date_to": "2026-06-19",
    "format": "md"
  }
}
```

**Returns:**

```text
Team report written: /home/user/.mcp/jira-tempo-mcp/reports/team_2026-06-15_2026-06-19_a1b2c3.md
Grand total: 24h across 3 users.
```

---

## 📊 `generate_tasks_report`

Generate a report of user tasks grouped by status and save it as a file.
For a single user: all tasks with full details (summary, due date,
priority, comments). For multiple users: only active tasks (status category
"In Progress"), grouped by user then status. Since v0.3.0 the `format`
parameter selects output: `md` (Markdown, default), `txt`, or `json`.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `users` | array<string> | no | Jira usernames to include. If not provided, uses `REPORT_TEAM_USERS` env var or the current user. |
| `active_only` | boolean | no | Only include active tasks. Forced `true` for multiple users. Defaults to `false`. |
| `output_dir` | string | no | Output directory. Defaults to `REPORT_OUTPUT_DIR` env or `~/.mcp/jira-tempo-mcp/reports/`. Must be inside the allowed root. |
| `format` | string | no | Output format: `md` (Markdown, default), `txt` (plain text), `json` (structured JSON). File extension matches the format. |

**Example call:**

```json
{
  "name": "generate_tasks_report",
  "arguments": { "users": ["jdoe"], "format": "md" }
}
```

**Returns:**

```text
Tasks report generated: /home/user/.mcp/jira-tempo-mcp/reports/tasks_jdoe_2026-06-19.md (6 tasks, fmt=md)
```

---

## 📈 `week_status`

Read-only week status for a user: hours tracked per day, days without
entries, and the tracked sum against the expected norm. Complements the
Friday report ritual — run it before sending the weekly report to catch
under-tracked days.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `username` | string | no | Jira username (e.g. `jdoe`). Defaults to `JIRA_USER`. |
| `target_date` | string | no | Any date within the target week (ISO `YYYY-MM-DD`). Defaults to today. |
| `expected_hours` | integer | no | Expected weekly norm, in hours. Defaults to `40`. |

**Semantics:**

- The data window is Mon–Sun; entries on Sat/Sun are counted in the totals
  but flagged as **outside the render window** (the weekly report renders
  Mon–Fri only).
- Working days are Mon–Fri; the norm is a call parameter (`expected_hours`,
  default `40`) — not a server constant.
- A working day with more than 8 tracked hours is flagged as overtime.
- Read-only: the tool never writes files and never calls write APIs.

**Example call:**

```json
{
  "name": "week_status",
  "arguments": { "username": "jdoe", "target_date": "2026-10-28" }
}
```

**Returns:**

```text
Week status for jdoe (2026-10-26 .. 2026-11-01):
- Mon 2026-10-26: 8h
- Tue 2026-10-27: 8h 30m (over 8h)
- Wed 2026-10-28: 7h
- Thu 2026-10-29: 8h
- Fri 2026-10-30: 8h
- Sat 2026-10-31: 0h
- Sun 2026-11-01: 0h
Total tracked: 39h 30m of 40h expected (short by 30m)
Days without entries (Mon-Fri): none
```

---

## 🔍 `report_gaps`

Read-only **report coverage detector**: compares the weeks that have
worklogs against the report files on disk. For every week with tracked time
since `since`, it reports whether a report file
`*_<monday>_<friday>.*` exists for that week (and the tracked hours) —
so you can see at a glance which weeks still need a report to be generated.

Report files are looked up in the **root of `REPORT_OUTPUT_DIR`**
(fallback `~/.mcp/jira-tempo-mcp/reports/`), scanned **recursively** — files
anywhere in the tree count, including the org reports tree layout
(`<root>/<year>/<month>/weekly/`). See
[configuration.md](configuration.md#-report-coverage-scanning-report_gaps).

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `username` | string | no | Jira username to check coverage for. Defaults to the configured `JIRA_USER`. |
| `since` | string | no | Start date (ISO `YYYY-MM-DD`). Defaults to the beginning of the current year. The scan depth is capped at 26 weeks back. |

**Semantics:**

- Only weeks that actually have worklogs are listed — empty weeks are not
  gaps.
- `covered` means at least one file matching `*_<monday>_<friday>.*` exists
  for that week; `missing` means the week has tracked time but no report
  file.
- Read-only: the tool never writes files and never calls write APIs.

**Example call:**

```json
{
  "name": "report_gaps",
  "arguments": { "username": "jdoe", "since": "2026-09-01" }
}
```

**Returns:**

```text
Report coverage for jdoe since 2026-09-01 (weeks with worklogs):
- 2026-09-07 .. 2026-09-11: 32h — missing (no report file)
- 2026-09-14 .. 2026-09-18: 40h — covered (jdoe_2026-09-14_2026-09-18.md)
- 2026-09-21 .. 2026-09-25: 38h 30m — covered (jdoe_2026-09-21_2026-09-25.txt)
Coverage: 2 covered, 1 missing of 3 weeks with worklogs.
```

---

## 🎨 `list_report_templates`

List available report templates (builtin + custom). Returns each template's
name, provenance kind (`builtin` or `custom`), engine (`Jinja2` or `Python`),
and description. Custom templates are discovered from `REPORT_TEMPLATE_DIR`.

**Parameters:** none.

**Example call:**

```json
{
  "name": "list_report_templates",
  "arguments": {}
}
```

**Returns:**

```text
Report templates (4):
- default (builtin, Python): Canonical weekly report — [Author] Отчет работы за неделю, Mon–Fri, issue-grouped with stable sections
- my_custom (custom, Jinja2): My custom Jinja2 template
- team_report (builtin, Python): Team report: per-user sections with issue breakdown plus an aggregate summary (per-user totals, grand total, top 5 issues).
- weekly_summary (builtin, Python): Compact weekly summary: total hours, top 5 issues by time, no per-issue detail lines.
```

> 💡 **Tip:** See [reports.md#custom-templates](reports.md#-custom-templates) for how to
> add custom templates.

---

## 👁️ `preview_report_template`

Preview a report template rendered without writing a file — with built-in
**mock** worklogs (default) or with **real** Tempo worklogs for a target
week (`live=true`). Useful for exploring templates before generating a
report and as the mandatory pre-check before any manual report fallback.

> 🆕 **New in v0.4.0** (mock mode); the `live` and `target_date` parameters
> extend the same tool — no new execution surface: custom `.py` templates
> already run in-process, gated by `REPORT_TEMPLATE_ALLOW_PY` (default
> `false`) — see [templates.md](templates.md#-security-opt-in-only).

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `template_name` | string | yes | Template name (use `list_report_templates` to see available names) |
| `sample_data` | string | no | Mock profile (used when `live` is not set): `default` (realistic week, several issues), `minimal` (single worklog), `empty` (no worklogs — tests empty-state rendering). Defaults to `default`. |
| `live` | boolean | no | Render **real** worklogs for the target week instead of mock data. Defaults to `false` (mock). The rendered text is returned in the tool response; no file is written. |
| `target_date` | string | no | Any date within the target week (ISO `YYYY-MM-DD`). Selects the real week for `live=true`; ignored in mock mode. |

**Example call (mock, default):**

```json
{
  "name": "preview_report_template",
  "arguments": { "template_name": "default", "sample_data": "minimal" }
}
```

**Example call (live):**

```json
{
  "name": "preview_report_template",
  "arguments": { "template_name": "default", "live": true, "target_date": "2026-10-28" }
}
```

**Returns:** the rendered template text. Below is the actual mock render for
`sample_data="minimal"` (captured from the runtime); `[Your Name]` is the
configured author (`REPORT_AUTHOR_NAME`, falling back to `JIRA_USER`):

```text
[Your Name] Отчет работы за неделю (15.06.2026 - 19.06.2026):

1. [DEVOPS-101] - "Refactor Helm release workflow"
	+ Kicked off the refactor. — 1h
```

---

## 👤 `get_current_user`

Get information about the authenticated user (PAT owner). Returns username,
display name, email, key, and active status. Useful for verifying which
account the server is running as.

**Parameters:** none.

**Example call:**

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

---

## 🔎 `search_users`

Search Jira users by name, surname, username, or email fragment. Returns a
list of matching users with name, key, display name, email, and active
status.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `query` | string | yes | Search query — name, surname, or username fragment |
| `max_results` | integer | no | Max number of users to return. Defaults to `10`. |

**Example call:**

```json
{
  "name": "search_users",
  "arguments": { "query": "jdoe", "max_results": 5 }
}
```

**Returns:**

```text
Users matching 'jdoe' (1):
- jdoe (jdoe): John Doe <i.jdoe@example.com> [active]
```

---

## 📋 `list_user_tasks`

Get tasks assigned to a Jira user. Returns up to 100 tasks ordered by last
updated, each with status, due date, summary, priority, issue type, project,
and the last 2 comments.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `username` | string | yes | Jira username (e.g. `jdoe`) |
| `status_filter` | array<string> | no | Optional list of status names to filter by |
| `max_results` | integer | no | Max number of tasks to return. Defaults to `100`. |

**Example call:**

```json
{
  "name": "list_user_tasks",
  "arguments": { "username": "jdoe", "status_filter": ["In Progress", "Open"] }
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

## 🔍 `list_issues_by_jql`

Search Jira issues by a JQL query (read-only). Returns a formatted list of
issues with key, summary, status, priority, due date, and assignee. Since
issue #56 the `created=` / `updated=` dates and the `spent=Xh/est=Yh`
time-tracking pair are fetched for every row, but each of those segments
renders **only when the issue carries that data** — a fresh unestimated
issue shows neither — so new work is distinguishable from recurring work
without `get_issue`. Max 100 results.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `jql` | string | yes | JQL query string (e.g. `project = DEVOPS AND assignee = jdoe ORDER BY updated DESC`) |
| `fields` | string | no | Comma-separated field names to add to the Jira request. Defaults to `summary,status,priority,duedate,assignee,issuetype,project,created,updated`; the server always also fetches the time-tracking triple. The rendered row columns are the fixed supported set listed above. |
| `max_results` | integer | no | Max results. Defaults to `50`. Capped at `100`. |
| `include_description` | boolean | no | Also return each issue's description. Defaults to `false` to keep list responses compact. |

**Example call:**

```json
{
  "name": "list_issues_by_jql",
  "arguments": {
    "jql": "project = DEVOPS AND assignee = jdoe ORDER BY updated DESC",
    "max_results": 5
  }
}
```

**Returns:**

```text
Issues matching JQL (2):
- [DEVOPS-101] Refactor Helm release workflow | In Progress | priority=High | due=2026-06-20 | assignee=jdoe | created=2026-06-01 | updated=2026-06-18 | spent=6h/est=16h
- [DEVOPS-102] Migrate Valkey chart | Open | priority=Medium | due=— | assignee=jdoe
```

(The second row is a fresh issue without created/updated stamps or time
tracking — no extra segments are rendered.)

With `include_description: true` each line is followed by an indented
description:

```text
Issues matching JQL (1):
- [DEVOPS-101] Refactor Helm release workflow | In Progress | priority=High | due=2026-06-20 | assignee=jdoe
    Description: Split the release workflow into reusable jobs.
```

---

## 🩺 `health_check`

Fast "is the server alive" probe — the recommended first step when an MCP
client cannot reach the tools (see
[troubleshooting.md](troubleshooting.md#-connection-diagnostics)). Reports
the server version, Python and MCP SDK versions, config paths, and
credential presence as a **presence schema**: whether a credential is
configured, never its value (`JIRA_PAT: set`). With `probe_apis=true` it
additionally probes Jira/Tempo reachability. Secret values are excluded
from the response and from logs at every log level.

**Parameters:**

| Name | Type | Required | Description |
| --- | --- | --- | --- |
| `probe_apis` | boolean | no | When `true`, additionally probes the Jira and Tempo APIs (read-only `get_myself` / `find_worker_key`) and reports per-API `ok` / `FAILED (<ExceptionClass>)`. Defaults to `false`. Strict boolean — no truthiness coercion. |

**Example call:**

```json
{
  "name": "health_check",
  "arguments": { "probe_apis": true }
}
```

**Returns:**

```text
Health check — jira-tempo-mcp <x.y.z>
Python: <python.version>
MCP SDK: <sdk.version>
Config: loaded (timezone=Europe/Moscow, log_level=INFO)
JIRA_BASE_URL: set
JIRA_USER: set
JIRA_PAT: set
TEMPO_API_TOKEN: not set (falls back to JIRA_PAT)
Paths:
  report_output_dir: (default ~/.mcp/jira-tempo-mcp/reports)
  team_output_dir: (default: report_output_dir)
  template_dir: /home/user/.config/jira-tempo-mcp/templates
  task_template_dir: (builtin only)
API probes:
  Jira (get_myself): ok
  Tempo (find_worker_key): ok
```

---

## ❌ Error handling

All tools return a user-friendly error string on failure (never a raw
exception trace). Common error patterns:

| Error | Cause |
| --- | --- |
| `Invalid issue key '...'` | key does not match `^[A-Z][A-Z0-9]+-\d+$` |
| `Invalid date for ...` | date is not ISO `YYYY-MM-DD` |
| `Could not parse duration: '...'` | `time_spent` has no valid `w/d/h/m` tokens, or contains anything outside integer+unit tokens (`0.5h`, trailing garbage — fractional hours are not representable) |
| `Jira/Tempo API error: 401 ...` | invalid or expired PAT |
| `output_dir '...' resolves outside the allowed root` | path traversal attempt |
| `Could not identify your Tempo worker key` | `JIRA_USER` mismatch or Tempo connectivity |
| `Unknown parameter(s): '<name>'. Valid parameters for this tool: ...` | a generator tool received a key that is not in its schema (strict validation) |
| `time_spent '...' parses to 0s — must be positive` | a zero/negative duration would create an empty worklog |
| `Invalid input: ...` | client-side / pre-flight validation rejected the arguments (`estimate_hours` bounds, `extra_fields` shape/identity keys, strict booleans including explicit nulls, `link_type`/`parent_key`) — fix the arguments, do not retry |

---

## ➡️ Next steps

- 📝 [reports.md](reports.md) — weekly report customization
- ⚙️ [configuration.md](configuration.md) — env vars that affect tool behavior
- 🏗️ [architecture.md](architecture.md) — how tools are dispatched

---

> 🧭 [⬅ Documentation index](README.md) · [⭐ Examples](examples/README.md) · [Configuration](configuration.md) · [Troubleshooting](troubleshooting.md) · [Русская версия](api.ru.md)
