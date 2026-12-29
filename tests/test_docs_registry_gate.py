"""QA-14: docs↔TOOLS registry gate (issue #56/#57 wave).

Two independent integrity checks on the documentation surface, run offline
against files on disk (no network, no server start):

* ``test_every_registered_tool_has_a_docs_section`` — every tool declared in
  ``jira_tempo_mcp.server.TOOLS`` must appear as a tool section heading in
  BOTH ``docs/api.md`` and ``docs/api.ru.md``, and the section count must
  equal the registry size (a missing or renamed section fails loudly; a
  newly added tool with no docs section fails too).
* ``test_no_stale_tool_count_claim`` — the retired "25 tools" marketing
  count must be gone from every surface that ever carried a tool total.
  The registry grew to 30 in wave 1; a leftover "25" is a factual defect.

This is a GATE, not a docs fixer: when it fails because a docs section is
genuinely missing/renamed by the concurrent docs wave, do NOT weaken the
assertions — the failure is the product. Report the offending tool/section.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from jira_tempo_mcp.server import TOOLS

REPO_ROOT = Path(__file__).resolve().parents[1]

# A tool section heading is: "## <emoji> `<name>`" with the name in a single
# pair of backticks and nothing after. "## 🌐 Tool index", "## ❌ Error
# handling" etc. carry no backticked name and are correctly skipped.
TOOL_SECTION_RE = re.compile(r"^## +[^\s`]+ +`([a-z0-9_]+)`\s*$", re.MULTILINE)

API_DOCS = ("docs/api.md", "docs/api.ru.md")

COUNTER_DOCS = (
    "docs/api.md",
    "docs/api.ru.md",
    "docs/features.md",
    "docs/features.ru.md",
    "README.md",
    "README.ru.md",
    "copilot-integration/JTM_AGENT.md",
)

# Substring needles; "25 tool" is a prefix of "25 tools", "25 инструментов"
# contains "25 инструмент" only via the RU stems listed below.
STALE_COUNT_NEEDLES = ("25 tools", "25 tool", "25 MCP", "25 инструмент", "25 инструментов")


def _read(rel_path: str) -> str:
    path = REPO_ROOT / rel_path
    assert path.is_file(), f"docs surface missing from disk: {rel_path}"
    return path.read_text(encoding="utf-8")


def _tool_sections(rel_path: str) -> set[str]:
    return set(TOOL_SECTION_RE.findall(_read(rel_path)))


def test_registry_is_nonempty() -> None:
    # Guard: an empty registry would make every membership assert vacuous.
    assert len(TOOLS) > 0
    names = [t.name for t in TOOLS]
    assert len(names) == len(set(names)), "duplicate tool names in TOOLS registry"


@pytest.mark.parametrize("rel_path", API_DOCS)
def test_every_registered_tool_has_a_docs_section(rel_path: str) -> None:
    declared = {t.name for t in TOOLS}
    documented = _tool_sections(rel_path)

    missing = declared - documented
    assert not missing, (
        f"{rel_path}: tools declared in server.TOOLS with no '## <emoji> `<name>`' "
        f"section: {sorted(missing)}"
    )

    # Count guard: same total on both mirrors. Extra documented sections that
    # are not in the registry (renamed/removed tools) are surfaced too.
    stale_sections = documented - declared
    assert not stale_sections, (
        f"{rel_path}: tool sections present in docs but absent from server.TOOLS "
        f"(renamed or removed?): {sorted(stale_sections)}"
    )
    assert len(documented) == len(declared)


@pytest.mark.parametrize("rel_path", COUNTER_DOCS)
def test_no_stale_tool_count_claim(rel_path: str) -> None:
    text = _read(rel_path)
    hits = [needle for needle in STALE_COUNT_NEEDLES if needle in text]
    assert not hits, (
        f"{rel_path}: stale tool-count phrasing {hits} — the registry now "
        f"declares {len(TOOLS)} tools; update the prose to match (do not "
        f"weaken this gate)."
    )
