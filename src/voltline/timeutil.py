"""Timestamp, date and window handling.

All timestamps are stored as UTC ISO-8601 strings with second precision
(``2026-12-25T10:30:00Z``) so lexical order equals chronological order in
SQL. Inputs may carry an offset; naive inputs are refused rather than
guessed, because a charging session priced in the wrong timezone is a
billing defect, not a convenience.
"""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta, timezone

from voltline.errors import ValidationError

# datetime.UTC is 3.11+; the alias keeps 3.10 working identically.
UTC = timezone.utc

MINUTES_PER_DAY = 24 * 60


def now_utc() -> datetime:
    return datetime.now(UTC)


def resolve_moment(moment: datetime | None) -> datetime:
    """The caller's moment, or now when they did not pin one.

    Operations accept an optional moment so tests and backfills can
    pin time; every one of them resolved the default the same way.
    """
    return moment if moment is not None else now_utc()


def format_ts(moment: datetime) -> str:
    if moment.tzinfo is None:
        raise ValidationError("timestamp must carry a timezone", code="naive_timestamp")
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(text: str, *, field: str = "timestamp") -> datetime:
    stripped = text.strip()
    candidate = stripped[:-1] + "+00:00" if stripped.endswith(("Z", "z")) else stripped
    try:
        moment = datetime.fromisoformat(candidate)
    except ValueError:
        raise ValidationError(
            f"{field} is not an ISO-8601 timestamp: {text!r}", code="bad_timestamp"
        ) from None
    if moment.tzinfo is None:
        raise ValidationError(
            f"{field} must include a timezone offset or Z: {text!r}", code="naive_timestamp"
        )
    return moment.astimezone(UTC)


def normalise_ts(text: str, *, field: str = "timestamp") -> str:
    return format_ts(parse_ts(text, field=field))


def parse_date(text: str, *, field: str = "date") -> date:
    try:
        return date.fromisoformat(text.strip())
    except ValueError:
        raise ValidationError(
            f"{field} is not an ISO date (YYYY-MM-DD): {text!r}", code="bad_date"
        ) from None


def minute_of_day(moment: datetime) -> int:
    return moment.hour * 60 + moment.minute


def day_mask_bit(moment: datetime) -> int:
    """Bit for the weekday, Monday = bit 0 ... Sunday = bit 6."""
    return 1 << moment.weekday()


def validate_window(
    start: datetime,
    end: datetime,
    *,
    field: str = "window",
    max_minutes: int | None = None,
) -> int:
    """Return the window length in whole minutes or raise loudly."""
    if end <= start:
        raise ValidationError(f"{field} must end after it starts", code="bad_window")
    seconds = int((end - start).total_seconds())
    if seconds % 60 != 0:
        raise ValidationError(f"{field} must align to whole minutes", code="window_alignment")
    minutes = seconds // 60
    if max_minutes is not None and minutes > max_minutes:
        raise ValidationError(
            f"{field} is {minutes} minutes; maximum is {max_minutes}", code="window_too_long"
        )
    return minutes


def minutes_between(start: datetime, end: datetime) -> int:
    """Whole minutes from start to end, truncating partial minutes."""
    return int((end - start).total_seconds()) // 60


def add_months(day: date, months: int) -> date:
    """``day`` shifted by calendar months, clamped to month end.

    Subscription periods, lease instalments and point expiry
    all anchor on a day of month; clamping keeps a 31st anchor
    inside February instead of spilling into March.
    """
    total = day.year * 12 + (day.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last))


def require_period(start: date, end: date) -> None:
    """Refuse a backwards reporting period, once, with one code."""
    if end < start:
        raise ValidationError("report period ends before it starts",
                              code="bad_period")


def period_bounds(start: date, end: date) -> tuple[str, str]:
    """Half-open timestamp bounds covering whole dates [start, end]."""
    require_period(start, end)
    first = datetime(start.year, start.month, start.day, tzinfo=UTC)
    last = datetime(end.year, end.month, end.day, tzinfo=UTC) + timedelta(days=1)
    return format_ts(first), format_ts(last)


def band_contains(start_minute: int, end_minute: int, minute: int) -> bool:
    """Whether a time-of-use band covers a minute; bands may wrap midnight.

    A band with ``start == end`` covers the whole day. A wrapping band
    (``start > end``) covers late evening through early morning.
    """
    if start_minute == end_minute:
        return True
    if start_minute < end_minute:
        return start_minute <= minute < end_minute
    return minute >= start_minute or minute < end_minute
