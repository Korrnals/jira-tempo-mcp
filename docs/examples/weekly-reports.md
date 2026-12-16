# 📝 Weekly reports

Generating the weekly work report from Tempo worklogs — the Friday ritual,
its formats, its templates, and the coverage check that keeps the report
catalog complete.

Report internals (section mapping, filename format, env vars):
[reports.md](../reports.md). Template authoring: [templates.md](../templates.md).

---

## Cases

### 1. The default weekly report

💬 **Request:**

> "It's Friday — generate my weekly report for this week."

🔧 **Tool call:**

```json
{ "name": "generate_weekly_report", "arguments": { "target_date": "2026-06-17" } }
```

⚙️ **How it works:**

- `target_date` is any date inside the target week — the generator resolves
  the week itself and renders Monday–Friday; there are no `date_from` /
  `date_to` parameters on this tool.
- The server fetches the week's Tempo worklogs, groups them by issue, maps
  known issues to stable sections (`REPORT_SECTION_MAP`), and writes the
  file; `format` defaults to `txt`.
- Unknown parameters are rejected with an explicit error — the generator
  tools validate their arguments strictly.

📄 **Template/source:** `default` — builtin Python template, always
available.

✅ **Result:** `~/.mcp/jira-tempo-mcp/reports/jdoe_2026-06-15_2026-06-19.txt`

### 2. Weekly report with a custom template

💬 **Request:**

> "Same report, but in my compact standup format."

🔧 **Tool call:**

```json
{ "name": "generate_weekly_report", "arguments": { "target_date": "2026-06-17", "template": "standup" } }
```

⚙️ **How it works:**

- The `template` parameter picks a registered template by name; run
  `list_report_templates` first to see the names, and preview the render as
  in the next case.
- The template is applied only for `format="txt"`; the `md` and `json`
  formats have their own fixed renderers and ignore `template`.
- Where `standup` comes from and how to write your own: see
  [Custom report templates](custom-report-templates.md#2-quickstart-from-the-shipped-j2-examples).

📄 **Template/source:** `standup` — a custom `.j2` file in your template
directory (`~/.config/jira-tempo-mcp/templates/` by default, overridable
with `REPORT_TEMPLATE_DIR`).

✅ **Result:** `~/.mcp/jira-tempo-mcp/reports/jdoe_2026-06-15_2026-06-19.txt`
(same canonical path — the template changes the content, not the filename).

### 3. Preview before generating

💬 **Request:**

> "Show me what the default template would produce before you write
> anything — first on sample data, then on my real week."

🔧 **Tool call:**

```json
{ "name": "preview_report_template", "arguments": { "template_name": "default", "sample_data": "default" } }
```

```json
{ "name": "preview_report_template", "arguments": { "template_name": "default", "live": true, "target_date": "2026-06-17" } }
```

⚙️ **How it works:**

- Mock mode (default) renders built-in sample worklog profiles:
  `default` (a realistic week, several issues), `minimal` (one worklog),
  `empty` (empty-state rendering) — no Jira call, no file written.
- `live=true` renders the real Tempo worklogs of the week picked by
  `target_date` — still no file written; this is also the mandatory pre-check
  before any manual report fallback.
- `sample_data` is ignored in live mode; custom `.py` templates run in
  either mode only when `REPORT_TEMPLATE_ALLOW_PY=1`.

📄 **Template/source:** any registered template — the preview renders it
in-memory.

✅ **Result:** the rendered report text in the tool response, e.g. the
`minimal` mock render:

```text
[Your Name] Отчет работы за неделю (15.06.2026 - 19.06.2026):

1. [DEVOPS-101] - "Refactor Helm release workflow"
	+ Kicked off the refactor. — 1h
```

### 4. One week, three formats

💬 **Request:**

> "I need this week's report three times: plain text for the archive,
> Markdown for the wiki, and JSON for the dashboard script."

🔧 **Tool call:**

```json
{ "name": "generate_weekly_report", "arguments": { "target_date": "2026-06-17", "format": "txt" } }
```

```json
{ "name": "generate_weekly_report", "arguments": { "target_date": "2026-06-17", "format": "md" } }
```

```json
{ "name": "generate_weekly_report", "arguments": { "target_date": "2026-06-17", "format": "json", "include_dropped": true } }
```

⚙️ **How it works:**

- The `format` parameter selects the renderer and the file extension:
  `txt` (default), `md`, or `json`.
- `txt` is the template-driven channel; `md` and `json` have fixed
  renderers.
- `include_dropped=true` adds the section-mapping diagnostics: a
  `Dropped lines (N)` section in `txt`, a `dropped` field in `json` (`md`
  always renders the structural `Dropped lines (0)`).

📄 **Template/source:** `default` for the `txt` call; fixed renderers for
`md`/`json`.

✅ **Result:**
`jdoe_2026-06-15_2026-06-19.txt`, `jdoe_2026-06-15_2026-06-19.md`,
`jdoe_2026-06-15_2026-06-19.json` in the reports directory.

### 5. Re-generate an old week

💬 **Request:**

> "The W24 report is stale — I logged more time afterwards. Regenerate it."

🔧 **Tool call:**

```json
{ "name": "generate_weekly_report", "arguments": { "target_date": "2026-06-15", "format": "md" } }
```

⚙️ **How it works:**

- Pass any date of the old week — here the Monday of W24 — and the generator
  rebuilds the report from the current Tempo data, including entries logged
  after the first run.
- Filenames are canonical (`<prefix>_<monday>_<friday>.<fmt>`), so the new
  file overwrites the old one — no duplicates accumulate.
- The prefix comes from `REPORT_FILENAME_PREFIX` (default: `JIRA_USER`);
  the author header from `REPORT_AUTHOR_NAME`.

📄 **Template/source:** `default` (builtin) unless a `template` is passed.

✅ **Result:** `~/.mcp/jira-tempo-mcp/reports/jdoe_2026-06-15_2026-06-19.md`
— overwritten in place.

### 6. Close the gap — re-generate missing weeks

💬 **Request:**

> "September 7–11 has hours but no report. Fix that and prove the catalog
> is complete."

🔧 **Tool call:**

```json
{ "name": "report_gaps", "arguments": { "since": "2026-09-01" } }
```

```json
{ "name": "generate_weekly_report", "arguments": { "target_date": "2026-09-09" } }
```

```json
{ "name": "report_gaps", "arguments": { "since": "2026-09-01" } }
```

⚙️ **How it works:**

- The first `report_gaps` finds the `missing` week; the generator call uses
  any date inside it (Wednesday `2026-09-09` here); the second
  `report_gaps` proves the week flipped to `covered` — the catalog check is
  tool-verified, never done from memory.
- Repeat the pair for every `missing` line; the scan caps at 26 weeks back.
- Read-only + one write per week — the flow never touches other weeks.

📄 **Template/source:** `default` (builtin) for the backfilled report.

✅ **Result:** the re-run ends with
`Coverage: 2 covered, 0 missing of 2 weeks with worklogs.` and the new file
`~/.mcp/jira-tempo-mcp/reports/jdoe_2026-09-07_2026-09-11.txt` on disk.

---

> 🧭 [⭐ Examples index](README.md) · [Features](../features.md) · [API](../api.md) · [Task templates](../task-templates.md) · [Русская версия](weekly-reports.ru.md)
>
> ⬅ Prev: [Time tracking](time-tracking.md) · ➡ Next: [Team reports](team-reports.md)
