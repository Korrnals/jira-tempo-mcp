# 🏗️ Architecture

Layered design: each module has a single responsibility and dependencies
flow in one direction.

---

## 🏗️ Layers

```mermaid
flowchart TD
    S[server.py<br/>MCP server + 33 tools + input validation] --> C[client.py<br/>Jira + Tempo HTTP client]
    S --> R[report.py<br/>Weekly report generator]
    S --> TR[team_report.py<br/>Team report + rate-limiting]
    S --> T[templates/<br/>Report template system]
    S --> U[utils.py<br/>Duration parsing, formatting, tz helpers]
    S --> CFG[config.py<br/>Env loading, Config model, secrets masked]
    C --> CFG
    R --> C
    R --> CFG
    R --> U
    R --> T
    TR --> C
    TR --> CFG
    TR --> T
    T --> CFG
    T --> U
```

| Layer | File | Responsibility |
| --- | --- | --- |
| MCP server | `server.py` | JSON-RPC over stdio, tool definitions, dispatch table, input validation, user-friendly errors |
| HTTP client | `client.py` | Jira REST API + Tempo Timesheets 4 API, PAT auth, TLS, no redirects, error redaction |
| Report generator | `report.py` | Weekly report: fetch worklogs, delegate rendering to the template system, write `.txt` |
| Team report | `team_report.py` | Team report: per-user worklog aggregation with semaphore-bounded concurrency and 429 retry |
| Templates | `templates/` | `ReportTemplate` protocol, `TemplateRegistry`, builtin templates, Jinja2 sandbox + Python opt-in loader |
| Config | `config.py` | Env loading via pydantic, `Config` model, secrets masked in `__repr__` |
| Utils | `utils.py` | Pure helpers: duration parsing, seconds→human formatting, timezone-aware `iso_now` |
| CLI | `cli.py` | Console entrypoint dispatcher (`serve` / `doctor` / `install` / `uninstall` / `update` / `install-specialist`, plus `--version`) |
| Installer | `install.py` | Interactive setup: venv, `.env`, VS Code `mcp.json` registration, connectivity check |

(Key files; the full layout is the source tree itself.)

---

## 🔄 Data flow

```mermaid
sequenceDiagram
    participant A as AI agent (Copilot)
    participant S as server.py
    participant C as client.py
    participant J as Jira/Tempo API
    A->>S: JSON-RPC tool call (stdin)
    S->>S: validate input (issue key, date, duration)
    S->>C: async call (JiraTempoClient)
    C->>J: HTTPS GET/POST + Bearer PAT
    J-->>C: JSON response
    C-->>S: parsed dict / raises JiraTempoError
    S-->>A: TextContent result (stdout)
```

1. The AI agent sends a JSON-RPC tool call over stdin.
2. `server.py` validates input (issue key regex, ISO date, duration tokens).
3. The handler calls `JiraTempoClient` (async `httpx`).
4. The client sends an HTTPS request with a Bearer PAT header.
5. On success, the parsed JSON is returned to the handler.
6. On error, `JiraTempoError` is raised with a redacted message.
7. The handler formats the result as a string and returns `TextContent`.

---

## ⚙️ Tool dispatch

Tools are registered in the `TOOLS` list and dispatched through a table:

```python
# All 33 tools; keys match the TOOLS list (source of truth: server.py).
_TOOL_HANDLERS: dict[str, Any] = {
    "list_worklogs": _handle_list_worklogs,
    "get_worklog": _handle_get_worklog,
    "create_worklog": _handle_create_worklog,
    "create_worklogs": _handle_create_worklogs,
    "delete_worklog": _handle_delete_worklog,
    "update_worklog": _handle_update_worklog,
    "list_work_attributes": _handle_list_work_attributes,
    "get_issue": _handle_get_issue,
    "create_issue": _handle_create_issue,
    "create_issue_link": _handle_create_issue_link,
    "list_jira_fields": _handle_list_jira_fields,
    "list_field_options": _handle_list_field_options,
    "list_projects": _handle_list_projects,
    "list_issue_types": _handle_list_issue_types,
    "add_issue_comment": _handle_add_issue_comment,
    "list_issue_transitions": _handle_list_issue_transitions,
    "transition_issue": _handle_transition_issue,
    "update_issue": _handle_update_issue,
    "list_issue_templates": _handle_list_issue_templates,
    "create_issue_from_template": _handle_create_issue_from_template,
    "list_favorite_issues": _handle_list_favorites,
    "generate_weekly_report": _handle_generate_report,
    "generate_team_report": _handle_generate_team_report,
    "list_report_templates": _handle_list_report_templates,
    "preview_report_template": _handle_preview_report_template,
    "search_users": _handle_search_users,
    "list_user_tasks": _handle_list_user_tasks,
    "list_issues_by_jql": _handle_list_issues_by_jql,
    "get_current_user": _handle_get_current_user,
    "generate_tasks_report": _handle_generate_tasks_report,
    "health_check": _handle_health_check,
    "week_status": _handle_week_status,
    "report_gaps": _handle_report_gaps,
}
```

Each handler is an `async` function that receives `(arguments, config, client)`
and returns a string. Errors are caught in `_call_tool` and mapped to
user-friendly messages via `_user_friendly_error`.

---

## 🔒 Security

### 🔑 Token handling

- **Tokens never leave the local process.** `JIRA_PAT` is read from
  environment and sent only to the Jira instance over HTTPS.
- **`.env` is gitignored** and created with permissions `0600` on POSIX.
- **Tokens are masked in logs** — `Config.__repr__` replaces `JIRA_PAT`
  with `***`.
- **Error messages are redacted** — `_redact()` strips credentials from
  URLs before logging. API error bodies are truncated to 200 characters.
- The AI agent receives only the **result** of API calls, never the token.

### 🛡️ Transport hardening

- **TLS verification is always on** (`httpx.AsyncClient(verify=True)`).
- **HTTP redirects are disabled** (`follow_redirects=False`) — prevents
  PAT leakage via a redirect to an attacker-controlled host.
- **Configurable HTTP timeout** (`JIRA_HTTP_TIMEOUT`, default 30 s).

### ✅ Input validation

- **Jira issue keys** validated against `^[A-Z][A-Z0-9]+-\d+$`.
- **Dates** validated as ISO `YYYY-MM-DD`.
- **Report `output_dir`** checked against path traversal — the resolved
  path must be inside the allowed root (`REPORT_OUTPUT_DIR` or the default `~/.mcp/jira-tempo-mcp/reports`).

### 🐳 Docker build safety

- `.dockerignore` excludes `.env`, `.env.*.local`, `.history/`, `.venv/`,
  `__pycache__/`, `.git/`, `tests/`.
- Multi-stage build — runtime image has only the installed wheel.
- Runs as non-root user `appuser` (UID 1001) with no shell.
- Secrets never baked into the image — passed at runtime via `--env-file`
  or a Kubernetes Secret.

> 💡 **Tip:** See [deployment.md](deployment.md) for Docker details.

---

## 🧪 Testing

Tests live in `tests/` (34 test files) and run under `pytest` with
`asyncio_mode = "auto"`. The table lists key files; the full layout is
the source tree itself:

| File | Covers |
| --- | --- |
| `test_config.py` | `Config` validation, env loading, secret masking |
| `test_config_diagnostics.py` | `ConfigError` messages, backend-specific remediation |
| `test_utils.py` | duration parsing, formatting, timezone helpers |
| `test_report.py` | report generation logic (unit) |
| `test_report_integration.py` | end-to-end report with mocked client |
| `test_team_report.py` | team report aggregation, concurrency, 429 retry |
| `test_tasks_report.py` | tasks report generation |
| `test_templates.py` | template registry, builtin templates |
| `test_templates_dx.py` | template developer experience (DX) helpers |
| `test_client_pagination.py` | client pagination, cursor handling |
| `test_security.py` | secret masking, redaction, path-traversal guards |
| `test_bugs_and_ux.py` | regression bugs and UX edge cases |
| `test_install.py` | installer flow (interactive) |
| `test_install_noninteractive.py` | installer `--non-interactive` path |
| `test_install_agent.py` | Copilot Chat agent install / uninstall |

The canonical CI gate is `make ci` — it runs four stages in order:
`ruff check .` → `mypy src` → `pytest -q` → `python -m build`. The Python
floor is `>=3.11` (`pyproject.toml`); formatting is gated separately via
`make format-check`. **GitHub Actions are disabled in this environment**
(billing-locked), so a green `make ci` is the merge/release signal. See
[deployment.md](deployment.md#-cicd) for details.

---

## ➡️ Next steps

- 🌐 [api.md](api.md) — the 33 MCP tools
- 🐳 [deployment.md](deployment.md) — Docker, CI/CD, release
- ⚙️ [configuration.md](configuration.md) — env vars and secret handling

---

> 🧭 [⬅ Documentation index](README.md) · [⭐ Examples](examples/README.md) · [API](api.md) · [Configuration](configuration.md) · [Troubleshooting](troubleshooting.md) · [Русская версия](architecture.ru.md)
