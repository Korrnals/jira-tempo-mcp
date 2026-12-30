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
documented here. The repo-side train itself IS documented, distilled from
the 0.11.0 and 0.11.1 releases (bump commits `c809b44`, `9f589e3`; merge
commits `8f6e761` / PR #60 and `836ad43` / PR #62).

### The release train

1. **Wave content lands on `main` first.** The release branch starts from a
   green `main` — `make ci` is the merge signal (§Quality gates).
2. **Branch** `chore/release-<version>` off `main`.
3. **One bump commit** — `chore(release): bump jira-tempo-mcp to <version>` —
   over the fixed version surface (verify completeness by grepping the old
   version; a leftover is a missed pin):

   ```text
   pyproject.toml · npm/jira-tempo-mcp/package.json · CHANGELOG.md
   README.md · README.ru.md · docker-compose.yml
   docs/cli.md · docs/cli.ru.md
   docs/deployment.md · docs/deployment.ru.md
   docs/installation.md · docs/installation.ru.md
   ```

   CHANGELOG: rename `[Unreleased]` → `[<version>] - YYYY-MM-DD`; a fresh
   `[Unreleased]` section is left open only when the tree already carries
   unreleased work (0.11.1 precedent).
4. **PR + merge commit** into `main` — merge-commit, not squash (PR #60/#62
   precedent); re-run `make ci` on the merged tree.
5. **Annotated tag** `v<version>` on the release merge commit (v0.11.1 →
   `836ad43`; v0.11.0 predates the pattern and sits on the bump commit
   `c809b44`). A published tag never moves — a mistake after tagging is
   fixed by a patch release.
6. **Publish the surfaces** (maintainer pipeline): PyPI wheel, npm wrapper,
   GitHub release object (sanitized notes + assets), ghcr images — tag shape
   `X.Y.Z` + `latest` per `docs/deployment.md` §Published image tags. The
   release notes must describe the release itself (supported surfaces,
   supply-chain posture), not be a commit dump.
7. **Launcher lockstep with the plugin hub — BLOCKING, part of the release**
   (issue #66). A server release is NOT closed while the plugin launcher in
   `vesmaro/agent-plugins` pins an older server: live agent sessions take
   the server from the launcher `PIN`, so a stale pin silently serves the
   old tool surface (the 0.11.1 server behind a pinned 0.10.1 exposed 25
   tools instead of 30). Same wave, after step 6:
   1. **Dispatch** the hub `auto-train` workflow with `{jira-tempo-mcp,
      <version>}` — it is the hub's only merge authority: it bumps the pins,
      runs validation, and merges its own branch on green.
   2. **Probe** hub `main` and require equality with the released version —
      `PIN="<version>"` in all three launcher copies:
      `plugins/jira-tempo-mcp/vscode/mcp/run.sh`,
      `plugins/jira-tempo-mcp/zcode/mcp/run.sh`,
      `vscode/plugins/jira-tempo-mcp/mcp/run.sh`;
      and `"<version>"` in all three manifests:
      `plugins/jira-tempo-mcp/vscode/plugin.json`,
      `plugins/jira-tempo-mcp/zcode/.zcode-plugin/plugin.json`,
      `vscode/plugins/jira-tempo-mcp/plugin.json`.

   No green train or no equal probes — the release stays open. The mirror is
   part of the release.

---

> 🧭 [README](README.md) · [Documentation index](docs/README.md) · [⭐ Examples](docs/examples/README.md) · [CHANGELOG](CHANGELOG.md)
