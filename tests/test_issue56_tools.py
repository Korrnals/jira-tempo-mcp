"""Issue #56 (live tracking session, 2026-12): discovery + correction tools.

Covers the eight gaps as one wave:
- #1 batch ``attributes`` (validator, pass-through, required-attribute hint);
- #2 underscore key form surfaced in descriptions (docs; pinned here on the
  schema example text);
- #3 ``list_work_attributes`` (client normalization + handler rendering);
- #4 ``update_worklog`` (client PUT shape, handler validation, echo);
- #5 ``list_field_options`` + ``[type=...]`` in ``list_jira_fields``;
- #6 time-tracking triple / created in ``list_issues_by_jql`` + ``get_issue``;
- #8 ``list_projects`` / ``list_issue_types``.

Offline: httpx.MockTransport for client tests, AsyncMock for handlers.
"""

from __future__ import annotations

import json
from typing import Any, cast
from unittest.mock import AsyncMock

import httpx
import pytest

from jira_tempo_mcp.client import JiraTempoClient, JiraTempoError
from jira_tempo_mcp.config import Config
from jira_tempo_mcp.server import (
    TOOLS,
    _handle_create_worklogs,
    _handle_get_issue,
    _handle_list_field_options,
    _handle_list_issue_types,
    _handle_list_issues_by_jql,
    _handle_list_jira_fields,
    _handle_list_projects,
    _handle_list_work_attributes,
    _handle_update_worklog,
)
from jira_tempo_mcp.worklog_batch import ValidatedEntry, validate_batch_entries

TZ = "Europe/Moscow"


def _make_config(**overrides: Any) -> Config:
    defaults: dict[str, Any] = {
        "jira_base_url": "https://jira.test.example",
        "jira_user": "testuser",
        "jira_pat": "fake-pat-for-testing",
        "timezone": TZ,
    }
    defaults.update(overrides)
    return Config(**defaults)


def _client_with_transport(handler: Any) -> JiraTempoClient:
    client = JiraTempoClient(_make_config())
    client._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return client


def _json_body(request: httpx.Request) -> dict[str, Any]:
    return json.loads(request.content)


# --- #1 batch attributes ------------------------------------------------------


class TestBatchAttributes:
    def test_validated_entry_carries_attributes(self) -> None:
        entries = validate_batch_entries(
            [
                {
                    "issue_key": "PROJECT-100",
                    "time_spent": "1h",
                    "attributes": {"_Specialization_": "Devops"},
                }
            ],
            timezone=TZ,
        )
        assert entries == [
            ValidatedEntry(
                issue_key="PROJECT-100",
                seconds=3600,
                comment="",
                date_started=entries[0].date_started,
                attributes={"_Specialization_": "Devops"},
            )
        ]

    def test_missing_attributes_stay_none(self) -> None:
        entries = validate_batch_entries(
            [{"issue_key": "PROJECT-100", "time_spent": "1h"}], timezone=TZ
        )
        assert entries[0].attributes is None

    @pytest.mark.parametrize(
        ("bad_attrs", "needle"),
        [
            ({}, "non-empty object"),
            ("_Specialization_", "non-empty object"),
            ({"_A_": 5}, "values must be strings"),
            ({"  ": "x"}, "keys must be non-empty strings"),
        ],
    )
    def test_invalid_attributes_rejected_before_any_write(
        self, bad_attrs: Any, needle: str
    ) -> None:
        with pytest.raises(ValueError, match=needle):
            validate_batch_entries(
                [
                    {
                        "issue_key": "PROJECT-100",
                        "time_spent": "1h",
                        "attributes": bad_attrs,
                    }
                ],
                timezone=TZ,
            )

    async def test_handler_forwards_attributes_to_client(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.find_worker_key.return_value = "wk-testuser"
        mock.create_worklog.return_value = {"tempoWorklogId": "900"}
        result = await _handle_create_worklogs(
            {
                "entries": [
                    {
                        "issue_key": "PROJECT-100",
                        "time_spent": "2h",
                        "date_started": "2026-12-25",
                        "attributes": {"_Specialization_": "Devops"},
                    }
                ]
            },
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert "1 recorded" in result
        assert mock.create_worklog.await_args.kwargs["attributes"] == {"_Specialization_": "Devops"}

    async def test_required_attribute_hint_appended_on_failure(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.find_worker_key.return_value = "wk-testuser"
        err = JiraTempoError(
            "VALIDATION_FAILED: Work attribute 'Specialization' (_Specialization_) is required",
            status_code=400,
            response_body={"errors": {"_Specialization_": "Work attribute is required"}},
        )
        mock.create_worklog.side_effect = err
        mock.get_work_attributes.return_value = [
            {
                "key": "_Specialization_",
                "name": "Specialization",
                "type": "STATIC_LIST",
                "required": True,
                "values": ["Devops", "Support"],
            }
        ]
        result = await _handle_create_worklogs(
            {"entries": [{"issue_key": "PROJECT-100", "time_spent": "2h"}]},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert "1 failed" in result
        assert "_Specialization_" in result
        assert "Devops, Support" in result
        assert "Retry ONLY the failed entries" in result
        mock.get_work_attributes.assert_awaited_once()


# --- #4 update_worklog ---------------------------------------------------------


class TestUpdateWorklogClient:
    async def test_partial_payload_and_put_shape(self) -> None:
        seen: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["method"] = request.method
            seen["path"] = request.url.path
            seen["json"] = _json_body(request)
            return httpx.Response(200, json={"tempoWorklogId": 55, "timeSpentSeconds": 3600})

        client = _client_with_transport(handler)
        try:
            result = await client.update_worklog("55", time_spent_seconds=3600)
        finally:
            await client.aclose()
        assert seen["method"] == "PUT"
        assert seen["path"].endswith("/worklogs/55")
        assert seen["json"] == {"timeSpentSeconds": 3600}
        assert result["tempoWorklogId"] == 55

    async def test_comment_and_attributes_wrapped(self) -> None:
        seen: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["json"] = _json_body(request)
            return httpx.Response(200, json={})

        client = _client_with_transport(handler)
        try:
            await client.update_worklog(
                "55",
                comment="fixed",
                date_started="2026-12-25",
                attributes={"_Format_": "Remote"},
            )
        finally:
            await client.aclose()
        assert seen["json"] == {
            "comment": "fixed",
            "started": "2026-12-25",
            "attributes": {"_Format_": {"value": "Remote"}},
        }

    async def test_empty_change_set_never_hits_network(self) -> None:
        calls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(str(request.url))
            return httpx.Response(200, json={})

        client = _client_with_transport(handler)
        try:
            with pytest.raises(JiraTempoError, match="at least one"):
                await client.update_worklog("55")
        finally:
            await client.aclose()
        assert calls == []

    async def test_list_response_tolerated(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=[{"tempoWorklogId": 66}])

        client = _client_with_transport(handler)
        try:
            result = await client.update_worklog("66", comment="x")
        finally:
            await client.aclose()
        assert result == {"tempoWorklogId": 66}


class TestUpdateWorklogHandler:
    async def test_happy_path_echoes_changes(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.update_worklog.return_value = {
            "tempoWorklogId": 7,
            "timeSpentSeconds": 7200,
            "started": "2026-12-25",
            "comment": "corrected",
        }
        result = await _handle_update_worklog(
            {"worklog_id": "7", "time_spent": "2h"},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert "Updated worklog 7: time → 2h" in result
        mock.update_worklog.assert_awaited_once_with(
            "7", time_spent_seconds=7200, comment=None, date_started=None, attributes=None
        )

    async def test_no_changes_rejected(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match="at least one change"):
            await _handle_update_worklog({"worklog_id": "7"}, _make_config(), mock)
        mock.update_worklog.assert_not_awaited()

    @pytest.mark.parametrize(
        ("args", "needle"),
        [
            ({"worklog_id": "7", "time_spent": "0h"}, "must be positive"),
            ({"worklog_id": "7", "time_spent": "garbage"}, "Could not parse duration"),
            ({"worklog_id": "  "}, "non-empty"),
            ({"worklog_id": "7", "comment": 5}, "'comment' must be a string"),
            ({"worklog_id": "7", "date_started": "2026-13-45"}, "date_started"),
            ({"worklog_id": "7", "attributes": {}}, "non-empty object"),
            ({"worklog_id": "7", "attributes": {"_A_": 1}}, "string values"),
        ],
    )
    async def test_validation_is_loud(self, args: dict[str, Any], needle: str) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match=needle):
            await _handle_update_worklog(args, _make_config(), cast(JiraTempoClient, mock))
        mock.update_worklog.assert_not_awaited()

    async def test_iso_datetime_date_reduced(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.update_worklog.return_value = {}
        await _handle_update_worklog(
            {"worklog_id": "7", "date_started": "2026-12-25T09:00:00+0300"},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert mock.update_worklog.await_args.kwargs["date_started"] == "2026-12-25"


# --- #3 list_work_attributes ---------------------------------------------------


class TestListWorkAttributes:
    async def test_required_and_values_rendered(self) -> None:
        attrs = [
            {
                "key": "_Specialization_",
                "name": "Specialization",
                "type": "STATIC_LIST",
                "required": True,
                "values": ["Devops", "Support"],
            },
            {
                "key": "_Format_",
                "name": "Format of work",
                "type": "STATIC_LIST",
                "required": False,
                "values": [],
            },
        ]
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_work_attributes.return_value = attrs
        result = await _handle_list_work_attributes({}, _make_config(), cast(JiraTempoClient, mock))
        assert "_Specialization_ — Specialization [STATIC_LIST, required]" in result
        assert "values: [Devops, Support]" in result
        assert "_Format_ — Format of work [STATIC_LIST, optional]" in result

    async def test_empty_means_no_attributes_needed(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_work_attributes.return_value = []
        result = await _handle_list_work_attributes({}, _make_config(), cast(JiraTempoClient, mock))
        assert "No Tempo work attributes" in result

    def test_tool_registered(self) -> None:
        assert "list_work_attributes" in {t.name for t in TOOLS}


# --- #5 list_field_options + field type ---------------------------------------


class TestListFieldOptionsClient:
    async def test_dc_dict_shape(self) -> None:
        payload = {
            "projects": {
                "PROJ": {
                    "issues": [
                        {
                            "fields": {
                                "customfield_10001": {
                                    "allowedValues": [
                                        {"id": "10001", "value": "S (2 hours)"},
                                        {"id": "10002", "value": "M (8 hours)"},
                                    ]
                                }
                            }
                        }
                    ]
                }
            }
        }

        def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.params["projects"] == "PROJ"
            assert request.url.params["issuetypes"] == "Task"
            return httpx.Response(200, json=payload)

        client = _client_with_transport(handler)
        try:
            opts = await client.get_field_options("customfield_10001", "PROJ", "Task")
        finally:
            await client.aclose()
        assert opts == [
            {"id": "10001", "value": "S (2 hours)"},
            {"id": "10002", "value": "M (8 hours)"},
        ]

    async def test_legacy_list_shape(self) -> None:
        payload = {
            "projects": [
                {
                    "key": "PROJ",
                    "issuetypes": [
                        {
                            "name": "Task",
                            "fields": {
                                "customfield_10001": {
                                    "allowedValues": [{"id": "1", "value": "Alpha"}]
                                }
                            },
                        }
                    ],
                }
            ]
        }

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=payload)

        client = _client_with_transport(handler)
        try:
            opts = await client.get_field_options("customfield_10001", "PROJ", "Task")
        finally:
            await client.aclose()
        assert opts == [{"id": "1", "value": "Alpha"}]

    async def test_missing_field_is_empty_not_error(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"projects": {"PROJ": {"issues": []}}})

        client = _client_with_transport(handler)
        try:
            opts = await client.get_field_options("customfield_10001", "PROJ", "Task")
        finally:
            await client.aclose()
        assert opts == []


class TestListFieldOptionsHandler:
    async def test_renders_values_with_ids(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_field_options.return_value = [
            {"id": "10001", "value": "S (2 hours)"},
            {"id": "", "value": "No id"},
        ]
        result = await _handle_list_field_options(
            {"field_id": "customfield_10001", "project_key": "proj", "issue_type": "Task"},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert "S (2 hours) (id=10001)" in result
        assert "- No id" in result
        # project key normalized to upper before the call
        assert mock.get_field_options.await_args.args[1] == "PROJ"

    async def test_empty_result_explains_next_step(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_field_options.return_value = []
        result = await _handle_list_field_options(
            {"field_id": "customfield_10001", "project_key": "PROJ", "issue_type": "Task"},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert "no option list" in result
        assert "list_jira_fields" in result

    @pytest.mark.parametrize(
        ("args", "needle"),
        [
            ({"field_id": "custom field!", "project_key": "PROJ", "issue_type": "T"}, "field id"),
            (
                {"field_id": "customfield_1", "project_key": "9bad", "issue_type": "T"},
                "project key",
            ),
            ({"field_id": "customfield_1", "project_key": "PROJ", "issue_type": ""}, "issue_type"),
        ],
    )
    async def test_bad_input_rejected_locally(self, args: dict[str, Any], needle: str) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match=needle):
            await _handle_list_field_options(args, _make_config(), cast(JiraTempoClient, mock))
        mock.get_field_options.assert_not_awaited()


class TestListJiraFieldsTypeSuffix:
    async def test_type_marker_rendered(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.list_jira_fields.return_value = [
            {"id": "customfield_10001", "name": "Difficulty", "custom": True, "type": "option"},
            {"id": "customfield_10002", "name": "Plain", "custom": True, "type": ""},
        ]
        result = await _handle_list_jira_fields(
            {"custom_only": True}, _make_config(), cast(JiraTempoClient, mock)
        )
        assert "customfield_10001 — Difficulty [type=option]" in result
        assert "customfield_10002 — Plain" in result
        assert "[type=" not in result.split("customfield_10002")[1]


# --- #6 JQL rows + get_issue ----------------------------------------------------


class TestIssue56Readers:
    async def test_jql_rows_carry_created_and_time_pair(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.search_issues.return_value = [
            {
                "key": "PROJ-1",
                "summary": "New work",
                "status": "Open",
                "priority": "High",
                "duedate": "2026-12-31",
                "assignee": "u",
                "created": "2026-12-21T10:00:00.000+0300",
                "updated": "2026-12-28T10:00:00.000+0300",
                "timeSpentSeconds": 7200,
                "timeOriginalEstimateSeconds": 28800,
            }
        ]
        result = await _handle_list_issues_by_jql(
            {"jql": "project = PROJ"}, _make_config(), cast(JiraTempoClient, mock)
        )
        assert "created=2026-12-21" in result
        assert "updated=2026-12-28" in result
        assert "spent=2h/est=8h" in result

    async def test_jql_rows_unchanged_without_tracking_data(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.search_issues.return_value = [
            {
                "key": "PROJ-2",
                "summary": "No times",
                "status": "Open",
                "priority": "",
                "duedate": "",
                "assignee": "",
            }
        ]
        result = await _handle_list_issues_by_jql(
            {"jql": "project = PROJ"}, _make_config(), cast(JiraTempoClient, mock)
        )
        assert "created=" not in result
        assert "spent=" not in result

    async def test_get_issue_shows_created_estimate_lines(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_issue.return_value = {
            "key": "PROJ-3",
            "fields": {
                "summary": "S",
                "created": "2026-12-05T08:00:00.000+0300",
                "updated": "2026-12-19T08:00:00.000+0300",
                "timetracking": {"originalEstimate": "4h"},
            },
        }
        result = await _handle_get_issue(
            {"issue_key": "PROJ-3"}, _make_config(), cast(JiraTempoClient, mock)
        )
        assert "Created: 2026-12-05" in result
        assert "Updated: 2026-12-19" in result
        assert "Estimate: 4h" in result


class TestSearchIssuesTriple:
    async def test_time_fields_always_requested_and_mapped(self) -> None:
        seen: dict[str, str] = {}
        payload = {
            "issues": [
                {
                    "key": "PROJ-9",
                    "fields": {
                        "summary": "S",
                        "timespent": 3600,
                        "timeoriginalestimate": "14400",
                        "progress": {"percent": 25},
                    },
                }
            ],
            "total": 1,
            "startAt": 0,
        }

        def handler(request: httpx.Request) -> httpx.Response:
            seen.update(dict(request.url.params))
            return httpx.Response(200, json=payload)

        client = _client_with_transport(handler)
        try:
            issues = await client.search_issues("project = PROJ", fields="summary")
        finally:
            await client.aclose()
        for name in ("timespent", "timeoriginalestimate", "progress"):
            assert name in seen["fields"]
        assert issues[0]["timeSpentSeconds"] == 3600
        assert issues[0]["timeOriginalEstimateSeconds"] == 14400
        assert issues[0]["progressPercent"] == 25


# --- #8 project / issue-type discovery ------------------------------------------


class TestProjectDiscovery:
    async def test_list_projects_client_normalizes(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path.endswith("/rest/api/2/project")
            return httpx.Response(
                200,
                json=[
                    {
                        "key": "PROJ",
                        "id": "10000",
                        "name": "Project One",
                        "projectTypeKey": "software",
                    },
                    {"key": "OPS", "id": "10001", "name": "Ops"},
                ],
            )

        client = _client_with_transport(handler)
        try:
            projects = await client.list_projects()
        finally:
            await client.aclose()
        assert projects[0] == {
            "key": "PROJ",
            "id": "10000",
            "name": "Project One",
            "projectTypeKey": "software",
        }
        assert projects[1]["projectTypeKey"] == ""

    async def test_list_projects_handler_renders(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.list_projects.return_value = [
            {"key": "BETA", "id": "2", "name": "Bee", "projectTypeKey": "software"},
            {"key": "ALPHA", "id": "1", "name": "Aye", "projectTypeKey": ""},
        ]
        result = await _handle_list_projects({}, _make_config(), cast(JiraTempoClient, mock))
        assert "Jira projects (2):" in result
        assert result.index("ALPHA") < result.index("BETA")  # sorted by key
        assert "- ALPHA: Aye" in result
        assert "- BETA: Bee (software)" in result

    async def test_issue_types_client_dedupes(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path.endswith("/project/PROJ/statuses")
            return httpx.Response(
                200,
                json=[
                    {"issueTypes": [{"id": "1", "name": "Task"}, {"id": "2", "name": "Bug"}]},
                    {"issueTypes": [{"id": "1", "name": "Task"}]},
                ],
            )

        client = _client_with_transport(handler)
        try:
            types = await client.get_project_issue_types("PROJ")
        finally:
            await client.aclose()
        assert [t["name"] for t in types] == ["Task", "Bug"]

    async def test_issue_types_handler_renders(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_project_issue_types.return_value = [
            {"id": "10000", "name": "Task", "description": ""}
        ]
        result = await _handle_list_issue_types(
            {"project_key": "proj"}, _make_config(), cast(JiraTempoClient, mock)
        )
        assert "- Task (id=10000)" in result
        assert mock.get_project_issue_types.await_args.args[0] == "PROJ"

    async def test_issue_types_bad_key(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match="project_key"):
            await _handle_list_issue_types({"project_key": ""}, _make_config(), mock)


# --- schema text pins (#2) -------------------------------------------------------


class TestDescriptionPins:
    def test_batch_and_single_document_underscore_keys(self) -> None:
        by_name = {t.name: t for t in TOOLS}
        for name in ("create_worklog", "create_worklogs", "update_worklog"):
            desc = by_name[name].description or ""
            assert "_Attribute" in desc or "_Name_" in desc, name
        batch = by_name["create_worklogs"].description or ""
        assert "list_work_attributes" in batch
