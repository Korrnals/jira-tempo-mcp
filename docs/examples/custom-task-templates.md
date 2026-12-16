# 🗂️ Custom task templates

Writing your own YAML task templates — the repeatable parent-plus-subtasks
checklists that `create_issue_from_template` expands in one call.

This is the example walk-through. The full format reference (validation
rules table, Jinja2 context, field contracts): [task-templates.md](../task-templates.md).
Report-side templates are a separate system — see
[Custom report templates](custom-report-templates.md).

---

## Cases

### 1. The YAML shape: parent + children

💬 **Request:**

> "What does a task template file actually look like, field by field?"

🔧 **Tool call:**

```json
{ "name": "list_issue_templates", "arguments": {} }
```

⚙️ **How it works:**

- A template is one YAML file describing the parent issue and an ordered
  `tasks:` list of children. Required: `name` (slug,
  `^[a-z0-9][a-z0-9_-]*$`), `title` (non-empty), and at least one child
  with a non-empty `summary`.
- Optional per parent and per child: `description` (jinja2-rendered), `tag`
  (single-line prefix), `estimate_hours` (positive; becomes
  `originalEstimate`), `fields` (raw custom-field passthrough). Optional on
  the template level: `parent_issuetype` / `child_issuetype`
  (default `Task` / `Sub-task`) and `child_link_type` (default **empty** —
  children are not linked unless the template names a link type).
- Comments must stay outside block scalars; duplicate mapping keys anywhere
  in the file fail the load.

📄 **Template/source:** any `*.yaml` in `JTM_TEMPLATES_DIR`, or the builtin
registry.

✅ **Result:** a minimal skeleton you can copy:

```yaml
name: deploy-checklist          # required, unique slug
title: "Deploy {{ summary }}"   # required, jinja2-rendered
child_link_type: ""             # optional; "" = no links (the default)
tasks:                          # required, ordered children
  - tag: "[pre]"                # optional prefix
    summary: "Verify backups"   # required
    estimate_hours: 2           # optional -> "2h" estimate
```

### 2. The builtin registry

💬 **Request:**

> "What ships with the package out of the box?"

🔧 **Tool call:**

```json
{ "name": "list_issue_templates", "arguments": {} }
```

⚙️ **How it works:**

- The package ships one builtin: `stand-preparation` — 15 ordered child
  subtasks for preparing a new landscape stand (IaC, Ansible, CI, cluster,
  integrations, stabilization, smoke tests), each with a bucket-accurate
  `estimate_hours`.
- The shipped template sets `child_link_type: "Blocks"`, so every created
  child blocks its parent.
- The shipped YAML is **anonymized**: `fields: {}` with commented example
  shapes (`customfield_XXXXX` placeholders) — real values are deployed by
  the operator's override, not in the public repo.

📄 **Template/source:** `src/jira_tempo_mcp/templates/tasks/stand-preparation.yaml`
— installed with the package.

✅ **Result:**

```text
Task templates (1):
- stand-preparation: title='{{ summary }}', children=15, parent_issuetype=Task, child_issuetype=Sub-task
```

### 3. Override a builtin by name

💬 **Request:**

> "Keep the stand checklist but trim it to the six steps we actually do —
> same template name."

🔧 **Tool call:**

Create `~/.config/jira-tempo-mcp/task-templates/stand-preparation.yaml`
(any directory works if you point `JTM_TEMPLATES_DIR` at it):

```yaml
name: stand-preparation         # same name = override
title: "{{ summary }}"
child_link_type: "Blocks"
tasks:
  - tag: "[terraform]"
    summary: "Подготовить IaC-манифесты для «{{ summary }}»"
    estimate_hours: 16
  - tag: "[ansible]"
    summary: "Отработать прогон Ansible на стенде"
    estimate_hours: 8
  # ... four more steps
```

```json
{ "name": "list_issue_templates", "arguments": {} }
```

⚙️ **How it works:**

- `JTM_TEMPLATES_DIR` is scanned for `*.yaml` at registry build time; a
  user file whose `name` equals a builtin's name **replaces** it — other
  user files are additions.
- Without the variable (or pointing at an empty/missing directory) the
  server serves builtins only.
- Keep the directory outside the repository — this is where your
  instance-specific custom-field ids live (see the guard rules in the last
  case).

📄 **Template/source:** user override via
`JTM_TEMPLATES_DIR=~/.config/jira-tempo-mcp/task-templates`.

✅ **Result:** the listing shows `stand-preparation` with your child count
— the next `create_issue_from_template` call uses the override.

### 4. A brand-new template from scratch

💬 **Request:**

> "Every release deploy follows the same three steps — make it a template
> called deploy-checklist."

🔧 **Tool call:**

Create `~/.config/jira-tempo-mcp/task-templates/deploy-checklist.yaml`:

```yaml
name: deploy-checklist
title: "Deploy {{ summary }}"
description: "Deployment run for {{ summary }} on {{ today }}. {{ user_description }}"
tasks:
  - tag: "[pre]"
    summary: "Verify backups and free disk space"
  - tag: "[deploy]"
    summary: "Run the deployment pipeline"
    description: "Trigger the pipeline for {{ summary }} and watch the first stage."
  - tag: "[post]"
    summary: "Smoke-check the public endpoint"
```

```json
{ "name": "list_issue_templates", "arguments": {} }
```

```json
{
  "name": "create_issue_from_template",
  "arguments": { "template": "deploy-checklist", "project_key": "DEVOPS", "summary": "release 1.4 to staging" }
}
```

⚙️ **How it works:**

- `{{ summary }}`, `{{ user_description }}`, `{{ project_key }}` and
  `{{ today }}` are the four template variables — filled from the tool
  call arguments at creation time.
- Children are created in template order as `Sub-task` issues; with
  `child_link_type` empty (this template) they are not linked — add
  `child_link_type: "Blocks"` if they should block the parent.
- A child without a `description` duplicates its rendered summary — write
  descriptions where the summary alone is too thin.

📄 **Template/source:** your `deploy-checklist.yaml` in `JTM_TEMPLATES_DIR`.

✅ **Result:** parent `Task DEVOPS-200` ("Deploy release 1.4 to staging")
plus three subtasks in template order, reported
`Created children (3/3) … All children created successfully.`

### 5. Validate before use

💬 **Request:**

> "I just wrote my first template — how do I check it before creating
> issues with it?"

🔧 **Tool call:**

```json
{ "name": "list_issue_templates", "arguments": {} }
```

⚙️ **How it works:**

- Validation is **load-time** (pydantic): bad shapes — empty `title`,
  zero children, negative `estimate_hours`, list values in `fields`,
  identity keys like `project` — fail the load with a clear error.
- There is **no preview tool for task templates** (unlike
  `preview_report_template` on the report side). Your checks are: the file
  appears in `list_issue_templates` with the right child count and types,
  and the loader's logged warnings for anything it skipped.
- A broken user file is skipped with a warning and never takes the server
  down — but it also silently disappears from the registry, so always
  confirm the template is listed before the first real call.

📄 **Template/source:** your file under `JTM_TEMPLATES_DIR`.

✅ **Result:** your template's line in the listing with the expected
`children=N` — or its absence plus a loader warning in the server log when
something is wrong.

### 6. Guard rules: real values stay out of the repo

💬 **Request:**

> "Our stand template needs the real difficulty-field id and service
> values — can I just put them into the shipped YAML?"

🔧 **Tool call:**

```bash
# Real values go into the USER override, outside any repository:
mkdir -p ~/.config/jira-tempo-mcp/task-templates
# edit ~/.config/jira-tempo-mcp/task-templates/stand-preparation.yaml
export JTM_TEMPLATES_DIR=~/.config/jira-tempo-mcp/task-templates
```

⚙️ **How it works:**

- Shipped templates must never contain real instance data: no real
  customfield ids, no organization values, no real service names — the
  public repo carries placeholders (`customfield_XXXXX`) and empty
  `fields: {}` only.
- Real values belong in the **user override directory**
  (`JTM_TEMPLATES_DIR`, e.g. `~/.config/jira-tempo-mcp/task-templates/`)
  — outside any repository — precisely so they never enter the public
  tree through commits, examples, or docs.
- Per-call data has the same guard: pass instance-specific values as
  `extra_fields` on the `create_issue_from_template` call instead of baking
  them into a template file.

📄 **Template/source:** shipped files — anonymized; overrides — outside the
repo.

✅ **Result:** the public repo stays clean (grep for
`customfield_[0-9]{4,}` or org names finds nothing), while your server
resolves the real values from the override at call time.

---

> 🧭 [⭐ Examples index](README.md) · [Features](../features.md) · [API](../api.md) · [Task templates](../task-templates.md) · [Русская версия](custom-task-templates.ru.md)
>
> ⬅ Prev: [Custom report templates](custom-report-templates.md) · ➡ Next: [Recipes](recipes.md)
