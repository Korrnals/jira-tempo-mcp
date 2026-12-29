# jira-tempo-mcp — local CI / quality gate (GitHub Actions intentionally disabled; make ci is canonical)
#
# Targets work from a cold shell (no venv activation required):
# each recipe calls .venv/bin/<tool> directly. Resolution is LOUD, never silent:
#   - .venv/bin/python executable        -> venv tools
#   - .venv exists but python is broken  -> hard error (zombie venv: a dangling
#     symlink previously made make silently fall back to PATH tools, so a
#     "green" make ci did not test the venv)
#   - no .venv at all                    -> PATH tools, with a warning

.PHONY: help ci ci-sdk-floor lint format format-check typecheck test build sync-integration clean install

ifeq ($(shell test -x .venv/bin/python && echo ok),ok)
PY       := .venv/bin/python
PIP      := .venv/bin/pip
RUFF     := .venv/bin/ruff
MYPY     := .venv/bin/mypy
PYTEST   := .venv/bin/pytest
PY_BUILD := .venv/bin/python
else ifneq ($(wildcard .venv),)
$(error сломан .venv — пересоздай: python3 -m venv .venv && .venv/bin/pip install -e ".[dev]")
else
$(warning используются PATH-инструменты, не venv)
PY       := python
PIP      := pip
RUFF     := ruff
MYPY     := mypy
PYTEST   := pytest
PY_BUILD := python
endif

help:  ## Show this help (default target)
	@echo "jira-tempo-mcp — local CI / quality gate"
	@echo ""
	@echo "Usage: make <target>"
	@echo ""
	@echo "Targets:"
	@awk 'BEGIN {FS = ":.*?## "} /^[a-zA-Z_-]+:.*?## / {printf "  %-18s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

ci:  ## Full gate: lint + typecheck + test + build
	@echo "==> [1/4] lint (ruff check .)"
	@$(RUFF) check .
	@echo "==> [2/4] typecheck (mypy src)"
	@$(MYPY) src
	@echo "==> [3/4] test (pytest -q)"
	@$(PYTEST) -q
	@echo "==> [4/4] build (python -m build)"
	@$(PY_BUILD) -m build
	@echo "==> ci: all stages green"

ci-sdk-floor:  ## Floor gate: throwaway venv against mcp==2.0 floor (install + pytest)
	@echo "==> ci-sdk-floor: provisioning throwaway venv (floor mcp==2.0)"
	@FLOOR_VENV="$$(mktemp -d /tmp/jtm-sdk-floor-XXXXXX)"; \
	trap 'rm -rf "$$FLOOR_VENV"' EXIT INT TERM; \
	/usr/bin/python3 -m venv "$$FLOOR_VENV/venv" && \
	"$${FLOOR_VENV}/venv/bin/pip" install --quiet -e . "mcp==2.0" pytest pytest-asyncio && \
	echo "==> ci-sdk-floor: floor SDK version: $$("$${FLOOR_VENV}/venv/bin/pip" show mcp | sed -n 's/^Version: //p')" && \
	echo "==> ci-sdk-floor: running pytest against floor SDK" && \
	"$${FLOOR_VENV}/venv/bin/pytest" -q
# /usr/bin/python3 above is deliberate: the floor gate needs the SYSTEM
# interpreter, not $(PY) — the dev venv already holds a newer mcp, and the
# whole point of this target is a clean env pinned to the floor SDK.
# The trap covers INT/TERM too: /bin/sh (dash) does not run an EXIT-only
# trap when the recipe shell is killed by a signal.

lint:  ## ruff check .
	@$(RUFF) check .

format:  ## ruff format . (apply formatting fixes)
	@$(RUFF) format .

format-check:  ## ruff format --check . (verify, no changes)
	@$(RUFF) format --check .

typecheck:  ## mypy src
	@$(MYPY) src

test:  ## pytest -q
	@$(PYTEST) -q

build: sync-integration  ## python -m build (produces dist/); syncs integration docs first
	@$(PY_BUILD) -m build

sync-integration:  ## Copy agent docs from copilot-integration/ into package data
	@echo "==> sync-integration: copying agent docs into src/jira_tempo_mcp/integration/"
	@for f in JTM_AGENT.md jira-tempo-reports.skill.md jira-tempo-tracking-profile.skill.md jtm-jira-tempo-reports.agent.md; do \
		cp copilot-integration/$$f src/jira_tempo_mcp/integration/$$f && \
		echo "  copied copilot-integration/$$f -> src/jira_tempo_mcp/integration/$$f"; \
	done

clean:  ## Remove build artefacts (NOT .venv)
	rm -rf dist/ build/ *.egg-info
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	rm -rf .pytest_cache .mypy_cache .ruff_cache

install:  ## pip install -e . (editable dev install)
	@$(PIP) install -e .
