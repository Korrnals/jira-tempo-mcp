"""MCP server entrypoint — exposes Jira + Tempo tools to MCP clients.

Run as a stdio MCP server:
    python -m jira_tempo_mcp.server
or via the console script:
    jira-tempo-mcp
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import platform
import re
import sys
import time
from datetime import date, datetime, timedelta
from importlib import metadata as importlib_metadata
from pathlib import Path
from typing import Any

import pytz
from mcp.server import Server, ServerRequestContext
from mcp.server.stdio import stdio_server
from mcp.types import (
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
    Tool,
)

from . import __version__
from .client import (
    FavoritesEndpointUnavailableError,
    JiraTempoClient,
    JiraTempoError,
    WorkerKeyResolutionError,
    _redact_body,  # same-package response-body redaction (SEC-5 reuse)
)
from .config import Config, load_config
from .report import fetch_week_context, generate_weekly_report
from .report_gaps import build_week_gaps, render_week_gaps, resolve_since
from .task_templates import (
    TEMPLATE_ERRORS,
    TaskTemplate,
    build_task_template_registry,
    render_context,
)
from .tasks_report import generate_tasks_report
from .team_report import generate_team_report
from .templates.loader import build_registry, resolve_template
from .utils import (
    IDENTITY_FIELD_KEYS,
    extract_issue_key,
    extract_started,
    format_estimate_hours,
    format_seconds_to_human,
    iso_now,
    parse_duration_to_seconds,
    strict_bool,
    validate_estimate_hours,
    validate_extra_fields,
    validate_field_id,
    validate_project_key,
    validate_tempo_worklog_id,
    validate_worklog_attributes,
)
from .utils import (
    parse_iso_datetime as _parse_iso_datetime,  # noqa: F401 — re-export alias
)
from .utils import (
    validate_issue_key as _validate_issue_key,  # noqa: F401 — re-export alias
)
from .week_status import week_status_text
from .worklog_aggregates import (
    aggregate_sections,
    extract_entries,
    validate_group_by,
    validate_include_totals,
)
from .worklog_batch import (
    BatchEntryResult,
    render_batch_results,
    validate_batch_entries,
)

logger = logging.getLogger("jira-tempo-mcp")

# --- Tool definitions ---

TOOLS: list[Tool] = [
    Tool(
        name="list_worklogs",
        description=(
            "List Tempo worklogs for a date range (or a single day). "
            "Returns worklogs with issue key, time spent, comment, and date. "
            "Only actually tracked time is returned — planned time is excluded. "
            "Optionally aggregates the same rows: group_by='issue' gives hours "
            "per issue key (descending), group_by='day' gives hours per date, "
            "include_totals adds the period sum."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "date_from": {
                    "type": "string",
                    "description": "Start date (ISO YYYY-MM-DD). Defaults to today.",
                },
                "date_to": {
                    "type": "string",
                    "description": "End date (ISO YYYY-MM-DD). Defaults to date_from.",
                },
                "group_by": {
                    "type": "string",
                    "enum": ["none", "issue", "day"],
                    "description": (
                        "Aggregate the same rows: 'issue' — hours per issue key "
                        "(descending), 'day' — hours per date, 'none' — plain "
                        "list (default)."
                    ),
                    "default": "none",
                },
                "include_totals": {
                    "type": "boolean",
                    "description": ("Append a total-hours line for the period. Default false."),
                    "default": False,
                },
            },
            "required": [],
        },
    ),
    Tool(
        name="get_worklog",
        description="Get a single Tempo worklog by its Tempo internal ID.",
        input_schema={
            "type": "object",
            "properties": {
                "worklog_id": {"type": "string", "description": "Tempo worklog ID"},
            },
            "required": ["worklog_id"],
        },
    ),
    Tool(
        name="create_worklog",
        description=(
            "Track (log) time on a Jira issue via Tempo. "
            "Provide issue key, duration (e.g. '1h 30m', '2h', '45m'), and optional comment. "
            "The worklog is attributed to the token owner unless author_account_id is given. "
            "On some Tempo installations, `attributes` with `_Attribute A_` is **required**. "
            "Attribute keys are the INTERNAL attribute names wrapped in underscores "
            "(display names are rejected) — discover the exact keys, types and legal "
            "values with list_work_attributes; get_worklog shows an attribute as "
            "'Name (_Internal_Name_)'. If you get a VALIDATION_FAILED error, provide "
            '`attributes: {"_Attribute A_": "<value>", "_Attribute B_": "<value>"}`.'
        ),
        input_schema={
            "type": "object",
            "properties": {
                "issue_key": {
                    "type": "string",
                    "description": "Jira issue key (e.g. PROJECT-100)",
                },
                "time_spent": {
                    "type": "string",
                    "description": "Human duration: '1h 30m', '2h', '45m', '1d 2h'",
                },
                "comment": {"type": "string", "description": "Optional worklog comment"},
                "date_started": {
                    "type": "string",
                    "description": "Date in YYYY-MM-DD format (e.g. 2026-06-19). Defaults to today.",
                },
                "author_account_id": {
                    "type": "string",
                    "description": "Optional Tempo worker key. Defaults to token owner.",
                },
                "attributes": {
                    "type": "object",
                    "description": 'Optional Tempo work attributes (e.g. {"_Attribute A_": "Ops", "_Attribute B_": "Remote"}). Required on some installations.',
                    "additionalProperties": {"type": "string"},
                },
            },
            "required": ["issue_key", "time_spent"],
        },
    ),
    Tool(
        name="create_worklogs",
        description=(
            "Track SEVERAL time entries in one batch call (P7). "
            "entries: array of {issue_key, time_spent, comment?, date_started?, "
            "attributes?}, max 20. ALL entries are validated BEFORE the first "
            "write — if any entry is invalid, NOTHING is written. Valid entries "
            "are then written sequentially with NO retries (retries could "
            "duplicate hours); one entry's failure does not stop the rest. The "
            "response lists each entry as OK (worklog ID) or FAILED (reason) "
            "plus a written/failed summary. "
            "On installations with REQUIRED Tempo work attributes, pass them "
            'per entry: attributes: {"_Attribute A_": "<value>"} — keys are '
            "the INTERNAL attribute names wrapped in underscores (discover "
            "them with list_work_attributes; get_worklog shows 'Name "
            "(_Internal_Name_)'). If entries fail with 'Work attribute ... is "
            "required', the response lists the required keys to add."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "entries": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 20,
                    "items": {
                        "type": "object",
                        "properties": {
                            "issue_key": {
                                "type": "string",
                                "description": "Jira issue key (e.g. PROJECT-100). Required.",
                            },
                            "time_spent": {
                                "type": "string",
                                "description": (
                                    "Human duration in Tempo format: "
                                    "'1h 30m', '2h', '45m'. Required."
                                ),
                            },
                            "comment": {
                                "type": "string",
                                "description": "Optional worklog comment.",
                            },
                            "date_started": {
                                "type": "string",
                                "description": (
                                    "ISO date or datetime (YYYY-MM-DD or "
                                    "2026-06-19T10:00:00+03:00). Defaults to today."
                                ),
                            },
                            "attributes": {
                                "type": "object",
                                "description": (
                                    "Optional Tempo work attributes for this entry "
                                    '(e.g. {"_Attribute A_": "Ops", '
                                    '"_Attribute B_": "Remote"}). Keys must be the '
                                    "internal attribute names wrapped in underscores "
                                    "— discover keys and legal values with "
                                    "list_work_attributes. Required on installations "
                                    "that enforce mandatory attributes."
                                ),
                                "additionalProperties": {"type": "string"},
                            },
                        },
                        "required": ["issue_key", "time_spent"],
                    },
                    "description": "1–20 worklog entries to create.",
                },
            },
            "required": ["entries"],
        },
    ),
    Tool(
        name="delete_worklog",
        description=(
            "Delete a Tempo worklog by its ID. Use for undo/correction of mis-tracked "
            "time. Destructive: only call after the owner has confirmed the exact "
            "worklog (id, issue, date, duration) in this conversation — prefer "
            "update_worklog when the entry only needs correcting."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "worklog_id": {"type": "string", "description": "Tempo worklog ID to delete"},
            },
            "required": ["worklog_id"],
        },
    ),
    Tool(
        name="update_worklog",
        description=(
            "Correct an existing Tempo worklog (issue #56): change time, comment, "
            "date and/or attributes without deleting the entry. Partial update — "
            "only the provided fields change. time_spent uses the same format as "
            "create_worklog ('1h 30m'). The worker and the issue CANNOT be moved — "
            "Tempo rejects that; to re-assign time to another issue, update the "
            "existing entry to the new duration (or delete it after owner "
            "confirmation) and create the counterpart with create_worklog. "
            "Ordering matters when splitting or moving time: shrink the source entry FIRST, "
            "then create the counterpart — a failed second step leaves the day under-booked "
            "(recoverable), the reverse order over-books it. update_worklog writes absolute "
            "values, not deltas: a failed or ambiguous update is safe to re-issue with the "
            "same values once the current state is confirmed (unlike batched creation, which "
            "must never be blindly retried). "
            "Attribute keys are the internal underscore-wrapped names "
            "(e.g. '_Attribute A_') — discover them with list_work_attributes. "
            "Destructive-class write: show the owner the before/after table and "
            "get confirmation BEFORE calling."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "worklog_id": {"type": "string", "description": "Tempo worklog ID to update"},
                "time_spent": {
                    "type": "string",
                    "description": "New total duration for this entry: '1h 30m', '2h', '45m'.",
                },
                "comment": {
                    "type": "string",
                    "description": "New worklog comment (empty string clears it).",
                },
                "date_started": {
                    "type": "string",
                    "description": "New date in YYYY-MM-DD (or full ISO datetime).",
                },
                "attributes": {
                    "type": "object",
                    "description": (
                        'New Tempo work attributes, same internal "_Name_" key form '
                        'as create_worklog (e.g. {"_Attribute A_": "Ops"}).'
                    ),
                    "additionalProperties": {"type": "string"},
                },
            },
            "required": ["worklog_id"],
        },
    ),
    Tool(
        name="list_work_attributes",
        description=(
            "List Tempo work attribute definitions (read-only discovery, issue #56): "
            "the exact keys to pass in create_worklog/create_worklogs/update_worklog "
            "'attributes' (internal names are underscore-wrapped, e.g. "
            "'_Attribute A_'), whether each is required, its type, and the allowed "
            "values for fixed-list attributes. Attributes are capped at 200 with a "
            "truncation notice, and each attribute's value list at 20 with an "
            "ellipsis. Call it BEFORE writing worklogs on any unfamiliar instance."
        ),
        input_schema={"type": "object", "properties": {}, "required": []},
    ),
    Tool(
        name="get_issue",
        description=(
            "Get Jira issue metadata: summary, description, status, project, "
            "priority, assignee, duedate, issuetype, components, and "
            "Created/Updated dates (issue #56). An 'Estimate:' line appears "
            "whenever timetracking.originalEstimate is set. "
            "With include_custom_fields=true the response also carries a "
            "'Custom fields:' section (customfield_* entries) — use it "
            "to discover extra_fields keys before creating issues."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "issue_key": {
                    "type": "string",
                    "description": "Jira issue key (e.g. PROJECT-100)",
                },
                "include_custom_fields": {
                    "type": "boolean",
                    "description": (
                        "Also return the issue's custom fields (customfield_*): "
                        "the request drops the fields filter so Jira returns "
                        "every field, and the response gains a 'Custom fields:' "
                        "section. Defaults to false (compact fixed-field-set output)."
                    ),
                    "default": False,
                },
            },
            "required": ["issue_key"],
        },
    ),
    Tool(
        name="create_issue",
        description=(
            "Create a new Jira issue in a project. "
            "Provide project key, summary, and optionally a description, "
            "issue type (default 'Task'), and a parent issue key for subtasks. "
            "Use when you need to create issues or subtasks from an agent. "
            "estimate_hours sets the Jira time-tracking originalEstimate on "
            "the new issue; extra_fields merges raw custom-field values "
            "(keys are Jira field ids, e.g. customfield_XXXXX — discover them "
            "with list_jira_fields). For time tracking on the new issue, "
            "follow up with create_worklog."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "project_key": {
                    "type": "string",
                    "description": "Target project key (e.g. 'DEVOPS').",
                },
                "summary": {
                    "type": "string",
                    "description": "Issue summary (title). Non-empty.",
                },
                "description": {
                    "type": "string",
                    "description": "Optional issue description.",
                },
                "issuetype": {
                    "type": "string",
                    "description": "Issue type name (e.g. 'Task', 'Sub-task'). Defaults to 'Task'.",
                },
                "parent_key": {
                    "type": "string",
                    "description": (
                        "Optional parent issue key (e.g. 'DEVOPS-100') for subtasks or epic links."
                    ),
                },
                "estimate_hours": {
                    "type": "number",
                    "description": (
                        "Optional positive time estimate in hours for the new "
                        "issue's timetracking.originalEstimate (4 -> '4h', "
                        "1.5 -> '90m')."
                    ),
                },
                "extra_fields": {
                    "type": "object",
                    "description": (
                        "Optional raw custom-fields merged into the payload "
                        "fields last (last-wins over the base keys). Keys are "
                        "Jira field ids matching ^[a-zA-Z][a-zA-Z0-9_.]*$ "
                        "(e.g. customfield_XXXXX); values are scalars or flat "
                        "dicts of scalars ({'value': ...} / {'name': ...}). "
                        "The identity keys project/issuetype/parent are "
                        "rejected — use the dedicated parameters. Discover "
                        "ids with list_jira_fields."
                    ),
                },
            },
            "required": ["project_key", "summary"],
        },
    ),
    Tool(
        name="add_issue_comment",
        description=(
            "Add a comment to an existing Jira issue. "
            "Use when you need to post progress notes, questions, or findings "
            "to an issue. Comment text is required and must be non-empty."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "issue_key": {
                    "type": "string",
                    "description": "Jira issue key (e.g. 'DEVOPS-100').",
                },
                "comment": {
                    "type": "string",
                    "description": "Comment text. Non-empty.",
                },
            },
            "required": ["issue_key", "comment"],
        },
    ),
    Tool(
        name="list_issue_transitions",
        description=(
            "List the workflow transitions currently available for an issue "
            "(read-only discovery, issue #63): transition id, transition name, "
            "target status and its category (To Do / In Progress / Done). "
            "Maps to GET /rest/api/2/issue/{key}/transitions. Transitions are "
            "capped at 200 with a truncation notice (the header keeps the true "
            "total). Call it BEFORE transition_issue — the exact transition_id "
            "or target status name must come from this list, not from memory."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "issue_key": {
                    "type": "string",
                    "description": "Jira issue key (e.g. 'DEVOPS-100').",
                },
            },
            "required": ["issue_key"],
        },
    ),
    Tool(
        name="transition_issue",
        description=(
            "Move a Jira issue to another workflow status — this is how "
            "issues get started, resolved and closed (issue #63). Execute a "
            "transition discovered with list_issue_transitions first: pass "
            "transition_id (exact), or status_name matched case-insensitively "
            "against transition names and target statuses (an ambiguous or "
            "unknown name fails loudly with the candidate list; transition_id "
            "wins when both are given). comment is posted on the issue AFTER "
            "the transition succeeds as a separate call (not atomic — if the "
            "comment fails the transition stays applied and the response "
            "says so). fields carries the transition screen fields — "
            "the raw mapping Jira expects for that transition (e.g. "
            '{"resolution": {"name": "Done"}, "resolutiondate": '
            '"2026-12-30"}) so a dated close is expressible; keys are Jira '
            "field ids, values scalars or flat dicts of scalars (same shape "
            "as create_issue extra_fields). Write operation: only call after "
            "the owner has confirmed the exact issue and target status in "
            "this conversation (same policy class as create_worklog)."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "issue_key": {
                    "type": "string",
                    "description": "Jira issue key (e.g. 'DEVOPS-100').",
                },
                "transition_id": {
                    "type": "string",
                    "description": (
                        "Transition id from list_issue_transitions (e.g. '41'). "
                        "Takes precedence over status_name."
                    ),
                },
                "status_name": {
                    "type": "string",
                    "description": (
                        "Target status or transition name to resolve via the "
                        "issue's discovered transitions (case-insensitive; "
                        "ambiguous matches fail with the candidate list)."
                    ),
                },
                "comment": {
                    "type": "string",
                    "description": (
                        "Optional comment posted on the issue after the "
                        "transition succeeds (separate call — not atomic)."
                    ),
                },
                "fields": {
                    "type": "object",
                    "description": (
                        "Optional transition screen fields sent at the top "
                        "level of the transition payload (e.g. resolution, "
                        "resolutiondate). Keys are Jira field ids; values "
                        "scalars or flat dicts of scalars."
                    ),
                },
            },
            "required": ["issue_key"],
        },
    ),
    Tool(
        name="update_issue",
        description=(
            "Edit fields of an existing Jira issue (issue #64): duedate, "
            "description, labels-free plain fields and custom fields. Maps to "
            "PUT /rest/api/2/issue/{key} with a raw fields mapping — same "
            "validation as create_issue extra_fields (keys are Jira field ids "
            "like customfield_XXXXX — discover them with list_jira_fields; "
            "values are scalars or flat dicts of scalars; a non-empty mapping "
            "is required). The identity keys project/issuetype/parent are "
            "rejected — an issue's project, type and parent are not editable "
            "here. Workflow fields (status/resolution) are changed with "
            "transition_issue, NOT this tool. Write operation: only call "
            "after the owner has confirmed the exact issue and field changes "
            "in this conversation (same policy class as create_worklog)."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "issue_key": {
                    "type": "string",
                    "description": "Jira issue key (e.g. 'DEVOPS-100').",
                },
                "fields": {
                    "type": "object",
                    "description": (
                        "Non-empty mapping of Jira field id -> new value "
                        "(e.g. {'duedate': '2027-01-15'}). Values are scalars "
                        "or flat dicts of scalars ({'value': ...} for "
                        "selects). project/issuetype/parent are rejected."
                    ),
                },
            },
            "required": ["issue_key", "fields"],
        },
    ),
    Tool(
        name="list_issue_templates",
        description=(
            "List available task templates (builtin + user overrides). "
            "Each entry carries the template name, parent title pattern, "
            "and child subtask count. Use create_issue_from_template with "
            "one of these names."
        ),
        input_schema={"type": "object", "properties": {}, "required": []},
    ),
    Tool(
        name="create_issue_from_template",
        description=(
            "Create a parent Jira issue plus its child subtasks from a task "
            "template. Children are created sequentially; on the first child "
            "failure creation stops and the report lists what was created so "
            "far (no rollback). Use list_issue_templates to discover names. "
            "With parent_key the children attach to an EXISTING parent issue "
            "and no parent is created — parent-side fields (template.fields "
            "and extra_fields) are then merged onto EVERY child (the child's "
            "own fields and extra_fields win on conflict), because the "
            "parent already exists and there is no update tool. A child is "
            "linked to the parent only when the template sets a non-empty "
            "child_link_type (the shipped stand-preparation template uses "
            "'Blocks': child blocks parent); a failed link never stops child "
            "creation. extra_fields merge over template fields for both the "
            "parent and every child (last-wins)."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "template": {
                    "type": "string",
                    "description": (
                        "Task template name (e.g. 'stand-preparation'). "
                        "Use list_issue_templates to see available names."
                    ),
                },
                "project_key": {
                    "type": "string",
                    "description": "Target project key (e.g. 'DEVOPS'). Required.",
                },
                "summary": {
                    "type": "string",
                    "description": (
                        "The user's task description — rendered into the parent "
                        "title (via the template's title pattern) and available "
                        "to child descriptions as {{ summary }}."
                    ),
                },
                "description": {
                    "type": "string",
                    "description": (
                        "Optional extra context from the user — available to "
                        "template descriptions as {{ user_description }}."
                    ),
                },
                "parent_key": {
                    "type": "string",
                    "description": (
                        "Optional existing parent issue key (e.g. 'DEVOPS-100'). "
                        "When set, children attach to this issue and the parent "
                        "is NOT created."
                    ),
                },
                "link_children": {
                    "type": "boolean",
                    "description": (
                        "Create a link of the template's child_link_type "
                        "from each created child to the parent (the shipped "
                        "stand-preparation template uses 'Blocks': child "
                        "blocks parent). Defaults to true; a failed link is "
                        "reported as '! link failed' and never stops child "
                        "creation. No-op when the template's child_link_type "
                        "is empty — the schema default."
                    ),
                    "default": True,
                },
                "extra_fields": {
                    "type": "object",
                    "description": (
                        "Optional raw custom-fields. In attach mode (parent_key "
                        "set) they are merged onto EVERY child together with "
                        "the template parent fields (the child's own fields "
                        "and extra_fields win on conflict) — the parent "
                        "already exists and is not updated. In create mode "
                        "they go onto the parent payload AND every child; "
                        "template parent fields are NOT copied onto the "
                        "children. Keys are Jira field ids matching "
                        "^[a-zA-Z][a-zA-Z0-9_.]*$ (e.g. customfield_XXXXX); "
                        "values are scalars or flat dicts of scalars "
                        "({'value': ...} / {'name': ...}). Discover ids with "
                        "list_jira_fields."
                    ),
                },
            },
            "required": ["template", "project_key", "summary"],
        },
    ),
    Tool(
        name="create_issue_link",
        description=(
            "Create a typed link between two existing Jira issues (write). "
            "link_type names the link type configured in Jira (default "
            "'Blocks'). Direction matters for 'Blocks': the OUTWARD issue is "
            "the blocking side ('blocks ...'), the INWARD issue is the "
            "blocked side ('is blocked by ...'). Non-empty link_type and both "
            "issue keys are required; keys are uppercased like parent_key. "
            "Use e.g. to mark a subtask as blocking its parent."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "link_type": {
                    "type": "string",
                    "description": (
                        "Link type name exactly as configured in Jira "
                        "(default 'Blocks': outward blocks inward)."
                    ),
                    "default": "Blocks",
                },
                "inward_issue_key": {
                    "type": "string",
                    "description": (
                        "INWARD side of the link. For 'Blocks': the BLOCKED "
                        "issue ('is blocked by ...'), e.g. the parent."
                    ),
                },
                "outward_issue_key": {
                    "type": "string",
                    "description": (
                        "OUTWARD side of the link. For 'Blocks': the BLOCKING "
                        "issue ('blocks ...'), e.g. the child subtask."
                    ),
                },
            },
            "required": ["inward_issue_key", "outward_issue_key"],
        },
    ),
    Tool(
        name="list_jira_fields",
        description=(
            "List Jira field definitions (read-only discovery). Returns "
            "'<id> — <name> [type=<schema>]' lines sorted by name. By default "
            "only custom fields (customfield_*) are listed; with custom_only=false "
            "system fields appear too, marked '[system]'. The type shows the "
            "schema kind: option-bearing fields (select/radio/multi-select) read "
            "type=option or type=array<option> — get their allowed values with "
            "list_field_options. Optional search narrows "
            "the list with a case-insensitive substring match on the field "
            "id or name (applied before sorting and before the 400-line cap) "
            "— use it to find a field by its human name on large instances. "
            "Output is capped at 400 entries with a truncation notice. Use it "
            "to discover field ids for create_issue extra_fields."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "custom_only": {
                    "type": "boolean",
                    "description": (
                        "Only custom fields (customfield_*). Defaults to true; "
                        "set false to also list system fields, marked '[system]'."
                    ),
                    "default": True,
                },
                "search": {
                    "type": "string",
                    "description": (
                        "Optional case-insensitive substring filter on the "
                        "field id or name (e.g. 'Example field' or "
                        "'customfield_101'); applied before the sort and the "
                        "400-line cap."
                    ),
                },
            },
            "required": [],
        },
    ),
    Tool(
        name="list_field_options",
        description=(
            "List the allowed values of a Jira field for one project/issue-type "
            "(read-only discovery, issue #56) via create-meta. Returns "
            "'<value> (id=<n>)' lines — exactly the option values "
            "create_issue(extra_fields=...) and the task decomposition flow "
            "need, so classification fields ('Complexity', classifier-like "
            "custom selects) can be pinned from data instead of screenshots. "
            "Discover field_id first with list_jira_fields (select/radio/multi-"
            "select fields read type=option or type=array<option> in that listing); "
            "discover project and type with list_projects / list_issue_types. "
            "An empty result means the field exposes no option list for that "
            "project/issue type."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "field_id": {
                    "type": "string",
                    "description": "Jira field id (e.g. customfield_XXXXX).",
                },
                "project_key": {
                    "type": "string",
                    "description": "Project key whose create screen defines the options (e.g. PROJECT).",
                },
                "issue_type": {
                    "type": "string",
                    "description": "Issue type name as listed by list_issue_types (e.g. 'Task').",
                },
            },
            "required": ["field_id", "project_key", "issue_type"],
        },
    ),
    Tool(
        name="list_projects",
        description=(
            "List Jira projects visible to the token owner (read-only discovery, "
            "issue #56). Returns '- KEY: Name (type)' lines capped at 200 with a "
            "truncation notice. Use it to verify a project key exists BEFORE "
            "create_issue or a project-scoped JQL — a wrong key otherwise only "
            "surfaces as an indirect JQL 400."
        ),
        input_schema={"type": "object", "properties": {}, "required": []},
    ),
    Tool(
        name="list_issue_types",
        description=(
            "List issue types offered by a project (read-only discovery, "
            "issue #56) via project statuses. Returns '- Name (id=N)' lines "
            "capped at 200 with a truncation notice. "
            "Use before create_issue/create_issue_from_template when the "
            "instance uses non-default type names, and as the issue_type input "
            "of list_field_options."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "project_key": {
                    "type": "string",
                    "description": "Project key (e.g. PROJECT).",
                },
            },
            "required": ["project_key"],
        },
    ),
    Tool(
        name="list_favorite_issues",
        description="List favorite issues for the current Jira user. Returns keys and summaries.",
        input_schema={"type": "object", "properties": {}, "required": []},
    ),
    Tool(
        name="generate_weekly_report",
        description=(
            "Generate a weekly work report from Tempo worklogs and save it as a file. "
            "Groups worklogs by issue, maps known issues to stable sections, and writes "
            "<prefix>_<YYYY-MM-DD>_<YYYY-MM-DD>.<fmt> to the configured output directory. "
            "Returns the path to the generated file. "
            "Since v0.2.0 a custom template can be selected via the 'template' parameter (txt only). "
            "Since v0.3.0 the 'format' parameter selects output: txt (default), md (Markdown), json."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "target_date": {
                    "type": "string",
                    "description": "Any date within the target week (ISO YYYY-MM-DD). Defaults to today.",
                },
                "output_dir": {
                    "type": "string",
                    "description": "Output directory. Defaults to REPORT_OUTPUT_DIR env or ~/.mcp/jira-tempo-mcp/reports.",
                },
                "template": {
                    "type": "string",
                    "description": (
                        "Template name (e.g. 'default', 'weekly_summary'). "
                        "Defaults to REPORT_TEMPLATE env or 'default'. "
                        "Use list_report_templates to see available templates. "
                        "Only used when format='txt'."
                    ),
                },
                "format": {
                    "type": "string",
                    "enum": ["txt", "md", "json"],
                    "description": (
                        "Output format: 'txt' (plain text, default), 'md' (Markdown), 'json' (structured JSON). "
                        "File extension matches the format."
                    ),
                    "default": "txt",
                },
                "username": {
                    "type": "string",
                    "description": (
                        "Optional Jira username to generate the report for (instead of the "
                        "configured JIRA_USER). If provided, worklogs are filtered to this user."
                    ),
                },
                "include_dropped": {
                    "type": "boolean",
                    "description": (
                        "Also report the lines the txt renderer drops as title echoes (B4). "
                        "txt: a 'Dropped lines (N)' section WITH the dropped content is appended "
                        "to this tool's response — the report file itself is unchanged. "
                        "md: always 'Dropped lines (0)' by construction (documented behaviour). "
                        "json: the JSON output gains a (currently always empty) 'dropped' field. "
                        "Default false — output is identical to previous versions. The dropped "
                        "content goes to this response only; server logs carry the counter, "
                        "never the content."
                    ),
                    "default": False,
                },
            },
            "required": [],
            "additionalProperties": False,
        },
    ),
    Tool(
        name="generate_team_report",
        description=(
            "Generate a team work report from Tempo worklogs for multiple Jira users. "
            "Fetches worklogs per user with bounded concurrency (rate-limit safe), "
            "renders per-user sections plus an aggregate summary, and writes "
            "team_<YYYY-MM-DD>_<YYYY-MM-DD>_<users_hash>.<fmt> to the configured output directory. "
            "Returns the file path and a short summary (per-user totals, top issues). "
            "Since v0.3.0 the 'format' parameter selects output: txt (default), md (Markdown), json."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "users": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Jira usernames to include in the team report. "
                        "If not provided, uses REPORT_TEAM_USERS env var or the current user."
                    ),
                },
                "date_from": {
                    "type": "string",
                    "description": "Start date (ISO YYYY-MM-DD). Defaults to Monday of the current week.",
                },
                "date_to": {
                    "type": "string",
                    "description": "End date (ISO YYYY-MM-DD). Defaults to Friday of the current week.",
                },
                "section_map": {
                    "type": "object",
                    "description": "Optional override for REPORT_SECTION_MAP (issue key -> section title).",
                },
                "template": {
                    "type": "string",
                    "description": "Template name. Defaults to 'team_report'. Only used when format='txt'.",
                },
                "output_dir": {
                    "type": "string",
                    "description": "Output directory. Defaults to REPORT_TEAM_OUTPUT_DIR or REPORT_OUTPUT_DIR.",
                },
                "format": {
                    "type": "string",
                    "enum": ["txt", "md", "json"],
                    "description": (
                        "Output format: 'txt' (plain text, default), 'md' (Markdown), 'json' (structured JSON). "
                        "File extension matches the format."
                    ),
                    "default": "txt",
                },
                "include_dropped": {
                    "type": "boolean",
                    "description": (
                        "Also report the lines the txt renderer drops as title echoes (B4). "
                        "txt: a 'Dropped lines (N)' section WITH the dropped content is appended "
                        "to this tool's response — the report file itself is unchanged. "
                        "md: always 'Dropped lines (0)' by construction (documented behaviour). "
                        "json: the JSON output gains a (currently always empty) 'dropped' field. "
                        "Default false — output is identical to previous versions. The dropped "
                        "content goes to this response only; server logs carry the counter, "
                        "never the content."
                    ),
                    "default": False,
                },
            },
            "required": [],
            "additionalProperties": False,
        },
    ),
    Tool(
        name="list_report_templates",
        description=(
            "List available report templates (builtin + custom). "
            "Returns each template's name and description. "
            "Custom templates are discovered from REPORT_TEMPLATE_DIR."
        ),
        input_schema={"type": "object", "properties": {}, "required": []},
    ),
    Tool(
        name="preview_report_template",
        description=(
            "Preview a report template rendered with sample data (mock mode, "
            "default) — useful for exploring templates before generating a "
            "real report. Returns the rendered text WITHOUT writing a file. "
            "Mock mode does NOT call Jira/Tempo. "
            "With live=true (B3) renders the REAL worklogs of the target "
            "week (read-only Jira/Tempo calls) instead of mock data; no file "
            "is written. live works for every template, including custom "
            ".py ones (those additionally require REPORT_TEMPLATE_ALLOW_PY=1 "
            "— they already execute in-process, no new execution surface)."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "template_name": {
                    "type": "string",
                    "description": (
                        "Name of the template to preview "
                        "(use list_report_templates to see available names)."
                    ),
                },
                "sample_data": {
                    "type": "string",
                    "enum": ["default", "minimal", "empty"],
                    "description": (
                        "Preset sample-data profile (mock mode only, ignored "
                        "when live=true): 'default' = realistic worklogs "
                        "(several issues, varied times), 'minimal' = a single worklog, "
                        "'empty' = no worklogs (tests empty-state rendering). "
                        "Defaults to 'default'."
                    ),
                    "default": "default",
                },
                "live": {
                    "type": "boolean",
                    "description": (
                        "Render the REAL worklogs of the target week instead "
                        "of mock data (read-only Jira/Tempo calls). No file "
                        "is ever written. sample_data is ignored in live "
                        "mode. Defaults to false (mock)."
                    ),
                    "default": False,
                },
                "target_date": {
                    "type": "string",
                    "description": (
                        "Any date within the target week (ISO YYYY-MM-DD); "
                        "defaults to today. Used by live mode to pick the "
                        "week; ignored in mock mode."
                    ),
                },
            },
            "required": ["template_name"],
            "additionalProperties": False,
        },
    ),
    Tool(
        name="search_users",
        description=(
            "Search Jira users by name, surname, username, or email fragment. "
            "Returns a list of matching users with name, key, displayName, "
            "emailAddress, and active status."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search query — name, surname, or username fragment.",
                },
                "max_results": {
                    "type": "integer",
                    "description": "Max number of users to return. Defaults to 10.",
                    "default": 10,
                },
            },
            "required": ["query"],
        },
    ),
    Tool(
        name="list_user_tasks",
        description=(
            "Get tasks assigned to a Jira user with status, due date, summary, "
            "priority, issue type, project, and recent comments (last 2). "
            "Returns up to 100 tasks ordered by last updated."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "username": {
                    "type": "string",
                    "description": "Jira username (e.g. 'jdoe').",
                },
                "status_filter": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional list of status names to filter by.",
                },
                "max_results": {
                    "type": "integer",
                    "description": "Max number of tasks to return. Defaults to 100.",
                    "default": 100,
                },
            },
            "required": ["username"],
        },
    ),
    Tool(
        name="list_issues_by_jql",
        description=(
            "Search Jira issues by JQL query (read-only). "
            "Returns a formatted list of issues with key, summary, status, priority, "
            "duedate, assignee — plus created/updated dates and a "
            "spent=Xh/est=Yh time-tracking pair (issue #56), so new "
            "work is distinguishable from recurring work without get_issue. "
            "The time-tracking triple is FETCHED for every row, but the "
            "spent=…/est=… pair (and created/updated) renders only when the "
            "issue actually carries that data — a fresh unestimated issue "
            "shows neither. "
            "Max 100 results. 'fields' adds names to the Jira request only — "
            "the rendered row columns are the fixed supported set listed "
            "above; extra names are fetched but not shown as columns. "
            "Set include_description=true to also return each issue's description."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "jql": {
                    "type": "string",
                    "description": "JQL query string (e.g. 'project = DEVOPS AND assignee = jdoe ORDER BY updated DESC').",
                },
                "fields": {
                    "type": "string",
                    "description": (
                        "Comma-separated Jira field names ADDED TO THE REQUEST "
                        "(not a columns promise): the rendered row shows a fixed "
                        "set of supported columns, and extra names here are "
                        "fetched but not shown. Defaults to "
                        "'summary,status,priority,duedate,assignee,issuetype,project,created,updated'."
                    ),
                    "default": "summary,status,priority,duedate,assignee,issuetype,project,created,updated",
                },
                "max_results": {
                    "type": "integer",
                    "description": "Max results. Defaults to 50. Capped at 100.",
                    "default": 50,
                },
                "include_description": {
                    "type": "boolean",
                    "description": (
                        "Also return each issue's description. "
                        "Defaults to false to keep list responses compact."
                    ),
                    "default": False,
                },
            },
            "required": ["jql"],
        },
    ),
    Tool(
        name="get_current_user",
        description=(
            "Get info about the authenticated user (PAT owner). "
            "Returns username, display name, email, key, and active status."
        ),
        input_schema={"type": "object", "properties": {}, "required": []},
    ),
    Tool(
        name="generate_tasks_report",
        description=(
            "Generate a report of user tasks grouped by status and save it as a file. "
            "For a single user: all tasks with full details (summary, due date, priority, comments). "
            "For multiple users: only active tasks (status category 'In Progress'), grouped by user then status. "
            "Returns the path to the generated file. "
            "Since v0.3.0 the 'format' parameter selects output: md (Markdown, default), txt (plain text), json."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "users": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Jira usernames to include in the report. "
                        "If not provided, uses REPORT_TEAM_USERS env var or the current user."
                    ),
                },
                "active_only": {
                    "type": "boolean",
                    "description": "Only include active tasks. Forced True for multiple users.",
                    "default": False,
                },
                "output_dir": {
                    "type": "string",
                    "description": "Output directory. Defaults to REPORT_OUTPUT_DIR env or ~/.mcp/jira-tempo-mcp/reports.",
                },
                "format": {
                    "type": "string",
                    "enum": ["md", "txt", "json"],
                    "description": (
                        "Output format: 'md' (Markdown, default), 'txt' (plain text), 'json' (structured JSON). "
                        "File extension matches the format."
                    ),
                    "default": "md",
                },
            },
            "required": [],
            "additionalProperties": False,
        },
    ),
    Tool(
        name="health_check",
        description=(
            "Diagnostics for the MCP server itself (B6): server/SDK versions, "
            "configuration paths, and credential presence flags "
            "(e.g. 'JIRA_PAT: set'). Secret values are NEVER included — "
            "presence flags only. With probe_apis=true, additionally probes "
            "Jira and Tempo connectivity with read-only calls and reports "
            "ok/FAILED per API (failure reason limited to the exception "
            "class name)."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "probe_apis": {
                    "type": "boolean",
                    "description": (
                        "Also probe Jira (get_myself) and Tempo "
                        "(find_worker_key) with read-only calls. "
                        "Defaults to false (offline diagnostics only)."
                    ),
                    "default": False,
                },
            },
            "required": [],
            "additionalProperties": False,
        },
    ),
    Tool(
        name="week_status",
        description=(
            "Read-only weekly status (B2): per-day tracked hours over the "
            "Mon–Sun data window of the target week, days without entries in "
            "the render window (Mon–Fri), totals vs the expected_hours norm "
            "(default 40), and per-day overtime flags (a day over 8 tracked "
            "hours). Sat/Sun entries are marked 'вне окна рендера' (outside "
            "the render window — the txt report renders Mon–Fri only). "
            "Reports tracked TIME only: issue keys and comments are never "
            "included."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "username": {
                    "type": "string",
                    "description": (
                        "Jira username to check. Defaults to the configured JIRA_USER."
                    ),
                },
                "target_date": {
                    "type": "string",
                    "description": (
                        "Any date within the target week (ISO YYYY-MM-DD). Defaults to today."
                    ),
                },
                "expected_hours": {
                    "type": "number",
                    "description": (
                        "Weekly work norm in hours used for the norm check. Defaults to 40."
                    ),
                    "default": 40,
                },
            },
            "required": [],
            "additionalProperties": False,
        },
    ),
    Tool(
        name="report_gaps",
        description=(
            "Read-only report gap finder (P8): lists the weeks (ISO, "
            "Mon–Fri render window) since the given date in which the user "
            "actually tracked time (hours > 0), and checks each against the "
            "weekly report files (recursive *_<monday>_<friday>.* glob under "
            "the report output dir). since defaults to January 1st of the "
            "current year; the look-back is capped at 26 weeks (older values "
            "are clamped, the clamp is disclosed). Response: per-week "
            "covered/missing with tracked hours, plus a summary line. Writes "
            "nothing."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "username": {
                    "type": "string",
                    "description": (
                        "Jira username to check. Defaults to the configured JIRA_USER."
                    ),
                },
                "since": {
                    "type": "string",
                    "description": (
                        "Start of the look-back window (ISO YYYY-MM-DD). "
                        "Defaults to the start of the current year; capped "
                        "at 26 weeks back."
                    ),
                },
            },
            "required": [],
            # No additionalProperties=false here: the B5 wave contract keeps
            # strict schemas on the generator set only. Handler-level
            # strictness comes from _reject_unknown_keys instead.
        },
    ),
]


def _setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        stream=sys.stderr,
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
    )


def _json_safe(obj: Any) -> Any:
    """Make any object JSON-serializable for MCP output."""
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, dict):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    return str(obj)


def _validate_date(date_str: str, field_name: str) -> date:
    """Parse and validate an ISO date string. Raises ValueError if invalid."""
    try:
        return date.fromisoformat(date_str)
    except ValueError:
        raise ValueError(
            f"Invalid date for {field_name}: {date_str!r}. Expected ISO format YYYY-MM-DD."
        ) from None


# --- Strict parameter validation for generator tools (B5, ArchComm 2026-10-30) ---


def _reject_unknown_keys(arguments: dict[str, Any], allowed: tuple[str, ...]) -> None:
    """Reject unknown parameter names in generator tool calls (B5, strict).

    The generator inputSchemas declare ``additionalProperties: false``; MCP
    hosts are expected to enforce it, but host enforcement varies. The
    handler layer is the second line of defence against the
    "silently ignored parameter" bug class (JTM feedback, 2026-10-30: docs
    advertised ``date_from``/``date_to`` on generate_weekly_report and the
    calls quietly did nothing). Any key outside ``allowed`` raises a
    ValueError naming the offending keys and every valid parameter.
    """
    unknown = sorted(k for k in arguments if k not in allowed)
    if unknown:
        raise ValueError(
            f"Unknown parameter(s): {', '.join(repr(k) for k in unknown)}. "
            f"Valid parameters for this tool: {', '.join(allowed)}. "
            "Extra parameters are rejected, not silently ignored."
        )


def _strict_bool(arguments: dict[str, Any], name: str, default: bool) -> bool:
    """Read a boolean tool argument STRICTLY — no truthiness coercion.

    Thin wrapper over :func:`jira_tempo_mcp.utils.strict_bool` (the ONE
    shared validator — server inline checks and worklog_aggregates use it
    too): stringy ``"false"`` / ``"true"`` values raise ``ValueError``
    instead of flipping on non-empty-string truthiness (a coerced
    ``"false"`` silently changing behaviour is worse than a loud error).
    """
    return strict_bool(arguments.get(name, default), name)


# _validate_issue_key and _parse_iso_datetime moved to utils.py (P7: the
# batch create_worklogs shares them with the single create_worklog);
# imported above under the same local names.


def _single_line(text: str) -> str:
    """Flatten CR/LF/VT/FF to single spaces.

    Child summaries are echoed into the line-oriented creation report; a
    summary carrying newlines (template text or a rendered ``{{ summary }}``
    with user newlines) would otherwise forge extra report lines. Summaries
    are only whitespace-STRIPPED by the template loader — newlines inside
    are legal, so the report echo must neutralize them.
    """
    return re.sub(r"[\r\n\v\f]+", " ", text)


def _user_friendly_error(exc: Exception) -> str:
    """Map known exception types to user-friendly messages (m11)."""
    if isinstance(exc, WorkerKeyResolutionError):
        return f"Could not identify your Tempo worker key: {exc}. Check JIRA_USER or Tempo connectivity."
    if isinstance(exc, JiraTempoError):
        return f"Jira/Tempo API error: {exc}"
    if isinstance(exc, ValueError):
        return f"Invalid input: {exc}"
    if isinstance(exc, KeyError):
        return f"Missing required argument: {exc}"
    # Unexpected errors are NOT input-validation problems — they are likely
    # bugs in the MCP server. Signal this explicitly so the user does not
    # mistake an internal failure for bad input and retry the same call.
    return (
        f"[unexpected] {exc.__class__.__name__}: this is likely a bug in the "
        f"MCP server, not invalid input. Enable DEBUG logging (LOG_LEVEL=DEBUG) "
        f"for the full traceback."
    )


def _validate_output_dir(raw_dir: str, config: Config, *, team: bool = False) -> Path:
    """Validate an ``output_dir`` argument against path traversal.

    Resolves ``raw_dir`` and checks that the result lies **inside** the
    allowed report root: ``config.team_output_dir`` when ``team=True``,
    ``config.report_output_dir`` otherwise, falling back to
    ``~/.mcp/jira-tempo-mcp/reports``. Any path that resolves outside the
    root (e.g. ``../../etc``, absolute ``/tmp`` escapes, symlink chains) is
    rejected with a ``ValueError``.

    This containment check is the defence against an MCP caller writing
    reports (or overwriting files) in arbitrary locations on the host.
    The traversal-rejection path is covered by
    ``tests/test_security.py``.
    """
    resolved = Path(raw_dir).resolve()
    root = (config.team_output_dir if team else config.report_output_dir) or str(
        Path.home() / ".mcp" / "jira-tempo-mcp" / "reports"
    )
    allowed_root = Path(root).resolve()
    try:
        resolved.relative_to(allowed_root)
    except ValueError:
        raise ValueError(
            f"output_dir {raw_dir!r} resolves outside the allowed root {allowed_root}. "
            f"Path traversal is not permitted."
        ) from None
    return resolved


# --- include_dropped response channel (B4, ArchComm 2026-10-30 §2 item 4) ---


def _format_dropped_section(dropped: list[str], fmt: str) -> str:
    """Appendix for generator tool responses when ``include_dropped`` is set.

    Channel contract: the tool RESPONSE is the owner channel, so the txt
    section carries the dropped line CONTENT; the report FILE stays
    unchanged and server logs carry the ``Dropped %d lines`` counter only
    (red line §2 item 9 — dropped content never reaches any log). md always
    reports (0) by construction (committee decision — documented in the
    tool schema); json reports through the file's ``dropped`` field instead
    of a response section.
    """
    if fmt == "txt":
        if not dropped:
            return "\n\nDropped lines (0)"
        lines = [f"Dropped lines ({len(dropped)})"]
        lines.extend(f"  - {line}" for line in dropped)
        return "\n\n" + "\n".join(lines)
    if fmt == "md":
        return "\n\nDropped lines (0)"
    return ""


# --- Worklog formatting helper (UX-4, UX-10) ---


def _format_worklog_details(wl: dict[str, Any], indent: str = "  ") -> str:
    """Format a Tempo worklog dict as readable key/value lines (UX-4)."""
    wl_id = wl.get("tempoWorklogId") or wl.get("id") or wl.get("worklogId") or "?"
    seconds = wl.get("timeSpentSeconds", 0)
    issue = wl.get("issue")
    issue_key = "?"
    issue_summary = ""
    if isinstance(issue, dict):
        issue_key = issue.get("key", "?")
        issue_summary = issue.get("summary", "") or ""
    status = ""
    if isinstance(issue, dict):
        status_obj = issue.get("status", {})
        status = status_obj.get("name", "") if isinstance(status_obj, dict) else ""
    project = ""
    if isinstance(issue, dict):
        project_obj = issue.get("project", {})
        project = project_obj.get("key", "") if isinstance(project_obj, dict) else ""
    comment = wl.get("comment", "") or ""
    if isinstance(comment, dict):
        comment = comment.get("content", "") or ""
    started = wl.get("started") or wl.get("startDate") or ""
    created = wl.get("createdAt") or wl.get("created") or ""
    updated = wl.get("updatedAt") or wl.get("updated") or ""
    worker = wl.get("worker") or wl.get("workerKey") or ""
    location = ""
    loc_obj = wl.get("location")
    if isinstance(loc_obj, dict):
        location = loc_obj.get("name", "") or loc_obj.get("displayName", "") or ""
    elif isinstance(loc_obj, str):
        location = loc_obj

    lines = [f"Worklog {wl_id}:"]
    lines.append(f"{indent}Time spent: {format_seconds_to_human(int(seconds) or 0)} ({seconds}s)")
    issue_line = f"{indent}Issue: {issue_key}"
    if issue_summary:
        issue_line += f" — {issue_summary}"
    lines.append(issue_line)
    if status:
        lines.append(f"{indent}Status: {status}")
    if project:
        lines.append(f"{indent}Project: {project}")
    lines.append(f"{indent}Comment: {comment or '(none)'}")
    lines.append(f"{indent}Started: {started or '—'}")
    if created:
        lines.append(f"{indent}Created: {created}")
    if updated:
        lines.append(f"{indent}Updated: {updated}")
    if worker:
        lines.append(f"{indent}Worker: {worker}")
    if location:
        lines.append(f"{indent}Location: {location}")
    # Attributes (Tempo work attributes).
    attrs = wl.get("attributes")
    if isinstance(attrs, dict) and attrs:
        lines.append(f"{indent}Attributes:")
        for ak, av in attrs.items():
            # Tempo attribute values are {"value": "..."} or plain strings.
            val = av.get("value", "") or av.get("key", "") if isinstance(av, dict) else str(av)
            # D1 (issue #56 review wave): render BOTH the display name and
            # the raw write-key — the #56 point-2 contract is that agents
            # learn the exact underscore form ('Name (_Internal_Name_)',
            # as the create/update tool descriptions promise), not a
            # display name they would have to re-guess for a write.
            lines.append(f"{indent}  {ak.strip('_')} ({ak}): {val}")
    return "\n".join(lines)


def _extract_worklog_attribute_map(wl: Any) -> dict[str, str]:
    """Stored attributes of a raw worklog dict as a flat ``{key: value}`` map.

    Mirrors the value extraction of :func:`_format_worklog_details`: a
    Tempo attribute value is ``{"value": ...}`` (or ``{"key": ...}``) or a
    plain scalar. Used by the SEC-3 merge in ``update_worklog``. Pairs with
    an empty/None/nested value are dropped — nothing meaningful to preserve,
    and echoing ``""`` back could be misread by Tempo as clearing the
    attribute.
    """
    out: dict[str, str] = {}
    if not isinstance(wl, dict):
        return out
    attrs = wl.get("attributes")
    if not isinstance(attrs, dict):
        return out
    for ak, av in attrs.items():
        if isinstance(av, dict):
            val: Any = av.get("value") or av.get("key") or ""
        else:
            val = av
        if val is None or isinstance(val, (dict, list)):
            continue
        val_str = val if isinstance(val, str) else str(val)
        if isinstance(ak, str) and ak.strip() and val_str.strip():
            out[ak] = val_str
    return out


# --- Required-attribute hint + batch failure classification (R-2/R-6, SEC-2/SEC-5) ---


def _render_values_inline(values: list[Any], cap: int = 20) -> str:
    """Join allowed values capped at ``cap``, trailing ``…`` when hidden.

    Single source of the SEC-5 value cap, reused by the list_work_attributes
    tool (SEC-6) so no discovery/hint surface echoes an unbounded value list.
    """
    shown = ", ".join(str(v) for v in values[:cap])
    return shown + ("…" if len(values) > cap else "")


def _render_required_attr_hint(attr_defs: list[dict[str, Any]]) -> list[str]:
    """Render required work-attribute definition lines for BOTH write paths.

    One renderer for the single-create and the batch hint (R-6 — the two
    near-duplicate blocks are gone). SEC-5: each attribute's value list is
    capped at 20 items with an ellipsis (no unbounded echo of instance
    config), and every line passes the existing response-body redaction —
    attribute names/values are instance data and must never smuggle
    token-shaped strings into the tool response.
    """
    lines: list[str] = []
    for a in attr_defs:
        key = a.get("key", "?")
        name = a.get("name", "?")
        atype = a.get("type", "?")
        line = f"  - {key} ({name}): required, type={atype}"
        values = a.get("values") or []
        if values:
            line += f", values: [{_render_values_inline(values)}]"
        lines.append(_redact_body(line))
    return lines


def _failure_outcome_is_ambiguous(exc: JiraTempoError) -> bool:
    """True when a batch write failure leaves the worklog's fate unknown.

    A network error (no status) or a 5xx means the POST may have been
    applied server-side even though the response failed — retrying it
    blindly could duplicate hours, so such entries are labelled separately
    from deterministic 4xx rejections (SEC-2).
    """
    status = getattr(exc, "status_code", None)
    return status is None or status >= 500


def _is_attribute_400(exc: JiraTempoError) -> bool:
    """True when the error looks like a Tempo required-attribute rejection.

    Structural gate, not a substring one (R-2/F-5): the trigger is HTTP 400
    plus an attribute-shaped error body (the ``errors`` mapping Tempo fills
    for work-attribute validation) — locale text like "required" never
    decides, because instance messages come in the user's language.
    """
    if getattr(exc, "status_code", None) != 400:
        return False
    body = getattr(exc, "response_body", None)
    if isinstance(body, dict):
        errors = body.get("errors")
        if isinstance(errors, dict) and errors:
            return True
    return False


# --- Tool handlers (m3: dispatch table) ---


async def _handle_list_worklogs(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    tz = pytz.timezone(config.timezone)
    today = datetime.now(tz).date()
    date_from = arguments.get("date_from") or today.isoformat()
    date_to = arguments.get("date_to") or date_from

    # P5: optional aggregation over the same rows. Defaults keep the
    # response byte-identical to the pre-P5 output (guard contract).
    group_by = validate_group_by(arguments.get("group_by", "none"))
    include_totals = validate_include_totals(arguments.get("include_totals", False))

    # BUG-3: validate date formats before API calls.
    parsed_from = _validate_date(date_from, "date_from")
    parsed_to = _validate_date(date_to, "date_to") if date_to != date_from else parsed_from
    # BUG-4: validate date_from <= date_to.
    if parsed_from > parsed_to:
        raise ValueError("date_from must be on or before date_to.")

    wk = await client.find_worker_key(config.jira_user)
    worker_keys = [wk]
    worklogs = await client.search_worklogs(date_from, date_to, worker_keys=worker_keys)

    rows = []
    for wl in worklogs:
        key = extract_issue_key(wl)
        seconds = wl.get("timeSpentSeconds", 0)
        comment = wl.get("comment", "") or ""
        if isinstance(comment, dict):
            comment = comment.get("content", "")
        started = extract_started(wl)
        # m2: explicit fallback to "?" if all lookups return falsy.
        wl_id = wl.get("tempoWorklogId") or wl.get("id") or wl.get("worklogId") or "?"
        rows.append(
            f"- {started} | {key} | {format_seconds_to_human(seconds)} | id={wl_id}"
            + (f" | {comment}" if comment else "")
        )
    header = f"Worklogs {date_from} .. {date_to} ({len(worklogs)} entries):\n"
    body = header + "\n".join(rows) if rows else header + "(none)"
    if group_by == "none" and not include_totals:
        return body
    # Aggregation runs over the SAME rows — extract_entries mirrors the
    # extraction loop above; the client is not touched.
    entries = extract_entries(worklogs)
    sections = aggregate_sections(entries, group_by=group_by, include_totals=include_totals)
    return body + "\n\n" + sections if sections else body


async def _handle_get_worklog(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    # SEC-1: numeric-id gate before any URL interpolation.
    wl_id = validate_tempo_worklog_id(arguments["worklog_id"])
    wl = await client.get_worklog(wl_id)
    # UX-4: format as structured key/value, not raw dict repr.
    return _format_worklog_details(wl)


async def _handle_create_worklog(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    issue_key = _validate_issue_key(arguments["issue_key"])
    time_spent = arguments["time_spent"]
    seconds = parse_duration_to_seconds(time_spent)
    if seconds <= 0:
        # Same guard as the batch path (worklog_batch): a zero/negative
        # duration would create an empty worklog entry on the write path.
        raise ValueError(f"time_spent {time_spent!r} parses to {seconds}s — must be positive.")
    date_started = arguments.get("date_started") or iso_now(config.timezone)
    # Bug 1: Tempo API expects YYYY-MM-DD, not full ISO datetime.
    # Tolerant parse: handles "+0300" (no colon), trailing Z, and microseconds —
    # all shapes Jira/MCP clients send in practice (finding #22).
    if "T" in date_started:
        dt = _parse_iso_datetime(date_started)
        date_started = dt.strftime("%Y-%m-%d")
    comment = arguments.get("comment", "")
    # Bug 3: pass optional Tempo work attributes. R-3: the single path now
    # shares one validator with the batch and update paths — None stays
    # "absent" (the client's `if attributes:` skip), {} and malformed pairs
    # are rejected BEFORE any network call.
    attributes = validate_worklog_attributes(arguments.get("attributes"))
    # Bug 2: resolve worker key when author_account_id not provided.
    author = arguments.get("author_account_id")
    if not author:
        author = await client.find_worker_key(config.jira_user)
    try:
        result = await client.create_worklog(
            issue_key=issue_key,
            time_spent_seconds=seconds,
            date_started=date_started,
            comment=comment,
            author_account_id=author,
            attributes=attributes,
        )
    except JiraTempoError as exc:
        # BUG-2: catch VALIDATION_FAILED and return actionable message.
        # Change 3: dynamically query Tempo work-attribute definitions to
        # produce a richer hint with keys, types, and possible values.
        status_code = getattr(exc, "status_code", None)
        body = getattr(exc, "response_body", None)
        if status_code == 400:
            # Try to fetch the full attribute definitions for a richer hint.
            attr_defs: list[dict[str, Any]] = []
            # Endpoint unavailable — fall back to parsing the error body.
            with contextlib.suppress(JiraTempoError):
                attr_defs = await client.get_work_attributes()

            required_attrs = [a for a in attr_defs if a.get("required")]
            if required_attrs:
                return (
                    "Worklog creation failed — Tempo requires the following work attributes:\n"
                    + "\n".join(_render_required_attr_hint(required_attrs))
                    + "\nProvide them via the 'attributes' parameter, e.g. "
                    'attributes: {"_Attribute A_": "Ops", "_Attribute B_": "Remote"}.'
                )

            # Fallback: parse the 400 error body if attribute defs unavailable.
            if isinstance(body, dict):
                errors = body.get("errors") or {}
                if isinstance(errors, dict) and errors:
                    req_lines = [_redact_body(f"  - {k}: {v}") for k, v in errors.items()]
                    return (
                        "Worklog creation failed — Tempo requires the following work attributes:\n"
                        + "\n".join(req_lines)
                        + "\nProvide them via the 'attributes' parameter, e.g. "
                        'attributes: {"_Attribute A_": "Ops", "_Attribute B_": "Remote"}.'
                    )
        raise
    wl_id = result.get("tempoWorklogId") or result.get("id", "?")
    msg = f"Tracked {format_seconds_to_human(seconds)} on {issue_key} at {date_started}. Worklog ID: {wl_id}"
    if comment:
        msg += f". Comment: {comment}"
    # UX-10: append full worklog details.
    try:
        full_wl = await client.get_worklog(str(wl_id))
        msg += "\n---\nWorklog details:\n" + _format_worklog_details(full_wl)
    except JiraTempoError:
        # If fetching the full worklog fails, the creation still succeeded.
        pass
    return msg


async def _handle_create_worklogs(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    """P7: batch worklog creation.

    Contract: (1) full validation of ALL entries BEFORE the first write —
    an invalid input raises before even the worker-key lookup, nothing is
    written; (2) sequential writes with NO auto-retries (POST /worklogs is
    not idempotent); (3) one entry's failure does not stop the rest;
    (4) per-entry ok(id)/error(reason) plus a written/failed summary.
    """
    entries = validate_batch_entries(arguments.get("entries"), timezone=config.timezone)

    # One worker resolution for the whole batch (first network call —
    # happens only after every entry passed validation).
    worker = await client.find_worker_key(config.jira_user)

    results: list[BatchEntryResult] = []
    # Failure classification (R-2/F-5/SEC-2): keep the exception per failed
    # entry so the hint gate reads the STATUS, not the (locale-dependent)
    # error text, and ambiguous outcomes stay out of the retry advice.
    failures: dict[int, JiraTempoError] = {}
    for idx, entry in enumerate(entries, start=1):
        hours = format_seconds_to_human(entry.seconds)
        try:
            created = await client.create_worklog(
                issue_key=entry.issue_key,
                time_spent_seconds=entry.seconds,
                date_started=entry.date_started,
                comment=entry.comment,
                author_account_id=worker,
                attributes=entry.attributes,
            )
            wl_id = str(created.get("tempoWorklogId") or created.get("id") or "?")
            results.append(
                BatchEntryResult(
                    index=idx,
                    issue_key=entry.issue_key,
                    hours=hours,
                    date_started=entry.date_started,
                    ok=True,
                    worklog_id=wl_id,
                )
            )
            logger.info(
                "Batch create: recorded %s (%s on %s), worklog %s",
                entry.issue_key,
                hours,
                entry.date_started,
                wl_id,
            )
        except JiraTempoError as exc:
            # No retry — a POST retry could duplicate the hours. Report and
            # continue with the remaining entries (contract §3.3).
            reason = _user_friendly_error(exc)
            ambiguous = _failure_outcome_is_ambiguous(exc)
            if ambiguous:
                # SEC-2: a network error / 5xx says the REQUEST failed, not
                # the WRITE — the entry may already exist. Say so per row.
                reason += " — OUTCOME UNKNOWN (may already be written)"
            failures[idx] = exc
            results.append(
                BatchEntryResult(
                    index=idx,
                    issue_key=entry.issue_key,
                    hours=hours,
                    date_started=entry.date_started,
                    ok=False,
                    error=reason,
                )
            )
            logger.warning(
                "Batch create: FAILED %s (%s on %s): %s",
                entry.issue_key,
                hours,
                entry.date_started,
                reason,
            )
    text = render_batch_results(results)
    if not failures:
        return text
    # Required-attribute hint (issue #56, batch edition). R-2/F-5: gated on
    # STRUCTURE — at least one captured 400 with an attribute-shaped error
    # body — never on a "required" substring (the instance's messages are
    # in the user's locale; #56's own repro is Russian), so an unrelated
    # failure whose text merely mentions "required" gets no bogus hint.
    # One attribute-definitions read at most (shared renderer, R-6/SEC-5).
    if any(_is_attribute_400(exc) for exc in failures.values()):
        attr_defs: list[dict[str, Any]] = []
        with contextlib.suppress(JiraTempoError):
            attr_defs = await client.get_work_attributes()
        required_attrs = [a for a in attr_defs if a.get("required")]
        hint_lines = _render_required_attr_hint(required_attrs)
        if not hint_lines:
            # Fallback mirroring the single path: union of the 400 bodies'
            # error maps, redacted.
            seen_errors: dict[str, str] = {}
            for failure in failures.values():
                if not _is_attribute_400(failure):
                    continue
                body = getattr(failure, "response_body", None)
                errors = body.get("errors") if isinstance(body, dict) else None
                if isinstance(errors, dict):
                    for k, v in errors.items():
                        seen_errors.setdefault(str(k), str(v))
            hint_lines = [_redact_body(f"  - {k}: {v}") for k, v in seen_errors.items()]
        if hint_lines:
            text += (
                "\n\nRequired Tempo work attributes — add them to the FAILED entries via "
                "the per-entry 'attributes' object (keys as listed, underscore form), "
                'e.g. attributes: {"_Attribute A_": "<value>"}:\n' + "\n".join(hint_lines)
            )
    # Retry guidance (SEC-2): the blanket "retry ONLY the failed entries"
    # advice is sound for deterministic 4xx rejections only — an ambiguous
    # (network / 5xx) entry must go through list_worklogs first, and its
    # presence never triggers the blanket sentence.
    ambiguous_idx = [i for i, exc in failures.items() if _failure_outcome_is_ambiguous(exc)]
    deterministic_idx = [i for i in failures if i not in set(ambiguous_idx)]
    if deterministic_idx:
        text += (
            "\nRetry ONLY the failed entries — the OK ones are already written "
            "(re-writing them would duplicate hours)."
        )
    if ambiguous_idx:
        listed = ", ".join(str(i) for i in sorted(ambiguous_idx))
        text += (
            f"\nEntries [{listed}] failed with a network or server error — their outcome is "
            "UNKNOWN: the write may already be applied. Verify with list_worklogs before "
            "retrying those entries (a blind retry could duplicate hours)."
        )
    return text


async def _handle_delete_worklog(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    # SEC-1: a destructive DELETE must not interpolate an unvalidated id.
    wl_id = validate_tempo_worklog_id(arguments["worklog_id"])
    await client.delete_worklog(wl_id)
    return f"Deleted worklog {wl_id}."


async def _handle_update_worklog(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    """Issue #56: partial correction of an existing Tempo worklog.

    Confirmation lives in the agent ritual (tool description + JTM_AGENT):
    the owner sees a before/after table BEFORE this handler runs. The server
    validates loudly (zero-duration, bad date, empty change set) and echoes
    exactly what changed.
    """
    wl_id = arguments["worklog_id"]
    if not isinstance(wl_id, str) or not wl_id.strip():
        raise ValueError("'worklog_id' must be a non-empty string.")
    # SEC-1: numeric-id gate AFTER the strip the handler already does.
    wl_id = validate_tempo_worklog_id(wl_id)

    seconds: int | None = None
    raw_time = arguments.get("time_spent")
    if raw_time is not None:
        if not isinstance(raw_time, str) or not raw_time.strip():
            raise ValueError("'time_spent' must be a non-empty duration string (e.g. '1h 30m').")
        seconds = parse_duration_to_seconds(raw_time)
        if seconds <= 0:
            raise ValueError(f"time_spent {raw_time!r} parses to {seconds}s — must be positive.")

    comment = arguments.get("comment")
    if comment is not None and not isinstance(comment, str):
        raise ValueError("'comment' must be a string.")

    date_started = arguments.get("date_started")
    if date_started is not None:
        if not isinstance(date_started, str) or not date_started.strip():
            raise ValueError("'date_started' must be a non-empty ISO string (YYYY-MM-DD).")
        date_started = date_started.strip()
        if "T" in date_started:
            date_started = _parse_iso_datetime(date_started).strftime("%Y-%m-%d")
        _validate_date(date_started, "date_started")

    # R-3: one attributes validator across the three write tools — the old
    # inline shape checks are the shared helper's, so {} , blank keys,
    # non-string values and control chars are rejected identically here,
    # in create_worklog and in create_worklogs.
    attributes = validate_worklog_attributes(arguments.get("attributes"))

    if seconds is None and comment is None and date_started is None and attributes is None:
        raise ValueError(
            "update_worklog needs at least one change: time_spent, comment, "
            "date_started or attributes."
        )

    # SEC-3: Tempo's PUT carries the whole `attributes` map and replace-vs-
    # merge is NOT guaranteed by the DC contract — a partial attribute update
    # on a required-attribute instance could wipe the other required values.
    # Merge defensively: read the stored worklog first, provided keys win
    # per key, the rest is preserved. Best-effort: if the pre-read fails we
    # send only the provided attributes (refusing every partial attribute
    # update would be worse) and the echo says so.
    send_attributes = attributes
    merge_note = ""
    if attributes is not None:
        try:
            current = await client.get_worklog(wl_id)
        except JiraTempoError:
            merge_note = (
                " (attribute merge skipped — the existing worklog could not be read; "
                "only the provided attributes were sent)"
            )
        else:
            send_attributes = {**_extract_worklog_attribute_map(current), **attributes}

    updated = await client.update_worklog(
        wl_id,
        time_spent_seconds=seconds,
        comment=comment,
        date_started=date_started,
        attributes=send_attributes,
    )
    changed: list[str] = []
    if seconds is not None:
        changed.append(f"time → {format_seconds_to_human(seconds)}")
    if comment is not None:
        changed.append("comment → (set)" if comment else "comment → (cleared)")
    if date_started is not None:
        changed.append(f"date → {date_started}")
    if attributes is not None:
        attr_keys = ", ".join(sorted(attributes))
        changed.append(f"attributes → {{{attr_keys}}}")
        preserved = sorted(set(send_attributes or {}) - set(attributes))
        if preserved:
            changed.append(f"(merged over stored — preserved: {', '.join(preserved)})")
    msg = f"Updated worklog {wl_id}: " + ", ".join(changed) + merge_note
    logger.info("Worklog %s updated: %s", wl_id, ", ".join(changed))
    if updated:
        msg += "\n---\nWorklog details:\n" + _format_worklog_details(updated)
    return msg


async def _handle_list_work_attributes(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    """Issue #56: expose the tempo work-attributes discovery endpoint."""
    attrs = await client.get_work_attributes()
    if not attrs:
        return (
            "No Tempo work attributes found — the endpoint is unavailable on this "
            "instance or none are configured. Worklogs here do not need an "
            "'attributes' value."
        )
    cap = 200
    lines = [f"Tempo work attributes ({len(attrs)}):"]
    for a in attrs[:cap]:
        req = "required" if a.get("required") else "optional"
        line = f"- {a.get('key', '?')} — {a.get('name', '?')} [{a.get('type', '?')}, {req}]"
        values = a.get("values") or []
        if values:
            line += f" values: [{_render_values_inline(values)}]"
        lines.append(line)
    if len(attrs) > cap:
        lines.append(f"... and {len(attrs) - cap} more (truncated at {cap}).")
    lines.append(
        "Pass the listed keys verbatim in create_worklog / create_worklogs / "
        "update_worklog 'attributes' (they already carry the internal "
        "underscore form)."
    )
    return "\n".join(lines)


async def _handle_list_field_options(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    """Issue #56: allowed values of a select-type field via create-meta."""
    field_id = validate_field_id(arguments.get("field_id"))
    project_key = validate_project_key(arguments.get("project_key"))
    issue_type = arguments.get("issue_type")
    if not isinstance(issue_type, str) or not issue_type.strip():
        raise ValueError("'issue_type' must be a non-empty string (e.g. 'Task').")
    issue_type = issue_type.strip()

    options = await client.get_field_options(field_id, project_key, issue_type)
    if not options:
        return (
            f"Field {field_id!r} exposes no option list for {project_key}/{issue_type}. "
            "Either it is not an option-bearing field (check its [type=...] line in "
            "list_jira_fields), or it is absent from that project's create screen for "
            "this issue type. Try another issue_type or list_issue_types first."
        )
    cap = 200
    lines = [f"Options for {field_id} ({project_key}/{issue_type}) — {len(options)} value(s):"]
    for opt in options[:cap]:
        id_part = f" (id={opt['id']})" if opt.get("id") else ""
        lines.append(f"- {opt['value']}{id_part}")
    if len(options) > cap:
        lines.append(f"... and {len(options) - cap} more (truncated at {cap}).")
    return "\n".join(lines)


async def _handle_list_projects(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    """Issue #56: project-key discovery (verify a key before create_issue/JQL)."""
    projects = await client.list_projects()
    if not projects:
        return "No projects are visible to this token owner."
    cap = 200
    projects_sorted = sorted(projects, key=lambda p: str(p.get("key", "")).lower())
    lines = [f"Jira projects ({len(projects_sorted)}):"]
    for p in projects_sorted[:cap]:
        ptype = f" ({p['projectTypeKey']})" if p.get("projectTypeKey") else ""
        lines.append(f"- {p.get('key', '?')}: {p.get('name', '?')}{ptype}")
    if len(projects_sorted) > cap:
        lines.append(f"... and {len(projects_sorted) - cap} more (truncated at {cap}).")
    return "\n".join(lines)


async def _handle_list_issue_types(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    """Issue #56: which issue types a project offers."""
    project_key = validate_project_key(arguments.get("project_key"))
    issue_types = await client.get_project_issue_types(project_key)
    if not issue_types:
        return (
            f"Project {project_key} exposes no issue types to this user "
            "(or the key is wrong — check list_projects)."
        )
    cap = 200
    lines = [f"Issue types for {project_key} ({len(issue_types)}):"]
    for it in issue_types[:cap]:
        id_part = f" (id={it['id']})" if it.get("id") else ""
        lines.append(f"- {it['name']}{id_part}")
    if len(issue_types) > cap:
        lines.append(f"... and {len(issue_types) - cap} more (truncated at {cap}).")
    return "\n".join(lines)


def _format_custom_field_value(value: Any) -> str | None:
    """Render one custom-field value for the get_issue 'Custom fields' section.

    Dicts unwrap to their ``value`` or ``name`` entry (the shapes Jira uses
    for select-type custom fields) and otherwise render as compact JSON;
    lists render as compact JSON; everything else renders via ``str()``.
    Returns ``None`` for empty values (``None`` / ``""`` / ``[]`` / ``{}``)
    so the caller can skip them — an empty custom field carries no signal.
    """
    if value is None:
        return None
    if isinstance(value, dict):
        if not value:
            return None
        inner = value.get("value")
        if inner is None:
            inner = value.get("name")
        if inner is not None:
            return str(inner)
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if isinstance(value, list):
        if not value:
            return None
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    text = str(value)
    return text or None


async def _handle_get_issue(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    key = _validate_issue_key(arguments["issue_key"])
    include_custom_fields = _strict_bool(arguments, "include_custom_fields", default=False)
    issue = await client.get_issue(key, include_custom_fields=include_custom_fields)
    fields = issue.get("fields", {})
    if not isinstance(fields, dict):
        fields = {}
    summary = fields.get("summary", "")
    status_obj = fields.get("status", {})
    status = status_obj.get("name", "") if isinstance(status_obj, dict) else ""
    project_obj = fields.get("project", {})
    project = project_obj.get("name", "") if isinstance(project_obj, dict) else ""
    priority_obj = fields.get("priority", {})
    priority = priority_obj.get("name", "") if isinstance(priority_obj, dict) else ""
    assignee_obj = fields.get("assignee", {})
    assignee = assignee_obj.get("displayName", "") if isinstance(assignee_obj, dict) else ""
    duedate = fields.get("duedate", "") or "—"
    issuetype_obj = fields.get("issuetype", {})
    issuetype = issuetype_obj.get("name", "") if isinstance(issuetype_obj, dict) else ""
    components_list = fields.get("components", [])
    if not isinstance(components_list, list):
        components_list = []
    components = ", ".join(
        c.get("name", "") for c in components_list if isinstance(c, dict) and c.get("name")
    )
    description = fields.get("description", "") or "—"
    lines = [f"{key}: {summary}"]
    lines.append(f"Status: {status}")
    lines.append(f"Project: {project}")
    lines.append(f"Priority: {priority or '—'}")
    lines.append(f"Assignee: {assignee or '—'}")
    lines.append(f"Due date: {duedate}")
    lines.append(f"Issue type: {issuetype or '—'}")
    # Issue #56: creation/update stamps are part of the compact contract —
    # style analysis needs to tell new work from recurring work.
    created_date = str(fields.get("created", ""))[:10]
    updated_date = str(fields.get("updated", ""))[:10]
    if created_date:
        lines.append(f"Created: {created_date}")
    if updated_date:
        lines.append(f"Updated: {updated_date}")
    lines.append(f"Components: {components or '—'}")
    lines.append(f"Description: {description}")
    # Original Estimate lives in the timetracking block — the compact field
    # list requests it since issue #56, so Estimate shows in both modes.
    timetracking = fields.get("timetracking")
    if isinstance(timetracking, dict) and timetracking.get("originalEstimate"):
        lines.append(f"Estimate: {timetracking['originalEstimate']}")
    if include_custom_fields:
        lines.append("Custom fields:")
        shown = 0
        for field_id in sorted(fields):
            if not str(field_id).startswith("customfield_"):
                continue
            rendered = _format_custom_field_value(fields[field_id])
            if rendered is None:
                continue
            lines.append(f"  {field_id}: {rendered}")
            shown += 1
        if shown == 0:
            lines.append("  (none)")
    return "\n".join(lines)


async def _handle_create_issue(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    project_key = arguments.get("project_key")
    if not isinstance(project_key, str) or not project_key.strip():
        raise ValueError("'project_key' must be a non-empty string.")
    summary = arguments.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        raise ValueError("'summary' must be a non-empty string.")
    description = arguments.get("description", "")
    if not isinstance(description, str):
        raise ValueError("'description' must be a string.")
    issuetype = arguments.get("issuetype", "Task")
    if not isinstance(issuetype, str) or not issuetype.strip():
        raise ValueError("'issuetype' must be a non-empty string.")
    parent_key = arguments.get("parent_key")
    if parent_key is not None:
        parent_key = _validate_issue_key(parent_key)
    estimate_hours = arguments.get("estimate_hours")
    validated_hours: float | None = None
    if estimate_hours is not None:
        # Shared validator (same contract as the client, one floor: >= 1
        # minute); ValueError surfaces as "Invalid input: …" instead of the
        # catch-all API-error text.
        validated_hours = validate_estimate_hours(estimate_hours)
    extra_fields = arguments.get("extra_fields")
    if extra_fields is not None and not isinstance(extra_fields, dict):
        raise ValueError("'extra_fields' must be an object (Jira field id -> value).")
    if isinstance(extra_fields, dict):
        # Pre-HTTP shape/identity validation as "Invalid input" — the client
        # re-validates (defense in depth), but a rejection must not be
        # classified as an API error and invite a retry of the same call.
        validate_extra_fields(extra_fields)
        for identity_key in IDENTITY_FIELD_KEYS:
            if identity_key in extra_fields:
                raise ValueError(
                    f"'extra_fields[{identity_key!r}]' overrides an identity field — "
                    "use the dedicated parameter instead."
                )

    result = await client.create_issue(
        project_key,
        summary,
        description=description,
        issuetype=issuetype,
        parent_key=parent_key,
        estimate_hours=estimate_hours,
        extra_fields=extra_fields,
    )
    parent_note = f" (parent {parent_key})" if parent_key else ""
    estimate_note = ""
    if validated_hours is not None:
        estimate_note = f" Estimate: {format_estimate_hours(validated_hours)}."
    return (
        f"Created {issuetype} {result.get('key', '?')} in {project_key.strip()}{parent_note}."
        f"{estimate_note}\n"
        f"Issue ID: {result.get('id', '?')}"
    )


async def _handle_create_issue_link(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    """Create a typed link between two existing issues (Scenario 7 writes).

    Direction contract (mirrors the tool schema): for 'Blocks' the OUTWARD
    key is the blocking side and the INWARD key is the blocked side.
    """
    link_type = arguments.get("link_type", "Blocks")
    if not isinstance(link_type, str) or not link_type.strip():
        raise ValueError("'link_type' must be a non-empty string.")
    inward_raw = arguments.get("inward_issue_key")
    if not isinstance(inward_raw, str) or not inward_raw.strip():
        raise ValueError("'inward_issue_key' must be a non-empty string.")
    outward_raw = arguments.get("outward_issue_key")
    if not isinstance(outward_raw, str) or not outward_raw.strip():
        raise ValueError("'outward_issue_key' must be a non-empty string.")
    inward = _validate_issue_key(inward_raw.strip().upper())
    outward = _validate_issue_key(outward_raw.strip().upper())

    result = await client.create_issue_link(link_type.strip(), inward, outward)
    link_id = str(result.get("id", "") or "")
    if link_type.strip() == "Blocks":
        summary = f"{outward} blocks {inward}"
    else:
        summary = f"outward={outward}, inward={inward}"
    message = f"Created {link_type.strip()} link: {summary}."
    if link_id:
        message += f" Link id: {link_id}"
    return message


async def _handle_list_jira_fields(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    """Discovery surface for extra_fields keys (read-only)."""
    custom_only = _strict_bool(arguments, "custom_only", default=True)
    search = arguments.get("search")
    if search is not None and not isinstance(search, str):
        raise ValueError("'search' must be a string.")
    fields = await client.list_jira_fields(custom_only=custom_only, search=search)
    if not fields:
        if search:
            return (
                f"No fields match search='{search}' (custom_only={custom_only}). "
                "Widen the search needle or drop custom_only."
            )
        return "No Jira fields returned."
    fields_sorted = sorted(fields, key=lambda f: str(f.get("name", "")).lower())
    cap = 400
    lines = [f"Jira fields ({len(fields_sorted)}):"]
    for field in fields_sorted[:cap]:
        marker = "" if field.get("custom") else " [system]"
        # Issue #56: schema type surfaces here — option-bearing fields
        # (option / array of options) feed list_field_options.
        ftype = str(field.get("type", "")).strip()
        type_part = f" [type={ftype}]" if ftype else ""
        lines.append(f"- {field.get('id', '?')} — {field.get('name', '?')}{marker}{type_part}")
    if len(fields_sorted) > cap:
        lines.append(f"... and {len(fields_sorted) - cap} more (truncated at {cap} entries).")
    return "\n".join(lines)


async def _handle_add_issue_comment(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    key = _validate_issue_key(arguments["issue_key"])
    comment = arguments.get("comment")
    if not isinstance(comment, str) or not comment.strip():
        raise ValueError("'comment' must be a non-empty string.")

    result = await client.add_issue_comment(key, comment)
    return f"Added comment {result.get('id', '?')} to {key}."


# --- Issue workflow / edit tools (issues #63, #64) ---


# Cap for failure-echo lists (available/candidates) — the discovery render
# caps at 200 rows; error text stays readable at 20 (SEC-5/6 doctrine:
# bounded echo everywhere, the sibling precedent is _render_jira_error_body).
_ECHO_LIST_CAP = 20


def _echo_text(text: str, limit: int = 150) -> str:
    """Sanitize one text fragment for a single-line tool echo.

    THE single sanitizer of this module: flatten CR/LF (:func:`_single_line`
    — user or instance text must never forge extra report lines), mask
    token-shaped substrings (:func:`_redact_body` — BUG-pattern: response
    bodies and names are instance data) and hard-truncate to ``limit``
    characters (bounded echo). Every surface that repeats back instance or
    user text — transition names in success and error renders, comments,
    status names — goes through here; callers must not pre-redact.
    """
    return _redact_body(_single_line(text))[:limit]


def _capped_join(items: list[str], sep: str, cap: int = _ECHO_LIST_CAP) -> str:
    """Join echo items capped at ``cap`` with an explicit ``... and N more`` tail."""
    if len(items) > cap:
        return sep.join(items[:cap] + [f"... and {len(items) - cap} more (truncated at {cap})."])
    return sep.join(items)


def _render_jira_error_body(body: Any, cap: int = _ECHO_LIST_CAP) -> str | None:
    """Render a Jira 4xx ``errorMessages``/``errors`` payload as hint lines.

    BUG-PATTERN: :attr:`JiraTempoError.response_body` carries the RAW parsed
    JSON — an instance echo that may smuggle a token-shaped string. Every
    rendered line is truncated to 200 chars and masked through
    :func:`_redact_body` before it reaches the response (same contract as
    ``_render_required_attr_hint``; the 200-char cut mirrors the client's
    own error-body truncation), and each section is capped at ``cap``
    entries (SEC-5/6 — no unbounded echo). Returns ``None`` when the body
    carries no renderable Jira error shape; the caller then re-raises the
    original error instead of inventing a hollow render.
    """
    if not isinstance(body, dict):
        return None
    lines: list[str] = []
    messages = body.get("errorMessages")
    if isinstance(messages, list):
        texts = [m for m in messages[:cap] if isinstance(m, str) and m.strip()]
        lines.extend(f"- {m}" for m in texts)
    errors = body.get("errors")
    if isinstance(errors, dict) and errors:
        items = list(errors.items())[:cap]
        lines.extend(f"- {k}: {v}" for k, v in items)
        if len(errors) > cap:
            lines.append(f"... and {len(errors) - cap} more (truncated at {cap}).")
    if not lines:
        return None
    return "\n".join(_redact_body(line[:200]) for line in lines)


def _as_dict(value: Any) -> dict[str, Any]:
    """A Jira JSON object member or ``{}`` — shape-tolerant unwrap.

    Instance payloads ship optional nested objects (``to``, ``category``,
    ``status`` …) that may be absent, ``null`` or of the wrong type; every
    echo surface needs the same defensive read. Guard form rather than an
    inline ternary so type narrowing survives (the ternary on a ``.get()``
    result re-widens to ``None`` for mypy).
    """
    return value if isinstance(value, dict) else {}


def _render_transition_line(t: dict[str, Any]) -> str:
    """One transition as ``id=N — <name> → <to status> [<category>]``.

    Shape-tolerant: a missing ``to`` block or category renders ``?`` rather
    than raising on malformed instance data. SANITIZED HERE (P1-1): every
    field fragment goes through :func:`_echo_text` (redact + flatten + cap)
    in this single renderer — callers must not pre-redact and must use this
    function (or :func:`_echo_text` directly) for ANY echo of transition
    instance data, so no surface can forget the mask.
    """
    to_obj = _as_dict(t.get("to"))
    category = _as_dict(to_obj.get("category"))
    cat_name = str(category.get("name") or category.get("key") or "?")
    return (
        f"id={_echo_text(str(t.get('id', '?')))} — {_echo_text(str(t.get('name', '?')))}"
        f" → {_echo_text(str(to_obj.get('name', '?')))} [{_echo_text(cat_name)}]"
    )


async def _handle_list_issue_transitions(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    """Issue #63: which workflow transitions the issue currently offers."""
    key = _validate_issue_key(arguments["issue_key"])
    transitions = await client.list_issue_transitions(key)
    if not transitions:
        return (
            f"No transitions are available for {key} from its current status — "
            "the issue is already in a final status, or the workflow has no "
            "exit visible to this user."
        )
    cap = 200
    lines = [f"Transitions for {key} ({len(transitions)}):"]
    for t in transitions[:cap]:
        lines.append(f"- {_render_transition_line(t)}")
    if len(transitions) > cap:
        lines.append(f"... and {len(transitions) - cap} more (truncated at {cap}).")
    lines.append(
        "Execute one with transition_issue(issue_key, transition_id=<id> or "
        "status_name=<target>); add 'fields' when the transition carries a "
        "screen (e.g. resolution for a dated close)."
    )
    return "\n".join(lines)


async def _handle_transition_issue(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    """Issue #63: execute a workflow transition (owner-confirmed write).

    Resolution contract: ``transition_id`` is the exact path and wins when
    both selectors are given. ``status_name`` resolves against the issue's
    DISCOVERED transitions (a GET first — the same list the caller sees via
    list_issue_transitions): case-insensitive match on the transition name
    OR the target status name; zero matches fail loudly with the available
    list, more than one fail loudly with the candidate ids. Both failure
    texts are client-side ``ValueError``s ("Invalid input:"), never API
    errors — a failed resolution performs no write.
    """
    key = _validate_issue_key(arguments["issue_key"])
    transition_id = arguments.get("transition_id")
    status_name = arguments.get("status_name")
    comment = arguments.get("comment")
    fields = arguments.get("fields")
    if transition_id is not None and not isinstance(transition_id, str):
        raise ValueError(
            "'transition_id' must be a string (discover ids with list_issue_transitions)."
        )
    if status_name is not None and (not isinstance(status_name, str) or not status_name.strip()):
        raise ValueError("'status_name' must be a non-empty string when provided.")
    if comment is not None and not isinstance(comment, str):
        raise ValueError("'comment' must be a string.")
    if fields is not None and (not isinstance(fields, dict) or not fields):
        raise ValueError("'fields' must be a non-empty object (transition screen fields).")
    if isinstance(fields, dict):
        # Pre-HTTP shape validation as "Invalid input" — same contract as
        # create_issue extra_fields; the client re-validates (defense in depth).
        validate_extra_fields(fields)

    tid = ""
    resolved = ""
    if transition_id is not None and transition_id.strip():
        tid = transition_id.strip()
    else:
        if transition_id is not None:
            raise ValueError("'transition_id' must be a non-empty string.")
        if not isinstance(status_name, str) or not status_name.strip():
            raise ValueError(
                "Provide 'transition_id' or 'status_name' — discover the issue's "
                "options with list_issue_transitions first."
            )
        transitions = await client.list_issue_transitions(key)
        needle = status_name.strip().casefold()

        def _matchable_names(t: dict[str, Any]) -> tuple[str, str, str]:
            to_obj = _as_dict(t.get("to"))
            return (
                str(t.get("name", "")),
                str(to_obj.get("name", "")),
                str(t.get("id", "")).strip(),
            )

        matches = []
        for t in transitions:
            name, to_name, _ = _matchable_names(t)
            if needle in (name.casefold(), to_name.casefold()):
                matches.append(t)
        if not matches:
            available = _capped_join(sorted(_render_transition_line(t) for t in transitions), ", ")
            raise ValueError(
                f"No transition for {key} matches status_name '{_echo_text(status_name)}'. "
                f"Available: {available or '(none)'} — see list_issue_transitions."
            )
        if len(matches) > 1:
            candidates = _capped_join([_render_transition_line(t) for t in matches], "; ")
            raise ValueError(
                f"status_name '{_echo_text(status_name)}' matches {len(matches)} transitions "
                f"for {key}: {candidates}. Re-run with the chosen transition_id."
            )
        chosen = matches[0]
        name, to_name, chosen_id = _matchable_names(chosen)
        if not chosen_id:
            raise ValueError(
                f"The transition '{_echo_text(name)}' matched for {key} but carries no id — "
                "cannot execute; re-check list_issue_transitions output."
            )
        tid = chosen_id
        # P3-N1: the id is an instance field like the names — it echoes
        # through the same sanitizer (the wire payload above keeps the raw value).
        resolved = f": {_echo_text(name)} → {_echo_text(to_name)} (id={_echo_text(tid)})"

    try:
        await client.transition_issue(key, tid, fields=fields)
    except JiraTempoError as exc:
        status = getattr(exc, "status_code", None)
        if status is not None and 400 <= status < 500:
            rendered = _render_jira_error_body(getattr(exc, "response_body", None))
            if rendered:
                return (
                    f"Transition rejected for {key} (HTTP {status}) — Jira says:\n"
                    f"{rendered}\n"
                    "If the transition carries a screen, pass its fields via "
                    "'fields' (e.g. resolution/resolutiondate for a close)."
                )
        raise
    # P3-N2: the direct-path tid is caller-provided free text (any shape the
    # schema's string allows) — the echo is flattened, masked and capped.
    msg = f"Transitioned {key}{resolved or f' (transition {_echo_text(tid)})'}."
    if fields:
        msg += f" Screen fields: {', '.join(sorted(fields))}."
    # Review P2-3: the transition comment is NOT shipped in the POST body —
    # the unverified Jira DC update.comment shape stays unused, and the
    # success echo never claims a comment the API did not confirm. The
    # proven add_issue_comment call is CHAINED after the 204; a comment
    # failure does not roll back or mask the successful transition — the
    # response names it honestly instead.
    if comment and comment.strip():
        try:
            await client.add_issue_comment(key, comment)
            msg += f" Comment attached: {_echo_text(comment.strip())}"
        except JiraTempoError as cexc:
            msg += (
                f"\nComment NOT attached (the transition itself succeeded): {_echo_text(str(cexc))}"
            )
    # UX-10 pattern (update_worklog): echo the post-write status for proof.
    # A failed read-back does not undo the successful write — suppress.
    with contextlib.suppress(JiraTempoError):
        issue = await client.get_issue(key)
        issue_fields = _as_dict(issue.get("fields"))
        status_obj = _as_dict(issue_fields.get("status"))
        new_status = str(status_obj.get("name", ""))
        if new_status:
            msg += f"\nStatus now: {_echo_text(new_status)}"
    return msg


async def _handle_update_issue(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    """Issue #64: edit an existing issue's fields (owner-confirmed write).

    Validation mirrors the create_issue extra_fields contract: shape via
    :func:`validate_extra_fields`, identity keys rejected, empty mapping
    rejected — all client-side ``ValueError``s so a rejection reads
    "Invalid input:" and never looks like a retryable API error.
    """
    key = _validate_issue_key(arguments["issue_key"])
    fields = arguments.get("fields")
    if not isinstance(fields, dict) or not fields:
        raise ValueError(
            "'fields' must be a non-empty object (Jira field id -> new value, "
            "e.g. {'duedate': '2027-01-15'})."
        )
    validate_extra_fields(fields)
    for identity_key in IDENTITY_FIELD_KEYS:
        if identity_key in fields:
            raise ValueError(
                f"'fields[{identity_key!r}]' overrides an identity field — an "
                f"issue's {identity_key} cannot be changed by editing."
            )
    try:
        await client.update_issue(key, fields)
    except JiraTempoError as exc:
        status = getattr(exc, "status_code", None)
        if status is not None and 400 <= status < 500:
            rendered = _render_jira_error_body(getattr(exc, "response_body", None))
            if rendered:
                return (
                    f"Update rejected for {key} (HTTP {status}) — Jira says:\n{rendered}\n"
                    "Workflow fields (status/resolution) are NOT edited here — "
                    "use transition_issue."
                )
        raise
    msg = f"Updated {key}: {', '.join(sorted(fields))}."
    workflow_keys = sorted(k for k in fields if k in ("resolution", "resolutiondate", "status"))
    if workflow_keys:
        joined = ", ".join(f"'{k}'" for k in workflow_keys)
        msg += (
            f" Note: {joined} {'is' if len(workflow_keys) == 1 else 'are'} workflow "
            "field(s) — Jira sets them through the transition screen; use transition_issue."
        )
    return msg


async def _handle_list_issue_templates(
    arguments: dict[str, Any], config: Config, _client: JiraTempoClient
) -> str:
    # _client is intentionally unused: listing templates never calls Jira.
    # The dispatch table passes it positionally, so the parameter must stay.
    registry = build_task_template_registry(config.task_template_dir)
    if not registry:
        return "No task templates available."
    lines = [f"Task templates ({len(registry)}):"]
    for name in sorted(registry):
        tpl = registry[name]
        title = tpl.title
        lines.append(
            f"- {name}: title={title!r}, children={len(tpl.tasks)}, "
            f"parent_issuetype={tpl.parent_issuetype}, child_issuetype={tpl.child_issuetype}"
        )
    return "\n".join(lines)


def _select_task_template(name: str, config: Config) -> TaskTemplate:
    """Resolve a task template by name from the registry.

    Raises ``ValueError`` listing the available names when not found —
    mirrors the report-template handler's error shape.
    """
    registry = build_task_template_registry(config.task_template_dir)
    tpl = registry.get(name)
    if tpl is None:
        available = ", ".join(sorted(registry)) or "(none)"
        raise ValueError(
            f"Unknown task template {name!r}. Available: {available}. "
            "Use list_issue_templates to see the current list."
        )
    return tpl


async def _handle_create_issue_from_template(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    template_name = arguments.get("template")
    if not isinstance(template_name, str) or not template_name.strip():
        raise ValueError("'template' must be a non-empty string.")
    project_key = arguments.get("project_key")
    if not isinstance(project_key, str) or not project_key.strip():
        raise ValueError("'project_key' must be a non-empty string.")
    summary = arguments.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        raise ValueError("'summary' must be a non-empty string.")
    user_description = arguments.get("description", "")
    if not isinstance(user_description, str):
        raise ValueError("'description' must be a string.")

    parent_key_arg = arguments.get("parent_key")
    if parent_key_arg is not None and (
        not isinstance(parent_key_arg, str) or not parent_key_arg.strip()
    ):
        raise ValueError("'parent_key' must be a non-empty string when provided.")
    existing_parent_key = (
        _validate_issue_key(parent_key_arg.strip().upper()) if parent_key_arg else ""
    )
    link_children = _strict_bool(arguments, "link_children", default=True)
    extra_fields_arg = arguments.get("extra_fields")
    if extra_fields_arg is not None and not isinstance(extra_fields_arg, dict):
        raise ValueError("'extra_fields' must be an object (Jira field id -> value).")
    if isinstance(extra_fields_arg, dict):
        # Pre-HTTP shape/identity validation as "Invalid input" — same
        # contract as _handle_create_issue. Without it an invalid mapping
        # surfaced as the first child's failure classified "API error",
        # inviting a retry of a call that can never succeed.
        validate_extra_fields(extra_fields_arg)
        for identity_key in IDENTITY_FIELD_KEYS:
            if identity_key in extra_fields_arg:
                raise ValueError(
                    f"'extra_fields[{identity_key!r}]' overrides an identity field — "
                    "use the tool parameters / template settings instead."
                )

    template = _select_task_template(template_name.strip(), config)
    context = render_context(
        summary.strip(),
        project_key.strip().upper(),
        user_description=user_description,
    )
    rendered = template.render(context)

    # extra_fields merge LAST-WINS over the template's own fields — for the
    # parent AND every child (the same override mapping for all).
    merged_extra = extra_fields_arg or {}
    parent_fields: dict[str, Any] = {**rendered.parent_fields, **merged_extra}
    attach_mode = bool(existing_parent_key)

    if existing_parent_key:
        # Attach mode: the parent already exists and is NOT created — every
        # child anchors to the given key. Parent-side fields (template
        # `fields` and extra_fields) cannot reach the parent (no update
        # tool): they are MERGED onto every child (child fields and
        # extra_fields win on conflict), and the report says so whenever
        # such fields are present, so nobody assumes the parent got them.
        parent_key = existing_parent_key
        lines = [f"Attaching children to existing parent {parent_key}."]
        if rendered.parent_fields or merged_extra:
            lines.append(
                "(attach mode: parent-side fields applied to children only — "
                "the parent already exists and is not updated)"
            )
    else:
        # Create the parent first; a parent failure aborts the whole call.
        parent = await client.create_issue(
            project_key.strip().upper(),
            rendered.parent_summary,
            description=rendered.parent_description,
            issuetype=template.parent_issuetype,
            extra_fields=parent_fields or None,
        )
        # A parent response without an issue key counts as a parent failure:
        # without a key there is nothing to link children to — creating them
        # would silently orphan the whole subtree, so no child is attempted.
        parent_key = str(parent.get("key", ""))
        if not parent_key:
            # The parent may actually exist in Jira (2xx was returned) — surface
            # every handle the payload carries so the user can locate and clean
            # up the orphaned parent instead of guessing.
            evidence = []
            if parent.get("id"):
                evidence.append(f"id={parent['id']}")
            if parent.get("self"):
                evidence.append(f"self={parent['self']}")
            evidence_str = f" ({', '.join(evidence)})" if evidence else ""
            raise JiraTempoError(
                "Jira did not return an issue key for the created parent "
                f"({template.parent_issuetype} {rendered.parent_summary!r}){evidence_str} "
                "— aborting; no children were created. The parent may already "
                "exist in Jira — check and delete it manually if unwanted."
            )
        lines = [f"Created parent {template.parent_issuetype} {parent_key}."]

    # Children are created sequentially in template order. On the first
    # failure: stop, report what was created so far — no rollback, no retry.
    # A failed child->parent LINK is deliberately NOT a child failure: it is
    # reported inline ('! link failed') and child creation continues, so a
    # misconfigured link type cannot leave the tree half-created.
    created: list[tuple[str, str, str, float | None, str | None]] = []
    failed: dict[str, str] = {}
    for child in rendered.children:
        if attach_mode:
            # Attach mode: merge order parent → child → extra (last-wins).
            # The template parent fields reach the children too (the parent
            # itself is never created/updated). parent_fields carries
            # extra_fields BENEATH child.fields, so the trailing merged_extra
            # layer is NOT redundant — it re-asserts the ratified order
            # extra > child > parent on a key conflict.
            merged_child_fields = {**parent_fields, **child.fields, **merged_extra}
        else:
            # Create mode: parent fields stay ON the parent — children carry
            # only their own template fields plus extra_fields (extra wins
            # over child; no parent-side inheritance).
            merged_child_fields = {**child.fields, **merged_extra}
        try:
            child_created = await client.create_issue(
                project_key.strip().upper(),
                child.summary,
                description=child.description,
                issuetype=template.child_issuetype,
                parent_key=parent_key,
                estimate_hours=child.estimate_hours,
                extra_fields=merged_child_fields or None,
            )
            child_key = str(child_created.get("key", ""))
            child_id = str(child_created.get("id", ""))
        # Client errors (JiraTempoError — HTTP failures) and template errors
        # (ValueError/yaml.YAMLError — defensive; rendering happened earlier)
        # both count as a child failure: stop, report created-so-far, no rollback.
        except (*TEMPLATE_ERRORS, JiraTempoError) as exc:
            failed[child.summary] = _user_friendly_error(exc)
            break
        # A child created WITHOUT a key cannot be linked (no outward handle):
        # linking would either crash or link the wrong issue — skip it and
        # report the evidence Jira did return, so the child is locatable.
        link_error: str | None = None
        if not child_key:
            created.append((child_key, child_id, child.summary, child.estimate_hours, None))
            continue
        if link_children and template.child_link_type:
            try:
                # 'Blocks' direction: child (outward) blocks parent (inward).
                await client.create_issue_link(
                    template.child_link_type,
                    parent_key,
                    child_key,
                )
            except JiraTempoError as exc:
                link_error = _user_friendly_error(exc)
        created.append((child_key, child_id, child.summary, child.estimate_hours, link_error))

    lines.append(f"Created children ({len(created)}/{len(rendered.children)}):")
    for child_key, child_id, child_summary, estimate, link_error in created:
        # key/id come straight from the (potentially hostile) Jira response —
        # same report-line forgery class as summaries; neutralize CR/LF too.
        safe_key = _single_line(child_key)
        safe_id = _single_line(child_id)
        if not child_key:
            lines.append(
                f"  + ? «{_single_line(child_summary)}» (created, key missing "
                f"(id={safe_id or 'unknown'}) — not linked)"
            )
        elif estimate is not None:
            lines.append(f"  + {safe_key} ({format_estimate_hours(float(estimate))}, created)")
        else:
            lines.append(f"  + {safe_key} (created)")
        if link_error is not None:
            lines.append(f"  ! link failed: {_single_line(link_error)}")
    if failed:
        for child_summary, reason in failed.items():
            lines.append(f"  x {_single_line(child_summary)} (failed: {_single_line(reason)})")
        lines.append(
            "Creation stopped at the first failure — earlier children were "
            "created and are NOT rolled back."
        )
    elif any(link_error is not None for _key, _id, _s, _est, link_error in created):
        lines.append(
            "All children created, but some links failed — see '! link failed' "
            "lines above; child creation was not stopped."
        )
    else:
        lines.append("All children created successfully.")
    return "\n".join(lines)


async def _handle_list_favorites(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    try:
        favs = await client.list_favorite_issues()
    except FavoritesEndpointUnavailableError:
        return (
            "Favorite issues endpoint unavailable on this Jira installation. No favorites returned."
        )
    if not favs:
        return "No favorite issues found."
    lines = [f"- {f['key']}: {f['summary']}" for f in favs]
    return f"Favorite issues ({len(favs)}):\n" + "\n".join(lines)


async def _handle_generate_report(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    _reject_unknown_keys(
        arguments,
        ("target_date", "output_dir", "template", "format", "username", "include_dropped"),
    )
    target = None
    if td := arguments.get("target_date"):
        # m8: validate date format with helpful error.
        target = _validate_date(td, "target_date")
    out_dir = None
    if raw_dir := arguments.get("output_dir"):
        out_dir = _validate_output_dir(raw_dir, config)

    # Template resolution (v0.2.0).
    registry = build_registry(config)
    template_name = arguments.get("template")
    template = None
    if template_name:
        template = registry.get(template_name)
        if template is None:
            raise ValueError(
                f"Unknown template {template_name!r}. "
                f"Available: {', '.join(registry.names()) or '(none)'}."
            )
    else:
        template = resolve_template(config, registry)

    # UX-7: optional username override.
    username = arguments.get("username")
    if username is not None and (not isinstance(username, str) or not username.strip()):
        raise ValueError("'username' must be a non-empty string.")

    fmt = arguments.get("format", "txt")
    include_dropped = _strict_bool(arguments, "include_dropped", default=False)
    dropped: list[str] = []
    path = await generate_weekly_report(
        client,
        config,
        target_date=target,
        output_dir=out_dir,
        template=template,
        registry=registry,
        fmt=fmt,
        username=username,
        include_dropped=include_dropped,
        dropped_out=dropped if include_dropped else None,
    )
    response = f"Weekly report generated: {path}\nReports directory: {Path(path).parent}"
    if include_dropped:
        response += _format_dropped_section(dropped, fmt)
    return response


async def _handle_generate_team_report(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    _reject_unknown_keys(
        arguments,
        (
            "users",
            "date_from",
            "date_to",
            "section_map",
            "template",
            "output_dir",
            "format",
            "include_dropped",
        ),
    )
    users = arguments.get("users")
    if not isinstance(users, list) or not users:
        users = config.team_users_resolved
        if not users:
            raise ValueError(
                "'users' must be a non-empty list of Jira usernames, or set "
                "REPORT_TEAM_USERS env var."
            )
    users = [str(u) for u in users]

    date_from = arguments.get("date_from")
    date_to = arguments.get("date_to")
    if date_from:
        _validate_date(date_from, "date_from")
    if date_to:
        _validate_date(date_to, "date_to")

    section_map = arguments.get("section_map")
    if section_map is not None and not isinstance(section_map, dict):
        raise ValueError("section_map must be an object (issue key -> section title).")

    out_dir = None
    if raw_dir := arguments.get("output_dir"):
        out_dir = _validate_output_dir(raw_dir, config, team=True)

    registry = build_registry(config)
    template_name = arguments.get("template", "team_report")
    template = registry.get(template_name)
    if template is None:
        raise ValueError(
            f"Unknown template {template_name!r}. "
            f"Available: {', '.join(registry.names()) or '(none)'}."
        )

    fmt = arguments.get("format", "txt")
    include_dropped = _strict_bool(arguments, "include_dropped", default=False)
    result = await generate_team_report(
        client,
        config,
        users,
        date_from=date_from,
        date_to=date_to,
        section_map=section_map,
        template=template,
        registry=registry,
        output_dir=out_dir,
        fmt=fmt,
        include_dropped=include_dropped,
    )
    response = f"{result.summary}\nReports directory: {result.file_path.parent}"
    if include_dropped:
        response += _format_dropped_section(result.dropped_lines, fmt)
    return response


async def _handle_list_report_templates(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    registry = build_registry(config)
    templates = registry.all()
    if not templates:
        return "No report templates available."
    lines = [f"Report templates ({len(templates)}):"]
    for tpl in templates:
        # Provenance metadata: builtin vs custom, Jinja2 vs Python.
        # getattr fallback guards user-supplied TEMPLATE objects that may
        # not set kind/engine (the loader adapters always do).
        kind = getattr(tpl, "kind", "custom")
        engine = getattr(tpl, "engine", "unknown")
        lines.append(f"- {tpl.name} ({kind}, {engine}): {tpl.description}")
    return "\n".join(lines)


# --- Preview tool: sample data (mock worklogs, no Jira/Tempo calls) ---

# A fixed preview week so rendered output is deterministic across runs
# and timezones (the week does not depend on "today").
_PREVIEW_MONDAY = date(2026, 6, 15)
_PREVIEW_FRIDAY = date(2026, 6, 19)

# Mock worker key shared by every sample worklog.
_PREVIEW_WORKER = "preview-user"

# Issue titles for the default/minimal profiles. Keys that map to a
# section in REPORT_SECTION_MAP are intentionally absent here so the
# template's "unknown title -> key" fallback path is exercised too.
_PREVIEW_ISSUE_TITLES: dict[str, str] = {
    "DEVOPS-101": "Refactor Helm release workflow",
    "DEVOPS-102": "Migrate Valkey chart to v0.9",
    "DEVOPS-103": "Fix flaky integration test suite",
    "OPS-200": "On-call rotation handover",
}


def _make_sample_worklog(
    key: str | None,
    seconds: int,
    day: int,
    comment: str = "",
) -> dict[str, Any]:
    """Build a single mock Tempo worklog on the preview week.

    ``day`` is the day-of-month within June 2026 (15..19 = Mon..Fri).
    ``key`` is the issue key, or ``None`` for a worklog with no linked
    issue (exercises the no-task path where ``extract_issue_key_or_none``
    returns ``None`` and templates skip the worklog).
    """
    wl: dict[str, Any] = {
        "issueKey": key,
        "timeSpentSeconds": seconds,
        "startDate": f"2026-06-{day:02d}",
        "started": f"2026-06-{day:02d} 10:00:00.000",
        "authorAccountId": _PREVIEW_WORKER,
    }
    if comment:
        wl["comment"] = comment
    return wl


def _sample_worklogs(profile: str) -> list[dict[str, Any]]:
    """Return mock Tempo worklogs for a preview-data profile.

    Profiles:
      * ``default`` — realistic week: 4 issues across Mon..Fri, varied
        durations, plus one no-task (standup) worklog with ``issueKey=None``
        that exercises the no-task fallback path.
      * ``minimal`` — a single 1h worklog.
      * ``empty`` — no worklogs (exercises empty-state rendering).
    """
    if profile == "empty":
        return []
    if profile == "minimal":
        return [
            _make_sample_worklog("DEVOPS-101", 3600, 15, "Kicked off the refactor."),
        ]
    # default — realistic multi-issue week.
    return [
        _make_sample_worklog("DEVOPS-101", 7200, 15, "Refactor Helm release workflow."),
        _make_sample_worklog("DEVOPS-101", 5400, 16, "Refactor Helm release workflow."),
        _make_sample_worklog("DEVOPS-102", 9000, 16, "Migrate Valkey chart to v0.9."),
        _make_sample_worklog("DEVOPS-103", 3600, 17, "Fix flaky integration test suite."),
        _make_sample_worklog("DEVOPS-103", 2700, 18, "Fix flaky integration test suite."),
        _make_sample_worklog("OPS-200", 1800, 15, "On-call rotation handover."),
        # No-task worklog (standup): issueKey=None exercises the no-task
        # fallback path — extract_issue_key_or_none returns None and
        # templates skip this worklog rather than crashing or inventing a
        # section.
        _make_sample_worklog(None, 1800, 16, "Daily standup."),
    ]


async def _handle_preview_report_template(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    # The client is unused in mock mode (preview never called Jira/Tempo
    # before B3) and used read-only in live mode. The dispatch table in
    # _TOOL_HANDLERS passes it positionally.
    _reject_unknown_keys(arguments, ("template_name", "sample_data", "live", "target_date"))
    template_name = arguments.get("template_name")
    if not isinstance(template_name, str) or not template_name.strip():
        raise ValueError("'template_name' must be a non-empty string.")

    profile = arguments.get("sample_data", "default")
    if profile not in ("default", "minimal", "empty"):
        raise ValueError(f"'sample_data' must be one of default, minimal, empty — got {profile!r}.")

    live = _strict_bool(arguments, "live", default=False)

    registry = build_registry(config)
    template = registry.get(template_name)
    if template is None:
        raise ValueError(
            f"Unknown template {template_name!r}. "
            f"Available: {', '.join(registry.names()) or '(none)'}."
        )

    if live:
        # B3 live preview: render the REAL worklogs of the target week,
        # reusing the exact fetch context of generate_weekly_report.
        if td := arguments.get("target_date"):
            target = _validate_date(td, "target_date")
        else:
            target = datetime.now(pytz.timezone(config.timezone)).date()
        started = time.monotonic()
        ctx = await fetch_week_context(client, config, target=target)
        author = config.report_author_header
        rendered = template.render(
            ctx.worklogs,
            config,
            monday=ctx.monday,
            friday=ctx.friday,
            issue_titles=ctx.issue_titles,
            author=author,
            # team_report consumes per-user groupings; default /
            # weekly_summary accept **kwargs and ignore these keys.
            per_user_worklogs={ctx.worker_key: ctx.worklogs},
            users=[(ctx.worker_key, author)],
        )
        duration_ms = int((time.monotonic() - started) * 1000)
        # Metadata only — the render body NEVER reaches the log (red line,
        # ArchComm contract §2 item 9).
        logger.info(
            "Preview live render: template=%s worklogs=%d duration_ms=%d",
            template.name,
            len(ctx.worklogs),
            duration_ms,
        )
        return rendered or "(template rendered an empty string for the live week)"

    worklogs = _sample_worklogs(profile)
    rendered = template.render(
        worklogs,
        config,
        monday=_PREVIEW_MONDAY,
        friday=_PREVIEW_FRIDAY,
        issue_titles=dict(_PREVIEW_ISSUE_TITLES),
        author=config.report_author_header,
        # team_report consumes per-user groupings (per_user_worklogs +
        # users) instead of the flat worklogs list. default / weekly_summary
        # accept **kwargs and ignore these keys, so passing them is safe for
        # every builtin template and makes the team_report preview meaningful.
        per_user_worklogs={_PREVIEW_WORKER: worklogs},
        users=[(_PREVIEW_WORKER, "Preview User")],
    )
    # Guarantee a non-empty string even for empty-state templates that
    # render to "" (rare, but keeps the tool contract honest).
    return rendered or "(template rendered an empty string for this profile)"


async def _handle_search_users(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    query = arguments.get("query")
    if not isinstance(query, str) or not query.strip():
        raise ValueError("'query' must be a non-empty string.")
    max_results = arguments.get("max_results", 10)
    if not isinstance(max_results, int) or max_results < 1:
        raise ValueError("'max_results' must be a positive integer.")

    users = await client.search_users(query, max_results=max_results)
    if not users:
        return f"No users found for query {query!r}."

    lines = [f"Users matching {query!r} ({len(users)}):"]
    for u in users:
        active = "active" if u.get("active", True) else "inactive"
        lines.append(
            f"- {u['name']} ({u['key']}): {u['displayName']} <{u['emailAddress'] or '—'}> [{active}]"
        )
    return "\n".join(lines)


async def _handle_list_user_tasks(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    username = arguments.get("username")
    if not isinstance(username, str) or not username.strip():
        raise ValueError("'username' must be a non-empty string.")

    status_filter = arguments.get("status_filter")
    if status_filter is not None and (
        not isinstance(status_filter, list) or not all(isinstance(s, str) for s in status_filter)
    ):
        raise ValueError("'status_filter' must be a list of strings.")

    max_results = arguments.get("max_results", 100)
    if not isinstance(max_results, int) or max_results < 1:
        raise ValueError("'max_results' must be a positive integer.")

    tasks = await client.list_user_tasks(
        username, status_filter=status_filter, max_results=max_results
    )
    if not tasks:
        return f"No tasks found for user {username!r}."

    lines = [f"Tasks for {username} ({len(tasks)}):"]
    for t in tasks:
        due = t.get("duedate", "") or "—"
        priority = t.get("priority", "") or "—"
        comments = t.get("comment_count", 0)
        lines.append(
            f"- [{t['key']}] {t['summary']} | {t['status']} | priority={priority} | due={due} | comments={comments}"
        )
        # UX-3: show last 1-2 comments indented under the task.
        if comments > 0:
            task_comments = t.get("comments", [])
            if isinstance(task_comments, list):
                for c in task_comments[-2:]:
                    if not isinstance(c, dict):
                        continue
                    author = c.get("author", "?")
                    body = str(c.get("body", ""))
                    # Truncate to 150 chars.
                    if len(body) > 150:
                        body = body[:150] + "..."
                    lines.append(f"    💬 {author}: {body}")
    return "\n".join(lines)


async def _handle_list_issues_by_jql(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    jql = arguments.get("jql")
    if not isinstance(jql, str) or not jql.strip():
        raise ValueError("'jql' must be a non-empty string.")
    fields = arguments.get(
        "fields",
        "summary,status,priority,duedate,assignee,issuetype,project,created,updated",
    )
    if not isinstance(fields, str) or not fields.strip():
        raise ValueError("'fields' must be a non-empty string.")
    max_results = arguments.get("max_results", 50)
    if not isinstance(max_results, int) or max_results < 1:
        raise ValueError("'max_results' must be a positive integer.")
    include_description = _strict_bool(arguments, "include_description", default=False)

    issues = await client.search_issues(
        jql, fields=fields, max_results=max_results, include_description=include_description
    )
    if not issues:
        return f"No issues found for JQL: {jql}"

    def _hours(value: Any) -> str:
        return format_seconds_to_human(value) if isinstance(value, int) else "—"

    lines = [f"Issues matching JQL ({len(issues)}):"]
    for issue in issues:
        due = issue.get("duedate", "") or "—"
        priority = issue.get("priority", "") or "—"
        assignee = issue.get("assignee", "") or "—"
        row = (
            f"- [{issue['key']}] {issue['summary']} | {issue['status']} | "
            f"priority={priority} | due={due} | assignee={assignee}"
        )
        # Issue #56: created/updated and the time-tracking triple are always
        # fetched and rendered so "new work" vs "recurring work" is visible
        # without re-reading each issue.
        created = str(issue.get("created", ""))[:10]
        updated = str(issue.get("updated", ""))[:10]
        if created:
            row += f" | created={created}"
        if updated:
            row += f" | updated={updated}"
        spent = issue.get("timeSpentSeconds")
        estimate = issue.get("timeOriginalEstimateSeconds")
        if spent is not None or estimate is not None:
            row += f" | spent={_hours(spent)}/est={_hours(estimate)}"
            # QA-04: progressPercent was fetched and mapped but never shown.
            # Renders only as part of the spent/est pair (a lone pct without
            # the pair is not meaningful) and only for a real int in 0–100.
            pct = issue.get("progressPercent")
            if isinstance(pct, int) and not isinstance(pct, bool) and 0 <= pct <= 100:
                row += f" | pct={pct}%"
        lines.append(row)
        if include_description:
            description = str(issue.get("description", "") or "—")
            lines.append(f"    Description: {description}")
    return "\n".join(lines)


async def _handle_get_current_user(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    user = await client.get_myself()
    lines = ["Current user:"]
    lines.append(f"  Username: {user.get('name', '—')}")
    lines.append(f"  Display name: {user.get('displayName', '—')}")
    lines.append(f"  Email: {user.get('emailAddress', '—') or '—'}")
    lines.append(f"  Key: {user.get('key', '—')}")
    lines.append(f"  Active: {user.get('active', '—')}")
    return "\n".join(lines)


async def _handle_generate_tasks_report(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    _reject_unknown_keys(arguments, ("users", "active_only", "output_dir", "format"))
    users = arguments.get("users")
    if not isinstance(users, list) or not users:
        users = config.team_users_resolved
        if not users:
            raise ValueError(
                "'users' must be a non-empty list of Jira usernames, or set "
                "REPORT_TEAM_USERS env var."
            )
    users = [str(u) for u in users]

    active_only = _strict_bool(arguments, "active_only", default=False)

    out_dir = None
    if raw_dir := arguments.get("output_dir"):
        out_dir = _validate_output_dir(raw_dir, config)

    result = await generate_tasks_report(
        client,
        config,
        users,
        active_only=active_only,
        output_dir=out_dir,
        fmt=arguments.get("format", "md"),
    )
    return f"{result.summary}\nReports directory: {result.file_path.parent}"


async def _handle_health_check(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    """B6 diagnostics (ArchComm 2026-10-30, contract §2 item 2).

    Reports versions, configuration paths, and credential PRESENCE flags.
    Red line: neither this response nor any log line may contain a secret
    VALUE — only ``<VAR>: set`` style flags; API probe failures report the
    exception CLASS name only (error bodies can echo response payloads).
    """
    _reject_unknown_keys(arguments, ("probe_apis",))
    probe_apis = _strict_bool(arguments, "probe_apis", default=False)

    mcp_version = "unknown"
    with contextlib.suppress(importlib_metadata.PackageNotFoundError):
        mcp_version = importlib_metadata.version("mcp")

    lines: list[str] = [
        f"Health check — jira-tempo-mcp {__version__}",
        f"Python: {platform.python_version()}",
        f"MCP SDK: {mcp_version}",
        f"Config: loaded (timezone={config.timezone}, log_level={config.log_level})",
        # Presence flags — names only, never values (config fields are
        # validated non-empty at load, so a loaded Config implies set).
        "JIRA_BASE_URL: set",
        "JIRA_USER: set",
        "JIRA_PAT: set",
        (
            "TEMPO_API_TOKEN: set"
            if config.tempo_api_token
            else "TEMPO_API_TOKEN: not set (falls back to JIRA_PAT)"
        ),
        "Paths:",
        f"  report_output_dir: {config.report_output_dir or '(default ~/.mcp/jira-tempo-mcp/reports)'}",
        f"  team_output_dir: {config.team_output_dir or '(default: report_output_dir)'}",
        f"  template_dir: {config.template_dir_resolved}",
        f"  task_template_dir: {config.task_template_dir or '(builtin only)'}",
    ]

    if probe_apis:
        lines.append("API probes:")
        try:
            await client.get_myself()
            lines.append("  Jira (get_myself): ok")
        except JiraTempoError as exc:
            logger.warning("Health check: Jira probe failed (%s)", exc.__class__.__name__)
            lines.append(f"  Jira (get_myself): FAILED ({exc.__class__.__name__})")
        try:
            await client.find_worker_key(config.jira_user)
            lines.append("  Tempo (find_worker_key): ok")
        except JiraTempoError as exc:
            logger.warning("Health check: Tempo probe failed (%s)", exc.__class__.__name__)
            lines.append(f"  Tempo (find_worker_key): FAILED ({exc.__class__.__name__})")

    return "\n".join(lines)


async def _handle_week_status(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    """B2 read-only week status (ArchComm contract §2 item 1).

    Data window Mon–Sun (the render window is Mon–Fri; Sat/Sun entries get
    the «вне окна рендера» marker). Strictly read-only: worker-key
    resolution + one worklog search, nothing else.
    """
    _reject_unknown_keys(arguments, ("username", "target_date", "expected_hours"))

    username = arguments.get("username") or config.jira_user
    if not isinstance(username, str) or not username.strip():
        raise ValueError("'username' must be a non-empty string.")

    if td := arguments.get("target_date"):
        target = _validate_date(td, "target_date")
    else:
        target = datetime.now(pytz.timezone(config.timezone)).date()

    expected_hours = arguments.get("expected_hours", 40)
    if isinstance(expected_hours, bool) or not isinstance(expected_hours, (int, float)):
        raise ValueError("'expected_hours' must be a positive number of hours.")
    if expected_hours <= 0:
        raise ValueError("'expected_hours' must be a positive number of hours.")

    monday = target - timedelta(days=target.weekday())
    sunday = monday + timedelta(days=6)

    worker_key = await client.find_worker_key(username)
    worklogs = await client.search_worklogs(
        monday.isoformat(), sunday.isoformat(), worker_keys=[worker_key]
    )
    return week_status_text(
        worklogs, target=target, username=username, expected_hours=expected_hours
    )


async def _handle_report_gaps(
    arguments: dict[str, Any], config: Config, client: JiraTempoClient
) -> str:
    """P8: report gap finder — strictly READ-ONLY.

    Weeks (ISO, Mon–Fri render window / Mon–Sun data window) starting at
    ``since`` (default: January 1st of the current year; look-back capped
    at 26 weeks — older values are clamped and the clamp is disclosed) in
    which the user tracked hours > 0 are checked against weekly report
    files (recursive ``*_<monday>_<friday>.*`` glob) under the report
    output root (same root as _validate_output_dir). Response: per-week
    covered/missing + hours, then a summary line.
    """
    _reject_unknown_keys(arguments, ("username", "since"))

    username = arguments.get("username") or config.jira_user
    if not isinstance(username, str) or not username.strip():
        raise ValueError("'username' must be a non-empty string.")

    today = datetime.now(pytz.timezone(config.timezone)).date()
    since, clamped = resolve_since(arguments.get("since"), today=today)

    root_raw = config.report_output_dir or str(Path.home() / ".mcp" / "jira-tempo-mcp" / "reports")
    root = Path(root_raw).resolve()

    worker_key = await client.find_worker_key(username)
    worklogs = await client.search_worklogs(
        since.isoformat(), today.isoformat(), worker_keys=[worker_key]
    )
    gaps = build_week_gaps(worklogs, root=root, window_start=since, window_end=today)
    return render_week_gaps(
        gaps, username=username, since=since, today=today, clamped=clamped, root=root
    )


# Dispatch table (m3).
_TOOL_HANDLERS: dict[str, Any] = {
    "list_worklogs": _handle_list_worklogs,
    "get_worklog": _handle_get_worklog,
    "create_worklog": _handle_create_worklog,
    "create_worklogs": _handle_create_worklogs,
    "delete_worklog": _handle_delete_worklog,
    "update_worklog": _handle_update_worklog,
    "list_work_attributes": _handle_list_work_attributes,
    "get_issue": _handle_get_issue,
    "create_issue": _handle_create_issue,
    "create_issue_link": _handle_create_issue_link,
    "list_jira_fields": _handle_list_jira_fields,
    "list_field_options": _handle_list_field_options,
    "list_projects": _handle_list_projects,
    "list_issue_types": _handle_list_issue_types,
    "add_issue_comment": _handle_add_issue_comment,
    "list_issue_transitions": _handle_list_issue_transitions,
    "transition_issue": _handle_transition_issue,
    "update_issue": _handle_update_issue,
    "list_issue_templates": _handle_list_issue_templates,
    "create_issue_from_template": _handle_create_issue_from_template,
    "list_favorite_issues": _handle_list_favorites,
    "generate_weekly_report": _handle_generate_report,
    "generate_team_report": _handle_generate_team_report,
    "list_report_templates": _handle_list_report_templates,
    "preview_report_template": _handle_preview_report_template,
    "search_users": _handle_search_users,
    "list_user_tasks": _handle_list_user_tasks,
    "list_issues_by_jql": _handle_list_issues_by_jql,
    "get_current_user": _handle_get_current_user,
    "generate_tasks_report": _handle_generate_tasks_report,
    "health_check": _handle_health_check,
    "week_status": _handle_week_status,
    "report_gaps": _handle_report_gaps,
}


_TOOLS_BY_NAME: dict[str, Tool] = {t.name: t for t in TOOLS}


def _validate_tool_arguments(name: str, arguments: dict[str, Any]) -> list[str]:
    """Validate tool arguments against declared inputSchema properties.

    Catches unknown or mistyped argument keys (such as camelCase maxResults
    when snake_case max_results is declared) before handler dispatch (addresses #33).
    """
    tool_def = _TOOLS_BY_NAME.get(name)
    if not tool_def or not isinstance(tool_def.input_schema, dict):
        return []

    schema_props = set(tool_def.input_schema.get("properties", {}).keys())
    if not schema_props:
        return []

    unknown = [k for k in arguments if k not in schema_props]
    if not unknown:
        return []

    hints: list[str] = []
    for unk in sorted(unknown):
        snake_candidate = re.sub(r"(?<!^)(?=[A-Z])", "_", unk).lower()
        if snake_candidate in schema_props:
            hints.append(f"'{unk}' appears to be camelCase for '{snake_candidate}'")

    hint_msg = f" Note: {'; '.join(hints)}." if hints else ""
    return [
        f"Validation error for tool '{name}': unknown argument(s): {', '.join(sorted(unknown))}.{hint_msg} "
        f"Valid parameters: {', '.join(sorted(schema_props))}."
    ]


def _build_server(config: Config) -> Server[Any]:
    """Construct the MCP server with mcp 2.x constructor-registered handlers.

    mcp 2.x removed the low-level ``@server.list_tools()`` / ``@server.call_tool()``
    decorators: handlers are passed to the ``Server`` constructor via the
    ``on_list_tools`` / ``on_call_tool`` keyword arguments, receive
    ``(ServerRequestContext, params)`` and must return protocol result types
    (``ListToolsResult`` / ``CallToolResult``) — bare lists are no longer
    auto-wrapped by the SDK.
    """

    async def _list_tools(
        ctx: ServerRequestContext[Any, Any],
        params: PaginatedRequestParams | None,
    ) -> ListToolsResult:
        return ListToolsResult(tools=TOOLS)

    async def _call_tool(
        ctx: ServerRequestContext[Any, Any],
        params: CallToolRequestParams,
    ) -> CallToolResult:
        name = params.name
        arguments: dict[str, Any] = dict(params.arguments or {})
        handler = _TOOL_HANDLERS.get(name)
        if handler is None:
            return CallToolResult(content=[TextContent(type="text", text=f"Unknown tool: {name}")])

        # Pre-flight tool argument contract validation (addresses #33)
        validation_errors = _validate_tool_arguments(name, arguments)
        if validation_errors:
            return CallToolResult(
                content=[TextContent(type="text", text="\n".join(validation_errors))]
            )

        async with JiraTempoClient(config) as client:
            try:
                result = await handler(arguments, config, client)
            except Exception as exc:
                logger.exception("Tool %s failed", name)
                result = _user_friendly_error(exc)
            return CallToolResult(content=[TextContent(type="text", text=result)])

    # Pass the app version so MCP clients see it in serverInfo (the SDK
    # otherwise surfaces only SERVER_VERSION, i.e. the MCP SDK release).
    return Server(
        "jira-tempo-mcp",
        version=__version__,
        on_list_tools=_list_tools,
        on_call_tool=_call_tool,
    )


async def serve(config: Config) -> None:
    """Run the MCP server over stdio."""
    server = _build_server(config)
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


def main() -> None:
    """Console script entrypoint."""
    config = load_config()
    _setup_logging(config.log_level)
    logger.info("Starting jira-tempo-mcp for %s", config.jira_base_url)
    asyncio.run(serve(config))


if __name__ == "__main__":
    main()
