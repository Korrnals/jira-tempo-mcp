"""Guard test: the shipped VS Code agent file must use the CURRENT tools grammar.

The ``tools:`` frontmatter list of ``jtm-jira-tempo-reports.agent.md`` is what
VS Code reads to grant tools to the agent. Unknown names are silently ignored
by VS Code — a stale entry degrades the agent without any signal (defect class
verified 2026-12-17: ``todos`` and a bare ``vscode`` were vintage names the
agent carried while VS Code ignored them; fixed on vesma card 7dfbbe63, the
same class GCW fixed in v0.56.1's converter).

Grammar (VS Code custom agent file reference, code.visualstudio.com,
verified 2026-12, mirrored from the agent-plugins hub gate
``tools/validate.py``):

- built-in aliases: ``execute``, ``read``, ``edit``, ``search``, ``agent``,
  ``web``, ``todo`` (the plural ``todos`` is a legacy name — never valid);
- qualified references: ``browser/<tool>``, ``notebook/<tool>``,
  ``vscode/<tool>``, ``<extensionId>/<tool>`` (bare ``vscode`` is NOT valid —
  only the qualified form);
- MCP tools: ``<server>/<tool>`` and ``<server>/*``;
- ``*`` alone grants everything.

The parser below is a deliberately dependency-free subset of what the hub
gate parses (block sequences with standalone comment lines), enough for this
repo's single agent file.
"""

from __future__ import annotations

import re
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
_AGENT_SOURCE = _REPO_ROOT / "copilot-integration" / "jtm-jira-tempo-reports.agent.md"

# Current-grammar built-in aliases (hub gate: VSCODE_BUILTIN_OK).
VSCODE_BUILTIN_OK = frozenset({"execute", "read", "edit", "search", "agent", "web", "todo"})
# Vintage names that must never reappear (hub gate: VSCODE_LEGACY_NAMES plus
# the plural todos alias this agent actually carried until 2026-12-17).
VSCODE_LEGACY_NAMES = frozenset(
    {
        "codebase",
        "findFiles",
        "editFiles",
        "runCommands",
        "runTasks",
        "openSimpleBrowser",
        "changes",
        "terminalLastCommand",
        "problems",
        "usages",
        "fetch",
        "todos",
        "vscode",  # bare form: only qualified vscode/<tool> is legal
    }
)
# Grants the agent needs for its documented flows (report/skill docs use
# read+search; `todo` is the current todo-list alias; jira-tempo/* is the
# MCP server wildcard).
REQUIRED_GRANTS = ("read", "search", "todo", "jira-tempo/*")


def _frontmatter(text: str) -> str:
    match = re.match(r"\A---\n(.*?)\n---\n", text, re.DOTALL)
    assert match, "agent file must start with a --- frontmatter block"
    return match.group(1)


def _tools_list(fm: str) -> list[str]:
    """Parse the frontmatter ``tools:`` block sequence (comment-tolerant)."""
    lines = fm.splitlines()
    for i, ln in enumerate(lines):
        if not re.match(r"^tools:", ln):
            continue
        val = ln[len("tools") + 1 :].strip()
        assert not val, "expected a block-sequence tools list, got inline value"
        items: list[str] = []
        for cont in lines[i + 1 :]:
            if not cont.strip() or cont.lstrip().startswith("#"):
                continue  # blank / comment lines never end the block
            item = re.match(r"^\s*-\s*(.+?)\s*$", cont)
            if not item:
                break  # dedented key: the block ended
            tools_item = item.group(1).strip("'\"")
            assert "#" not in tools_item, (
                f"inline comment on tools entry {tools_item!r} would corrupt "
                "list parsers — put the note on its own comment line"
            )
            items.append(tools_item)
        return items
    raise AssertionError("agent frontmatter carries no tools: list")


def _is_current_grammar(token: str) -> bool:
    if token == "*":
        return True
    if "/" in token:
        return True  # qualified browser|notebook|vscode|extensionId/<tool> or MCP <server>/<tool>|<server>/*
    return token in VSCODE_BUILTIN_OK


def test_agent_file_exists() -> None:
    assert _AGENT_SOURCE.is_file(), f"missing source agent file {_AGENT_SOURCE}"


def test_tools_list_is_current_grammar() -> None:
    tools = _tools_list(_frontmatter(_AGENT_SOURCE.read_text(encoding="utf-8")))
    assert tools, "tools list must not be empty"
    legacy = [t for t in tools if t in VSCODE_LEGACY_NAMES]
    assert legacy == [], (
        f"legacy/stale VS Code tool names reappeared: {legacy} — VS Code "
        "silently ignores them; use the current grammar (builtins "
        "execute/read/edit/search/agent/web/todo, qualified vscode/<tool>, "
        "MCP <server>/<tool>)"
    )
    off_grammar = [t for t in tools if not _is_current_grammar(t)]
    assert off_grammar == [], (
        f"tools entries outside the current VS Code grammar: {off_grammar}"
    )


def test_required_grants_present() -> None:
    tools = _tools_list(_frontmatter(_AGENT_SOURCE.read_text(encoding="utf-8")))
    missing = [g for g in REQUIRED_GRANTS if g not in tools]
    assert missing == [], (
        f"required tool grants missing from the agent file: {missing}"
    )


def test_mcp_grant_uses_server_wildcard_form() -> None:
    tools = _tools_list(_frontmatter(_AGENT_SOURCE.read_text(encoding="utf-8")))
    assert "jira-tempo/*" in tools, (
        "the jira-tempo MCP grant must be the <server>/* wildcard form "
        "(per-tool grants drift every time the server adds a tool)"
    )
