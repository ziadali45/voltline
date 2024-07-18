"""Split reports: people records by status, band and label.

Each report seeds every declared slice at zero and carries
value totals and status splits, so an empty
slice reads as absence rather than missing data.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import band_report
from voltline.store import Record
from voltline.timeutil import period_bounds


def api_key_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Api Key records by month in a period.

    Record counts grouped by month;
    active/revoked counts and empty month slices
    for api key records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zakm12.expires_at) AS month, COUNT(*) "
        "AS records, COUNT(DISTINCT zakm12.customer_id) AS distinct_customers, "
        "COALESCE(SUM(zakm12.status = 'active'), 0) AS active_records, "
        "COALESCE(SUM(zakm12.status = 'revoked'), 0) AS revoked_records FROM api_keys "
        "zakm12 WHERE zakm12.expires_at >= ? AND zakm12.expires_at < ? GROUP BY month ORDER "
        "BY records DESC, month",
        period_bounds(start, end), rows_key='api_key_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'distinct_customers', 'active_records', 'revoked_records'),
        key="month", totals=('records',))

def api_key_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Api Key records by weekday in a period.

    Record counts grouped by weekday;
    active/revoked counts and empty weekday slices
    for api key records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', zakw14.expires_at) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COUNT(DISTINCT zakw14.customer_id) AS "
        "distinct_customers, COALESCE(SUM(zakw14.status = 'active'), 0) AS active_records, "
        "COALESCE(SUM(zakw14.status = 'revoked'), 0) AS revoked_records FROM api_keys "
        "zakw14 WHERE zakw14.expires_at >= ? AND zakw14.expires_at < ? GROUP BY weekday "
        "ORDER BY records DESC, weekday",
        period_bounds(start, end), rows_key='api_key_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'distinct_customers', 'active_records', 'revoked_records'),
        key="weekday", totals=('records',))

def api_key_day_part_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Api Key records by day part in a period.

    Record counts grouped by day part;
    active/revoked counts and empty day part slices
    for api key records grouped by day part.
    """
    return band_report(conn, "SELECT CASE WHEN CAST(strftime('%H', zakdp15.expires_at) AS "
        "INTEGER) < 6 THEN 'night' WHEN CAST(strftime('%H', zakdp15.expires_at) AS INTEGER) "
        "< 12 THEN 'morning' WHEN CAST(strftime('%H', zakdp15.expires_at) AS INTEGER) < 18 "
        "THEN 'afternoon' ELSE 'evening' END AS day_part, COUNT(*) AS records, "
        "COUNT(DISTINCT zakdp15.customer_id) AS distinct_customers, "
        "COALESCE(SUM(zakdp15.status = 'active'), 0) AS active_records, "
        "COALESCE(SUM(zakdp15.status = 'revoked'), 0) AS revoked_records FROM api_keys "
        "zakdp15 WHERE zakdp15.expires_at >= ? AND zakdp15.expires_at < ? GROUP BY day_part "
        "ORDER BY records DESC, day_part",
        period_bounds(start, end), rows_key='api_key_day_part_rows',
        labels=('night', 'morning', 'afternoon', 'evening'), period=(start, end),
        ints=('records', 'distinct_customers', 'active_records', 'revoked_records'),
        key="day_part", totals=('records',))

