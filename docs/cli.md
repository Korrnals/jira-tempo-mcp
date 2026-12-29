# 🖥️ CLI reference

The `jira-tempo-mcp` console script dispatches between the MCP server, the
interactive installer, the uninstaller, the self-update command, the
specialist installer, and the local diagnostics tool.

---

## 🖥️ Commands

```text
jira-tempo-mcp                  # start the MCP server (default = serve)
jira-tempo-mcp serve            # start the MCP server (stdio)
jira-tempo-mcp doctor           # local environment diagnostics (read-only)
jira-tempo-mcp install          # installer (git checkout: venv + .env; wheel: .env.local + mcp.json)
jira-tempo-mcp uninstall        # reverse the installation
jira-tempo-mcp update           # self-update the installed package
jira-tempo-mcp install-specialist  # install the JTM specialist skill into AI harnesses
jira-tempo-mcp --version        # show version
jira-tempo-mcp --help           # show usage
```

---

## 🚀 `serve`

Starts the MCP server over stdio. Reads JSON-RPC from stdin, writes to
stdout, logs to stderr. This is the default when no subcommand is given.

```bash
# from inside the venv
jira-tempo-mcp serve

# or via the package module
python -m jira_tempo_mcp.server
```

The server reads configuration from environment variables / `.env` at
startup. See [configuration.md](configuration.md).

---

## 📦 `install`

Two modes, picked automatically:

- **Git checkout (editable install)** — runs the repo's interactive installer
  (`install.py`). Creates a venv, writes `.env`, registers the MCP server in
  VS Code `mcp.json`, and optionally verifies Jira connectivity.
- **Wheel / pip install** — runs the built-in configurator
  (`jira_tempo_mcp.installer`): writes the VS Code user-level `.env.local`
  (credentials, merged, chmod 600), registers `jira-tempo` in user `mcp.json`
  (backup first; `command` = the running interpreter + `-m jira_tempo_mcp.server`,
  `envFile` = absolute `.env.local` path), installs the JTM specialist, and
  performs a read-only connectivity check (`/myself` — failure-tolerant, a
  unreachable Jira never fails the install). No git clone needed.

```bash
jira-tempo-mcp install
# in a git checkout equivalent to:
python install.py
```

Settings priority (both modes): CLI flag → env var → existing `.env.local`
value → interactive prompt with default. Secrets (PAT) are entered via
hidden input and never printed.

See [installation.md](installation.md) for the full walkthrough.

### 🔧 Installer flags

Flags shared by both modes (useful in CI, headless setups, or when re-running
only part of the setup):

| Flag | Effect |
| --- | --- |
| `-n` / `--non-interactive` / `--yes` | Run without prompts; take values from flags / env vars / defaults |
| `--no-agent` | Skip the agent/specialist installation (installs by default) |
| `--skip-vscode` | Skip VS Code `mcp.json` registration (only write `.env.local`) |
| `--jira-base-url` | Override `JIRA_BASE_URL` (default: env var) |
| `--jira-user` | Override `JIRA_USER` (default: env var) |
| `--jira-pat` | Override `JIRA_PAT` (default: env var) |
| `--jira-timezone` | Override `JIRA_TIMEZONE` (default: `Europe/Moscow`) |
| `--log-level` | Override `LOG_LEVEL` (default: `INFO`) |

Wheel-mode extras:

| Flag | Effect |
| --- | --- |
| `--skip-check` | Skip the read-only Jira connectivity check (on by default, failure-tolerant) |

`install.py`-only flags (editable flow):

| Flag | Effect |
| --- | --- |
| `--register-only` | Skip venv/pip — only write `.env.local` and register in `mcp.json` |
| `--uninstall-agent` | Remove only the Copilot Chat agent + skill + `JTM_AGENT.md`, then exit |

In non-interactive mode a missing required variable (`JIRA_BASE_URL`,
`JIRA_USER`, `JIRA_PAT`) exits `1` with a clear message — values are never
masked by placeholder defaults.

Example — register only, non-interactive:

```bash
python install.py --non-interactive --register-only
```

Wheel install, non-interactive (CI / agents):

```bash
jira-tempo-mcp install --non-interactive \
  --jira-base-url https://jira.example.com \
  --jira-user me --jira-pat "$JIRA_PAT"
```

---

## ⬆️ `update`

Self-updates the installed package. Detects the install mode (from pip's
`direct_url.json`) and runs the matching procedure:

| Install mode | What runs |
| --- | --- |
| Wheel / package index (PyPI, a wheel file, local non-editable) | `pip install --upgrade jira-tempo-mcp` |
| Editable (`pip install -e .` from a git checkout) | `git pull --ff-only` in the checkout, then `pip install -e .` to refresh metadata |
| Not pip-installed (Docker image, bare `PYTHONPATH` run) | No guess — prints per-kind guidance (e.g. `docker pull ghcr.io/korrnals/jira-tempo-mcp:latest`) and exits `1` |

```bash
jira-tempo-mcp update
```

Example output (wheel install):

```text
Install mode: wheel — installed from a package index (no direct_url.json)
--> pip install --upgrade jira-tempo-mcp: /path/to/python -m pip install --upgrade jira-tempo-mcp
Update complete.
Version: 0.6.2 -> 0.6.3
If an MCP server (jira-tempo-mcp serve) is running, restart it to pick up the new code.
[copilot] VS Code Copilot Chat (agents + skills)
  installed jtm-jira-tempo-reports.agent.md: /home/user/.copilot/agents/jtm-jira-tempo-reports.agent.md
  ...
specialist refreshed: 0.6.2 -> 0.6.3
```

Notes:

- pip runs through the **current interpreter** (`sys.executable -m pip`) — the
  update lands in the same environment/venv `update` was invoked from.
- A failed step aborts the update — nothing else is changed; the exit code is
  `1`.
- **Specialist auto-refresh** — after a successful upgrade, the harnesses
  recorded by `install-specialist` in its
  [state file](#-specialist-state-file-auto-refresh-on-update) are re-installed from the new package
  data (`specialist refreshed: <old> -> <new>`). Unknown recorded names are
  ignored; per-harness failures print warnings and never change the exit
  code. Without the state file, one hint line is printed
  (`run install-specialist to enable specialist auto-refresh on update`).
- Takes no flags; unknown flags exit with `2`.

---

## 🤖 `install-specialist`

Installs the **JTM: Jira Tempo Reports** specialist into AI harnesses —
the installed file set depends on the harness (see the table below).
Idempotent: re-installing overwrites
JTM-owned files and creates a timestamped backup first
(`~/.copilot/.backups/<name>.bak.YYYYMMDD-HHMMSS` — out-of-tree, harness dirs
stay clean); other harness files are never touched. Reversible with
`--remove`, which also purges legacy leftovers (pre-skills-only JTM files
in `~/.claude/agents/`, in-tree `.bak.*` backups next to JTM files).
Successful installs also record the harness names in a
[state file](#-specialist-state-file-auto-refresh-on-update) that
`update` uses to auto-refresh the specialist; a successful `--remove`
deletes it.

### 🔧 Flags

| Flag | Effect |
| --- | --- |
| `--harness NAME` | Install only the named harness(es); repeatable (`--harness copilot --harness claude`); default: all supported (unsupported ones are skipped with an explicit reason) |
| `--list` | List the support status of every registered harness and exit |
| `--remove` | Uninstall the specialist from the selected harnesses (default: all); deletes only JTM-owned files, prints "nothing to remove — already clean" when nothing is installed; also purges legacy leftovers (JTM-named files in `~/.claude/agents/`, `.bak.*` backups next to JTM files) and reports the count |

`--harness`, `--list` and `--remove` are mutually exclusive. Unknown harness
names are rejected before anything is written.

### 🧩 Harness support

| Harness | Status | Files installed |
| --- | --- | --- |
| `copilot` | ✅ supported | `~/.copilot/agents/jtm-jira-tempo-reports.agent.md`, `~/.copilot/skills/jira-tempo-reports/` (`SKILL.md` + `JTM_AGENT.md`; since 0.11.0 also `jira-tempo-tracking-profile/` with the same two files) |
| `zcode` | ✅ supported | `~/.zcode/agents/jtm-jira-tempo-reports.md` (agent, frontmatter `name`/`description`/`tools`), `~/.zcode/skills/jira-tempo-reports/` (`SKILL.md` + `JTM_AGENT.md`; since 0.11.0 also `jira-tempo-tracking-profile/` with the same two files) |
| `claude` | ✅ supported | `~/.claude/skills/jira-tempo-reports/` (`SKILL.md` + `JTM_AGENT.md`; since 0.11.0 also `jira-tempo-tracking-profile/` with the same two files) — skills-only, no agents file (VS Code cross-scans the claude agents dir and shows a duplicate picker entry) |
| `pi` | ✅ supported | `~/.pi/agent/skills/jira-tempo-reports/` (`SKILL.md` + `JTM_AGENT.md`; since 0.11.0 also `jira-tempo-tracking-profile/` with the same two files) — skills-only: pi has no agent-file convention |
| `hermes` | ✅ supported | `~/.hermes/skills/jira-tempo-reports/` (`SKILL.md` + `JTM_AGENT.md`; since 0.11.0 also `jira-tempo-tracking-profile/` with the same two files) — skills-only: hermes agents are runtime profiles, not markdown files |
| `opencode` | ✅ supported | `~/.config/opencode/skills/jira-tempo-reports/` (`SKILL.md` + `JTM_AGENT.md`; since 0.11.0 also `jira-tempo-tracking-profile/` with the same two files) — skills-only convention |
| `codex` | ⏭️ skipped | unsupported: no agent-file convention — `AGENTS.md` is machine-managed, safe manual placement is not defined |

Actual `--list` output:

```text
Supported harnesses:
  copilot    supported                                               VS Code Copilot Chat (agents + skills)
  zcode      supported                                               ZCode (agents + skills)
  claude     supported                                               Claude Code (skills directory)
  pi         supported                                               pi coding agent (skills directory)
  hermes     supported                                               Hermes agent (skills directory)
  opencode   supported                                               OpenCode (skills directory)
  codex      skipped — unsupported: no agent-file convention (AGENTS.md is machine-managed; safe manual placement is not defined) OpenAI Codex CLI
```

### 💡 Examples

```bash
# Install into all supported harnesses (default)
jira-tempo-mcp install-specialist

# Target specific harnesses only
jira-tempo-mcp install-specialist --harness copilot --harness claude

# Show support status
jira-tempo-mcp install-specialist --list

# Uninstall (from all, or selected with --harness)
jira-tempo-mcp install-specialist --remove
```

Unknown harness name (usage block omitted):

```text
jira-tempo-mcp install-specialist: error: unknown harness(es): nonexistent.
Known: claude, codex, copilot, hermes, opencode, pi, zcode. Use --list to show support status.
```

### 📄 Specialist state file (auto-refresh on update)

Every successful install records the installed harness names in a state
file — `$XDG_STATE_HOME/jira-tempo-mcp/specialist-state.json` when
`XDG_STATE_HOME` is set, else
`~/.local/state/jira-tempo-mcp/specialist-state.json`:

```json
{
  "harnesses": ["copilot", "zcode", "claude"],
  "specialist_version": "0.6.2",
  "updated_at": "2026-10-02T18:00:00.000000+00:00"
}
```

- Re-installing (full or `--harness`) rewrites the file in place — the
  recorded set only grows, never duplicates.
- A successful `--remove` deletes the file.
- `jira-tempo-mcp update` reads the file after a successful upgrade and
  re-installs the specialist from the new package data into every recorded
  harness — see [`update`](#️-update).

Works from a **wheel install** — the specialist files ship inside the wheel
(`jira_tempo_mcp.integration` package data), no git clone needed. The legacy
interactive `jira-tempo-mcp install` (`.env` setup) still requires a git
clone; see [installation.md](installation.md).

---

## 🗑️ `uninstall`

Two modes, matching `install`:

- **Git checkout (editable)** — reverses the full installation in 4 steps:
  1. ✅ Remove `jira-tempo` from VS Code `mcp.json` (backup `mcp.json.bak` first;
     other servers preserved).
  2. ⚠️ Delete `.env` — optional, **default: No**. Irreversible; requires
     explicit confirmation. The PAT value is never printed.
  3. ⚠️ Uninstall the pip package from the venv — optional, **default: No**.
     The `.venv` directory itself is kept.
  4. ✅ Print a summary with next steps.
- **Wheel / pip install** — runs the built-in uninstaller:
  removes the `jira-tempo` entry from user `mcp.json` (backup first),
  removes the JTM specialist from AI harnesses, and asks (default: yes)
  whether to drop the managed `JIRA_*` keys from `.env.local` (other keys
  are kept). The pip package itself is **never** auto-uninstalled — the
  summary prints the `pip uninstall jira-tempo-mcp` hint.

```bash
jira-tempo-mcp uninstall
```

---

## 🩺 `doctor`

Local environment diagnostics — read-only, no network, no writes. Prints a
compact report and a final verdict line. Exit code `0` when everything is
fine (WARN findings are allowed), `1` when at least one PROBLEM was
reported. An INFO-only run stays exit `0` and renders as
`Вердикт: OK (замечаний INFO: N)`.

```bash
jira-tempo-mcp doctor
```

Sections:

| Section | Checks |
| --- | --- |
| Runtime | Python version vs `requires-python`, executable path, venv or not, package version (from pip metadata), editable/wheel + `dist-info` location, install-shape recognition (official installer dir / editable repo checkout / pip `--user` / unknown) |
| SDK | installed `mcp` version vs the supported range (the range constant is kept in sync with `pyproject.toml` by a guard test). mcp 1.x → PROBLEM «сломан: старый SDK, AttributeError list_tools; pip install 'mcp>=2,<3'»; mcp 3.x+ → unsupported major |
| Credentials | `JIRA_PAT` / `JIRA_BASE_URL` / `JIRA_USER` — source (env or dotenv file) and a safe fingerprint (`len` + last 4 chars; short values ≤ 8 chars print `len` only); values are never printed. Env-vs-file divergence (a stale env value shadowing a fresh file via `load_dotenv(override=False)`) is a PROBLEM with an `unset JIRA_PAT JIRA_BASE_URL JIRA_USER` advice |
| Foreign installs | pipx venv, pip `--user` site-packages, `~/.venvs/jira-tempo-mcp`, duplicate console scripts across PATH — each listed with a removal command. The dedicated venv from `scripts/install.sh` is the only supported runtime |
| Legacy contours | legacy `~/.config/Code/User/mcp.json` mentioning `jira-tempo` (info — the target contour is `~/.copilot/mcp-config.json` + the agent-plugin carrier; doctor only reads) and a distrobox dual-HOME note (installs outside `$HOME` are invisible to launchers) |

Section labels are rendered in Russian, matching the product's remediation
messages (see `config.py`). Example output (trimmed):

```text
== Runtime ==
python 3.12.3 (requires-python >=3.11): OK
executable: /home/user/.local/share/jira-tempo-mcp/.venv/bin/python (venv)
package: jira-tempo-mcp 0.11.1 (editable repo checkout)
origin: file:///home/user/src/jira-tempo-mcp
расположение: официальная установка инсталлера (dedicated venv)

== SDK ==
mcp SDK 2.3.0 — в поддерживаемом диапазоне >=2.0,<3

== Креды ==
JIRA_PAT: env — len=40 last4=a1b2

Вердикт: OK
```

---

## ℹ️ `--version` / `--help`

```bash
jira-tempo-mcp --version
# jira-tempo-mcp 0.6.2

jira-tempo-mcp --help
# prints the usage block shown above
```

---

## 🔧 Direct module invocation

If the console script is not on `PATH` (e.g. running outside the venv),
invoke the module directly:

```bash
python -m jira_tempo_mcp.server        # serve
python -m jira_tempo_mcp               # __main__ dispatches to serve
python -m jira_tempo_mcp.cli --version # version via the dispatcher
python -m jira_tempo_mcp.cli doctor    # environment diagnostics
python -m jira_tempo_mcp.cli update    # self-update
python -m jira_tempo_mcp.cli install-specialist --list
python install.py                      # install
python install.py uninstall            # uninstall
```

---

## 📊 Exit codes

| Code | Meaning |
| --- | --- |
| `0` | ✅ success (for `doctor`: no PROBLEM findings; WARN allowed) |
| `1` | ❌ subcommand error (installer/uninstaller, `update`, `install-specialist`); for `doctor`: at least one PROBLEM finding |
| `2` | ❌ unknown subcommand, flag, or harness name |

---

## ➡️ Next steps

- 🌐 [api.md](api.md) — MCP tools exposed by `serve`
- 📦 [installation.md](installation.md) — installer walkthrough
- ⚙️ [configuration.md](configuration.md) — env vars read at startup

---

> 🧭 [⬅ Documentation index](README.md) · [⭐ Examples](examples/README.md) · [API](api.md) · [Configuration](configuration.md) · [Troubleshooting](troubleshooting.md) · [Русская версия](cli.ru.md)
