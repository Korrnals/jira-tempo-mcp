"""Pure utility functions — duration parsing, formatting, timezone helpers.

Separated from client.py so they can be unit-tested without HTTP mocks.
"""

from __future__ import annotations

import math
import re
from datetime import datetime
from typing import Any

import pytz

_UNITS: dict[str, int] = {"w": 5 * 8 * 3600, "d": 8 * 3600, "h": 3600, "m": 60}
_DURATION_RE = re.compile(r"(\d+)\s*([wdhm])")
_DURATION_FULL_RE = re.compile(r"(?:\d+\s*[wdhm]\s*)+")

# Custom-fields payload validation (shared by client.extra_fields and the
# task-template ``fields`` blocks — same wire contract, one validator).
# Matched with fullmatch(): `$` alone would accept a trailing newline
# ("customfield_XXXXX\n"), fullmatch never does.
_EXTRA_FIELD_KEY_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9_.]*")

# extra_fields keys that would overwrite an issue-create payload's identity
# fields. They are owned by the dedicated parameters (project_key /
# issuetype / parent_key) or by the task-template settings — an override
# through extra_fields is almost always a caller bug. CONTENT keys
# (summary/description/timetracking) stay overridable by design. Single
# source shared by the client, the server handlers and the task-template
# loaders so all three surfaces reject exactly the same key set.
IDENTITY_FIELD_KEYS = ("project", "issuetype", "parent")


def _is_scalar(value: Any) -> bool:
    """True for JSON-safe scalar values (str/int/float/bool, finite floats)."""
    if isinstance(value, float) and not math.isfinite(value):
        return False
    return isinstance(value, (str, int, float, bool))


def strict_bool(value: Any, name: str) -> bool:
    """Read a boolean STRICTLY — no truthiness coercion.

    Stringy ``"true"`` / ``"false"`` values raise ``ValueError`` instead of
    flipping on non-empty-string truthiness (a coerced ``"false"`` silently
    changing behaviour is worse than a loud error). ``name`` is the tool
    parameter name used in the error message.
    """
    if not isinstance(value, bool):
        raise ValueError(f"'{name}' must be a boolean.")
    return value


def validate_estimate_hours(value: Any) -> float:
    """Validate an hours estimate for issue time tracking.

    Contract: a real number (``bool`` rejected explicitly — it subclasses
    ``int``), convertible to ``float`` without overflow, finite, strictly
    positive, at least one minute (``hours * 60 >= 1``) and at most one
    million hours (sanitary upper bound — no real estimate is larger, and
    the bound keeps ``hours * 60`` from overflowing to ``inf`` for huge
    finite inputs like ``1e308``). Returns the value as ``float``. Raises
    ``ValueError`` otherwise — the caller decides how to surface it (the
    MCP server wraps it into ``Invalid input: …``, the client into
    ``JiraTempoError``).
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("estimate_hours must be a positive number of hours.")
    try:
        hours = float(value)
    except OverflowError as exc:
        raise ValueError("estimate_hours is too large.") from exc
    if not math.isfinite(hours) or hours <= 0:
        raise ValueError("estimate_hours must be a positive, finite number of hours.")
    if hours > 1_000_000:
        raise ValueError("estimate_hours is too large (maximum is 1000000 hours).")
    if hours * 60 < 1:
        raise ValueError("estimate_hours: the minimum estimate is 1 minute.")
    return hours


def format_estimate_hours(hours: float) -> str:
    """Format hours as a Jira ``originalEstimate`` string.

    Whole hours render as ``"4h"``; fractional hours render as total minutes
    (``1.5`` -> ``"90m"``) — a single Jira time-unit ([w|d|h|m]) with no
    mixed-unit forms. Deliberately NOT ``format_seconds_to_human``: that one
    renders human-friendly combined units for REPORT display, this renders a
    single-unit value for the API payload (different semantics). No
    validation here — callers validate with :func:`validate_estimate_hours`
    first.
    """
    if hours.is_integer():
        return f"{int(hours)}h"
    return f"{round(hours * 60)}m"


def validate_extra_fields(extra_fields: dict[str, Any]) -> dict[str, Any]:
    """Validate a raw custom-fields mapping for Jira issue-create payloads.

    Keys must match ``^[a-zA-Z][a-zA-Z0-9_.]*$`` (the Jira field-id/name
    shape, e.g. ``customfield_XXXXX``). Values must be scalars or FLAT dicts
    of scalars (``{"value": ...}`` / ``{"name": ...}`` — the shapes Jira REST
    v2 expects for select-type custom fields). Lists, ``None``, nested dicts
    and non-finite floats are rejected: Jira would answer 400 with a body
    that is painful to map back to the offending key, so the rejection
    happens client-side with an actionable message instead.

    Returns the validated mapping unchanged (same objects, no copies) so the
    caller can merge it straight into the payload. Raises ``ValueError``
    naming the first offending key/value.
    """
    if not isinstance(extra_fields, dict):
        raise ValueError(f"extra_fields must be a dict, got {type(extra_fields).__name__}.")
    for key, value in extra_fields.items():
        if not isinstance(key, str) or not _EXTRA_FIELD_KEY_RE.fullmatch(key):
            raise ValueError(
                f"extra_fields key {key!r} is invalid: keys must match "
                "^[a-zA-Z][a-zA-Z0-9_.]*$ (e.g. customfield_XXXXX)."
            )
        if isinstance(value, dict):
            if not value:
                raise ValueError(f"extra_fields[{key!r}] must be a non-empty flat dict.")
            for inner_key, inner_value in value.items():
                if not isinstance(inner_key, str) or not inner_key:
                    raise ValueError(
                        f"extra_fields[{key!r}] has a non-string inner key {inner_key!r}."
                    )
                if not _is_scalar(inner_value):
                    raise ValueError(
                        f"extra_fields[{key!r}][{inner_key!r}] must be a scalar; "
                        f"got {type(inner_value).__name__}."
                    )
        elif not _is_scalar(value):
            raise ValueError(
                f"extra_fields[{key!r}] must be a scalar or a flat dict of "
                f'scalars (e.g. {{"value": ...}}); got {type(value).__name__}.'
            )
    return extra_fields


def parse_duration_to_seconds(time_spent: str) -> int:
    """Parse a human duration string to whole seconds.

    Supported units (work-time semantics, not calendar time):

    ===========  ===========  =========================
    Unit         Meaning      Example
    ===========  ===========  =========================
    ``w``        week (5d)    ``1w``  = 5 × 8h
    ``d``        day (8h)     ``1d``  = 8h
    ``h``        hour         ``1h``  = 3600s
    ``m``        minute       ``45m`` = 2700s
    ===========  ===========  =========================

    Accepted formats (tokens may be space- or glue-separated, any order):

    - ``1h``              → 3600
    - ``1h 30m``          → 5400
    - ``1h30m``           → 5400
    - ``1d 2h``           → 36000
    - ``2w``              → 288000
    - ``45m``             → 2700

    Constraints:

    - Only **integers** are parsed: the whole string must be covered by
      integer+unit tokens. ``0.5h`` / ``1.5h`` / ``.5h`` raise a loud
      ``ValueError`` (fractional hours are not representable here — pass
      ``30m`` instead). No silent partial matches.
    - No negative durations.
    - Case-insensitive.
    - A string with no valid token (e.g. ``"foo"``) raises ``ValueError``.

    Raises ValueError if the string contains no valid duration tokens, or
    contains anything outside integer+unit tokens.
    """
    normalized = time_spent.lower().strip()
    if not normalized:
        raise ValueError(f"Could not parse duration: {time_spent!r}")
    # Full-coverage check FIRST: finditer alone would silently rescan past
    # unmatched text — "0.5h" matched only "5h" and yielded 5 HOURS instead
    # of a loud error (0.5h = 30m is not representable, integers only).
    if not _DURATION_FULL_RE.fullmatch(normalized):
        raise ValueError(
            f"Could not parse duration: {time_spent!r} — expected whitespace-"
            "separated integer tokens like '1h 30m', '2w', '45m' (no decimals)."
        )
    total = 0
    for match in _DURATION_RE.finditer(normalized):
        total += int(match.group(1)) * _UNITS[match.group(2)]
    return total


def format_seconds_to_human(seconds: int) -> str:
    """Format seconds as '1h 30m' style string."""
    if seconds <= 0:
        return "0h"
    hours, rem = divmod(seconds, 3600)
    minutes = rem // 60
    parts = []
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    return " ".join(parts) if parts else "0h"


# Regex for validating Jira issue keys (m10). Shared by the single
# create_worklog and the batch create_worklogs (P7) — one source of truth.
# Matched with fullmatch(): a `$` anchor would let a trailing newline slip
# through (`re.match(r"...\d+$", "DEVOPS-100\n")` matches).
ISSUE_KEY_RE = re.compile(r"[A-Z][A-Z0-9]+-\d+")


def validate_issue_key(key: str) -> str:
    """Validate Jira issue key format. Raises ValueError if invalid."""
    if not ISSUE_KEY_RE.fullmatch(key):
        raise ValueError(
            f"Invalid issue key {key!r}. Expected format: PROJECT-NUMBER (e.g. PROJECT-100)."
        )
    return key


# Jira project keys: uppercase letters/digits, starting with a letter
# (instance-configurable in practice; this is the conservative common shape).
# Field ids: the customfield_XXXXX / summary / progress grammar. OWN constant,
# decoupled from _EXTRA_FIELD_KEY_RE on purpose (R-9) — the extra_fields
# validator above may evolve independently and must not silently move this
# gate. Anchored ^...$ to mirror the shape documented in the ValueError text;
# usage is fullmatch-only (validate_field_id below), where the anchors are
# behaviour-neutral (fullmatch already pins both ends).
PROJECT_KEY_RE = re.compile(r"[A-Z][A-Z0-9_]{1,31}")
FIELD_ID_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_.]*$")


def validate_project_key(project_key: Any) -> str:
    """Validate a Jira project key (case-insensitive input, upper() output).

    Raises ``ValueError`` with an actionable message — handlers surface it
    as ``Invalid input:`` instead of a confusing indirect JQL/Jira error.
    """
    if not isinstance(project_key, str) or not project_key.strip():
        raise ValueError("'project_key' must be a non-empty string (e.g. 'PROJECT').")
    candidate = project_key.strip().upper()
    if not PROJECT_KEY_RE.fullmatch(candidate):
        raise ValueError(
            f"Invalid project key {project_key!r}. Expected 2-32 letters/digits/underscores, "
            "starting with a letter (e.g. 'PROJECT')."
        )
    return candidate


def validate_field_id(field_id: Any) -> str:
    """Validate a Jira field id (e.g. ``customfield_XXXXX`` or ``summary``)."""
    if not isinstance(field_id, str) or not field_id.strip():
        raise ValueError("'field_id' must be a non-empty string (e.g. 'customfield_XXXXX').")
    candidate = field_id.strip()
    if not FIELD_ID_RE.fullmatch(candidate):
        raise ValueError(
            f"Invalid field id {field_id!r}. Field ids must match "
            "^[a-zA-Z][a-zA-Z0-9_.]*$ (e.g. 'customfield_XXXXX', 'priority')."
        )
    return candidate


# ASCII-only digits: str.isdigit() also accepts non-ASCII shapes ('١٢', '²')
# which must never reach the URL interpolation this guard protects.
_ASCII_DIGITS_RE = re.compile(r"[0-9]+")


def validate_tempo_worklog_id(worklog_id: Any) -> str:
    """Validate a Tempo worklog id for safe URL interpolation (SEC-1).

    The id is interpolated straight into ``{tempo}/worklogs/{id}`` by the
    GET/PUT/DELETE client methods with the bearer token attached, so a
    non-numeric value is a CWE-22 path-injection vector (``../``, ``?``,
    ``#`` re-target the request). Tempo worklog ids are decimal numbers:
    the accepted shape is an ASCII digits-only string, surrounding
    whitespace tolerated (returned stripped). Anything else raises
    ``ValueError``.
    """
    if not isinstance(worklog_id, str) or not _ASCII_DIGITS_RE.fullmatch(worklog_id.strip()):
        raise ValueError(f"'worklog_id' must be a numeric Tempo worklog id, got {worklog_id!r}.")
    return worklog_id.strip()


# Control characters (NUL … unit separator, includes \\n and \\r) must never
# appear in a work-attribute key or value: they are JSON-payload injection
# fodder and have no business in attribute text (SEC-4).
_ATTR_CONTROL_RE = re.compile(r"[\x00-\x1f]")

# Shape sentence shared by the empty/non-dict rejections so every write tool
# names the expected shape identically (R-3).
_ATTR_SHAPE_HINT = (
    '\'attributes\' must be a non-empty object of string values (e.g. {"_Attribute A_": "Ops"}).'
)


def validate_worklog_attributes(
    attributes: Any, *, allow_empty: bool = False
) -> dict[str, str] | None:
    """Validate a Tempo work-attributes mapping — ONE contract for all three
    write tools (``create_worklog`` / ``create_worklogs`` / ``update_worklog``,
    R-3).

    ``None`` is "absent" and passes through as ``None`` (the client skips
    falsy ``attributes`` on the wire). Otherwise the value must be a dict;
    an empty dict is rejected unless ``allow_empty``. Keys must be non-empty
    strings (the internal ``_Name_`` attribute form), values must be strings
    (``bool`` included in the rejection — it is not an attribute value), and
    neither keys nor values may contain control characters ``\\x00``–``\\x1f``
    (SEC-4). Returns the validated mapping unchanged (same objects, no
    copies), mirroring :func:`validate_extra_fields`. Raises ``ValueError``
    naming the first offending pair.
    """
    if attributes is None:
        return None
    if not isinstance(attributes, dict):
        raise ValueError(f"{_ATTR_SHAPE_HINT} Got {type(attributes).__name__}.")
    if not attributes:
        if allow_empty:
            return attributes
        raise ValueError(_ATTR_SHAPE_HINT)
    for key, value in attributes.items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError(
                f"'attributes' keys must be non-empty strings (the internal "
                f"'_Name_' form) — offending key: {key!r}."
            )
        if not isinstance(value, str):
            raise ValueError(
                f"'attributes' values must be strings — expected string values "
                f"for key {key!r}, got {type(value).__name__}."
            )
        if _ATTR_CONTROL_RE.search(key) or _ATTR_CONTROL_RE.search(value):
            raise ValueError(
                f"'attributes' must not contain control characters — offending pair: "
                f"{key!r}: {value!r}."
            )
    return attributes


# Matches a numeric timezone offset WITHOUT a colon at end of string,
# e.g. "...+0300" or "...-0500". Used to normalise such offsets so that
# datetime.fromisoformat accepts them (it requires "+03:00").
_TZ_OFFSET_NO_COLON_RE = re.compile(r"([+-]\d{2})(\d{2})$")


def parse_iso_datetime(value: str) -> datetime:
    """Parse an ISO-8601 datetime tolerantly.

    Handles variants that ``datetime.fromisoformat`` rejects on Python 3.11:
    a numeric offset without a colon (``+0300``) and a trailing ``Z``.
    Microseconds (``.000``) are already accepted on 3.11+.

    Raises :class:`ValueError` with an actionable message if the value
    cannot be parsed by any known shape.
    """
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    # Insert the colon a numeric offset lacks: "+0300" -> "+03:00".
    normalized = _TZ_OFFSET_NO_COLON_RE.sub(r"\1:\2", normalized)
    try:
        return datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(
            f"Could not parse date_started {value!r}: expected ISO-8601 "
            f"(e.g. '2026-06-19T10:00:00+03:00'). Details: {exc}"
        ) from exc


def iso_now(timezone: str) -> str:
    """Return current ISO 8601 datetime string with timezone offset."""
    tz = pytz.timezone(timezone)
    return datetime.now(tz).isoformat(timespec="seconds")


def extract_issue_key(worklog: dict[str, Any]) -> str:
    """Issue key from a raw Tempo worklog dict: ``issueKey`` first, then
    ``issue.key`` (nested dict), ``"?"`` when both are absent.

    Single source of the fallback chain shared by the ``list_worklogs`` row
    rendering and the aggregates — the two surfaces must always agree.
    """
    key = worklog.get("issueKey")
    if key:
        return str(key)
    issue = worklog.get("issue")
    # ``or "?"`` (not .get(key, "?")): a nested ``{"key": None}`` must fall
    # through to the placeholder too, not render the literal "None".
    return str(issue.get("key") or "?") if isinstance(issue, dict) else "?"


def extract_started(worklog: dict[str, Any]) -> str:
    """Started timestamp from a raw Tempo worklog dict: ``started`` first,
    ``startDate`` as the fallback, ``""`` when both are absent. Same
    single-source contract as :func:`extract_issue_key`."""
    return str(worklog.get("started") or worklog.get("startDate") or "")
