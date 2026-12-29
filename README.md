# jira-tempo-mcp

![banner](docs/assets/banner.svg)

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](#license)
[![Docker](https://img.shields.io/badge/docker-ghcr.io-blue.svg)](https://github.com/Korrnals/jira-tempo-mcp/pkgs/container/jira-tempo-mcp)

MCP server for **self-hosted Jira (Server / Data Center) + Tempo Timesheets 4**.
Track time, list worklogs, and generate weekly reports — all from your AI agent
(Copilot, Claude, etc.) via the Model Context Protocol.

> [!TIP]
> 📚 **Looking for examples?** The [Examples section](docs/examples/README.md) has ready-to-copy cases for every function — time tracking, reports, task decomposition, templates — with the exact requests to give your AI agent.

> 📖 **Русская версия:** [README.ru.md](README.ru.md)

## 📚 Documentation

| Document | Description |
|----------|---------|
| ⭐ **[Examples](docs/examples/README.md)** | **Ready-to-copy cases for every function — time tracking, reports, task decomposition, templates (RU: [docs/examples/README.ru.md](docs/examples/README.ru.md))** |
| [Quick start](#-quick-start) | Install and generate the first report in under a minute (below in this README) |
| [Installation](docs/installation.md) | Setup and installation guide |
| [API Reference](docs/api.md) | Full MCP tool reference with parameters and examples |
| [Agent docs (JTM_AGENT.md)](copilot-integration/JTM_AGENT.md) | The JTM report agent: 7-type report matrix, scenarios, rules |
| [Deployment](docs/deployment.md) | Docker and deployment options |
| [Features](docs/features.md) | Capability map — what the 30 MCP tools, the CLI, and the agent do |
| [NOTES](NOTES.md) | Maintainer & contributor notes — quality gates, installer flags, docs rules |
| [Configuration](docs/configuration.md) | Environment variables reference |
| [Reports](docs/reports.md) | Report formats (txt, md, json) and templates |
| [Templates](docs/templates.md) | Custom report templates reference (Jinja2 + Python) |
| [Task templates](docs/task-templates.md) | Task templates reference (parent issue + child subtasks from YAML) |
| [Architecture](docs/architecture.md) | Project architecture and design decisions |
| [CLI](docs/cli.md) | Command-line interface reference |
| [Troubleshooting](docs/troubleshooting.md) | Common issues and solutions |
| [MCP Integration](docs/mcp-integration.md) | Integration with MCP clients (VS Code, etc.) |
| [CHANGELOG](CHANGELOG.md) | Release history |

---

## 📋 Features

One package, three faces: an **MCP server** with **30 tools**, a **CLI**
(`jira-tempo-mcp`), and a standalone **AI report agent** (JTM).

| Group | Tools | What you get |
| --- | --- | --- |
| 🔍 Reading & inspection | 12 | issue metadata, JQL search, worklog lookups, favorite issues, user tasks, user search, Tempo work attributes, field options, projects & issue types |
| ⏱️ Time tracking | 4 | create single / batch worklogs (per-entry attributes), correct or delete a worklog (owner-confirmed) |
| 🧩 Issues, templates & decomposition | 6 | create and link issues, field discovery, comments, task templates → parent issue + ordered subtasks |
| 📊 Reports | 7 | weekly / team / tasks reports in `txt` / `md` / `json`, week status, gap detection, template list & preview |
| 🩺 Diagnostics | 1 | connectivity and API health check (read-only) |

Capability map: [docs/features.md](docs/features.md) ·
Full per-tool reference: [docs/api.md](docs/api.md).

---

## 🚀 Quick start

**Install (one command):**

```bash
curl -fsSL https://raw.githubusercontent.com/Korrnals/jira-tempo-mcp/main/scripts/install.sh | bash
```

Or from the package indexes:

```bash
pip install jira-tempo-mcp      # PyPI
npm i -g jira-tempo-mcp         # npm wrapper (installs the Python package)
```

Then configure credentials + VS Code and install the report agent
(works on wheel/pip installs too — no git clone needed):

```bash
jira-tempo-mcp install             # writes .env.local, registers the MCP server in mcp.json
jira-tempo-mcp install-specialist  # installs the JTM agent into AI harnesses
```

> 💡 **Tip:** the installer is idempotent, never requires `sudo`, and installs
> the standalone **JTM: Jira Tempo Reports** agent by default (`--no-agent`
> skips it — see [§JTM Agent](#-jtm-agent-standalone-copilot-chat-agent)).
> Non-interactive runs: `--non-interactive --jira-base-url ... --jira-user ... --jira-pat ...`.

**Update / uninstall:**

```bash
jira-tempo-mcp update    # pip upgrade (wheel) — or git pull + reinstall (editable)
```

Full uninstall (MCP server + Copilot Chat agent + skill):
`curl -fsSL https://raw.githubusercontent.com/Korrnals/jira-tempo-mcp/main/scripts/install.sh | bash -- --uninstall`,
or `python install.py uninstall` from a clone. Agent only (the MCP server
stays): `python install.py --uninstall-agent`.

**Docker:**

```bash
cp .env.example .env  # fill in JIRA_BASE_URL, JIRA_USER, JIRA_PAT (chmod 600, gitignored)
docker run -i --rm --env-file .env ghcr.io/korrnals/jira-tempo-mcp:0.11.0
# or docker compose (docker-compose.yml at repo root): docker compose up -d
```

> **Note (containers):** the ghcr channel is active — **0.11.0** and
> **latest** are published by the maintainer's release pipeline after
> tagging; primary channels remain PyPI and npm. Pin `:0.11.0` for
> reproducibility; `:latest` tracks the newest release.

---

## ⚙️ Configuration

All configuration is via environment variables. Required:

| Variable | Description |
| --- | --- |
| `JIRA_BASE_URL` | Jira base URL (no trailing slash) |
| `JIRA_USER` | Jira username (login) |
| `JIRA_PAT` | Personal Access Token — 🔑 **never commit this** |

Optional: `JIRA_TIMEZONE`, `TEMPO_API_TOKEN`, `LOG_LEVEL`, `JIRA_HTTP_TIMEOUT`,
report-related vars (`REPORT_*`), and task-template overrides
(`JTM_TEMPLATES_DIR`).

Full reference: [docs/configuration.md](docs/configuration.md).

## 🔌 MCP integration

The server runs over **stdio** and is registered in VS Code `mcp.json`:

```json
{
  "servers": {
    "jira-tempo": {
      "command": "${workspaceFolder}/.venv/bin/python",
      "args": ["-m", "jira_tempo_mcp.server"],
      "envFile": "/home/your-username/.config/Code/User/.env.local",
      "env": {
        "JIRA_BASE_URL": "https://jira.example.com",
        "JIRA_USER": "your-username",
        "PYTHONPATH": "${workspaceFolder}/src"
      }
    }
  }
}
```

> 💡 **Tip:** use **absolute paths** for `envFile` — `~` does not work in
> sandboxed environments (distrobox, snap, containers). On a wheel/pip install
> point `command` at the `jira-tempo-mcp` console script (`args: ["serve"]`,
> no `PYTHONPATH`). `jira-tempo-mcp install` writes the entry for you.

Full guide, including non-VS Code harnesses:
[docs/mcp-integration.md](docs/mcp-integration.md).

<details>
<summary><b>🖥️ CLI</b></summary>

```text
jira-tempo-mcp                  # start the MCP server (default)
jira-tempo-mcp doctor           # local environment diagnostics (read-only)
jira-tempo-mcp install          # interactive installer
jira-tempo-mcp update           # self-update (pip upgrade / git pull)
jira-tempo-mcp install-specialist  # install the JTM agent into AI harnesses
```

Full reference: [docs/cli.md](docs/cli.md).

</details>

<details>
<summary><b>🔒 Security</b></summary>

- **🔑 Tokens never leave the local process** — `JIRA_PAT` is sent only to your
  Jira instance over HTTPS.
- **🛡️ TLS verification always on**, **HTTP redirects disabled**
  (`follow_redirects=False`) — prevents PAT leakage via redirect.
- **👁️ Tokens masked in logs** — `Config.__repr__` replaces `JIRA_PAT` with `***`.
- **✅ Input validation** — issue keys, dates, and `output_dir` (path traversal
  guard) are validated before any API call.
- **🐳 Docker** — multi-stage build, non-root user, secrets never baked in.

Full model: [docs/architecture.md#security](docs/architecture.md#-security).

</details>

<details>
<summary><b>🛠️ Development</b></summary>

The canonical quality gate is `make ci` (lint + typecheck + test + build) —
GitHub Actions are disabled in this repo, so a green `make ci` is the merge
signal. Worktree/venv strategy, installer flags, and docs rules: [NOTES.md](NOTES.md).

</details>

## 🤖 JTM Agent (standalone Copilot Chat agent)

A standalone AI agent that produces Jira/Tempo worklog reports predictably by
calling the `jira-tempo` MCP generators. IDE-agnostic knowledge
([copilot-integration/JTM_AGENT.md](copilot-integration/JTM_AGENT.md) —
7-type report matrix, scenarios, rules), thin VS Code Copilot Chat wrapper
on top. Two skills ship with it: the reports picker flow and the
**tracking-style profile** (issue #57) — the agent learns how you track
time (read-only), persists a reusable `profile-<username>.md`, asks the
mandatory first-run questions, and writes worklogs in your style behind the
per-day confirmation table.

**One-click flow:** open Copilot Chat → pick **JTM: Jira Tempo Reports** →
click **📊 Недельный отчёт (по умолчанию)** for the weekly report (basic +
txt + current week + current user). Ambiguities resolve via a graphical
picker (`vscode_askQuestions`).

**Reinstall into any supported harness** (Copilot Chat, ZCode, Claude Code,
pi, Hermes, OpenCode; `codex` unsupported — skills-only harnesses get no
agents file, VS Code would show a duplicate picker entry):

```bash
jira-tempo-mcp install-specialist            # all supported harnesses
jira-tempo-mcp install-specialist --remove   # uninstall
```

<details>
<summary><b>What installs where</b></summary>

`python install.py` installs the agent by default:

- `~/.copilot/agents/jtm-jira-tempo-reports.agent.md` — the VS Code Copilot Chat agent.
- `~/.copilot/skills/jira-tempo-reports/SKILL.md` — the VS Code-specific skill (interactive picker flow).
- `~/.copilot/skills/jira-tempo-tracking-profile/SKILL.md` — the tracking-style profile skill (issue #57).
- `~/.copilot/skills/…/JTM_AGENT.md` — the universal knowledge doc (a copy rides next to each skill).

Full harness table and flags: [docs/cli.md](docs/cli.md#-install-specialist).
Skip the agent: `--no-agent`; remove only the agent: `--uninstall-agent`.

</details>

<details>
<summary><b>Other harnesses (Cursor, Claude Code, Continue, Aider)</b></summary>

| Harness | MCP tools | Knowledge doc |
|---|---|---|
| VS Code Copilot Chat | auto-registered via `install.py` | auto-installed into `~/.copilot/skills/` |
| Cursor | add `jira-tempo` to `.cursor/mcp.json` | point Cursor rules at `JTM_AGENT.md` |
| Claude Code | add `jira-tempo` to `~/.claude/mcp.json` | reference `JTM_AGENT.md` in `CLAUDE.md` |
| Continue | add `jira-tempo` to `~/.continue/config.json` | reference `JTM_AGENT.md` in config |
| Aider / other MCP clients | per-client MCP config | pass `JTM_AGENT.md` as a context file |

The MCP server entry for non-VS Code harnesses: copy the `mcp.json` entry
the installer writes (see [§MCP integration](#-mcp-integration)).

</details>

**What the agent does NOT do:**

- Bulk issue management (batch edit, move, transition) — write flows are scoped to worklogs and issue creation from templates or task decomposition.
- Analytics beyond raw worklog aggregation (trends, forecasting).
- Custom template authoring (writing `.py`/`.j2` template files).

---

## 🎨 Custom templates

Since v0.2.0 `jira-tempo-mcp` supports **custom report templates**: drop a
`.j2` file in a directory and it becomes selectable by name — no code change,
no restart beyond reloading the MCP server config.

**Quickstart (3 steps):**

1. Create the template directory: `mkdir -p ~/.config/jira-tempo-mcp/templates/`
2. Add a `.j2` template — copy the ready-made example from this repo:
   `cp examples/templates/standup.j2 ~/.config/jira-tempo-mcp/templates/`
3. Generate a report with it: `list_report_templates` to see what's
   available, then `generate_weekly_report(template="standup")`.

**Preview before generating:** `preview_report_template(template_name="standup",
sample_data="default")` renders on built-in **mock worklogs** — no Jira/Tempo
call, no file written. Profiles: `default`, `minimal`, `empty`.

<details>
<summary><b>Where templates live & engine details</b></summary>

Single default template directory on every OS:
`~/.config/jira-tempo-mcp/templates/` (override via `REPORT_TEMPLATE_DIR`).
Two engines:

- **Jinja2** (`.j2`) — recommended; runs in a `SandboxedEnvironment` (unsafe
  constructs like `{{ config.__class__ }}` are blocked).
- **Python** (`.py`) — **opt-in only** via `REPORT_TEMPLATE_ALLOW_PY=1`; runs
  arbitrary code — load only trusted files.

</details>

📖 **Full author reference** (context variables, worklog fields, Jinja2
filters, Python protocol, security model): [docs/templates.md](docs/templates.md).
Builtin examples and the rendered-output gallery:
[docs/reports.md](docs/reports.md#-custom-templates).

---

##  License

MIT

---

> 🧭 [Documentation index](docs/README.md) · [⭐ Examples](docs/examples/README.md) · [NOTES](NOTES.md) · [CHANGELOG](CHANGELOG.md) · [Русская версия](README.ru.md)
