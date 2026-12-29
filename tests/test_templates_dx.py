"""Tests for templates DX improvements: list_report_templates kind/engine
provenance and the preview_report_template MCP tool (offline mock preview).

These tests exercise the server-level handlers directly — they do not call
Jira/Tempo or write files. The preview tool uses built-in mock worklogs.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest

from jira_tempo_mcp.client import JiraTempoClient
from jira_tempo_mcp.config import Config
from jira_tempo_mcp.server import (
    _handle_list_report_templates,
    _handle_preview_report_template,
)


def _make_config(**overrides: Any) -> Config:
    defaults: dict[str, Any] = {
        "jira_base_url": "https://jira.test.example",
        "jira_user": "testuser",
        "jira_pat": "fake-pat-for-testing",
        "author_display_name": "Тестовый Пользователь",
        "timezone": "Europe/Moscow",
        "section_map": {"PROJECT-100": "Section A"},
        "stable_order": ["PROJECT-100"],
        "non_issue_sections": [],
    }
    defaults.update(overrides)
    return Config(**defaults)


def _make_mock_client() -> AsyncMock:
    # preview_report_template never uses the client; a spec mock is enough
    # to satisfy the JiraTempoClient type at the handler boundary.
    return AsyncMock(spec=JiraTempoClient)


# --- list_report_templates: kind/engine provenance ---


class TestListReportTemplatesKind:
    """list_report_templates surfaces (kind, engine) provenance per template."""

    async def test_output_contains_builtin_kind(self) -> None:
        config = _make_config()
        result = await _handle_list_report_templates(
            {}, config, cast(JiraTempoClient, _make_mock_client())
        )
        assert "(builtin" in result

    async def test_output_contains_engine_python(self) -> None:
        config = _make_config()
        result = await _handle_list_report_templates(
            {}, config, cast(JiraTempoClient, _make_mock_client())
        )
        assert "Python" in result

    async def test_each_template_has_provenance(self) -> None:
        config = _make_config()
        result = await _handle_list_report_templates(
            {}, config, cast(JiraTempoClient, _make_mock_client())
        )
        # Every non-header, non-empty line should carry a (kind, engine) pair.
        body_lines = [line for line in result.splitlines() if line.startswith("- ")]
        assert body_lines, "expected at least one template line"
        for line in body_lines:
            assert "(" in line and ", " in line and ")" in line, (
                f"template line missing (kind, engine) provenance: {line!r}"
            )


# --- B1: canonical description of the default builtin template ---


# SEC-8 (owner decision 2026-12-29): the forbidden personal/org literals are
# themselves operator data and must NOT live in the public repo — not even as
# negative assertions here. They load from the same local gitignored JSON the
# anonymity guard in tests/test_task_templates.py uses (keys: org name, the
# personal surname in both scripts, cyrillic initials); without the file the
# sweep skips. Never print loaded values in reports or failure output — assert
# by pattern LABEL only.
GUARD_PATTERNS_FILE = os.environ.get(
    "JTM_GUARD_PATTERNS_FILE",
    str(Path("~/.config/jira-tempo-mcp/guard_patterns.json").expanduser()),
)


def _load_guard_patterns() -> dict[str, re.Pattern[str]] | None:
    """Load forbidden-literal patterns from the local operator file.

    Returns ``None`` when the file is absent or malformed (foreign checkout /
    fresh clone): the literal sweep skips. Mirrors
    ``TestTaskTemplateAnonymityGuard._load_guard_patterns``.
    """
    try:
        raw = json.loads(Path(GUARD_PATTERNS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict) or not all(isinstance(v, str) for v in raw.values()):
        return None
    return {label: re.compile(p, re.IGNORECASE) for label, p in raw.items()}


class TestDefaultTemplateCanonicalDescription:
    """B1 (ArchComm 2026-10-30): list_report_templates returns the canonical
    description of the default builtin template.

    Rule (also pinned in DefaultTemplate's docstring): any change to the
    builtin template's rendering MUST update ``description`` in the same
    commit — agents read it via list_report_templates as the output contract.
    """

    async def test_list_templates_shows_canonical_description(self) -> None:
        config = _make_config()
        result = await _handle_list_report_templates(
            {}, config, cast(JiraTempoClient, _make_mock_client())
        )
        assert (
            "Canonical weekly report — [Author] Отчет работы "
            "за неделю, Mon–Fri, issue-grouped with stable sections" in result
        )

    async def test_default_template_description_attribute(self) -> None:
        from jira_tempo_mcp.templates.builtin.default import DefaultTemplate

        assert DefaultTemplate.description.startswith("Canonical weekly report")
        assert "Mon–Fri" in DefaultTemplate.description
        # Anonymity guard (owner rule): the shipped description names no org
        # and no person. The forbidden literals are read from the local
        # gitignored guard file (SEC-8); failure output names the pattern
        # LABEL only — never the matched value.
        patterns = _load_guard_patterns()
        if patterns is None:
            pytest.skip("guard patterns file not available outside operator checkout")
        if not patterns:
            pytest.skip("guard patterns file contains no patterns")
        for label, pattern in patterns.items():
            assert pattern.search(DefaultTemplate.description) is None, (
                f"shipped description matches forbidden literal: {label}"
            )


# --- preview_report_template ---


class TestPreviewReportTemplate:
    """preview_report_template renders templates against mock worklogs."""

    async def test_default_profile_renders_nonempty(self) -> None:
        config = _make_config()
        result = await _handle_preview_report_template(
            {"template_name": "default"},
            config,
            cast(JiraTempoClient, _make_mock_client()),
        )
        assert isinstance(result, str)
        assert len(result.strip()) > 0
        # The default profile includes several DEVOPS-* issues plus OPS-200;
        # the standup entry has issueKey=None and is skipped by the template.
        assert "DEVOPS-101" in result

    async def test_default_profile_contains_time(self) -> None:
        config = _make_config()
        result = await _handle_preview_report_template(
            {"template_name": "default"},
            config,
            cast(JiraTempoClient, _make_mock_client()),
        )
        # The default profile includes worklogs; the rendered report should
        # contain a human-readable duration (h/m suffix from format_seconds).
        assert any(token in result for token in ("h", "m", "ч", "м")), (
            "expected a human-readable duration in the rendered preview"
        )

    async def test_minimal_profile_renders(self) -> None:
        config = _make_config()
        result = await _handle_preview_report_template(
            {"template_name": "default", "sample_data": "minimal"},
            config,
            cast(JiraTempoClient, _make_mock_client()),
        )
        assert isinstance(result, str)
        assert len(result.strip()) > 0
        assert "DEVOPS-101" in result

    async def test_empty_profile_renders_without_crash(self) -> None:
        config = _make_config()
        result = await _handle_preview_report_template(
            {"template_name": "default", "sample_data": "empty"},
            config,
            cast(JiraTempoClient, _make_mock_client()),
        )
        # Empty profile exercises the empty-state rendering path. The handler
        # must NOT crash and must return a string (possibly a fallback message).
        assert isinstance(result, str)

    async def test_unknown_template_raises(self) -> None:
        config = _make_config()
        with pytest.raises(ValueError, match="Unknown template"):
            await _handle_preview_report_template(
                {"template_name": "does-not-exist"},
                config,
                cast(JiraTempoClient, _make_mock_client()),
            )

    async def test_builtin_default_renders(self) -> None:
        config = _make_config()
        result = await _handle_preview_report_template(
            {"template_name": "default", "sample_data": "default"},
            config,
            cast(JiraTempoClient, _make_mock_client()),
        )
        assert isinstance(result, str)
        assert len(result.strip()) > 0

    async def test_builtin_weekly_summary_renders(self) -> None:
        config = _make_config()
        result = await _handle_preview_report_template(
            {"template_name": "weekly_summary", "sample_data": "default"},
            config,
            cast(JiraTempoClient, _make_mock_client()),
        )
        assert isinstance(result, str)
        assert len(result.strip()) > 0

    async def test_builtin_team_report_renders(self) -> None:
        config = _make_config()
        result = await _handle_preview_report_template(
            {"template_name": "team_report", "sample_data": "default"},
            config,
            cast(JiraTempoClient, _make_mock_client()),
        )
        # Since the preview handler passes per_user_worklogs+users, team_report
        # renders a per-user section (header "Preview User") with issue keys and
        # nonzero durations, plus an aggregate summary. The no-task standup
        # worklog (issueKey=None) is skipped by the template, not rendered.
        assert isinstance(result, str)
        assert len(result.strip()) > 0
        assert "DEVOPS-101" in result, (
            "team_report preview should render an issue key from mock worklogs"
        )
        assert any(token in result for token in ("h", "m", "ч", "м")), (
            "team_report preview should contain a nonzero human-readable duration"
        )

    async def test_invalid_sample_data_raises(self) -> None:
        config = _make_config()
        with pytest.raises(ValueError, match="sample_data"):
            await _handle_preview_report_template(
                {"template_name": "default", "sample_data": "bogus"},
                config,
                cast(JiraTempoClient, _make_mock_client()),
            )

    async def test_empty_template_name_raises(self) -> None:
        config = _make_config()
        with pytest.raises(ValueError, match="template_name"):
            await _handle_preview_report_template(
                {"template_name": ""},
                config,
                cast(JiraTempoClient, _make_mock_client()),
            )

    async def test_missing_template_name_raises(self) -> None:
        config = _make_config()
        with pytest.raises(ValueError, match="template_name"):
            await _handle_preview_report_template(
                {},
                config,
                cast(JiraTempoClient, _make_mock_client()),
            )

    async def test_sample_data_defaults_to_default(self) -> None:
        """Omitting sample_data should behave identically to 'default'."""
        config = _make_config()
        explicit = await _handle_preview_report_template(
            {"template_name": "default", "sample_data": "default"},
            config,
            cast(JiraTempoClient, _make_mock_client()),
        )
        implicit = await _handle_preview_report_template(
            {"template_name": "default"},
            config,
            cast(JiraTempoClient, _make_mock_client()),
        )
        assert explicit == implicit
