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
    _format_worklog_details,
    _handle_create_worklog,
    _handle_create_worklogs,
    _handle_delete_worklog,
    _handle_get_issue,
    _handle_get_worklog,
    _handle_list_field_options,
    _handle_list_issue_types,
    _handle_list_issues_by_jql,
    _handle_list_jira_fields,
    _handle_list_projects,
    _handle_list_work_attributes,
    _handle_update_worklog,
)
from jira_tempo_mcp.utils import (
    _EXTRA_FIELD_KEY_RE,
    FIELD_ID_RE,
    validate_field_id,
    validate_project_key,
    validate_tempo_worklog_id,
    validate_worklog_attributes,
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
                    "attributes": {"_Specialization_": "Ops"},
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
                attributes={"_Specialization_": "Ops"},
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
                        "attributes": {"_Specialization_": "Ops"},
                    }
                ]
            },
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert "1 recorded" in result
        assert mock.create_worklog.await_args.kwargs["attributes"] == {"_Specialization_": "Ops"}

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
                "values": ["Ops", "Support"],
            }
        ]
        result = await _handle_create_worklogs(
            {"entries": [{"issue_key": "PROJECT-100", "time_spent": "2h"}]},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert "1 failed" in result
        assert "_Specialization_" in result
        assert "Ops, Support" in result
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

    async def test_empty_change_set_is_handler_gated_not_client_duplicated(self) -> None:
        # test-change: cause B — R-11 dedup removed the client-side empty-payload
        # raise (it duplicated the server handler's "needs at least one change"
        # ValueError with a divergent wording). The handler guard is now the
        # single source of truth (pinned by test_no_changes_rejected below,
        # unreachable-through assertion mock.update_worklog.assert_not_awaited).
        # This test pins the OTHER half: the client stays pure transport, so the
        # deleted guard must NOT come back.
        # TL verdict: APPROVED (2026-12-30, tech-lead) — handler path is the only
        # caller of client.update_worklog; validate_worklog_attributes rejects {},
        # so an empty payload is unreachable through the MCP surface and
        # test_no_changes_rejected keeps full rejection power (raises + assert_not_awaited).
        seen: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["method"] = request.method
            seen["json"] = _json_body(request)
            return httpx.Response(200, json={})

        client = _client_with_transport(handler)
        try:
            await client.update_worklog("55")
        finally:
            await client.aclose()
        assert seen["method"] == "PUT"
        assert seen["json"] == {}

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

    async def test_attribute_update_merges_over_stored_attrs(self) -> None:
        """SEC-3: a partial attribute update must preserve the other stored
        attributes (PUT replaces the map) — provided keys win per key."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_worklog.return_value = {
            "tempoWorklogId": 9,
            "attributes": {"_A_": {"value": "x"}, "_B_": {"value": "y"}},
        }
        mock.update_worklog.return_value = {}
        result = await _handle_update_worklog(
            {"worklog_id": "9", "attributes": {"_A_": "z"}},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        sent = mock.update_worklog.await_args.kwargs["attributes"]
        assert sent == {"_A_": "z", "_B_": "y"}
        assert "preserved: _B_" in result

    async def test_attribute_merge_falls_back_when_pre_read_fails(self) -> None:
        """SEC-3 best-effort: if the stored worklog cannot be read, send only
        the provided attributes and say so in the echo."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_worklog.side_effect = JiraTempoError("gone", status_code=404)
        mock.update_worklog.return_value = {}
        result = await _handle_update_worklog(
            {"worklog_id": "9", "attributes": {"_A_": "z"}},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        sent = mock.update_worklog.await_args.kwargs["attributes"]
        assert sent == {"_A_": "z"}
        assert "attribute merge skipped" in result

    async def test_no_attribute_update_no_pre_read(self) -> None:
        """The get_worklog pre-read runs ONLY when attributes are provided."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.update_worklog.return_value = {}
        await _handle_update_worklog(
            {"worklog_id": "9", "comment": "fixed"},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        mock.get_worklog.assert_not_awaited()

    async def test_empty_comment_echoes_cleared(self) -> None:
        """QA-13: comment='' is an EXPLICIT clear, not "absent": it passes the
        change-set guard, reaches the client as '', and the echo reads
        'comment → (cleared)' (the (set) branch must not fire)."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.update_worklog.return_value = {}
        result = await _handle_update_worklog(
            {"worklog_id": "7", "comment": ""}, _make_config(), cast(JiraTempoClient, mock)
        )
        assert result == "Updated worklog 7: comment → (cleared)"
        assert "(set)" not in result
        mock.update_worklog.assert_awaited_once_with(
            "7", time_spent_seconds=None, comment="", date_started=None, attributes=None
        )

    async def test_whitespace_attribute_key_rejected_no_call(self) -> None:
        """QA-13: a whitespace-only attribute key is rejected by the SHARED
        validator (R-3) before any network call — update_worklog must not
        smuggle '  ' through where create_worklog already rejects it."""
        mock = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match="keys must be non-empty strings"):
            await _handle_update_worklog(
                {"worklog_id": "7", "attributes": {"  ": "x"}},
                _make_config(),
                cast(JiraTempoClient, mock),
            )
        mock.update_worklog.assert_not_awaited()
        mock.get_worklog.assert_not_awaited()


# --- #3 list_work_attributes ---------------------------------------------------


class TestListWorkAttributes:
    async def test_required_and_values_rendered(self) -> None:
        attrs = [
            {
                "key": "_Specialization_",
                "name": "Specialization",
                "type": "STATIC_LIST",
                "required": True,
                "values": ["Ops", "Support"],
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
        assert "values: [Ops, Support]" in result
        assert "_Format_ — Format of work [STATIC_LIST, optional]" in result

    async def test_empty_means_no_attributes_needed(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_work_attributes.return_value = []
        result = await _handle_list_work_attributes({}, _make_config(), cast(JiraTempoClient, mock))
        assert "No Tempo work attributes" in result

    async def test_250_attributes_truncated_at_200(self) -> None:
        """SEC-6: rendered attribute rows are capped at 200 (sibling discipline
        of list_projects / list_field_options) — header states the TRUE total,
        exactly the first 200 attributes render, and the cap line names the
        number of hidden rows. The instructional footer stays last."""
        attrs = [
            {
                "key": f"_{i:03d}_",
                "name": f"A{i}",
                "type": "STATIC_LIST",
                "required": False,
                "values": [],
            }
            for i in range(250)
        ]
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_work_attributes.return_value = attrs
        result = await _handle_list_work_attributes({}, _make_config(), cast(JiraTempoClient, mock))
        lines = result.splitlines()
        assert lines[0] == "Tempo work attributes (250):"
        assert lines[-2] == "... and 50 more (truncated at 200)."
        # header + 200 attribute rows + cap notice + trailing footer line
        assert len(lines) == 1 + 200 + 1 + 1
        assert "- _000_ — A0 [STATIC_LIST, optional]" in lines
        assert "- _199_ — A199 [STATIC_LIST, optional]" in lines
        assert "- _200_" not in result
        assert "- _249_" not in result

    async def test_values_capped_at_20_with_ellipsis(self) -> None:
        """SEC-6: each attribute's inline allowed-values join is capped at 20
        values with a trailing ellipsis (mirrors the SEC-5 hint cap) — the
        hidden values never appear in the response."""
        attrs = [
            {
                "key": "_Big_",
                "name": "Big list",
                "type": "STATIC_LIST",
                "required": False,
                "values": [f"v{i:02d}" for i in range(1, 31)],
            }
        ]
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_work_attributes.return_value = attrs
        result = await _handle_list_work_attributes({}, _make_config(), cast(JiraTempoClient, mock))
        assert "values: [v01, v02" in result
        assert "v20" in result
        assert "…" in result
        assert "v21" not in result
        assert "v30" not in result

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

    async def test_absent_project_key_never_leaks_another_project(self) -> None:
        """R-1/SEC-7: the DC dict-shape must NOT fall back to an arbitrary
        other project — requesting PROJ when the payload only carries OTHER
        yields no options (honest empty), never OTHER's allowedValues."""
        payload = {
            "projects": {
                "OTHER": {
                    "issues": [
                        {
                            "fields": {
                                "customfield_10001": {
                                    "allowedValues": [{"id": "1", "value": "Leaked"}]
                                }
                            }
                        }
                    ]
                }
            }
        }

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=payload)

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

    async def test_250_options_truncated_at_200(self) -> None:
        """QA-06: the response surface is capped at 200 rows — header states
        the TRUE total, exactly the first 200 options render, and the cap
        line names the number of hidden rows."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_field_options.return_value = [{"value": f"v{i:03d}"} for i in range(250)]
        result = await _handle_list_field_options(
            {"field_id": "customfield_1", "project_key": "PROJ", "issue_type": "Task"},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        lines = result.splitlines()
        assert lines[0] == "Options for customfield_1 (PROJ/Task) — 250 value(s):"
        assert lines[-1] == "... and 50 more (truncated at 200)."
        assert len(lines) == 1 + 200 + 1
        assert "- v000" in lines
        assert "- v199" in lines
        assert "- v200" not in lines
        assert "- v249" not in lines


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
        # QA-12: exact full-block pin (sorted by lower(name); a field with an
        # empty type renders NO '[type=...]' suffix at all). The previous
        # `result.split("customfield_10002")[1]` negative assert was fragile:
        # it IndexErrored when the id vanished and only checked the text
        # AFTER the second id — anything prepended slipped through. Full
        # equality pins order, markers and the negative case in one assert.
        assert result == (
            "Jira fields (2):\n"
            "- customfield_10001 — Difficulty [type=option]\n"
            "- customfield_10002 — Plain"
        )

    async def test_option_array_differs_from_labels_components(self) -> None:
        """F-6 (real client normalization + handler rendering): a multi-select
        must read [type=array<option>] while labels/components read their own
        item types — the old bare [type=array] collided the three."""

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json=[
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
                ],
            )

        client = _client_with_transport(handler)
        try:
            result = await _handle_list_jira_fields({"custom_only": False}, _make_config(), client)
        finally:
            await client.aclose()
        assert result == (
            "Jira fields (3):\n"
            "- components — Components [system] [type=array<json>]\n"
            "- labels — Labels [system] [type=array<string>]\n"
            "- customfield_10100 — Team Pick [type=array<option>]"
        )
        assert "[type=array]" not in result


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

    async def test_jql_row_renders_pct_with_time_pair(self) -> None:
        """QA-04: progressPercent was fetched and mapped but never shown —
        it must render as pct=N% alongside the spent/est pair."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.search_issues.return_value = [
            {
                "key": "PROJ-4",
                "summary": "Tracked",
                "status": "Open",
                "priority": "",
                "duedate": "",
                "assignee": "",
                "timeSpentSeconds": 7200,
                "timeOriginalEstimateSeconds": 28800,
                "progressPercent": 25,
            }
        ]
        result = await _handle_list_issues_by_jql(
            {"jql": "project = PROJ"}, _make_config(), cast(JiraTempoClient, mock)
        )
        assert "spent=2h/est=8h" in result
        assert "pct=25%" in result

    async def test_pct_not_rendered_without_the_time_pair(self) -> None:
        """QA-04 boundary: a lone progressPercent without spent/est data
        renders nothing (no orphan pct column)."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.search_issues.return_value = [
            {
                "key": "PROJ-5",
                "summary": "No times",
                "status": "Open",
                "priority": "",
                "duedate": "",
                "assignee": "",
                "progressPercent": 25,
            }
        ]
        result = await _handle_list_issues_by_jql(
            {"jql": "project = PROJ"}, _make_config(), cast(JiraTempoClient, mock)
        )
        assert "pct=" not in result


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

    async def test_appended_triple_dedups_caller_fields(self) -> None:
        """R-7: names the caller already requested must not be duplicated by
        the always-appended triple — ordered split/dedup/join."""
        seen: dict[str, str] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen.update(dict(request.url.params))
            return httpx.Response(200, json={"issues": [], "total": 0, "startAt": 0})

        client = _client_with_transport(handler)
        try:
            await client.search_issues("project = PROJ", fields="summary,timespent,progress")
        finally:
            await client.aclose()
        names = seen["fields"].split(",")
        assert names.count("timespent") == 1
        assert names.count("progress") == 1
        assert names.count("summary") == 1
        assert "timeoriginalestimate" in names

    async def test_negative_seconds_clamp_to_none(self) -> None:
        """R-10: a negative spent/estimate (never real in Jira, possible in a
        corrupt payload) reads as no data, not a negative duration."""

        def handler(request: httpx.Request) -> httpx.Response:
            payload = {
                "issues": [
                    {
                        "key": "PROJ-9",
                        "fields": {
                            "summary": "S",
                            "timespent": -3600,
                            "timeoriginalestimate": "-60",
                        },
                    }
                ],
                "total": 1,
                "startAt": 0,
            }
            return httpx.Response(200, json=payload)

        client = _client_with_transport(handler)
        try:
            issues = await client.search_issues("project = PROJ", fields="summary")
        finally:
            await client.aclose()
        assert issues[0]["timeSpentSeconds"] is None
        assert issues[0]["timeOriginalEstimateSeconds"] is None

    async def test_caller_customfield_passthrough_exact_wire_fields(self) -> None:
        """QA-03: the caller's ``fields`` string reaches the WIRE unchanged in
        order, the triple is appended only for names not already present, and
        the final param carries zero duplicate names (R-7)."""
        seen: dict[str, str] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen.update(dict(request.url.params))
            return httpx.Response(200, json={"issues": [], "total": 0, "startAt": 0})

        client = _client_with_transport(handler)
        try:
            await client.search_issues("project = PROJ", fields="summary,customfield_10100")
        finally:
            await client.aclose()
        names = seen["fields"].split(",")
        # Exact contract: caller names first (order preserved), then the
        # always-requested triple in its fixed order.
        assert names == [
            "summary",
            "customfield_10100",
            "timespent",
            "timeoriginalestimate",
            "progress",
        ]
        assert "customfield_10100" in names
        assert len(names) == len(set(names))  # no duplicate field names on the wire

    async def test_caller_triple_member_whitespace_dedups(self) -> None:
        """QA-03 boundary: a triple member the caller already requested —
        even padded with whitespace — is stripped and NOT re-appended."""
        seen: dict[str, str] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen.update(dict(request.url.params))
            return httpx.Response(200, json={"issues": [], "total": 0, "startAt": 0})

        client = _client_with_transport(handler)
        try:
            await client.search_issues(
                "project = PROJ", fields="summary, progress ,customfield_10100"
            )
        finally:
            await client.aclose()
        names = seen["fields"].split(",")
        assert names.count("progress") == 1
        assert " progress " not in names  # whitespace-padded name normalised
        assert names == [
            "summary",
            "progress",
            "customfield_10100",
            "timespent",
            "timeoriginalestimate",
        ]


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

    async def test_list_projects_250_truncated_at_200(self) -> None:
        """QA-06: same cap discipline as list_field_options — header shows the
        true total (250), exactly 200 project lines render (sorted), and the
        cap line closes the block."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.list_projects.return_value = [
            {"key": f"PRJ{i:03d}", "id": str(i), "name": f"N{i}", "projectTypeKey": "software"}
            for i in range(250)
        ]
        result = await _handle_list_projects({}, _make_config(), cast(JiraTempoClient, mock))
        lines = result.splitlines()
        assert lines[0] == "Jira projects (250):"
        assert lines[-1] == "... and 50 more (truncated at 200)."
        assert len(lines) == 1 + 200 + 1
        assert "- PRJ000: N0 (software)" in lines
        assert "- PRJ199: N199 (software)" in lines
        assert "- PRJ200:" not in result
        assert "- PRJ249:" not in result

    async def test_250_issue_types_truncated_at_200(self) -> None:
        """SEC-6: same cap discipline as list_projects — header keeps the
        true total (250), exactly 200 issue-type lines render, and the cap
        line names the hidden rows."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_project_issue_types.return_value = [
            {"id": str(i), "name": f"T{i:03d}"} for i in range(250)
        ]
        result = await _handle_list_issue_types(
            {"project_key": "PROJ"}, _make_config(), cast(JiraTempoClient, mock)
        )
        lines = result.splitlines()
        assert lines[0] == "Issue types for PROJ (250):"
        assert lines[-1] == "... and 50 more (truncated at 200)."
        assert len(lines) == 1 + 200 + 1
        assert "- T000 (id=0)" in lines
        assert "- T199 (id=199)" in lines
        assert "(id=200)" not in result
        assert "(id=249)" not in result


# --- schema text pins (#2) -------------------------------------------------------


class TestDescriptionPins:
    def test_batch_and_single_document_underscore_keys(self) -> None:
        by_name = {t.name: t for t in TOOLS}
        for name in ("create_worklog", "create_worklogs", "update_worklog"):
            desc = by_name[name].description or ""
            assert "_Attribute" in desc or "_Name_" in desc, name
        batch = by_name["create_worklogs"].description or ""
        assert "list_work_attributes" in batch


# --- Review-wave fixes (issue #56 consolidated team review, 2026-12-29) ------


class TestWorklogIdPathInjection:
    """SEC-1: the worklog id is interpolated into {tempo}/worklogs/{id}
    with the bearer token attached — path-injection shapes ('../', '?',
    '#') must be rejected before ANY client call, on all three handlers."""

    @pytest.mark.parametrize("bad_id", ["../rest/api/2/user", "5?x=1"])
    async def test_get_worklog_rejects_injection(self, bad_id: str) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match="numeric Tempo worklog id"):
            await _handle_get_worklog(
                {"worklog_id": bad_id}, _make_config(), cast(JiraTempoClient, mock)
            )
        mock.get_worklog.assert_not_awaited()

    @pytest.mark.parametrize("bad_id", ["../rest/api/2/user", "5?x=1"])
    async def test_delete_worklog_rejects_injection(self, bad_id: str) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match="numeric Tempo worklog id"):
            await _handle_delete_worklog(
                {"worklog_id": bad_id}, _make_config(), cast(JiraTempoClient, mock)
            )
        mock.delete_worklog.assert_not_awaited()

    @pytest.mark.parametrize("bad_id", ["../rest/api/2/user", "5?x=1"])
    async def test_update_worklog_rejects_injection(self, bad_id: str) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match="numeric Tempo worklog id"):
            await _handle_update_worklog(
                {"worklog_id": bad_id, "time_spent": "1h"},
                _make_config(),
                cast(JiraTempoClient, mock),
            )
        mock.update_worklog.assert_not_awaited()
        mock.get_worklog.assert_not_awaited()

    async def test_numeric_id_passes_stripped(self) -> None:
        """Boundary: surrounding whitespace is tolerated (stripped), digits pass."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_worklog.return_value = {"tempoWorklogId": 42, "timeSpentSeconds": 60}
        result = await _handle_get_worklog(
            {"worklog_id": " 42 "}, _make_config(), cast(JiraTempoClient, mock)
        )
        mock.get_worklog.assert_awaited_once_with("42")
        assert "Worklog 42:" in result


class TestAttributesValidatorUnification:
    """R-3/SEC-4: ONE attributes validator across create_worklog,
    create_worklogs and update_worklog — the same bad inputs are rejected
    with the same message at all three surfaces, before any write."""

    BAD_ATTRS: list[tuple[Any, str]] = [
        ({}, "non-empty object"),
        ({"": "x"}, "keys must be non-empty strings"),
        ({"_A_": 123}, "values must be strings"),
        ({"_A_": "line\nbreak"}, "control characters"),
        ({"_A_": "tab\there"}, "control characters"),
        ("_Specialization_", "non-empty object"),
    ]

    @pytest.mark.parametrize(("bad_attrs", "needle"), BAD_ATTRS)
    async def test_single_create_rejects(self, bad_attrs: Any, needle: str) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match=needle):
            await _handle_create_worklog(
                {
                    "issue_key": "PROJECT-100",
                    "time_spent": "1h",
                    "attributes": bad_attrs,
                },
                _make_config(),
                cast(JiraTempoClient, mock),
            )
        mock.create_worklog.assert_not_awaited()

    @pytest.mark.parametrize(("bad_attrs", "needle"), BAD_ATTRS)
    async def test_batch_create_rejects(self, bad_attrs: Any, needle: str) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match=needle):
            await _handle_create_worklogs(
                {
                    "entries": [
                        {"issue_key": "PROJECT-100", "time_spent": "1h", "attributes": bad_attrs}
                    ]
                },
                _make_config(),
                cast(JiraTempoClient, mock),
            )
        mock.create_worklog.assert_not_awaited()
        mock.find_worker_key.assert_not_awaited()

    @pytest.mark.parametrize(("bad_attrs", "needle"), BAD_ATTRS)
    async def test_update_rejects(self, bad_attrs: Any, needle: str) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match=needle):
            await _handle_update_worklog(
                {"worklog_id": "7", "attributes": bad_attrs},
                _make_config(),
                cast(JiraTempoClient, mock),
            )
        mock.update_worklog.assert_not_awaited()
        mock.get_worklog.assert_not_awaited()

    async def test_valid_attributes_pass_all_three(self) -> None:
        """Boundary: the legitimate underscore form is accepted everywhere."""
        good = {"_Specialization_": "Ops"}
        mock = AsyncMock(spec=JiraTempoClient)
        mock.find_worker_key.return_value = "wk"
        mock.create_worklog.return_value = {"tempoWorklogId": "1"}
        # The create handler re-reads the worklog for the details echo — give
        # it a plain dict so the format helper does not hit a MagicMock.
        mock.get_worklog.return_value = {"tempoWorklogId": 1, "timeSpentSeconds": 3600}
        await _handle_create_worklog(
            {"issue_key": "PROJECT-100", "time_spent": "1h", "attributes": good},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert mock.create_worklog.await_args.kwargs["attributes"] == good
        mock.reset_mock()
        await _handle_create_worklogs(
            {"entries": [{"issue_key": "PROJECT-100", "time_spent": "1h", "attributes": good}]},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert mock.create_worklog.await_args.kwargs["attributes"] == good
        mock.reset_mock()
        mock.get_worklog.return_value = {"attributes": {}}
        mock.update_worklog.return_value = {}
        await _handle_update_worklog(
            {"worklog_id": "7", "attributes": good}, _make_config(), cast(JiraTempoClient, mock)
        )
        assert mock.update_worklog.await_args.kwargs["attributes"] == good


class TestBatchHintGating:
    """R-2/F-5/SEC-2: the batch required-attribute hint gates on the
    STATUS-CODE STRUCTURE (400 + attribute-shaped error body), never on a
    locale-fragile 'required' substring; ambiguous (network/5xx) outcomes
    are labelled OUTCOME UNKNOWN and never get the blanket retry advice."""

    @staticmethod
    def _entry() -> dict[str, Any]:
        return {"entries": [{"issue_key": "PROJECT-100", "time_spent": "2h"}]}

    async def test_network_failure_labels_outcome_unknown_no_retry_advice(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.find_worker_key.return_value = "wk"
        mock.create_worklog.side_effect = JiraTempoError("Connection reset by peer")
        result = await _handle_create_worklogs(
            self._entry(), _make_config(), cast(JiraTempoClient, mock)
        )
        assert "OUTCOME UNKNOWN" in result
        assert "list_worklogs" in result
        assert "Retry ONLY the failed entries" not in result
        mock.get_work_attributes.assert_not_awaited()

    async def test_5xx_failure_labels_outcome_unknown(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.find_worker_key.return_value = "wk"
        mock.create_worklog.side_effect = JiraTempoError(
            "API error 502: bad gateway", status_code=502, response_body="oops"
        )
        result = await _handle_create_worklogs(
            self._entry(), _make_config(), cast(JiraTempoClient, mock)
        )
        assert "OUTCOME UNKNOWN" in result
        assert "Retry ONLY the failed entries" not in result

    async def test_required_substring_without_attribute_400_gets_no_hint(self) -> None:
        """False-positive guard: 'required' in the text of a NON-400 error
        (or a 400 without an attribute-shaped body) triggers no hint read."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.find_worker_key.return_value = "wk"
        mock.create_worklog.side_effect = JiraTempoError(
            "Validation failed: Work attribute 'Specialization' is required",
            status_code=403,
        )
        result = await _handle_create_worklogs(
            self._entry(), _make_config(), cast(JiraTempoClient, mock)
        )
        assert "Required Tempo work attributes" not in result
        assert "OUTCOME UNKNOWN" not in result
        # Deterministic 4xx: the retry sentence still applies.
        assert "Retry ONLY the failed entries" in result
        mock.get_work_attributes.assert_not_awaited()

    async def test_mixed_batch_separates_ok_deterministic_ambiguous(self) -> None:
        """Boundary: one entry written, one ambiguous — the ambiguous one is
        labelled, the blanket retry advice is not offered, OK stays OK."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.find_worker_key.return_value = "wk"
        mock.create_worklog.side_effect = [
            {"tempoWorklogId": "5"},
            JiraTempoError("timeout"),
        ]
        result = await _handle_create_worklogs(
            {
                "entries": [
                    {"issue_key": "PROJECT-100", "time_spent": "1h"},
                    {"issue_key": "PROJECT-101", "time_spent": "1h"},
                ]
            },
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert "1 recorded, 1 failed" in result
        assert "OUTCOME UNKNOWN" in result
        assert "Retry ONLY the failed entries" not in result


class TestHintValueCapAndRedaction:
    """SEC-5: rendered attribute value lists are capped (20 + ellipsis) and
    pass the existing body redaction — no unbounded / token-bearing echo."""

    async def test_values_capped_and_secret_redacted(self) -> None:
        many = [f"v{i:02d}" for i in range(1, 26)]
        many[3] = "ghp_AAAAAAAAAAAAAAAA1111"
        attr_defs = [
            {
                "key": "_Big_",
                "name": "Big list",
                "type": "STATIC_LIST",
                "required": True,
                "values": many,
            }
        ]
        mock = AsyncMock(spec=JiraTempoClient)
        mock.find_worker_key.return_value = "wk"
        mock.create_worklog.side_effect = JiraTempoError(
            "400",
            status_code=400,
            response_body={"errors": {"_Big_": "Work attribute is required"}},
        )
        mock.get_work_attributes.return_value = attr_defs
        result = await _handle_create_worklog(
            {"issue_key": "PROJECT-100", "time_spent": "1h"},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert "v01" in result
        assert "v20" in result
        assert "v21" not in result
        assert "…" in result
        assert "ghp_AAAAAAAAAAAAAAAA1111" not in result
        assert "***REDACTED***" in result


class TestWorklogAttributeKeyRendering:
    """D1: get_worklog must show the exact WRITE-KEY form, not only the
    display name — the tool descriptions promise 'Name (_Internal_Name_)'."""

    def test_raw_key_rendered_with_display_name(self) -> None:
        wl = {
            "tempoWorklogId": "1",
            "timeSpentSeconds": 60,
            "attributes": {"_Foo_": {"value": "Bar"}, "Трудоемкость": {"value": "S"}},
        }
        out = _format_worklog_details(wl)
        assert "(_Foo_)" in out
        assert "Foo (_Foo_): Bar" in out
        # Display-name strip still applies, and the raw key rides along.
        assert "Трудоемкость (Трудоемкость): S" in out


class TestReaderHonestyText:
    """F-1/D3: the schema text must not over-promise — 'fields' is request
    shaping, not a columns promise; the spent/est pair renders only when the
    issue carries the data."""

    def test_jql_description_and_fields_schema_qualify(self) -> None:
        by_name = {t.name: t for t in TOOLS}
        desc = by_name["list_issues_by_jql"].description or ""
        assert "FETCHED for every row" in desc
        assert "renders only when the issue actually carries that data" in desc
        assert "extra names are fetched but not shown as columns" in desc
        schema = by_name["list_issues_by_jql"].input_schema or {}
        fields_desc = str(schema["properties"]["fields"]["description"])
        assert "ADDED TO THE REQUEST" in fields_desc
        assert "not a columns promise" in fields_desc
        assert "field names to return" not in fields_desc.lower()

    def test_get_issue_text_drops_9_field_claim(self) -> None:
        by_name = {t.name: t for t in TOOLS}
        schema = by_name["get_issue"].input_schema or {}
        ctf = str(schema["properties"]["include_custom_fields"]["description"])
        assert "9-field" not in ctf
        assert "fixed-field-set" in ctf


# --- QA-08 direct validator boundary units ---------------------------------------


class TestValidatorBoundaryUnits:
    """QA-08: boundary tables for the shared ``utils`` validators, at the
    function level (the handler suites above exercise them only through the
    tool surfaces). Every case pins the CONTRACT AS IMPLEMENTED in
    ``src/jira_tempo_mcp/utils.py`` — e.g. ``validate_tempo_worklog_id``
    accepts a digits-only *string* only and REJECTS int input, and
    ``validate_field_id`` preserves case while ``validate_project_key``
    upper-cases — no aspirational behaviour is asserted here.
    """

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("PROJ", "PROJ"),
            ("proj", "PROJ"),  # case-insensitive input, upper() output
            ("  proj  ", "PROJ"),  # surrounding whitespace stripped
            ("PR_J", "PR_J"),  # R-8: underscore is legal in a DC project key
            ("AB12", "AB12"),
            ("A" * 32, "A" * 32),  # 32 chars is inside the 2-32 window
        ],
    )
    def test_project_key_valid(self, raw: str, expected: str) -> None:
        assert validate_project_key(raw) == expected

    @pytest.mark.parametrize(
        ("raw", "needle"),
        [
            ("", "non-empty string"),
            ("   ", "non-empty string"),
            (None, "non-empty string"),  # Any-typed input, not a str
            (5, "non-empty string"),
            ("9BAD", "Invalid project key"),  # must start with a letter
            ("P", "Invalid project key"),  # 1 char is below the 2-32 window
            ("PRO-J", "Invalid project key"),  # dash is outside the grammar
            ("A" * 33, "Invalid project key"),  # over the 32-char cap
        ],
    )
    def test_project_key_invalid(self, raw: Any, needle: str) -> None:
        with pytest.raises(ValueError, match=needle):
            validate_project_key(raw)

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("customfield_10001", "customfield_10001"),
            ("summary", "summary"),
            (" summary ", "summary"),  # stripped
            ("Progress", "Progress"),  # case PRESERVED (no upper() here)
            ("com.vendor.plugin_field", "com.vendor.plugin_field"),  # dots legal
        ],
    )
    def test_field_id_valid(self, raw: str, expected: str) -> None:
        assert validate_field_id(raw) == expected

    @pytest.mark.parametrize(
        ("raw", "needle"),
        [
            ("", "non-empty string"),
            ("\t", "non-empty string"),  # whitespace-only
            (7, "non-empty string"),
            ("custom field!", "Invalid field id"),
            ("_lead", "Invalid field id"),  # must start with a letter
            ("9bad", "Invalid field id"),
        ],
    )
    def test_field_id_invalid(self, raw: Any, needle: str) -> None:
        with pytest.raises(ValueError, match=needle):
            validate_field_id(raw)

    def test_field_id_re_decoupled_from_extra_field_key_re(self) -> None:
        """R-9: FIELD_ID_RE is its own anchored constant. The old alias
        ``FIELD_ID_RE = _EXTRA_FIELD_KEY_RE`` let the field-id gate silently
        follow every extra_fields validator change; re-aliasing must stay red."""
        assert FIELD_ID_RE is not _EXTRA_FIELD_KEY_RE
        assert FIELD_ID_RE.pattern != _EXTRA_FIELD_KEY_RE.pattern
        assert FIELD_ID_RE.pattern.startswith("^")
        assert FIELD_ID_RE.pattern.endswith("$")
        # Anchored + fullmatch keeps the documented ValueError shape literal;
        # behaviour is unchanged (the parameterized tables above prove it).
        assert FIELD_ID_RE.fullmatch("customfield_10001")
        assert not FIELD_ID_RE.fullmatch("custom field!")

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("42", "42"),
            (" 42 ", "42"),  # whitespace tolerated, returned stripped
            ("0", "0"),
        ],
    )
    def test_worklog_id_valid(self, raw: Any, expected: str) -> None:
        assert validate_tempo_worklog_id(raw) == expected

    @pytest.mark.parametrize(
        "raw",
        [
            55,  # ACTUAL contract: digits-only STRING only — int is rejected
            42.0,
            True,
            None,
            "",
            "  ",
            "4 2",
            "1e3",
            "-7",
            "7x",
            "../rest/api/2/user",  # SEC-1 path-injection shapes
            "5?x=1",
            "5#frag",
            "١٢",  # Arabic-Indic digits — str.isdigit() accepts, ASCII check must reject
            "5²",  # superscript digit — same trap
        ],
    )
    def test_worklog_id_rejected(self, raw: Any) -> None:
        with pytest.raises(ValueError, match="numeric Tempo worklog id"):
            validate_tempo_worklog_id(raw)

    def test_attributes_none_passes_through(self) -> None:
        assert validate_worklog_attributes(None) is None

    def test_attributes_returns_the_same_mapping(self) -> None:
        """No-copy contract: the validated mapping is returned unchanged
        (same objects), mirroring validate_extra_fields."""
        attrs = {"_Specialization_": "Ops"}
        assert validate_worklog_attributes(attrs) is attrs

    def test_attributes_allow_empty_flag(self) -> None:
        """allow_empty=True is the only way an empty dict passes."""
        assert validate_worklog_attributes({}, allow_empty=True) == {}

    @pytest.mark.parametrize(
        ("attrs", "needle"),
        [
            ({}, "must be a non-empty object"),  # default allow_empty=False
            ("_Specialization_", "must be a non-empty object"),
            (5, "must be a non-empty object"),
            ({"": "x"}, "keys must be non-empty strings"),
            ({"  ": "x"}, "keys must be non-empty strings"),
            ({5: "x"}, "keys must be non-empty strings"),  # non-str key
            ({"_A_": 1}, "values must be strings"),
            ({"_A_": True}, "values must be strings"),  # bool is not a value
            ({"_A_": None}, "values must be strings"),
            ({"_A_": "a\nb"}, "control characters"),  # value, SEC-4
            ({"_A_\t": "v"}, "control characters"),  # key side too
        ],
    )
    def test_attributes_rejected(self, attrs: Any, needle: str) -> None:
        with pytest.raises(ValueError, match=needle):
            validate_worklog_attributes(attrs)
