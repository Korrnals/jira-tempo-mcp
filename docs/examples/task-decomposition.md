# 🧩 Task decomposition

Turning one task description into a parent issue plus an ordered set of
estimated subtasks — driven by YAML task templates
([task-templates.md](../task-templates.md)).

Creation from a template is **not idempotent**: re-running a call creates a
duplicate parent and duplicate children. Never re-run to "fix" a partial
result.

---

## Cases

### 1. Discover the available templates

💬 **Request:**

> "What task templates do we have?"

🔧 **Tool call:**

```json
{ "name": "list_issue_templates", "arguments": {} }
```

⚙️ **How it works:**

- Read-only: lists the registry of builtin templates plus user overrides
  discovered in `JTM_TEMPLATES_DIR`.
- Each entry shows the name, the parent title pattern, the child count, and
  the parent/child issue types — enough to pick a template without opening
  the YAML.
- A user file whose `name` equals a builtin's name replaces that builtin in
  the listing.

📄 **Template/source:** the registry itself — builtin
`src/jira_tempo_mcp/templates/tasks/` plus `JTM_TEMPLATES_DIR`.

✅ **Result:**

```text
Task templates (1):
- stand-preparation: title='{{ summary }}', children=15, parent_issuetype=Task, child_issuetype=Sub-task
```

### 2. Decompose a new task from a template

💬 **Request:**

> "We need a new landscape stand for the pilot — set it up in DEVOPS with
> the usual preparation checklist."

🔧 **Tool call:**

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

⚙️ **How it works:**

- The parent is created first, then children are created **sequentially in
  template order**, each carrying the template's per-child estimate.
- The builtin template links every child to the parent with a `Blocks`
  link (child blocks parent) — but only because its `child_link_type` is
  set; the schema default is empty, i.e. no links. `link_children: false`
  skips linking for one call.
- Template titles, descriptions and tags render through a sandboxed Jinja2
  context (`summary`, `user_description`, `project_key`, `today`).

📄 **Template/source:** `stand-preparation` — builtin (shipped YAML is
anonymized; operators deploy real custom-field values via an override).

✅ **Result:**

```text
Created parent Task DEVOPS-200.
Created children (15/15):
  + DEVOPS-201 (32h, created)
  + DEVOPS-202 (16h, created)
  ...
All children created successfully.
```

### 3. Attach children to an existing parent

💬 **Request:**

> "DEVOPS-100 is already in Jira — decompose it using the stand-preparation
> checklist, don't create a new parent."

🔧 **Tool call:**

```json
{
  "name": "create_issue_from_template",
  "arguments": {
    "template": "stand-preparation",
    "project_key": "DEVOPS",
    "summary": "Новый стенд ландшафта",
    "parent_key": "DEVOPS-100"
  }
}
```

⚙️ **How it works:**

- `parent_key` switches to attach mode: children attach to the **existing**
  parent, no parent issue is created — the report opens with an explicit
  `Attaching children to existing parent DEVOPS-100.` line.
- The children are created in `project_key`, not automatically in the
  parent's project — a mismatch fails the first child with a Jira 400.
- There is no parent-update tool: parent-side template fields are merged
  onto **every child** (child fields and `extra_fields` win on conflicts),
  and the report states this explicitly.

📄 **Template/source:** `stand-preparation` — builtin, same as above.

✅ **Result:**

```text
Attaching children to existing parent DEVOPS-100.
(attach mode: parent-side fields applied to children only — the parent already exists and is not updated)
Created children (15/15):
  + DEVOPS-201 (32h, created)
  ...
All children created successfully.
```

### 4. Per-child estimates and classification from the template

💬 **Request:**

> "Decompose this stand task and make sure every subtask comes with its
> size estimate and complexity bucket."

🔧 **Tool call:**

The template already carries the estimates; call-time `extra_fields` can add
shared classification on top:

```json
{
  "name": "create_issue_from_template",
  "arguments": {
    "template": "stand-preparation",
    "project_key": "DEVOPS",
    "summary": "Новый стенд ландшафта",
    "extra_fields": { "customfield_XXXXX": { "value": "M (16 hours)" } }
  }
}
```

⚙️ **How it works:**

- Each child's `estimate_hours` from the template becomes its
  `timetracking.originalEstimate` (`32` → `32h`, `1.5` → `90m`); the
  bucket value in a custom field moves together with the estimate —
  `estimate_hours` must equal the bucket's hour count.
- The exact option string is instance-specific: before writing a bucket
  value (the `"M (16 hours)"` above), discover the allowed strings with
  `list_field_options(field_id, project_key, issue_type)` — the live
  createmeta wins, documentation tables are illustration only.
- Template `fields` blocks are **raw passthrough** — values are never
  jinja2-rendered. In create mode the parent's fields stay on the parent;
  children get only what the template assigns to them, plus `extra_fields`
  (which apply to the parent **and** every child, last-wins).
- **Assignees are not part of the template schema** — children are created
  unassigned; assign them in Jira (or via your project's automation) after
  the tree lands.

📄 **Template/source:** `stand-preparation` (builtin) with a call-time
`extra_fields` override.

✅ **Result:** children with per-task estimates
(`+ DEVOPS-201 (32h, created)`, `+ DEVOPS-202 (16h, created)`, …) and the
`extra_fields` values present on the parent and every child.

### 5. When a child fails mid-tree

💬 **Request:**

> "Run the decomposition" — and Tempo/Jira rejects child #3.

🔧 **Tool call:**

```json
{
  "name": "create_issue_from_template",
  "arguments": {
    "template": "stand-preparation",
    "project_key": "DEVOPS",
    "summary": "Новый стенд ландшафта"
  }
}
```

⚙️ **How it works:**

- On the first child failure creation **stops**; the report lists what was
  created so far (`Created children (2/15)`), and earlier children are
  **not** rolled back.
- The correct agent response: report the partial state honestly and let the
  user decide on cleanup — **never re-run the whole call**, that would
  duplicate the parent and the first children.
- A failed **link** is different: it is reported as `! link failed` and
  never stops child creation. A parent failure aborts the whole call before
  any child is attempted.

📄 **Template/source:** `stand-preparation` (builtin).

✅ **Result:**

```text
Created parent Task DEVOPS-200.
Created children (2/15):
  + DEVOPS-201 (created)
  + DEVOPS-202 (created)
  x Run the deployment pipeline (failed: Jira/Tempo API error: API error 400 from ...)
Creation stopped at the first failure — earlier children were created and are NOT rolled back.
```

### 6. Where templates come from — and adding your own

💬 **Request:**

> "The builtin checklist is overkill for us. Can we have a leaner version
> under the same name?"

🔧 **Tool call:**

Create `~/.mcp/jira-tempo-mcp/task-templates/stand-preparation.yaml` with a
shorter `tasks:` list and the **same** `name:`, then verify:

```json
{ "name": "list_issue_templates", "arguments": {} }
```

⚙️ **How it works:**

- Templates come from two places: the **builtin registry** shipped with the
  package, and the directory pointed to by `JTM_TEMPLATES_DIR`, scanned for
  `*.yaml`.
- A user file whose `name` matches a builtin **overrides** it (other files
  are additions); files starting with `_` and broken files are skipped with
  a logged warning — a bad template never takes the server down.
- The full YAML format, validation rules, and Jinja2 context:
  [task-templates.md](../task-templates.md); a worked from-scratch example:
  [Custom task templates](custom-task-templates.md#4-a-brand-new-template-from-scratch).

📄 **Template/source:** user override dir via
`JTM_TEMPLATES_DIR=~/.mcp/jira-tempo-mcp/task-templates` — outside the
repository, so instance-specific values never enter the public tree.

✅ **Result:** the listing now shows the leaner child count for
`stand-preparation` — the override is live for the next call.

---

> 🧭 [⭐ Examples index](README.md) · [Features](../features.md) · [API](../api.md) · [Task templates](../task-templates.md) · [Русская версия](task-decomposition.ru.md)
>
> ⬅ Prev: [Issue creation](issue-creation.md) · ➡ Next: [Custom report templates](custom-report-templates.md)
