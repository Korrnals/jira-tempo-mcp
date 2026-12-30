"""Issues #63/#64 (quarter-close gap, 2026-12-30): workflow + edit tools.

Closes the two live-session gaps:
- #63a ``list_issue_transitions`` (discovery, SEC-6 row cap 200);
- #63b ``transition_issue`` (owner-confirmed write; transition_id exact path,
  status_name resolution — ambiguous/not-found fail loudly with the capped
  candidate list; screen fields ride the POST, the comment is CHAINED via
  add_issue_comment after the 204 — review P2-3);
- #64 ``update_issue`` (PUT /issue/{key}, same extra_fields validation as
  create_issue: identity keys rejected, empty mapping rejected).

Offline: httpx.MockTransport for client wire tests, AsyncMock for handlers
(same contracts as tests/test_issue56_tools.py — no sleeps, asyncio auto).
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
    _handle_list_issue_transitions,
    _handle_transition_issue,
    _handle_update_issue,
)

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


TRANSITIONS_OK: list[dict[str, Any]] = [
    {
        "id": "11",
        "name": "Start Progress",
        "to": {
            "id": "3",
            "name": "In Progress",
            "category": {"name": "In Progress", "key": "indeterminate"},
        },
    },
    {
        "id": "21",
        "name": "Stop Progress",
        "to": {"id": "2", "name": "To Do", "category": {"name": "To Do", "key": "new"}},
    },
    {
        "id": "41",
        "name": "Close Issue",
        "to": {"id": "6", "name": "Done", "category": {"name": "Done", "key": "done"}},
    },
]


# --- client: list_issue_transitions ----------------------------------------


class TestListTransitionsClient:
    async def test_normalizes_transition_list(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            assert request.method == "GET"
            assert request.url.path.endswith("/issue/DEVOPS-100/transitions")
            return httpx.Response(200, json={"transitions": TRANSITIONS_OK + ["junk"]})

        client = _client_with_transport(handler)
        try:
            result = await client.list_issue_transitions("DEVOPS-100")
        finally:
            await client.aclose()
        # Non-dict entries are dropped, dict order preserved.
        assert [t["id"] for t in result] == ["11", "21", "41"]

    async def test_missing_key_returns_empty(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={})

        client = _client_with_transport(handler)
        try:
            assert await client.list_issue_transitions("DEVOPS-100") == []
        finally:
            await client.aclose()

    async def test_error_propagates(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                404, json={"errorMessages": ["Issue Does Not Exist"], "errors": {}}
            )

        client = _client_with_transport(handler)
        try:
            with pytest.raises(JiraTempoError, match="404"):
                await client.list_issue_transitions("DEVOPS-100")
        finally:
            await client.aclose()


# --- client: transition_issue wire shape ------------------------------------


class TestTransitionIssueClient:
    async def test_post_shape_id_only(self) -> None:
        seen: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["method"] = request.method
            seen["path"] = request.url.path
            seen["json"] = _json_body(request)
            return httpx.Response(204)

        client = _client_with_transport(handler)
        try:
            await client.transition_issue("DEVOPS-100", "41")
        finally:
            await client.aclose()
        assert seen["method"] == "POST"
        assert seen["path"].endswith("/issue/DEVOPS-100/transitions")
        assert seen["json"] == {"transition": {"id": "41"}}

    async def test_fields_ride_the_payload_and_no_comment_block(self) -> None:
        """Review P2-3: the unverified Jira DC ``update.comment`` shape is NOT
        sent — the payload carries the transition id and screen fields only;
        the comment is chained via add_issue_comment by the handler."""
        seen: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["json"] = _json_body(request)
            return httpx.Response(204)

        client = _client_with_transport(handler)
        try:
            await client.transition_issue(
                "DEVOPS-100",
                "41",
                fields={
                    "resolution": {"name": "Done"},
                    "resolutiondate": "2026-12-30T00:00:00.000+0300",
                },
            )
        finally:
            await client.aclose()
        assert seen["json"] == {
            "transition": {"id": "41"},
            "fields": {
                "resolution": {"name": "Done"},
                "resolutiondate": "2026-12-30T00:00:00.000+0300",
            },
        }
        assert "update" not in seen["json"]

    async def test_empty_transition_id_rejected_before_http(self) -> None:
        seen: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["called"] = True
            return httpx.Response(204)

        client = _client_with_transport(handler)
        try:
            with pytest.raises(JiraTempoError, match="non-empty string"):
                await client.transition_issue("DEVOPS-100", "  ")
        finally:
            await client.aclose()
        assert seen == {}


# --- client: update_issue wire shape -----------------------------------------


class TestUpdateIssueClient:
    async def test_put_shape(self) -> None:
        seen: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["method"] = request.method
            seen["path"] = request.url.path
            seen["json"] = _json_body(request)
            return httpx.Response(204)

        client = _client_with_transport(handler)
        try:
            await client.update_issue("DEVOPS-100", {"duedate": "2027-01-15"})
        finally:
            await client.aclose()
        assert seen["method"] == "PUT"
        assert seen["path"].endswith("/issue/DEVOPS-100")
        assert seen["json"] == {"fields": {"duedate": "2027-01-15"}}

    async def test_identity_key_rejected_before_http(self) -> None:
        seen: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["called"] = True
            return httpx.Response(204)

        client = _client_with_transport(handler)
        try:
            with pytest.raises(JiraTempoError, match="overrides an identity field"):
                await client.update_issue("DEVOPS-100", {"project": {"key": "OTHER"}})
        finally:
            await client.aclose()
        assert seen == {}

    async def test_empty_mapping_rejected_before_http(self) -> None:
        seen: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["called"] = True
            return httpx.Response(204)

        client = _client_with_transport(handler)
        try:
            with pytest.raises(JiraTempoError, match="non-empty mapping"):
                await client.update_issue("DEVOPS-100", {})
        finally:
            await client.aclose()
        assert seen == {}


# --- handler: list_issue_transitions -----------------------------------------


class TestListTransitionsHandler:
    async def test_renders_id_name_to_category_and_footer(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.list_issue_transitions.return_value = TRANSITIONS_OK
        result = await _handle_list_issue_transitions(
            {"issue_key": "DEVOPS-100"}, _make_config(), cast(JiraTempoClient, mock)
        )
        assert "Transitions for DEVOPS-100 (3):" in result
        assert "- id=41 — Close Issue → Done [Done]" in result
        assert "- id=11 — Start Progress → In Progress [In Progress]" in result
        assert "- id=21 — Stop Progress → To Do [To Do]" in result
        assert "transition_issue" in result  # footer hint

    async def test_empty_explains_final_state(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.list_issue_transitions.return_value = []
        result = await _handle_list_issue_transitions(
            {"issue_key": "DEVOPS-100"}, _make_config(), cast(JiraTempoClient, mock)
        )
        assert "No transitions are available" in result

    async def test_list_render_sanitizes_names_and_newlines(self) -> None:
        """Review P1-1 + P3(b): token-shaped transition names are masked and
        CR/LF in a name can never forge extra report lines — the row count
        stays exactly what the cap math says."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.list_issue_transitions.return_value = [
            {
                "id": "11",
                "name": "Start\nskipped progress ghp_FFFFFFFFFFFF1234",
                "to": {"name": "In Progress", "category": {"name": "In Progress", "key": "x"}},
            },
            {
                "id": "41",
                "name": "Close",
                "to": {"name": "Done", "category": {"name": "Done", "key": "done"}},
            },
        ]
        result = await _handle_list_issue_transitions(
            {"issue_key": "DEVOPS-100"}, _make_config(), cast(JiraTempoClient, mock)
        )
        assert "ghp_FFFFFFFFFFFF1234" not in result
        assert "***REDACTED***" in result
        # header + 2 rows + footer (the embedded newline must NOT add a row)
        assert len(result.splitlines()) == 4
        assert "Start skipped progress" in result

    async def test_205_transitions_truncated_at_200(self) -> None:
        """SEC-6 sibling cap: header keeps the true total, exactly 200 rows
        render, the cap line names the hidden count, footer stays last."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.list_issue_transitions.return_value = [
            {
                "id": str(i),
                "name": f"T{i}",
                "to": {"name": f"S{i}", "category": {"name": "Done", "key": "done"}},
            }
            for i in range(205)
        ]
        result = await _handle_list_issue_transitions(
            {"issue_key": "DEVOPS-100"}, _make_config(), cast(JiraTempoClient, mock)
        )
        lines = result.splitlines()
        assert lines[0] == "Transitions for DEVOPS-100 (205):"
        assert lines[-2] == "... and 5 more (truncated at 200)."
        # header + 200 rows + cap notice + footer
        assert len(lines) == 1 + 200 + 1 + 1
        assert "- id=199 — T199 → S199 [Done]" in lines
        assert "- id=200" not in result


# --- handler: transition_issue -------------------------------------------------


class TestTransitionIssueHandler:
    async def test_transition_id_path_executes_directly(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_issue.return_value = {"fields": {"status": {"name": "Done"}}}
        result = await _handle_transition_issue(
            {"issue_key": "DEVOPS-100", "transition_id": "41"},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        mock.list_issue_transitions.assert_not_awaited()
        assert mock.transition_issue.await_args.args == ("DEVOPS-100", "41")
        assert "Transitioned DEVOPS-100 (transition 41)." in result
        assert "Status now: Done" in result

    async def test_status_name_resolves_via_discovery_case_insensitive(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.list_issue_transitions.return_value = TRANSITIONS_OK
        mock.get_issue.return_value = {"fields": {}}
        await _handle_transition_issue(
            {"issue_key": "DEVOPS-100", "status_name": "done"},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert mock.transition_issue.await_args.args == ("DEVOPS-100", "41")

    async def test_status_name_matches_transition_name_too(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.list_issue_transitions.return_value = TRANSITIONS_OK
        mock.get_issue.return_value = {"fields": {}}
        await _handle_transition_issue(
            {"issue_key": "DEVOPS-100", "status_name": "close issue"},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert mock.transition_issue.await_args.args == ("DEVOPS-100", "41")

    async def test_transition_id_wins_over_status_name(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_issue.return_value = {"fields": {}}
        await _handle_transition_issue(
            {"issue_key": "DEVOPS-100", "transition_id": "11", "status_name": "Done"},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        mock.list_issue_transitions.assert_not_awaited()
        assert mock.transition_issue.await_args.args[1] == "11"

    async def test_ambiguous_status_name_fails_with_candidates(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.list_issue_transitions.return_value = [
            {
                "id": "31",
                "name": "Done",
                "to": {"name": "Done", "category": {"name": "Done", "key": "done"}},
            },
            {
                "id": "41",
                "name": "Close Issue",
                "to": {"name": "Done", "category": {"name": "Done", "key": "done"}},
            },
        ]
        with pytest.raises(ValueError, match="matches 2 transitions") as excinfo:
            await _handle_transition_issue(
                {"issue_key": "DEVOPS-100", "status_name": "Done"},
                _make_config(),
                cast(JiraTempoClient, mock),
            )
        assert "id=31" in str(excinfo.value)
        assert "id=41" in str(excinfo.value)
        mock.transition_issue.assert_not_awaited()

    async def test_unknown_status_name_fails_with_available_list(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.list_issue_transitions.return_value = TRANSITIONS_OK
        with pytest.raises(ValueError, match="No transition for DEVOPS-100 matches") as excinfo:
            await _handle_transition_issue(
                {"issue_key": "DEVOPS-100", "status_name": "Archived"},
                _make_config(),
                cast(JiraTempoClient, mock),
            )
        message = str(excinfo.value)
        assert "Close Issue → Done" in message
        assert "Start Progress → In Progress" in message
        mock.transition_issue.assert_not_awaited()

    async def test_available_list_capped_at_20(self) -> None:
        """Review P2-1: the fail-loud available list is bounded (cap 20 +
        explicit tail line), same doctrine as the discovery render."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.list_issue_transitions.return_value = [
            {
                "id": str(i),
                "name": f"T{i}",
                "to": {"name": f"S{i}", "category": {"name": "Other", "key": "new"}},
            }
            for i in range(25)
        ]
        with pytest.raises(ValueError) as excinfo:
            await _handle_transition_issue(
                {"issue_key": "DEVOPS-100", "status_name": "Absent"},
                _make_config(),
                cast(JiraTempoClient, mock),
            )
        message = str(excinfo.value)
        assert "... and 5 more (truncated at 20)." in message
        assert message.count("id=") == 20
        mock.transition_issue.assert_not_awaited()

    async def test_candidates_list_capped_at_20(self) -> None:
        """Review P2-1: an ambiguous match against a fat workflow still renders
        at most 20 candidates with the truncation tail."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.list_issue_transitions.return_value = [
            {
                "id": str(i),
                "name": f"Done {i}",
                "to": {"name": "Done", "category": {"name": "Done", "key": "done"}},
            }
            for i in range(30)
        ]
        with pytest.raises(ValueError, match="matches 30 transitions") as excinfo:
            await _handle_transition_issue(
                {"issue_key": "DEVOPS-100", "status_name": "Done"},
                _make_config(),
                cast(JiraTempoClient, mock),
            )
        message = str(excinfo.value)
        assert "... and 10 more (truncated at 20)." in message
        assert message.count("id=") == 20
        mock.transition_issue.assert_not_awaited()

    async def test_no_selector_rejected_before_any_call(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match="Provide 'transition_id' or 'status_name'"):
            await _handle_transition_issue(
                {"issue_key": "DEVOPS-100"}, _make_config(), cast(JiraTempoClient, mock)
            )
        mock.transition_issue.assert_not_awaited()
        mock.list_issue_transitions.assert_not_awaited()

    async def test_bad_issue_key_rejected(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match="Invalid issue key"):
            await _handle_transition_issue(
                {"issue_key": "lowercase-1", "transition_id": "41"},
                _make_config(),
                cast(JiraTempoClient, mock),
            )
        mock.transition_issue.assert_not_awaited()

    async def test_invalid_fields_shape_rejected_before_write(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match="scalar or a flat dict"):
            await _handle_transition_issue(
                {
                    "issue_key": "DEVOPS-100",
                    "transition_id": "41",
                    "fields": {"resolution": ["Done"]},
                },
                _make_config(),
                cast(JiraTempoClient, mock),
            )
        mock.transition_issue.assert_not_awaited()

    async def test_comment_chained_after_transition_and_fields_forwarded(self) -> None:
        """Review P2-3: comment does NOT ride the transition POST — it is
        chained through the proven add_issue_comment AFTER the 204, and the
        success echo names it only once that call confirmed."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_issue.return_value = {"fields": {}}
        result = await _handle_transition_issue(
            {
                "issue_key": "DEVOPS-100",
                "transition_id": "41",
                "comment": "executed",
                "fields": {"resolution": {"name": "Done"}, "resolutiondate": "2026-12-30"},
            },
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert mock.transition_issue.await_args.kwargs == {
            "fields": {"resolution": {"name": "Done"}, "resolutiondate": "2026-12-30"}
        }
        mock.add_issue_comment.assert_awaited_once_with("DEVOPS-100", "executed")
        assert "Comment attached: executed" in result
        assert "Screen fields: resolution, resolutiondate" in result

    async def test_comment_failure_keeps_transition_and_reports_honestly(self) -> None:
        """Review P2-3: a failed chained comment never rolls back or rewrites
        the transition outcome — the response states the transition succeeded
        and the comment did NOT attach; the error text is sanitized."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_issue.return_value = {"fields": {}}
        mock.add_issue_comment.side_effect = JiraTempoError(
            "API error 400: ghp_DDDDDDDDDDDD1234 echoed", status_code=400
        )
        result = await _handle_transition_issue(
            {
                "issue_key": "DEVOPS-100",
                "transition_id": "41",
                "comment": "executed",
            },
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert "Transitioned DEVOPS-100 (transition 41)." in result
        assert "Comment NOT attached (the transition itself succeeded)" in result
        assert "ghp_DDDDDDDDDDDD1234" not in result
        assert "***REDACTED***" in result

    async def test_absent_comment_skips_the_chained_call(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_issue.return_value = {"fields": {}}
        await _handle_transition_issue(
            {"issue_key": "DEVOPS-100", "transition_id": "41"},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        mock.add_issue_comment.assert_not_awaited()

    async def test_comment_echo_flattened_and_capped(self) -> None:
        """Review P3(a): the echoed comment is single-lined and length-capped."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_issue.return_value = {"fields": {}}
        long_comment = "x\nforged line " + "a" * 100 + "b" * 100
        result = await _handle_transition_issue(
            {"issue_key": "DEVOPS-100", "transition_id": "41", "comment": long_comment},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert "b" * 51 not in result
        assert "forged line" in result  # flattened into one line, not dropped
        assert len(result.splitlines()) <= 2  # msg line + optional status line

    async def test_success_echo_sanitizes_transition_names(self) -> None:
        """Review P1-1: the success echo of resolved transition names passes
        the same sanitizer — a token-shaped instance name is masked."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.list_issue_transitions.return_value = [
            {
                "id": "41",
                "name": "Close ghp_EEEEEEEEEEEE1234",
                "to": {"name": "Done", "category": {"name": "Done", "key": "done"}},
            }
        ]
        mock.get_issue.return_value = {"fields": {"status": {"name": "Done"}}}
        result = await _handle_transition_issue(
            {"issue_key": "DEVOPS-100", "status_name": "done"},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert "ghp_EEEEEEEEEEEE1234" not in result
        assert "***REDACTED***" in result
        assert "→ Done (id=41)" in result

    async def test_direct_path_tid_echo_sanitized(self) -> None:
        """Review P3-N2: the direct-path transition_id is caller-supplied free
        text — the success echo must mask token-shaped content, flatten
        newlines (no forged lines) and stay within the length cap. The wire
        payload itself keeps the raw id (the echo is what is sanitized)."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_issue.return_value = {"fields": {}}
        messy = "ghp_HHHHHHHHHHHH1234\nforged line " + "z" * 200
        result = await _handle_transition_issue(
            {"issue_key": "DEVOPS-100", "transition_id": messy},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert mock.transition_issue.await_args.args[1] == messy
        assert "ghp_HHHHHHHHHHHH1234" not in result
        assert "***REDACTED***" in result
        # newline flattened: the whole message stays one line (no status echo).
        assert len(result.splitlines()) == 1
        # capped at 150 chars: the long tail cannot ride the echo.
        assert "z" * 130 not in result

    async def test_instance_tid_echo_sanitized(self) -> None:
        """Review P3-N1: the resolved-path id comes from the transitions
        response body — an instance field like the names, so it must pass the
        same sanitizer in the success echo (raw value stays on the wire)."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.list_issue_transitions.return_value = [
            {
                "id": "ghp_IIIIIIIIIIII1234",
                "name": "Close",
                "to": {"name": "Done", "category": {"name": "Done", "key": "done"}},
            }
        ]
        mock.get_issue.return_value = {"fields": {}}
        result = await _handle_transition_issue(
            {"issue_key": "DEVOPS-100", "status_name": "done"},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert mock.transition_issue.await_args.args[1] == "ghp_IIIIIIIIIIII1234"
        assert "ghp_IIIIIIIIIIII1234" not in result
        assert "(id=***REDACTED***)" in result

    async def test_400_error_body_rendered_redacted(self) -> None:
        """BUG-pattern gate: JiraTempoError.response_body holds the UN-redacted
        parsed JSON — the transition rejection render must mask token-shaped
        strings from the 400 body while still surfacing the actionable message."""

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                400,
                json={
                    "errorMessages": [],
                    "errors": {"resolution": "value ghp_AAAAAAAAAAAA1234 rejected"},
                },
            )

        client = _client_with_transport(handler)
        try:
            result = await _handle_transition_issue(
                {"issue_key": "DEVOPS-100", "transition_id": "41"},
                _make_config(),
                client,
            )
        finally:
            await client.aclose()
        assert "resolution" in result
        assert "ghp_AAAAAAAAAAAA1234" not in result
        assert "***REDACTED***" in result

    async def test_read_back_failure_does_not_fail_the_transition(self) -> None:
        """UX-10 sibling: the status echo is best-effort — a failed read-back
        after a successful POST keeps the success message (no exception)."""
        mock = AsyncMock(spec=JiraTempoClient)
        mock.get_issue.side_effect = JiraTempoError("boom", status_code=500)
        result = await _handle_transition_issue(
            {"issue_key": "DEVOPS-100", "transition_id": "41"},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert "Transitioned DEVOPS-100 (transition 41)." in result
        assert "Status now" not in result


# --- handler: update_issue ------------------------------------------------------


class TestUpdateIssueHandler:
    async def test_happy_path_echoes_fields(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        result = await _handle_update_issue(
            {"issue_key": "DEVOPS-100", "fields": {"duedate": "2027-01-15", "description": "x"}},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert mock.update_issue.await_args.args == (
            "DEVOPS-100",
            {"duedate": "2027-01-15", "description": "x"},
        )
        assert result == "Updated DEVOPS-100: description, duedate."

    @pytest.mark.parametrize("identity_key", ["project", "issuetype", "parent"])
    async def test_identity_keys_rejected_before_write(self, identity_key: str) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match="overrides an identity field"):
            await _handle_update_issue(
                {"issue_key": "DEVOPS-100", "fields": {identity_key: "X"}},
                _make_config(),
                cast(JiraTempoClient, mock),
            )
        mock.update_issue.assert_not_awaited()

    async def test_empty_fields_rejected(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match="'fields' must be a non-empty object"):
            await _handle_update_issue(
                {"issue_key": "DEVOPS-100", "fields": {}},
                _make_config(),
                cast(JiraTempoClient, mock),
            )
        mock.update_issue.assert_not_awaited()

    async def test_missing_fields_rejected(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        with pytest.raises(ValueError, match="'fields' must be a non-empty object"):
            await _handle_update_issue(
                {"issue_key": "DEVOPS-100"}, _make_config(), cast(JiraTempoClient, mock)
            )
        mock.update_issue.assert_not_awaited()

    async def test_non_scalar_value_rejected(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        # validate_extra_fields names the offending inner key of the nested dict.
        with pytest.raises(ValueError, match=r"\['a'\] must be a scalar"):
            await _handle_update_issue(
                {"issue_key": "DEVOPS-100", "fields": {"customfield_XXXXX": {"a": {"b": 1}}}},
                _make_config(),
                cast(JiraTempoClient, mock),
            )
        mock.update_issue.assert_not_awaited()

    async def test_workflow_field_note(self) -> None:
        mock = AsyncMock(spec=JiraTempoClient)
        result = await _handle_update_issue(
            {"issue_key": "DEVOPS-100", "fields": {"resolution": {"name": "Done"}}},
            _make_config(),
            cast(JiraTempoClient, mock),
        )
        assert "workflow" in result
        assert "transition_issue" in result

    async def test_400_error_body_rendered_redacted(self) -> None:
        """Same BUG-pattern gate as the transition path: the raw 400 body from
        response_body must reach the output only through _redact_body."""

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                400,
                json={
                    "errorMessages": ["Field 'duedate' cannot be set"],
                    "errors": {"duedate": "Bearer abcdefghijklmnop"},
                },
            )

        client = _client_with_transport(handler)
        try:
            result = await _handle_update_issue(
                {"issue_key": "DEVOPS-100", "fields": {"duedate": "2027-01-15"}},
                _make_config(),
                client,
            )
        finally:
            await client.aclose()
        assert "cannot be set" in result
        assert "abcdefghijklmnop" not in result
        assert "***REDACTED***" in result

    async def test_400_error_line_truncated_at_200(self) -> None:
        """Review P3(d): every error line is hard-capped at 200 chars BEFORE
        redaction (parity with the client's own error-body truncation) — a
        fat instance error cannot bloat the response, and content past the
        cut never reaches the output."""

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                400,
                json={
                    "errorMessages": [],
                    "errors": {"duedate": "x" * 250 + "ghp_GGGGGGGGGGGG1234"},
                },
            )

        client = _client_with_transport(handler)
        try:
            result = await _handle_update_issue(
                {"issue_key": "DEVOPS-100", "fields": {"duedate": "2027-01-15"}},
                _make_config(),
                client,
            )
        finally:
            await client.aclose()
        assert "ghp_GGGGGGGGGGGG1234" not in result
        assert "x" * 201 not in result


# --- registry contract -----------------------------------------------------------


class TestIssue6364Registration:
    def test_tools_registered(self) -> None:
        names = {t.name for t in TOOLS}
        assert {"list_issue_transitions", "transition_issue", "update_issue"} <= names

    def test_write_policies_documented(self) -> None:
        by_name = {t.name: t for t in TOOLS}
        transition_desc = by_name["transition_issue"].description or ""
        update_desc = by_name["update_issue"].description or ""
        # Owner-confirmed gate lives in the description (repo policy class).
        assert "owner has confirmed" in transition_desc
        assert "owner has confirmed" in update_desc
        # Discovery-before-write guidance.
        assert "list_issue_transitions" in transition_desc
        # Workflow fields belong to the transition tool, not the edit tool.
        assert "transition_issue" in update_desc

    def test_update_issue_requires_fields(self) -> None:
        by_name = {t.name: t for t in TOOLS}
        schema = by_name["update_issue"].input_schema or {}
        assert schema.get("required") == ["issue_key", "fields"]
