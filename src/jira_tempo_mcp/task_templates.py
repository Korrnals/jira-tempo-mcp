"""Task-template system — parent issue + child subtasks from YAML templates.

A task template describes a repeatable work item that expands into one
parent Jira issue plus an ordered list of child subtasks. Templates are
YAML files in two layers, mirroring the report-template pattern:

* **Built-in** — ``src/jira_tempo_mcp/templates/tasks/*.yaml`` shipped with
  the package (importlib.resources).
* **User overrides/additions** — ``*.yaml`` files in ``Config.task_template_dir``
  (env ``JTM_TEMPLATES_DIR``, optional). A user file whose ``name`` equals a
  built-in template's name overrides it.

Template fields are validated with pydantic; descriptions and titles render
through a sandboxed Jinja2 environment with the context:
``summary``, ``user_description``, ``project_key``, ``today``.

Custom-field blocks (``fields`` on the parent and on every child) are raw
passthrough: they are validated for wire shape (same contract as the client
``extra_fields`` parameter) but their VALUES are never jinja2-rendered.
"""

from __future__ import annotations

import logging
from collections.abc import Hashable
from datetime import date
from importlib import resources
from pathlib import Path
from typing import Any, NamedTuple

import yaml
from jinja2 import Environment
from jinja2.exceptions import SecurityError as JinjaSecurityError
from jinja2.sandbox import SandboxedEnvironment
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .utils import validate_estimate_hours, validate_extra_fields

logger = logging.getLogger(__name__)

# Package data path holding built-in task templates.
_BUILTIN_PACKAGE = "jira_tempo_mcp.templates"
_BUILTIN_SUBDIR = "tasks"

# Errors a YAML template may raise. Pydantic's ValidationError inherits from
# ValueError, so it is covered here too — one tuple keeps call sites simple.
TEMPLATE_ERRORS = (ValueError, yaml.YAMLError)

# Identity fields are owned by the template settings and the tool parameters
# (project_key, parent_issuetype/child_issuetype, parent_key) — a `fields:`
# block carries custom fields only. Rejecting them at load time turns a
# silent mid-creation Jira 400 into a clear parse error.
_TEMPLATE_IDENTITY_FIELD_KEYS = ("project", "issuetype", "parent")

# Sandboxed Jinja2 environment shared by all render calls. autoescape=False
# because issue descriptions are plain text (Jira wiki markup), not HTML;
# SandboxedEnvironment blocks dunder/globals escape (same defence as the
# report-template loader, see tests/test_security.py).
_render_env: Environment = SandboxedEnvironment(autoescape=False)


class TemplateRenderError(ValueError):
    """Raised when a template field fails to render through Jinja2.

    Carries the template name and the failing field so the caller can report
    an actionable error instead of a raw jinja2 traceback.
    """


class RenderedChild(NamedTuple):
    """One rendered child subtask — the create_issue argument bundle.

    ``fields`` values are raw template passthrough (validated for wire shape,
    never jinja2-rendered).
    """

    summary: str
    description: str
    estimate_hours: float | None
    fields: dict[str, Any]


class RenderedTemplate(NamedTuple):
    """The full render result: parent triple + ordered children."""

    parent_summary: str
    parent_description: str
    parent_fields: dict[str, Any]
    children: list[RenderedChild]


def _validate_estimate_hours_value(value: Any) -> float | None:
    """``estimate_hours`` validation for child template entries.

    ``None`` passes through (no estimate). Otherwise delegates to
    :func:`jira_tempo_mcp.utils.validate_estimate_hours` — the ONE shared
    validator (real number, no ``bool``, finite, strictly positive, at
    least one minute, upper bound) used by the client and the server too;
    the server converts the result to ``timetracking.originalEstimate``.
    Raises ``ValueError`` (pydantic-friendly) otherwise.
    """
    if value is None:
        return None
    return validate_estimate_hours(value)


class TaskTemplateChild(BaseModel):
    """One child subtask entry inside a task template."""

    model_config = ConfigDict(frozen=True)

    summary: str = Field(min_length=1, description="Child summary; jinja2-rendered.")
    tag: str = Field(
        default="",
        description="Optional prefix rendered before the summary (e.g. '[terraform]').",
    )
    description: str = Field(
        default="",
        description="Optional child description; jinja2-rendered. "
        "When empty, the rendered summary is duplicated as the description.",
    )
    estimate_hours: float | None = Field(
        default=None,
        description="Optional positive time estimate in hours; lands in the "
        "child payload as timetracking.originalEstimate.",
    )
    fields: dict[str, Any] = Field(
        default_factory=dict,
        description="Raw custom-fields passthrough for the child payload "
        "(Jira field ids -> scalar or flat {'value': ...} dict); values are "
        "NOT jinja2-rendered.",
    )

    @field_validator("summary", "tag", "description")
    @classmethod
    def _strip_strings(cls, v: str) -> str:
        return v.strip()

    @field_validator("tag")
    @classmethod
    def _tag_no_newlines(cls, v: str) -> str:
        if "\n" in v or "\r" in v:
            raise ValueError("tag must be a single line")
        return v

    @field_validator("estimate_hours", mode="before")
    @classmethod
    def _estimate_hours_no_coercion(cls, v: Any) -> Any:
        # pydantic's lax mode coerces bools (True -> 1.0) and numeric strings
        # ("8" -> 8.0) BEFORE typed validators run; reject them while the raw
        # value is still visible so a YAML author sees the real error.
        if v is None or (isinstance(v, (int, float)) and not isinstance(v, bool)):
            return v
        raise ValueError("estimate_hours must be a positive number of hours.")

    @field_validator("estimate_hours")
    @classmethod
    def _estimate_hours_positive(cls, v: float | None) -> float | None:
        return _validate_estimate_hours_value(v)

    @field_validator("fields")
    @classmethod
    def _fields_wire_shape(cls, v: dict[str, Any]) -> dict[str, Any]:
        validated = validate_extra_fields(v)
        for key in _TEMPLATE_IDENTITY_FIELD_KEYS:
            if key in validated:
                raise ValueError(
                    f"fields[{key!r}] overrides an identity field owned by the "
                    "template settings / tool parameters — template fields "
                    "carry custom fields only."
                )
        return validated


class TaskTemplate(BaseModel):
    """A validated task template: one parent issue plus child subtasks."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(
        min_length=1,
        pattern=r"^[a-z0-9][a-z0-9_-]*$",
        description="Template slug used for selection (unique across the registry).",
    )
    title: str = Field(
        min_length=1,
        description="Parent issue summary; jinja2-rendered (usually '{{ summary }}').",
    )
    description: str = Field(
        default="",
        description="Optional parent issue description; jinja2-rendered. "
        "When empty, the rendered title is duplicated as the description.",
    )
    parent_issuetype: str = Field(
        default="Task",
        min_length=1,
        description="Parent issue type name (e.g. 'Task').",
    )
    child_issuetype: str = Field(
        default="Sub-task",
        min_length=1,
        description="Child issue type name (e.g. 'Sub-task').",
    )
    tasks: list[TaskTemplateChild] = Field(
        min_length=1,
        description="Ordered child subtasks.",
    )
    fields: dict[str, Any] = Field(
        default_factory=dict,
        description="Raw custom-fields passthrough for the PARENT payload "
        "(Jira field ids -> scalar or flat {'value': ...} dict); values are "
        "NOT jinja2-rendered.",
    )
    child_link_type: str = Field(
        default="",
        description="Issue-link type created from every child to the parent "
        "(child = blocking side). DEFAULT IS EMPTY — no links are created "
        "unless the template sets it explicitly (the shipped "
        "stand-preparation template uses 'Blocks'). The name must match a "
        "link type configured in Jira.",
    )

    @field_validator("name", "title", "parent_issuetype", "child_issuetype")
    @classmethod
    def _strip_strings(cls, v: str) -> str:
        return v.strip()

    @field_validator("tasks")
    @classmethod
    def _tasks_non_empty(cls, v: list[TaskTemplateChild]) -> list[TaskTemplateChild]:
        if not v:
            raise ValueError("tasks must contain at least one child")
        return v

    @field_validator("fields")
    @classmethod
    def _fields_wire_shape(cls, v: dict[str, Any]) -> dict[str, Any]:
        validated = validate_extra_fields(v)
        for key in _TEMPLATE_IDENTITY_FIELD_KEYS:
            if key in validated:
                raise ValueError(
                    f"fields[{key!r}] overrides an identity field owned by the "
                    "template settings / tool parameters — template fields "
                    "carry custom fields only."
                )
        return validated

    def render(self, context: dict[str, Any]) -> RenderedTemplate:
        """Render the template with the given context.

        Returns a :class:`RenderedTemplate` NamedTuple: ``parent_summary``,
        ``parent_description``, ``parent_fields`` and ``children`` — an
        ordered list of :class:`RenderedChild` ``(summary, description,
        estimate_hours, fields)`` bundles. Each rendered child description
        falls back to the rendered child summary when the template provides
        none (owner decision: descriptions may duplicate the title).

        ``parent_fields`` and every child's ``fields`` are RAW passthrough of
        the validated template values — they are never jinja2-rendered (they
        target Jira custom-field ids, not free text).

        Raises :class:`TemplateRenderError` when any string field fails to
        render.
        """
        parent_summary = self._render_field(self.title, "title", context)
        parent_description = (
            self._render_field(self.description, "description", context)
            if self.description
            else parent_summary
        )
        children: list[RenderedChild] = []
        for idx, child in enumerate(self.tasks):
            child_summary = self._render_field(child.summary, f"tasks[{idx}].summary", context)
            prefix = self._render_field(child.tag, f"tasks[{idx}].tag", context)
            full_summary = f"{prefix} {child_summary}".strip() if prefix else child_summary
            child_description = (
                self._render_field(child.description, f"tasks[{idx}].description", context)
                if child.description
                else full_summary
            )
            children.append(
                RenderedChild(
                    summary=full_summary,
                    description=child_description,
                    estimate_hours=child.estimate_hours,
                    fields=dict(child.fields),
                )
            )
        return RenderedTemplate(
            parent_summary=parent_summary,
            parent_description=parent_description,
            parent_fields=dict(self.fields),
            children=children,
        )

    def _render_field(self, source: str, field: str, context: dict[str, Any]) -> str:
        """Render one jinja2 template string; map failures to TemplateRenderError."""
        try:
            return _render_env.from_string(source).render(**context).strip()
        except JinjaSecurityError as exc:
            raise TemplateRenderError(
                f"Template {self.name!r} field {field!r} attempted a sandbox escape: {exc}"
            ) from exc
        except Exception as exc:  # noqa: BLE001 — jinja2 raises various errors
            raise TemplateRenderError(
                f"Template {self.name!r} field {field!r} failed to render: {exc}"
            ) from exc


def render_context(
    summary: str,
    project_key: str,
    user_description: str = "",
    today: date | None = None,
) -> dict[str, str]:
    """Build the jinja2 render context for a task template.

    Keys: ``summary`` (the caller's task description), ``user_description``
    (optional extra context), ``project_key``, ``today`` (ISO date string).
    """
    return {
        "summary": summary,
        "user_description": user_description,
        "project_key": project_key,
        "today": (today or date.today()).isoformat(),
    }


# Legacy top-level keys that were removed from the schema but must keep
# loading silently — warning about them would fire on every legacy file.
_LEGACY_TEMPLATE_KEYS = {"project_key"}


def _warn_unknown_keys(data: dict[str, Any], source: str) -> None:
    """Log (never raise) on unknown top-level/child keys in a raw template.

    Loader kindness contract: unknown keys are IGNORED so legacy templates
    keep loading, but a silent typo (``estimates_hours`` instead of
    ``estimate_hours``) would otherwise degrade the template invisibly — the
    warning names the offending keys and the source instead.
    """
    known_top = set(TaskTemplate.model_fields) | _LEGACY_TEMPLATE_KEYS
    unknown_top = sorted(str(key) for key in data if str(key) not in known_top)
    if unknown_top:
        logger.warning(
            "Task template %s: unknown top-level keys ignored: %s",
            source,
            ", ".join(unknown_top),
        )
    tasks = data.get("tasks")
    if isinstance(tasks, list):
        known_child = set(TaskTemplateChild.model_fields)
        for idx, task in enumerate(tasks):
            if not isinstance(task, dict):
                continue
            unknown_child = sorted(str(key) for key in task if str(key) not in known_child)
            if unknown_child:
                logger.warning(
                    "Task template %s: unknown keys in tasks[%d] ignored: %s",
                    source,
                    idx,
                    ", ".join(unknown_child),
                )


def parse_task_template(data: dict[str, Any], *, source: str) -> TaskTemplate:
    """Validate a raw YAML mapping into a :class:`TaskTemplate`.

    ``source`` is used only in error messages (file path or '<builtin>').
    Unknown top-level/child keys are tolerated (a logged warning names them)
    so legacy templates keep loading. Raises ``ValueError`` (including
    pydantic ValidationError) on invalid data.
    """
    _warn_unknown_keys(data, source)
    try:
        return TaskTemplate.model_validate(data)
    except ValueError as exc:
        raise ValueError(f"Invalid task template {source}: {exc}") from exc


class _UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate mapping keys instead of silently
    keeping the last one. PyYAML's default behaviour hides copy-paste
    mistakes (two ``fields:`` blocks, a duplicated ``customfield_...`` entry
    copied from an example) — in a template that means lost data with no
    error. Deep: applies to every mapping in the document."""

    def construct_mapping(self, node: Any, deep: bool = False) -> dict[Hashable, Any]:
        keys: list[Hashable] = []
        for key_node, _ in node.value:
            key: Hashable = self.construct_object(key_node, deep=deep)
            if key in keys:
                raise yaml.MarkedYAMLError(f"duplicate mapping key {key!r}", key_node.start_mark)
            keys.append(key)
        return super().construct_mapping(node, deep=deep)


def _load_yaml_file(path: Path) -> TaskTemplate:
    """Load and validate one YAML task-template file.

    Raises ``ValueError`` with the file path in the message on YAML or schema
    errors. Duplicate mapping keys (top-level or nested — two ``fields:``
    blocks, a repeated ``customfield_...`` entry) raise too: PyYAML would
    silently keep the last duplicate, and a duplicated key is almost always
    an editing mistake that would lose data without any error.
    """
    try:
        raw = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML in task template {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"Task template {path} must be a YAML mapping, got {type(raw).__name__}")
    return parse_task_template(raw, source=str(path))


def load_builtin_task_templates() -> dict[str, TaskTemplate]:
    """Load built-in task templates shipped with the package.

    Uses ``importlib.resources`` so templates load both from the source tree
    and from an installed wheel. Returns a mapping ``name -> TaskTemplate``.
    Unreadable/invalid built-ins are skipped with a logged warning (they are
    package data, not user input — a broken one should not kill the server).
    """
    templates: dict[str, TaskTemplate] = {}
    root = resources.files(_BUILTIN_PACKAGE).joinpath(_BUILTIN_SUBDIR)
    if not root.is_dir():
        logger.warning("Built-in task template dir %s not found", _BUILTIN_SUBDIR)
        return templates
    # Collect names first: importlib Traversable iterdir() is not sortable
    # under mypy strict (SupportsRichComparisonT), but the name strings are.
    entry_names = sorted(entry.name for entry in root.iterdir())
    for entry_name in entry_names:
        if not entry_name.endswith(".yaml"):
            continue
        entry = root.joinpath(entry_name)
        try:
            raw = yaml.load(entry.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)
        except (yaml.YAMLError, OSError, UnicodeDecodeError) as exc:
            logger.warning("Built-in task template %s failed to load: %s", entry_name, exc)
            continue
        if not isinstance(raw, dict):
            logger.warning("Built-in task template %s is not a mapping — skipped", entry_name)
            continue
        try:
            tpl = parse_task_template(raw, source=f"builtin:{entry_name}")
        except ValueError as exc:
            logger.warning("Built-in task template %s invalid: %s", entry_name, exc)
            continue
        templates[tpl.name] = tpl
    return templates


def discover_task_template_overrides(config_dir: str) -> dict[str, TaskTemplate]:
    """Scan the user override directory and load ``*.yaml`` task templates.

    Returns a mapping ``name -> TaskTemplate``. Files with duplicate names
    inside the same directory overwrite each other (last alphabetical wins);
    unreadable/binary/schema-invalid files are logged and skipped — a bad
    user file must not take down the whole registry. An empty/missing
    ``config_dir`` yields an empty dict. A leading ``~`` is expanded
    (``Path.expanduser``) so an env value like
    ``~/.mcp/jira-tempo-mcp/task-templates`` resolves in .env / systemd /
    docker contexts where no shell expands it.
    """
    if not config_dir:
        return {}
    directory = Path(config_dir).expanduser()
    if not directory.is_dir():
        logger.warning("Task template dir %s does not exist — no overrides", directory)
        return {}
    templates: dict[str, TaskTemplate] = {}
    for path in sorted(directory.iterdir()):
        if not path.is_file() or not path.name.endswith(".yaml") or path.name.startswith("_"):
            continue
        try:
            tpl = _load_yaml_file(path)
        except (ValueError, OSError, UnicodeDecodeError) as exc:
            # Same degradation family as load_builtin_task_templates: an
            # unreadable (permission/EIO) or binary file must skip with a
            # warning, never crash the whole registry build.
            logger.warning("Skipping task template override %s: %s", path, exc)
            continue
        templates[tpl.name] = tpl
    return templates


def build_task_template_registry(config_dir: str = "") -> dict[str, TaskTemplate]:
    """Build the full task-template registry: built-ins + user overrides.

    User files override built-ins **by template name**: a user ``*.yaml``
    whose ``name`` equals a built-in name replaces it; other user files are
    additions. Registry keys are the template ``name`` field, not file stems.
    """
    registry = load_builtin_task_templates()
    registry.update(discover_task_template_overrides(config_dir))
    return registry


__all__ = [
    "TEMPLATE_ERRORS",
    "RenderedChild",
    "RenderedTemplate",
    "TaskTemplate",
    "TaskTemplateChild",
    "TemplateRenderError",
    "build_task_template_registry",
    "discover_task_template_overrides",
    "load_builtin_task_templates",
    "parse_task_template",
    "render_context",
]
