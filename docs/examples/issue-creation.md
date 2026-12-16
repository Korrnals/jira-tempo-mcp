# 🆕 Issue creation

Creating Jira issues from conversation — plain tasks, subtasks under a
parent, estimates and custom fields, comments, and typed links between
issues.

All write tools below map to the Jira REST v2 API
(`POST /rest/api/2/issue`, `…/issueLink`, `…/issue/{key}/comment`) and are
not idempotent — a repeated call creates a duplicate issue.

---

## Cases

### 1. Create a simple task

💬 **Request:**

> "Create a task in DEVOPS: 'Fix flaky integration test suite' — it fails
> randomly on CI."

🔧 **Tool call:**

```json
{
  "name": "create_issue",
  "arguments": {
    "project_key": "DEVOPS",
    "summary": "Fix flaky integration test suite",
    "description": "The suite fails randomly on CI; needs investigation and a fix."
  }
}
```

⚙️ **How it works:**

- One write call to `POST /rest/api/2/issue`; `issuetype` defaults to
  `Task`, so a plain task needs no extra parameters.
- `project_key` has no safe default — the agent asks which project when the
  request does not name one.
- Not idempotent: re-running the same call creates a second, identical
  issue.

✅ **Result:**

```text
Created Task DEVOPS-200 in DEVOPS.
Issue ID: 10001
```

### 2. Create a subtask under a parent

💬 **Request:**

> "Add a subtask to DEVOPS-100: write the rollback runbook for the
> migration."

🔧 **Tool call:**

```json
{
  "name": "create_issue",
  "arguments": {
    "project_key": "DEVOPS",
    "summary": "Write the rollback runbook",
    "description": "Document the rollback steps for the DEVOPS-100 migration.",
    "issuetype": "Sub-task",
    "parent_key": "DEVOPS-100"
  }
}
```

⚙️ **How it works:**

- `parent_key` puts the `parent` field into the create payload — with
  `issuetype: "Sub-task"` this creates a real subtask in Jira.
- The children are created in the project you name, not automatically in
  the parent's project — a mismatch fails with a Jira 400.
- For a whole tree of children from a template, skip manual loops and use
  [`create_issue_from_template`](task-decomposition.md#2-decompose-a-new-task-from-a-template).

✅ **Result:**

```text
Created Sub-task DEVOPS-201 in DEVOPS (parent DEVOPS-100).
Issue ID: 10002
```

### 3. With an estimate and custom fields

💬 **Request:**

> "Create a 16-hour task 'Migrate Valkey chart' in DEVOPS, bucket M, and
> tag it with our difficulty field."

🔧 **Tool call:**

Discover the real field id first, then create:

```json
{ "name": "list_jira_fields", "arguments": { "custom_only": true, "search": "Difficulty" } }
```

```json
{
  "name": "create_issue",
  "arguments": {
    "project_key": "DEVOPS",
    "summary": "Migrate Valkey chart",
    "issuetype": "Task",
    "estimate_hours": 16,
    "extra_fields": { "customfield_XXXXX": { "value": "M (16 часов)" } }
  }
}
```

⚙️ **How it works:**

- `estimate_hours` becomes the issue's time-tracking estimate
  (`originalEstimate`): `16` → `16h`, `1.5` → `90m`; the value is validated
  client-side (positive, finite, ≥ 1 minute).
- `extra_fields` are merged into the payload last; select-type fields take
  the raw Jira shape `{"value": …}`. Ids are discovered via
  `list_jira_fields` — the placeholder `customfield_XXXXX` here stands for
  the id your instance actually uses.
- Identity keys (`project`, `issuetype`, `parent`) in `extra_fields` are
  rejected — the dedicated parameters own them.

📄 **Template/source:** no template — raw `create_issue` with explicit
fields.

✅ **Result:**

```text
Created Task DEVOPS-202 in DEVOPS. Estimate: 16h.
Issue ID: 10003
```

### 4. Comment on an issue

💬 **Request:**

> "Note on DEVOPS-100: root cause found — stale cache in the auth layer."

🔧 **Tool call:**

```json
{
  "name": "add_issue_comment",
  "arguments": {
    "issue_key": "DEVOPS-100",
    "comment": "Root cause found: stale cache in the auth layer. Fix drafted in DEVOPS-202."
  }
}
```

⚙️ **How it works:**

- Maps to `POST /rest/api/2/issue/{key}/comment`; the comment text is
  stored as-is (plain text), non-empty required.
- Read the issue first if the comment should reference real details —
  `get_issue` returns the 9-field summary, `include_custom_fields=true`
  adds estimate and custom fields.

✅ **Result:**

```text
Added comment 10500 to DEVOPS-100.
```

### 5. Link two issues

💬 **Request:**

> "Mark DEVOPS-201 as blocking DEVOPS-100."

🔧 **Tool call:**

```json
{
  "name": "create_issue_link",
  "arguments": {
    "link_type": "Blocks",
    "outward_issue_key": "DEVOPS-201",
    "inward_issue_key": "DEVOPS-100"
  }
}
```

⚙️ **How it works:**

- Maps to `POST /rest/api/2/issueLink`; direction matters for `Blocks` —
  the **outward** issue is the blocking side, the **inward** issue is the
  blocked one. Here the subtask blocks its parent.
- `link_type` is the name exactly as configured in Jira; the default is
  `Blocks`. Both keys are uppercased before the call.
- The write is not retried and not rolled back; Jira answers 201 with an
  empty body, so there is no link id in the response.

✅ **Result:**

```text
Created Blocks link: DEVOPS-201 blocks DEVOPS-100.
```

---

> 🧭 [⭐ Examples index](README.md) · [Features](../features.md) · [API](../api.md) · [Task templates](../task-templates.md) · [Русская версия](issue-creation.ru.md)
>
> ⬅ Prev: [Tasks reports](tasks-reports.md) · ➡ Next: [Task decomposition](task-decomposition.md)
