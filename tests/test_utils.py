"""Unit tests for pure utility functions in jira_tempo_mcp.utils."""

from __future__ import annotations

import pytest

from jira_tempo_mcp.utils import (
    IDENTITY_FIELD_KEYS,
    extract_issue_key,
    format_estimate_hours,
    format_seconds_to_human,
    parse_duration_to_seconds,
    validate_estimate_hours,
)

# --- parse_duration_to_seconds ---


class TestParseDuration:
    """Tests for parse_duration_to_seconds."""

    def test_hours_only(self) -> None:
        assert parse_duration_to_seconds("2h") == 7200

    def test_minutes_only(self) -> None:
        assert parse_duration_to_seconds("45m") == 2700

    def test_hours_and_minutes(self) -> None:
        assert parse_duration_to_seconds("1h 30m") == 5400

    def test_days(self) -> None:
        # 1d = 8h = 28800s
        assert parse_duration_to_seconds("1d") == 28800

    def test_weeks(self) -> None:
        # 1w = 5d = 40h = 144000s
        assert parse_duration_to_seconds("1w") == 144000

    def test_complex(self) -> None:
        # 1d 2h 30m = 28800 + 7200 + 1800 = 37800
        assert parse_duration_to_seconds("1d 2h 30m") == 37800

    def test_case_insensitive(self) -> None:
        assert parse_duration_to_seconds("2H 30M") == 9000

    def test_whitespace_tolerant(self) -> None:
        assert parse_duration_to_seconds("  2h   30m  ") == 9000

    def test_fractional_hours_are_loud_errors(self) -> None:
        """Security wave-7: "0.5h" used to silently parse as "5h" (5 HOURS)
        because finditer rescan skipped the unmatched ".5". Fractional hours
        must be a loud error, never a silent 10x timesheet corruption."""
        for bad in ("0.5h", "1.5h", ".5h", "1.5h 30m", "1h 0.5h", "2h 1.5h", "1h30mx"):
            with pytest.raises(ValueError, match="no decimals"):
                parse_duration_to_seconds(bad)

    def test_zero_duration_is_zero(self) -> None:
        assert parse_duration_to_seconds("0h") == 0

    def test_empty_string_raises(self) -> None:
        with pytest.raises(ValueError, match="Could not parse duration"):
            parse_duration_to_seconds("")

    def test_no_units_raises(self) -> None:
        with pytest.raises(ValueError, match="Could not parse duration"):
            parse_duration_to_seconds("just some text")

    def test_invalid_unit_raises(self) -> None:
        with pytest.raises(ValueError, match="Could not parse duration"):
            parse_duration_to_seconds("5x")

    def test_zero(self) -> None:
        assert parse_duration_to_seconds("0h") == 0

    def test_zero_minutes(self) -> None:
        assert parse_duration_to_seconds("0m") == 0


# --- format_seconds_to_human ---


class TestFormatSeconds:
    """Tests for format_seconds_to_human."""

    def test_zero(self) -> None:
        assert format_seconds_to_human(0) == "0h"

    def test_negative(self) -> None:
        assert format_seconds_to_human(-100) == "0h"

    def test_one_hour(self) -> None:
        assert format_seconds_to_human(3600) == "1h"

    def test_one_hour_thirty_min(self) -> None:
        assert format_seconds_to_human(5400) == "1h 30m"

    def test_minutes_only(self) -> None:
        assert format_seconds_to_human(1800) == "30m"

    def test_two_hours(self) -> None:
        assert format_seconds_to_human(7200) == "2h"

    def test_seconds_truncated(self) -> None:
        # 3661s = 1h 1m 1s -> "1h 1m" (seconds dropped)
        assert format_seconds_to_human(3661) == "1h 1m"

    def test_large_value(self) -> None:
        # 40h = 144000s
        assert format_seconds_to_human(144000) == "40h"


# --- validate_estimate_hours (B1: shared server/client validator) -------------


class TestValidateEstimateHours:
    def test_whole_hours_pass(self) -> None:
        assert validate_estimate_hours(4) == 4.0
        assert validate_estimate_hours(16.0) == 16.0

    def test_fractional_hours_pass(self) -> None:
        assert validate_estimate_hours(1.5) == 1.5

    def test_one_minute_floor_passes(self) -> None:
        # hours * 60 >= 1 — the floor cuts strictly below 1/60. Exactly 1/60
        # passes: (1/60) * 60 == 1.0 in IEEE-754 double, so the boundary value
        # itself is accepted (documented behaviour).
        assert validate_estimate_hours(1 / 60) == 1 / 60
        # Just above the floor: 0.017h clears it and formats as one minute.
        assert format_estimate_hours(validate_estimate_hours(0.017)) == "1m"

    def test_int_returns_float(self) -> None:
        result = validate_estimate_hours(8)
        assert isinstance(result, float)
        assert result == 8.0

    @pytest.mark.parametrize(
        "bad",
        ["4", True, False, None, [4], {"h": 4}, 0, -2, float("nan"), float("inf")],
    )
    def test_invalid_rejected(self, bad: object) -> None:
        with pytest.raises(ValueError, match="estimate_hours"):
            validate_estimate_hours(bad)

    def test_sub_minute_rejected(self) -> None:
        with pytest.raises(ValueError, match="minimum estimate is 1 minute"):
            validate_estimate_hours(0.001)

    def test_overflow_rejected_not_crash(self) -> None:
        # B5: a huge int overflows float conversion -> ValueError, not OverflowError.
        with pytest.raises(ValueError, match="too large"):
            validate_estimate_hours(10**400)

    def test_huge_finite_float_rejected_by_upper_bound(self) -> None:
        # Wave-2: 1e308 is finite, but hours * 60 would overflow to inf —
        # the 1,000,000-hour upper bound rejects it first (no inf leak).
        with pytest.raises(ValueError, match="too large"):
            validate_estimate_hours(1e308)


# --- format_estimate_hours (moved from client, no validation) ------------------


class TestFormatEstimateHours:
    def test_whole_hours(self) -> None:
        assert format_estimate_hours(4.0) == "4h"

    def test_fractional_hours_as_minutes(self) -> None:
        assert format_estimate_hours(1.5) == "90m"

    def test_no_validation_by_contract(self) -> None:
        # Formatting is intentionally validation-free; callers validate first.
        assert format_estimate_hours(0.0) == "0h"

    def test_large_value(self) -> None:
        assert format_estimate_hours(128.0) == "128h"


# --- extract_issue_key ("?" display contract) ----------------------------------


class TestExtractIssueKey:
    """Tests for extract_issue_key — the DISPLAY contract ("?" placeholder).

    The filtering contract (``None``) lives in
    ``templates._shared.extract_issue_key_or_none``.
    """

    def test_top_level_issue_key_wins(self) -> None:
        assert extract_issue_key({"issueKey": "PROJECT-100"}) == "PROJECT-100"

    def test_nested_issue_key_fallback(self) -> None:
        assert extract_issue_key({"issue": {"key": "PROJECT-100"}}) == "PROJECT-100"

    def test_absent_issue_and_key_yields_placeholder(self) -> None:
        assert extract_issue_key({"foo": "bar"}) == "?"

    def test_null_nested_key_yields_placeholder_not_none_literal(self) -> None:
        # {"key": None} must fall through to "?" — .get(key, "?") cannot tell
        # absence from an explicit null and rendered the literal "None".
        assert extract_issue_key({"issue": {"key": None}}) == "?"

    def test_empty_string_key_yields_placeholder(self) -> None:
        assert extract_issue_key({"issueKey": ""}) == "?"


# --- IDENTITY_FIELD_KEYS (single-source contract pin) --------------------------


class TestIdentityFieldKeys:
    """Pin the identity-key tuple: client, server handlers and the
    task-template loader must all reject exactly this set."""

    def test_composition(self) -> None:
        assert IDENTITY_FIELD_KEYS == ("project", "issuetype", "parent")

    def test_immutable_ordinary_tuple(self) -> None:
        # A plain tuple (not a list): shared constants must not be mutable.
        assert isinstance(IDENTITY_FIELD_KEYS, tuple)
