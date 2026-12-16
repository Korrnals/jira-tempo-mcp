# NOTES — maintainer & contributor notes

Practical notes for maintaining and contributing to `jira-tempo-mcp`:
quality gates, installer behavior, and the rules every docs change must
follow. User-facing documentation starts at the
[documentation index](docs/README.md).

---

## ✅ Quality gates

GitHub Actions are intentionally disabled in this repo — the workflows in
`.github/workflows/` carry `if: false` and never run. The **canonical
quality gate is the local `make ci`**: a green `make ci` is the merge
signal, not a green Actions check.

| Target | What it runs |
| --- | --- |
| `make ci` | Full gate: `ruff check` + `ruff format --check` + `mypy src` + `pytest -q` + `python -m build` |
| `make ci-sdk-floor` | Floor gate: full suite against the SDK floor (`mcp==2.0`) in a throwaway venv |
| `make lint` / `make typecheck` / `make test` / `make build` | Individual stages of the full gate |

Run `make ci` before every merge. Run `make ci-sdk-floor` whenever the
`mcp` SDK constraint or the SDK usage surface changes.

---

## 🌿 Worktree & venv strategy

- Each git worktree gets its **own real venv** — never share a venv between
  checkouts and never symlink one. A shared venv breaks the editable
  install of the other checkout and can leak packages across products:

  ```sh
  uv venv --python /usr/bin/python3 .venv
  uv pip install --python .venv/bin/python -e '.[dev] build'
  ```

- **Never commit `.venv`.** In v0.7.0 an accidental `.venv` **symlink** was
  committed: the gitignore pattern `.venv/` (trailing slash) matches
  directories only and did not catch symlinks. The pattern is now the plain
  `.venv` — keep it that way.
- In a distrobox the `make` first on `PATH` may not be the distrobox one —
  use `/usr/bin/make` explicitly when in doubt.

---

## 🤖 install.py behavior

- **Non-interactive mode** takes values from flags / env vars:
  `python install.py --non-interactive --jira-base-url ... --jira-user ...
  --jira-pat ...`; `--register-only` skips the connectivity check;
  `--no-agent` skips the specialist agent.
- **Specialist reinstall/update**: the wheel-installed CLI can (re)install
  the agent into any supported harness at any time —
  `jira-tempo-mcp install-specialist` (remove with `--remove`). Every
  install records the harness names in a state file; `update` re-installs
  the specialist from the new package data after each successful upgrade.
- A **loud announcement block** at the end of a successful `install.py` run
  confirms what was installed. Do not silence it — it is the user's
  receipt of what changed.

---

## 📝 Docs structure & contribution rules

- **Bilingual pairs.** Every user-facing document exists as an EN/RU pair:
  `docs/X.md` ↔ `docs/X.ru.md`. A content change lands in both files in the
  same commit — the two versions must not drift.
- **Nav footer is mandatory.** Every file under `docs/` (and the root README
  pair) ends with a navigation footer after a `---` rule:
  - `docs/X.md` (EN):
    `> 🧭 [⬅ Documentation index](README.md) · [⭐ Examples](examples/README.md) · [API](api.md) · [Configuration](configuration.md) · [Troubleshooting](troubleshooting.md) · [Русская версия](X.ru.md)`
    — omit the link that points at the page itself; the `.ru.md` twin
    mirrors the footer with `[English version](X.md)`.
  - `docs/README.md` / `docs/README.ru.md` link back to the root README pair.
  - Root `README.md` / `README.ru.md` end with the hub footer
    (docs index · examples · NOTES · CHANGELOG · language twin).
  - Files under `docs/examples/` follow the same rule with paths relative
    to their directory.
- **Sanitization (strict).** Never commit real work-instance data: no real
  company or instance names, no real customfield IDs (`customfield_XXXXX`-
  style placeholders are fine, any real four-digit+ ID is not), no real
  user or service names. Real values live only in user-override
  directories **outside the repo**. Grep before committing — the result
  must be empty:

  ```sh
  grep -rniE "<your-instance-name>|customfield_[0-9]{4,}" README.md README.ru.md NOTES.md docs/
  ```

---

## 🏷️ Releases

A release = version bump in `pyproject.toml` + a CHANGELOG entry + a git
tag. Cutting the actual release (publishing the wheel, the npm wrapper and
the container images) is done by the maintainer's private pipeline — not
documented here.

---

> 🧭 [README](README.md) · [Documentation index](docs/README.md) · [⭐ Examples](docs/examples/README.md) · [CHANGELOG](CHANGELOG.md)
