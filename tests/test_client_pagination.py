"""Pagination tests for JiraTempoClient methods that use Jira startAt/total paging.

These tests mock the HTTP transport (httpx.MockTransport) so the client's
REAL pagination loop is exercised against synthetic multi-page responses —
no real network, no credentials, no AsyncMock of the client itself.

Covers:
- search_issues   (Jira /rest/api/2/search — {issues, startAt, maxResults, total} envelope)
- list_user_tasks (Jira /rest/api/2/search — same envelope, JQL assignee)
- search_users    (Jira /rest/api/2/user/search — bare list, no envelope)
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from jira_tempo_mcp.client import JiraTempoClient, JiraTempoError
from jira_tempo_mcp.config import Config


def _make_config() -> Config:
    return Config(
        jira_base_url="https://jira.test.example",
        jira_user="testuser",
        jira_pat="fake-pat-for-testing",
        timezone="Europe/Moscow",
    )


def _client_with_transport(handler) -> JiraTempoClient:
    """Build a real JiraTempoClient whose httpx calls are routed to `handler`.

    `handler` is a callable(request: httpx.Request) -> httpx.Response.
    """
    client = JiraTempoClient(_make_config())
    client._client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        timeout=30.0,
        verify=True,
        follow_redirects=False,
    )
    return client


def _issue(key: str) -> dict[str, Any]:
    """Minimal Jira issue dict that search_issues / list_user_tasks can parse."""
    return {
        "key": key,
        "fields": {
            "summary": f"Summary {key}",
            "status": {"name": "Open"},
            "priority": {"name": "Medium"},
            "issuetype": {"name": "Task"},
            "project": {"name": "P", "key": "P"},
            "duedate": "",
            "created": "",
            "updated": "",
        },
    }


# --- search_issues: {issues, startAt, maxResults, total} envelope -------------


@pytest.mark.asyncio
async def test_search_issues_single_page_returns_all() -> None:
    """total <= page size: one request, all issues returned."""
    issues = [_issue(f"PROJ-{i}") for i in range(3)]

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/rest/api/2/search")
        params = dict(request.url.params)
        assert params["startAt"] == "0"
        return httpx.Response(
            200,
            json={"issues": issues, "startAt": 0, "maxResults": 100, "total": 3},
        )

    client = _client_with_transport(handler)
    try:
        result = await client.search_issues("project = PROJ")
    finally:
        await client.aclose()
    assert len(result) == 3
    assert [r["key"] for r in result] == ["PROJ-0", "PROJ-1", "PROJ-2"]


@pytest.mark.asyncio
async def test_search_issues_multi_page_accumulates() -> None:
    """total > page size: accumulates across pages with correct startAt progression."""
    all_issues = [_issue(f"PROJ-{i}") for i in range(7)]
    seen_start_at: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        start_at = int(params["startAt"])
        seen_start_at.append(params["startAt"])
        # page_size is capped_max = min(max_results, 100) = 5 here.
        page = all_issues[start_at : start_at + 5]
        return httpx.Response(
            200,
            json={"issues": page, "startAt": start_at, "maxResults": 5, "total": 7},
        )

    client = _client_with_transport(handler)
    try:
        result = await client.search_issues("project = PROJ", max_results=5)
    finally:
        await client.aclose()
    assert len(result) == 5  # capped at max_results=5
    assert [r["key"] for r in result] == ["PROJ-0", "PROJ-1", "PROJ-2", "PROJ-3", "PROJ-4"]
    # First request always starts at 0.
    assert seen_start_at[0] == "0"


@pytest.mark.asyncio
async def test_search_issues_multi_page_no_cap_returns_all() -> None:
    """With a large max_results, pagination walks all pages without early stop."""
    all_issues = [_issue(f"PROJ-{i}") for i in range(7)]
    seen_start_at: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        start_at = int(dict(request.url.params)["startAt"])
        seen_start_at.append(dict(request.url.params)["startAt"])
        page = all_issues[start_at : start_at + 5]
        return httpx.Response(
            200,
            json={"issues": page, "startAt": start_at, "maxResults": 5, "total": 7},
        )

    client = _client_with_transport(handler)
    try:
        result = await client.search_issues("project = PROJ", max_results=100)
    finally:
        await client.aclose()
    assert len(result) == 7
    assert [r["key"] for r in result] == [f"PROJ-{i}" for i in range(7)]
    # Pages requested at startAt 0 and 5; third page not needed because 5+2 >= 7.
    assert seen_start_at == ["0", "5"]


@pytest.mark.asyncio
async def test_search_issues_empty_result() -> None:
    """total == 0: single request, returns empty list."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"issues": [], "startAt": 0, "maxResults": 100, "total": 0})

    client = _client_with_transport(handler)
    try:
        result = await client.search_issues("project = NOPE")
    finally:
        await client.aclose()
    assert result == []


# --- search_issues: include_description flag ---------------------------------


@pytest.mark.asyncio
async def test_search_issues_include_description_true() -> None:
    """include_description=True adds description to fields and to mapped issues."""
    seen_fields: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_fields.append(dict(request.url.params)["fields"])
        issue = dict(_issue("PROJ-0"))
        issue["fields"] = {
            **issue["fields"],  # type: ignore[dict-item]
            "description": "Full issue description text.",
        }
        return httpx.Response(
            200,
            json={"issues": [issue], "startAt": 0, "maxResults": 100, "total": 1},
        )

    client = _client_with_transport(handler)
    try:
        result = await client.search_issues("project = PROJ", include_description=True)
    finally:
        await client.aclose()
    assert "description" in seen_fields[0]
    assert len(result) == 1
    assert result[0]["description"] == "Full issue description text."


@pytest.mark.asyncio
async def test_search_issues_include_description_default_false() -> None:
    """Default call: no description in fields param, no description in mapped issues."""
    seen_fields: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_fields.append(dict(request.url.params)["fields"])
        issue = dict(_issue("PROJ-0"))
        # Server returns description even when it was not requested —
        # the mapping must NOT include it when the flag is False.
        issue["fields"] = {
            **issue["fields"],  # type: ignore[dict-item]
            "description": "Should be dropped.",
        }
        return httpx.Response(
            200,
            json={"issues": [issue], "startAt": 0, "maxResults": 100, "total": 1},
        )

    client = _client_with_transport(handler)
    try:
        result = await client.search_issues("project = PROJ")
    finally:
        await client.aclose()
    assert "description" not in seen_fields[0]
    assert len(result) == 1
    assert "description" not in result[0]


# --- list_user_tasks: same /search envelope, JQL assignee -------------------


@pytest.mark.asyncio
async def test_list_user_tasks_single_page() -> None:
    issues = [_issue(f"USR-{i}") for i in range(2)]

    def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        assert "assignee" in params["jql"]
        return httpx.Response(
            200,
            json={"issues": issues, "startAt": 0, "maxResults": 100, "total": 2},
        )

    client = _client_with_transport(handler)
    try:
        result = await client.list_user_tasks("alice")
    finally:
        await client.aclose()
    assert len(result) == 2
    assert [r["key"] for r in result] == ["USR-0", "USR-1"]


@pytest.mark.asyncio
async def test_list_user_tasks_multi_page_accumulates() -> None:
    """A user with more tasks than the server page size gets all of them, up to the cap.

    The client requests page_size=max_results (bounded to 100), but the server
    here returns only 2 per request (its own ceiling), so the client must follow
    the startAt/total paging until the cap is reached. max_results=4 == total so
    accumulation is observed across two pages.
    """
    all_issues = [_issue(f"USR-{i}") for i in range(4)]
    seen_start_at: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        start_at = int(dict(request.url.params)["startAt"])
        seen_start_at.append(dict(request.url.params)["startAt"])
        page = all_issues[start_at : start_at + 2]
        return httpx.Response(
            200,
            json={"issues": page, "startAt": start_at, "maxResults": 2, "total": 4},
        )

    client = _client_with_transport(handler)
    try:
        result = await client.list_user_tasks("alice", max_results=4)
    finally:
        await client.aclose()
    assert len(result) == 4
    assert [r["key"] for r in result] == ["USR-0", "USR-1", "USR-2", "USR-3"]
    # Pages requested at startAt 0 and 2; third not needed (2+2 >= 4).
    assert seen_start_at == ["0", "2"]


@pytest.mark.asyncio
async def test_list_user_tasks_cap_stops_pagination() -> None:
    """max_results is a hard total cap — pagination stops once it is reached.

    Regression guard for code-review #2: previously max_results was only the
    page size with no upper bound, so the client could page forever. Now an
    explicit small cap must truncate the result and never request a third page.
    """
    all_issues = [_issue(f"USR-{i}") for i in range(6)]
    requested_pages: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        start_at = int(dict(request.url.params)["startAt"])
        requested_pages.append(dict(request.url.params)["startAt"])
        page = all_issues[start_at : start_at + 2]
        return httpx.Response(
            200,
            json={"issues": page, "startAt": start_at, "maxResults": 2, "total": 6},
        )

    client = _client_with_transport(handler)
    try:
        result = await client.list_user_tasks("alice", max_results=2)
    finally:
        await client.aclose()
    # Cap honoured: exactly 2 returned, and only the first page was fetched.
    assert len(result) == 2
    assert [r["key"] for r in result] == ["USR-0", "USR-1"]
    assert requested_pages == ["0"]


@pytest.mark.asyncio
async def test_list_user_tasks_keeps_only_last_two_comments() -> None:
    """An issue with 3+ comments yields exactly the LAST 2 in the task dict.

    The task cards (render and docs) promise "last 2 comments" — the client
    is the single place that slices, so the render can never show more than
    the contract.
    """
    comments = [
        {
            "author": {"displayName": f"User{i}"},
            "body": f"Comment {i}",
            "created": "2026-06-20T10:00:00.000+0300",
        }
        for i in range(3)
    ]
    issue = _issue("USR-0")
    issue["fields"]["comment"] = {"comments": comments}  # type: ignore[dict-item]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"issues": [issue], "startAt": 0, "maxResults": 100, "total": 1},
        )

    client = _client_with_transport(handler)
    try:
        result = await client.list_user_tasks("alice")
    finally:
        await client.aclose()
    assert len(result) == 1
    bodies = [c["body"] for c in result[0]["comments"]]
    assert bodies == ["Comment 1", "Comment 2"]  # the last 2, oldest dropped
    assert result[0]["comment_count"] == 3  # total count is NOT sliced


@pytest.mark.asyncio
async def test_list_user_tasks_empty() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"issues": [], "startAt": 0, "maxResults": 100, "total": 0})

    client = _client_with_transport(handler)
    try:
        result = await client.list_user_tasks("nobody")
    finally:
        await client.aclose()
    assert result == []


# --- search_users: bare-list response shape (no envelope) --------------------


@pytest.mark.asyncio
async def test_search_users_single_page() -> None:
    users = [
        {"name": "alice", "key": "ALICE", "displayName": "Alice", "active": True},
        {"name": "bob", "key": "BOB", "displayName": "Bob", "active": True},
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/rest/api/2/user/search")
        return httpx.Response(200, json=users)

    client = _client_with_transport(handler)
    try:
        result = await client.search_users("a")
    finally:
        await client.aclose()
    assert len(result) == 2
    assert result[0]["name"] == "alice"


@pytest.mark.asyncio
async def test_search_users_empty() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[])

    client = _client_with_transport(handler)
    try:
        result = await client.search_users("zzz")
    finally:
        await client.aclose()
    assert result == []


# --- create_issue: POST /rest/api/2/issue ------------------------------------


@pytest.mark.asyncio
async def test_create_issue_happy_path() -> None:
    """POST payload carries project/summary/issuetype; response is normalized."""
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["payload"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            201,
            json={
                "id": "10001",
                "key": "DEVOPS-200",
                "self": "https://jira.test.example/rest/api/2/issue/10001",
            },
        )

    client = _client_with_transport(handler)
    try:
        result = await client.create_issue("devops", "Fix login flow")
    finally:
        await client.aclose()
    assert seen["path"].endswith("/rest/api/2/issue")
    fields = seen["payload"]["fields"]
    assert fields["project"] == {"key": "DEVOPS"}  # uppercased
    assert fields["summary"] == "Fix login flow"
    assert fields["issuetype"] == {"name": "Task"}  # default
    assert "parent" not in fields  # no parent_key -> no parent field
    assert result == {
        "key": "DEVOPS-200",
        "id": "10001",
        "self": "https://jira.test.example/rest/api/2/issue/10001",
    }


@pytest.mark.asyncio
async def test_create_issue_with_parent_includes_parent_field() -> None:
    """parent_key set -> 'parent': {'key': ...} present in the payload."""
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["payload"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(201, json={"id": "10002", "key": "DEVOPS-201", "self": "u"})

    client = _client_with_transport(handler)
    try:
        result = await client.create_issue(
            "DEVOPS",
            "Subtask: fix flaky test",
            description="Stabilise the suite",
            issuetype="Sub-task",
            parent_key="devops-100",
        )
    finally:
        await client.aclose()
    fields = seen["payload"]["fields"]
    assert fields["parent"] == {"key": "DEVOPS-100"}  # uppercased
    assert fields["issuetype"] == {"name": "Sub-task"}
    assert fields["description"] == "Stabilise the suite"
    assert result["key"] == "DEVOPS-201"


@pytest.mark.asyncio
async def test_create_issue_empty_project_raises() -> None:
    """Empty project_key is rejected client-side without an HTTP call."""
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(201, json={"id": "1", "key": "X-1", "self": "u"})

    client = _client_with_transport(handler)
    try:
        with pytest.raises(JiraTempoError, match="project_key must be a non-empty"):
            await client.create_issue("  ", "Some summary")
    finally:
        await client.aclose()
    assert calls == []  # no HTTP request reached the transport


@pytest.mark.asyncio
async def test_create_issue_empty_summary_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json={"id": "1", "key": "X-1", "self": "u"})

    client = _client_with_transport(handler)
    try:
        with pytest.raises(JiraTempoError, match="summary must be a non-empty"):
            await client.create_issue("DEVOPS", "")
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_create_issue_empty_issuetype_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json={"id": "1", "key": "X-1", "self": "u"})

    client = _client_with_transport(handler)
    try:
        with pytest.raises(JiraTempoError, match="issuetype must be a non-empty"):
            await client.create_issue("DEVOPS", "S", issuetype=" ")
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_create_issue_api_error_propagates() -> None:
    """HTTP 400 from Jira surfaces as JiraTempoError with the redacted body."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"errorMessages": ["issuetype not found"]})

    client = _client_with_transport(handler)
    try:
        with pytest.raises(JiraTempoError, match="400"):
            await client.create_issue("DEVOPS", "S", issuetype="NoSuchType")
    finally:
        await client.aclose()


# --- create_issue: estimate_hours / extra_fields ------------------------------


@pytest.mark.asyncio
async def test_create_issue_estimate_whole_hours_in_payload() -> None:
    """estimate_hours=4 lands as timetracking.originalEstimate '4h'."""
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["payload"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(201, json={"id": "1", "key": "DEVOPS-1", "self": "u"})

    client = _client_with_transport(handler)
    try:
        await client.create_issue("DEVOPS", "S", estimate_hours=4)
    finally:
        await client.aclose()
    assert seen["payload"]["fields"]["timetracking"] == {"originalEstimate": "4h"}


@pytest.mark.asyncio
async def test_create_issue_estimate_fractional_hours_as_minutes() -> None:
    """Fractional hours render as total minutes: 1.5 -> '90m'."""
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["payload"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(201, json={"id": "1", "key": "DEVOPS-1", "self": "u"})

    client = _client_with_transport(handler)
    try:
        await client.create_issue("DEVOPS", "S", estimate_hours=1.5)
    finally:
        await client.aclose()
    assert seen["payload"]["fields"]["timetracking"] == {"originalEstimate": "90m"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad",
    [
        0,
        -2,
        "4",
        True,
        float("nan"),
        float("inf"),
        10**400,  # B5: int -> float overflow -> ValueError("too large"), no crash
        0.001,  # B5: sub-minute estimate -> the 1-minute floor rejects it
        1e308,  # wave-2: finite but above the 1,000,000-hour bound -> "too large"
    ],
)
async def test_create_issue_estimate_invalid_raises_no_http(bad: Any) -> None:
    """Non-positive / non-numeric / non-finite / sub-minute estimates fail client-side."""
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(201, json={"id": "1", "key": "X-1", "self": "u"})

    client = _client_with_transport(handler)
    try:
        with pytest.raises(JiraTempoError, match="estimate_hours"):
            await client.create_issue("DEVOPS", "S", estimate_hours=bad)
    finally:
        await client.aclose()
    assert calls == []  # rejected before any HTTP call


@pytest.mark.asyncio
async def test_create_issue_extra_fields_merged_last_wins() -> None:
    """extra_fields merge into payload fields AFTER the base keys (last-wins)."""
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["payload"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(201, json={"id": "1", "key": "DEVOPS-1", "self": "u"})

    client = _client_with_transport(handler)
    try:
        await client.create_issue(
            "DEVOPS",
            "Base summary",
            extra_fields={
                "customfield_10100": {"value": "Bucket"},
                "summary": "Overridden summary",  # raw merge: base keys lose
            },
        )
    finally:
        await client.aclose()
    fields = seen["payload"]["fields"]
    assert fields["customfield_10100"] == {"value": "Bucket"}
    assert fields["summary"] == "Overridden summary"
    assert fields["project"] == {"key": "DEVOPS"}  # base keys still present


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "extra",
    [
        {"bad key!": "x"},
        {"1starts_digit": "x"},
        {"customfield_10100\n": "x"},  # B2: trailing newline -> fullmatch rejects
        {"f": None},
        {"f": [1, 2]},
        {"f": {}},  # E1: empty dict value
        {"f": {"inner": {"nested": 1}}},
        {"f": {"inner": None}},
        {"f": {"inner": [1]}},
        {"f": float("nan")},
        "not-a-dict",
    ],
)
async def test_create_issue_extra_fields_invalid_rejected_no_http(extra: Any) -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(201, json={"id": "1", "key": "X-1", "self": "u"})

    client = _client_with_transport(handler)
    try:
        with pytest.raises(JiraTempoError):
            await client.create_issue("DEVOPS", "S", extra_fields=extra)
    finally:
        await client.aclose()
    assert calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("identity_key", ["project", "issuetype", "parent"])
async def test_create_issue_identity_keys_in_extra_fields_rejected_no_http(
    identity_key: str,
) -> None:
    """B3: identity fields are owned by dedicated parameters, not extra_fields."""
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(201, json={"id": "1", "key": "X-1", "self": "u"})

    client = _client_with_transport(handler)
    try:
        with pytest.raises(JiraTempoError, match="use the dedicated parameter"):
            await client.create_issue("DEVOPS", "S", extra_fields={identity_key: {"key": "OTHER"}})
    finally:
        await client.aclose()
    assert calls == []  # rejected before any HTTP call


@pytest.mark.asyncio
async def test_create_issue_content_keys_stay_overridable() -> None:
    """B3 boundary: content keys (summary/description/timetracking) remain raw-merge."""
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["payload"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(201, json={"id": "1", "key": "DEVOPS-1", "self": "u"})

    client = _client_with_transport(handler)
    try:
        await client.create_issue(
            "DEVOPS",
            "Base",
            extra_fields={"summary": "Overridden", "timetracking": {"originalEstimate": "1h"}},
        )
    finally:
        await client.aclose()
    assert seen["payload"]["fields"]["summary"] == "Overridden"
    assert seen["payload"]["fields"]["timetracking"] == {"originalEstimate": "1h"}


# --- create_issue_link: POST /rest/api/2/issueLink ----------------------------


@pytest.mark.asyncio
async def test_create_issue_link_happy_path_payload() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["payload"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            201,
            json={"id": "10501", "self": "https://jira.test.example/rest/api/2/issueLink/10501"},
        )

    client = _client_with_transport(handler)
    try:
        result = await client.create_issue_link("Blocks", "devops-1", "devops-2")
    finally:
        await client.aclose()
    assert seen["path"].endswith("/rest/api/2/issueLink")
    assert seen["payload"] == {
        "type": {"name": "Blocks"},
        "inwardIssue": {"key": "DEVOPS-1"},  # uppercased
        "outwardIssue": {"key": "DEVOPS-2"},
    }
    assert result == {
        "id": "10501",
        "self": "https://jira.test.example/rest/api/2/issueLink/10501",
    }


@pytest.mark.asyncio
async def test_create_issue_link_empty_body_normalizes_to_empty_handles() -> None:
    """Jira answers 201 with an EMPTY body — result is {'id': '', 'self': ''}."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(201)

    client = _client_with_transport(handler)
    try:
        result = await client.create_issue_link("Blocks", "DEVOPS-1", "DEVOPS-2")
    finally:
        await client.aclose()
    assert result == {"id": "", "self": ""}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kwargs",
    [
        {"link_type": "", "inward_issue_key": "DEVOPS-1", "outward_issue_key": "DEVOPS-2"},
        {"link_type": "Blocks", "inward_issue_key": "  ", "outward_issue_key": "DEVOPS-2"},
        {"link_type": "Blocks", "inward_issue_key": "DEVOPS-1", "outward_issue_key": ""},
    ],
)
async def test_create_issue_link_empty_args_rejected_no_http(kwargs: dict[str, str]) -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(201)

    client = _client_with_transport(handler)
    try:
        with pytest.raises(JiraTempoError, match="must be a non-empty string"):
            await client.create_issue_link(**kwargs)  # type: ignore[arg-type]
    finally:
        await client.aclose()
    assert calls == []


@pytest.mark.asyncio
async def test_create_issue_link_api_error_propagates() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"errorMessages": ["link type not found"]})

    client = _client_with_transport(handler)
    try:
        with pytest.raises(JiraTempoError, match="400"):
            await client.create_issue_link("NoSuchType", "DEVOPS-1", "DEVOPS-2")
    finally:
        await client.aclose()


# --- list_jira_fields: GET /rest/api/2/field ---------------------------------


def _field(fid: str, name: str, custom: bool, schema_type: str | None = None) -> dict[str, Any]:
    item: dict[str, Any] = {"id": fid, "name": name, "custom": custom}
    if schema_type:
        item["schema"] = {"type": schema_type}
    return item


@pytest.mark.asyncio
async def test_list_jira_fields_custom_only_default() -> None:
    fields = [
        _field("summary", "Summary", False),
        _field("customfield_10100", "Complexity", True, schema_type="option"),
        _field("customfield_10101", "Classifier", True),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/rest/api/2/field")
        return httpx.Response(200, json=fields)

    client = _client_with_transport(handler)
    try:
        result = await client.list_jira_fields()
    finally:
        await client.aclose()
    # Issue #56: every entry carries the schema type ("" when Jira omits it).
    assert result == [
        {"id": "customfield_10100", "name": "Complexity", "custom": True, "type": "option"},
        {"id": "customfield_10101", "name": "Classifier", "custom": True, "type": ""},
    ]


@pytest.mark.asyncio
async def test_list_jira_fields_custom_only_false_returns_system_too() -> None:
    fields = [
        _field("summary", "Summary", False),
        _field("customfield_10100", "Complexity", True),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=fields)

    client = _client_with_transport(handler)
    try:
        result = await client.list_jira_fields(custom_only=False)
    finally:
        await client.aclose()
    assert [f["id"] for f in result] == ["summary", "customfield_10100"]
    assert result[0]["custom"] is False


@pytest.mark.asyncio
async def test_list_jira_fields_unexpected_shape_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": "dict"})

    client = _client_with_transport(handler)
    try:
        with pytest.raises(JiraTempoError, match="Unexpected response shape"):
            await client.list_jira_fields()
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_list_jira_fields_search_filters_by_id_and_name_case_insensitive() -> None:
    """C3: search matches id OR name, case-insensitive, before any sorting."""
    fields = [
        _field("summary", "Summary", False),
        _field("customfield_10100", "Complexity", True),
        _field("customfield_10250", "IT Service", True),
        _field("customfield_19999", "Unrelated", True),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=fields)

    client = _client_with_transport(handler)
    try:
        by_name = await client.list_jira_fields(search="complexity")  # lowercased needle
        by_id = await client.list_jira_fields(search="CustomField_10250")  # mixed-case needle
    finally:
        await client.aclose()
    assert by_name == [
        {"id": "customfield_10100", "name": "Complexity", "custom": True, "type": ""}
    ]
    assert by_id == [{"id": "customfield_10250", "name": "IT Service", "custom": True, "type": ""}]


@pytest.mark.asyncio
async def test_list_jira_fields_search_finds_target_beyond_400_cap() -> None:
    """C3: with 405 fields the needle past the 400-line cap is still found."""
    fields = [_field(f"customfield_{i:05d}", f"Filler field {i:03d}", True) for i in range(405)]
    target = _field("customfield_99999", "Complexity", True)
    fields.append(target)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=fields)

    client = _client_with_transport(handler)
    try:
        unfiltered = await client.list_jira_fields()
        filtered = await client.list_jira_fields(search="complexity")
    finally:
        await client.aclose()
    assert len(unfiltered) == 406  # the raw payload is NOT capped client-side
    assert filtered == [
        {"id": "customfield_99999", "name": "Complexity", "custom": True, "type": ""}
    ]
    # A needle matching nothing yields an empty list, not an error.
    client2 = _client_with_transport(handler)
    try:
        empty = await client2.list_jira_fields(search="no-such-field")
    finally:
        await client2.aclose()
    assert empty == []


@pytest.mark.asyncio
async def test_list_jira_fields_array_item_types_distinguished() -> None:
    """F-6: the client normalizes array schemas to array<items> labels so an
    option-array multi-select is distinguishable from labels/components and a
    bare array with no items info stays 'array'. Scalar types pass through.
    P3-1: unrecognized items shapes (list, number, blank) degrade to a bare
    'array' — never a str()-ed repr. P3-2: a null schema type reads as ''
    (no marker rendered), pinning the current behaviour."""
    fields = [
        {
            "id": "customfield_10100",
            "name": "Team Pick",
            "custom": True,
            "schema": {"type": "array", "items": "option"},
        },
        {
            "id": "labels",
            "name": "Labels",
            "custom": False,
            "schema": {"type": "array", "items": "string", "system": "labels"},
        },
        {
            "id": "components",
            "name": "Components",
            "custom": False,
            "schema": {"type": "array", "items": "json", "system": "components"},
        },
        {
            "id": "customfield_10101",
            "name": "Bare array",
            "custom": True,
            "schema": {"type": "array"},
        },
        {
            "id": "customfield_10102",
            "name": "Difficulty",
            "custom": True,
            "schema": {"type": "option"},
        },
        {
            "id": "customfield_10103",
            "name": "Dict items",
            "custom": True,
            "schema": {"type": "array", "items": {"type": "user"}},
        },
        {
            "id": "customfield_10104",
            "name": "List items",
            "custom": True,
            "schema": {"type": "array", "items": ["option"]},
        },
        {
            "id": "customfield_10105",
            "name": "Numeric items",
            "custom": True,
            "schema": {"type": "array", "items": 7},
        },
        {
            "id": "customfield_10106",
            "name": "Blank items",
            "custom": True,
            "schema": {"type": "array", "items": ""},
        },
        {
            "id": "customfield_10107",
            "name": "Null type",
            "custom": True,
            "schema": {"type": None},
        },
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=fields)

    client = _client_with_transport(handler)
    try:
        result = await client.list_jira_fields(custom_only=False)
    finally:
        await client.aclose()
    assert {f["id"]: f["type"] for f in result} == {
        "customfield_10100": "array<option>",
        "labels": "array<string>",
        "components": "array<json>",
        "customfield_10101": "array",
        "customfield_10102": "option",
        "customfield_10103": "array<user>",
        "customfield_10104": "array",
        "customfield_10105": "array",
        "customfield_10106": "array",
        "customfield_10107": "",
    }


# --- get_issue: include_custom_fields flag -----------------------------------


@pytest.mark.asyncio
async def test_get_issue_default_sends_fields_param() -> None:
    seen_params: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_params.append(dict(request.url.params))
        return httpx.Response(200, json={"key": "DEVOPS-1", "fields": {"summary": "S"}})

    client = _client_with_transport(handler)
    try:
        await client.get_issue("DEVOPS-1")
    finally:
        await client.aclose()
    assert "fields" in seen_params[0]  # compact fixed-field-set contract (D2)
    assert "customfield" not in seen_params[0]["fields"]
    # QA-01: pin the three #56 additions AT THE WIRE — test_bugs_and_ux mocks
    # the client and cannot catch a revert of this; a dropped name here fails
    # loudly instead of silently shrinking the requested field set.
    sent_names = [n.strip() for n in seen_params[0]["fields"].split(",")]
    for name in ("created", "updated", "timetracking"):
        assert name in sent_names, f"{name} missing from the default get_issue fields"


@pytest.mark.asyncio
async def test_get_issue_include_custom_fields_drops_fields_param() -> None:
    """include_custom_fields=True omits params.fields — Jira returns ALL fields."""
    seen_params: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_params.append(dict(request.url.params))
        return httpx.Response(
            200,
            json={
                "key": "DEVOPS-1",
                "fields": {"summary": "S", "customfield_10100": {"value": "M (16 hours)"}},
            },
        )

    client = _client_with_transport(handler)
    try:
        result = await client.get_issue("DEVOPS-1", include_custom_fields=True)
    finally:
        await client.aclose()
    assert "fields" not in seen_params[0]  # no filter — Jira returns everything
    assert result["fields"]["customfield_10100"] == {"value": "M (16 hours)"}


# --- add_issue_comment: POST /rest/api/2/issue/{key}/comment -----------------


@pytest.mark.asyncio
async def test_add_issue_comment_happy_path() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["payload"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            201,
            json={
                "id": "10500",
                "self": "https://jira.test.example/rest/api/2/issue/10001/comment/10500",
                "body": "Investigation started.",
            },
        )

    client = _client_with_transport(handler)
    try:
        result = await client.add_issue_comment("DEVOPS-100", "Investigation started.")
    finally:
        await client.aclose()
    assert seen["path"].endswith("/rest/api/2/issue/DEVOPS-100/comment")
    assert seen["payload"] == {"body": "Investigation started."}
    assert result == {
        "id": "10500",
        "self": "https://jira.test.example/rest/api/2/issue/10001/comment/10500",
        "body": "Investigation started.",
    }


@pytest.mark.asyncio
async def test_add_issue_comment_empty_rejected() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(201, json={"id": "1", "self": "u", "body": "x"})

    client = _client_with_transport(handler)
    try:
        with pytest.raises(JiraTempoError, match="comment must be a non-empty"):
            await client.add_issue_comment("DEVOPS-100", "   ")
    finally:
        await client.aclose()
    assert calls == []  # no HTTP request reached the transport


@pytest.mark.asyncio
async def test_add_issue_comment_api_error_propagates() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"errorMessages": ["Issue does not exist"]})

    client = _client_with_transport(handler)
    try:
        with pytest.raises(JiraTempoError, match="404"):
            await client.add_issue_comment("DEVOPS-999", "hello")
    finally:
        await client.aclose()
