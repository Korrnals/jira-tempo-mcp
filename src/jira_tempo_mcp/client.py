"""Jira + Tempo Timesheets API client.

All HTTP calls go through this module. Tokens are read from Config and never
logged. Errors are redacted before propagation.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

import httpx

from .config import Config
from .utils import (
    IDENTITY_FIELD_KEYS,
    format_estimate_hours,
    validate_estimate_hours,
    validate_extra_fields,
)

logger = logging.getLogger(__name__)


def _retry_backoff_seconds(attempt: int) -> float:
    """Exponential backoff (seconds) for HTTP retries.

    Sequence for attempts 0,1,2,...: 0.5, 1.0, 2.0, 4.0 — capped at 30s.
    """
    return float(min(0.5 * (2**attempt), 30.0))


def _int_or_none(value: Any) -> int | None:
    """Coerce a Jira seconds field (int, numeric string, None) to int|None.

    R-10: negative values clamp to ``None`` — Jira does not store negative
    spent/estimate seconds on an issue, and a negative reaching the
    renderer would print a nonsense duration. "No usable data" is the
    honest read of a negative.
    """
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        number = int(value.strip())
        return number if number >= 0 else None
    return None


def _field_schema_label(schema_obj: Any) -> str:
    """Readable Jira field-schema label for list_jira_fields entries (F-6).

    Scheme (fixed here, consumed by the ``[type=...]`` marker in
    server._handle_list_jira_fields):

    - non-array schema types pass through verbatim (``option`` for
      single selects/radios, ``string``, ``date``, …);
    - ``array`` fields carry their item type: ``array<option>`` for
      multi-selects (option-bearing — list_field_options applies),
      ``array<string>`` for labels, ``array<json>`` for components, etc.;
    - a bare ``array`` with no usable items info stays ``array``;
    - a missing/blank schema stays ``""`` (no marker is rendered).

    Jira ships ``items`` as a plain string (``{"type": "array", "items":
    "string"}``); a dict shape (``{"type": ...}``) is tolerated too. An
    unrecognized items shape (list, number, blank/empty type) degrades to a
    bare ``array`` — never a str()-ed object repr (P3-1).
    """
    if not isinstance(schema_obj, dict):
        return ""
    schema_type = str(schema_obj.get("type", "") or "")
    if schema_type != "array":
        return schema_type
    items = schema_obj.get("items")
    if isinstance(items, dict):
        items = items.get("type")
    # Accepted forms only: a non-blank string, nothing else (P3-1).
    items_type = items.strip() if isinstance(items, str) else ""
    return f"array<{items_type}>" if items_type else "array"


class JiraTempoError(Exception):
    """Raised on API errors. Message never contains tokens or full URLs with auth.

    Optional ``status_code`` (HTTP status of the failing response) and
    ``response_body`` (parsed JSON or raw text) are populated by the request
    path when an HTTP response is available. They are real instance
    attributes declared via an explicit ``__init__`` rather than class-level
    annotations, so there is no ambiguity about whether they exist on a given
    instance (previously they were class-level annotations silently
    inherited by subclasses and required ``# type: ignore[attr-defined]`` at
    call sites). ``str(exc)`` remains the message alone, so existing code that
    does ``if "429" in str(exc)`` keeps working.
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        response_body: Any = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.response_body = response_body


class WorkerKeyResolutionError(JiraTempoError):
    """Raised when the Tempo worker key cannot be resolved for the configured user."""


class FavoritesEndpointUnavailableError(JiraTempoError):
    """Raised when the Jira /user/favourites endpoint is unavailable (404/etc)."""


# Russian -> English statusCategory name mapping (BUG-1).
_RU_STATUS_TO_CATEGORY: dict[str, str] = {
    "В работе": "In Progress",
    "In Progress": "In Progress",
    "Открыта": "To Do",
    "To Do": "To Do",
    "Open": "To Do",
    "Готово": "Done",
    "Выполнена": "Done",
    "Решена": "Done",
    "Done": "Done",
    "Closed": "Done",
    "Закрыта": "Done",
    "Ожидание": "In Progress",
    "На рассмотрении": "In Progress",
    "In Review": "In Progress",
    "Заблокирована": "In Progress",
    "Blocked": "In Progress",
}


def _redact(url: str) -> str:
    """Strip any credentials from URL for safe logging."""
    if "://" in url and "@" in url.split("://", 1)[1]:
        scheme, rest = url.split("://", 1)
        host = rest.split("@", 1)[1]
        return f"{scheme}://***@{host}"
    return url


# Secret patterns that may appear in API error response bodies. Matches are
# replaced with ``***REDACTED***`` before the body reaches logs or exception
# messages. Covers GitHub tokens (ghp_/gho_/ghs_/ghu_/github_pat_), Vault
# (hvs.), Stripe/Anthropic/OpenAI (sk-), Slack (xox[bpoa]-), and Authorization
# header echoes (Bearer <token>).
_SECRET_BODY_RE = re.compile(
    r"(?:gh[pous]_|github_pat_)[A-Za-z0-9_]{8,}"
    r"|hvs\.[A-Za-z0-9._-]{8,}"
    r"|sk[-_][A-Za-z0-9_-]{15,}"
    r"|xox[bpoa]-[A-Za-z0-9-]{10,}"
    r"|Bearer\s+[A-Za-z0-9._\-]+"
)


def _redact_body(text: str) -> str:
    """Mask token-shaped substrings in an API response body before logging.

    Pairs with :func:`_redact` (which strips URL credentials): ``_redact``
    handles the request URL, ``_redact_body`` handles the response body.
    """
    return _SECRET_BODY_RE.sub("***REDACTED***", text)


class JiraTempoClient:
    """Async HTTP client for Jira REST API and Tempo Timesheets 4 API."""

    # UX-1: class-level cache shared across all instances within a process.
    # The MCP server creates a new JiraTempoClient per tool call, so an
    # instance-level cache is lost between calls and the /workers 404 noise
    # reappears every time. The /workers endpoint availability does not
    # change during a session, so a process-wide class cache is safe.
    _workers_endpoint_available: bool | None = None

    def __init__(self, config: Config) -> None:
        self._config = config
        # M1: explicit TLS verification + no redirects (defense-in-depth).
        # follow_redirects=False prevents PAT leakage via redirect to a different host.
        self._client = httpx.AsyncClient(
            timeout=config.http_timeout,
            verify=True,
            follow_redirects=False,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> JiraTempoClient:
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.aclose()

    # --- auth headers ---

    def _jira_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._config.jira_pat}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def _tempo_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._config.tempo_token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    # --- low-level request helper ---

    async def _request(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        *,
        json: Any | None = None,
        params: dict[str, Any] | None = None,
    ) -> Any:
        # Retry transient failures on idempotent GET only (finding #11).
        # Non-GET methods never retry: a network error on POST is ambiguous
        # (the request may have reached the server) and retrying could create
        # duplicates (e.g. worklogs). Default http_max_retries=0 keeps the
        # original fail-fast behaviour.
        max_retries = self._config.http_max_retries
        idempotent = method.upper() == "GET"
        for attempt in range(max_retries + 1):
            try:
                resp = await self._client.request(
                    method, url, headers=headers, json=json, params=params
                )
            except httpx.RequestError as exc:
                if idempotent and attempt < max_retries:
                    delay = _retry_backoff_seconds(attempt)
                    logger.warning(
                        "Network error %s on %s %s (attempt %d/%d) — retrying in %.2fs",
                        exc.__class__.__name__,
                        method,
                        _redact(url),
                        attempt + 1,
                        max_retries,
                        delay,
                    )
                    await asyncio.sleep(delay)
                    continue
                raise JiraTempoError(
                    f"Network error contacting Jira/Tempo: {exc.__class__.__name__}"
                ) from exc

            # Retry idempotent GET on HTTP 5xx before entering the error path.
            if 500 <= resp.status_code <= 599 and idempotent and attempt < max_retries:
                delay = _retry_backoff_seconds(attempt)
                logger.warning(
                    "HTTP %d from %s %s (attempt %d/%d) — retrying in %.2fs",
                    resp.status_code,
                    method,
                    _redact(url),
                    attempt + 1,
                    max_retries,
                    delay,
                )
                await asyncio.sleep(delay)
                continue

            if resp.status_code >= 400:
                # Truncate to 200 chars and redact token-shaped substrings so
                # error logs / exception messages never leak a secret echoed by
                # the API in the response body.
                raw_body = resp.text[:200] if resp.text else ""
                body = _redact_body(raw_body)
                self._log_http_error(method, url, resp.status_code, body)
                try:
                    parsed_body: Any = resp.json()
                except ValueError:
                    # Malformed JSON body (json.JSONDecodeError is a subclass
                    # of ValueError) — fall back to raw response text.
                    parsed_body = resp.text
                raise JiraTempoError(
                    f"API error {resp.status_code} from {_redact(url)}: {body}",
                    status_code=resp.status_code,
                    response_body=parsed_body,
                )

            if resp.status_code == 204 or not resp.text:
                return None
            return resp.json()

        # Unreachable: the loop body always returns, raises, or continues
        # until the last attempt falls through to the error path above.
        # Kept for type-checkers; flagged so coverage does not expect it.
        raise JiraTempoError("retry loop exited without a result")  # pragma: no cover

    def _log_http_error(self, method: str, url: str, status_code: int, body: str) -> None:
        """Log an HTTP >= 400 response at the appropriate level.

        The Tempo ``/workers`` endpoint 404s on some installations (restricted
        REST modules) and :meth:`find_worker_key` has a full Jira REST fallback
        for it — a per-process ERROR line is noise, not an incident. For THAT
        endpoint only: the first 404 (availability not yet cached) logs ONE
        WARNING line with explicit fallback wording; any further 404 (endpoint
        already cached) logs at DEBUG. Every other endpoint and every other
        status class keeps the ERROR level.
        """
        if (
            status_code == 404
            and url.startswith(f"{self._config.tempo_api_base}/workers")
            and JiraTempoClient._workers_endpoint_available is None
        ):
            logger.warning(
                "Tempo /workers endpoint unavailable (404) — using fallback user resolution."
            )
            return
        if status_code == 404 and url.startswith(f"{self._config.tempo_api_base}/workers"):
            # Endpoint already cached as unavailable (or available): diagnostic only.
            logger.debug("API %s %s -> %s: %s", method, _redact(url), status_code, body)
            return
        logger.error("API %s %s -> %s: %s", method, _redact(url), status_code, body)

    # --- paginated GET (Jira REST startAt/total) ---

    async def _paginated_get(
        self,
        url: str,
        params: dict[str, Any],
        *,
        results_key: str = "issues",
        page_size: int = 100,
        max_results: int | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch all rows from a Jira REST endpoint that uses startAt/total paging.

        Jira /search returns ``{issues: [...], startAt, maxResults, total}``.
        Some endpoints (e.g. /user/search) return a bare list with no
        envelope; for those we page while the page is full and trust the
        server to return an empty/short final page.

        ``max_results`` caps the TOTAL number of rows returned across all
        pages (caller-requested cap), distinct from ``page_size`` (rows per
        HTTP request). Stops early once the cap is reached.
        """
        page_size = max(1, page_size)
        out: list[dict[str, Any]] = []
        start_at = 0
        while True:
            page_params = dict(params)
            page_params["startAt"] = start_at
            page_params["maxResults"] = page_size
            data = await self._request("GET", url, self._jira_headers(), params=page_params)
            page: list[Any] = []
            total: int | None = None
            if isinstance(data, list):
                # Bare-list response (no pagination envelope): each item is a row.
                page = [item for item in data if isinstance(item, dict)]
            elif isinstance(data, dict):
                chunk = data.get(results_key)
                if isinstance(chunk, list):
                    page = [item for item in chunk if isinstance(item, dict)]
                raw_total = data.get("total")
                if isinstance(raw_total, int):
                    total = raw_total
            out.extend(page)
            if max_results is not None and len(out) >= max_results:
                return out[:max_results]
            if not page:
                # Empty page -> done (also covers the empty-result case).
                break
            # Envelope shape: stop once we have reached `total`.
            if total is not None:
                if start_at + len(page) >= total:
                    break
            else:
                # Bare-list shape: stop when a page is short (underfull).
                if len(page) < page_size:
                    break
            start_at += len(page)
        return out

    # --- Jira issue ---

    async def get_issue(
        self, issue_key: str, *, include_custom_fields: bool = False
    ) -> dict[str, Any]:
        """Get issue metadata (key, summary, status, project, priority, assignee, duedate, issuetype, components, description).

        include_custom_fields: when True the ``fields`` filter is OMITTED so
        Jira returns every field of the issue, including ``customfield_*``.
        The response payload is much larger — the flag is opt-in and defaults
        to False, which keeps the compact fixed-field-set contract of previous
        releases (since issue #56 the default set also carries created,
        updated and timetracking — no literal field count is promised).
        """
        url = f"{self._config.jira_api_base}/issue/{issue_key}"
        params: dict[str, Any] | None = None
        if not include_custom_fields:
            params = {
                "fields": (
                    "summary,status,project,issuetype,priority,assignee,duedate,"
                    "components,description,created,updated,timetracking"
                )
            }
        data = await self._request("GET", url, self._jira_headers(), params=params)
        if not isinstance(data, dict):
            raise JiraTempoError(f"Unexpected response for issue {issue_key}")
        return data

    async def create_issue(
        self,
        project_key: str,
        summary: str,
        description: str = "",
        issuetype: str = "Task",
        parent_key: str | None = None,
        *,
        estimate_hours: float | None = None,
        extra_fields: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create a Jira issue via POST /rest/api/2/issue.

        project_key: target project (e.g. ``DEVOPS``).
        summary: issue summary (non-empty).
        description: optional issue description (Jira wiki markup or plain text).
        issuetype: issue type name (e.g. ``Task``, ``Sub-task``). Defaults to
            ``Task``.
        parent_key: optional parent issue key (e.g. ``DEVOPS-100``). When set,
            the ``parent`` field is included in the payload — Jira REST v2
            documents ``"parent": {"key": "PROJ-123"}`` and this covers both
            team-managed subtasks and company-managed epic/parent links.
        estimate_hours: optional positive number of hours — lands in the
            payload as ``timetracking.originalEstimate`` (``4`` -> ``"4h"``,
            ``1.5`` -> ``"90m"``). No worklog is created; this is the Jira
            estimate only.
        extra_fields: optional raw custom-fields mapping merged into the
            payload ``fields`` LAST (over the base keys — last-wins). Keys
            must be Jira field ids (``customfield_XXXXX``) matching
            ``^[a-zA-Z][a-zA-Z0-9_.]*$``; values must be scalars or flat
            dicts of scalars (``{"value": ...}`` / ``{"name": ...}``).
            The identity keys ``project`` / ``issuetype`` / ``parent`` are
            rejected — they are owned by the dedicated parameters.

        Returns a normalized dict: ``key``, ``id``, ``self`` (the fields Jira
        returns from the create endpoint).

        Raises :class:`JiraTempoError` for empty project/summary/issuetype,
        a non-positive estimate, an invalid extra_fields shape (client-side
        validation), and on API errors.
        """
        if not isinstance(project_key, str) or not project_key.strip():
            raise JiraTempoError("project_key must be a non-empty string.")
        if not isinstance(summary, str) or not summary.strip():
            raise JiraTempoError("summary must be a non-empty string.")
        if not isinstance(issuetype, str) or not issuetype.strip():
            raise JiraTempoError("issuetype must be a non-empty string.")

        url = f"{self._config.jira_api_base}/issue"
        fields: dict[str, Any] = {
            "project": {"key": project_key.strip().upper()},
            "summary": summary,
            "issuetype": {"name": issuetype.strip()},
        }
        if description:
            fields["description"] = description
        if parent_key:
            if not isinstance(parent_key, str) or not parent_key.strip():
                raise JiraTempoError("parent_key must be a non-empty string when provided.")
            fields["parent"] = {"key": parent_key.strip().upper()}
        if estimate_hours is not None:
            try:
                hours = validate_estimate_hours(estimate_hours)
            except ValueError as exc:
                raise JiraTempoError(str(exc)) from exc
            fields["timetracking"] = {"originalEstimate": format_estimate_hours(hours)}
        if extra_fields:
            try:
                validated_extra = validate_extra_fields(extra_fields)
            except ValueError as exc:
                raise JiraTempoError(str(exc)) from exc
            for identity_key in IDENTITY_FIELD_KEYS:
                if identity_key in validated_extra:
                    raise JiraTempoError(
                        f"extra_fields[{identity_key!r}] overrides an identity field — "
                        f"use the dedicated parameter instead."
                    )
            # Raw merge LAST: extra fields override the base keys (last-wins).
            fields = {**fields, **validated_extra}
        data = await self._request("POST", url, self._jira_headers(), json={"fields": fields})
        if not isinstance(data, dict):
            raise JiraTempoError("Unexpected response shape from issue creation")
        return {
            "key": data.get("key", ""),
            "id": data.get("id", ""),
            "self": data.get("self", ""),
        }

    async def create_issue_link(
        self, link_type: str, inward_issue_key: str, outward_issue_key: str
    ) -> dict[str, Any]:
        """Create a typed link between two issues via POST /rest/api/2/issueLink.

        link_type: link type name exactly as configured in Jira (e.g.
            ``Blocks``).
        inward_issue_key: the INWARD side of the link. For ``Blocks`` this is
            the BLOCKED issue (Jira renders it as "is blocked by ...").
        outward_issue_key: the OUTWARD side of the link. For ``Blocks`` this
            is the BLOCKING issue (Jira renders it as "blocks ...").

        Both keys are stripped and uppercased (same normalization as
        ``parent_key`` in :meth:`create_issue`). Jira answers 201 with an
        EMPTY body on success, so the normalized result is
        ``{"id": "", "self": ""}`` unless the installation echoes the created
        link object.

        Raises :class:`JiraTempoError` for empty/whitespace arguments
        (client-side validation) and on API errors.
        """
        if not isinstance(link_type, str) or not link_type.strip():
            raise JiraTempoError("link_type must be a non-empty string.")
        if not isinstance(inward_issue_key, str) or not inward_issue_key.strip():
            raise JiraTempoError("inward_issue_key must be a non-empty string.")
        if not isinstance(outward_issue_key, str) or not outward_issue_key.strip():
            raise JiraTempoError("outward_issue_key must be a non-empty string.")
        url = f"{self._config.jira_api_base}/issueLink"
        payload = {
            "type": {"name": link_type.strip()},
            "inwardIssue": {"key": inward_issue_key.strip().upper()},
            "outwardIssue": {"key": outward_issue_key.strip().upper()},
        }
        data = await self._request("POST", url, self._jira_headers(), json=payload)
        if not isinstance(data, dict):
            # 201 with an empty body — the link exists but carries no id/self.
            return {"id": "", "self": ""}
        return {
            "id": data.get("id", ""),
            "self": data.get("self", ""),
        }

    async def list_jira_fields(
        self, custom_only: bool = True, search: str | None = None
    ) -> list[dict[str, Any]]:
        """List Jira field definitions via GET /rest/api/2/field.

        Returns one ``{"id", "name", "custom", "type"}`` dict per field, in
        the order Jira returns them. ``type`` is a readable schema label
        (:func:`_field_schema_label`, F-6): ``option`` for single
        selects/radios, ``array<option>`` for multi-selects,
        ``array<string>``/``array<json>`` for labels/components, the raw
        scalar type (``string``, ``date``, …; empty when Jira omits the
        schema). Option values for ``option``/``array<option>`` fields are
        discovered per project and issue type via :meth:`get_field_options`.
        With ``custom_only=True``
        (the default) only custom fields (``customfield_*``) are listed —
        that is the discovery surface for :meth:`create_issue` ``extra_fields``
        keys.

        ``search``: optional case-insensitive substring filter applied to the
        field id AND name (e.g. ``"Example field"`` or ``"customfield_101"``).
        Filtering happens here, BEFORE any caller-side sorting/capping, so a
        needle that sits past the output cap is still found.

        Raises :class:`JiraTempoError` on API errors and on an unexpected
        response shape.
        """
        needle = search.strip().lower() if isinstance(search, str) and search.strip() else ""
        url = f"{self._config.jira_api_base}/field"
        data = await self._request("GET", url, self._jira_headers())
        if not isinstance(data, list):
            raise JiraTempoError("Unexpected response shape from /rest/api/2/field")
        out: list[dict[str, Any]] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            custom = bool(item.get("custom", False))
            if custom_only and not custom:
                continue
            schema_type = _field_schema_label(item.get("schema"))
            entry: dict[str, Any] = {
                "id": str(item.get("id", "")),
                "name": str(item.get("name", "")),
                "custom": custom,
                "type": schema_type,
            }
            if needle and needle not in entry["id"].lower() and needle not in entry["name"].lower():
                continue
            out.append(entry)
        return out

    async def list_projects(self) -> list[dict[str, Any]]:
        """List projects visible to the token owner via GET /rest/api/2/project.

        Returns one ``{"key", "id", "name", "projectTypeKey"}`` dict per
        project, in Jira's order. Raises :class:`JiraTempoError` on API
        errors and on an unexpected response shape.
        """
        url = f"{self._config.jira_api_base}/project"
        data = await self._request("GET", url, self._jira_headers())
        if not isinstance(data, list):
            raise JiraTempoError("Unexpected response shape from /rest/api/2/project")
        out: list[dict[str, Any]] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            out.append(
                {
                    "key": str(item.get("key", "")),
                    "id": str(item.get("id", "")),
                    "name": str(item.get("name", "")),
                    "projectTypeKey": str(item.get("projectTypeKey", "")),
                }
            )
        return out

    async def get_project_issue_types(self, project_key: str) -> list[dict[str, Any]]:
        """List issue types offered by a project via GET /rest/api/2/project/{key}/statuses.

        Returns deduplicated ``{"id", "name", "description"}`` dicts (the
        statuses payload groups issue types under status blocks; the same
        type appears once). Raises :class:`JiraTempoError` for an unknown
        project key (404 from Jira) or an unexpected response shape.
        """
        url = f"{self._config.jira_api_base}/project/{project_key}/statuses"
        data = await self._request("GET", url, self._jira_headers())
        if not isinstance(data, list):
            raise JiraTempoError(
                f"Unexpected response shape from /rest/api/2/project/{project_key}/statuses"
            )
        seen: set[str] = set()
        out: list[dict[str, Any]] = []
        for status_block in data:
            if not isinstance(status_block, dict):
                continue
            issue_types = status_block.get("issueTypes")
            if not isinstance(issue_types, list):
                continue
            for it in issue_types:
                if not isinstance(it, dict):
                    continue
                name = str(it.get("name", ""))
                type_id = str(it.get("id", ""))
                if not name or name in seen:
                    continue
                seen.add(name)
                out.append(
                    {
                        "id": type_id,
                        "name": name,
                        "description": str(it.get("description", "")),
                    }
                )
        return out

    async def get_field_options(
        self, field_id: str, project_key: str, issue_type: str
    ) -> list[dict[str, Any]]:
        """List allowed values of a field for a project/issue-type via create-meta.

        ``GET /rest/api/2/issue/create-meta?projects={key}&issuetypes={type}``
        is the documented source of ``allowedValues`` for option-bearing
        custom fields (select, radio, multi-select, …) — the same values
        ``create_issue(extra_fields=…)`` accepts as ``{"value": ...}``.

        Returns ``{"id", "value"}`` dicts in Jira's order; an empty list
        means the field exposes no option list for that project/issue type
        (wrong field kind, or the field is absent from the create screen).
        Handles both response shapes the DC/Cloud lineages emit (a
        ``projects`` dict keyed by project with ``issues[].fields``, and the
        legacy list-of-projects with ``issuetypes[].fields``). Raises
        :class:`JiraTempoError` on API errors.
        """
        url = f"{self._config.jira_api_base}/issue/create-meta"
        params = {"projects": project_key, "issuetypes": issue_type}
        data = await self._request("GET", url, self._jira_headers(), params=params)
        if not isinstance(data, dict):
            raise JiraTempoError("Unexpected response shape from /rest/api/2/issue/create-meta")
        fields_by_screen = self._extract_createmeta_fields(data, project_key)
        field_def = fields_by_screen.get(field_id)
        if not isinstance(field_def, dict):
            return []
        allowed = field_def.get("allowedValues")
        if not isinstance(allowed, list):
            return []
        out: list[dict[str, Any]] = []
        for item in allowed:
            if not isinstance(item, dict):
                continue
            value = str(item.get("value", item.get("name", "")))
            if value:
                out.append({"id": str(item.get("id", "")), "value": value})
        return out

    @staticmethod
    def _extract_createmeta_fields(data: dict[str, Any], project_key: str) -> dict[str, Any]:
        """Pull the merged field-definition map out of a create-meta payload.

        Both shapes are normalized; fields from multiple issue screens are
        merged first-seen-wins. A malformed payload yields ``{}`` rather
        than an error — the caller reports "no options" honestly.
        """
        merged: dict[str, Any] = {}

        def _absorb(fields_map: Any) -> None:
            if isinstance(fields_map, dict):
                for fid, fdef in fields_map.items():
                    merged.setdefault(str(fid), fdef)

        projects = data.get("projects")
        if isinstance(projects, dict):
            # DC 8+/platform shape: {"KEY": {"issues": [{"fields": {...}}]}}
            # R-1/SEC-7 (issue #56 review wave): NO next(iter(...)) fallback —
            # when the requested key is absent, falling back to an arbitrary
            # other project's options was cross-project bleed (the response
            # still labelled them as the requested project's). Absent key
            # yields {} and the handler reports "no options" honestly.
            project_data: Any = projects.get(project_key, {})
            if isinstance(project_data, dict):
                for screen in project_data.get("issues", []) or []:
                    if isinstance(screen, dict):
                        _absorb(screen.get("fields"))
        elif isinstance(projects, list):
            # Legacy shape: [{"key": "KEY", "issuetypes": [{"fields": {...}}]}]
            for project in projects:
                if not isinstance(project, dict):
                    continue
                if str(project.get("key", "")).upper() != project_key.upper():
                    continue
                for issuetype in project.get("issuetypes", []) or []:
                    if isinstance(issuetype, dict):
                        _absorb(issuetype.get("fields"))
        return merged

    async def add_issue_comment(self, issue_key: str, comment: str) -> dict[str, Any]:
        """Add a comment to a Jira issue via POST /rest/api/2/issue/{key}/comment.

        Returns a normalized dict: ``id`` (comment id), ``self`` (comment URL),
        ``body`` (stored comment text).

        Raises :class:`JiraTempoError` for an empty comment (client-side
        validation) and on API errors.
        """
        if not isinstance(comment, str) or not comment.strip():
            raise JiraTempoError("comment must be a non-empty string.")

        url = f"{self._config.jira_api_base}/issue/{issue_key}/comment"
        data = await self._request("POST", url, self._jira_headers(), json={"body": comment})
        if not isinstance(data, dict):
            raise JiraTempoError(f"Unexpected response shape for comment on {issue_key}")
        return {
            "id": data.get("id", ""),
            "self": data.get("self", ""),
            "body": data.get("body", ""),
        }

    # --- Jira issue workflow (issue #63) and field edits (issue #64) ---

    async def list_issue_transitions(self, issue_key: str) -> list[dict[str, Any]]:
        """List the workflow transitions available for an issue (issue #63).

        Maps to ``GET /rest/api/2/issue/{key}/transitions``. Returns the raw
        transition objects (``id``, ``name``, ``to`` with ``name`` and
        ``category``) exactly as Jira ships them, in Jira's own order — the
        caller renders and resolves. A response without a ``transitions``
        list (unreachable state on a healthy install) yields ``[]``; a
        non-JSON-object shape raises.

        Raises :class:`JiraTempoError` on API errors (404/401 surface as the
        Jira message).
        """
        url = f"{self._config.jira_api_base}/issue/{issue_key}/transitions"
        data = await self._request("GET", url, self._jira_headers())
        if data is None:
            return []
        if not isinstance(data, dict):
            raise JiraTempoError(f"Unexpected transitions response shape for {issue_key}")
        transitions = data.get("transitions")
        if transitions is None:
            return []
        if not isinstance(transitions, list):
            raise JiraTempoError(f"Unexpected transitions response shape for {issue_key}")
        return [t for t in transitions if isinstance(t, dict)]

    async def transition_issue(
        self,
        issue_key: str,
        transition_id: str,
        *,
        fields: dict[str, Any] | None = None,
    ) -> None:
        """Execute a workflow transition via POST /rest/api/2/issue/{key}/transitions.

        transition_id: numeric transition id discovered via
            :meth:`list_issue_transitions` — the caller (server handler)
            resolves names to ids; this method ships the id verbatim.

        fields: optional transition-screen fields (``resolution``,
            ``resolutiondate`` …) sent as the top-level ``fields`` mapping —
            same validated shape as ``create_issue`` extra_fields (scalars or
            flat dicts of scalars; the screen decides which keys it wants).

        NO transition comment is shipped in this payload: the Jira DC
        ``{"update": {"comment": {"body": ...}}}`` shape has never been
        verified against the live instance (live writes are policy-forbidden),
        and a success echo could not honestly claim an unconfirmed comment —
        the handler chains the proven :meth:`add_issue_comment` after the 204
        instead and reports its outcome separately (review P2-3).

        Jira answers 204 No Content on success, so there is nothing to
        normalize; a rejection arrives as :class:`JiraTempoError` whose
        ``response_body`` carries the RAW parsed ``errorMessages`` /
        ``errors`` mapping for the handler's actionable render (the
        handler-side renderer must redact it — bug-pattern: response_body is
        un-redacted).

        Raises :class:`JiraTempoError` for an empty transition_id, an invalid
        fields shape (client-side, BEFORE the write) and on API errors.
        """
        if not isinstance(transition_id, str) or not transition_id.strip():
            raise JiraTempoError("transition_id must be a non-empty string.")
        payload: dict[str, Any] = {"transition": {"id": transition_id.strip()}}
        if fields is not None:
            try:
                payload["fields"] = validate_extra_fields(fields)
            except ValueError as exc:
                raise JiraTempoError(str(exc)) from exc
        url = f"{self._config.jira_api_base}/issue/{issue_key}/transitions"
        await self._request("POST", url, self._jira_headers(), json=payload)

    async def update_issue(self, issue_key: str, fields: dict[str, Any]) -> None:
        """Edit an existing issue's fields via PUT /rest/api/2/issue/{key} (issue #64).

        fields: raw Jira field mapping (``duedate``, ``description``,
            ``customfield_XXXXX`` …) sent as ``{"fields": {...}}``. Validated
            with the SAME contract as ``create_issue`` extra_fields: keys are
            field ids matching ``^[a-zA-Z][a-zA-Z0-9_.]*$``, values scalars
            or flat dicts of scalars. The identity keys
            ``project`` / ``issuetype`` / ``parent`` are rejected — moving an
            issue between projects/types is not an edit. Workflow fields
            (``status``/``resolution``) belong to ``transition_issue`` (#63);
            the guidance lives in the tool description, Jira itself ignores
            or rejects ``status`` here per configuration.

        Jira answers 204 No Content on success — nothing to normalize.

        Raises :class:`JiraTempoError` for an empty/invalid mapping
        (client-side validation, BEFORE the write) and on API errors.
        """
        if not isinstance(fields, dict) or not fields:
            raise JiraTempoError("fields must be a non-empty mapping of Jira field ids.")
        try:
            validated = validate_extra_fields(fields)
        except ValueError as exc:
            raise JiraTempoError(str(exc)) from exc
        for identity_key in IDENTITY_FIELD_KEYS:
            if identity_key in validated:
                raise JiraTempoError(
                    f"fields[{identity_key!r}] overrides an identity field — "
                    f"an issue's {identity_key} cannot be changed by editing."
                )
        url = f"{self._config.jira_api_base}/issue/{issue_key}"
        await self._request("PUT", url, self._jira_headers(), json={"fields": validated})

    # --- Tempo worklogs ---

    async def search_worklogs(
        self,
        date_from: str,
        date_to: str,
        *,
        worker_keys: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Search Tempo worklogs in a date range (ISO dates YYYY-MM-DD).

        Uses POST /worklogs/search (Tempo 4 API). Returns raw worklog objects.
        """
        url = f"{self._config.tempo_api_base}/worklogs/search"
        payload: dict[str, Any] = {"from": date_from, "to": date_to}
        if worker_keys:
            payload["worker"] = worker_keys
        data = await self._request("POST", url, self._tempo_headers(), json=payload)
        if data is None:
            return []
        if isinstance(data, dict) and "results" in data:
            return list(data["results"])
        if isinstance(data, list):
            return data
        raise JiraTempoError("Unexpected worklogs search response shape")

    async def get_worklog(self, worklog_id: str) -> dict[str, Any]:
        """Get a single Tempo worklog by its Tempo internal id."""
        url = f"{self._config.tempo_api_base}/worklogs/{worklog_id}"
        data = await self._request("GET", url, self._tempo_headers())
        if not isinstance(data, dict):
            raise JiraTempoError(f"Unexpected response for worklog {worklog_id}")
        return data

    async def create_worklog(
        self,
        *,
        issue_key: str,
        time_spent_seconds: int,
        date_started: str,  # ISO date, e.g. 2026-06-08 or 2026-06-08T10:00:00+03:00
        comment: str = "",
        author_account_id: str | None = None,
        attributes: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Create a Tempo worklog.

        issue_key: Jira issue key (e.g. PROJECT-100).
        time_spent_seconds: duration in seconds.
        date_started: ISO date string. Tempo accepts ``YYYY-MM-DD`` or
            ``YYYY-MM-DDTHH:MM:SS.000+ZZZZ``. The ``started`` field is used
            (not ``startDate``) — Tempo's internal field name.
        comment: optional worklog comment.
        author_account_id: Tempo worker key; if None, server uses the token owner.
        attributes: optional Tempo work attributes (e.g.
            ``{"_Attribute A_": "Ops", "_Attribute B_": "Remote"}``).
            Some Tempo installations require mandatory attributes — without
            them the API returns 400.

        Tempo's POST /worklogs endpoint does NOT accept ``issueKey`` — it
        requires ``originTaskId`` (the Jira internal numeric issue ID).
        This method resolves the issue key to the internal ID via Jira REST
        API automatically.
        """
        # Resolve Jira issue key → internal numeric ID.
        issue_url = f"{self._config.jira_api_base}/issue/{issue_key}"
        issue_data = await self._request(
            "GET", issue_url, self._jira_headers(), params={"fields": "summary"}
        )
        origin_task_id = issue_data.get("id") if isinstance(issue_data, dict) else None
        if not origin_task_id:
            raise JiraTempoError(f"Could not resolve internal issue ID for {issue_key!r}")

        url = f"{self._config.tempo_api_base}/worklogs"
        payload: dict[str, Any] = {
            "originTaskId": int(origin_task_id),
            "timeSpentSeconds": time_spent_seconds,
            "started": date_started,
            "comment": comment,
        }
        if author_account_id:
            payload["worker"] = author_account_id
        if attributes:
            payload["attributes"] = {k: {"value": v} for k, v in attributes.items()}
        data = await self._request("POST", url, self._tempo_headers(), json=payload)
        # Tempo POST /worklogs returns a list of created worklogs (even for
        # a single entry). Extract the first one.
        if isinstance(data, list) and data:
            result: dict[str, Any] = data[0]
            return result
        if isinstance(data, dict):
            return data
        raise JiraTempoError("Unexpected create worklog response")

    async def delete_worklog(self, worklog_id: str) -> None:
        """Delete a Tempo worklog by id."""
        url = f"{self._config.tempo_api_base}/worklogs/{worklog_id}"
        await self._request("DELETE", url, self._tempo_headers())

    async def update_worklog(
        self,
        worklog_id: str,
        *,
        time_spent_seconds: int | None = None,
        comment: str | None = None,
        date_started: str | None = None,
        attributes: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Update an existing Tempo worklog via PUT {tempo}/worklogs/{worklogId}.

        Partial by contract (``TimesheetWorklogUpdateBean``): only the keys
        actually provided are sent — omitted fields keep their stored values.
        Tempo's own limits apply: the worker and the issue cannot be changed
        ("you would have to delete the existing worklog and create a new
        one"), so this corrects time, comment, date and attributes — which
        covers redistributing hours within a fixed daily budget.

        ``attributes`` keys use the same internal ``_Attribute Name_`` form
        as :meth:`create_worklog`; values are wrapped as ``{"value": ...}``.
        At least one field must be provided — the check lives in the ONLY
        caller, the ``update_worklog`` handler guard in server.py (R-11:
        handler owns validation, single source of truth; this client is
        pure transport like :meth:`delete_worklog`, whose SEC-1 id gate is
        likewise handler-side). Returns the updated worklog dict.
        """
        payload: dict[str, Any] = {}
        if time_spent_seconds is not None:
            payload["timeSpentSeconds"] = time_spent_seconds
        if comment is not None:
            payload["comment"] = comment
        if date_started is not None:
            payload["started"] = date_started
        if attributes:
            payload["attributes"] = {k: {"value": v} for k, v in attributes.items()}
        url = f"{self._config.tempo_api_base}/worklogs/{worklog_id}"
        data = await self._request("PUT", url, self._tempo_headers(), json=payload)
        # The documented response is the updated worklog object; some Tempo
        # builds answer with a one-item list (same quirk as POST /worklogs).
        if isinstance(data, list) and data and isinstance(data[0], dict):
            return data[0]
        if isinstance(data, dict):
            return data
        return {}

    # --- Tempo work attribute definitions ---

    async def get_work_attributes(self) -> list[dict[str, Any]]:
        """Get Tempo work attribute definitions.

        Returns a list of dicts with keys: ``key``, ``name``, ``type``,
        ``required`` (bool), and ``values`` (list[str], only for STATIC_LIST
        type). Returns an empty list if the endpoint is unavailable (404)
        or returns an unexpected shape — graceful degradation so callers
        can fall back to parsing the 400 error body.
        """
        url = f"{self._config.tempo_api_base}/work-attributes"
        try:
            data = await self._request("GET", url, self._tempo_headers())
        except JiraTempoError as exc:
            status = getattr(exc, "status_code", None)
            if status == 404:
                logger.warning("Tempo work-attributes endpoint unavailable (404)")
                return []
            raise
        if not isinstance(data, list):
            logger.warning("Unexpected work-attributes response shape: %s", type(data).__name__)
            return []

        result: list[dict[str, Any]] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            key = str(item.get("key", item.get("id", "")))
            name = str(item.get("name", key))
            attr_type = str(item.get("type", item.get("valueType", "")))
            required = bool(item.get("required", False))
            values: list[str] = []
            # STATIC_LIST attributes expose possible values under "values".
            possible = item.get("values")
            if isinstance(possible, list):
                values = [
                    str(v.get("value", v)) if isinstance(v, dict) else str(v) for v in possible
                ]
            result.append(
                {
                    "key": key,
                    "name": name,
                    "type": attr_type,
                    "required": required,
                    "values": values,
                }
            )
        return result

    # --- Tempo worker key lookup ---

    async def find_worker_key(self, username: str | None = None) -> str:
        """Find Tempo worker key for a Jira username.

        Resolution order:
        1. TEMPO_WORKER_KEY env var (explicit override, skips API calls).
        2. Tempo 4 API: GET /workers?username=... — returns list of workers.
        3. Fallback for the PAT owner (``username`` is None or equals
           ``config.jira_user``): Jira REST API GET /myself — returns the
           ``key`` field (e.g. ``JIRAUSER2``).
        4. Fallback for any other user: Jira REST API GET /user/search
           — returns a list of matching users with ``key`` fields.

        The /workers endpoint is missing or returns 404 on some Tempo
        installations (e.g. on-prem Jira Data Center with restricted REST
        modules). The Jira fallbacks keep worker-key resolution working
        without the Tempo Teams API.

        ``/myself`` only returns the key of the **authenticated user** (the
        PAT owner), so it is only valid for the default user. For any other
        username we use ``/user/search?username=...`` which returns the
        correct per-user ``key``.

        Raises WorkerKeyResolutionError if all strategies fail. This
        prevents silent empty-result bugs where list_worklogs returns []
        because the wrong key was used.
        """
        import os

        # 1. Explicit env override — highest priority, no API calls.
        env_key = os.getenv("TEMPO_WORKER_KEY", "").strip()
        if env_key:
            return env_key

        target = username or self._config.jira_user

        # 2. Tempo /workers endpoint (UX-1: skip if known-unavailable).
        #    Cache is class-level so it persists across per-call instances.
        if JiraTempoClient._workers_endpoint_available is not False:
            url = f"{self._config.tempo_api_base}/workers"
            try:
                data = await self._request(
                    "GET", url, self._tempo_headers(), params={"username": target}
                )
                JiraTempoClient._workers_endpoint_available = True
                if isinstance(data, list) and data:
                    first = data[0]
                    if isinstance(first, dict):
                        key = first.get("key") or first.get("accountId") or first.get("id")
                        if key is not None:
                            return str(key)
            except JiraTempoError:
                if JiraTempoClient._workers_endpoint_available is None:
                    JiraTempoClient._workers_endpoint_available = False
                    # The user-visible WARNING (with fallback wording) is logged
                    # by _log_http_error() on the 404 itself; this is the
                    # debug-level companion so the fallback decision is
                    # traceable without surfacing twice at log level >= INFO.
                    logger.debug(
                        "Tempo /workers endpoint unavailable, using Jira REST "
                        "fallback for worker key resolution."
                    )

        # 3. Jira REST fallback.
        #    /myself returns the PAT owner's key — only valid for the
        #    default user. For any other username we must use /user/search
        #    so we resolve the correct per-user key.
        is_default_user = target == self._config.jira_user
        if is_default_user:
            myself_url = f"{self._config.jira_api_base}/myself"
            try:
                myself = await self._request("GET", myself_url, self._jira_headers())
            except JiraTempoError as exc:
                raise WorkerKeyResolutionError(
                    f"Could not resolve Tempo worker key for {target!r}: "
                    f"Tempo /workers endpoint unavailable and Jira /myself failed: {exc}. "
                    f"Set TEMPO_WORKER_KEY env var to the worker key (e.g. JIRAUSER2)."
                ) from exc
            key = myself.get("key") if isinstance(myself, dict) else None
            if key:
                return str(key)
            raise WorkerKeyResolutionError(
                f"Could not resolve Tempo worker key for {target!r}: "
                f"Tempo /workers endpoint unavailable and Jira /myself returned no key. "
                f"Set TEMPO_WORKER_KEY env var to the worker key (e.g. JIRAUSER2)."
            )

        # 4. Non-default user: Jira REST API user search — returns a list
        #    of matching users, each with a ``key`` field (e.g.
        #    ``JIRAUSER2``) which Tempo accepts as a worker key.
        #    Paginated for consistency with search_users(): /user/search can
        #    return a bare list with no envelope, so without paging a large
        #    user directory could silently truncate before the exact match.
        search_url = f"{self._config.jira_api_base}/user/search"
        try:
            results = await self._paginated_get(
                search_url,
                {"username": target},
                results_key="values",
                page_size=100,
                max_results=1000,
            )
        except JiraTempoError as exc:
            raise WorkerKeyResolutionError(
                f"Could not resolve Tempo worker key for {target!r}: "
                f"Tempo /workers endpoint unavailable and Jira user search failed: {exc}. "
                f"Set TEMPO_WORKER_KEY env var to the worker key (e.g. JIRAUSER2)."
            ) from exc

        if isinstance(results, list):
            # Prefer an exact match by username (``name``) or key.
            for user in results:
                if not isinstance(user, dict):
                    continue
                user_name = user.get("name", "")
                user_key = user.get("key", "")
                if user_name == target or user_key == target:
                    key = user.get("key")
                    if key:
                        return str(key)
            # No exact match — take the first result's key if present.
            if results and isinstance(results[0], dict):
                key = results[0].get("key")
                if key:
                    return str(key)

        raise WorkerKeyResolutionError(
            f"Could not resolve Tempo worker key for {target!r}: "
            f"Tempo /workers endpoint unavailable and Jira user search returned no match. "
            f"Set TEMPO_WORKER_KEY env var to the worker key (e.g. JIRAUSER2)."
        )

    # --- favorites (optional convenience) ---

    async def list_favorite_issues(self) -> list[dict[str, Any]]:
        """List favorite issues for the current user via Jira REST API.

        Uses the /user/favourites endpoint for issues. Returns list of
        {key, summary} dicts. Raises FavoritesEndpointUnavailableError if the endpoint is unavailable (404/other error).
        """
        url = f"{self._config.jira_api_base}/user/favourites"
        try:
            data = await self._request("GET", url, self._jira_headers())
        except JiraTempoError as exc:
            raise FavoritesEndpointUnavailableError(
                f"Favorite issues endpoint unavailable: {exc}"
            ) from exc
        if not isinstance(data, list):
            return []
        out: list[dict[str, Any]] = []
        for item in data:
            if isinstance(item, dict):
                key = item.get("key")
                fields = item.get("fields", {}) if isinstance(item.get("fields"), dict) else {}
                summary = fields.get("summary", "") if isinstance(fields, dict) else ""
                if key:
                    out.append({"key": key, "summary": summary})
        return out

    # --- User search & task listing ---

    async def search_users(self, query: str, max_results: int = 10) -> list[dict[str, Any]]:
        """Search Jira users by name, surname, or username.

        Returns list of dicts with: name, key, displayName, emailAddress, active.
        """
        url = f"{self._config.jira_api_base}/user/search"
        # /user/search returns a bare list (no pagination envelope); page
        # until a short/empty page is returned so large user sets are not
        # silently truncated.
        users = await self._paginated_get(
            url,
            {"username": query},
            results_key="values",
            page_size=max(1, max_results),
            max_results=max_results,
        )
        return [
            {
                "name": u.get("name", ""),
                "key": u.get("key", ""),
                "displayName": u.get("displayName", ""),
                "emailAddress": u.get("emailAddress", ""),
                "active": u.get("active", True),
            }
            for u in users
        ]

    async def list_user_tasks(
        self,
        username: str,
        *,
        status_filter: list[str] | None = None,
        max_results: int = 100,
    ) -> list[dict[str, Any]]:
        """Get tasks assigned to a user.

        Args:
            username: Jira username (e.g. 'jdoe').
            status_filter: if provided, only return tasks in these statuses.
            max_results: max number of tasks to return.

        Returns list of task dicts with: key, summary, status, statusCategory,
        duedate, priority, issuetype, project, projectKey, created, updated,
        comments (last 2), comment_count.
        """
        # JQL assignee accepts the Jira username directly (not the Jira key /
        # Tempo worker key). Quoting handles usernames with spaces.
        jql = f'assignee = "{username}"'
        if status_filter:
            # BUG-1: Translate Russian status names to language-independent
            # statusCategory names. If all filter values map successfully,
            # use statusCategory IN (...). If any value is unknown, fall back
            # to status IN (...) with the original values.
            mapped: list[str] = []
            all_mapped = True
            for s in status_filter:
                cat = _RU_STATUS_TO_CATEGORY.get(s)
                if cat is not None:
                    mapped.append(cat)
                else:
                    all_mapped = False
                    break
            if all_mapped and mapped:
                seen: set[str] = set()
                unique_cats: list[str] = []
                for c in mapped:
                    if c not in seen:
                        seen.add(c)
                        unique_cats.append(c)
                cats = ", ".join(f'"{c}"' for c in unique_cats)
                jql += f" AND statusCategory IN ({cats})"
            else:
                # At least one status_filter value has no entry in
                # _RU_STATUS_TO_CATEGORY, so statusCategory filtering cannot be
                # used. Log so the operator can see which statuses were not
                # covered and extend the mapping if needed.
                unmapped = [s for s in status_filter if _RU_STATUS_TO_CATEGORY.get(s) is None]
                logger.info(
                    "status_filter fallback to 'status IN (...)' — unmapped status values: %s",
                    unmapped,
                )
                statuses = ", ".join(f'"{s}"' for s in status_filter)
                jql += f" AND status IN ({statuses})"
        jql += " ORDER BY updated DESC"

        url = f"{self._config.jira_api_base}/search"
        # Paginate via startAt/total so users with >page-size assigned issues
        # are not silently truncated. ``max_results`` is now the TOTAL cap across
        # pages; the per-request page size is bounded to 100 (the Jira /search
        # server ceiling) so an unbounded pagination loop cannot pull thousands
        # of issues. Mirrors search_issues() cap semantics. (#2)
        capped_page = min(max_results, 100)
        issues = await self._paginated_get(
            url,
            {
                "jql": jql,
                "fields": "summary,status,duedate,comment,priority,issuetype,project,created,updated",
            },
            results_key="issues",
            page_size=capped_page,
            max_results=max_results,
        )

        tasks: list[dict[str, Any]] = []
        for issue in issues:
            if not isinstance(issue, dict):
                continue
            fields = issue.get("fields", {})
            if not isinstance(fields, dict):
                fields = {}
            status_obj = fields.get("status", {})
            if not isinstance(status_obj, dict):
                status_obj = {}
            priority_obj = fields.get("priority", {})
            if not isinstance(priority_obj, dict):
                priority_obj = {}
            issuetype_obj = fields.get("issuetype", {})
            if not isinstance(issuetype_obj, dict):
                issuetype_obj = {}
            project_obj = fields.get("project", {})
            if not isinstance(project_obj, dict):
                project_obj = {}
            comments_obj = fields.get("comment", {})
            if not isinstance(comments_obj, dict):
                comments_obj = {}
            comment_list = comments_obj.get("comments", [])
            if not isinstance(comment_list, list):
                comment_list = []

            # Extract last 2 comments (most recent last in Jira API); the
            # report renderers and docs describe the task cards as "last 2".
            recent_comments: list[dict[str, Any]] = []
            for c in comment_list[-2:]:
                if not isinstance(c, dict):
                    continue
                author_obj = c.get("author", {})
                author = author_obj.get("displayName", "?") if isinstance(author_obj, dict) else "?"
                body = c.get("body", "")
                created = c.get("created", "")
                recent_comments.append(
                    {
                        "author": author,
                        "body": str(body)[:200],
                        "created": created,
                    }
                )

            status_cat = status_obj.get("statusCategory", {})
            if not isinstance(status_cat, dict):
                status_cat = {}

            tasks.append(
                {
                    "key": issue.get("key", ""),
                    "summary": fields.get("summary", ""),
                    "status": status_obj.get("name", ""),
                    "statusCategory": status_cat.get("name", ""),
                    "statusCategoryKey": status_cat.get("key", ""),
                    "duedate": fields.get("duedate", ""),
                    "priority": priority_obj.get("name", ""),
                    "issuetype": issuetype_obj.get("name", ""),
                    "project": project_obj.get("name", ""),
                    "projectKey": project_obj.get("key", ""),
                    "created": fields.get("created", ""),
                    "updated": fields.get("updated", ""),
                    "comments": recent_comments,
                    "comment_count": len(comment_list),
                }
            )
        return tasks

    # --- JQL search (UX-5) ---

    async def search_issues(
        self,
        jql: str,
        fields: str = "summary,status,priority,duedate,assignee,issuetype,project,created,updated",
        max_results: int = 50,
        include_description: bool = False,
    ) -> list[dict[str, Any]]:
        """Search Jira issues via JQL (read-only GET /rest/api/2/search).

        include_description: opt-in flag — when True, ``description`` is added
        to the requested fields and included in each mapped issue. Defaults to
        False so list responses keep the compact contract (descriptions can be
        large and must not inflate list responses silently).
        """
        if not isinstance(jql, str) or not jql.strip():
            raise JiraTempoError("jql must be a non-empty string.")
        # R-7: ordered split/dedup — the always-appended extras must not
        # duplicate a name the caller already put in ``fields`` (a repeated
        # JQL field name is harmless on the wire but pollutes the request
        # shape and any test that counts names).
        names = [name.strip() for name in fields.split(",") if name.strip()]
        extras = ["description"] if include_description else []
        # Time-tracking triple is ALWAYS requested (issue #56): rows render
        # spent-vs-planned and created/updated so an agent can tell new work
        # from recurring work without re-reading each issue. Extra names in
        # ``fields`` still reach Jira; only the supported set is mapped out.
        extras += ["timespent", "timeoriginalestimate", "progress"]
        for extra in extras:
            if extra not in names:
                names.append(extra)
        fields = ",".join(names)
        # Cap the TOTAL result size at 100, but page through startAt/total
        # so the cap is honoured without early truncation on large result sets.
        capped_max = min(max_results, 100)
        url = f"{self._config.jira_api_base}/search"
        raw_issues = await self._paginated_get(
            url,
            {"jql": jql, "fields": fields},
            results_key="issues",
            page_size=capped_max,
            max_results=capped_max,
        )
        issues: list[dict[str, Any]] = []
        for issue in raw_issues:
            if not isinstance(issue, dict):
                continue
            fields_obj = issue.get("fields", {})
            if not isinstance(fields_obj, dict):
                fields_obj = {}
            status_obj = fields_obj.get("status", {})
            if not isinstance(status_obj, dict):
                status_obj = {}
            priority_obj = fields_obj.get("priority", {})
            if not isinstance(priority_obj, dict):
                priority_obj = {}
            issuetype_obj = fields_obj.get("issuetype", {})
            if not isinstance(issuetype_obj, dict):
                issuetype_obj = {}
            project_obj = fields_obj.get("project", {})
            if not isinstance(project_obj, dict):
                project_obj = {}
            assignee_obj = fields_obj.get("assignee", {})
            if not isinstance(assignee_obj, dict):
                assignee_obj = {}
            progress_obj = fields_obj.get("progress", {})
            if not isinstance(progress_obj, dict):
                progress_obj = {}
            mapped: dict[str, Any] = {
                "key": issue.get("key", ""),
                "summary": fields_obj.get("summary", ""),
                "status": status_obj.get("name", ""),
                "priority": priority_obj.get("name", ""),
                "duedate": fields_obj.get("duedate", ""),
                "assignee": assignee_obj.get("displayName", ""),
                "issuetype": issuetype_obj.get("name", ""),
                "project": project_obj.get("name", ""),
                "projectKey": project_obj.get("key", ""),
                "created": fields_obj.get("created", ""),
                "updated": fields_obj.get("updated", ""),
                # Issue #56: the time-tracking triple, always present so the
                # renderer can show spent-vs-planned per row.
                "timeSpentSeconds": _int_or_none(fields_obj.get("timespent")),
                "timeOriginalEstimateSeconds": _int_or_none(fields_obj.get("timeoriginalestimate")),
                "progressPercent": progress_obj.get("percent"),
            }
            if include_description:
                mapped["description"] = fields_obj.get("description", "")
            issues.append(mapped)
        return issues

    # --- Current user (UX-6) ---

    async def get_myself(self) -> dict[str, Any]:
        """Get info about the authenticated user (PAT owner).

        Returns dict with: name, displayName, emailAddress, key, active.
        """
        url = f"{self._config.jira_api_base}/myself"
        data = await self._request("GET", url, self._jira_headers())
        if not isinstance(data, dict):
            raise JiraTempoError("Unexpected response from /myself")
        return {
            "name": data.get("name", ""),
            "displayName": data.get("displayName", ""),
            "emailAddress": data.get("emailAddress", ""),
            "key": data.get("key", ""),
            "active": data.get("active", True),
        }
