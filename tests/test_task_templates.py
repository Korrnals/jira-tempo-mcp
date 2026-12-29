"""Tests for the task-template system (parent issue + child subtasks from YAML).

Covers:
- Schema validation (valid + invalid YAML shapes)
- Built-in template loading (stand-preparation)
- list_issue_templates handler
- create_issue_from_template handler: happy path via mock transport,
  partial failure (child N fails -> created-so-far + failed flag, no rollback)
- Override directory precedence (user file replaces built-in by name)
- Jinja2 rendering of summary into child descriptions
- Registry precedence via build_task_template_registry
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from pathlib import Path
from typing import Any, cast
from unittest.mock import AsyncMock, patch

import httpx
import pytest

import jira_tempo_mcp.task_templates as tt
from jira_tempo_mcp.client import JiraTempoClient, JiraTempoError
from jira_tempo_mcp.config import Config
from jira_tempo_mcp.server import (
    _handle_create_issue,
    _handle_create_issue_from_template,
    _handle_list_issue_templates,
)
from jira_tempo_mcp.task_templates import (
    TaskTemplate,
    build_task_template_registry,
    discover_task_template_overrides,
    load_builtin_task_templates,
    parse_task_template,
    render_context,
)


def _make_config(**overrides: Any) -> Config:
    defaults: dict[str, Any] = {
        "jira_base_url": "https://jira.test.example",
        "jira_user": "testuser",
        "jira_pat": "fake-pat-for-testing",
        "timezone": "Europe/Moscow",
    }
    defaults.update(overrides)
    return Config(**defaults)


_VALID_TEMPLATE_YAML = """
name: demo-template
title: "{{ summary }}"
description: "Parent for {{ summary }}{%- if user_description %} — {{ user_description }}{% endif %}"
project_key: null
parent_issuetype: Task
child_issuetype: Sub-task
child_link_type: "Blocks"
tasks:
  - tag: "[alpha]"
    summary: "First child for {{ summary }}"
    description: "Detailed: {{ user_description }}"
  - summary: "Second child"
"""

# --- Schema validation -------------------------------------------------------


class TestTaskTemplateSchema:
    def test_valid_template_parses(self) -> None:
        tpl = parse_task_template(
            {
                "name": "demo",
                "title": "{{ summary }}",
                "tasks": [{"summary": "Child A"}],
            },
            source="<test>",
        )
        assert tpl.name == "demo"
        assert tpl.parent_issuetype == "Task"
        assert tpl.child_issuetype == "Sub-task"
        assert len(tpl.tasks) == 1
        assert tpl.tasks[0].tag == ""
        assert tpl.tasks[0].description == ""

    def test_invalid_yaml_name_pattern_rejected(self) -> None:
        with pytest.raises(ValueError, match="Invalid task template"):
            parse_task_template(
                {"name": "Bad Name!", "title": "t", "tasks": [{"summary": "s"}]},
                source="<test>",
            )

    def test_missing_tasks_rejected(self) -> None:
        with pytest.raises(ValueError, match="tasks"):
            parse_task_template({"name": "demo", "title": "t"}, source="<test>")

    def test_empty_tasks_rejected(self) -> None:
        with pytest.raises(ValueError, match="tasks"):
            parse_task_template({"name": "demo", "title": "t", "tasks": []}, source="<test>")

    def test_child_missing_summary_rejected(self) -> None:
        with pytest.raises(ValueError, match="Invalid task template"):
            parse_task_template(
                {"name": "demo", "title": "t", "tasks": [{"tag": "[x]"}]},
                source="<test>",
            )

    def test_legacy_project_key_field_tolerated(self) -> None:
        """A legacy `project_key` in a template file is ignored, not an error.

        The field was removed from the schema (never read by the handler);
        existing template files that still carry it must keep loading.
        """
        tpl = parse_task_template(
            {
                "name": "demo",
                "title": "t",
                "project_key": "DEVOPS",
                "tasks": [{"summary": "s"}],
            },
            source="<test>",
        )
        assert tpl.name == "demo"
        assert len(tpl.tasks) == 1

    def test_tag_with_newline_rejected(self) -> None:
        with pytest.raises(ValueError, match="tag"):
            parse_task_template(
                {
                    "name": "demo",
                    "title": "t",
                    "tasks": [{"summary": "s", "tag": "line1\nline2"}],
                },
                source="<test>",
            )

    # --- new schema keys: estimate_hours / fields / child_link_type ---------


class TestTaskTemplateNewFields:
    """estimate_hours, fields, child_link_type — schema + validation contract."""

    def test_legacy_template_without_new_keys_loads_with_defaults(self) -> None:
        """A template written before the new keys keeps loading (backward compat).

        Default child_link_type is EMPTY — the default does NOT link; linking
        is an explicit template decision (the shipped stand-preparation sets
        `child_link_type: "Blocks"`).
        """
        tpl = parse_task_template(
            {"name": "demo", "title": "t", "tasks": [{"summary": "s"}]},
            source="<test>",
        )
        assert tpl.child_link_type == ""  # default: do NOT link children
        assert tpl.fields == {}
        assert tpl.tasks[0].estimate_hours is None
        assert tpl.tasks[0].fields == {}

    def test_child_estimate_hours_positive_accepted(self) -> None:
        tpl = parse_task_template(
            {"name": "demo", "title": "t", "tasks": [{"summary": "s", "estimate_hours": 8}]},
            source="<test>",
        )
        assert tpl.tasks[0].estimate_hours == 8

    @pytest.mark.parametrize(
        "bad",
        [
            0,
            -4,
            "8",
            True,
            [8],
            {"h": 8},
            float("nan"),
            float("inf"),
            0.001,  # sub-minute: the shared validator's 1-minute floor rejects it
            10**400,  # int -> float overflow -> ValueError("too large"), no crash
        ],
    )
    def test_child_estimate_hours_invalid_rejected(self, bad: object) -> None:
        with pytest.raises(ValueError, match="estimate_hours"):
            parse_task_template(
                {"name": "demo", "title": "t", "tasks": [{"summary": "s", "estimate_hours": bad}]},
                source="<test>",
            )

    def test_template_child_link_type_empty_disables_linking(self) -> None:
        tpl = parse_task_template(
            {"name": "demo", "title": "t", "child_link_type": "", "tasks": [{"summary": "s"}]},
            source="<test>",
        )
        assert tpl.child_link_type == ""

    def test_parent_fields_accepted(self) -> None:
        tpl = parse_task_template(
            {
                "name": "demo",
                "title": "t",
                "fields": {"customfield_10100": {"value": "X"}},
                "tasks": [{"summary": "s", "fields": {"customfield_10101": "raw"}}],
            },
            source="<test>",
        )
        assert tpl.fields == {"customfield_10100": {"value": "X"}}
        assert tpl.tasks[0].fields == {"customfield_10101": "raw"}

    @pytest.mark.parametrize("bad_key", ["bad key!", "1starts_digit", "customfield_10100\n"])
    def test_invalid_field_key_rejected(self, bad_key: str) -> None:
        with pytest.raises(ValueError, match="extra_fields key"):
            parse_task_template(
                {
                    "name": "demo",
                    "title": "t",
                    "fields": {bad_key: "x"},
                    "tasks": [{"summary": "s"}],
                },
                source="<test>",
            )

    @pytest.mark.parametrize(
        "value",
        [[1, 2], None, {}, {"inner": {"nested": 1}}, {"inner": [1]}, {"inner": None}],
    )
    def test_invalid_field_value_rejected(self, value: object) -> None:
        with pytest.raises(ValueError, match="extra_fields"):
            parse_task_template(
                {
                    "name": "demo",
                    "title": "t",
                    "fields": {"customfield_10100": value},
                    "tasks": [{"summary": "s"}],
                },
                source="<test>",
            )


# --- Built-in templates -------------------------------------------------------


class TestBuiltinTaskTemplates:
    def test_stand_preparation_loads(self) -> None:
        builtins = load_builtin_task_templates()
        assert "stand-preparation" in builtins
        tpl = builtins["stand-preparation"]
        assert isinstance(tpl, TaskTemplate)
        assert len(tpl.tasks) >= 14

    def test_stand_preparation_covers_expected_tags(self) -> None:
        builtins = load_builtin_task_templates()
        tpl = builtins["stand-preparation"]
        tags = [t.tag for t in tpl.tasks]
        assert tags.count("[terraform]") == 2
        assert tags.count("[ansible]") == 2
        assert tags.count("[kubernetes]") == 2
        assert "[jenkins]" in tags
        assert "[bitbucket]" in tags
        assert "[helpdesk]" in tags
        assert "[argocd]" in tags
        assert "[hybris]" in tags
        assert "[hybris-jenkins]" in tags
        assert "[integration]" in tags

    def test_build_registry_includes_builtins(self) -> None:
        registry = build_task_template_registry()
        assert "stand-preparation" in registry

    def test_stand_preparation_estimates_match_complexity_buckets(self) -> None:
        """Owner amendment: every child estimate equals the hours of its
        «Сложность» bucket.

        The guard checks the parsed model: estimates come ONLY from the
        bucket hour counts of the ratified cheat-sheet. The shipped YAML is
        anonymized — per-child custom fields are empty placeholders, the
        operator's real bucket mapping deploys via a JTM_TEMPLATES_DIR
        override (not shipped) — so the file-level check pins the
        cheat-sheet comment and the explicit link type instead of field ids.
        """
        import re
        from pathlib import Path

        bucket_hours = {2, 8, 16, 32, 48, 64, 80, 96, 128}
        builtins = load_builtin_task_templates()
        tpl = builtins["stand-preparation"]
        assert len(tpl.tasks) == 15
        for child in tpl.tasks:
            assert child.estimate_hours in bucket_hours, child.summary
            # Shipped children carry NO custom fields (anonymized); the
            # operator's «Сложность» mapping is a user override.
            assert child.fields == {}, child.summary
        # The shipped template links explicitly (the schema default is empty).
        assert tpl.child_link_type == "Blocks"

        # The file text keeps the ratified bucket cheat-sheet (hours are part
        # of the option vocabulary) and the estimate rule.
        yaml_path = (
            Path(__file__).resolve().parents[1]
            / "src"
            / "jira_tempo_mcp"
            / "templates"
            / "tasks"
            / "stand-preparation.yaml"
        )
        text = yaml_path.read_text(encoding="utf-8")
        for bucket_line in (
            "S (2 часа)=2h",
            "M (16 часов)=16h",
            "XL (128 часов)=128h",
        ):
            assert bucket_line in text
        assert 'child_link_type: "Blocks"' in text
        # Every child still sets an explicit (empty) fields block — the slot
        # where an operator override puts the bucket mapping.
        assert len(re.findall(r"^    fields: \{\}$", text, re.M)) == 15


class TestTaskTemplateAnonymityGuard:
    """Owner rule: NOTHING non-anonymized ships in the public repo.

    The shipped surfaces must never carry live-discovered customfield ids
    (they are operator data), org-specific names, or personal identifiers.
    Real values deploy exclusively via a JTM_TEMPLATES_DIR override /
    operator config, outside the repository.

    Full matrix (wave-3, externalized wave-4): generic patterns sweep a
    shared SURFACE set unconditionally — shipped task-template YAML, builtin
    template modules, BOTH agent-guide copies (``JTM_AGENT.md`` — package-data
    included), the two integration feedback notes, the six template/api doc
    pages, both READMEs, the CHANGELOG, and the shipped src modules.
    Operator-specific forbidden literals (the
    surname, the org name) load from a local gitignored JSON file
    (``JTM_GUARD_PATTERNS_FILE`` or ``~/.config/jira-tempo-mcp/guard_patterns.json``);
    without the file the operator sweeps skip, the structural meta-guards and
    generic sweeps do not. ``test_customfield_pattern_catches_reintroduced_live_id``
    pins the detection itself so a regression is loud, not silent.
    """

    # Owner rule (wave-4): the forbidden literals themselves are personal/org
    # data and must NOT live in the public repo — not even inside this guard.
    # Patterns load from a local, gitignored JSON file; without it the
    # pattern-sweep tests skip (structural meta-guards below still run).
    GUARD_PATTERNS_FILE = os.environ.get(
        "JTM_GUARD_PATTERNS_FILE",
        str(Path("~/.config/jira-tempo-mcp/guard_patterns.json").expanduser()),
    )

    @classmethod
    def _load_guard_patterns(cls) -> dict[str, re.Pattern[str]] | None:
        """Load forbidden-literal patterns from the local operator file.

        Returns ``None`` when the file is absent (foreign checkout / fresh
        clone): the pattern sweeps skip, the structural meta-guards do not.
        """
        try:
            raw = json.loads(Path(cls.GUARD_PATTERNS_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(raw, dict) or not all(isinstance(v, str) for v in raw.values()):
            return None
        return {label: re.compile(p, re.IGNORECASE) for label, p in raw.items()}

    # Pattern-free classes enforced everywhere (no operator literals needed).
    GENERIC_PATTERNS: dict[str, re.Pattern[str]] = {
        "live customfield id": re.compile(r"customfield_\d{4,}"),
        # Project-agnostic live issue key: any <KEY>-<5+ digits>. Short
        # example keys (DEVOPS-100, PROJECT-1234) stay legal.
        "5+ digit issue key": re.compile(r"[A-Z][A-Z0-9]+-\d{5,}"),
        # Operator workspace paths must never ship: a real absolute home
        # prefix (/var/home/<name>/, /home/<name>/) or the local checkout
        # layout. Placeholders («<user>», «your-username», «/home/user/»)
        # stay legal — the structural shape is what the guard looks for.
        "workspace path": re.compile(r"/var/home/[a-z]{2,}/|/home/(?!user/)[a-z]{2,}/|LABs/MCP/"),
    }

    def _shipped_yaml_texts(self) -> dict[str, str]:
        from pathlib import Path

        tasks_dir = (
            Path(__file__).resolve().parents[1] / "src" / "jira_tempo_mcp" / "templates" / "tasks"
        )
        return {p.name: p.read_text(encoding="utf-8") for p in sorted(tasks_dir.glob("*.yaml"))}

    def _shipped_texts(self) -> dict[str, str]:
        """Full guard scope: every shipped text surface, one sweep each."""
        from pathlib import Path

        repo = Path(__file__).resolve().parents[1]
        src = repo / "src" / "jira_tempo_mcp"
        paths: list[Path] = sorted((src / "templates" / "tasks").glob("*.yaml"))
        paths += sorted((src / "templates" / "builtin").glob("*.py"))
        paths += [src / "integration" / "JTM_AGENT.md"]
        paths += [repo / "copilot-integration" / "JTM_AGENT.md"]
        # Issue #57: the shipped skill/agent prose surfaces ride the same
        # generic sweep (both source and packaged copies).
        for _int_name in (
            "jira-tempo-reports.skill.md",
            "jira-tempo-tracking-profile.skill.md",
            "jtm-jira-tempo-reports.agent.md",
        ):
            paths += [repo / "copilot-integration" / _int_name]
            paths += [src / "integration" / _int_name]
        # Wave-5: the integration feedback notes are shipped surfaces too —
        # the generic sweeps (workspace path, issue keys) cover them.
        paths += [repo / "copilot-integration" / "agent-feedback-JTM-2026-10-30.md"]
        paths += [repo / "copilot-integration" / "spec-jtm-feedback-2026-10-30.md"]
        for name in (
            "docs/api.md",
            "docs/api.ru.md",
            "docs/templates.md",
            "docs/templates.ru.md",
            "docs/task-templates.md",
            "docs/task-templates.ru.md",
            "README.md",
            "README.ru.md",
            "CHANGELOG.md",
        ):
            paths.append(repo / name)
        # Shipped src modules (tool schemas, docstrings, error texts): the
        # wave-3 scrub removed the last live field id from them, so the src
        # TEXT participates in the same sweep.
        paths += sorted(p for p in src.glob("*.py") if p.name != "__init__.py")
        return {str(p.relative_to(repo)): p.read_text(encoding="utf-8") for p in paths}

    def test_guard_finds_shipped_yaml_files(self) -> None:
        # Meta-guard: the sweep below must actually see the shipped templates.
        assert "stand-preparation.yaml" in self._shipped_yaml_texts()

    def test_guard_scope_covers_every_surface_kind(self) -> None:
        # Meta-guard (extended): the full sweep sees every guarded surface.
        names = set(self._shipped_texts())
        assert any(n.endswith("stand-preparation.yaml") for n in names)
        assert any(n.endswith("templates/builtin/default.py") for n in names)
        assert "src/jira_tempo_mcp/integration/JTM_AGENT.md" in names
        assert "copilot-integration/JTM_AGENT.md" in names
        assert "copilot-integration/agent-feedback-JTM-2026-10-30.md" in names, (
            "integration feedback note missing from guard scope"
        )
        assert "copilot-integration/spec-jtm-feedback-2026-10-30.md" in names, (
            "integration spec note missing from guard scope"
        )
        for doc in (
            "docs/api.md",
            "docs/api.ru.md",
            "docs/templates.md",
            "docs/templates.ru.md",
            "docs/task-templates.md",
            "docs/task-templates.ru.md",
            "README.md",
            "README.ru.md",
            "CHANGELOG.md",
        ):
            assert doc in names, doc
        assert "src/jira_tempo_mcp/server.py" in names
        assert "src/jira_tempo_mcp/client.py" in names
        assert "src/jira_tempo_mcp/utils.py" in names

    def test_shipped_yaml_carries_no_customfield_ids(self) -> None:
        for name, text in self._shipped_yaml_texts().items():
            assert self.GENERIC_PATTERNS["live customfield id"].search(text) is None, name

    def test_shipped_yaml_is_org_name_free(self) -> None:
        patterns = self._load_guard_patterns()
        if patterns is None:
            pytest.skip("guard patterns file not available outside operator checkout")
        org = patterns.get("org name")
        if org is None:
            pytest.skip("no 'org name' pattern in the local guard patterns file")
        for name, text in self._shipped_yaml_texts().items():
            assert org.search(text) is None, name

    def test_shipped_surfaces_carry_no_personal_or_org_markers(self) -> None:
        patterns = self._load_guard_patterns()
        sweeps: dict[str, list[tuple[str, re.Pattern[str]]]] = {
            "generic": list(self.GENERIC_PATTERNS.items()),
        }
        if patterns is not None:
            sweeps["operator"] = list(patterns.items())
        for surface_set, sweep in (
            (self._shipped_yaml_texts(), sweeps["generic"]),
            (self._shipped_texts(), sweeps["generic"] + sweeps.get("operator", [])),
        ):
            for name, text in surface_set.items():
                for label, pattern in sweep:
                    assert pattern.search(text) is None, f"{name}: {label}"

    def test_customfield_pattern_catches_reintroduced_live_id(self) -> None:
        # Mutation probe: if a live-style id (any customfield_<4+ digits>)
        # ever re-enters a guarded surface, the sweep above must go red —
        # pin the detection behaviour itself with a synthetic probe value.
        assert self.GENERIC_PATTERNS["live customfield id"].search("(e.g. customfield_99999)")
        # And the placeholder shipped instead must NOT trip it.
        assert (
            self.GENERIC_PATTERNS["live customfield id"].search("(e.g. customfield_XXXXX)") is None
        )


# --- Loader warning on unknown keys (D2) ---------------------------------------


class TestTaskTemplateUnknownKeyWarning:
    def test_unknown_top_level_key_warns_but_loads(self, caplog: pytest.LogCaptureFixture) -> None:
        """A typo'd key (`estimates_hours`) loads with a logged warning."""
        with caplog.at_level(logging.WARNING, logger="jira_tempo_mcp.task_templates"):
            tpl = parse_task_template(
                {
                    "name": "demo",
                    "title": "t",
                    "estimates_hours": 8,  # unknown -> warning, load continues
                    "tasks": [{"summary": "s"}],
                },
                source="<test>",
            )
        assert tpl.name == "demo"
        assert any(
            "estimates_hours" in rec.message and "unknown top-level" in rec.message
            for rec in caplog.records
        )

    def test_unknown_child_key_warns_but_loads(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.WARNING, logger="jira_tempo_mcp.task_templates"):
            tpl = parse_task_template(
                {
                    "name": "demo",
                    "title": "t",
                    "tasks": [{"summary": "s", "estimate_hour": 8}],
                },
                source="<test>",
            )
        assert len(tpl.tasks) == 1
        assert any(
            "estimate_hour" in rec.message and "tasks[0]" in rec.message for rec in caplog.records
        )

    def test_legacy_project_key_does_not_warn(self, caplog: pytest.LogCaptureFixture) -> None:
        """The removed `project_key` is a known legacy key — no warning noise."""
        with caplog.at_level(logging.WARNING, logger="jira_tempo_mcp.task_templates"):
            parse_task_template(
                {
                    "name": "demo",
                    "title": "t",
                    "project_key": "DEVOPS",
                    "tasks": [{"summary": "s"}],
                },
                source="<test>",
            )
        assert not [rec for rec in caplog.records if "unknown" in rec.message]

    def test_clean_template_does_not_warn(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.WARNING, logger="jira_tempo_mcp.task_templates"):
            parse_task_template(
                {
                    "name": "demo",
                    "title": "t",
                    "child_link_type": "Blocks",
                    "tasks": [{"summary": "s", "estimate_hours": 8}],
                },
                source="<test>",
            )
        assert not [rec for rec in caplog.records if "unknown" in rec.message]


# --- Jinja2 rendering ---------------------------------------------------------


class TestTaskTemplateRendering:
    def test_render_context_contains_expected_keys(self) -> None:
        ctx = render_context("Fix the build", "DEVOPS", user_description="urgent")
        assert ctx == {
            "summary": "Fix the build",
            "user_description": "urgent",
            "project_key": "DEVOPS",
            "today": ctx["today"],
        }
        assert len(ctx["today"]) == 10  # ISO date

    def test_summary_renders_into_child_descriptions(self) -> None:
        tpl = parse_task_template(
            {
                "name": "demo",
                "title": "Parent: {{ summary }}",
                "tasks": [
                    {"summary": "Child for {{ summary }}"},
                ],
            },
            source="<test>",
        )
        rendered = tpl.render(render_context("deploy nginx", "DEVOPS"))
        assert rendered.parent_summary == "Parent: deploy nginx"
        assert rendered.children[0].summary == "Child for deploy nginx"

    def test_missing_child_description_duplicates_summary(self) -> None:
        """Owner rule: no description -> duplicate the rendered summary."""
        tpl = parse_task_template(
            {
                "name": "demo",
                "title": "t",
                "tasks": [{"summary": "Only a summary {{ summary }}"}],
            },
            source="<test>",
        )
        rendered = tpl.render(render_context("XYZ", "DEVOPS"))
        assert rendered.children[0].summary == "Only a summary XYZ"
        assert rendered.children[0].description == "Only a summary XYZ"

    def test_tag_prefix_rendered_into_summary(self) -> None:
        tpl = parse_task_template(
            {
                "name": "demo",
                "title": "t",
                "tasks": [{"tag": "[terraform]", "summary": "Create IaC"}],
            },
            source="<test>",
        )
        rendered = tpl.render(render_context("s", "DEVOPS"))
        assert rendered.children[0].summary == "[terraform] Create IaC"

    def test_render_returns_named_tuple_with_estimate_and_fields(self) -> None:
        """RenderedTemplate/RenderedChild carry estimate + raw fields passthrough."""
        from jira_tempo_mcp.task_templates import RenderedChild, RenderedTemplate

        tpl = parse_task_template(
            {
                "name": "demo",
                "title": "t",
                "fields": {"customfield_10100": {"value": "{{ summary }}"}},
                "tasks": [
                    {
                        "summary": "s",
                        "estimate_hours": 16,
                        "fields": {"customfield_10101": {"value": "{{ summary }}"}},
                    },
                ],
            },
            source="<test>",
        )
        rendered = tpl.render(render_context("CTX", "DEVOPS"))
        assert isinstance(rendered, RenderedTemplate)
        assert rendered.parent_fields == {"customfield_10100": {"value": "{{ summary }}"}}
        child = rendered.children[0]
        assert isinstance(child, RenderedChild)
        assert child.estimate_hours == 16
        # fields values are RAW passthrough — jinja2 never renders them.
        assert child.fields == {"customfield_10101": {"value": "{{ summary }}"}}

    def test_sandbox_escape_rejected(self) -> None:
        from jira_tempo_mcp.task_templates import TemplateRenderError

        tpl = parse_task_template(
            {
                "name": "evil",
                "title": "{{ ''.__class__.__init__.__globals__ }}",
                "tasks": [{"summary": "s"}],
            },
            source="<test>",
        )
        with pytest.raises(TemplateRenderError, match="sandbox escape"):
            tpl.render(render_context("s", "DEVOPS"))

    def test_broken_expression_raises_render_error(self) -> None:
        from jira_tempo_mcp.task_templates import TemplateRenderError

        tpl = parse_task_template(
            {
                "name": "demo",
                "title": "{{ undefined_var | bad_filter }}",
                "tasks": [{"summary": "s"}],
            },
            source="<test>",
        )
        with pytest.raises(TemplateRenderError, match="failed to render"):
            tpl.render(render_context("s", "DEVOPS"))

    def test_user_description_flows_into_parent_description(self) -> None:
        tpl = parse_task_template(
            {
                "name": "demo",
                "title": "t",
                "description": "Context: {{ user_description }}",
                "tasks": [{"summary": "s"}],
            },
            source="<test>",
        )
        rendered = tpl.render(render_context("s", "DEVOPS", user_description="pilot only"))
        assert rendered.parent_description == "Context: pilot only"
        assert rendered.parent_summary == "t"


# --- Registry precedence -------------------------------------------------------


class TestTaskTemplateRegistry:
    def test_overrides_empty_dir_yields_nothing(self, tmp_path: Any) -> None:
        assert discover_task_template_overrides(str(tmp_path)) == {}

    def test_overrides_missing_dir_yields_nothing(self, tmp_path: Any) -> None:
        assert discover_task_template_overrides(str(tmp_path / "nope")) == {}

    def test_overrides_empty_config_yields_nothing(self) -> None:
        assert discover_task_template_overrides("") == {}

    def test_overrides_tilde_in_config_dir_expanded(self, tmp_path: Any) -> None:
        """A leading `~` in the override dir is expanded to $HOME."""
        home = os.environ["HOME"]
        try:
            os.environ["HOME"] = str(tmp_path)
            (tmp_path / ".config" / "task-templates").mkdir(parents=True)
            (tmp_path / ".config" / "task-templates" / "homed.yaml").write_text(
                _VALID_TEMPLATE_YAML, encoding="utf-8"
            )
            found = discover_task_template_overrides("~/.config/task-templates")
        finally:
            os.environ["HOME"] = home
        # The tilde path resolved under the temp $HOME and the file was found
        # there — proves expanduser() ran (a literal `~/.config/...` relative
        # path would not exist on disk).
        assert "demo-template" in found

    def test_user_file_adds_template(self, tmp_path: Any) -> None:
        (tmp_path / "extra.yaml").write_text(_VALID_TEMPLATE_YAML, encoding="utf-8")
        found = discover_task_template_overrides(str(tmp_path))
        assert "demo-template" in found
        assert found["demo-template"].child_issuetype == "Sub-task"

    def test_invalid_user_file_skipped_not_fatal(self, tmp_path: Any) -> None:
        (tmp_path / "broken.yaml").write_text("name: [unclosed\n", encoding="utf-8")
        (tmp_path / "good.yaml").write_text(_VALID_TEMPLATE_YAML, encoding="utf-8")
        found = discover_task_template_overrides(str(tmp_path))
        assert list(found) == ["demo-template"]

    def test_unreadable_or_binary_user_file_skipped_not_fatal(
        self, tmp_path: Any, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A binary or unreadable .yaml is skipped with a warning (N1).

        Regression for the deep-review finding: the override loader caught
        only ValueError, so UnicodeDecodeError/OSError from one bad file
        crashed the whole registry build — contradicting the degradation
        promise in docs/task-templates.md.
        """
        # UTF-16 BOM bytes pose as .yaml and explode read_text(utf-8) with
        # UnicodeDecodeError; valid UTF-8 bytes would decode into garbage
        # that _load_yaml_file reports as ValueError instead.
        (tmp_path / "binary.yaml").write_bytes(b"\xff\xfe" + b"\x00\x0a" * 8)
        (tmp_path / "good.yaml").write_text(_VALID_TEMPLATE_YAML, encoding="utf-8")
        with caplog.at_level(logging.WARNING, logger="jira_tempo_mcp.task_templates"):
            found = discover_task_template_overrides(str(tmp_path))
        assert list(found) == ["demo-template"]
        assert any("binary.yaml" in rec.message for rec in caplog.records)

    def test_non_yaml_files_ignored(self, tmp_path: Any) -> None:
        (tmp_path / "readme.txt").write_text("not a template", encoding="utf-8")
        (tmp_path / "_private.yaml").write_text(_VALID_TEMPLATE_YAML, encoding="utf-8")
        assert discover_task_template_overrides(str(tmp_path)) == {}

    def test_user_override_replaces_builtin_by_name(self, tmp_path: Any) -> None:
        """A user file with the same template name replaces the built-in."""
        override_yaml = """
name: stand-preparation
title: "OVERRIDE {{ summary }}"
tasks:
  - summary: "Only one child"
"""
        (tmp_path / "stand-preparation.yaml").write_text(override_yaml, encoding="utf-8")
        registry = build_task_template_registry(str(tmp_path))
        tpl = registry["stand-preparation"]
        assert tpl.title == "OVERRIDE {{ summary }}"
        assert len(tpl.tasks) == 1

    def test_registry_without_override_dir_keeps_builtin(self) -> None:
        registry = build_task_template_registry("")
        tpl = registry["stand-preparation"]
        assert len(tpl.tasks) >= 14


# --- list_issue_templates handler ----------------------------------------------


class TestListIssueTemplatesTool:
    async def test_lists_builtin_template_with_child_count(self) -> None:
        config = _make_config()
        result = await _handle_list_issue_templates(
            {}, config, cast(JiraTempoClient, AsyncMock(spec=JiraTempoClient))
        )
        assert "Task templates (1):" in result
        assert "stand-preparation" in result
        assert "children=15" in result

    async def test_lists_user_override_too(self, tmp_path: Any) -> None:
        (tmp_path / "extra.yaml").write_text(_VALID_TEMPLATE_YAML, encoding="utf-8")
        config = _make_config(task_template_dir=str(tmp_path))
        result = await _handle_list_issue_templates(
            {}, config, cast(JiraTempoClient, AsyncMock(spec=JiraTempoClient))
        )
        assert "Task templates (2):" in result
        assert "demo-template" in result
        assert "stand-preparation" in result


# --- create_issue_from_template handler (mock transport) ------------------------


def _client_with_transport(handler: Any) -> JiraTempoClient:
    config = _make_config()
    client = JiraTempoClient(config)
    client._client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        timeout=30.0,
        verify=True,
        follow_redirects=False,
    )
    return client


class TestCreateIssueFromTemplateTool:
    async def test_happy_path_creates_parent_and_children(self, tmp_path: Any) -> None:
        """Simple 2-child template: parent + 2 children + Blocks links in order."""
        (tmp_path / "demo-template.yaml").write_text(_VALID_TEMPLATE_YAML, encoding="utf-8")
        config = _make_config(task_template_dir=str(tmp_path))
        created: list[dict[str, Any]] = []
        links: list[dict[str, Any]] = []
        counter = {"n": 100}

        def handler(request: httpx.Request) -> httpx.Response:
            import json as _json

            if request.url.path.endswith("/issueLink"):
                links.append(_json.loads(request.content.decode("utf-8")))
                return httpx.Response(201, json={"id": "50000", "self": "link"})
            payload = _json.loads(request.content.decode("utf-8"))
            fields = payload["fields"]
            counter["n"] += 1
            key = f"DEVOPS-{counter['n']}"
            created.append({"fields": fields})
            return httpx.Response(201, json={"id": str(counter["n"]), "key": key, "self": "u"})

        client = _client_with_transport(handler)
        try:
            result = await _handle_create_issue_from_template(
                {
                    "template": "demo-template",
                    "project_key": "devops",
                    "summary": "Deploy nginx",
                    "description": "pilot",
                },
                config,
                client,
            )
        finally:
            await client.aclose()

        assert len(created) == 3  # parent + 2 children
        # Parent payload: title from template, issuetype Task.
        assert created[0]["fields"]["summary"] == "Deploy nginx"
        assert created[0]["fields"]["issuetype"] == {"name": "Task"}
        assert "pilot" in created[0]["fields"]["description"]
        # Children: tag prefix + summary; parent_key wired to the parent.
        assert created[1]["fields"]["summary"] == "[alpha] First child for Deploy nginx"
        assert created[1]["fields"]["issuetype"] == {"name": "Sub-task"}
        assert created[1]["fields"]["parent"] == {"key": "DEVOPS-101"}
        assert created[2]["fields"]["parent"] == {"key": "DEVOPS-101"}
        # The second child has no description -> duplicates its summary.
        assert created[2]["fields"]["description"] == "Second child"
        # Default child_link_type=Blocks: child (outward) blocks parent (inward).
        assert len(links) == 2
        assert links[0]["type"] == {"name": "Blocks"}
        assert links[0]["inwardIssue"] == {"key": "DEVOPS-101"}
        assert links[0]["outwardIssue"] == {"key": "DEVOPS-102"}
        assert links[1]["outwardIssue"] == {"key": "DEVOPS-103"}
        # Output cites parent and both created children.
        assert "DEVOPS-101" in result
        assert "DEVOPS-102" in result
        assert "DEVOPS-103" in result
        assert "All children created successfully." in result

    async def test_builtin_stand_creates_15_children(self) -> None:
        """The built-in stand-preparation template: parent + 15 estimated children."""
        config = _make_config()
        counter = {"n": 0}
        child_payloads: list[dict[str, Any]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            import json as _json

            if request.url.path.endswith("/issueLink"):
                return httpx.Response(201, json={"id": "50000", "self": "link"})
            counter["n"] += 1
            payload = _json.loads(request.content.decode("utf-8"))
            if counter["n"] > 1:
                child_payloads.append(payload["fields"])
            return httpx.Response(
                201,
                json={"id": str(counter["n"]), "key": f"DEVOPS-{counter['n']}", "self": "u"},
            )

        client = _client_with_transport(handler)
        try:
            result = await _handle_create_issue_from_template(
                {
                    "template": "stand-preparation",
                    "project_key": "DEVOPS",
                    "summary": "Новый стенд ландшафта",
                },
                config,
                client,
            )
        finally:
            await client.aclose()
        assert counter["n"] == 16  # 1 parent + 15 children
        assert "(15/15)" in result
        assert "All children created successfully." in result
        # Every built-in child carries a bucket-consistent time estimate.
        assert len(child_payloads) == 15
        for fields in child_payloads:
            assert "timetracking" in fields
        assert "(32h, created)" in result  # terraform / hybris / стабилизация buckets

    async def test_child_failure_stops_and_reports_partial(self, tmp_path: Any) -> None:
        """Child 3 fails -> 2 created, failed flag, no rollback, no 4th child call.

        The template carries no child_link_type — the schema DEFAULT is empty,
        so zero link calls happen (linking is an explicit template decision).
        """
        simple_yaml = """
name: fail-demo
title: "P {{ summary }}"
tasks:
  - summary: "Child 1"
  - summary: "Child 2"
  - summary: "Child 3"
  - summary: "Child 4"
"""
        (tmp_path / "fail-demo.yaml").write_text(simple_yaml, encoding="utf-8")
        config = _make_config(task_template_dir=str(tmp_path))
        issue_calls: list[str] = []
        link_calls: list[dict[str, Any]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            import json as _json

            if request.url.path.endswith("/issueLink"):
                link_calls.append(_json.loads(request.content.decode("utf-8")))
                return httpx.Response(201, json={"id": "1", "self": "link"})
            fields = _json.loads(request.content.decode("utf-8"))["fields"]
            issue_calls.append(fields["summary"])
            # Parent + first two children succeed; the third child fails.
            if len(issue_calls) >= 4:
                return httpx.Response(400, json={"errorMessages": ["boom"]})
            return httpx.Response(
                201,
                json={
                    "id": str(len(issue_calls)),
                    "key": f"DEVOPS-{len(issue_calls)}",
                    "self": "u",
                },
            )

        client = _client_with_transport(handler)
        try:
            result = await _handle_create_issue_from_template(
                {"template": "fail-demo", "project_key": "DEVOPS", "summary": "S"},
                config,
                client,
            )
        finally:
            await client.aclose()

        # Exactly 4 issue calls: parent + 2 successes + 1 failure. No 4th child.
        # Mock keys off the call counter: parent = call 1 -> DEVOPS-1,
        # so the two created children are DEVOPS-2 and DEVOPS-3.
        assert len(issue_calls) == 4
        assert link_calls == []  # default child_link_type is empty: no linking
        assert "Created children (2/4):" in result
        assert "DEVOPS-2 (created)" in result
        assert "DEVOPS-3 (created)" in result
        assert "Child 3 (failed" in result
        assert "NOT rolled back" in result
        assert "Child 4" not in result  # never attempted

    async def test_parent_key_mode_attaches_without_parent(self, tmp_path: Any) -> None:
        """parent_key set -> NO parent create call; children anchor to the given key."""
        (tmp_path / "demo-template.yaml").write_text(_VALID_TEMPLATE_YAML, encoding="utf-8")
        config = _make_config(task_template_dir=str(tmp_path))
        issue_calls: list[dict[str, Any]] = []
        links: list[dict[str, Any]] = []
        counter = {"n": 200}

        def handler(request: httpx.Request) -> httpx.Response:
            import json as _json

            if request.url.path.endswith("/issueLink"):
                links.append(_json.loads(request.content.decode("utf-8")))
                return httpx.Response(201, json={"id": "1", "self": "link"})
            payload = _json.loads(request.content.decode("utf-8"))
            counter["n"] += 1
            key = f"DEVOPS-{counter['n']}"
            issue_calls.append(payload["fields"])
            return httpx.Response(201, json={"id": str(counter["n"]), "key": key, "self": "u"})

        client = _client_with_transport(handler)
        try:
            result = await _handle_create_issue_from_template(
                {
                    "template": "demo-template",
                    "project_key": "DEVOPS",
                    "summary": "Deploy nginx",
                    "parent_key": "devops-55",
                },
                config,
                client,
            )
        finally:
            await client.aclose()

        # Exactly 2 issue calls — both children; no parent creation.
        assert len(issue_calls) == 2
        assert issue_calls[0]["issuetype"] == {"name": "Sub-task"}
        assert issue_calls[0]["parent"] == {"key": "DEVOPS-55"}
        # Links anchor to the EXISTING parent (child blocks parent).
        assert links[0]["inwardIssue"] == {"key": "DEVOPS-55"}
        assert links[0]["outwardIssue"] == {"key": "DEVOPS-201"}
        # Report opens with the attach notice, not "Created parent".
        assert result.startswith("Attaching children to existing parent DEVOPS-55.")
        assert "Created parent" not in result

    async def test_link_children_false_skips_links(self, tmp_path: Any) -> None:
        (tmp_path / "demo-template.yaml").write_text(_VALID_TEMPLATE_YAML, encoding="utf-8")
        config = _make_config(task_template_dir=str(tmp_path))
        link_calls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/issueLink"):
                link_calls.append(request.url.path)
                return httpx.Response(201, json={"id": "1", "self": "link"})
            counter = {"n": 300}
            return httpx.Response(
                201, json={"id": "1", "key": f"DEVOPS-{counter['n']}", "self": "u"}
            )

        client = _client_with_transport(handler)
        try:
            result = await _handle_create_issue_from_template(
                {
                    "template": "demo-template",
                    "project_key": "DEVOPS",
                    "summary": "S",
                    "link_children": False,
                },
                config,
                client,
            )
        finally:
            await client.aclose()
        assert link_calls == []
        assert "All children created successfully." in result

    async def test_empty_child_link_type_skips_links(self, tmp_path: Any) -> None:
        yaml_no_link = """
name: nolink-demo
title: "P {{ summary }}"
child_link_type: ""
tasks:
  - summary: "Child 1"
  - summary: "Child 2"
"""
        (tmp_path / "nolink-demo.yaml").write_text(yaml_no_link, encoding="utf-8")
        config = _make_config(task_template_dir=str(tmp_path))
        link_calls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:

            if request.url.path.endswith("/issueLink"):
                link_calls.append(request.url.path)
                return httpx.Response(201, json={"id": "1", "self": "link"})
            return httpx.Response(
                201, json={"id": "1", "key": f"DEVOPS-{len(link_calls) + 400}", "self": "u"}
            )

        client = _client_with_transport(handler)
        try:
            result = await _handle_create_issue_from_template(
                {"template": "nolink-demo", "project_key": "DEVOPS", "summary": "S"},
                config,
                client,
            )
        finally:
            await client.aclose()
        assert link_calls == []
        assert "All children created successfully." in result

    async def test_link_failure_does_not_stop_children(self, tmp_path: Any) -> None:
        """A failing link is reported inline; remaining children keep creating."""
        (tmp_path / "demo-template.yaml").write_text(_VALID_TEMPLATE_YAML, encoding="utf-8")
        config = _make_config(task_template_dir=str(tmp_path))
        created_keys: list[str] = []
        link_calls: list[int] = []
        counter = {"n": 500}

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/issueLink"):
                link_calls.append(len(link_calls))
                return httpx.Response(400, json={"errorMessages": ["link type not found"]})
            counter["n"] += 1
            key = f"DEVOPS-{counter['n']}"
            created_keys.append(key)
            return httpx.Response(201, json={"id": str(counter["n"]), "key": key, "self": "u"})

        client = _client_with_transport(handler)
        try:
            result = await _handle_create_issue_from_template(
                {"template": "demo-template", "project_key": "DEVOPS", "summary": "S"},
                config,
                client,
            )
        finally:
            await client.aclose()

        # All 3 issue POSTs succeeded: parent (501) + both children (502, 503);
        # both link attempts failed (400) and were reported inline.
        assert created_keys == ["DEVOPS-501", "DEVOPS-502", "DEVOPS-503"]
        assert len(link_calls) == 2
        assert "(2/2)" in result
        assert "DEVOPS-502 (created)" in result
        assert "DEVOPS-503 (created)" in result
        assert result.count("! link failed:") == 2
        assert "link type not found" in result
        assert "All children created, but some links failed" in result

    async def test_extra_fields_merge_last_wins_for_parent_and_children(
        self, tmp_path: Any
    ) -> None:
        yaml_with_fields = """
name: fields-demo
title: "P {{ summary }}"
fields:
  customfield_10100:
    value: "parent-template"
tasks:
  - summary: "Child 1"
    fields:
      customfield_10101:
        value: "child-template"
  - summary: "Child 2"
"""
        (tmp_path / "fields-demo.yaml").write_text(yaml_with_fields, encoding="utf-8")
        config = _make_config(task_template_dir=str(tmp_path))
        payloads: list[dict[str, Any]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            import json as _json

            if request.url.path.endswith("/issueLink"):
                return httpx.Response(201, json={"id": "1", "self": "link"})
            payload = _json.loads(request.content.decode("utf-8"))
            payloads.append(payload["fields"])
            key = f"DEVOPS-{len(payloads) + 600}"
            return httpx.Response(201, json={"id": "1", "key": key, "self": "u"})

        client = _client_with_transport(handler)
        try:
            result = await _handle_create_issue_from_template(
                {
                    "template": "fields-demo",
                    "project_key": "DEVOPS",
                    "summary": "S",
                    "extra_fields": {
                        "customfield_10100": {"value": "override"},
                        "customfield_99999": "extra",
                    },
                },
                config,
                client,
            )
        finally:
            await client.aclose()

        assert len(payloads) == 3  # parent + 2 children
        # Parent: template field OVERRIDDEN by extra_fields (last-wins).
        assert payloads[0]["customfield_10100"] == {"value": "override"}
        assert payloads[0]["customfield_99999"] == "extra"
        # Child 1: keeps its own field, gains both extras.
        assert payloads[1]["customfield_10101"] == {"value": "child-template"}
        assert payloads[1]["customfield_10100"] == {"value": "override"}
        assert payloads[1]["customfield_99999"] == "extra"
        # Child 2 (no template fields): extras only.
        assert payloads[2]["customfield_10100"] == {"value": "override"}
        assert "(2/2)" in result

    async def test_unknown_template_rejected(self) -> None:
        config = _make_config()
        mock_client = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match="Unknown task template 'nope'"):
            await _handle_create_issue_from_template(
                {"template": "nope", "project_key": "DEVOPS", "summary": "S"},
                config,
                cast(JiraTempoClient, mock_client),
            )
        mock_client.create_issue.assert_not_called()

    async def test_empty_summary_rejected(self) -> None:
        config = _make_config()
        mock_client = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match="summary"):
            await _handle_create_issue_from_template(
                {"template": "stand-preparation", "project_key": "DEVOPS", "summary": "  "},
                config,
                cast(JiraTempoClient, mock_client),
            )
        mock_client.create_issue.assert_not_called()

    async def test_empty_project_key_rejected(self) -> None:
        config = _make_config()
        mock_client = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match="project_key"):
            await _handle_create_issue_from_template(
                {"template": "stand-preparation", "project_key": "", "summary": "S"},
                config,
                cast(JiraTempoClient, mock_client),
            )
        mock_client.create_issue.assert_not_called()

    async def test_empty_template_name_rejected(self) -> None:
        config = _make_config()
        mock_client = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match="template"):
            await _handle_create_issue_from_template(
                {"template": "", "project_key": "DEVOPS", "summary": "S"},
                config,
                cast(JiraTempoClient, mock_client),
            )
        mock_client.create_issue.assert_not_called()

    async def test_parent_payload_without_key_aborts_no_orphans(self) -> None:
        """Parent response missing `key` -> abort before any child is created.

        Regression for the silent-orphan bug: without this check the handler
        created all children unlinked (parent field omitted) and reported
        "Created parent ?". Now the parent step counts as a failure and the
        call aborts per the stop-on-first-failure contract.
        """
        calls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            import json as _json

            fields = _json.loads(request.content.decode("utf-8"))["fields"]
            calls.append(fields["summary"])
            # Parent create succeeds but returns no `key` (defect case).
            return httpx.Response(201, json={"id": "1", "self": "u"})

        client = _client_with_transport(handler)
        try:
            with pytest.raises(JiraTempoError) as exc_info:
                await _handle_create_issue_from_template(
                    {
                        "template": "stand-preparation",
                        "project_key": "DEVOPS",
                        "summary": "S",
                    },
                    _make_config(),
                    client,
                )
        finally:
            await client.aclose()
        # N2: the abort error preserves the parent's evidence (id/self) so
        # the user can locate and clean up the orphaned parent in Jira.
        message = str(exc_info.value)
        assert "did not return an issue key" in message
        assert "id=1" in message
        assert "self=u" in message
        assert "may already exist" in message
        # Exactly one HTTP call: the parent. No children were attempted.
        assert len(calls) == 1

    async def test_parent_failure_aborts_whole_call(self) -> None:
        """A parent-creation failure aborts before any child is attempted."""

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(400, json={"errorMessages": ["parent rejected"]})

        client = _client_with_transport(handler)
        try:
            with pytest.raises(JiraTempoError, match="400"):
                await _handle_create_issue_from_template(
                    {
                        "template": "stand-preparation",
                        "project_key": "DEVOPS",
                        "summary": "S",
                    },
                    _make_config(),
                    client,
                )
        finally:
            await client.aclose()

    async def test_attach_mode_with_extra_fields_reports_children_only(self, tmp_path: Any) -> None:
        """C1: attach mode + parent-side fields -> the report says children-only."""
        (tmp_path / "demo-template.yaml").write_text(_VALID_TEMPLATE_YAML, encoding="utf-8")
        config = _make_config(task_template_dir=str(tmp_path))

        def handler(request: httpx.Request) -> httpx.Response:
            import json as _json

            if request.url.path.endswith("/issueLink"):
                return httpx.Response(201, json={"id": "1", "self": "link"})
            payload = _json.loads(request.content.decode("utf-8"))
            key = f"DEVOPS-{700 + len(payload['fields'])}"
            return httpx.Response(201, json={"id": "9", "key": key, "self": "u"})

        client = _client_with_transport(handler)
        try:
            result = await _handle_create_issue_from_template(
                {
                    "template": "demo-template",
                    "project_key": "DEVOPS",
                    "summary": "S",
                    "parent_key": "DEVOPS-55",
                    "extra_fields": {"customfield_12345": {"value": "Example"}},
                },
                config,
                client,
            )
        finally:
            await client.aclose()
        assert result.startswith("Attaching children to existing parent DEVOPS-55.")
        assert (
            "(attach mode: parent-side fields applied to children only — "
            "the parent already exists and is not updated)" in result
        )

    async def test_attach_mode_merges_parent_fields_into_children(self, tmp_path: Any) -> None:
        """Attach mode: template parent `fields` are merged onto every child.

        The parent is never created in attach mode, so its fields would be
        lost — they reach the children instead.
        """
        yaml_parent_fields = """
name: pf-demo
title: "P {{ summary }}"
child_link_type: ""
fields:
  customfield_30001: "project-zone"
tasks:
  - summary: "Child 1"
  - summary: "Child 2"
"""
        (tmp_path / "pf-demo.yaml").write_text(yaml_parent_fields, encoding="utf-8")
        config = _make_config(task_template_dir=str(tmp_path))
        captured: list[dict[str, Any]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            import json as _json

            payload = _json.loads(request.content.decode("utf-8"))
            captured.append(payload["fields"])
            return httpx.Response(201, json={"id": "9", "key": "DEVOPS-800", "self": "u"})

        client = _client_with_transport(handler)
        try:
            await _handle_create_issue_from_template(
                {
                    "template": "pf-demo",
                    "project_key": "DEVOPS",
                    "summary": "S",
                    "parent_key": "DEVOPS-55",
                },
                config,
                client,
            )
        finally:
            await client.aclose()
        # No parent create call happens in attach mode: every captured
        # payload is a child, and each carries the parent-side field.
        assert len(captured) == 2
        for fields in captured:
            assert fields["customfield_30001"] == "project-zone"

    async def test_attach_mode_merge_conflict_child_and_extra_win(self, tmp_path: Any) -> None:
        """Attach mode merge order parent -> child fields -> extra (last-wins)."""
        yaml_conflict = """
name: conflict-demo
title: "P {{ summary }}"
child_link_type: ""
fields:
  customfield_30001: "parent-value"
  customfield_30002: "parent-only"
tasks:
  - summary: "Child 1"
    fields:
      customfield_30001: "child-value"
      customfield_30003: "child-only"
"""
        (tmp_path / "conflict-demo.yaml").write_text(yaml_conflict, encoding="utf-8")
        config = _make_config(task_template_dir=str(tmp_path))
        child_payloads: list[dict[str, Any]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            import json as _json

            payload = _json.loads(request.content.decode("utf-8"))
            child_payloads.append(payload["fields"])
            return httpx.Response(201, json={"id": "9", "key": "DEVOPS-800", "self": "u"})

        client = _client_with_transport(handler)
        try:
            await _handle_create_issue_from_template(
                {
                    "template": "conflict-demo",
                    "project_key": "DEVOPS",
                    "summary": "S",
                    "parent_key": "DEVOPS-55",
                    "extra_fields": {"customfield_30001": {"value": "extra-value"}},
                },
                config,
                client,
            )
        finally:
            await client.aclose()
        assert len(child_payloads) == 1
        fields = child_payloads[0]
        # extra_fields beat the child's own field, which beat the parent's.
        assert fields["customfield_30001"] == {"value": "extra-value"}
        # Parent-side field with no conflict passes through to the child.
        assert fields["customfield_30002"] == "parent-only"
        # The child's own extra field (no conflict) stays.
        assert fields["customfield_30003"] == "child-only"

    async def test_attach_mode_merge_conflict_child_wins_without_extra(self, tmp_path: Any) -> None:
        """Attach mode parent-vs-child conflict with NO extra_fields: child wins.

        Middle layer only: {**parent_fields, **child.fields} — the child's
        own value must override the inherited parent-side value.
        """
        yaml_conflict = """
name: conflict2-demo
title: "P {{ summary }}"
child_link_type: ""
fields:
  customfield_30004: "parent-value"
tasks:
  - summary: "Child 1"
    fields:
      customfield_30004: "child-value"
"""
        (tmp_path / "conflict2-demo.yaml").write_text(yaml_conflict, encoding="utf-8")
        config = _make_config(task_template_dir=str(tmp_path))
        child_payloads: list[dict[str, Any]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            import json as _json

            payload = _json.loads(request.content.decode("utf-8"))
            child_payloads.append(payload["fields"])
            return httpx.Response(201, json={"id": "9", "key": "DEVOPS-800", "self": "u"})

        client = _client_with_transport(handler)
        try:
            await _handle_create_issue_from_template(
                {
                    "template": "conflict2-demo",
                    "project_key": "DEVOPS",
                    "summary": "S",
                    "parent_key": "DEVOPS-55",
                },
                config,
                client,
            )
        finally:
            await client.aclose()
        assert len(child_payloads) == 1
        assert child_payloads[0]["customfield_30004"] == "child-value"

    async def test_create_mode_does_not_inherit_parent_fields(self, tmp_path: Any) -> None:
        """Create mode keeps template parent fields ON the parent.

        Attach mode merges parent-side fields onto every child (the parent
        is never created there); create mode DOES create the parent, so the
        parent fields belong to the parent payload only — children carry
        neither of them (P1 regression: the merged mapping used to leak
        parent fields into every child payload in both modes).
        """
        yaml_parent_fields = """
name: cpf-demo
title: "P {{ summary }}"
child_link_type: ""
fields:
  customfield_30001: "project-zone"
  customfield_30002: "parent-only"
tasks:
  - summary: "Child 1"
  - summary: "Child 2"
"""
        (tmp_path / "cpf-demo.yaml").write_text(yaml_parent_fields, encoding="utf-8")
        config = _make_config(task_template_dir=str(tmp_path))
        payloads: list[dict[str, Any]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            import json as _json

            payload = _json.loads(request.content.decode("utf-8"))
            payloads.append(payload["fields"])
            return httpx.Response(201, json={"id": "9", "key": "DEVOPS-800", "self": "u"})

        client = _client_with_transport(handler)
        try:
            await _handle_create_issue_from_template(
                {"template": "cpf-demo", "project_key": "DEVOPS", "summary": "S"},
                config,
                client,
            )
        finally:
            await client.aclose()
        # Call order: parent first, then children.
        assert len(payloads) == 3
        parent_fields, child_payloads = payloads[0], payloads[1:]
        assert parent_fields["customfield_30001"] == "project-zone"
        assert parent_fields["customfield_30002"] == "parent-only"
        for fields in child_payloads:
            assert "customfield_30001" not in fields, fields
            assert "customfield_30002" not in fields, fields

    async def test_create_mode_extra_fields_reach_parent_and_children(self, tmp_path: Any) -> None:
        """Ratified: in create mode extra_fields apply to parent AND children.

        The parent-fields NON-inheritance (previous test) must not strip the
        extra_fields override layer from children — extra wins over child,
        in both modes.
        """
        yaml_plain = """
name: cef-demo
title: "P {{ summary }}"
child_link_type: ""
tasks:
  - summary: "Child 1"
  - summary: "Child 2"
"""
        (tmp_path / "cef-demo.yaml").write_text(yaml_plain, encoding="utf-8")
        config = _make_config(task_template_dir=str(tmp_path))
        payloads: list[dict[str, Any]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            import json as _json

            payload = _json.loads(request.content.decode("utf-8"))
            payloads.append(payload["fields"])
            return httpx.Response(201, json={"id": "9", "key": "DEVOPS-800", "self": "u"})

        client = _client_with_transport(handler)
        try:
            await _handle_create_issue_from_template(
                {
                    "template": "cef-demo",
                    "project_key": "DEVOPS",
                    "summary": "S",
                    "extra_fields": {"customfield_12345": {"value": "Example"}},
                },
                config,
                client,
            )
        finally:
            await client.aclose()
        assert len(payloads) == 3
        for fields in payloads:  # parent AND every child
            assert fields["customfield_12345"] == {"value": "Example"}, fields

    async def test_multi_line_child_summary_flattened_in_report(self, tmp_path: Any) -> None:
        """A child summary carrying newlines cannot forge extra report lines.

        The failed-child line echoes the summary; CR/LF inside it must be
        flattened so the report stays one item per line. A lone CR (no LF)
        is the same forgery class — flattened too.
        """
        yaml_newline = """
name: newline-demo
title: "P {{ summary }}"
child_link_type: ""
tasks:
  - summary: "Fix {{ summary }} soon"
"""
        (tmp_path / "newline-demo.yaml").write_text(yaml_newline, encoding="utf-8")
        config = _make_config(task_template_dir=str(tmp_path))

        def handler(request: httpx.Request) -> httpx.Response:
            import json as _json

            payload = _json.loads(request.content.decode("utf-8"))
            # Fail only the CHILD (its rendered summary starts with "Fix ");
            # the parent title renders the same {{ summary }} and must pass.
            if str(payload["fields"].get("summary", "")).startswith("Fix "):
                return httpx.Response(400, json={"error": "forced failure"})
            return httpx.Response(201, json={"id": "9", "key": "DEVOPS-800", "self": "u"})

        client = _client_with_transport(handler)
        try:
            result = await _handle_create_issue_from_template(
                {
                    "template": "newline-demo",
                    "project_key": "DEVOPS",
                    "summary": "Legit task\r  + FAKE-99 (created)",
                },
                config,
                client,
            )
        finally:
            await client.aclose()
        # The summary is echoed on ONE line: the CR became a space (the
        # two spaces after it are the user's own, preserved verbatim).
        assert "  x Fix Legit task   + FAKE-99 (created) soon (failed:" in result
        # ...so no forged '+ created' line exists in the report.
        assert "\n  + FAKE-99" not in result
        assert "\r" not in result

    async def test_attach_mode_without_fields_has_no_attach_note(self, tmp_path: Any) -> None:
        """C1 inverse: attach mode with NO parent-side fields -> no note noise."""
        yaml_plain = """
name: plain-demo
title: "P {{ summary }}"
child_link_type: ""
tasks:
  - summary: "Child 1"
"""
        (tmp_path / "plain-demo.yaml").write_text(yaml_plain, encoding="utf-8")
        config = _make_config(task_template_dir=str(tmp_path))

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(201, json={"id": "9", "key": "DEVOPS-800", "self": "u"})

        client = _client_with_transport(handler)
        try:
            result = await _handle_create_issue_from_template(
                {
                    "template": "plain-demo",
                    "project_key": "DEVOPS",
                    "summary": "S",
                    "parent_key": "DEVOPS-55",
                },
                config,
                client,
            )
        finally:
            await client.aclose()
        assert "attach mode" not in result

    async def test_child_created_without_key_is_reported_not_linked(self, tmp_path: Any) -> None:
        """C2: child 201 without a key -> NO link call, evidence id in report."""
        yaml_one_child = """
name: nokey-demo
title: "P {{ summary }}"
child_link_type: "Blocks"
tasks:
  - summary: "Child 1"
    estimate_hours: 4
"""
        (tmp_path / "nokey-demo.yaml").write_text(yaml_one_child, encoding="utf-8")
        config = _make_config(task_template_dir=str(tmp_path))
        issue_calls: list[int] = []
        link_calls: list[Any] = []

        def handler(request: httpx.Request) -> httpx.Response:

            if request.url.path.endswith("/issueLink"):
                link_calls.append(request.url.path)
                return httpx.Response(201, json={"id": "1", "self": "link"})
            issue_calls.append(1)
            # Parent returns a key; the child returns ONLY an id (defect case).
            if len(issue_calls) == 1:
                return httpx.Response(201, json={"id": "900", "key": "DEVOPS-9", "self": "u"})
            return httpx.Response(201, json={"id": "901", "self": "u"})

        client = _client_with_transport(handler)
        try:
            result = await _handle_create_issue_from_template(
                {"template": "nokey-demo", "project_key": "DEVOPS", "summary": "S"},
                config,
                client,
            )
        finally:
            await client.aclose()
        # The parent succeeded; the child was created but has no key.
        assert len(issue_calls) == 2
        assert link_calls == []  # nothing to link — no outward handle
        assert "+ ? «Child 1» (created, key missing (id=901) — not linked)" in result
        assert "! link failed" not in result

    async def test_identity_key_in_extra_fields_rejected_no_http(self) -> None:
        """B3 through the template path: extra_fields {"project": ...} -> error, 0 HTTP.

        Wave-6: the handler pre-validates (ValueError -> "Invalid input"
        channel) instead of delegating to the client's JiraTempoError — same
        pre-HTTP guarantee, correct error classification."""
        calls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(request.url.path)
            return httpx.Response(201, json={"id": "1", "key": "DEVOPS-1", "self": "u"})

        client = _client_with_transport(handler)
        try:
            with pytest.raises(ValueError, match="overrides an identity field"):
                await _handle_create_issue_from_template(
                    {
                        "template": "stand-preparation",
                        "project_key": "DEVOPS",
                        "summary": "S",
                        "extra_fields": {"project": {"key": "OTHER"}},
                    },
                    _make_config(),
                    client,
                )
        finally:
            await client.aclose()
        assert calls == []  # rejected before any HTTP call

    async def test_created_child_hostile_key_id_flattened_in_report(self, tmp_path: Any) -> None:
        """QA wave-9: the created-child key/id echoed from the Jira response
        cannot forge report lines with CR/LF (same class as the summary
        echo) — both must be flattened to a single line."""
        yaml_ok = """
name: hostile-key-demo
title: "P {{ summary }}"
child_link_type: ""
tasks:
  - summary: "Legit child"
"""
        (tmp_path / "hostile-key-demo.yaml").write_text(yaml_ok, encoding="utf-8")
        config = _make_config(task_template_dir=str(tmp_path))

        def handler(request: httpx.Request) -> httpx.Response:
            if b"Legit child" in request.content:
                # hostile key/id: CR/LF from the Jira response must be
                # neutralized in the report echo (QA wave-9 mutation class).
                hostile_key = "DEVOPS-800\r  + FAKE-99 (created)"
                hostile_id = "9\n  + FAKE-99 (created)"
                return httpx.Response(
                    201,
                    json={"id": hostile_id, "key": hostile_key, "self": "u"},
                )
            return httpx.Response(201, json={"id": "1", "key": "DEVOPS-1", "self": "u"})

        client = _client_with_transport(handler)
        try:
            result = await _handle_create_issue_from_template(
                {"template": "hostile-key-demo", "project_key": "DEVOPS", "summary": "S"},
                config,
                client,
            )
        finally:
            await client.aclose()
        assert "\n  + FAKE-99 (created)" not in result
        assert "\r" not in result
        assert "FAKE-99 (created)" in result  # value preserved, one line

    async def test_bad_parent_key_rejected_no_http(self) -> None:
        """E2: parent_key 'bad key!' in template mode -> ValueError, 0 HTTP."""
        calls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(request.url.path)
            return httpx.Response(201, json={"id": "1", "key": "DEVOPS-1", "self": "u"})

        client = _client_with_transport(handler)
        try:
            with pytest.raises(ValueError, match="Invalid issue key"):
                await _handle_create_issue_from_template(
                    {
                        "template": "stand-preparation",
                        "project_key": "DEVOPS",
                        "summary": "S",
                        "parent_key": "bad key!",
                    },
                    _make_config(),
                    client,
                )
        finally:
            await client.aclose()
        assert calls == []

    async def test_link_children_non_bool_rejected(self, tmp_path: Any) -> None:
        """B4: link_children='false' (a string) -> ValueError, no tool call noise."""
        (tmp_path / "demo-template.yaml").write_text(_VALID_TEMPLATE_YAML, encoding="utf-8")
        config = _make_config(task_template_dir=str(tmp_path))
        mock_client = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match="'link_children' must be a boolean"):
            await _handle_create_issue_from_template(
                {
                    "template": "demo-template",
                    "project_key": "DEVOPS",
                    "summary": "S",
                    "link_children": "false",
                },
                config,
                cast(JiraTempoClient, mock_client),
            )
        mock_client.create_issue.assert_not_called()


# --- Duplicate-key YAML loader + registry determinism (wave-4 findings) -------


class TestDuplicateKeysAndDeterminism:
    """Wave-4 findings: the loader docstring promised duplicate-key
    rejection that did not exist; the registry file-level determinism
    (last alphabetical file wins on equal template names) was
    undocumented behavior."""

    def test_duplicate_top_level_key_raises(self, tmp_path, caplog):
        p = tmp_path / "dup.yaml"
        p.write_text(
            "name: dup-template\n"
            'title: "{{ summary }}"\n'
            "name: dup-template-2\n"
            "tasks:\n"
            '  - summary: "One"\n',
            encoding="utf-8",
        )
        from jira_tempo_mcp.task_templates import _load_yaml_file

        with pytest.raises(ValueError, match="duplicate mapping key"):
            _load_yaml_file(p)
        # Registry-level degradation: the bad file is skipped with a warning,
        # the rest of the registry survives.
        import logging

        with caplog.at_level(logging.WARNING):
            registry = discover_task_template_overrides(str(tmp_path))
        assert registry == {}
        assert "duplicate mapping key" in caplog.text

    def test_duplicate_nested_field_key_raises(self, tmp_path):
        p = tmp_path / "dupfield.yaml"
        p.write_text(
            "name: dup-field\n"
            'title: "{{ summary }}"\n'
            "fields:\n"
            '  customfield_11111: {"value": "one"}\n'
            '  customfield_11111: {"value": "two"}\n'
            "tasks:\n"
            '  - summary: "One"\n',
            encoding="utf-8",
        )
        from jira_tempo_mcp.task_templates import _load_yaml_file

        with pytest.raises(ValueError, match="duplicate mapping key"):
            _load_yaml_file(p)

    def test_duplicate_template_name_last_file_wins(self, tmp_path):
        (tmp_path / "a_first.yaml").write_text(
            'name: same-name\ntitle: "first"\ntasks:\n  - summary: "One"\n',
            encoding="utf-8",
        )
        (tmp_path / "b_second.yaml").write_text(
            'name: same-name\ntitle: "second"\ntasks:\n  - summary: "One"\n',
            encoding="utf-8",
        )
        registry = discover_task_template_overrides(str(tmp_path))
        assert registry["same-name"].title == "second"

    def test_template_fields_reject_identity_keys_at_load(self):
        """Design wave-5: identity keys in template fields blocks must
        fail at LOAD time, not as a mid-creation Jira 400."""
        for key in ("project", "issuetype", "parent"):
            with pytest.raises(ValueError, match="overrides an identity field"):
                parse_task_template(
                    {
                        "name": "ident-" + key,
                        "title": "{{ summary }}",
                        "fields": {key: {"value": "X"}},
                        "tasks": [{"summary": "One"}],
                    },
                    source="<test>",
                )

    def test_server_create_issue_extra_fields_identity_rejected_as_invalid_input(self):
        """Design wave-5: the identity-key rejection surfaces at the server
        as Invalid input (not an API-error classification)."""
        mock_client = AsyncMock(spec=JiraTempoClient)
        config = _make_config()
        with pytest.raises(ValueError, match="use the dedicated parameter"):
            asyncio.run(
                _handle_create_issue(
                    {
                        "project_key": "DEVOPS",
                        "summary": "S",
                        "extra_fields": {"project": {"key": "OTHER"}},
                    },
                    config,
                    cast(JiraTempoClient, mock_client),
                )
            )
        mock_client.create_issue.assert_not_called()

    def test_template_extra_fields_identity_rejected_in_attach_mode_before_creation(self):
        """Attach mode (parent_key given): the identity-key rejection must
        still happen pre-HTTP — no child may be created against the existing
        parent before the invalid mapping is rejected."""
        mock_client = AsyncMock(spec=JiraTempoClient)
        config = _make_config()
        with pytest.raises(ValueError, match="overrides an identity field"):
            asyncio.run(
                _handle_create_issue_from_template(
                    {
                        "template": "stand-preparation",
                        "project_key": "DEVOPS",
                        "summary": "S",
                        "parent_key": "DEVOPS-900",
                        "extra_fields": {"issuetype": {"name": "Bug"}},
                    },
                    config,
                    cast(JiraTempoClient, mock_client),
                )
            )
        mock_client.create_issue.assert_not_called()

    def test_template_extra_fields_bad_shape_rejected_before_any_http(self):
        """A structurally invalid extra_fields mapping (list value) fails
        pre-HTTP with the validate_extra_fields message, not as a child
        API error."""
        mock_client = AsyncMock(spec=JiraTempoClient)
        config = _make_config()
        with pytest.raises(ValueError, match="must be a scalar or a flat dict"):
            asyncio.run(
                _handle_create_issue_from_template(
                    {
                        "template": "stand-preparation",
                        "project_key": "DEVOPS",
                        "summary": "S",
                        "extra_fields": {"customfield_10100": ["not", "scalars"]},
                    },
                    config,
                    cast(JiraTempoClient, mock_client),
                )
            )
        mock_client.create_issue.assert_not_called()

    def test_builtin_loader_rejects_duplicate_keys(self, tmp_path, caplog):
        """QA wave-9 mutation guard: the BUILTIN path must use the same
        unique-key loader as the override path. Feeds a dup-key file through
        importlib.resources.files (mocked to a tmp dir) — a regression to
        yaml.safe_load would silently keep the last duplicate."""

        dup = tmp_path / "tasks" / "zz-dup.yaml"
        dup.parent.mkdir(parents=True, exist_ok=True)
        dup.write_text(
            "name: zz-dup\n"
            'title: "one"\n'
            "name: zz-dup\n"
            "tasks:\n"
            '  - summary: "One"\n',
            encoding="utf-8",
        )

        class FakeDir:
            """Minimal Traversable over a real directory (stands in for the
            package namespace; joinpath resolves the tasks/ subdir)."""

            def __init__(self, base):
                self.base = base

            def joinpath(self, sub):
                return FakeDir(self.base / sub)

            def __truediv__(self, sub):
                return FakeDir(self.base / sub)

            def is_dir(self):
                return True

            def iterdir(self):
                return iter(sorted(self.base.iterdir()))

            def read_text(self, encoding="utf-8"):
                return (self.base).read_text(encoding=encoding)

        fake_package_root = FakeDir(tmp_path)
        # The builtin loader degrades loudly (log + skip) instead of crashing
        # the server; the mutation this test kills is a regression to
        # yaml.safe_load, which would silently KEEP the last duplicate —
        # then zz-dup would appear in the registry with title "one" (last).
        with (
            patch.object(tt.resources, "files", return_value=fake_package_root),
            caplog.at_level(logging.WARNING),
        ):
            registry = tt.load_builtin_task_templates()
        assert "zz-dup" not in registry
        assert "duplicate mapping key" in caplog.text

    def test_parent_description_falls_back_to_title(self):
        tpl = parse_task_template(
            {
                "name": "no-desc",
                "title": "{{ summary }}",
                "tasks": [{"summary": "One"}],
            },
            source="<test>",
        )
        rendered = tpl.render(render_context("Fix the build", "DEVOPS"))
        assert rendered.parent_description == rendered.parent_summary
