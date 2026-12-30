# 🐳 Deployment

Docker build and deployment options, CI gates, release notes.

---

## 🐳 Docker

### 🔧 Build the image locally

```bash
docker build -t jira-tempo-mcp .
```

The `Dockerfile` is a **multi-stage build**:

| Stage | Base | What happens |
| --- | --- | --- |
| `builder` | `python:3.12-slim` | Build a wheel, install it into a clean venv (no dev deps) |
| `runtime` | `python:3.12-slim` | Copy only the venv, run as non-root `appuser` (UID 1001) |

> 💡 **Tip:** Runtime env: `PYTHONDONTWRITEBYTECODE=1`, `PYTHONUNBUFFERED=1`.
> A `HEALTHCHECK` verifies the package is importable
> (`python -c "import jira_tempo_mcp"`). There is no HTTP port to probe — the
> server speaks stdio.

### 🚀 Run the container

```bash
# stdio mode — pipe JSON-RPC in/out
docker run -i --rm \
  --env-file .env \
  jira-tempo-mcp

# or use the published image
docker run -i --rm \
  --env-file .env \
  ghcr.io/korrnals/jira-tempo-mcp:latest
```

### 🔑 Required environment variables

Pass them via `--env-file` (a gitignored `.env`) or a Kubernetes Secret:

| Variable | Required | Description |
| --- | --- | --- |
| `JIRA_BASE_URL` | yes | Jira base URL (no trailing slash) |
| `JIRA_USER` | yes | Jira username |
| `JIRA_PAT` | yes | Personal Access Token |
| `JIRA_TIMEZONE` | no | IANA timezone (default `Europe/Moscow`) |
| `TEMPO_API_TOKEN` | no | Separate Tempo token (falls back to `JIRA_PAT`) |
| `LOG_LEVEL` | no | `DEBUG` / `INFO` / `WARNING` / `ERROR` |
| `JIRA_HTTP_TIMEOUT` | no | HTTP timeout in seconds (default `30.0`) |
| `REPORT_OUTPUT_DIR` | no | Base directory for reports (default `./reports`) |
| `REPORT_AUTHOR_NAME` | no | Author name in report header (default `JIRA_USER`) |
| `REPORT_SECTION_MAP` | no | JSON dict: issue key → section title |
| `REPORT_SECTION_MAP_FILE` | no | Path to a JSON file with the section mapping |
| `REPORT_FILENAME_PREFIX` | no | Prefix for report filenames (default `JIRA_USER`) |
| `REPORT_STABLE_ORDER` | no | JSON list: issue keys in stable order |
| `REPORT_NON_ISSUE_SECTIONS` | no | JSON list: non-issue section titles |

> ⚠️ **Warning:** **Never** bake `JIRA_PAT` into the image. The `.dockerignore`
> excludes `.env`, `.venv/`, `.history/`, and build artifacts from the build
> context.

See [configuration.md](configuration.md) for the full variable reference.

---

## 🔄 CI/CD

GitHub Actions workflows exist in `.github/workflows/` (`ci.yml`,
`release.yml`) but are **intentionally disabled** (`if: false`) — they do not
run on push or on a `v*` tag in this repository.

The **canonical CI gate is the local `make ci`** — lint, typecheck, tests,
and build in one command. A green `make ci` is the merge signal:

```mermaid
flowchart LR
    A[make ci] --> B[ruff check]
    A --> C[ruff format --check]
    A --> D[mypy src/]
    A --> E[pytest -q]
    A --> F[python -m build]
```

The SDK floor is verified separately with `make ci-sdk-floor` — the full
suite against `mcp==2.0` in a throwaway venv. Contributor notes on the
gates: [../NOTES.md](../NOTES.md).

---

## 🏷️ Releases

A release = version bump in `pyproject.toml` + a CHANGELOG entry + a git
tag. Cutting the release — publishing the wheel to PyPI, the npm wrapper,
and the container images to ghcr — is done by the maintainer's private
pipeline, not documented here.

### 🏷️ Published image tags

Published ghcr images carry exactly two kinds of tags: the full release
version `X.Y.Z` and `latest`. The registry publishes no short rolling tags
(`X.Y`, `X`).

| Release | Image tags on ghcr |
| --- | --- |
| `0.12.0` | `0.12.0`, `latest` |
| `0.11.0-rc.1` (pre-release) | `0.11.0-rc.1` only — no `latest` |

Pin a full version tag for reproducibility; `:latest` tracks the newest
stable release.

---

## 🪝 Pre-commit hooks

The project ships a `.pre-commit-config.yaml` that runs lint and type
checks before every commit:

```bash
pip install -e ".[dev]"
pre-commit install
```

| Hook | What it does |
| --- | --- |
| `ruff check --fix` | Lint + autofix |
| `ruff format --check` | Verify formatting |
| `mypy src/` | Strict type check on `src/` |
| `trailing-whitespace` / `end-of-file-fixer` / `check-yaml` / `check-added-large-files` | Standard hygiene |

> ⚠️ **Warning:** Bypass in an emergency: `git commit --no-verify` (use sparingly).

---

## ➡️ Next steps

- 📦 [installation.md](installation.md) — local install paths
- 🏗️ [architecture.md](architecture.md#-docker-build-safety) — Docker security model
- ⚙️ [configuration.md](configuration.md) — env vars for the container

---

> 🧭 [⬅ Documentation index](README.md) · [⭐ Examples](examples/README.md) · [API](api.md) · [Configuration](configuration.md) · [Troubleshooting](troubleshooting.md) · [Русская версия](deployment.ru.md)
