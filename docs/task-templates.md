# 🧩 Task templates — parent issue + child subtasks from YAML

A task template describes a repeatable work item that expands into one
parent Jira issue plus an ordered list of child subtasks. Two MCP tools
use it: [`list_issue_templates`](api.md#-list_issue_templates) lists the
available templates and [`create_issue_from_template`](api.md#-create_issue_from_template)
creates the issue tree from one of them.

Built-in templates ship with the package (currently `stand-preparation`,
15 child tasks); user-defined templates extend or replace them.

---

## 📄 Template file format

Templates are YAML files. The file below shows every supported field:

```yaml
name: stand-preparation          # slug, unique in the registry: ^[a-z0-9][a-z0-9_-]*$
title: "{{ summary }}"           # parent summary, jinja2-rendered
# NOTE: an empty description duplicates the rendered title. Keep comments
# OUTSIDE block scalars — a "#" line inside a ">-" block is scalar TEXT.
description: >-                  # parent description, jinja2-rendered
  Подготовка нового стенда.{%- if user_description %} Контекст:
  {{ user_description }}.{% endif %}
parent_issuetype: Task           # parent issue type (default Task)
child_issuetype: Sub-task        # child issue type (default Sub-task)
child_link_type: "Blocks"        # link type child -> parent ("" disables linking — and "" is the DEFAULT;
                                 # linking happens only when the template sets it explicitly)
fields:                          # parent custom fields — RAW passthrough (never jinja2-rendered)
  customfield_XXXXX:             # example id — discover real ids with list_jira_fields
    value: "Example Service"
tasks:                           # ordered child subtasks (at least one)
  - tag: "[terraform]"           # optional prefix rendered before the summary
    summary: "Подготовить IaC-манифесты для нового стенда"  # jinja2-rendered
    description: "Создать и проверить Terraform-манифесты для ландшафта «{{ summary }}»."
    estimate_hours: 32           # positive hours -> child timetracking.originalEstimate "32h"
    fields:                      # child custom fields — same raw passthrough contract
      customfield_XXXXX:
        value: "L (32 hours)"
  - summary: "Прогнать smoke-тесты на стенде"  # no description -> duplicates the summary
```

**Validation rules** (pydantic, enforced at load time):

| Field | Rule |
| --- | --- |
| `name` | Required, matches `^[a-z0-9][a-z0-9_-]*$`; unique across the registry |
| `title` | Required, non-empty |
| `tasks` | Required, at least one child; each child requires a non-empty `summary` |
| `tag` | Optional, single line (no newlines) |
| `parent_issuetype` / `child_issuetype` | Optional; default `Task` / `Sub-task` |
| `child_link_type` | Optional link type name from child to parent; default is EMPTY — children are NOT linked unless the template sets a non-empty name (the shipped `stand-preparation` sets `Blocks`) |
| `estimate_hours` (child) | Optional; must be a positive, finite number — ≥ 1 minute, ≤ 1,000,000 hours; no bools/numeric strings. Rendered into the child payload as `timetracking.originalEstimate` (whole hours `4` → `4h`, fractional `1.5` → `90m`) |
| `fields` (parent and child) | Optional dict; keys match `^[a-zA-Z][a-zA-Z0-9_.]*$` (Jira field ids, e.g. `customfield_XXXXX`); values are scalars or flat dicts of scalars (`{"value": ...}` / `{"name": ...}`). Lists, `None`, nested dicts rejected, and the identity keys `project` / `issuetype` / `parent` are rejected at load (they are owned by the template settings and the tool parameters). Duplicate mapping keys (anywhere in the file — two `fields:` blocks, a repeated `customfield_...` entry) fail the load with a `ValueError`. Values are **raw passthrough — never jinja2-rendered** |

All new keys are optional with defaults: a legacy template without
`estimate_hours` / `fields` / `child_link_type` keeps loading unchanged
(estimate `None`, fields `{}`, link type empty — no links).

Unknown top-level keys and unknown keys inside `tasks` do NOT fail the
load: the loader logs a warning naming the keys and continues (legacy
files carrying the removed `project_key` keep working without noise).

A legacy `project_key` field in a template file is **ignored** — the field
was removed from the schema because the target project is always provided
at call time (the `project_key` argument of `create_issue_from_template`).
Existing template files containing it keep loading.

---

## 🧩 Jinja2 render context

Descriptions and titles render through a sandboxed Jinja2 environment
(the same defence as report templates — dunder/globals escape is blocked).
Available variables:

| Variable | Type | Meaning |
| --- | --- | --- |
| `summary` | string | The caller's task description (the `summary` argument) |
| `user_description` | string | Optional extra context (the `description` argument); empty string when omitted |
| `project_key` | string | Target project key |
| `today` | string | Creation date, ISO `YYYY-MM-DD` |

Fallbacks: a child with no `description` duplicates its rendered summary;
a parent with no `description` duplicates the rendered title.

Rendering failures (undefined variable with an unknown filter, sandbox
escape) raise `TemplateRenderError` with the template name and the failing
field.

---

## 📁 User overrides — `JTM_TEMPLATES_DIR`

Set the `JTM_TEMPLATES_DIR` environment variable to a directory scanned
for `*.yaml` task templates:

- A user file whose `name` equals a built-in template's name **overrides**
  the built-in.
- Other user files are additions to the registry.
- Files whose name starts with `_` and non-`.yaml` files are ignored.
- A broken user file is skipped with a logged warning — it never takes
  down the server.

```bash
# Override the built-in stand-preparation with a leaner variant
JTM_TEMPLATES_DIR=~/.mcp/jira-tempo-mcp/task-templates
```

Without the variable (or pointing at an empty/missing directory) the
server serves built-in templates only.

---

## ✏️ Example

1. Create `~/.mcp/jira-tempo-mcp/task-templates/deploy-checklist.yaml`:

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

2. Point the server at the directory and call:

```json
{
  "name": "create_issue_from_template",
  "arguments": {
    "template": "deploy-checklist",
    "project_key": "DEVOPS",
    "summary": "release 1.4 to staging",
    "description": "coordinate with QA first"
  }
}
```

3. Result: parent `Task DEVOPS-200` ("Deploy release 1.4 to staging", the
rendered description) plus three sequential `Sub-task` children, in
template order. Add `child_link_type: "Blocks"` to the template if the
children should link to the parent (linking is opt-in by default).

---

## 🔗 Existing-parent mode and call-time overrides

`create_issue_from_template` accepts three call-time knobs on top of the
template:

- **`parent_key`** — attach mode. When set (e.g. `DEVOPS-100`), the children
  attach to the EXISTING parent and no parent issue is created; the report
  starts with `Attaching children to existing parent DEVOPS-100.` There is
  no parent update tool: parent-side fields (template `fields` and
  `extra_fields`) are merged onto EVERY child in this mode (child fields
  and `extra_fields` win on conflict), and the report says so explicitly
  whenever such fields are present
  (`(attach mode: parent-side fields applied to children only — …)`).
- **`link_children`** (default `true`) — create the `child_link_type` link
  from every created child to the parent. A failed link is reported as
  `! link failed: <reason>` and never stops child creation. `false` skips
  linking entirely; a template-level `child_link_type: ""` (the schema
  default) does the same.
- **`extra_fields`** — raw custom fields merged OVER the template's own
  `fields` for the parent AND every child (last-wins). Same key/value
  contract as in the table above. In attach mode they are merged onto every
  child together with the template parent fields (see `parent_key`).

### Field inheritance (parent vs children)

Children created from a template receive ONLY the custom fields the
template explicitly assigns to them — in the shipped `stand-preparation`
template that is just the per-child «Complexity» bucket mapping (deployed by
the operator's override; the shipped file is anonymized). In the default
create mode the parent's `fields` block is NOT copied onto children. In
attach mode (`parent_key` set) the template parent fields are merged onto
every child (child fields and `extra_fields` win on conflict) — the parent
already exists and is never updated. To classify the children with
the same project fields as the parent in create mode, pass them in
`extra_fields`: the mapping applies to the parent and to every child
(last-wins over the template's own fields).
Note that inherited select values read back from `get_issue` are flattened
to plain text — pass them back wrapped in `{"value": "<text>"}`.

---

## 🔗 Related

- [API reference — `create_issue_from_template`](api.md#-create_issue_from_template)
- [API reference — `list_issue_templates`](api.md#-list_issue_templates)
- [API reference — `create_issue_link`](api.md#-create_issue_link)
- [API reference — `list_jira_fields`](api.md#-list_jira_fields)
- [Custom report templates](templates.md) (a separate, report-side system)
---

> 🧭 [⬅ Documentation index](README.md) · [⭐ Examples](examples/README.md) · [API](api.md) · [Configuration](configuration.md) · [Troubleshooting](troubleshooting.md) · [Русская версия](task-templates.ru.md)
