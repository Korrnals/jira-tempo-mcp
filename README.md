# jira-tempo-mcp

![banner](docs/assets/banner.svg)

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](#license)
[![Docker](https://img.shields.io/badge/docker-ghcr.io-blue.svg)](https://github.com/Korrnals/jira-tempo-mcp/pkgs/container/jira-tempo-mcp)

MCP server for **self-hosted Jira (Server / Data Center) + Tempo Timesheets 4**.
Track time, list worklogs, and generate weekly reports — all from your AI agent
(Copilot, Claude, etc.) via the Model Context Protocol.

> 📖 **Русская версия:** [README.ru.md](README.ru.md)

## 📚 Documentation

| Document | Description |
|----------|---------|
| ⭐ **[Examples of working with MCP](docs/examples-mcp.md)** | **Ready-to-copy examples of typical tool calls — the fastest way to see the server in action** |
| [Quick start](#-quick-start) | Install and generate the first report in under a minute (below in this README) |
| [Installation](docs/installation.md) | Setup and installation guide |
| [API Reference](docs/api.md) | Full MCP tool reference with parameters and examples |
| [Agent docs (JTM_AGENT.md)](copilot-integration/JTM_AGENT.md) | The JTM report agent: 7-type report matrix, scenarios, rules |
| [Deployment](docs/deployment.md) | Docker and deployment options |
| [CHANGELOG](CHANGELOG.md) | Release history |
| [Features](docs/features.md) | Capability map — what the 25 MCP tools, the CLI, and the agent do |
| [Configuration](docs/configuration.md) | Environment variables reference |
| [Reports](docs/reports.md) | Report formats (txt, md, json) and templates |
| [Templates](docs/templates.md) | Custom report templates reference (Jinja2 + Python) |
| [Task templates](docs/task-templates.md) | Task templates reference (parent issue + child subtasks from YAML) |
| [Architecture](docs/architecture.md) | Project architecture and design decisions |
| [CLI](docs/cli.md) | Command-line interface reference |
| [Troubleshooting](docs/troubleshooting.md) | Common issues and solutions |
| [MCP Integration](docs/mcp-integration.md) | Integration with MCP clients (VS Code, etc.) |

---

## 📋 Features

The flat list of all 25 tools is below. For a grouped capability map —
reading, time tracking, template decomposition, reports, CLI, agent — see
[docs/features.md](docs/features.md).

| Tool | What it does |
| --- | --- |
| `list_worklogs` | List Tempo worklogs for a date range or single day |
| `get_worklog` | Get a single worklog by Tempo ID |
| `create_worklog` | Track time on a Jira issue with a comment |
| `create_worklogs` | Track time in batch — up to 20 worklogs per call (write, not idempotent) |
| `delete_worklog` | Delete a worklog (undo mis-tracked time) |
| `get_issue` | Get Jira issue metadata (summary, status, project; custom fields opt-in) |
| `create_issue` | Create a new Jira issue (optionally a subtask via parent key, with estimate and custom fields) |
| `create_issue_link` | Link two existing issues with a typed link (default `Blocks`) |
| `list_jira_fields` | List Jira field definitions (read-only discovery, custom fields by default) |
| `add_issue_comment` | Add a comment to an existing Jira issue |
| `list_issue_templates` | List available task templates (builtin + user overrides) |
| `create_issue_from_template` | Create a parent issue plus ordered child subtasks from a task template (or attach children to an existing parent) |
| `list_favorite_issues` | List favorite issues for the current user |
| `search_users` | Search Jira users by name, surname, or username |
| `list_user_tasks` | Get tasks assigned to a Jira user with status, priority, comments |
| `generate_weekly_report` | Generate a weekly report (txt/md/json) from Tempo worklogs |
| `generate_team_report` | Generate a team report (txt/md/json) for multiple Jira users |
| `generate_tasks_report` | Generate a tasks report (md/txt/json) grouped by status |
| `report_gaps` | Detect weeks with worklogs but no saved report file (read-only) |
| `week_status` | Show the current week status: days tracked, logged hours vs an 8h day (read-only) |
| `health_check` | Run connectivity and API probes (read-only diagnostics) |
| `list_issues_by_jql` | Search Jira issues by a JQL query (read-only, max 100) |
| `get_current_user` | Get info about the authenticated user (PAT owner) |
| `preview_report_template` | Preview a report template rendered with sample data |
| `list_report_templates` | List available report templates (builtin + custom) |

Since v0.2.0 the server supports **team reports** (per-user aggregation with
rate-limiting) and **custom report templates** (Jinja2 sandbox + opt-in Python).
Since v0.3.0 all report generators support **three output formats**: `txt`
(plain text), `md` (Markdown with tables and emojis), and `json` (structured
JSON). See [docs/reports.md](docs/reports.md) for details.

See [docs/api.md](docs/api.md) for the full tool reference with parameters and
examples.

---

## 🚀 Quick start

Get up and running in under a minute:

**Install (one command):**

```bash
curl -fsSL https://raw.githubusercontent.com/Korrnals/jira-tempo-mcp/main/scripts/install.sh | bash
```

Or from the package indexes once published:

```bash
pip install jira-tempo-mcp      # PyPI
npm i -g jira-tempo-mcp         # npm wrapper (installs the Python package)
```

Then configure credentials + VS Code (works on wheel/pip installs too — no git clone needed):

```bash
jira-tempo-mcp install    # writes .env.local, registers the MCP server in mcp.json, installs the specialist
```

In a git checkout the same command drives the full repo installer (`install.py`); non-interactive runs take values from flags/env vars (`--non-interactive --jira-base-url ... --jira-user ... --jira-pat ...`).

Then install the report specialist into your AI harness (or skip — the CLI lists supported ones):

```bash
jira-tempo-mcp install-specialist
```

**Update to the latest version:**

```bash
jira-tempo-mcp update    # pip upgrade (wheel) — or git pull + reinstall (editable)
```

This downloads and runs the interactive installer, which:

- ✅ Checks Python 3.11+ and pip
- ✅ Clones the repo and creates a venv
- ✅ Installs the package
- ✅ Guides you through Jira credentials setup
- ✅ Registers the MCP server in VS Code (user + workspace)
- ✅ Installs the standalone **JTM: Jira Tempo Reports** Copilot Chat agent by default (skip with `--no-agent`) — see [§JTM Agent](#-jtm-agent-standalone-copilot-chat-agent) for details

> 💡 **Tip:** The installer never requires `sudo` — everything lives in user space.
> It's idempotent: re-running updates without clobbering existing config.

**Uninstall:**

```bash
# Remove everything (MCP server + Copilot Chat agent + skill):
curl -fsSL https://raw.githubusercontent.com/Korrnals/jira-tempo-mcp/main/scripts/install.sh | bash -- --uninstall
# …or from a local clone:
python install.py uninstall

# Remove ONLY the Copilot Chat agent (keep the MCP server):
python install.py --uninstall-agent
```

The full uninstall removes the VS Code `mcp.json` entry, the Copilot Chat agent + skill + knowledge doc, and optionally the `.env.local` Jira credentials and the pip package (it asks before removing those). The agent-only removal leaves the MCP server fully functional — use it if you installed the agent but decided you do not want it.

**Docker:**

```bash
# Option A — docker run with an .env file (chmod 600, gitignored):
cp .env.example .env  # fill in JIRA_BASE_URL, JIRA_USER, JIRA_PAT
docker run -i --rm --env-file .env ghcr.io/korrnals/jira-tempo-mcp:0.10.1
> **Note (containers):** the ghcr container channel is active again — **0.10.1** and **latest** were published to ghcr on 2026-12-15; primary install channels remain PyPI and npm. On upgrade, pull the newer image tag.

# Option B — docker compose (uses docker-compose.yml at repo root):
docker compose up -d
docker compose logs -f jira-tempo-mcp
# drive the server via stdio:
docker compose run --rm -T jira-tempo-mcp
```

The image is published to ghcr for every release: `ghcr.io/korrnals/jira-tempo-mcp:<version>` and `:latest`. Pin to a version tag (e.g. `:0.10.1`) for reproducibility; use `:latest` to track the newest release.

> ⚠️ **Warning:** The install script URL works once the repository is public.
> Until then, clone manually and run `python install.py`.

---

<details>
<summary><b>🔧 From source (development)</b></summary>

The interactive installer creates a venv, writes `.env`, registers the MCP
server in VS Code, and optionally verifies Jira connectivity:

```bash
cd jira-tempo-mcp
python install.py
```

Or install from source:

```bash
git clone https://github.com/Korrnals/jira-tempo-mcp.git
cd jira-tempo-mcp
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
jira-tempo-mcp serve
```

Or run via Docker:

```bash
docker run -i --rm \
  --env-file .env \
  ghcr.io/korrnals/jira-tempo-mcp:latest
```

Full installation paths: [docs/installation.md](docs/installation.md).

</details>

---

## ⚙️ Configuration

All configuration is via environment variables. Required:

| Variable | Description |
| --- | --- |
| `JIRA_BASE_URL` | Jira base URL (no trailing slash) |
| `JIRA_USER` | Jira username (login) |
| `JIRA_PAT` | Personal Access Token — 🔑 **never commit this** |

Optional: `JIRA_TIMEZONE`, `TEMPO_API_TOKEN`, `LOG_LEVEL`, `JIRA_HTTP_TIMEOUT`,
and report-related vars (`REPORT_*`).

Full reference: [docs/configuration.md](docs/configuration.md).

---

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

> 💡 **Tip:** Always use **absolute paths** for `envFile` — `~` does not work in
> sandboxed environments (distrobox, snap, containers).

**Wheel / pip install** (`pip install jira-tempo-mcp`): point the entry at the
console script instead — no `PYTHONPATH`, no repo checkout needed:

```json
{
  "servers": {
    "jira-tempo": {
      "command": "/home/your-username/.local/bin/jira-tempo-mcp",
      "args": ["serve"],
      "envFile": "/home/your-username/.config/Code/User/.env.local"
    }
  }
}
```

> 💡 **Tip:** `jira-tempo-mcp install` writes this entry for you — on wheel/pip
> installs too (command points at the running interpreter, `envFile` at the
> user-level `.env.local`). The manual example below is a fallback for
> non-VS Code harnesses or hand-rolled setups.

Full guide: [docs/mcp-integration.md](docs/mcp-integration.md).

---

<details>
<summary><b>🖥️ CLI</b></summary>

```text
jira-tempo-mcp                  # start the MCP server (default)
jira-tempo-mcp serve            # start the MCP server
jira-tempo-mcp doctor           # local environment diagnostics (read-only)
jira-tempo-mcp install          # interactive installer
jira-tempo-mcp uninstall        # reverse the installation
jira-tempo-mcp update           # self-update (pip upgrade / git pull)
jira-tempo-mcp install-specialist  # install the JTM agent into AI harnesses
jira-tempo-mcp --version        # show version
```

Full reference: [docs/cli.md](docs/cli.md).

</details>

---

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

---

<details>
<summary><b>🛠️ Development</b></summary>

The canonical quality gate for this repo is the local `make` suite — GitHub
Actions are intentionally disabled here, so `make ci` is what every change
must pass before merge. It runs linting, type-checking, tests, and the build in
one command.

```sh
make ci            # full quality gate — lint + typecheck + test + build
make ci-sdk-floor  # floor gate: full suite against mcp==2.0 in a throwaway venv
make lint          # ruff
make typecheck     # mypy
make test          # pytest
make build         # python -m build (sdist + wheel)
```

### Worktree venv strategy

Each worktree gets its **own real venv** — never share or symlink a venv
between checkouts (a shared venv breaks the editable install of the other
checkout and can leak packages across products):

```sh
uv venv --python /usr/bin/python3 .venv
uv pip install --python .venv/bin/python -e '.[dev] build'
```

The bare minimum for running from source without a venv is
`PYTHONPATH=src`.

**Never commit `.venv`.** In v0.7.0 an accidental `.venv` **symlink** was
committed: the gitignore pattern `.venv/` (trailing slash) matches
directories only and did not catch symlinks — the pattern is now plain
`.venv`. If you work in a distrobox, note that `make` may not be the
distrobox one: use `/usr/bin/make` explicitly when in doubt.

</details>

---

## 🤖 JTM Agent (standalone Copilot Chat agent)

This repo ships a standalone AI agent that produces Jira/Tempo worklog reports predictably by calling the `jira-tempo` MCP generators. It is IDE-agnostic in its knowledge, with a thin VS Code Copilot Chat wrapper for one-click report generation.

### What installs where

`python install.py` installs the agent by default:
- `~/.copilot/agents/jtm-jira-tempo-reports.agent.md` — the VS Code Copilot Chat agent.
- `~/.copilot/skills/jira-tempo-reports/SKILL.md` — the VS Code-specific skill (interactive picker flow).
- `~/.copilot/skills/jira-tempo-reports/JTM_AGENT.md` — the universal knowledge doc (7-type report matrix, scenarios, rules).

The wheel-installed package can re-install the specialist into this or other
harnesses (Copilot Chat, ZCode, Claude Code, pi, Hermes, OpenCode — `codex`
unsupported) at any time, no git clone needed. Skills-only harnesses
(`claude`, `pi`, `hermes`, `opencode`) install no agents file — VS Code
cross-scans the Claude agents dir, an extra agent file there would show a
duplicate picker entry. `update` auto-refreshes the specialist into the
recorded harnesses after each successful upgrade:

```bash
jira-tempo-mcp install-specialist            # all supported harnesses
jira-tempo-mcp install-specialist --remove   # uninstall
```

Full harness table and flags: [docs/cli.md](docs/cli.md#-install-specialist).

A loud announcement block at the end of `install.py` confirms the install. To skip the agent: `python install.py --no-agent`. To remove only the agent: `python install.py --uninstall-agent`.

### VS Code Copilot Chat (one-click)

After install, open Copilot Chat, pick the agent **JTM: Jira Tempo Reports**, and click **📊 Недельный отчёт (по умолчанию)** for the one-click weekly report (basic + txt + current week + current user). The agent uses a graphical picker (`vscode_askQuestions`) for ambiguity resolution.

<details>
<summary><b>Other harnesses (Cursor, Claude Code, Continue, Aider) — click to expand</b></summary>

The universal knowledge doc `JTM_AGENT.md` (in `copilot-integration/`) is IDE-agnostic. Any MCP-capable agent reads it as context. Typical setup:

| Harness | MCP tools | Knowledge doc | Picker UI |
|---|---|---|---|
| VS Code Copilot Chat | auto-registered via `install.py` | auto-installed into `~/.copilot/skills/jira-tempo-reports/` | `vscode_askQuestions` (graphical) |
| Cursor | add `jira-tempo` to `.cursor/mcp.json` (same server entry as VS Code mcp.json) | point Cursor rules at `JTM_AGENT.md` | prose questions (no GUI picker) |
| Claude Code | add `jira-tempo` to `~/.claude/mcp.json` | reference `JTM_AGENT.md` in `CLAUDE.md` | prose questions |
| Continue | add `jira-tempo` to `~/.continue/config.json` MCP section | reference `JTM_AGENT.md` in config | prose questions |
| Aider / other MCP clients | per-client MCP config | pass `JTM_AGENT.md` as a context file (`--read JTM_AGENT.md` for Aider) | prose questions |

The MCP server entry for non-VS Code harnesses (copy from the VS Code mcp.json the installer writes):
```json
{
  "jira-tempo": {
    "command": "/path/to/your/venv/bin/python",
    "args": ["-m", "jira_tempo_mcp.server"],
    "env": { "PYTHONPATH": "/path/to/this/repo/src" }
  }
}
```
Point `PYTHONPATH` at this repo's `src/` so the package is importable. Provide `JIRA_BASE_URL`, `JIRA_USER`, `JIRA_PAT` via env vars or an env file per your harness.

</details>

### What the agent does NOT do

- Bulk issue management (batch edit, move, transition) — write flows are scoped to worklogs and issue creation from templates or task decomposition.
- Analytics beyond raw worklog aggregation (trends, forecasting) — out of scope.
- Custom template authoring (writing `.py`/`.j2` template files) — out of scope.

See `JTM_AGENT.md` for the full 7-type report matrix, parameter semantics, and work scenarios.

---

## 🎨 Custom templates

Since v0.2.0 `jira-tempo-mcp` supports **custom report templates**. Drop a
`.j2` file in a directory and it becomes selectable by name — no code change,
no restart beyond reloading the MCP server config.

### Quickstart (3 steps)

1. **Create the template directory:**

   ```bash
   mkdir -p ~/.config/jira-tempo-mcp/templates/
   ```

2. **Add a `.j2` template.** Copy the ready-made example from this repo as a
   starting point:

   ```bash
   cp examples/templates/standup.j2 ~/.config/jira-tempo-mcp/templates/
   ```

3. **Generate a report with it** via the MCP tools:

   - `list_report_templates` — see available templates (builtin + custom, with
     type `Jinja2`/`Python`).
   - `generate_weekly_report(template="standup")` — generate with the chosen
     template.

### Preview before generating

The `preview_report_template` tool renders a template on built-in **mock
worklogs** — no Jira/Tempo call, no file written. Three sample-data profiles
are available:

| `sample_data` | What it shows |
| --- | --- |
| `default` | Several realistic worklogs with varied times (default) |
| `minimal` | A single worklog |
| `empty` | No worklogs — tests empty-state rendering |

```
preview_report_template(template_name="standup", sample_data="default")
```

<details>
<summary><b>Where templates live & engine details</b></summary>

There is a single default template directory — the same on every OS
(Linux, macOS, Windows):

```text
~/.config/jira-tempo-mcp/templates/
```

Override it via `REPORT_TEMPLATE_DIR`.

Two engines are supported:

- **Jinja2** (`.j2`) — recommended. Runs in a `SandboxedEnvironment` (safe:
  unsafe constructs like `{{ config.__class__ }}` are blocked).
- **Python** (`.py`) — **opt-in only** via `REPORT_TEMPLATE_ALLOW_PY=1`. Runs
  arbitrary code — load only trusted files.

</details>

📖 **Full author reference** (context variables, worklog fields, Jinja2
filters, Python protocol, security model): [docs/templates.md](docs/templates.md).
For builtin template examples and the rendered-output gallery, see
[docs/reports.md](docs/reports.md#-custom-templates).

---

##  License

MIT

---

## 🛠 CI / Релизы — кластерный конвейер `release-pipeline`

Этот проект подключён к общему кластерному конвейеру релизов (the cluster
release pipeline; K3s `<cluster-context>`, namespace `release-pipeline`).
GitHub Actions не используется (биллинг аккаунта заблокирован) — конвейер и
есть штатный путь релизов. Релизный артефакт подписывается трёхслойно:
SHA256 → SBOM → cosign → GPG.

**Релиз новой версии:**
1. `VERSION` → релизный коммит (конвенция репо) → тег `vX.Y.Z` → push.
2. Обновить версию проекта в `projects[]` файла
   `<cache-dir>/release-pipeline-values.yaml` и применить:
   ```bash
   helm upgrade --install release-pipeline \
     <chart-checkout>/release-pipeline \
     --kube-context <cluster-context> -n release-pipeline \
     -f <cache-dir>/release-pipeline-values.yaml
   ```
3. Наблюдение: `kubectl --context <cluster-context> -n release-pipeline get jobs`,
   логи: `kubectl ... logs -f job/release-<proj>-<ver>`.

Подробности (типы проектов, kaniko-контейнеры, teardown): README конвейера
(приватный кластерный репозиторий).
