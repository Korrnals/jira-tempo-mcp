# 🎨 Custom report templates

Making the weekly report render the way your team reads it — the Jinja2
`.j2` route, the shipped quickstart examples, previews, and the env vars
behind template discovery.

Full author reference (complete context table, Python templates, security
model): [templates.md](../templates.md).

---

## Cases

### 1. Where report templates live

💬 **Request:**

> "Where does the server look for my report templates, and which ones are
> loaded right now?"

🔧 **Tool call:**

```json
{ "name": "list_report_templates", "arguments": {} }
```

⚙️ **How it works:**

- Custom templates are discovered from the template directory —
  `~/.config/jira-tempo-mcp/templates/` by default, overridden by
  `REPORT_TEMPLATE_DIR`. A `.j2` file's name is its file stem
  (`standup.j2` → name `standup`).
- Files starting with `_` and subdirectories are ignored; `.py` files load
  only with `REPORT_TEMPLATE_ALLOW_PY=1`.
- `health_check` also echoes the active paths: `template_dir` for report
  templates, `task_template_dir` for task templates — two separate systems,
  two separate directories.

📄 **Template/source:** the template directory + the builtin registry
(`default`, `weekly_summary`, `team_report`).

✅ **Result:**

```text
Report templates (4):
- default (builtin, Python): Canonical weekly report — ...
- my_custom (custom, Jinja2): My custom Jinja2 template
- team_report (builtin, Python): Team report: ...
- weekly_summary (builtin, Python): Compact weekly summary: ...
```

### 2. Quickstart from the shipped `.j2` examples

💬 **Request:**

> "I just want a compact standup-style weekly summary — don't write a
> template from scratch."

🔧 **Tool call:**

Copy the shipped example into the template directory, then:

```json
{ "name": "list_report_templates", "arguments": {} }
```

```json
{ "name": "generate_weekly_report", "arguments": { "target_date": "2026-06-17", "template": "standup" } }
```

⚙️ **How it works:**

- The repo ships two ready-made Jinja2 templates under
  `examples/templates/`: `standup.j2` (total + top-3 issues by time) and
  `detailed.j2` (per-issue breakdown with comments, sorted by time).
- Copy either into `~/.config/jira-tempo-mcp/templates/` — no code change,
  no restart beyond reloading the MCP server config; the name becomes the
  file stem.
- Both files document the context variables they use in a header comment —
  read them as the by-example introduction to `.j2` authoring.

📄 **Template/source:** `standup` / `detailed` — copied from
`examples/templates/` into the user template dir.

✅ **Result:** the listing gains `standup (custom, Jinja2)`, and the
generation returns
`~/.mcp/jira-tempo-mcp/reports/jdoe_2026-06-15_2026-06-19.txt` in standup
format.

### 3. Preview a template before generating

💬 **Request:**

> "Render my new template against dummy data, then against last week's
> real worklogs — don't save anything yet."

🔧 **Tool call:**

```json
{ "name": "preview_report_template", "arguments": { "template_name": "standup", "sample_data": "default" } }
```

```json
{ "name": "preview_report_template", "arguments": { "template_name": "standup", "sample_data": "empty" } }
```

```json
{ "name": "preview_report_template", "arguments": { "template_name": "standup", "live": true, "target_date": "2026-06-11" } }
```

⚙️ **How it works:**

- Mock mode needs no Jira access at all; `sample_data` picks the profile:
  `default` (realistic week), `minimal` (one worklog), `empty` (empty state
  — the render every quiet week will produce).
- `live=true, target_date=…` renders the real week; the response carries
  the rendered text and **no file is written** in either mode.
- Empty-state preview is the one people skip and regret: it is what your
  template looks like on a vacation week.

📄 **Template/source:** `standup` — custom `.j2` in the template dir.

✅ **Result:** the rendered text in the tool response; on-disk files
unchanged.

### 4. Check what is registered

💬 **Request:**

> "Is my template loaded? And what exactly does each builtin produce?"

🔧 **Tool call:**

```json
{ "name": "list_report_templates", "arguments": {} }
```

⚙️ **How it works:**

- The listing shows every template with its provenance kind (`builtin` or
  `custom`) and engine (`Jinja2` or `Python`) — a broken file that failed
  to load simply does not appear.
- Builtin descriptions are part of the public contract: `default` (issue-
  grouped with stable sections), `weekly_summary` (total + top-5), and
  `team_report` (per-user sections + aggregate).
- A custom `.py` template loads into this listing only when
  `REPORT_TEMPLATE_ALLOW_PY=1`.

📄 **Template/source:** the registry — builtin + custom.

✅ **Result:** the `Report templates (N):` listing; your template's line
proves discovery before you spend a generation on it.

### 5. Author a minimal template

💬 **Request:**

> "Make me a two-line weekly summary: total hours and worklog count."

🔧 **Tool call:**

Create `~/.config/jira-tempo-mcp/templates/simple.j2`:

```jinja2
{# Minimal weekly summary — worklogs, monday/friday, format_seconds, format_date #}
Week {{ format_date(monday) }} – {{ format_date(friday) }}
Total: {{ format_seconds(worklogs | map(attribute='timeSpentSeconds') | sum) }}
Worklogs: {{ worklogs | length }}
```

```json
{ "name": "preview_report_template", "arguments": { "template_name": "simple", "sample_data": "minimal" } }
```

⚙️ **How it works:**

- The guaranteed context: `worklogs` (raw Tempo dicts — `timeSpentSeconds`,
  `issueKey`, `comment`, `started`), `monday`/`friday` dates, `issue_titles`,
  `config`, and the two helpers `format_seconds` / `format_date`.
- Standard Jinja2 filters work in the sandbox: `length`, `sum`, `groupby`,
  `sort`, `default`; sandbox-escaping attribute access raises
  `SecurityError` by design.
- Preview on `minimal` and `empty` profiles before the first real
  generation — the loop is write → list → preview → generate.

📄 **Template/source:** `simple` — your `.j2` in the template dir.

✅ **Result:** the preview renders
`Total: 1h` / `Worklogs: 1`-style lines; `generate_weekly_report(template="simple")`
then writes `jdoe_…_….txt`.

### 6. Directory override and the Python opt-in

💬 **Request:**

> "We keep templates in a shared dotfiles repo — point the server there.
> And we have one legacy `.py` template."

🔧 **Tool call:**

```bash
export REPORT_TEMPLATE_DIR=/home/user/dotfiles/jtm-templates
export REPORT_TEMPLATE_ALLOW_PY=1
```

```json
{ "name": "health_check", "arguments": {} }
```

⚙️ **How it works:**

- `REPORT_TEMPLATE_DIR` repoints discovery; the resolution chain for a
  generation is `REPORT_TEMPLATE_PATH` (explicit file, highest priority) →
  `REPORT_TEMPLATE` env / `template` parameter (a name) → builtin `default`.
- `.py` templates execute arbitrary code in-process — the flag is an
  explicit trust decision, not a convenience; without it every `.py` file
  is skipped with a warning.
- `health_check` confirms the new `template_dir` before you generate —
  cheap proof the override took effect.

📄 **Template/source:** your shared directory; `simple.j2` stays Jinja2,
the legacy `.py` loads only under the flag.

✅ **Result:** `health_check` prints
`template_dir: /home/user/dotfiles/jtm-templates`, and the listing shows the
repo's templates alongside the builtins.

---

> 🧭 [⭐ Examples index](README.md) · [Features](../features.md) · [API](../api.md) · [Task templates](../task-templates.md) · [Русская версия](custom-report-templates.ru.md)
>
> ⬅ Prev: [Task decomposition](task-decomposition.md) · ➡ Next: [Custom task templates](custom-task-templates.md)
