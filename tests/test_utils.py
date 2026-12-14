"""Unit tests for pure utility functions in jira_tempo_mcp.utils."""

from __future__ import annotations

import pytest

from jira_tempo_mcp.utils import (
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
