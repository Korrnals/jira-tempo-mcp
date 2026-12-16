# jira-tempo-mcp — Documentation

![banner](assets/banner.svg)

MCP server for **self-hosted Jira (Server / Data Center) + Tempo Timesheets 4**.
Track time, list worklogs, and generate weekly reports from your AI agent
(Copilot, Claude, etc.) via the Model Context Protocol.

---

## 📚 Quick links

| Topic | Document | What you will learn |
| --- | --- | --- |
| ⭐ Examples | [examples/README.md](examples/README.md) (RU: [examples/README.ru.md](examples/README.ru.md)) | ready-to-copy cases for every function — with the exact requests to give your AI agent |
| ✨ Features | [features.md](features.md) | capability map — the 25 MCP tools in groups, CLI, AI specialist agent |
| 📦 Install | [installation.md](installation.md) | `python install.py`, pip, Docker, venv |
| ⚙️ Configure | [configuration.md](configuration.md) | env vars, `.env.local`, `.env`, examples |
| 🔌 MCP integration | [mcp-integration.md](mcp-integration.md) | VS Code `mcp.json`, `envFile`, workspace config |
| 🖥️ CLI | [cli.md](cli.md) | `serve`, `doctor`, `install`, `uninstall`, `update`, `install-specialist`, `--version` |
| 🌐 API (MCP tools) | [api.md](api.md) | `list_worklogs`, `create_worklog`, `generate_weekly_report`, … |
| 🏗️ Architecture | [architecture.md](architecture.md) | layers, data flow, security model |
| 📝 Reports | [reports.md](reports.md) | weekly report, section mapping, stable order |
| 🎨 Templates | [templates.md](templates.md) | custom report templates (Jinja2 + Python), context reference |
| 🐳 Deployment | [deployment.md](deployment.md) | Docker, CI gates, releases |
| 🐛 Troubleshooting | [troubleshooting.md](troubleshooting.md) | common errors and fixes |
| 📝 NOTES | [../NOTES.md](../NOTES.md) | maintainer & contributor notes — quality gates, installer flags, docs rules |

---

## 🧭 Where to start

- **First time?** → [installation.md](installation.md) → [configuration.md](configuration.md) → [mcp-integration.md](mcp-integration.md)
- **Want examples?** → [examples/README.md](examples/README.md) — ready-to-copy cases, one page per function:
  - [Time tracking](examples/time-tracking.md) — log, batch and delete worklogs
  - [Weekly reports](examples/weekly-reports.md) — personal weekly reports in txt / md / json
  - [Team reports](examples/team-reports.md) — multi-user aggregation
  - [Tasks reports](examples/tasks-reports.md) — status-grouped task reports
  - [Issue creation](examples/issue-creation.md) — issues, subtasks, links, comments
  - [Task decomposition](examples/task-decomposition.md) — parent + ordered subtasks from templates
  - [Custom report templates](examples/custom-report-templates.md) — your own `.j2` / `.py` report templates
  - [Custom task templates](examples/custom-task-templates.md) — your own YAML task templates
  - [Recipes](examples/recipes.md) — combined day-to-day scenarios
- **Already installed?** → [api.md](api.md) for the full tool reference
- **Something broken?** → [troubleshooting.md](troubleshooting.md)

---

## 🌍 Language

English is the primary language. A mirrored Russian version is available at
[README.ru.md](README.ru.md).

---

## 📄 License

MIT — see the root [README.md](../README.md#license).

---

> 🧭 [⬅ Root README](../README.md) · [⭐ Examples](examples/README.md) · [NOTES](../NOTES.md) · [CHANGELOG](../CHANGELOG.md) · [Русская версия](README.ru.md)
