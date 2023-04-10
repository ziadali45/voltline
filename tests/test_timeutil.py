"""Timestamp parsing, windows, bands and period bounds."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from voltline.errors import ValidationError
from voltline.timeutil import (
    band_contains,
    day_mask_bit,
    format_ts,
    minute_of_day,
    minutes_between,
    normalise_ts,
    parse_date,
    parse_ts,
    period_bounds,
    validate_window,
    windows_overlap,
)


def test_parse_ts_z_and_offset_normalise_to_utc() -> None:
    assert parse_ts("2026-12-25T10:00:00Z") == datetime(2026, 12, 25, 10, tzinfo=UTC)
    assert normalise_ts("2026-12-25T12:00:00+02:00") == "2026-12-25T10:00:00Z"
    assert normalise_ts("2026-12-25T05:00:00-05:00") == "2026-12-25T10:00:00Z"


@pytest.mark.parametrize(
    "text", ["2026-12-25T10:00:00", "not-a-time", "2026-13-01T10:00:00Z", ""]
)
def test_parse_ts_refuses_naive_and_garbage(text: str) -> None:
    with pytest.raises(ValidationError):
        parse_ts(text)


def test_format_ts_refuses_naive() -> None:
    with pytest.raises(ValidationError):
        format_ts(datetime(2026, 1, 1, 10, 0))  # noqa: DTZ001 - the point of the test


def test_parse_date() -> None:
    assert parse_date("2026-02-28") == date(2026, 2, 28)
    with pytest.raises(ValidationError):
        parse_date("28/02/2026")
    with pytest.raises(ValidationError):
        parse_date("2026-02-30")


def test_minute_and_day_mask() -> None:
    monday = datetime(2026, 12, 21, 23, 59, tzinfo=UTC)  # a Monday
    assert monday.weekday() == 0
    assert minute_of_day(monday) == 23 * 60 + 59
    assert day_mask_bit(monday) == 1
    sunday = datetime(2026, 12, 27, 0, 0, tzinfo=UTC)
    assert day_mask_bit(sunday) == 64


def _at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 25, hour, minute, tzinfo=UTC)


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ((_at(9), _at(10)), (_at(10), _at(11)), False),   # back-to-back
        ((_at(9), _at(10)), (_at(9, 30), _at(11)), True),
        ((_at(9), _at(12)), (_at(10), _at(11)), True),    # containment
        ((_at(9), _at(10)), (_at(11), _at(12)), False),
        ((_at(10), _at(11)), (_at(9), _at(10)), False),
    ],
)
def test_windows_overlap_half_open(a: object, b: object, expected: bool) -> None:
    assert windows_overlap(a[0], a[1], b[0], b[1]) is expected  # type: ignore[index]


def test_validate_window() -> None:
    assert validate_window(_at(9), _at(10, 30)) == 90
    with pytest.raises(ValidationError):
        validate_window(_at(10), _at(10))
    with pytest.raises(ValidationError):
        validate_window(_at(10), _at(9))
    with pytest.raises(ValidationError):
        validate_window(_at(9), _at(21), max_minutes=60)
    with pytest.raises(ValidationError):
        validate_window(
            _at(9), datetime(2026, 12, 25, 9, 0, 30, tzinfo=UTC)
        )


def test_minutes_between_truncates() -> None:
    assert minutes_between(_at(9), _at(10, 45)) == 105
    assert minutes_between(_at(10), _at(9)) == -60


def test_period_bounds_half_open() -> None:
    first, last = period_bounds(date(2026, 12, 1), date(2026, 12, 31))
    assert first == "2026-12-01T00:00:00Z"
    assert last == "2027-01-01T00:00:00Z"
    with pytest.raises(ValidationError):
        period_bounds(date(2026, 12, 31), date(2026, 12, 1))


@pytest.mark.parametrize(
    ("start", "end", "minute", "expected"),
    [
        (0, 0, 700, True),        # whole-day band
        (480, 600, 480, True),
        (480, 600, 599, True),
        (480, 600, 600, False),
        (480, 600, 479, False),
        (1320, 360, 1400, True),  # wraps midnight
        (1320, 360, 100, True),
        (1320, 360, 700, False),
        (1320, 360, 360, False),
    ],
)
def test_band_contains(start: int, end: int, minute: int, expected: bool) -> None:
    assert band_contains(start, end, minute) is expected
